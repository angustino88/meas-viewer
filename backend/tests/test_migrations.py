import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path


def test_the_migrations_make_the_tables_of_the_models(tmp_path):
    path = tmp_path / "new.db"
    env = {**os.environ, "MV_DATABASE_URL": f"sqlite:///{path}", "MV_DATA_DIR": str(tmp_path)}

    def alembic(*args):
        command = [sys.executable, "-m", "alembic", *args]
        folder = Path(__file__).parent.parent
        r = subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr

    def tables():
        with closing(sqlite3.connect(path)) as db:
            return {x for (x,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}

    alembic("upgrade", "head")
    alembic("check")
    assert {"users", "measurements", "live_people"} <= tables()
    alembic("downgrade", "base")
    assert tables() == {"alembic_version"}
