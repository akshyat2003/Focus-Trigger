import sys
import tempfile
import unittest
from pathlib import Path

from cryptography import x509

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pki_manager  # noqa: E402


class PkiManagerTests(unittest.TestCase):
    def test_issue_check_expiry_and_revoke_crl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ca_dir = root / "ca"
            certs_dir = root / "certs"
            pki_manager.init_ca(ca_dir)

            r1 = pki_manager.issue_identity(ca_dir, certs_dir, "reader-classroom-01", "reader", days=365)
            r2 = pki_manager.issue_identity(ca_dir, certs_dir, "reader-library-01", "reader", days=10)
            self.assertNotEqual(r1["serial_hex"], r2["serial_hex"])
            self.assertNotEqual(r1["sha256_thumbprint"], r2["sha256_thumbprint"])

            # r2 expires within 30 days; r1 does not
            expiring = pki_manager.check_expiry(ca_dir / "identity-registry.json", warn_days=30)
            self.assertEqual([e["identity_id"] for e in expiring], ["reader-library-01"])

            # Revoke r1 and verify CRL contains r1's serial
            crl_path = pki_manager.revoke_certificate(ca_dir, r1["serial_hex"], reason="keyCompromise")
            crl = x509.load_pem_x509_crl(crl_path.read_bytes())
            revoked_serials = {format(entry.serial_number, "x") for entry in crl}
            self.assertIn(r1["serial_hex"], revoked_serials)


if __name__ == "__main__":
    unittest.main()
