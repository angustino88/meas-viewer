"""Which part of the program may use which, see docs/design/agent-platform.md. Without a border in
the code, no part could ever become a program of its own. It reads the source, so it also sees an
import inside of a function."""

import ast
import re
from functools import cache
from pathlib import Path

import pytest

from app.agent import tools
from app.agent.tools.tool import Needs
from app.services import code_in_answers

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
    assert "app.knowledge.library" in uses()["app.agent.loop"]
    assert "app.workers.celery_app" in uses()["app.knowledge.reading"], "inside of a function"


# These go back on purpose, or are left from before. Nothing may be added, only taken out.
SERVICES = "app.services"
KNOWN = {
    # To start a worker, or to do its work in this process during development
    *((f"{SERVICES}.{x}", "app.workers.celery_app") for x in ("jobs",)),
    *((f"app.knowledge.{x}", "app.workers.celery_app") for x in ("reading", "sorting")),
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
HIGH = ("app.agent", "app.api", "app.knowledge", "app.llm", SERVICES, "app.workers")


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


# What the agent sees of the knowledge: the questions, and answers that are plain data
FRONT = {f"app.knowledge.{x}" for x in ("contract", "library", "skill_texts")}
# Others that read or change the tables of the knowledge themselves. Before it can become a program
# of its own, this list has to be empty. The API of the knowledge belongs to it.
READ_ITS_TABLES = {
    *(f"{SERVICES}.{x}" for x in (
        "auto_checks", "cleanup", "database_usage", "kept_analyses", "maintenance", "overview",
        "ticket_cases", "workspaces",
    )),
    "app.api.v1.hub", "app.api.v1.knowledge", "app.benchmark_search",
}  # fmt: skip


def test_the_agent_asks_the_knowledge_only_in_one_way():
    used = {y for _, y in between(["app.agent"], ["app.knowledge"])}
    assert used == FRONT


def test_the_answers_of_the_knowledge_are_plain_data():
    """So they can come from another program one day."""
    for x in ("app.knowledge.contract", "app.knowledge.skill_texts"):
        code = (ROOT / f"{x.replace('.', '/')}.py").read_text("utf-8")
        assert "sqlalchemy" not in code and "Session" not in code
        assert not tables_in(x)


def tables_in(name: str) -> set[str]:
    """Which tables of the knowledge a module names"""
    tables = {
        "CaseFix", "Conflict", "Extraction", "Fact", "HubCheck", "HubCompared", "HubDecision",
        "HubOpinion", "HubPair", "HubPolicy", "HubVote", "Knowledge",
        "KnowledgePart", "KnowledgeWord",
    }  # fmt: skip
    path = ROOT / f"{name.replace('.', '/')}.py"
    if not path.exists():  # a package
        return set()
    found = (x for x in ast.walk(ast.parse(path.read_text("utf-8")))
             if isinstance(x, ast.ImportFrom) and x.module == "app.domain.models")  # fmt: skip
    return {a.name for x in found for a in x.names} & tables


def test_who_reads_the_tables_of_the_knowledge():
    who = {x for x in uses() if not within(x, ["app.knowledge"]) and tables_in(x)}
    assert who == READ_ITS_TABLES


def test_only_the_api_uses_the_agent():
    """It uses recordings and the knowledge, and never the other way."""
    who = {x for x, _ in between(["app"], ["app.agent"]) if not within(x, ["app.agent", "app.api"])}
    assert who == {"app.main", "app.benchmark_ai", "app.benchmark_causes"}


def test_only_the_server_and_its_api_start_the_agent():
    """`runner` is what becomes a program of its own."""
    who = {x for x, there in uses().items() if "app.agent.runner" in there}
    assert who == {"app.main", "app.api.v1.analyses"}


def test_the_code_in_answers_is_from_these_tools():
    """services/code_in_answers.py cannot ask the agent for them."""
    of_code = [x.name for x in tools.EVERY if x.needs == Needs.CODE]
    assert of_code == list(code_in_answers.STEPS)


# They open Parquet files themselves. Nearly all of them read frames or messages. `query.series` and
# `agent.context` have samples, and take the values from `storage.series_file`.
READ_PARQUET = {
    "app.agent.context",
    *(f"app.processing.{x}" for x in ("bus", "changes", "checks", "diagnostics", "doip", "scan")),
    *(f"app.query.{x}" for x in ("frames", "frames_export", "pdus", "series", "trace_order")),
    *(f"{SERVICES}.{x}" for x in (
        "bus_health", "database_fit", "database_values", "diagnostics", "uds_signals",
    )),
    "app.storage.series_file",
}  # fmt: skip


def test_samples_are_only_read_with_their_factor():
    """Most are stored as whole numbers. Read them with `storage.series_file`, or they are wrong."""
    opens = re.compile(r"read_parquet|\bpq\.(read_table|ParquetFile|ParquetDataset)\b")
    paths = (ROOT / "app").rglob("*.py")
    assert {_name(x) for x in paths if opens.search(x.read_text("utf-8"))} == READ_PARQUET
