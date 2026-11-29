"""Read the two Job Search tabs using desktop OAuth credentials."""

import json

import keyring
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.credentials import Credentials
from keyring.errors import KeyringError
from requests.exceptions import RequestException
from sqlalchemy.engine import Engine

from app.jobs import TABS, import_tabs

SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"
KEYRING_SERVICE = "CareerLift Google Sheets"
MAX_RESPONSE_BYTES = 10_000_000


class SheetsError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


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
                if response.status_code in {401, 403, 404}:
                    raise SheetsError("Check Google authorization and access to Job Search.")
                if not 200 <= response.status_code < 300:
                    raise SheetsError("Google Sheets could not read the Job Search tabs.")
                data = bytearray()
                for chunk in response.iter_content(chunk_size=65_536):
                    data.extend(chunk)
                    if len(data) > MAX_RESPONSE_BYTES:
                        raise SheetsError("The Google Sheets response exceeds 10 MB.")
                result = json.loads(data)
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
