"""Finds every place in C and C++ that gives a variable a value, with the conditions around it.

As in `code_scan`, nothing is built, so this is no compiler. It knows the statements that decide
whether a line is reached: if, else, switch, loops, and a return before it. What is written through
a pointer or as a part of a copy is not found, and the text of a condition is not interpreted.
"""

import re
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass, field, replace

from app.processing import code_scan

LONGEST = 300  # letters of a condition or a value
MOST_EXITS = 20  # conditions of a function under which it ends before a line

# What sends a value on, by its own name or by the name of the signal in its first argument
_SENDS = re.compile(r"\b(Rte_I?(?:Write|Send)\w*|Com_SendSignal\w*)\s*\(")
_BY_ITS_NAME = "Rte_"
_MEMBER = r"(?:\s*\[[^][]*\]|\s*(?:\.|->)\s*\w+)*"
_SET = re.compile(_MEMBER + r"\s*(=(?!=)|[-+*/%&|^]=|<<=|>>=|\+\+|--)")
_STEP_BEFORE = re.compile(r"(\+\+|--)\s*(?:\w+\s*(?:\.|->)\s*)*$")
_ADDRESS = re.compile(r"(?<!&)&\s*(?:\w+\s*(?:\[[^][]*\]\s*)?(?:\.|->)\s*)*$")
_WORD = re.compile(r"[A-Za-z_]\w*")
_SPACE = re.compile(r"\s*")
_BRACKET = re.compile(r"[][(){}]")
_STOP = re.compile(r"[;{}(\[]")
_LABEL = re.compile(r"[A-Za-z_]\w*\s*:(?!:)")
_COLON = re.compile(r"(?<!:):(?!:)")
_STARTS = re.compile(r"\s*(?:\{|(?:if|for|while|switch|do|return|else|break)\b)")
_CAST = re.compile(r"^\(\s*[A-Za-z_][\w ]*\**\s*\)\s*(?=\()")  # (Type)(…)
_COMMENT = re.compile(r"//[^\n]*|/\*.*?(?:\*/|\Z)", re.DOTALL)
_ENDS = {"return": "return", "goto": "return", "throw": "return", "break": "break",
         "continue": "continue"}  # fmt: skip


@dataclass(frozen=True)
class Guard:
    """A condition around a line. `holds`: whether it must be true or false to get there"""

    line: int
    text: str
    holds: bool = True

    def told(self) -> str:
        return self.text if self.holds else f"not ({self.text})"


@dataclass(frozen=True)
class Write:
    """`how`: set, first (the value from the start), sent (to another part or the bus), passed (a
    function gets its address, and can set it), or macro and branch, whose conditions are not known:
    in a #define, or in a branch of an #if that is not the first one"""

    line: int
    value: str
    how: str
    function: str = ""
    guards: tuple[Guard, ...] = ()


@dataclass
class Call:
    name: str  # of the function that is called
    line: int
    function: str  # around it
    guards: tuple[Guard, ...] = ()


type _Exits = list[tuple[str, tuple[Guard, ...]]]  # how it ends, and under which conditions


class Code:
    """One file, to ask about several names"""

    def __init__(self, text: str):
        self.text = text
        self.bare = code_scan.without_comments(text)
        self.lines = code_scan.Lines(text)
        self._code: str | None = None
        self._functions: list[code_scan.Function] | None = None
        self._starts = [0, *(m.end() for m in re.finditer("\n", text))]
        self._read: dict[int, _Statements] = {}

    @property
    def code(self) -> str:
        if self._code is None:
            self._code = code_scan.code_only(self.text)
        return self._code

    def words(self, start: int, end: int) -> str:
        """As it is written, but without comments, and in one line"""
        return " ".join(_COMMENT.sub(" ", self.text[start:end]).split())[:LONGEST]

    def _function(self, line: int) -> tuple[int, code_scan.Function] | None:
        if self._functions is None:
            self._functions = code_scan.functions(self.text)
        i = bisect_right(self._functions, line, key=lambda f: f.start) - 1
        if i < 0 or line > self._functions[i].end:
            return None
        return i, self._functions[i]

    def around(self, at: int) -> tuple[str, tuple[Guard, ...]]:
        """The function at this place, and the conditions to get there"""
        found = self._function(self.lines.at(at))
        if found is None:
            return "", ()
        i, function = found
        if i not in self._read:
            start = self.code.find("{", self._starts[function.start - 1])
            end = self._starts[function.end] if function.end < len(self._starts) else len(self.code)
            self._read[i] = _Statements(self, start, end)
        return function.name, self._read[i].at(at)

    def writes(self, name: str) -> list[Write]:
        found: dict[int, tuple[str, str]] = {}
        for m in re.finditer(rf"\b{re.escape(name)}\b", self.bare):
            if x := self._written(m.start(), m.end()):
                found[m.start()] = x
        part = re.compile(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])")
        for m in _SENDS.finditer(self.bare):
            first, *others = self._arguments(m.end())
            if m[1].startswith(_BY_ITS_NAME):
                first, others = m[1], [first, *others]
            if part.search(first):
                found[m.start()] = "sent", ", ".join(others)
        return [w for at in sorted(found) for w in self._told(at, *found[at])]

    def _told(self, at: int, how: str, value: str) -> Iterator[Write]:
        line = self.lines.at(at)
        if how == "set" and self._is_define(at):
            yield Write(line, value, "macro")
            return
        function, guards = self.around(at)
        if self.code[at] != self.bare[at]:
            yield Write(line, value, "branch", function)
        elif not function:
            yield Write(line, value, "first")
        else:
            for part, more in _choices(value, line) if how == "set" else [(value, ())]:
                yield Write(line, part, how, function, guards + more)

    def _written(self, start: int, end: int) -> tuple[str, str] | None:
        before = self.bare[max(start - 200, 0) : start]
        if m := _SET.match(self.bare, end):
            if m[1] in ("++", "--"):
                return "set", m[1]
            value = self.words(m.end(), self._end_of_value(m.end()))
            return "set", value if m[1] == "=" else f"{m[1]} {value}"
        if m := _STEP_BEFORE.search(before):
            return "set", m[1]
        if _ADDRESS.search(before) and (called := self._called(start)):
            return None if _SENDS.match(f"{called}(") else ("passed", f"{called}(…)")
        return None

    def _end_of_value(self, at: int) -> int:
        depth = 0
        for m in re.finditer(r"[][(){};,]", self.bare[at : at + 5000]):
            if m[0] in "([{":
                depth += 1
            elif m[0] in ")]}":
                depth -= 1
            if depth < 0 or (not depth and m[0] in ";,"):
                return at + m.start()
        return min(at + LONGEST, len(self.bare))

    def _called(self, at: int) -> str:
        """The function that gets what is here"""
        depth = 0
        for i in range(at - 1, max(at - 2000, -1), -1):
            c = self.bare[i]
            if c == ")":
                depth += 1
            elif c in ";{}":
                return ""
            elif c == "(":
                if not depth:
                    m = re.search(r"(\w+)\s*$", self.bare[max(i - 200, 0) : i])
                    return m[1] if m and m[1] not in code_scan.NO_FUNCTION else ""
                depth -= 1
        return ""

    def _arguments(self, at: int) -> list[str]:
        found = []
        while True:
            end = self._end_of_value(at)
            found.append(self.words(at, end))
            if end >= len(self.bare) or self.bare[end] != ",":
                return found
            at = end + 1

    def _is_define(self, at: int) -> bool:
        line = self.lines.at(at) - 1
        while line and self.text[: self._starts[line]].rstrip("\r\n").endswith("\\"):
            line -= 1
        return self.text[self._starts[line] :].lstrip(" \t").startswith("#")

    def calls(self, names: re.Pattern[str]) -> Iterator[Call]:
        """`names` has the function as its first group."""
        for m in names.finditer(self.bare):
            function, guards = self.around(m.start())
            if function and self.code[m.start()] == self.bare[m.start()]:
                line = self.lines.at(m.start())
                found = self._function(line)
                if not (found and found[1].start == line and _last(function) == m[1]):
                    yield Call(m[1], line, function, guards)


def _last(name: str) -> str:
    return name.rpartition("::")[2]


def _choices(value: str, line: int) -> list[tuple[str, tuple[Guard, ...]]]:
    """`c ? a : b` is one line, but gives two values under two conditions."""
    value = plain(_CAST.sub("", value))
    depth = asked = 0
    question = -1
    for i, c in enumerate(value):
        depth += (c in "([{") - (c in ")]}")
        if depth:
            continue
        if c == "?":
            asked += 1
            question = i if question < 0 else question
        elif c == ":" and value[i - 1] != ":" and value[i + 1 : i + 2] != ":":
            asked -= 1
            if not asked and question >= 0:
                guard = Guard(line, plain(value[:question]))
                other = replace(guard, holds=False)
                first, second = value[question + 1 : i].strip(), value[i + 1 :].strip()
                return [(v, (guard, *more)) for v, more in _choices(first, line)] + [
                    (v, (other, *more)) for v, more in _choices(second, line)
                ]
    return [(value, ())]


def plain(text: str) -> str:
    """Without the brackets around all of it"""
    text = text.strip()
    while text.startswith("(") and text.endswith(")"):
        depth = 0
        for i, c in enumerate(text):
            depth += (c == "(") - (c == ")")
            if not depth and i < len(text) - 1:
                return text
        text = text[1:-1].strip()
    return text


@dataclass
class _Statements:
    """The statements of a function, each with the conditions to get there"""

    file: Code
    start: int
    end: int
    _spans: list[tuple[int, int, tuple[Guard, ...]]] = field(default_factory=list)
    _pairs: dict[int, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.start < 0:
            return
        code, opened = self.file.code, []
        for m in _BRACKET.finditer(code, self.start, self.end):
            if m[0] in "([{":
                opened.append(m.start())
            elif opened:
                self._pairs[opened.pop()] = m.start()
        try:
            self._block(self.start + 1, ())
        except RecursionError:  # too deep. Then nothing is said about it
            self._spans.clear()

    def at(self, place: int) -> tuple[Guard, ...]:
        i = bisect_right(self._spans, place, key=lambda x: x[0]) - 1
        return self._spans[i][2] if i >= 0 and place < self._spans[i][1] else ()

    def _skip(self, i: int) -> int:
        m = _SPACE.match(self.file.code, i, self.end)
        return m.end() if m else i

    def _word(self, i: int) -> str:
        m = _WORD.match(self.file.code, i, self.end)
        return m[0] if m else ""

    def _after(self, i: int) -> int:
        """Behind the bracket that opens here"""
        return self._pairs.get(i, self.end - 1) + 1

    def _guard(self, start: int, end: int, text: str = "") -> Guard:
        return Guard(self.file.lines.at(start), text or plain(self.file.words(start, end)))

    def _block(self, i: int, guards: tuple[Guard, ...], switch: str = "") -> tuple[int, _Exits]:
        exits: _Exits = []
        before: tuple[Guard, ...] = ()  # that would have ended it before
        labels: list[str] = []
        case: tuple[Guard, ...] = ()
        done = True  # the last group of a switch has ended, so the next label begins a new one
        while (i := self._skip(i)) < self.end:
            if self.file.code[i] == "}":
                return i + 1, exits
            word = self._word(i)
            if word in ("case", "default"):
                m = _COLON.search(self.file.code, i, self.end)
                end = m.start() if m else self.end
                if done:
                    labels, before = [], ()
                text = self.file.words(i + 4, end) if word == "case" else ""
                labels.append(text or "none of the other cases")
                case = (self._guard(i, i, f"{switch} is {' or '.join(labels)}"),) if switch else ()
                done, i = False, end + 1
                continue
            after, found = self._statement(i, (*guards, *case, *before))
            for how, when in found:
                if not when:
                    done = True
                elif len(before) < MOST_EXITS:
                    before = (*before, _against(when))
                exits.append((how, (*case, *when)))
            i = max(after, i + 1)
        return i, exits

    def _statement(self, i: int, guards: tuple[Guard, ...]) -> tuple[int, _Exits]:
        code = self.file.code
        i = self._skip(i)
        if i >= self.end or code[i] == "}":
            return i, []
        if code[i] == "{":
            return self._block(i + 1, guards)
        if label := _LABEL.match(code, i, self.end):
            return self._statement(label.end(), guards)
        word = self._word(i)
        if word in ("if", "while", "for", "switch", "catch"):
            opens = code.find("(", i, self.end)
            if opens < 0:
                return self.end, []
            body = self._after(opens)
            self._spans.append((i, body, guards))
            return self._with_condition(word, i, opens, body, guards)
        if word in ("do", "try", "else"):
            after, exits = self._statement(i + len(word), guards)
            if word == "do" and self._word(self._skip(after)) == "while":
                after, _ = self._expression(self._skip(after), guards)
                exits = _outside(exits)
            return after, exits
        after, _ = self._expression(i, guards)
        return after, [(_ENDS[word], ())] if word in _ENDS else []

    def _with_condition(
        self, word: str, i: int, opens: int, body: int, guards: tuple[Guard, ...]
    ) -> tuple[int, _Exits]:
        code = self.file.code
        if word == "switch":
            what, start = plain(self.file.words(opens, body)), self._skip(body)
            if start < self.end and code[start] == "{":
                after, exits = self._block(start + 1, guards, what)
                return after, [(how, when) for how, when in exits if how != "break"]
            return self._statement(body, guards)
        text = self.file.words(i, body) if word in ("for", "catch") else ""
        guard = self._guard(opens, body, text)
        after, exits = self._statement(body, (*guards, guard))
        exits = [(how, (guard, *when)) for how, when in exits]
        if word in ("while", "for"):
            return after, _outside(exits)
        other = self._skip(after)
        if word != "if" or self._word(other) != "else":
            return after, exits
        against = replace(guard, holds=False)
        after, others = self._statement(other + 4, (*guards, against))
        always = next((h for h, w in exits if w == (guard,)), "")
        exits += [(how, (against, *when)) for how, when in others]
        if always and any(not when for _, when in others):
            exits.append((always, ()))
        return after, exits

    def _expression(self, i: int, guards: tuple[Guard, ...]) -> tuple[int, _Exits]:
        code, at = self.file.code, i
        while m := _STOP.search(code, at, self.end):
            at = m.end()
            if m[0] == ";":
                break
            if m[0] == "}":
                at -= 1
                break
            at = self._after(m.start())
            # A macro that stands alone, without a semicolon
            if m[0] == "(" and "=" not in code[i : m.start()] and _STARTS.match(code, at, self.end):
                break
        else:
            at = self.end
        self._spans.append((i, at, guards))
        return at, []


def _outside(exits: _Exits) -> _Exits:
    """Only a return leaves more than the loop."""
    return [(how, when) for how, when in exits if how == "return"]


def _against(when: tuple[Guard, ...]) -> Guard:
    """That this did not happen"""
    if len(when) == 1:
        return replace(when[0], holds=not when[0].holds)
    text = " and ".join(f"({g.text})" if g.holds else f"not ({g.text})" for g in when)
    return Guard(when[0].line, text[:LONGEST], False)
