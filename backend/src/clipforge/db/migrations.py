"""Run and check database migrations from Python."""

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine

from clipforge.core.config import BACKEND_ROOT


def alembic_config(url: str | None = None) -> Config:
    config = Config(BACKEND_ROOT / "alembic.ini")
    config.set_main_option("script_location", (BACKEND_ROOT / "migrations").as_posix())
    if url is not None:
        config.attributes["url"] = url
    return config


def upgrade(url: str | None = None, revision: str = "head") -> None:
    command.upgrade(alembic_config(url), revision)


def downgrade(url: str | None = None, revision: str = "base") -> None:
    command.downgrade(alembic_config(url), revision)


def latest_revision() -> str | None:
    """The newest migration in the code."""
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def applied_revision(engine: Engine) -> str | None:
    """The newest migration applied to this database."""
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()
