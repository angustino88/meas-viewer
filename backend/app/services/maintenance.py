"""Automatic cleanup, once an hour. The server is a viewer, not an archive."""

import logging
import shutil
import time
from collections.abc import Container
from datetime import timedelta
from pathlib import Path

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
    access_keys,
    access_tokens,
    active_people,
    bills,
    cleanup,
    kept_analyses,
    live,
    notifications,
    source_code,
    teams,
    usage,
    workspaces,
)
from app.storage.local import OF_THE_DATABASE, get_storage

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
        access_keys.look(s)
        experience.forget(s)
        live.forget_ended(s)
        workspaces.forget_old_requests(s)
        notifications.forget_old(s)
        kept_analyses.forget_old(s)
        source_code.forget_unfinished(s)
    for measurement_id in expired:
        cleanup.request_delete(measurement_id)
    orphans = _remove_orphans() + clean_local()
    result = {"expired": len(expired), "orphans": orphans, "released": 0}
    warn = get_settings().disk_warn_percent
    full = cleanup.used_percent() > warn and not (
        _clear_unpacked() and cleanup.used_percent() <= warn
    )
    days = timedelta(days=0 if full else get_settings().trash_days)
    result["trashed"] = cleanup.empty_trash(days)
    if full:
        result["released"] = _release_converted()
    usage.note_sizes()
    with session_scope() as s:
        teams.look_at_all(s)
    bills.make()
    active_people.forget_old()
    log.info("Cleanup: %s", result)
    return result


def _remove_orphans() -> int:
    """Files without a database row, for example after a crash."""
    storage, removed = get_storage(), 0
    with session_scope() as s:
        known = {*s.scalars(select(Measurement.id)), *s.scalars(select(FeedbackPicture.id))}
        known |= {*s.scalars(select(Knowledge.id).where(Knowledge.state == KnowledgeState.WAITING))}
        known |= set(s.scalars(select(CodeVersion.id)))
    for folder in OF_THE_DATABASE:
        removed += _remove_old(storage.root / folder, known)
    if storage.local != storage.root:
        removed += _remove_old(storage.tmp)
        shutil.rmtree(storage.root / "unpacked", ignore_errors=True)  # from before LOCAL_DIR
    return removed


def _remove_old(folder: Path, known: Container[str] = ()) -> int:
    old, removed = time.time() - 24 * 3600, 0
    for path in folder.iterdir():
        try:
            if path.name in known or path.stat().st_mtime > old:
                continue
            shutil.rmtree(path) if path.is_dir() else path.unlink()
        except FileNotFoundError:
            continue  # another process was faster
        removed += 1
    return removed


def clean_local() -> int:
    """What this PC has for itself, see LOCAL_DIR in core/config.py. Each PC does it, because the
    one that deletes a recording only reaches its own files."""
    storage = get_storage()
    removed = unpacked.remove_orphans(storage)
    # Processes keep on using this folder, so only what is in it goes.
    if (duck := storage.local_tmp / "duckdb").exists():
        removed += _remove_old(duck)
    removed += _remove_old(storage.local_tmp, {duck.name})
    if storage.local != storage.root:
        total, free = storage.local_disk_usage()
        if 100 * (1 - free / total) > get_settings().disk_warn_percent:
            unpacked.clear(storage)
    return removed


def _clear_unpacked() -> bool:
    """Returns whether this has made room for recordings"""
    storage = get_storage()
    return storage.is_one_disk() and unpacked.clear(storage)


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
