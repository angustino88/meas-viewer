"""Opens the source code of one version, or of several at the same time: then the files of each are
in an own folder, as if somebody had put the repositories next to each other. So a search, the
callers of a function and the values of constants go over all of them."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

MOST_TOGETHER = 5  # SQLite could have 10


@dataclass(frozen=True)
class Several:
    parts: tuple[tuple[str, Path], ...]  # the folder of each, and where its files are


type Code = Path | Several


class Database(sqlite3.Connection):
    """The tables files, functions, constants and names, see `source_code.add`"""

    folders: tuple[str, ...] = ()  # of several versions

    def in_file(self, columns: str, table: str, file: int, more: str = "", *values):
        """Rows of one file. Of several versions, an index is only used when the right one is
        asked itself."""
        where = ""
        if self.folders:
            file, n = divmod(file, MOST_TOGETHER)
            where = f"code{n}."
        key = "id" if table == "files" else "file"
        query = f"SELECT {columns} FROM {where}{table} WHERE {key} = ? {more}"
        return self.execute(query, (file, *values))

    def path_of(self, file: int) -> str:
        path = self.in_file("path", "files", file).fetchone()[0]
        return f"{self.folders[file % MOST_TOGETHER]}/{path}" if self.folders else path


def open_code(code: Code) -> closing[Database]:
    """Only to read. All files have to exist."""
    if isinstance(code, Path):
        return closing(sqlite3.connect(_read_only(code), uri=True, factory=Database))
    if len(code.parts) > MOST_TOGETHER:
        raise ValueError("too many versions")
    db = sqlite3.connect(":memory:", uri=True, factory=Database)
    try:
        for n, (_, path) in enumerate(code.parts):
            db.execute(f"ATTACH ? AS code{n}", (_read_only(path),))
        k = MOST_TOGETHER
        for view, columns in {
            "files": f"id * {k} + {{n}} AS id, '{{folder}}/' || path AS path, text",
            "functions": f"file * {k} + {{n}} AS file, name, start, stop",
            "constants": f"file * {k} + {{n}} AS file, name, value, line",
            "names": "name, words",
        }.items():
            parts = []
            for n, (folder, _) in enumerate(code.parts):
                chosen = columns.format(n=n, folder=folder.replace("'", "''"))
                parts.append(f"SELECT {chosen} FROM code{n}.{view}")
            db.execute(f"CREATE TEMP VIEW {view} AS {' UNION ALL '.join(parts)}")
        db.folders = tuple(folder for folder, _ in code.parts)
    except BaseException:
        db.close()
        raise
    return closing(db)


def _read_only(path: Path) -> str:
    return f"{path.resolve().as_uri()}?mode=ro"
