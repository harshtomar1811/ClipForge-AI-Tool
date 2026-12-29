"""Shared test setup.

Every test gets its own empty data folder and database. Nothing here touches the
real data folder or the .env file.
"""

import os
import shutil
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
from clipforge.engines.media.tools import Tools  # noqa: E402
from clipforge.engines.speech.install import convert_model  # noqa: E402
from clipforge.engines.speech.models import ModelStore  # noqa: E402
from clipforge.jobs import presence  # noqa: E402
from clipforge.tools import drawn_people  # noqa: E402
from clipforge.tools.sample_stories import FOLDER as SAMPLES  # noqa: E402
from llm.fake_ollama import FakeOllama, run_fake_ollama  # noqa: E402
from media import make  # noqa: E402
from speech import mini_models  # noqa: E402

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
    # The same result on every computer. Tests for the graphics card ask for it.
    monkeypatch.setenv("CLIPFORGE_AI_DEVICE", "cpu")
    # Your real Credential Manager must not take part. This key opens nothing outside of tests.
    monkeypatch.setenv("CLIPFORGE_TOKEN_KEY", "dGVzdHMtb25seS1ub3QtYS1yZWFsLWtleS0xMjM0NTY=")
    # Nobody listens here. A real Ollama on this computer must not take part.
    monkeypatch.setenv("CLIPFORGE_OLLAMA_URL", "http://127.0.0.1:1")
    _clear_caches()
    yield config.get_settings()
    _clear_caches()


@pytest.fixture
def ollama(settings: config.Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeOllama]:
    """A stand-in for Ollama that this test and its child processes use."""
    with run_fake_ollama() as fake:
        monkeypatch.setenv("CLIPFORGE_OLLAMA_URL", fake.url)
        config.get_settings.cache_clear()
        yield fake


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


TOOLS = Tools()


class Samples:
    """Makes each test video once, on first use, and shares it between tests."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def __call__(self, name: str) -> Path:
        path = self._folder / name
        if path.exists():
            return path
        match name:
            case "silent.mp4":
                return make.make_silent_video(path)
            case "sound_only.mp4":
                return make.make_sound_only(path)
            case "uneven.mp4" | "uneven.webm":
                return make.make_uneven_video(path)
            case "text.mp4":
                path.write_text("Just some words. " * 500, encoding="utf-8")
            case "empty.mp4":
                path.touch()
            case "playlist.mp4":
                path.write_text("#EXTM3U\n#EXTINF:5,\nfile:///etc/passwd\n", encoding="utf-8")
            case "cut.mp4":
                source = make.make_video(
                    self._folder / "long.mp4", seconds=30, options=("-movflags", "+faststart")
                )
                return make.cut_file(source, path, keep=0.5)
            case "cut_without_index.mp4":
                return make.cut_file(self("talk.mp4"), path, keep=0.5)
            case "short.mp4":
                return make.make_video(path, seconds=0.4)
            case "show.mp4":
                drawn_people.draw_film(TOOLS, path, *drawn_people.small_show(TOOLS, self._folder))
            case "two_voices.mp4":
                # Two free voices of the program Flite. See two_voices.json.
                sound = SAMPLES / "two_voices.ogg"
                return make.make_video_with_sound(path, sound)
            case _:
                return make.make_video(path)
        return path


@pytest.fixture(scope="session")
def sample(tmp_path_factory: pytest.TempPathFactory) -> Samples:
    return Samples(tmp_path_factory.mktemp("videos"))


@pytest.fixture(scope="session")
def _all_speech_models(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Tiny models with the same structure as the real ones. Made once per run."""
    folder = tmp_path_factory.mktemp("models")
    store = ModelStore(folder)
    convert_model(mini_models.make_whisper(folder / "original"), folder / "turbo")
    store.mark_installed("turbo", folder / "turbo", "1234567890")
    for name in ("small", "hindi", "hinglish"):
        shutil.copytree(folder / "turbo", folder / name)
        store.mark_installed(name, folder / name, "1234567890")
    mini_models.make_speakers(folder / "speakers")
    store.mark_installed("speakers", folder / "speakers", "1234567890")
    return folder


@pytest.fixture
def speech_models(settings: config.Settings, _all_speech_models: Path) -> Path:
    """Installs the tiny models, without the slow one for speakers."""
    target = settings.model_dir
    for name in ("turbo", "small", "hindi", "hinglish"):
        shutil.copytree(_all_speech_models / name, target / name)
    return target


@pytest.fixture
def speaker_model(speech_models: Path, _all_speech_models: Path) -> Path:
    shutil.copytree(_all_speech_models / "speakers", speech_models / "speakers")
    return speech_models / "speakers"
