"""Phase 14 automated tests: cross-object/tenant isolation and backup/restore integrity."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from app.config import settings
from app.db import db, write_tx
from app.models import Student
from app.services import backup, enrollment
from tests.conftest import ACTOR, enroll_device, tap


def test_cross_student_device_isolation(env):
    """Device A cannot read or acknowledge Device B's commands or inventory."""
    c = env["client"]
    dev_a = enroll_device(env)
    with write_tx() as s:
        st_b = enrollment.create_student(s, ACTOR, "S2", "Student Two")
        _, code_b = enrollment.create_pairing_token(s, ACTOR, st_b.id)
    r_b = c.post(
        "/api/v1/devices/enroll/claim",
        json={"pairing_code": code_b, "model": "Pixel", "enforcement_mode": "ACCESSIBILITY", "enforcement_active": True},
    )
    assert r_b.status_code == 200
    dev_b = r_b.json()

    # Device A's bearer token must be rejected when querying Device B's commands/ack/heartbeat
    h_a = {"Authorization": f"Bearer {dev_a['device_token']}"}
    assert c.get(f"/api/v1/devices/{dev_b['device_id']}/commands", headers=h_a).status_code == 401
    assert c.post(f"/api/v1/devices/{dev_b['device_id']}/ack", json={"command_id": "x", "status": "APPLIED"}, headers=h_a).status_code == 401
    assert c.post(f"/api/v1/devices/{dev_b['device_id']}/heartbeat", json={"enforcement_active": True}, headers=h_a).status_code == 401


def test_backup_integrity_and_restore_roundtrip(env, monkeypatch):
    """Backup captures state with PRAGMA integrity_check=ok and restore recovers deleted rows."""
    active_db = Path(db.engine.url.database)
    patched = SimpleNamespace(
        db_path=active_db,
        backup_dir=settings.backup_dir,
        secrets_dir=settings.secrets_dir,
        data_dir=settings.data_dir,
    )
    monkeypatch.setattr(backup, "settings", patched)

    res = tap(env, "reader-c1")
    assert res.status_code == 200

    b_info = backup.run_backup(keep=3)
    assert b_info["integrity_ok"] is True
    assert b_info["integrity"] == "ok"

    b_file = Path(settings.backup_dir) / b_info["file"]
    assert b_file.exists()

    # Mutate DB after backup (add a new student that should disappear after restore)
    with write_tx() as s:
        enrollment.create_student(s, ACTOR, "S-TEMP", "Temp Student")
        assert s.query(Student).filter_by(student_code="S-TEMP").count() == 1

    # Dispose engine handles before file replacement (matches "Service must be stopped" contract)
    db.engine.dispose()
    r_info = backup.restore(b_file)
    assert r_info["restored"] == b_file.name

    db.init(f"sqlite:///{active_db}")
    with write_tx() as s:
        assert s.query(Student).filter_by(student_code="S-TEMP").count() == 0
        assert s.query(Student).filter_by(student_code="S1").count() == 1
