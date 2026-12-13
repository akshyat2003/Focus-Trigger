"""Student phone (DPC / Accessibility enforcer) endpoints (PRD 11, 13.4-13.6)."""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Optional

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .. import security
from ..db import db, write_tx
from ..models import Device
from ..realtime import device_hub, touch_device
from ..services import commands, config_service, enrollment
from ..services.errors import DomainError
from .deps import _bearer, device_auth, device_from_token

log = logging.getLogger("focustag.devices")
router = APIRouter(prefix="/api/v1/devices", tags=["devices"])


class ClaimIn(BaseModel):
    pairing_code: str = Field(min_length=6, max_length=32)
    model: Optional[str] = None
    manufacturer: Optional[str] = None
    android_version: Optional[str] = None
    sdk_int: Optional[int] = None
    app_version: Optional[str] = None
    device_owner: bool = False
    enforcement_mode: Optional[str] = None  # ACCESSIBILITY | DEVICE_OWNER
    enforcement_active: Optional[bool] = None


class AckIn(BaseModel):
    type: str = "POLICY_ACK"
    command_id: str
    sequence: int
    overall_status: str
    applied_packages: list[str] = []
    not_installed_packages: list[str] = []
    failed_packages: list[dict[str, Any]] = []
    device_owner: bool = False
    enforcement_mode: Optional[str] = None
    enforcement_active: Optional[bool] = None
    enforcement_issue: Optional[str] = None
    applied_at: Optional[str] = None


class HeartbeatIn(BaseModel):
    last_applied_sequence: Optional[int] = None
    device_owner: bool = False
    enforcement_mode: Optional[str] = None
    enforcement_active: Optional[bool] = None
    enforcement_issue: Optional[str] = None
    app_version: Optional[str] = None
    battery_optimization_ignored: Optional[bool] = None


class InventoryIn(BaseModel):
    packages: list[dict[str, Any]]


def _enroll_response(s, dev: Device, token: str) -> dict[str, Any]:  # noqa: ANN001
    return {
        "device_id": dev.id,
        "device_token": token,  # shown once; DPC stores it in Keystore-backed storage
        "student": {"id": dev.student.id, "display_name": dev.student.display_name},
        "server_epoch": config_service.get(s, "server_epoch"),
        "command_public_key": security.command_public_key_b64(),
        "heartbeat_interval_s": config_service.get(s, "device_heartbeat_seconds"),
        "site_name": config_service.get(s, "site_name"),
    }


@router.post("/enroll/claim")
def claim(body: ClaimIn) -> dict[str, Any]:
    with write_tx() as s:
        dev, token = enrollment.claim_device(s, body.pairing_code, body.model_dump())
        return _enroll_response(s, dev, token)


@router.post("/enroll")  # PRD 13.2 alias
def claim_alias(body: ClaimIn) -> dict[str, Any]:
    return claim(body)


@router.get("/{device_id}/commands")
def latest_command(device_id: str, dev: Device = Depends(device_auth)) -> dict[str, Any]:
    """HTTP fallback used by the WorkManager reconcile job when no socket is up."""
    with write_tx() as s:
        d = s.get(Device, dev.id)
        assert d is not None
        cmd = commands.reconcile_on_hello(s, d, d.last_applied_sequence)
        return commands.command_payload(cmd)


@router.post("/{device_id}/ack")
def ack(device_id: str, body: AckIn, dev: Device = Depends(device_auth)) -> dict[str, Any]:
    with write_tx() as s:
        d = s.get(Device, dev.id)
        assert d is not None
        a = commands.process_ack(s, d, body.model_dump())
        return {"ok": True, "disposition": a.disposition}


@router.post("/{device_id}/heartbeat")
def heartbeat(device_id: str, body: HeartbeatIn, dev: Device = Depends(device_auth)) -> dict[str, Any]:
    touch_device(dev.id, body.model_dump())
    with write_tx() as s:
        latest = commands.latest_command(s, dev.id)
        return {
            "ok": True,
            "latest_sequence": latest.sequence if latest else 0,
            "server_epoch": config_service.get(s, "server_epoch"),
        }


@router.post("/{device_id}/inventory")
def inventory(device_id: str, body: InventoryIn, dev: Device = Depends(device_auth)) -> dict[str, Any]:
    with write_tx() as s:
        d = s.get(Device, dev.id)
        assert d is not None
        n = enrollment.record_inventory(s, d, body.packages)
        return {"ok": True, "count": n}


# ---------------------------------------------------------------- WebSocket
@router.websocket("/{device_id}/commands")
async def command_channel(ws: WebSocket, device_id: str) -> None:
    """Authenticated persistent channel (WSS in production).

    Client -> server: HELLO, HEARTBEAT, POLICY_ACK
    Server -> client: WELCOME, APPLY_POLICY, ACK_RESULT, HEARTBEAT_OK, ERROR
    """
    token = _bearer(ws.headers.get("authorization"))

    def auth() -> str | None:
        s = db.session()
        try:
            d = device_from_token(s, token)
            return d.id if d and d.id == device_id else None
        finally:
            s.close()

    if await run_in_threadpool(auth) is None:
        await ws.close(code=4401)
        return
    await ws.accept()
    device_hub.add(device_id, ws)
    await run_in_threadpool(touch_device, device_id, None)

    def hb_interval() -> int:
        s = db.session()
        try:
            return int(config_service.get(s, "device_heartbeat_seconds"))
        finally:
            s.close()

    interval = await run_in_threadpool(hb_interval)
    await ws.send_text(json.dumps({"type": "WELCOME", "heartbeat_interval_s": interval}))
    try:
        while True:
            # Missing 3 heartbeat windows closes the socket (PRD 11.6, NFR-14).
            raw = await asyncio.wait_for(ws.receive_text(), timeout=interval * 3 + 5)
            try:
                msg = json.loads(raw)
                kind = msg.get("type")
            except (ValueError, AttributeError):
                await ws.send_text(json.dumps({"type": "ERROR", "code": "BAD_JSON"}))
                continue

            if kind == "HELLO":
                def hello() -> dict[str, Any]:
                    touch_device(device_id, msg)
                    with write_tx() as s:
                        d = s.get(Device, device_id)
                        assert d is not None
                        cmd = commands.reconcile_on_hello(s, d, msg.get("last_applied_sequence"))
                        from ..models import utcnow

                        cmd.delivered_at = cmd.delivered_at or utcnow()
                        return commands.command_payload(cmd)

                await ws.send_text(json.dumps(await run_in_threadpool(hello)))
            elif kind == "HEARTBEAT":
                await run_in_threadpool(touch_device, device_id, msg)
                await ws.send_text(json.dumps({"type": "HEARTBEAT_OK"}))
            elif kind == "POLICY_ACK":
                def do_ack() -> dict[str, Any]:
                    with write_tx() as s:
                        d = s.get(Device, device_id)
                        assert d is not None
                        a = commands.process_ack(s, d, msg)
                        return {"type": "ACK_RESULT", "command_id": a.command_id, "sequence": a.sequence,
                                "disposition": a.disposition}

                try:
                    await ws.send_text(json.dumps(await run_in_threadpool(do_ack)))
                except DomainError as e:
                    await ws.send_text(json.dumps({"type": "ERROR", "code": e.code, "message": e.message}))
            else:
                await ws.send_text(json.dumps({"type": "ERROR", "code": "UNKNOWN_TYPE"}))
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    except Exception:  # noqa: BLE001
        log.exception("device channel error for %s", device_id)
    finally:
        device_hub.remove(device_id, ws)
        try:
            await ws.close()
        except Exception:  # noqa: BLE001
            pass
        from ..services.notify import bus

        bus.dashboard_changed({"devices"})
