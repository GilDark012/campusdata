import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from app import schemas, services
from app.database import get_session

router = APIRouter(prefix="/api")

MAX_UPLOAD = 1024 * 1024  # 1 MiB
STATUSES = {"pending", "running", "succeeded", "failed"}


@router.post("/datasets", status_code=201)
def create_dataset(data: schemas.DatasetCreate, session: Session = Depends(get_session)):
    return services.create_dataset(session, data)


@router.get("/datasets")
def list_datasets(session: Session = Depends(get_session)):
    return services.list_datasets(session)


@router.get("/datasets/{dataset_id}")
def get_dataset(dataset_id: uuid.UUID, session: Session = Depends(get_session)):
    return services.get_dataset(session, dataset_id)


@router.delete("/datasets/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: uuid.UUID, session: Session = Depends(get_session)):
    services.delete_dataset(session, dataset_id)
    return Response(status_code=204)


@router.post("/datasets/{dataset_id}/ingestions", status_code=202)
async def upload(
    dataset_id: uuid.UUID,
    filename: str,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
):
    if not request.headers.get("content-type", "").startswith("text/csv"):
        raise HTTPException(415, "Expected text/csv")
    body = await request.body()
    if len(body) > MAX_UPLOAD:
        raise HTTPException(413, "File too large")
    if not body:
        raise HTTPException(422, "Empty file")
    if not 1 <= len(filename) <= 255 or "/" in filename or "\\" in filename:
        raise HTTPException(422, "Invalid filename")

    result = services.create_ingestion(session, dataset_id, filename, body)
    response.headers["Location"] = f"/api/ingestions/{result.id}"
    return result


@router.get("/datasets/{dataset_id}/ingestions")
def list_ingestions(
    dataset_id: uuid.UUID,
    status: str | None = None,
    session: Session = Depends(get_session),
):
    if status is not None and status not in STATUSES:
        raise HTTPException(422, "Unknown status")
    return services.list_ingestions(session, dataset_id, status)


@router.get("/ingestions/{ingestion_id}")
def get_ingestion(ingestion_id: uuid.UUID, session: Session = Depends(get_session)):
    return services.get_ingestion(session, ingestion_id)


@router.post("/ingestions/{ingestion_id}/retry")
def retry_ingestion(ingestion_id: uuid.UUID, session: Session = Depends(get_session)):
    return services.retry_ingestion(session, ingestion_id)


@router.get("/datasets/{dataset_id}/stats")
def dataset_stats(
    dataset_id: uuid.UUID,
    room: str | None = None,
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
    session: Session = Depends(get_session),
):
    return services.dataset_stats(session, dataset_id, room, date_from, date_to)
