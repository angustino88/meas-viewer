import threading

import duckdb

from app.core.config import get_settings
from app.storage.local import get_storage

_lock = threading.Lock()
_root: duckdb.DuckDBPyConnection | None = None


def cursor() -> duckdb.DuckDBPyConnection:
    """One in-memory DuckDB per process, one cursor per use.

    Cursors share the memory and thread limits, so parallel requests cannot add up
    to more than the configured amount.
    """
    global _root
    with _lock:
        if _root is None:
            s = get_settings()
            _root = duckdb.connect()
            _root.execute("SET memory_limit = ?", [s.duckdb_memory])
            _root.execute("SET threads = ?", [s.duckdb_threads])
            _root.execute("SET temp_directory = ?", [str(get_storage().local_tmp / "duckdb")])
        return _root.cursor()
