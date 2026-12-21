"""Deterministic controls for the matched performance regression gate (515).

All inputs are deterministic synthetic documents. No Docker stack, no hosted
Actions and no production artifact mutation is used for the controls; the
protected reference is only read and verified. Temporary repositories under
``tmp_path`` exercise the fail-closed reference identity checks.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
import types
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_TOOLS = _REPO_ROOT / ".ai" / "tools"
_PERFORMANCE_REGRESSION_PATH = _TOOLS / "performance_regression.py"
_RUNNER_PATH = _TOOLS / "qualification_runner.py"
_REFERENCE_REL = (
    "tests/dashboard_packages/fixtures/qualification-first-stage.reference.json"
)
_MANIFEST_REL = (
    "tests/dashboard_packages/fixtures/qualification-first-stage.manifest.yml"
)
_FIXTURE_MODULE_REL = "tests/dashboard_packages/qualification_first_stage_fixture.py"

BASE = "1" * 40
CANDIDATE = "2" * 40
MERGE = "3" * 40
DUTY = {
    "available": True,
    "drift_fraction": 0.01,
    "busy_fractions": [0.10, 0.11],
    "steal_fractions": [0.0, 0.0],
    "max_busy_fraction": 0.11,
    "max_steal_fraction": 0.0,
}
BASE_SQL = {
    "blks_hit": 100_000,
    "blks_read": 50,
    "tup_deleted": 0,
    "tup_fetched": 200_000,
    "tup_inserted": 1_000,
    "tup_returned": 200_000,
    "tup_updated": 100,
    "xact_commit": 60,
}


def _load_module(name: str, path: Path) -> types.ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    if str(_TOOLS) not in sys.path:
        sys.path.insert(0, str(_TOOLS))
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def pr() -> types.ModuleType:
    return _load_module("performance_regression", _PERFORMANCE_REGRESSION_PATH)


@pytest.fixture(scope="module")
def runner() -> types.ModuleType:
    return _load_module("qualification_runner_515_ctl", _RUNNER_PATH)


# --- Synthetic deterministic documents --------------------------------------


def _shape(
    *,
    p95: float,
    median: float,
    n: int = 30,
    drift: float = 0.01,
    method: str | None = None,
    spread: float = 4.0,
) -> dict[str, Any]:
    p95_method = method or "nearest_rank_ceil_0.95n"
    return {
        "n": n,
        "count": n,
        "warmups": 3,
        "p95_ms": p95
        if n >= 15 and method != "not_computed_below_15_samples"
        else None,
        "p95_method": p95_method,
        "median_ms": median,
        "min_ms": median - spread / 2,
        "max_ms": median + spread / 2,
        "spread_ms": spread,
        "aa_median_drift_fraction": drift,
    }


def _make_cell(
    cell: str,
    *,
    p95_full: float = 100.0,
    p95_options: float = 40.0,
    n: int = 30,
    aa_drift: float = 0.01,
    duty_drift: float = 0.01,
    duty_busy: tuple[float, float] = (0.10, 0.11),
    noise_status: str = "stable",
    noise_rejected: bool = False,
    correctness: bool = True,
    cleanup: bool = True,
    status: str = "passed",
    sql_scale: float = 1.0,
    omit_sql: tuple[str, ...] = (),
    cpu: float = 10.0,
    mem_mib: float = 120.0,
    scratch: int = 1_000_000,
    queue_depth: int = 0,
    database_bytes: int = 50_000_000,
    pg_version: int = 180002,
    p95_method: str | None = None,
) -> dict[str, Any]:
    sql = {
        key: int(round(value * sql_scale))
        for key, value in BASE_SQL.items()
        if key not in omit_sql
    }
    method = p95_method
    shapes = {
        "full_dashboard": _shape(
            p95=p95_full,
            median=p95_full * 0.8,
            n=n,
            drift=aa_drift,
            method=method,
        ),
        "options_only": _shape(
            p95=p95_options,
            median=p95_options * 0.9,
            n=n,
            drift=aa_drift,
            method=method,
        ),
    }
    services = {
        service: {
            "peak_cpu_percent": cpu,
            "peak_memory_mib": mem_mib,
            "samples": 12,
            "unavailable": None,
            "unavailable_samples": 0,
        }
        for service in ("app", "db", "redis", "rq-worker")
    }
    return {
        "cell": cell,
        "cell_kind": "read",
        "status": status,
        "metrics": {
            "environment": {
                "postgres_version_num": pg_version,
                "max_connections": 100,
                "superuser_reserved_connections": 3,
                "started_services": ["db", "redis", "migrate", "app", "rq-worker"],
                "deviations": [],
            },
            "batch": {
                "counts": {
                    "source_rows": 2880,
                    "eligible_rows": 2880,
                    "excluded_rows": 0,
                    "aggregate_rows": 23040,
                }
            },
            "sql": {
                "pg_delta": sql,
                "statement_counts": {
                    "unavailable": "live HTTP path exposes no per-statement counter"
                },
                "stored_rows_per_graph_expected": 2880,
            },
            "storage": {"peak_owned_scratch_bytes": scratch, "sample_count": 24},
            "targets": {},
            "capacity_claim": "none",
        },
        "oracles": {
            "correctness": {"passed": correctness, "checks": []},
            "cleanup": {"passed": cleanup},
        },
        "timings": {
            "shapes": shapes,
            "publication": {},
            "uncertainty": {
                "noise_status": noise_status,
                "noise_rejected": noise_rejected,
            },
        },
        "resource": {
            "queue": {
                "max_depth": queue_depth,
                "depth_sample_count": 20,
                "oldest_wait_ms": {"unavailable": "oldest_job_read_unavailable"},
            },
            "services": services,
            "database_bytes": database_bytes,
            "cleanup": {"passed": cleanup},
        },
        "noise": {
            "status": noise_status,
            "stable": noise_status == "stable",
            "rejected": noise_rejected,
            "comparison_permitted": False,
            "capacity_claim": "none",
            "aa_probe": {
                "available": True,
                "method": "chronological_half_and_duplicate_pair_interleaved_aa",
                "shapes": {
                    "full_dashboard": aa_drift,
                    "options_only": aa_drift,
                },
                "max_drift_fraction": aa_drift,
                "threshold": 0.05,
                "passed": aa_drift <= 0.05,
            },
            "host_duty_cycle": {
                "available": True,
                "before_available": True,
                "after_available": True,
                "busy_fractions": list(duty_busy),
                "steal_fractions": [0.0, 0.0],
                "drift_fraction": duty_drift,
                "max_busy_fraction": max(duty_busy),
                "max_steal_fraction": 0.0,
            },
        },
        "cleanup": {"passed": cleanup},
        "failures": [] if status == "passed" else ["cell_failed"],
        "notes": [],
    }


def _make_run(
    cells: dict[str, dict[str, Any]],
    *,
    revision_sha: str,
    reference_measured: dict[str, Any] | None = None,
    cleanup_passed: bool = True,
    scenario_group: str = "read_options",
    runner_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if reference_measured is not None:
        runner_doc = dict(reference_measured.get("runner") or {})
        host = reference_measured.get("host_resources") or {}
        suitability = {
            "resources": {
                "cpu_count": host.get("cpu_count"),
                "memory": {"total_bytes": host.get("memory_total_bytes")},
            },
            "production_parity": {},
        }
    else:
        runner_doc = {
            "class": "github-hosted",
            "environment": "github-hosted",
            "os": "Linux",
            "arch": "X64",
            "image_os": "ubuntu24",
            "image_version": "20261220.1",
            "python": "3.12.3",
            "policy": "hosted",
            "github_actions": True,
            "platform": "Linux-6.8",
        }
        suitability = {
            "resources": {
                "cpu_count": 4,
                "memory": {"total_bytes": 16 * 1024**3},
            },
            "production_parity": {},
        }
    if runner_overrides:
        runner_doc.update(runner_overrides)
    return {
        "schema_version": "mkobi.qualification-result/v1",
        "mode": "first-stage",
        "status": "passed" if cleanup_passed else "failed",
        "exit_code": 0 if cleanup_passed else 1,
        "capacity_claim": "none",
        "scenario_group": scenario_group,
        "cells": list(cells.values()),
        "revisions": {
            "revision_sha": revision_sha,
            "workflow_sha": MERGE,
            "lane_identity": {
                "lane": "pull_request",
                "event_name": "pull_request",
                "ref": "refs/pull/7/merge",
                "base_sha": BASE,
                "head_sha": revision_sha,
                "merge_sha": MERGE,
            },
        },
        "runner": runner_doc,
        "suitability": suitability,
        "cleanup": {
            "passed": cleanup_passed,
            "failures": [] if cleanup_passed else ["compose_cleanup_unproved"],
        },
        "failures": [] if cleanup_passed else ["cleanup_failed"],
    }


def _permitted_reference(
    pr: types.ModuleType,
    *,
    cell_overrides: dict[str, Any] | None = None,
    comparison_permitted: bool = True,
    target_provenance: dict[str, Any] | None = None,
    recorded_noise_status: str | None = None,
) -> Any:
    real = pr.load_protected_reference(_REPO_ROOT)
    assert real.identity is not None
    document = copy.deepcopy(dict(real.document))
    measured = document["measured_reference"]
    cells: dict[str, Any] = {}
    for name in ("baseline_1x", "read_3x"):
        overrides = dict(cell_overrides or {})
        cell = _make_cell(name, **overrides)
        if recorded_noise_status is not None:
            cell["noise"]["status"] = recorded_noise_status
            cell["noise"]["stable"] = recorded_noise_status == "stable"
            cell["noise"]["rejected"] = recorded_noise_status == "rejected"
        cells[name] = cell
    measured["cells"] = cells
    measured["comparison_permitted"] = comparison_permitted
    measured["noise_summary"] = {
        "comparison_permitted": comparison_permitted,
        "statuses": {name: cell["noise"]["status"] for name, cell in cells.items()},
        "rejected_cells": [
            name
            for name, cell in cells.items()
            if cell["noise"]["status"] == "rejected"
        ],
        "stable_cells": [
            name for name, cell in cells.items() if cell["noise"]["status"] == "stable"
        ],
        "max_drift_fraction": 0.05,
    }
    if target_provenance is not None:
        document["target_provenance"] = target_provenance
    return pr.ProtectedReference(
        identity=real.identity,
        identity_problems=(),
        document=document,
    )


def _evaluate_pair(
    pr: types.ModuleType,
    *,
    base_kwargs: dict[str, Any] | None = None,
    candidate_kwargs: dict[str, Any] | None = None,
    reference: Any = None,
    reference_cell_overrides: dict[str, Any] | None = None,
    reference_permitted: bool = True,
    base_sha: str = BASE,
    candidate_sha: str = CANDIDATE,
    envelope: Any = None,
    cell_names: tuple[str, ...] = ("baseline_1x", "read_3x"),
    **eval_kwargs: Any,
) -> dict[str, Any]:
    active_reference = reference or _permitted_reference(
        pr,
        cell_overrides=reference_cell_overrides,
        comparison_permitted=reference_permitted,
    )
    measured = active_reference.document["measured_reference"]
    base_cells = {name: _make_cell(name, **(base_kwargs or {})) for name in cell_names}
    candidate_cells = {
        name: _make_cell(name, **(candidate_kwargs or {})) for name in cell_names
    }
    base_run = _make_run(base_cells, revision_sha=base_sha, reference_measured=measured)
    candidate_run = _make_run(
        candidate_cells, revision_sha=candidate_sha, reference_measured=measured
    )
    return pr.evaluate_comparison(
        candidate_run=candidate_run,
        base_run=base_run,
        reference=active_reference,
        candidate_sha=candidate_sha,
        base_sha=base_sha,
        envelope=envelope or pr.BOUNDED_PR_ENVELOPE,
        **eval_kwargs,
    )


def _verdict(report: dict[str, Any]) -> dict[str, Any]:
    return report["regression_verdict"]


# --- Clean positive control and report contract ------------------------------


def test_clean_positive_control_passes_with_two_independent_verdicts(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 200.0, "p95_options": 40.0},
        candidate_kwargs={"p95_full": 205.0, "p95_options": 41.0},
        reference_cell_overrides={"p95_full": 200.0, "p95_options": 40.0},
        lane_identity={
            "lane": "pull_request",
            "event_name": "pull_request",
            "ref": "refs/pull/7/merge",
            "base_sha": BASE,
            "head_sha": CANDIDATE,
            "merge_sha": MERGE,
        },
    )
    assert report["schema_version"] == "mkobi.performance-regression-report/v1"
    verdict = _verdict(report)
    assert verdict["status"] == "pass"
    assert verdict["gate_passed"] is True
    assert report["exit_code"] == 0
    assert verdict["revisions"] == {
        "candidate_sha": CANDIDATE,
        "base_sha": BASE,
        "reference_revision": "20d87c24c1514b983c980ddde2b84096f77176e6",
    }
    assert report["reference_identity"]["verified"] is True
    assert report["comparisons"]["matched_base"]["verdict"] == "pass"
    assert report["comparisons"]["fixed_reference"]["verdict"] == "pass"
    assert report["comparisons"]["matched_base"]["noise_comparison_permitted"] is True
    assert (
        report["comparisons"]["fixed_reference"]["noise_comparison_permitted"] is True
    )
    baseline_cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    full = next(
        entry for entry in baseline_cell["shapes"] if entry["shape"] == "full_dashboard"
    )
    assert full["p95_delta"]["base"] == 200.0
    assert full["p95_delta"]["candidate"] == 205.0
    assert full["p95_delta"]["relative_delta_fraction"] == 0.025
    assert full["p95_regression"] is False
    assert full["base"]["samples"] == 30
    assert full["base"]["spread_fraction"] is not None
    typed_missing = baseline_cell["missing_measurements"]
    assert all(item["required"] is False for item in typed_missing)
    assert {item["metric"] for item in typed_missing} == {
        "queue.oldest_wait_ms",
        "sql.statement_counts",
    }
    targets = report["target_verdict"]
    assert set(targets) >= {
        "dia_200ms_p95",
        "obj_011_c1_10x_30s",
        "obj_011_c2_refusal",
        "task_362",
    }
    assert targets["dia_200ms_p95"]["status"] == "met"
    assert targets["dia_200ms_p95"]["target_ms"] == 200.0
    assert targets["dia_200ms_p95"]["bounded_fixture_only"] is True
    assert "269,892-row" in targets["dia_200ms_p95"]["note"]
    assert targets["obj_011_c1_10x_30s"]["status"] == "unmeasured"
    assert targets["obj_011_c2_refusal"]["status"] == "unmeasured"
    assert targets["task_362"] == "blocked"
    assert targets["affects_gate"] is False
    assert report["policy"]["noise_max_drift_fraction"] == 0.05
    assert report["policy"]["regression_max_slowdown_fraction"] == 0.1
    assert report["policy"]["min_p95_samples"] == 15
    assert report["policy"]["p95_method"] == "nearest_rank_ceil_0.95n"
    assert report["capacity_claim"] == "none"
    assert report["artifact_policy"]["retention_days"] == 7
    assert report["artifact_policy"]["sanitized"] is True
    assert "raw_ms" not in json.dumps(report)
    assert pr.find_sanitization_problems(report) == []


def test_policy_constants_match_approved_po_decisions(pr: types.ModuleType) -> None:
    assert pr.NOISE_MAX_DRIFT_FRACTION == 0.05
    assert pr.REGRESSION_MAX_SLOWDOWN_FRACTION == 0.10
    assert pr.MIN_P95_SAMPLES == 15
    assert pr.BOUNDED_PR_ENVELOPE.max_wall_seconds == 900
    assert pr.BOUNDED_PR_ENVELOPE.max_confirmation_reruns == 1
    assert pr.BOUNDED_PR_ENVELOPE.max_scratch_bytes == 3 * 1024**3
    assert pr.BOUNDED_PR_ENVELOPE.cells == ("baseline_1x", "read_3x")
    assert pr.BOUNDED_PR_ENVELOPE.artifact_retention_days == 7
    assert pr.BOUNDED_PR_ENVELOPE.capacity_claim == "none"
    assert pr.BOUNDED_PR_ENVELOPE.scenario_group == "read_options"


# --- Injected regressions ----------------------------------------------------


def test_injected_time_regression_beyond_ten_percent_is_detected(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 130.0},
        reference_cell_overrides={"p95_full": 100.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "regression"
    assert verdict["reason_code"] == "regression_boundary_exceeded"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    assert report["comparisons"]["matched_base"]["verdict"] == "regression"
    assert report["comparisons"]["fixed_reference"]["verdict"] == "regression"
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert cell["verdict"] == "regression"
    assert any(
        entry["shape"] == "full_dashboard" and entry["p95_regression"] is True
        for entry in cell["shapes"]
    )


def test_regression_boundary_is_strictly_greater_than_ten_percent(
    pr: types.ModuleType,
) -> None:
    at_boundary = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 110.0},
        reference_cell_overrides={"p95_full": 100.0},
    )
    assert _verdict(at_boundary)["status"] == "pass"
    over_boundary = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 110.001},
        reference_cell_overrides={"p95_full": 100.0},
    )
    assert _verdict(over_boundary)["status"] == "regression"


def test_injected_extra_work_sql_counter_regression_is_detected(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0, "sql_scale": 1.50},
        reference_cell_overrides={"p95_full": 100.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "regression"
    assert report["exit_code"] == 1
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    regressed = [
        entry["metric"]
        for entry in cell["counters"]
        if entry.get("regression_boundary_exceeded") is True
    ]
    assert "sql.pg_delta.tup_fetched" in regressed
    assert "sql.pg_delta.tup_returned" in regressed
    assert any(
        item["code"] == "regression_boundary_exceeded" for item in cell["failures"]
    )


def test_injected_resource_memory_regression_is_detected(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "mem_mib": 120.0},
        candidate_kwargs={"p95_full": 100.0, "mem_mib": 200.0},
        reference_cell_overrides={"p95_full": 100.0, "mem_mib": 120.0},
    )
    assert _verdict(report)["status"] == "regression"
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    regressed = [
        entry["metric"]
        for entry in cell["counters"]
        if entry.get("regression_boundary_exceeded") is True
    ]
    assert "resource_peaks.app.peak_memory_mib" in regressed


def test_resource_bound_exceeded_fails_closed(pr: types.ModuleType) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "scratch": 1_000_000},
        candidate_kwargs={
            "p95_full": 100.0,
            "scratch": pr.BOUNDED_PR_ENVELOPE.max_scratch_bytes + 1,
        },
        reference_cell_overrides={"p95_full": 100.0, "scratch": 1_000_000},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "resource_bound_exceeded"
    assert report["exit_code"] == 1


def test_cumulative_drift_against_fixed_reference_is_regression(
    pr: types.ModuleType,
) -> None:
    # Matched base/candidate is flat (the previous PR already moved base), but
    # the unchanged fixed reference still detects the accumulated slowdown.
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 125.0},
        candidate_kwargs={"p95_full": 126.0},
        reference_cell_overrides={"p95_full": 110.0},
    )
    verdict = _verdict(report)
    assert report["comparisons"]["matched_base"]["verdict"] == "pass"
    assert report["comparisons"]["fixed_reference"]["verdict"] == "regression"
    assert verdict["status"] == "regression"
    assert report["exit_code"] == 1
    reference_cell = report["comparisons"]["fixed_reference"]["cells"]["baseline_1x"]
    assert reference_cell["verdict"] == "regression"


# --- Correctness, missing metric, insufficient samples -----------------------


def test_wrong_output_correctness_failure_is_fail_and_never_traded_for_timing(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 50.0, "correctness": False},
        reference_cell_overrides={"p95_full": 100.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "correctness_failed"
    assert report["exit_code"] == 1
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert cell["verdict"] == "fail"
    assert cell["correctness"]["candidate"] is False
    assert any(
        item["code"] == "candidate_correctness_failed" for item in cell["failures"]
    )


def test_missing_required_metric_fails_closed(pr: types.ModuleType) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0, "omit_sql": ("tup_fetched",)},
        reference_cell_overrides={"p95_full": 100.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "missing_required_measurement"
    assert report["exit_code"] == 1
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    missing = {item["metric"]: item for item in cell["missing_measurements"]}
    assert "sql.pg_delta.tup_fetched" in missing
    assert missing["sql.pg_delta.tup_fetched"]["required"] is True
    assert (
        missing["sql.pg_delta.tup_fetched"]["candidate_reason"] == "missing_measurement"
    )


def test_p95_below_fifteen_samples_is_inconclusive_and_never_invented(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "n": 10},
        candidate_kwargs={"p95_full": 180.0, "n": 10},
        reference_cell_overrides={"p95_full": 100.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["rerun_eligible"] is True
    assert report["exit_code"] == 2
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert cell["verdict"] == "inconclusive"
    full = next(entry for entry in cell["shapes"] if entry["shape"] == "full_dashboard")
    assert full["p95_valid"] is False
    assert full["p95_unavailable_reason"] == "insufficient_samples"
    assert full["p95_regression"] is False
    assert "insufficient_samples" in cell["reason_codes"]


def test_non_nearest_rank_p95_method_is_refused(pr: types.ModuleType) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "p95_method": "linear_interpolation"},
        candidate_kwargs={"p95_full": 100.0, "p95_method": "linear_interpolation"},
        reference_cell_overrides={"p95_full": 100.0},
    )
    # The reference comparison still uses nearest-rank p95 and passes, while the
    # matched comparison refuses the non-510 p95 method as missing evidence.
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "missing_required_measurement"


# --- Noise / inconclusive ----------------------------------------------------


def test_noisy_environment_over_five_percent_is_inconclusive_not_regression(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={
            "p95_full": 180.0,
            "duty_drift": 0.08,
            "duty_busy": (0.10, 0.20),
            "noise_status": "rejected",
            "noise_rejected": True,
        },
        reference_cell_overrides={"p95_full": 100.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] == "noise_rejected"
    assert verdict["rerun_eligible"] is True
    assert report["exit_code"] == 2
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert cell["verdict"] == "inconclusive"
    assert cell["noise"]["status"] == "rejected"
    assert cell["noise"]["comparison_permitted"] is False
    assert "noise_rejected" in cell["reason_codes"]


def test_recorded_noise_rejection_is_honoured_even_with_stable_evidence(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={
            "p95_full": 100.0,
            "noise_status": "rejected",
            "noise_rejected": True,
        },
        candidate_kwargs={"p95_full": 100.0},
        reference_cell_overrides={"p95_full": 100.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] == "noise_rejected"


def test_cross_arm_host_drift_over_five_percent_is_rejected(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "duty_busy": (0.10, 0.10)},
        candidate_kwargs={"p95_full": 100.0, "duty_busy": (0.20, 0.20)},
        reference_cell_overrides={"p95_full": 100.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert cell["noise"]["cross_arm_duty_drift_fraction"] == 0.1
    assert cell["verdict"] == "inconclusive"


def test_environment_drift_between_arms_is_inconclusive(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "pg_version": 180002},
        candidate_kwargs={"p95_full": 100.0, "pg_version": 180003},
        reference_cell_overrides={"p95_full": 100.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] == "environment_drift"
    assert report["exit_code"] == 2
    matched_env = report["environment"]["matched_base"]
    assert matched_env["drift_detected"] is True
    assert any(
        diff["field"] == "environment.postgres_version_num"
        for diff in matched_env["differences"]
    )


# --- Reference honesty: the 510 reference is initial/noise-rejected ----------


def test_real_510_reference_is_not_treated_as_calibrated_threshold(
    pr: types.ModuleType,
) -> None:
    reference = pr.load_protected_reference(_REPO_ROOT)
    assert reference.verified is True
    assert reference.comparison_permitted is False
    base_cells = {
        name: _make_cell(name, p95_full=100.0) for name in ("baseline_1x", "read_3x")
    }
    candidate_cells = {
        name: _make_cell(name, p95_full=100.0) for name in ("baseline_1x", "read_3x")
    }
    base_run = _make_run(
        base_cells, revision_sha=BASE, reference_measured=reference.measured
    )
    candidate_run = _make_run(
        candidate_cells, revision_sha=CANDIDATE, reference_measured=reference.measured
    )
    report = pr.evaluate_comparison(
        candidate_run=candidate_run,
        base_run=base_run,
        reference=reference,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 2
    assert report["comparisons"]["matched_base"]["verdict"] == "pass"
    fixed = report["comparisons"]["fixed_reference"]
    assert fixed["verdict"] == "inconclusive"
    assert fixed["reference_comparison_permitted"] is False
    cell = fixed["cells"]["baseline_1x"]
    assert cell["verdict"] == "inconclusive"
    assert "reference_comparison_not_permitted" in cell["reason_codes"]
    assert cell["noise"]["status"] == "inconclusive"
    assert (
        report["regression_verdict"]["reason_code"]
        == "reference_comparison_not_permitted"
    )
    # The recorded values are never rewritten or altered by evaluation.
    assert reference.document["measured_reference"]["comparison_permitted"] is False
    assert (
        reference.document["measured_reference"]["cells"]["baseline_1x"]["shapes"][
            "full_dashboard"
        ]["p95_ms"]
        == 253.972
    )


def test_improvement_is_reported_without_claiming_effect_or_failing(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 97.0},
        reference_cell_overrides={"p95_full": 100.0},
    )
    assert _verdict(report)["status"] == "pass"
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    full = next(entry for entry in cell["shapes"] if entry["shape"] == "full_dashboard")
    assert full["p95_delta"]["direction"] == "decrease"
    assert full["p95_regression"] is False


# --- Target verdict separation -----------------------------------------------


def test_target_miss_is_reported_independently_and_does_not_fail_regression_gate(
    pr: types.ModuleType,
) -> None:
    real = pr.load_protected_reference(_REPO_ROOT)
    targets = copy.deepcopy(dict(real.document["target_provenance"]))
    targets["dia_200ms_p95"] = {
        **targets["dia_200ms_p95"],
        "status": "miss",
        "observed_p95_ms": {"baseline_1x": 250.0, "read_3x": 250.0},
    }
    reference = _permitted_reference(
        pr,
        cell_overrides={"p95_full": 100.0, "p95_options": 250.0},
        target_provenance=targets,
    )
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "p95_options": 250.0},
        candidate_kwargs={"p95_full": 101.0, "p95_options": 252.0},
        reference=reference,
    )
    verdict = _verdict(report)
    assert verdict["status"] == "pass"
    assert verdict["gate_passed"] is True
    assert report["exit_code"] == 0
    target = report["target_verdict"]["dia_200ms_p95"]
    assert target["status"] == "miss"
    assert target["baseline_recorded_status"] == "miss"
    assert target["bounded_fixture_only"] is True
    assert report["target_verdict"]["affects_gate"] is False


def test_regression_never_alters_the_absolute_target_verdict(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "p95_options": 30.0},
        candidate_kwargs={"p95_full": 130.0, "p95_options": 32.0},
        reference_cell_overrides={"p95_full": 100.0, "p95_options": 30.0},
    )
    assert _verdict(report)["status"] == "regression"
    assert report["target_verdict"]["dia_200ms_p95"]["status"] == "met"
    assert report["target_verdict"]["affects_gate"] is False


# --- Invalid reference fail-closed ------------------------------------------


def _write_repo_copy(
    tmp_path: Path,
    *,
    reference_transform: Any = None,
    manifest_transform: Any = None,
    omit_reference: bool = False,
    omit_manifest: bool = False,
) -> Path:
    repo = tmp_path / "repo"
    (repo / "tests" / "dashboard_packages" / "fixtures").mkdir(parents=True)
    reference = (_REPO_ROOT / _REFERENCE_REL).read_bytes()
    manifest = (_REPO_ROOT / _MANIFEST_REL).read_bytes()
    if reference_transform is not None:
        reference = reference_transform(reference)
    if manifest_transform is not None:
        manifest = manifest_transform(manifest)
    if not omit_reference:
        (repo / _REFERENCE_REL).write_bytes(reference)
    if not omit_manifest:
        (repo / _MANIFEST_REL).write_bytes(manifest)
    (repo / _FIXTURE_MODULE_REL).write_bytes(
        (_REPO_ROOT / _FIXTURE_MODULE_REL).read_bytes()
    )
    return repo


def test_reference_identity_accepts_crlf_checkout_line_endings(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    def to_crlf(raw: bytes) -> bytes:
        return raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")

    repo = _write_repo_copy(
        tmp_path, reference_transform=to_crlf, manifest_transform=to_crlf
    )
    identity, problems = pr.verify_reference_identity(repo)
    assert problems == ()
    assert identity is not None
    assert (
        identity.content_sha256 == pr.REFERENCE_IDENTITY_PIN["reference_content_sha256"]
    )
    assert identity.manifest_sha256 == pr.REFERENCE_IDENTITY_PIN["manifest_sha256"]


@pytest.mark.parametrize(
    ("mutation", "expected_code"),
    [
        ("reference_digest", "reference_digest_mismatch"),
        ("reference_json", "reference_invalid_json"),
        ("reference_schema", "reference_schema_mismatch"),
        ("manifest_digest", "manifest_digest_mismatch"),
        ("recipe", "reference_recipe_mismatch"),
        ("missing_reference", "reference_missing"),
        ("missing_manifest", "manifest_missing"),
    ],
)
def test_reference_identity_mutations_fail_closed_with_typed_problem(
    pr: types.ModuleType,
    tmp_path: Path,
    mutation: str,
    expected_code: str,
) -> None:
    reference_transform = None
    manifest_transform = None
    omit_reference = False
    omit_manifest = False
    if mutation == "reference_digest":
        reference_transform = lambda raw: raw.replace(b"253.972", b"253.973")
    elif mutation == "reference_json":
        reference_transform = lambda _raw: b"{not-json"
    elif mutation == "reference_schema":
        reference_transform = lambda raw: raw.replace(
            b"mkobi.qualification-reference/v1", b"mkobi.qualification-reference/v9"
        )
    elif mutation == "manifest_digest":
        manifest_transform = lambda raw: raw + b"\n# tampered\n"
    elif mutation == "recipe":
        reference_transform = lambda raw: raw.replace(
            b"theiss-first-stage-synthetic-v1", b"theiss-first-stage-synthetic-v2"
        )
    elif mutation == "missing_reference":
        omit_reference = True
    elif mutation == "missing_manifest":
        omit_manifest = True
    repo = _write_repo_copy(
        tmp_path,
        reference_transform=reference_transform,
        manifest_transform=manifest_transform,
        omit_reference=omit_reference,
        omit_manifest=omit_manifest,
    )
    before_reference = (
        (repo / _REFERENCE_REL).read_bytes()
        if (repo / _REFERENCE_REL).exists()
        else None
    )
    identity, problems = pr.verify_reference_identity(repo)
    assert identity is None
    assert expected_code in {problem.code for problem in problems}
    # Verification never writes or repairs the reference.
    if before_reference is not None:
        assert (repo / _REFERENCE_REL).read_bytes() == before_reference
    protected = pr.load_protected_reference(repo)
    report = pr.evaluate_comparison(
        candidate_run=None,
        base_run=None,
        reference=protected,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
    )
    verdict = _verdict(report)
    assert verdict["status"] == "invalid_reference"
    assert verdict["reason_code"] == "invalid_reference"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    assert report["reference_identity"]["verified"] is False
    assert report["target_verdict"]["dia_200ms_p95"]["status"] == "unmeasured"


def test_invalid_reference_fails_before_runner_invocation(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        calls.append(list(argv))
        return 0, "", ""

    repo = _write_repo_copy(tmp_path, omit_reference=True)
    report = pr.execute_comparison(
        repo_root=repo,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity={"lane": "pull_request"},
        scratch_root=tmp_path / "scratch",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="invalid-ref",
        invocation_token="a" * 64,
        invoker=invoker,
    )
    assert calls == []
    assert _verdict(report)["status"] == "invalid_reference"
    assert report["exit_code"] == 1


def test_report_writer_refuses_reference_path_and_is_bounded(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference_path = _REPO_ROOT / _REFERENCE_REL
    before = reference_path.read_bytes()
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0},
        reference_cell_overrides={"p95_full": 100.0},
    )
    with pytest.raises(pr.PerformanceRegressionError):
        pr.write_report(reference_path, report)
    assert reference_path.read_bytes() == before
    target = tmp_path / "report.json"
    written = pr.write_report(target, report)
    assert written == target.stat().st_size
    assert json.loads(target.read_text(encoding="utf-8"))["exit_code"] == 0
    assert not (tmp_path / ".report.json.tmp").exists()
    unsanitized = copy.deepcopy(report)
    unsanitized["leak"] = "C:\\\\py_dev\\\\mkobi"
    with pytest.raises(pr.PerformanceRegressionError):
        pr.write_report(tmp_path / "bad.json", unsanitized)


# --- Routing selector --------------------------------------------------------


def test_routing_docs_only_allowlist_skips_runtime_with_recorded_reason(
    pr: types.ModuleType,
) -> None:
    result = pr.route_impact(
        base_sha=BASE,
        candidate_sha=CANDIDATE,
        changed_paths=["docs/06-backend/testing.md", "README.md"],
    )
    assert result.decision is pr.RouteDecision.RUNTIME_SKIP_NON_IMPACT
    assert result.scenarios == ()
    assert result.gate_passed is True
    document = result.to_dict()
    assert document["deterministic_checks"] == "required"
    assert document["test_shadow"] == "advisory_unchanged"
    assert document["schema_version"] == "mkobi.impact-routing/v1"
    assert document["review_map_revision"] == pr.ROUTING_MAP_REVISION
    assert {reason["rule_id"] for reason in document["reasons"]} == {
        "docs-only",
        "root-markdown",
    }


@pytest.mark.parametrize(
    ("paths", "reason_code"),
    [
        (
            ["src/mkobi/services/ingestion_batch_service.py"],
            "performance_relevant_change",
        ),
        (["docs/x.md", "src/mkobi/app.py"], "performance_relevant_change"),
        (["tests/conftest.py"], "unmapped_or_cross_cutting"),
        (["newdir/unknown.txt"], "unmapped_or_cross_cutting"),
        ([], "empty_scope_escalated"),
        (None, "missing_scope_escalated"),
        (["../outside/secret.txt"], "unresolvable_path"),
        (["C:/absolute/path.py"], "unresolvable_path"),
        (["docs\\windows\\path.md"], "unresolvable_path"),
        ([123], "unresolvable_path"),
    ],
)
def test_routing_conservative_cases_require_all_bounded_scenarios(
    pr: types.ModuleType,
    paths: Any,
    reason_code: str,
) -> None:
    result = pr.route_impact(
        base_sha=BASE,
        candidate_sha=CANDIDATE,
        changed_paths=paths,
    )
    assert result.decision is pr.RouteDecision.RUNTIME_REQUIRED
    assert result.reason_code == reason_code
    assert result.scenarios == ("baseline_1x", "read_3x")
    assert result.gate_passed is True
    assert result.to_dict()["deterministic_checks"] == "required"


def test_routing_invalid_revision_identity_fails_closed(
    pr: types.ModuleType,
) -> None:
    for base_sha, candidate_sha in (
        ("not-a-sha", CANDIDATE),
        (BASE, ""),
        (None, CANDIDATE),
    ):
        result = pr.route_impact(
            base_sha=base_sha,
            candidate_sha=candidate_sha,
            changed_paths=["docs/06-backend/testing.md"],
        )
        assert result.decision is pr.RouteDecision.INVALID_ROUTING
        assert result.reason_code == "invalid_revision_identity"
        assert result.gate_passed is False
        assert result.scenarios == ()


def test_routing_document_validation_fails_closed_on_bad_shape(
    pr: types.ModuleType,
) -> None:
    valid = pr.route_impact(
        base_sha=BASE,
        candidate_sha=CANDIDATE,
        changed_paths=["src/mkobi/app.py"],
    ).to_dict()
    validated = pr.validate_routing_document(valid)
    assert validated.decision is pr.RouteDecision.RUNTIME_REQUIRED
    assert validated.scenarios == ("baseline_1x", "read_3x")
    mutations = [
        None,
        {},
        {**valid, "schema_version": "wrong"},
        {**valid, "decision": "unknown"},
        {**valid, "scenarios": ["ten_x"]},
        {**valid, "base_sha": "bad"},
        {**valid, "changed_paths": "not-a-list"},
        {key: value for key, value in valid.items() if key != "reason_code"},
    ]
    for document in mutations:
        result = pr.validate_routing_document(document)
        assert result.decision is pr.RouteDecision.INVALID_ROUTING
        assert result.gate_passed is False
    skip_with_scenarios = {**valid, "decision": "runtime_skip_non_impact"}
    assert (
        pr.validate_routing_document(skip_with_scenarios).decision
        is pr.RouteDecision.INVALID_ROUTING
    )


def test_skip_non_impact_does_not_skip_deterministic_guards(
    pr: types.ModuleType,
) -> None:
    reference = pr.load_protected_reference(_REPO_ROOT)
    routing = pr.route_impact(
        base_sha=BASE,
        candidate_sha=CANDIDATE,
        changed_paths=["docs/06-backend/testing.md"],
    )
    skipped = pr.evaluate_comparison(
        candidate_run=None,
        base_run=None,
        reference=reference,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        routing=routing,
        deterministic_checks_passed=True,
    )
    assert _verdict(skipped)["status"] == "skip_non_impact"
    assert skipped["exit_code"] == 0
    assert _verdict(skipped)["gate_passed"] is True
    failed = pr.evaluate_comparison(
        candidate_run=None,
        base_run=None,
        reference=reference,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        routing=routing,
        deterministic_checks_passed=False,
    )
    assert _verdict(failed)["status"] == "fail"
    assert _verdict(failed)["reason_code"] == "deterministic_checks_failed"
    assert failed["exit_code"] == 1


def test_invalid_routing_and_unauthorised_envelope_fail_closed(
    pr: types.ModuleType,
) -> None:
    reference = pr.load_protected_reference(_REPO_ROOT)
    invalid = pr.route_impact(
        base_sha="bad",
        candidate_sha=CANDIDATE,
        changed_paths=["src/mkobi/app.py"],
    )
    report = pr.evaluate_comparison(
        candidate_run=None,
        base_run=None,
        reference=reference,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        routing=invalid,
    )
    assert _verdict(report)["status"] == "fail"
    assert _verdict(report)["reason_code"] == "invalid_routing"
    assert report["exit_code"] == 1
    unauthorised = pr.evaluate_comparison(
        candidate_run=None,
        base_run=None,
        reference=reference,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        envelope=pr.BOUNDED_PR_ENVELOPE,
        selected_cells=("fresh",),
    )
    assert _verdict(unauthorised)["status"] == "unavailable"
    assert _verdict(unauthorised)["reason_code"] == "envelope_not_authorized"
    assert unauthorised["exit_code"] == 2


# --- Runner invocation, bounded rerun and recovery --------------------------


def test_build_runner_argv_calls_single_revision_runner_with_pinned_identity(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    argv = pr.build_runner_argv(
        repo_root=tmp_path / "repo",
        revision_sha=CANDIDATE,
        output_path=tmp_path / "out.json",
        scratch_root=tmp_path / "scratch",
        origin=tmp_path / "origin",
        run_key="ci-1",
        invocation_token="a" * 64,
        lane_identity={
            "lane": "pull_request",
            "event_name": "pull_request",
            "ref": "refs/pull/7/merge",
            "base_sha": BASE,
            "head_sha": CANDIDATE,
            "merge_sha": MERGE,
        },
        envelope=pr.BOUNDED_PR_ENVELOPE,
        workflow_sha=MERGE,
    )
    assert argv[:5] == [
        sys.executable,
        ".ai/tools/qualification_runner.py",
        "run",
        "--mode",
        "first-stage",
    ]
    assert argv[argv.index("--revision-sha") + 1] == CANDIDATE
    assert argv[argv.index("--manifest") + 1] == _MANIFEST_REL
    assert argv[argv.index("--lane") + 1] == "pull_request"
    assert argv[argv.index("--scenario-group") + 1] == "read_options"
    assert argv[argv.index("--workflow-sha") + 1] == MERGE
    assert argv[argv.index("--base-sha") + 1] == BASE
    assert argv[argv.index("--head-sha") + 1] == CANDIDATE
    assert argv[argv.index("--merge-sha") + 1] == MERGE
    assert argv[argv.index("--lane-ref") + 1] == "refs/pull/7/merge"
    assert "--parallel" not in argv


def _fake_cycle_invoker(
    pr: types.ModuleType,
    doc_factory: Any,
) -> tuple[Any, list[list[str]]]:
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        output = Path(cli[cli.index("--output") + 1])
        revision = cli[cli.index("--revision-sha") + 1]
        attempt = 2 if "-r2-" in cli[cli.index("--run-key") + 1] else 1
        role = "base" if revision == BASE else "candidate"
        document = doc_factory(role=role, attempt=attempt)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(document), encoding="utf-8")
        return 0, "", ""

    return invoker, calls


def _stable_run(
    pr: types.ModuleType, *, revision: str, p95: float, reference: Any
) -> Any:
    cells = {
        name: _make_cell(name, p95_full=p95) for name in ("baseline_1x", "read_3x")
    }
    return _make_run(
        cells,
        revision_sha=revision,
        reference_measured=reference.document["measured_reference"],
    )


def test_bounded_confirmation_rerun_recovers_once_within_budget(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        if attempt == 1:
            cells = {
                name: _make_cell(
                    name,
                    p95_full=100.0,
                    duty_drift=0.08,
                    duty_busy=(0.10, 0.20),
                    noise_status="rejected",
                    noise_rejected=True,
                )
                for name in ("baseline_1x", "read_3x")
            }
            return _make_run(
                cells,
                revision_sha=revision,
                reference_measured=reference.document["measured_reference"],
            )
        return _stable_run(pr, revision=revision, p95=102.0, reference=reference)

    invoker, calls = _fake_cycle_invoker(pr, factory)
    report = pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity={"lane": "pull_request", "event_name": "pull_request"},
        scratch_root=tmp_path / "scratch",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="ci-1",
        invocation_token="a" * 64,
        invoker=invoker,
        reference=reference,
    )
    assert _verdict(report)["status"] == "pass"
    assert report["confirmation_rerun"]["attempted"] is True
    assert report["confirmation_rerun"]["attempts"] == 2
    assert report["confirmation_rerun"]["reason"] == "inconclusive_confirmation_rerun"
    assert len(calls) == 4
    # Base is always invoked before candidate, and each invocation handles one
    # revision only.
    revisions = [call[call.index("--revision-sha") + 1] for call in calls]
    assert revisions == [BASE, CANDIDATE, BASE, CANDIDATE]


def test_still_inconclusive_after_one_rerun_is_no_pass_and_never_three_attempts(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        cells = {
            name: _make_cell(name, p95_full=100.0, n=10)
            for name in ("baseline_1x", "read_3x")
        }
        return _make_run(
            cells,
            revision_sha=revision,
            reference_measured=reference.document["measured_reference"],
        )

    invoker, calls = _fake_cycle_invoker(pr, factory)
    report = pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity={"lane": "pull_request", "event_name": "pull_request"},
        scratch_root=tmp_path / "scratch",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="ci-2",
        invocation_token="a" * 64,
        invoker=invoker,
        reference=reference,
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 2
    assert report["confirmation_rerun"]["attempts"] == 2
    assert report["confirmation_rerun"]["reason"] == "rerun_limit_reached"
    assert len(calls) == 4


def test_confirmation_rerun_is_not_attempted_after_regression_or_past_budget(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})

    def regression_factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        p95 = 100.0 if role == "base" else 140.0
        return _stable_run(pr, revision=revision, p95=p95, reference=reference)

    invoker, calls = _fake_cycle_invoker(pr, regression_factory)
    report = pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity={"lane": "pull_request", "event_name": "pull_request"},
        scratch_root=tmp_path / "scratch",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="ci-3",
        invocation_token="a" * 64,
        invoker=invoker,
        reference=reference,
    )
    assert _verdict(report)["status"] == "regression"
    assert report["confirmation_rerun"]["attempted"] is False
    assert len(calls) == 2

    def noisy_factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        cells = {
            name: _make_cell(
                name, p95_full=100.0, duty_drift=0.09, noise_status="rejected"
            )
            for name in ("baseline_1x", "read_3x")
        }
        return _make_run(
            cells,
            revision_sha=revision,
            reference_measured=reference.document["measured_reference"],
        )

    clock_values = iter([0.0, 0.0, 0.0, 0.0, 950.0, 950.0, 950.0, 950.0])
    invoker2, calls2 = _fake_cycle_invoker(pr, noisy_factory)
    budget_report = pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity={"lane": "pull_request", "event_name": "pull_request"},
        scratch_root=tmp_path / "scratch-budget",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="ci-4",
        invocation_token="a" * 64,
        invoker=invoker2,
        monotonic=lambda: next(clock_values),
        reference=reference,
    )
    assert _verdict(budget_report)["status"] == "inconclusive"
    assert budget_report["confirmation_rerun"]["reason"] == "wall_budget_exhausted"
    assert len(calls2) <= 2


def test_execute_comparison_passes_single_revision_calls_without_rerun_on_pass(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        return _stable_run(pr, revision=revision, p95=100.0, reference=reference)

    invoker, calls = _fake_cycle_invoker(pr, factory)
    report = pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity={"lane": "pull_request", "event_name": "pull_request"},
        scratch_root=tmp_path / "scratch",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="ci-5",
        invocation_token="a" * 64,
        invoker=invoker,
        reference=reference,
    )
    assert _verdict(report)["status"] == "pass"
    assert len(calls) == 2
    assert report["confirmation_rerun"]["attempted"] is False


# --- CLI contracts -----------------------------------------------------------


def test_cli_route_exit_codes(
    pr: types.ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "routing.json"
    code = pr.main([
        "route",
        "--base-sha",
        BASE,
        "--head-sha",
        CANDIDATE,
        "--changed-paths",
        "docs/06-backend/testing.md",
        "--output",
        str(output),
    ])
    assert code == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["decision"] == "runtime_skip_non_impact"
    assert (
        pr.main([
            "route",
            "--base-sha",
            "bad",
            "--head-sha",
            CANDIDATE,
            "--changed-paths",
            "src/mkobi/app.py",
        ])
        == 1
    )
    assert (
        pr.main([
            "route",
            "--base-sha",
            BASE,
            "--head-sha",
            CANDIDATE,
            "--changed-paths",
            "src/mkobi/app.py",
            "--envelope",
            "unknown",
        ])
        == 3
    )
    capsys.readouterr()


def test_cli_compare_uses_real_reference_fail_closed_for_uncalibrated_reference(
    pr: types.ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    reference = pr.load_protected_reference(_REPO_ROOT)
    base_run = _make_run(
        {"baseline_1x": _make_cell("baseline_1x"), "read_3x": _make_cell("read_3x")},
        revision_sha=BASE,
        reference_measured=reference.measured,
    )
    candidate_run = _make_run(
        {
            "baseline_1x": _make_cell("baseline_1x", p95_full=101.0),
            "read_3x": _make_cell("read_3x", p95_full=101.0),
        },
        revision_sha=CANDIDATE,
        reference_measured=reference.measured,
    )
    base_path = tmp_path / "base.json"
    candidate_path = tmp_path / "candidate.json"
    base_path.write_text(json.dumps(base_run), encoding="utf-8")
    candidate_path.write_text(json.dumps(candidate_run), encoding="utf-8")
    output = tmp_path / "comparison.json"
    code = pr.main([
        "compare",
        "--candidate-result",
        str(candidate_path),
        "--base-result",
        str(base_path),
        "--candidate-sha",
        CANDIDATE,
        "--base-sha",
        BASE,
        "--output",
        str(output),
    ])
    assert code == 2
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["regression_verdict"]["status"] == "inconclusive"
    assert (
        report["regression_verdict"]["reason_code"]
        == "reference_comparison_not_permitted"
    )
    assert report["comparisons"]["matched_base"]["verdict"] == "pass"
    # A caller cannot point the comparison at an unpinned reference path.
    assert (
        pr.main([
            "compare",
            "--candidate-result",
            str(candidate_path),
            "--base-result",
            str(base_path),
            "--candidate-sha",
            CANDIDATE,
            "--base-sha",
            BASE,
            "--reference",
            str(base_path),
        ])
        == 3
    )
    capsys.readouterr()


def test_cli_run_rejects_first_stage_envelope_for_bounded_pr_lane(
    pr: types.ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = pr.main([
        "run",
        "--candidate-sha",
        CANDIDATE,
        "--base-sha",
        BASE,
        "--origin-base",
        str(tmp_path / "origin-base"),
        "--origin-candidate",
        str(tmp_path / "origin-candidate"),
        "--scratch-root",
        str(tmp_path / "scratch"),
        "--run-key",
        "ci-6",
        "--invocation-token",
        "a" * 64,
        "--lane",
        "pull_request",
        "--envelope",
        "first_stage_approved",
    ])
    assert code == 3
    capsys.readouterr()


def test_pinned_workload_and_envelope_validation(pr: types.ModuleType) -> None:
    reference = pr.load_protected_reference(_REPO_ROOT)
    with pytest.raises(pr.UsageError):
        pr.evaluate_comparison(
            candidate_run=None,
            base_run=None,
            reference=reference,
            candidate_sha="not-a-sha",
            base_sha=BASE,
        )
    with pytest.raises(pr.UsageError):
        pr.evaluate_comparison(
            candidate_run=None,
            base_run=None,
            reference=reference,
            candidate_sha=CANDIDATE,
            base_sha=BASE,
            workload_id="some-other-workload",
        )
