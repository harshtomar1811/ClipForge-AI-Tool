"""Shared test setup.

Every test gets its own empty data folder and database. Nothing here touches the
real data folder or the .env file.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import RedisError
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

# Database 15 keeps test messages away from a running ClipForge, which uses 0.
# Set before the imports below, because Celery reads its address when it loads.
TEST_REDIS_URL = os.environ.get("CLIPFORGE_TEST_REDIS_URL", "redis://127.0.0.1:6379/15")
os.environ["CLIPFORGE_REDIS_URL"] = TEST_REDIS_URL

from clipforge.core import config  # noqa: E402
from clipforge.db import migrations, session  # noqa: E402
from clipforge.jobs import presence  # noqa: E402

TEST_POSTGRES_URL = os.environ.get(
    "CLIPFORGE_TEST_POSTGRES_URL",
    "postgresql+psycopg://clipforge:local-test-only@127.0.0.1:5433/clipforge_test",
)


def _clear_caches() -> None:
    if session.get_engine.cache_info().currsize:
        session.get_engine().dispose()
    session.get_session_factory.cache_clear()
    session.get_engine.cache_clear()
    config.get_settings.cache_clear()


@pytest.fixture(autouse=True)
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[config.Settings]:
    for name in list(os.environ):
        if name.startswith("CLIPFORGE_") and not name.startswith("CLIPFORGE_TEST_"):
            monkeypatch.delenv(name)
    monkeypatch.setitem(config.Settings.model_config, "env_file", None)
    # Child processes read these too.
    monkeypatch.setenv("CLIPFORGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CLIPFORGE_REDIS_URL", TEST_REDIS_URL)
    monkeypatch.setenv("CLIPFORGE_JOB_HEARTBEAT_SECONDS", "0.1")
    monkeypatch.setenv("CLIPFORGE_JOB_RETRY_DELAY_SECONDS", "0")
    _clear_caches()
    yield config.get_settings()
    _clear_caches()


@pytest.fixture
def database(settings: config.Settings) -> None:
    """An empty database with the newest structure."""
    migrations.upgrade()


@pytest.fixture
def db(database: None) -> Iterator[Session]:
    with session.get_session_factory()() as open_session:
        yield open_session


@pytest.fixture
def client(database: None) -> Iterator[TestClient]:
    from clipforge.main import create_app

    # The error handler answers unexpected errors, as it does in real use.
    with TestClient(
        create_app(), base_url="http://127.0.0.1:8000", raise_server_exceptions=False
    ) as test_client:
        yield test_client


@pytest.fixture
def redis(settings: config.Settings) -> Iterator[None]:
    """A running Redis, emptied before and after the test."""
    with presence.redis_client(settings) as connection:
        try:
            connection.flushdb()
        except RedisError:
            pytest.skip("Redis is not running")
        yield
        connection.flushdb()


@pytest.fixture
def postgres_url() -> Iterator[str]:
    """An empty PostgreSQL database."""
    engine = create_engine(TEST_POSTGRES_URL, connect_args={"connect_timeout": 2})
    try:
        with engine.begin() as connection:
            connection.execute(text("DROP SCHEMA public CASCADE"))
            connection.execute(text("CREATE SCHEMA public"))
    except SQLAlchemyError:
        pytest.skip("PostgreSQL is not running")
    finally:
        engine.dispose()
    yield TEST_POSTGRES_URL
