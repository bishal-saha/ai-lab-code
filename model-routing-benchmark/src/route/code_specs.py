"""The short-function coding tasks: a spec, a reference solution, and an input generator each.

A task's hidden tests are the reference's outputs on generated inputs plus hand-picked edge cases,
so a spec and its tests cannot drift apart. The reference source is also what the offline fake
returns as its "correct" answer, which is how the tests prove the grader accepts a right solution.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any


@dataclass
class CodeSpec:
    key: str
    difficulty: str
    fn: str
    signature: str
    spec: str
    ref_src: str
    gen: Callable[[random.Random], list[Any]]  # one argument list
    edges: list[list[Any]] = field(default_factory=list)
    raises: tuple[str, ...] = ()  # exception names a case may expect

    def reference(self) -> Callable[..., Any]:
        ns: dict[str, Any] = {}
        exec(self.ref_src, ns)
        return ns[self.fn]


def _word(rng: random.Random, alphabet: str, lo: int, hi: int) -> str:
    return "".join(rng.choice(alphabet) for _ in range(rng.randint(lo, hi)))


def _roman(n: int) -> str:
    vals = [
        (1000, "M"),
        (900, "CM"),
        (500, "D"),
        (400, "CD"),
        (100, "C"),
        (90, "XC"),
        (50, "L"),
        (40, "XL"),
        (10, "X"),
        (9, "IX"),
        (5, "V"),
        (4, "IV"),
        (1, "I"),
    ]
    out = []
    for v, s in vals:
        while n >= v:
            out.append(s)
            n -= v
    return "".join(out)


def _intervals(rng: random.Random) -> list[Any]:
    out = []
    for _ in range(rng.randint(0, 7)):
        a = rng.randint(0, 30)
        out.append([a, a + rng.randint(1, 6)])
    return [out]


def _topk(rng: random.Random) -> list[Any]:
    vocab = ["apple", "Banana", "cherry", "date", "fig", "it's", "GRAPE", "kiwi"]
    words = [rng.choice(vocab) for _ in range(rng.randint(1, 18))]
    seps = [" ", ", ", ". ", "! ", "\n", " -- "]
    text = "".join(w + rng.choice(seps) for w in words)
    return [text, rng.randint(1, 5)]


def _isbn10(rng: random.Random) -> list[Any]:
    digits = [rng.randint(0, 9) for _ in range(9)]
    check = (11 - sum((10 - i) * d for i, d in enumerate(digits)) % 11) % 11
    s = "".join(map(str, digits)) + ("X" if check == 10 else str(check))
    roll = rng.random()
    if roll < 0.3:
        i = rng.randrange(10)
        s = s[:i] + str((int(s[i]) + 1) % 10 if s[i].isdigit() else 3) + s[i + 1 :]
    elif roll < 0.45:
        s = s[:9] + "x" if s.endswith("X") else s[:-1] + "X"
    if rng.random() < 0.5:
        s = f"{s[0]}-{s[1:4]}-{s[4:9]}-{s[9]}"
    return [s]


def _isbn13(rng: random.Random) -> list[Any]:
    digits = [9, 7, rng.choice([8, 9])] + [rng.randint(0, 9) for _ in range(9)]
    check = (10 - sum(d * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits)) % 10) % 10
    s = "".join(map(str, digits)) + str(check)
    if rng.random() < 0.35:
        i = rng.randrange(13)
        s = s[:i] + str((int(s[i]) + 7) % 10) + s[i + 1 :]
    if rng.random() < 0.5:
        s = f"{s[:3]}-{s[3]}-{s[4:8]}-{s[8:12]}-{s[12]}"
    return [s]


def _matrix(rng: random.Random) -> list[Any]:
    r, c = rng.randint(1, 5), rng.randint(1, 5)
    return [[[rng.randint(0, 9) for _ in range(c)] for _ in range(r)]]


def _a_date(rng: random.Random) -> list[Any]:
    if rng.random() < 0.5:
        y = rng.choice([1900, 1996, 2000, 2023, 2024, 2100])
        m, d = rng.choice([(2, 28), (2, 29), (12, 31), (1, 1), (3, 1), (4, 30)])
        try:
            date(y, m, d)
        except ValueError:
            m, d = 2, 28
        return [y, m, d]
    dt = date(1890, 1, 2) + timedelta(days=rng.randint(0, 80_000))
    return [dt.year, dt.month, dt.day]


def _brackets(rng: random.Random, quotes: bool) -> list[Any]:
    alphabet = "()[]{}ab"
    if quotes:
        alphabet += '"\\'
    s = _word(rng, alphabet, 0, 14)
    if rng.random() < 0.4:  # build a balanced one
        pairs = ["()", "[]", "{}"] + (['"(]"', '"\\""'] if quotes else [])
        s = ""
        for _ in range(rng.randint(1, 4)):
            p = rng.choice(pairs)
            s = rng.choice([s + p, p[0] + s + p[1:] if len(p) == 2 else s + p])
    return [s]


def _luhn(rng: random.Random, dashes: bool) -> list[Any]:
    n = rng.randint(2, 16)
    body = [rng.randint(0, 9) for _ in range(n - 1)]
    total = 0
    for i, d in enumerate(reversed(body)):
        if i % 2 == 0:
            d *= 2
            d = d - 9 if d > 9 else d
        total += d
    s = "".join(map(str, body)) + str((10 - total % 10) % 10)
    if rng.random() < 0.35:
        i = rng.randrange(len(s))
        s = s[:i] + str((int(s[i]) + 1) % 10) + s[i + 1 :]
    sep = rng.choice([" ", "-"] if dashes else [" "])
    if rng.random() < 0.5 and len(s) > 4:
        s = sep.join(s[i : i + 4] for i in range(0, len(s), 4))
    if rng.random() < 0.1:
        s = s[:1] + "a" + s[1:]
    return [s]


def _ints(rng: random.Random, neg: bool) -> list[Any]:
    lo = -8 if neg else 0
    return [[rng.randint(lo, 15) for _ in range(rng.randint(0, 10))]]


CAMEL_PARTS = [
    "get",
    "HTTP",
    "Server",
    "Error",
    "json",
    "Id",
    "ID",
    "url",
    "2",
    "Parse",
    "XML",
    "v",
]


def _camel(rng: random.Random) -> list[Any]:
    parts = [rng.choice(CAMEL_PARTS) for _ in range(rng.randint(1, 4))]
    return ["".join(parts)]


def _rpn(rng: random.Random) -> list[Any]:
    """A random valid RPN expression (depth <= 3) with no division by zero."""

    def build(depth: int) -> tuple[list[str], int]:
        if depth == 0 or rng.random() < 0.3:
            v = rng.randint(-20, 20)
            return [str(v)], v
        lt, lv = build(depth - 1)
        rt, rv = build(depth - 1)
        op = rng.choice("+-*/")
        if op == "/" and rv == 0:
            op = "-"
        if op == "/":
            q = abs(lv) // abs(rv)
            v = q if (lv >= 0) == (rv >= 0) else -q  # either division rule keeps it nonzero-safe
        else:
            v = {"+": lv + rv, "-": lv - rv, "*": lv * rv}[op]
        return lt + rt + [op], v

    return [build(3)[0]]


def _wrap(rng: random.Random) -> list[Any]:
    words = [_word(rng, "abcdefgh", 1, 9) for _ in range(rng.randint(0, 9))]
    text = "".join(w + rng.choice([" ", "  ", "\n", " \t"]) for w in words)
    return [text, rng.randint(4, 12)]


def _duration(rng: random.Random, weeks: bool) -> list[Any]:
    units = (["w"] if weeks else []) + ["d", "h", "m", "s"]
    chosen = [u for u in units if rng.random() < 0.5] or ["m"]
    parts = [f"{rng.randint(0, 99)}{u}" for u in chosen]
    s = rng.choice(["", " "]).join(parts)
    roll = rng.random()
    if roll < 0.12:
        s = s + parts[0]  # repeated unit
    elif roll < 0.2:
        s = s.replace(chosen[0], "x", 1)
    elif roll < 0.28 and len(parts) > 1:
        s = parts[-1] + parts[0]  # wrong order
    return [s]


RLE_REF = """
def rle_encode(s):
    out, i = [], 0
    while i < len(s):
        j = i
        while j < len(s) and s[j] == s[i]:
            j += 1
        out.append(s[i] + str(j - i))
        i = j
    return "".join(out)
"""

RLE2_REF = """
def rle_encode(s):
    out, i = [], 0
    while i < len(s):
        j = i
        while j < len(s) and s[j] == s[i]:
            j += 1
        out.append(s[i] + (str(j - i) if j - i > 1 else ""))
        i = j
    return "".join(out)
"""

ROMAN_TO_INT_REF = """
def roman_to_int(s):
    v = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
    total = 0
    for i, ch in enumerate(s):
        if i + 1 < len(s) and v[ch] < v[s[i + 1]]:
            total -= v[ch]
        else:
            total += v[ch]
    return total
"""

INT_TO_ROMAN_REF = """
def int_to_roman(n):
    vals = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
            (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    out = []
    for v, s in vals:
        while n >= v:
            out.append(s)
            n -= v
    return "".join(out)
"""

DURATION_REF = """
import re

def parse_duration(s):
    m = re.fullmatch(r"\\s*(?:(\\d+)d)?\\s*(?:(\\d+)h)?\\s*(?:(\\d+)m)?\\s*(?:(\\d+)s)?\\s*", s)
    if not m or not any(m.groups()):
        raise ValueError(s)
    d, h, mi, se = (int(g) if g else 0 for g in m.groups())
    return ((d * 24 + h) * 60 + mi) * 60 + se
"""

DURATION_W_REF = """
import re

def parse_duration(s):
    m = re.fullmatch(r"\\s*(?:(\\d+)w)?\\s*(?:(\\d+)d)?\\s*(?:(\\d+)h)?\\s*(?:(\\d+)m)?\\s*(?:(\\d+)s)?\\s*", s)
    if not m or not any(m.groups()):
        raise ValueError(s)
    w, d, h, mi, se = (int(g) if g else 0 for g in m.groups())
    return (((w * 7 + d) * 24 + h) * 60 + mi) * 60 + se
"""

MERGE_REF = """
def merge_intervals(intervals):
    out = []
    for a, b in sorted(intervals):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out
"""

MERGE_HALF_OPEN_REF = """
def merge_intervals(intervals):
    out = []
    for a, b in sorted(intervals):
        if out and a < out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out
"""

TOPK_ALPHA_REF = """
import re
from collections import Counter

def top_k_words(text, k):
    words = re.findall(r"[a-z]+", text.lower())
    counts = Counter(words)
    return [w for w, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:k]]
"""

TOPK_FIRST_REF = """
import re
from collections import Counter

def top_k_words(text, k):
    words = re.findall(r"[a-z]+", text.lower())
    counts = Counter(words)
    first = {}
    for i, w in enumerate(words):
        first.setdefault(w, i)
    return [w for w, _ in sorted(counts.items(), key=lambda kv: (-kv[1], first[kv[0]]))[:k]]
"""

ISBN10_REF = """
def is_valid_isbn10(s):
    s = s.replace("-", "")
    if len(s) != 10 or not s[:9].isdigit() or not (s[9].isdigit() or s[9] == "X"):
        return False
    if not s[:9].isascii():
        return False
    vals = [int(c) for c in s[:9]] + [10 if s[9] == "X" else int(s[9])]
    return sum((10 - i) * v for i, v in enumerate(vals)) % 11 == 0
"""

ISBN13_REF = """
def is_valid_isbn13(s):
    s = s.replace("-", "")
    if len(s) != 13 or not s.isdigit() or not s.isascii():
        return False
    return sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(s)) % 10 == 0
"""

SPIRAL_REF = """
def spiral_order(matrix):
    out = []
    if not matrix or not matrix[0]:
        return out
    top, bottom, left, right = 0, len(matrix) - 1, 0, len(matrix[0]) - 1
    while top <= bottom and left <= right:
        for c in range(left, right + 1):
            out.append(matrix[top][c])
        for r in range(top + 1, bottom + 1):
            out.append(matrix[r][right])
        if top < bottom:
            for c in range(right - 1, left - 1, -1):
                out.append(matrix[bottom][c])
        if left < right:
            for r in range(bottom - 1, top, -1):
                out.append(matrix[r][left])
        top, bottom, left, right = top + 1, bottom - 1, left + 1, right - 1
    return out
"""

SPIRAL_CCW_REF = """
def spiral_order(matrix):
    out = []
    if not matrix or not matrix[0]:
        return out
    top, bottom, left, right = 0, len(matrix) - 1, 0, len(matrix[0]) - 1
    while top <= bottom and left <= right:
        for r in range(top, bottom + 1):
            out.append(matrix[r][left])
        for c in range(left + 1, right + 1):
            out.append(matrix[bottom][c])
        if left < right:
            for r in range(bottom - 1, top - 1, -1):
                out.append(matrix[r][right])
        if top < bottom:
            for c in range(right - 1, left, -1):
                out.append(matrix[top][c])
        top, bottom, left, right = top + 1, bottom - 1, left + 1, right - 1
    return out
"""

NEXT_DATE_REF = """
def next_date(y, m, d):
    leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
    days = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    if d < days:
        return (y, m, d + 1)
    if m < 12:
        return (y, m + 1, 1)
    return (y + 1, 1, 1)
"""

PREV_DATE_REF = """
def prev_date(y, m, d):
    if d > 1:
        return (y, m, d - 1)
    if m == 1:
        return (y - 1, 12, 31)
    leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
    days = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 2]
    return (y, m - 1, days)
"""

BALANCED_REF = """
def is_balanced(s):
    pairs = {")": "(", "]": "[", "}": "{"}
    stack = []
    for ch in s:
        if ch in "([{":
            stack.append(ch)
        elif ch in pairs:
            if not stack or stack.pop() != pairs[ch]:
                return False
    return not stack
"""

BALANCED_QUOTES_REF = """
def is_balanced(s):
    pairs = {")": "(", "]": "[", "}": "{"}
    stack, in_str, escaped = [], False, False
    for ch in s:
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\\\":
                escaped = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "([{":
            stack.append(ch)
        elif ch in pairs:
            if not stack or stack.pop() != pairs[ch]:
                return False
    return not stack and not in_str
"""

LUHN_REF = """
def luhn_valid(s):
    s = s.replace(" ", "")
    if len(s) < 2 or not s.isdigit() or not s.isascii():
        return False
    total = 0
    for i, c in enumerate(reversed(s)):
        d = int(c)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0
"""

LUHN_DASH_REF = LUHN_REF.replace(
    's = s.replace(" ", "")', 's = s.replace(" ", "").replace("-", "")'
)

RANGES_REF = """
def compress_ranges(nums):
    xs = sorted(set(nums))
    out, i = [], 0
    while i < len(xs):
        j = i
        while j + 1 < len(xs) and xs[j + 1] == xs[j] + 1:
            j += 1
        out.append(str(xs[i]) if i == j else f"{xs[i]}-{xs[j]}")
        i = j + 1
    return ",".join(out)
"""

RANGES_PAIRS_REF = """
def compress_ranges(nums):
    xs = sorted(set(nums))
    out, i = [], 0
    while i < len(xs):
        j = i
        while j + 1 < len(xs) and xs[j + 1] == xs[j] + 1:
            j += 1
        if j - i >= 2:
            out.append(f"{xs[i]}..{xs[j]}")
        else:
            out.extend(str(x) for x in xs[i : j + 1])
        i = j + 1
    return ",".join(out)
"""

CAMEL_REF = """
import re

def camel_to_snake(name):
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\\1_\\2", name)
    s = re.sub(r"([a-z0-9])([A-Z])", r"\\1_\\2", s)
    return s.lower()
"""

KEBAB_REF = """
import re

def camel_to_kebab(name):
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\\1-\\2", name)
    s = re.sub(r"([a-z0-9])([A-Z])", r"\\1-\\2", s)
    return s.lower()
"""

RPN_REF = """
def eval_rpn(tokens):
    stack = []
    for t in tokens:
        if t in ("+", "-", "*", "/"):
            b, a = stack.pop(), stack.pop()
            if t == "+":
                stack.append(a + b)
            elif t == "-":
                stack.append(a - b)
            elif t == "*":
                stack.append(a * b)
            else:
                q = abs(a) // abs(b)
                stack.append(q if (a >= 0) == (b >= 0) else -q)
        else:
            stack.append(int(t))
    return stack[0]
"""

RPN_FLOOR_REF = """
def eval_rpn(tokens):
    stack = []
    for t in tokens:
        if t in ("+", "-", "*", "/"):
            b, a = stack.pop(), stack.pop()
            stack.append({"+": lambda: a + b, "-": lambda: a - b,
                          "*": lambda: a * b, "/": lambda: a // b}[t]())
        else:
            stack.append(int(t))
    return stack[0]
"""

BASE_REF = """
def to_base(n, base):
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    if n == 0:
        return "0"
    sign, n = ("-", -n) if n < 0 else ("", n)
    out = []
    while n:
        n, r = divmod(n, base)
        out.append(digits[r])
    return sign + "".join(reversed(out))
"""

BASE_UPPER_REF = BASE_REF.replace("abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ")

WRAP_REF = """
def wrap(text, width):
    lines, cur = [], ""
    for w in text.split():
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= width:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines
"""

WRAP_SPLIT_REF = """
def wrap(text, width):
    words = []
    for w in text.split():
        while len(w) > width:
            words.append(w[:width])
            w = w[width:]
        words.append(w)
    lines, cur = [], ""
    for w in words:
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= width:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines
"""

DURATION_SPEC = (
    "Parse a duration string into a total number of seconds (an int). The string is a sequence of "
    "<non-negative integer><unit> parts. Units are {units}; each unit appears at most once and units "
    "appear in that order (largest first). Whitespace is allowed between parts and around the "
    "string. At least one part is required. Anything else (an unknown unit, a repeated unit, units "
    "out of order, an empty string, a number with no unit) must raise ValueError."
)

SPECS: list[CodeSpec] = [
    CodeSpec(
        "rle",
        "easy",
        "rle_encode",
        "def rle_encode(s: str) -> str",
        "Run-length encode a string of letters: each maximal run of one character becomes the "
        "character followed by the run length, e.g. 'aaabcc' -> 'a3b1c2'. The empty string encodes to ''.",
        RLE_REF,
        lambda r: [_word(r, "aab", 0, 12)],
        [[""], ["a"], ["abc"]],
    ),
    CodeSpec(
        "rle-omit-one",
        "easy",
        "rle_encode",
        "def rle_encode(s: str) -> str",
        "Run-length encode a string of letters: each maximal run of one character becomes the "
        "character followed by the run length, except that a run of length 1 is written as the "
        "character alone, e.g. 'aaabcc' -> 'a3bc2'. The empty string encodes to ''.",
        RLE2_REF,
        lambda r: [_word(r, "aab", 0, 12)],
        [[""], ["a"], ["abc"]],
    ),
    CodeSpec(
        "roman-to-int",
        "easy",
        "roman_to_int",
        "def roman_to_int(s: str) -> int",
        "Convert a valid uppercase Roman numeral (1 to 3999, standard subtractive notation) to an int.",
        ROMAN_TO_INT_REF,
        lambda r: [_roman(r.randint(1, 3999))],
        [["I"], ["MMMCMXCIX"], ["XLIV"]],
    ),
    CodeSpec(
        "int-to-roman",
        "easy",
        "int_to_roman",
        "def int_to_roman(n: int) -> str",
        "Convert an int from 1 to 3999 to an uppercase Roman numeral in standard subtractive notation "
        "(4 is 'IV', 9 is 'IX', 40 is 'XL', 90 is 'XC', 400 is 'CD', 900 is 'CM').",
        INT_TO_ROMAN_REF,
        lambda r: [r.randint(1, 3999)],
        [[1], [3999], [444], [1994]],
    ),
    CodeSpec(
        "duration",
        "hard",
        "parse_duration",
        "def parse_duration(s: str) -> int",
        DURATION_SPEC.format(units="d (days), h, m, s"),
        DURATION_REF,
        lambda r: _duration(r, False),
        [["1h30m"], ["  2d 3s "], [""], ["5"], ["1h1h"], ["30m1h"], ["0s"]],
        ("ValueError",),
    ),
    CodeSpec(
        "duration-weeks",
        "hard",
        "parse_duration",
        "def parse_duration(s: str) -> int",
        DURATION_SPEC.format(units="w (weeks), d (days), h, m, s"),
        DURATION_W_REF,
        lambda r: _duration(r, True),
        [["1w"], ["2w 1d"], ["1d1w"], [" "], ["10x"], ["3h 2m 1s"]],
        ("ValueError",),
    ),
    CodeSpec(
        "merge-closed",
        "easy",
        "merge_intervals",
        "def merge_intervals(intervals: list[list[int]]) -> list[list[int]]",
        "Given closed intervals [start, end] with start < end, in any order, merge every pair that "
        "overlaps or touches (so [1, 3] and [3, 5] become [1, 5]) and return the merged intervals as "
        "a list of [start, end] lists sorted by start. An empty input returns [].",
        MERGE_REF,
        _intervals,
        [[[]], [[[1, 3], [3, 5]]], [[[5, 6], [1, 2]]]],
    ),
    CodeSpec(
        "merge-half-open",
        "hard",
        "merge_intervals",
        "def merge_intervals(intervals: list[list[int]]) -> list[list[int]]",
        "Given half-open intervals [start, end) with start < end, in any order, merge every pair "
        "that overlaps. Intervals that only touch do NOT overlap, so [1, 3] and [3, 5] stay "
        "separate. Return the merged intervals as a list of [start, end] lists sorted by start. An "
        "empty input returns [].",
        MERGE_HALF_OPEN_REF,
        _intervals,
        [[[]], [[[1, 3], [3, 5]]], [[[1, 4], [3, 5]]], [[[2, 3], [2, 3]]]],
    ),
    CodeSpec(
        "top-k-alpha",
        "hard",
        "top_k_words",
        "def top_k_words(text: str, k: int) -> list[str]",
        "Lowercase the text and split it into words, where a word is a maximal run of the ASCII "
        "letters a-z (so \"it's\" is the two words 'it' and 's'). Return the k most frequent words, "
        "most frequent first; break ties alphabetically. If there are fewer than k distinct words, "
        "return them all.",
        TOPK_ALPHA_REF,
        _topk,
        [["", 3], ["b a b a c", 2], ["It's it's IT", 5]],
    ),
    CodeSpec(
        "top-k-first-seen",
        "hard",
        "top_k_words",
        "def top_k_words(text: str, k: int) -> list[str]",
        "Lowercase the text and split it into words, where a word is a maximal run of the ASCII "
        "letters a-z (so \"it's\" is the two words 'it' and 's'). Return the k most frequent words, "
        "most frequent first; break ties by which word first appears earlier in the text. If there "
        "are fewer than k distinct words, return them all.",
        TOPK_FIRST_REF,
        _topk,
        [["", 3], ["b a b a c", 2], ["zeta alpha zeta alpha", 1]],
    ),
    CodeSpec(
        "isbn10",
        "hard",
        "is_valid_isbn10",
        "def is_valid_isbn10(s: str) -> bool",
        "Return True if s is a valid ISBN-10. Hyphens may appear anywhere and are ignored. After "
        "removing them there must be exactly 10 characters: nine digits 0-9 followed by a check "
        "character that is a digit or an uppercase 'X' (meaning 10; lowercase 'x' is invalid). The "
        "number is valid when the sum of (10 - i) * value_i over positions i = 0..9 is divisible by 11.",
        ISBN10_REF,
        _isbn10,
        [["0-306-40615-2"], ["0306406153"], ["123456789X"], ["123456789x"], [""], ["X123456789"]],
    ),
    CodeSpec(
        "isbn13",
        "easy",
        "is_valid_isbn13",
        "def is_valid_isbn13(s: str) -> bool",
        "Return True if s is a valid ISBN-13. Hyphens may appear anywhere and are ignored. After "
        "removing them there must be exactly 13 digits 0-9. The number is valid when the sum of the "
        "digits, weighted 1, 3, 1, 3, ... from the left, is divisible by 10.",
        ISBN13_REF,
        _isbn13,
        [["978-0-306-40615-7"], ["9780306406158"], [""], ["978030640615a"]],
    ),
    CodeSpec(
        "spiral",
        "easy",
        "spiral_order",
        "def spiral_order(matrix: list[list[int]]) -> list[int]",
        "Return the elements of a rectangular matrix in clockwise spiral order, starting at the "
        "top-left corner and moving right first. An empty matrix ([] or [[]]) returns [].",
        SPIRAL_REF,
        _matrix,
        [[[]], [[[1]]], [[[1, 2, 3]]], [[[1], [2], [3]]]],
    ),
    CodeSpec(
        "spiral-ccw",
        "hard",
        "spiral_order",
        "def spiral_order(matrix: list[list[int]]) -> list[int]",
        "Return the elements of a rectangular matrix in counter-clockwise spiral order, starting at "
        "the top-left corner and moving DOWN the first column first, then right along the bottom "
        "row, then up the last column, then left along the top row, and so on inward. An empty "
        "matrix ([] or [[]]) returns [].",
        SPIRAL_CCW_REF,
        _matrix,
        [[[]], [[[1]]], [[[1, 2, 3]]], [[[1], [2], [3]]], [[[1, 2], [3, 4]]]],
    ),
    CodeSpec(
        "next-date",
        "hard",
        "next_date",
        "def next_date(y: int, m: int, d: int) -> tuple[int, int, int]",
        "Given a valid date in the proleptic Gregorian calendar, return the next day's date as a "
        "tuple (year, month, day). Leap years are divisible by 4, except century years, which are "
        "leap years only when divisible by 400. Do not import datetime or calendar.",
        NEXT_DATE_REF,
        _a_date,
        [[1900, 2, 28], [2000, 2, 28], [2024, 12, 31], [2100, 2, 28]],
    ),
    CodeSpec(
        "prev-date",
        "hard",
        "prev_date",
        "def prev_date(y: int, m: int, d: int) -> tuple[int, int, int]",
        "Given a valid date in the proleptic Gregorian calendar, return the previous day's date as "
        "a tuple (year, month, day). Leap years are divisible by 4, except century years, which are "
        "leap years only when divisible by 400. Do not import datetime or calendar.",
        PREV_DATE_REF,
        _a_date,
        [[1900, 3, 1], [2000, 3, 1], [2024, 1, 1], [2023, 5, 1]],
    ),
    CodeSpec(
        "brackets",
        "easy",
        "is_balanced",
        "def is_balanced(s: str) -> bool",
        "Return True if every bracket in s is matched and properly nested. Brackets are (), [] and "
        "{}; every other character is ignored. The empty string is balanced.",
        BALANCED_REF,
        lambda r: _brackets(r, False),
        [[""], ["([)]"], ["a(b)c"], ["(("]],
    ),
    CodeSpec(
        "brackets-quotes",
        "hard",
        "is_balanced",
        "def is_balanced(s: str) -> bool",
        "Return True if every bracket in s is matched and properly nested. Brackets are (), [] and "
        '{}; every other character is ignored. Text inside double quotes ("...") is ignored '
        'entirely, brackets included. Inside quotes, a backslash escapes the next character (so \\" '
        "does not end the quoted text). A quote that is never closed makes the string unbalanced. "
        "The empty string is balanced.",
        BALANCED_QUOTES_REF,
        lambda r: _brackets(r, True),
        [[""], ['"(]"'], ['("x")'], ['"unclosed'], ['"a\\"(" )'], ['("\\\\")']],
    ),
    CodeSpec(
        "luhn",
        "easy",
        "luhn_valid",
        "def luhn_valid(s: str) -> bool",
        "Return True if s passes the Luhn checksum. Spaces are ignored. After removing them, s must "
        "be at least 2 characters and only digits 0-9, otherwise return False. Double every second "
        "digit counting from the right (subtract 9 from any result above 9) and check the total is "
        "divisible by 10.",
        LUHN_REF,
        lambda r: _luhn(r, False),
        [["4539 3195 0343 6467"], ["0"], ["00"], ["059a"], ["79927398713"]],
    ),
    CodeSpec(
        "luhn-dashes",
        "easy",
        "luhn_valid",
        "def luhn_valid(s: str) -> bool",
        "Return True if s passes the Luhn checksum. Spaces and hyphens are ignored. After removing "
        "them, s must be at least 2 characters and only digits 0-9, otherwise return False. Double "
        "every second digit counting from the right (subtract 9 from any result above 9) and check "
        "the total is divisible by 10.",
        LUHN_DASH_REF,
        lambda r: _luhn(r, True),
        [["4539-3195-0343-6467"], ["0"], ["0-0"], ["79927398713"]],
    ),
    CodeSpec(
        "ranges",
        "easy",
        "compress_ranges",
        "def compress_ranges(nums: list[int]) -> str",
        "Sort the distinct integers in nums and describe them as comma-separated parts: a run of two "
        "or more consecutive integers is written 'first-last', a lone integer as itself. Example: "
        "[5, 1, 2, 3, 7, 8] -> '1-3,5,7-8'. Inputs are non-negative. An empty list returns ''.",
        RANGES_REF,
        lambda r: _ints(r, False),
        [[[]], [[1, 1, 1]], [[5, 1, 2, 3, 7, 8]]],
    ),
    CodeSpec(
        "ranges-pairs",
        "hard",
        "compress_ranges",
        "def compress_ranges(nums: list[int]) -> str",
        "Sort the distinct integers in nums (which may be negative) and describe them as "
        "comma-separated parts: a run of THREE or more consecutive integers is written "
        "'first..last'; shorter runs are written as their individual integers. Example: "
        "[-3, -2, -1, 4, 5, 9] -> '-3..-1,4,5,9'. An empty list returns ''.",
        RANGES_PAIRS_REF,
        lambda r: _ints(r, True),
        [[[]], [[-3, -2, -1, 4, 5, 9]], [[0, 1]], [[2, 2, 3, 4]]],
    ),
    CodeSpec(
        "camel-snake",
        "hard",
        "camel_to_snake",
        "def camel_to_snake(name: str) -> str",
        "Convert a camelCase or PascalCase identifier (ASCII letters and digits only) to snake_case. "
        "Insert an underscore (1) between a lowercase letter or digit and a following uppercase "
        "letter, and (2) inside a run of uppercase letters, before the last capital of the run when "
        "that capital is followed by a lowercase letter. Then lowercase everything. Examples: "
        "'HTTPServerError' -> 'http_server_error', 'getID' -> 'get_id', 'version2Update' -> "
        "'version2_update', 'XMLHttp' -> 'xml_http'.",
        CAMEL_REF,
        _camel,
        [["simple"], ["HTTPServerError"], ["getID"], ["ABC"], ["a2B"]],
    ),
    CodeSpec(
        "camel-kebab",
        "hard",
        "camel_to_kebab",
        "def camel_to_kebab(name: str) -> str",
        "Convert a camelCase or PascalCase identifier (ASCII letters and digits only) to kebab-case. "
        "Insert a hyphen (1) between a lowercase letter or digit and a following uppercase letter, "
        "and (2) inside a run of uppercase letters, before the last capital of the run when that "
        "capital is followed by a lowercase letter. Then lowercase everything. Examples: "
        "'HTTPServerError' -> 'http-server-error', 'getID' -> 'get-id', 'version2Update' -> "
        "'version2-update', 'XMLHttp' -> 'xml-http'.",
        KEBAB_REF,
        _camel,
        [["simple"], ["HTTPServerError"], ["getID"], ["ABC"]],
    ),
    CodeSpec(
        "rpn-trunc",
        "hard",
        "eval_rpn",
        "def eval_rpn(tokens: list[str]) -> int",
        "Evaluate a valid Reverse Polish Notation expression. Tokens are integers (possibly "
        "negative, like '-7') and the operators +, -, *, /. Division is integer division that "
        "truncates toward zero (so -7 / 2 is -3). No division by zero occurs. Return the int result.",
        RPN_REF,
        _rpn,
        [[["-7", "2", "/"]], [["7", "-2", "/"]], [["4"]], [["2", "3", "4", "*", "-"]]],
    ),
    CodeSpec(
        "rpn-floor",
        "easy",
        "eval_rpn",
        "def eval_rpn(tokens: list[str]) -> int",
        "Evaluate a valid Reverse Polish Notation expression. Tokens are integers (possibly "
        "negative, like '-7') and the operators +, -, *, /. Division is floor division, as Python's "
        "// operator (so -7 / 2 is -4). No division by zero occurs. Return the int result.",
        RPN_FLOOR_REF,
        _rpn,
        [[["-7", "2", "/"]], [["4"]], [["2", "3", "4", "*", "-"]]],
    ),
    CodeSpec(
        "to-base",
        "easy",
        "to_base",
        "def to_base(n: int, base: int) -> str",
        "Write the integer n in the given base (2 to 36) using digits 0-9 then lowercase a-z. "
        "Negative numbers get a leading '-'. Zero is '0'. No prefix such as '0x'.",
        BASE_REF,
        lambda r: [r.randint(-(10**6), 10**6), r.randint(2, 36)],
        [[0, 2], [-255, 16], [35, 36], [10**12, 7]],
    ),
    CodeSpec(
        "to-base-upper",
        "easy",
        "to_base",
        "def to_base(n: int, base: int) -> str",
        "Write the integer n in the given base (2 to 36) using digits 0-9 then UPPERCASE A-Z. "
        "Negative numbers get a leading '-'. Zero is '0'. No prefix such as '0x'.",
        BASE_UPPER_REF,
        lambda r: [r.randint(-(10**6), 10**6), r.randint(2, 36)],
        [[0, 2], [-255, 16], [35, 36]],
    ),
    CodeSpec(
        "wrap",
        "easy",
        "wrap",
        "def wrap(text: str, width: int) -> list[str]",
        "Greedy word wrap. Split text into words on any whitespace, then fill lines left to right: "
        "put the next word on the current line (joined by one space) if the line stays at most "
        "width characters, otherwise start a new line. A word longer than width goes on a line of "
        "its own, unbroken. Return the list of lines; empty or all-whitespace text returns [].",
        WRAP_REF,
        _wrap,
        [["", 5], ["   ", 3], ["abcdefgh ab", 4], ["a b c", 1]],
    ),
    CodeSpec(
        "wrap-split",
        "hard",
        "wrap",
        "def wrap(text: str, width: int) -> list[str]",
        "Greedy word wrap that breaks long words. Split text into words on any whitespace. First, "
        "cut every word longer than width into pieces of exactly width characters (the last piece "
        "may be shorter); the pieces then act as separate words. Then fill lines left to right: put "
        "the next word on the current line (joined by one space) if the line stays at most width "
        "characters, otherwise start a new line. Return the list of lines; empty or all-whitespace "
        "text returns [].",
        WRAP_SPLIT_REF,
        _wrap,
        [["", 5], ["abcdefghij ab", 4], ["a b c", 1], ["abcd", 2]],
    ),
]

assert len({s.key for s in SPECS}) == len(SPECS)
