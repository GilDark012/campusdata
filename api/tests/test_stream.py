from datetime import datetime, timezone

import pytest

from app import simulator
from app.ingestion import RowRejected
from app.models import Ingestion
from app.stream import ensure_stream_ingestion, parse_message, process_message

NOW = datetime(2026, 11, 16, 10, 0, tzinfo=timezone.utc)
GOOD = '{"room": "A101", "measured_at": "2026-11-16T09:00:00+00:00", "co2_ppm": 712, "temperature_c": 20.8, "humidity_pct": 46.3}'


def test_valid_message():
    row = parse_message(GOOD, now=NOW)
    assert row.room == "A101"
    assert row.co2_ppm == 712


def test_not_json():
    with pytest.raises(RowRejected, match="Invalid message"):
        parse_message("not json", now=NOW)


def test_json_list():
    with pytest.raises(RowRejected, match="Invalid message"):
        parse_message("[1, 2, 3]", now=NOW)


def test_missing_field():
    with pytest.raises(RowRejected, match="Invalid message"):
        parse_message('{"room": "A101"}', now=NOW)


def test_out_of_range_co2():
    msg = '{"room": "A101", "measured_at": "2026-11-16T09:00:00+00:00", "co2_ppm": 20, "temperature_c": 20.0, "humidity_pct": 40.0}'
    with pytest.raises(RowRejected, match="Invalid co2_ppm"):
        parse_message(msg, now=NOW)


def test_thirty_messages_give_24_3_3(session):
    dataset_id, ingestion_id = ensure_stream_ingestion(session)
    for i in range(1, 31):
        _, value = simulator.build(i)
        process_message(session, dataset_id, ingestion_id, value, i, now=NOW)

    ingestion = session.get(Ingestion, ingestion_id)
    assert ingestion.rows_total == 30
    assert ingestion.rows_accepted == 24
    assert ingestion.rows_rejected == 3
    assert ingestion.rows_duplicate == 3
    reasons = [e["reason"] for e in ingestion.errors]
    assert reasons == ["Invalid co2_ppm", "Invalid message", "Invalid humidity_pct"]
