import argparse
import time

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.database import SessionLocal
from app.ingestion import FileError, RowRejected, check_line, parse_csv
from app.models import Ingestion, Measurement, utc_now

MAX_ERRORS = 20


def claim_next(session):
    # Take the oldest pending upload and lock it so a second worker skips it.
    stmt = (
        select(Ingestion)
        .where(Ingestion.status == "pending")
        .order_by(Ingestion.created_at, Ingestion.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    obj = session.scalars(stmt).first()
    if obj is None:
        return None
    obj.status = "running"
    obj.started_at = utc_now()
    session.commit()
    return obj


def process(session, ingestion, now=None):
    now = now or utc_now()
    try:
        rows = parse_csv(ingestion.content)
    except FileError as exc:
        ingestion.status = "failed"
        ingestion.error_message = str(exc)
        ingestion.finished_at = utc_now()
        session.commit()
        return

    try:
        accepted = rejected = duplicate = 0
        errors = []
        for line_no, cells in rows:
            try:
                row = check_line(cells, now)
            except RowRejected as exc:
                rejected += 1
                if len(errors) < MAX_ERRORS:
                    errors.append({"line": line_no, "reason": exc.reason})
                continue
            stmt = (
                insert(Measurement)
                .values(
                    dataset_id=ingestion.dataset_id,
                    ingestion_id=ingestion.id,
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
                duplicate += 1
            else:
                accepted += 1

        ingestion.rows_total = len(rows)
        ingestion.rows_accepted = accepted
        ingestion.rows_rejected = rejected
        ingestion.rows_duplicate = duplicate
        ingestion.errors = errors
        ingestion.status = "succeeded"
        ingestion.finished_at = utc_now()
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        ingestion.status = "failed"
        ingestion.error_message = "Processing error"
        ingestion.finished_at = utc_now()
        session.commit()


def run_once():
    session = SessionLocal()
    try:
        count = 0
        while (ingestion := claim_next(session)) is not None:
            process(session, ingestion)
            count += 1
        return count
    finally:
        session.close()


def run_loop(interval):
    while True:
        if run_once() == 0:
            time.sleep(interval)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=5.0)
    args = parser.parse_args()
    if args.once:
        print(f"Processed {run_once()} upload(s)")
    else:
        run_loop(args.interval)


if __name__ == "__main__":
    main()
