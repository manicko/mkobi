"""Vendored recording surface: the minimal ``Recorder`` the probe needs.

Provenance and why this exists
------------------------------
Task 1 measured the pipeline with ``Recorder`` from
``tests/dashboard_packages/pipeline_evidence.py``. That module cannot be shipped
into the measured image: the production stage of ``docker/Dockerfile`` copies
only ``src/``, ``alembic/``, ``alembic.ini``, ``pyproject.toml``, ``uv.lock`` and
``frontend/dist`` (``Dockerfile:231-254``), so ``tests/`` does not exist there,
and T2.3 §5.1/§5.2 blocks both a bind mount of it (an unmeasured perturbation of
the class T14 §11.5 priced at 18.7×) and a ``COPY`` (it would change the image id
and collide with ``V-d``).

This file is therefore the **recording surface only**, vendored so the shim is
self-contained. It is deliberately not a rewrite: ``record``, ``record_invocation``,
``calls``, ``rows``, ``summary`` and ``reset`` reproduce Task 1's semantics and
``summary()`` returns the *same keys, the same values and the same ordering*, so a
Task 1 report and a Task 2 report can be compared field by field.
``test_recorder_parity.py`` enforces that by replaying one event sequence through
both implementations.

What is deliberately absent: the wrappers, the digests, the evidence writers, the
prepared-tree replay and the server-log parser. None of them is used in-worker;
all of them remain in ``pipeline_evidence.py`` for the service-free component
tests, which run outside the measured image.

UNVERIFIED: that no future edit to ``pipeline_evidence.Recorder`` diverges from
this copy. The parity test is the guard, and it can only run where ``tests/``
exists — i.e. never inside the measured image. It must be run in CI or on the
host, not in the container.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Recorder:
    """Mutable in-memory accumulator for one measurement run.

    ``enabled`` is the control switch: with it ``False`` every installed wrapper
    delegates on its first line, so the control arm runs the identical call graph
    plus one branch and one call. Samples are ``(wall_s, cpu_s, n)`` where ``n``
    is the row count the call carried when the caller could state it.
    """

    enabled: bool = False
    samples: dict[str, list[tuple[float, float, int]]] = field(default_factory=dict)
    invocations: dict[str, int] = field(default_factory=dict)
    parts: list[dict[str, Any]] = field(default_factory=list)
    notes: dict[str, Any] = field(default_factory=dict)

    def record(self, name: str, wall_s: float, cpu_s: float, n: int = 0) -> None:
        """Append one call sample; the only work a wrapper does inside a span."""
        bucket = self.samples.get(name)
        if bucket is None:
            self.samples[name] = [(wall_s, cpu_s, n)]
        else:
            bucket.append((wall_s, cpu_s, n))

    def record_invocation(self, name: str) -> None:
        """Count one call of a generator-returning seam (its items are timed apart)."""
        self.invocations[name] = self.invocations.get(name, 0) + 1

    def calls(self, name: str) -> int:
        """How many times the seam was invoked (not how many items it produced)."""
        if name in self.invocations:
            return self.invocations[name]
        return len(self.samples.get(name, ()))

    def rows(self, name: str) -> int:
        return sum(item[2] for item in self.samples.get(name, ()))

    def summary(self) -> dict[str, dict[str, float]]:
        """Per-name call count, totals, mean and max, all in seconds."""
        summary: dict[str, dict[str, float]] = {}
        for name, items in sorted(self.samples.items()):
            walls = [item[0] for item in items]
            cpus = [item[1] for item in items]
            summary[name] = {
                "calls": len(items),
                "wall_total_s": sum(walls),
                "wall_mean_s": statistics.fmean(walls),
                "wall_max_s": max(walls),
                "cpu_total_s": sum(cpus),
                "cpu_max_s": max(cpus),
                "rows_total": sum(item[2] for item in items),
            }
        return summary

    def reset(self) -> None:
        """Forget every sample; used between the two arms of a paired run."""
        self.samples.clear()
        self.invocations.clear()
        self.parts.clear()
        self.notes.clear()
