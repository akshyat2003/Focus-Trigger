"""Operator CLI: python -m app.cli <command>"""
from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

from sqlalchemy import select


def _init():
    from .db import Base, db
    if db.engine is None:
        db.init()
    Base.metadata.create_all(db.engine)
    return db


def create_admin(args: argparse.Namespace) -> None:
    from . import security
    from .db import write_tx
    from .models import AdminUser, Role
    from .services import audit
    _init()
    pw = args.password or getpass.getpass("Password (min 10 chars): ")
    if len(pw) < 10:
        sys.exit("Password must be at least 10 characters")
    with write_tx() as s:
        if s.scalars(select(AdminUser).where(AdminUser.username == args.username)).first():
            sys.exit("User exists")
        u = AdminUser(username=args.username, password_hash=security.hash_password(pw), role=args.role)
        s.add(u)
        s.flush()
        audit.record(s, audit.Actor("SYSTEM", None, "cli"), "ADMIN_USER_CREATED", entity_type="admin_user",
                     entity_id=u.id, after={"username": u.username, "role": u.role})
    print(f"Created {args.role} '{args.username}'")


def seed_demo(args: argparse.Namespace) -> None:
    """Appendix A example: Classroom 1 + Library, two readers, demo students.
    Prints reader secrets once so the simulator / ESP32 can be provisioned."""
    from . import security
    from .db import write_tx
    from .models import Reader, Zone
    from .services import audit, enrollment, policy
    _init()
    actor = audit.Actor("SYSTEM", None, "seed")
    out: dict = {"readers": {}, "students": []}
    with write_tx() as s:
        if s.scalars(select(Zone)).first():
            sys.exit("Database already has zones; seed is for empty databases only")
        defs = [
            ("policy-classroom-01", "Classroom Focus",
             [("com.google.android.youtube", "YouTube"), ("com.whatsapp", "WhatsApp"),
              ("com.instagram.android", "Instagram")]),
            ("policy-library", "Library Study", [("com.whatsapp", "WhatsApp"), ("com.instagram.android", "Instagram")]),
            ("policy-lab", "Computer Lab", [("com.instagram.android", "Instagram")]),
        ]
        for pid, name, pkgs in defs:
            policy.create_policy(s, actor, name=name, policy_id=pid,
                                 packages=[{"package_name": p, "display_name": d} for p, d in pkgs])
            policy.publish(s, actor, pid)
        zones = [("zone-classroom-01", "CLASSROOM-01", "Classroom 1", "policy-classroom-01", "reader-classroom-01"),
                 ("zone-library", "LIBRARY", "Library", "policy-library", "reader-library-01"),
                 ("zone-lab-01", "LAB-01", "Computer Lab", "policy-lab", "reader-lab-01")]
        for zid, code, name, pid, rid in zones:
            s.add(Zone(id=zid, zone_code=code, name=name, policy_id=pid))
            s.flush()
            secret = security.new_token(32)
            s.add(Reader(id=rid, zone_id=zid, label=f"{name} entry", secret_hash=security.hash_token(secret)))
            out["readers"][rid] = secret
        for i, (code, name) in enumerate([("STU-1001", "Asha Rao"), ("STU-1002", "Ben Thomas"),
                                          ("STU-1003", "Chitra Iyer")], start=1):
            st = enrollment.create_student(s, actor, code, name)
            uid = f"04A1B2C3D4E5{i:02d}"
            enrollment.register_card(s, actor, st.id, raw_credential=uid)
            out["students"].append({"id": st.id, "code": code, "name": name, "demo_card_uid": uid})
    path = Path(args.out)
    path.write_text(json.dumps(out, indent=2))
    path.chmod(0o600)
    print(f"Seeded demo data. Reader secrets + demo card UIDs written to {path} (keep private).")


def backup_now(args: argparse.Namespace) -> None:
    from .services import backup
    _init()
    print(json.dumps(backup.run_backup(), indent=2))


def restore(args: argparse.Namespace) -> None:
    from .services import backup
    print(json.dumps(backup.restore(Path(args.file)), indent=2))
    print("Restore complete. Start the service; connected phones will reconcile to the latest desired state.")


def _cloud():  # noqa: ANN202
    from .cloud.supabase import Supabase
    from .config import settings
    if not (settings.supabase_url and settings.supabase_secret_key):
        sys.exit("Set FOCUSTAG_SUPABASE_URL and FOCUSTAG_SUPABASE_SECRET_KEY "
                 "(or put the key in data/secrets/supabase_secret_key) first.")
    return Supabase(settings.supabase_url, settings.supabase_secret_key)


def cloud_user(args: argparse.Namespace) -> None:
    """Manage who may sign in to the hosted dashboard (Supabase Auth + admin_profiles)."""
    import asyncio

    async def go() -> None:
        sb = _cloud()
        try:
            if args.action == "list":
                for p in await sb.list_profiles():
                    state = "" if p.get("active", True) else "  (disabled)"
                    print(f"{p['email']:<40} {p['role']:<12}{state}")
                return
            if not args.email:
                sys.exit("email is required")
            user = await sb.find_auth_user(args.email)
            if args.action == "add":
                pw = args.password or getpass.getpass("Password for the hosted dashboard (min 10 chars): ")
                if len(pw) < 10:
                    sys.exit("Password must be at least 10 characters")
                if user is None:
                    user = await sb.create_auth_user(args.email, pw)
                else:
                    await sb.set_auth_password(user["id"], pw)
                await sb.upsert_profile({"user_id": user["id"], "email": args.email, "role": args.role,
                                         "display_name": args.name, "active": True})
                print(f"{args.email} can sign in to the hosted dashboard as {args.role}")
                return
            if user is None:
                sys.exit(f"No Supabase Auth user {args.email}")
            prof = await sb.profile(user["id"]) or {"user_id": user["id"], "email": args.email, "role": "VIEWER"}
            if args.action == "set-role":
                prof |= {"role": args.role, "active": True}
            elif args.action == "disable":
                prof |= {"active": False}
            elif args.action == "password":
                pw = args.password or getpass.getpass("New password (min 10 chars): ")
                if len(pw) < 10:
                    sys.exit("Password must be at least 10 characters")
                await sb.set_auth_password(user["id"], pw)
                print("Password changed")
                return
            await sb.upsert_profile(prof)
            print(f"{args.email}: {prof['role']}{'' if prof.get('active', True) else ' (disabled)'}")
        finally:
            await sb.aclose()

    asyncio.run(go())


def cloud_check(args: argparse.Namespace) -> None:
    import asyncio

    async def go() -> None:
        sb = _cloud()
        try:
            snaps = await sb.snapshot_hashes()
            seq = await sb.status_seq()
            print(f"Supabase reachable: {len(snaps)} snapshots, status seq {seq}, "
                  f"{len(await sb.list_profiles())} dashboard admins")
        finally:
            await sb.aclose()

    asyncio.run(go())


def pairing_check(args: argparse.Namespace) -> None:
    """Check the address pairing codes carry, the certificate and the CA, from the Pi itself."""
    import ssl
    import urllib.request

    from cryptography import x509

    from .config import settings
    from .services import reachability as r

    tls = Path(args.tls_dir) if args.tls_dir else r.tls_dir()
    ca, server = tls / "ca.pem", tls / "server.pem"
    ips = r.lan_ips()
    print(f"This machine's LAN address(es): {', '.join(ips) or 'unknown'}")
    if args.url:
        url, why = args.url.rstrip("/"), "--url"
    elif settings.hub_url_explicit:
        url, why = settings.hub_url, "FOCUSTAG_HUB_URL"
    else:
        url, why = (f"https://{ips[0]}:8443" if ips else settings.hub_url), "not set; guessed"
    print(f"Address in pairing codes:      {url}  ({why})")
    if not settings.hub_url_explicit:
        print("  Codes made from the hub's own dashboard use the address the browser opened; codes made from the")
        print(f"  hosted dashboard use {settings.hub_url}. Set FOCUSTAG_HUB_URL={url} so both match.")
    ok = True
    if not (ca.exists() and server.exists()):
        print(f"FAIL  no ca.pem/server.pem in {tls}. Create them: python tools/gen_site_ca.py --out {tls} "
              f"--ip {ips[0] if ips else '<pi-lan-ip>'}")
        sys.exit(1)
    dns, cert_ips = r.cert_names(server)
    print(f"Certificate is valid for:      {', '.join(dns + cert_ips) or 'nothing'}")
    print(f"Site CA fingerprint (SHA-256): {r.fingerprint(ca)}")
    print("  The app shows the first six bytes on its pairing screen; they must match.")
    try:
        x509.load_pem_x509_certificate(server.read_bytes()).verify_directly_issued_by(
            x509.load_pem_x509_certificate(ca.read_bytes()))
        print("OK    server.pem was issued by ca.pem")
    except Exception:  # noqa: BLE001
        ok = False
        print("FAIL  server.pem was NOT issued by ca.pem. Re-run gen_site_ca.py with the ca.pem/ca.key the app was "
              "built with in the same folder.")
    for w in r.address_warnings(url, server):
        ok = False
        print(f"FAIL  {w}")
    ctx = ssl.create_default_context(cafile=str(ca))
    try:
        # Direct connection, like a phone on the LAN: ignore any HTTP(S)_PROXY settings.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
        with opener.open(url + "/api/v1/health", timeout=5) as resp:
            print(f"OK    {url}/api/v1/health answered {resp.status} over HTTPS with this CA")
    except Exception as e:  # noqa: BLE001
        ok = False
        reason = getattr(e, "reason", e)
        print(f"FAIL  {url}/api/v1/health: {reason}")
        print("      Is HTTPS being served on that port (Caddy on :8443, or uvicorn with --ssl-*) and the hub running?")
    print("All checks passed. If a phone still fails, put it on the same Wi-Fi as the Pi (not a guest network) "
          "and open {url}/api/v1/health in its browser: a certificate warning there is expected and means the "
          "phone can reach the Pi.".format(url=url) if ok else "Fix the FAIL lines above.")
    sys.exit(0 if ok else 1)


def main() -> None:
    p = argparse.ArgumentParser(prog="focustag")
    sub = p.add_subparsers(required=True)
    a = sub.add_parser("create-admin")
    a.add_argument("username")
    a.add_argument("--role", default="SUPER_ADMIN", choices=["SUPER_ADMIN", "OPERATOR", "VIEWER"])
    a.add_argument("--password")
    a.set_defaults(fn=create_admin)
    d = sub.add_parser("seed-demo")
    d.add_argument("--out", default="data/demo-secrets.json")
    d.set_defaults(fn=seed_demo)
    b = sub.add_parser("backup")
    b.set_defaults(fn=backup_now)
    r = sub.add_parser("restore")
    r.add_argument("file")
    r.set_defaults(fn=restore)
    c = sub.add_parser("cloud-user", help="hosted dashboard sign-ins (Supabase)")
    c.add_argument("action", choices=["add", "list", "set-role", "disable", "password"])
    c.add_argument("email", nargs="?")
    c.add_argument("--role", default="VIEWER", choices=["SUPER_ADMIN", "OPERATOR", "VIEWER"])
    c.add_argument("--name", help="display name")
    c.add_argument("--password")
    c.set_defaults(fn=cloud_user)
    k = sub.add_parser("cloud-check", help="test the Supabase connection")
    k.set_defaults(fn=cloud_check)
    pc = sub.add_parser("pairing-check", help="check phones can reach and trust this hub")
    pc.add_argument("--url", help="hub address to test, e.g. https://192.168.1.20:8443")
    pc.add_argument("--tls-dir", help="folder with ca.pem and server.pem (default data/tls)")
    pc.set_defaults(fn=pairing_check)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
