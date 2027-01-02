#!/usr/bin/env python3
"""Uploads recordings to Meadas with an access key, for example from a test bench.

    export MEADAS_KEY="meadas_..."        (PowerShell: $env:MEADAS_KEY = "meadas_...")
    python meadas_upload.py https://meadas.example.com drive.mf4 city.blf --wait

It needs Python 3.9 or newer, and nothing else. Make the key in Meadas: Share, Access keys. It is
not an option of this program, because other people on this PC could see it in the list of programs.

An upload that was interrupted goes on where it stopped when you start the program again. A file
that is in the workspace already is not uploaded again.

The exit code is 0 when everything has worked, 1 when a file has failed, and 2 when the program
was not started correctly.
"""

import argparse
import base64
import hashlib
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SAMPLE = 1024 * 1024
TRIES = 6  # for each request: after 1, 2, 4, 8 and 16 seconds
TIMEOUT = 120  # seconds without any answer
OFTEN = 3  # seconds between two questions whether a recording is ready


class Failed(Exception):
    """The message is shown to the user."""

    def __init__(self, message, status=0):
        super().__init__(message)
        self.status = status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Another address would get the key too, so the user has to enter the right one."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        to = urllib.parse.urlsplit(newurl)
        raise Failed(f"The server has another address. Use {to.scheme}://{to.netloc}")


class Server:
    def __init__(self, address, key, ca=None):
        self.address = address.rstrip("/")
        self._key = key
        context = ssl.create_default_context(cafile=ca)
        https = urllib.request.HTTPSHandler(context=context)
        self._opener = urllib.request.build_opener(_NoRedirect, https)

    def ask(self, method, path, body=None, headers=None):
        """The answer as JSON, or None without one. Tries again when that can help."""
        headers = {"Authorization": f"Bearer {self._key}", **(headers or {})}
        if isinstance(body, dict):
            body = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        elif body is not None:
            headers["Content-Type"] = "application/octet-stream"
        url = f"{self.address}/api/v1{path}"
        for left in reversed(range(TRIES)):
            request = urllib.request.Request(url, body, headers, method=method)
            try:
                with self._opener.open(request, timeout=TIMEOUT) as answer:
                    data = answer.read()
                    return json.loads(data) if data else None
            except urllib.error.HTTPError as error:
                problem = Failed(_detail(error), error.code)
                # 422 for a part: it was damaged on the way. 507: the disk is full
                again = error.code in (408, 429) or error.code >= 500 and error.code != 507
                if not (again or error.code == 422 and method == "PUT"):
                    raise problem from None
            except ValueError:
                raise Failed("This address does not belong to Meadas.") from None
            except urllib.error.URLError as error:
                if isinstance(error.reason, ssl.SSLCertVerificationError):
                    raise Failed(
                        "The certificate of the server is not known on this PC. Name the file "
                        f"with the root certificate of your company with --ca. ({error.reason})"
                    ) from None
                problem = Failed(f"The server cannot be reached: {error.reason}")
            except OSError as error:  # the connection broke, or took too long
                problem = Failed(f"The connection broke: {error}")
            if left:
                time.sleep(2 ** (TRIES - 1 - left))
        raise problem


def _detail(error):
    try:
        detail = json.loads(error.read())["detail"]
    except ValueError, KeyError, TypeError, OSError:
        detail = None
    return detail if isinstance(detail, str) else f"The server reported an error ({error.code})."


def fingerprint(path):
    """With it, the server finds the same file, and an upload that was interrupted."""
    size = path.stat().st_size
    result = hashlib.sha256(str(size).encode())
    with open(path, "rb") as f:
        if size <= 3 * SAMPLE:
            result.update(f.read())
        else:
            for offset in (0, (size - SAMPLE) // 2, size - SAMPLE):
                f.seek(offset)
                result.update(f.read(SAMPLE))
    return result.hexdigest()


def upload(server, path, say):
    """Returns the recording as the server describes it."""
    try:
        size = path.stat().st_size
        if not size:
            raise Failed("This file is empty.")
        body = {"filename": path.name, "size_bytes": size, "fingerprint": fingerprint(path)}
        state = server.ask("POST", "/measurements/uploads", body)
        if state["status"] == "duplicate":
            say("is in the workspace already")
            return state["measurement"]
        there = {x["index"]: x["sha256"] for x in state["received"]}
        url, total = f"/measurements/uploads/{state['id']}", state["total_chunks"]
        with open(path, "rb") as f:
            for index in range(total):
                part = f.read(min(state["chunk_bytes"], size - f.tell()))
                digest = hashlib.sha256(part)
                if there.get(index) != digest.hexdigest():
                    text = base64.b64encode(digest.digest()).decode()
                    headers = {"Content-Digest": f"sha-256=:{text}:"}
                    server.ask("PUT", f"{url}/chunks/{index}", part, headers)
                say(f"{100 * (index + 1) // total} %", passing=True)
        if path.stat().st_size != size:
            raise Failed("The file has changed during the upload. Start it again when it is ready.")
        recording = server.ask("POST", f"{url}/complete")
    except OSError as error:
        raise Failed(f"The file cannot be read: {error.strerror or error}") from None
    say("uploaded")
    return recording


def wait(server, recording, minutes):
    """Until the server has read it. Returns None for a ZIP file, whose recordings replace it."""
    end = time.monotonic() + 60 * minutes
    while recording["status"] in ("QUEUED", "INDEXING"):
        if time.monotonic() > end:
            raise Failed(f"The server has not read it within {minutes:g} minutes.")
        time.sleep(OFTEN)
        try:
            recording = server.ask("GET", f"/measurements/{recording['id']}")
        except Failed as error:
            if error.status == 404 and recording["format"] == "zip":
                return None
            raise
    if recording["status"] == "FAILED":
        raise Failed(recording["error"] or "The server cannot read this file.")
    return recording


def _options():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("address", help="of Meadas, for example https://meadas.example.com")
    parser.add_argument("files", nargs="+", type=Path, help="MF4, MDF, BLF, ASC, ZIP or videos")
    parser.add_argument("--wait", action="store_true", help="until the server has read the files")
    parser.add_argument("--minutes", type=float, default=60, help="to wait for each file (60)")
    parser.add_argument("--ca", help="file with the root certificate of your company (PEM)")
    options = parser.parse_args()
    address = urllib.parse.urlsplit(options.address)
    if address.scheme not in ("http", "https") or not address.hostname:
        parser.error("The address must begin with https:// or http://")
    options.key = os.environ.get("MEADAS_KEY", "").strip()
    if not re.fullmatch(r"meadas_[A-Za-z0-9_-]+", options.key):
        parser.error("Set MEADAS_KEY to your access key. Make one in Meadas: Share, Access keys.")
    if options.ca and not Path(options.ca).is_file():
        parser.error(f"There is no file {options.ca}")
    if address.scheme == "http" and address.hostname not in ("localhost", "127.0.0.1", "::1"):
        print("Warning: without https, others in the network can read the key.", file=sys.stderr)
    return options


def main():
    options = _options()
    server, failed = Server(options.address, options.key, options.ca), 0
    for path in options.files:

        def say(text, passing=False, path=path):
            if not passing:
                print(f"{path.name}: {text}", flush=True)
            elif sys.stdout.isatty():
                print(f"\r{path.name}: {text} ", end="\r", flush=True)

        try:
            recording = upload(server, path, say)
            if options.wait:
                recording = wait(server, recording, options.minutes)
                say("ready" if recording else "unpacked")
            if recording and recording["format"] != "zip":
                say(f"{server.address}/#/m/{recording['id']}")
        except Failed as error:
            failed += 1
            print(f"{path.name}: {error}", file=sys.stderr, flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("Stopped. Start it again to go on with the same upload.")
