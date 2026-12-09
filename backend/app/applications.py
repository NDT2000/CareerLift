"""Update local application tracking without modifying discovery source data."""

from datetime import date
from typing import Literal

import sqlalchemy as sa
from pydantic import BaseModel, Field
from sqlalchemy.engine import Connection, Engine

from app.jobs import history, jobs, now_stamp

Status = Literal[
    "New", "Shortlisted", "Resume Ready", "Applied", "Interviewing", "Rejected", "Offer", "Archived"
]


class ApplicationInput(BaseModel):
    status: Status
    notes: str = Field(max_length=10_000)
    application_deadline: date | None = None
    submitted_on: date | None = None
    referral_name: str = Field(default="", max_length=200)


def get_application(engine: Engine, job_id: int) -> dict | None:
    with engine.connect() as connection:
        connection.exec_driver_sql("BEGIN")
        return read_application(connection, job_id)


def update_application(engine: Engine, job_id: int, application: ApplicationInput) -> dict | None:
    with engine.begin() as connection:
        # Use the last committed status and submission date even during concurrent updates.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        current = connection.execute(
            sa.select(jobs.c.status, jobs.c.submitted_on, jobs.c.referral_name)
            .where(jobs.c.id == job_id)
        ).one_or_none()
        if current is None:
            return None
        submitted_on = current.submitted_on
        if application.status == "Applied" and submitted_on is None:
            submitted_on = application.submitted_on or date.today()
        referral = application.referral_name.strip()
        values = {
            "status": application.status,
            "notes": application.notes,
            "application_deadline": application.application_deadline,
            "submitted_on": submitted_on,
            "referral_name": referral,
        }
        if (current.status, current.submitted_on, current.referral_name) != (
            application.status, submitted_on, referral,
        ):
            # Shared tracking fields changed: stamp the edit and queue it for the sheet.
            values.update(tracking_updated_at=now_stamp(), sheet_push_pending=True)
        connection.execute(jobs.update().where(jobs.c.id == job_id).values(**values))
        if current.status != application.status:
            connection.execute(history.insert().values(
                job_id=job_id,
                previous_status=current.status,
                status=application.status,
                changed_at=now_stamp(),
            ))
        return read_application(connection, job_id)


def read_application(connection: Connection, job_id: int) -> dict | None:
    job = connection.execute(sa.select(jobs).where(jobs.c.id == job_id)).mappings().one_or_none()
    if job is None:
        return None
    changes = connection.execute(
        sa.select(history.c.id, history.c.previous_status, history.c.status, history.c.changed_at)
        .where(history.c.job_id == job_id)
        .order_by(history.c.id.desc())
    ).mappings()
    return {**job, "history": [dict(change) for change in changes]}
