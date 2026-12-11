"""Validators (what the cascade may use) and graders (the truth), all deterministic.

The line between them is the point of the experiment. A **validator** sees only the task and the
reply, never the answer key: JSON shape and field checks for extraction, the answer-line format for
math, and the public examples for code. A **grader** uses the key: exact field values, the right
number, every hidden test. The cascade escalates on a validator failure, so whatever a validator
cannot see (a distractor invoice id that does appear in the text, a wrong but well-formed number)
goes through unescalated. That gap is measured, not assumed.

Code runs in a separate `python -I` process with a timeout, CPU and memory limits, and socket
creation patched to fail. That is a guard against accidents, not a security sandbox.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from datetime import date
from typing import Any

CODE_TIMEOUT_S = 10

# --- parsing --------------------------------------------------------------------------------


def parse_json_object(text: str) -> dict | None:
    """The reply's JSON object: the whole reply, a fenced block, or the outermost braces."""
    candidates = [text.strip()]
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fence:
        candidates.append(fence.group(1))
    if "{" in text and "}" in text:
        candidates.append(text[text.index("{") : text.rindex("}") + 1])
    for c in candidates:
        try:
            obj = json.loads(c)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(obj, dict):
            return obj
    return None


ANSWER_RE = re.compile(r"^\s*ANSWER:\s*(-?\d+)\s*$")


def parse_answer(text: str) -> int | None:
    lines = [ln for ln in text.strip().splitlines() if ln.strip()]
    if not lines:
        return None
    m = ANSWER_RE.match(lines[-1].strip().strip("`"))
    return int(m.group(1)) if m else None


def extract_code(text: str) -> str | None:
    blocks = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)```", text, re.S)
    return blocks[-1] if blocks else None


# --- extraction -----------------------------------------------------------------------------

EXTRACT_KEYS = {"invoice_id", "customer", "due_date", "total_usd", "line_items", "contact_email"}
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def validate_extract(task: dict, text: str) -> tuple[bool, str]:
    obj = parse_json_object(text)
    if obj is None:
        return False, "no JSON object"
    if set(obj) != EXTRACT_KEYS:
        return False, f"keys {sorted(obj)}"
    doc = task["document"]
    inv = obj["invoice_id"]
    if not isinstance(inv, str) or not re.fullmatch(r"INV-\d{5}", inv) or inv not in doc:
        return False, "invoice_id"
    if not isinstance(obj["customer"], str) or not obj["customer"] or obj["customer"] not in doc:
        return False, "customer"
    try:
        date.fromisoformat(obj["due_date"])
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", obj["due_date"]):
            raise ValueError
    except (TypeError, ValueError):
        return False, "due_date"
    t = obj["total_usd"]
    if isinstance(t, bool) or not isinstance(t, int | float) or t <= 0 or round(t, 2) != t:
        return False, "total_usd"
    n = obj["line_items"]
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 50:
        return False, "line_items"
    e = obj["contact_email"]
    if not isinstance(e, str) or not EMAIL_RE.match(e) or e.lower() not in doc.lower():
        return False, "contact_email"
    return True, "ok"


def grade_extract(task: dict, text: str) -> tuple[bool, str]:
    obj = parse_json_object(text)
    if obj is None:
        return False, "no JSON object"
    key = task["key"]
    wrong = []
    for k in ("invoice_id", "due_date", "line_items"):
        if obj.get(k) != key[k]:
            wrong.append(k)
    if str(obj.get("customer", "")).strip().lower() != key["customer"].lower():
        wrong.append("customer")
    if str(obj.get("contact_email", "")).strip().lower() != key["contact_email"].lower():
        wrong.append("contact_email")
    t = obj.get("total_usd")
    if isinstance(t, bool) or not isinstance(t, int | float) or abs(t - key["total_usd"]) > 0.005:
        wrong.append("total_usd")
    return (not wrong), ("ok" if not wrong else "wrong: " + ",".join(wrong))


# --- math -----------------------------------------------------------------------------------


def validate_math(task: dict, text: str) -> tuple[bool, str]:
    return (True, "ok") if parse_answer(text) is not None else (False, "no ANSWER line")


def grade_math(task: dict, text: str) -> tuple[bool, str]:
    a = parse_answer(text)
    if a is None:
        return False, "no ANSWER line"
    return (a == task["key"]), ("ok" if a == task["key"] else f"got {a}")


# --- code -----------------------------------------------------------------------------------

HARNESS = r"""
import builtins, json, resource, socket, sys
resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
resource.setrlimit(resource.RLIMIT_CPU, (8, 8))
def _no_network(*a, **k):
    raise OSError("network disabled in the test harness")
socket.socket = _no_network
socket.create_connection = _no_network
socket.getaddrinfo = _no_network
data = json.loads(sys.stdin.read())
ns = {"__name__": "solution"}
try:
    exec(compile(data["code"], "solution.py", "exec"), ns)
    fn = ns[data["fn"]]
except BaseException as e:
    print(json.dumps({"passed": 0, "total": len(data["cases"]), "error": f"load: {type(e).__name__}"}))
    sys.exit(0)
passed = 0
for args, expected in data["cases"]:
    raises = expected.get("__raises__") if isinstance(expected, dict) else None
    try:
        got = json.loads(json.dumps(fn(*args)))
        ok = raises is None and got == expected
    except Exception as e:
        exc = getattr(builtins, raises, None) if raises else None
        ok = exc is not None and isinstance(e, exc)
    passed += ok
print(json.dumps({"passed": passed, "total": len(data["cases"])}))
"""


def run_tests(code: str, fn: str, cases: list) -> dict[str, Any]:
    """Run `fn` from `code` on each [args, expected] case in a fresh, isolated interpreter."""
    payload = json.dumps({"code": code, "fn": fn, "cases": cases})
    with tempfile.TemporaryDirectory() as tmp:
        try:
            p = subprocess.run(
                [sys.executable, "-I", "-c", HARNESS],
                input=payload,
                capture_output=True,
                text=True,
                timeout=CODE_TIMEOUT_S,
                cwd=tmp,
                env={"PATH": "", "PYTHONHASHSEED": "0"},
            )
        except subprocess.TimeoutExpired:
            return {"passed": 0, "total": len(cases), "error": "timeout"}
    try:
        return json.loads(p.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        return {"passed": 0, "total": len(cases), "error": f"crash rc={p.returncode}"}


def validate_code(task: dict, text: str) -> tuple[bool, str]:
    code = extract_code(text)
    if code is None:
        return False, "no code block"
    try:
        compile(code, "solution.py", "exec")
    except SyntaxError:
        return False, "syntax error"
    if not re.search(rf"^def {re.escape(task['fn'])}\s*\(", code, re.M):
        return False, "function not defined"
    r = run_tests(code, task["fn"], task["public_tests"])
    if r["passed"] != r["total"]:
        return False, f"public {r['passed']}/{r['total']} {r.get('error', '')}".strip()
    return True, "ok"


def grade_code(task: dict, text: str) -> tuple[bool, str]:
    code = extract_code(text)
    if code is None:
        return False, "no code block"
    r = run_tests(code, task["fn"], task["hidden_tests"])
    ok = r["passed"] == r["total"]
    return ok, ("ok" if ok else f"hidden {r['passed']}/{r['total']} {r.get('error', '')}".strip())


VALIDATORS = {"extract": validate_extract, "math": validate_math, "code": validate_code}
GRADERS = {"extract": grade_extract, "math": grade_math, "code": grade_code}


def _tables() -> tuple[dict, dict]:
    from route.grading2 import GRADERS2, VALIDATORS2  # tier 2 builds on this module

    return {**VALIDATORS, **VALIDATORS2}, {**GRADERS, **GRADERS2}


def validate(task: dict, text: str) -> tuple[bool, str]:
    return _tables()[0][task["kind"]](task, text)


def grade(task: dict, text: str) -> tuple[bool, str]:
    return _tables()[1][task["kind"]](task, text)
