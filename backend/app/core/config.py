import json
from email.utils import parseaddr
from functools import lru_cache
from ipaddress import ip_address
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, SecretStr, StringConstraints
from pydantic_settings import BaseSettings, SettingsConfigDict

GB = 1_000_000_000


class AiProvider(BaseModel):
    """An AI that people can only ask with their own token"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=60)  # as people know it
    url: str  # without /chat/completions
    model: str = Field(min_length=1, max_length=180)  # if somebody enters no other one


def on_this_computer(host: str) -> bool:
    if host in ("localhost", "host.docker.internal"):
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def safe_for_tokens(url: str) -> bool:
    """Not over a network where others could read them"""
    address = urlsplit(url)
    return address.scheme == "https" or (
        address.scheme == "http" and on_this_computer(address.hostname or "")
    )


class Settings(BaseSettings):
    """Each setting is an environment variable with the same name in capital letters."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    data_dir: Path = Path("./data")
    # What only this PC needs: unpacked samples, and temporary files of DuckDB, exports, Git and the
    # assistant. For several PCs that share data_dir. None: also in data_dir
    local_dir: Annotated[Path | None, BeforeValidator(lambda x: x or None)] = None
    database_url: str = "sqlite:///./data/meas-viewer.db"
    redis_url: str = "redis://localhost:6379/0"
    # Everyone signs in with Microsoft Entra ID (Azure AD). The server does not start without
    # these two.
    aad_tenant_id: str = ""
    aad_client_id: str = ""
    aad_authority: str = "https://login.microsoftonline.com"
    # Root certificate of a proxy that inspects HTTPS. No file or an empty one: only the
    # usual public certificates are trusted.
    ca_file: Path | None = None
    # Optional: only these user name domains may sign in, e.g. '["example.com"]'.
    aad_allowed_domains: list[str] = []
    # User names or object IDs of people who are always administrators, e.g. '["ann@example.com"]'.
    # They can make others administrators in the tool, see services/roles.py.
    admins: list[str] = []
    session_hours: int = 12
    cookie_secure: bool = True
    # Originals and converted data in My workspace of each person, and in all workspaces of a new
    # team together. Administrators can give each team another limit.
    person_quota_bytes: int = Field(default=5 * GB, ge=0)
    team_quota_bytes: int = Field(default=200 * GB, ge=0)

    # Signals that somebody without a team can show at once in the graph, and read or export in
    # one request.
    visitor_signals: int = Field(default=10, ge=1)

    # E-mails go through the mail server, see “Notifications and e-mail” in
    # README.md. The names are those of Lab Mango. Without a host there are no e-mails.
    email_host: str = ""
    email_port: int = Field(default=25, ge=1, le=65535)
    email_host_user: str = ""  # empty: the server needs no login
    email_host_password: SecretStr = SecretStr("")
    email_use_tls: bool = True  # STARTTLS, usually port 587 or 25
    email_use_ssl: bool = False  # encrypted from the start, usually port 465
    default_from_email: str = ""  # e.g. "Meadas <meadas@example.com>"
    public_url: str = ""  # of this tool, for the links in the e-mails: "https://meadas.example.com"

    # Who made this tool, for the start page, “About Meadas” and the manual. Everybody can read it,
    # also without a login. Several people with ";" between them. Empty: nothing is shown.
    tool_author: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=1000, pattern=r"^[^\r\n]*$")
    ] = ""

    # "thread" runs jobs inside the API process: no Redis needed for development.
    job_backend: Literal["celery", "thread"] = "thread"

    max_upload_bytes: int = 10 * GB
    chunk_bytes: int = 32 * 1024 * 1024
    max_archive_files: int = 500  # in one ZIP
    # Free space needed before an upload is accepted, as a multiple of its size
    # (original + Parquet + working space).
    space_factor: float = 2.5

    # The workspace “Examples” for everyone, with the sample recordings, see services/examples.py
    examples: bool = True

    expire_days: int = 14
    abandoned_upload_hours: int = 24
    trash_days: int = 7  # in which something deleted can be restored
    # Answers of the assistant stay this long after their recording was deleted. 0: no limit
    archive_days: int = Field(default=0, ge=0)
    disk_warn_percent: float = 80
    disk_block_percent: float = 90

    duckdb_memory: str = "4GB"
    duckdb_threads: int = 2
    # For the long time ranges that one process of the API reads at once, see api/reads.py.
    read_memory_bytes: int = Field(default=3 * GB, ge=1)
    # Unpacked samples on the disk, which Linux keeps in the free memory. For all processes of the
    # API together, see query/unpacked.py. 0: none.
    sample_cache_bytes: int = Field(default=8 * GB, ge=0)
    # Sample memory allowed for one MF4 conversion batch.
    convert_batch_bytes: int = 3 * GB
    frame_batch: int = 100_000

    max_points: int = 4000
    max_points_total: int = 120_000  # for all signals of one chart request
    max_frames_per_page: int = 1000
    max_database_bytes: int = 50_000_000

    # The program with the two search models, see processing/model_service.py. Empty: this process
    # loads them itself, such as during development
    models_url: str = ""

    # An own AI endpoint that suggests signals, see "AI suggestions" in README.md. It has to
    # understand the chat completions of OpenAI, as vLLM, Ollama and LiteLLM do. Without an
    # address there is no AI, and nothing is sent anywhere.
    ai_base_url: str = ""  # without /chat/completions, e.g. "http://ai.example.com:8000/v1"
    ai_api_key: SecretStr = SecretStr("")
    ai_model: str = ""
    # More AIs, for which each person needs an own token: '[{"name": "Example", "url":
    # "https://api.example.com/v1", "model": "example-model"}]'. People can only choose from these
    # and the one above, so that nobody can send data to, or reach, another address.
    ai_providers: list[AiProvider] = []
    # GitHub Copilot, which people ask after a sign-in with GitHub. The ID and a secret of a GitHub
    # App, see “GitHub Copilot” in README.md. Empty: it is not there.
    copilot_client_id: str = ""
    copilot_client_secret: SecretStr = SecretStr("")
    copilot_url: str = "http://copilot:8080"  # the container with llm/copilot_service.py
    copilot_model: str = "auto"  # if a person enters no other one
    # Seconds for a question. The report of the assistant has more, see loop.FOR_THE_REPORT. nginx
    # waits 600 s, because each can be asked twice.
    ai_timeout: float = Field(default=90, ge=10, le=270)
    # The list of signals in one question. 40,000 characters are about 15,000 tokens.
    ai_list_chars: int = Field(default=40_000, ge=2_000)
    # Tokens of one answer, with what the model thinks before it. 0: no limit is sent.
    ai_max_tokens: int = Field(default=4_000, ge=0)
    # That one person can use in a day with the key of the server. 0: no limit
    ai_day_tokens: int = Field(default=0, ge=0)

    # In which all prices, limits and bills of the teams are, as its three letters
    currency: str = Field(default="EUR", pattern="^[A-Z]{3}$")
    # Whether the managers of a team see what each person has spent with the key of the server
    cost_of_people: bool = True

    # Whether the server looks at the moment of the question, the trouble codes and the bus health
    # before the first step of the AI
    ai_first_look: bool = True
    # How often the AI may correct an answer in which the server has found something wrong. It can
    # also do up to 3 more steps the first time. 0: never
    ai_corrections: int = Field(default=2, ge=0, le=5)

    # Containers that only work on the questions to the assistant, see app/agent/runner.py. 0: the
    # processes of the API do it, such as during development
    assistant_containers: int = Field(default=0, ge=0)

    # Questions to the assistant that each of these works on at once, also when nobody has the
    # recording open. 0: only while the browser of the person who asked has it open
    ai_background: int = Field(default=4, ge=0, le=8)

    # Whether the assistant may read source code and send parts of it to the AI: "off", "server"
    # only with the key of the server, or "all" also with personal and team tokens.
    ai_source_code: Literal["off", "server", "all"] = "off"

    # Servers whose repositories people can import as source code. All others are refused, so that
    # nobody can use this server to reach addresses in the own network. For GitHub Enterprise:
    # '["github.com", "github.example.com"]'. Bitbucket Cloud is "bitbucket.org". For Bitbucket Data
    # Center, the name of the server, such as "bitbucket.example.com", with ":8443" if its address
    # has a port. Empty: none. The name is that of doc-parse.
    github_hosts: list[str] = ["github.com", "bitbucket.org"]

    # Every Jira from which the assistant can read a ticket: Jira Cloud, such as
    # "example.atlassian.net", or Jira Data Center, such as "jira.example.com", also with a path
    # behind it. A list, as github_hosts, or only one. https:// is added. http:// has to be written,
    # and only works for a Jira on this computer. Each person enters an own token. Empty: there are
    # no tickets.
    jira_url: str = ""

    # A secret of at least 32 characters. With it, people can keep their tokens for Jira, GitHub
    # and Bitbucket for all of their browsers, and a team can have a token for the AI. It encrypts
    # them, and is never in the database. With another one, they have to enter the tokens again.
    # Empty: until the sign-out, and without tokens of teams. Those for Jira Data Center can always
    # write, so somebody who controls this server could change tickets.
    token_key: SecretStr = SecretStr("")

    # For a monitoring system: with this secret of at least 32 characters, it can read the numbers
    # at /api/metrics, see “Monitoring” in README.md. Empty: they are not there.
    metrics_token: SecretStr = SecretStr("")

    @property
    def authors(self) -> list[str]:
        return [name.strip() for name in self.tool_author.split(";") if name.strip()]

    @property
    def jira_urls(self) -> list[str]:
        text = self.jira_url.strip()
        found = json.loads(text) if text.startswith("[") else text.replace(",", " ").split()
        found = [x.strip().rstrip("/") for x in found]
        return [x if "://" in x else f"https://{x}" for x in found]

    def check_tokens(self) -> None:
        if 0 < len(self.token_key.get_secret_value()) < 32:
            raise RuntimeError(
                "TOKEN_KEY needs at least 32 characters. Make one with: openssl rand -base64 32. "
                "See “Tokens of people” in README.md."
            )

    def check_metrics(self) -> None:
        if 0 < len(self.metrics_token.get_secret_value()) < 32:
            raise RuntimeError(
                "METRICS_TOKEN needs at least 32 characters. Make one with: openssl rand -hex 32. "
                "See “Monitoring” in README.md."
            )

    def check_ai(self) -> None:
        if self.ai_base_url or self.ai_model:
            address = urlsplit(self.ai_base_url)
            if address.scheme not in ("http", "https") or not address.hostname or not self.ai_model:
                raise RuntimeError(
                    "Set both AI_BASE_URL, such as http://ai.example.com:8000/v1, and AI_MODEL, "
                    "or none of them. See “AI suggestions” in README.md."
                )
        here = [self.ai_base_url.rstrip("/")] if self.ai_base_url else []
        urls = here + [x.url.rstrip("/") for x in self.ai_providers]
        names = [urlsplit(x).netloc.rpartition("@")[2].lower() for x in here]
        names += [x.name.lower() for x in self.ai_providers]
        for x in self.ai_providers:
            address = urlsplit(x.url)
            plain = not (address.query or address.fragment or address.username)
            if not (address.hostname and plain and safe_for_tokens(x.url)):
                raise RuntimeError(
                    f"The url of “{x.name}” in AI_PROVIDERS has to begin with https://, because "
                    "people send their own tokens there. See “AI suggestions” in README.md."
                )
        if self.copilot_client_id:
            names.append("github copilot")
            address = urlsplit(self.copilot_url)
            # A name without a dot is a container beside this one.
            beside = address.scheme == "http" and "." not in (address.hostname or ".")
            if not (beside or (address.hostname and safe_for_tokens(self.copilot_url))):
                raise RuntimeError(
                    "COPILOT_URL has to be a container beside this one, such as "
                    "http://copilot:8080, or begin with https://. "
                    "See “GitHub Copilot” in README.md."
                )
            if not (self.copilot_model and self.copilot_client_secret.get_secret_value()):
                raise RuntimeError(
                    "COPILOT_CLIENT_ID also needs COPILOT_CLIENT_SECRET and COPILOT_MODEL. "
                    "See “GitHub Copilot” in README.md."
                )
        if len(set(urls)) < len(urls) or len(set(names)) < len(names):
            raise RuntimeError(
                "Each AI in AI_PROVIDERS needs another name and url, also than AI_BASE_URL. "
                "See “AI suggestions” in README.md."
            )

    def check_jira(self) -> None:
        def fits(text: str) -> bool:
            address = urlsplit(text)
            plain = not (address.query or address.fragment or address.username)
            return address.scheme in ("http", "https") and bool(address.hostname) and plain

        try:
            good = all(map(fits, self.jira_urls))
        except ValueError, AttributeError:  # no list, or something else than texts in it
            good = False
        if not good:
            raise RuntimeError(
                'Set JIRA_URL to the names of your Jira servers, such as ["example.atlassian.net", '
                '"jira.example.com"], or leave it empty. See “Jira tickets” in README.md.'
            )

    def check_mail(self) -> None:
        if not self.email_host:
            return
        address = urlsplit(self.public_url)
        problem = (
            "Set DEFAULT_FROM_EMAIL to the address that sends the e-mails."
            if "@" not in parseaddr(self.default_from_email)[1]
            else "Set PUBLIC_URL to the address of this tool, for the links in the e-mails."
            if address.scheme not in ("http", "https") or not address.hostname
            else "Only one of EMAIL_USE_TLS and EMAIL_USE_SSL can be true. "
            "Set the other one to false."
            if self.email_use_tls and self.email_use_ssl
            else "The password for the e-mails needs encryption. "
            "Set EMAIL_USE_TLS=true or EMAIL_USE_SSL=true."
            if self.email_host_user and not (self.email_use_tls or self.email_use_ssl)
            else ""
        )
        if problem:
            raise RuntimeError(f"{problem} See “Notifications and e-mail” in README.md.")

    def check_auth(self) -> None:
        if not (self.aad_tenant_id and self.aad_client_id):
            raise RuntimeError(
                "Set AAD_TENANT_ID and AAD_CLIENT_ID. Everyone has to sign in with "
                "Microsoft, see “Login and HTTPS” in README.md."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
