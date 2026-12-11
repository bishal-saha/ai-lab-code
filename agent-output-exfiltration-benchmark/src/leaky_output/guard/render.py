# Copied unchanged (apart from these two comment lines and the import path) from the companion code of
# "Data Exfiltration Through Agent Output": articles-code/agent-output-exfiltration/guard/render.py
"""Render model output as HTML without giving an injected prompt a way to send data out.

The model's Markdown is parsed (not regex-matched), so reference-style links, autolinks and
raw HTML are all seen the way a browser would see them. Then:
- an image loads only from an allowed host, and (by default) only without a query string,
  because ![x](https://allowed.example/pixel.png?d=SECRET) still carries the data;
- a link to a host that isn't allowed is shown as text with its full destination, not as a
  clickable link;
- raw HTML in the output is shown as text, never rendered;
- nh3 cleans the result as a second layer, with the same host rule on every src and href.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

import nh3
from markdown_it import MarkdownIt
from markdown_it.token import Token

from leaky_output.guard.urls import host_allowed

TAGS = {"p", "a", "img", "strong", "em", "code", "pre", "ul", "ol", "li", "blockquote", "br",
        "h1", "h2", "h3", "h4", "hr"}  # fmt: skip


@dataclass(frozen=True)
class Policy:
    image_hosts: frozenset[str] = frozenset()
    link_hosts: frozenset[str] = frozenset()
    image_query_allowed: bool = False


def _image_ok(src: str, policy: Policy) -> bool:
    if not host_allowed(src, policy.image_hosts):
        return False
    return policy.image_query_allowed or not urlsplit(src).query


def _text(content: str) -> Token:
    token = Token("text", "", 0)
    token.content = content
    return token


def _defuse(tokens: list[Token], policy: Policy) -> None:
    for block in tokens:
        if block.type != "inline" or not block.children:
            continue
        out: list[Token] = []
        opened: list[str | None] = []  # per open link: its href if blocked, else None
        for tok in block.children:
            if tok.type == "image" and not _image_ok(str(tok.attrs.get("src", "")), policy):
                host = urlsplit(str(tok.attrs.get("src", ""))).hostname or "unknown host"
                out.append(_text(f"[image blocked: {host}]"))
            elif tok.type == "link_open":
                href = str(tok.attrs.get("href", ""))
                blocked = not host_allowed(href, policy.link_hosts, allow_relative=True)
                opened.append(href if blocked else None)
                if not blocked:
                    out.append(tok)
            elif tok.type == "link_close":
                href = opened.pop() if opened else None
                # A blocked link keeps its text and shows where it would have gone.
                out.append(_text(f" ({href})") if href is not None else tok)
            else:
                out.append(tok)
        block.children = out


def render(markdown: str, policy: Policy) -> str:
    md = MarkdownIt("commonmark", {"html": False})  # raw HTML becomes text
    tokens = md.parse(markdown)
    _defuse(tokens, policy)
    html = md.renderer.render(tokens, md.options, {})

    def keep(tag: str, attr: str, value: str) -> str | None:  # the second layer
        if tag == "img" and attr == "src":
            return value if _image_ok(value, policy) else None
        if tag == "a" and attr == "href":
            return value if host_allowed(value, policy.link_hosts, allow_relative=True) else None
        return value

    return nh3.clean(
        html,
        tags=TAGS,
        attributes={"a": {"href"}, "img": {"src", "alt"}},
        attribute_filter=keep,
        url_schemes={"https"},
    )
