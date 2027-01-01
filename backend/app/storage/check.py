"""The database and the data folder belong together. These checks find out when only one of them is
there, so that nothing is lost."""

from sqlalchemy import inspect, select

from app.core.config import get_settings
from app.core.db import get_engine, session_scope
from app.domain.models import Measurement, Status
from app.storage.local import OF_THE_DATABASE


def check_new_database() -> None:
    """Before the tables are made. A new database does not know the files of the old one, so the
    cleanup would delete them. Without tables, nothing works that could do so, also not a worker
    that still runs."""
    root = get_settings().data_dir
    if inspect(get_engine()).has_table(Measurement.__tablename__) or not any(
        any(folder.iterdir()) for x in OF_THE_DATABASE if (folder := root / x).is_dir()
    ):
        return
    raise SystemExit(
        f"The database is new and empty, but the data folder {root} has recordings or other files "
        "of another database. Meadas does not start, because it would delete them. Nothing was "
        "changed.\n"
        "- Is POSTGRES_PATH new in .env? Take it out and start again. “More than one PC” in "
        "README.md says how to move the database.\n"
        "- Is the database lost? Restore the backup, see “Backup” in README.md.\n"
        "- To begin with an empty database, choose an empty data folder."
    )


def check_mounted() -> None:
    """In each process that uses the files, before it makes the folders, see `LocalStorage`. When a
    storage was not mounted, its folder is there but empty. Uploads would go to a place where nobody
    finds them later."""
    root = get_settings().data_dir
    if (root / "originals").exists() or not inspect(get_engine()).has_table(
        Measurement.__tablename__
    ):
        return
    with session_scope() as s:
        if s.scalar(select(Measurement.id).where(Measurement.status == Status.READY).limit(1)):
            raise SystemExit(
                f"The database has recordings, but the data folder {root} is empty. "
                "Is its disk or storage mounted? If the files are really gone, create the folder "
                "“originals” in it, and start again."
            )
