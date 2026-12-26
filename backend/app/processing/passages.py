"""Finds passages of texts by words, without an AI: cuts long texts, and says how well parts fit.

Words are compared as in the names of signals, see names.py: "Bremsdruck" finds "brake pressure".
"""

import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache

from app.decoders.documents import Piece
from app.processing.names import split_words, words

LONG = 1200  # letters of a passage
_WORD = re.compile(r"\w+")
# They are in every text, so they say nothing.
_COMMON = set(
    "a an and are as at be been but by can could did do does for from had has have how if in into "
    "is it its may not of on or shall should so than that the their then there these they this "
    "to was were what when where which while who why will with would you "
    "aber als am an auch auf aus bei das dass dem den der des die ein eine einem einen einer es "
    "für hat ich im in ist kann mit nach nicht oder sein sich sie sind und von vor war warum was "
    "wenn wer werden wie wird zu zum zur".split()
)


@dataclass
class Passage:
    text: str
    page: int | None = None
    heading: str = ""


def cut(pieces: Iterable[Piece]) -> list[Passage]:
    """Paragraphs of the same page and chapter together, up to the length of a passage."""
    found: list[Passage] = []
    heading, joins = "", False
    for x in pieces:
        if x.heading:
            heading, joins = " ".join(x.text.split())[:200], False
            continue
        for text in _short_ones(x.text):
            last = found[-1] if found else None
            if (
                last and joins and last.page == x.page and len(last.text) + len(text) + 2 <= LONG
            ):  # fmt: skip
                last.text += f"\n\n{text}"
            else:
                found.append(Passage(text, x.page, heading))
            joins = True
    return found


def _short_ones(text: str) -> list[str]:
    result = []
    while len(text) > LONG:
        part = text[:LONG]
        # At the end of a line or sentence, if there is one that is not too early.
        ends = (part.rfind("\n"), part.rfind(". ") + 1, part.rfind(" "))
        at = next((x for x in ends if x > LONG // 2), LONG)
        result.append(text[:at].strip())
        text = text[at:].strip()
    return [x for x in [*result, text] if x]


@lru_cache(maxsize=100_000)
def _forms(word: str) -> tuple[str, ...]:
    """ "BrakePressure" and "Bremsdruck" are both brake and pressure."""
    if word.isdigit():
        return (word,)
    whole = word.casefold()
    if whole in _COMMON:
        return ()
    # One letter such as v is a speed in a name, but not in a sentence.
    parts = words(word) if len(word) > 2 else {whole}
    kept = {p for p in parts if len(p) > 1 and p not in _COMMON}
    if len(split_words(word)) > 1 and len(whole) > 3:
        kept.add(whole)  # a code or a name, such as P0562
    return tuple(sorted({p[:-1] if len(p) > 4 and p[-1] == "s" and p[-2] != "s" else p
                         for p in kept}))  # fmt: skip


def words_of(text: str) -> list[str]:
    return [form for word in _WORD.findall(text.replace("_", " ")) for form in _forms(word)]


def stored(text: str) -> str:
    """With a space around each word, so that a database can look for it."""
    return f" {' '.join(words_of(text))} "


def ranked(wanted: Sequence[str], texts: Sequence[str], of: int, usual: float) -> list[int]:
    """The numbers of the texts, the best one first (BM25), without those that have no wanted word.

    `texts` as they are stored: all that have one of the words. `of`: how many texts there are in
    all, and `usual`: how many letters they have on average."""
    counted = [Counter(x.split()) for x in texts]
    having = {w: sum(w in x for x in counted) for w in wanted}
    points = []
    for i, (x, text) in enumerate(zip(counted, texts, strict=True)):
        length = 1.2 * (0.25 + 0.75 * len(text) / max(usual, 1))
        score = sum(
            math.log(1 + (of - having[w] + 0.5) / (having[w] + 0.5)) * x[w] * 2.2 / (x[w] + length)
            for w in having
            if x[w]
        )
        if score:
            points.append((-score, i))
    return [i for _, i in sorted(points)]
