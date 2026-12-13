# FocusTag — Secure Card Enrollment Workflow

**Document ID:** `SEC-NFC-002`  
**Date:** 2026-12-13

---

## 1. Enrollment Access & Authorization
- Only authenticated **`OPERATOR`** or **`SUPER_ADMIN`** accounts may enroll students or bind NFC cards (`POST /api/v1/admin/students/{id}/cards`).
- `VIEWER` accounts and student Android devices cannot create, modify, or bind card credentials.
- Every enrollment action requires a valid session cookie + CSRF token and writes an immutable `audit_events` record (`actor`, `entity_id`, `timestamp`, `before`/`after`).

---

## 2. Step-by-Step Protected Enrollment
1. **Identity Verification:** Operator verifies the student's institutional ID (`code`, e.g. `STU-1001`) before issuing a card.
2. **Card Provisioning:**
   - *Prototype:* Tap card on an authorized reader (`UNKNOWN_CARD` event logs fingerprint/UID for operator selection) or enter verified Hex UID in the **Enrollment** wizard.
   - *Production (DESFire EV2/EV3):* Provision card at a trusted enrollment station using diversified `K_card` and write a unique signed `credential_id` into the locked FocusTag application file (disable PICC master key changes without auth).
3. **Unique Binding:** Backend enforces uniqueness on active `card_credentials.credential_ref` so one card cannot be simultaneously active for two students.
4. **Companion Phone Pairing:** Issue a short-lived, single-use pairing token (`pairing_tokens`) for the student's Android device (`iQOO Neo 10`) and verify `pairing-check` + `focustag_ca.pem` trust.
