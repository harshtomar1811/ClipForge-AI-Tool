"""The stages that turn sound into a transcript.

    transcribe   audio.wav -> words.json       what was said, and when
    speakers     audio.wav -> speakers.json    who spoke when
    transcript   both      -> transcript.json  sentences with speakers and marks

The heavy libraries are imported inside the engines, only when a stage runs.
"""

import logging
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from clipforge.engines.errors import EngineError
from clipforge.engines.speech import assemble, gpu, voice
from clipforge.engines.speech.models import (
    CPU_ENGLISH_MODEL,
    DETECTION_MODELS,
    SPEAKER_MODEL,
    TRANSCRIPTION_MODELS,
    ModelStore,
)
from clipforge.engines.speech.speakers import separate_speakers
from clipforge.engines.speech.transcribe import (
    detect_language,
    fit_to_speech,
    move_borders,
    open_model,
    transcribe,
)
from clipforge.engines.speech.types import (
    Language,
    RunReport,
    Span,
    SpeakersFile,
    TranscriptFile,
    Word,
    WordsFile,
)
from clipforge.jobs.stages.base import Stage, StageContext
from clipforge.schemas.media import AssetResult
from clipforge.storage.files import move_into_place

logger = logging.getLogger(__name__)


def make_words(params: dict[str, Any], context: StageContext) -> dict[str, Any]:
    """Recognise the words. Finds the language first if you did not choose one."""
    store = ModelStore(context.settings.model_dir)
    context.progress(0.0, "Finding the parts with speech")
    sound = voice.read_sound(context.storage.absolute(params["input"]))
    speech = voice.find_speech(sound)
    if chosen := params.get("only"):
        # `.\\clipforge evaluate` compares models on the sentences that you checked.
        speech = [Span.model_validate(span) for span in chosen]
    clips = voice.make_clips(speech, voice.length_ms(sound))
    if not clips:
        raise EngineError("no_speech", "Nobody speaks in this video, so there is no transcript.")

    can_use_gpu = _gpu_works_for_whisper(context)
    scores: dict[str, float] = {}
    if params["language"] == "auto":
        context.progress(0.01, "Finding out the language")
        language, scores = _find_language(store, sound, clips, context, can_use_gpu)
    else:
        language = Language(params["language"])

    model = TRANSCRIPTION_MODELS[params["models"][language]]
    notes = []
    if (
        not can_use_gpu
        and language == Language.ENGLISH
        and store.is_installed(CPU_ENGLISH_MODEL)
        and not chosen
    ):
        model = TRANSCRIPTION_MODELS[CPU_ENGLISH_MODEL]
        notes.append("Without the graphics card, a smaller and less exact model is used.")
    folder = store.require(model.name)

    def work(attempt: gpu.Attempt) -> list[Word]:
        context.progress(0.02, "Loading the speech model")
        with open_model(folder, attempt) as whisper:
            return transcribe(
                whisper,
                sound,
                clips,
                language=model.spoken_as or language,
                batch_size=attempt.batch_size,
                on_progress=lambda f: context.progress(0.05 + 0.94 * f, "Writing down the words"),
            )

    attempts = gpu.plan_attempts(
        context.settings.ai_device, gpu_works=can_use_gpu, batch_size=model.batch_size
    )
    words, outcome = gpu.run_with_fallback(attempts, work)
    words = move_borders(fit_to_speech(words, speech), model.early_ms)
    if not words:
        raise EngineError("no_speech", "The speech in this video could not be understood.")
    return _save(
        context,
        params,
        WordsFile(
            language=language,
            language_scores=scores,
            words=words,
            speech=speech,
            duration_ms=voice.length_ms(sound),
            run=_report(store.describe(model.name), outcome, notes),
        ),
    )


def _gpu_works_for_whisper(context: StageContext) -> bool:
    if context.settings.ai_device == "cpu":
        return False
    gpu.load_cuda_files()
    import ctranslate2

    return ctranslate2.get_cuda_device_count() > 0 and gpu.has_cuda_files()


def _find_language(
    store: ModelStore,
    sound: voice.Sound,
    clips: list[Any],
    context: StageContext,
    can_use_gpu: bool,
) -> tuple[Language, dict[str, float]]:
    name = next((n for n in DETECTION_MODELS if store.is_installed(n)), DETECTION_MODELS[0])
    folder = store.require(name)

    def work(attempt: gpu.Attempt) -> tuple[Language, dict[str, float]]:
        with open_model(folder, attempt) as whisper:
            return detect_language(whisper, sound, clips)

    attempts = gpu.plan_attempts(context.settings.ai_device, gpu_works=can_use_gpu, batch_size=1)
    found, _ = gpu.run_with_fallback(attempts, work)
    return found


def make_speakers(params: dict[str, Any], context: StageContext) -> dict[str, Any]:
    """Find out who speaks when."""
    store = ModelStore(context.settings.model_dir)
    folder = store.require(SPEAKER_MODEL.name)
    context.progress(0.0, "Loading the speaker model")
    sound = voice.read_sound(context.storage.absolute(params["input"]))
    import torch

    turns, outcome = gpu.run_with_fallback(
        gpu.plan_attempts(
            context.settings.ai_device, gpu_works=torch.cuda.is_available(), batch_size=8
        ),
        lambda attempt: separate_speakers(
            sound,
            folder,
            attempt=attempt,
            speakers=params["speaker_count"],
            on_progress=lambda f: context.progress(f, "Comparing the voices"),
        ),
    )
    run = _report(store.describe(SPEAKER_MODEL.name), outcome, [])
    return _save(context, params, SpeakersFile(turns=turns, run=run))


def make_transcript(params: dict[str, Any], context: StageContext) -> dict[str, Any]:
    """Join words and speakers into sentences. Takes less than a second."""
    heard = WordsFile.model_validate_json(
        context.storage.absolute(params["input"]).read_text(encoding="utf-8")
    )
    turns, runs = [], [heard.run]
    if params["speakers"] is not None:
        voices = SpeakersFile.model_validate_json(
            context.storage.absolute(params["speakers"]).read_text(encoding="utf-8")
        )
        turns, runs = voices.turns, [heard.run, voices.run]
    speakers = assemble.assign_speakers(heard.words, turns) if turns else [0 for _ in heard.words]
    segments = assemble.build_segments(heard.words, speakers, heard.language)
    used = {segment.speaker for segment in segments if segment.speaker is not None}
    return _save(
        context,
        params,
        TranscriptFile(
            language=heard.language,
            duration_ms=heard.duration_ms,
            speakers=max(used, default=0) + 1,
            segments=segments,
            marks=assemble.find_marks(heard.words, heard.speech, heard.duration_ms),
            runs=runs,
        ),
    )


def _report(model: str, outcome: gpu.Outcome, notes: list[str]) -> RunReport:
    return RunReport(
        model=model,
        device=outcome.device,
        seconds=outcome.seconds,
        gpu_memory_mb=outcome.gpu_memory_mb,
        notes=[*notes, *outcome.notes],
    )


def _save(context: StageContext, params: dict[str, Any], content: BaseModel) -> dict[str, Any]:
    output: Path = context.storage.absolute(params["output"])
    temporary = context.temporary_dir / output.name
    temporary.write_text(content.model_dump_json(), encoding="utf-8")
    size = temporary.stat().st_size
    move_into_place(temporary, output)
    return AssetResult(path=context.storage.relative(output), size_bytes=size).model_dump()


STAGES = (
    Stage("transcribe", make_words),
    Stage("speakers", make_speakers),
    Stage("transcript", make_transcript),
)
