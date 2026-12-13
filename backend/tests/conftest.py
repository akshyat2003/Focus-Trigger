import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="focustag-test-")
os.environ["FOCUSTAG_DATA_DIR"] = _tmp
os.environ["FOCUSTAG_JOBS"] = "0"
os.environ["FOCUSTAG_COOKIE_SECURE"] = "0"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import security  # noqa: E402
from app.db import write_tx  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import AdminUser, Reader, Zone  # noqa: E402
from app.services import audit, enrollment, policy  # noqa: E402

ACTOR = audit.Actor("SYSTEM", None, "test")


@pytest.fixture()
def env(tmp_path):
    app = create_app(db_url=f"sqlite:///{tmp_path}/t.db", run_jobs=False)
    with TestClient(app) as client:
        secrets = {}
        with write_tx() as s:
            for pid, pkgs in [("policy-classroom", ["com.google.android.youtube", "com.whatsapp"]),
                              ("policy-library", ["com.whatsapp"])]:
                policy.create_policy(s, ACTOR, name=pid, policy_id=pid, packages=pkgs)
                policy.publish(s, ACTOR, pid)
            for zid, pid, rid in [("zone-c1", "policy-classroom", "reader-c1"), ("zone-lib", "policy-library", "reader-lib")]:
                s.add(Zone(id=zid, zone_code=zid.upper(), name=zid, policy_id=pid))
                s.flush()
                secrets[rid] = security.new_token()
                s.add(Reader(id=rid, zone_id=zid, secret_hash=security.hash_token(secrets[rid])))
            st = enrollment.create_student(s, ACTOR, "S1", "Student One")
            enrollment.register_card(s, ACTOR, st.id, raw_credential="04AABBCCDD")
            s.add(AdminUser(username="admin", password_hash=security.hash_password("correct-horse"), role="SUPER_ADMIN"))
            sid = st.id
        yield {"client": client, "secrets": secrets, "student_id": sid}


def tap(env, reader, uid="04AABBCCDD", event_id=None, **extra):
    import uuid
    body = {"event_id": event_id or str(uuid.uuid4()), "credential_ref": uid, **extra}
    return env["client"].post("/api/v1/readers/events", json=body,
                              headers={"Authorization": f"Bearer {env['secrets'][reader]}", "X-Reader-Id": reader})


def wait_guard(monkeypatch=None):
    """Move the duplicate guard out of the way by back-dating accepted events."""
    from datetime import timedelta
    from app.models import TapEvent
    with write_tx() as s:
        for e in s.query(TapEvent).all():
            e.received_at = e.received_at - timedelta(seconds=10)


def enroll_device(env, mode="ACCESSIBILITY"):
    with write_tx() as s:
        _, code = enrollment.create_pairing_token(s, ACTOR, env["student_id"])
    r = env["client"].post("/api/v1/devices/enroll/claim", json={
        "pairing_code": code, "model": "Pixel", "enforcement_mode": mode, "enforcement_active": True,
        "device_owner": mode == "DEVICE_OWNER"})
    assert r.status_code == 200, r.text
    return r.json()


def admin_login(env):
    c = env["client"]
    r = c.post("/api/v1/admin/auth/login", json={"username": "admin", "password": "correct-horse"})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf_token"]}
