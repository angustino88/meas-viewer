"""Deleted recordings, which can be restored for some days.

They do not count toward the storage limit. When the disk is nearly full they are removed for
good before that, see services/cleanup.py. Everyone who can edit the workspace can restore them.
"""

from sqlalchemy.orm import Session

from app.domain.models import Job, Measurement, Status, User, utcnow
from app.services import cleanup, uploads
from app.services.errors import ServiceError


def put(s: Session, m: Measurement, user: User) -> Job | None:
    """Returns the job that removes it for good, if it was never ready: there is nothing in it
    that somebody could want back. The caller dispatches it after the commit."""
    if m.status != Status.READY:
        return cleanup.mark_deleting(s, m)
    m.status, m.trashed_at, m.trashed_by_id = Status.TRASHED, utcnow(), user.id
    return None


def restore(s: Session, m: Measurement, user: User) -> None:
    if m.workspace is None:
        raise ServiceError(409, "The workspace of this recording does not exist any more.")
    uploads.check_quota(s, m.workspace, m.size_bytes + m.processed_bytes, user, "This recording")
    m.status, m.trashed_at, m.trashed_by_id = Status.READY, None, None
    m.last_opened_at = utcnow()  # it could have expired meanwhile
