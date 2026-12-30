"""Finds passages of texts by words, without an AI: cuts long texts, and says how well parts fit.

Words are compared as in the names of signals, see names.py: "Bremsdruck" finds "brake pressure".
Chinese and Japanese have no spaces between words. There, each two letters next to each other count
as a word: 制动灯 is 制动 and 动灯. So a word is found inside of a sentence, without a dictionary.
"""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise

import numpy as np

from app.decoders.documents import Piece
from app.processing.names import split_words, words

LONG = 1200  # letters of a passage
LONGEST = 60  # letters of a word. The rest of a longer one is not compared
_SMALL = np.dtype("<u2")
_MOST = 65_535
MOST_PASSAGES = _MOST  # of an entry, because their numbers are stored as small ones
# Chinese signs, and both alphabets of Japanese
ASIAN = "\u3005\u3007\u3040-\u309f\u30a1-\u30fa\u30fc-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
_WORD = re.compile(rf"[{ASIAN}]+|[^\W{ASIAN}]+")
_IS_ASIAN = re.compile(f"[{ASIAN}]")
_WIDE = re.compile("[\uff01-\uff9f]+")
_GRAMMAR = re.compile("[\u3040-\u309f]")  # of Japanese, mostly
# They are in every text, so they say nothing.
_COMMON = set(
    "a an and are as at be been but by can could did do does for from had has have how if in into "
    "is it its may not of on or shall should so than that the their then there these they this "
    "to was were what when where which while who why will with would you "
    "aber als am an auch auf aus bei das dass dem den der des die ein eine einem einen einer es "
    "für hat ich im in ist kann mit nach nicht oder sein sich sie sind und von vor war warum was "
    "wenn wer werden wie wird zu zum zur "
    "です ます する した して から まで より こと もの とき れる られ いる ある ない なる には "
    "では 是否 如果 或者 以及 并且 可以 什么 我们 这个 一个".split()
)


@dataclass
class Passage:
    text: str
    page: int | None = None
    heading: str = ""
    # Of a requirement, at its first passage: what can be its status, see decoders/requirements.py
    fields: dict[str, str] | None = None


def cut(pieces: Iterable[Piece]) -> list[Passage]:
    """Paragraphs of the same page and chapter together, up to the length of a passage."""
    found: list[Passage] = []
    heading, fields, joins = "", None, False
    for x in pieces:
        if x.heading:
            heading, fields, joins = " ".join(x.text.split())[:200], x.fields, False
            continue
        for text in _short_ones(x.text):
            last = found[-1] if found else None
            if (
                last and joins and last.page == x.page and len(last.text) + len(text) + 2 <= LONG
            ):  # fmt: skip
                last.text += f"\n\n{text}"
            else:
                found.append(Passage(text, x.page, heading, fields))
                fields = None
            joins = True
    return found


def _short_ones(text: str) -> list[str]:
    result = []
    while len(text) > LONG:
        part = text[:LONG]
        # At the end of a line or sentence, if there is one that is not too early.
        sentence = max(part.rfind(". "), *(part.rfind(x) for x in "。！？")) + 1
        ends = (part.rfind("\n"), sentence, part.rfind(" "))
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


def usual_width(text: str) -> str:
    """ＢＲＫ and ﾌﾞﾚｰｷ are BRK and ブレーキ."""
    return _WIDE.sub(lambda m: unicodedata.normalize("NFKC", m[0]), text)


def words_of(text: str) -> list[str]:
    return [x for word in _found_in(text) for x in _parts(word)]


def _found_in(text: str) -> list[str]:
    return _WORD.findall(usual_width(text).replace("_", " "))


def _parts(word: str) -> Iterable[str]:
    if not _IS_ASIAN.match(word):
        return (form[:LONGEST] for form in _forms(word))
    if len(word) == 1:
        return (word,)
    return (x for a, b in pairwise(word) if (x := a + b) not in _COMMON)


def signs_of(text: str) -> list[str]:
    """The single ones of Chinese and Japanese words. They are in the index too, so that a search
    for only one such as 灯 finds something."""
    long = (x for x in _found_in(text) if len(x) > 1 and _IS_ASIAN.match(x))
    return [x for word in long for x in word if not _GRAMMAR.match(x)]


def counted(texts: Sequence[str]) -> tuple[bytes, dict[str, bytes]]:
    """The index of an entry: how many words each of its passages has, and for each word the numbers
    of the passages that have it, each with how often it is there."""
    lengths: list[int] = []
    found: dict[str, list[int]] = {}
    for number, text in enumerate(texts):
        here = Counter(words_of(text))
        lengths.append(here.total())
        here += Counter(signs_of(text))
        for word, times in here.items():
            found.setdefault(word, []).extend((number, min(times, _MOST)))
    packed = {word: np.array(x, _SMALL).tobytes() for word, x in found.items()}
    return np.array(lengths, _SMALL).tobytes(), packed


def ranked(
    lengths: Sequence[bytes],
    found: Mapping[str, Sequence[tuple[int, bytes]]],
    weights: Sequence[float] | None = None,
    less: Mapping[tuple[int, int], float] | None = None,
    near: float = 0,
) -> Iterator[tuple[int, int]]:
    """The passages that have a wanted word, the best one first (BM25): the entry and its passage.

    `lengths`: of all entries that are searched. `found`: for each wanted word the entries that have
    it, by their place in `lengths`. `weights`: how much each entry counts. `less`: how much single
    passages count, and with 0 they are left out. `near`: only those that fit at least this part
    as well as the best one, whatever `less` says."""
    each = [np.frombuffer(x, _SMALL) for x in lengths]
    starts = np.cumsum([0, *map(len, each)])
    if not starts[-1]:
        return
    long = np.concatenate(each).astype(np.float32)
    long = 1.2 * (0.25 + 0.75 * long / max(float(long.mean()), 1))
    points = np.zeros(len(long), np.float32)
    for rows in found.values():
        if not rows:
            continue
        pairs = [np.frombuffer(x, _SMALL).reshape(-1, 2) for _, x in rows]
        at = np.concatenate([starts[i] + x[:, 0] for (i, _), x in zip(rows, pairs, strict=True)])
        times = np.concatenate([x[:, 1] for x in pairs]).astype(np.float32)
        rare = math.log(1 + (len(long) - len(at) + 0.5) / (len(at) + 0.5))
        points[at] += rare * times * 2.2 / (times + long[at])
    if weights is not None:
        points *= np.repeat(np.array(weights, np.float32), [len(x) for x in each])
    points[points < near * points.max()] = 0
    for (i, number), share in (less or {}).items():
        points[starts[i] + number] *= share
    there = np.flatnonzero(points)
    for k in there[np.argsort(-points[there], kind="stable")]:
        entry = int(np.searchsorted(starts, k, side="right")) - 1
        yield entry, int(k - starts[entry])
