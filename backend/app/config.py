import os
import sys
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

CHECKOUT = Path(__file__).resolve().parents[2]


def default_database_path() -> Path:
    if sys.platform == "win32":
        data = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return data / "CareerLift" / "careerlift.sqlite3"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "CareerLift" / "careerlift.sqlite3"
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return data / "careerlift" / "careerlift.sqlite3"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CAREERLIFT_")

    database_path: Path = default_database_path()

    google_spreadsheet_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]+$")

    # Local time of day after which the first visit pulls the sheet, once per day.
    daily_sync_time: str = Field(default="09:00", pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")

    career_ops_checkout: Path | None = None
    career_ops_portals: Path | None = None

    @field_validator("database_path")
    @classmethod
    def outside_checkout(cls, path: Path) -> Path:
        path = path.expanduser()
        if not path.is_absolute():
            raise ValueError("Database path must be absolute")
        path = path.resolve()
        if path.is_relative_to(CHECKOUT):
            raise ValueError("Database path must be outside the CareerLift checkout")
        return path
