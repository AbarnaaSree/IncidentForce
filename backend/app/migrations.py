"""Alembic upgrade helper used by application startup and deployment commands."""
from alembic import command
from alembic.config import Config
from pathlib import Path

from .database import DATABASE_URL


def upgrade_database() -> None:
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", DATABASE_URL.replace("%", "%%"))
    command.upgrade(config, "head")
