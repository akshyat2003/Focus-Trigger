"""Periodic, idempotent maintenance jobs (PRD 10.3): presence expiry, command
ACK timeout, daily backup."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from starlette.concurrency import run_in_threadpool

from .db import write_tx
from .services import backup, commands, config_service, presence

log = logging.getLogger("focustag.jobs")


def run_minute_jobs() -> dict[str, int]:
    with write_tx() as s:
        expired = presence.expire_sessions(s)
    with write_tx() as s:
        timed_out = commands.timeout_pending(s)
    return {"expired": expired, "timed_out": timed_out}


def maybe_daily_backup() -> None:
    st = backup.status()
    if st["age_hours"] is None or st["age_hours"] >= 24:
        with write_tx() as s:
            keep = int(config_service.get(s, "backup_keep_days"))
        res = backup.run_backup(keep)
        log.info("daily backup: %s", res)


async def scheduler(stop: asyncio.Event) -> None:
    tick = 0
    while not stop.is_set():
        try:
            await run_in_threadpool(run_minute_jobs)
            if tick % 240 == 0:  # hourly check
                await run_in_threadpool(maybe_daily_backup)
        except Exception:  # noqa: BLE001
            log.exception("background job failed")
        tick += 1
        try:
            # Short cadence keeps the 60 s ACK timeout accurate; expiry is idempotent.
            await asyncio.wait_for(stop.wait(), timeout=15)
        except asyncio.TimeoutError:
            pass
