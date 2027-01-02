"""How the server does when many people work at the same time: see "Load test" in README.md.

It makes recordings, starts a server of its own with them, lets many people work on them, and
writes a report in Markdown to the standard output. It needs an empty PostgreSQL database in
DATABASE_URL, and refuses any other, so it can never touch real data.
"""

import argparse
import hashlib
import http.client
import json
import os
import platform
import random
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

BACKEND = Path(__file__).parent.parent
HOST, PORT = "127.0.0.1", 8123
SECOND = 10**9
HOUR = 3600 * SECOND
LEVELS = (10, 25, 50, 100, 200)
THINK = 3  # seconds between two actions of a person
SPACE = "load"  # the workspace with the recordings
FRAMES = 2_500_000  # a little less than the log has


def say(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


# --- The recordings and the people


def write_mf4(path: Path) -> None:
    from asammdf import MDF, Signal

    rng, file = np.random.default_rng(1), MDF(version="4.10")
    for name, rate, count in (("Slow", 100, 32), ("Fast", 1000, 16)):
        t = np.arange(rate * 3600) / rate
        signals = []
        for k in range(count):
            values = np.sin(t * (0.01 + k / 50)) * 50 + rng.normal(0, 1, len(t))
            signals.append(Signal(values.astype("f4"), t, name=f"{name}_{k}"))
        file.append(signals, comment=name)
    file.save(path, overwrite=True, compression=2)


def write_log(folder: Path) -> None:
    from app.samples import VEHICLE_DBC, write_vehicle_log

    (folder / "load.dbc").write_text(VEHICLE_DBC)
    write_vehicle_log(folder / "load.blf", 1200)


def add_people(count: int) -> list[str]:
    """In one team, with one workspace. Returns what their browsers send to be signed in."""
    from app.core.db import session_scope
    from app.domain.models import Team, TeamMember, User, UserSession, Workspace, utcnow
    from app.services import workspaces

    tokens = [uuid.uuid4().hex for _ in range(count)]
    with session_scope() as s:
        team = Team(tenant_id="load", name="Load", cost_center="0", quota_bytes=2**50)
        s.add(team)
        s.flush()
        space = {"id": SPACE, "team_id": team.id, "team_access": "view"}
        s.add(Workspace(tenant_id="load", name="Load", **space))
        for i, token in enumerate(tokens):
            user = User(
                tenant_id="load",
                object_id=str(i),
                username=f"user{i}@example.com",
                display_name=f"User {i}",
            )
            s.add(user)
            s.flush()
            workspaces.add_first(s, user)
            s.flush()
            s.add(TeamMember(team_id=team.id, user_id=user.id, role="member" if i else "manager"))
            digest = hashlib.sha256(token.encode()).hexdigest()
            expires = utcnow() + timedelta(hours=12)
            s.add(UserSession(token_hash=digest, user_id=user.id, expires_at=expires))
    return tokens


class Browser:
    """One line to the server. A person has two of them, for what is asked at the same time."""

    def __init__(self, token: str):
        self.token, self.line = token, None

    def ask(self, method: str, path: str, body=None) -> tuple[int, bytes]:
        data, kind = body, "application/octet-stream"
        if body is not None and not isinstance(body, bytes):
            data, kind = json.dumps(body).encode(), "application/json"
        headers = {"Cookie": f"mv_session={self.token}", "Content-Type": kind}
        for attempt in (0, 1):
            fresh = self.line is None
            if fresh:
                self.line = http.client.HTTPConnection(HOST, PORT, timeout=180)
            try:
                self.line.request(method, "/api/v1" + path, data, headers)
                answer = self.line.getresponse()
                return answer.status, answer.read()
            except ConnectionError, http.client.HTTPException:
                self.close()  # the server closes a line on which nothing was asked for 5 seconds
                if fresh or attempt:
                    raise
        raise AssertionError

    def json(self, method: str, path: str, body=None):
        status, data = self.ask(method, path, body)
        if status >= 300:
            raise RuntimeError(f"{method} {path}: {status} {data[:300]!r}")
        return json.loads(data) if data else None

    def close(self) -> None:
        if self.line:
            self.line.close()
        self.line = None


# --- The server


class Server:
    def __init__(self, processes: int, log: Path, containers: int = 0):
        """`containers`: programs of their own for the questions to the assistant"""
        self.log = log.open("a")
        env = os.environ | {"ASSISTANT_CONTAINERS": str(containers)}
        # With the share of the PC that they have in docker-compose.dev.yml
        apart = env | {"DUCKDB_MEMORY": "1GB"}
        self.beside = [
            subprocess.Popen([sys.executable, "-m", "app.agent.runner"], cwd=BACKEND, env=apart,
                             stdout=self.log, stderr=self.log)
            for _ in range(containers)
        ]  # fmt: skip
        command = [sys.executable, "-m", "uvicorn", "app.main:app", "--host", HOST]
        command += ["--port", str(PORT), "--no-access-log", "--workers", str(processes)]
        self.process = subprocess.Popen(
            command, cwd=BACKEND, env=env, stdout=self.log, stderr=self.log
        )
        for _ in range(300):
            try:
                if Browser("").ask("GET", "/auth/config")[0] == 200:
                    return
            except OSError:
                pass
            if self.process.poll() is not None:
                break
            time.sleep(0.2)
        raise RuntimeError(f"The server did not start: {log.read_text()[-2000:]}")

    def _each(self) -> list[int]:
        found = [self.process.pid, *(x.pid for x in self.beside)]
        for folder in Path("/proc").glob("[0-9]*"):
            try:
                if int((folder / "stat").read_text().rsplit(")", 1)[1].split()[1]) == found[0]:
                    found.append(int(folder.name))
            except OSError:
                pass  # it has ended in the meantime
        return found

    def cpu(self) -> float:
        """Seconds of all processes"""
        ticks = 0
        for pid in self._each():
            parts = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
            ticks += int(parts[11]) + int(parts[12])
        return ticks / os.sysconf("SC_CLK_TCK")

    def memory(self) -> float:
        """GB, without the files that the system keeps in its cache"""
        total = 0
        for pid in self._each():
            for line in Path(f"/proc/{pid}/status").read_text().splitlines():
                if line.startswith("RssAnon"):
                    total += int(line.split()[1])
        return total / 1e6

    def stop(self) -> None:
        if self.log.closed:
            return
        for x in (self.process, *self.beside):
            x.terminate()
        for x in (self.process, *self.beside):
            x.wait(30)
        self.log.close()


class Watch:
    """CPU cores and the most memory of the server while something is done"""

    def __init__(self, server: Server):
        self.server, self.peak, self.stopped = server, 0.0, threading.Event()

    def __enter__(self):
        self.cpu, self.begin = self.server.cpu(), time.monotonic()
        self.thread = threading.Thread(target=self._look, daemon=True)
        self.thread.start()
        return self

    def _look(self) -> None:
        while not self.stopped.is_set():
            self.peak = max(self.peak, self.server.memory())
            self.stopped.wait(0.1)

    def __exit__(self, *_) -> None:
        self.seconds = time.monotonic() - self.begin
        self.used = self.server.cpu() - self.cpu
        self.stopped.set()
        self.thread.join()

    @property
    def cores(self) -> float:
        return self.used / self.seconds


# --- What people do


class Setup:
    """What was uploaded"""

    def __init__(self, first: Browser, folder: Path):
        self.mf4 = f"/measurements/{self._upload(first, folder / 'load.mf4')}"
        self.log = f"/measurements/{self._upload(first, folder / 'load.blf')}"
        for path in (self.mf4, self.log):
            self._wait(lambda path=path: first.json("GET", path)["status"] == "READY")
        frames = first.json("GET", self.log)["frame_count"]
        assert frames >= FRAMES, frames
        self._attach(first, folder / "load.dbc")
        signals = [x for g in first.json("GET", f"{self.mf4}/channels") for x in g["signals"]]
        self.slow = [x["id"] for x in signals if x["name"].startswith("Slow_")]
        self.fast = [x["id"] for x in signals if x["name"].startswith("Fast_")]
        self.shown = self.slow[:5] + self.fast[:5]
        # They are converted when somebody looks at them for the first time.
        query = f"{self.mf4}/signals/query", {"signal_ids": self.slow + self.fast}
        self._wait(lambda: first.ask("POST", *query)[0] == 200)

    @staticmethod
    def _upload(b: Browser, path: Path) -> str:
        data, url = path.read_bytes(), "/measurements/uploads"
        body = {"filename": path.name, "size_bytes": len(data), "workspace_id": SPACE}
        x = b.json("POST", url, body)
        size = x["chunk_bytes"]
        for i in range(x["total_chunks"]):
            b.json("PUT", f"{url}/{x['id']}/chunks/{i}", data[i * size : (i + 1) * size])
        b.json("POST", f"{url}/{x['id']}/complete")
        return x["id"]

    def _attach(self, b: Browser, path: Path) -> None:
        edge = uuid.uuid4().hex
        head = f'Content-Disposition: form-data; name="file"; filename="{path.name}"'
        body = f"--{edge}\r\n{head}\r\n\r\n".encode() + path.read_bytes()
        body += f"\r\n--{edge}--\r\n".encode()
        line = http.client.HTTPConnection(HOST, PORT, timeout=60)
        kind = f"multipart/form-data; boundary={edge}"
        headers = {"Cookie": f"mv_session={b.token}", "Content-Type": kind}
        line.request("POST", "/api/v1/databases", body, headers)
        found = json.loads(line.getresponse().read())["id"]
        line.close()
        b.json("POST", f"{self.log}/databases", {"database_id": found, "can_channel": 1})

    @staticmethod
    def _wait(check) -> None:
        end = time.monotonic() + 600
        while not check():
            if time.monotonic() > end:
                raise RuntimeError("The recordings were not ready after 10 minutes.")
            time.sleep(0.5)

    def view(self, signals: list[str], start: int = 0, length: int = HOUR) -> tuple:
        body = {"signal_ids": signals, "start_ns": start, "end_ns": start + length}
        return "POST", f"{self.mf4}/signals/query", {**body, "max_points": 2000}

    def zoom(self, r: random.Random, signals: list[str], seconds: int) -> tuple:
        return self.view(signals, r.randrange(HOUR - seconds * SECOND), seconds * SECOND)

    def probes(self, r: random.Random, signals: list[str]) -> tuple:
        body = {"p1_ns": r.randrange(HOUR), "p2_ns": r.randrange(HOUR)}
        return "POST", f"{self.mf4}/probes", {"signal_ids": signals, **body}

    def statistics(self, signals: list[str], start: int = 0) -> tuple:
        body = {"signal_ids": signals, "start_ns": start, "end_ns": HOUR}
        return "POST", f"{self.mf4}/statistics", body

    def page(self, row: int, more: str = "") -> tuple:
        return "GET", f"{self.log}/frames?offset={row}&limit=200{more}"


class Times:
    def __init__(self):
        self.ms: dict[str, list[float]] = defaultdict(list)
        self.errors: list[str] = []

    def ask(self, kind: str, b: Browser, question: tuple) -> None:
        begin = time.perf_counter()
        try:
            status, data = b.ask(*question)
            if status != 200:
                raise RuntimeError(f"{status} {data[:200]!r}")
            self.ms[kind].append((time.perf_counter() - begin) * 1000)
        except Exception as error:
            self.errors.append(f"{kind}: {error!r}")


def part(values: list[float], p: float) -> float:
    values = sorted(values)
    return values[min(int(p * len(values)), len(values) - 1)]


def in_ms(value: float) -> str:
    return f"{value:,.0f} ms"


def work(x: Setup, times: Times, token: str, seed: int, end: float) -> None:
    """One person: zooms and reads values, scrolls the trace, and sometimes looks at everything.
    Each has a range of their own, so no answer is known already."""
    r, one, two = random.Random(seed), Browser(token), Browser(token)
    time.sleep(r.random() * THINK)
    while time.monotonic() < end:
        what = r.random()
        if what < 0.65:
            times.ask("Zoom", one, x.zoom(r, x.shown, r.choice([5, 20, 60, 300])))
            times.ask("Values at the probes", one, x.probes(r, x.shown))
        elif what < 0.72:
            times.ask("Whole hour", one, x.view(x.shown, r.randrange(SECOND)))
        elif what < 0.77:
            times.ask(
                "Statistics of the whole hour", one, x.statistics(x.shown, r.randrange(SECOND))
            )
        else:
            row = r.randrange(FRAMES - 400)
            beside = threading.Thread(
                target=times.ask, args=("Page of the trace", two, x.page(row + 200))
            )
            beside.start()
            times.ask("Page of the trace", one, x.page(row))
            beside.join()
        time.sleep(r.uniform(0.5, 1.5) * THINK)
    one.close()
    two.close()


def together(tokens: list[str], question) -> tuple[list[float], list[str]]:
    """All of them ask at the same moment. `question` gets the number of the person."""
    times, begin = Times(), threading.Barrier(len(tokens), timeout=60)

    def go(i: int) -> None:
        b = Browser(tokens[i])
        b.json("GET", "/auth/me")
        begin.wait()
        times.ask("x", b, question(i))
        b.close()

    with ThreadPoolExecutor(len(tokens)) as pool:
        list(pool.map(go, range(len(tokens))))
    return times.ms["x"], times.errors


# --- The parts of the report


def alone(x: Setup, server: Server, token: str) -> list[str]:
    r, b = random.Random(1), Browser(token)

    def later() -> int:  # another range each time, so no answer is known already
        return r.randrange(SECOND)

    cases = [
        ("Zoom to 60 s, 10 signals with 100 Hz", 20, lambda: x.zoom(r, x.slow[:10], 60)),
        ("Zoom to 60 s, 10 signals with 1,000 Hz", 20, lambda: x.zoom(r, x.fast[:10], 60)),
        ("Whole hour, 10 signals with 100 Hz", 20, lambda: x.view(x.slow[:10], later())),
        ("Whole hour, 1 signal with 1,000 Hz", 10, lambda: x.view(x.fast[:1], later())),
        ("Whole hour, 16 signals with 1,000 Hz", 5, lambda: x.view(x.fast, later())),
        ("Values at the probes, 10 signals", 20, lambda: x.probes(r, x.fast[:10])),
        ("Statistics of the whole hour, 10 signals with 1,000 Hz", 5,
         lambda: x.statistics(x.fast[:10], later())),
        ("Page of the trace", 20, lambda: x.page(r.randrange(FRAMES))),
    ]  # fmt: skip
    lines = ["| Request | Typical | Slowest | CPU time |", "| --- | --- | --- | --- |"]
    for name, count, question in cases:
        times = Times()
        times.ask("before", b, question())
        cpu = server.cpu()
        for _ in range(count):
            times.ask("x", b, question())
        cpu, ms = (server.cpu() - cpu) * 1000 / count, times.ms["x"]
        note = f" ({len(times.errors)} failed)" if times.errors else ""
        slowest = in_ms(max(ms)) if ms else "-"
        typical = in_ms(part(ms, 0.5)) if ms else "-"
        lines.append(f"| {name}{note} | {typical} | {slowest} | {in_ms(cpu)} |")
    return lines


def many(x: Setup, server: Server, tokens: list[str], levels, seconds: int) -> list[str]:
    head = ["Users", "Requests per second", "Zoom, typical", "Zoom, 95%", "CPU cores", "Memory",
            "Failed"]  # fmt: skip
    lines = [f"| {' | '.join(head)} |", "|" + " --- |" * len(head)]
    details, errors = [], []
    for users in levels:
        say(f"{users} people for {seconds} s …")
        times = Times()
        with Watch(server) as seen:
            end = time.monotonic() + seconds
            people = [
                threading.Thread(target=work, args=(x, times, tokens[i], users * 1000 + i, end))
                for i in range(users)
            ]
            for person in people:
                person.start()
            for person in people:
                person.join()
        done = sum(map(len, times.ms.values()))
        zoom = times.ms["Zoom"] or [float("nan")]
        cells = [users, f"{done / seen.seconds:.1f}", in_ms(part(zoom, 0.5)),
                 in_ms(part(zoom, 0.95)), f"{seen.cores:.1f}", f"{seen.peak:.1f} GB",
                 len(times.errors)]  # fmt: skip
        lines.append(f"| {' | '.join(map(str, cells))} |")
        errors += times.errors
        for kind, ms in sorted(times.ms.items()):
            half, most = in_ms(part(ms, 0.5)), in_ms(part(ms, 0.95))
            details.append(f"| {users} | {kind} | {len(ms)} | {half} | {most} |")
    lines += ["", "Each action:", "", "| Users | Action | Requests | Typical | 95% |"]
    lines += ["| --- | --- | --- | --- | --- |", *details]
    if errors:
        lines += ["", "The first problems:", "", *(f"- `{e[:300]}`" for e in errors[:5])]
    return lines


def at_once(x: Setup, server: Server, tokens: list[str]) -> list[str]:
    head = ["What all of them ask for at the same moment", "People", "Typical", "Slowest", "Memory",
            "Failed"]  # fmt: skip
    lines = [f"| {' | '.join(head)} |", "|" + " --- |" * len(head)]
    cases = [("The same new view of 60 s, as in Collaborate", n, True) for n in (10, 50)]
    cases += [("The whole hour, 16 signals with 1,000 Hz, all different", n, False)
              for n in (1, 10, 30)]  # fmt: skip
    for number, (name, people, same) in enumerate(cases):
        say(f"{name}: {people} …")
        ms, errors = [], []
        with Watch(server) as seen:
            for turn in range(5 if same else 1):
                if same:
                    start = (number * 10 + turn + 1) * 37 * SECOND
                    view = x.view(x.shown, start, 60 * SECOND)
                    found = together(tokens[:people], lambda _, view=view: view)
                else:
                    start = number * 100_000 + 1  # ns, so nearly the same for the server
                    found = together(
                        tokens[:people], lambda i, start=start: x.view(x.fast, start + i)
                    )
                ms, errors = ms + found[0], errors + found[1]
        cells = [name, people, in_ms(part(ms, 0.5)), in_ms(max(ms)), f"{seen.peak:.1f} GB",
                 len(errors)] if ms else [name, people, "-", "-", "-", len(errors)]  # fmt: skip
        lines.append(f"| {' | '.join(map(str, cells))} |")
    return lines


class FakeAi(ThreadingHTTPServer):
    """Answers at once, so what is measured is the work of the server for each step"""

    daemon_threads = True

    def __init__(self):
        super().__init__((HOST, 0), _Answers)
        self.steps, self.lock = 0, threading.Lock()
        self.address = f"http://{HOST}:{self.server_port}/v1"
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def next(self, asked: str) -> dict:
        """Steps that look at the whole recording, and after three of them the answer"""
        if '"summary"' in asked:
            return {"summary": "Nothing is wrong."}
        with self.lock:
            self.steps += 1
            n = self.steps
        moment = random.Random(n).randrange(100, 3400)
        return {"why": "To load the server"} | (
            {"action": "finish"} if n % 4 == 0
            else {"action": "what_changed", "start_s": moment} if n % 2
            else {"action": "what_goes_with", "start_s": moment, "end_s": moment + 30}
        )  # fmt: skip


class _Answers(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        form = json.dumps(body.get("response_format") or body["messages"][0])
        message = {"role": "assistant", "content": json.dumps(self.server.next(form))}
        tokens = {"prompt_tokens": 1, "completion_tokens": 1}
        answer = {"choices": [{"message": message, "finish_reason": "stop"}], "usage": tokens}
        data = json.dumps(answer).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_) -> None:
        pass


def asking(x: Setup, token: str, end: float, done: list[int]) -> None:
    """One question after the other, as somebody who does not wait"""
    b = Browser(token)
    url = f"{x.mf4}/ai/analyses"
    while time.monotonic() < end:
        a = b.json("POST", url, {"question": "Why?"})
        while time.monotonic() < end and a["state"] == "running":
            time.sleep(0.5)
            a = b.json("GET", f"{url}/{a['id']}")
        done.append(len(a["steps"]))
    b.close()


def questions(x: Setup, options: argparse.Namespace, log: Path, ai: FakeAi, tokens: list[str]):
    """Whether questions to the assistant make the work of others slow, and what a program of its
    own changes about it"""
    head = ["The assistant works", "Zoom, typical", "Zoom, 95%", "All requests, 95%",
            "Steps per second", "CPU cores", "Memory", "Failed"]  # fmt: skip
    lines = [f"| {' | '.join(head)} |", "|" + " --- |" * len(head)]
    people, asked, seconds = options.users[0], options.questions, max(options.seconds, 30)
    cases = [("Nobody asks", 0, 0), ("In the processes of the API", 0, asked),
             ("In 2 containers", 2, asked)]  # fmt: skip
    for name, containers, count in cases:
        say(f"{people} people, and {count} questions at once: {name} …")
        server = Server(options.processes, log, containers)
        try:
            times, done = Times(), []
            before, end = ai.steps, time.monotonic() + seconds
            threads = [
                threading.Thread(target=work, args=(x, times, tokens[i], 7000 + i, end))
                for i in range(people)
            ]
            threads += [
                threading.Thread(target=asking, args=(x, tokens[people + i], end, done))
                for i in range(count)
            ]
            with Watch(server) as seen:
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()
        finally:
            server.stop()
        every = [ms for some in times.ms.values() for ms in some]
        cells = [name, in_ms(part(times.ms["Zoom"], 0.5)), in_ms(part(times.ms["Zoom"], 0.95)),
                 in_ms(part(every, 0.95)), f"{(ai.steps - before) / seconds:.1f}",
                 f"{seen.cores:.1f}", f"{seen.peak:.1f} GB", len(times.errors)]  # fmt: skip
        lines.append(f"| {' | '.join(map(str, cells))} |")
    return lines


def machine() -> list[str]:
    def find(path: str, key: str) -> str:
        for line in Path(path).read_text().splitlines():
            if line.startswith(key):
                return line.split(":", 1)[1].strip()
        return "unknown"

    memory = int(find("/proc/meminfo", "MemTotal").split()[0]) / 1024**2
    return [
        f"| CPU | {find('/proc/cpuinfo', 'model name')} |",
        f"| Cores that the system shows | {len(os.sched_getaffinity(0))} |",
        f"| Memory | {memory:.0f} GiB |",
        f"| System | {platform.system()} {platform.release()} |",
    ]


def check_empty() -> None:
    from sqlalchemy import inspect

    from app.core.db import get_engine

    if get_engine().dialect.name != "postgresql":
        sys.exit("DATABASE_URL has to be an empty PostgreSQL database, only for this test.")
    if inspect(get_engine()).get_table_names():
        sys.exit("The database in DATABASE_URL is not empty. This test needs one of its own.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processes", type=int, default=4, help="of the API")
    parser.add_argument("--seconds", type=int, default=20, help="for each number of people")
    parser.add_argument("--users", type=int, nargs="+", default=LEVELS)
    parser.add_argument("--questions", type=int, default=0,
                        help="to the assistant at once. Then only this is measured")  # fmt: skip
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=os.environ.get("DATA_DIR"), prefix="load-") as name:
        # Settings are read when the app is imported, so the environment comes first.
        os.environ |= {
            "DATA_DIR": f"{name}/data", "JOB_BACKEND": "thread", "EXAMPLES": "false",
            "AAD_TENANT_ID": str(uuid.uuid4()), "AAD_CLIENT_ID": "load",
            "AI_BASE_URL": "", "AI_MODEL": "", "EMAIL_HOST": "",
        }  # fmt: skip
        if options.questions:
            ai = FakeAi()
            os.environ |= {"AI_BASE_URL": ai.address, "AI_MODEL": "none"}
        check_empty()
        run(options, Path(name), ai if options.questions else None)


def run(options: argparse.Namespace, folder: Path, ai: FakeAi | None) -> None:
    began = time.monotonic()
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND, check=True, stdout=sys.stderr,
    )  # fmt: skip
    say("Making the recordings, about a minute …")
    write_mf4(folder / "load.mf4")
    write_log(folder)
    tokens = add_people(max(*options.users, 50) + options.questions)
    server = Server(options.processes, folder / "server.log")
    try:
        say("Uploading and converting them …")
        x = Setup(Browser(tokens[0]), folder)
        if ai:
            server.stop()
            found = questions(x, options, folder / "server.log", ai, tokens)
            return report(options, began, [("Questions to the assistant", found)])
        say("Each request alone …")
        parts = [
            ("One request at a time", alone(x, server, tokens[0])),
            ("Many people who work", many(x, server, tokens, options.users, options.seconds)),
            ("Many people at the same moment", at_once(x, server, tokens)),
        ]
    except BaseException:
        say((folder / "server.log").read_text()[-3000:])
        raise
    finally:
        server.stop()
    report(options, began, parts)


def report(options: argparse.Namespace, began: float, parts: list[tuple[str, list[str]]]) -> None:
    from app.core.config import get_settings

    s = get_settings()
    print("# Load test of Meadas\n")
    print("| Item | Value |\n| --- | --- |")
    print(f"| Date | {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())} |")
    print("\n".join(machine()))
    print(f"| Processes of the API | {options.processes} |")
    print(f"| Memory for DuckDB, each process | {s.duckdb_memory} |")
    print(f"| Memory for long time ranges, each process | {s.read_memory_bytes / 1e9:g} GB |")
    print(f"| Unpacked samples, all processes together | {s.sample_cache_bytes / 1e9:g} GB |")
    print(f"| Seconds for each number of people | {options.seconds} |")
    print(f"| Duration of the test | {(time.monotonic() - began) / 60:.0f} min |")
    for title, lines in parts:
        print(f"\n## {title}\n")
        print("\n".join(lines))


if __name__ == "__main__":
    main()
