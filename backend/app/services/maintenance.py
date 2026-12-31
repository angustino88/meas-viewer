"""Automatic cleanup, once an hour. The server is a viewer, not an archive."""

import logging
import shutil
import time
from datetime import timedelta

from sqlalchemy import delete, select

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import (
    ChannelGroup,
    CodeVersion,
    FeedbackPicture,
    GroupState,
    Knowledge,
    KnowledgeState,
    LoginNonce,
    Measurement,
    Status,
    UserSession,
    Workspace,
    utcnow,
)
from app.knowledge import experience
from app.processing.series import remove_group_files
from app.query import unpacked
from app.services import (
    access_tokens,
    cleanup,
    kept_analyses,
    live,
    notifications,
    source_code,
    usage,
    workspaces,
)
from app.storage.local import get_storage

log = logging.getLogger(__name__)


def run() -> dict[str, int]:
    now = utcnow()
    with session_scope() as s:
        expired = [
            m.id
            for m in s.scalars(
                select(Measurement)
                .outerjoin(Measurement.workspace)
                .where(
                    Measurement.status.not_in([Status.DELETING, Status.TRASHED]),
                    Workspace.trashed_at.is_(None),  # these go together with their workspace
                )
            )
            if (limit := cleanup.expires_at(m)) and limit < now
        ]
        s.execute(delete(UserSession).where(UserSession.expires_at < now))
        s.execute(delete(LoginNonce).where(LoginNonce.expires_at < now))
        access_tokens.forget_old(s)
        experience.forget(s)
        live.forget_ended(s)
        workspaces.forget_old_requests(s)
        notifications.forget_old(s)
        kept_analyses.forget_old(s)
        source_code.forget_unfinished(s)
    for measurement_id in expired:
        cleanup.request_delete(measurement_id)
    result = {"expired": len(expired), "orphans": _remove_orphans(), "released": 0}
    warn = get_settings().disk_warn_percent
    full = cleanup.used_percent() > warn and not (
        unpacked.clear(get_storage()) and cleanup.used_percent() <= warn
    )
    days = timedelta(days=0 if full else get_settings().trash_days)
    result["trashed"] = cleanup.empty_trash(days)
    if full:
        result["released"] = _release_converted()
    usage.note_sizes()
    log.info("Cleanup: %s", result)
    return result


def _remove_orphans() -> int:
    """Files without a database row, for example after a crash."""
    storage, removed = get_storage(), 0
    old = time.time() - 24 * 3600
    with session_scope() as s:
        known = {*s.scalars(select(Measurement.id)), *s.scalars(select(FeedbackPicture.id))}
        known |= {*s.scalars(select(Knowledge.id).where(Knowledge.state == KnowledgeState.WAITING))}
        known |= set(s.scalars(select(CodeVersion.id)))
    names = ("uploads-tmp", "originals", "processed", "unpacked", "feedback", "knowledge", "code")
    for folder in (*names, "tmp"):
        for path in (storage.root / folder).iterdir():
            if path.name in known or path.stat().st_mtime > old:
                continue
            shutil.rmtree(path) if path.is_dir() else path.unlink(missing_ok=True)
            removed += 1
    return removed


def _release_converted() -> int:
    """Disk is filling up: drop converted signals of files not opened for a day.

    They are rebuilt from the original when someone selects them again. Originals
    that have not expired are never deleted here.
    """
    storage, count = get_storage(), 0
    with session_scope() as s:
        groups = s.scalars(
            select(ChannelGroup)
            .join(Measurement)
            .where(
                ChannelGroup.state == GroupState.READY,
                Measurement.status == Status.READY,
                Measurement.last_opened_at < utcnow() - timedelta(days=1),
            )
        ).all()
        for group in groups:
            for signal in group.signals:
                signal.file = signal.column = None
            group.state = GroupState.PENDING
            s.flush()
            remove_group_files(storage, group.measurement_id, group)
            count += 1
        for m in s.scalars(
            select(Measurement).where(Measurement.id.in_({g.measurement_id for g in groups}))
        ):
            m.processed_bytes = storage.processed_bytes(m.id)
    return count
