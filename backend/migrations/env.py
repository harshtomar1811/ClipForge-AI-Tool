"""Alembic entry point. Uses the same settings and tables as the application."""

from typing import Any, Literal

from alembic import context

from clipforge.core.config import get_settings
from clipforge.db.models import Job
from clipforge.db.session import create_database_engine
from clipforge.db.types import UtcDateTime

target_metadata = Job.metadata


def _database_url() -> str:
    # Tests pass a URL of their own. Everything else uses the settings.
    url: str | None = context.config.attributes.get("url")
    if url:
        return url
    settings = get_settings()
    settings.create_directories()
    return settings.resolved_database_url


def _render_type(kind: str, value: Any, _: Any) -> str | Literal[False]:
    """Write our own column types as plain ones, so migrations never import app code."""
    if kind == "type" and isinstance(value, UtcDateTime):
        return "sa.DateTime(timezone=True)"
    return False


def run_migrations() -> None:
    engine = create_database_engine(_database_url())
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
                render_item=_render_type,
                # SQLite cannot change most columns in place. Batch mode builds a
                # new table and copies the rows. PostgreSQL is not affected.
                render_as_batch=connection.dialect.name == "sqlite",
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline migrations are not supported. Connect to a database instead.")

run_migrations()
