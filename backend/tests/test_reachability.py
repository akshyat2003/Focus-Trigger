"""Pairing-address checks: the reasons a phone cannot reach or trust the hub."""
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from app.config import settings
from app.services import reachability as r

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def tls(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("tls")
    subprocess.run([sys.executable, str(ROOT / "tools/gen_site_ca.py"), "--out", str(out),
                    "--ip", "192.168.1.20", "--dns", "focustag-edge.local"], check=True, capture_output=True)
    return out


def test_cert_names_and_cover(tls):
    dns, ips = r.cert_names(tls / "server.pem")
    assert dns == ["focustag-edge.local"] and ips == ["192.168.1.20"]
    assert r.cert_covers("192.168.1.20", dns, ips)
    assert r.cert_covers("FOCUSTAG-EDGE.local", dns, ips)
    assert not r.cert_covers("192.168.1.21", dns, ips)
    assert r.cert_covers("a.campus.edu", ["*.campus.edu"], [])
    assert not r.cert_covers("x.a.campus.edu", ["*.campus.edu"], [])


def test_good_address_has_no_warnings(tls):
    assert r.address_warnings("https://192.168.1.20:8443", tls / "server.pem") == []


@pytest.mark.parametrize("url, needle", [
    ("http://192.168.1.20:8443", "plain HTTP"),
    ("https://localhost:8443", "cannot reach"),
    ("https://127.0.0.1:8443", "cannot reach"),
    ("https://focustag-edge.local:8443", ".local"),
    ("https://192.168.1.99:8443", "not valid for 192.168.1.99"),
])
def test_bad_addresses_are_explained(tls, url, needle):
    warnings = r.address_warnings(url, tls / "server.pem")
    assert any(needle in w for w in warnings), warnings


def test_ip_mismatch_suggests_reissuing_with_that_ip(tls):
    (w,) = r.address_warnings("https://10.0.0.5:8443", tls / "server.pem")
    assert "--ip 10.0.0.5" in w


def test_pairing_address_prefers_explicit_hub_url(monkeypatch):
    monkeypatch.setattr(r, "settings", replace(settings, hub_url_explicit=False))
    assert r.pairing_address("https://192.168.1.20:8443/") == "https://192.168.1.20:8443"
    monkeypatch.setattr(r, "settings", replace(settings, hub_url_explicit=True, hub_url="https://10.1.2.3:8443"))
    assert r.pairing_address("https://localhost:8443/") == "https://10.1.2.3:8443"


def test_fingerprint_format(tls):
    fp = r.fingerprint(tls / "ca.pem")
    assert len(fp.split(":")) == 32 and fp == fp.upper()
