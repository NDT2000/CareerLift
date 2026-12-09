"""Review borderline matches before a source row creates its own job."""

import sqlalchemy as sa
from pydantic import BaseModel, PositiveInt
from sqlalchemy.engine import Engine

from app.jobs import jobs, list_jobs, match_reviews, prepare_listing, save_listing


class MatchDecision(BaseModel):
    job_id: PositiveInt | None


def list_match_reviews(engine: Engine) -> list[dict]:
    with engine.connect() as connection:
        reviews = connection.execute(
            sa.select(match_reviews).order_by(match_reviews.c.id)
        ).mappings().all()
    if not reviews:
        return []
    ids = {job_id for review in reviews for job_id in review["candidate_ids"]}
    candidates = {job["id"]: job for job in list_jobs(engine, ids)}
    return [{
        "id": review["id"],
        "source": review["source"],
        "title": review["listing"]["role_title"],
        "company": review["listing"]["company"],
        "location": review["listing"].get("location_details") or review["listing"].get("city", ""),
        "apply_url": review["listing"].get("apply_url"),
        "candidates": [
            candidates[job_id] for job_id in review["candidate_ids"] if job_id in candidates
        ],
    } for review in reviews]


def resolve_match_review(engine: Engine, review_id: int, job_id: int | None) -> int | None:
    with engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        review = connection.execute(
            sa.select(match_reviews).where(match_reviews.c.id == review_id)
        ).mappings().one_or_none()
        if review is None:
            return None
        if job_id is not None and (
            job_id not in review["candidate_ids"]
            or connection.scalar(sa.select(jobs.c.id).where(jobs.c.id == job_id)) is None
        ):
            raise ValueError("Choose a suggested job or keep this posting separate.")
        listing = prepare_listing(review["source"], review["listing"])
        return save_listing(connection, listing, job_id)
