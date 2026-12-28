"""Compares texts word by word: for accuracy, and to keep times after a correction."""

import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

# Two ways to write the same Hindi sound. People and models mix them freely.
_SAME_IN_HINDI = str.maketrans({"\u0901": "\u0902", "\u093c": None, "\u200c": None, "\u200d": None})


def normalise(word: str) -> str:
    """A word without capitals, accents of style, and punctuation."""
    text = unicodedata.normalize("NFD", word.casefold()).translate(_SAME_IN_HINDI)
    # Hindi vowel signs are "marks" (M). They belong to the word and must stay.
    letters = "".join(c for c in text if unicodedata.category(c)[0] in "LNM")
    return unicodedata.normalize("NFC", letters)


def split_words(text: str) -> list[str]:
    return [word for word in text.split() if normalise(word)]


@dataclass(frozen=True, slots=True)
class Pair:
    """A word of the old text and the word of the new text at the same place."""

    old: int | None
    new: int | None
    is_same: bool


def align(old: Sequence[str], new: Sequence[str]) -> list[Pair]:
    """Match two word lists with as few changes as possible (Levenshtein).

    The table holds the lowest number of changes for every pair of beginnings. The
    way back through the table shows which words belong together.
    """
    old_keys, new_keys = [normalise(w) for w in old], [normalise(w) for w in new]
    costs = [list(range(len(new) + 1))]
    for i, old_key in enumerate(old_keys, start=1):
        above, row = costs[-1], [i]
        for j, new_key in enumerate(new_keys, start=1):
            swap = above[j - 1] + (old_key != new_key)
            row.append(min(swap, above[j] + 1, row[j - 1] + 1))
        costs.append(row)

    pairs = []
    i, j = len(old), len(new)
    while i or j:
        is_same = bool(i and j) and old_keys[i - 1] == new_keys[j - 1]
        if i and j and costs[i][j] == costs[i - 1][j - 1] + (not is_same):
            pairs.append(Pair(i - 1, j - 1, is_same))
            i, j = i - 1, j - 1
        elif i and costs[i][j] == costs[i - 1][j] + 1:
            pairs.append(Pair(i - 1, None, False))
            i -= 1
        else:
            pairs.append(Pair(None, j - 1, False))
            j -= 1
    return pairs[::-1]


@dataclass(frozen=True, slots=True)
class WordErrors:
    """The word error rate: wrong, missing and extra words per correct word."""

    words: int = 0
    errors: int = 0

    @property
    def rate(self) -> float | None:
        return self.errors / self.words if self.words else None

    def __add__(self, other: "WordErrors") -> "WordErrors":
        return WordErrors(self.words + other.words, self.errors + other.errors)


def count_errors(correct: str, written: str) -> WordErrors:
    truth, guess = split_words(correct), split_words(written)
    wrong = sum(not pair.is_same for pair in align(truth, guess))
    return WordErrors(len(truth), wrong)


def distance_inside(part: Sequence[str], whole: Sequence[str]) -> int:
    """How many words must change so that `part` appears somewhere inside `whole`.

    0 means it is there, word for word. The same table as in `align`, but beginning
    and ending anywhere costs nothing.
    """
    part_keys, whole_keys = [normalise(w) for w in part], [normalise(w) for w in whole]
    above = [0] * (len(whole_keys) + 1)
    for i, key in enumerate(part_keys, start=1):
        row = [i]
        for j, other in enumerate(whole_keys, start=1):
            row.append(min(above[j - 1] + (key != other), above[j] + 1, row[j - 1] + 1))
        above = row
    return min(above)
