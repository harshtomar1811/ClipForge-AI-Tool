"""Installs and lists AI models: `.\\clipforge models`."""

import argparse
import shutil
import sys

from clipforge.core.config import Settings, get_settings
from clipforge.engines.errors import EngineError
from clipforge.engines.llm.ollama import Ollama
from clipforge.engines.speech.install import install_model
from clipforge.engines.speech.models import ALL_MODELS, DEFAULT_MODELS, ModelStore

# This one is installed by Ollama, in Ollama's own folder.
LANGUAGE = "language"


def main() -> int:
    parser = argparse.ArgumentParser(prog=".\\clipforge models", description=__doc__)
    names = [*ALL_MODELS, LANGUAGE]
    parser.add_argument("names", nargs="*", help=f"any of: {', '.join(names)}")
    parser.add_argument("--list", action="store_true", help="only show what is installed")
    options = parser.parse_args()
    unknown = [name for name in options.names if name not in names]
    if unknown:
        parser.error(f"unknown model: {', '.join(unknown)}")

    settings = get_settings()
    store = ModelStore(settings.model_dir)
    ollama = Ollama(settings.ollama_url, settings.language_model)
    wanted = options.names or [*DEFAULT_MODELS, LANGUAGE]
    failed = False
    if not options.list:
        missing = [name for name in wanted if name != LANGUAGE and not store.is_installed(name)]
        # Converted models need their size twice for a moment.
        need_gb = sum(
            ALL_MODELS[n].download_gb * (1.5 if ALL_MODELS[n].needs_conversion else 1)
            for n in missing
        )
        store.folder.mkdir(parents=True, exist_ok=True)
        free_gb = shutil.disk_usage(store.folder).free / 1024**3
        if free_gb - need_gb < settings.min_free_disk_gb:
            print(f"  This needs {need_gb:.0f} GB, and only {free_gb:.0f} GB are free.")
            return 1
        for name in missing:
            print(f"\n[{name}]")
            try:
                install_model(
                    store,
                    ALL_MODELS[name],
                    token=settings.huggingface_token.get_secret_value(),
                    say=lambda text: print(f"  {text}", flush=True),
                )
                print("  Installed.")
            except EngineError as error:
                failed = True
                print(f"  {error.message}")
        if LANGUAGE in wanted and not ollama.look().is_ready:
            failed |= not install_language_model(ollama)

    show_list(settings, store, ollama)
    return 1 if failed else 0


def install_language_model(ollama: Ollama) -> bool:
    print(f"\n[{LANGUAGE}]")
    state = ollama.look()
    if not state.version:
        print(f"  {state.problem} {state.fix}")
        print("  Then run this command again. Everything else works without it.")
        return False
    print(f"  Ollama downloads {ollama.model}. The default model needs 3 to 4 GB.")
    try:
        ollama.pull(
            lambda status, part: print(f"\r  {status[:40]:<40} {part:>4.0%}", end="", flush=True)
        )
    except EngineError as error:
        print(f"\n  {error.message}\n  Run the same command again. It continues where it stopped.")
        return False
    print("\n  Installed.")
    return True


def show_list(settings: Settings, store: ModelStore, ollama: Ollama) -> None:
    print("\nModels:")
    for name, model in ALL_MODELS.items():
        state = "installed" if store.is_installed(name) else "-"
        print(f"  {name:<15} {state:<10} {model.title}, {model.licence}")
    language = ollama.look()
    print(
        f"  {LANGUAGE:<15} {'installed' if language.is_ready else '-':<10} "
        f"{settings.language_model}, in Ollama"
    )
    if note := language.problem or language.warning:
        print(f"  {note} {language.fix}")


if __name__ == "__main__":
    sys.exit(main())
