"""The real ClipForge with a prepared video, for tests in a real browser.

    python tests/browser/server.py --port 8123 --web-port 5273 --folder C:\\some\\empty\\folder

Everything is real except for three things that would need downloads or a queue:
the speech models are tiny and always write the same sentence, a small program answers
instead of the language model, and jobs run one after the other in this process instead of
in Celery. The prepared video shows two drawn people who talk with computer voices.
"""

import argparse
import json
import os
import queue
import shutil
import sys
import threading
import uuid
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]
# Weights are made once and then used again, because that takes some seconds.
LENGTH_MS = 24_000


def _prepare_settings(options: argparse.Namespace) -> None:
    for name in list(os.environ):
        if name.startswith("CLIPFORGE_"):
            del os.environ[name]
    os.environ |= {
        "CLIPFORGE_DATA_DIR": str(options.folder),
        "CLIPFORGE_API_PORT": str(options.port),
        "CLIPFORGE_WEB_PORT": str(options.web_port),
        "CLIPFORGE_AI_DEVICE": "cpu",
        # Nobody listens there. A running ClipForge must not take part in the tests.
        "CLIPFORGE_REDIS_URL": "redis://127.0.0.1:1/0",
        "CLIPFORGE_LOG_LEVEL": "WARNING",
        "CLIPFORGE_JOB_HEARTBEAT_SECONDS": "0.3",
    }


def _work_through_jobs() -> None:
    """Runs jobs as the worker does, in child processes, but without a message queue."""
    from clipforge.core.config import get_settings
    from clipforge.jobs import dispatch
    from clipforge.jobs.supervisor import Supervisor

    waiting: queue.Queue[uuid.UUID] = queue.Queue()
    dispatch.dispatch = lambda job_id, _: waiting.put(job_id)  # type: ignore[assignment]

    def work() -> None:
        while True:
            Supervisor(get_settings()).run(waiting.get())
            waiting.task_done()

    for _ in range(2):
        threading.Thread(target=work, daemon=True).start()
    dispatch.wait_for_all = waiting.join  # type: ignore[attr-defined]


def _install_tiny_models(folder: Path) -> None:
    from clipforge.engines.speech.install import convert_model
    from clipforge.engines.speech.models import ModelStore
    from speech import mini_models

    store = ModelStore(folder)
    convert_model(mini_models.make_whisper(folder / "original"), folder / "turbo")
    for name in ("turbo", "small", "hindi", "hinglish"):
        if name != "turbo":
            shutil.copytree(folder / "turbo", folder / name)
        store.mark_installed(name, folder / name, "1234567890")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--web-port", type=int, required=True)
    parser.add_argument("--folder", type=Path, required=True)
    options = parser.parse_args()
    # Every run begins with nothing. The folder must be ours: it holds a note from last time.
    note = options.folder / "made-by-browser-tests.txt"
    if options.folder.exists() and any(options.folder.iterdir()):
        if not note.exists():
            sys.exit(f"{options.folder} is not empty and does not belong to the browser tests.")
        shutil.rmtree(options.folder)
    options.folder.mkdir(parents=True, exist_ok=True)
    note.write_text("Browser tests delete this folder without asking.", encoding="utf-8")

    _prepare_settings(options)
    sys.path.insert(0, str(TESTS))
    from llm.fake_ollama import run_fake_ollama

    with run_fake_ollama() as ollama:
        os.environ["CLIPFORGE_OLLAMA_URL"] = ollama.url
        import uvicorn

        from browser import show
        from clipforge.core.config import get_settings
        from clipforge.db import migrations
        from clipforge.main import create_app

        settings = get_settings()
        settings.create_directories()
        migrations.upgrade()
        _work_through_jobs()
        _install_tiny_models(settings.model_dir)
        app = create_app()
        app.include_router(show.make_router(settings, options.folder / "samples"))
        print(json.dumps({"ready": f"http://127.0.0.1:{options.port}"}), flush=True)
        uvicorn.run(app, host="127.0.0.1", port=options.port, log_level="warning")


if __name__ == "__main__":
    main()
