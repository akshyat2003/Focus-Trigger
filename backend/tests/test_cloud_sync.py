"""Cloud copy worker (app/cloud/sync.py) against an in-memory Supabase."""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app.cloud.supabase import Supabase
from app.cloud.sync import CloudSync, write_allowed
from app.db import write_tx
from app.models import AdminUser, AuditEvent, utcnow

from .conftest import tap, wait_guard

RAW_UID = "04AABBCCDD"


class FakeSupabase:
    """Same methods as app.cloud.supabase.Supabase, kept in dicts."""

    def __init__(self) -> None:
        self.snapshots: dict[str, dict] = {}
        self.taps: dict[str, dict] = {}
        self.audits: dict[str, dict] = {}
        self.status: dict = {}
        self.requests: dict[str, dict] = {}
        self.profiles: dict[str, dict] = {}
        self.upserts: list[list[str]] = []
        self.offline = False

    def _check(self) -> None:
        if self.offline:
            raise httpx.ConnectError("offline")

    async def snapshot_hashes(self):
        self._check()
        return {k: v["hash"] for k, v in self.snapshots.items()}

    async def upsert_snapshots(self, rows):
        self._check()
        self.upserts.append([r["key"] for r in rows])
        for r in rows:
            self.snapshots[r["key"]] = json.loads(json.dumps(r))

    async def delete_snapshots(self, keys):
        for k in keys:
            self.snapshots.pop(k, None)

    async def latest_tap_seq(self):
        return max((t["commit_seq"] for t in self.taps.values()), default=None)

    async def latest_audit_at(self):
        return max((a["created_at"] for a in self.audits.values()), default=None)

    async def upsert_taps(self, rows):
        self._check()
        for r in rows:
            self.taps[r["id"]] = json.loads(json.dumps(r))

    async def upsert_audits(self, rows):
        self._check()
        for r in rows:
            self.audits[r["id"]] = json.loads(json.dumps(r))

    async def prune(self, events_before, requests_before):
        pass

    async def status_seq(self):
        return self.status.get("seq", 0)

    async def put_status(self, values):
        self._check()
        self.status.update(values)

    async def pending_requests(self, limit=20):
        self._check()
        rows = [r for r in self.requests.values() if r["status"] == "pending"]
        return sorted(rows, key=lambda r: r["created_at"])[:limit]

    async def transition_request(self, request_id, from_status, values):
        r = self.requests.get(request_id)
        if r is None or r["status"] != from_status:
            return False
        r.update(json.loads(json.dumps(values)))
        return True

    async def profile(self, user_id):
        return self.profiles.get(user_id)

    # helpers for tests
    def add_profile(self, role, email=None, active=True):
        uid = str(uuid.uuid4())
        self.profiles[uid] = {"user_id": uid, "email": email or f"{role.lower()}@campus.test", "role": role,
                              "active": active, "display_name": None}
        return uid

    def queue(self, user_id, method, path, body=None, age_seconds=0):
        rid = str(uuid.uuid4())
        self.requests[rid] = {"id": rid, "requested_by": user_id, "method": method, "path": path,
                              "body": body or {}, "status": "pending",
                              "created_at": (utcnow() - timedelta(seconds=age_seconds)).isoformat()}
        return rid


def make(env, sb=None):
    sb = sb or FakeSupabase()
    sync = CloudSync(env["client"].app, sb, hub_url="https://hub.campus.test:8443", version="test",
                     heartbeat_seconds=0)
    return sb, sync


def run(coro):
    return asyncio.run(coro)


def all_cloud_text(sb: FakeSupabase) -> str:
    return json.dumps([sb.snapshots, sb.taps, sb.audits, sb.requests])


def test_initial_sync_pushes_everything_without_card_uids(env):
    tap(env, "reader-c1")
    sb, sync = make(env)

    async def go():
        await sync.bootstrap()
        return await sync.sync_once()

    changed = run(go())
    sid = env["student_id"]
    for key in ["/overview", "/zones", "/readers", "/policies", "/students", "/config", "/users", "/backups",
                "/cards/unknown-recent", "/zones/zone-c1", "/policies/policy-classroom", f"/students/{sid}"]:
        assert key in sb.snapshots, key
    assert "events" in changed and sb.status["seq"] == 1 and sb.status["last_seen_at"]
    assert sb.snapshots["/users"]["min_role"] == "SUPER_ADMIN"
    assert sb.snapshots["/cards/unknown-recent"]["min_role"] == "OPERATOR"
    assert sb.snapshots["/students"]["data"][0]["presence"]["zone"]["id"] == "zone-c1"
    assert sb.snapshots[f"/students/{sid}"]["data"]["presence"]["zone"]["name"] == "zone-c1"
    assert len(sb.taps) == 1 and next(iter(sb.taps.values()))["student_id"] == sid
    assert any(a["action"] == "CARD_REGISTERED" for a in sb.audits.values())
    text = all_cloud_text(sb)
    assert RAW_UID not in text and "credential_ref" not in text


def test_unchanged_data_is_not_resent_and_taps_flow_incrementally(env):
    sb, sync = make(env)
    sid = env["student_id"]

    async def go():
        await sync.bootstrap()
        await sync.sync_once()
        await sync.sync_once()  # picks up the audit entry for creating the cloud-sync hub user
        sb.upserts.clear()
        quiet = await sync.sync_once(force_lists=True)
        tap(env, "reader-lib")
        sync.notify({"presence"})
        busy = await sync.sync_once()
        return quiet, busy

    quiet, busy = run(go())
    # Only the time-dependent overview/backup age may differ between passes.
    assert set(quiet) <= {"/overview", "/backups"}
    assert "events" in busy and f"/students/{sid}" in busy and "/zones/zone-lib" in busy
    assert sb.snapshots[f"/students/{sid}"]["data"]["presence"]["zone"]["id"] == "zone-lib"
    assert [t["commit_seq"] for t in sorted(sb.taps.values(), key=lambda t: t["commit_seq"])] == [1]


def test_restart_resumes_from_cloud_watermarks(env):
    tap(env, "reader-c1")
    sb, sync = make(env)
    run(sync.bootstrap())
    run(sync.sync_once())
    n_audit = len(sb.audits)
    wait_guard()
    tap(env, "reader-lib")
    _, again = make(env, sb)  # a fresh worker, as after a hub restart

    async def go():
        await again.bootstrap()
        await again.sync_once()

    run(go())
    assert sorted(t["commit_seq"] for t in sb.taps.values()) == [1, 2]
    assert len(sb.audits) >= n_audit


def test_operator_checkout_runs_as_cloud_admin_with_audit(env):
    tap(env, "reader-c1")
    sb, sync = make(env)
    op = sb.add_profile("OPERATOR", "op@campus.test")
    sid = env["student_id"]
    rid = sb.queue(op, "POST", f"/students/{sid}/checkout", {"reason": "left early"})

    async def go():
        await sync.bootstrap()
        await sync.tick()

    run(go())
    req = sb.requests[rid]
    assert req["status"] == "done" and req["status_code"] == 200, req
    assert req["result"]["presence"]["zone"] is None
    # The copy was refreshed before the result was published.
    assert sb.snapshots[f"/students/{sid}"]["data"]["presence"]["zone"] is None
    with write_tx() as s:
        u = s.scalars(select(AdminUser).where(AdminUser.username == "cloud:op@campus.test")).one()
        assert u.role == "OPERATOR"
        a = s.scalars(select(AuditEvent).where(AuditEvent.action == "MANUAL_CHECKOUT")).first() or \
            s.scalars(select(AuditEvent).where(AuditEvent.actor_name == "cloud:op@campus.test")).first()
        assert a is not None and a.actor_name == "cloud:op@campus.test" and a.reason == "left early"


@pytest.mark.parametrize("role,method,path,body,code", [
    ("VIEWER", "POST", "/students/{sid}/checkout", {"reason": "x"}, "FORBIDDEN"),
    (None, "POST", "/students/{sid}/checkout", {"reason": "x"}, "CLOUD_NO_PROFILE"),
    ("SUPER_ADMIN", "POST", "/readers", {"reader_id": "r-new"}, "CLOUD_NOT_ALLOWED"),
    ("SUPER_ADMIN", "POST", "/readers/reader-c1/rotate-secret", {}, "CLOUD_NOT_ALLOWED"),
    ("SUPER_ADMIN", "POST", "/users", {"username": "x", "password": "0123456789", "role": "VIEWER"}, "CLOUD_NOT_ALLOWED"),
    ("SUPER_ADMIN", "POST", "/students/{sid}/cards", {"raw_credential": "04FFEEDDCC"}, "CLOUD_RAW_UID"),
])
def test_rejected_requests(env, role, method, path, body, code):
    sb, sync = make(env)
    uid = sb.add_profile(role) if role else str(uuid.uuid4())
    rid = sb.queue(uid, method, path.format(sid=env["student_id"]), body)
    run(sync.bootstrap())
    run(sync.tick())
    req = sb.requests[rid]
    assert req["status"] == "rejected" and req["result"]["code"] == code, req
    assert "04FFEEDDCC" not in json.dumps(req)


def test_hub_validation_errors_come_back_verbatim(env):
    sb, sync = make(env)
    op = sb.add_profile("OPERATOR")
    rid = sb.queue(op, "POST", f"/students/{env['student_id']}/move", {"zone_id": "nope", "reason": "wrong room", "confirm": True})
    run(sync.bootstrap())
    run(sync.tick())
    req = sb.requests[rid]
    assert req["status"] == "done" and req["status_code"] == 404 and req["result"]["code"] == "ZONE_NOT_FOUND"


def test_stale_and_cancelled_requests_never_run(env):
    tap(env, "reader-c1")
    sb, sync = make(env)
    op = sb.add_profile("OPERATOR")
    sid = env["student_id"]
    old = sb.queue(op, "POST", f"/students/{sid}/checkout", {"reason": "late"}, age_seconds=600)
    cancelled = sb.queue(op, "POST", f"/students/{sid}/checkout", {"reason": "c"})
    sb.requests[cancelled]["status"] = "cancelled"
    run(sync.bootstrap())
    run(sync.tick())
    assert sb.requests[old]["status"] == "expired"
    assert sb.requests[cancelled]["status"] == "cancelled"
    assert sb.snapshots[f"/students/{sid}"]["data"]["presence"]["zone"]["id"] == "zone-c1"


def test_hub_can_cut_off_a_cloud_admin(env):
    sb, sync = make(env)
    op = sb.add_profile("OPERATOR", "op@campus.test")
    sid = env["student_id"]
    run(sync.bootstrap())
    first = sb.queue(op, "POST", f"/students/{sid}/resend-policy", {"reason": "resend"})
    run(sync.tick())
    assert sb.requests[first]["status"] == "done"
    with write_tx() as s:
        s.scalars(select(AdminUser).where(AdminUser.username == "cloud:op@campus.test")).one().active = False
    second = sb.queue(op, "POST", f"/students/{sid}/resend-policy", {"reason": "resend"})
    run(sync.tick())
    assert sb.requests[second]["status"] == "rejected"
    assert sb.requests[second]["result"]["code"] == "CLOUD_USER_DISABLED"


def test_role_change_in_cloud_applies_on_next_request(env):
    sb, sync = make(env)
    uid = sb.add_profile("OPERATOR", "op@campus.test")
    run(sync.bootstrap())
    sb.queue(uid, "POST", f"/students/{env['student_id']}/resend-policy", {"reason": "resend"})
    run(sync.tick())
    sb.profiles[uid]["role"] = "SUPER_ADMIN"
    rid = sb.queue(uid, "PATCH", "/config", {"values": {"backup_keep_days": 9}, "reason": "x"})
    run(sync.tick())
    assert sb.requests[rid]["status_code"] == 200, sb.requests[rid]
    assert sb.snapshots["/config"]["data"]["backup_keep_days"]["value"] == 9


def test_pairing_qr_points_phones_at_the_hub(env):
    sb, sync = make(env)
    op = sb.add_profile("OPERATOR")
    rid = sb.queue(op, "POST", f"/students/{env['student_id']}/pairing-token", {})
    run(sync.bootstrap())
    run(sync.tick())
    res = sb.requests[rid]["result"]
    assert res["qr_payload"]["server"] == "https://hub.campus.test:8443"


def test_offline_cloud_does_not_break_the_hub(env):
    sb, sync = make(env)
    sb.offline = True
    stop = asyncio.Event()

    async def go():
        task = asyncio.create_task(sync.run(stop))
        await asyncio.sleep(0.2)
        r = tap(env, "reader-c1")  # the hub keeps accepting taps
        sb.offline = False
        sync.wake.set()
        for _ in range(100):
            if sb.taps:
                break
            await asyncio.sleep(0.1)
            sync.wake.set()
        stop.set()
        await task
        return r

    sync.poll_seconds = 0.05
    r = run(go())
    assert r.status_code == 200 and len(sb.taps) == 1


def test_allowlist():
    assert write_allowed("POST", "/students/abc/checkout")
    assert write_allowed("DELETE", "/policies/p1/draft")
    assert not write_allowed("POST", "/auth/login")
    assert not write_allowed("POST", "/students/abc/checkout/../../users")
    assert not write_allowed("POST", "/students/../checkout")
    assert not write_allowed("PATCH", "/zones/..")
    assert not write_allowed("GET", "/overview")


def test_supabase_client_request_shapes():
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.method == "PATCH":
            return httpx.Response(200, json=[{"id": "r1"}])
        if req.method == "GET":
            return httpx.Response(200, json=[{"key": "/overview", "hash": "h"}])
        return httpx.Response(201)

    async def go():
        sb = Supabase("https://x.supabase.co/", "sb_secret_abc", http=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        await sb.upsert_snapshots([{"key": "/overview", "data": {}, "min_role": "VIEWER", "hash": "h"}])
        ok = await sb.transition_request("r1", "pending", {"status": "running"})
        hashes = await sb.snapshot_hashes()
        await sb.delete_snapshots(['/zones/a"b'])
        return ok, hashes

    ok, hashes = run(go())
    up, patch, get, delete = seen
    assert up.url.path == "/rest/v1/hub_snapshots" and up.url.params["on_conflict"] == "key"
    assert up.headers["apikey"] == "sb_secret_abc" and "authorization" not in up.headers
    assert "merge-duplicates" in up.headers["prefer"]
    assert patch.url.params["id"] == "eq.r1" and patch.url.params["status"] == "eq.pending"
    assert "return=representation" in patch.headers["prefer"]
    assert ok and hashes == {"/overview": "h"}
    assert delete.url.params["key"] == 'in.("/zones/a\\"b")'
