import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import models  # noqa: F401 -- register tables
from app.database import Base, SessionLocal, engine
from app.main import app


@pytest.fixture(scope="session", autouse=True)
def setup_schema():
    # Safety net: never run the destructive truncate on a real database.
    if not str(engine.url).endswith("_test"):
        raise RuntimeError(f"Tests must use a *_test database, got {engine.url}")
    Base.metadata.create_all(engine)
    yield


@pytest.fixture(autouse=True)
def clean_tables():
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE measurements, ingestions, datasets RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def session():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()
