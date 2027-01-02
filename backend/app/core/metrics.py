"""Numbers for a monitoring system that understands Prometheus. api/metrics.py gives them out.

The API runs in several processes, and each request reaches another one. With
PROMETHEUS_MULTIPROC_DIR, they keep their numbers in files there, and whoever is asked adds them up.
"""

import os
from pathlib import Path

# The library looks at the folder as soon as it is imported.
if _folder := os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
    Path(_folder).mkdir(parents=True, exist_ok=True)

from prometheus_client import (  # noqa: E402
    REGISTRY,
    CollectorRegistry,
    Histogram,
    generate_latest,
    multiprocess,
)

BUCKETS = (0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 120)
_requests = Histogram(
    "meadas_http_request_seconds",
    "Time until an answer begins",
    ["method", "route", "status"],
    buckets=BUCKETS,
)
METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}


def note_request(method: str, route: str, status: int, seconds: float) -> None:
    # Anybody can send a method of their own, and each one would be kept for ever.
    method = method if method in METHODS else "other"
    _requests.labels(method, route, f"{status // 100}xx").observe(seconds)


def of_requests() -> bytes:
    """Of all processes of the API"""
    if not _folder:
        return generate_latest(REGISTRY)
    registry = CollectorRegistry()
    multiprocess.MultiProcessCollector(registry)
    return generate_latest(registry)
