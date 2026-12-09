import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from app.config import CHECKOUT
from app.db import database_engine
from app.jobs import import_tab, jobs, sources

CLAUDE = "Claude daily job search"
CHATGPT = "ChatGPT daily job search"
HEADERS = ["job_id", "role_title", "company", "apply_url", "status", "my_notes"]


def setup_engine(tmp_path, monkeypatch):
    path = tmp_path / "jobs.sqlite3"
    monkeypatch.setenv("CAREERLIFT_DATABASE_PATH", str(path))
    command.upgrade(Config(str(CHECKOUT / "backend" / "alembic.ini")), "head")
    return database_engine(path)


def test_overlap_and_repeat_merge_tracking_by_most_recent_edit(tmp_path, monkeypatch):
    engine = setup_engine(tmp_path, monkeypatch)
    url = "https://jobs.example/posting?job=42"
    claude = [HEADERS, ["1", "Engineer", "Example", url + "&utm_source=claude", "Applied"]]
    chatgpt = [HEADERS, ["2", "Software Engineer", "example", url, "Offer", "Sheet note"]]
    assert import_tab(engine, CLAUDE, claude) == {"added": 1, "matched": 0, "errors": []}
    assert import_tab(engine, CHATGPT, chatgpt) == {"added": 0, "matched": 1, "errors": []}
    with engine.begin() as connection:
        # Never edited in CareerLift, so the sheet's status is adopted; the later tab wins.
        assert connection.execute(sa.select(jobs.c.status)).scalar_one() == "Offer"
        connection.execute(jobs.update().values(
            status="Shortlisted", notes="Local note", tracking_updated_at="2026-12-01T10:00:00+00:00",
        ))
    assert import_tab(engine, CLAUDE, claude)["matched"] == 1
    assert import_tab(engine, CHATGPT, chatgpt)["matched"] == 1
    with engine.connect() as connection:
        # The local edit is newer than the unstamped sheet rows, so it stays and is queued for the sheet.
        assert connection.execute(
            sa.select(jobs.c.status, jobs.c.notes, jobs.c.sheet_push_pending)
        ).one() == ("Shortlisted", "Local note", True)
        records = connection.execute(sa.select(sources)).mappings().all()
        assert {row["source"] for row in records} == {"Claude", "ChatGPT"}
        assert len(records) == 2
        assert all(not {"status", "my_notes"} & row["listing"].keys() for row in records)
    engine.dispose()


def test_source_ids_are_scoped_and_bad_rows_reported(tmp_path, monkeypatch):
    engine = setup_engine(tmp_path, monkeypatch)
    assert import_tab(engine, CLAUDE, [HEADERS, ["1", "Engineer", "Example"]])["added"] == 1
    report = import_tab(engine, CHATGPT, [
        HEADERS + ["requisition_id", "fit_score"],
        ["1", "Engineer", "Example", "", "", "", "abc", 85],
        [],
        ["2", "Engineer", "Example", "javascript:alert(1)"],
    ])
    assert report == {
        "added": 1, "matched": 0,
        "errors": [{"row": 4, "error": "apply_url must be an HTTP or HTTPS URL"}],
    }
    assert import_tab(engine, CLAUDE, [
        HEADERS + ["requisition_id"], ["3", "Engineer", "EXAMPLE", "", "", "", "abc"],
    ])["matched"] == 1
    engine.dispose()
