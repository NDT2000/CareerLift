"""Read the two Job Search tabs using desktop OAuth credentials."""

import json

import keyring
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.credentials import Credentials
from keyring.errors import KeyringError
from requests import Response
from requests.exceptions import RequestException
from sqlalchemy.engine import Engine

from app.jobs import TABS, import_tabs

SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"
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
            return SheetsError("Google Sheets read-only access is missing. Reconnect Google Sheets.")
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
        "ranges": [f"'{tab}'!A:AK" for tab in TABS],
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


def sync_google_sheets(engine: Engine, spreadsheet_id: str | None) -> dict:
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
        credentials = Credentials.from_authorized_user_info(info, scopes=[SCOPE])
    except (TypeError, ValueError):
        raise SheetsError("The saved Google authorization is invalid. Reconnect Google Sheets.", 503) from None

    tabs = fetch_tabs(spreadsheet_id, credentials)
    try:
        return import_tabs(engine, tabs)
    except ValueError:
        raise SheetsError("Check the header row in both Job Search tabs.", 422) from None
