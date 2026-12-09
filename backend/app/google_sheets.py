"""Sync the two Job Search tabs both ways using desktop OAuth credentials."""

import json
from datetime import datetime

import keyring
import sqlalchemy as sa
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.credentials import Credentials
from keyring.errors import KeyringError
from requests import Response
from requests.exceptions import RequestException
from sqlalchemy.engine import Engine

from app.jobs import TABS, app_state, import_tabs, jobs, prepare_listing, sources

READ_SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"
# Reading and writing: CareerLift writes status, applied_date, referral_name, and last_updated.
SCOPE = "https://www.googleapis.com/auth/spreadsheets"
WRITE_COLUMNS = ("status", "applied_date", "referral_name", "last_updated")
LAST_SYNC_KEY = "google_sheets_last_sync"
KEYRING_SERVICE = "CareerLift Google Sheets"
MAX_RESPONSE_BYTES = 10_000_000
MAX_ERROR_BYTES = 65_536


class SheetsError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def read_json(response: Response, limit: int) -> object:
    data = bytearray()
    for chunk in response.iter_content(chunk_size=65_536):
        data.extend(chunk)
        if len(data) > limit:
            raise SheetsError(f"The Google Sheets response exceeds {limit / 1_000_000:g} MB.")
    return json.loads(data)


def google_error_reasons(response: Response) -> set[str]:
    try:
        body = read_json(response, MAX_ERROR_BYTES)
    except (SheetsError, RequestException, ValueError, RecursionError):
        return set()
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return set()
    reasons = set()
    for key in ("details", "errors"):
        items = error.get(key)
        if isinstance(items, list):
            reasons.update(
                item["reason"] for item in items
                if isinstance(item, dict) and isinstance(item.get("reason"), str)
            )
    return reasons


def google_sheets_error(response: Response) -> SheetsError:
    status = response.status_code
    if status == 401:
        return SheetsError("Google authorization expired or was revoked. Reconnect Google Sheets.")
    if status == 403:
        reasons = google_error_reasons(response)
        if reasons & {"SERVICE_DISABLED", "accessNotConfigured"}:
            return SheetsError(
                "Enable the Google Sheets API in the Google Cloud project that created the "
                "Desktop OAuth client, then retry Sync Sheets."
            )
        if reasons & {"ACCESS_TOKEN_SCOPE_INSUFFICIENT", "insufficientPermissions"}:
            return SheetsError("Google Sheets access is missing. Reconnect Google Sheets.")
        if reasons & {"RATE_LIMIT_EXCEEDED", "rateLimitExceeded", "userRateLimitExceeded"}:
            return SheetsError("Google Sheets is rate limiting this app. Retry in a few minutes.")
        return SheetsError(
            "Google denied access to Job Search (403). Open the file with the same Google "
            "account used to authorize CareerLift and check that the Sheets API is enabled."
        )
    if status == 404:
        return SheetsError(
            "Google could not find Job Search (404). Check the spreadsheet ID and open the file "
            "with the Google account used to authorize CareerLift."
        )
    if status == 400:
        return SheetsError(
            "Google could not read the requested ranges (400). Check that Job Search is a Google "
            "Sheets file and that its tabs are named Claude daily job search and ChatGPT daily job search."
        )
    if status == 429:
        return SheetsError("Google Sheets is rate limiting this app. Retry in a few minutes.")
    return SheetsError(f"Google Sheets could not read the Job Search tabs (HTTP {status}).")


def fetch_tabs(spreadsheet_id: str, credentials: Credentials) -> dict[str, list[list]]:
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}/values:batchGet"
    params = {
        "ranges": [f"'{tab}'!A:AZ" for tab in TABS],
        "valueRenderOption": "FORMATTED_VALUE",
    }
    try:
        with AuthorizedSession(credentials, refresh_timeout=15) as session:
            with session.get(
                url, params=params, timeout=15, allow_redirects=False, stream=True
            ) as response:
                if not 200 <= response.status_code < 300:
                    raise google_sheets_error(response)
                result = read_json(response, MAX_RESPONSE_BYTES)
    except GoogleAuthError:
        raise SheetsError("Google authorization expired or failed. Reconnect Google Sheets.") from None
    except (RequestException, ValueError, RecursionError):
        raise SheetsError("Could not read the Google Sheets response. Try again.") from None

    ranges = result.get("valueRanges") if isinstance(result, dict) else None
    if not isinstance(ranges, list) or len(ranges) != len(TABS):
        raise SheetsError("Google returned an unexpected set of Job Search tabs.")
    return {
        tab: item.get("values", []) if isinstance(item, dict) else []
        for tab, item in zip(TABS, ranges, strict=True)
    }


def load_credentials(spreadsheet_id: str | None) -> Credentials:
    if not spreadsheet_id:
        raise SheetsError("Set CAREERLIFT_GOOGLE_SPREADSHEET_ID and connect Google Sheets.", 503)
    try:
        stored = keyring.get_password(KEYRING_SERVICE, spreadsheet_id)
    except KeyringError:
        raise SheetsError("The local credential store is unavailable.", 503) from None
    if not stored:
        raise SheetsError("Connect Google Sheets from the local setup command first.", 503)
    try:
        info = json.loads(stored)
        if not isinstance(info, dict):
            raise ValueError
        # Use the scopes saved at connection time. Older read-only connections can still pull.
        scopes = info.get("scopes") or [READ_SCOPE]
        return Credentials.from_authorized_user_info(info, scopes=scopes)
    except (TypeError, ValueError):
        raise SheetsError("The saved Google authorization is invalid. Reconnect Google Sheets.", 503) from None


def column_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def sheet_rows(tab: str, values: list[list]) -> tuple[dict[str, int], dict[str, str]]:
    """Map each row's identity key to its sheet row number, and each write column to its letter."""
    source = TABS[tab]
    headers = values[0] if values and isinstance(values[0], list) else []
    missing = [name for name in WRITE_COLUMNS if name not in headers]
    if missing:
        raise SheetsError(f"Add the {', '.join(missing)} column(s) to the {tab} tab.", 422)
    rows = {}
    for number, row in enumerate(values[1:], start=2):
        if not isinstance(row, list):
            continue
        fields = {
            key: str(value).strip()
            for key, value in zip(headers, row)
            if isinstance(key, str) and value is not None and str(value).strip()
        }
        try:
            rows.setdefault(prepare_listing(source, fields).row_key, number)
        except ValueError:
            continue
    letters = {name: column_letter(headers.index(name)) for name in WRITE_COLUMNS}
    return rows, letters


def write_cells(spreadsheet_id: str, credentials: Credentials, data: list[dict]) -> None:
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}/values:batchUpdate"
    body = {"valueInputOption": "RAW", "data": data}
    try:
        with AuthorizedSession(credentials, refresh_timeout=15) as session:
            with session.post(
                url, json=body, timeout=15, allow_redirects=False, stream=True
            ) as response:
                if not 200 <= response.status_code < 300:
                    raise google_sheets_error(response)
    except GoogleAuthError:
        raise SheetsError("Google authorization expired or failed. Reconnect Google Sheets.") from None
    except RequestException:
        raise SheetsError("Could not reach Google Sheets. Your changes will be sent on the next sync.") from None


def push_pending(
    engine: Engine, spreadsheet_id: str, credentials: Credentials,
    tabs: dict[str, list[list]] | None = None,
) -> dict:
    """Write queued tracking changes to every sheet row linked to each job."""
    with engine.connect() as connection:
        pending = connection.execute(
            sa.select(
                jobs.c.id, jobs.c.status, jobs.c.submitted_on, jobs.c.referral_name,
                jobs.c.tracking_updated_at,
            ).where(jobs.c.sheet_push_pending)
        ).all()
        links = connection.execute(
            sa.select(sources.c.job_id, sources.c.source, sources.c.row_key).where(
                sources.c.job_id.in_([job.id for job in pending]),
                sources.c.source.in_(tuple(TABS.values())),
            )
        ).all() if pending else []
    if not pending:
        return {"updated": 0, "missing": 0}
    if not credentials.has_scopes([SCOPE]):
        raise SheetsError(
            "CareerLift can read Job Search but not update it. Rerun the connection command "
            "to allow updates; your changes stay queued until then.", 403,
        )
    tabs = tabs if tabs is not None else fetch_tabs(spreadsheet_id, credentials)
    tab_for_source = {source: tab for tab, source in TABS.items()}
    located = {tab: sheet_rows(tab, tabs.get(tab, [])) for tab in TABS}
    by_job = {job.id: job for job in pending}
    data, updated, missing = [], set(), 0
    for link in links:
        tab = tab_for_source[link.source]
        rows, letters = located[tab]
        number = rows.get(link.row_key)
        if number is None:
            missing += 1
            continue
        job = by_job[link.job_id]
        values = {
            "status": job.status,
            "applied_date": job.submitted_on.isoformat() if job.submitted_on else "",
            "referral_name": job.referral_name,
            "last_updated": job.tracking_updated_at or "",
        }
        data.extend(
            {"range": f"'{tab}'!{letters[name]}{number}", "values": [[value]]}
            for name, value in values.items()
        )
        updated.add(job.id)
    if data:
        write_cells(spreadsheet_id, credentials, data)
    with engine.begin() as connection:
        for job in pending:
            # Leave the job queued if it was edited again while this push was running.
            connection.execute(jobs.update().where(
                jobs.c.id == job.id,
                jobs.c.tracking_updated_at.is_not_distinct_from(job.tracking_updated_at),
            ).values(sheet_push_pending=False))
    return {"updated": len(updated), "missing": missing}


def push_job(engine: Engine, spreadsheet_id: str | None) -> str:
    """Try to send queued edits right after a save. Returns a short status for the UI."""
    if not spreadsheet_id:
        return "Saved in CareerLift. Google Sheets is not connected."
    try:
        result = push_pending(engine, spreadsheet_id, load_credentials(spreadsheet_id))
    except SheetsError as error:
        return f"Saved in CareerLift. Not sent to Google Sheets yet: {error}"
    if result["updated"]:
        return "Saved and updated in Google Sheets."
    return "Saved in CareerLift."


def record_sync(engine: Engine) -> str:
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    with engine.begin() as connection:
        connection.execute(app_state.delete().where(app_state.c.key == LAST_SYNC_KEY))
        connection.execute(app_state.insert().values(key=LAST_SYNC_KEY, value=stamp))
    return stamp


def last_sync(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return connection.scalar(sa.select(app_state.c.value).where(app_state.c.key == LAST_SYNC_KEY))


def sync_google_sheets(engine: Engine, spreadsheet_id: str | None) -> dict:
    """Pull both tabs, merge tracking fields by most recent edit, then push queued edits."""
    credentials = load_credentials(spreadsheet_id)
    tabs = fetch_tabs(spreadsheet_id, credentials)
    try:
        report = import_tabs(engine, tabs)
    except ValueError:
        raise SheetsError("Check the header row in both Job Search tabs.", 422) from None
    try:
        pushed = push_pending(engine, spreadsheet_id, credentials, tabs)
        report["push"] = {**pushed, "error": None}
    except SheetsError as error:
        report["push"] = {"updated": 0, "missing": 0, "error": str(error)}
    report["last_sync"] = record_sync(engine)
    return report


def daily_sync_due(engine: Engine, daily_time: str, now: datetime | None = None) -> bool:
    now = now or datetime.now().astimezone()
    hour, minute = (int(part) for part in daily_time.split(":"))
    if (now.hour, now.minute) < (hour, minute):
        return False
    previous = last_sync(engine)
    if previous is None:
        return True
    try:
        return datetime.fromisoformat(previous).astimezone(now.tzinfo).date() < now.date()
    except ValueError:
        return True
