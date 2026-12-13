"""Can a phone reach the hub at the address a pairing code carries?

The FocusTag app only speaks HTTPS, trusts only the site CA, and checks that the hub's
certificate names the host it connected to. These helpers spot the usual reasons pairing
fails before a student tries it.
"""
from __future__ import annotations

import hashlib
import ipaddress
import socket
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding

from ..config import settings


def tls_dir() -> Path:
    return settings.data_dir / "tls"


def cert_names(pem: Path) -> tuple[list[str], list[str]]:
    """(DNS names, IP addresses) the certificate is valid for."""
    cert = x509.load_pem_x509_certificate(pem.read_bytes())
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound:
        return [], []
    return san.get_values_for_type(x509.DNSName), [str(i) for i in san.get_values_for_type(x509.IPAddress)]


def fingerprint(pem: Path) -> str:
    """SHA-256 of the certificate, AA:BB:… (the app shows the first six bytes of its CA's)."""
    der = x509.load_pem_x509_certificate(pem.read_bytes()).public_bytes(Encoding.DER)
    return ":".join(f"{b:02X}" for b in hashlib.sha256(der).digest())


def _ip(host: str) -> Optional[ipaddress._BaseAddress]:
    try:
        return ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return None


def cert_covers(host: str, dns: list[str], ips: list[str]) -> bool:
    ip = _ip(host)
    if ip is not None:
        return str(ip) in ips
    h = host.lower().rstrip(".")
    for name in (d.lower() for d in dns):
        if name == h or (name.startswith("*.") and h.count(".") == name.count(".") and h.endswith(name[1:])):
            return True
    return False


def address_warnings(url: str, server_pem: Optional[Path] = None) -> list[str]:
    """Problems that will stop the app connecting to *url*. Empty when it looks fine."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme == "https" else 80)
    out: list[str] = []
    fix_url = f"FOCUSTAG_HUB_URL=https://<pi-lan-ip>:{port if parts.scheme == 'https' else 8443}"
    if parts.scheme != "https":
        out.append("The hub is being reached over plain HTTP, but the app only connects over HTTPS. Open it through "
                   "Caddy on :8443 (or start uvicorn with --ssl-keyfile/--ssl-certfile).")
    ip = _ip(host)
    if host in ("localhost", "") or (ip is not None and (ip.is_loopback or ip.is_unspecified)):
        out.append(f"This code points at {host or 'no host'}, which a phone cannot reach. Open the dashboard via "
                   f"the Pi's LAN address, or set {fix_url} on the hub and restart it.")
    elif host.endswith(".local"):
        out.append(f"Many Android phones cannot resolve .local names like {host}. Set {fix_url} on the hub "
                   "(and make sure the certificate lists that IP).")
    pem = server_pem if server_pem is not None else tls_dir() / "server.pem"
    if host and pem.exists():
        try:
            dns, ips = cert_names(pem)
        except ValueError:
            dns, ips = [], []
        if not cert_covers(host, dns, ips):
            listed = ", ".join(dns + ips) or "nothing"
            flag = "--ip" if ip is not None else "--dns"
            out.append(f"The hub's certificate is not valid for {host} (it lists {listed}), so the app will refuse "
                       f"it. Reissue it with the same CA: python tools/gen_site_ca.py --out {pem.parent} {flag} {host}, "
                       "then restart Caddy/the hub.")
    return out


def pairing_address(request_base_url: str) -> str:
    """Address put in pairing codes: FOCUSTAG_HUB_URL when the operator set it, else the URL
    the dashboard used to reach the hub."""
    if settings.hub_url_explicit:
        return settings.hub_url
    return request_base_url.rstrip("/")


def lan_ips() -> list[str]:
    """Best guess at this machine's LAN addresses (no packets are sent)."""
    found: list[str] = []
    for probe in ("10.255.255.255", "192.168.255.255", "172.31.255.255"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((probe, 1))
            addr = s.getsockname()[0]
            if addr not in found and not addr.startswith("127."):
                found.append(addr)
        except OSError:
            pass
        finally:
            s.close()
    return found
