"""Words that say something about a sentence, in English, Hindi and Hinglish.

All three share one list. Speakers mix the languages freely, and the lists are only
hints: each one moves a score a little and never decides alone.
"""

import re
import unicodedata
from collections.abc import Sequence

from clipforge.engines.speech.text import normalise

Phrases = frozenset[tuple[str, ...]]


def _phrases(text: str) -> Phrases:
    return frozenset(tuple(normalise(word) for word in part.split()) for part in text.split("|"))


# A sentence that begins like this continues something you did not hear.
DANGLING = _phrases(
    "so that|because|and|but|or|which|then|also|as i said|as he said|as she said|as we said|"
    "like i said|that is why|that's why|this is why|in that case|on the other hand|"
    "for example|therefore|however|"
    "kyunki|kyonki|aur|lekin|par|magar|isliye|toh phir|phir|jaise maine kaha|jaise ki|"
    "warna|ya phir|"
    "क्योंकि|और|लेकिन|पर|मगर|इसलिए|तो फिर|फिर|जैसे मैंने कहा|जैसे कि|वरना|या फिर"
)

# Points to something that was named before.
POINTING = _phrases(
    "he|she|they|it|this|that|these|those|him|her|them|his|their|there|"
    "woh|wo|usne|unhone|uska|uski|unka|unki|iska|iski|yeh|ye|us|wahan|"
    "वह|वो|उसने|उन्होंने|उसका|उसकी|उनका|उनकी|इसका|इसकी|यह|ये|उस|वहाँ"
)

# The answer to a question that is not in the clip.
ANSWERING = _phrases(
    "yes|yeah|no|exactly|right|correct|sure|absolutely|of course|okay|ok|"
    "haan|haanji|nahi|nahin|bilkul|sahi|theek hai|accha|"
    "हाँ|हां|नहीं|बिल्कुल|बिलकुल|सही|ठीक है|अच्छा"
)

# Hindi speakers often leave out the question mark, and so do speech models.
ASKING = _phrases(
    "why|how|what|who|when|where|which|do you|did you|have you|are you|can you|would you|"
    "is it|is there|what if|"
    "kya|kyun|kyon|kaise|kaun|kab|kahan|kitna|kitne|kitni|"
    "क्या|क्यों|कैसे|कौन|कब|कहाँ|कितना|कितने|कितनी"
)

# Surprise, tension, conviction.
STRONG = _phrases(
    "secret|mistake|mistakes|wrong|never|nobody|everyone|biggest|worst|best|truth|problem|danger|"
    "dangerous|surprised|surprising|shocked|crazy|amazing|incredible|fail|failed|failure|lost|"
    "stop|must|love|hate|afraid|scared|cry|cried|money|impossible|suddenly|changed|"
    "galti|galat|kabhi|koi nahi|sabse|sach|sachai|raaz|khatra|darr|pagal|paisa|paise|"
    "nuksaan|fayda|zindagi|badal|achanak|mushkil|kamaal|"
    "गलती|गलत|कभी|कोई नहीं|सबसे|सच|सच्चाई|राज़|खतरा|डर|पागल|पैसा|पैसे|"
    "नुकसान|फायदा|ज़िंदगी|बदल|अचानक|मुश्किल|कमाल"
)


def word_set(text: str) -> frozenset[str]:
    return frozenset(normalise(word) for word in text.split())


# Carry almost no meaning of their own. Used to compare what two clips talk about.
COMMON = word_set(
    "a an the and or but if so as of in on at to for from with by about into over than then "
    "is are was were be been being am do does did have has had will would can could should "
    "may might must i you he she it we they me him her us them my your his its our their this "
    "that these those there here what which who when where why how not no yes just very really "
    "also only all any some more most much many one like get got go going know think say said "
    "because up out well now i'm it's don't that's you're we're they're i've can't "
    "hai hain tha thi the ho hota hoti hote raha rahi rahe ka ki ke ko se mein me main par pe "
    "ne aur ya lekin toh to bhi hi kya kyun kaise jo woh wo yeh ye is us in un ek kar karna "
    "karte karta karti kiya gaya gayi gaye liye saath apne apna apni aap hum tum mujhe aapko "
    "nahi nahin haan matlab yaani phir jab tab agar kuch koi sab bahut "
    "है हैं था थी थे हो होता होती होते रहा रही रहे का की के को से में मैं पर ने और या लेकिन तो भी "
    "ही क्या क्यों कैसे जो वह वो यह ये इस उस इन उन एक कर करना करते करता करती किया गया गयी गई गए "
    "लिए साथ अपने अपना अपनी आप हम तुम मुझे आपको नहीं हाँ मतलब यानी फिर जब तब अगर कुछ कोई सब बहुत"
)


def _counted(text: str, first: int = 1, step: int = 1) -> dict[str, int]:
    """Numbers in a row. A slash separates spellings of the same number."""
    return {
        normalise(spelling): first + step * place
        for place, words in enumerate(text.split())
        for spelling in words.split("/")
    }


_ONES = {
    **_counted("one two three four five six seven eight nine ten eleven twelve thirteen"),
    **_counted("fourteen fifteen sixteen seventeen eighteen nineteen", 14),
    **_counted("ek do teen char/chaar paanch/panch chhe/chhah/cheh saat aath nau das/dus"),
    **_counted("gyarah barah", 11),
    **_counted("pandrah bees pachees tees", 15, 5),
    **_counted("chalis/chaalis pachas/pachaas saath sattar assi nabbe", 40, 10),
    **_counted("एक दो तीन चार पाँच छह/छः सात आठ नौ दस ग्यारह बारह"),
    **_counted("पंद्रह बीस पच्चीस तीस", 15, 5),
    **_counted("चालीस पचास साठ सत्तर अस्सी नब्बे", 40, 10),
}
_TENS = _counted("twenty thirty forty fifty sixty seventy eighty ninety", 20, 10)
_TIMES = {
    **dict.fromkeys(word_set("hundred sau सौ"), 100),
    **dict.fromkeys(word_set("thousand hazaar hazar हज़ार"), 1_000),
    **dict.fromkeys(word_set("lakh lakhs लाख"), 100_000),
    **dict.fromkeys(word_set("million"), 1_000_000),
    **dict.fromkeys(word_set("crore crores karod करोड़"), 10_000_000),
    **dict.fromkeys(word_set("billion"), 1_000_000_000),
}
# Also everyday words: "one of them", "kar do" (do it), "ke saath" (with).
_UNCERTAIN = word_set("one ek do saath एक दो")

_DIGITS = re.compile(r"\d+(?:[.,]\d+)*")


def starts_with(words: Sequence[str], phrases: Phrases) -> bool:
    """Does the sentence begin with one of the phrases? `words` are normalised."""
    return any(tuple(words[:length]) in phrases for length in range(1, 5) if length <= len(words))


def count_phrases(words: Sequence[str], phrases: Phrases) -> int:
    return sum(
        tuple(words[index : index + length]) in phrases
        for length in (1, 2)
        for index in range(len(words) - length + 1)
    )


def find_numbers(text: str) -> set[float]:
    """All numbers of a text, whether written as "300", "three hundred" or "teen sau"."""
    found: set[float] = set()
    # Like counting aloud: "paanch lakh das hazaar" is 5 x 100000, plus 10 x 1000.
    total, current, is_certain = 0.0, 0.0, False

    def finish() -> None:
        nonlocal total, current, is_certain
        if (total or current) and is_certain:
            found.add(total + current)
        total, current, is_certain = 0.0, 0.0, False

    # A hyphen joins number words, as in "twenty-five", but also "GPT-4".
    for word in re.split(r"[\s\-–—]+", text):  # noqa: RUF001
        key, digits = normalise(word), _read_digits(word)
        if len(digits) == 1:
            finish()
            current, is_certain = digits[0], True
        elif digits:
            finish()
            found.update(digits)
        elif key in _TENS or key in _ONES:
            value = _TENS.get(key) or _ONES[key]
            fits_after_tens = 20 <= current < 100 and current % 10 == 0 and value < 10
            fits_after_hundreds = current >= 100 and current % 100 == 0 and value < 100
            if current and not fits_after_tens and not fits_after_hundreds:
                finish()
            current += value
            is_certain = is_certain or key not in _UNCERTAIN
        elif key in _TIMES:
            if _TIMES[key] == 100:
                current = (current or 1) * 100
            else:
                total += (current or 1) * _TIMES[key]
                current = 0.0
            is_certain = True
        else:
            finish()
        if word[-1:] in tuple(",.;:!?।"):
            finish()
    finish()
    return found


def _read_digits(word: str) -> list[float]:
    # Turns digits of other scripts, such as the Hindi ones, into 0 to 9.
    plain = "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in word)
    numbers: list[float] = []
    for match in _DIGITS.findall(plain):
        parts = re.split(r"[.,]", match)
        if len(parts) > 1 and "," in match and len(parts[-1]) == 3:
            numbers.append(float("".join(parts)))  # "10,000" and the Indian "1,00,000"
        elif len(parts) == 2:
            numbers.append(float(f"{parts[0]}.{parts[1]}"))
        else:
            numbers += [float(part) for part in parts]
    return numbers
