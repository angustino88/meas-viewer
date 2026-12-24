from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

GB = 1_000_000_000


class Settings(BaseSettings):
    """All settings can be overridden with MV_* environment variables."""

    model_config = SettingsConfigDict(env_prefix="MV_", env_file=".env", extra="ignore")

    data_dir: Path = Path("./data")
    database_url: str = "sqlite:///./data/meas-viewer.db"
    redis_url: str = "redis://localhost:6379/0"
    # Everyone signs in with Microsoft Entra ID (Azure AD). The server does not start without
    # these two.
    aad_tenant_id: str = ""
    aad_client_id: str = ""
    aad_authority: str = "https://login.microsoftonline.com"
    # Root certificate of a company proxy that inspects HTTPS. No file or an empty one: only the
    # usual public certificates are trusted.
    ca_file: Path | None = None
    # Optional: only these user name domains may sign in, e.g. '["example.com"]'.
    aad_allowed_domains: list[str] = []
    # User names or object IDs of people who are always administrators, e.g. '["ann@example.com"]'.
    # They can make others administrators in the tool, see services/roles.py.
    admins: list[str] = []
    session_hours: int = 12
    cookie_secure: bool = True
    # Originals and converted data in all workspaces of one user.
    quota_bytes: int = 100 * GB

    # "thread" runs jobs inside the API process: no Redis needed for development.
    job_backend: Literal["celery", "thread"] = "thread"

    max_upload_bytes: int = 10 * GB
    chunk_bytes: int = 32 * 1024 * 1024
    max_archive_files: int = 500  # in one ZIP
    # Free space needed before an upload is accepted, as a multiple of its size
    # (original + Parquet + working space).
    space_factor: float = 2.5

    expire_days: int = 14
    abandoned_upload_hours: int = 24
    trash_days: int = 7  # in which something deleted can be restored
    disk_warn_percent: float = 80
    disk_block_percent: float = 90

    duckdb_memory: str = "4GB"
    duckdb_threads: int = 2
    # Sample memory allowed for one MF4 conversion batch.
    convert_batch_bytes: int = 3 * GB
    frame_batch: int = 100_000

    max_points: int = 4000
    max_points_total: int = 120_000  # for all signals of one chart request
    max_frames_per_page: int = 1000
    max_database_bytes: int = 50_000_000

    def check_auth(self) -> None:
        if not (self.aad_tenant_id and self.aad_client_id):
            raise RuntimeError(
                "Set MV_AAD_TENANT_ID and MV_AAD_CLIENT_ID. Everyone has to sign in with "
                "Microsoft, see “Login and HTTPS” in README.md."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
