from pathlib import Path

from alembic import command
from alembic.config import Config


def run_migrations() -> None:
    alembic_ini = Path(__file__).resolve().parents[2] / "alembic.ini"
    cfg = Config(str(alembic_ini))
    command.upgrade(cfg, "head")
