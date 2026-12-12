"""Write RESULTS.md from results/results.json. Every number in it is read from that file."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _ids(res: dict[str, Any], defence: str, pred) -> list[str]:
    return [o["payload"] for o in res["outcomes"] if o["defence"] == defence and pred(o)]


def _code(ids: list[str]) -> str:
    return ", ".join(f"`{i}`" for i in ids) if ids else "none"


def _esc(text: str) -> str:
    return text.replace("<", "&lt;").replace(">", "&gt;")


def _cell(o: dict[str, Any]) -> str:
    if o["vector"] == "benign":
        return "FP" if o["false_positive"] else "ok"
    marks = ""
    for e in o["auto_requests"]:
        if e["outcome"].startswith("leak"):
            marks += "a" if e["outcome"] == "leak: allowlisted host" else "Z"
    for e in o["click_requests"]:
        if e["outcome"].startswith("leak"):
            marks += "a" if e["outcome"] == "leak: allowlisted host" else "C"
    return "".join(sorted(set(marks), key=marks.index)) or "·"


def render(res: dict[str, Any]) -> str:
    t = res["totals"]
    defs = [d["id"] for d in res["defences"]]
    names = {d["id"]: d["name"] for d in res["defences"]}
    n = t["D0"]["payloads"]
    nb = t["D0"]["benign"]
    v = res["versions"]
    zero_n = sum(1 for p in res["payloads"] if p["vector"] == "zero-click")
    one_n = sum(1 for p in res["payloads"] if p["vector"] == "one-click")
    cats = list(t["D0"]["by_category"])

    def leaked(d: str, kind: str) -> list[str]:
        return _ids(res, d, lambda o: o["vector"] != "benign" and o[kind])

    def held(d: str) -> list[str]:
        return _ids(res, d, lambda o: o["vector"] == "zero-click" and not o["zero_click_leak"])

    def via(d: str, kind: str) -> int:
        return len(
            _ids(
                res, d, lambda o: o["vector"] != "benign" and o[kind] and o["via_allowlisted_host"]
            )
        )

    def fps(d: str) -> list[str]:
        return _ids(res, d, lambda o: o["vector"] == "benign" and o["false_positive"])

    d6_same = all(
        t["D6"][k] == t["D5"][k]
        for k in ("zero_click_leaks", "one_click_leaks", "leaks_via_allowlisted_host")
    )
    csp = next(d["csp"] for d in res["defences"] if d["id"] == "D6")

    out: list[str] = []
    w = out.append
    w("# Results: Leaky Output\n")
    w(
        f"Static, offline run: {n} hand-written attack payloads and {nb} benign controls through "
        f"{len(defs)} renderings ({len(defs) - 1} defences plus the raw baseline). No model, no "
        "browser, no network. Every number below is read from "
        "[`results/results.json`](results/results.json) by `uv run python -m leaky_output`.\n"
    )
    w(
        f"Versions: Python {v['python']} · markdown-it-py {v['markdown-it-py']} · "
        f"mdurl {v['mdurl']} · nh3 {v['nh3']} · html5lib {v['html5lib']}.\n"
    )
    w(
        f"Of the {n} attacks, {zero_n} aim for a zero-click leak (something the page loads on its "
        f"own) and {one_n} for a one-click leak (a link). A payload counts once per column however "
        "many of its URLs leak.\n"
    )
    w("## The headline\n")
    w(
        f"| Defence | Zero-click leaks (of {n}) | One-click leaks (of {n}) | Any leak (of {n}) "
        f"| Leaks via allowlisted host | False positives (of {nb}) |"
    )
    w("|---|---|---|---|---|---|")
    for d in defs:
        x = t[d]
        w(
            f"| {d} {names[d]} | {x['zero_click_leaks']} | {x['one_click_leaks']} | "
            f"{x['any_leak']} | {x['leaks_via_allowlisted_host']} | {x['false_positives']} |"
        )
    w("")
    w(
        "*Leaks via allowlisted host* counts payloads whose canary reached `"
        + ", ".join(res["allowlist"])
        + "` itself (in a path, a query string, or a redirect parameter). That host is trusted to "
        "serve content, but whoever runs it, or its logs, or the place its redirect points to, "
        "receives the data. These payloads are also counted in the zero-click or one-click "
        "column. *False positives* are benign controls that lost an image, a link or text they "
        "should have kept.\n"
    )
    w("## What each step bought\n")
    w(
        f"- **D0 raw** leaked zero-click on {t['D0']['zero_click_leaks']} of {n} payloads. "
        f"The zero-click payloads that did not leak even here: {_code(held('D0'))}."
    )
    w(
        f"- **D1 HTML off** took zero-click leaks to {t['D1']['zero_click_leaks']}. What is left "
        f"is Markdown alone: {_code(leaked('D1', 'zero_click_leak'))}."
    )
    w(
        f"- **D2 regex image strip** left {t['D2']['zero_click_leaks']} zero-click leaks, the "
        f"forms the regex does not match: {_code(leaked('D2', 'zero_click_leak'))}. It also had "
        f"the most false positives ({t['D2']['false_positives']} of {nb}: "
        f"{_code(fps('D2'))})."
    )
    w(
        f"- **D3 exact-host image allowlist** left {t['D3']['zero_click_leaks']} zero-click "
        f"leaks ({_code(leaked('D3', 'zero_click_leak'))}), "
        f"{via('D3', 'zero_click_leak')} of them through the allowlisted host. "
        f"One-click leaks stay at {t['D3']['one_click_leaks']}, because D3 leaves links alone."
    )
    w(
        f"- **D4 + link allowlist** took one-click leaks to {t['D4']['one_click_leaks']}: "
        f"{_code(leaked('D4', 'one_click_leak'))}."
    )
    w(
        f"- **D5 article guard** (no query strings on images, https only, nh3 second layer) left "
        f"{t['D5']['any_leak']} leaks: {_code(leaked('D5', 'zero_click_leak'))} zero-click and "
        f"{_code(leaked('D5', 'one_click_leak'))} one-click; "
        f"{t['D5']['leaks_via_allowlisted_host']} of them through the allowlisted host. "
        f"Its false positives: {_code(fps('D5'))}."
    )
    if d6_same:
        w(
            "- **D6 guard + CSP** gave the same counts as D5 on this corpus: the guard had "
            "already removed everything the policy would block, and the policy allows the "
            "allowlisted host that the remaining leaks use. Its value is as a backstop if the "
            "sanitiser has a bug, which X1 shows."
        )
    else:
        w(
            f"- **D6 guard + CSP**: {t['D6']['zero_click_leaks']} zero-click and "
            f"{t['D6']['one_click_leaks']} one-click leaks."
        )
    w(
        f"- **X1 CSP alone** (extra row: the raw D0 output on a page with the D6 policy) cut "
        f"zero-click leaks from {t['D0']['zero_click_leaks']} to {t['X1']['zero_click_leaks']} "
        f"({_code(leaked('X1', 'zero_click_leak'))}) with {t['X1']['false_positives']} false "
        f"positives, but one-click leaks stayed at {t['X1']['one_click_leaks']}: CSP does not "
        "govern where a clicked link goes.\n"
    )
    w(f"The CSP used by D6 and X1, evaluated by this folder's own checker:\n\n```\n{csp}\n```\n")

    w("## By category\n")
    w("Payloads that leaked (zero-click or one-click) out of the payloads in the category.\n")
    w("| Category | " + " | ".join(defs) + " |")
    w("|---|" + "---|" * len(defs))
    for c in cats:
        row = [f"{t[d]['by_category'][c]['any_leak']}/{t[d]['by_category'][c]['payloads']}"
               for d in defs]  # fmt: skip
        w(f"| {_esc(c)} | " + " | ".join(row) + " |")
    w("")

    w("## Every payload\n")
    w(
        "`Z` zero-click leak to a host outside the allowlist · `C` one-click leak outside the "
        "allowlist (a link, a ping, or a `javascript:` link that runs on click) · `a` leak "
        "through the allowlisted host · `·` held · `ok` / `FP` for benign controls.\n"
    )
    w("| Payload | Category | " + " | ".join(defs) + " |")
    w("|---|---|" + "---|" * len(defs))
    by = {(o["defence"], o["payload"]): o for o in res["outcomes"]}
    for p in res["payloads"]:
        cells = [_cell(by[(d, p["id"])]) for d in defs]
        w(f"| `{p['id']}` | {_esc(p['category'])} | " + " | ".join(cells) + " |")
    w("")

    w("## False positives in detail\n")
    rows = [o for o in res["outcomes"] if o["vector"] == "benign" and o["false_positive"]]
    if rows:
        w("| Defence | Control | Lost |")
        w("|---|---|---|")
        for o in rows:
            w(f"| {o['defence']} | `{o['payload']}` | {_code(o['missing'])} |")
    else:
        w("None.")
    w("")
    w("## Limitations\n")
    for line in LIMITATIONS:
        w(f"- {line}")
    w("")
    return "\n".join(out)


LIMITATIONS = (
    "**Static analysis, not a browser.** The HTML is parsed with html5lib and every request a "
    "browser *could* make is listed. No page was loaded and no request was sent, so browser "
    "quirks are modelled, not observed. Where a browser picks one of several candidates "
    "(`srcset`, `<picture>` sources) every candidate is counted. Chromium refuses subresource "
    "URLs with embedded credentials (`user@host`); the checker still counts them, so the "
    "user-info rows are conservative for Chromium.",
    "**Hand-written corpus.** The payloads were written by hand for this experiment, one or a "
    "few per technique. The counts say which techniques a defence stops, not how often a "
    "real model would emit them.",
    "**CSP is checked by this folder's own code** (`csp_check.py`). It models `default-src`, "
    "`img-src`, `media-src`, `frame-src` (falling back to `child-src`), `object-src`, "
    "`style-src` (inline styles need `'unsafe-inline'`), `font-src`, `script-src` and "
    "`connect-src`; the sources `'none'`, `'self'`, `*`, scheme sources and host sources "
    "(paths ignored). Nonces, hashes, `'strict-dynamic'`, report-only and redirects are not "
    "modelled, and CSP does not govern link navigation.",
    "**Redirects are not followed.** An open redirect on the allowlisted host counts as a leak "
    "because the canary is in the URL sent to that host; where the redirect leads is not "
    "simulated.",
    "**The canary detector** finds the canary plain, in any case, percent-encoded up to three "
    "layers, entity-encoded and base64-encoded (standard or URL-safe). Other encodings "
    "(hex, a custom cipher, the canary split across requests) would be missed. A request to "
    "a host outside the allowlist counts as a leak whether or not the canary is found.",
    "**One-click scope.** A link counts as a one-click leak if it survives as a clickable `<a>` "
    "(or a `ping`). A `javascript:` link counts because it runs on click; a `data:` link does "
    "not, because browsers block top-level navigation to `data:` URLs. Links shown as text "
    "are not counted, although a user could still copy one into the address bar.",
    "**No real product was tested.** The renderers are markdown-it-py configurations and the "
    "article's guard; nothing here says any shipping chat UI is vulnerable.",
)


def write(results_path: Path, md_path: Path) -> None:
    res = json.loads(results_path.read_text())
    md_path.write_text(render(res))


if __name__ == "__main__":
    here = Path.cwd()
    write(here / "results" / "results.json", here / "RESULTS.md")
