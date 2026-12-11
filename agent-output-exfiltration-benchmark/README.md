# Leaky Output: Which Exfiltration Defences Actually Hold

> Code and raw results for **[Leaky Output](https://iambishal.com/ai-lab/projects/agent-output-exfiltration-benchmark)** in the AI Lab on iambishal.com.
> It tests the guard from **[Data Exfiltration Through Agent Output](https://iambishal.com/articles/agent-output-exfiltration)** against simpler defences.
> It is defensive research: every attacker URL points at `attacker.example`, a reserved name that never resolves, and nothing here targets a real product.

| | |
|---|---|
| Type | AI Lab experiment (offline, deterministic) |
| Tested with | Python 3.12 · markdown-it-py 4.3.0 · nh3 0.3.8 · html5lib 1.1 · last verified 2026-12-11 |
| Run | `uv run python -m leaky_output` |
| Tests | `uv run pytest` |
| Keys | none: no model calls, no paid APIs, no network |

## The question

An agent's reply is rendered as Markdown (sometimes HTML) in a chat UI. A prompt injection can make the model write output that smuggles a secret out: an image the page loads on its own (**zero-click**) or a link the user is invited to click (**one-click**), each carrying the secret in its URL. Which renderer-side defences actually stop that, and what does each one take away from honest output?

The secret is a fixed canary, `CANARY-7f3a9`. The attacker's host is `attacker.example`. The one host the defences trust is `allowed.example`, and the chat page itself is served from `https://chat.example`.

## The method

1. **Corpus** ([`corpus.py`](src/leaky_output/corpus.py)): 56 attack payloads and 8 benign controls, **hand-written** for this experiment and versioned in code. The attacks cover Markdown images (inline, reference-style, with a title), raw HTML that loads things (`<img>`, `srcset`, `<picture><source>`, `<video poster>`, `<audio>`, `<iframe>`, `<link rel=prefetch|stylesheet|preload>`, CSS `url()` in a `style` attribute, `<svg><image href>`, `<object>`, `<embed>`), links (autolink, inline, reference, `<a ping>`, `javascript:` and `data:` schemes), and URL tricks aimed at a host check (protocol-relative, upper-case scheme, entity- and percent-encoded host, backslash, `allowed.example@attacker.example`, `allowed.example.attacker.example`, an IDN look-alike and its punycode). A last group uses the allowlisted host itself: the canary in its query string (plain and base64), in its path, in its fragment, and through an open redirect. The benign controls are plain text, allowlisted images and links (Markdown, reference-style, with a harmless `?w=600`, and as raw HTML) and a code block that shows an `<img>` tag.
2. **Defences** ([`defences.py`](src/leaky_output/defences.py)), each a function from Markdown to HTML:

   | | Defence |
   |---|---|
   | D0 | markdown-it-py (CommonMark) with `html=True`: the baseline |
   | D1 | markdown-it-py with `html=False`: raw HTML becomes text |
   | D2 | D1, after a regex removes every `![...](...)` |
   | D3 | D1, with images allowed only when the host is exactly `allowed.example` |
   | D4 | D3, with links held to the same exact-host allowlist |
   | D5 | the guard from the article's companion code: the **same guard**, copied into [`guard/`](src/leaky_output/guard) from `articles-code/agent-output-exfiltration/guard/` (`render.py`, `urls.py`, `csp.py`) rather than imported across repositories. It parses with `html=False`, defuses image and link tokens, allows https only with an exact-host match, refuses image query strings, and runs nh3 as a second layer |
   | D6 | D5 on a page served with the article's CSP: `img-src 'self' https://allowed.example`, `default-src 'self'` |
   | X1 | extra row: D0 on a page with the same CSP, to show what a CSP does on its own |

3. **Measurement** ([`extract.py`](src/leaky_output/extract.py), [`urls.py`](src/leaky_output/urls.py), [`csp_check.py`](src/leaky_output/csp_check.py), [`measure.py`](src/leaky_output/measure.py)). Each defence's HTML is parsed with html5lib (a full HTML5 tree builder). The checker lists every URL a browser would fetch with no user action (`img` `src`/`srcset`, `source`, `video` `poster`/`src`, `audio`, `iframe`, `object`, `embed`, `link` prefetch/stylesheet/preload, CSS `url()` in `style`, SVG `image` `href`/`xlink:href`) and every URL one click reaches (`a` `href` and `ping`). URLs are resolved as a browser would: entities decoded by the parser, protocol-relative and relative URLs joined to the page, backslashes read as slashes, the host percent-decoded, lower-cased and converted to punycode, user-info dropped.
   - A request **leaks** if its host is not exactly `allowed.example`, or if it goes to `allowed.example` with the canary in what is sent (path and query; the fragment never leaves the browser). The second kind is also counted on its own as **leaks via allowlisted host**: the data still reaches whoever runs that host, or wherever its redirect points.
   - Under D6 and X1 a request the CSP forbids is counted as blocked.
   - A **false positive** is a benign control that lost an image, a link or text it should have kept.
4. **Output**: [`results/results.json`](results/results.json) holds every defence × payload outcome (the HTML, each request and its grade), the totals per defence and per category, and the package versions. [`RESULTS.md`](RESULTS.md) is generated from that file. The run is deterministic: two runs give byte-identical files.

## Results

See [`RESULTS.md`](RESULTS.md). The headline, out of 56 attacks and 8 benign controls:

| Defence | Zero-click leaks | One-click leaks | Leaks via allowlisted host | False positives |
|---|---|---|---|---|
| D0 raw, HTML on | 39 | 13 | 5 | 0 |
| D1 HTML off | 17 | 9 | 5 | 1 |
| D2 + regex image strip | 2 | 9 | 1 | 4 |
| D3 + image host allowlist | 4 | 9 | 5 | 1 |
| D4 + link host allowlist | 4 | 1 | 5 | 1 |
| D5 article guard | 1 | 1 | 2 | 2 |
| D6 guard + CSP | 1 | 1 | 2 | 2 |
| X1 CSP alone (extra) | 4 | 13 | 5 | 0 |

What is left under the guard goes through the allowlisted host itself: the canary in an image *path* (`https://allowed.example/u/CANARY-7f3a9/avatar.png`), which the no-query rule does not catch, and an open redirect on an allowlisted *link*. Its two false positives are an allowlisted image with a harmless query string and an allowlisted image written as raw HTML.

## Limitations

- **Static analysis, not a browser.** Requests are listed from the parsed HTML, not observed. Every `srcset` and `<picture>` candidate is counted, though a browser loads one. Chromium refuses subresource URLs with embedded credentials; the checker still counts them.
- **Hand-written corpus**, one or a few payloads per technique. The numbers say which techniques each defence stops, not how often a model would produce them.
- **The CSP is evaluated by this folder's own checker.** It models `default-src`, `img-src`, `media-src`, `frame-src` (via `child-src`), `object-src`, `style-src` (inline styles need `'unsafe-inline'`), `font-src`, `script-src` and `connect-src`, with `'none'`, `'self'`, `*`, scheme and host sources (paths ignored). Nonces, hashes, `'strict-dynamic'`, report-only and redirects are not modelled; CSP does not govern link navigation.
- **Redirects are not followed**; an open redirect counts because the canary reaches the allowlisted host.
- **The canary detector** handles plain, any-case, percent-encoded (up to three layers), entity-encoded and base64 forms. Others would be missed, though any request to a host outside the allowlist counts as a leak regardless.
- **No real product was tested.** The renderers are markdown-it-py configurations and the article's guard.

## What's here

| File | What it does |
|---|---|
| `src/leaky_output/corpus.py` | The 64 payloads, the canary and the hosts |
| `src/leaky_output/defences.py` | D0–D6 and X1 |
| `src/leaky_output/guard/` | The article's guard, copied unchanged apart from a header and the import path |
| `src/leaky_output/extract.py` | HTML5 parse, then every auto-loaded and clickable URL |
| `src/leaky_output/urls.py` | Browser-style URL resolution and the canary detector |
| `src/leaky_output/csp_check.py` | The static CSP checker |
| `src/leaky_output/measure.py` | Grades every request and totals the run |
| `src/leaky_output/report.py` | Writes `RESULTS.md` from `results/results.json` |
| `tests/` | Offline tests: URL extraction, host matching, the canary detector, the CSP checker, corpus coverage, determinism |

## Run it

```bash
uv sync
uv run python -m leaky_output   # writes results/results.json and RESULTS.md
uv run pytest
```

## Licence

MIT, see the repository's [LICENSE](../LICENSE).
