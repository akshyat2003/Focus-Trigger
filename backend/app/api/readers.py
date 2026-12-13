"""ESP32 reader endpoints (PRD 9, 13.2, 13.3, 13.6).

Both path styles from the PRD are served: 13.6 (`/readers/events`) is the
canonical inventory; 13.2 (`/readers/{reader_id}/tap`) is kept as an alias.
The reader identity always comes from the authenticated credential."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import write_tx
from ..models import Reader
from ..services import config_service, presence
from ..services.presence import TapInput
from .deps import reader_auth

router = APIRouter(prefix="/api/v1/readers", tags=["readers"])


class TapEventIn(BaseModel):
    event_id: str = Field(min_length=8, max_length=64)
    reader_id: Optional[str] = None
    credential_ref: str = Field(min_length=1, max_length=512)
    reader_time: Optional[str] = None
    firmware_version: Optional[str] = Field(default=None, max_length=32)
    counter: Optional[int] = None
    boot_id: Optional[str] = Field(default=None, max_length=64)
    # Set by firmware for any event that sat in the offline queue (PRD 9.4).
    offline_queued: bool = False
    zone_id: Optional[str] = None  # ignored: server mapping is authoritative


class HeartbeatIn(BaseModel):
    reader_id: Optional[str] = None
    firmware_version: Optional[str] = None
    reader_time: Optional[str] = None
    uptime_s: Optional[int] = None
    rssi: Optional[int] = None
    nfc_ok: Optional[bool] = None
    queue_depth: Optional[int] = None
    free_heap: Optional[int] = None
    ip: Optional[str] = None
    boot_id: Optional[str] = None


def _check_identity(reader: Reader, claimed: str | None) -> None:
    if claimed and claimed != reader.id:
        raise HTTPException(403, {"code": "READER_ID_MISMATCH", "message": "reader_id does not match credential"})


def _submit(reader: Reader, body: TapEventIn) -> dict[str, Any]:
    _check_identity(reader, body.reader_id)
    with write_tx() as s:
        r = s.get(Reader, reader.id)
        assert r is not None
        out = presence.process_tap(
            s,
            r,
            TapInput(
                event_id=body.event_id,
                credential=body.credential_ref,
                reader_time=body.reader_time,
                firmware_version=body.firmware_version,
                counter=body.counter,
                boot_id=body.boot_id,
                offline_queued=body.offline_queued,
            ),
        )
        return presence.tap_response(out)


@router.post("/events")
def submit_event(body: TapEventIn, reader: Reader = Depends(reader_auth)) -> dict[str, Any]:
    return _submit(reader, body)


@router.post("/{reader_id}/tap")
def submit_tap(reader_id: str, body: TapEventIn, reader: Reader = Depends(reader_auth)) -> dict[str, Any]:
    _check_identity(reader, reader_id)
    return _submit(reader, body)


def _heartbeat(reader: Reader, body: HeartbeatIn) -> dict[str, Any]:
    _check_identity(reader, body.reader_id)
    with write_tx() as s:
        r = s.get(Reader, reader.id)
        assert r is not None
        presence.record_heartbeat(s, r, body.model_dump())
        return {
            "ok": True,
            "zone": {"id": r.zone.id, "name": r.zone.name} if r.zone else None,
            "heartbeat_interval_s": 30,
            "server_epoch": config_service.get(s, "server_epoch"),
        }


@router.post("/heartbeat")
def heartbeat(body: HeartbeatIn, reader: Reader = Depends(reader_auth)) -> dict[str, Any]:
    return _heartbeat(reader, body)


@router.post("/{reader_id}/heartbeat")
def heartbeat_alias(reader_id: str, body: HeartbeatIn, reader: Reader = Depends(reader_auth)) -> dict[str, Any]:
    _check_identity(reader, reader_id)
    return _heartbeat(reader, body)


@router.get("/{reader_id}/config")
def reader_config(reader_id: str, reader: Reader = Depends(reader_auth)) -> dict[str, Any]:
    _check_identity(reader, reader_id)
    with write_tx() as s:
        r = s.get(Reader, reader.id)
        assert r is not None
        return {
            "reader_id": r.id,
            "zone": {"id": r.zone.id, "name": r.zone.name} if r.zone else None,
            "heartbeat_interval_s": 30,
            "duplicate_guard_seconds": config_service.get(s, "duplicate_guard_seconds"),
            "offline_queue_max": 100,
            "retry_max_backoff_s": 30,
            "server_epoch": config_service.get(s, "server_epoch"),
        }
