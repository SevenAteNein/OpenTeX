"""Fetching over HTTPS, with certificates that are found on every system."""

from __future__ import annotations

import os
import ssl
import urllib.request

# Where systems keep the authorities' certificates. The Python in a prebuilt app only knows the place of the
# computer that it was built on.
_BUNDLES = (
    "/etc/ssl/certs/ca-certificates.crt",  # Debian, Arch, NixOS
    "/etc/pki/tls/certs/ca-bundle.crt",  # Fedora, RHEL
    "/etc/ssl/ca-bundle.pem",  # openSUSE
    "/etc/ssl/cert.pem",  # macOS, BSD, Alpine
    "/usr/local/share/certs/ca-root-nss.crt",  # FreeBSD
)


def _context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    known = ssl.get_default_verify_paths()
    if os.name != "nt" and not known.cafile and not context.cert_store_stats()["x509_ca"]:
        for f in _BUNDLES:
            if os.path.isfile(f):
                context.load_verify_locations(f)
                break
    return context


def fetch(url: str, timeout: float = 30, accept: str = ""):
    """The open answer to a request that says nothing but "OpenTeX"."""
    if not url.startswith("https://"):
        raise ValueError(url)
    headers = {"User-Agent": "OpenTeX", **({"Accept": accept} if accept else {})}
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout, context=_context())
