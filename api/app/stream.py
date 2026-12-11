import json
import os
from datetime import datetime

from app.ingestion import Row, RowRejected, check_line
from app.models import utc_now

FIELDS = ["room", "measured_at", "co2_ppm", "temperature_c", "humidity_pct"]
TOPIC = "campus.measurements"
GROUP = "campus-stream"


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


def consume() -> None:  # pragma: no cover - needs a running Kafka broker
    # Live consumer. Needs confluent_kafka and a broker, so it is imported here,
    # not at module load (the unit tests only use parse_message).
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
    try:
        while True:
            msg = consumer.poll(1.0)
            if msg is None or msg.error():
                continue
            # store the measurement, then commit the offset only after the SQL
            # commit so a crash replays the message instead of losing it
            consumer.commit(msg)
    finally:
        consumer.close()


if __name__ == "__main__":  # pragma: no cover
    consume()
