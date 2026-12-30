"""Makes the texts of a ticket clear for the AI, with fixed rules: without the marks of Jira for
colors and pictures, with only the important lines of a long log, and with nothing twice.

It never writes a text anew, so what is left is what people have written.
"""

import re

MOST_READ = 100_000  # letters of one text
MOST_LINES = 30  # of a block with a log or code. Of longer ones, only these parts stay
FIRST, LAST, STRIKING = 8, 6, 12
MOST_LINE = 300
MOST_QUOTE = 160  # letters of a quote that is in the ticket anyway

_BLOCK = re.compile(r"\{(noformat|code)(:[^}\n]{0,200})?\}")
_QUOTE = re.compile(r"\{quote\}(.*?)\{quote\}", re.DOTALL)
_QUOTED = re.compile(r"(?:^>.*(?:\n|\Z))+", re.MULTILINE)
_STRIKING = re.compile(
    r"error|fail|fault|fatal|warn|exception|abort|timeout|timed out|invalid|lost|fehler|störung"
    r"|错误|錯誤|故障|失败|失敗|异常|異常|报警|警报|警報|警告|超时|超時|丢失|遺失|无效|無効|中断|断线|断線"
    r"|エラー|タイムアウト|不良|途絶|오류|고장|실패|경고",
    re.IGNORECASE,
)
# In this order. The name of a file can say who a customer is, so it is left out as well.
_MARKS = [
    (re.compile(r"!(?=[^\s!|])[^!\n|]{1,200}\.[A-Za-z]\w{1,4}(?:\|[^!\n]{0,200})?!"), "(picture)"),
    (re.compile(r"\[\^[^\]\n]{1,200}\]"), "(attached file)"),
    (re.compile(r"\[(https?://[^|\]\s]+)\|\1(?:\|[^\]\n]*)?\]"), r"\1"),  # a link without a text
    # Only with a link: [0|255] is the range of a signal.
    (re.compile(r"\[([^|\]\n]{1,300})\|(?:https?:|mailto:|www\.|#)[^\]\n]{1,2000}\]"), r"\1"),
    (re.compile(r"\[((?:https?|mailto):[^\]\s]+)\]"), r"\1"),
    (re.compile(r"\{(?:color|panel|anchor|expand|section|column)(?::[^}\n]*)?\}"), ""),
    (re.compile(r"\{([*_+^~-])\}"), ""),  # what the cloud writes around bold words
    (re.compile(r"^[ \t]*h[1-6]\.[ \t]*", re.MULTILINE), ""),
    (re.compile(r"^[ \t]*-{4,}[ \t]*$", re.MULTILINE), ""),
    (re.compile(r"^[ \t]*bq\.[ \t]*", re.MULTILINE), "> "),
    (re.compile(r"\\\\(?=\s|$)", re.MULTILINE), "\n"),
    (re.compile(r"\\([\[\]{}!|])"), r"\1"),
]


def short(text: str, most: int) -> str:
    return text if len(text) <= most else f"{text[:most].rstrip()} … (shortened)"


def plain(text: str) -> str:
    text = short(text, MOST_READ).replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    parts, at, begins = [], 0, None
    for x in _BLOCK.finditer(text):
        if begins is None:
            begins = x
        elif x[1] == begins[1] and not x[2]:
            log = _of_log(text[begins.end() : x.start()])
            parts += [_without_marks(text[at : begins.start()]), f"\n{log}\n"]
            at, begins = x.end(), None
    return "".join([*parts, _without_marks(text[at:])])


def _without_marks(text: str) -> str:
    text = _QUOTE.sub(lambda x: "\n" + re.sub("(?m)^", "> ", x[1].strip()) + "\n", text)
    for mark, instead in _MARKS:
        text = mark.sub(instead, text)
    return text


def _of_log(text: str) -> str:
    """Of a long one: how it begins and ends, and the lines between that name a problem"""
    lines = [short(x.rstrip(), MOST_LINE) for x in text.split("\n") if x.strip()]
    if len(lines) <= MOST_LINES:
        return "\n".join(lines)
    end = len(lines) - LAST
    striking = [n for n in range(FIRST, end) if _STRIKING.search(lines[n])][:STRIKING]
    told, before = [], -1
    for n in (*range(FIRST), *striking, *range(end, len(lines))):
        if missing := n - before - 1:
            told.append(f"… ({missing} line{'s' * (missing > 1)} left out)")
        told.append(lines[n])
        before = n
    return "\n".join(told)


def same_words(text: str, machine: bool = False) -> str:
    """Equal for two comments that say the same. `machine`: written by a program, so another number
    or commit is nothing new. When people write another number, this is what matters."""
    text = " ".join(re.sub(r"(?m)^>[ \t]?", "", text).split()).casefold()
    # Not \w: Chinese and Japanese have no spaces, so that would be the whole sentence.
    return re.sub(r"[a-z0-9_]*[0-9][a-z0-9_]*", "#", text) if machine else text


def without_repeats(texts: list[str], before: str) -> list[str]:
    """Comments, the oldest first. Of a quote only the beginning, if it is from the ticket."""
    said, found = [same_words(before)], []

    def quote(x: re.Match) -> str:
        words = same_words(x[0])
        if len(x[0]) <= MOST_QUOTE or not any(words in y for y in said):
            return x[0]
        return f"> {short(' '.join(x[0].replace('>', ' ').split()), MOST_QUOTE)}\n"

    for text in texts:
        found.append(_QUOTED.sub(quote, text).strip())
        said.append(same_words(text))
    return found
