import json
from pathlib import Path
from subprocess import CompletedProcess

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app import career_ops
from app.config import CHECKOUT, Settings
from app.db import database_engine
from app.jobs import TABS, import_tab
from app.main import create_app

ORIGIN = "http://127.0.0.1:8000"
HEADERS = ["job_id", "role_title", "company", "city", "apply_url", "requisition_id"]
SHEET = next(iter(TABS))


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("CAREERLIFT_DATABASE_PATH", str(tmp_path / "jobs.sqlite3"))
    command.upgrade(Config(str(CHECKOUT / "backend" / "alembic.ini")), "head")
    script = tmp_path / "scan.mjs"
    script.touch()
    portals = tmp_path / "portals.yml"
    portals.write_text("job_boards: []", encoding="utf-8")
    return Settings(career_ops_checkout=tmp_path, career_ops_portals=portals)


def posting(title, url, requisition=None):
    return {
        "role_title": title, "company": "Example", "location_details": "Toronto, ON",
        "apply_url": url, **({"requisition_id": requisition} if requisition else {}),
    }


def test_scan_links_exact_url_and_reviews_weak_matches(setup, monkeypatch):
    direct = "https://jobs.example/one"
    sheet_rows = [
        HEADERS,
        ["1", "Platform Engineer", "Example", "Toronto", direct + "?utm_source=sheet", ""],
        ["2", "Data Engineer", "Example", "Toronto", "https://jobs.example/data", ""],
        ["3", "Security Engineer", "Example", "Toronto", "https://jobs.example/security", "old"],
        ["4", "Design Engineer", "Example", "Toronto", "https://jobs.example/design", ""],
    ]
    engine = database_engine(setup.database_path)
    try:
        import_tab(engine, SHEET, sheet_rows)
    finally:
        engine.dispose()
    rows = [
        (2, posting("Platform Engineer", direct)),
        (3, posting("Data Engineer", "https://other.example/data")),
        (4, posting("Security Engineer", "https://jobs.example/new-security", "new")),
        (5, posting("Design Engineer", "https://other.example/design")),
    ]
    monkeypatch.setattr(career_ops, "read_scan", lambda *_: (rows, 0))
    with TestClient(create_app(setup), base_url=ORIGIN) as client:
        write = {"Origin": ORIGIN}
        scan_path = "/api/career-ops/scan"
        assert client.post(scan_path).status_code == 403
        jobs = {job["title"]: job for job in client.get("/api/jobs").json()}
        application_url = f"/api/jobs/{jobs['Platform Engineer']['id']}/application"
        saved = client.put(application_url, headers=write, json={"status": "Applied", "notes": "Sent"})
        assert saved.status_code == 200

        scan = client.post(scan_path, headers=write)
        assert scan.status_code == 200
        assert scan.json() == {"added": 1, "matched": 1, "review": 2, "errors": [], "incomplete_boards": 0}
        board = client.get("/api/jobs").json()
        assert len(board) == 5
        combined = next(job for job in board if job["title"] == "Platform Engineer")
        assert combined["sources"] == ["Career Ops", "Claude"]
        assert combined["status"] == "Applied"
        assert saved.json().pop("sheet_message") == "Saved in CareerLift. Google Sheets is not connected."
        assert client.get(application_url).json() == {
            key: value for key, value in saved.json().items() if key != "sheet_message"
        }

        reviews = {review["title"]: review for review in client.get("/api/job-matches").json()}
        data = reviews["Data Engineer"]
        assert [job["id"] for job in data["candidates"]] == [jobs["Data Engineer"]["id"]]
        path = f"/api/job-matches/{data['id']}/resolve"
        assert client.post(path, headers=write, json={"job_id": 999}).status_code == 422
        assert client.post(path, headers=write, json={"job_id": jobs["Data Engineer"]["id"]}).status_code == 200
        design = reviews["Design Engineer"]
        separate = client.post(
            f"/api/job-matches/{design['id']}/resolve", headers=write, json={"job_id": None}
        )
        assert separate.status_code == 200
        assert separate.json()["job_id"] != jobs["Design Engineer"]["id"]

        repeat = client.post(scan_path, headers=write)
        assert repeat.json() == {"added": 0, "matched": 4, "errors": [], "incomplete_boards": 0}
        assert client.get("/api/job-matches").json() == []
        assert len(client.get("/api/jobs").json()) == 6


def test_sheet_import_can_queue_an_existing_career_ops_match(setup, monkeypatch):
    rows = [(2, posting("Software Engineer", "https://ops.example/first"))]
    monkeypatch.setattr(career_ops, "read_scan", lambda *_: (rows, 0))
    engine = database_engine(setup.database_path)
    try:
        career_ops.scan_and_import(engine, setup.career_ops_checkout, setup.career_ops_portals)
        report = import_tab(engine, SHEET, [
            HEADERS, ["sheet", "Software engineer", "Example", "Toronto", "https://sheet.example/one", ""],
        ])
        assert report == {"added": 0, "matched": 0, "review": 1, "errors": []}
    finally:
        engine.dispose()


def test_reads_pinned_scanner_receipt_and_isolates_child_environment(setup, monkeypatch):
    monkeypatch.setenv("UNRELATED_PRIVATE_SETTING", "fixture")
    url = "https://jobs.example/42"
    ledger = (
        "url\ttitle\tcompany\tstatus\tlocation\trequisition_id\tcloses_at\n"
        f"{url}\tDeveloper\tExample\tadded\tRemote\t42\t2026-12-15T00:00:00Z\n"
        "https://jobs.example/skipped\tSkipped\tExample\tskipped_title\tRemote\t99\t\n"
    )

    def scanner(args, *, cwd, env, stdout, **kwargs):
        assert args[0] == "node"
        assert args[-2:] == ["--json", "--quiet"]
        assert env["CAREER_OPS_ROOT"] == str(cwd)
        assert "UNRELATED_PRIVATE_SETTING" not in env
        assert Path(cwd, "portals.yml").is_file()
        Path(cwd, "data").mkdir()
        Path(cwd, "data", "scan-history.tsv").write_text(ledger, encoding="utf-8")
        stdout.write(json.dumps({
            "version": "careerops.scan.receipt@1", "added_urls": [url], "errors": [],
            "partial": [{"company": "Example"}],
        }).encode())
        return CompletedProcess(args, 0)

    monkeypatch.setattr(career_ops.subprocess, "run", scanner)
    rows, incomplete = career_ops.read_scan(setup.career_ops_checkout / "scan.mjs", setup.career_ops_portals)
    assert incomplete == 1
    assert rows == [(2, {
        "role_title": "Developer", "company": "Example", "apply_url": url,
        "location_details": "Remote", "requisition_id": "42", "deadline": "2026-12-15",
    })]


def test_matches_employer_requisition_even_when_posting_urls_differ(setup, monkeypatch):
    engine = database_engine(setup.database_path)
    rows = [(2, posting("Engineer", "https://ats.example/engineer", "req-42"))]
    monkeypatch.setattr(career_ops, "read_scan", lambda *_: (rows, 0))
    try:
        import_tab(engine, SHEET, [
            HEADERS, ["1", "Engineer", "Example", "Toronto", "https://jobs.example/engineer", "req-42"],
        ])
        assert career_ops.scan_and_import(
            engine, setup.career_ops_checkout, setup.career_ops_portals,
        ) == {"added": 0, "matched": 1, "errors": [], "incomplete_boards": 0}
    finally:
        engine.dispose()
