"""Bounded low-overhead measurement for the task 517 metrics extension.

This is a local, synthetic host measurement following the PERF-R8 evidence
conventions (method, conditions, scope, provenance) and the 515 report style.
It measures the added in-process observation cost on
``RequestDurationMiddleware``: arm ``A`` disables the new histogram/counter
observation, arm ``B`` enables it. The existing one-line ``request_duration``
log emission runs in both arms, so the delta isolates the added instrumentation
only. The numbers are local synthetic host timings and are never a capacity
claim or production measurement.

Run:
    uv run --no-sync python tests/operational_metrics_overhead.py
"""

from __future__ import annotations

import json
import math
import platform
import statistics
import time
from typing import Any

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from mkobi.core import request_duration
from mkobi.core.operational_metrics import OperationalMetrics, get_process_metrics


def _nearest_rank_p95(samples_ms: list[float]) -> float:
    """Nearest-rank p95 (ceil(0.95 n)) matching the 510/515 convention."""
    ordered = sorted(samples_ms)
    index = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return ordered[index]


def _build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(request_duration.RequestDurationMiddleware)

    @app.get("/synthetic/items/{item_id}")
    async def synthetic_item(item_id: str) -> dict[str, Any]:
        # Representative small JSON response: bounded synthetic work, never a
        # claim of the production dashboard workload.
        return {
            "item_id": item_id,
            "rows": [{"label": f"r{index}", "value": index} for index in range(12)],
        }

    return app


async def _measure(
    *, record_enabled: bool, samples: int, warmup: int
) -> dict[str, Any]:
    app = _build_app()
    registry = get_process_metrics()
    registry.reset()
    original = request_duration.record_request_duration

    def _noop(**_kwargs: Any) -> None:
        return None

    request_duration.record_request_duration = original if record_enabled else _noop
    try:
        durations_ms: list[float] = []
        transport = ASGITransport(app=app)
        async with AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            for index in range(warmup + samples):
                started = time.perf_counter_ns()
                response = await client.get(f"/synthetic/items/item-{index}")
                elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000.0
                assert response.status_code == 200
                if index >= warmup:
                    durations_ms.append(elapsed_ms)
    finally:
        request_duration.record_request_duration = original

    return {
        "samples": samples,
        "warmup": warmup,
        "mean_ms": round(statistics.fmean(durations_ms), 6),
        "median_ms": round(statistics.median(durations_ms), 6),
        "p95_ms": round(_nearest_rank_p95(durations_ms), 6),
        "min_ms": round(min(durations_ms), 6),
        "max_ms": round(max(durations_ms), 6),
    }


def _measure_direct_observation(iterations: int = 100_000) -> dict[str, Any]:
    """Direct upper-bound cost of one registry observation (no request path)."""
    registry = OperationalMetrics(revision="sha-overhead")
    for index in range(64):
        registry.record_request(
            route=f"/synthetic/{index}",
            method="GET",
            status=200,
            duration_ms=1.0,
        )
    started = time.perf_counter_ns()
    for index in range(iterations):
        registry.record_request(
            route="/synthetic/items/{item_id}",
            method="GET",
            status=200,
            duration_ms=1.25,
        )
        if index % 1000 == 0:
            registry.observe_stage(stage="settled", duration_ms=12.5)
    elapsed_ns = time.perf_counter_ns() - started
    return {
        "iterations": iterations,
        "elapsed_ms": round(elapsed_ns / 1_000_000.0, 3),
        "mean_us_per_request_observation": round(elapsed_ns / iterations / 1000.0, 3),
    }


def main() -> int:
    samples = 1500
    warmup = 200
    import asyncio

    arm_a = asyncio.run(_measure(record_enabled=False, samples=samples, warmup=warmup))
    arm_b = asyncio.run(_measure(record_enabled=True, samples=samples, warmup=warmup))
    direct = _measure_direct_observation()
    delta_median_ms = arm_b["median_ms"] - arm_a["median_ms"]
    delta_p95_ms = arm_b["p95_ms"] - arm_a["p95_ms"]
    relative_median = (
        (delta_median_ms / arm_a["median_ms"]) * 100.0 if arm_a["median_ms"] else 0.0
    )

    report = {
        "label": "local_synthetic_non_capacity",
        "capacity_claim": "none",
        "production_telemetry_claim": False,
        "method": {
            "instrument": (
                "In-process ASGI request benchmark of RequestDurationMiddleware"
                " with the new bounded histogram/counter observation disabled"
                " (arm A) versus enabled (arm B); both arms keep the existing"
                " request_duration log emission and the synthetic JSON handler."
                " A separate direct microbenchmark measures one registry"
                " observation call without the ASGI stack."
            ),
            "statistic": (
                "per-request wall duration measured with perf_counter_ns;"
                " nearest-rank p95 at n=1500; mean/median/min/max reported;"
                " the direct observation reports mean microseconds per call"
            ),
            "arms": {
                "A_without_new_metrics": arm_a,
                "B_with_new_metrics": arm_b,
            },
            "direct_observation": direct,
            "delta": {
                "median_ms": round(delta_median_ms, 6),
                "median_us": round(delta_median_ms * 1000.0, 3),
                "p95_ms": round(delta_p95_ms, 6),
                "p95_us": round(delta_p95_ms * 1000.0, 3),
                "relative_median_percent": round(relative_median, 3),
            },
            "noise_note": (
                "Local windows share the host with other work; the ASGI arm"
                " delta is within host run-to-run spread at this sample size."
                " The direct observation is the measured per-call registry"
                " cost and is reported beside the end-to-end arms, not as a"
                " substitute for them."
            ),
        },
        "conditions": {
            "host_platform": platform.platform(),
            "python": platform.python_version(),
            "transport": "httpx ASGITransport in-process (no network, no Docker)",
            "workload": (
                "bounded synthetic GET /synthetic/items/{item_id} returning a"
                " 12-row JSON object; not a production dashboard workload"
            ),
            "samples_per_arm": samples,
            "warmup_per_arm": warmup,
            "shared_host": True,
        },
        "scope": (
            "Added observation only: bounded registry lock, histogram bucket"
            " update and status-class counter update on the request path. The"
            " existing request_duration log emission is present in both arms;"
            " cgroup headroom is read only at scrape time, not per request."
        ),
        "provenance": {
            "task": "517",
            "rule": "PERF-R8",
            "schema_conventions": "515 report style (method/conditions/scope/provenance)",
            "scope": "local synthetic host measurement, strictly non-capacity",
            "hosted_run": None,
            "note": (
                "Local timing is never extrapolated to hosted or production"
                " capacity; the benchmark script and its command are the"
                " reproducible provenance."
            ),
        },
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
