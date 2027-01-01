"""The sign-in with GitHub, so that people can ask GitHub Copilot with their own account.

It is the sign-in for devices: the person enters a short code on the page of GitHub. So this server
needs no secret of an app, and GitHub does not have to reach it. What GitHub gives for it is kept
as all own tokens, see ai_tokens.py, and only goes to copilot_service.py, which asks Copilot.
"""

import http.client
import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from urllib.parse import urlencode

from app.core.config import get_settings
from app.core.tls import tls_context
from app.services.errors import ServiceError

log = logging.getLogger(__name__)

NAME = "GitHub Copilot"
GITHUB = "https://github.com"
SOON = 15 * 60  # seconds before its end, in which a token is renewed: an answer can take a while
_DEVICE = "urn:ietf:params:oauth:grant-type:device_code"


@dataclass(frozen=True)
class SignedIn:
    """What GitHub has given. Without an end it works until the person takes it back."""

    token: str = field(repr=False)
    renew: str = field(default="", repr=False)  # makes the next one, and then works no more
    until: float = 0  # 0: no end

    def text(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def of(cls, text: str) -> SignedIn:
        return cls(**json.loads(text))

    @property
    def ends_soon(self) -> bool:
        return bool(self.until) and self.until - time.time() < SOON

    @property
    def over(self) -> bool:
        return bool(self.until) and self.until <= time.time()


@dataclass(frozen=True)
class Code:
    """`device` stays on this side: who has it gets the token."""

    device: str = field(repr=False)
    shown: str  # the person enters it
    page: str
    seconds: int  # until it does not work any more
    wait: int  # seconds between two questions whether it was entered


def begin() -> Code:
    said = _post("/login/device/code", {})
    if "device_code" not in said:
        raise _problem(said)
    page = str(said["verification_uri"])
    if not page.startswith("https://github.com/"):  # people click it
        raise ServiceError(502, "GitHub gave an answer that cannot be read. Try again.")
    return Code(
        str(said["device_code"]),
        str(said["user_code"]),
        page,
        int(said.get("expires_in", 900)),
        int(said.get("interval", 5)),
    )


def finish(device: str) -> SignedIn | int:
    """A number: the person has not entered the code yet. So many seconds to wait, 0: as before"""
    said = _post("/login/oauth/access_token", {"device_code": device, "grant_type": _DEVICE})
    if said.get("error") in ("authorization_pending", "slow_down"):
        return int(said.get("interval", 0)) if said["error"] == "slow_down" else 0
    return _signed_in(said)


def renewed(old: SignedIn) -> SignedIn:
    return _signed_in(
        _post(
            "/login/oauth/access_token",
            {"grant_type": "refresh_token", "refresh_token": old.renew},
        )
    )


def _signed_in(said: dict) -> SignedIn:
    if not (token := said.get("access_token")):
        raise _problem(said)
    lasts = int(said.get("expires_in") or 0)
    return SignedIn(token, said.get("refresh_token") or "", time.time() + lasts if lasts else 0)


ENDED = "Your sign-in with GitHub does not work any more. Sign in again under your name."
_PROBLEMS = {
    "access_denied": (403, "You have not allowed it on the page of GitHub. Sign in again."),
    "expired_token": (409, "The code does not work any more. Sign in again to get a new one."),
    "incorrect_device_code": (409, "The code does not work any more. Sign in again."),
    "bad_refresh_token": (409, ENDED),
}


def _problem(said: dict) -> ServiceError:
    error = str(said.get("error", ""))[:60]
    if error in _PROBLEMS:
        return ServiceError(*_PROBLEMS[error])
    log.warning("The sign-in with GitHub does not work: %r", error)
    return ServiceError(
        502, "GitHub does not accept the sign-in of this server. Tell an administrator."
    )


def _post(path: str, form: dict) -> dict:
    form = {"client_id": get_settings().copilot_client_id, **form}
    request = urllib.request.Request(
        GITHUB + path, urlencode(form).encode(), {"Accept": "application/json"}
    )
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=tls_context()))
    try:
        with opener.open(request, timeout=15) as response:
            said = json.loads(response.read(100_000))
    except urllib.error.HTTPError as e:
        # Such as 404 for an app that is not there
        try:
            said = json.loads(e.read(100_000))
        except OSError, ValueError:
            said = {}
        said = said if isinstance(said, dict) and "error" in said else {"error": f"HTTP {e.code}"}
    except (OSError, http.client.HTTPException, ValueError) as e:
        log.warning("GitHub cannot be reached for the sign-in: %s", type(e).__name__)
        raise ServiceError(502, "This server cannot reach GitHub. Try again later.") from e
    if not isinstance(said, dict):
        raise ServiceError(502, "GitHub gave an answer that cannot be read. Try again.")
    return said
