"""In-process WebSocket hubs: phone command channels and dashboard live feed."""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from fastapi import WebSocket
from starlette.concurrency import run_in_threadpool

from .db import write_tx
from .models import Device, utcnow
from .services import commands
from .services.notify import bus
from .services.status import CONNECTED_DEVICES

log = logging.getLogger("focustag.realtime")


class DeviceHub:
    def __init__(self) -> None:
        self.sockets: dict[str, set[WebSocket]] = {}

    def add(self, device_id: str, ws: WebSocket) -> None:
        self.sockets.setdefault(device_id, set()).add(ws)
        CONNECTED_DEVICES[device_id] = len(self.sockets[device_id])

    def remove(self, device_id: str, ws: WebSocket) -> None:
        conns = self.sockets.get(device_id)
        if conns:
            conns.discard(ws)
            if not conns:
                self.sockets.pop(device_id, None)
        CONNECTED_DEVICES[device_id] = len(self.sockets.get(device_id, ()))
        if CONNECTED_DEVICES[device_id] == 0:
            CONNECTED_DEVICES.pop(device_id, None)

    async def send_latest(self, device_id: str) -> None:
        conns = list(self.sockets.get(device_id, ()))
        if not conns:
            return

        def load() -> dict[str, Any] | None:
            with write_tx() as s:
                cmd = commands.latest_command(s, device_id)
                if cmd is None:
                    return None
                if cmd.delivered_at is None:
                    cmd.delivered_at = utcnow()
                return commands.command_payload(cmd)

        payload = await run_in_threadpool(load)
        if payload is None:
            return
        for ws in conns:
            try:
                await ws.send_text(json.dumps(payload))
            except Exception:  # noqa: BLE001 - socket gone; receive loop cleans up
                log.info("send to device %s failed", device_id)

    async def push(self, device_ids: set[str]) -> None:
        await asyncio.gather(*(self.send_latest(d) for d in device_ids if d in self.sockets))

    async def disconnect(self, device_ids: set[str]) -> None:
        for d in device_ids:
            for ws in list(self.sockets.get(d, ())):
                try:
                    await ws.close(code=4403, reason="device revoked")
                except Exception:  # noqa: BLE001
                    pass


class DashboardHub:
    """Coalesces change notifications so a burst of taps triggers one refetch
    per ~250 ms per dashboard (NFR-04: visible within 5 s)."""

    def __init__(self) -> None:
        self.sockets: set[WebSocket] = set()
        self._pending: set[str] = set()
        self._flush_task: asyncio.Task | None = None

    async def notify(self, topics: set[str]) -> None:
        self._pending |= topics
        if self._flush_task is None or self._flush_task.done():
            self._flush_task = asyncio.create_task(self._flush())

    async def _flush(self) -> None:
        await asyncio.sleep(0.25)
        topics, self._pending = sorted(self._pending), set()
        msg = json.dumps({"type": "changed", "topics": topics, "at": utcnow().isoformat()})
        for ws in list(self.sockets):
            try:
                await ws.send_text(msg)
            except Exception:  # noqa: BLE001
                self.sockets.discard(ws)


device_hub = DeviceHub()
dashboard_hub = DashboardHub()


def wire_bus(loop: asyncio.AbstractEventLoop) -> None:
    bus.bind(loop)
    bus.on_devices = device_hub.push
    bus.on_dashboard = dashboard_hub.notify
    bus.on_disconnect = device_hub.disconnect


def touch_device(device_id: str, payload: dict[str, Any] | None = None) -> None:
    with write_tx() as s:
        d = s.get(Device, device_id)
        if d is None:
            return
        d.last_seen_at = utcnow()
        if payload and ("enforcement_mode" in payload or "device_owner" in payload):
            before = (d.enforcement_capable, d.enforcement_mode)
            commands.apply_capability(d, payload)
            if before != (d.enforcement_capable, d.enforcement_mode):
                from .services import audit
                from .services.notify import mark_dashboard

                audit.record(s, audit.Actor("DEVICE", d.id, d.model), "DEVICE_ENFORCEMENT_CHANGED",
                             entity_type="student", entity_id=d.student_id,
                             before={"capable": before[0], "mode": before[1]},
                             after={"capable": d.enforcement_capable, "mode": d.enforcement_mode,
                                    "issue": d.enforcement_issue})
                mark_dashboard(s, "devices", "enforcement")
        if payload and payload.get("last_applied_sequence") is not None:
            try:
                d.last_applied_sequence = max(d.last_applied_sequence or 0, int(payload["last_applied_sequence"]))
            except (TypeError, ValueError):
                pass
