"""Tier 2 coding tasks: functions whose specs hide edge cases.

Same shape as tier 1 (`CodeSpec`): a spec, a reference solution, an input generator and
hand-picked edge cases. Tier 2 shows three public examples (the validator runs them) and grades
on the edge cases plus 15 generated cases.
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from typing import Any

from route.code_specs import CodeSpec

SEMVER_REF = """
def semver_compare(a, b):
    def parse(v):
        v = v.split("+", 1)[0]
        core, _, pre = v.partition("-")
        return tuple(int(x) for x in core.split(".")), (pre.split(".") if pre else [])

    (na, pa), (nb, pb) = parse(a), parse(b)
    if na != nb:
        return -1 if na < nb else 1
    if not pa and not pb:
        return 0
    if not pa:
        return 1
    if not pb:
        return -1
    for x, y in zip(pa, pb):
        if x == y:
            continue
        xd, yd = x.isdigit(), y.isdigit()
        if xd and yd:
            return -1 if int(x) < int(y) else 1
        if xd:
            return -1
        if yd:
            return 1
        return -1 if x < y else 1
    if len(pa) == len(pb):
        return 0
    return -1 if len(pa) < len(pb) else 1
"""

CSV_REF = """
def parse_csv_line(line):
    fields, i, n = [], 0, len(line)
    while True:
        if i < n and line[i] == '"':
            i += 1
            buf = []
            while True:
                if i >= n:
                    raise ValueError("unterminated quoted field")
                c = line[i]
                if c == '"':
                    if i + 1 < n and line[i + 1] == '"':
                        buf.append('"')
                        i += 2
                        continue
                    i += 1
                    break
                buf.append(c)
                i += 1
            fields.append("".join(buf))
            if i == n:
                return fields
            if line[i] != ",":
                raise ValueError("text after a closing quote")
            i += 1
        else:
            j = line.find(",", i)
            if j == -1:
                fields.append(line[i:])
                return fields
            fields.append(line[i:j])
            i = j + 1
"""

GLOB_REF = """
import re

def glob_match(pattern, s):
    out, i, n = [], 0, len(pattern)
    while i < n:
        c = pattern[i]
        if c == "*":
            out.append(".*")
        elif c == "?":
            out.append(".")
        elif c == "[":
            j = pattern.find("]", i + 1)
            if j == -1:
                out.append(re.escape("["))
            else:
                body = pattern[i + 1 : j]
                neg = body.startswith("!")
                if neg:
                    body = body[1:]
                parts, k = [], 0
                while k < len(body):
                    if k + 2 < len(body) and body[k + 1] == "-":
                        parts.append(re.escape(body[k]) + "-" + re.escape(body[k + 2]))
                        k += 3
                    else:
                        parts.append(re.escape(body[k]))
                        k += 1
                out.append("[" + ("^" if neg else "") + "".join(parts) + "]")
                i = j
        else:
            out.append(re.escape(c))
        i += 1
    return re.fullmatch("".join(out), s, re.S) is not None
"""

EXPR_REF = """
def eval_expr(s):
    toks, i = [], 0
    while i < len(s):
        c = s[i]
        if c.isspace():
            i += 1
            continue
        if c.isdigit():
            j = i
            while j < len(s) and s[j].isdigit():
                j += 1
            toks.append(int(s[i:j]))
            i = j
            continue
        toks.append(c)
        i += 1
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else None

    def expr():
        nonlocal pos
        v = term()
        while peek() in ("+", "-"):
            op = toks[pos]
            pos += 1
            r = term()
            v = v + r if op == "+" else v - r
        return v

    def term():
        nonlocal pos
        v = unary()
        while peek() in ("*", "/"):
            op = toks[pos]
            pos += 1
            r = unary()
            if op == "*":
                v *= r
            else:
                q = abs(v) // abs(r)
                v = q if (v >= 0) == (r >= 0) else -q
        return v

    def unary():
        nonlocal pos
        if peek() in ("+", "-"):
            op = toks[pos]
            pos += 1
            v = unary()
            return -v if op == "-" else v
        if peek() == "(":
            pos += 1
            v = expr()
            pos += 1
            return v
        v = toks[pos]
        pos += 1
        return v

    return expr()
"""

PATH_REF = """
def normalize_path(p):
    absolute = p.startswith("/")
    out = []
    for part in p.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if out and out[-1] != "..":
                out.pop()
            elif not absolute:
                out.append("..")
        else:
            out.append(part)
    s = "/".join(out)
    if absolute:
        return "/" + s
    return s or "."
"""

BUSINESS_REF = """
from datetime import date, timedelta

def business_days(start, end, holidays):
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    if b < a:
        return -business_days(end, start, holidays)
    hs = {date.fromisoformat(h) for h in holidays}
    n, d = 0, a
    while d < b:
        if d.weekday() < 5 and d not in hs:
            n += 1
        d += timedelta(days=1)
    return n
"""

AMOUNT_REF = """
from decimal import ROUND_HALF_UP, Decimal

def format_amount(s, decimals):
    v = Decimal(s).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    if v == 0:
        v = abs(v)
    sign = "-" if v < 0 else ""
    text = f"{abs(v):.{decimals}f}"
    whole, _, frac = text.partition(".")
    groups = []
    while len(whole) > 3:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    groups.insert(0, whole)
    return sign + ",".join(groups) + ("." + frac if decimals > 0 else "")
"""

ROOMS_REF = """
def min_rooms(intervals):
    events = []
    for s, e in intervals:
        events.append((s, 1))
        events.append((e, -1))
    events.sort()
    cur = best = 0
    for _, d in events:
        cur += d
        best = max(best, cur)
    return best
"""

LRU_REF = """
from collections import OrderedDict

def lru_misses(capacity, accesses):
    cache, misses = OrderedDict(), 0
    for a in accesses:
        if a in cache:
            cache.move_to_end(a)
            continue
        misses += 1
        if capacity == 0:
            continue
        if len(cache) >= capacity:
            cache.popitem(last=False)
        cache[a] = True
    return misses
"""

JUSTIFY_REF = """
def justify(words, width):
    lines, i = [], 0
    while i < len(words):
        j, length = i, len(words[i])
        while j + 1 < len(words) and length + 1 + len(words[j + 1]) <= width:
            j += 1
            length += 1 + len(words[j])
        line_words = words[i : j + 1]
        if j == len(words) - 1 or len(line_words) == 1:
            line = " ".join(line_words)
            lines.append(line + " " * (width - len(line)))
        else:
            gaps = len(line_words) - 1
            spaces = width - sum(len(w) for w in line_words)
            base, extra = divmod(spaces, gaps)
            line = ""
            for k, w in enumerate(line_words[:-1]):
                line += w + " " * (base + (1 if k < extra else 0))
            lines.append(line + line_words[-1])
        i = j + 1
    return lines
"""

ROMAN_STRICT_REF = """
import re

def is_valid_roman(s):
    return bool(s) and re.fullmatch(r"M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})", s) is not None
"""

TOPO_REF = """
import heapq

def topo_order(n, edges):
    succ = [set() for _ in range(n)]
    indeg = [0] * n
    for u, v in edges:
        if v not in succ[u]:
            succ[u].add(v)
            indeg[v] += 1
    heap = [i for i in range(n) if indeg[i] == 0]
    heapq.heapify(heap)
    out = []
    while heap:
        u = heapq.heappop(heap)
        out.append(u)
        for v in succ[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                heapq.heappush(heap, v)
    if len(out) != n:
        raise ValueError("cycle")
    return out
"""

QUERY_REF = """
def parse_query(qs):
    hexd = "0123456789abcdefABCDEF"

    def dec(t):
        t = t.replace("+", " ")
        out, i = bytearray(), 0
        while i < len(t):
            if t[i] == "%" and i + 2 < len(t) and t[i + 1] in hexd and t[i + 2] in hexd:
                out.append(int(t[i + 1 : i + 3], 16))
                i += 3
            else:
                out.extend(t[i].encode())
                i += 1
        return out.decode("utf-8", errors="replace")

    res = {}
    for seg in qs.split("&"):
        if not seg:
            continue
        k, _, v = seg.partition("=")
        res.setdefault(dec(k), []).append(dec(v))
    return res
"""

NEXT_PERM_REF = """
def next_permutation(nums):
    a = list(nums)
    i = len(a) - 2
    while i >= 0 and a[i] >= a[i + 1]:
        i -= 1
    if i < 0:
        return sorted(a)
    j = len(a) - 1
    while a[j] <= a[i]:
        j -= 1
    a[i], a[j] = a[j], a[i]
    a[i + 1 :] = reversed(a[i + 1 :])
    return a
"""

SPLIT_REF = """
def split_bill(total_cents, weights):
    w_sum = sum(weights)
    shares = [total_cents * w // w_sum for w in weights]
    rem = sorted(((total_cents * w % w_sum, -i) for i, w in enumerate(weights)), reverse=True)
    for _, neg_i in rem[: total_cents - sum(shares)]:
        shares[-neg_i] += 1
    return shares
"""


# --- generators -----------------------------------------------------------------------------


def _semver(rng: random.Random) -> str:
    core = f"{rng.randint(0, 2)}.{rng.randint(0, 10)}.{rng.randint(0, 3)}"
    pre = rng.choice(
        ["", "", "alpha", "alpha.1", "alpha.beta", "beta", "beta.2", "beta.11", "rc.1", "1", "2"]
    )
    build = rng.choice(["", "", "+build.5", "+001"])
    return core + (f"-{pre}" if pre else "") + build


def _semver_pair(rng: random.Random) -> list[Any]:
    a = _semver(rng)
    b = (
        a.split("-")[0].split("+")[0] + rng.choice(["", "-alpha", "-beta.2", "-rc.1", "-1", "+x"])
        if rng.random() < 0.5
        else _semver(rng)
    )
    return [a, b]


def _csv(rng: random.Random) -> list[Any]:
    pool = ["a", "", "b c", "x,y", 'say "hi"', "1.5", " sp "]
    fields = [rng.choice(pool) for _ in range(rng.randint(1, 5))]
    parts = []
    for f in fields:
        if "," in f or '"' in f or rng.random() < 0.3:
            parts.append('"' + f.replace('"', '""') + '"')
        else:
            parts.append(f)
    line = ",".join(parts)
    roll = rng.random()
    if roll < 0.12 and '"' in line:
        line = line[: line.rindex('"')]  # unterminated
    elif roll < 0.2:
        line = '"ab"c,' + line  # text after a closing quote
    return [line]


def _glob(rng: random.Random) -> list[Any]:
    toks = ["a", "b", "c", "*", "?", "[ab]", "[!a]", "[a-b]", "["]
    pat = "".join(rng.choice(toks) for _ in range(rng.randint(1, 5)))
    if rng.random() < 0.5:  # a string built to match the pattern's shape (it may still miss)
        s = pat.replace("*", rng.choice(["", "ab", "c"])).replace("[ab]", "a").replace("[!a]", "c")
        s = "".join(rng.choice("abc") if c == "?" else c for c in s.replace("[a-b]", "b"))
    else:
        s = "".join(rng.choice("abc[") for _ in range(rng.randint(0, 5)))
    return [pat, s]


def _expr(rng: random.Random) -> list[Any]:
    def e(d: int) -> str:
        return rng.choice(["+", "-"]).join(t(d) for _ in range(rng.randint(1, 3))).lstrip("+")

    def t(d: int) -> str:
        return rng.choice(["*", "/"]).join(u(d) for _ in range(rng.randint(1, 2)))

    def u(d: int) -> str:
        pre = rng.choice(["", "", "-", "- "])
        if d > 0 and rng.random() < 0.35:
            return f"{pre}({e(d - 1)})"
        return f"{pre}{rng.randint(0, 30)}"

    return [e(2).replace("+-", "+ -").replace("--", "- -")]


def _path(rng: random.Random) -> list[Any]:
    parts = [rng.choice(["a", "b", "..", ".", "", "c"]) for _ in range(rng.randint(1, 7))]
    return [rng.choice(["", "/", "//"]) + "/".join(parts)]


def _biz(rng: random.Random) -> list[Any]:
    a = date(2026, 1, 1) + timedelta(days=rng.randint(0, 700))
    b = a + timedelta(days=rng.randint(-20, 40))
    hol = [(a + timedelta(days=rng.randint(-5, 40))).isoformat() for _ in range(rng.randint(0, 4))]
    return [a.isoformat(), b.isoformat(), hol]


def _amount(rng: random.Random) -> list[Any]:
    whole = rng.choice([0, 5, 999, 1000, 12345, 999999, 1234567])
    frac = "".join(rng.choice("0123456789") for _ in range(rng.randint(0, 4)))
    sign = rng.choice(["", "", "-"])
    s = f"{sign}{whole}" + (f".{frac}" if frac else "")
    if rng.random() < 0.2:
        s = f"{sign}{whole}.5"
    return [s, rng.choice([0, 1, 2, 2, 3])]


def _rooms(rng: random.Random) -> list[Any]:
    out = []
    for _ in range(rng.randint(0, 8)):
        s = rng.randint(0, 20)
        out.append([s, s + rng.randint(1, 6)])
    return [out]


def _lru(rng: random.Random) -> list[Any]:
    return [rng.randint(0, 4), [rng.randint(1, 6) for _ in range(rng.randint(0, 14))]]


def _justify(rng: random.Random) -> list[Any]:
    width = rng.randint(6, 16)
    words = [
        "".join(rng.choice("abcdefg") for _ in range(rng.randint(1, min(width, 7))))
        for _ in range(rng.randint(1, 9))
    ]
    return [words, width]


ROMANS = [
    "IIII",
    "IC",
    "IL",
    "XM",
    "VX",
    "MMMM",
    "CMC",
    "XCX",
    "IVI",
    "DD",
    "LL",
    "VV",
    "IIV",
    "MCMXCIV",
    "MMXXVI",
    "CDXLIV",
    "XLIX",
    "IX",
    "",
]


def _roman_strict(rng: random.Random) -> list[Any]:
    if rng.random() < 0.5:
        return [rng.choice(ROMANS)]
    return ["".join(rng.choice("IVXLCDM") for _ in range(rng.randint(1, 6)))]


def _topo(rng: random.Random) -> list[Any]:
    n = rng.randint(1, 7)
    edges = []
    for _ in range(rng.randint(0, 10)):
        u, v = rng.randrange(n), rng.randrange(n)
        if u != v and (u < v or rng.random() < 0.15):
            edges.append([u, v])
    return [n, edges]


def _query(rng: random.Random) -> list[Any]:
    toks = [
        "a=1",
        "b=",
        "c",
        "a=2",
        "x+y=z+w",
        "k%3Dv=%41b",
        "%zz=1",
        "q=%2",
        "",
        "p=%E2%82%AC",
        "n=a%26b",
    ]
    return ["&".join(rng.choice(toks) for _ in range(rng.randint(1, 5)))]


def _perm(rng: random.Random) -> list[Any]:
    return [[rng.randint(1, 4) for _ in range(rng.randint(0, 6))]]


def _split(rng: random.Random) -> list[Any]:
    ws = [rng.randint(0, 9) for _ in range(rng.randint(1, 6))]
    if sum(ws) == 0:
        ws[0] = 1
    return [rng.randint(0, 100_000), ws]


SPECS2: list[CodeSpec] = [
    CodeSpec(
        "semver",
        "hard",
        "semver_compare",
        "def semver_compare(a: str, b: str) -> int",
        "Compare two valid Semantic Versioning 2.0.0 strings; return -1 if a < b, 0 if equal, 1 if "
        "a > b. MAJOR.MINOR.PATCH compare numerically. A version with a pre-release (after '-') is "
        "lower than the same version without one. Pre-release identifiers (dot-separated) compare "
        "left to right: two numeric identifiers numerically, two alphanumeric ones in ASCII order, and "
        "a numeric identifier is lower than an alphanumeric one; if all shared identifiers are equal, "
        "the shorter list is lower. Build metadata (after '+') is ignored.",
        SEMVER_REF,
        _semver_pair,
        [
            ["1.0.0", "1.0.0+x"],
            ["1.0.0-alpha", "1.0.0"],
            ["1.0.0-alpha.1", "1.0.0-alpha.beta"],
            ["1.0.0-2", "1.0.0-11"],
            ["1.0.0-rc.1", "1.0.0-rc.1.1"],
            ["1.10.0", "1.9.9"],
        ],
    ),
    CodeSpec(
        "csv-line",
        "hard",
        "parse_csv_line",
        "def parse_csv_line(line: str) -> list[str]",
        "Split one CSV line into fields. Fields are separated by commas. A field that starts with a "
        "double quote is quoted: it runs to the matching closing quote, commas inside it are literal, "
        "and two double quotes in a row inside it stand for one literal quote. After a closing quote "
        "the next character must be a comma or the end of the line, otherwise raise ValueError; a "
        "quoted field that is never closed also raises ValueError. Unquoted fields are taken verbatim "
        "(no trimming; a quote in the middle of an unquoted field is literal). An empty line is one "
        "empty field.",
        CSV_REF,
        _csv,
        [[""], [","], ['"a,b",c'], ['"a""b"'], ['"x"y'], ['"open'], ['a"b,c'], ['" a ",']],
        ("ValueError",),
    ),
    CodeSpec(
        "glob",
        "hard",
        "glob_match",
        "def glob_match(pattern: str, s: str) -> bool",
        "Return True if the whole string s matches the glob pattern. '*' matches any run of "
        "characters (including none), '?' matches exactly one character, and '[...]' matches one "
        "character from a set: the set may contain single characters and ranges like 'a-c', and a "
        "leading '!' negates it. A '[' with no closing ']' later in the pattern is a literal '['. "
        "Every other character matches itself. Sets in the tests are never empty.",
        GLOB_REF,
        _glob,
        [
            ["*", ""],
            ["a*", "a"],
            ["[!a]", "a"],
            ["[a-c]?", "bz"],
            ["a[", "a["],
            ["[", "["],
            ["*a*b", "xaxb"],
        ],
    ),
    CodeSpec(
        "expr",
        "hard",
        "eval_expr",
        "def eval_expr(s: str) -> int",
        "Evaluate an integer arithmetic expression with non-negative integer literals, the binary "
        "operators + - * /, unary minus and plus (which may repeat, as in '- -3'), parentheses and "
        "arbitrary spaces. * and / bind tighter than + and -; operators of equal precedence group "
        "left to right; unary operators bind tighter than any binary one. / is integer division that "
        "truncates toward zero (so -7/2 is -3). The tests never divide by zero. Do not use eval.",
        EXPR_REF,
        _expr,
        [["-7/2"], ["2*-3"], ["- -4"], ["1-2-3"], ["(1+2)*3"], ["8/3/2"], ["-(2+3)*2"]],
    ),
    CodeSpec(
        "normpath",
        "hard",
        "normalize_path",
        "def normalize_path(p: str) -> str",
        "Normalize a POSIX path without touching the filesystem. Collapse repeated slashes, drop '.' "
        "components, and let '..' remove the previous component. In an absolute path (one that starts "
        "with '/', however many) a '..' at the root is dropped and the result starts with exactly one "
        "'/'. In a relative path, '..' components that cannot be resolved are kept at the front. No "
        "trailing slash except for the root '/'. An empty result for a relative path is '.'.",
        PATH_REF,
        _path,
        [[""], ["/"], ["//a//b/"], ["/../a"], ["../../a/.."], ["a/../.."], ["./."]],
    ),
    CodeSpec(
        "business-days",
        "hard",
        "business_days",
        "def business_days(start: str, end: str, holidays: list[str]) -> int",
        "Dates are ISO strings (YYYY-MM-DD). Count the dates d with start <= d < end that are Monday "
        "to Friday and not in holidays (holidays may repeat or fall on weekends). If end is before "
        "start, return the negative of business_days(end, start, holidays).",
        BUSINESS_REF,
        _biz,
        [
            ["2026-03-02", "2026-03-02", []],
            ["2026-03-06", "2026-03-09", []],
            ["2026-03-09", "2026-03-02", []],
            ["2026-03-02", "2026-03-09", ["2026-03-04", "2026-03-04", "2026-03-07"]],
        ],
    ),
    CodeSpec(
        "format-amount",
        "hard",
        "format_amount",
        "def format_amount(s: str, decimals: int) -> str",
        "s is a decimal number as a string (optional leading '-', digits, optional '.' and digits). "
        "Round it to `decimals` places (0 to 3) with halves rounded away from zero, then format with a "
        "comma between every group of three digits in the whole part, a leading '-' for negatives, "
        "exactly `decimals` digits after the point (no point at all when decimals is 0). A result that "
        "rounds to zero has no minus sign. Do not use float.",
        AMOUNT_REF,
        _amount,
        [["-0.004", 2], ["1234.5", 0], ["-1234.5", 0], ["999.995", 2], ["0", 3], ["1000000", 1]],
    ),
    CodeSpec(
        "rooms",
        "easy",
        "min_rooms",
        "def min_rooms(intervals: list[list[int]]) -> int",
        "Each interval [start, end) with start < end is a meeting. Return the minimum number of rooms "
        "so that no two overlapping meetings share a room. A meeting that ends at time t frees its "
        "room for one that starts at t.",
        ROOMS_REF,
        _rooms,
        [[[]], [[[1, 3], [3, 5]]], [[[1, 5], [2, 3], [3, 4]]]],
    ),
    CodeSpec(
        "lru",
        "easy",
        "lru_misses",
        "def lru_misses(capacity: int, accesses: list[int]) -> int",
        "Simulate a least-recently-used cache of the given capacity (0 or more) over the access "
        "sequence and return the number of misses. A hit makes the item most recently used; a miss "
        "inserts it, evicting the least recently used item if the cache is full. With capacity 0 every "
        "access is a miss.",
        LRU_REF,
        _lru,
        [[0, [1, 1]], [1, [1, 2, 1]], [2, [1, 2, 1, 3, 2]], [3, []]],
    ),
    CodeSpec(
        "justify",
        "hard",
        "justify",
        "def justify(words: list[str], width: int) -> list[str]",
        "Full text justification. Pack words greedily into lines of at most `width` characters with at "
        "least one space between words (every word is at most width long). Every line must be exactly "
        "`width` characters. In each line except the last, spread the spaces between words as evenly "
        "as possible, giving the leftmost gaps one extra space when they do not divide evenly; a line "
        "with a single word is left-justified and padded with spaces on the right. The last line is "
        "left-justified with single spaces and padded on the right.",
        JUSTIFY_REF,
        _justify,
        [
            [["a"], 3],
            [["ab", "c", "d"], 4],
            [["what", "must", "be", "acknowledgment", "shall", "be"], 16],
        ],
    ),
    CodeSpec(
        "roman-strict",
        "hard",
        "is_valid_roman",
        "def is_valid_roman(s: str) -> bool",
        "Return True only if s is a canonical uppercase Roman numeral for a number from 1 to 3999: M "
        "at most three times, then the hundreds, tens and units each written in standard form (for "
        "example 4 is IV, never IIII; 49 is XLIX, never IL; 990 is CMXC, never XM). The empty string "
        "is not valid.",
        ROMAN_STRICT_REF,
        _roman_strict,
        [["IIII"], ["IL"], ["MCMXCIV"], [""], ["MMMM"], ["XLIX"], ["CMC"]],
    ),
    CodeSpec(
        "topo",
        "hard",
        "topo_order",
        "def topo_order(n: int, edges: list[list[int]]) -> list[int]",
        "Nodes are 0..n-1; each edge [u, v] means u must come before v (edges may repeat). Return the "
        "lexicographically smallest ordering of all nodes that respects every edge. If no ordering "
        "exists (there is a cycle), raise ValueError.",
        TOPO_REF,
        _topo,
        [[1, []], [3, [[2, 0]]], [3, [[0, 1], [1, 0]]], [4, [[3, 1], [3, 1], [2, 0]]]],
        ("ValueError",),
    ),
    CodeSpec(
        "query",
        "hard",
        "parse_query",
        "def parse_query(qs: str) -> dict[str, list[str]]",
        "Parse a URL query string (without the leading '?'). Split on '&' and skip empty segments. "
        "Each segment is key=value split at the first '='; a segment with no '=' has the value ''. In "
        "keys and values, '+' means a space and %XX (two hex digits, either case) is a byte; decode the "
        "bytes as UTF-8, replacing invalid sequences with U+FFFD. A '%' not followed by two hex digits "
        "is kept literally. Return a dict from each key to the list of its values in order.",
        QUERY_REF,
        _query,
        [[""], ["a=1&a=2"], ["c"], ["%zz=%4"], ["x+y=%41%62"], ["k=a=b"]],
    ),
    CodeSpec(
        "next-perm",
        "easy",
        "next_permutation",
        "def next_permutation(nums: list[int]) -> list[int]",
        "Return the next permutation of nums in lexicographic order, as a new list. If nums is already "
        "the last permutation, return the first one (sorted ascending). nums may contain duplicates and "
        "may be empty.",
        NEXT_PERM_REF,
        _perm,
        [[[]], [[1]], [[3, 2, 1]], [[1, 1, 5]], [[1, 5, 1]]],
    ),
    CodeSpec(
        "split-bill",
        "hard",
        "split_bill",
        "def split_bill(total_cents: int, weights: list[int]) -> list[int]",
        "Split total_cents among people in proportion to non-negative integer weights (their sum is "
        "positive). Each person first gets floor(total_cents * weight / sum_of_weights). The cents left "
        "over go one each to the people with the largest remainders of total_cents * weight modulo "
        "sum_of_weights; ties go to the earlier person. Return the list of shares.",
        SPLIT_REF,
        _split,
        [[100, [1, 1, 1]], [0, [2, 3]], [5, [0, 1]], [10, [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1]]],
    ),
]

assert len({s.key for s in SPECS2}) == len(SPECS2)
