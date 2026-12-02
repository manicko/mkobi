"""Comparability fingerprint comparator (Ruling item 3).

Every baseline and paired arm writes a quiescence receipt whose `background_load`
check carries a `fingerprint` block. Two arms may only be compared if their
background load was comparable, so this tool refuses any pair whose background
**means** differ by more than 50 % relative:

    |a - b| / ((a + b) / 2)  >  0.5   =>  refuse the pair

That is a pre-registered analysis rule, not a filter on results: it never looks at
the measurement, only at the host state, and it is evaluated before unblinding.

Usage:

    python .ai/audit/pipeline_report_02/t2.4/bench/compare_background.py \
        <receipt B1> <receipt B2> [<receipt B3> ...]

Exit codes: 0 every pair comparable, 1 a pair refused (or a receipt lacks a
fingerprint), 2 no usable input.
"""

from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path
from typing import Any

MAX_RELATIVE_DIFF = 0.5


def _fingerprint(path: Path) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for check in payload.get("checks") or []:
        if check.get("name") == "background_load":
            return (check.get("data") or {}).get("fingerprint")
    return None


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    arms: list[tuple[str, dict[str, Any]]] = []
    problems: list[str] = []
    for raw in argv:
        path = Path(raw)
        fingerprint = _fingerprint(path)
        if fingerprint is None:
            problems.append(f"{raw}: no background_load fingerprint")
            continue
        arms.append((path.parent.name or path.stem, fingerprint))

    pairs: list[dict[str, Any]] = []
    for (left, a), (right, b) in itertools.combinations(arms, 2):
        mean_a = a.get("mean_percent")
        mean_b = b.get("mean_percent")
        if mean_a is None or mean_b is None:
            problems.append(f"{left} vs {right}: a fingerprint has no mean")
            continue
        denominator = (mean_a + mean_b) / 2.0
        relative = (abs(mean_a - mean_b) / denominator) if denominator else 0.0
        ok = relative <= MAX_RELATIVE_DIFF
        pairs.append(
            {
                "left": left,
                "right": right,
                "mean_percent": [mean_a, mean_b],
                "relative_difference": round(relative, 4),
                "max_relative": MAX_RELATIVE_DIFF,
                "comparable": ok,
                "left_top": a.get("top_names"),
                "right_top": b.get("top_names"),
                "left_sampler_share": a.get("sampler_share_of_window"),
                "right_sampler_share": b.get("sampler_share_of_window"),
            }
        )
        if not ok:
            problems.append(
                f"{left} vs {right}: background means {mean_a} % and {mean_b} % differ "
                f"by {relative:.0%} (> {MAX_RELATIVE_DIFF:.0%}) — refuse the pair"
            )

    document = {
        "schema": "mkobi.t24.background_comparability/1",
        "rule": "refuse a pair whose background means differ by more than 50 % relative",
        "arms": [{name: fp} for name, fp in arms],
        "pairs": pairs,
        "comparable": not problems,
        "problems": problems,
    }
    print(json.dumps(document, indent=2, sort_keys=True, default=str))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
