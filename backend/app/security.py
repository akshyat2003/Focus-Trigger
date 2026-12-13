"""Credential hashing, password hashing and policy-command signing."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from .config import credential_pepper, ensure_dirs, settings


# ---------------------------------------------------------------- tokens
def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str) -> str:
    """Tokens are high-entropy random values, so a plain SHA-256 is sufficient
    for at-rest storage; we never store the token itself (PRD 15.1)."""
    return hashlib.sha256(token.encode()).hexdigest()


def tokens_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def new_pairing_code() -> str:
    """Short, human-typeable single-use code (also embedded in the QR payload)."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(alphabet) for _ in range(12))
    return f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"


# ---------------------------------------------------------------- passwords
_ARGON2 = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16)


def hash_password(password: str) -> str:
    return _ARGON2.hash(password)


def verify_password(password: str, stored: str) -> bool:
    if stored.startswith("$argon2id$"):
        try:
            return _ARGON2.verify(stored, password)
        except (VerifyMismatchError, InvalidHashError, TypeError):
            return False
    try:
        algo, n, r, p, salt_hex, dk_hex = stored.split("$")
        if algo != "scrypt":
            return False
        dk = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt_hex), n=int(n), r=int(r), p=int(p), dklen=len(dk_hex) // 2
        )
        return hmac.compare_digest(dk.hex(), dk_hex)
    except (ValueError, TypeError):
        return False


def needs_rehash(stored: str) -> bool:
    if not stored.startswith("$argon2id$"):
        return True
    return _ARGON2.check_needs_rehash(stored)


# ---------------------------------------------------------------- card credentials
def normalize_uid(raw: str) -> str:
    return "".join(ch for ch in raw.upper() if ch in "0123456789ABCDEF")


def credential_ref_for(raw: str) -> str:
    """Opaque, non-reversible reference for a raw credential value.

    In UID_PROTOTYPE mode the reader sends the card UID over TLS; the Pi
    converts it immediately so raw UIDs never reach the DB, logs or UI.
    """
    norm = normalize_uid(raw) or raw.strip()
    return hmac.new(credential_pepper(), norm.encode(), hashlib.sha256).hexdigest()


def fingerprint(credential_ref: str) -> str:
    return credential_ref[:4].upper() + "…" + credential_ref[-4:].upper()


# ---------------------------------------------------------------- command signing
@lru_cache(maxsize=1)
def _signing_key() -> ec.EllipticCurvePrivateKey:
    ensure_dirs()
    path = settings.secrets_dir / "command_signing_key.pem"
    if not path.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        path.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        os.chmod(path, 0o600)
    return serialization.load_pem_private_key(path.read_bytes(), password=None)  # type: ignore[return-value]


def reset_signing_key_cache() -> None:
    _signing_key.cache_clear()


def command_public_key_b64() -> str:
    """SubjectPublicKeyInfo DER, base64. Pinned by the DPC at enrollment."""
    der = _signing_key().public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return base64.b64encode(der).decode()


def canonical_command_string(
    *,
    command_id: str,
    device_id: str,
    sequence: int,
    server_epoch: int,
    zone_id: str | None,
    policy_id: str | None,
    policy_version: int | None,
    desired_blocked_packages: list[str],
    issued_at: str,
) -> str:
    """Stable, language-neutral string signed by the Pi and re-built by the DPC.
    Keep in sync with android/.../CommandVerifier.kt."""
    return "\n".join(
        [
            "FOCUSTAG-CMD-V1",
            command_id,
            device_id,
            str(sequence),
            str(server_epoch),
            zone_id or "",
            policy_id or "",
            "" if policy_version is None else str(policy_version),
            ",".join(sorted(desired_blocked_packages)),
            issued_at,
        ]
    )


def sign_command(canonical: str) -> str:
    sig = _signing_key().sign(canonical.encode(), ec.ECDSA(hashes.SHA256()))
    return base64.b64encode(sig).decode()


def verify_command(canonical: str, signature_b64: str) -> bool:
    try:
        _signing_key().public_key().verify(
            base64.b64decode(signature_b64), canonical.encode(), ec.ECDSA(hashes.SHA256())
        )
        return True
    except Exception:  # noqa: BLE001
        return False
