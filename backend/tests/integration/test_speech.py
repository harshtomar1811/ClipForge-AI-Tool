"""The speech engines with real libraries and tiny models."""

import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from clipforge.core.config import Settings
from clipforge.engines.errors import EngineError
from clipforge.engines.speech import gpu, transcribe, voice
from clipforge.engines.speech.types import Filler, Span, SpeakersFile, TranscriptFile, WordsFile
from clipforge.jobs.stages import STAGES, speech
from clipforge.storage.files import Storage
from clipforge.tools.sample_stories import FOLDER as SAMPLES
from media import make
from speech.mini_models import SENTENCE

TURNS = json.loads((SAMPLES / "two_voices.json").read_text(encoding="utf-8"))
MODELS = {"en": "turbo", "hi": "hindi", "hinglish": "hinglish"}


class Context:
    """What the worker gives to a stage, without a worker."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.storage = Storage(settings.data_dir)
        self.temporary_dir = self.storage.job_dir(uuid.uuid4())
        self.temporary_dir.mkdir(parents=True)
        self.fractions: list[float] = []

    def progress(self, fraction: float, message: str = "") -> None:
        self.fractions.append(fraction)


@pytest.fixture
def context(settings: Settings) -> Context:
    return Context(settings)


@pytest.fixture
def audio(context: Context) -> str:
    path = context.settings.data_dir / "audio.wav"
    make.ffmpeg(
        *("-i", str(SAMPLES / "two_voices.ogg"), "-ac", "1", "-ar", "16000"),
        *("-c:a", "pcm_s16le", str(path)),
    )
    return "audio.wav"


def _run(context: Context, stage: str, **params: Any) -> Path:
    result = STAGES[stage].run({"output": f"{stage}.json", **params}, context)
    path = context.storage.absolute(result["path"])
    assert path.stat().st_size == result["size_bytes"]
    return path


def test_the_voice_detector_finds_both_speakers_exactly(context: Context, audio: str) -> None:
    """Real speech, real detector. The true times come from the program that spoke."""
    found = voice.find_speech(voice.read_sound(context.storage.absolute(audio)))
    assert [piece.start_ms for piece in found] == pytest.approx(
        [turn["start_ms"] for turn in TURNS], abs=50
    )
    assert [piece.end_ms for piece in found] == pytest.approx(
        [turn["end_ms"] for turn in TURNS], abs=150
    )


@pytest.mark.usefixtures("speech_models")
@pytest.mark.parametrize("language", ["en", "hi", "hinglish"])
def test_words_get_times_in_or_near_the_speech(context: Context, audio: str, language: str) -> None:
    path = _run(context, "transcribe", input=audio, language=language, models=MODELS)
    heard = WordsFile.model_validate_json(path.read_text(encoding="utf-8"))
    assert heard.language == language
    # The tiny model writes the same sentence for each of the two clips.
    assert " ".join(word.text for word in heard.words) == f"{SENTENCE} {SENTENCE}"
    edges = [edge for word in heard.words for edge in (word.start_ms, word.end_ms)]
    assert edges == sorted(edges)
    for word in heard.words:
        # Quiet words that the detector missed may lie up to a second beside it.
        assert any(p.overlap_ms(word.start_ms - 1000, word.end_ms + 1000) for p in heard.speech)
    assert heard.run.device == "Processor"
    assert heard.run.seconds > 0
    assert context.fractions == sorted(context.fractions)


@pytest.mark.parametrize("border", [12_000, 12_006])
def test_words_stay_in_their_clip_when_two_clips_touch(
    context: Context, audio: str, speech_models: Path, border: int
) -> None:
    """faster-whisper rounds times down to 0.01 seconds, so 12.006 comes back as 12.00."""
    sound = voice.read_sound(context.storage.absolute(audio))
    clips = [Span(start_ms=0, end_ms=border), Span(start_ms=border, end_ms=24_000)]
    with transcribe.open_model(speech_models / "turbo", gpu.Attempt("cpu", 2)) as model:
        words = transcribe.transcribe(
            model, sound, clips, language="en", batch_size=2, on_progress=lambda _: None
        )
    count = len(SENTENCE.split())
    assert len(words) == 2 * count
    assert all(word.end_ms <= border for word in words[:count])
    assert all(word.start_ms >= border for word in words[count:])
    assert len({word.start_ms for word in words[count:]}) > 1


@pytest.mark.usefixtures("speech_models")
def test_the_language_can_be_found_automatically(context: Context, audio: str) -> None:
    path = _run(context, "transcribe", input=audio, language="auto", models=MODELS)
    heard = WordsFile.model_validate_json(path.read_text(encoding="utf-8"))
    # The tiny model finds English, Hindi and Urdu equally likely. Urdu counts as Hindi.
    assert heard.language == "hi"
    assert heard.language_scores == pytest.approx({"en": 0.333, "hi": 0.667}, abs=0.01)


@pytest.mark.usefixtures("speech_models")
def test_doubtful_text_is_checked_again_and_left_out(
    context: Context, audio: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(transcribe, "is_doubtful", lambda _: True)
    with pytest.raises(EngineError) as caught:
        _run(context, "transcribe", input=audio, language="en", models=MODELS)
    assert caught.value.code == "no_speech"


@pytest.mark.usefixtures("speech_models")
def test_a_failing_graphics_card_does_not_stop_the_work(
    context: Context, audio: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every attempt on the card runs out of memory, on computers with and without one."""
    real, tried = speech.open_model, []

    def open_model(folder: Path, attempt: gpu.Attempt) -> Any:
        tried.append((attempt.device, attempt.batch_size))
        if attempt.device == "cuda":
            raise RuntimeError("CUDA failed with error out of memory")
        return real(folder, attempt)

    context.settings = context.settings.model_copy(update={"ai_device": "auto"})
    monkeypatch.setattr(speech, "_gpu_works_for_whisper", lambda _: True)
    monkeypatch.setattr(speech, "open_model", open_model)
    path = _run(context, "transcribe", input=audio, language="en", models=MODELS)
    run = WordsFile.model_validate_json(path.read_text(encoding="utf-8")).run
    assert tried == [("cuda", 8), ("cuda", 4), ("cuda", 1), ("cpu", 1)]
    assert run.device == "Processor"
    assert "The processor was used instead." in run.notes[-1]


@pytest.mark.usefixtures("speech_models")
def test_the_graphics_card_is_used_if_there_is_one(context: Context, audio: str) -> None:
    context.settings = context.settings.model_copy(update={"ai_device": "auto"})
    if not speech._gpu_works_for_whisper(context):
        pytest.skip("This computer has no graphics card for AI models")
    path = _run(context, "transcribe", input=audio, language="en", models=MODELS)
    heard = WordsFile.model_validate_json(path.read_text(encoding="utf-8"))
    assert " ".join(word.text for word in heard.words) == f"{SENTENCE} {SENTENCE}"
    assert heard.run.device == "Graphics card"
    assert "large-v3-turbo" in heard.run.model


def test_a_missing_model_is_explained(context: Context, audio: str) -> None:
    with pytest.raises(EngineError) as caught:
        _run(context, "transcribe", input=audio, language="en", models=MODELS)
    assert caught.value.code == "model_missing"
    assert ".\\clipforge models" in caught.value.message


def test_silence_is_explained(context: Context) -> None:
    make.ffmpeg(
        *("-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "3", "-c:a", "pcm_s16le"),
        str(context.settings.data_dir / "quiet.wav"),
    )
    with pytest.raises(EngineError) as caught:
        _run(context, "transcribe", input="quiet.wav", language="en", models=MODELS)
    assert caught.value.code == "no_speech"


@pytest.mark.usefixtures("speaker_model")
def test_speakers_and_words_become_a_transcript(context: Context, audio: str) -> None:
    turns_file = _run(context, "speakers", input=audio, speaker_count=None)
    voices = SpeakersFile.model_validate_json(turns_file.read_text(encoding="utf-8"))
    # The tiny model hears one endless voice. Its numbers start at 0.
    assert {turn.speaker for turn in voices.turns} == {0}
    assert voices.turns[0].start_ms < 1000
    assert voices.turns[-1].end_ms > 23_000

    words_file = _run(context, "transcribe", input=audio, language="en", models=MODELS)
    path = _run(
        context,
        "transcript",
        input=context.storage.relative(words_file),
        speakers=context.storage.relative(turns_file),
    )
    made = TranscriptFile.model_validate_json(path.read_text(encoding="utf-8"))
    assert [segment.text for segment in made.segments][-1].endswith("small test.")
    assert made.segments[0].words[0].filler == Filler.SOUND
    assert {segment.speaker for segment in made.segments} == {0}
    assert made.speakers == 1
    assert len(made.runs) == 2
    assert made.marks


def test_nothing_is_sent_to_the_maker_of_the_speaker_model(
    context: Context, audio: str, speaker_model: Path
) -> None:
    from pyannote.audio.telemetry.metrics import is_metrics_enabled

    _run(context, "speakers", input=audio, speaker_count=1)
    assert is_metrics_enabled() is False


def test_the_meter_works_without_a_graphics_card() -> None:
    with gpu.MemoryMeter() as meter:
        pass
    assert meter.used_mb is None or meter.used_mb >= 0
