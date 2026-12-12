# Copied unchanged (apart from these two comment lines and the import path) from the companion code of
# "Data Exfiltration Through Agent Output": articles-code/agent-output-exfiltration/guard/urls.py
"""One host check shared by the renderer and the fetch tool."""

from __future__ import annotations

from urllib.parse import urlsplit


def host_allowed(url: str, allowed_hosts: frozenset[str], *, allow_relative: bool = False) -> bool:
    """True when the URL is https and its host is exactly one of the allowed hosts.

    urlsplit's hostname drops any user:password@ prefix and lowercases, so
    "https://docs.example.com@evil.test/" is judged by evil.test, and
    "https://docs.example.com.evil.test/" is not docs.example.com.
    """
    parts = urlsplit(url.strip())
    if not parts.scheme and not parts.netloc:
        return allow_relative  # a path on our own origin
    if parts.scheme != "https" or parts.username or parts.password:
        return False
    try:
        port = parts.port
    except ValueError:
        return False
    return parts.hostname in allowed_hosts and port in (None, 443)
