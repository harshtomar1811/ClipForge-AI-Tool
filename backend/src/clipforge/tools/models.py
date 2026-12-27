"""Installs and lists speech models: `.\\clipforge models`."""

import argparse
import shutil
import sys

from clipforge.core.config import get_settings
from clipforge.engines.errors import EngineError
from clipforge.engines.speech.install import install_model
from clipforge.engines.speech.models import ALL_MODELS, DEFAULT_MODELS, ModelStore


def main() -> int:
    parser = argparse.ArgumentParser(prog=".\\clipforge models", description=__doc__)
    parser.add_argument("names", nargs="*", help=f"any of: {', '.join(ALL_MODELS)}")
    parser.add_argument("--list", action="store_true", help="only show what is installed")
    options = parser.parse_args()
    unknown = [name for name in options.names if name not in ALL_MODELS]
    if unknown:
        parser.error(f"unknown model: {', '.join(unknown)}")

    settings = get_settings()
    store = ModelStore(settings.model_dir)
    names = options.names or list(DEFAULT_MODELS)
    failed = False
    if not options.list:
        missing = [name for name in names if not store.is_installed(name)]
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

    print("\nSpeech models:")
    for name, model in ALL_MODELS.items():
        state = "installed" if store.is_installed(name) else "-"
        print(f"  {name:<15} {state:<10} {model.title}, {model.licence}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
