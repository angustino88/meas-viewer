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


def test_older_texts_get_the_words_of_chinese_and_japanese(tmp_path):
    path = tmp_path / "old.db"
    alembic(path, "upgrade", "0010")
    with closing(sqlite3.connect(path)) as db:
        for i, text in (("a", "制动灯应点亮。"), ("b", "The brake light")):
            db.execute(
                "INSERT INTO knowledge (id, workspace_id, kind, title, size, details, tags, "
                "outdated, start_here, state, tries, added_by_id, updated_at, lengths) VALUES "
                "(?, 'w', 'document', 'T', 1, '{}', '[]', 0, 0, 'ready', 0, 'u', '2026-01-01', ?)",
                (i, b"old"),
            )
            db.execute("INSERT INTO knowledge_parts VALUES (?, 0, NULL, '', ?)", (i, text))
            db.execute("INSERT INTO knowledge_words VALUES ('old', ?, ?)", (i, b"old"))
        db.commit()
    alembic(path, "upgrade", "head")
    with closing(sqlite3.connect(path)) as db:
        words = db.execute("SELECT knowledge_id, word FROM knowledge_words").fetchall()
        lengths = dict(db.execute("SELECT id, lengths FROM knowledge").fetchall())
    assert ("a", "动灯") in words and ("a", "灯") in words and ("a", "old") not in words
    assert [w for i, w in words if i == "b"] == ["old"], "the others are right already"
    assert lengths["a"] != b"old" and lengths["b"] == b"old"
