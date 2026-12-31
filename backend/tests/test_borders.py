"""Which part of the program may use which, see docs/design/agent-platform.md. Without a border in
the code, no part could ever become a program of its own. It reads the source and imports nothing,
so it also sees an import inside of a function."""

import ast
from functools import cache
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent


def _name(path: Path) -> str:
    parts = path.relative_to(ROOT).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


@cache
def uses() -> dict[str, set[str]]:
    """The modules of the app, each with those that it imports"""
    paths = {_name(x): x for x in (ROOT / "app").rglob("*.py")}
    found = {}
    for name, path in paths.items():
        found[name] = there = set()
        for x in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(x, ast.Import):
                there |= {a.name for a in x.names if a.name in paths}
            elif isinstance(x, ast.ImportFrom) and x.module in paths:
                inside = {f"{x.module}.{a.name}" for a in x.names}
                there |= (inside & paths.keys()) or {x.module}
    return found


def circles(graph: dict[str, set[str]]) -> list[list[str]]:
    """Modules that need each other, after Tarjan"""
    number, low, stack, found = {}, {}, [], []

    def visit(x):
        number[x] = low[x] = len(number)
        stack.append(x)
        for y in graph[x]:
            if y not in number:
                visit(y)
            if y in stack:
                low[x] = min(low[x], low[y])
        if low[x] == number[x]:
            at = stack.index(x)
            if len(stack) - at > 1:
                found.append(sorted(stack[at:]))
            del stack[at:]

    for x in graph:
        if x not in number:
            visit(x)
    return found


def test_it_sees_a_circle():
    assert circles({"a": {"b"}, "b": {"c"}, "c": {"a"}, "d": {"a"}}) == [["a", "b", "c"]]
    assert "app.services.knowledge" in uses()["app.services.agent"]
    assert "app.workers.celery_app" in uses()["app.services.reading"], "inside of a function"


# These go back on purpose, or are left from before. Nothing may be added, only taken out.
SERVICES = "app.services"
KNOWN = {
    # To start a worker, or to do its work in this process during development
    *((f"{SERVICES}.{x}", "app.workers.celery_app") for x in ("jobs", "reading", "sorting")),
    (f"{SERVICES}.jobs", "app.workers.runner"),
    # Forms of the API that are also used inside
    *((f"{SERVICES}.{x}", "app.api.schemas")
      for x in ("ai_signals", "around", "learned", "matching", "vehicle")),
    ("app.samples", "app.samples_scenarios"),
    ("app.query.frames", f"{SERVICES}.databases"),
}  # fmt: skip


def test_no_modules_need_each_other():
    there = {(x, y) for x, all_of_it in uses().items() for y in all_of_it}
    assert there >= KNOWN, "It is better now: take it out of the list"
    assert circles({x: {y for y in ys if (x, y) not in KNOWN} for x, ys in uses().items()}) == []


# What a part may use besides itself, and never more
MAY_USE = {
    "app.llm": ("app.core", "app.domain", f"{SERVICES}.errors"),
    "app.core": ("app.domain",),
    "app.domain": (),
}
# These calculate and store. They know nothing of people, rights, the AI or requests.
LOW = tuple(f"app.{x}" for x in ("decoders", "parsers", "processing", "query", "storage"))
HIGH = ("app.api", "app.llm", SERVICES, "app.workers")
# Until they have a folder of their own
KNOWLEDGE = ("comparing", "conflicts", "domains", "extraction", "fixes", "graph", "hub", "hybrid",
             "insights", "issues", "knowledge", "publication", "reading", "requirement_status",
             "skills", "sorting", "ticket_groups")  # fmt: skip
AGENT = ("agent", "agent_runs", "agent_tools", "asking", "case_draft", "report_check",
         "skill_draft", "standard")  # fmt: skip


def within(name: str, parts) -> bool:
    return any(name == x or name.startswith(f"{x}.") for x in parts)


def between(some, others) -> set[tuple[str, str]]:
    return {
        (x, y)
        for x, there in uses().items()
        for y in there
        if within(x, some) and within(y, others)
    }


@pytest.mark.parametrize("part", MAY_USE)
def test_a_part_only_uses_what_it_may(part):
    allowed = between([part], (part, *MAY_USE[part]))
    assert between([part], ["app"]) - allowed == set()


def test_calculating_knows_nothing_of_people():
    assert between(LOW, HIGH) - KNOWN == set()


def all_that(name: str) -> set[str]:
    """Also what is only used by something that it uses"""
    found, open_ones = set(), [name]
    while open_ones:
        x = open_ones.pop()
        for y in uses()[x]:
            if y not in found and (x, y) not in KNOWN:
                found.add(y)
                open_ones.append(y)
    return found


@pytest.mark.parametrize("name", KNOWLEDGE)
def test_the_knowledge_does_not_know_the_agent(name):
    """The agent asks the knowledge, and never the other way."""
    agent = {f"{SERVICES}.{x}" for x in AGENT}
    assert {f"{SERVICES}.{name}", *agent} <= uses().keys(), "It was moved: change the lists"
    assert all_that(f"{SERVICES}.{name}") & agent == set()


def test_only_the_server_and_its_api_start_the_agent():
    """`agent_runs` is what becomes a program of its own."""
    who = {x for x, there in uses().items() if f"{SERVICES}.agent_runs" in there}
    assert who == {"app.main", "app.api.v1.analyses"}
