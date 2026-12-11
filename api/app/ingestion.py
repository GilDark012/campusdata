import csv
import io
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

HEADER = ["room", "measured_at", "co2_ppm", "temperature_c", "humidity_pct"]
MAX_ROWS = 10000
FUTURE_TOLERANCE = timedelta(minutes=5)


class FileError(Exception):
    """The whole file is unusable, so the upload fails and nothing is stored."""


class RowRejected(Exception):
    """One line breaks a rule. The upload goes on; the line is counted."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


@dataclass
class Row:
    room: str
    measured_at: datetime
    co2_ppm: int
    temperature_c: Decimal
    humidity_pct: Decimal


def check_line(values: list[str], now: datetime) -> Row:
    # Rules run in order; the first one broken is the reason.
    if len(values) != 5:
        raise RowRejected("Expected 5 columns")

    room = values[0].strip()
    if not 1 <= len(room) <= 30:
        raise RowRejected("Invalid room")

    try:
        measured_at = datetime.fromisoformat(values[1].strip())
    except ValueError:
        raise RowRejected("Invalid measured_at") from None
    if measured_at.tzinfo is None:
        raise RowRejected("Invalid measured_at")

    if measured_at > now + FUTURE_TOLERANCE:
        raise RowRejected("measured_at in the future")

    try:
        co2 = int(values[2])
    except ValueError:
        raise RowRejected("Invalid co2_ppm") from None
    if not 250 <= co2 <= 10000:
        raise RowRejected("Invalid co2_ppm")

    try:
        temperature = Decimal(values[3])
    except InvalidOperation:
        raise RowRejected("Invalid temperature_c") from None
    if not Decimal(-30) <= temperature <= Decimal(60):
        raise RowRejected("Invalid temperature_c")

    try:
        humidity = Decimal(values[4])
    except InvalidOperation:
        raise RowRejected("Invalid humidity_pct") from None
    if not Decimal(0) <= humidity <= Decimal(100):
        raise RowRejected("Invalid humidity_pct")

    return Row(room, measured_at, co2, temperature, humidity)


def parse_csv(content: bytes) -> list[tuple[int, list[str]]]:
    # Returns (file line number, cells) for each data line. Line 1 is the header.
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise FileError("File is not valid UTF-8") from None

    reader = csv.reader(io.StringIO(text))
    rows: list[tuple[int, list[str]]] = []
    header_seen = False
    for cells in reader:
        if not cells or all(cell.strip() == "" for cell in cells):
            continue  # blank line: skipped, not counted
        if not header_seen:
            if [cell.strip() for cell in cells] != HEADER:
                raise FileError("Invalid header")
            header_seen = True
            continue
        rows.append((reader.line_num, cells))

    if not header_seen:
        raise FileError("Invalid header")
    if not rows:
        raise FileError("No data rows")
    if len(rows) > MAX_ROWS:
        raise FileError("Too many rows")
    return rows
