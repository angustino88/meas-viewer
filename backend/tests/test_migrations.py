import json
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


def test_what_is_there_already_goes_along(tmp_path):
    """The answers of the assistant, and the known problems that were found"""
    path = tmp_path / "old.db"
    alembic(path, "upgrade", "0001")
    now = "2026-01-02 03:04:05.000000"
    causes = {"causes": [{"title": "a"}, {"title": "b"}]}
    answers = {
        "open": (causes, {"0": {}}),
        "wrong": (causes, {"0": {}, "1": {}}),
        "none": ({"causes": []}, {}),
        "running": (None, {}),
    }
    found = [{"id": "k1", "total": 3}, {"id": "gone", "total": 1}]

    def insert(db, table, **values):
        """What is not named gets a value that fits to its type."""
        for _, name, kind, needed, *_ in db.execute(f"PRAGMA table_info({table})"):
            if needed and name not in values:
                numeric = kind.startswith(("INT", "BIG", "FLOAT", "BOOL"))
                values[name] = 0 if numeric else now if kind == "DATETIME" else "{}"
        marks = ", ".join("?" * len(values))
        db.execute(
            f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks})", [*values.values()]
        )

    with closing(sqlite3.connect(path)) as db:
        insert(db, "measurements", id="m1", filename="a.blf", fingerprint="f1")
        insert(db, "knowledge", id="k1", title="Battery")
        items = json.dumps([{"kind": "bus"}, {"kind": "cases", "found": found}])
        insert(db, "check_results", measurement_id="m1", items=items, checked_at=now)
        for i, (result, ruled_out) in answers.items():
            texts = {"result": json.dumps(result), "ruled_out": json.dumps(ruled_out)}
            insert(db, "analyses", id=i, measurement_id="m1", **texts)
        db.commit()
    alembic(path, "upgrade", "head")
    with closing(sqlite3.connect(path)) as db:
        said = dict(db.execute("SELECT id, outcome FROM analyses"))
        assert said == {"open": "open", "wrong": "wrong", "none": "settled", "running": None}
        rows = db.execute("SELECT knowledge_id, file, filename, total FROM case_sightings")
        assert rows.fetchall() == [("k1", "f1", "a.blf", 3)]
        assert db.execute("SELECT start_here FROM knowledge").fetchall() == [(0,)]
