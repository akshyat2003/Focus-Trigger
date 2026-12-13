"""After-commit fan-out: push latest desired state to connected phones and
nudge open dashboards. Services only *mark* what changed on the SQLAlchemy
session; nothing is sent unless the transaction actually commits."""
from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable

from sqlalchemy import event
from sqlalchemy.orm import Session

log = logging.getLogger("focustag.notify")


class Bus:
    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.on_devices: Callable[[set[str]], Awaitable[None]] | None = None
        self.on_dashboard: Callable[[set[str]], Awaitable[None]] | None = None
        self.on_disconnect: Callable[[set[str]], Awaitable[None]] | None = None

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def _schedule(self, coro_fn: Callable[[set[str]], Awaitable[None]] | None, items: set[str]) -> None:
        if not items or coro_fn is None or self.loop is None or self.loop.is_closed():
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            self.loop.create_task(coro_fn(items))  # type: ignore[arg-type]
        else:
            asyncio.run_coroutine_threadsafe(coro_fn(items), self.loop)  # type: ignore[arg-type]

    def devices_changed(self, device_ids: set[str]) -> None:
        self._schedule(self.on_devices, device_ids)

    def dashboard_changed(self, topics: set[str]) -> None:
        self._schedule(self.on_dashboard, topics)

    def disconnect_devices(self, device_ids: set[str]) -> None:
        self._schedule(self.on_disconnect, device_ids)


bus = Bus()


def mark_device(s: Session, device_id: str) -> None:
    s.info.setdefault("push_devices", set()).add(device_id)


def mark_dashboard(s: Session, *topics: str) -> None:
    s.info.setdefault("dashboard_topics", set()).update(topics)


@event.listens_for(Session, "after_commit")
def _after_commit(s: Session) -> None:
    devices = s.info.pop("push_devices", set())
    topics = s.info.pop("dashboard_topics", set())
    revoked = s.info.pop("disconnect_devices", set())
    if revoked:
        bus.disconnect_devices(set(revoked))
    if devices:
        bus.devices_changed(set(devices))
        topics = set(topics) | {"devices", "enforcement"}
    if topics:
        bus.dashboard_changed(set(topics))


@event.listens_for(Session, "after_rollback")
def _after_rollback(s: Session) -> None:
    s.info.pop("push_devices", None)
    s.info.pop("dashboard_topics", None)
    s.info.pop("disconnect_devices", None)
