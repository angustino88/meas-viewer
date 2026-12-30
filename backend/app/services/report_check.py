"""Checks an answer of the assistant, without an AI, so that the AI can correct it.

A model does not find its own mistakes when it only reads its answer again, see “The check of the
answer was taken out” in docs/design/ai-assistant.md. So the server tells it what it cannot know by
itself: which numbers and names are in no step, and which cause was not tested or does not fit.

The first answer is a draft when something was found. The AI gets it back with the findings, can do
some more steps, and writes the answer again. The best one counts, not the last one.
"""

from collections.abc import Callable, Sequence

from app.processing import said

# How an answer can be sure of its cause, after `test_cause`
_MOST = {"no": "low", "partly": "medium"}
_LEVELS = ("low", "medium", "high")
# These also compare a cause with the recording, those of the code with its conditions
_TESTS = ("test_cause", "check_rule", "check_logic", "who_set")
# How bad each finding is. A cause that does not fit is worse than any number of others.
_WEIGHTS = {
    "no_cause": 100,
    "no_proof": 20,
    "not_tested": 10,
    "partly": 5,
    "nowhere": 3,
    "place": 1,
}
MOST_TOLD = 8  # numbers and names of one text


def at_most(likelihood: str, state: str) -> str:
    return min(likelihood, _MOST.get(state, "high"), key=_LEVELS.index)


def check(result: dict, steps: Sequence[dict], about: str) -> list[dict]:
    """What is wrong in the answer: each with its `kind`, `text` for the AI, and `word` if it is one
    that people should look at. `about`: what the AI knew from the start"""
    by_id = {x["id"]: x for x in steps}
    every = [about, *map(_all_of, steps)]
    found: list[dict] = []

    def add(kind: str, text: str, word: str = "") -> None:
        found.append({"kind": kind, "text": text, "word": word})

    for x in _unknown(result["summary"], every):
        add("nowhere", f"`summary` has “{x}”, which is in no step.", x)
    for n, cause in enumerate(result["causes"], 1):
        named = [about, *(_all_of(by_id[e]) for e in cause["evidence"] if e in by_id)]
        written = f"{cause['title']}. {cause['why']}"
        nowhere = _unknown(written, every)
        for x in nowhere:
            add("nowhere", f"Cause {n} has “{x}”, which is in no step.", x)
        for x in said.unknown_numbers(written, named)[:MOST_TOLD]:
            if x not in nowhere:
                add(
                    "place",
                    f"Cause {n} has “{x}”, which is in none of the steps that its `evidence` "
                    "names. Name the step that shows it, or correct it.",
                )
    if result["causes"]:
        _check_first(result["causes"][0], by_id, add)
    return found


def _all_of(step: dict) -> str:
    return f"{step.get('detail', '')}\n{step['text']}"


def _unknown(text: str, results: list[str]) -> list[str]:
    of = [*said.unknown_names(text, results), *said.unknown_numbers(text, results)]
    return of[:MOST_TOLD]


def _check_first(first: dict, by_id: dict[str, dict], add: Callable[[str, str], None]) -> None:
    """Only of the most likely cause: the others are there because they are less likely."""
    title = f"Cause 1, “{first['title']}”,"
    if not first["evidence"]:
        return add("no_proof", f"{title} names no step that shows it.")
    state = first["tested"]
    if state == "no":
        return add("no_cause", f"{title} does not fit, as {first['test']} shows.")
    if state == "partly":
        return add("partly", f"{title} does not explain all of it, as {first['test']} shows. Is "
                             "there one that does, or do the conditions of the test also find "
                             "another problem?")  # fmt: skip
    tested = state in ("fits", "starts", "always") or any(
        by_id[e].get("action") in _TESTS[1:] for e in first["evidence"] if e in by_id
    )
    if not tested and first["likelihood"] != "low":
        add("not_tested", f"{title} was not tested with test_cause, or `test` does not name the "
                          "step.")  # fmt: skip


def badness(found: Sequence[dict]) -> int:
    return sum(_WEIGHTS[x["kind"]] for x in found)


def needs_steps(found: Sequence[dict]) -> bool:
    return any(x["kind"] in ("no_cause", "no_proof", "not_tested", "partly") for x in found)


def again(drafts: Sequence[dict], most: int) -> bool:
    """Whether it is worth another try. That a cause was not tested is said only once, because the
    recording may not have what the test needs, and so is that it fits only partly."""
    if len(drafts) > most or not drafts[-1]["found"]:
        return False
    if len(drafts) == 1:
        return True
    left = [x for x in drafts[-1]["found"] if x["kind"] not in ("not_tested", "partly")]
    return bool(left) and badness(drafts[-1]["found"]) < badness(drafts[-2]["found"])


def best(drafts: Sequence[dict]) -> dict:
    """The last one of those with the fewest mistakes. What is still wrong stays with it, so that
    people can see it."""
    chosen = min(reversed(drafts), key=lambda x: badness(x["found"]))
    unproved = [x["word"] for x in chosen["found"] if x["word"]]
    return chosen["result"] | {"unproved": list(dict.fromkeys(unproved))}


def told(draft: dict) -> str:
    """The answer and what is wrong in it, for the AI"""
    result = draft["result"]
    lines = ["Your answer so far:", result["summary"]]
    for n, x in enumerate(result["causes"], 1):
        by = f" ({', '.join(x['evidence'])})" if x["evidence"] else ""
        lines.append(f"- Cause {n}, {x['likelihood']}: {x['title']}. {x['why']}{by}")
    lines.append("What the server has found in it:")
    return "\n".join([*lines, *(f"- {x['text']}" for x in draft["found"])])
