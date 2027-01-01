"""The sign-in with GitHub, so that people can ask GitHub Copilot with their own account.

It is the sign-in for web pages, as “Login with GitHub” elsewhere: the page of GitHub asks the
person, and leads the browser back to /github with a code. This server changes the code into a
token. GitHub does not have to reach this server. It is not the sign-in with a code that people
type, as programs without a page have it: only 50 people an hour can do that.

What GitHub gives is kept as all own tokens, see ai_tokens.py, and only goes to copilot_service.py,
which asks Copilot.
"""

import base64
import http.client
import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from hashlib import sha256
from urllib.parse import urlencode

from app.core.config import get_settings
from app.core.tls import tls_context
from app.services.errors import ServiceError

log = logging.getLogger(__name__)

NAME = "GitHub Copilot"
GITHUB = "https://github.com"
SOON = 15 * 60  # seconds before its end, in which a token is renewed: an answer can take a while
TIME = 15 * 60  # seconds for the page of GitHub
BACK = "/github"  # the page of the frontend, see GithubReturn.tsx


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


def page(back: str, state: str, verifier: str) -> str:
    """Where the browser goes. Only who has the verifier can use the code that comes back."""
    hashed = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
    query = {
        "client_id": get_settings().copilot_client_id,
        "redirect_uri": back,
        "state": state,
        "code_challenge": hashed,
        "code_challenge_method": "S256",
        "prompt": "select_account",  # many people also have a private one
        "allow_signup": "false",
    }
    return f"{GITHUB}/login/oauth/authorize?{urlencode(query)}"


def finish(code: str, back: str, verifier: str) -> SignedIn:
    return _signed_in(_post({"code": code, "redirect_uri": back, "code_verifier": verifier}))


def check() -> None:
    """Whether GitHub knows the app of the settings. It says so before it looks at the code."""
    said = _post({"code": "0" * 20})
    if said.get("error") != "bad_verification_code":
        raise _problem(said)


def renewed(old: SignedIn) -> SignedIn:
    return _signed_in(_post({"grant_type": "refresh_token", "refresh_token": old.renew}))


def _signed_in(said: dict) -> SignedIn:
    if not (token := said.get("access_token")):
        raise _problem(said)
    lasts = int(said.get("expires_in") or 0)
    return SignedIn(token, said.get("refresh_token") or "", time.time() + lasts if lasts else 0)


ENDED = "Your sign-in with GitHub does not work any more. Sign in again under your name."
_PROBLEMS = {
    "bad_verification_code": "The sign-in took too long. Sign in with GitHub again.",
    "bad_refresh_token": ENDED,
}


def _problem(said: dict) -> ServiceError:
    error = str(said.get("error", ""))[:60]
    if error in _PROBLEMS:
        return ServiceError(409, _PROBLEMS[error])
    log.warning("The sign-in with GitHub does not work: %r", error)
    return ServiceError(
        502, "GitHub does not accept the sign-in of this server. Tell an administrator."
    )


def _post(form: dict) -> dict:
    s = get_settings()
    secret = s.copilot_client_secret.get_secret_value()
    form = {"client_id": s.copilot_client_id, "client_secret": secret, **form}
    request = urllib.request.Request(
        f"{GITHUB}/login/oauth/access_token",
        urlencode(form).encode(),
        {"Accept": "application/json"},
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
