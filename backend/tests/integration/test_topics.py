"""The model that compares the meaning of sentences, in a tiny version."""

from pathlib import Path

import numpy as np
import pytest

from clipforge.engines.highlights.topics import describe_meaning
from speech.mini_models import make_topics


@pytest.fixture(scope="module")
def model(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_topics(tmp_path_factory.mktemp("topics"))


def test_every_text_becomes_one_row_of_length_one(model: Path) -> None:
    texts = [f"sentence number {'abcdefgh'[n % 8]}" for n in range(70)]  # More than two batches.
    rows = describe_meaning(texts, model)
    assert rows.shape == (70, 16)
    assert rows.dtype == np.float32
    assert np.allclose(np.linalg.norm(rows, axis=1), 1, atol=1e-5)
    assert np.allclose(rows[0], rows[64], atol=1e-5)


def test_a_longer_neighbour_changes_nothing(model: Path) -> None:
    """Short texts are filled up to the longest one. The filling must not count."""
    alone = describe_meaning(["a short one"], model)[0]
    together = describe_meaning(["a short one", "a much longer sentence " * 20], model)[0]
    assert np.allclose(alone, together, atol=1e-5)


def test_very_long_texts_are_cut(model: Path) -> None:
    assert describe_meaning(["word " * 5_000], model).shape == (1, 16)
