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
    # "aad" requires a Microsoft Entra ID (Azure AD) login. "none" gives everyone who
    # can reach the server access to every file.
    auth: Literal["none", "aad"] = "none"
    aad_tenant_id: str = ""
    aad_client_id: str = ""
    aad_authority: str = "https://login.microsoftonline.com"
    # Optional: only these user name domains may sign in, e.g. '["example.com"]'.
    aad_allowed_domains: list[str] = []
    session_hours: int = 12
    cookie_secure: bool = True
    # Originals and converted data of one user. Only enforced with a login.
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
        if self.auth == "aad" and not (self.aad_tenant_id and self.aad_client_id):
            raise RuntimeError(
                "MV_AUTH=aad needs MV_AAD_TENANT_ID and MV_AAD_CLIENT_ID. "
                "Use MV_AUTH=none only on a computer that nobody else can reach."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
