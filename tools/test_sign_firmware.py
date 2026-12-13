import sys
import tempfile
import unittest
from pathlib import Path

from cryptography.exceptions import InvalidSignature

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sign_firmware  # noqa: E402


class SignFirmwareTests(unittest.TestCase):
    def test_sign_verify_tamper_and_rollback_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            priv, pub = sign_firmware.generate_signing_keypair(root / "keys")
            raw_bin = root / "firmware.bin"
            raw_bin.write_bytes(b"ESP32-FOCUSTAG-BINARY-V0.2.0")

            out_bin, out_man = sign_firmware.sign_firmware(raw_bin, priv, "0.2.0", 2, root / "rel")
            verified = sign_firmware.verify_firmware(out_bin, out_man, pub, min_security_version=2)
            self.assertEqual(verified["version"], "0.2.0")

            # Anti-rollback rejects older security_version
            with self.assertRaises(ValueError):
                sign_firmware.verify_firmware(out_bin, out_man, pub, min_security_version=3)

            # Tampered binary fails SHA-256 verification
            out_bin.write_bytes(b"TAMPERED-BINARY")
            with self.assertRaises(ValueError):
                sign_firmware.verify_firmware(out_bin, out_man, pub, min_security_version=2)

            # Wrong public key fails ECDSA signature check
            _, other_pub = sign_firmware.generate_signing_keypair(root / "other_keys")
            out_bin.write_bytes(b"ESP32-FOCUSTAG-BINARY-V0.2.0")
            with self.assertRaises(InvalidSignature):
                sign_firmware.verify_firmware(out_bin, out_man, other_pub, min_security_version=2)


if __name__ == "__main__":
    unittest.main()
