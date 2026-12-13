# FocusTag admin dashboard

React 19 + Vite + TypeScript. It is a static SPA that the Pi hub serves from the
same origin, so it works on an offline campus LAN: no CDN, fonts, analytics or
external QR service. Enrollment QR codes are generated in the browser.

## Build and serve from the hub

```bash
cd dashboard
npm ci
npm run build          # typecheck + vite build -> dashboard/dist
```

The backend serves `dashboard/dist` at `/` (override the path with
`FOCUSTAG_DASHBOARD_DIST`). Unknown non-API paths fall back to `index.html`.

## Development

```bash
# terminal 1: hub over plain HTTP (dev only: cookies are not marked Secure)
cd backend
FOCUSTAG_COOKIE_SECURE=0 .venv/bin/uvicorn app.main:app --port 8000
# terminal 2: Vite dev server, proxies /api (including the live WebSocket) to the hub
cd dashboard
npm run dev            # http://localhost:5173
# FOCUSTAG_API=https://127.0.0.1:8443 npm run dev   to target a TLS hub instead
```

## How it talks to the hub

- **Auth:** the `ft_session` cookie (httponly), plus the `ft_csrf` cookie echoed as
  `X-CSRF-Token` on every write. A 401 anywhere returns to the sign-in screen.
- **Roles:** Viewer is read only. Operator adds students, enrollment, zones,
  policies and manual corrections. Super admin also gets readers, users,
  configuration, backups and audit export. The hub enforces the same rules; the
  UI only hides what the role cannot do.
- **Live updates:** `WS /api/v1/admin/live` pushes `{"type":"changed","topics":[...]}`.
  Each topic invalidates the matching queries (`src/live.ts`), so a tap shows up
  in well under a second. If the socket drops, the dashboard refetches every 5 s
  and shows "Polling" in the sidebar.

## Pages (PRD §12)

| Page | What it does |
|---|---|
| Overview | KPIs, reader and backup alerts, zone occupancy, enforcement exceptions |
| Live zones | Occupancy per zone; zone detail lists students with last tap, freshness, phone, enforcement and the manual actions |
| Students | Search and filter; student detail with presence, cards, phone, taps, zone history, policy commands and audit |
| Enrollment | Create or pick a student, register a card from a live unknown-card tap (or a typed UID), show the pairing QR and code, then verify the phone paired and can block |
| Readers | Health (online means a heartbeat in the last 90 s), NFC status, clock skew; register, assign, rotate secret (shown once), revoke |
| Zones | Create and edit, assign a policy (people already in the zone get it at once), activate or deactivate |
| Policies | Draft editor using the app catalogue reported by enrolled phones (protected apps locked), publish with a reason, version history |
| Event log | Tap and audit logs with filters and paging; before/after view for audit entries |
| Administration | Users and roles, configuration (freshness, timeouts, retention, protected apps), backups, audit CSV export |

Every manual correction (checkout, move, resend, revoke) asks for a reason that
goes into the audit log. A move also needs an explicit confirmation. Revoking a
phone warns that an offline phone may not receive the release.

## Smoke test

This build was checked with headless Chromium against a seeded hub and
`tools/sim_reader.py` / `tools/sim_device.py`. The run covered:

- sign in and live socket;
- a reader tap reaching Live zones in about 330 ms with no reload;
- every page loading without console errors;
- manual checkout;
- creating and publishing a policy;
- full enrollment: new student, card from a tap, QR, simulated phone pairing, verify, then a tap showing enforcement Applied;
- sign out.

## Hosted copy (Vercel + Supabase)

`https://admin.focustriggerautomation.com` runs the same app in **cloud mode**. It never
talks to the hub directly, and the hub is never exposed to the internet:

```
 campus network                          internet
 ┌──────────────┐  pushes copy  ┌──────────┐  reads (RLS)   ┌──────────────────┐
 │ Pi hub       │ ────────────▶ │ Supabase │ ◀───────────── │ hosted dashboard │
 │ (truth,      │ ◀──────────── │          │ ─────────────▶ │ (Vercel)         │
 │  offline-ok) │  pulls queued │          │  queues writes │                  │
 └──────────────┘    writes     └──────────┘                └──────────────────┘
```

* **Reads** come from the copy the hub pushes (`backend/app/cloud/sync.py`): each admin API
  read is stored under its path (`/overview`, `/students/<id>`, …), and taps and audit
  entries go to their own tables for the event log. Card UIDs never leave the hub.
* **Writes** (check-out, publish a policy, …) are inserted into `hub_requests`. The hub picks
  them up within a couple of seconds and runs them through its own API as the admin
  `cloud:<email>`, so validation, roles and the audit trail are the same as on campus. If
  the hub doesn't pick a write up within 20 s, the dashboard withdraws it and says nothing
  changed, so it can't run hours later by surprise.
* **Live updates**: the hub bumps the `hub_status` row with the keys it changed and the
  dashboard follows it over Supabase Realtime (5 s polling if Realtime is down). When the hub
  has been silent for 90 s a banner says the data is the last copy it sent.
* **Sign-in** is Supabase Auth (email + password). Access is decided by `admin_profiles`
  and row level security (`supabase/migrations`), not by the browser.
* **Not available in the cloud**: registering a reader or rotating its secret (the response
  carries the secret), typing a card UID, and managing the hub's own admin accounts. Do
  those on the hub's dashboard on campus.

Cloud mode is switched on by two build-time variables, set in the Vercel project. The hub's
own build leaves them unset and keeps talking to `/api` as before:

```
VITE_SUPABASE_URL=https://qsvdnljgvxfzyqsdnind.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=sb_publishable_…   # public by design; RLS protects the data
```

`vercel.json` builds it with Vite and sends every path to `index.html`. Hub-side setup is
in the root README under "Hosted dashboard (Supabase)".
