import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import schemas
from app.models import Dataset, Ingestion, Measurement


class ServiceError(Exception):
    status_code = 400

    def __init__(self, detail: str):
        self.detail = detail
        super().__init__(detail)


class NotFound(ServiceError):
    status_code = 404


class Conflict(ServiceError):
    status_code = 409


class BadRequest(ServiceError):
    status_code = 422


def _count_measurements(session: Session, dataset_id: uuid.UUID) -> int:
    return session.scalar(
        select(func.count()).select_from(Measurement).where(Measurement.dataset_id == dataset_id)
    )


def _dataset_read(session: Session, obj: Dataset) -> schemas.DatasetRead:
    return schemas.DatasetRead(
        id=obj.id,
        name=obj.name,
        description=obj.description,
        owner=obj.owner,
        created_at=obj.created_at,
        measurement_count=_count_measurements(session, obj.id),
    )


def create_dataset(session: Session, data: schemas.DatasetCreate) -> schemas.DatasetRead:
    obj = Dataset(name=data.name, description=data.description, owner=data.owner)
    session.add(obj)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise Conflict("Dataset name already exists") from None
    return _dataset_read(session, obj)


def list_datasets(session: Session) -> list[schemas.DatasetRead]:
    datasets = session.scalars(
        select(Dataset).order_by(Dataset.created_at.desc(), Dataset.id)
    ).all()
    return [_dataset_read(session, obj) for obj in datasets]


def get_dataset(session: Session, dataset_id: uuid.UUID) -> schemas.DatasetRead:
    obj = session.get(Dataset, dataset_id)
    if obj is None:
        raise NotFound("Dataset not found")
    return _dataset_read(session, obj)


def delete_dataset(session: Session, dataset_id: uuid.UUID) -> None:
    obj = session.get(Dataset, dataset_id)
    if obj is None:
        raise NotFound("Dataset not found")
    session.delete(obj)  # measurements and ingestions go with it (ON DELETE CASCADE)
    session.commit()


def create_ingestion(
    session: Session, dataset_id: uuid.UUID, filename: str, content: bytes
) -> schemas.IngestionRead:
    if session.get(Dataset, dataset_id) is None:
        raise NotFound("Dataset not found")
    obj = Ingestion(dataset_id=dataset_id, filename=filename, content=content, status="pending")
    session.add(obj)
    session.commit()
    return schemas.IngestionRead.model_validate(obj)


def get_ingestion(session: Session, ingestion_id: uuid.UUID) -> schemas.IngestionRead:
    obj = session.get(Ingestion, ingestion_id)
    if obj is None:
        raise NotFound("Ingestion not found")
    return schemas.IngestionRead.model_validate(obj)


def list_ingestions(
    session: Session, dataset_id: uuid.UUID, status: str | None = None
) -> list[schemas.IngestionRead]:
    if session.get(Dataset, dataset_id) is None:
        raise NotFound("Dataset not found")
    stmt = select(Ingestion).where(Ingestion.dataset_id == dataset_id)
    if status is not None:
        stmt = stmt.where(Ingestion.status == status)
    stmt = stmt.order_by(Ingestion.created_at.desc())
    rows = session.scalars(stmt).all()
    return [schemas.IngestionRead.model_validate(r) for r in rows]


def retry_ingestion(session: Session, ingestion_id: uuid.UUID) -> schemas.IngestionRead:
    obj = session.get(Ingestion, ingestion_id, with_for_update=True)
    if obj is None:
        raise NotFound("Ingestion not found")
    if obj.status != "failed":
        raise Conflict("Ingestion cannot be retried")
    obj.status = "pending"
    obj.rows_total = None
    obj.rows_accepted = None
    obj.rows_rejected = None
    obj.rows_duplicate = None
    obj.errors = []
    obj.error_message = None
    obj.started_at = None
    obj.finished_at = None
    session.commit()
    return schemas.IngestionRead.model_validate(obj)


def dataset_stats(
    session: Session,
    dataset_id: uuid.UUID,
    room: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> schemas.StatsRead:
    if session.get(Dataset, dataset_id) is None:
        raise NotFound("Dataset not found")
    if date_from is not None and date_to is not None and date_from >= date_to:
        raise BadRequest("from must be before to")

    stmt = (
        select(
            Measurement.room,
            func.count().label("n"),
            func.avg(Measurement.co2_ppm),
            func.min(Measurement.co2_ppm),
            func.max(Measurement.co2_ppm),
            func.avg(Measurement.temperature_c),
            func.avg(Measurement.humidity_pct),
            func.max(Measurement.measured_at),
        )
        .where(Measurement.dataset_id == dataset_id)
    )
    if room is not None:
        stmt = stmt.where(Measurement.room == room)
    if date_from is not None:
        stmt = stmt.where(Measurement.measured_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(Measurement.measured_at < date_to)
    stmt = stmt.group_by(Measurement.room).order_by(Measurement.room)

    rooms = [
        schemas.RoomStats(
            room=r[0],
            measurements=r[1],
            co2_avg=round(float(r[2]), 1),
            co2_min=int(r[3]),
            co2_max=int(r[4]),
            temperature_avg=round(float(r[5]), 1),
            humidity_avg=round(float(r[6]), 1),
            last_measured_at=r[7],
        )
        for r in session.execute(stmt).all()
    ]
    return schemas.StatsRead(
        dataset_id=dataset_id, room=room, from_=date_from, to=date_to, rooms=rooms
    )
