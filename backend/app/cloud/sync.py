"""Cloud copy for the hosted dashboard (Supabase).

The hub stays the single source of truth and keeps working with no internet.
When FOCUSTAG_SUPABASE_URL and the secret key are set, this worker:

* pushes snapshots: the JSON of the admin API's read endpoints, stored under
  the API path (/overview, /zones/<id>, /students/<id> ...), re-sent only when
  the content changed;
* pushes the tap and audit logs incrementally (card UIDs never leave the hub:
  taps carry no credential, cards are shown by fingerprint only);
* runs dashboard writes queued in hub_requests. Each one is executed through
  the hub's own admin API as a local "cloud:<email>" admin whose role mirrors
  the requester's admin_profiles row, so the usual validation, role checks
  and audit trail all apply. A local Super Admin can deactivate that user to
  cut a cloud admin off at the hub;
* bumps hub_status, which open dashboards follow over Supabase Realtime to
  know which queries to refetch and whether the hub is online.

All reads go through the API in-process (httpx ASGI transport), so the cloud
copy is byte-for-byte what the local dashboard would see.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import or_, select
from starlette.concurrency import run_in_threadpool

from .. import security
from ..api import serializers as ser
from ..api.deps import CSRF_COOKIE, SESSION_COOKIE, create_admin_session
from ..db import db, write_tx
from ..models import AdminUser, AuditEvent, Device, Policy, PolicyCommand, Role, Student, TapEvent, Zone, utcnow
from ..services import audit
from ..services.time_utils import iso, parse_ts

log = logging.getLogger("focustag.cloud")

API = "/api/v1/admin"
SYNC_USERNAME = "cloud-sync"
CLOUD_PREFIX = "cloud:"
SYSTEM = audit.Actor("SYSTEM", None, "cloud-sync")

# snapshot key -> (hub GET path, minimum role allowed to read it in the cloud)
LIST_SNAPSHOTS: dict[str, tuple[str, str]] = {
    "/overview": ("/overview", Role.VIEWER),
    "/zones": ("/zones", Role.VIEWER),
    "/readers": ("/readers", Role.VIEWER),
    "/policies": ("/policies", Role.VIEWER),
    "/packages/catalog": ("/packages/catalog", Role.VIEWER),
    "/config": ("/config", Role.VIEWER),
    # The dashboard filters this list itself (search, zone, active only).
    "/students": ("/students?include_inactive=true", Role.VIEWER),
    "/cards/unknown-recent": ("/cards/unknown-recent?minutes=30", Role.OPERATOR),
    "/users": ("/users", Role.SUPER_ADMIN),
    "/backups": ("/backups", Role.SUPER_ADMIN),
}

_ID = r"(?!\.\.?(?:/|$))[^/]+"  # one path segment, never "." or ".."
# Writes the hosted dashboard may queue. Everything else is local-only:
# registering a reader or rotating its secret (the response carries the
# reader's secret), hub user accounts, sign-in, and the audit CSV export.
ALLOWED_WRITES: list[tuple[str, re.Pattern[str]]] = [
    (m, re.compile(f"^{p}$")) for m, p in [
        ("POST", "/zones"), ("PATCH", f"/zones/{_ID}"),
        ("PATCH", f"/readers/{_ID}"), ("POST", f"/readers/{_ID}/revoke"),
        ("POST", "/policies"), ("PATCH", f"/policies/{_ID}"),
        ("PUT", f"/policies/{_ID}/draft"), ("DELETE", f"/policies/{_ID}/draft"),
        ("POST", f"/policies/{_ID}/publish"),
        ("POST", "/students"), ("PATCH", f"/students/{_ID}"),
        ("POST", f"/students/{_ID}/cards"), ("POST", f"/cards/{_ID}/revoke"),
        ("POST", f"/students/{_ID}/pairing-token"), ("POST", f"/devices/{_ID}/revoke"),
        ("POST", f"/students/{_ID}/(corrections|checkout|move|resend-policy)"),
        ("PATCH", "/config"), ("POST", "/backups/run"),
    ]
]
CARD_PATH = re.compile(rf"^/students/{_ID}/cards$")


def write_allowed(method: str, path: str) -> bool:
    return any(m == method and rx.match(path) for m, rx in ALLOWED_WRITES)


def content_hash(data: Any) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def shadow_username(email: str) -> str:
    name = f"{CLOUD_PREFIX}{email.strip().lower()}"
    if len(name) > 64:  # AdminUser.username is 64 chars
        name = f"{CLOUD_PREFIX}{hashlib.sha256(email.lower().encode()).hexdigest()[:24]}"
    return name


class Rejected(Exception):
    def __init__(self, code: str, message: str, status: int = 403) -> None:
        super().__init__(message)
        self.body = {"code": code, "message": message}
        self.status = status


class CloudSync:
    def __init__(self, app: Any, sb: Any, *, hub_url: str, version: str = "", poll_seconds: float = 2.0,
                 list_seconds: float = 15.0, full_seconds: float = 300.0, heartbeat_seconds: float = 15.0,
                 request_ttl_seconds: float = 120.0, event_days: int = 90) -> None:
        self.sb = sb
        self.hub = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=hub_url, timeout=60.0)
        self.hub_url = hub_url
        self.version = version
        self.poll_seconds = poll_seconds
        self.list_seconds = list_seconds
        self.full_seconds = full_seconds
        self.heartbeat_seconds = heartbeat_seconds
        self.request_ttl = timedelta(seconds=request_ttl_seconds)
        self.event_days = event_days

        self.hashes: dict[str, str] = {}
        self.tap_seq: int | None = None
        self.audit_mark: tuple[datetime, str] | None = None
        self.seq = 0
        self.pending_topics: set[str] = set()
        self.dirty_students: set[str] = set()
        self.last_list = 0.0
        self.last_full = 0.0
        self.last_beat = 0.0
        self.last_prune = 0.0
        self.since_commands = utcnow()
        self.sessions: dict[str, tuple[str, str, str]] = {}  # username -> (token, csrf, role)
        self.wake = asyncio.Event()
        self.ready = False

    # ------------------------------------------------------------ wiring
    def notify(self, topics: set[str]) -> None:
        """Called (in the event loop) after any commit that changed what the dashboard shows."""
        self.pending_topics |= topics
        self.wake.set()

    async def aclose(self) -> None:
        await self.hub.aclose()
        if hasattr(self.sb, "aclose"):
            await self.sb.aclose()

    async def run(self, stop: asyncio.Event) -> None:
        backoff = self.poll_seconds
        while not stop.is_set():
            try:
                if not self.ready:
                    await self.bootstrap()
                await self.tick()
                backoff = self.poll_seconds
            except Exception as e:  # noqa: BLE001 - offline is normal; keep the hub running
                log.warning("cloud sync failed (%s); retrying in %.0fs", e, backoff)
                backoff = min(60.0, backoff * 2)
            self.wake.clear()
            try:
                waiter = asyncio.ensure_future(self.wake.wait())
                stopper = asyncio.ensure_future(stop.wait())
                await asyncio.wait({waiter, stopper}, timeout=backoff, return_when=asyncio.FIRST_COMPLETED)
                for f in (waiter, stopper):
                    f.cancel()
            except asyncio.CancelledError:
                raise

    async def bootstrap(self) -> None:
        self.hashes = await self.sb.snapshot_hashes()
        self.tap_seq = await self.sb.latest_tap_seq() or 0
        at = parse_ts(await self.sb.latest_audit_at())
        # Second precision in the cloud: re-send that second's rows once (upsert is idempotent).
        self.audit_mark = (at, "") if at else None
        self.seq = await self.sb.status_seq()
        self.last_full = 0.0
        self.ready = True
        log.info("cloud sync connected (%d snapshots, tap seq %s)", len(self.hashes), self.tap_seq)

    # ------------------------------------------------------------ main loop
    async def tick(self, *, force_lists: bool = False) -> None:
        await self.process_requests()
        await self.sync_once(force_lists=force_lists)

    async def sync_once(self, *, force_lists: bool = False) -> list[str]:
        now = time.monotonic()
        changed: list[str] = []
        if await self.push_events():
            changed.append("events")

        full = now - self.last_full >= self.full_seconds
        topics, self.pending_topics = self.pending_topics, set()
        lists = full or force_lists or bool(topics) or bool(self.dirty_students) or now - self.last_list >= self.list_seconds
        if lists:
            changed += await self.push_snapshots(full=full)
            self.last_list = now
            if full:
                self.last_full = now

        if changed or now - self.last_beat >= self.heartbeat_seconds:
            stamp = utcnow().isoformat()
            values: dict[str, Any] = {"last_seen_at": stamp, "hub_version": self.version, "hub_url": self.hub_url}
            if changed:
                self.seq += 1
                values |= {"seq": self.seq, "changed_keys": changed, "last_sync_at": stamp}
            else:
                values |= {"changed_keys": []}
            await self.sb.put_status(values)
            self.last_beat = now

        if now - self.last_prune >= 3600:
            cut = utcnow()
            await self.sb.prune(cut - timedelta(days=self.event_days), cut - timedelta(days=1))
            self.last_prune = now
        return changed

    # ------------------------------------------------------------ snapshots
    async def push_snapshots(self, *, full: bool) -> list[str]:
        ids = await run_in_threadpool(self._entity_ids, full)
        wanted: dict[str, tuple[str, str]] = dict(LIST_SNAPSHOTS)
        for zid in ids["zones"]:
            wanted[f"/zones/{zid}"] = (f"/zones/{zid}", Role.VIEWER)
        for pid in ids["policies"]:
            wanted[f"/policies/{pid}"] = (f"/policies/{pid}", Role.VIEWER)
        for sid in ids["students"]:
            wanted[f"/students/{sid}"] = (f"/students/{sid}", Role.VIEWER)

        stamp = utcnow().isoformat()
        rows: list[dict[str, Any]] = []
        for key, (path, min_role) in wanted.items():
            r = await self._read(path)
            if r.status_code == 404 and key not in LIST_SNAPSHOTS:
                continue  # removed since we listed ids
            if r.status_code != 200:
                raise RuntimeError(f"hub GET {path} -> {r.status_code}")
            data = r.json()
            h = content_hash([data, min_role])
            if self.hashes.get(key) != h:
                rows.append({"key": key, "data": data, "min_role": min_role, "hash": h, "updated_at": stamp})
        if rows:
            await self.sb.upsert_snapshots(rows)
            for row in rows:
                self.hashes[row["key"]] = row["hash"]
        changed = [row["key"] for row in rows]
        if full:
            stale = [k for k in self.hashes if k not in wanted]
            if stale:
                await self.sb.delete_snapshots(stale)
                for k in stale:
                    self.hashes.pop(k, None)
                changed += stale
        # Students that changed but weren't refreshed this round stay dirty.
        self.dirty_students -= set(ids["students"])
        return changed

    def _entity_ids(self, full: bool) -> dict[str, list[str]]:
        s = db.session()
        try:
            zones = list(s.scalars(select(Zone.id)))
            policies = list(s.scalars(select(Policy.id)))
            all_students = set(s.scalars(select(Student.id)))
            since, self.since_commands = self.since_commands, utcnow()
            # Enforcement progress (delivered / acknowledged) changes student detail without an event.
            touched = s.scalars(
                select(Device.student_id).join(PolicyCommand, PolicyCommand.device_id == Device.id).where(
                    or_(PolicyCommand.issued_at >= since, PolicyCommand.delivered_at >= since,
                        PolicyCommand.acknowledged_at >= since)))
            # Audit entity ids also name zones, readers and users: keep students only.
            self.dirty_students = (self.dirty_students | set(touched)) & all_students
            # Detail pages that were never pushed (new students) are always due.
            missing = {sid for sid in all_students if f"/students/{sid}" not in self.hashes}
            students = all_students if full else (self.dirty_students | missing) & all_students
            return {"zones": zones, "policies": policies, "students": sorted(students)}
        finally:
            s.close()

    # ------------------------------------------------------------ events
    async def push_events(self) -> bool:
        pushed = False
        while True:
            taps = await run_in_threadpool(self._taps_after, self.tap_seq or 0)
            if not taps:
                break
            await self.sb.upsert_taps(taps)
            self.tap_seq = taps[-1]["commit_seq"]
            self.dirty_students |= {t["student_id"] for t in taps if t["student_id"]}
            pushed = True
        while True:
            rows, mark = await run_in_threadpool(self._audits_after, self.audit_mark)
            if not rows:
                break
            await self.sb.upsert_audits(rows)
            self.audit_mark = mark
            self.dirty_students |= {r["entity_id"] for r in rows if r["entity_id"]}
            pushed = True
        return pushed

    def _taps_after(self, seq: int, limit: int = 500) -> list[dict[str, Any]]:
        s = db.session()
        try:
            evs = list(s.scalars(select(TapEvent).where(TapEvent.commit_seq > seq)
                                 .order_by(TapEvent.commit_seq).limit(limit)))
            if not evs:
                return []
            names = ser.name_map(s)
            out = []
            for e in evs:
                d = ser.tap_out(e, names)
                out.append({"id": e.id, "commit_seq": e.commit_seq, "received_at": d["received_at"],
                            "student_id": e.student_id, "zone_id": e.zone_id, "reader_id": e.reader_id,
                            "result": e.result, "transition": e.transition, "data": d})
            return out
        finally:
            s.close()

    def _audits_after(self, mark: tuple[datetime, str] | None, limit: int = 500) -> tuple[list[dict[str, Any]], Any]:
        s = db.session()
        try:
            q = select(AuditEvent)
            if mark is not None:
                at, last_id = mark
                if last_id:
                    q = q.where(or_(AuditEvent.created_at > at, (AuditEvent.created_at == at) & (AuditEvent.id > last_id)))
                else:
                    q = q.where(AuditEvent.created_at >= at)
            rows = list(s.scalars(q.order_by(AuditEvent.created_at, AuditEvent.id).limit(limit)))
            if not rows:
                return [], mark
            out = [{"id": a.id, "created_at": iso(a.created_at), "action": a.action, "entity_id": a.entity_id,
                    "data": ser.audit_out(a)} for a in rows]
            return out, (rows[-1].created_at, rows[-1].id)
        finally:
            s.close()

    # ------------------------------------------------------------ write queue
    async def process_requests(self) -> int:
        done = 0
        for req in await self.sb.pending_requests():
            created = parse_ts(req.get("created_at")) or utcnow()
            if utcnow() - created > self.request_ttl:
                await self.sb.transition_request(req["id"], "pending",
                                                 {"status": "expired", "finished_at": utcnow().isoformat()})
                continue
            if not await self.sb.transition_request(req["id"], "pending",
                                                    {"status": "running", "claimed_at": utcnow().isoformat()}):
                continue  # cancelled by the dashboard in the meantime
            try:
                status_code, result = await self.execute(req)
                final = "done"
            except Rejected as e:
                status_code, result, final = e.status, e.body, "rejected"
            except Exception as e:  # noqa: BLE001
                log.exception("cloud request %s failed", req["id"])
                status_code, result, final = 500, {"code": "HUB_ERROR", "message": str(e)[:300]}, "done"
            # Refresh the copy first so the dashboard reads fresh data the moment it sees the result.
            try:
                await self.sync_once(force_lists=True)
            except Exception as e:  # noqa: BLE001
                log.warning("post-request sync failed: %s", e)
            body = req.get("body") or {}
            if isinstance(body, dict) and "raw_credential" in body:
                body = {**body, "raw_credential": "[removed by hub]"}
            await self.sb.transition_request(req["id"], "running", {
                "status": final, "status_code": status_code, "result": result, "body": body,
                "finished_at": utcnow().isoformat()})
            done += 1
        return done

    async def execute(self, req: dict[str, Any]) -> tuple[int, Any]:
        method, path = str(req.get("method", "")).upper(), str(req.get("path", ""))
        body = req.get("body") or {}
        if not write_allowed(method, path):
            raise Rejected("CLOUD_NOT_ALLOWED",
                           "This action is only available on the hub's own dashboard, on the campus network.")
        if CARD_PATH.match(path) and isinstance(body, dict) and body.get("raw_credential"):
            raise Rejected("CLOUD_RAW_UID",
                           "Card UIDs are never sent through the cloud. Tap the card on a reader and pick it "
                           "from the list, or type the UID on the hub's own dashboard.")
        profile = await self.sb.profile(str(req.get("requested_by")))
        if not profile or not profile.get("active", True):
            raise Rejected("CLOUD_NO_PROFILE", "Your account has no dashboard role.")
        if profile.get("role") not in (Role.SUPER_ADMIN, Role.OPERATOR):
            raise Rejected("FORBIDDEN", "Your role does not allow this action")

        for attempt in range(2):
            token, csrf = await self._session_for_cloud_user(profile)
            r = await self.hub.request(method, API + path, json=body,
                                       headers={"Cookie": f"{SESSION_COOKIE}={token}; {CSRF_COOKIE}={csrf}",
                                                "x-csrf-token": csrf})
            if r.status_code == 401 and attempt == 0:
                self.sessions.pop(shadow_username(profile["email"]), None)
                continue
            break
        if r.status_code == 401:
            raise Rejected("CLOUD_USER_DISABLED",
                           "Your cloud account has been deactivated on the hub. Ask a Super Admin to re-enable "
                           f"'{shadow_username(profile['email'])}' under Administration on the hub.")
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, {"code": "HTTP_ERROR", "message": r.text[:300]}

    # ------------------------------------------------------------ hub identities
    async def _read(self, path: str) -> httpx.Response:
        for attempt in range(2):
            token, _ = await self._session(SYNC_USERNAME, Role.SUPER_ADMIN, "Cloud sync (system)")
            r = await self.hub.get(API + path, headers={"Cookie": f"{SESSION_COOKIE}={token}"})
            if r.status_code == 401 and attempt == 0:
                self.sessions.pop(SYNC_USERNAME, None)  # session expired
                continue
            return r
        return r

    async def _session_for_cloud_user(self, profile: dict[str, Any]) -> tuple[str, str]:
        return await self._session(shadow_username(profile["email"]), profile["role"],
                                   profile.get("display_name") or profile["email"])

    async def _session(self, username: str, role: str, display: str) -> tuple[str, str]:
        cached = self.sessions.get(username)
        if cached and cached[2] == role:
            return cached[0], cached[1]
        token, csrf = await run_in_threadpool(self._ensure_user_session, username, role, display)
        self.sessions[username] = (token, csrf, role)
        return token, csrf

    @staticmethod
    def _ensure_user_session(username: str, role: str, display: str) -> tuple[str, str]:
        with write_tx() as s:
            u = s.scalars(select(AdminUser).where(AdminUser.username == username)).first()
            if u is None:
                # No usable password: these accounts are only reachable through the cloud queue.
                u = AdminUser(username=username, display_name=display, role=role,
                              password_hash=security.hash_password(security.new_token(32)))
                s.add(u)
                s.flush()
                audit.record(s, SYSTEM, "ADMIN_USER_CREATED", entity_type="admin_user", entity_id=u.id,
                             after={"username": u.username, "role": u.role, "source": "cloud"})
            elif u.role != role:
                before = u.role
                u.role = role
                audit.record(s, SYSTEM, "ADMIN_USER_UPDATED", entity_type="admin_user", entity_id=u.id,
                             before={"role": before}, after={"role": role, "source": "cloud"})
            token, sess = create_admin_session(s, u)
            return token, sess.csrf_token
