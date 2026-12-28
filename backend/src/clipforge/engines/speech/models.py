"""The speech models: what they are for, where they come from, where they live.

A model is a folder inside `models` in the data folder. It counts as installed
when its `model.json` exists, because that file is written last.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from clipforge.engines.errors import EngineError
from clipforge.engines.speech.types import Language


@dataclass(frozen=True, slots=True)
class SpeechModel:
    name: str
    title: str
    repository: str
    download_gb: float
    licence: str
    # The language word that the model expects. The Hinglish models were trained
    # with "en", although they listen to Hindi.
    spoken_as: str | None = None
    # How many pieces of sound the graphics card handles at once.
    batch_size: int = 8
    # How much too early the model changes from one word to the next, measured with
    # `.\\clipforge check-ai`. 0 for models that were not measured.
    early_ms: int = 0
    # Published in another format, so it is converted once after the download.
    needs_conversion: bool = False
    # Its maker wants you to accept conditions first.
    needs_token: bool = False
    # Which files to download, if not the usual ones.
    files: tuple[str, ...] = ()


TRANSCRIPTION_MODELS = {
    model.name: model
    for model in (
        SpeechModel(
            name="turbo",
            title="Whisper large-v3-turbo",
            repository="mobiuslabsgmbh/faster-whisper-large-v3-turbo",
            download_gb=1.6,
            licence="MIT",
            early_ms=50,
        ),
        SpeechModel(
            name="small",
            title="Whisper small",
            repository="Systran/faster-whisper-small",
            download_gb=0.5,
            licence="MIT",
        ),
        SpeechModel(
            name="large",
            title="Whisper large-v3",
            repository="Systran/faster-whisper-large-v3",
            download_gb=3.1,
            licence="MIT",
            batch_size=4,
        ),
        SpeechModel(
            name="hindi",
            title="Trelis Hinglish preview",
            repository="Trelis/whisper-hinglish-preview",
            download_gb=6.2,
            licence="Apache 2.0",
            spoken_as="hi",
            batch_size=4,
            needs_conversion=True,
        ),
        SpeechModel(
            name="hinglish",
            title="Oriserve Hindi2Hinglish Apex",
            repository="Oriserve/Whisper-Hindi2Hinglish-Apex",
            download_gb=1.6,
            licence="Apache 2.0",
            spoken_as="en",
            needs_conversion=True,
        ),
        SpeechModel(
            name="hinglish-large",
            title="Oriserve Hindi2Hinglish Prime",
            repository="Oriserve/Whisper-Hindi2Hinglish-Prime",
            download_gb=6.2,
            licence="Apache 2.0",
            spoken_as="en",
            batch_size=4,
            needs_conversion=True,
        ),
    )
}

SPEAKER_MODEL = SpeechModel(
    name="speakers",
    title="pyannote Community-1",
    repository="pyannote/speaker-diarization-community-1",
    download_gb=0.1,
    licence="CC BY 4.0",
    needs_token=True,
)

# Not a speech model, but installed in the same way: it compares the meaning of
# sentences, to find where a new topic begins.
TOPIC_MODEL = SpeechModel(
    name="topics",
    title="Multilingual E5 small",
    repository="intfloat/multilingual-e5-small",
    download_gb=0.5,
    licence="MIT",
    files=(
        "config.json",
        "model.safetensors",
        "sentencepiece.bpe.model",
        "special_tokens_map.json",
        "tokenizer*.json",
    ),
)

ALL_MODELS = {
    **TRANSCRIPTION_MODELS,
    SPEAKER_MODEL.name: SPEAKER_MODEL,
    TOPIC_MODEL.name: TOPIC_MODEL,
}

# Installed by `.\clipforge models`. The others are only for comparisons.
DEFAULT_MODELS = ("turbo", "small", "hinglish", "hindi", "speakers", "topics")

# Which models can write which language. The first one is the default.
CANDIDATES = {
    Language.ENGLISH: ("turbo", "large", "small"),
    Language.HINDI: ("hindi", "large", "turbo"),
    Language.HINGLISH: ("hinglish", "hinglish-large"),
}

# Listens to a sample and decides between English and Hindi.
DETECTION_MODELS = ("turbo", "small")

# Much faster on a computer without a graphics card.
CPU_ENGLISH_MODEL = "small"

_INFO_FILE = "model.json"


class ModelStore:
    """The folder with the downloaded models."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def path(self, name: str) -> Path:
        return self.folder / name

    def is_installed(self, name: str) -> bool:
        return (self.path(name) / _INFO_FILE).is_file()

    def require(self, name: str) -> Path:
        """The folder of a model. Explains what to do if it is missing."""
        if not self.is_installed(name):
            raise EngineError(
                "model_missing",
                f"The model {ALL_MODELS[name].title} is not installed. "
                f"Run .\\clipforge models {name}, then try again.",
            )
        return self.path(name)

    def mark_installed(self, name: str, folder: Path, revision: str) -> None:
        model = ALL_MODELS[name]
        info = {"name": name, "repository": model.repository, "revision": revision}
        (folder / _INFO_FILE).write_text(json.dumps(info, indent=2), encoding="utf-8")

    def describe(self, name: str) -> str:
        """The name and exact version, saved with every transcript."""
        info = json.loads((self.path(name) / _INFO_FILE).read_text(encoding="utf-8"))
        return f"{ALL_MODELS[name].title} ({str(info['revision'])[:7]})"
