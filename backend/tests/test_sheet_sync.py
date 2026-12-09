import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app import google_sheets
from app.config import CHECKOUT, Settings
from app.db import database_engine
from app.jobs import TABS, history, import_tab, jobs
from app.main import create_app

ORIGIN = "http://127.0.0.1:8000"
CLAUDE, CHATGPT = TABS
HEADERS = [
    "job_id", "role_title", "company", "country", "apply_url",
    "status", "applied_date", "referral_name", "last_updated",
]


def synthetic_rows(**overrides):
    row = {
        "job_id": "demo-1", "role_title": "Engineer", "company": "Example", "country": "Canada",
        "apply_url": "https://jobs.example/posting/1", "status": "New", "applied_date": "",
        "referral_name": "", "last_updated": "",
    } | overrides
    return [HEADERS, ["demo-0", "Analyst", "Other Co", "", "", "", "", "", ""], [row[h] for h in HEADERS]]


@pytest.fixture
def engine(tmp_path, monkeypatch):
    path = tmp_path / "jobs.sqlite3"
    monkeypatch.setenv("CAREERLIFT_DATABASE_PATH", str(path))
    command.upgrade(Config(str(CHECKOUT / "backend" / "alembic.ini")), "head")
    engine = database_engine(path)
    yield engine
    engine.dispose()


def tracking(engine):
    with engine.connect() as connection:
        return connection.execute(sa.select(
            jobs.c.status, jobs.c.submitted_on, jobs.c.referral_name,
            jobs.c.tracking_updated_at, jobs.c.sheet_push_pending,
        ).where(jobs.c.id == 2)).one()


def test_most_recent_edit_wins(engine):
    import_tab(engine, CLAUDE, synthetic_rows(status="Shortlisted", referral_name="Sam"))
    assert tracking(engine)[:3] == ("Shortlisted", None, "Sam")

    with engine.begin() as connection:
        connection.execute(jobs.update().where(jobs.c.id == 2).values(
            status="Applied", tracking_updated_at="2026-12-08T10:00:00+00:00",
        ))
    # An older sheet edit loses and queues the job so the sheet gets corrected.
    import_tab(engine, CLAUDE, synthetic_rows(status="Rejected", last_updated="2026-12-08T09:00:00Z"))
    assert tracking(engine)[0] == "Applied"
    assert tracking(engine)[4] is True

    # A newer sheet edit wins, including the applied date and referral.
    import_tab(engine, CLAUDE, synthetic_rows(
        status="Interviewing", applied_date="2026-12-05", referral_name="Alex",
        last_updated="2026-12-08T11:30:00.000Z",
    ))
    status, submitted, referral, stamp, pending = tracking(engine)
    assert (status, submitted.isoformat(), referral, pending) == ("Interviewing", "2026-12-05", "Alex", False)
    assert stamp == "2026-12-08T11:30:00+00:00"
    with engine.connect() as connection:
        changes = connection.execute(
            sa.select(history.c.previous_status, history.c.status).order_by(history.c.id)
        ).all()
    assert changes[-1] == ("Applied", "Interviewing")

    # Unknown status words are ignored rather than imported.
    import_tab(engine, CLAUDE, synthetic_rows(status="Maybe", last_updated="2026-12-09T08:00:00Z"))
    assert tracking(engine)[0] == "Interviewing"


def connected(monkeypatch, scopes):
    monkeypatch.setattr(google_sheets.keyring, "get_password", lambda *_: json.dumps({
        "refresh_token": "fake-refresh-token", "client_id": "synthetic-client",
        "client_secret": "fake-client-secret", "scopes": scopes,
    }))
    transport = MagicMock()
    monkeypatch.setattr(google_sheets, "AuthorizedSession", transport)
    session = transport.return_value.__enter__.return_value
    read = session.get.return_value.__enter__.return_value
    read.status_code = 200
    write = session.post.return_value.__enter__.return_value
    write.status_code = 200
    return session, read


def test_saving_pushes_tracking_cells_to_linked_rows(engine, monkeypatch):
    session, read = connected(monkeypatch, [google_sheets.SCOPE])
    claude = synthetic_rows()
    chatgpt = [HEADERS[:5], claude[2][:5]]
    import_tab(engine, CLAUDE, claude)
    with pytest.raises(google_sheets.SheetsError, match="Add the status, applied_date"):
        google_sheets.sheet_rows(CHATGPT, chatgpt)

    tabs = json.dumps({"valueRanges": [{"values": claude}, {"values": [HEADERS]}]}).encode()
    read.iter_content.side_effect = lambda **_: iter([tabs])
    settings = Settings(google_spreadsheet_id="synthetic_id")
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        saved = client.put("/api/jobs/2/application", headers={"Origin": ORIGIN}, json={
            "status": "Applied", "notes": "Local only", "submitted_on": "2026-12-07",
            "referral_name": "  Priya  ",
        }).json()
    assert saved["sheet_message"] == "Saved and updated in Google Sheets."
    assert saved["referral_name"] == "Priya"
    assert saved["sheet_push_pending"] is False

    url = session.post.call_args.args[0]
    body = session.post.call_args.kwargs["json"]
    assert url.endswith("/synthetic_id/values:batchUpdate")
    assert body["valueInputOption"] == "RAW"
    cells = {item["range"]: item["values"][0][0] for item in body["data"]}
    assert cells == {
        f"'{CLAUDE}'!F3": "Applied",
        f"'{CLAUDE}'!G3": "2026-12-07",
        f"'{CLAUDE}'!H3": "Priya",
        f"'{CLAUDE}'!I3": saved["tracking_updated_at"],
    }


def test_read_only_connection_keeps_edits_queued(engine, monkeypatch):
    connected(monkeypatch, [google_sheets.READ_SCOPE])
    import_tab(engine, CLAUDE, synthetic_rows())
    settings = Settings(google_spreadsheet_id="synthetic_id")
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        saved = client.put("/api/jobs/2/application", headers={"Origin": ORIGIN}, json={
            "status": "Shortlisted", "notes": "",
        }).json()
    assert "Rerun the connection command" in saved["sheet_message"]
    assert saved["sheet_push_pending"] is True


def test_daily_sync_runs_once_after_the_configured_time(engine):
    morning = datetime(2026, 12, 8, 8, 59).astimezone()
    assert not google_sheets.daily_sync_due(engine, "09:00", morning)
    later = morning + timedelta(minutes=2)
    assert google_sheets.daily_sync_due(engine, "09:00", later)
    google_sheets.record_sync(engine)
    assert not google_sheets.daily_sync_due(engine, "09:00", datetime.now().astimezone())
    assert google_sheets.daily_sync_due(
        engine, "00:00", datetime.now().astimezone() + timedelta(days=1)
    )
