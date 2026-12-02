"""Parity test: the vendored recorder must equal Task 1's, field for field.

Service-free and dependency-free: it imports only ``probe_recorder`` and, when
present, ``pipeline_evidence`` (which itself imports nothing but the standard
library). It starts no container, touches no database and reads no pipeline file.

Run it from the repository root:

    python .ai/audit/pipeline_report_02/t2.4/shim/test_recorder_parity.py

Exit codes: 0 pass (or skipped because the reference module is absent), 1 a
divergence, 2 the reference exists but could not be imported.

Why it can be skipped inside the image: the measured image ships no ``tests/``
(T2.3 §5.1), so the reference implementation is simply not there. The test says so
and exits 0 with a printed SKIP rather than pretending to have compared anything.

UNVERIFIED: that this test ever runs inside the measured image — it cannot, by
construction. It is a host/CI guard on the vendored copy, not an in-container one.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[4]
REFERENCE = REPO_ROOT / "tests" / "dashboard_packages" / "pipeline_evidence.py"

if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from probe_recorder import Recorder  # noqa: E402


def _load_reference() -> type | None:
    if not REFERENCE.is_file():
        return None
    spec = importlib.util.spec_from_file_location(
        "pipeline_evidence_reference", REFERENCE
    )
    if spec is None or spec.loader is None:  # pragma: no cover - unusual
        raise SystemExit(f"cannot load {REFERENCE}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.Recorder


#: One event sequence that exercises every behaviour the probe relies on:
#: repeated names, a single-sample name, a generator-style invocation count, a
#: zero-row sample, explicit row counts, and a name whose ``calls`` must come from
#: ``invocations`` rather than from samples.
SEQUENCE: tuple[tuple[str, tuple[float, float, int]], ...] = (
    ("save_aggregates", (1.742, 0.311, 8000)),
    ("save_aggregates", (1.688999, 0.298, 8000)),
    ("save_aggregates", (1.901, 0.334, 7999)),
    ("renew_publication", (0.0031, 0.0031, 0)),
    ("renew_publication", (0.0027, 0.0027, 0)),
    ("chunk_read.items", (2.3e-05, 2.0e-05, 2000)),
    ("chunk_read.items", (1.9e-05, 1.7e-05, 2000)),
    ("db.commit", (9.75, 0.004, 0)),
    ("prepare_batch", (455.981, 402.5, 0)),
)
INVOCATIONS: tuple[str, ...] = ("chunk_read", "chunk_read", "chunk_read")


def _replay(recorder: Recorder) -> dict[str, object]:
    for name, (wall, cpu, rows) in SEQUENCE:
        recorder.record(name, wall, cpu, rows)
    for name in INVOCATIONS:
        recorder.record_invocation(name)
    return {
        "summary": recorder.summary(),
        "calls": {name: recorder.calls(name) for name, *_ in SEQUENCE},
        "calls_invocation_only": recorder.calls("chunk_read"),
        "rows": {name: recorder.rows(name) for name, *_ in SEQUENCE},
        "invocations": dict(recorder.invocations),
        "samples": {name: list(values) for name, values in recorder.samples.items()},
    }


def main() -> int:
    reference_cls = _load_reference()
    mine = _replay(Recorder(enabled=True))
    if reference_cls is None:
        print(
            json.dumps(
                {
                    "result": "SKIP",
                    "reason": (
                        f"reference recorder absent at {REFERENCE}: the measured "
                        "image ships no tests/ (T2.3 §5.1). Nothing was compared."
                    ),
                    "vendored_keys": sorted(
                        next(iter(mine["summary"].values())).keys()  # type: ignore[union-attr]
                    ),
                },
                indent=2,
            )
        )
        return 0

    reference = _replay(reference_cls(enabled=True))
    problems: list[str] = []
    only_mine = sorted(set(mine["summary"]) - set(reference["summary"]))
    only_ref = sorted(set(reference["summary"]) - set(mine["summary"]))
    if only_mine or only_ref:
        problems.append(
            f"name sets differ: only-vendored={only_mine} only-reference={only_ref}"
        )
    for name in sorted(set(mine["summary"]) & set(reference["summary"])):
        left = mine["summary"][name]  # type: ignore[index]
        right = reference["summary"][name]  # type: ignore[index]
        if set(left) != set(right):
            problems.append(f"{name}: key sets differ {sorted(left)} vs {sorted(right)}")
            continue
        for key in left:
            if left[key] != right[key]:
                problems.append(f"{name}.{key}: {left[key]!r} != {right[key]!r}")
    for field in ("calls", "calls_invocation_only", "rows", "invocations", "samples"):
        if mine[field] != reference[field]:
            problems.append(f"{field} differs: {mine[field]!r} != {reference[field]!r}")

    # ``reset`` must clear the same things, so the two cannot diverge silently
    # between the two arms of a paired run.
    reset_mine, reset_ref = Recorder(), reference_cls()
    for recorder in (reset_mine, reset_ref):
        recorder.record("x", 1.0, 1.0, 1)
        recorder.record_invocation("y")
        recorder.parts.append({"p": 1})
        recorder.notes["n"] = 1
        recorder.reset()
    if (
        reset_mine.samples,
        reset_mine.invocations,
        reset_mine.parts,
        reset_mine.notes,
    ) != (
        reset_ref.samples,
        reset_ref.invocations,
        reset_ref.parts,
        reset_ref.notes,
    ):
        problems.append("reset() leaves different state")

    document = {
        "result": "FAIL" if problems else "PASS",
        "names": len(mine["summary"]),
        "samples": len(SEQUENCE),
        "problems": problems,
        "reference": str(REFERENCE),
        "note": "field-identical comparison of summary/calls/rows/invocations/samples",
    }
    print(json.dumps(document, indent=2))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
