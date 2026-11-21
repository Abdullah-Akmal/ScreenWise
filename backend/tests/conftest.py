"""Test setup: a separate database, eager Celery, and fakes for AI, calendar, email and storage."""

import os
import tempfile
import uuid

_main_url = os.environ.get("DATABASE_URL", "postgresql+psycopg://screenwise:screenwise@localhost:5432/screenwise")
_test_url = _main_url.rsplit("/", 1)[0] + "/screenwise_test"
os.environ.update(
    DATABASE_URL=_test_url,
    CELERY_EAGER="true",
    STORAGE_BACKEND="local",
    LOCAL_STORAGE_DIR=tempfile.mkdtemp(prefix="sw-test-"),
    EMAIL_BACKEND="memory",
    LLM_PROVIDER="fake",
    CALENDAR_PROVIDER="fake",
    RATE_LIMIT_ENABLED="false",
)

import pytest  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402


def _ensure_database() -> None:
    admin = create_engine(_main_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        if not conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = 'screenwise_test'")):
            conn.execute(text("CREATE DATABASE screenwise_test"))
    admin.dispose()


@pytest.fixture(scope="session", autouse=True)
def database():
    _ensure_database()
    from app import models  # noqa: F401
    from app.db import Base, engine

    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS btree_gist"))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_tables(database):
    """Each test starts from an empty database."""
    from app.db import Base, engine

    names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {names} CASCADE"))


@pytest.fixture
def db():
    from app.db import SessionLocal

    with SessionLocal() as session:
        yield session


def make_client(org_name: str = "Acme"):
    """A signed-in client for a brand-new organization."""
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    email = f"admin-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/auth/signup", json={"org_name": org_name, "name": "Admin", "email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    client.user = r.json()["user"]
    client.email = email
    return client


@pytest.fixture
def client():
    return make_client()


@pytest.fixture
def outbox():
    from app.services import email

    email.OUTBOX.clear()
    return email.OUTBOX
