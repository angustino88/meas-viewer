"""Samples as plain numbers, so that a view of them needs no unpacking.

They are files next to the converted ones, or in LOCAL_DIR. Linux keeps them in the memory that
nobody else needs, once for all processes of the API, and takes it back when it is needed. Nothing
depends on them: without them, the Parquet file is read. The ones not used for the longest time go
first.
"""

import logging
import os
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from app.core.config import get_settings
from app.query.series import Samples, _index
from app.storage import series_file
from app.storage.local import LocalStorage

log = logging.getLogger(__name__)

FEW = 50_000  # samples. A Parquet file with less is read fast enough
MOST_WAITING = 20  # files that wait to be unpacked, in each process
NOTED = 60  # seconds. More often, nobody notes that a file was used
IN_USE = 300  # seconds after which a file can go for another one
STUCK = 600  # seconds without progress: the process that wrote it has ended

_lock = threading.Lock()
_waiting: set[Path] = set()


@lru_cache
def _worker() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(1, thread_name_prefix="unpack")


def _dtype(kind: pa.DataType) -> str | None:
    """The smallest float that has every value of this type. Whole numbers with more than 53 bits
    are rounded, as they are for every chart."""
    if pa.types.is_float32(kind) or pa.types.is_float16(kind) or pa.types.is_boolean(kind):
        return "f4"
    if pa.types.is_integer(kind):
        return "f4" if kind.bit_width <= 16 else "f8"
    return "f8" if pa.types.is_float64(kind) else None


def _files(storage: LocalStorage, path: Path, columns: list[str]) -> dict[str, Path] | None:
    """Where the times and the columns of a Parquet file are, or None if it is not for here."""
    index = _index(path)
    if index.rows.sum() < FEW:
        return None
    schema, folder = index.file.schema_arrow, storage.unpacked_dir(path)
    files = {"t_ns": folder / "t_ns.i8"}
    for name in columns:
        if (dtype := _dtype(series_file.type_of(path, schema, name))) is None:
            return None
        files[name] = folder / f"{name}.{dtype}"
    return files


def find(storage: LocalStorage, path: Path, columns: list[str]) -> Samples | None:
    """The samples of a converted file. If they are not here yet, they are for the next one."""
    if not get_settings().sample_cache_bytes:
        return None
    files = _files(storage, path, columns)
    if files is None:
        return None
    try:
        opened = {name: _open(file) for name, file in files.items()}
    except FileNotFoundError:
        _later(storage, path, columns)
        return None
    return Samples(opened.pop("t_ns"), opened)


def _open(file: Path) -> np.ndarray:
    # Whoever has it open can go on reading, also when it is deleted meanwhile.
    found = np.asarray(np.memmap(file, file.suffix[1:], "r"))
    if file.stat().st_mtime < time.time() - NOTED:
        os.utime(file)
    return found


def _later(storage: LocalStorage, path: Path, columns: list[str]) -> None:
    with _lock:
        if path in _waiting or len(_waiting) >= MOST_WAITING:
            return  # the next view asks again
        _waiting.add(path)
    _worker().submit(_try, storage, path, columns)


def _try(storage: LocalStorage, path: Path, columns: list[str]) -> None:
    try:
        unpack(storage, path, columns)
    except FileNotFoundError:
        log.info("Deleted while it was unpacked: %s", path)
    except Exception:
        log.exception("Could not unpack %s", path)
    finally:
        with _lock:
            _waiting.discard(path)


def unpack(storage: LocalStorage, path: Path, columns: list[str]) -> None:
    files = _files(storage, path, columns)
    missing = {n: f for n, f in (files or {}).items() if not f.exists()}
    if not missing:
        return
    rows = int(_index(path).rows.sum())
    size = sum(rows * np.dtype(f.suffix[1:]).itemsize for f in missing.values())
    if not _make_room(storage, size):
        return
    storage.unpacked_dir(path).mkdir(parents=True, exist_ok=True)
    parts = {}
    try:
        for name, file in missing.items():
            try:
                parts[name] = open(f"{file}.part", "xb")
            except FileExistsError:
                pass  # another process is writing it
        if parts:
            _write(path, {n: (missing[n].suffix[1:], part) for n, part in parts.items()})
        for name, part in parts.items():
            part.flush()
            os.fsync(part.fileno())  # or a power cut could leave a file with wrong values
            part.close()
            os.replace(part.name, missing[name])
    finally:
        for part in parts.values():
            part.close()
            Path(part.name).unlink(missing_ok=True)
        # `delete_measurement` removes the Parquet file first, so nothing of it can stay here.
        if not path.exists():
            shutil.rmtree(storage.unpacked_dir(path), ignore_errors=True)


def _write(path: Path, parts: dict) -> None:
    source = series_file.SeriesFile(path)
    for i in range(source.metadata.num_row_groups):
        # One thread, because somebody could be waiting for a view.
        table = source.read_row_group(i, list(parts), use_threads=False)
        for name, (dtype, part) in parts.items():
            values = table[name]
            if dtype != "i8":
                kind = pa.float32() if dtype == "f4" else pa.float64()
                values = pc.cast(values, kind, safe=False)
            part.write(values.to_numpy().astype(dtype, copy=False).data)  # null is NaN


def _all(storage: LocalStorage) -> list[tuple[float, int, Path]]:
    """When it was used, its size, and the file"""
    found = []
    for file in storage.unpacked.rglob("*.*"):
        try:
            about = file.stat()
        except FileNotFoundError:
            continue  # another process was faster
        found.append((about.st_mtime, about.st_size, file))
    return sorted(found)


def _make_room(storage: LocalStorage, size: int) -> bool:
    settings, now = get_settings(), time.time()
    total, free = storage.local_disk_usage()
    if 100 * (1 - (free - size) / total) > settings.disk_warn_percent:
        return False
    files = _all(storage)
    over = sum(x[1] for x in files) + size - settings.sample_cache_bytes
    old = []
    for used, bytes_, file in files:
        stuck = file.suffix == ".part" and used < now - STUCK
        if stuck or (over > 0 and file.suffix != ".part" and used < now - IN_USE):
            old.append(file)
            over -= bytes_
    if over > 0:
        return False  # everything here is being used, so nothing goes
    for file in old:
        file.unlink(missing_ok=True)
    return True


def remove_orphans(storage: LocalStorage) -> int:
    """Samples of converted files that are gone. Who deletes a recording also deletes them, but only
    on the own PC, see LOCAL_DIR in core/config.py."""
    removed = 0
    folders = {file.parent for _, _, file in _all(storage)}
    for folder in (x for x in folders if not storage.is_converted(x)):
        shutil.rmtree(folder, ignore_errors=True)
        removed += 1
    for folder in storage.unpacked.iterdir():  # what is left of a recording has no files any more
        if not storage.processed_dir(folder.name).exists():
            shutil.rmtree(folder, ignore_errors=True)
    return removed


def clear(storage: LocalStorage) -> bool:
    """When the space on the disk is needed. Returns whether there was something."""
    files = _all(storage)
    for _, _, file in files:
        file.unlink(missing_ok=True)
    return bool(files)
