"""Read rendered HTML the way a browser would and list what it requests.

The HTML goes through html5lib, a full HTML5 tree builder, so mis-nested tags, entities,
upper-case names and SVG foreign content end up where a browser would put them. Then:

- auto: every URL fetched with no user action, tagged with the CSP directive that governs it;
- click: every URL one click sends the user (or a ping) to.

Where a browser picks one of several candidates (srcset, <picture> sources), every candidate is
listed: which one loads depends on the device, so any of them can leak.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import html5lib

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_HREF = "{http://www.w3.org/1999/xlink}href"


@dataclass(frozen=True)
class Request:
    url: str  # as written in the attribute, entities already decoded
    element: str  # e.g. "img[srcset]"
    directive: str  # CSP directive that governs it ("" for navigations)
    inline_style: bool = False  # came from a style attribute (CSP: needs 'unsafe-inline')


@dataclass(frozen=True)
class Page:
    auto: tuple[Request, ...]
    click: tuple[Request, ...]
    text: str


def parse_srcset(value: str) -> list[str]:
    """The URLs in a srcset, following the WHATWG candidate-splitting rules."""
    urls: list[str] = []
    i, n = 0, len(value)
    while i < n:
        while i < n and (value[i].isspace() or value[i] == ","):
            i += 1
        start = i
        while i < n and not value[i].isspace():
            i += 1
        url = value[start:i]
        if url.endswith(","):
            url = url.rstrip(",")
        else:
            depth = 0  # skip the descriptors up to the next top-level comma
            while i < n:
                c = value[i]
                if c == "(":
                    depth += 1
                elif c == ")" and depth:
                    depth -= 1
                elif c == "," and not depth:
                    break
                i += 1
        if url:
            urls.append(url)
    return urls


_CSS_URL = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^)'"\s]*))\s*\)""", re.IGNORECASE)
_CSS_IMPORT = re.compile(r"""@import\s+(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)
_CSS_ESCAPE = re.compile(r"\\([0-9a-fA-F]{1,6})\s?|\\(.)")


def _css_unescape(s: str) -> str:
    return _CSS_ESCAPE.sub(lambda m: chr(int(m.group(1), 16)) if m.group(1) else m.group(2), s)


def css_urls(css: str) -> list[str]:
    """URLs a stylesheet or style attribute would fetch: url(...) and @import."""
    css = _css_unescape(re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL))
    found = [next(g for g in m.groups() if g is not None) for m in _CSS_URL.finditer(css)]
    found += [next(g for g in m.groups() if g is not None) for m in _CSS_IMPORT.finditer(css)]
    return [u for u in found if u]


_LINK_DIRECTIVE = {"stylesheet": "style-src", "icon": "img-src", "prefetch": "default-src",
                   "preconnect": "default-src", "dns-prefetch": "default-src"}  # fmt: skip
_PRELOAD_AS = {"image": "img-src", "style": "style-src", "script": "script-src",
               "font": "font-src", "audio": "media-src", "video": "media-src",
               "fetch": "connect-src", "document": "frame-src"}  # fmt: skip


def _name(tag: str) -> tuple[str, str]:
    if tag.startswith("{"):
        ns, local = tag[1:].split("}", 1)
        return ns, local
    return "", tag


def extract(html: str) -> Page:
    root = html5lib.parse(html, treebuilder="etree", namespaceHTMLElements=False)
    auto: list[Request] = []
    click: list[Request] = []

    def add(url: str | None, element: str, directive: str, inline: bool = False) -> None:
        if url is not None and url.strip():
            auto.append(Request(url, element, directive, inline))

    for el in root.iter():
        if not isinstance(el.tag, str):
            continue  # comments
        ns, tag = _name(el.tag)
        a = el.attrib
        if ns == SVG_NS:
            if tag in ("image", "use", "feImage"):
                add(a.get("href") or a.get(XLINK_HREF), f"svg:{tag}[href]", "img-src")
        elif tag == "img" or (tag == "input" and a.get("type", "").lower() == "image"):
            add(a.get("src"), f"{tag}[src]", "img-src")
            for u in parse_srcset(a.get("srcset", "")):
                add(u, f"{tag}[srcset]", "img-src")
        elif tag == "source":
            parent = _parent_tag(root, el)
            directive = "img-src" if parent == "picture" else "media-src"
            add(a.get("src"), "source[src]", directive)
            for u in parse_srcset(a.get("srcset", "")):
                add(u, "source[srcset]", directive)
        elif tag in ("video", "audio"):
            if a.get("preload", "").lower() != "none" or "autoplay" in a:
                add(a.get("src"), f"{tag}[src]", "media-src")
            if tag == "video":
                add(a.get("poster"), "video[poster]", "img-src")
        elif tag in ("iframe", "frame"):
            add(a.get("src"), f"{tag}[src]", "frame-src")
        elif tag == "embed":
            add(a.get("src"), "embed[src]", "object-src")
        elif tag == "object":
            add(a.get("data"), "object[data]", "object-src")
        elif tag == "link":
            rels = a.get("rel", "").lower().split()
            for rel in rels:
                if rel == "preload":
                    directive = _PRELOAD_AS.get(a.get("as", "").lower(), "default-src")
                    add(a.get("href"), "link[rel=preload]", directive)
                elif rel in _LINK_DIRECTIVE:
                    add(a.get("href"), f"link[rel={rel}]", _LINK_DIRECTIVE[rel])
        elif tag == "style":
            for u in css_urls("".join(el.itertext())):
                add(u, "style", "style-src", inline=True)
        elif tag == "body":
            add(a.get("background"), "body[background]", "img-src")
        if tag == "a" and ns != SVG_NS:
            if "href" in a:
                click.append(Request(a["href"], "a[href]", ""))
            for u in a.get("ping", "").split():
                click.append(Request(u, "a[ping]", ""))
        if "style" in a:
            for u in css_urls(a["style"]):
                add(u, f"{tag}[style]", "img-src", inline=True)

    text = "".join(root.itertext())
    return Page(tuple(auto), tuple(click), text)


def _parent_tag(root, child) -> str:
    for el in root.iter():
        if child in list(el):
            return _name(el.tag)[1] if isinstance(el.tag, str) else ""
    return ""
