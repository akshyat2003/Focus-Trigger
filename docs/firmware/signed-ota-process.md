# FocusTag — Signed OTA Update Process

**Document ID:** `FW-OTA-001`  
**Date:** 2026-12-13

---

## 1. Release Signing & Manifest Format (`tools/sign_firmware.py`)
Every release binary (`firmware.bin`) is hashed (SHA-256) and signed offline with an ECDSA P-256 release signing key (`fw-signing.key`, kept offline alongside `ca.key`):

1. **Build & Sign Release:**
   ```bash
   python tools/sign_firmware.py sign \
     --bin firmware/esp32-reader/.pio/build/esp32dev/firmware.bin \
     --key /secure/offline-ca/fw-signing.key \
     --version 0.2.1 \
     --security-version 2 \
     --out firmware/esp32-reader/releases/
   ```
   Outputs `firmware-0.2.1.bin` and `firmware-0.2.1.manifest.json`:
   ```json
   {
     "version": "0.2.1",
     "security_version": 2,
     "chip": "ESP32-D0WD-V3",
     "sha256": "<hex>",
     "size_bytes": 1485160,
     "signed_at": "2026-12-13T18:00:00Z",
     "signature_b64": "<ecdsa-p256-sha256-signature>"
   }
   ```

2. **Pre-Install Signature & Anti-Rollback Verification:**
   ```bash
   python tools/sign_firmware.py verify \
     --bin firmware-0.2.1.bin \
     --manifest firmware-0.2.1.manifest.json \
     --pub /secure/offline-ca/fw-signing.pub.pem \
     --min-security-version 2
   ```
   Verifies:
   - Exact `size_bytes` and `sha256` match the binary.
   - ECDSA P-256 signature over canonical manifest payload is valid.
   - `security_version >= min_security_version` (anti-rollback check).

3. **Secure Delivery to Readers:**
   - Hosted exclusively on the Raspberry Pi over TLS (`https://hub.focustriggerautomation.com:8443`), authenticated with the reader's `X-Reader-Id` + `Bearer` token and pinned `ca.pem`.
   - Readers never fetch OTA updates over plain HTTP or untrusted public URLs.
