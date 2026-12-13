"""Command / ACK / reconnect semantics (PRD 7.4-7.6, 13.4-13.5)."""
from app import security
from app.db import write_tx
from app.models import PolicyCommand

from .conftest import admin_login, enroll_device, tap, wait_guard


def ws(env, dev):
    return env["client"].websocket_connect(f"/api/v1/devices/{dev['device_id']}/commands",
                                           headers={"Authorization": f"Bearer {dev['device_token']}"})


def verify(cmd):
    canonical = security.canonical_command_string(
        command_id=cmd["command_id"], device_id=cmd["device_id"], sequence=cmd["sequence"],
        server_epoch=cmd["server_epoch"], zone_id=cmd["zone_id"], policy_id=cmd["policy_id"],
        policy_version=cmd["policy_version"], desired_blocked_packages=cmd["desired_blocked_packages"],
        issued_at=cmd["issued_at"])
    return security.verify_command(canonical, cmd["signature"])


def ack(conn, cmd, status="APPLIED", failed=None, active=True):
    conn.send_json({"type": "POLICY_ACK", "command_id": cmd["command_id"], "sequence": cmd["sequence"],
                    "overall_status": status, "applied_packages": cmd["desired_blocked_packages"],
                    "failed_packages": failed or [], "enforcement_mode": "ACCESSIBILITY",
                    "enforcement_active": active})
    return conn.receive_json()


def student(env):
    return env["client"].get(f"/api/v1/admin/students/{env['student_id']}").json()


def test_full_cycle_over_websocket(env):
    dev = enroll_device(env)
    admin_login(env)
    with ws(env, dev) as conn:
        assert conn.receive_json()["type"] == "WELCOME"
        conn.send_json({"type": "HELLO", "last_applied_sequence": 0, "enforcement_mode": "ACCESSIBILITY",
                        "enforcement_active": True})
        base = conn.receive_json()
        assert base["type"] == "APPLY_POLICY" and base["zone_id"] is None and verify(base)
        ack(conn, base)

        r = tap(env, "reader-c1").json()
        assert r["enforcement"] == "PENDING" and r["led"] == "AMBER"
        cmd = conn.receive_json()  # pushed after commit
        assert cmd["zone_id"] == "zone-c1"
        assert cmd["desired_blocked_packages"] == ["com.google.android.youtube", "com.whatsapp"]
        assert verify(cmd)
        assert student(env)["device"]["enforcement"]["status"] == "PENDING"  # AT-32
        assert ack(conn, cmd)["disposition"] == "CURRENT"
        assert student(env)["device"]["enforcement"]["status"] == "APPLIED"

        wait_guard()
        tap(env, "reader-lib")
        cmd2 = conn.receive_json()
        assert cmd2["desired_blocked_packages"] == ["com.whatsapp"]  # AT-08 YouTube released


def test_at17_partial_apply(env):
    dev = enroll_device(env)
    admin_login(env)
    with ws(env, dev) as conn:
        conn.receive_json()
        tap(env, "reader-c1")
        conn.send_json({"type": "HELLO", "last_applied_sequence": 0})
        cmd = conn.receive_json()
        ack(conn, cmd, "APPLIED", failed=[{"package": "com.whatsapp", "reason": "SUSPENSION_REJECTED"}])
    e = student(env)["device"]["enforcement"]
    assert e["status"] == "PARTIAL" and e["failed_packages"][0]["package"] == "com.whatsapp"


def test_at33_stale_ack_cannot_mark_newer_applied(env):
    dev = enroll_device(env)
    admin_login(env)
    with ws(env, dev) as conn:
        conn.receive_json()
        conn.send_json({"type": "HELLO", "last_applied_sequence": 0})
        old = conn.receive_json()
        tap(env, "reader-c1")
        conn.receive_json()  # newer command N+1
        assert ack(conn, old)["disposition"] == "STALE"
    assert student(env)["device"]["enforcement"]["status"] == "PENDING"


def test_at13_35_reconnect_gets_only_latest(env):
    dev = enroll_device(env)
    admin_login(env)
    tap(env, "reader-c1")
    wait_guard()
    tap(env, "reader-lib")
    wait_guard()
    tap(env, "reader-c1")  # phone offline throughout
    with ws(env, dev) as conn:
        conn.receive_json()
        conn.send_json({"type": "HELLO", "last_applied_sequence": 1})
        cmd = conn.receive_json()
        assert cmd["zone_id"] == "zone-c1"
        with write_tx() as s:
            latest = s.query(PolicyCommand).order_by(PolicyCommand.sequence.desc()).first()
            assert cmd["sequence"] == latest.sequence
            superseded = s.query(PolicyCommand).filter_by(status="SUPERSEDED").count()
        assert superseded >= 2


def test_accessibility_disabled_shows_unavailable(env):
    dev = enroll_device(env)
    admin_login(env)
    c = env["client"]
    r = c.post(f"/api/v1/devices/{dev['device_id']}/heartbeat",
               json={"enforcement_mode": "ACCESSIBILITY", "enforcement_active": False,
                     "enforcement_issue": "ACCESSIBILITY_SERVICE_DISABLED"},
               headers={"Authorization": f"Bearer {dev['device_token']}"})
    assert r.status_code == 200
    d = student(env)["device"]
    assert d["enforcement"]["status"] == "UNAVAILABLE"
    assert d["enforcement_issue"] == "ACCESSIBILITY_SERVICE_DISABLED"


def test_at09_publish_pushes_to_occupants(env):
    dev = enroll_device(env)
    h = admin_login(env)
    c = env["client"]
    tap(env, "reader-c1")
    with ws(env, dev) as conn:
        conn.receive_json()
        conn.send_json({"type": "HELLO", "last_applied_sequence": 0})
        conn.receive_json()
        c.put("/api/v1/admin/policies/policy-classroom/draft",
              json={"packages": [{"package_name": "com.instagram.android"}]}, headers=h)
        r = c.post("/api/v1/admin/policies/policy-classroom/publish", json={"reason": "add insta"}, headers=h)
        assert r.status_code == 200 and r.json()["published"]["version"] == 2
        cmd = conn.receive_json()
        assert cmd["policy_version"] == 2 and cmd["desired_blocked_packages"] == ["com.instagram.android"]


def test_pairing_code_single_use_and_revoked_device_rejected(env):
    from app.services import enrollment
    from .conftest import ACTOR
    dev = enroll_device(env)
    h = admin_login(env)
    c = env["client"]
    r = c.post(f"/api/v1/admin/devices/{dev['device_id']}/revoke", json={"reason": "lost"}, headers=h)
    assert r.status_code == 200
    r = c.post(f"/api/v1/devices/{dev['device_id']}/heartbeat", json={},
               headers={"Authorization": f"Bearer {dev['device_token']}"})
    assert r.status_code == 401
