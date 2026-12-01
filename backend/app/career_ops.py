"""Run an optional local Career Ops scanner and import its public listings."""

import csv
import json
import os
import subprocess
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy.engine import Engine

from app.config import CHECKOUT
from app.jobs import CAREER_OPS, normalize_url, prepare_listing, store_listings

RECEIPT_VERSION = "careerops.scan.receipt@1"
MAX_OUTPUT = 10_000_000
REQUIRED_COLUMNS = {"url", "title", "company", "status", "location", "requisition_id"}
SCANNER_ENV = {
    "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR",
    "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY",
    "https_proxy", "http_proxy", "no_proxy",
    "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "SSL_CERT_DIR",
}


class CareerOpsError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def read_output(path: Path) -> str:
    with path.open("rb") as file:
        data = file.read(MAX_OUTPUT + 1)
    if len(data) > MAX_OUTPUT:
        raise CareerOpsError("Career Ops output is too large. Try scanning fewer boards.")
    return data.decode("utf-8")


def scanner_paths(checkout: Path | None, portals: Path | None) -> tuple[Path, Path]:
    if not checkout or not portals:
        raise CareerOpsError("Set up the optional Career Ops scanner using the README.", 503)
    script = (checkout.expanduser() / "scan.mjs").resolve()
    config = portals.expanduser().resolve()
    if not script.is_file() or not config.is_file():
        raise CareerOpsError("Check the Career Ops checkout and portals.yml paths.", 503)
    if script.is_relative_to(CHECKOUT) or config.is_relative_to(CHECKOUT):
        raise CareerOpsError("Store the Career Ops checkout and portals.yml outside CareerLift.", 503)
    return script, config


def read_scan(script: Path, config: Path) -> tuple[list[tuple[int, dict]], int]:
    try:
        with TemporaryDirectory(prefix="careerlift-career-ops-") as temporary:
            root = Path(temporary)
            (root / "portals.yml").write_text(read_output(config), encoding="utf-8")
            env = {key: value for key, value in os.environ.items() if key in SCANNER_ENV}
            env["CAREER_OPS_ROOT"] = str(root)
            with (root / "receipt.json").open("wb") as receipt_file:
                result = subprocess.run(
                    ["node", str(script), "--json", "--quiet"],
                    cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=receipt_file,
                    stderr=subprocess.DEVNULL, timeout=120, check=False,
                )
            if result.returncode not in (0, 2):
                raise CareerOpsError("Career Ops could not scan. Check Node.js, its setup, and portals.yml.")
            receipt = json.loads(read_output(root / "receipt.json"))
            if not isinstance(receipt, dict) or receipt.get("version") != RECEIPT_VERSION:
                raise CareerOpsError("The Career Ops scanner returned an unsupported receipt.")
            added_urls = receipt.get("added_urls")
            failures = receipt.get("errors")
            partial = receipt.get("partial", [])
            if (
                not isinstance(added_urls, list) or not all(isinstance(url, str) for url in added_urls)
                or not isinstance(failures, list) or not isinstance(partial, list)
            ):
                raise CareerOpsError("The Career Ops scanner returned an incomplete receipt.")
            if not added_urls:
                if result.returncode or failures:
                    raise CareerOpsError("Career Ops could not read the configured job boards.")
                if not receipt.get("scanned"):
                    raise CareerOpsError("Enable a public job board in the Career Ops portals.yml file.", 422)
                return [], len(partial)
            ledger = read_output(root / "data" / "scan-history.tsv")
            return scan_rows(ledger, added_urls), len(failures) + len(partial)
    except subprocess.TimeoutExpired:
        raise CareerOpsError("Career Ops timed out. Try scanning fewer boards.", 504) from None
    except (OSError, UnicodeError, ValueError, csv.Error, RecursionError):
        raise CareerOpsError("Could not read the Career Ops scanner output. Check the setup.") from None


def scan_rows(ledger: str, added_urls: list[str]) -> list[tuple[int, dict]]:
    pending = set(added_urls)
    reader = csv.DictReader(ledger.splitlines(), delimiter="\t", quoting=csv.QUOTE_NONE)
    if not REQUIRED_COLUMNS <= set(reader.fieldnames or []):
        raise CareerOpsError("The Career Ops scan history has an unsupported column layout.")
    rows = []
    for row in reader:
        if row["status"] != "added" or row["url"] not in pending:
            continue
        pending.remove(row["url"])
        fields = {
            "role_title": row["title"], "company": row["company"], "apply_url": row["url"],
            "location_details": row["location"], "requisition_id": row["requisition_id"],
            "posted_date": row.get("posted_at"), "deadline": closing_date(row.get("closes_at")),
            "first_seen": row.get("first_seen"),
        }
        rows.append((reader.line_num, {
            key: value.strip() for key, value in fields.items() if value and value.strip()
        }))
    if pending:
        raise CareerOpsError("Career Ops did not save all reported openings in its scan history.")
    return rows


def closing_date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        return None


def scan_and_import(engine: Engine, checkout: Path | None, portals: Path | None) -> dict:
    rows, incomplete_boards = read_scan(*scanner_paths(checkout, portals))
    listings, errors = [], []
    for number, fields in rows:
        try:
            if not normalize_url(fields.get("apply_url", "")):
                raise ValueError("A posting URL is required")
            listings.append((number, prepare_listing(CAREER_OPS, fields)))
        except ValueError as error:
            errors.append({"row": number, "error": str(error)})
    with engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        report = store_listings(connection, listings, errors)
    return {**report, "incomplete_boards": incomplete_boards}
