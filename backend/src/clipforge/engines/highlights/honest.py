"""Checks that a headline promises only what the clip contains.

A language model easily adds a famous name or a round number, because such headlines
are common in its training texts. Every number, name and quoted phrase must therefore
appear in the transcript of the clip itself.
"""

import itertools
import re

from clipforge.engines.highlights.words import COMMON, find_numbers, word_set
from clipforge.engines.speech.text import distance_inside, normalise
from clipforge.engines.speech.types import Language

LONGEST_HEADLINE = 90

_QUOTED = re.compile(r"[\"“”„«]([^\"“”„«»]+)[\"“”»]|[‘]([^‘’]+)[’]")  # noqa: RUF001
_ENDS_SENTENCE = re.compile(r"[.!?:।|–—-]$")  # noqa: RUF001
_HINDI = re.compile(r"[\u0900-\u097f]")
_LATIN = re.compile(r"[A-Za-z]")

# Capital letters are normal here, at the beginning of a headline.
_OPENERS = word_set(
    "stop never always avoid try learn meet watch listen remember forget start use make "
    "find turn keep every each most many few some nobody everyone someone inside behind "
    "before after until while without during between against again still even ever "
    "should could would will were was did does has had have can't won't don't didn't isn't "
    "aren't doesn't shouldn't here's there's what's who's let's you'll we'll they'll i'll "
    "simple easy hard real true new old big small better best worst first last next only "
    "sabse asli sirf aise kaise kyon kyun jab agar kabhi har apna apni apne ab aaj kal"
)

# Small Hindi words that say nothing about facts, besides the ones in COMMON.
_HINDI_HELPERS = word_set(
    "अब आज कल हर सिर्फ केवल सबसे कभी जानिए जानें देखिए देखें सुनिए समझिए बताया बताई "
    "बात बातें तरीका तरीके वजह कारण राज़ असली सही गलत बड़ी बड़ा बड़े छोटी छोटा छोटे "
    "कैसी किस किसी किसने जाए जाता जाती सकता सकते सकती चाहिए करें करो न ना वाला वाली वाले"
)


def find_unsupported(headline: str, clip: str, *, check_openers: bool = True) -> list[str]:
    """The numbers, names and quotes that are not in the clip.

    The first word of a sentence has a capital letter, so it looks like a name. With
    `check_openers`, only everyday words are accepted there.
    """
    problems = []
    if missing := find_numbers(headline) - find_numbers(clip):
        problems += [f"{number:,.10g}" for number in sorted(missing)]

    words = clip.split()
    known = {normalise(word) for word in words}
    # "YouTube" is often written as "You Tube", and the other way round.
    known |= {normalise(a + b) for a, b in itertools.pairwise(words)}
    known |= {part for word in words for part in _parts(word)}
    begins = True
    for word in headline.split():
        plain = re.sub(r"['’]s\b", "", word)  # noqa: RUF001
        # "Three" has a capital letter, but was already checked as a number.
        is_number_word = plain.isalpha() and bool(find_numbers(plain))
        is_free = is_number_word or (begins and not check_openers)
        if not is_free and not _is_supported(plain, known, begins=begins):
            problems.append(word.strip("\"“”'‘’.,!?:;()।"))  # noqa: RUF001
        begins = bool(_ENDS_SENTENCE.search(word))

    for match in _QUOTED.finditer(headline):
        quote = match[1] or match[2]
        if distance_inside(quote.split(), words) > 0:
            problems.append(f'"{quote}"')
    return list(dict.fromkeys(problem for problem in problems if problem))


def _parts(word: str) -> list[str]:
    return [normalise(part) for part in re.split(r"[-–—/]", word)]  # noqa: RUF001


def _is_supported(word: str, known: set[str], *, begins: bool) -> bool:
    parts = [part for part in _parts(word) if part]
    if not parts or normalise(word) in known or all(part in known for part in parts):
        return True
    if all(part in COMMON for part in parts):
        return True
    if _HINDI.search(word):
        # Hindi has no capital letters, so a name looks like any other word. Every
        # word that carries meaning must come from the clip. Endings may differ.
        return all(part in _HINDI_HELPERS or _has_same_beginning(part, known) for part in parts)
    if not any(letter.isupper() for letter in word):
        return True
    # The first word has a capital letter in any case. It is only accepted if it is an
    # everyday word, or another form of a word in the clip, as "Starting" and "started".
    is_form = len(parts[0]) >= 6 and _has_same_beginning(parts[0], known, ending=3)
    return begins and word[1:].islower() and (parts[0] in _OPENERS or is_form)


def _has_same_beginning(word: str, known: set[str], *, ending: int = 2) -> bool:
    length = max(3, len(word) - ending)
    return len(word) >= 3 and any(other[:length] == word[:length] for other in known)


def find_problems(headline: str, clip: str, language: Language) -> list[str]:
    """Everything that is wrong with a headline, as short instructions for the model."""
    problems = []
    if len(headline) > LONGEST_HEADLINE:
        problems.append("it is too long")
    is_hindi = len(_HINDI.findall(headline)) > len(_LATIN.findall(headline))
    if is_hindi != (language == Language.HINDI):
        letters = "Devanagari" if language == Language.HINDI else "Roman"
        problems.append(f"it is not written in {letters} letters")
    if unsupported := find_unsupported(headline, clip):
        problems.append(f"the clip does not contain: {', '.join(unsupported)}")
    return problems


def tidy_headline(text: str) -> str:
    """Without line breaks, hashtags, emojis, numbering, and marks around the text."""
    text = re.sub(r"#\w+", "", " ".join(text.split()))
    text = "".join(c for c in text if c.isprintable() and ord(c) < 0x2190)
    text = re.sub(r"^\s*(?:\d+[.)]\s+|[-*•]\s+)", "", text).strip()
    if len(text) > 1 and text[0] in "\"“'" and text[-1] in "\"”'" and not _inner_quotes(text):
        text = text[1:-1].strip()
    return text.rstrip(".")


def _inner_quotes(text: str) -> bool:
    return any(mark in text[1:-1] for mark in '"“”')


def shorten(text: str, longest: int = LONGEST_HEADLINE) -> str:
    """Cut a text at a word if it is too long."""
    text = " ".join(text.split())
    if len(text) <= longest:
        return text
    return f"{text[: longest - 1].rsplit(' ', 1)[0].rstrip(',;:')}…"
