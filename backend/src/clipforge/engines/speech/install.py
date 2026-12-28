"""Downloads speech models from Hugging Face and converts them if needed."""

import json
import logging
import os
import shutil
from collections.abc import Callable
from pathlib import Path

from clipforge.engines.errors import EngineError
from clipforge.engines.speech.models import ModelStore, SpeechModel

logger = logging.getLogger(__name__)

Say = Callable[[str], None]

# Only what is needed. Some makers publish the same model in several formats.
_READY_FILES = [
    "config.json",
    "model.bin",
    "preprocessor_config.json",
    "tokenizer.json",
    "vocabulary.*",
]
_ORIGINAL_FILES = ["*.json", "merges.txt", "*.safetensors"]
_SPEAKER_FILES = ["config.yaml", "*/*.bin", "*/*.npz"]


def install_model(store: ModelStore, model: SpeechModel, *, token: str, say: Say) -> None:
    """Download one model into a temporary folder, and move it into place when done.

    A stopped download continues where it stopped, because the folder is kept.
    """
    download = store.folder / "downloads" / model.name
    download.mkdir(parents=True, exist_ok=True)
    say(f"Downloading {model.title} (about {model.download_gb} GB)")
    revision = _download(model, download, token)

    ready = download
    if model.needs_conversion:
        say("Converting it for faster-whisper. This needs a few minutes and about 7 GB of memory.")
        ready = store.folder / "downloads" / f"{model.name}-converted"
        shutil.rmtree(ready, ignore_errors=True)
        convert_model(download, ready)
    store.mark_installed(model.name, ready, revision)
    final = store.path(model.name)
    shutil.rmtree(final, ignore_errors=True)
    ready.replace(final)
    shutil.rmtree(download, ignore_errors=True)
    shutil.rmtree(final / ".cache", ignore_errors=True)


def _download(model: SpeechModel, folder: Path, token: str) -> str:
    """Fetch the files. Returns the exact version, so a result can be explained later."""
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    import httpx2
    from huggingface_hub import HfApi, snapshot_download
    from huggingface_hub.errors import GatedRepoError, HfHubHTTPError, LocalEntryNotFoundError

    if model.files:
        files = list(model.files)
    elif model.needs_token:
        files = _SPEAKER_FILES
    else:
        files = _ORIGINAL_FILES if model.needs_conversion else _READY_FILES
    address = f"https://huggingface.co/{model.repository}"
    if model.needs_token and not token:
        raise EngineError("token_missing", _explain_access(address, "no access key yet"))
    try:
        revision = str(HfApi(token=token or False).model_info(model.repository).sha)
        snapshot_download(
            model.repository,
            revision=revision,
            local_dir=folder,
            allow_patterns=files,
            token=token or False,
        )
    except GatedRepoError as error:
        raise EngineError(
            "access_denied", _explain_access(address, "no permission for this model")
        ) from error
    except (HfHubHTTPError, LocalEntryNotFoundError, httpx2.HTTPError, OSError) as error:
        status = getattr(getattr(error, "response", None), "status_code", None)
        if status in (401, 403):
            message = _explain_access(address, "an access key that Hugging Face refused")
            raise EngineError("access_denied", message) from error
        raise EngineError(
            "download_failed",
            f"The download stopped: {(str(error) or type(error).__name__).splitlines()[0]}\n"
            "Check your internet, then run the same command again. It continues where it stopped.",
            retryable=True,
        ) from error
    return revision


def _explain_access(address: str, problem: str) -> str:
    return (
        f"You have {problem}. This model is free, but its maker wants to know who uses it:\n"
        f"  1. Sign in at {address} and accept the conditions.\n"
        "  2. Create a key of the type Read at https://huggingface.co/settings/tokens.\n"
        "  3. Put it in the file .env as CLIPFORGE_HUGGINGFACE_TOKEN=hf_...\n"
        "  4. Run .\\clipforge models speakers"
    )


def convert_model(source: Path, target: Path) -> None:
    """Rewrite a published Whisper model in the format of faster-whisper."""
    from ctranslate2.converters import TransformersConverter

    if not (source / "tokenizer.json").is_file():
        # Older models describe their word list in several files. This joins them.
        from transformers import AutoTokenizer

        AutoTokenizer.from_pretrained(source).save_pretrained(source)
    converter = TransformersConverter(
        str(source),
        copy_files=["tokenizer.json", "preprocessor_config.json"],
        load_as_float16=True,
        low_cpu_mem_usage=True,
    )
    converter.convert(str(target), quantization="float16", force=True)
    _check_word_times(target)


def _check_word_times(folder: Path) -> None:
    """Word times need to know which parts of the model follow the sound."""
    config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    if not config.get("alignment_heads"):
        raise EngineError("conversion_failed", "The converted model cannot give word times.")
