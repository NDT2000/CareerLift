"""Normalize tabular Google Sheets values and store listings with their provenance."""

import re
from dataclasses import dataclass
from datetime import date
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import sqlalchemy as sa
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.engine import Connection, Engine

CAREER_OPS = "Career Ops"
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

match_reviews = sa.Table(
    "match_reviews", metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("source", sa.Text, nullable=False),
    sa.Column("row_key", sa.Text, nullable=False),
    sa.Column("listing", sa.JSON, nullable=False),
    sa.Column("candidate_ids", sa.JSON, nullable=False),
    sa.UniqueConstraint("source", "row_key"),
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



def direct_posting_url(url: str) -> bool:
    location = urlsplit(url)
    if any(
        key.lower() in {"gh_jid", "jobid", "job_id", "posting_id", "requisition_id"} and value
        for key, value in parse_qsl(location.query)
    ):
        return True
    parts = location.path.strip("/").lower().split("/")
    host = location.hostname or ""
    if host.endswith((".greenhouse.io", ".lever.co", ".ashbyhq.com")) and len(parts) < 2:
        return False
    return bool(parts[-1]) and parts[-1] not in {
        "board", "boards", "jobs", "careers", "positions", "openings", "search", "listings",
    }


def prepare_listing(source: str, fields: dict) -> Listing:
    if not fields.get("role_title") or not fields.get("company"):
        raise ValueError("role_title and company are required")
    company = " ".join(fields["company"].casefold().split())
    requisition = fields.get("requisition_id")
    url = normalize_url(fields.get("apply_url", ""))
    if fields.get("job_id"):
        row_key = "id:" + fields["job_id"]
    elif url and (direct_posting_url(url) or (source != CAREER_OPS and not requisition)):
        row_key = "url:" + url
    elif requisition:
        row_key = f"req:{company}\x1f{requisition}"
    else:
        raise ValueError("A job_id, direct apply_url, or requisition_id is required")
    listing = {key: value for key, value in fields.items() if key not in LOCAL_FIELDS}
    return Listing(source, row_key, company, requisition, url, listing)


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
            if fields:
                listings.append((number, prepare_listing(source, fields)))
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



def listing_key(table: sa.Table, listing: Listing):
    return sa.and_(table.c.source == listing.source, table.c.row_key == listing.row_key)


def candidate_location(fields: dict) -> str:
    value = fields.get("city") or fields.get("location_details", "").split(",", 1)[0]
    return match_words(value)


def match_words(value: str) -> str:
    return " ".join(re.findall(r"\w+", value.casefold()))


def conflicting_requisitions(stored_id: str | None, listing: Listing) -> bool:
    return bool(stored_id and listing.requisition_id and stored_id != listing.requisition_id)


def possible_matches(connection: Connection, listing: Listing) -> list[int]:
    other_source = (
        sources.c.source.in_(tuple(TABS.values()))
        if listing.source == CAREER_OPS else sources.c.source == CAREER_OPS
    )
    rows = connection.execute(sa.select(
        sources.c.job_id, sources.c.listing, sources.c.requisition_id,
    ).where(sources.c.company_key == listing.company_key, other_source))
    title = match_words(listing.fields["role_title"])
    city = candidate_location(listing.fields)
    country = match_words(listing.fields.get("country", ""))
    candidates = set()
    for row in rows:
        if conflicting_requisitions(row.requisition_id, listing):
            continue
        other_city = candidate_location(row.listing)
        other_country = match_words(row.listing.get("country", ""))
        if (
            match_words(row.listing["role_title"]) == title
            and (not city or not other_city or city == other_city)
            and (not country or not other_country or country == other_country)
        ):
            candidates.add(row.job_id)
    return sorted(candidates)


def strong_matches(connection: Connection, listing: Listing) -> set[int]:
    identities = [listing_key(sources, listing)]
    if listing.apply_url and direct_posting_url(listing.apply_url):
        same_url = sources.c.apply_url == listing.apply_url
        if listing.requisition_id:
            same_url = sa.and_(same_url, sa.or_(
                sources.c.company_key != listing.company_key,
                sources.c.requisition_id.is_(None),
                sources.c.requisition_id == listing.requisition_id,
            ))
        identities.append(same_url)
    if listing.requisition_id:
        identities.append(sa.and_(
            sources.c.company_key == listing.company_key,
            sources.c.requisition_id == listing.requisition_id,
        ))
    return set(connection.scalars(sa.select(sources.c.job_id).where(sa.or_(*identities))))


def save_listing(connection: Connection, listing: Listing, job_id: int | None = None) -> int:
    if job_id is None:
        job_id = connection.execute(jobs.insert()).inserted_primary_key[0]
    values = {
        "job_id": job_id,
        "company_key": listing.company_key,
        "requisition_id": listing.requisition_id,
        "apply_url": listing.apply_url,
        "listing": listing.fields,
    }
    statement = insert(sources).values(source=listing.source, row_key=listing.row_key, **values)
    connection.execute(statement.on_conflict_do_update(
        index_elements=[sources.c.source, sources.c.row_key], set_=values,
    ))
    connection.execute(match_reviews.delete().where(listing_key(match_reviews, listing)))
    return job_id


def store_listings(connection: Connection, listings: list[tuple[int, Listing]], errors: list[dict]):
    added = matched = review = 0
    for number, listing in listings:
        ids = strong_matches(connection, listing)
        if len(ids) > 1:
            errors.append({"row": number, "error": "Conflicting posting identifiers"})
            continue
        if ids:
            save_listing(connection, listing, ids.pop())
            matched += 1
            continue
        candidates = possible_matches(connection, listing)
        if candidates:
            values = {"listing": listing.fields, "candidate_ids": candidates}
            statement = insert(match_reviews).values(
                source=listing.source, row_key=listing.row_key, **values,
            )
            connection.execute(statement.on_conflict_do_update(
                index_elements=[match_reviews.c.source, match_reviews.c.row_key], set_=values,
            ))
            review += 1
        else:
            save_listing(connection, listing)
            added += 1
    report = {"added": added, "matched": matched, "errors": sorted(errors, key=lambda e: e["row"])}
    if review:
        report["review"] = review
    return report


def list_jobs(engine: Engine, ids: set[int] | None = None) -> list[dict]:
    query = (
        sa.select(
            jobs.c.id, jobs.c.status, jobs.c.submitted_on, jobs.c.application_deadline,
            sources.c.source, sources.c.listing,
        )
        .join(sources, sources.c.job_id == jobs.c.id)
        .order_by(
            jobs.c.id.desc(), sa.case((sources.c.source == CAREER_OPS, 1), else_=0),
            sources.c.source, sources.c.row_key,
        )
    )
    if ids is not None:
        query = query.where(jobs.c.id.in_(ids))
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
                    ) or row.listing.get("location_details", ""),
                    "country": row.listing.get("country", ""),
                    "status": row.status,
                    "submitted_on": row.submitted_on,
                    "sheet_deadline": None,
                    "source_deadline": None,
                    "application_deadline": row.application_deadline,
                    "apply_url": None,
                    "sources": set(),
                }
            job = records[row.id]
            job["sources"].add(row.source)
            if not job["country"]:
                job["country"] = row.listing.get("country", "")
            deadline = sheet_deadline(row.listing.get("deadline", ""))
            if deadline is not None:
                deadline_keys = ("source_deadline",)
                if row.source in TABS.values():
                    deadline_keys += ("sheet_deadline",)
                for key in deadline_keys:
                    if job[key] is None or deadline < job[key]:
                        job[key] = deadline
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
