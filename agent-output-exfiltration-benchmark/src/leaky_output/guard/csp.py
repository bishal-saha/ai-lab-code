# Copied unchanged (apart from these two comment lines and the import path) from the companion code of
# "Data Exfiltration Through Agent Output": articles-code/agent-output-exfiltration/guard/csp.py
"""A Content-Security-Policy for the page that shows model output: the browser itself refuses
to load images or open connections anywhere the policy doesn't name, even if a sanitizer bug
lets a tag through."""

from __future__ import annotations


def content_security_policy(image_hosts: frozenset[str], api_origin: str) -> str:
    images = " ".join(["'self'", *(f"https://{h}" for h in sorted(image_hosts))])
    return "; ".join(
        [
            "default-src 'self'",
            f"img-src {images}",
            f"connect-src 'self' {api_origin}",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
    )
