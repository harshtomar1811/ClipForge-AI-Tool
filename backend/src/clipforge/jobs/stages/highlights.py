"""The stage that finds the best moments: story.json + audio.wav -> highlights.json."""

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from clipforge.engines.errors import EngineError
from clipforge.engines.highlights import judge as judging
from clipforge.engines.highlights.candidates import (
    Possible,
    describe_signals,
    find_possible,
    find_twins,
    make_short_list,
    strongest_sentence,
)
from clipforge.engines.highlights.honest import shorten
from clipforge.engines.highlights.score import Weights, choose
from clipforge.engines.highlights.topics import describe_meaning, find_topics
from clipforge.engines.highlights.types import Candidate, Headline, HighlightsFile, Story, Wish
from clipforge.engines.llm.ollama import ModelState, Ollama
from clipforge.engines.speech import voice
from clipforge.engines.speech.gpu import MemoryMeter, has_graphics_card
from clipforge.engines.speech.models import TOPIC_MODEL, ModelStore
from clipforge.engines.speech.types import RunReport
from clipforge.jobs.stages.base import Stage, StageContext
from clipforge.schemas.media import AssetResult
from clipforge.storage.files import move_into_place

logger = logging.getLogger(__name__)

# With fewer rated clips than this, a ranking would compare apples and oranges.
FEWEST_RATED = 0.5

MEASURED_ONLY = "Only measured signals were used."

# Ollama looks for the graphics card once, when it starts. If Windows is still busy
# then, it gives up and stays on the processor until somebody restarts it.
WITHOUT_CARD = (
    "Ollama did not use your graphics card, which takes about five times as long. Right-click "
    "the Ollama icon beside the clock, choose Quit, open Ollama again, and search again."
)


@dataclass(slots=True)
class _Judged:
    """How the work of the language model went."""

    notes: list[str] = field(default_factory=list)
    prompt_version: str | None = None
    summary: str = ""
    device: str = "Processor"
    gpu_memory_mb: int | None = None


def make_highlights(params: dict[str, Any], context: StageContext) -> dict[str, Any]:
    started = time.monotonic()
    story = Story.model_validate_json(
        context.storage.absolute(params["story"]).read_text(encoding="utf-8")
    )
    wish, weights = Wish.model_validate(params["wish"]), Weights.model_validate(params["weights"])
    notes: list[str] = []

    context.progress(0.0, "Looking for new topics")
    store = ModelStore(context.settings.model_dir)
    folder = store.path(TOPIC_MODEL.name) if store.is_installed(TOPIC_MODEL.name) else None
    if folder is None:
        notes.append(
            "The model that compares topics is not installed, so only spelling was compared. "
            "Run .\\clipforge models topics"
        )
    vectors = describe_meaning([s.text for s in story.sentences] + [wish.topic], folder)
    vectors, asked = vectors[:-1], vectors[-1]
    topics = find_topics(vectors)

    context.progress(0.05, "Measuring all possible clips")
    possible = find_possible(
        story,
        wish,
        weights,
        topics=topics,
        sound=voice.read_sound(context.storage.absolute(params["sound"]))
        if params["sound"]
        else None,
        closeness=vectors @ asked if wish.topic else None,
    )
    if not possible:
        raise EngineError(
            "no_clips",
            f"No part of this video fits {wish.min_ms // 1000} to {wish.max_ms // 1000} seconds. "
            "Choose other limits.",
        )
    clips = make_short_list(possible, weights, duration_ms=story.duration_ms, wanted=wish.wanted)
    texts = [_text(story, clip) for clip in clips]
    for clip, twins in zip(clips, find_twins(texts), strict=True):
        clip.twins = twins

    ollama = Ollama(
        context.settings.ollama_url,
        context.settings.language_model,
        only_cpu=context.settings.ai_device == "cpu",
    )
    state = ollama.look()
    if state.is_ready:
        judged = _judge(ollama, state, story, clips, topics, weights, wish, context)
    else:
        judged = _Judged(notes=[f"{state.problem} {MEASURED_ONLY}"])

    result = HighlightsFile(
        candidates=[
            Candidate(
                first=clip.first,
                last=clip.last,
                start_ms=clip.start_ms,
                end_ms=clip.end_ms,
                text=text,
                reason=clip.reason or describe_signals(clip.measured),
                measured=clip.measured,
                ratings=clip.ratings,
                headlines=_add_spoken_headline(story, clip),
                twins=clip.twins,
            )
            for clip, text in zip(clips, texts, strict=True)
        ],
        prompt_version=judged.prompt_version,
        summary=judged.summary,
        possible=len(possible),
        run=RunReport(
            model=state.title if judged.prompt_version else "Measured signals",
            device=judged.device,
            seconds=round(time.monotonic() - started, 1),
            gpu_memory_mb=judged.gpu_memory_mb,
            notes=[*notes, *judged.notes],
        ),
    )
    output = context.storage.absolute(params["output"])
    temporary = context.temporary_dir / output.name
    temporary.write_text(result.model_dump_json(), encoding="utf-8")
    size = temporary.stat().st_size
    move_into_place(temporary, output)
    return AssetResult(path=context.storage.relative(output), size_bytes=size).model_dump()


def _judge(
    ollama: Ollama,
    state: ModelState,
    story: Story,
    clips: list[Possible],
    topics: list[int],
    weights: Weights,
    wish: Wish,
    context: StageContext,
) -> _Judged:
    """Rate every clip of the short list, then write headlines for the best ones."""
    outcome = _Judged(notes=[state.warning] if state.warning else [])
    judge = judging.Judge(
        lambda messages, shape, longest: _ask_twice(ollama, messages, shape, longest), story
    )
    rated = 0
    try:
        with MemoryMeter(enabled=context.settings.ai_device != "cpu") as meter:
            context.progress(0.08, f"Loading {ollama.model}")
            judge.summarise(topics)
            for number, clip in enumerate(clips):
                context.progress(
                    0.1 + 0.7 * number / len(clips), f"Reading clip {number + 1} of {len(clips)}"
                )
                clip.ratings, clip.reason = judge.rate(clip.first, clip.last)
                rated += bool(clip.ratings)
            if memory := ollama.memory_use():
                outcome.device = memory.device
                outcome.gpu_memory_mb = memory.graphics_bytes // 1024**2
                if (
                    memory.graphics_bytes == 0
                    and context.settings.ai_device != "cpu"
                    and has_graphics_card()
                ):
                    outcome.notes.append(WITHOUT_CARD)
            if rated >= FEWEST_RATED * len(clips):
                # Twice as many as you want, so that other weights find headlines too.
                best = choose(clips, weights, 2 * wish.wanted)
                for number, index in enumerate(best):
                    context.progress(0.8 + 0.19 * number / len(best), "Writing headlines")
                    clip = clips[index]
                    clip.headlines = judge.write_headlines(clip.first, clip.last)
        if meter.used_mb:
            # Measured for the whole card, so it includes what Ollama needs to calculate.
            outcome.gpu_memory_mb = meter.used_mb
    except EngineError as error:
        logger.warning("The language model stopped answering", exc_info=True)
        outcome.notes.append(f"{error.message} It stopped after {rated} of {len(clips)} clips.")
    finally:
        ollama.unload()

    if rated < FEWEST_RATED * len(clips):
        for clip in clips:
            clip.ratings, clip.reason, clip.headlines = {}, "", []
        outcome.notes.append(f"Too few clips could be rated. {MEASURED_ONLY}")
        return outcome
    if rated < len(clips):
        outcome.notes.append(
            f"{len(clips) - rated} of {len(clips)} clips could not be rated. They come last."
        )
    outcome.prompt_version, outcome.summary = judging.PROMPT_VERSION, judge.summary
    return outcome


def _ask_twice(
    ollama: Ollama, messages: list[dict[str, str]], shape: dict[str, object], longest: int
) -> str:
    """One pause and a second try, for example while Ollama updates itself."""
    try:
        return ollama.chat(messages, shape=shape, longest_answer=longest)
    except EngineError as error:
        logger.warning("Asking the language model again: %s", error.message)
        time.sleep(2)
        return ollama.chat(messages, shape=shape, longest_answer=longest)


def _text(story: Story, clip: Possible) -> str:
    return " ".join(sentence.text for sentence in story.sentences[clip.first : clip.last + 1])


def _add_spoken_headline(story: Story, clip: Possible) -> list[Headline]:
    """There is always one headline that cannot be wrong: a sentence from the clip."""
    sentence = strongest_sentence(story.sentences[clip.first : clip.last + 1])
    spoken = Headline(text=shorten(sentence.rstrip(".,;।")), source="speaker")
    others = [h for h in clip.headlines if h.text.casefold() != spoken.text.casefold()]
    return [*others, spoken]


STAGES = (Stage("highlights", make_highlights),)
