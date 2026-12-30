"""Flag numbers in a letter that neither the profile nor the listing contains.

Exact and cheap, but narrow. It catches an invented "10 years". It can't
catch a real number used for the wrong thing, or an invented claim that has
no number in it, so a person still reads every letter.
"""

import re

WORDS = {word: n for n, word in enumerate(
    "two three four five six seven eight nine ten eleven twelve".split(), start=2)}
WORDS.update(fifteen=15, twenty=20, thirty=30, forty=40, fifty=50, hundred=100)

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?(?:\s?[kK]\b)?|\b(?:" + "|".join(WORDS) + r")\b", re.I)


def _value(token):
    token = token.lower().replace(",", "").strip()
    if token in WORDS:
        return float(WORDS[token])
    if token.endswith("k"):
        return float(token[:-1]) * 1000
    return float(token)


def numbers(text):
    """Each number in the text, as (what was written, its value)."""
    return [(m.group().rstrip(",").strip(), _value(m.group())) for m in _NUMBER.finditer(text)]


def unsupported(letter, *sources):
    known = {value for source in sources for _, value in numbers(source)}
    flags = []
    for written, value in numbers(letter):
        if value not in known and written not in flags:
            flags.append(written)
    return flags
