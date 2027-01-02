from celery import Celery
from celery.schedules import crontab
from celery.signals import beat_init, worker_init

from app.core.config import get_settings

celery_app = Celery("meas-viewer", broker=get_settings().redis_url)
celery_app.conf.update(
    task_ignore_result=True,
    task_default_queue="light",
    # Messages are acknowledged at the start. Recovery is done from the jobs table,
    # so the Redis visibility timeout cannot start a long job twice.
    task_acks_late=False,
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=20,  # returns memory after large files
    task_time_limit=2 * 3600,
    broker_connection_retry_on_startup=True,
    # The heavy worker also has the queue "checks", from which it only takes something when
    # nothing heavy is waiting.
    broker_transport_options={"queue_order_strategy": "priority"},
    timezone="UTC",
    beat_schedule={
        "reconcile-jobs": {"task": "reconcile", "schedule": 60.0},
        "embed-knowledge": {
            "task": "embed_knowledge",
            "schedule": 30.0,
            "options": {"expires": 30},
        },
        "learn": {
            "task": "learn",
            "schedule": 60.0,
            # The AI can take long, so it waits behind the recordings and not behind the mails.
            "options": {"queue": "checks", "expires": 60},
        },
        "mail": {"task": "mail", "schedule": 60.0},
        "cleanup": {"task": "cleanup", "schedule": crontab(minute=20)},
        "examples": {"task": "examples", "schedule": crontab(minute=40)},
    },
)


@beat_init.connect
def at_start(**_) -> None:
    """There is only one beat, so the examples are there soon after the first start."""
    celery_app.send_task("examples")


@worker_init.connect
def before_the_work(**_) -> None:
    from app.core.db import get_engine
    from app.storage.check import check_mounted

    check_mounted()
    get_engine().dispose()  # the processes that it starts must not share a connection


def waiting(queue: str) -> int:
    """Messages in a queue that no worker has taken"""
    with celery_app.connection_for_read() as c:
        return c.default_channel.client.llen(queue)


@celery_app.task(name="run_job")
def run_job_task(job_id: str) -> None:
    from app.workers.runner import run_job

    run_job(job_id)


@celery_app.task(name="reconcile")
def reconcile_task() -> None:
    from app.knowledge import reading
    from app.services import jobs, server_state

    jobs.reconcile()
    reading.send_waiting()
    server_state.give_sign(server_state.Part.CLOCK)


@celery_app.task(name="read_documents")
def read_documents_task() -> None:
    from app.knowledge.reading import read_waiting

    read_waiting()


@celery_app.task(name="sort_documents")
def sort_documents_task(ids: list[str], user_id: str) -> None:
    from app.knowledge.sorting import sort_new
    from app.services import ai_payer  # noqa: F401, who pays for it

    sort_new(ids, user_id)


@celery_app.task(name="mail")
def mail_task() -> None:
    from app.services.notifications import send_waiting

    send_waiting()


@celery_app.task(name="cleanup")
def cleanup_task() -> None:
    from app.services import maintenance

    maintenance.run()


@celery_app.task(name="examples")
def examples_task() -> None:
    from app.services.examples import fill

    fill()


@celery_app.task(name="embed_knowledge")
def embed_knowledge() -> None:
    from app.knowledge import hybrid, issues, publication

    publication.fill()
    hybrid.fill()
    issues.fill()


@celery_app.task(name="learn")
def learn_task() -> None:
    from app.knowledge import comparing, extraction
    from app.services import ai_payer  # noqa: F401, who pays for it

    extraction.fill()
    comparing.fill()
