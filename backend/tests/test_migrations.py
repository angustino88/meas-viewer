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


def test_the_knowledge_stays_and_gets_its_index(tmp_path):
    path, now = tmp_path / "old.db", "2026-01-01 00:00:00"
    alembic(path, "upgrade", "0002")
    with closing(sqlite3.connect(path)) as db:
        # Only the knowledge matters here, so its workspace and its author are not there.
        db.execute(
            "INSERT INTO knowledge (id, workspace_id, kind, title, size, details, added_by_id,"
            f" updated_at) VALUES ('k', 'w', 'rule', 'Tires', 9, '{{}}', 'u', '{now}')"
        )
        part = "INSERT INTO knowledge_parts (knowledge_id, number, heading, text, words) VALUES "
        db.execute(part + "('k', 0, '', 'Tire tire', ' tire tire ')")
        db.execute(part + "('k', 1, '', 'Tire door', ' tire door ')")
        db.commit()
    alembic(path, "upgrade", "head")
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("SELECT state, tags, outdated FROM knowledge").fetchall()
        assert rows == [("ready", "[]", 0)]
        assert db.execute("SELECT count(*) FROM knowledge_parts").fetchone() == (2,)
        words = dict(db.execute("SELECT word, found FROM knowledge_words"))
        assert words == {"tire": bytes([0, 0, 2, 0, 1, 0, 1, 0]), "door": bytes([1, 0, 1, 0])}
    alembic(path, "downgrade", "0002")
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("SELECT text, words FROM knowledge_parts ORDER BY number").fetchall()
        assert rows == [("Tire tire", " tire tire "), ("Tire door", " door tire ")]
