"""Reading ZIP files. Names in them are only used for display, never as paths on the disk."""

import os
import struct
import zipfile
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import inflate64

BLOCK = 1024 * 1024
# Windows packs files above 2 GB with Deflate64, which Python cannot read by itself.
DEFLATE64 = 9
DEFLATE64_BLOCK = 64 * 1024  # up to 1000 times larger when unpacked


class UnpackError(ValueError):
    """The reason why a file in a ZIP cannot be used, for the user."""


@dataclass
class Entry:
    info: zipfile.ZipInfo
    path: str  # in the ZIP

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]

    @property
    def extension(self) -> str:
        return self.name.rsplit(".", 1)[-1].lower() if "." in self.name else ""

    @property
    def size(self) -> int:
        return self.info.file_size


class ZipReader:
    def __init__(self, path: Path):
        try:
            self._zip = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, ValueError, NotImplementedError) as exc:
            raise UnpackError("This ZIP file is damaged or incomplete.") from exc
        self._path = path

    def close(self) -> None:
        self._zip.close()

    def entries(self) -> list[Entry]:
        """All files, without folders and the "._" files that macOS adds."""
        found = []
        for info in self._zip.infolist():
            entry = Entry(info, info.filename.replace("\\", "/").lstrip("/"))
            hidden = entry.path.startswith("__MACOSX/") or entry.name.startswith("._")
            if entry.name and not hidden:
                found.append(entry)
        return found

    def read(self, entry: Entry) -> Iterator[bytes]:
        """The content in blocks. An error at any place means that nothing of it can be used."""
        if entry.info.flag_bits & 1:
            raise UnpackError("protected with a password")
        left = entry.size  # a wrong size must not fill the disk
        try:
            for data in self._blocks(entry.info):
                left -= len(data)
                if left < 0:
                    break
                yield data
        except NotImplementedError as exc:
            raise UnpackError("packed with a method that is not supported") from exc
        except Exception as exc:  # every method has its own errors
            raise UnpackError("damaged") from exc
        if left:
            raise UnpackError("damaged")

    def _blocks(self, info: zipfile.ZipInfo) -> Iterator[bytes]:
        if info.compress_type == DEFLATE64:
            yield from self._deflate64(info)
            return
        with self._zip.open(info) as f:
            while data := f.read(BLOCK):
                yield data

    def _deflate64(self, info: zipfile.ZipInfo) -> Iterator[bytes]:
        with open(self._path, "rb") as f:
            f.seek(info.header_offset)
            signature, name, extra = struct.unpack("<4s22xHH", f.read(30))
            if signature != b"PK\3\4":
                raise zipfile.BadZipFile
            f.seek(name + extra, os.SEEK_CUR)
            inflater, crc, left = inflate64.Inflater(), 0, info.compress_size
            while left and (packed := f.read(min(left, DEFLATE64_BLOCK))):
                left -= len(packed)
                data = inflater.inflate(packed)
                crc = zlib.crc32(data, crc)
                yield data
        if left or crc != info.CRC:
            raise zipfile.BadZipFile

    def extract(self, entry: Entry, target: Path, on_bytes: Callable[[int], None]) -> None:
        """Returns when everything is safely on the disk."""
        with open(target, "wb") as f:
            for data in self.read(entry):
                f.write(data)
                on_bytes(len(data))
            f.flush()
            os.fsync(f.fileno())
