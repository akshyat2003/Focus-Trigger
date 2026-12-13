#!/usr/bin/env python3
"""ESP32 reader simulator: sends heartbeats and card taps like the firmware
will (PRD 9.3/9.4), including retries with the same event_id.

  python tools/sim_reader.py --server https://127.0.0.1:8443 --ca backend/data/tls/ca.pem \
      --reader reader-classroom-01 --secret <secret> tap 04A1B2C3D4E501
"""
import argparse
import json
import ssl
import time
import urllib.request
import uuid
from datetime import datetime, timezone

COUNTER = int(time.time()) % 100000
BOOT_ID = uuid.uuid4().hex[:12]


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def call(a, path, body):
    ctx = ssl.create_default_context(cafile=a.ca) if a.server.startswith("https") else None
    req = urllib.request.Request(a.server.rstrip("/") + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Reader-Id": a.reader,
                                          "Authorization": f"Bearer {a.secret}"})
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def tap(a, uid, offline=False, event_id=None):
    global COUNTER
    COUNTER += 1
    body = {"event_id": event_id or str(uuid.uuid4()), "reader_id": a.reader, "credential_ref": uid,
            "reader_time": now(), "firmware_version": "sim-1.0.0", "counter": COUNTER, "boot_id": BOOT_ID,
            "offline_queued": offline}
    code, res = call(a, "/api/v1/readers/events", body)
    led = res.get("led", "RED")
    print(f"[{led:7}] HTTP {code} {res.get('result')} {res.get('transition')} "
          f"zone={(res.get('zone') or {}).get('name')} {res.get('message') or res.get('reason') or ''}")
    return body["event_id"], res


def heartbeat(a):
    return call(a, "/api/v1/readers/heartbeat", {"reader_id": a.reader, "firmware_version": "sim-1.0.0",
                                                 "reader_time": now(), "uptime_s": int(time.monotonic()),
                                                 "rssi": -55, "nfc_ok": True, "queue_depth": 0, "boot_id": BOOT_ID})


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--server", required=True)
    p.add_argument("--ca")
    p.add_argument("--reader", required=True)
    p.add_argument("--secret", required=True)
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tap")
    t.add_argument("uid")
    t.add_argument("--offline", action="store_true", help="mark as replayed from offline queue")
    t.add_argument("--retry", action="store_true", help="resend the same event_id (network retry)")
    sub.add_parser("heartbeat")
    sub.add_parser("run", help="heartbeat every 30 s; type a card UID + Enter to tap")
    a = p.parse_args()
    if a.cmd == "heartbeat":
        print(heartbeat(a))
    elif a.cmd == "tap":
        heartbeat(a)
        eid, _ = tap(a, a.uid, offline=a.offline)
        if a.retry:
            tap(a, a.uid, event_id=eid)
    else:
        import threading
        def hb():
            while True:
                heartbeat(a)
                time.sleep(30)
        threading.Thread(target=hb, daemon=True).start()
        print("Reader online. Enter a card UID to tap (Ctrl+C to quit).")
        while True:
            uid = input("> ").strip()
            if uid:
                tap(a, uid)


if __name__ == "__main__":
    main()
