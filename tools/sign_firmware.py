#!/usr/bin/env python3
"""FocusTag Firmware Release Signer & Verifier (Phase 5).

Signs ESP32 firmware binaries with an offline ECDSA P-256 key, produces a
SHA-256 manifest, and verifies signature + integrity + anti-rollback version.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec


def generate_signing_keypair(out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    priv = ec.generate_private_key(ec.SECP256R1())
    priv_path = out_dir / "fw-signing.key"
    pub_path = out_dir / "fw-signing.pub.pem"
    priv_path.write_bytes(
        priv.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    os.chmod(priv_path, 0o600)
    pub_path.write_bytes(
        priv.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    return priv_path, pub_path


def _canonical_body(manifest: dict[str, Any]) -> bytes:
    body = {k: v for k, v in manifest.items() if k != "signature_b64"}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign_firmware(
    bin_path: Path,
    key_path: Path,
    version: str,
    security_version: int,
    out_dir: Path,
    chip: str = "ESP32-D0WD-V3",
) -> tuple[Path, Path]:
    data = bin_path.read_bytes()
    priv = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    if not isinstance(priv, ec.EllipticCurvePrivateKey):
        raise TypeError("Firmware signing key must be ECDSA")

    manifest: dict[str, Any] = {
        "version": version,
        "security_version": security_version,
        "chip": chip,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
        "signed_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    sig = priv.sign(_canonical_body(manifest), ec.ECDSA(hashes.SHA256()))
    manifest["signature_b64"] = base64.b64encode(sig).decode("ascii")

    out_dir.mkdir(parents=True, exist_ok=True)
    out_bin = out_dir / f"firmware-{version}.bin"
    out_manifest = out_dir / f"firmware-{version}.manifest.json"
    shutil.copy2(bin_path, out_bin)
    out_manifest.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return out_bin, out_manifest


def verify_firmware(
    bin_path: Path,
    manifest_path: Path,
    pub_key_path: Path,
    min_security_version: int = 1,
) -> dict[str, Any]:
    data = bin_path.read_bytes()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    pub = serialization.load_pem_public_key(pub_key_path.read_bytes())
    if not isinstance(pub, ec.EllipticCurvePublicKey):
        raise TypeError("Public key must be ECDSA")

    if len(data) != manifest.get("size_bytes"):
        raise ValueError("Firmware size mismatch")
    if hashlib.sha256(data).hexdigest() != manifest.get("sha256"):
        raise ValueError("Firmware SHA-256 mismatch")
    if int(manifest.get("security_version", 0)) < min_security_version:
        raise ValueError("Rollback rejected: security_version below minimum")

    sig = base64.b64decode(manifest["signature_b64"])
    pub.verify(sig, _canonical_body(manifest), ec.ECDSA(hashes.SHA256()))
    return manifest


def main() -> None:
    p = argparse.ArgumentParser(prog="sign_firmware")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_gen = sub.add_parser("keygen")
    p_gen.add_argument("--out", required=True)

    p_sig = sub.add_parser("sign")
    p_sig.add_argument("--bin", required=True)
    p_sig.add_argument("--key", required=True)
    p_sig.add_argument("--version", required=True)
    p_sig.add_argument("--security-version", type=int, required=True)
    p_sig.add_argument("--out", required=True)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--bin", required=True)
    p_ver.add_argument("--manifest", required=True)
    p_ver.add_argument("--pub", required=True)
    p_ver.add_argument("--min-security-version", type=int, default=1)

    a = p.parse_args()
    if a.cmd == "keygen":
        priv, pub = generate_signing_keypair(Path(a.out))
        print(f"Generated {priv} and {pub}")
    elif a.cmd == "sign":
        out_bin, out_man = sign_firmware(Path(a.bin), Path(a.key), a.version, a.security_version, Path(a.out))
        print(f"Signed {out_bin} -> {out_man}")
    elif a.cmd == "verify":
        try:
            man = verify_firmware(Path(a.bin), Path(a.manifest), Path(a.pub), a.min_security_version)
            print(f"OK verified version={man['version']} security_version={man['security_version']}")
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL: {exc}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
