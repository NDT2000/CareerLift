from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL, Engine


def database_engine(path: Path) -> Engine:
    engine = create_engine(URL.create("sqlite", database=str(path)))

    @event.listens_for(engine, "connect")
    def enforce_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys = ON")

    return engine
