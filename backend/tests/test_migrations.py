import os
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
