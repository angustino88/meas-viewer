import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path


def alembic(path, *args):
    env = {**os.environ, "MV_DATABASE_URL": f"sqlite:///{path}", "MV_DATA_DIR": str(path.parent)}
    command = [sys.executable, "-m", "alembic", *args]
    folder = Path(__file__).parent.parent
    r = subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_migrations_make_the_tables_of_the_models(tmp_path):
    path = tmp_path / "new.db"

    def tables():
        with closing(sqlite3.connect(path)) as db:
            return {x for (x,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}

    alembic(path, "upgrade", "head")
    alembic(path, "check")
    assert {"users", "measurements", "live_people"} <= tables()
    alembic(path, "downgrade", "base")
    assert tables() == {"alembic_version"}


def test_people_from_before_the_membership_stay_what_they_are(tmp_path):
    path = tmp_path / "old.db"
    alembic(path, "upgrade", "0001")
    now = "2026-12-01 10:00:00"
    with closing(sqlite3.connect(path)) as db, db:
        for name, role in (("ann", "admin"), ("bob", "user")):
            row = (name, "t", name, name, name, True, role, now, now)
            db.execute("INSERT INTO users VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", row)
        db.execute(
            "INSERT INTO user_settings VALUES ('bob', 'grid', '1', ?)", (now,)
        )  # would go with the table if it was made again

    def roles():
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT count(*) FROM user_settings").fetchone() == (1,)
            return dict(db.execute("SELECT id, role FROM users"))

    alembic(path, "upgrade", "head")
    assert roles() == {"ann": "admin", "bob": "member"}
    alembic(path, "downgrade", "0001")
    assert roles() == {"ann": "admin", "bob": "user"}
