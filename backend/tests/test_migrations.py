import os
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from app.storage.local import LocalStorage


def alembic(path, *args, fails=False):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{path}", "DATA_DIR": str(path.parent)}
    command = [sys.executable, "-m", "alembic", *args]
    folder = Path(__file__).parent.parent
    r = subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True)
    assert (r.returncode != 0) == fails, r.stdout + r.stderr
    return r.stderr


def tables(path):
    with closing(sqlite3.connect(path)) as db:
        return {x for (x,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def test_the_migration_makes_the_tables_of_the_models(tmp_path):
    path = tmp_path / "new.db"
    alembic(path, "upgrade", "head")
    alembic(path, "check")
    assert {"users", "measurements", "live_people"} <= tables(path)
    alembic(path, "downgrade", "base")
    assert tables(path) == {"alembic_version"}


@pytest.mark.parametrize("folder", ["originals", "code"])
def test_a_new_database_does_not_get_the_files_of_another_one(tmp_path, folder):
    """Such as with a new POSTGRES_PATH. The cleanup would delete all of them."""
    known, new = tmp_path / "known.db", tmp_path / "new.db"
    LocalStorage(tmp_path)  # empty folders are fine
    alembic(known, "upgrade", "head")
    file = tmp_path / folder / "a" / "original.blf"
    file.parent.mkdir()
    file.write_text("x")
    said = alembic(new, "upgrade", "head", fails=True)
    assert "The database is new and empty" in said and "POSTGRES_PATH" in said
    assert "Traceback" not in said, "easy to read"
    assert not tables(new), "so nothing else can work with it"
    assert file.read_text() == "x"
    alembic(known, "upgrade", "head")  # the one that they belong to


def test_each_migration_has_its_own_number():
    """Two branches can each add the same one. Git sees no conflict, and then no server starts."""
    folder = Path(__file__).parent.parent / "migrations" / "versions"
    said = {}
    for x in sorted(folder.glob("*.py")):
        text = x.read_text("utf-8")
        said[x.name] = tuple(
            re.search(rf"^{name} = (.+)$", text, re.MULTILINE)[1].strip('"')
            for name in ("revision", "down_revision")
        )
    numbers = [None, *(x[:4] for x in said)]
    expected = {x: (x[:4], str(before)) for x, before in zip(said, numbers, strict=False)}
    assert said == expected, "Give the newer one the next number"
