"""The formula, the weights file and the final choice."""

import itertools
import random
from pathlib import Path

import pytest
from pydantic import ValidationError

from clipforge.engines.errors import EngineError
from clipforge.engines.highlights.score import (
    MOST_OVERLAP,
    Weights,
    choose,
    combine,
    load_weights,
    overlap_share,
    total_score,
)
from clipforge.engines.highlights.types import Candidate, Criterion, Rating


def _clip(
    start: int, end: int, value: float = 0.5, *, rating: int | None = 3, twins: tuple[int, ...] = ()
) -> Candidate:
    return Candidate(
        **{"first": 0, "last": 0, "text": "", "reason": ""},
        start_ms=start * 1000,
        end_ms=end * 1000,
        measured=dict.fromkeys(Criterion, value),
        ratings={} if rating is None else {Criterion.HOOK: Rating(rating=rating, quote="a")},
        twins=list(twins),
    )


def test_the_worked_example_of_the_manual() -> None:
    scores = dict(zip(Criterion, (0.75, 0.75, 0.5, 0.75, 0.25, 1.0, 0.9, 0.6), strict=True))
    # The manual shows this as 69.
    assert total_score(scores, Weights()) == pytest.approx(68.75, abs=0.06)


def test_only_the_relation_of_the_weights_matters() -> None:
    scores = dict(zip(Criterion, (0.9, 0.1, 0.5, 0.2, 0.8, 0.3, 0.6, 0.7), strict=True))
    half = Weights(**{name: value / 2 for name, value in Weights().model_dump().items()})
    assert total_score(scores, half) == total_score(scores, Weights())


def test_a_question_without_an_answer_does_not_count() -> None:
    scores = dict.fromkeys(Criterion, 0.8) | {Criterion.RELEVANCE: None}
    assert total_score(scores, Weights()) == 80.0


def test_model_and_measurement_are_mixed_where_the_plan_says_so() -> None:
    measured = dict.fromkeys(Criterion, 1.0)
    ratings = {
        Criterion.HOOK: Rating(rating=1, quote="a"),
        Criterion.ENDING: Rating(rating=1, quote="a"),
    }
    scores = combine(measured, ratings)
    assert scores[Criterion.HOOK] == 0.0  # Only the model.
    assert scores[Criterion.ENDING] == pytest.approx(0.3)  # 30% measured.
    assert scores[Criterion.EMOTION] == 1.0  # The model gave no usable answer.


def test_the_weights_file_is_read_and_its_mistakes_are_explained(tmp_path: Path) -> None:
    assert load_weights() == Weights()  # The file in the project has the default values.
    file = tmp_path / "highlights.toml"
    assert load_weights(file) == Weights()
    file.write_text("[weights]\nhook = 1.0\nemotion = 0\n", encoding="utf-8")
    assert (load_weights(file).hook, load_weights(file).emotion) == (1.0, 0.0)
    for wrong in ("[weights]\nhok = 1", "[weights]\nhook = 5", "[weights\n"):
        file.write_text(wrong, encoding="utf-8")
        with pytest.raises(EngineError, match=r"highlights\.toml has a mistake"):
            load_weights(file)


def test_weights_must_count_something() -> None:
    nothing = dict.fromkeys(Weights().model_dump(), 0.0)
    with pytest.raises(ValidationError):
        Weights(**nothing)
    with pytest.raises(ValidationError):
        Weights(**nothing | {"relevance": 1.0})


def test_the_best_clips_are_chosen_without_overlap() -> None:
    clips = [
        _clip(0, 30, 0.9),
        _clip(20, 50, 0.8),  # A third of it lies in the clip before.
        _clip(22, 52, 0.7),  # 27% is allowed.
        _clip(100, 120, 0.6),
        _clip(200, 220, 0.5, twins=(0,)),  # Says the same as the first one.
    ]
    assert choose(clips, Weights(), 10) == [0, 2, 3]
    assert choose(clips, Weights(), 2) == [0, 2]


def test_clips_without_a_rating_come_last() -> None:
    clips = [_clip(0, 20, 1.0, rating=None), _clip(30, 50, 0.1, rating=1)]
    assert choose(clips, Weights(), 10) == [1, 0]


def test_equal_ratings_are_ordered_by_the_measurements() -> None:
    first, second = _clip(0, 20, 0.0, rating=5), _clip(30, 50, 0.0, rating=5)
    second.measured[Criterion.HOOK] = 1.0  # Not part of the score, because it was rated.
    assert choose([first, second], Weights(), 10) == [1, 0]


def test_no_choice_ever_overlaps_too_much() -> None:
    rng = random.Random(4)  # noqa: S311
    for _ in range(50):
        clips = [
            _clip(start, start + rng.randint(15, 90), rng.random(), rating=rng.randint(1, 5))
            for start in (rng.randint(0, 900) for _ in range(40))
        ]
        chosen = [clips[index] for index in choose(clips, Weights(), 10)]
        assert all(
            overlap_share(a, b) <= MOST_OVERLAP for a, b in itertools.combinations(chosen, 2)
        )
