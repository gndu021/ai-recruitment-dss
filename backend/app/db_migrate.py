"""Apply Alembic migrations programmatically (used at app startup and in tests)."""
from alembic import command
from alembic.config import Config

from .config import BACKEND


def upgrade_to_head() -> None:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.attributes["configure_logging"] = False
    command.upgrade(cfg, "head")
