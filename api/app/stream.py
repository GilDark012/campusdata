import argparse
import json
import os
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.database import SessionLocal
from app.ingestion import Row, RowRejected, check_line
from app.models import Dataset, Ingestion, Measurement, utc_now

FIELDS = ["room", "measured_at", "co2_ppm", "temperature_c", "humidity_pct"]
TOPIC = "campus.measurements"
GROUP = "campus-stream"
STREAM_DATASET = "Sensor stream (Kafka)"
STREAM_OWNER = "Sensors"
STREAM_FILENAME = "kafka:campus.measurements"
MAX_ERRORS = 20


def parse_message(value: bytes | str, now: datetime | None = None) -> Row:
    # A message must be a JSON object with exactly the five fields; then the
    # same line checks as the CSV decide if it is valid.
    now = now or utc_now()
    try:
        data = json.loads(value)
    except (ValueError, TypeError):
        raise RowRejected("Invalid message") from None
    if not isinstance(data, dict) or set(data) != set(FIELDS):
        raise RowRejected("Invalid message")
    return check_line([str(data[k]) for k in FIELDS], now)


def ensure_stream_ingestion(session) -> tuple:
    # The stream reuses the normal tables: one permanent dataset and one
    # permanent "upload" whose counters grow as messages arrive.
    dataset = session.scalar(select(Dataset).where(Dataset.name == STREAM_DATASET))
    if dataset is None:
        dataset = Dataset(name=STREAM_DATASET, owner=STREAM_OWNER)
        session.add(dataset)
        session.flush()
    ingestion = session.scalar(
        select(Ingestion).where(
            Ingestion.dataset_id == dataset.id, Ingestion.filename == STREAM_FILENAME
        )
    )
    if ingestion is None:
        ingestion = Ingestion(
            dataset_id=dataset.id,
            filename=STREAM_FILENAME,
            content=b"",
            status="succeeded",
            rows_total=0,
            rows_accepted=0,
            rows_rejected=0,
            rows_duplicate=0,
            errors=[],
        )
        session.add(ingestion)
        session.flush()
    session.commit()
    return dataset.id, ingestion.id


def process_message(session, dataset_id, ingestion_id, raw, order, now=None):
    ingestion = session.get(Ingestion, ingestion_id, with_for_update=True)
    ingestion.rows_total = (ingestion.rows_total or 0) + 1
    try:
        row = parse_message(raw, now)
    except RowRejected as exc:
        ingestion.rows_rejected = (ingestion.rows_rejected or 0) + 1
        if len(ingestion.errors) < MAX_ERRORS:
            ingestion.errors = ingestion.errors + [{"line": order, "reason": exc.reason}]
        session.commit()
        return
    stmt = (
        insert(Measurement)
        .values(
            dataset_id=dataset_id,
            ingestion_id=ingestion_id,
            room=row.room,
            measured_at=row.measured_at,
            co2_ppm=row.co2_ppm,
            temperature_c=row.temperature_c,
            humidity_pct=row.humidity_pct,
        )
        .on_conflict_do_nothing(index_elements=["dataset_id", "room", "measured_at"])
        .returning(Measurement.id)
    )
    if session.execute(stmt).first() is None:
        ingestion.rows_duplicate = (ingestion.rows_duplicate or 0) + 1
    else:
        ingestion.rows_accepted = (ingestion.rows_accepted or 0) + 1
    session.commit()


def consume(drain: bool = False) -> None:  # pragma: no cover - needs a broker
    from confluent_kafka import Consumer

    consumer = Consumer(
        {
            "bootstrap.servers": os.environ.get("KAFKA_BOOTSTRAP", "localhost:9092"),
            "group.id": GROUP,
            "auto.offset.reset": "earliest",
            "enable.auto.commit": False,
        }
    )
    consumer.subscribe([TOPIC])
    session = SessionLocal()
    dataset_id, ingestion_id = ensure_stream_ingestion(session)
    order = session.get(Ingestion, ingestion_id).rows_total or 0
    empty = 0
    try:
        while True:
            msg = consumer.poll(1.0)
            if msg is None:
                empty += 1
                if drain and empty >= 5:
                    break
                continue
            if msg.error():
                continue
            empty = 0
            order += 1
            # store first, then commit the Kafka offset: a crash replays the
            # message instead of losing it (the unique key stops a double insert)
            process_message(session, dataset_id, ingestion_id, msg.value(), order)
            consumer.commit(msg)
            print(f"message {order}: processed")
    finally:
        consumer.close()
        session.close()


def main() -> None:  # pragma: no cover
    parser = argparse.ArgumentParser()
    parser.add_argument("--drain", action="store_true", help="exit once the backlog is processed")
    args = parser.parse_args()
    consume(drain=args.drain)


if __name__ == "__main__":  # pragma: no cover
    main()
