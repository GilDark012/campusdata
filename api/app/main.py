from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.database import engine
from app.routes import router
from app.services import ServiceError

app = FastAPI(title="CampusData", version="0.1.0")
app.include_router(router)


@app.exception_handler(ServiceError)
async def service_error_handler(request: Request, exc: ServiceError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(OperationalError)
async def database_down_handler(request: Request, exc: OperationalError):
    return JSONResponse(status_code=503, content={"detail": "Database unavailable"})


@app.get("/health/live")
def live():
    # No database call: a database outage must not restart a healthy process.
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    try:
        with engine.connect() as conn:
            for table in ("datasets", "ingestions", "measurements"):
                conn.execute(text(f"SELECT 1 FROM {table} LIMIT 1"))
    except SQLAlchemyError:
        return JSONResponse(status_code=503, content={"detail": "Database unavailable"})
    return {"status": "ready"}


@app.get("/api/version")
def version():
    path = Path(__file__).with_name("VERSION")
    return {"version": path.read_text().strip() if path.exists() else "dev"}
