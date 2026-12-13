"""SQLite-consistent backups and restore (PRD 10.5, 15.5)."""
from __future__ import annotations

import os
import shutil
import sqlite3
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import settings


def _backup_files(backup_dir: Path) -> list[Path]:
    if not backup_dir.exists():
        return []
    return sorted(backup_dir.glob("focustag-*.db"), reverse=True)


def integrity_ok(db_file: Path) -> tuple[bool, str]:
    con = sqlite3.connect(str(db_file))
    try:
        res = con.execute("PRAGMA integrity_check").fetchone()[0]
        fk = con.execute("PRAGMA foreign_key_check").fetchall()
        ok = res == "ok" and not fk
        return ok, res if not fk else f"{res}; {len(fk)} foreign key violations"
    finally:
        con.close()


def run_backup(keep: int = 7) -> dict[str, Any]:
    bdir = settings.backup_dir
    bdir.mkdir(parents=True, exist_ok=True)
    os.chmod(bdir, 0o700)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = bdir / f"focustag-{stamp}.db"
    src = sqlite3.connect(str(settings.db_path))
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)  # online, transactionally consistent copy
    finally:
        dst.close()
        src.close()
    os.chmod(target, 0o600)
    # Secrets (credential pepper, command signing key) are required to resolve
    # enrolled cards and keep phones trusting the Pi after restore. They are
    # stored beside the DB copy with owner-only permissions; the backup target
    # itself must be a protected/encrypted volume (PRD 15.5).
    sec = bdir / f"focustag-{stamp}.secrets.tar"
    with tarfile.open(sec, "w") as tf:
        tf.add(settings.secrets_dir, arcname="secrets")
    os.chmod(sec, 0o600)
    ok, detail = integrity_ok(target)
    files = _backup_files(bdir)
    for old in files[keep:]:
        old.unlink(missing_ok=True)
        Path(str(old).replace(".db", ".secrets.tar")).unlink(missing_ok=True)
    return {"file": target.name, "integrity_ok": ok, "integrity": detail, "created_at": stamp}


def status() -> dict[str, Any]:
    files = _backup_files(settings.backup_dir)
    if not files:
        return {"count": 0, "last_backup_at": None, "age_hours": None, "alert": True, "files": []}
    last = files[0]
    mtime = datetime.fromtimestamp(last.stat().st_mtime, tz=timezone.utc)
    age_h = (datetime.now(timezone.utc) - mtime).total_seconds() / 3600
    return {
        "count": len(files),
        "last_backup_at": mtime.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "age_hours": round(age_h, 2),
        "alert": age_h > 26,  # PRD 10.5: alert if last success older than 26h
        "files": [{"name": f.name, "size": f.stat().st_size} for f in files],
        "target": str(settings.backup_dir),
    }


def restore(backup_file: Path) -> dict[str, Any]:
    """Restore onto this node. Service must be stopped. Bumps server_epoch so
    every phone performs a full state reconcile on reconnect."""
    ok, detail = integrity_ok(backup_file)
    if not ok:
        raise RuntimeError(f"Backup failed integrity check: {detail}")
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        Path(str(settings.db_path) + suffix).unlink(missing_ok=True)
    shutil.copy2(backup_file, settings.db_path)
    sec = Path(str(backup_file).replace(".db", ".secrets.tar"))
    if sec.exists():
        with tarfile.open(sec) as tf:
            tf.extractall(settings.data_dir, filter="data")
    con = sqlite3.connect(str(settings.db_path))
    try:
        row = con.execute("SELECT value, version FROM system_config WHERE key='server_epoch'").fetchone()
        epoch = (int(row[0]) if row else 1) + 1
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")
        if row:
            con.execute("UPDATE system_config SET value=?, version=version+1, updated_at=? WHERE key='server_epoch'",
                        (str(epoch), now))
        else:
            con.execute("INSERT INTO system_config(key, value, version, updated_at) VALUES('server_epoch', ?, 1, ?)",
                        (str(epoch), now))
        con.execute(
            "INSERT INTO audit_events(id, actor_type, actor_name, action, after_json, reason, created_at) "
            "VALUES(lower(hex(randomblob(16))), 'SYSTEM', 'restore', 'DATABASE_RESTORED', ?, 'RESTORE', ?)",
            (f'{{"backup": "{backup_file.name}", "server_epoch": {epoch}}}', now),
        )
        con.commit()
    finally:
        con.close()
    return {"restored": backup_file.name, "server_epoch": epoch}
