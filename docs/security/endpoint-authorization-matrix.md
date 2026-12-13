# FocusTag Phase 12 — Endpoint Authorization Matrix

**Authentication Mechanisms:**
- **Public:** No credential required.
- **Reader Auth (`reader_auth`):** `Authorization: Bearer <reader_secret>` + `X-Reader-Id: <reader_id>` + `_check_identity` (`body.reader_id` / path `reader_id` must match credential).
- **Device Auth (`device_auth`):** `Authorization: Bearer <device_token>` (`dev.id == path device_id`, `DeviceStatus.ACTIVE`).
- **Admin Cookie + CSRF (`admin_auth`):** `ft_session` (`HttpOnly`, `SameSite=Strict`) + `X-CSRF-Token` on all mutating methods (`POST`, `PUT`, `PATCH`, `DELETE`).
- **Roles:** `VIEWER` < `OPERATOR` < `SUPER_ADMIN` (`any_admin` = all 3; `operator` = `OPERATOR` + `SUPER_ADMIN`; `super_admin` = `SUPER_ADMIN` only).

---

## 1. Core & Reader Endpoints (`/api/v1/readers/*`)

| Method | Path | Auth Dependency | Allowed Roles / Identities | CSRF Required |
|---|---|---|---|---|
| `GET` | `/api/v1/health` | Public | Any LAN/domain client | No |
| `POST` | `/api/v1/readers/events` | `reader_auth` | Active `Reader` matching `X-Reader-Id` | No (Bearer) |
| `POST` | `/api/v1/readers/{reader_id}/tap` | `reader_auth` | Active `Reader` (`reader.id == reader_id`) | No (Bearer) |
| `POST` | `/api/v1/readers/heartbeat` | `reader_auth` | Active `Reader` matching `X-Reader-Id` | No (Bearer) |
| `POST` | `/api/v1/readers/{reader_id}/heartbeat` | `reader_auth` | Active `Reader` (`reader.id == reader_id`) | No (Bearer) |
| `GET` | `/api/v1/readers/{reader_id}/config` | `reader_auth` | Active `Reader` (`reader.id == reader_id`) | No (Bearer) |

---

## 2. Device (Android DPC) Endpoints (`/api/v1/devices/*`)

| Method | Path | Auth Dependency | Allowed Roles / Identities | CSRF Required |
|---|---|---|---|---|
| `POST` | `/api/v1/devices/enroll/claim` | Single-use Pairing Code | Unenrolled device with valid unexpired pairing code | No |
| `POST` | `/api/v1/devices/enroll` | Single-use Pairing Code | Alias of `/enroll/claim` | No |
| `GET` | `/api/v1/devices/{device_id}/commands` | `device_auth` | Active `Device` (`dev.id == device_id`) | No (Bearer) |
| `POST` | `/api/v1/devices/{device_id}/ack` | `device_auth` | Active `Device` (`dev.id == device_id`) | No (Bearer) |
| `POST` | `/api/v1/devices/{device_id}/heartbeat` | `device_auth` | Active `Device` (`dev.id == device_id`) | No (Bearer) |
| `POST` | `/api/v1/devices/{device_id}/inventory` | `device_auth` | Active `Device` (`dev.id == device_id`) | No (Bearer) |
| `WS` | `/api/v1/devices/{device_id}/commands` | `device_from_token` | Active `Device` (`dev.id == device_id`) | No (Bearer) |

---

## 3. Admin Endpoints (`/api/v1/admin/*`)

| Method | Path | Auth / Role | Purpose | CSRF Required |
|---|---|---|---|---|
| `POST` | `/api/v1/admin/auth/login` | Public (username + scrypt password) | Issue `ft_session` + `ft_csrf` cookies | No |
| `POST` | `/api/v1/admin/auth/logout` | `any_admin` | Revoke `AdminSession` in DB & clear cookies | **Yes** |
| `GET` | `/api/v1/admin/auth/me` | `any_admin` | Current user + CSRF token | No |
| `GET` | `/api/v1/admin/overview` | `any_admin` | Live campus occupancy & reader summary | No |
| `GET` | `/api/v1/admin/zones`, `/zones/{zone_id}` | `any_admin` | List/inspect zones | No |
| `POST`, `PATCH` | `/api/v1/admin/zones`, `/zones/{zone_id}` | `super_admin` / `operator` (per route) | Create/update zones | **Yes** |
| `GET` | `/api/v1/admin/readers` | `any_admin` | List readers | No |
| `POST`, `PATCH` | `/api/v1/admin/readers`, `/readers/{reader_id}` | `super_admin` | Create/update readers | **Yes** |
| `POST` | `/api/v1/admin/readers/{reader_id}/revoke`, `/rotate-secret` | `super_admin` | Revoke reader or rotate reader secret | **Yes** |
| `GET` | `/api/v1/admin/policies`, `/policies/{id}`, `/packages/catalog` | `any_admin` | Inspect policies & package catalog | No |
| `POST`, `PUT`, `PATCH`, `DELETE` | `/api/v1/admin/policies*` | `super_admin` / `operator` | Manage drafts & publish policies | **Yes** |
| `GET` | `/api/v1/admin/students`, `/students/{id}`, `/cards/unknown-recent` | `any_admin` | View students & unknown card taps | No |
| `POST`, `PATCH` | `/api/v1/admin/students*`, `/cards/*`, `/devices/{id}/revoke` | `operator` / `super_admin` | Manage students, cards, pairing codes, revocations | **Yes** |
| `POST` | `/api/v1/admin/students/{id}/corrections`, `/checkout`, `/move`, `/resend-policy` | `operator` | Manual presence corrections & policy resend | **Yes** |
| `GET` | `/api/v1/admin/events`, `/audit/export.csv` | `any_admin` | Query events & export audit log | No |
| `GET`, `POST`, `PATCH` | `/api/v1/admin/users*` | `super_admin` | Manage admin accounts & roles | **Yes** (POST/PATCH) |
| `GET`, `PATCH` | `/api/v1/admin/config` | `super_admin` (PATCH) / `any_admin` (GET) | View/update hub configuration | **Yes** (PATCH) |
| `GET`, `POST` | `/api/v1/admin/backups`, `/backups/run` | `super_admin` | Inspect & trigger backups | **Yes** (POST) |
| `WS` | `/api/v1/admin/live` | `any_admin` (`ft_session` cookie) | Live dashboard WebSocket updates | No (Origin/Cookie) |
