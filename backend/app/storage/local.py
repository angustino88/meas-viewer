"""Local filesystem storage. All paths are generated here, never taken from a client."""

import os
import shutil
from pathlib import Path

from app.core.config import get_settings


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root
        for name in (
            "uploads-tmp",
            "originals",
            "processed",
            "unpacked",
            "databases",
            "feedback",
            "knowledge",
            "code",
            "tmp",
        ):
            (root / name).mkdir(parents=True, exist_ok=True)

    # uploads
    def upload_path(self, measurement_id: str) -> Path:
        return self.root / "uploads-tmp" / measurement_id

    def create_upload(self, measurement_id: str, size: int) -> None:
        with open(self.upload_path(measurement_id), "wb") as f:
            f.truncate(size)

    def finalize_upload(self, measurement_id: str, fmt: str) -> Path:
        """Atomic: both folders are on the same filesystem. Can be repeated after a crash."""
        source, target = self.upload_path(measurement_id), self.original_path(measurement_id, fmt)
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.exists() or not target.exists():
            os.replace(source, target)
        return target

    def save_original(self, tmp: Path, measurement_id: str, fmt: str) -> None:
        """For files that did not come from the browser directly, but in a ZIP."""
        target = self.original_path(measurement_id, fmt)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(tmp, target)

    # measurement files
    def original_path(self, measurement_id: str, fmt: str) -> Path:
        return self.root / "originals" / measurement_id / f"original.{fmt}"

    def processed_dir(self, measurement_id: str) -> Path:
        return self.root / "processed" / measurement_id

    def frames_path(self, measurement_id: str) -> Path:
        return self.processed_dir(measurement_id) / "frames.parquet"

    def states_path(self, measurement_id: str) -> Path:
        """States of the CAN controllers"""
        return self.processed_dir(measurement_id) / "states.parquet"

    @property
    def unpacked(self) -> Path:
        return self.root / "unpacked"

    def unpacked_dir(self, path: Path) -> Path:
        """For the samples of a converted file, see query/unpacked.py. They are only a copy, so they
        do not count for the storage of anybody."""
        return self.unpacked / path.relative_to(self.root / "processed").with_suffix("")

    def video_path(self, measurement_id: str, video_id: str) -> Path:
        """With the converted data, so that it counts for the storage and is deleted with it."""
        return self.processed_dir(measurement_id) / f"video-{video_id}.mp4"

    def publish(self, tmp: Path, measurement_id: str, relative: str) -> Path:
        """Move a finished file into place. Readers never see a partial file."""
        target = self.processed_dir(measurement_id) / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(tmp, target)
        return target

    def processed_bytes(self, measurement_id: str) -> int:
        folder = self.processed_dir(measurement_id)
        return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())

    def delete_measurement(self, measurement_id: str) -> None:
        self.upload_path(measurement_id).unlink(missing_ok=True)
        for folder in ("originals", "processed", "unpacked"):  # in this order, see unpacked.py
            shutil.rmtree(self.root / folder / measurement_id, ignore_errors=True)

    # databases
    def database_path(self, database_id: str) -> Path:
        """Of a DBC or an ARXML file. The content says which of them it is."""
        return self.root / "databases" / f"{database_id}.dbc"

    def database_index_path(self, database_id: str) -> Path:
        """Of the identifiers in such a file, see services/database_index.py."""
        return self.root / "databases" / f"{database_id}.ids.json"

    def names_path(self, file_id: str) -> Path:
        """Of a file with names for the diagnostics."""
        return self.root / "databases" / f"{file_id}.names"

    def converted_names_path(self, file_id: str) -> Path:
        """What was read in such a file, if this takes time."""
        return self.root / "databases" / f"{file_id}.names.json"

    def picture_path(self, picture_id: str) -> Path:
        """Of a picture in the feedback."""
        return self.root / "feedback" / picture_id

    def document_path(self, entry_id: str) -> Path:
        """Of a document of the knowledge, until its text was read."""
        return self.root / "knowledge" / entry_id

    def code_path(self, version_id: str) -> Path:
        """Of all files of one version of a source code. A database, see services/source_code.py."""
        return self.root / "code" / version_id

    @property
    def car_model(self) -> Path:
        """The car of the vehicle view in 3D. An administrator puts it there, see README.md."""
        return self.root / "car.glb"

    @property
    def tmp(self) -> Path:
        return self.root / "tmp"

    def disk_usage(self) -> tuple[int, int]:
        """(total, free) in bytes."""
        usage = shutil.disk_usage(self.root)
        return usage.total, usage.free


def get_storage() -> LocalStorage:
    return LocalStorage(get_settings().data_dir)
