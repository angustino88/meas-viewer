"""Documents that wait to be read, for the knowledge. The rows of the entries are the queue: a
message only says that something waits, so a lost one does no harm (see `send_waiting`)."""

import logging
import time

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import Knowledge, KnowledgeState, utcnow
from app.knowledge import entries, sorting
from app.services import jobs

log = logging.getLogger(__name__)

AT_ONCE = 30  # seconds for documents. Then a worker looks for recordings, which come first


def send() -> None:
    """Asks a worker to read what waits."""
    try:
        if get_settings().job_backend == "thread":
            jobs.run_in_background("checks", read_waiting)
        else:
            from app.workers.celery_app import read_documents_task

            # Can wait: the worker first takes the recordings.
            read_documents_task.apply_async(queue="checks", retry=False)
    except Exception:
        log.exception("Could not ask for a document to be read")  # send_waiting does it later


def send_waiting() -> None:
    """When messages were lost: something waits, and nobody reads anything."""
    with session_scope() as s:
        busy = Knowledge.state == KnowledgeState.WAITING, Knowledge.busy_until > utcnow()
        if s.scalar(select(Knowledge.id).where(*busy).limit(1)):
            return
        found = s.scalar(select(Knowledge.id).where(*entries.waits()).limit(1))
    if found:
        send()


def read_waiting() -> None:
    """Reads one after the other. When it takes long, another message goes on with the rest."""
    end, read = time.monotonic() + AT_ONCE, []
    while entry_id := entries.read_next():
        read.append(entry_id)
        if time.monotonic() > end:
            send()
            break
    sorting.sort_read(read)
