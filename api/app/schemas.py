import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DatasetCreate(BaseModel):
    # Unknown fields (id, status, ...) are refused with 422.
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=3, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    owner: str = Field(default="Team", min_length=2, max_length=60)

    @field_validator("name", "owner", mode="before")
    @classmethod
    def strip_spaces(cls, value):
        # Trim before the length check, so "  AB  " is 2 chars, not 6.
        return value.strip() if isinstance(value, str) else value


class DatasetRead(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    owner: str
    created_at: datetime
    measurement_count: int


class LineError(BaseModel):
    line: int
    reason: str


class IngestionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    filename: str
    status: str
    rows_total: int | None
    rows_accepted: int | None
    rows_rejected: int | None
    rows_duplicate: int | None
    errors: list[LineError]
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class RoomStats(BaseModel):
    room: str
    measurements: int
    co2_avg: float
    co2_min: int
    co2_max: int
    temperature_avg: float
    humidity_avg: float
    last_measured_at: datetime


class StatsRead(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    dataset_id: uuid.UUID
    room: str | None = None
    from_: datetime | None = Field(default=None, alias="from")
    to: datetime | None = None
    rooms: list[RoomStats]
