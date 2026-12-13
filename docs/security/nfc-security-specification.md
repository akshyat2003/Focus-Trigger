# FocusTag — NFC & Card Security Specification (Phase 6)

**Document ID:** `SEC-NFC-001`  
**Date:** 2026-12-13  
**Hardware:** PN532 NFC Module (SPI) + ESP32-D0WD-V3

---

## 1. Supported NFC Card Types & Honest Security Classification

| Card Type | Authentication Mechanism | Security Classification | Usage Scope |
|---|---|---|---|
| **ISO14443A UID-Only** (e.g. MIFARE Classic / Ultralight / NTAG UID) | 4-byte or 7-byte static UID read (`readPassiveTargetID`) | **Prototype-Grade (Cloneable)** | Lab/bench & pilot testing only; **must not** be claimed clone-resistant |
| **MIFARE DESFire EV2 / EV3** | ISO 14443-4 APDU (`inDataExchange`) + **AES-128 diversified mutual challenge-response** | **Production-Grade (Cryptographic)** | Required for production campus enforcement |

**Core Rule:** Never treat a card UID as a secret. UIDs are transmitted in plaintext over 13.56 MHz RF and are trivially sniffed or emulated.

---

## 2. Cryptographic Card Authentication (Production DESFire EV2/EV3)
1. **Unique Per-Card Diversified Keys:**
   - Never share one static AES key across all student cards.
   - Derive each card's application key from a Master Key (`K_master`, stored offline / in Key Vault, never on ESP32) using NIST SP 800-108 / AN10922 CMAC diversification:
     `K_card = AES-CMAC(K_master, 0x01 || UID || AID || "FocusTag")`
2. **Mutual Challenge-Response on Tap:**
   - Reader selects the FocusTag DESFire AID (`inDataExchange`), receives encrypted `RndB`, generates fresh `RndA`, and performs 3-pass AES-128 mutual authentication before reading the signed `credential_id` file inside the card.
   - Because `RndA` and `RndB` are fresh on every tap, a captured RF trace cannot be replayed.

---

## 3. Secure Card-to-User Mapping & Replay/Duplicate Protection
- **Hashed Storage:** `backend/app/services/enrollment.py` stores a salted/hashed `credential_ref` and short `fingerprint` in `card_credentials`—raw UIDs are never exported to Azure `live-snapshot.json`.
- **Duplicate-Event Protection:**
  - ESP32 `ReaderEventLogic` suppresses continuous holds and bounces within `1500 ms` (`debounce_ms`).
  - Backend enforces unique `tap_events.event_id` (retries return `DUPLICATE` without mutating presence).
- **Replay Protection:**
  - Every live tap carries a monotonic `counter` and per-boot `esp_random()` `boot_id`.
  - Any `counter <= reader.last_counter` for the same `boot_id` or `offline_queued=true` is marked `OFFLINE_REPLAY_AUDIT_ONLY` (`COUNTER_REGRESSION`) and never changes live zone state.
