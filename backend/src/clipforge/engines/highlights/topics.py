"""Finds where the video begins to talk about something else.

A small model turns every sentence into a list of 384 numbers, so that sentences with
a similar meaning get similar numbers. Where the sentences before a point and the
sentences after it have little in common, a new topic probably begins. This idea is
called TextTiling.
"""

import logging
import zlib
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import numpy.typing as npt

from clipforge.engines.speech.text import normalise

logger = logging.getLogger(__name__)

Vectors = npt.NDArray[np.float32]

# How many sentences on each side are compared.
NEIGHBOURS = 5
SHORTEST_TOPIC = 5

_BATCH = 32
_LONGEST_TEXT = 256
_SIMPLE_SIZE = 2048


def describe_meaning(texts: Sequence[str], folder: Path | None) -> Vectors:
    """One row of numbers for each text. Without the model, spelling is compared."""
    if folder is None:
        return _describe_spelling(texts)
    import torch
    from transformers import AutoModel, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(folder)
    model = AutoModel.from_pretrained(folder).eval()
    rows = []
    with torch.inference_mode():
        for begin in range(0, len(texts), _BATCH):
            batch = tokenizer(
                # This model was trained with this word before every text.
                [f"query: {text}" for text in texts[begin : begin + _BATCH]],
                max_length=_LONGEST_TEXT,
                padding=True,
                truncation=True,
                return_tensors="pt",
            )
            states = model(**batch).last_hidden_state
            mask = batch["attention_mask"][..., None]
            # The average over all real words, without the empty places.
            rows.append(((states * mask).sum(1) / mask.sum(1)).float().numpy())
    return _scale(np.concatenate(rows).astype(np.float32))


def _describe_spelling(texts: Sequence[str]) -> Vectors:
    """Counts groups of letters. Knows no meaning, but finds repeated words in any
    language, also when the ending changes."""
    rows = np.zeros((len(texts), _SIMPLE_SIZE), dtype=np.float32)
    for row, text in zip(rows, texts, strict=True):
        for word in map(normalise, text.split()):
            padded = f" {word} "
            for index in range(len(padded) - 3):
                row[zlib.crc32(padded[index : index + 4].encode()) % _SIMPLE_SIZE] += 1
    return _scale(rows)


def _scale(rows: Vectors) -> Vectors:
    lengths = np.linalg.norm(rows, axis=-1, keepdims=True)
    scaled: Vectors = rows / np.maximum(lengths, 1e-9)
    return scaled


def find_topics(vectors: Vectors) -> list[int]:
    """The number of the first sentence of every topic."""
    count = len(vectors)
    if count < 2 * SHORTEST_TOPIC:
        return [0]
    likeness = np.array(
        [
            float(
                _scale(vectors[max(0, cut - NEIGHBOURS) : cut].mean(0))
                @ _scale(vectors[cut : cut + NEIGHBOURS].mean(0))
            )
            for cut in range(1, count)
        ]
    )
    # How deep is the valley? Measured from the nearest hill on both sides.
    depth = np.zeros(count)
    for index, value in enumerate(likeness):
        left = right = index
        while left > 0 and likeness[left - 1] >= likeness[left]:
            left -= 1
        while right + 1 < len(likeness) and likeness[right + 1] >= likeness[right]:
            right += 1
        depth[index + 1] = likeness[left] + likeness[right] - 2 * value

    limit = depth[1:].mean() + depth[1:].std() / 2
    topics = [0]
    for cut in np.argsort(-depth, kind="stable"):
        if depth[cut] <= limit:
            break
        if count - cut >= SHORTEST_TOPIC and all(abs(cut - t) >= SHORTEST_TOPIC for t in topics):
            topics.append(int(cut))
    return sorted(topics)
