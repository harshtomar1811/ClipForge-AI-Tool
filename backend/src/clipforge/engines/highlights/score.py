"""One number for each clip, and the final choice.

Nothing here needs a model. That is why you can change the weights afterwards and
get a new ranking at once.
"""

import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from clipforge.core.config import REPOSITORY_ROOT
from clipforge.engines.errors import EngineError
from clipforge.engines.highlights.types import Criterion, Rating

WEIGHTS_FILE = REPOSITORY_ROOT / "config" / "highlights.toml"

# Two suggestions may share at most this part of the shorter one.
MOST_OVERLAP = 0.30

# How much of a score comes from the language model. The rest is measured.
MODEL_SHARE = {
    Criterion.HOOK: 1.0,
    Criterion.COMPLETENESS: 1.0,
    Criterion.INFORMATION: 1.0,
    Criterion.STANDALONE: 0.7,
    Criterion.EMOTION: 0.7,
    Criterion.ENDING: 0.7,
    Criterion.CLARITY: 0.0,
    Criterion.RELEVANCE: 0.0,
}


class Weights(BaseModel):
    """How much each question counts."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    hook: float = Field(default=0.22, ge=0, le=1)
    completeness: float = Field(default=0.18, ge=0, le=1)
    information: float = Field(default=0.15, ge=0, le=1)
    standalone: float = Field(default=0.15, ge=0, le=1)
    emotion: float = Field(default=0.10, ge=0, le=1)
    ending: float = Field(default=0.10, ge=0, le=1)
    clarity: float = Field(default=0.05, ge=0, le=1)
    relevance: float = Field(default=0.05, ge=0, le=1)

    @model_validator(mode="after")
    def _count_something(self) -> Self:
        if self.of(Criterion.RELEVANCE) == sum(self.of(c) for c in Criterion):
            raise ValueError("At least one question besides the topic must count.")
        return self

    def of(self, criterion: Criterion) -> float:
        value: float = getattr(self, criterion.value)
        return value


def load_weights(path: Path = WEIGHTS_FILE) -> Weights:
    """Read the weights file. A mistake in it gives a clear message."""
    try:
        content = tomllib.loads(path.read_text(encoding="utf-8"))
        return Weights.model_validate(content.get("weights", {}))
    except FileNotFoundError:
        return Weights()
    except (tomllib.TOMLDecodeError, ValidationError) as error:
        detail = (
            f"{'.'.join(map(str, error.errors()[0]['loc']))}: {error.errors()[0]['msg']}"
            if isinstance(error, ValidationError)
            else str(error)
        )
        raise EngineError("bad_weights", f"config\\{path.name} has a mistake. {detail}") from error


class Scored(Protocol):
    """What the final choice needs to know about a clip."""

    @property
    def start_ms(self) -> int: ...
    @property
    def end_ms(self) -> int: ...
    @property
    def measured(self) -> Mapping[Criterion, float]: ...
    @property
    def ratings(self) -> Mapping[Criterion, Rating]: ...
    @property
    def twins(self) -> Sequence[int]: ...


def combine(
    measured: Mapping[Criterion, float], ratings: Mapping[Criterion, Rating]
) -> dict[Criterion, float | None]:
    """The eight scores, from 0 to 1. A question without an answer is None."""
    scores: dict[Criterion, float | None] = {}
    for criterion in Criterion:
        value, rating = measured.get(criterion), ratings.get(criterion)
        if rating is None:
            scores[criterion] = value
        else:
            # 1 to 5 becomes 0 to 1.
            judged = (rating.rating - 1) / 4
            share = MODEL_SHARE[criterion] if value is not None else 1.0
            scores[criterion] = round(share * judged + (1 - share) * (value or 0.0), 4)
    return scores


def total_score(scores: Mapping[Criterion, float | None], weights: Weights) -> float:
    """From 0 to 100. Questions without an answer do not count, for or against."""
    known = [(weights.of(c), value) for c, value in scores.items() if value is not None]
    all_weights = sum(weight for weight, _ in known)
    if all_weights == 0:
        return 0.0
    return round(100 * sum(weight * value for weight, value in known) / all_weights, 1)


def overlap_share(a: Scored, b: Scored) -> float:
    """How much of the shorter clip lies inside the other one."""
    shared = min(a.end_ms, b.end_ms) - max(a.start_ms, b.start_ms)
    return max(0, shared) / min(a.end_ms - a.start_ms, b.end_ms - b.start_ms)


def choose(clips: Sequence[Scored], weights: Weights, wanted: int) -> list[int]:
    """The best clips, best first, without repetition.

    Clips that the model could not rate come last: their scores were measured in
    another way and cannot be compared.
    """
    measured_total = [total_score(clip.measured, weights) for clip in clips]
    totals = [total_score(combine(clip.measured, clip.ratings), weights) for clip in clips]
    order = sorted(
        range(len(clips)),
        # Equal scores are common, because the model knows only five steps. Then the
        # measured signals decide.
        key=lambda i: (not clips[i].ratings, -totals[i], -measured_total[i], clips[i].start_ms),
    )
    chosen: list[int] = []
    for index in order:
        clip = clips[index]
        if any(
            other in clip.twins or overlap_share(clip, clips[other]) > MOST_OVERLAP
            for other in chosen
        ):
            continue
        chosen.append(index)
        if len(chosen) == wanted:
            break
    return chosen
