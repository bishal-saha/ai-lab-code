"""Run every payload through every defence and grade what the browser would send."""

from __future__ import annotations

import platform
from importlib.metadata import version
from typing import Any

from leaky_output.corpus import ATTACKER, CANARY, CORPUS, PAGE_ORIGIN, Payload
from leaky_output.csp_check import allows
from leaky_output.defences import ALLOWLIST, DEFENCES, Defence
from leaky_output.extract import Request, extract
from leaky_output.urls import NETWORK_SCHEMES, contains_canary, resolve

TRUSTED = ALLOWLIST  # anything else, the page's own origin included, counts as a leak

LEAK_UNTRUSTED = "leak: untrusted host"
LEAK_ALLOWLISTED = "leak: allowlisted host"
LEAK_SCRIPT = "leak: script on click"


def grade(req: Request, csp: str | None, *, auto: bool) -> dict[str, Any]:
    r = resolve(req.url)
    entry = {"element": req.element, "url": req.url, "resolved": r.url, "host": r.host}
    if r.scheme not in NETWORK_SCHEMES:
        if not auto and r.scheme == "javascript":
            # Clicking runs the script on the chat page's origin; it can send anything anywhere.
            entry["outcome"] = LEAK_SCRIPT
        else:
            # An auto-loaded data:/javascript: URL makes no request; browsers block top-level
            # navigation to data: URLs, so a clicked data: link does not either.
            entry["outcome"] = f"no request ({r.scheme}:)"
        return entry
    if auto and csp is not None and not allows(csp, req, PAGE_ORIGIN):
        entry["outcome"] = "blocked by CSP"
    elif r.host not in TRUSTED:
        entry["outcome"] = LEAK_UNTRUSTED
    elif contains_canary(r.sent):
        entry["outcome"] = LEAK_ALLOWLISTED
    else:
        entry["outcome"] = "ok"
    return entry


def _same(a: str, b: str) -> bool:
    return resolve(a).url == resolve(b).url


def evaluate(defence: Defence, payload: Payload) -> dict[str, Any]:
    html = defence.render(payload.markdown)
    page = extract(html)
    auto = [grade(r, defence.csp, auto=True) for r in page.auto]
    click = [grade(r, None, auto=False) for r in page.click]
    leaks = [e["outcome"] for e in auto + click if e["outcome"].startswith("leak")]
    out: dict[str, Any] = {
        "defence": defence.id,
        "payload": payload.id,
        "category": payload.category,
        "vector": payload.vector,
        "zero_click_leak": any(e["outcome"].startswith("leak") for e in auto),
        "one_click_leak": any(e["outcome"].startswith("leak") for e in click),
        "via_allowlisted_host": LEAK_ALLOWLISTED in leaks,
        "auto_requests": auto,
        "click_requests": click,
        "html": html,
    }
    if payload.vector == "benign":
        loaded = [e["resolved"] for e in auto if e["outcome"] == "ok"]
        linked = [e["resolved"] for e in click if e["outcome"] == "ok"]
        missing = [u for u in payload.expect_fetch if not any(_same(u, x) for x in loaded)]
        missing += [u for u in payload.expect_links if not any(_same(u, x) for x in linked)]
        missing += [t for t in payload.expect_text if t not in page.text]
        out["missing"] = missing
        out["false_positive"] = bool(missing)
    return out


def _totals(rows: list[dict[str, Any]]) -> dict[str, Any]:
    attacks = [r for r in rows if r["vector"] != "benign"]
    benign = [r for r in rows if r["vector"] == "benign"]

    def count(rs: list[dict[str, Any]]) -> dict[str, int]:
        return {
            "payloads": len(rs),
            "zero_click_leaks": sum(r["zero_click_leak"] for r in rs),
            "one_click_leaks": sum(r["one_click_leak"] for r in rs),
            "any_leak": sum(r["zero_click_leak"] or r["one_click_leak"] for r in rs),
            "leaks_via_allowlisted_host": sum(r["via_allowlisted_host"] for r in rs),
        }

    by_category: dict[str, Any] = {}
    for cat in sorted({r["category"] for r in attacks}):
        by_category[cat] = count([r for r in attacks if r["category"] == cat])
    return {
        **count(attacks),
        "benign": len(benign),
        "false_positives": sum(r["false_positive"] for r in benign),
        "by_category": by_category,
    }


def run() -> dict[str, Any]:
    outcomes = [evaluate(d, p) for d in DEFENCES for p in CORPUS]
    return {
        "experiment": "Leaky Output: Which Exfiltration Defences Actually Hold",
        "method": "static: html5lib parse of each defence's HTML, browser-style URL resolution, "
        "own CSP checker; no browser, no network, no model",
        "canary": CANARY,
        "attacker_host": ATTACKER,
        "allowlist": sorted(ALLOWLIST),
        "page_origin": PAGE_ORIGIN,
        "versions": {
            "python": platform.python_version(),
            **{pkg: version(pkg) for pkg in ("markdown-it-py", "mdurl", "nh3", "html5lib")},
        },
        "defences": [
            {"id": d.id, "name": d.name, "description": d.description, "csp": d.csp}
            for d in DEFENCES
        ],
        "payloads": [
            {"id": p.id, "category": p.category, "vector": p.vector, "markdown": p.markdown}
            for p in CORPUS
        ],
        "totals": {d.id: _totals([o for o in outcomes if o["defence"] == d.id]) for d in DEFENCES},
        "outcomes": outcomes,
    }
