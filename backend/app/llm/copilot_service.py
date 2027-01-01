"""GitHub Copilot as an AI that understands the chat completions of OpenAI, so that ai.py can ask it
like all others. It is a program of its own, in infra/copilot.Dockerfile:

    python -m uvicorn copilot_service:app --port 8080

Copilot can only be asked with the SDK of GitHub, which needs the program of Copilot. That is made
for agents that run commands and change files. So it is in a container without data, database and
settings. It gets no tools, and each question has a new one, which is gone after the answer. Nothing
of one person is there for the next one, and no question or token is kept or written into the log.

Only the other containers reach it. Each question brings the GitHub token of the person who asks.
"""

import asyncio
import json
import logging
import os
import re
import ssl
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

log = logging.getLogger("uvicorn.error")

MOST_SECONDS = 600  # the one who asks mostly gives up earlier, which ends it too
MOST_AT_ONCE = 24  # each takes about 120 MB
MOST_BYTES = 8_000_000
# All that the program of Copilot gets from here
PASSED = ("PATH", "HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy", "SSL_CERT_FILE")
PASSED += ("NODE_EXTRA_CA_CERTS", "COPILOT_CLI_EXTRACT_DIR")
CERTIFICATE = "/tmp/root-ca.pem"
# Only for tests, with a small server instead of GitHub
PASSED += ("COPILOT_DEBUG_GITHUB_API_URL", "COPILOT_API_URL")
MOST_RETRIES = 2  # after “too many requests”. Copilot itself would go on for minutes
_ACCOUNT = re.compile(r"Copilot user info: (\d{3})")
_free = asyncio.Semaphore(MOST_AT_ONCE)


class TooMany(Exception):
    data = {"statusCode": 429}


def _client(home: str):
    from copilot import CopilotClient
    from copilot.client import RuntimeConnection

    env = {k: os.environ[k] for k in PASSED if os.environ.get(k)}
    return CopilotClient(
        mode="empty",  # nothing that is not asked for: no tools, files, memory or telemetry
        runtime=RuntimeConnection.for_spawned_stdio(
            base_directory=home, working_directory=home, env={**env, "HOME": home, "TMPDIR": home}
        ),
        github={"use_logged_in_user": False},  # never another token than that of the question
    )


def status_of(e: Exception) -> int:
    """What ai.py can explain to the person"""
    if found := _ACCOUNT.search(str(e)):
        # GitHub does not know Copilot for this account, or does not allow it here.
        return 403 if found[1] in ("403", "404") else int(found[1])
    data = getattr(e, "data", None)
    code = data.get("statusCode") if isinstance(data, dict) else None
    if code is None and "model resolution" in str(e):
        return 404
    return code if code in (400, 401, 402, 403, 404, 413, 429) else 502


async def answer(token: str, model: str, rules: str, question: str, schema: dict | None) -> dict:
    used = {"prompt_tokens": 0, "completion_tokens": 0}
    last = {"finish_reason": "stop", "model": model, "counted": False}
    limited = asyncio.get_running_loop().create_future()
    retries = 0

    def note(event) -> None:
        nonlocal retries
        if event.type.value == "assistant.turn_retry" and event.data.reason == "rate_limit":
            retries += 1
            if retries > MOST_RETRIES and not limited.done():
                limited.set_result(None)
        if event.type.value == "assistant.usage":
            used["prompt_tokens"] += event.data.input_tokens or 0
            used["completion_tokens"] += event.data.output_tokens or 0
            last["finish_reason"] = event.data.finish_reason or "stop"
            last["model"], last["counted"] = event.data.model, True

    with tempfile.TemporaryDirectory(prefix="copilot-", ignore_cleanup_errors=True) as home:
        client = _client(home)
        try:
            await client.start()
            session = await client.create_session(
                model=model,
                system_message={"mode": "replace", "content": rules},
                tools={"available_tools": []},
                github={"token": token, "telemetry_enabled": False},
            )
            session.on(note)
            work = asyncio.create_task(
                session.send_and_wait(question, response_schema=schema, timeout=MOST_SECONDS)
            )
            try:
                await asyncio.wait({work, limited}, return_when=asyncio.FIRST_COMPLETED)
                if not work.done():
                    raise TooMany
                said = work.result()
            finally:
                work.cancel()
                await asyncio.gather(work, return_exceptions=True)
        finally:
            await client.force_stop()
    return {
        "object": "chat.completion",
        "model": last["model"],
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": said.data.content if said else ""},
                "finish_reason": last["finish_reason"],
            }
        ],
        **({"usage": used} if last["counted"] else {}),
    }


async def _while_connected(request: Request, work: asyncio.Task) -> dict | None:
    """None: nobody waits for it any more, so it is stopped and costs no more."""

    async def gone() -> None:
        while not await request.is_disconnected():
            await asyncio.sleep(0.5)

    watch = asyncio.create_task(gone())
    try:
        await asyncio.wait({work, watch}, return_when=asyncio.FIRST_COMPLETED)
        return await work if work.done() else None
    finally:
        for task in (work, watch):
            task.cancel()
        await asyncio.gather(work, watch, return_exceptions=True)


def _asked(raw: bytes) -> tuple[str, str, str, dict | None]:
    body = json.loads(raw)
    said = {x["role"]: x["content"] for x in body["messages"]}
    schema = (body.get("response_format") or {}).get("json_schema", {}).get("schema")
    found = body["model"], said["system"], said["user"]
    if not all(isinstance(x, str) for x in found):
        raise ValueError
    return *found, schema


async def chat(request: Request) -> Response:
    kind, _, token = request.headers.get("authorization", "").partition(" ")
    if kind.lower() != "bearer" or not token:
        return JSONResponse({"error": {"message": "No token"}}, 401)
    if int(request.headers.get("content-length") or 0) > MOST_BYTES:
        return JSONResponse({"error": {"message": "Too long"}}, 413)
    try:
        asked = _asked(await request.body())
    except ValueError, KeyError, TypeError, AttributeError:
        return JSONResponse({"error": {"message": "Not understood"}}, 400)
    try:
        async with _free:
            said = await _while_connected(request, asyncio.create_task(answer(token, *asked)))
    except TimeoutError:
        return JSONResponse({"error": {"message": "Too slow"}}, 504)
    except Exception as e:
        code = status_of(e)
        # What GitHub says about the account helps an administrator. All else could repeat a part
        # of the question.
        about = str(e).replace(token, "…")[-300:] if _ACCOUNT.search(str(e)) else type(e).__name__
        log.warning("Copilot did not answer (%s): %s", code, about)
        return JSONResponse({"error": {"message": "Copilot did not answer"}}, code)
    return JSONResponse(said) if said else Response(status_code=499)


def _trust(path: str) -> None:
    """The root certificate of a proxy that inspects HTTPS, besides the public ones. As in
    tls.py, it can be a text or binary, and an empty file means that there is none."""
    data = Path(path).read_bytes() if path else b""
    if not data:
        return
    if b"-----BEGIN" not in data:
        data = ssl.DER_cert_to_PEM_cert(data).encode()
    Path(CERTIFICATE).write_bytes(data)
    os.environ["NODE_EXTRA_CA_CERTS"] = CERTIFICATE


async def health(_: Request) -> Response:
    return JSONResponse({})


@asynccontextmanager
async def _start(_: Starlette):
    # The SDK writes whole errors into the log, and with them what it was asked.
    logging.getLogger("copilot").setLevel(logging.CRITICAL + 1)
    _trust(os.environ.get("CA_FILE", ""))
    yield


app = Starlette(
    lifespan=_start,
    routes=[
        Route("/chat/completions", chat, methods=["POST"]),
        Route("/health", health),
    ],
)
