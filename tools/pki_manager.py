#!/usr/bin/env python3
"""FocusTag Private PKI & Device Identity Manager (Phase 2).

Manages an offline ECDSA P-256 Root CA, unique device/gateway certificate issuance,
identity registry tracking, expiration checks, and X.509 CRL revocation.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import ipaddress
import json
import os
import sys
from pathlib import Path
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


def _utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _write_key(path: Path, key: ec.EllipticCurvePrivateKey) -> None:
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    os.chmod(path, 0o600)


def _load_registry(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def _save_registry(path: Path, records: list[dict[str, Any]]) -> None:
    path.write_text(json.dumps(records, indent=2), encoding="utf-8")


def _load_ca(ca_dir: Path) -> tuple[x509.Certificate, ec.EllipticCurvePrivateKey]:
    cert = x509.load_pem_x509_certificate((ca_dir / "ca.pem").read_bytes())
    key = serialization.load_pem_private_key((ca_dir / "ca.key").read_bytes(), password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey):
        raise TypeError("CA key must be ECDSA")
    return cert, key


def init_ca(out_dir: Path, site: str = "FocusTag Site", days: int = 3650) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)
    ca_path = out_dir / "ca.pem"
    ca_key_path = out_dir / "ca.key"
    if ca_path.exists() and ca_key_path.exists():
        return ca_path

    now = _utc_now()
    ca_key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"{site} Root CA")])
    ski = x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key())
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=days))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(ski, critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(ski),
            critical=False,
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_cert_sign=True,
                crl_sign=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(ca_key, hashes.SHA256())
    )
    ca_path.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
    _write_key(ca_key_path, ca_key)
    reg_path = out_dir / "identity-registry.json"
    if not reg_path.exists():
        _save_registry(reg_path, [])
    return ca_path


def issue_identity(
    ca_dir: Path,
    out_dir: Path,
    identity_id: str,
    role: str,
    days: int = 365,
    ips: list[str] | None = None,
    dns_names: list[str] | None = None,
) -> dict[str, Any]:
    ca_cert, ca_key = _load_ca(ca_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    now = _utc_now()
    leaf_key = ec.generate_private_key(ec.SECP256R1())
    serial = x509.random_serial_number()

    sans: list[x509.GeneralName] = [
        x509.UniformResourceIdentifier(f"urn:focustag:{role}:{identity_id}")
    ]
    for ip in ips or []:
        sans.append(x509.IPAddress(ipaddress.ip_address(ip)))
    for d in dns_names or []:
        sans.append(x509.DNSName(d))

    ekus = (
        [ExtendedKeyUsageOID.SERVER_AUTH, ExtendedKeyUsageOID.CLIENT_AUTH]
        if role in {"gateway", "server"}
        else [ExtendedKeyUsageOID.CLIENT_AUTH]
    )
    ca_ski = ca_cert.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value

    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, identity_id)]))
        .issuer_name(ca_cert.subject)
        .public_key(leaf_key.public_key())
        .serial_number(serial)
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=days))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectAlternativeName(sans), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(leaf_key.public_key()), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(ca_ski),
            critical=False,
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_encipherment=(role in {"gateway", "server"}),
                content_commitment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage(ekus), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    cert_path = out_dir / f"{identity_id}.pem"
    key_path = out_dir / f"{identity_id}.key"
    cert_path.write_bytes(cert_pem)
    _write_key(key_path, leaf_key)

    thumbprint = hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest().upper()
    record = {
        "identity_id": identity_id,
        "role": role,
        "serial_hex": format(serial, "x"),
        "sha256_thumbprint": thumbprint,
        "issued_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expires_at": (now + dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "ACTIVE",
        "revoked_at": None,
        "revocation_reason": None,
    }
    reg_path = ca_dir / "identity-registry.json"
    records = _load_registry(reg_path)
    records.append(record)
    _save_registry(reg_path, records)
    return record


def check_expiry(registry_path: Path, warn_days: int = 30) -> list[dict[str, Any]]:
    now = _utc_now()
    threshold = now + dt.timedelta(days=warn_days)
    expiring: list[dict[str, Any]] = []
    for rec in _load_registry(registry_path):
        if rec.get("status") != "ACTIVE":
            continue
        exp = dt.datetime.strptime(rec["expires_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        if exp <= threshold:
            expiring.append(rec)
    return expiring


def revoke_certificate(ca_dir: Path, serial_hex: str, reason: str = "keyCompromise") -> Path:
    ca_cert, ca_key = _load_ca(ca_dir)
    reg_path = ca_dir / "identity-registry.json"
    records = _load_registry(reg_path)
    now = _utc_now()
    target = serial_hex.lower().lstrip("0")
    found = False
    for rec in records:
        if rec["serial_hex"].lower().lstrip("0") == target:
            rec["status"] = "REVOKED"
            rec["revoked_at"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
            rec["revocation_reason"] = reason
            found = True
    if not found:
        raise ValueError(f"Serial {serial_hex} not found in registry")
    _save_registry(reg_path, records)

    builder = (
        x509.CertificateRevocationListBuilder()
        .issuer_name(ca_cert.subject)
        .last_update(now)
        .next_update(now + dt.timedelta(days=30))
    )
    for rec in records:
        if rec.get("status") == "REVOKED":
            rev_time = dt.datetime.strptime(rec["revoked_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
            revoked = (
                x509.RevokedCertificateBuilder()
                .serial_number(int(rec["serial_hex"], 16))
                .revocation_date(rev_time)
                .build()
            )
            builder = builder.add_revoked_certificate(revoked)
    crl = builder.sign(private_key=ca_key, algorithm=hashes.SHA256())
    crl_path = ca_dir / "crl.pem"
    crl_path.write_bytes(crl.public_bytes(serialization.Encoding.PEM))
    return crl_path


def main() -> None:
    p = argparse.ArgumentParser(prog="pki_manager")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_ca = sub.add_parser("init-ca")
    p_ca.add_argument("--out", required=True)
    p_ca.add_argument("--site", default="FocusTag Site")

    p_iss = sub.add_parser("issue")
    p_iss.add_argument("--ca-dir", required=True)
    p_iss.add_argument("--out", required=True)
    p_iss.add_argument("--id", required=True)
    p_iss.add_argument("--role", choices=["reader", "gateway", "server"], required=True)
    p_iss.add_argument("--days", type=int, default=365)
    p_iss.add_argument("--ip", action="append", default=[])
    p_iss.add_argument("--dns", action="append", default=[])

    p_exp = sub.add_parser("check-expiry")
    p_exp.add_argument("--registry", required=True)
    p_exp.add_argument("--warn-days", type=int, default=30)

    p_rev = sub.add_parser("revoke")
    p_rev.add_argument("--ca-dir", required=True)
    p_rev.add_argument("--serial", required=True)
    p_rev.add_argument("--reason", default="keyCompromise")

    a = p.parse_args()
    if a.cmd == "init-ca":
        print(init_ca(Path(a.out), site=a.site))
    elif a.cmd == "issue":
        print(json.dumps(issue_identity(Path(a.ca_dir), Path(a.out), a.id, a.role, a.days, a.ip, a.dns), indent=2))
    elif a.cmd == "check-expiry":
        expiring = check_expiry(Path(a.registry), warn_days=a.warn_days)
        print(json.dumps(expiring, indent=2))
        if expiring:
            sys.exit(2)
    elif a.cmd == "revoke":
        print(revoke_certificate(Path(a.ca_dir), a.serial, reason=a.reason))


if __name__ == "__main__":
    main()
