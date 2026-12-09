import sqlite3

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.config import CHECKOUT, Settings
from app.db import database_engine
from app.main import create_app


@pytest.fixture
def settings(tmp_path, monkeypatch):
    path = tmp_path / "data" / "foundation.sqlite3"
    monkeypatch.setenv("CAREERLIFT_DATABASE_PATH", str(path))
    return Settings()


def test_startup_after_repeatable_migration(settings):
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8000") as client:
        assert client.get("/api/health").status_code == 503
        assert not settings.database_path.exists()

        config = Config(str(CHECKOUT / "backend" / "alembic.ini"))
        command.upgrade(config, "head")
        command.upgrade(config, "head")

        assert client.get("/api/health").json() == {"status": "ok"}
        with sqlite3.connect(settings.database_path) as connection:
            assert connection.execute("SELECT version_num FROM alembic_version").fetchall() == [
                ("0006",)
            ]


def test_host_and_origin_checks(settings):
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8000") as client:
        assert client.get("/api/health", headers={"Host": "other.example"}).status_code == 400
        for origin in ("https://other.example", "http://127.0.0.1:9000", "null"):
            assert client.post("/api/health", headers={"Origin": origin}).status_code == 403
        assert client.post("/api/health").status_code == 403
        response = client.post("/api/health", headers={"Origin": "http://127.0.0.1:8000"})
        assert response.status_code == 405


def test_database_path_cannot_be_inside_repository():
    with pytest.raises(ValidationError, match="outside the CareerLift checkout"):
        Settings(database_path=CHECKOUT / "data" / "test.sqlite3")


def test_sqlite_enforces_foreign_keys(settings):
    settings.database_path.parent.mkdir()
    engine = database_engine(settings.database_path)
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE parent (id INTEGER PRIMARY KEY)"))
            connection.execute(
                text("CREATE TABLE child (parent_id INTEGER REFERENCES parent(id))")
            )
            with pytest.raises(IntegrityError):
                connection.execute(text("INSERT INTO child VALUES (1)"))
    finally:
        engine.dispose()


def test_workspace_home_persists_records_locally(settings):
    command.upgrade(Config(str(CHECKOUT / "backend" / "alembic.ini")), "head")
    origin = "http://127.0.0.1:8000"
    with TestClient(create_app(settings), base_url=origin) as client:
        assert client.get("/api/workspaces").json() == []
        body = {"name": "  Backend roles  ", "description": "Practice interview skills"}
        assert client.post("/api/workspaces", json=body).status_code == 403
        created = client.post("/api/workspaces", json=body, headers={"Origin": origin})
        assert created.status_code == 201
        assert created.json()["name"] == "Backend roles"

    with TestClient(create_app(settings), base_url=origin) as client:
        assert client.get("/api/workspaces").json() == [created.json()]


def test_application_migration_preserves_a_legacy_job(settings):
    config = Config(str(CHECKOUT / "backend" / "alembic.ini"))
    command.upgrade(config, "0003")
    with sqlite3.connect(settings.database_path) as connection:
        connection.execute(
            "INSERT INTO jobs (id, status, notes) VALUES (1, 'Shortlisted', 'Existing note')"
        )
    command.upgrade(config, "head")

    origin = "http://127.0.0.1:8000"
    with TestClient(create_app(settings), base_url=origin) as client:
        assert client.get("/api/jobs/1/application").json() == {
            "id": 1, "status": "Shortlisted", "notes": "Existing note",
            "submitted_on": None, "application_deadline": None, "history": [],
            "referral_name": "", "tracking_updated_at": None, "sheet_push_pending": False,
        }
        assert client.get("/api/jobs/2/application").status_code == 404
        assert client.put(
            "/api/jobs/1/application", headers={"Origin": origin},
            json={"status": "Unknown", "notes": ""},
        ).status_code == 422
