import logging
import threading
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse

from app.agent import runner
from app.api import metrics
from app.api.deps import current_user, same_origin
from app.api.v1 import (
    access_keys,
    admin,
    ai,
    analyses,
    analysis,
    auth,
    bookmarks,
    bus,
    changes,
    check_names,
    checks,
    comparisons,
    costs,
    databases,
    diagnostics,
    displays,
    feedback,
    folders,
    frames,
    graph,
    hub,
    jira,
    kept_analyses,
    kept_comparisons,
    knowledge,
    learned,
    live,
    measurements,
    names,
    notifications,
    personal,
    reviews,
    search,
    signals,
    skills,
    source_code,
    standard,
    teams,
    tokens,
    trash,
    uploads,
    vehicle,
    videos,
    workspaces,
)
from app.core.config import get_settings
from app.core.tls import tls_context
from app.core.tracing import Tracing, set_up_log
from app.services import ai_payer, ready, server_state  # noqa: F401, ai_payer: who pays
from app.services.errors import ServiceError
from app.storage.check import check_mounted
from app.storage.local import get_storage

set_up_log()
log = logging.getLogger(__name__)


def _development_loop(stop: threading.Event) -> None:
    """Does the work of Celery beat when jobs run inside this process."""
    from app.knowledge import comparing, extraction, hybrid, issues, publication
    from app.services import examples, maintenance
    from app.services.jobs import reconcile, run_in_background
    from app.services.notifications import send_waiting

    examples.fill()
    ticks = 0
    while not stop.wait(30):
        ticks += 1
        try:
            reconcile()
            send_waiting()
            publication.fill()
            hybrid.fill()
            issues.fill()
            extraction.fill()
            run_in_background("checks", comparing.fill)  # the AI can take long
            if ticks % 120 == 0:
                maintenance.run()
                examples.fill()
        except Exception:
            log.exception("Background maintenance failed")


def _local_loop(stop: threading.Event) -> None:
    """Celery beat is only on one PC, and cannot reach LOCAL_DIR of the others."""
    from app.services.maintenance import clean_local

    while True:
        try:
            clean_local()
        except Exception:
            log.exception("The cleanup of LOCAL_DIR failed")
        if stop.wait(3600):
            return


def _watch_loop(stop: threading.Event) -> None:
    """In each process of the API. They agree on who looks, see services/server_state.py."""
    while not stop.wait(60):
        try:
            server_state.watch()
        except Exception:
            log.exception("Could not look at the state of the server")


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings().check_auth()
    get_settings().check_ai()
    get_settings().check_jira()
    get_settings().check_tokens()
    get_settings().check_mail()
    get_settings().check_metrics()
    tls_context()  # a root certificate that cannot be used is better noticed now than at a login
    check_mounted()
    app.state.storage = get_storage()
    stop = threading.Event()
    if get_settings().job_backend == "thread":
        threading.Thread(target=_development_loop, args=(stop,), daemon=True).start()
    threading.Thread(target=_watch_loop, args=(stop,), daemon=True).start()
    if runner.here():
        threading.Thread(target=runner.run, args=(stop,), daemon=True).start()
    if get_settings().local_dir:
        threading.Thread(target=_local_loop, args=(stop,), daemon=True).start()
    yield
    stop.set()
    runner.leave()


app = FastAPI(
    title="Meadas API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None,  # below, for people who have signed in
    redoc_url=None,
    openapi_url=None,
)
app.add_middleware(Tracing)


@app.exception_handler(ServiceError)
def service_error(_request: Request, error: ServiceError) -> JSONResponse:
    return JSONResponse({"detail": error.message}, error.status)


for module in (
    access_keys,
    admin,
    ai,
    uploads,
    measurements,
    signals,
    source_code,
    standard,
    analyses,
    analysis,
    bookmarks,
    frames,
    bus,
    changes,
    check_names,
    checks,
    comparisons,
    costs,
    databases,
    diagnostics,
    displays,
    feedback,
    folders,
    graph,
    hub,
    jira,
    kept_analyses,
    kept_comparisons,
    knowledge,
    learned,
    live,
    names,
    notifications,
    personal,
    reviews,
    search,
    skills,
    skills,
    teams,
    tokens,
    trash,
    vehicle,
    videos,
    workspaces,
):
    # Required for every endpoint here, so a new one cannot be public by accident.
    app.include_router(
        module.router,
        prefix="/api/v1",
        dependencies=[Depends(same_origin), Depends(current_user)],
    )
app.include_router(
    costs.for_admins,
    prefix="/api/v1",
    dependencies=[Depends(same_origin), Depends(current_user)],
)
app.include_router(auth.router, prefix="/api/v1", dependencies=[Depends(same_origin)])


app.include_router(metrics.router)  # has a token of its own


@app.get("/api/openapi.json", include_in_schema=False, dependencies=[Depends(current_user)])
def list_of_endpoints() -> dict:
    return app.openapi()


@app.get("/api/docs", include_in_schema=False, dependencies=[Depends(current_user)])
def docs() -> HTMLResponse:
    return get_swagger_ui_html(openapi_url="/api/openapi.json", title=app.title)


@app.get("/api/health")
def health() -> dict:
    """For Docker: this process runs."""
    return {"status": "ok"}


@app.get("/api/ready")
async def is_ready() -> JSONResponse:
    """For a load balancer: this PC can answer requests."""
    if problems := await ready.problems():
        return JSONResponse({"status": "not ready", "problems": problems}, 503)
    return JSONResponse({"status": "ok"})
