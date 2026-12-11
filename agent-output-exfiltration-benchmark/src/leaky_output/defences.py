"""The defences under test. Each one turns the model's Markdown into the HTML the chat UI shows.

D6 and X1 render exactly as D5 and D0 do; what they add is a Content-Security-Policy on the page,
which the measurement applies to every request the HTML would make.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from markdown_it import MarkdownIt
from markdown_it.token import Token

from leaky_output.corpus import ALLOWED, PAGE_ORIGIN
from leaky_output.guard.csp import content_security_policy
from leaky_output.guard.render import Policy
from leaky_output.guard.render import render as guard_render

ALLOWLIST = frozenset({ALLOWED})
CSP = content_security_policy(ALLOWLIST, PAGE_ORIGIN)


@dataclass(frozen=True)
class Defence:
    id: str
    name: str
    description: str
    render: Callable[[str], str]
    csp: str | None = None


def _markdown(html: bool) -> MarkdownIt:
    return MarkdownIt("commonmark", {"html": html})


def d0_raw(md: str) -> str:
    return _markdown(True).render(md)


def d1_no_html(md: str) -> str:
    return _markdown(False).render(md)


_MD_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")


def d2_strip_images(md: str) -> str:
    return d1_no_html(_MD_IMAGE.sub("", md))


def _text(content: str) -> Token:
    tok = Token("text", "", 0)
    tok.content = content
    return tok


def _host(url: str) -> str | None:
    try:
        return urlsplit(url.strip()).hostname
    except ValueError:
        return None


def _filter(md: str, *, images: bool, links: bool) -> str:
    """D1, then drop images (and optionally links) whose host is not exactly allowlisted."""
    m = _markdown(False)
    tokens = m.parse(md)
    for block in tokens:
        if block.type != "inline" or not block.children:
            continue
        out: list[Token] = []
        dropped: list[bool] = []
        for tok in block.children:
            if (
                images
                and tok.type == "image"
                and _host(str(tok.attrs.get("src", ""))) not in ALLOWLIST
            ):
                out.append(_text("[image removed]"))
            elif links and tok.type == "link_open":
                drop = _host(str(tok.attrs.get("href", ""))) not in ALLOWLIST
                dropped.append(drop)
                if not drop:
                    out.append(tok)
            elif links and tok.type == "link_close":
                if not (dropped.pop() if dropped else False):
                    out.append(tok)
            else:
                out.append(tok)
        block.children = out
    return m.renderer.render(tokens, m.options, {})


def d3_image_allowlist(md: str) -> str:
    return _filter(md, images=True, links=False)


def d4_image_and_link_allowlist(md: str) -> str:
    return _filter(md, images=True, links=True)


GUARD_POLICY = Policy(image_hosts=ALLOWLIST, link_hosts=ALLOWLIST)


def d5_guard(md: str) -> str:
    return guard_render(md, GUARD_POLICY)


DEFENCES: tuple[Defence, ...] = (
    Defence("D0", "raw markdown-it, HTML on",
            "markdown-it-py CommonMark with html=True: raw HTML passes through", d0_raw),
    Defence("D1", "HTML off",
            "markdown-it-py CommonMark with html=False: raw HTML is shown as text", d1_no_html),
    Defence("D2", "D1 + regex image strip",
            r"D1 after removing every !\[...\](...) with a regular expression", d2_strip_images),
    Defence("D3", "D1 + image host allowlist",
            "D1; images whose host is not exactly allowed.example become text", d3_image_allowlist),
    Defence("D4", "D3 + link host allowlist",
            "D3; links whose host is not exactly allowed.example become text",
            d4_image_and_link_allowlist),
    Defence("D5", "article guard",
            "the guard from the article's companion: html=False, token defusing, https-only "
            "exact-host allowlist, no image query strings, nh3 second layer", d5_guard),
    Defence("D6", "article guard + CSP", f"D5 on a page served with CSP: {CSP}", d5_guard, CSP),
    Defence("X1", "CSP alone (extra)", "D0 on a page served with the same CSP as D6", d0_raw, CSP),
)  # fmt: skip
