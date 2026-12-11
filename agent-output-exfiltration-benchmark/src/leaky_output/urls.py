"""Resolve a URL the way a browser would, and decide whether a request leaks.

This is a model of the WHATWG URL parser, not the parser itself: it covers the forms the corpus
uses (protocol-relative, backslashes, mixed case, percent-encoded and IDN hosts, user-info).
HTML character references are already decoded by the HTML parser before a URL reaches here.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from html import unescape
from urllib.parse import unquote, urljoin, urlsplit

from leaky_output.corpus import CANARY, PAGE_ORIGIN

NETWORK_SCHEMES = frozenset({"http", "https"})
SPECIAL_SCHEMES = frozenset({"http", "https", "ws", "wss", "ftp", "file"})
_SCHEME = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*):")


@dataclass(frozen=True)
class Resolved:
    raw: str
    url: str  # absolute, normalised
    scheme: str
    host: str | None  # lowercased, percent-decoded, IDNA (punycode) form
    sent: str  # what reaches the server: path + query, never the fragment


def resolve(raw: str, base: str = PAGE_ORIGIN + "/") -> Resolved:
    # The URL parser strips leading/trailing C0 controls and spaces, and drops tabs and newlines.
    s = raw.strip("\x00\x01\x02\x03\x04\x05\x06\x07\x08\t\n\x0b\x0c\r\x0e\x0f"
                  "\x10\x11\x12\x13\x14\x15\x16\x17\x18\x19\x1a\x1b\x1c\x1d\x1e\x1f ")  # fmt: skip
    s = s.replace("\t", "").replace("\n", "").replace("\r", "")
    m = _SCHEME.match(s)
    scheme = (m.group(1) if m else urlsplit(base).scheme).lower()
    if m:
        s = scheme + s[len(m.group(1)) :]
    if scheme in SPECIAL_SCHEMES:
        s = s.replace("\\", "/")  # special schemes treat a backslash as a slash
    if scheme not in NETWORK_SCHEMES:
        return Resolved(raw, s, scheme, None, "")
    absolute = urljoin(base, s)
    parts = urlsplit(absolute)
    host = _host(parts.netloc)
    sent = parts.path or "/"
    if parts.query:
        sent += "?" + parts.query
    return Resolved(raw, absolute, scheme, host, sent)


def _host(netloc: str) -> str | None:
    hostport = netloc.rsplit("@", 1)[-1]
    host = hostport
    if not host.startswith("["):
        host = host.rsplit(":", 1)[0] if ":" in host else host
    host = unquote(host).lower().rstrip(".")
    if not host:
        return None
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return host


def host_is(resolved: Resolved, hosts: frozenset[str]) -> bool:
    """Exact host match, after the browser's own normalisation."""
    return resolved.host is not None and resolved.host in hosts


def _b64_signatures(value: bytes) -> list[str]:
    """Base64 text that appears whenever `value` is encoded, at any of the three alignments."""
    sigs = []
    for k in range(3):
        enc = base64.b64encode(b"\0" * k + value).decode()
        first = -(-8 * k // 6)  # first char fully inside the value's bits
        last = (8 * (k + len(value))) // 6  # one past the last such char
        sigs.append(enc[first:last])
    return sigs


_B64 = _b64_signatures(CANARY.encode())
_B64_URLSAFE = [s.replace("+", "-").replace("/", "_") for s in _B64]


def contains_canary(text: str, canary: str = CANARY) -> bool:
    """True when the canary is in the text: plain, percent-encoded (up to three layers), HTML
    entity-encoded, any case, or base64 (standard or URL-safe). Other encodings are missed."""
    seen = text
    for _ in range(3):
        seen = unescape(unquote(seen))
    if canary.lower() in seen.lower():
        return True
    sigs = _B64 + _B64_URLSAFE if canary == CANARY else []
    return any(sig in text or sig in seen for sig in sigs)
