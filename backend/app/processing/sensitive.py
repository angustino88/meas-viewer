"""Finds what should not leave a workspace by mistake: rules on the text, without an AI, and nothing
is sent anywhere.

They look for how something is written, so they can miss what is only confidential because of what
it means, such as the name of a customer. For that, administrators have words of their own.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache

from app.processing.passages import ASIAN, usual_width

VERSION = 1  # one higher when the rules below change, so that everything is checked again
MOST_TERMS = 200
LONGEST_TERM = 100
MOST_SHOWN = 60  # letters of what was found
REVIEW, LOCAL = "review", "local"

_MARKED = (
    r"(?<!non-)(?<!non)(?<!not )\bconfidential\b(?!ity)|\binternal use only\b|\btrade secret\b"
    r"|(?<!nicht )\bvertraulich(?:e[mnrs]?)?\b|\bstreng geheim\b|\bbetriebsgeheimnis"
    r"|\bnur für (?:den )?internen? gebrauch\b|\btuyệt mật\b|\blưu hành nội bộ\b"
    r"|(?:机密|機密|绝密|極秘)(?!性)|社外秘|内部资料"
)
# Each with what people read, and how much it limits the sharing. A key of a known form is never
# meant for others. Everything else can be harmless, so an administrator looks at it.
_RULES = [
    (
        "Key or token", LOCAL,
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----"
        r"|\b(?:gh[oprsu]_[A-Za-z0-9]{36}|github_pat_\w{40}|glpat-[\w-]{20}|AKIA[0-9A-Z]{16}"
        r"|xox[abprs]-[\w-]{20}|ATATT[\w-]{30})",
    ),
    (
        "Password", REVIEW,
        r"(?i:\b(?:pass(?:word|wort|wd|phrase)|kennwort|api[ _-]?key|(?:client|api)[ _-]?secret"
        r"|access[ _-]?token|mật khẩu)|密码|密碼|パスワード)\s*[:=：]\s*[^\s,;]{4,}",
    ),
    # Each run of signs is only tried from its beginning. Else a long one takes minutes.
    (
        "E-mail address", REVIEW,
        r"(?<![\w.+-])[\w.+-]{1,64}@(?:[\w-]{1,63}\.){1,8}[A-Za-z]{2,24}\b",
    ),
    # The last four signs are always digits, and the first three say who has made it.
    (
        "Vehicle identification number", REVIEW,
        r"(?<![A-Za-z0-9])(?=[A-HJ-NPR-Z0-9]{0,2}[A-HJ-NPR-Z])(?=[A-Z0-9]*[A-Z][A-Z0-9]*[A-Z])"
        r"[A-HJ-NPR-Z0-9]{13}\d{4}(?![A-Za-z0-9])",
    ),
    (
        "Internal address", REVIEW,
        r"(?<![\d.])(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2}(?:\.\d{1,3})?(?![\d.])"
        r"|\\\\[\w.-]{1,63}\\[\w$.-]{1,80}"
        r"|(?i:(?<![\w.-])(?:[a-z0-9-]{1,63}\.){1,8}(?:corp|intern|internal|intranet|lan|local)\b(?![.\w]))",
    ),
    ("Marked as confidential", REVIEW, rf"(?i:{_MARKED})"),
]  # fmt: skip
_FORMS = [(name, mode, re.compile(form)) for name, mode, form in _RULES]
_PRIVATE = re.compile(r"(?:10(?:\.\d{1,3}){3}|(?:192\.168|172\.\d+)(?:\.\d{1,3}){2})")
KINDS = [name for name, *_ in _RULES]
TERM = "Word of the administrators"
SECRET = {"Key or token", "Password"}  # what was found is not repeated anywhere


@dataclass(frozen=True)
class Found:
    kind: str
    mode: str  # what it allows at most: review or local
    text: str  # as it was written, or the word of the administrators


def find(text: str, terms: Sequence[tuple[str, str]] = ()) -> list[Found]:
    """Each only once. `terms`: words of the administrators, and what each allows. With * for any
    letters and digits, such as PRJ-*"""
    text = usual_width(text)
    found: dict[Found, None] = {}
    for kind, mode, form in _FORMS:
        for m in form.finditer(text):
            if kind == "Internal address" and m[0][0].isdigit() and not _PRIVATE.fullmatch(m[0]):
                continue  # the version 10.2.1 is no address
            said = "" if kind in SECRET else " ".join(m[0].split())[:MOST_SHOWN]
            found[Found(kind, mode, said)] = None
    low = text.lower()
    for mode in (REVIEW, LOCAL):
        # Most of them are nowhere in the text, and to look for a fixed part of each is fast.
        words = tuple(x for x, y in terms if y == mode and _fixed(x) in low)
        for m in _form(words).finditer(text) if words else ():
            found[Found(TERM, mode, " ".join(m[0].split())[:MOST_SHOWN])] = None
    return list(found)


@lru_cache(maxsize=1000)
def _fixed(word: str) -> str:
    """The longest part that is always the same"""
    return max(re.split(r"[*\s]+", usual_width(word).lower()), key=len)


@lru_cache(maxsize=64)
def _form(words: tuple[str, ...]) -> re.Pattern[str]:
    """Whole words, where _ ends one: Acme is also in Acme_BrakeStatus. Chinese and Japanese have no
    spaces, so there a word can be inside of others."""
    letter = f"[^\\W_{ASIAN}]"
    before, after = f"(?<!{letter})", f"(?!{letter})"
    forms = []
    for word in words:
        word = " ".join(usual_width(word).split())
        inner = re.escape(word).replace(r"\*", f"(?:{letter}|[.-])*").replace(r"\ ", r"\s+")
        first, last = word[0], word[-1]
        forms.append(
            (before if first.isalnum() and not _asian(first) else "")
            + inner
            + (after if last.isalnum() and not _asian(last) else "")
        )
    # The longer one first: Acme Trucks and not only Acme
    forms.sort(key=len, reverse=True)
    return re.compile("|".join(forms), re.IGNORECASE)


def _asian(letter: str) -> bool:
    return bool(re.match(f"[{ASIAN}]", letter))


def cleaned(terms: Iterable[str]) -> list[str]:
    """As they are saved. A term needs two letters or digits, or it would be everywhere."""
    found = {}
    for x in terms:
        x = " ".join(x.split())
        if sum(y.isalnum() for y in x) < 2 or len(x) > LONGEST_TERM:
            raise ValueError(f"A word needs 2 to {LONGEST_TERM} letters or digits: “{x[:40]}”")
        found.setdefault(x.casefold(), x)
    return list(found.values())
