"""A small static Content-Security-Policy checker: would the browser load this URL?

It models only what this experiment needs:
- fetch directives img-src, media-src, frame-src (falling back to child-src), object-src,
  style-src, font-src, script-src, connect-src, each falling back to default-src;
- source expressions 'none', 'self', *, scheme sources (https:), and host sources with an
  optional scheme, a leading *. wildcard and a port (paths in host sources are ignored);
- inline styles (style attributes and <style>) need 'unsafe-inline' in style-src.

Not modelled: nonces, hashes, 'strict-dynamic', report-only, redirects, upgrade-insecure-requests,
sandbox, and navigation (CSP does not govern where a clicked link goes).
"""

from __future__ import annotations

from leaky_output.extract import Request
from leaky_output.urls import resolve

FALLBACK = {"frame-src": ["child-src", "default-src"]}


def parse_policy(policy: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for part in policy.split(";"):
        tokens = part.split()
        if tokens and tokens[0].lower() not in out:  # the first occurrence wins
            out[tokens[0].lower()] = tokens[1:]
    return out


def _sources(policy: dict[str, list[str]], directive: str) -> list[str] | None:
    for name in [directive, *FALLBACK.get(directive, []), "default-src"]:
        if name in policy:
            return policy[name]
    return None  # nothing governs it


def _matches(source: str, url: str, page_origin: str) -> bool:
    r = resolve(url)
    s = source.lower()
    if s == "'self'":
        page = resolve(page_origin + "/")
        return r.scheme == page.scheme and r.host == page.host
    if s == "*":
        return r.scheme in ("http", "https")
    if s.endswith(":") and "/" not in s:  # scheme source
        return r.scheme == s[:-1] or (s == "http:" and r.scheme == "https")
    if s.startswith("'"):
        return False  # keywords like 'unsafe-inline' are not locations
    scheme = None
    if "://" in s:
        scheme, s = s.split("://", 1)
    s = s.split("/", 1)[0]
    host, _, port = s.partition(":")
    if scheme and r.scheme != scheme and not (scheme == "http" and r.scheme == "https"):
        return False
    if not scheme and r.scheme not in ("http", "https"):
        return False
    if port and port != "*" and port != {"https": "443", "http": "80"}.get(r.scheme):
        return False
    if r.host is None:
        return False
    if host.startswith("*."):
        return r.host.endswith(host[1:])
    return r.host == host


def allows(policy: str, request: Request, page_origin: str) -> bool:
    """True when the policy lets the browser make this request."""
    parsed = parse_policy(policy)
    if request.inline_style:
        style = _sources(parsed, "style-src")
        if style is not None and "'unsafe-inline'" not in [x.lower() for x in style]:
            return False  # the whole style attribute / <style> block is ignored
    sources = _sources(parsed, request.directive or "default-src")
    if sources is None:
        return True
    if any(x.lower() == "'none'" for x in sources):
        return False
    return any(_matches(src, request.url, page_origin) for src in sources)
