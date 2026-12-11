from datetime import datetime, timezone

import pytest

from app.ingestion import RowRejected
from app.stream import parse_message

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
