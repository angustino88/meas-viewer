"""Big MF4 and BLF files to measure how fast they are read: see "Big files" in README.md.

The signals and frames are invented. The files are written piece by piece, so the memory stays small
however large they are.

    python -m tests.big_files /data/big              # one MF4 and one BLF, 5 GB each
    python -m tests.big_files /data/big --read       # and then read them as an upload does
"""

import argparse
import os
import tempfile
import time
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from asammdf import MDF, Signal
from can.io import blf

SECOND = 10**9
START = 1_767_225_600  # 2026-01-01 00:00:00 UTC

# --- MF4

# Name, samples per second, number of signals
GROUPS = (("Fast", 1000, 40), ("Medium", 100, 100), ("Slow", 10, 200))
PIECE = 60  # seconds that are in the memory at once


def signal_values(t: np.ndarray, k: int, rng: np.random.Generator) -> np.ndarray:
    """Of each four signals: two measured values, a number in steps, and a state"""
    kind = k % 4
    wave = np.sin(t * (0.01 + k % 37 / 50))
    if kind == 2:
        return (wave * 1000 + 2000).astype("u2")
    if kind == 3:
        return (t / (5 + k % 11) % 6).astype("u1")
    return (wave * 50 + rng.normal(0, 0.5, len(t))).astype("f4")


def piece(rate: int, count: int, begin: int, seconds: int, rng) -> tuple[np.ndarray, list]:
    t = np.arange(begin * rate, (begin + seconds) * rate) / rate
    return t, [signal_values(t, k, rng) for k in range(count)]


def write_mf4(path: Path, seconds: int, compression: int) -> int:
    """Returns the number of samples of all signals."""
    rng = np.random.default_rng(1)
    with MDF(version="4.10", temporary_folder=str(path.parent)) as file:
        file.start_time = np.datetime64(START, "s").item()
        for begin in range(0, seconds, PIECE):
            for number, (name, rate, count) in enumerate(GROUPS):
                t, values = piece(rate, count, begin, min(PIECE, seconds - begin), rng)
                if begin:
                    file.extend(number, [(t, None), *((v, None) for v in values)])
                else:
                    signals = [Signal(v, t, name=f"{name}_{k}") for k, v in enumerate(values)]
                    file.append(signals, comment=name)
        file.save(path, overwrite=True, compression=compression)
    return seconds * sum(rate * count for _, rate, count in GROUPS)


def mf4(path: Path, size: int, compression: int) -> str:
    # How large one second is, from a short file
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        sample = Path(folder) / "sample.mf4"
        write_mf4(sample, 2 * PIECE, compression)
        per_second = sample.stat().st_size / (2 * PIECE)
    seconds = max(int(size / per_second), 1)
    samples = write_mf4(path, seconds, compression)
    signals = sum(count for *_, count in GROUPS)
    return f"{signals} signals, {seconds / 3600:.2f} h, {samples:,} samples"


# --- BLF

# Nine frames of classic CAN on the channels 1 to 3, then one of CAN FD on channel 4
CLASSIC, FD_BYTES = 9, 64
FRAMES_PER_SECOND = 20_000  # of all channels together
IDS = 120  # of each channel

_HEAD = [("sign", "S4"), ("head", "<u2"), ("version", "<u2"), ("size", "<u4"), ("kind", "<u4"),
         ("unit", "<u4"), ("client", "<u2"), ("object_version", "<u2"), ("t", "<u8")]  # fmt: skip
_CLASSIC = np.dtype(
    _HEAD + [("channel", "<u2"), ("flags", "u1"), ("dlc", "u1"), ("id", "<u4"), ("data", "u1", 8)]
)
_FD = np.dtype(
    _HEAD
    + [("channel", "u1"), ("dlc", "u1"), ("valid", "u1"), ("tries", "u1"), ("id", "<u4"),
       ("length", "<u4"), ("flags", "<u4"), ("timing", "<u4"), ("data_timing", "<u4"),
       ("offset", "<u4", 2), ("bits", "<u2"), ("sent", "u1"), ("crc_offset", "u1"), ("crc", "<u4"),
       ("data", "u1", FD_BYTES)]
)  # fmt: skip
_UNIT = np.dtype([("classic", _CLASSIC, CLASSIC), ("fd", _FD)])
UNITS = 128 * 1024 // _UNIT.itemsize  # in one container
FRAMES = UNITS * (CLASSIC + 1)


def payload(number: np.ndarray, width: int) -> np.ndarray:
    """As in real traffic: a counter, two values that change slowly, and bytes that stay."""
    identifier = number % IDS
    turn = number // (IDS * 10)  # how often this identifier was sent
    data = np.empty((len(number), width), "u1")
    data[:] = (identifier[:, None] + np.arange(width) * 17) % 251
    data[:, 0] = turn % 16
    value = (2000 + 1500 * np.sin(turn / 50 + identifier)).astype("u2")
    data[:, 1], data[:, 2] = value & 0xFF, value >> 8
    data[:, 3] = np.random.default_rng(int(number[0])).integers(0, 8, len(number))  # noise
    return data


def container(index: int) -> bytes:
    """The piece number `index` of the file, compressed as a logger writes it"""
    number = np.arange(index * FRAMES, (index + 1) * FRAMES).reshape(UNITS, CLASSIC + 1)
    t = number * (SECOND // FRAMES_PER_SECOND)
    units = np.zeros(UNITS, _UNIT)
    parts = ((units["classic"], slice(0, CLASSIC), 8, blf.CAN_MESSAGE),
             (units["fd"], CLASSIC, FD_BYTES, blf.CAN_FD_MESSAGE_64))  # fmt: skip
    for objects, chosen, width, kind in parts:
        n = number[:, chosen]
        objects["sign"], objects["head"], objects["version"] = b"LOBJ", 32, 1
        objects["size"], objects["kind"] = objects.dtype.itemsize, kind
        objects["unit"], objects["t"] = blf.TIME_ONE_NANS, t[:, chosen]
        objects["id"] = 0x100 + n % IDS
        objects["data"] = payload(n.ravel(), width).reshape(*n.shape, width)
    units["classic"]["channel"] = 1 + number[:, :CLASSIC] % 3
    units["classic"]["dlc"] = 8
    fd = units["fd"]
    fd["channel"], fd["dlc"], fd["valid"] = 4, 15, FD_BYTES
    fd["flags"] = 0x1000 | 0x2000  # CAN FD with the fast part

    raw = units.tobytes()
    packed = zlib.compress(raw)
    size = blf.OBJ_HEADER_BASE_STRUCT.size + blf.LOG_CONTAINER_STRUCT.size + len(packed)
    return b"".join(
        [
            blf.OBJ_HEADER_BASE_STRUCT.pack(
                b"LOBJ", blf.OBJ_HEADER_BASE_STRUCT.size, 1, size, blf.LOG_CONTAINER
            ),
            blf.LOG_CONTAINER_STRUCT.pack(blf.ZLIB_DEFLATE, len(raw)),
            packed,
            bytes(size % 4),
        ]
    )


def write_blf(path: Path, size: int, processes: int) -> int:
    """Returns the number of frames. python-can is far too slow for that many."""
    writer = blf.BLFWriter(path)
    containers, step = 0, processes * 8
    with ProcessPoolExecutor(processes) as pool:
        while writer.file.tell() < size:
            for piece_of_file in pool.map(container, range(containers, containers + step)):
                writer.file.write(piece_of_file)
                containers += 1
                if writer.file.tell() >= size:
                    break
    frames = containers * FRAMES
    head = blf.OBJ_HEADER_BASE_STRUCT.size + blf.LOG_CONTAINER_STRUCT.size
    writer.object_count = frames
    writer.uncompressed_size += containers * (head + UNITS * _UNIT.itemsize)
    writer.start_timestamp = float(START)
    writer.stop_timestamp = START + frames / FRAMES_PER_SECOND
    writer.stop()
    return frames


def write_dbc(path: Path) -> None:
    """For the frames of channel 1 to 3, to measure the decoding too"""
    lines = ['VERSION ""', "", "BU_: ECU", ""]
    for i in range(IDS):
        lines += [
            f"BO_ {0x100 + i} Message_{i}: 8 ECU",
            f' SG_ Counter_{i} : 0|4@1+ (1,0) [0|15] "" ECU',
            f' SG_ Value_{i} : 8|16@1+ (0.1,0) [0|6553.5] "" ECU',
            "",
        ]
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


def blf_file(path: Path, size: int, processes: int) -> str:
    frames = write_blf(path, size, processes)
    write_dbc(path.with_suffix(".dbc"))
    return f"4 channels, {frames / FRAMES_PER_SECOND / 3600:.2f} h, {frames:,} frames"


# --- Reading


def read_mf4(path: Path) -> str:
    from app.core.config import get_settings
    from app.parsers.mdf import MdfReader

    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        reader = MdfReader(path, Path(folder))
        batch = get_settings().convert_batch_bytes
        began = time.monotonic()
        groups = reader.catalog().groups
        catalog = time.monotonic() - began
        samples = 0
        for group in groups:
            channels = [c.index for c in group.channels]
            for t_ns, converted in reader.read(group.index, channels, group.samples, batch):
                samples += len(t_ns) * len(converted)
        reader.close()
    return f"catalog {catalog:.1f} s, {samples:,} samples"


def read_blf(path: Path) -> str:
    from app.core.config import get_settings
    from app.parsers.can_log import CanLogReader
    from app.parsers.native import meadas_native

    reader = CanLogReader(path, "blf")
    frames = sum(len(table) for table in reader.batches(get_settings().frame_batch))
    reader.close()
    native = "with" if meadas_native else "without"
    return f"{frames:,} frames, {native} meadas_native" + "".join(reader.info.warnings)


# ---


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("folder", type=Path, help="where the files are written")
    parser.add_argument("--size", type=float, default=5, help="of each file, in GB (default: 5)")
    parser.add_argument("--only", choices=("mf4", "blf"), help="only one of the two")
    parser.add_argument("--compress", action="store_true", help="compressed MF4, BLF always is")
    parser.add_argument("--read", action="store_true", help="read the files and take the time")
    parser.add_argument("--processes", type=int, default=os.cpu_count(), help="for the BLF file")
    options = parser.parse_args()
    options.folder.mkdir(parents=True, exist_ok=True)
    size = int(options.size * 1e9)

    jobs = {
        "mf4": (lambda p: mf4(p, size, 2 if options.compress else 0), read_mf4),
        "blf": (lambda p: blf_file(p, size, options.processes), read_blf),
    }
    for kind, (write, read) in jobs.items():
        if options.only not in (None, kind):
            continue
        path = options.folder / f"big.{kind}"
        began = time.monotonic()
        about = write(path)
        seconds = time.monotonic() - began
        real = path.stat().st_size / 1e9
        print(f"{path}: {real:.2f} GB, {about}, written in {seconds:.0f} s", flush=True)
        if options.read:
            began = time.monotonic()
            found = read(path)
            seconds = time.monotonic() - began
            print(f"  read in {seconds:.0f} s ({real * 1000 / seconds:.0f} MB/s): {found}")


if __name__ == "__main__":
    main()
