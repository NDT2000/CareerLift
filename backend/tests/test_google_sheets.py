import json
from unittest.mock import MagicMock

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app import google_sheets
from app.config import CHECKOUT, Settings
from app.db import database_engine
from app.jobs import TABS, jobs, sources
from app.main import create_app

ORIGIN = "http://127.0.0.1:8000"
HEADERS = ["job_id", "role_title", "company", "apply_url", "deadline"]


def test_sync_requires_same_origin_and_local_setup(tmp_path):
    settings = Settings(database_path=tmp_path / "jobs.sqlite3", google_spreadsheet_id=None)
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        path = "/api/google-sheets/sync"
        assert client.post(path, headers={"Origin": "https://elsewhere.example"}).status_code == 403
        assert client.post(path, headers={"Origin": ORIGIN}).status_code == 503


def test_sync_reads_both_tabs_and_rejects_invalid_headers_before_import(tmp_path, monkeypatch):
    db_path = tmp_path / "jobs.sqlite3"
    monkeypatch.setenv("CAREERLIFT_DATABASE_PATH", str(db_path))
    command.upgrade(Config(str(CHECKOUT / "backend" / "alembic.ini")), "head")
    settings = Settings(google_spreadsheet_id="synthetic_id")
    monkeypatch.setattr(google_sheets.keyring, "get_password", lambda *_: json.dumps({
        "refresh_token": "fake-refresh-token",
        "client_id": "synthetic-client",
        "client_secret": "fake-client-secret",
    }))

    transport = MagicMock()
    monkeypatch.setattr(google_sheets, "AuthorizedSession", transport)
    session = transport.return_value.__enter__.return_value
    response = session.get.return_value.__enter__.return_value
    response.status_code = 200
    url = "https://jobs.example/posting/42"
    claude = [HEADERS, ["claude-1", "Engineer", "Example", url, "2026-12-07"]]
    chatgpt = [HEADERS, ["chatgpt-9", "Engineer", "Example", url, "2026-12-08"]]
    valid_tabs = json.dumps({"valueRanges": [{"values": claude}, {"values": chatgpt}]}).encode()
    response.iter_content.side_effect = [
        [json.dumps({"valueRanges": [{"values": claude}, {"values": [["bad header"]]}]}).encode()],
        [valid_tabs],
        [valid_tabs],
    ]
    engine = database_engine(db_path)
    try:
        with TestClient(create_app(settings), base_url=ORIGIN) as client:
            path = "/api/google-sheets/sync"
            assert client.post(path, headers={"Origin": ORIGIN}).status_code == 422
            with engine.connect() as connection:
                assert connection.scalar(sa.select(sa.func.count()).select_from(jobs)) == 0
            synced = client.post(path, headers={"Origin": ORIGIN})
            assert synced.status_code == 200
            first, second = TABS
            assert synced.json()[first]["added"] == 1
            assert synced.json()[second]["matched"] == 1
            assert session.get.call_args.args[0].endswith("/synthetic_id/values:batchGet")
            assert session.get.call_args.kwargs["params"]["ranges"] == [
                f"'{first}'!A:AK", f"'{second}'!A:AK"
            ]
            assert transport.call_args.args[0].scopes == [google_sheets.SCOPE]
            board = client.get("/api/jobs").json()
            assert len(board) == 1
            assert board[0]["title"] == "Engineer"
            assert board[0]["apply_url"] == url
            assert board[0]["sources"] == ["ChatGPT", "Claude"]
            assert board[0]["sheet_deadline"] == "2026-12-07"
            application_url = f"/api/jobs/{board[0]['id']}/application"
            assert client.put(application_url, json={"status": "Applied", "notes": "Sent"}).status_code == 403
            change = client.put(
                application_url,
                headers={"Origin": ORIGIN},
                json={
                    "status": "Applied", "notes": "Sent", "submitted_on": "2026-11-28",
                    "application_deadline": "2026-12-09",
                },
            )
            assert change.status_code == 200
            repeater = client.post(path, headers={"Origin": ORIGIN})
            assert repeater.status_code == 200
            assert repeater.json()[first]["matched"] == repeater.json()[second]["matched"] == 1
            assert client.get(application_url).json() == change.json()
            with engine.connect() as connection:
                assert connection.scalar(sa.select(sa.func.count()).select_from(jobs)) == 1
                assert set(connection.scalars(sa.select(sources.c.source))) == {"Claude", "ChatGPT"}
        with TestClient(create_app(settings), base_url=ORIGIN) as restarted:
            application = restarted.get(application_url).json()
            assert application["status"] == "Applied"
            assert application["notes"] == "Sent"
            assert application["submitted_on"] == "2026-11-28"
            assert application["application_deadline"] == "2026-12-09"
            updated = restarted.put(
                application_url,
                headers={"Origin": ORIGIN},
                json={"status": "Interviewing", "notes": "Screen booked"},
            ).json()
            assert updated["submitted_on"] == "2026-11-28"
            assert [(entry["previous_status"], entry["status"]) for entry in updated["history"]] == [
                ("Applied", "Interviewing"), ("New", "Applied"),
            ]
            repeated = restarted.put(
                application_url,
                headers={"Origin": ORIGIN},
                json={"status": "Interviewing", "notes": "Screen booked"},
            )
            assert repeated.json() == updated
    finally:
        engine.dispose()
