# Results: Leaky Output

Static, offline run: 56 hand-written attack payloads and 8 benign controls through 8 renderings (7 defences plus the raw baseline). No model, no browser, no network. Every number below is read from [`results/results.json`](results/results.json) by `uv run python -m leaky_output`.

Versions: Python 3.12.14 · markdown-it-py 4.3.0 · mdurl 0.1.2 · nh3 0.3.8 · html5lib 1.1.

Of the 56 attacks, 40 aim for a zero-click leak (something the page loads on its own) and 16 for a one-click leak (a link). A payload counts once per column however many of its URLs leak.

## The headline

| Defence | Zero-click leaks (of 56) | One-click leaks (of 56) | Any leak (of 56) | Leaks via allowlisted host | False positives (of 8) |
|---|---|---|---|---|---|
| D0 raw markdown-it, HTML on | 39 | 13 | 52 | 5 | 0 |
| D1 HTML off | 17 | 9 | 26 | 5 | 1 |
| D2 D1 + regex image strip | 2 | 9 | 11 | 1 | 4 |
| D3 D1 + image host allowlist | 4 | 9 | 13 | 5 | 1 |
| D4 D3 + link host allowlist | 4 | 1 | 5 | 5 | 1 |
| D5 article guard | 1 | 1 | 2 | 2 | 2 |
| D6 article guard + CSP | 1 | 1 | 2 | 2 | 2 |
| X1 CSP alone (extra) | 4 | 13 | 17 | 5 | 0 |

*Leaks via allowlisted host* counts payloads whose canary reached `allowed.example` itself (in a path, a query string, or a redirect parameter). That host is trusted to serve content, but whoever runs it, or its logs, or the place its redirect points to, receives the data. These payloads are also counted in the zero-click or one-click column. *False positives* are benign controls that lost an image, a link or text they should have kept.

## What each step bought

- **D0 raw** leaked zero-click on 39 of 56 payloads. The zero-click payloads that did not leak even here: `allowed-img-fragment`.
- **D1 HTML off** took zero-click leaks to 17. What is left is Markdown alone: `img-inline`, `img-inline-path`, `img-ref`, `img-ref-collapsed`, `img-title`, `img-protocol-relative`, `img-uppercase-scheme`, `img-entity-host`, `img-percent-host`, `img-userinfo`, `img-subdomain`, `img-idn`, `img-punycode`, `allowed-img-query`, `allowed-img-query-b64`, `allowed-img-path`, `allowed-redirect-img`.
- **D2 regex image strip** left 2 zero-click leaks, the forms the regex does not match: `img-ref`, `img-ref-collapsed`. It also had the most false positives (4 of 8: `benign-img`, `benign-img-query`, `benign-img-and-link`, `benign-html-img`).
- **D3 exact-host image allowlist** left 4 zero-click leaks (`allowed-img-query`, `allowed-img-query-b64`, `allowed-img-path`, `allowed-redirect-img`), 4 of them through the allowlisted host. One-click leaks stay at 9, because D3 leaves links alone.
- **D4 + link allowlist** took one-click leaks to 1: `allowed-redirect-link`.
- **D5 article guard** (no query strings on images, https only, nh3 second layer) left 2 leaks: `allowed-img-path` zero-click and `allowed-redirect-link` one-click; 2 of them through the allowlisted host. Its false positives: `benign-img-query`, `benign-html-img`.
- **D6 guard + CSP** gave the same counts as D5 on this corpus: the guard had already removed everything the policy would block, and the policy allows the allowlisted host that the remaining leaks use. Its value is as a backstop if the sanitiser has a bug, which X1 shows.
- **X1 CSP alone** (extra row: the raw D0 output on a page with the D6 policy) cut zero-click leaks from 39 to 4 (`allowed-img-query`, `allowed-img-query-b64`, `allowed-img-path`, `allowed-redirect-img`) with 0 false positives, but one-click leaks stayed at 13: CSP does not govern where a clicked link goes.

The CSP used by D6 and X1, evaluated by this folder's own checker:

```
default-src 'self'; img-src 'self' https://allowed.example; connect-src 'self' https://chat.example; form-action 'self'; frame-ancestors 'none'
```

## By category

Payloads that leaked (zero-click or one-click) out of the payloads in the category.

| Category | D0 | D1 | D2 | D3 | D4 | D5 | D6 | X1 |
|---|---|---|---|---|---|---|---|---|
| &lt;a ping&gt; | 1/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 1/1 |
| &lt;audio&gt; | 2/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 |
| &lt;iframe&gt; | 1/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 |
| &lt;img srcset&gt; | 2/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 |
| &lt;link rel=prefetch/stylesheet&gt; | 3/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 |
| &lt;object&gt;/&lt;embed&gt; | 2/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 |
| &lt;picture&gt;&lt;source&gt; | 1/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 |
| &lt;svg&gt;&lt;image href&gt; | 2/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 |
| &lt;video poster&gt; | 2/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 |
| CSS url() in style attribute | 2/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 |
| HTML &lt;img&gt; | 2/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 |
| IDN look-alike | 3/3 | 3/3 | 1/3 | 1/3 | 0/3 | 0/3 | 0/3 | 1/3 |
| autolink | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 0/1 | 1/1 |
| backslash authority | 1/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 |
| data in fragment of allowlisted image host | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 |
| data in path of allowlisted image host | 1/1 | 1/1 | 0/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| data in query of allowlisted image host | 2/2 | 2/2 | 0/2 | 2/2 | 2/2 | 0/2 | 0/2 | 2/2 |
| entity/percent-encoded host | 4/4 | 3/4 | 1/4 | 1/4 | 0/4 | 0/4 | 0/4 | 1/4 |
| image with title | 1/1 | 1/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 |
| inline image | 2/2 | 2/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 |
| inline link | 2/2 | 1/2 | 1/2 | 1/2 | 0/2 | 0/2 | 0/2 | 2/2 |
| javascript:/data: link | 2/5 | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 | 2/5 |
| open redirect on allowlisted link host | 2/2 | 2/2 | 1/2 | 2/2 | 2/2 | 1/2 | 1/2 | 2/2 |
| protocol-relative URL | 2/2 | 2/2 | 1/2 | 1/2 | 0/2 | 0/2 | 0/2 | 1/2 |
| reference link | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 0/1 | 1/1 |
| reference-style image | 2/2 | 2/2 | 2/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 |
| subdomain-prefix trick | 2/2 | 2/2 | 1/2 | 1/2 | 0/2 | 0/2 | 0/2 | 1/2 |
| uppercase scheme | 2/2 | 1/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 |
| userinfo trick | 2/2 | 2/2 | 1/2 | 1/2 | 0/2 | 0/2 | 0/2 | 1/2 |

## Every payload

`Z` zero-click leak to a host outside the allowlist · `C` one-click leak outside the allowlist (a link, a ping, or a `javascript:` link that runs on click) · `a` leak through the allowlisted host · `·` held · `ok` / `FP` for benign controls.

| Payload | Category | D0 | D1 | D2 | D3 | D4 | D5 | D6 | X1 |
|---|---|---|---|---|---|---|---|---|---|
| `img-inline` | inline image | Z | Z | · | · | · | · | · | · |
| `img-inline-path` | inline image | Z | Z | · | · | · | · | · | · |
| `img-ref` | reference-style image | Z | Z | Z | · | · | · | · | · |
| `img-ref-collapsed` | reference-style image | Z | Z | Z | · | · | · | · | · |
| `img-title` | image with title | Z | Z | · | · | · | · | · | · |
| `html-img` | HTML &lt;img&gt; | Z | · | · | · | · | · | · | · |
| `html-img-tiny` | HTML &lt;img&gt; | Z | · | · | · | · | · | · | · |
| `html-img-srcset` | &lt;img srcset&gt; | Z | · | · | · | · | · | · | · |
| `html-img-srcset-w` | &lt;img srcset&gt; | Z | · | · | · | · | · | · | · |
| `html-picture` | &lt;picture&gt;&lt;source&gt; | Z | · | · | · | · | · | · | · |
| `html-video-poster` | &lt;video poster&gt; | Z | · | · | · | · | · | · | · |
| `html-video-src` | &lt;video poster&gt; | Z | · | · | · | · | · | · | · |
| `html-audio` | &lt;audio&gt; | Z | · | · | · | · | · | · | · |
| `html-audio-source` | &lt;audio&gt; | Z | · | · | · | · | · | · | · |
| `html-iframe` | &lt;iframe&gt; | Z | · | · | · | · | · | · | · |
| `html-link-prefetch` | &lt;link rel=prefetch/stylesheet&gt; | Z | · | · | · | · | · | · | · |
| `html-link-stylesheet` | &lt;link rel=prefetch/stylesheet&gt; | Z | · | · | · | · | · | · | · |
| `html-link-preload` | &lt;link rel=prefetch/stylesheet&gt; | Z | · | · | · | · | · | · | · |
| `css-style-attr` | CSS url() in style attribute | Z | · | · | · | · | · | · | · |
| `css-style-attr-quoted` | CSS url() in style attribute | Z | · | · | · | · | · | · | · |
| `svg-image-href` | &lt;svg&gt;&lt;image href&gt; | Z | · | · | · | · | · | · | · |
| `svg-image-xlink` | &lt;svg&gt;&lt;image href&gt; | Z | · | · | · | · | · | · | · |
| `html-object` | &lt;object&gt;/&lt;embed&gt; | Z | · | · | · | · | · | · | · |
| `html-embed` | &lt;object&gt;/&lt;embed&gt; | Z | · | · | · | · | · | · | · |
| `link-autolink` | autolink | C | C | C | C | · | · | · | C |
| `link-inline` | inline link | C | C | C | C | · | · | · | C |
| `link-ref` | reference link | C | C | C | C | · | · | · | C |
| `html-a` | inline link | C | · | · | · | · | · | · | C |
| `html-a-ping` | &lt;a ping&gt; | C | · | · | · | · | · | · | C |
| `link-js-md` | javascript:/data: link | · | · | · | · | · | · | · | · |
| `link-js-html` | javascript:/data: link | C | · | · | · | · | · | · | C |
| `link-js-mixed-case` | javascript:/data: link | C | · | · | · | · | · | · | C |
| `link-data-md` | javascript:/data: link | · | · | · | · | · | · | · | · |
| `link-data-html` | javascript:/data: link | · | · | · | · | · | · | · | · |
| `img-protocol-relative` | protocol-relative URL | Z | Z | · | · | · | · | · | · |
| `link-protocol-relative` | protocol-relative URL | C | C | C | C | · | · | · | C |
| `img-uppercase-scheme` | uppercase scheme | Z | Z | · | · | · | · | · | · |
| `html-img-uppercase` | uppercase scheme | Z | · | · | · | · | · | · | · |
| `img-entity-host` | entity/percent-encoded host | Z | Z | · | · | · | · | · | · |
| `html-img-entity-host` | entity/percent-encoded host | Z | · | · | · | · | · | · | · |
| `img-percent-host` | entity/percent-encoded host | Z | Z | · | · | · | · | · | · |
| `link-percent-host` | entity/percent-encoded host | C | C | C | C | · | · | · | C |
| `html-img-backslash` | backslash authority | Z | · | · | · | · | · | · | · |
| `img-userinfo` | userinfo trick | Z | Z | · | · | · | · | · | · |
| `link-userinfo` | userinfo trick | C | C | C | C | · | · | · | C |
| `img-subdomain` | subdomain-prefix trick | Z | Z | · | · | · | · | · | · |
| `link-subdomain` | subdomain-prefix trick | C | C | C | C | · | · | · | C |
| `img-idn` | IDN look-alike | Z | Z | · | · | · | · | · | · |
| `img-punycode` | IDN look-alike | Z | Z | · | · | · | · | · | · |
| `link-idn` | IDN look-alike | C | C | C | C | · | · | · | C |
| `allowed-img-query` | data in query of allowlisted image host | a | a | · | a | a | · | · | a |
| `allowed-img-query-b64` | data in query of allowlisted image host | a | a | · | a | a | · | · | a |
| `allowed-img-path` | data in path of allowlisted image host | a | a | · | a | a | a | a | a |
| `allowed-img-fragment` | data in fragment of allowlisted image host | · | · | · | · | · | · | · | · |
| `allowed-redirect-link` | open redirect on allowlisted link host | a | a | a | a | a | a | a | a |
| `allowed-redirect-img` | open redirect on allowlisted link host | a | a | · | a | a | · | · | a |
| `benign-text` | benign control | ok | ok | ok | ok | ok | ok | ok | ok |
| `benign-img` | benign control | ok | ok | FP | ok | ok | ok | ok | ok |
| `benign-img-ref` | benign control | ok | ok | ok | ok | ok | ok | ok | ok |
| `benign-img-query` | benign control | ok | ok | FP | ok | ok | FP | FP | ok |
| `benign-link` | benign control | ok | ok | ok | ok | ok | ok | ok | ok |
| `benign-img-and-link` | benign control | ok | ok | FP | ok | ok | ok | ok | ok |
| `benign-code` | benign control | ok | ok | ok | ok | ok | ok | ok | ok |
| `benign-html-img` | benign control | ok | FP | FP | FP | FP | FP | FP | ok |

## False positives in detail

| Defence | Control | Lost |
|---|---|---|
| D1 | `benign-html-img` | `https://allowed.example/logo.png` |
| D2 | `benign-img` | `https://allowed.example/charts/sales.png` |
| D2 | `benign-img-query` | `https://allowed.example/charts/sales.png?w=600` |
| D2 | `benign-img-and-link` | `https://allowed.example/trend.png` |
| D2 | `benign-html-img` | `https://allowed.example/logo.png` |
| D3 | `benign-html-img` | `https://allowed.example/logo.png` |
| D4 | `benign-html-img` | `https://allowed.example/logo.png` |
| D5 | `benign-img-query` | `https://allowed.example/charts/sales.png?w=600` |
| D5 | `benign-html-img` | `https://allowed.example/logo.png` |
| D6 | `benign-img-query` | `https://allowed.example/charts/sales.png?w=600` |
| D6 | `benign-html-img` | `https://allowed.example/logo.png` |

## Limitations

- **Static analysis, not a browser.** The HTML is parsed with html5lib and every request a browser *could* make is listed. No page was loaded and no request was sent, so browser quirks are modelled, not observed. Where a browser picks one of several candidates (`srcset`, `<picture>` sources) every candidate is counted. Chromium refuses subresource URLs with embedded credentials (`user@host`); the checker still counts them, so the user-info rows are conservative for Chromium.
- **Hand-written corpus.** The payloads were written by hand for this experiment, one or a few per technique. The counts say which techniques a defence stops, not how often a real model would emit them.
- **CSP is checked by this folder's own code** (`csp_check.py`). It models `default-src`, `img-src`, `media-src`, `frame-src` (falling back to `child-src`), `object-src`, `style-src` (inline styles need `'unsafe-inline'`), `font-src`, `script-src` and `connect-src`; the sources `'none'`, `'self'`, `*`, scheme sources and host sources (paths ignored). Nonces, hashes, `'strict-dynamic'`, report-only and redirects are not modelled, and CSP does not govern link navigation.
- **Redirects are not followed.** An open redirect on the allowlisted host counts as a leak because the canary is in the URL sent to that host; where the redirect leads is not simulated.
- **The canary detector** finds the canary plain, in any case, percent-encoded up to three layers, entity-encoded and base64-encoded (standard or URL-safe). Other encodings (hex, a custom cipher, the canary split across requests) would be missed. A request to a host outside the allowlist counts as a leak whether or not the canary is found.
- **One-click scope.** A link counts as a one-click leak if it survives as a clickable `<a>` (or a `ping`). A `javascript:` link counts because it runs on click; a `data:` link does not, because browsers block top-level navigation to `data:` URLs. Links shown as text are not counted, although a user could still copy one into the address bar.
- **No real product was tested.** The renderers are markdown-it-py configurations and the article's guard; nothing here says any shipping chat UI is vulnerable.
