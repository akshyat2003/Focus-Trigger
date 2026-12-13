"""Automated Phase 12 OWASP API security tests (auth, RBAC, CSRF, BOLA, SQLi, session revocation)."""
from __future__ import annotations

from app import security
from app.db import write_tx
from app.models import AdminUser
from tests.conftest import enroll_device


def _login(client, username: str, password: str):
    return client.post("/api/v1/admin/auth/login", json={"username": username, "password": password})


def test_unauthenticated_admin_and_device_endpoints_rejected(env):
    c = env["client"]
    assert c.get("/api/v1/admin/overview").status_code == 401
    assert c.get("/api/v1/admin/users").status_code == 401
    assert c.post("/api/v1/readers/events", json={"event_id": "evt-12345678", "credential_ref": "04AABBCCDD"}).status_code == 401
    assert c.get("/api/v1/devices/nonexistent/commands").status_code == 401


def test_rbac_viewer_cannot_mutate_or_create_users(env):
    c = env["client"]
    with write_tx() as s:
        s.add(AdminUser(username="viewer1", password_hash=security.hash_password("viewer-pass"), role="VIEWER"))

    res = _login(c, "viewer1", "viewer-pass")
    assert res.status_code == 200
    csrf = res.json()["csrf_token"]

    assert c.get("/api/v1/admin/overview").status_code == 200
    assert c.get("/api/v1/admin/users").status_code == 403
    assert c.post(
        "/api/v1/admin/students/fake-id/checkout",
        json={"reason": "test"},
        headers={"X-CSRF-Token": csrf},
    ).status_code == 403


def test_csrf_enforced_on_mutations_and_session_revoked_on_logout(env):
    c = env["client"]
    res = _login(c, "admin", "correct-horse")
    assert res.status_code == 200
    csrf = res.json()["csrf_token"]

    # Mutating without CSRF header must fail with 403
    no_csrf = c.post("/api/v1/admin/backups/run")
    assert no_csrf.status_code == 403
    assert no_csrf.json()["code"] == "CSRF_FAILED"

    # Logout revokes the session token immediately
    out = c.post("/api/v1/admin/auth/logout", headers={"X-CSRF-Token": csrf})
    assert out.status_code == 200
    assert c.get("/api/v1/admin/auth/me").status_code == 401


def test_bola_cross_device_and_cross_reader_impersonation_blocked(env):
    c = env["client"]
    dev = enroll_device(env)
    dev_id, dev_token = dev["device_id"], dev["device_token"]

    # Device cannot read another device's commands
    r_dev = c.get(f"/api/v1/devices/{dev_id}-other/commands", headers={"Authorization": f"Bearer {dev_token}"})
    assert r_dev.status_code == 401

    # Reader-c1 credential cannot impersonate reader-lib
    r_reader = c.post(
        "/api/v1/readers/reader-lib/tap",
        json={"event_id": "evt-bola-0001", "credential_ref": "04AABBCCDD"},
        headers={"Authorization": f"Bearer {env['secrets']['reader-c1']}", "X-Reader-Id": "reader-c1"},
    )
    assert r_reader.status_code == 403
    assert r_reader.json()["code"] == "READER_ID_MISMATCH"


def test_sqli_payloads_safely_rejected_without_error_leakage(env):
    c = env["client"]
    sqli_login = _login(c, "admin' OR '1'='1", "' OR 1=1 --")
    assert sqli_login.status_code == 401
    assert sqli_login.json()["code"] == "LOGIN_FAILED"

    res = _login(c, "admin", "correct-horse")
    assert res.status_code == 200
    events = c.get("/api/v1/admin/events", params={"q": "'; DROP TABLE tap_events; --"})
    assert events.status_code == 200
    assert "items" in events.json()


def test_login_rate_limiting_blocks_bruteforce(env):
    from app.api.admin import clear_login_rate_limits

    clear_login_rate_limits()
    c = env["client"]
    for _ in range(10):
        r = _login(c, "brute-user", "wrong-pass")
        assert r.status_code == 401
    blocked = _login(c, "brute-user", "wrong-pass")
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "RATE_LIMITED"
    assert blocked.headers.get("Retry-After") == "60"
    clear_login_rate_limits()


def test_argon2id_hashing_and_transparent_scrypt_upgrade(env):
    import hashlib
    import os

    h = security.hash_password("strong-pass")
    assert h.startswith("$argon2id$")
    assert security.verify_password("strong-pass", h)
    assert not security.verify_password("wrong-pass", h)
    assert not security.needs_rehash(h)

    # Legacy scrypt hash still verifies and upgrades to Argon2id on login
    salt = os.urandom(16)
    dk = hashlib.scrypt(b"legacy-pass", salt=salt, n=16384, r=8, p=1, dklen=32)
    legacy_hash = f"scrypt$16384$8$1${salt.hex()}${dk.hex()}"
    with write_tx() as s:
        s.add(AdminUser(username="legacy-admin", password_hash=legacy_hash, role="OPERATOR"))

    res = _login(env["client"], "legacy-admin", "legacy-pass")
    assert res.status_code == 200
    with write_tx() as s:
        u = s.query(AdminUser).filter_by(username="legacy-admin").one()
        assert u.password_hash.startswith("$argon2id$")
