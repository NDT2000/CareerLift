"""Normalize tabular Google Sheets values and store listings with their provenance."""

from dataclasses import dataclass
from datetime import date
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

TABS = {"Claude daily job search": "Claude", "ChatGPT daily job search": "ChatGPT"}
COLUMNS = set("""
    job_id region role_title role_category company city country work_mode experience_required
    salary_min salary_max currency salary_period sponsorship language_required tech_stack
    posted_date deadline verification fit_bucket fit_notes apply_url source first_seen last_checked
    is_open status my_notes fit_score requisition_id location_details application_details
    applied_date networking_follow_up risk_notes imported_on board_url
""".split())
LOCAL_FIELDS = {"status", "my_notes", "applied_date", "networking_follow_up"}

metadata = sa.MetaData()
jobs = sa.Table(
    "jobs", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("status", sa.Text, nullable=False, server_default="New"),
    sa.Column("notes", sa.Text, nullable=False, server_default=""),
    sa.Column("submitted_on", sa.Date),
    sa.Column("application_deadline", sa.Date),
)
sources = sa.Table(
    "job_sources", metadata,
    sa.Column("source", sa.Text, primary_key=True),
    sa.Column("row_key", sa.Text, primary_key=True),
    sa.Column("job_id", sa.ForeignKey("jobs.id"), nullable=False, index=True),
    sa.Column("company_key", sa.Text, nullable=False),
    sa.Column("requisition_id", sa.Text),
    sa.Column("apply_url", sa.Text, index=True),
    sa.Column("listing", sa.JSON, nullable=False),
    sa.Index("ix_job_sources_requisition", "company_key", "requisition_id"),
)


@dataclass(frozen=True)
class Listing:
    source: str
    row_key: str
    company_key: str
    requisition_id: str | None
    apply_url: str | None
    fields: dict


def normalize_url(value: str) -> str | None:
    if not value:
        return None
    try:
        url = urlsplit(value)
        if (
            url.scheme not in {"http", "https"} or not url.hostname
            or url.username is not None or any(ch.isspace() or ord(ch) < 32 for ch in value)
            or "\\" in value
        ):
            raise ValueError
        port = url.port
    except ValueError:
        raise ValueError("apply_url must be an HTTP or HTTPS URL") from None
    netloc = url.hostname.lower()
    if ":" in netloc:
        netloc = f"[{netloc}]"
    if port is not None and (url.scheme, port) not in {("http", 80), ("https", 443)}:
        netloc += f":{port}"
    query = urlencode(sorted(
        (key, item)
        for key, item in parse_qsl(url.query, keep_blank_values=True)
        if not key.lower().startswith("utm_")
    ))
    return urlunsplit((url.scheme, netloc, url.path or "/", query, url.fragment))


def parse_tab(tab: str, values: list[list]) -> tuple[list[tuple[int, Listing]], list[dict]]:
    source = TABS[tab]
    if not isinstance(values, list) or not values or not isinstance(values[0], list):
        raise ValueError("Expected a header row")
    headers = values[0]
    if (
        any(not isinstance(header, str) or header not in COLUMNS for header in headers)
        or len(set(headers)) != len(headers)
        or not {"role_title", "company"} <= set(headers)
    ):
        raise ValueError("Invalid, duplicate, or missing column headers")
    listings = []
    errors = []
    for number, row in enumerate(values[1:], start=2):
        try:
            if (
                not isinstance(row, list) or len(row) > len(headers)
                or any(cell is not None and type(cell) not in (str, int, float, bool) for cell in row)
            ):
                raise ValueError("Invalid row")
            fields = {
                key: str(value).strip()
                for key, value in zip(headers, row)
                if value is not None and str(value).strip()
            }
            if not fields:
                continue
            if not fields.get("role_title") or not fields.get("company"):
                raise ValueError("role_title and company are required")
            company = " ".join(fields["company"].casefold().split())
            requisition = fields.get("requisition_id")
            url = normalize_url(fields.get("apply_url", ""))
            if fields.get("job_id"):
                row_key = "id:" + fields["job_id"]
            elif url:
                row_key = "url:" + url
            elif requisition:
                row_key = f"req:{company}\x1f{requisition}"
            else:
                raise ValueError("A job_id, apply_url, or requisition_id is required")
            listing = {key: value for key, value in fields.items() if key not in LOCAL_FIELDS}
            listings.append((number, Listing(source, row_key, company, requisition, url, listing)))
        except ValueError as error:
            errors.append({"row": number, "error": str(error)})
    return listings, errors


def import_tab(engine: Engine, tab: str, values: list[list]) -> dict:
    return import_tabs(engine, {tab: values})[tab]


def import_tabs(engine: Engine, tabs: dict[str, list[list]]) -> dict:
    parsed = {tab: parse_tab(tab, values) for tab, values in tabs.items()}
    with engine.begin() as connection:
        # Serialize identity lookups and writes across concurrent SQLite imports.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        return {
            tab: store_listings(connection, listings, errors)
            for tab, (listings, errors) in parsed.items()
        }


def store_listings(connection: Connection, listings: list[tuple[int, Listing]], errors: list[dict]):
    added = matched = 0
    for number, listing in listings:
        key = sa.and_(
            sources.c.source == listing.source, sources.c.row_key == listing.row_key
        )
        identities = [key]
        if listing.apply_url:
            identities.append(sa.and_(
                sources.c.company_key == listing.company_key,
                sources.c.apply_url == listing.apply_url,
            ))
        if listing.requisition_id:
            identities.append(sa.and_(
                sources.c.company_key == listing.company_key,
                sources.c.requisition_id == listing.requisition_id,
            ))
        ids = set(connection.scalars(sa.select(sources.c.job_id).where(sa.or_(*identities))))
        if len(ids) > 1:
            errors.append({"row": number, "error": "Conflicting posting identifiers"})
            continue
        if ids:
            job_id = ids.pop()
            matched += 1
        else:
            job_id = connection.execute(jobs.insert()).inserted_primary_key[0]
            added += 1
        updates = {
            "job_id": job_id, "company_key": listing.company_key,
            "requisition_id": listing.requisition_id, "apply_url": listing.apply_url,
            "listing": listing.fields,
        }
        result = connection.execute(sources.update().where(key).values(**updates))
        if not result.rowcount:
            connection.execute(sources.insert().values(
                source=listing.source, row_key=listing.row_key, **updates
            ))
    return {"added": added, "matched": matched, "errors": sorted(errors, key=lambda e: e["row"])}


def list_jobs(engine: Engine) -> list[dict]:
    query = (
        sa.select(
            jobs.c.id, jobs.c.status, jobs.c.submitted_on, jobs.c.application_deadline,
            sources.c.source, sources.c.listing,
        )
        .join(sources, sources.c.job_id == jobs.c.id)
        .order_by(jobs.c.id.desc(), sources.c.source, sources.c.row_key)
    )
    records = {}
    with engine.connect() as connection:
        for row in connection.execute(query):
            if row.id not in records:
                records[row.id] = {
                    "id": row.id,
                    "title": row.listing["role_title"],
                    "company": row.listing["company"],
                    "location": ", ".join(
                        row.listing[key] for key in ("city", "country") if row.listing.get(key)
                    ),
                    "status": row.status,
                    "submitted_on": row.submitted_on,
                    "sheet_deadline": None,
                    "application_deadline": row.application_deadline,
                    "apply_url": None,
                    "sources": set(),
                }
            job = records[row.id]
            job["sources"].add(row.source)
            deadline = sheet_deadline(row.listing.get("deadline", ""))
            if deadline is not None and (
                job["sheet_deadline"] is None or deadline < job["sheet_deadline"]
            ):
                job["sheet_deadline"] = deadline
            if not job["apply_url"]:
                # Imported URLs are validated first. Use the original URL for navigation.
                job["apply_url"] = row.listing.get("apply_url")
    return [{**job, "sources": sorted(job["sources"])} for job in records.values()]


def sheet_deadline(value: str) -> date | None:
    """Read unambiguous YYYY-MM-DD dates from formatted sheet cells."""
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value else None
