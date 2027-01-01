import os
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path


def alembic(path, *args):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{path}", "DATA_DIR": str(path.parent)}
    command = [sys.executable, "-m", "alembic", *args]
    folder = Path(__file__).parent.parent
    r = subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_migration_makes_the_tables_of_the_models(tmp_path):
    path = tmp_path / "new.db"

    def tables():
        with closing(sqlite3.connect(path)) as db:
            return {x for (x,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}

    alembic(path, "upgrade", "head")
    alembic(path, "check")
    assert {"users", "measurements", "live_people"} <= tables()
    alembic(path, "downgrade", "base")
    assert tables() == {"alembic_version"}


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
