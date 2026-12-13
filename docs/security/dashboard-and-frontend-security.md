# FocusTag Phase 16 — Dashboard & Frontend Security

**Status:** Phase 16 Deliverable  
**Applies to:** React Dashboard (`dashboard/src/`), [`Caddyfile`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/deployment/reverse-proxy/Caddyfile), [`admin.py`](file:///c:/Users/aksha/OneDrive/Desktop/Focus-Trigger/backend/app/api/admin.py)

---

## 1. Frontend & Proxy Security Controls (Items 1–13)

| # | Control | Current Implementation | Hardening / Production Requirement |
|---|---|---|---|
| 1 | **Secure authentication flow** | `POST /api/v1/admin/auth/login` over HTTPS (`:8443`) using `scrypt` verification and server-issued session cookies. | Never serve login over plain HTTP (`:80` redirects to `:8443` for `hub.focustriggerautomation.com`). |
| 2 | **Server-side authorization** | UI hides restricted controls by role (`VIEWER` / `OPERATOR` / `SUPER_ADMIN`), while FastAPI dependencies (`any_admin`, `operator`, `super_admin`) enforce authorization on every API call. | Never rely on frontend route guards alone; verified by `test_api_security.py`. |
| 3 | **Secure cookies** | `ft_session`: `HttpOnly=True`, `SameSite=Strict`, `Secure=settings.cookie_secure`, `path=/`. `ft_csrf`: `SameSite=Strict`, `Secure=settings.cookie_secure`, `path=/`. | Ensure `FOCUSTAG_COOKIE_SECURE=1` (default in `config.py`) in production HTTPS. |
| 4 | **Content Security Policy (CSP)** | Not yet set in `Caddyfile`. | Add to `Caddyfile` `:8443` `header` block:<br>`Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' wss://hub.focustriggerautomation.com:8443; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"` |
| 5 | **XSS prevention** | React JSX auto-escapes all rendered strings; `Caddyfile` sets `X-Content-Type-Options "nosniff"`. | Prohibit `dangerouslySetInnerHTML`, `eval()`, and unvalidated URL `href`s (`javascript:`). |
| 6 | **CSRF prevention** | Every non-safe admin request (`POST`, `PUT`, `PATCH`, `DELETE`) requires `X-CSRF-Token` matching `AdminSession.csrf_token` (`hmac.compare_digest`) + `SameSite=Strict`. | Verified by `test_csrf_enforced_on_mutations_and_session_revoked_on_logout`. |
| 7 | **Clickjacking protection** | `Caddyfile` sets `X-Frame-Options "DENY"`. | Pair with CSP `frame-ancestors 'none'`. |
| 8 | **Secure file uploads** | Dashboard has no arbitrary binary/file upload endpoint; `Caddyfile` limits `request_body { max_size 2MB }`. | If CSV student import is added later, enforce `.csv` MIME/extension checks, 1 MB cap, and formula-injection sanitization (`=`, `+`, `-`, `@`). |
| 9 | **Export permission controls** | `GET /api/v1/admin/audit/export.csv` requires `any_admin` authentication. | Restrict CSV export to `OPERATOR`/`SUPER_ADMIN` if institutional policy classifies audit metadata as restricted; log export downloads in `audit_events`. |
| 10 | **Audit administrative changes** | `admin.py` records `audit.record(s, ctx.actor, ...)` on user, reader, zone, policy, card, device, config, and backup mutations. | Retain audit logs in SQLite + Azure Blob `audit-archives`. |
| 11 | **Protect sensitive data in browser storage** | Session token `ft_session` is `HttpOnly` (inaccessible to JS `document.cookie`, `localStorage`, or `sessionStorage`). Raw NFC UIDs are never sent to the dashboard. | Do not persist passwords, reader secrets, or pairing tokens in `localStorage`/`sessionStorage`. |
| 12 | **Restrict dangerous configuration operations** | `PATCH /api/v1/admin/config`, `POST/PATCH /api/v1/admin/users`, `POST /api/v1/admin/readers*`, and `POST /api/v1/admin/backups/run` require `SUPER_ADMIN`. | Verified by backend RBAC dependencies. |
| 13 | **Reauthenticate before highly sensitive actions** | Currently relies on active `AdminSession` + `X-CSRF-Token`. | **Recommended Enhancement:** Add step-up password confirmation (`POST /api/v1/admin/auth/reauth` setting a 5-minute `elevated_until` timestamp) before `users` role elevation, `readers/rotate-secret`, or `config` security changes. |
