"""Software-verifiable acceptance tests (PRD 17). Hardware/phone ATs still need
the real reader and certified Android build."""
from datetime import timedelta

from app import security
from app.db import write_tx
from app.models import PolicyCommand, PresenceSession, TapEvent, utcnow
from app.services import presence

from .conftest import admin_login, enroll_device, tap, wait_guard


def open_sessions(sid):
    with write_tx() as s:
        return s.query(PresenceSession).filter_by(student_id=sid, ended_at=None).all()


def test_at05_06_07_checkin_checkout_transfer(env):
    sid = env["student_id"]
    r = tap(env, "reader-c1").json()
    assert (r["result"], r["transition"], r["zone"]["id"]) == ("ACCEPTED", "CHECK_IN", "zone-c1")
    assert [x.zone_id for x in open_sessions(sid)] == ["zone-c1"]
    wait_guard()
    r = tap(env, "reader-lib").json()
    assert r["transition"] == "TRANSFER"
    sess = open_sessions(sid)
    assert len(sess) == 1 and sess[0].zone_id == "zone-lib"
    wait_guard()
    r = tap(env, "reader-lib").json()
    assert r["transition"] == "CHECK_OUT"
    assert open_sessions(sid) == []


def test_at10_same_event_id_is_idempotent(env):
    r1 = tap(env, "reader-c1", event_id="evt-fixed-0001").json()
    r2 = tap(env, "reader-c1", event_id="evt-fixed-0001").json()
    assert r1["transition"] == "CHECK_IN"
    assert r2["result"] == "DUPLICATE" and r2["original_transition"] == "CHECK_IN"
    assert len(open_sessions(env["student_id"])) == 1


def test_duplicate_guard_blocks_quick_repeat(env):
    tap(env, "reader-c1")
    r = tap(env, "reader-c1").json()  # within 3 s, new event_id
    assert r["result"] == "DUPLICATE"
    assert len(open_sessions(env["student_id"])) == 1  # did not check out


def test_at04_unknown_card_and_at22_revoked(env):
    r = tap(env, "reader-c1", uid="DEADBEEF").json()
    assert r["transition"] == "REJECTED_UNKNOWN_CARD"
    h = admin_login(env)
    detail = env["client"].get(f"/api/v1/admin/students/{env['student_id']}").json()
    card_id = detail["cards"][0]["id"]
    assert env["client"].post(f"/api/v1/admin/cards/{card_id}/revoke", json={"reason": "lost"}, headers=h).status_code == 200
    r = tap(env, "reader-c1").json()
    assert r["result"] == "REJECTED" and r["reason"] == "CARD_REVOKED"
    assert open_sessions(env["student_id"]) == []


def test_at11_offline_replay_is_audit_only(env):
    r = tap(env, "reader-c1", offline_queued=True).json()
    assert r["result"] == "OFFLINE_REPLAY_AUDIT_ONLY" and r["led"] == "RED"
    old = (utcnow() - timedelta(minutes=11)).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = tap(env, "reader-c1", reader_time=old).json()
    assert r["result"] == "OFFLINE_REPLAY_AUDIT_ONLY"
    assert open_sessions(env["student_id"]) == []
    with write_tx() as s:
        assert s.query(PolicyCommand).count() == 0


def test_at23_reader_spoof_rejected(env):
    c = env["client"]
    r = c.post("/api/v1/readers/events", json={"event_id": "x" * 10, "credential_ref": "04AABBCCDD"},
               headers={"Authorization": "Bearer wrong", "X-Reader-Id": "reader-c1"})
    assert r.status_code == 401
    # Valid credential but claims another reader identity.
    r = c.post("/api/v1/readers/reader-lib/tap", json={"event_id": "y" * 10, "credential_ref": "04AABBCCDD"},
               headers={"Authorization": f"Bearer {env['secrets']['reader-c1']}", "X-Reader-Id": "reader-c1"})
    assert r.status_code == 403
    assert open_sessions(env["student_id"]) == []


def test_raw_uid_never_stored(env):
    tap(env, "reader-c1", uid="04AABBCCDD")
    with write_tx() as s:
        refs = [e.credential_ref for e in s.query(TapEvent).all()]
    assert refs and all("04AABBCCDD" not in (r or "") for r in refs)
    assert refs[0] == security.credential_ref_for("04:aa:bb:cc:dd")


def test_at21_27_expiry(env):
    tap(env, "reader-c1")
    with write_tx() as s:
        sess = s.query(PresenceSession).filter_by(ended_at=None).one()
        sess.last_tap_at = utcnow() - timedelta(hours=13)
    with write_tx() as s:
        assert presence.expire_sessions(s) == 1
    with write_tx() as s:
        assert presence.expire_sessions(s) == 0  # idempotent
        closed = s.query(PresenceSession).one()
        assert closed.end_reason == "AUTO_EXPIRY"


def test_at20_manual_checkout_requires_reason_and_audits(env):
    h = admin_login(env)
    c, sid = env["client"], env["student_id"]
    tap(env, "reader-c1")
    assert c.post(f"/api/v1/admin/students/{sid}/checkout", json={"reason": ""}, headers=h).status_code == 400
    r = c.post(f"/api/v1/admin/students/{sid}/checkout", json={"reason": "left early"}, headers=h)
    assert r.status_code == 200 and r.json()["presence"]["zone"] is None
    audit = c.get(f"/api/v1/admin/events?kind=audit&action=MANUAL_CHECKOUT").json()["items"]
    assert audit[0]["actor_name"] == "admin" and audit[0]["reason"] == "left early"


def test_csrf_and_roles(env):
    c, sid = env["client"], env["student_id"]
    admin_login(env)
    r = c.post(f"/api/v1/admin/students/{sid}/checkout", json={"reason": "x" * 5})  # no CSRF header
    assert r.status_code == 403


def test_at16_protected_package_rejected(env):
    h = admin_login(env)
    r = env["client"].put("/api/v1/admin/policies/policy-library/draft",
                          json={"packages": [{"package_name": "com.android.systemui"}]}, headers=h)
    assert r.status_code == 400 and r.json()["code"] == "PROTECTED_PACKAGE"


def test_at30_same_student_near_simultaneous(env):
    import threading
    results = []

    def go(reader):
        results.append(tap(env, reader).json()["transition"])

    ts = [threading.Thread(target=go, args=(r,)) for r in ("reader-c1", "reader-lib")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(results) == ["CHECK_IN", "TRANSFER"]
    assert len(open_sessions(env["student_id"])) == 1
