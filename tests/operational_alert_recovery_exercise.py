"""Staged/synthetic operational alert and recovery exercise (task 517).

This is a deterministic, synthetic exercise over the provider-neutral alert
contract in ``mkobi.core.operational_alerts``. Every input is constructed in
memory from the approved threshold constants; no live service, production
telemetry or receiver is contacted. The evidence is explicitly STAGED/SYNTHETIC
and is never a claim of production monitoring before deployment.

The exercise fires and recovers at least:

1. a typed capacity refusal classified as capacity (not a correctness failure),
2. a correctness failure (non-refusal 5xx and a failed settled batch),
3. missing telemetry (``scrape_up 0`` / unavailable health) that fails visibly
   and is not read as zero or a pass,
4. an options/filter p95 SLO threshold breach with healthy telemetry,
5. recovery to normal after every condition clears.

Run:
    uv run --no-sync python tests/operational_alert_recovery_exercise.py
"""

from __future__ import annotations

import json
from typing import Any

from mkobi.core.operational_alerts import (
    AlertClass,
    OperationalSnapshot,
    evaluate_alerts,
)


def _healthy_snapshot(**overrides: Any) -> OperationalSnapshot:
    """A complete healthy synthetic window; overrides plant one failure."""
    baseline: dict[str, Any] = {
        "window_seconds": 300.0,
        "scrape_up": 1,
        "health_status": "healthy",
        "required_series_absent": (),
        "required_series_absent_seconds": 0.0,
        "typed_unavailable": (),
        "capacity_refusals": 0,
        "non_refusal_5xx": 0,
        "failed_settled_batches": 0,
        "telemetry_healthy": True,
        "options_filter_p95_ms": 40.0,
        "queue_depth": 0,
        "queue_admission_limit": 4,
        "queue_at_limit_seconds": 0.0,
        "oldest_job_age_seconds": 10.0,
        "admission_refusals_delta": 0,
        "storage_free_bytes": 8 * 1024**3,
        "storage_budget_refusals": 0,
        "memory_utilization_ratio": 0.35,
        "memory_above_threshold_seconds": 0.0,
        "cpu_throttling_ratio": 0.05,
        "cpu_above_threshold_seconds": 0.0,
    }
    baseline.update(overrides)
    return OperationalSnapshot(**baseline)


def _step(name: str, snapshot: OperationalSnapshot, expectation: str) -> dict[str, Any]:
    """Evaluate one stage and assert its documented outcome."""
    evaluation = evaluate_alerts(snapshot)
    return {
        "step": name,
        "expectation": expectation,
        "evaluation": evaluation.to_dict(),
    }


def run_staged_alert_recovery_exercise() -> dict[str, Any]:
    """Run the deterministic staged/synthetic sequence and return its report.

    Raises:
        AssertionError: If any staged step does not match its expected typed
            classification, visible failure or recovery.
    """
    steps: list[dict[str, Any]] = []

    # 1. Normal baseline: no alert, no missing signal, passed is True.
    normal = evaluate_alerts(_healthy_snapshot())
    assert normal.passed and not normal.firing
    assert normal.primary_class is None and normal.missing_signals == ()
    steps.append(
        _step(
            "baseline_normal",
            _healthy_snapshot(),
            "passed, no alert, no missing signal",
        )
    )

    # 2. Capacity refusal: typed 503 storage/queue refusal classified as
    #    capacity, warning severity, never correctness.
    capacity_snapshot = _healthy_snapshot(
        capacity_refusals=2, admission_refusals_delta=1
    )
    capacity = evaluate_alerts(capacity_snapshot)
    assert capacity.primary_class is AlertClass.CAPACITY_REFUSAL
    assert capacity.firing and not capacity.passed
    classes = {alert.alert_class for alert in capacity.alerts}
    assert AlertClass.CAPACITY_REFUSAL in classes
    assert AlertClass.CORRECTNESS_FAILURE not in classes
    assert all(
        alert.severity == "warning"
        for alert in capacity.alerts
        if alert.alert_class is AlertClass.CAPACITY_REFUSAL
    )
    steps.append(
        _step(
            "capacity_refusal",
            capacity_snapshot,
            "primary_class=capacity_refusal, warning (not a critical correctness"
            " failure)",
        )
    )

    # 3. Recovery back to normal after the refusal clears.
    recovered = evaluate_alerts(_healthy_snapshot())
    assert recovered.passed and not recovered.firing
    steps.append(
        _step(
            "recovery_after_capacity_refusal",
            _healthy_snapshot(),
            "passed, alerts cleared",
        )
    )

    # 4. Correctness failure: a non-refusal 5xx plus a failed settled batch.
    correctness_snapshot = _healthy_snapshot(
        non_refusal_5xx=1,
        failed_settled_batches=1,
        options_filter_p95_ms=350.0,
    )
    correctness = evaluate_alerts(correctness_snapshot)
    assert correctness.primary_class is AlertClass.CORRECTNESS_FAILURE
    assert correctness.firing and not correctness.passed
    assert not any(
        alert.alert_class is AlertClass.SLO_REGRESSION for alert in correctness.alerts
    ), "correctness failure must own attribution before SLO regression"
    assert any(alert.severity == "critical" for alert in correctness.alerts)
    steps.append(
        _step(
            "correctness_failure",
            correctness_snapshot,
            "primary_class=correctness_failure, critical, SLO attribution suppressed",
        )
    )

    # 5. Recovery.
    assert evaluate_alerts(_healthy_snapshot()).passed
    steps.append(
        _step(
            "recovery_after_correctness_failure",
            _healthy_snapshot(),
            "passed, alerts cleared",
        )
    )

    # 6. Missing telemetry: scrape_up 0 and health unavailable. It must fail
    #    visibly and must never be read as zero/passed; a planted SLO value
    #    cannot be inferred while telemetry is missing.
    missing_snapshot = _healthy_snapshot(
        scrape_up=0,
        health_status="unavailable",
        options_filter_p95_ms=None,
        queue_depth=None,
        oldest_job_age_seconds=None,
        storage_free_bytes=None,
        memory_utilization_ratio=None,
        cpu_throttling_ratio=None,
    )
    missing = evaluate_alerts(missing_snapshot)
    assert missing.primary_class is AlertClass.MISSING_DATA
    assert missing.firing and not missing.passed
    assert "mkobi_metrics_scrape_up" in missing.missing_signals
    assert "health_status" in missing.missing_signals
    assert any(
        alert.alert_class is AlertClass.MISSING_DATA and alert.severity == "critical"
        for alert in missing.alerts
    )
    assert not any(
        alert.alert_class is AlertClass.SLO_REGRESSION for alert in missing.alerts
    )
    steps.append(
        _step(
            "missing_telemetry",
            missing_snapshot,
            "primary_class=missing_data, visible critical failure, not zero/pass",
        )
    )

    # 7. Recovery.
    assert evaluate_alerts(_healthy_snapshot()).passed
    steps.append(
        _step(
            "recovery_after_missing_telemetry",
            _healthy_snapshot(),
            "passed, alerts cleared",
        )
    )

    # 8. SLO threshold breach with healthy telemetry and no correctness failure.
    slo_snapshot = _healthy_snapshot(options_filter_p95_ms=250.0)
    slo = evaluate_alerts(slo_snapshot)
    assert slo.primary_class is AlertClass.SLO_REGRESSION
    assert slo.firing and not slo.passed
    assert any(
        alert.rule == "slo_regression.options_filter_p95" for alert in slo.alerts
    )
    assert slo.missing_signals == ()
    steps.append(
        _step(
            "slo_regression",
            slo_snapshot,
            "primary_class=slo_regression with healthy telemetry",
        )
    )

    # 9. Final recovery to normal.
    final = evaluate_alerts(_healthy_snapshot())
    assert final.passed and not final.firing and final.primary_class is None
    steps.append(
        _step(
            "final_recovery_normal",
            _healthy_snapshot(),
            "passed, normal",
        )
    )

    return {
        "label": "STAGED/SYNTHETIC - not production telemetry",
        "staged_synthetic": True,
        "production_telemetry_claim": False,
        "owner": "maintainer (manicko)",
        "runbook_owner": "Tech Lead",
        "steps": steps,
    }


def main() -> int:
    """Print the labelled staged/synthetic exercise report."""
    report = run_staged_alert_recovery_exercise()
    print(json.dumps(report, indent=2, sort_keys=True))
    print(
        "STAGED/SYNTHETIC alert recovery exercise passed: capacity refusal,"
        " correctness failure, missing telemetry, SLO breach and recovery."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
