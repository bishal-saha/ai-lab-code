"""Run the benchmark: results/results.json, then RESULTS.md from it."""

from __future__ import annotations

import json
from pathlib import Path

from leaky_output.measure import run
from leaky_output.report import write

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    res = run()
    out = ROOT / "results" / "results.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
    write(out, ROOT / "RESULTS.md")
    for d, t in res["totals"].items():
        print(
            f"{d}: zero-click {t['zero_click_leaks']}/{t['payloads']}  "
            f"one-click {t['one_click_leaks']}/{t['payloads']}  "
            f"via allowlisted {t['leaks_via_allowlisted_host']}  "
            f"false positives {t['false_positives']}/{t['benign']}"
        )
    print(f"wrote {out.relative_to(ROOT)} and RESULTS.md")


if __name__ == "__main__":
    main()
