#!/usr/bin/env python3
"""Student-phone simulator speaking the same protocol as the Android app
(enroll -> WSS HELLO -> APPLY_POLICY -> verify signature -> POLICY_ACK).
Lets the backend and dashboard be exercised without a phone.

  python tools/sim_device.py --server https://127.0.0.1:8443 --ca backend/data/tls/ca.pem enroll ABCD-EFGH-JKLM
  python tools/sim_device.py --server https://127.0.0.1:8443 --ca backend/data/tls/ca.pem run [--blocking-off] [--fail com.whatsapp]

Needs the backend venv (websockets, cryptography).
"""
import argparse
import asyncio
import base64
import json
import ssl
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import websockets
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

INSTALLED = {"com.google.android.youtube", "com.whatsapp", "com.instagram.android", "com.android.chrome"}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical(c):
    return "\n".join(["FOCUSTAG-CMD-V1", c["command_id"], c["device_id"], str(c["sequence"]), str(c["server_epoch"]),
                      c.get("zone_id") or "", c.get("policy_id") or "",
                      "" if c.get("policy_version") is None else str(c["policy_version"]),
                      ",".join(sorted(c["desired_blocked_packages"])), c["issued_at"]])


def verify(c, pub_b64):
    pub = serialization.load_der_public_key(base64.b64decode(pub_b64))
    try:
        pub.verify(base64.b64decode(c["signature"]), canonical(c).encode(), ec.ECDSA(hashes.SHA256()))
        return True
    except Exception:
        return False


def ssl_ctx(a):
    return ssl.create_default_context(cafile=a.ca) if a.server.startswith("https") else None


def enroll(a):
    body = {"pairing_code": a.code, "model": "SimPhone", "manufacturer": "FocusTag", "android_version": "15",
            "sdk_int": 35, "app_version": "sim", "device_owner": False, "enforcement_mode": "ACCESSIBILITY",
            "enforcement_active": True}
    req = urllib.request.Request(a.server.rstrip("/") + "/api/v1/devices/enroll/claim", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, context=ssl_ctx(a)) as r:
        res = json.loads(r.read())
    state = {"device_id": res["device_id"], "token": res["device_token"], "pub": res["command_public_key"],
             "epoch": res["server_epoch"], "last_seq": 0, "blocked": []}
    Path(a.state).write_text(json.dumps(state, indent=2))
    Path(a.state).chmod(0o600)
    inv = {"packages": [{"package_name": p, "label": p.split(".")[-1].title(), "system": False, "suspendable": True}
                        for p in sorted(INSTALLED)]}
    req = urllib.request.Request(a.server.rstrip("/") + f"/api/v1/devices/{res['device_id']}/inventory",
                                 data=json.dumps(inv).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {res['device_token']}"})
    urllib.request.urlopen(req, context=ssl_ctx(a)).read()
    print(f"Enrolled as {res['student']['display_name']} device={res['device_id']} (state in {a.state})")


async def run(a):
    st = json.loads(Path(a.state).read_text())
    url = a.server.rstrip("/").replace("https://", "wss://").replace("http://", "ws://") + \
        f"/api/v1/devices/{st['device_id']}/commands"
    active = not a.blocking_off
    cap = {"enforcement_mode": "ACCESSIBILITY", "enforcement_active": active, "device_owner": False,
           "enforcement_issue": None if active else "ACCESSIBILITY_SERVICE_DISABLED"}
    backoff = 1
    while True:
        try:
            async with websockets.connect(url, additional_headers={"Authorization": f"Bearer {st['token']}"},
                                          ssl=ssl_ctx(a)) as ws:
                backoff = 1
                await ws.send(json.dumps({"type": "HELLO", "last_applied_sequence": st["last_seq"], **cap}))

                async def hb():
                    while True:
                        await asyncio.sleep(30)
                        await ws.send(json.dumps({"type": "HEARTBEAT", "last_applied_sequence": st["last_seq"], **cap}))
                task = asyncio.create_task(hb())
                async for raw in ws:
                    msg = json.loads(raw)
                    if msg["type"] != "APPLY_POLICY":
                        if msg["type"] not in ("WELCOME", "HEARTBEAT_OK"):
                            print("<-", msg)
                        continue
                    if not verify(msg, st["pub"]) or msg["device_id"] != st["device_id"]:
                        print("!! rejected command with invalid signature")
                        continue
                    if msg["sequence"] <= st["last_seq"]:
                        continue
                    desired = set(msg["desired_blocked_packages"])
                    not_inst = sorted(desired - INSTALLED)
                    failed = [{"package": p, "reason": "SUSPENSION_REJECTED"} for p in a.fail if p in desired]
                    applied = sorted((desired & INSTALLED) - {f["package"] for f in failed}) if active else []
                    status = "UNAVAILABLE" if not active else ("PARTIAL" if failed or not_inst else "APPLIED")
                    st.update(last_seq=msg["sequence"], blocked=sorted(desired))
                    Path(a.state).write_text(json.dumps(st, indent=2))
                    print(f"-> seq {msg['sequence']} zone={msg['zone_name'] or 'none'} "
                          f"block={sorted(desired) or '[]'} => {status}")
                    await ws.send(json.dumps({"type": "POLICY_ACK", "command_id": msg["command_id"],
                                              "sequence": msg["sequence"], "overall_status": status,
                                              "applied_packages": applied, "not_installed_packages": not_inst,
                                              "failed_packages": failed, "applied_at": now(), **cap}))
                task.cancel()
        except (OSError, websockets.ConnectionClosed) as e:
            print(f".. disconnected ({e}); retrying in {backoff}s (last policy stays applied)")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--server", required=True)
    p.add_argument("--ca")
    p.add_argument("--state", default="sim-device.json")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("enroll")
    e.add_argument("code")
    r = sub.add_parser("run")
    r.add_argument("--blocking-off", action="store_true", help="simulate Accessibility switched off")
    r.add_argument("--fail", action="append", default=[], help="package to report as failed")
    a = p.parse_args()
    if a.cmd == "enroll":
        enroll(a)
    else:
        try:
            asyncio.run(run(a))
        except KeyboardInterrupt:
            sys.exit(0)


if __name__ == "__main__":
    main()
