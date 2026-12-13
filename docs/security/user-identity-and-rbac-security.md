# FocusTag Phase 15 — User Identity & Role-Based Access Security

**Status:** Phase 15 Deliverable  
**Applies to:** [`security.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/backend/app/security.py), [`deps.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/backend/app/api/deps.py), [`admin.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/backend/app/api/admin.py)

---

## 1. Password Hashing & Argon2id Upgrade Path (Item 3)
- **Current Implementation:** [`security.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/backend/app/security.py) hashes admin passwords with `hashlib.scrypt` (`N=16384, r=8, p=1`, 16-byte random salt, constant-time `hmac.compare_digest` verification).
- **Argon2id Target Upgrade:**
  - Install `argon2-cffi` (`PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16)`).
  - Support dual-format verification in `verify_password()`:
    - `$argon2id$...` → verify via `PasswordHasher.verify()`.
    - `scrypt$...` → verify legacy hash and **transparently re-hash to Argon2id** on successful login, storing the new `$argon2id$` hash in `AdminUser.password_hash`.

---

## 2. Secure Password Reset (Item 4)
- No unauthenticated self-service password reset endpoint is exposed on the LAN/edge hub.
- Password resets are performed only by a `SUPER_ADMIN` via `PATCH /api/v1/admin/users/{user_id}` or directly on the Pi via CLI (`python -m app.cli ...`).
- **Required Reset Rule:** Whenever an admin password is reset, **revoke all existing `AdminSession` rows** for that `user_id` so any stolen session cookie is invalidated immediately, and force a password change on next login.

---

## 3. Session Expiration & Revocation (Item 5)
- `create_admin_session()` sets `expires_at = utcnow() + timedelta(hours=settings.session_hours)` and issues a 256-bit `secrets.token_urlsafe(32)` token stored only as a SHA-256 digest (`AdminSession.token_hash`).
- `load_admin_session()` rejects any session where `sess.expires_at < utcnow()` or `not sess.user.active`.
- `POST /api/v1/admin/auth/logout` deletes the `AdminSession` row from SQLite and clears `ft_session` and `ft_csrf` cookies.

---

## 4. Login Attempt Monitoring (Item 6)
- Every failed login writes `LOGIN_FAILED` with username (truncated to 64 chars) and timestamp to `audit_events`; successful logins write `LOGIN` and update `AdminUser.last_login_at`.
- **Monitoring & Alerting:**
  - Query failed logins via `GET /api/v1/admin/events` or `GET /api/v1/admin/audit/export.csv`.
  - Add reverse-proxy rate limiting on `POST /api/v1/admin/auth/login` (e.g., 10 attempts/min per source IP) and alert in Azure Log Analytics if `LOGIN_FAILED` exceeds 5 events in 5 minutes.

---

## 5. Account Suspension & Recovery (Item 7)
- **Suspension:** A `SUPER_ADMIN` sets `active = false` via `PATCH /api/v1/admin/users/{user_id}`. `load_admin_session()` and `login()` check `u.active` on every request, cutting off access immediately without deleting audit history.
- **Recovery:** Re-enabling an account requires `SUPER_ADMIN` approval, out-of-band identity verification, password rotation (Argon2id/scrypt), and an `audit_events` entry recording the reactivation reason.

---

## 6. Privileged Action Confirmation, Periodic Review & Audit History (Items 10, 11, 12)
- **Privileged Action Confirmation:** Destructive or high-impact actions (`readers/{id}/revoke`, `readers/{id}/rotate-secret`, `devices/{id}/revoke`, `students/{id}/checkout`, `users` role changes, `backups/run`) require explicit UI confirmation and `reason` justification where applicable, plus `SUPER_ADMIN` / `OPERATOR` server-side role enforcement.
- **Periodic Access Review:** Quarterly review of `GET /api/v1/admin/users` (verify active accounts, disable graduated/former staff, confirm `SUPER_ADMIN` count ≤ 2).
- **Complete Audit History:** `audit_events` records actor type/ID/username, action, target, before/after state, and timestamp; exported via `/api/v1/admin/audit/export.csv` and archived to Azure Blob (`audit-archives`).
