"""GET /api/metrics, for Prometheus. It has no names of people, files or workspaces, but still is
only there with METRICS_TOKEN: it says how the server is built and how much it has to do."""

import secrets
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Response
from prometheus_client import CollectorRegistry, generate_latest
from prometheus_client.core import GaugeMetricFamily
from sqlalchemy.orm import Session

from app.api.deps import Db, Storage
from app.core import metrics
from app.core.config import get_settings
from app.domain.models import ServerSign, utcnow
from app.services import server_state
from app.services.server_state import Part, State
from app.storage.local import LocalStorage

router = APIRouter()
VALUE = {State.GOOD: 0, State.WARNING: 1, State.BAD: 2}


@router.get("/api/metrics", include_in_schema=False)
def show(s: Db, storage: Storage, authorization: Annotated[str, Header()] = "") -> Response:
    token = get_settings().metrics_token.get_secret_value()
    if not token:
        raise HTTPException(404, "This server gives no numbers. Set METRICS_TOKEN.")
    if not secrets.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(401, "Wrong token.", {"WWW-Authenticate": "Bearer"})
    return Response(
        metrics.of_requests() + _of_the_server(s, storage),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


class _Values:
    """Not the `Gauge` of the library: with several processes, each one would keep its values in the
    files for all, and an old one of another process would stay there."""

    def __init__(self):
        self.all: list[GaugeMetricFamily] = []

    def add(self, name: str, about: str, *labels: str) -> GaugeMetricFamily:
        self.all.append(GaugeMetricFamily(f"meadas_{name}", about, labels=labels))
        return self.all[-1]

    def one(self, name: str, about: str, value: float) -> None:
        self.add(name, about).add_metric([], value)

    def collect(self) -> list[GaugeMetricFamily]:
        return self.all


def _of_the_server(s: Session, storage: LocalStorage) -> bytes:
    values = _Values()
    there = server_state.queues(s)
    parts = values.add("part_state", "0: works, 1: to look at, 2: does not work", "part")
    for x in server_state.look(s, there):
        if x.state != State.OFF:
            parts.add_metric([x.part], VALUE[x.state])

    count = values.add("jobs", "Jobs that wait or run now", "queue", "state")
    oldest = values.add("oldest_job_seconds", "How long the oldest job has been waiting", "queue")
    for q in there.values():
        count.add_metric([q.name, "waiting"], q.waiting)
        count.add_metric([q.name, "running"], q.running)
        waits = (utcnow() - q.oldest).total_seconds() if q.oldest else 0
        oldest.add_metric([q.name], waits)

    total, free = storage.disk_usage()
    values.one("disk_total_bytes", "Size of the disk with the recordings", total)
    values.one("disk_free_bytes", "Free space on it", free)
    if found := server_state.connections(s):
        values.one("database_connections", "Connections to PostgreSQL", found[0])
        values.one("database_connections_max", "Connections that PostgreSQL allows", found[1])
    if (sign := s.get(ServerSign, Part.BACKUP)) and not sign.error:
        about = "When the last backup was complete"
        values.one("last_backup_timestamp_seconds", about, sign.at.timestamp())
    registry = CollectorRegistry()
    registry.register(values)
    return generate_latest(registry)
