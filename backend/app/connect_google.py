"""Authorize Google Sheets from a local browser and save access in the OS credential store."""

import argparse
import json
from pathlib import Path

import keyring
from google_auth_oauthlib.flow import InstalledAppFlow
from keyring.errors import KeyringError
from oauthlib.oauth2 import OAuth2Error
from requests.exceptions import RequestException

from app.config import CHECKOUT, Settings
from app.google_sheets import KEYRING_SERVICE, SCOPE, SheetsError, fetch_tabs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client_json", type=Path, help="Desktop OAuth client JSON outside the checkout")
    args = parser.parse_args()
    spreadsheet_id = Settings().google_spreadsheet_id
    if not spreadsheet_id:
        parser.error("Set CAREERLIFT_GOOGLE_SPREADSHEET_ID before connecting.")
    path = args.client_json.expanduser().resolve()
    if path.is_relative_to(CHECKOUT):
        parser.error("Store OAuth client files outside the checkout.")
    try:
        config = json.loads(path.read_bytes())
        installed = config["installed"]
        if (
            installed["auth_uri"] != "https://accounts.google.com/o/oauth2/auth"
            or installed["token_uri"] != "https://oauth2.googleapis.com/token"
        ):
            raise ValueError
        flow = InstalledAppFlow.from_client_config(
            {"installed": installed}, scopes=[SCOPE], autogenerate_code_verifier=True
        )
    except (KeyError, OSError, TypeError, ValueError):
        parser.error("Expected a Google Desktop OAuth client JSON file.")
    try:
        # Check that a usable OS credential store is available before launching OAuth.
        keyring.get_password(KEYRING_SERVICE, spreadsheet_id)
        print("Complete Google authorization in your local browser.")
        credentials = flow.run_local_server(
            host="127.0.0.1",
            port=0,
            authorization_prompt_message=None,
            success_message="CareerLift authorization received. You can close this tab.",
            timeout_seconds=180,
            prompt="consent",
        )
        if not credentials.refresh_token or not credentials.has_scopes([SCOPE]):
            parser.error("Google did not grant renewable access to read and update Job Search.")
        keyring.set_password(KEYRING_SERVICE, spreadsheet_id, credentials.to_json())
    except (KeyringError, OAuth2Error, OSError, AttributeError, RequestException, ValueError):
        parser.error("Google authorization could not be saved. Check browser consent and the OS credential store.")
    try:
        fetch_tabs(spreadsheet_id, credentials)
    except SheetsError as error:
        parser.error(f"Authorization saved. {error}")
    print("Google Sheets connected. Start CareerLift and select Sync Sheets.")


if __name__ == "__main__":
    main()
