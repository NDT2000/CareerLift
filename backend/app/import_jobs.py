"""Import offline Sheets-style JSON values into the local database."""

import argparse
import json

from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.db import database_engine
from app.jobs import TABS, import_tab

MAX_BYTES = 10_000_000


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tab", choices=TABS)
    parser.add_argument("file", type=argparse.FileType("rb"))
    args = parser.parse_args()
    with args.file as file:
        raw = file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        parser.error("Input exceeds 10 MB")
    try:
        values = json.loads(raw)
    except (ValueError, RecursionError):
        parser.error("Expected a UTF JSON array of spreadsheet rows")
    engine = database_engine(Settings().database_path)
    try:
        report = import_tab(engine, args.tab, values)
    except ValueError as error:
        parser.error(str(error))
    except SQLAlchemyError:
        parser.error("Database unavailable. Check the SQLite path and run Alembic upgrades.")
    finally:
        engine.dispose()
    print(json.dumps(report))
    if report["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
