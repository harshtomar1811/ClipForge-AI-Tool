"""Is every number, name and quote of a headline really in the clip?"""

import pytest

from clipforge.engines.highlights.honest import (
    find_problems,
    find_unsupported,
    shorten,
    tidy_headline,
)
from clipforge.engines.highlights.words import find_numbers
from clipforge.engines.speech.types import Language

ENGLISH = (
    "So I started my YouTube channel in 2019 with 300 rupees. My friend Rahul said nobody "
    "would watch. It's the AI that changed everything. You tube pays little."
)
HINDI = "मैंने 2019 में अपना चैनल सिर्फ तीन सौ रुपये से शुरू किया। मेरे दोस्त राहुल ने कहा कोई नहीं देखेगा।"
HINGLISH = (
    "Maine 2019 mein apna channel sirf teen sau rupaye se shuru kiya. "
    "Mere dost Rahul ne kaha koi nahi dekhega."
)


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("25% of 10,000.", {25, 10_000}),
        ("three hundred people", {300}),
        ("twenty-five and two", {25, 2}),
        ("two thousand twenty six", {2026}),
        ("₹1,00,000 lost", {100_000}),
        ("paanch lakh das hazaar", {510_000}),
        ("do sau rupaye", {200}),
        ("पाँच सौ लोग, १० लाख", {500, 1_000_000}),
        ("3.5 GB", {3.5}),
        # Everyday words that only look like numbers.
        ("one of them", set()),
        ("kar do bhai", set()),
    ],
)
def test_numbers_are_read_in_three_languages(text: str, numbers: set[float]) -> None:
    assert find_numbers(text) == numbers


@pytest.mark.parametrize(
    ("clip", "language", "headline"),
    [
        (ENGLISH, Language.ENGLISH, "Why Rahul said nobody would watch"),
        (ENGLISH, Language.ENGLISH, "Three hundred rupees and a channel"),
        (ENGLISH, Language.ENGLISH, "Starting YouTube in 2019 with 300 rupees"),
        (ENGLISH, Language.ENGLISH, "“Nobody would watch” said Rahul"),
        (ENGLISH, Language.ENGLISH, "The AI's big change"),
        (HINDI, Language.HINDI, "300 रुपये से चैनल कैसे शुरू किया"),
        (HINDI, Language.HINDI, "राहुल गलत था"),
        (HINGLISH, Language.HINGLISH, "300 rupaye se channel kaise shuru kiya?"),
    ],
)
def test_honest_headlines_pass(clip: str, language: Language, headline: str) -> None:
    assert find_problems(headline, clip, language) == []


@pytest.mark.parametrize(
    ("clip", "language", "headline", "complaint"),
    [
        (ENGLISH, Language.ENGLISH, "How Elon Musk started", "Elon, Musk"),
        (ENGLISH, Language.ENGLISH, "Modi explains YouTube", "Modi"),
        (ENGLISH, Language.ENGLISH, "He began with 500 rupees", "500"),
        (ENGLISH, Language.ENGLISH, "From 300 rupees to 1 million", "1,000,000"),
        (ENGLISH, Language.ENGLISH, "Seven lessons", "7"),
        (ENGLISH, Language.ENGLISH, "GPT-4 started a channel", "GPT-4"),
        (ENGLISH, Language.ENGLISH, "He said “never give up”", '"never give up"'),
        (HINDI, Language.HINDI, "मोदी ने बताया राज़", "मोदी"),
        (HINDI, Language.HINDI, "How I started", "Devanagari"),
        (HINGLISH, Language.HINGLISH, "Kya aap bhi Mumbai se hain?", "Mumbai"),
        (HINGLISH, Language.HINGLISH, "मैंने चैनल शुरू किया", "Roman"),
        (ENGLISH, Language.ENGLISH, "my friend " * 10, "too long"),
    ],
)
def test_invented_headlines_are_found(
    clip: str, language: Language, headline: str, complaint: str
) -> None:
    assert complaint in " ".join(find_problems(headline, clip, language))


def test_headlines_are_tidied() -> None:
    assert tidy_headline('1. "Why it works"  🔥 #viral\n') == "Why it works"
    assert tidy_headline('"Why" he said "no".') == '"Why" he said "no"'
    assert shorten("One two three, four five", 16) == "One two three…"
    assert shorten("Short.") == "Short."


def test_the_first_word_of_a_reason_is_no_name() -> None:
    reason = "Zorbing about a channel. Rahul did not believe in it."
    assert find_unsupported(reason, ENGLISH) == ["Zorbing"]
    assert find_unsupported(reason, ENGLISH, check_openers=False) == []
    assert find_unsupported("He met Modi.", ENGLISH, check_openers=False) == ["Modi"]
