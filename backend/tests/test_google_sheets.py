import json
import sys
from unittest.mock import MagicMock

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app import connect_google, google_sheets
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
                f"'{first}'!A:AZ", f"'{second}'!A:AZ"
            ]
            # A connection saved before write access keeps pulling with its read-only scope.
            assert transport.call_args.args[0].scopes == [google_sheets.READ_SCOPE]
            board = client.get("/api/jobs").json()
            assert len(board) == 1
            assert board[0]["title"] == "Engineer"
            assert board[0]["apply_url"] == url
            assert board[0]["sources"] == ["ChatGPT", "Claude"]
            assert board[0]["sheet_deadline"] == "2026-12-07"
            assert board[0]["country"] == ""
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
            assert "not update it" in change.json().pop("sheet_message")
            assert client.get(application_url).json() == {
                key: value for key, value in change.json().items() if key != "sheet_message"
            }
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


@pytest.mark.parametrize(
    ("status", "error_code", "expected"),
    [
        (403, {"details": [{"reason": "SERVICE_DISABLED"}]}, "Enable the Google Sheets API"),
        (403, {"errors": [{"reason": "accessNotConfigured"}]}, "Enable the Google Sheets API"),
        (403, {"details": [{"reason": "ACCESS_TOKEN_SCOPE_INSUFFICIENT"}]}, "Google Sheets access is missing"),
        (403, {}, "Google denied access to Job Search (403)"),
        (404, {}, "Check the spreadsheet ID"),
        (400, {}, "Check that Job Search is a Google Sheets file"),
    ],
)
def test_sync_explains_google_failures_without_exposing_provider_details(
    tmp_path, monkeypatch, status, error_code, expected,
):
    settings = Settings(database_path=tmp_path / "jobs.sqlite3", google_spreadsheet_id="example_id")
    monkeypatch.setattr(google_sheets.keyring, "get_password", lambda *_: json.dumps({
        "refresh_token": "fixture", "client_id": "fixture", "client_secret": "fixture",
    }))
    transport = MagicMock()
    monkeypatch.setattr(google_sheets, "AuthorizedSession", transport)
    session = transport.return_value.__enter__.return_value
    response = session.get.return_value.__enter__.return_value
    response.status_code = status
    response.iter_content.return_value = [
        json.dumps({"error": {"message": "private provider details", **error_code}}).encode()
    ]

    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        result = client.post("/api/google-sheets/sync", headers={"Origin": ORIGIN})
    assert result.status_code == 502
    assert expected in result.json()["detail"]
    assert "private provider details" not in result.text
    assert not settings.database_path.exists()


def test_connect_checks_access_after_saving_authorization(tmp_path, monkeypatch, capsys):
    client_json = tmp_path / "client.json"
    client_json.write_text(json.dumps({"installed": {
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
    }}))
    monkeypatch.setenv("CAREERLIFT_GOOGLE_SPREADSHEET_ID", "example_id")
    monkeypatch.setattr(sys, "argv", ["connect_google", str(client_json)])
    flow = MagicMock()
    monkeypatch.setattr(connect_google.InstalledAppFlow, "from_client_config", lambda *_, **__: flow)
    monkeypatch.setattr(connect_google.keyring, "get_password", lambda *_: None)
    save = MagicMock()
    monkeypatch.setattr(connect_google.keyring, "set_password", save)

    def denied(spreadsheet_id, credentials):
        save.assert_called_once()
        assert spreadsheet_id == "example_id"
        assert credentials is flow.run_local_server.return_value
        raise google_sheets.SheetsError("Enable the Google Sheets API.")

    monkeypatch.setattr(connect_google, "fetch_tabs", denied)
    with pytest.raises(SystemExit) as error:
        connect_google.main()
    assert error.value.code == 2
    output = capsys.readouterr()
    assert "Authorization saved. Enable the Google Sheets API." in output.err
    assert "Google Sheets connected." not in output.out
