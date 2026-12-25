"""Reads a description file in a process of its own: with a limit for its time and its memory, and
without harm to the server when a file makes it fail."""

import logging
import subprocess
import sys
import warnings
from collections.abc import Callable
from pathlib import Path

from app.decoders.uds_catalog import Description, InvalidDescription, from_json, to_json

MOST_BYTES = 50_000_000
MOST_MEMORY = 4 << 30
LONGEST = 50  # seconds. The proxy waits for 60

_log = logging.getLogger(__name__)
_REFUSED = 3  # exit code: the message is for the user


def read_apart(module: str, content: bytes) -> Description:
    """`module` calls `serve` when it is started."""
    if len(content) > MOST_BYTES:
        raise InvalidDescription(f"The file is larger than {MOST_BYTES // 10**6} MB.")
    try:
        done = subprocess.run(
            [sys.executable, "-m", module],
            input=content,
            capture_output=True,
            timeout=LONGEST,
            cwd=Path(__file__).parents[2],
        )
    except subprocess.TimeoutExpired as e:
        raise InvalidDescription("Reading the file takes too long. Use a smaller one.") from e
    if done.returncode == _REFUSED:
        raise InvalidDescription(done.stderr.decode())
    if done.returncode:
        _log.error("%s: exit code %s: %s", module, done.returncode, done.stderr.decode()[-2000:])
        raise InvalidDescription("The file cannot be read. It may be too large or damaged.")
    return from_json(done.stdout)


def serve(convert: Callable[[bytes], Description]) -> None:
    """In the other process."""
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MOST_MEMORY, MOST_MEMORY))
    except ImportError, ValueError, OSError:  # not on this system
        pass
    logging.lastResort = None  # what is written to stderr is for the user
    warnings.simplefilter("ignore")
    try:
        result = convert(sys.stdin.buffer.read())
    except InvalidDescription as e:
        sys.stderr.write(str(e))
        sys.exit(_REFUSED)
    sys.stdout.write(to_json(result))
