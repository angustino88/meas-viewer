"""Tries the AI endpoint of the settings, with made-up signals: python -m app.check_ai

It uses the same way as the viewer, with the proxy, the certificate and the key of the server. The
log lines between the results say what the endpoint does not know, and the tokens. The report of
the administrators does not count these questions.
"""

import logging
import sys
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener, getproxies, proxy_bypass

from app.core.config import get_settings
from app.llm import ai, copilot
from app.services import ai_signals
from app.services.auth import tls_context
from app.services.errors import ServiceError

_WANTED = "Wanted signals:\nwanted|name|message|unit|states\n1|YawRate|Motion|deg/s"
_LINES = [
    "KBI_angez|FZ_01|km/h|Speed in the instrument cluster",
    "PsiPunkt|FZ_01|deg/s|Turn rate around the vertical axis",
    "tmot|FZ_01|degC|Temperature of the coolant",
]


def _ask(lines: list[str]) -> bool:
    """If it finds the yaw rate. The list has it in the second line."""
    listed = "\n".join(f"{i}|{x}" for i, x in enumerate(lines, 1))
    question = (
        f"{_WANTED}\n\nSignals of the recording:\nnumber|signal|message|unit|comment\n{listed}"
    )
    said = ai.ask(ai_signals._SAME, question, ai_signals._SameAnswer, None)
    return any(x.signal == "PsiPunkt" for answer in said.answers for x in answer.found[:1])


def _copilot(url: str) -> bool:
    """Only people can sign in with GitHub, so their questions are not tried here."""
    try:
        with build_opener(ProxyHandler({})).open(f"{url.rstrip('/')}/health", timeout=10):
            pass
        copilot.begin()
    except OSError:
        print("FAILED: The container “copilot” does not answer. Is it in COMPOSE_PROFILES?")
        return False
    except ServiceError as e:
        print(f"FAILED: GitHub Copilot: {e.message}")
        return False
    print("GitHub Copilot: the container answers, and GitHub knows COPILOT_CLIENT_ID.")
    return True


def main() -> int:
    s = get_settings()
    try:
        s.check_ai()
        tls_context()
    except RuntimeError as e:
        print(f"FAILED: {e}")
        return 1
    if not ai.available():
        print(
            "No AI is set up: AI_BASE_URL, AI_MODEL, AI_PROVIDERS and COPILOT_CLIENT_ID are empty."
        )
        return 1
    for x in s.ai_providers:
        print(f"Only with own tokens, so it is not tried here: {x.name}, {x.url}, {x.model}")
    if s.copilot_client_id and not _copilot(s.copilot_url):
        return 1
    if not s.ai_base_url:
        print("The server has no token for the AI, so there is nothing to try.")
        return 0
    address = urlsplit(s.ai_base_url)
    proxy = getproxies().get(address.scheme)
    if proxy and proxy_bypass(address.netloc):
        proxy = None
    key = s.ai_api_key.get_secret_value()
    print(f"Address:     {s.ai_base_url.rstrip('/')}/chat/completions")
    print(f"Model:       {s.ai_model}")
    print(f"Key:         {f'{len(key)} characters' if key else 'none'}")
    print(f"Proxy:       {'yes' if proxy else 'no'}")
    print(f"Certificate: {'own one' if s.ca_file and s.ca_file.stat().st_size else 'public ones'}")

    # As long as the longest question of the viewer
    long, size = list(_LINES), sum(map(len, _LINES))
    while size < s.ai_list_chars:
        long.append(
            f"Door{len(long)}_LockTimer_ms|Body_{len(long) // 8}|ms|Time until the door locks"
        )
        size += len(long[-1]) + 8
    for name, lines in (("short", _LINES), ("long", long)):
        print(f"\nA {name} question with {len(lines)} signals:", flush=True)
        try:
            found = _ask(lines)
        except ServiceError as e:
            print(f"FAILED: {e.message}")
            if "cut off" in e.message:
                print("Set AI_MAX_TOKENS higher: thinking before the answer counts too.")
            return 1
        print("OK, and the answer is right" if found else "OK, but the answer is WRONG")
    print("\nThe AI can be used.")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="  %(message)s", stream=sys.stdout)
    sys.exit(main())
