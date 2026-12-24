"""Database connections."""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from clipforge.core.config import get_settings


def _prepare_sqlite_connection(connection: Any, _: Any) -> None:
    cursor = connection.cursor()
    # Write-ahead logging: the API can read while a worker writes.
    cursor.execute("PRAGMA journal_mode=WAL")
    # Wait up to 5 seconds for another writer instead of failing at once.
    cursor.execute("PRAGMA busy_timeout=5000")
    # Safe with write-ahead logging, and much faster than the default.
    cursor.execute("PRAGMA synchronous=NORMAL")
    # SQLite ignores foreign keys unless asked.
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def create_database_engine(url: str) -> Engine:
    """Create an engine with the right options for SQLite or PostgreSQL."""
    if make_url(url).get_backend_name() == "sqlite":
        engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 5})
        event.listen(engine, "connect", _prepare_sqlite_connection)
        return engine
    return create_engine(url, pool_pre_ping=True)


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    settings.create_directories()
    return create_database_engine(settings.resolved_database_url)


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False)


@contextmanager
def session_scope() -> Iterator[Session]:
    """A short transaction for workers: commit on success, roll back on error."""
    with get_session_factory().begin() as session:
        yield session
