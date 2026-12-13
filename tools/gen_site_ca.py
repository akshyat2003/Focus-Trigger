#!/usr/bin/env python3
"""Create a private site CA and a server certificate for the Pi (PRD 4.4, 10.1).

  python tools/gen_site_ca.py --out backend/data/tls --ip 192.168.50.10 --dns focustag-edge.local

Outputs ca.pem (public; bundle into the Android app and ESP32 firmware),
ca.key (keep offline/protected), server.pem + server.key (for uvicorn).
"""
import argparse
import datetime as dt
import ipaddress
import os
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


def write_key(path: Path, key) -> None:
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    os.chmod(path, 0o600)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--ip", action="append", default=[], help="Pi LAN IP (repeatable)")
    ap.add_argument("--dns", action="append", default=[], help="Pi hostname (repeatable)")
    ap.add_argument("--site", default="FocusTag Site")
    ap.add_argument("--days", type=int, default=825)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    os.chmod(out, 0o700)
    now = dt.datetime.now(dt.timezone.utc)

    ca_path, ca_key_path = out / "ca.pem", out / "ca.key"
    if ca_path.exists() and ca_key_path.exists():
        ca_cert = x509.load_pem_x509_certificate(ca_path.read_bytes())
        ca_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), None)
        print("Reusing existing CA")
    else:
        ca_key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"{a.site} Root CA")])
        ca_cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                   .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=3650))
                   .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                   .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True,
                                                content_commitment=False, key_encipherment=False,
                                                data_encipherment=False, key_agreement=False,
                                                encipher_only=False, decipher_only=False), critical=True)
                   .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
                   .sign(ca_key, hashes.SHA256()))
        ca_path.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
        write_key(ca_key_path, ca_key)

    sans = [x509.IPAddress(ipaddress.ip_address(i)) for i in a.ip] + [x509.DNSName(d) for d in a.dns]
    if not sans:
        raise SystemExit("Give at least one --ip or --dns (the address phones/readers use)")
    key = ec.generate_private_key(ec.SECP256R1())
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, (a.dns or a.ip)[0])]))
            .issuer_name(ca_cert.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=a.days))
            .add_extension(x509.SubjectAlternativeName(sans), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    (out / "server.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    write_key(out / "server.key", key)
    print(f"Wrote {out}/ca.pem, server.pem, server.key (CA key: {ca_key_path} - keep protected)")
    print("Copy ca.pem to android/app/src/main/res/raw/focustag_ca.pem and into the reader firmware.")


if __name__ == "__main__":
    main()
