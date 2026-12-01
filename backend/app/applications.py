"""Update local application tracking without modifying discovery source data."""

from datetime import UTC, date, datetime
from typing import Literal

import sqlalchemy as sa
from pydantic import BaseModel, Field
from sqlalchemy.engine import Connection, Engine

from app.jobs import jobs, metadata

Status = Literal[
    "New", "Shortlisted", "Resume Ready", "Applied", "Interviewing", "Rejected", "Offer", "Archived"
]
history = sa.Table(
    "application_history", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("job_id", sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True),
    sa.Column("previous_status", sa.Text, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("changed_at", sa.Text, nullable=False),
)


class ApplicationInput(BaseModel):
    status: Status
    notes: str = Field(max_length=10_000)
    application_deadline: date | None = None
    submitted_on: date | None = None


def get_application(engine: Engine, job_id: int) -> dict | None:
    with engine.connect() as connection:
        connection.exec_driver_sql("BEGIN")
        return read_application(connection, job_id)


def update_application(engine: Engine, job_id: int, application: ApplicationInput) -> dict | None:
    with engine.begin() as connection:
        # Use the last committed status and submission date even during concurrent updates.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        current = connection.execute(
            sa.select(jobs.c.status, jobs.c.submitted_on).where(jobs.c.id == job_id)
        ).one_or_none()
        if current is None:
            return None
        submitted_on = current.submitted_on
        if application.status == "Applied" and submitted_on is None:
            submitted_on = application.submitted_on or date.today()
        connection.execute(jobs.update().where(jobs.c.id == job_id).values(
            status=application.status,
            notes=application.notes,
            application_deadline=application.application_deadline,
            submitted_on=submitted_on,
        ))
        if current.status != application.status:
            connection.execute(history.insert().values(
                job_id=job_id,
                previous_status=current.status,
                status=application.status,
                changed_at=datetime.now(UTC).isoformat(),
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
