"""FocusTag edge hub (Raspberry Pi). Single-site authority for zone presence,
policy resolution and command dispatch (ADR-002)."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse

from . import jobs
from .api import admin, devices, readers
from .config import settings
from .db import Base, db
from .realtime import wire_bus
from .services.errors import DomainError

VERSION = "0.1.0"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def _start_cloud_sync(app: FastAPI, stop: asyncio.Event):  # noqa: ANN202
    """Optional Supabase cloud copy for the hosted dashboard (app/cloud/sync.py)."""
    from .cloud.supabase import Supabase
    from .cloud.sync import CloudSync
    from .services.notify import bus

    sync = CloudSync(app, Supabase(settings.supabase_url, settings.supabase_secret_key),
                     hub_url=settings.hub_url, version=VERSION, poll_seconds=settings.cloud_poll_seconds,
                     full_seconds=settings.cloud_full_sync_seconds, event_days=settings.cloud_event_days)
    local = bus.on_dashboard

    async def fan_out(topics: set[str]) -> None:
        sync.notify(topics)
        if local:
            await local(topics)

    bus.on_dashboard = fan_out
    logging.getLogger("focustag.cloud").info("cloud copy enabled: %s", settings.supabase_url)
    return sync, asyncio.create_task(sync.run(stop))


def create_app(db_url: str | None = None, run_jobs: bool | None = None) -> FastAPI:
    if db.engine is None or db_url is not None:
        db.init(db_url)
    run_jobs = settings.run_background_jobs if run_jobs is None else run_jobs

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if db_url is not None or not _has_alembic_table():
            Base.metadata.create_all(db.engine)
        wire_bus(asyncio.get_running_loop())
        stop = asyncio.Event()
        task = asyncio.create_task(jobs.scheduler(stop)) if run_jobs else None
        cloud = _start_cloud_sync(app, stop) if run_jobs and settings.cloud_enabled else None
        yield
        stop.set()
        if task:
            await task
        if cloud:
            await cloud[1]
            await cloud[0].aclose()

    app = FastAPI(title="FocusTag Edge API", version=VERSION, lifespan=lifespan)

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict):
            return JSONResponse(status_code=exc.status_code, content=exc.detail, headers=exc.headers)
        return JSONResponse(status_code=exc.status_code, content={"code": "HTTP_ERROR", "message": str(exc.detail)})

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"code": "VALIDATION_ERROR", "message": "Invalid request",
                                                      "errors": exc.errors()})

    @app.get("/api/v1/health")
    def health() -> dict[str, Any]:
        with db.engine.connect() as c:  # type: ignore[union-attr]
            c.exec_driver_sql("SELECT 1")
        return {"status": "ok", "version": VERSION}

    app.include_router(readers.router)
    app.include_router(devices.router)
    app.include_router(admin.router)

    dist = settings.dashboard_dist
    if dist.exists():
        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            if path.startswith("api/"):
                raise HTTPException(404, {"code": "NOT_FOUND", "message": "Not found"})
            f = (dist / path).resolve()
            if path and f.is_file() and dist.resolve() in f.parents:
                return FileResponse(f)
            return FileResponse(dist / "index.html")

    return app


def _has_alembic_table() -> bool:
    with db.engine.connect() as c:  # type: ignore[union-attr]
        return bool(c.exec_driver_sql(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='alembic_version'").first())


app = create_app()
