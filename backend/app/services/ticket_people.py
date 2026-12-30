"""Takes the names of people out of the texts of a ticket. Who has written something matters, but
not the name.

Chinese, Japanese and Korean names are different: there are no spaces around them, often none
inside, and Jira often shows them together with the Latin spelling: 王小明 (Wang Xiaoming).
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from app.services.ticket_text import plain

_ASIAN = "\u3005\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af"
_RUN = re.compile(rf"[{_ASIAN}]+(?:\s+[{_ASIAN}]+)*")
_LETTER = rf"[^\W{_ASIAN}]"  # of a script that has spaces between its words
# Of a department, which is no person
_ENDS = (
    "部",
    "课",
    "課",
    "组",
    "組",
    "科",
    "室",
    "社",
    "局",
    "班",
    "팀",
)
_HONORIFIC = "さん|さま|様|氏|くん|君|殿"

# Only with Latin letters, else the sentence in front of an address would belong to it.
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_MENTION = re.compile(r"\[~(?:accountid:)?([^\]\s]+)\]")


def _ways(shown: str) -> Iterable[str]:
    """How others can write this name into a text, as patterns"""
    first, *more = [x.strip() for x in re.split(r"[()（）\[\]/|]", shown) if x.strip()] or [""]
    yield from _of_part(first)
    for x in more:  # another spelling, but not a department: Max Example (Brake Control)
        if bool(_RUN.search(x)) != bool(_RUN.search(first)):
            yield from _of_part(x)


def _of_part(text: str) -> Iterable[str]:
    for run in _RUN.findall(text):
        words = run.split()
        if len("".join(words)) > 1 and not run.endswith(_ENDS):
            yield r"\s*".join(map(re.escape, words))
            if len(words) == 2:  # 田中 太郎 is mostly called 田中さん
                yield rf"{re.escape(words[0])}(?={_HONORIFIC})"
    latin = " ".join(_RUN.sub(" ", text).split())
    halves = [x.strip() for x in latin.split(",") if x.strip()]
    for x in {latin, " ".join(reversed(halves))}:  # Example, Max
        if len(words := x.split()) > 1:  # “Max” alone can also be in “Max. speed”
            name = r"\s+".join(map(re.escape, words))
            yield rf"(?<!{_LETTER}){name}(?!{_LETTER})"


@dataclass
class People:
    called: dict[str, str] = field(default_factory=dict)  # by the ID or the name in Jira
    names: dict[re.Pattern, str] = field(default_factory=dict)  # as others write them into a text
    count: int = 0

    def add(self, x: dict | None, role: str = "") -> str:
        if not x:
            return "Somebody"
        ids = [str(x[k]) for k in ("accountId", "name", "key") if x.get(k)]
        shown = str(x.get("displayName") or "")
        known = next((self.called[i] for i in ids or [shown] if i in self.called), "")
        if known:
            return known
        self.count += not role
        known = role or f"Person {self.count}"
        for i in ids or [shown]:
            self.called[i] = known
        self.hide(shown, known)
        return known

    def hide(self, shown: str, known: str) -> None:
        for x in _ways(shown):
            self.names.setdefault(re.compile(x), known)

    def without(self, text: object) -> str:
        text = plain(str(text))
        text = _MENTION.sub(lambda m: self.called.get(m[1], "somebody"), text)
        for name in sorted(self.names, key=lambda x: len(x.pattern), reverse=True):
            text = name.sub(self.names[name], text)
        text = _EMAIL.sub("(e-mail address)", text)
        return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", text)).strip()
