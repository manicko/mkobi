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
import subprocess
import sys
import types
from collections.abc import Mapping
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
ALL_CELLS = ("baseline_1x", "read_3x", "fresh", "append", "concurrent_load")
SINGLE_OBSERVATION_CELLS = ("fresh", "append", "concurrent_load")
_PUBLICATION_BASE = {
    "create_ms": 40.0,
    "upload_ms": 80.0,
    "finalize_ms": 45.0,
    "queue_wait_ms": 9000.0,
    "publish_ms": 9000.0,
}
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
    drift: float | None = 0.01,
    method: str | None = None,
    spread: float = 4.0,
    warmups: int | None = None,
) -> dict[str, Any]:
    p95_method = method or (
        "nearest_rank_ceil_0.95n" if n >= 15 else "not_computed_below_15_samples"
    )
    reported_p95 = (
        p95 if n >= 15 and p95_method != "not_computed_below_15_samples" else None
    )
    return {
        "n": n,
        "count": n,
        "warmups": (0 if n == 1 else 3) if warmups is None else warmups,
        "p95_ms": reported_p95,
        "p95_method": p95_method,
        "median_ms": median,
        "min_ms": median - spread / 2,
        "max_ms": median + spread / 2,
        "spread_ms": spread,
        "aa_median_drift_fraction": drift,
    }


def _publication_timing(scale: float = 1.0) -> dict[str, float]:
    return {key: round(value * scale, 3) for key, value in _PUBLICATION_BASE.items()}


def _make_cell(
    cell: str,
    *,
    p95_full: float = 100.0,
    p95_options: float = 40.0,
    n: int | None = None,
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
    queue_mode: str = "depth_samples",
    database_bytes: int = 50_000_000,
    pg_version: int = 180002,
    p95_method: str | None = None,
    publication_scale: float = 1.0,
) -> dict[str, Any]:
    """Build a cell shaped like the live 510 ``mkobi.qualification-cell/v1``.

    The live producer emits flat publication timings for
    ``baseline_1x``/``read_3x``/``fresh`` and nested ``fresh_1x``/``append``
    timings for ``append``/``concurrent_load``; it emits ``resource.queue``
    with ``depth_samples``/``oldest_wait_ms`` (no ``max_depth``); and the
    publication/concurrency cells are single observations (``n == 1``, no
    percentile).
    """
    effective_n = (
        n if n is not None else (1 if cell in SINGLE_OBSERVATION_CELLS else 30)
    )
    single = effective_n == 1
    sql = {
        key: int(round(value * sql_scale))
        for key, value in BASE_SQL.items()
        if key not in omit_sql
    }
    batch_counts = {
        "baseline_1x": {
            "source_rows": 2880,
            "eligible_rows": 2880,
            "excluded_rows": 0,
            "aggregate_rows": 23040,
        },
        "fresh": {
            "source_rows": 2880,
            "eligible_rows": 2880,
            "excluded_rows": 0,
            "aggregate_rows": 23040,
        },
        "read_3x": {
            "source_rows": 8640,
            "eligible_rows": 8640,
            "excluded_rows": 0,
            "aggregate_rows": 69120,
        },
        "append": {
            "source_rows": 1440,
            "eligible_rows": 1440,
            "excluded_rows": 0,
            "aggregate_rows": 11520,
        },
        "concurrent_load": {
            "source_rows": 1440,
            "eligible_rows": 1440,
            "excluded_rows": 0,
            "aggregate_rows": 11520,
        },
    }.get(
        cell,
        {
            "source_rows": 2880,
            "eligible_rows": 2880,
            "excluded_rows": 0,
            "aggregate_rows": 23040,
        },
    )
    method = p95_method
    shape_drift = None if single else aa_drift
    spread = 0.0 if single else 4.0
    shapes = {
        "full_dashboard": _shape(
            p95=p95_full,
            median=p95_full if single else p95_full * 0.8,
            n=effective_n,
            drift=shape_drift,
            method=method,
            spread=spread,
        ),
        "options_only": _shape(
            p95=p95_options,
            median=p95_options if single else p95_options * 0.9,
            n=effective_n,
            drift=shape_drift,
            method=method,
            spread=spread,
        ),
    }
    if cell in ("baseline_1x", "read_3x", "fresh"):
        publication: dict[str, Any] = _publication_timing(publication_scale)
    else:
        append_publication = _publication_timing(publication_scale)
        if cell == "concurrent_load":
            # The live concurrent_load append timing has no create claim.
            append_publication.pop("create_ms", None)
        publication = {
            "fresh_1x": _publication_timing(publication_scale),
            "append": append_publication,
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
    oldest = {"unavailable": "oldest_job_read_unavailable"}
    if queue_mode == "depth_samples":
        queue: dict[str, Any] = {
            "depth_samples": [
                {"stage": "publication:fresh_1x:worker_poll", "depth": queue_depth},
                {"stage": "publication:fresh_1x:after_completed", "depth": queue_depth},
            ],
            "oldest_wait_ms": oldest,
        }
    elif queue_mode == "max_depth":
        queue = {
            "max_depth": queue_depth,
            "depth_sample_count": 20,
            "oldest_wait_ms": oldest,
        }
    elif queue_mode == "empty_samples":
        queue = {"depth_samples": [], "oldest_wait_ms": oldest}
    elif queue_mode == "missing":
        queue = {"oldest_wait_ms": oldest}
    else:
        raise ValueError(f"unsupported queue_mode: {queue_mode}")
    kind = {
        "baseline_1x": "read",
        "read_3x": "read",
        "fresh": "publication",
        "append": "publication",
        "concurrent_load": "concurrency",
    }.get(cell, "read")
    metrics: dict[str, Any] = {
        "environment": {
            "postgres_version_num": pg_version,
            "max_connections": 100,
            "superuser_reserved_connections": 3,
            "started_services": ["db", "redis", "migrate", "app", "rq-worker"],
            "deviations": [],
        },
        "batch": {"counts": batch_counts},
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
    }
    timings: dict[str, Any] = {
        "shapes": shapes,
        "publication": publication,
        "uncertainty": {
            "noise_status": noise_status,
            "noise_rejected": noise_rejected,
        },
    }
    if cell == "concurrent_load":
        metrics["concurrency"] = {
            "aggregate_stats": {
                "count": 30,
                "median_ms": 210.0,
                "min_ms": 60.0,
                "max_ms": 740.0,
                "spread_ms": 680.0,
                "p95_ms": 300.0,
                "p95_method": "nearest_rank_ceil_0.95n",
                "aa_median_drift_fraction": aa_drift,
            },
            "timing": {"n": 30, "raw_ms": []},
        }
        timings["concurrency"] = {"n": 30, "raw_ms": []}
    return {
        "cell": cell,
        "cell_kind": kind,
        "status": status,
        "command": {
            "returncode": 0 if status == "passed" else 1,
            "duration_ms": 1.0,
            "stdout_bytes": 0,
            "stderr_bytes": 0,
        },
        "metrics": metrics,
        "oracles": {
            "correctness": {"passed": correctness, "checks": []},
            "cleanup": {"passed": cleanup},
        },
        "timings": timings,
        "resource": {
            "queue": queue,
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
        "blockers": [],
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
            "origin": {
                "requested_sha": revision_sha,
                "head": revision_sha,
                "verified": True,
            },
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
            "absent": {
                "containers": cleanup_passed,
                "networks": cleanup_passed,
                "volumes": cleanup_passed,
            },
            "down": "removed" if cleanup_passed else "failed",
            "filesystem": {
                "scratch_removed": cleanup_passed,
                "secret_dir_removed": cleanup_passed,
                "ownership_conflicts": [],
                "kept_paths": [],
                "ownership_marker_present": False,
                "preserved_for_cleanup_retry": False,
            },
        },
        "failures": [] if cleanup_passed else ["cleanup_failed"],
        "blockers": [],
    }


def _permitted_reference(
    pr: types.ModuleType,
    *,
    cell_overrides: dict[str, Any] | None = None,
    comparison_permitted: bool = True,
    target_provenance: dict[str, Any] | None = None,
    recorded_noise_status: str | None = None,
    cell_names: tuple[str, ...] = ("baseline_1x", "read_3x"),
) -> Any:
    real = pr.load_protected_reference(_REPO_ROOT)
    assert real.identity is not None
    document = copy.deepcopy(dict(real.document))
    measured = document["measured_reference"]
    cells: dict[str, Any] = {}
    for name in cell_names:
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


def _pull_request_lane() -> dict[str, Any]:
    return {
        "lane": "pull_request",
        "event_name": "pull_request",
        "ref": "refs/pull/7/merge",
        "base_sha": BASE,
        "head_sha": CANDIDATE,
        "merge_sha": MERGE,
    }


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
        cell_names=cell_names,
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


def _evaluate_cell_pair(
    pr: types.ModuleType,
    base_cells: dict[str, dict[str, Any]],
    candidate_cells: dict[str, dict[str, Any]],
    *,
    reference: Any = None,
    envelope: Any = None,
    cell_names: tuple[str, ...] = ("baseline_1x", "read_3x"),
    **eval_kwargs: Any,
) -> dict[str, Any]:
    active_reference = reference or _permitted_reference(pr, cell_names=cell_names)
    measured = active_reference.document["measured_reference"]
    base_run = _make_run(base_cells, revision_sha=BASE, reference_measured=measured)
    candidate_run = _make_run(
        candidate_cells, revision_sha=CANDIDATE, reference_measured=measured
    )
    return pr.evaluate_comparison(
        candidate_run=candidate_run,
        base_run=base_run,
        reference=active_reference,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        envelope=envelope or pr.BOUNDED_PR_ENVELOPE,
        **eval_kwargs,
    )


def _set_shape_timing(
    cell: dict[str, Any],
    shape: str,
    *,
    p95: float,
    median: float,
) -> None:
    entry = cell["timings"]["shapes"][shape]
    entry["p95_ms"] = p95
    entry["median_ms"] = median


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
    thresholds = report["policy"]["noise_thresholds"]
    assert thresholds["application_envelope"] == "pr_bounded"
    assert thresholds["envelope_noise_max_drift_fraction"] == 0.15
    assert thresholds["reference_rule"] == 0.05
    assert thresholds["pr_bounded"] == 0.15
    assert thresholds["source"] == pr.NOISE_RULE_SOURCE
    assert "PERF-R19/PERF-R20" in thresholds["source"]
    assert "Tech Lead PR-lane calibration decision" in thresholds["source"]
    assert "regression-detection requirement" in thresholds["source"]
    assert "Product Owner PR-lane calibration decision" not in thresholds["source"]
    assert "Tech Lead design calibration" in thresholds["basis"]
    assert report["policy"]["regression_max_slowdown_fraction"] == 0.1
    assert report["policy"]["cpu_percent_absolute_floor_percentage_points"] == 5.0
    assert report["policy"]["memory_mib_absolute_floor_mib"] == 32.0
    assert report["policy"]["publication_stage_advisory"] is True
    assert (
        report["policy"]["publication_stage_advisory_source"]
        == pr.PUBLICATION_STAGE_ADVISORY_SOURCE
    )
    assert "median delta" in report["policy"]["shape_timing_boundary"]
    assert (
        "absolute increase greater than 5.0"
        in (report["policy"]["resource_counter_boundary"])
    )
    assert (
        "absolute increase greater than 32.0 MiB"
        in (report["policy"]["resource_counter_boundary"])
    )
    assert "advisory/non-gating" in report["policy"]["publication_stage_boundary"]
    assert report["policy"]["min_p95_samples"] == 15
    assert report["policy"]["p95_method"] == "nearest_rank_ceil_0.95n"
    cell_noise = baseline_cell["noise"]
    assert cell_noise["rule"]["max_drift_fraction"] == 0.15
    assert cell_noise["rule"]["basis"] == "envelope:pr_bounded"
    assert cell_noise["base"]["rule"]["max_drift_fraction"] == 0.15
    assert cell_noise["candidate"]["rule"]["max_drift_fraction"] == 0.15
    assert "PERF-R19" in cell_noise["rule"]["source"]
    assert "PERF-R20" in cell_noise["rule"]["source"]
    assert "Tech Lead" in cell_noise["rule"]["source"]
    summary_line = pr._policy_summary_line(report)
    assert summary_line is not None
    assert "noise_max_drift_fraction=0.15" in summary_line
    assert "reference_noise_max_drift_fraction=0.05" in summary_line
    assert "memory_mib_absolute_floor_mib=32.0" in summary_line
    assert "publication_stage_advisory=True" in summary_line
    assert "PERF-R19/PERF-R20" in summary_line
    assert report["capacity_claim"] == "none"
    assert report["artifact_policy"]["retention_days"] == 7
    assert report["artifact_policy"]["sanitized"] is True
    assert "raw_ms" not in json.dumps(report)
    assert pr.find_sanitization_problems(report) == []


def test_policy_constants_match_approved_po_decisions(
    pr: types.ModuleType, runner: types.ModuleType
) -> None:
    assert pr.NOISE_MAX_DRIFT_FRACTION == 0.05
    assert runner.NOISE_MAX_DRIFT_FRACTION == 0.05
    assert pr.PR_ENVELOPE_NOISE_MAX_DRIFT_FRACTION == 0.15
    assert pr.BOUNDED_PR_ENVELOPE.noise_max_drift_fraction == 0.15
    assert pr.APPROVED_FIRST_STAGE_ENVELOPE.noise_max_drift_fraction == 0.05
    assert pr.BOUNDED_PR_ENVELOPE.to_dict()["noise_max_drift_fraction"] == 0.15
    assert pr.REGRESSION_MAX_SLOWDOWN_FRACTION == 0.10
    assert pr.CPU_PERCENT_UNIT == "percent"
    assert pr.CPU_PERCENT_ABSOLUTE_FLOOR_PERCENT_POINTS == 5.0
    assert pr.MEMORY_UNIT == "MiB"
    assert pr.MEMORY_MIB_ABSOLUTE_FLOOR_MIB == 32.0
    assert pr.PUBLICATION_STAGE_ADVISORY_STATUS == "advisory"
    assert "PERF-R19/PERF-R20" in pr.NOISE_RULE_SOURCE
    assert "Tech Lead PR-lane calibration decision" in pr.NOISE_RULE_SOURCE
    assert "regression-detection requirement" in pr.NOISE_RULE_SOURCE
    assert "Tech Lead" in pr.PUBLICATION_STAGE_ADVISORY_SOURCE
    assert pr.TRANSIENT_STACK_RETRY_REASON == "transient_stack_up_app_health"
    assert pr.TRANSIENT_STACK_HEALTH_FAILURE_MARKER == (
        "stack:up_app: app/rq-worker failed to become healthy"
    )
    assert pr.HARNESS_RETRY_MAX_RETRIES_PER_ARM == 1
    assert pr.MIN_P95_SAMPLES == 15
    assert pr.BOUNDED_PR_ENVELOPE.max_wall_seconds == 900
    assert pr.BOUNDED_PR_ENVELOPE.max_confirmation_reruns == 1
    assert pr.BOUNDED_PR_ENVELOPE.max_scratch_bytes == 3 * 1024**3
    assert pr.BOUNDED_PR_ENVELOPE.cells == ("baseline_1x", "read_3x")
    assert pr.BOUNDED_PR_ENVELOPE.artifact_retention_days == 7
    assert pr.BOUNDED_PR_ENVELOPE.capacity_claim == "none"
    assert pr.BOUNDED_PR_ENVELOPE.scenario_group == "read_options"
    assert pr._publication_stage_advisory(pr.BOUNDED_PR_ENVELOPE) is True
    assert pr._publication_stage_advisory(pr.APPROVED_FIRST_STAGE_ENVELOPE) is False
    assert pr._harness_retry_allowed(pr.BOUNDED_PR_ENVELOPE) is True
    assert pr._harness_retry_allowed(pr.APPROVED_FIRST_STAGE_ENVELOPE) is False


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
    # Non-PR envelopes keep the unchanged 5 % reference/qualification rule
    # (PERF-R19/PERF-R20); drift above 15 % on pr_bounded is covered separately.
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
        cell_names=ALL_CELLS,
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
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
    # On non-PR envelopes the recorded rejection equals the unchanged 5 % rule
    # and is honoured; on pr_bounded the raw components are re-evaluated at the
    # 15 % envelope threshold instead (task 531, PERF-R19/PERF-R20).
    report = _evaluate_pair(
        pr,
        base_kwargs={
            "p95_full": 100.0,
            "noise_status": "rejected",
            "noise_rejected": True,
        },
        candidate_kwargs={"p95_full": 100.0},
        reference_cell_overrides={"p95_full": 100.0},
        cell_names=ALL_CELLS,
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] == "noise_rejected"


def test_cross_arm_host_drift_over_five_percent_is_rejected(
    pr: types.ModuleType,
) -> None:
    # PR-lane calibration (PERF-R19/PERF-R20): 15% cross-arm duty drift is
    # admitted on the bounded PR envelope, > 15% is rejected, and the non-PR
    # envelope keeps the unchanged 5% rule.
    at_pr_threshold = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "duty_busy": (0.10, 0.10)},
        candidate_kwargs={"p95_full": 100.0, "duty_busy": (0.25, 0.25)},
        reference_cell_overrides={"p95_full": 100.0},
    )
    assert _verdict(at_pr_threshold)["status"] == "pass"
    at_cell = at_pr_threshold["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert at_cell["noise"]["cross_arm_duty_drift_fraction"] == 0.15
    assert at_cell["noise"]["rule"]["max_drift_fraction"] == 0.15
    assert at_cell["noise"]["rule"]["basis"] == "envelope:pr_bounded"
    assert at_cell["verdict"] == "pass"

    over_pr = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "duty_busy": (0.10, 0.10)},
        candidate_kwargs={"p95_full": 100.0, "duty_busy": (0.265, 0.265)},
        reference_cell_overrides={"p95_full": 100.0},
    )
    over_verdict = _verdict(over_pr)
    assert over_verdict["status"] == "inconclusive"
    assert over_verdict["reason_code"] == "noise_rejected"
    assert over_pr["exit_code"] == 2
    over_cell = over_pr["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert over_cell["noise"]["cross_arm_duty_drift_fraction"] == 0.165
    assert over_cell["noise"]["status"] == "rejected"
    assert over_cell["noise"]["cross_arm_drift_rejected"] is True
    assert over_cell["verdict"] == "inconclusive"

    non_pr = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "duty_busy": (0.10, 0.10)},
        candidate_kwargs={"p95_full": 100.0, "duty_busy": (0.20, 0.20)},
        reference_cell_overrides={"p95_full": 100.0},
        cell_names=ALL_CELLS,
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
    )
    non_pr_verdict = _verdict(non_pr)
    assert non_pr_verdict["status"] == "inconclusive"
    assert non_pr_verdict["reason_code"] == "noise_rejected"
    non_pr_cell = non_pr["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert non_pr_cell["noise"]["cross_arm_duty_drift_fraction"] == 0.1
    assert non_pr_cell["noise"]["rule"]["max_drift_fraction"] == 0.05
    assert non_pr_cell["noise"]["rule"]["basis"] == "envelope:first_stage_approved"
    assert non_pr_cell["noise"]["status"] == "rejected"
    assert non_pr_cell["verdict"] == "inconclusive"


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
    assert verdict["status"] == "pass"
    assert verdict["gate_passed"] is True
    assert verdict["reason_code"] == "within_regression_boundary"
    assert report["exit_code"] == 0
    assert report["comparisons"]["matched_base"]["verdict"] == "pass"
    fixed = report["comparisons"]["fixed_reference"]
    assert fixed["verdict"] == "inconclusive"
    assert fixed["reference_comparison_permitted"] is False
    assert fixed["gating"] is False
    advisory = fixed["advisory_exception"]
    assert advisory["status"] == "advisory"
    assert advisory["reason_code"] == "reference_comparison_not_permitted"
    assert advisory["gating"] is False
    assert advisory["owner"] == "tech-lead"
    assert advisory["authorization_authority"] == "product-owner"
    assert "comparison_permitted" in advisory["reentry_condition"]
    cell = fixed["cells"]["baseline_1x"]
    assert cell["verdict"] == "inconclusive"
    assert "reference_comparison_not_permitted" in cell["reason_codes"]
    assert cell["noise"]["status"] == "inconclusive"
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
        lane_identity=_pull_request_lane(),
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


def _execute_cycling_case(
    pr: types.ModuleType,
    tmp_path: Path,
    factory: Any,
    *,
    reference: Any,
    run_key: str,
    monotonic: Any = None,
    envelope: Any = None,
    selected_cells: tuple[str, ...] | None = None,
) -> tuple[dict[str, Any], list[list[str]]]:
    invoker, calls = _fake_cycle_invoker(pr, factory)
    kwargs: dict[str, Any] = {
        "repo_root": _REPO_ROOT,
        "candidate_sha": CANDIDATE,
        "base_sha": BASE,
        "workflow_sha": MERGE,
        "lane_identity": _pull_request_lane(),
        "scratch_root": tmp_path / f"scratch-{run_key}",
        "origin_base": tmp_path / "origin-base",
        "origin_candidate": tmp_path / "origin-candidate",
        "run_key": run_key,
        "invocation_token": "a" * 64,
        "invoker": invoker,
        "reference": reference,
    }
    if monotonic is not None:
        kwargs["monotonic"] = monotonic
    if envelope is not None:
        kwargs["envelope"] = envelope
    if selected_cells is not None:
        kwargs["selected_cells"] = selected_cells
    report = pr.execute_comparison(**kwargs)
    return report, calls


def _with_host_probe(
    cells: dict[str, dict[str, Any]],
    *,
    before_ops: float,
    after_ops: float,
) -> dict[str, dict[str, Any]]:
    for cell in cells.values():
        cell["host_probe"] = {
            "report_only": True,
            "gating": False,
            "before": {
                "available": True,
                "unavailable_reason": None,
                "method": "integer_loop_ops_per_second",
                "iterations": 50_000,
                "elapsed_ms": 1.0,
                "ops_per_second": before_ops,
                "gating": False,
                "report_only": True,
            },
            "after": {
                "available": True,
                "unavailable_reason": None,
                "method": "integer_loop_ops_per_second",
                "iterations": 50_000,
                "elapsed_ms": 1.0,
                "ops_per_second": after_ops,
                "gating": False,
                "report_only": True,
            },
        }
    return cells


def _cell_run(
    pr: types.ModuleType,
    reference: Any,
    *,
    revision: str,
    cell_kwargs: dict[str, Any] | None = None,
    p95_full: float = 100.0,
) -> dict[str, Any]:
    cells = {
        name: _make_cell(name, p95_full=p95_full, **(cell_kwargs or {}))
        for name in ("baseline_1x", "read_3x")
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
                    duty_drift=0.16,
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
        lane_identity=_pull_request_lane(),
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
        lane_identity=_pull_request_lane(),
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
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 140.0})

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
        lane_identity=_pull_request_lane(),
        scratch_root=tmp_path / "scratch",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="ci-3",
        invocation_token="a" * 64,
        invoker=invoker,
        reference=reference,
    )
    assert _verdict(report)["status"] == "regression"
    # ``confirmation_rerun`` remains the noise/inconclusive rerun record; the
    # new counterbalanced confirmation is recorded separately.
    assert report["confirmation_rerun"]["attempted"] is False
    assert report["regression_confirmation"]["attempted"] is True
    assert len(calls) == 4
    assert [call[call.index("--revision-sha") + 1] for call in calls] == [
        BASE,
        CANDIDATE,
        CANDIDATE,
        BASE,
    ]

    def noisy_factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        cells = {
            name: _make_cell(
                name, p95_full=100.0, duty_drift=0.16, noise_status="rejected"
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
        lane_identity=_pull_request_lane(),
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
        lane_identity=_pull_request_lane(),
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
    confirmation = report["regression_confirmation"]
    assert confirmation["allowed"] is True
    assert confirmation["triggered"] is False
    assert confirmation["attempted"] is False
    assert confirmation["outcome"] == "not_triggered"
    assert len(confirmation["attempts"]) == 1
    assert confirmation["attempts"][0]["arm_order"] == ["base", "candidate"]
    assert confirmation["attempts"][0]["elapsed_wall_seconds"] is not None
    assert (
        confirmation["attempts"][0]["host_probe"]["base"]["cells"][0][
            "unavailable_reason"
        ]
        == "host_probe_missing"
    )
    assert confirmation["diagnostics"]["gating"] is False
    assert confirmation["diagnostics"]["report_only"] is True


def test_matched_only_regression_is_rescinded_by_reversed_counterbalanced_confirmation(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    # The synthetic reference at 140 keeps the fixed-reference comparison
    # passing, so only the matched-base exceedance is under confirmation.
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 140.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        if attempt == 1:
            p95 = 100.0 if role == "base" else 125.0
        else:
            p95 = 100.0 if role == "base" else 90.0
        cells = {
            name: _make_cell(name, p95_full=p95) for name in ("baseline_1x", "read_3x")
        }
        _with_host_probe(
            cells,
            before_ops=100_000.0 + attempt * 1000.0,
            after_ops=101_000.0 + attempt * 1000.0,
        )
        return _make_run(
            cells,
            revision_sha=revision,
            reference_measured=reference.document["measured_reference"],
        )

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key="ci-confirm-rescue",
    )
    verdict = _verdict(report)
    assert verdict["status"] == "pass"
    assert verdict["reason_code"] == "within_regression_boundary"
    assert verdict["gate_passed"] is True
    assert report["exit_code"] == 0
    assert len(calls) == 4
    assert [call[call.index("--revision-sha") + 1] for call in calls] == [
        BASE,
        CANDIDATE,
        CANDIDATE,
        BASE,
    ]
    confirmation = report["regression_confirmation"]
    assert confirmation["trigger"] == "matched_boundary_regression"
    assert confirmation["triggered"] is True
    assert confirmation["attempted"] is True
    assert confirmation["outcome"] == "rescinded_pass"
    assert len(confirmation["attempts"]) == 2
    assert confirmation["attempts"][0]["arm_order"] == ["base", "candidate"]
    assert confirmation["attempts"][1]["arm_order"] == ["candidate", "base"]
    assert confirmation["attempts"][0]["noise_status"] == "stable"
    assert confirmation["attempts"][1]["noise_status"] == "stable"
    assert confirmation["budget"]["sufficient_for_attempt_2"] is True
    assert confirmation["budget"]["attempt_1_elapsed_wall_seconds"] is not None
    assert confirmation["budget"]["remaining_after_attempt_1_seconds"] is not None
    shape = next(
        entry
        for entry in confirmation["shapes"]
        if entry["cell"] == "baseline_1x" and entry["shape"] == "full_dashboard"
    )
    assert shape["attempts"][0]["relative_delta_fraction"] == 0.25
    assert shape["attempts"][0]["boundary_exceeded"] is True
    assert shape["attempts"][1]["relative_delta_fraction"] == -0.1
    assert shape["attempts"][1]["boundary_exceeded"] is False
    assert shape["combined_ratio"] == round((1.25 * 0.9) ** 0.5, 6)
    assert shape["combined_boundary_exceeded"] is False
    assert shape["disposition"] == "rescinded"
    adjudication = confirmation["adjudication"]
    assert adjudication["confirmed_shapes"] == []
    assert adjudication["confirmed_counters"] == []
    assert adjudication["attempt_1_exceedances_rescinded"] is True
    diagnostics = confirmation["diagnostics"]
    assert diagnostics["gating"] is False
    assert diagnostics["report_only"] is True
    assert diagnostics["attempts"][1]["arm_order"] == ["candidate", "base"]
    host_probe = diagnostics["host_probe"][0]["base"]
    assert host_probe["available"] is True
    assert host_probe["gating"] is False
    assert host_probe["cells"][0]["before_ops_per_second"] == 101_000.0
    policy_confirmation = report["policy"]["regression_confirmation"]
    assert "PERF-R22" in policy_confirmation["source"]
    assert policy_confirmation["arm_order"]["attempt_2"] == ["candidate", "base"]
    summary_line = pr._policy_summary_line(report)
    assert summary_line is not None
    assert "regression_confirmation=matched_boundary_regression" in summary_line
    assert "PERF-R22" in summary_line
    serialized = json.dumps(report, sort_keys=True, allow_nan=False)
    assert "raw_ms" not in serialized
    assert pr.find_sanitization_problems(report) == []
    assert len(serialized) < 120_000


def test_true_regression_persists_in_both_orders_through_confirmation(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 125.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        p95 = 100.0 if role == "base" else 125.0
        return _stable_run(pr, revision=revision, p95=p95, reference=reference)

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key="ci-confirm-true",
    )
    verdict = _verdict(report)
    assert verdict["status"] == "regression"
    assert verdict["reason_code"] == "regression_boundary_exceeded"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    assert len(calls) == 4
    assert [call[call.index("--revision-sha") + 1] for call in calls] == [
        BASE,
        CANDIDATE,
        CANDIDATE,
        BASE,
    ]
    confirmation = report["regression_confirmation"]
    assert confirmation["outcome"] == "confirmed_regression"
    assert confirmation["reason"] == "combined_boundary_exceeded"
    assert confirmation["attempts"][1]["arm_order"] == ["candidate", "base"]
    shape = next(
        entry
        for entry in confirmation["shapes"]
        if entry["cell"] == "read_3x" and entry["shape"] == "full_dashboard"
    )
    assert shape["attempts"][0]["relative_delta_fraction"] == 0.25
    assert shape["attempts"][1]["relative_delta_fraction"] == 0.25
    assert shape["combined_ratio"] == 1.25
    assert shape["combined_boundary_exceeded"] is True
    assert shape["disposition"] == "confirmed_regression"
    assert "read_3x:full_dashboard" in confirmation["adjudication"]["confirmed_shapes"]
    assert pr.find_sanitization_problems(report) == []


@pytest.mark.parametrize(
    ("candidate_p95", "expected_status", "expected_exceeded", "expected_disposition"),
    [
        (121.0, "pass", False, "rescinded"),
        (121.001, "regression", True, "confirmed_regression"),
    ],
)
def test_combined_shape_ratio_boundary_is_strictly_above_ten_percent(
    pr: types.ModuleType,
    tmp_path: Path,
    candidate_p95: float,
    expected_status: str,
    expected_exceeded: bool,
    expected_disposition: str,
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 121.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        if role == "base":
            p95 = 100.0
        elif attempt == 1:
            p95 = candidate_p95
        else:
            p95 = 100.0
        return _stable_run(pr, revision=revision, p95=p95, reference=reference)

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key=f"ci-boundary-{candidate_p95}",
    )
    assert _verdict(report)["status"] == expected_status
    assert report["exit_code"] == (0 if expected_status == "pass" else 1)
    assert len(calls) == 4
    confirmation = report["regression_confirmation"]
    shape = next(
        entry
        for entry in confirmation["shapes"]
        if entry["cell"] == "baseline_1x" and entry["shape"] == "full_dashboard"
    )
    assert shape["combined_boundary_exceeded"] is expected_exceeded
    assert shape["disposition"] == expected_disposition
    if not expected_exceeded:
        assert shape["combined_ratio"] == 1.1
    else:
        assert shape["combined_ratio"] is not None
        assert shape["combined_ratio"] > 1.1


@pytest.mark.parametrize(
    ("r1", "r2", "expected_exceeded", "expected_ratio"),
    [
        (0.1, 0.1, False, 1.1),
        (0.21, 0.0, False, 1.1),
        (0.210001, 0.0, True, None),
        (0.25, -0.1, False, 1.06066),
        (0.25, 0.0, True, 1.118034),
        (-0.2, 0.5, False, 1.095445),
        (None, 0.0, True, None),
    ],
)
def test_counterbalanced_combined_ratio_truth_table(
    pr: types.ModuleType,
    r1: float | None,
    r2: float | None,
    expected_exceeded: bool,
    expected_ratio: float | None,
) -> None:
    ratio, exceeded = pr._combine_confirmation_ratios(r1, r2)
    assert exceeded is expected_exceeded
    if expected_ratio is None:
        assert ratio is None or ratio > 1.1 or expected_exceeded
    else:
        assert ratio == expected_ratio


def test_counterbalanced_counter_confirmation_requires_both_attempts(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(
        pr, cell_overrides={"p95_full": 100.0, "sql_scale": 1.5}
    )

    def rescind_factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        kwargs: dict[str, Any] = {}
        if role == "candidate" and attempt == 1:
            kwargs["sql_scale"] = 1.5
        return _cell_run(pr, reference, revision=revision, cell_kwargs=kwargs)

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        rescind_factory,
        reference=reference,
        run_key="ci-counter-rescind",
    )
    assert _verdict(report)["status"] == "pass"
    assert report["exit_code"] == 0
    assert len(calls) == 4
    confirmation = report["regression_confirmation"]
    assert confirmation["outcome"] == "rescinded_pass"
    counter = next(
        entry
        for entry in confirmation["counters"]
        if entry["cell"] == "baseline_1x"
        and entry["metric"] == "sql.pg_delta.tup_fetched"
    )
    assert counter["attempts"][0]["boundary_exceeded"] is True
    assert counter["attempts"][1]["boundary_exceeded"] is False
    assert counter["boundary_exceeded_in_both"] is False
    assert counter["disposition"] == "rescinded"
    assert confirmation["adjudication"]["confirmed_counters"] == []

    def confirmed_factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        kwargs = {"sql_scale": 1.5} if role == "candidate" else {}
        return _cell_run(pr, reference, revision=revision, cell_kwargs=kwargs)

    confirmed_report, confirmed_calls = _execute_cycling_case(
        pr,
        tmp_path,
        confirmed_factory,
        reference=reference,
        run_key="ci-counter-confirm",
    )
    assert _verdict(confirmed_report)["status"] == "regression"
    assert confirmed_report["exit_code"] == 1
    assert len(confirmed_calls) == 4
    confirmed = confirmed_report["regression_confirmation"]
    assert confirmed["outcome"] == "confirmed_regression"
    confirmed_counter = next(
        entry
        for entry in confirmed["counters"]
        if entry["cell"] == "read_3x" and entry["metric"] == "sql.pg_delta.tup_fetched"
    )
    assert confirmed_counter["attempts"][0]["boundary_exceeded"] is True
    assert confirmed_counter["attempts"][1]["boundary_exceeded"] is True
    assert confirmed_counter["boundary_exceeded_in_both"] is True
    assert confirmed_counter["disposition"] == "confirmed_regression"
    assert (
        "read_3x:sql.pg_delta.tup_fetched"
        in confirmed["adjudication"]["confirmed_counters"]
    )


def test_counterbalanced_counter_confirmation_preserves_cpu_and_memory_floors(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(
        pr, cell_overrides={"p95_full": 100.0, "cpu": 17.0, "mem_mib": 140.0}
    )

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        kwargs = {"cpu": 17.0, "mem_mib": 140.0} if role == "candidate" else {}
        return _cell_run(pr, reference, revision=revision, cell_kwargs=kwargs)

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key="ci-counter-floors",
    )
    assert _verdict(report)["status"] == "regression"
    assert len(calls) == 4
    confirmation = report["regression_confirmation"]
    assert confirmation["outcome"] == "confirmed_regression"
    cpu = next(
        entry
        for entry in confirmation["counters"]
        if entry["cell"] == "baseline_1x"
        and entry["metric"] == "resource_peaks.app.peak_cpu_percent"
    )
    assert cpu["disposition"] == "confirmed_regression"
    assert cpu["attempts"][0]["boundary_exceeded"] is True
    assert cpu["attempts"][1]["boundary_exceeded"] is True
    memory = next(
        entry
        for entry in confirmation["counters"]
        if entry["cell"] == "baseline_1x"
        and entry["metric"] == "resource_peaks.app.peak_memory_mib"
    )
    # +20 MiB is below the unchanged 32 MiB floor even though relative > +10 %.
    assert memory["attempts"][0]["boundary_exceeded"] is False
    assert memory["attempts"][1]["boundary_exceeded"] is False
    assert memory["disposition"] == "within_boundary"


@pytest.mark.parametrize(
    ("cell_kwargs", "expected_status", "expected_calls"),
    [
        ({"correctness": False}, "fail", 2),
        ({"cleanup": False}, "fail", 2),
        ({"scratch": 4 * 1024**3}, "fail", 2),
    ],
)
def test_hard_failures_are_never_rescued_by_confirmation(
    pr: types.ModuleType,
    tmp_path: Path,
    cell_kwargs: dict[str, Any],
    expected_status: str,
    expected_calls: int,
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        kwargs = cell_kwargs if role == "candidate" else {}
        return _cell_run(pr, reference, revision=revision, cell_kwargs=kwargs)

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key=f"ci-hard-{next(iter(cell_kwargs))}",
    )
    assert _verdict(report)["status"] == expected_status
    assert len(calls) == expected_calls
    assert report["regression_confirmation"]["attempted"] is False
    assert report["regression_confirmation"]["outcome"] == "not_triggered"


@pytest.mark.parametrize(
    ("attempt_two_kind", "expected_invalid_reason"),
    [
        ("noise_rejected", "noise_rejected"),
        ("noise_unavailable", "noise_unavailable"),
        ("correctness_failed", "correctness_failed"),
        ("missing_required", "missing_required_measurement"),
        ("environment_drift", "environment_drift"),
    ],
)
def test_invalid_confirmation_attempt_is_no_pass_never_rescued(
    pr: types.ModuleType,
    tmp_path: Path,
    attempt_two_kind: str,
    expected_invalid_reason: str,
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 140.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        if attempt == 1:
            p95 = 100.0 if role == "base" else 125.0
            return _stable_run(pr, revision=revision, p95=p95, reference=reference)
        if role == "base":
            return _stable_run(pr, revision=revision, p95=100.0, reference=reference)
        if attempt_two_kind == "noise_rejected":
            cells = {
                name: _make_cell(
                    name,
                    p95_full=100.0,
                    duty_drift=0.16,
                    duty_busy=(0.10, 0.26),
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
        if attempt_two_kind == "noise_unavailable":
            cells = {}
            for name in ("baseline_1x", "read_3x"):
                cell = _make_cell(name, p95_full=100.0)
                cell["noise"] = {}
                for shape in cell["timings"]["shapes"].values():
                    shape["aa_median_drift_fraction"] = None
                cells[name] = cell
            return _make_run(
                cells,
                revision_sha=revision,
                reference_measured=reference.document["measured_reference"],
            )
        if attempt_two_kind == "correctness_failed":
            return _cell_run(
                pr,
                reference,
                revision=revision,
                cell_kwargs={"correctness": False},
            )
        if attempt_two_kind == "missing_required":
            return _cell_run(
                pr,
                reference,
                revision=revision,
                cell_kwargs={"omit_sql": ("tup_fetched",)},
            )
        return _cell_run(
            pr,
            reference,
            revision=revision,
            cell_kwargs={"pg_version": 180003},
        )

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key=f"ci-invalid-{attempt_two_kind}",
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] == "confirmation_attempt_invalid"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 2
    assert len(calls) == 4
    assert [call[call.index("--revision-sha") + 1] for call in calls] == [
        BASE,
        CANDIDATE,
        CANDIDATE,
        BASE,
    ]
    confirmation = report["regression_confirmation"]
    assert confirmation["triggered"] is True
    assert confirmation["attempted"] is True
    assert confirmation["outcome"] == "no_pass"
    assert confirmation["reason"] == "confirmation_attempt_invalid"
    assert confirmation["no_pass_reason"] == expected_invalid_reason
    assert pr.find_sanitization_problems(report) == []


def test_confirmation_attempt_2_runner_failure_is_no_pass(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 140.0})
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        run_key = cli[cli.index("--run-key") + 1]
        if "-r2-" in run_key:
            return 1, "", "attempt two runner failed"
        revision = cli[cli.index("--revision-sha") + 1]
        p95 = 100.0 if revision == BASE else 125.0
        _write_stable_run_for_argv(cli, reference, p95=p95)
        return 0, "", ""

    report = pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity=_pull_request_lane(),
        scratch_root=tmp_path / "scratch",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="ci-confirm-armfail",
        invocation_token="a" * 64,
        invoker=invoker,
        reference=reference,
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] == "confirmation_attempt_invalid"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 2
    assert len(calls) == 3
    assert calls[-1][calls[-1].index("--revision-sha") + 1] == CANDIDATE
    confirmation = report["regression_confirmation"]
    assert confirmation["triggered"] is True
    assert confirmation["attempted"] is True
    assert confirmation["outcome"] == "no_pass"
    assert confirmation["no_pass_reason"] == "runner_failed"
    assert confirmation["attempts"][-1]["arm_order"] == ["candidate", "base"]
    assert "runner_invocation_failure" in report
    assert pr.find_sanitization_problems(report) == []


def test_confirmation_budget_insufficient_fails_closed_no_pass(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 140.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        p95 = 100.0 if role == "base" else 125.0
        return _stable_run(pr, revision=revision, p95=p95, reference=reference)

    clock = iter([0.0, 0.0, 0.0, 0.0, 880.0])
    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key="ci-confirm-budget",
        monotonic=lambda: next(clock),
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] == "confirmation_wall_budget_insufficient"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 2
    assert len(calls) == 2
    confirmation = report["regression_confirmation"]
    assert confirmation["triggered"] is True
    assert confirmation["attempted"] is False
    assert confirmation["outcome"] == "no_pass"
    assert confirmation["reason"] == "wall_budget_insufficient_for_confirmation"
    assert confirmation["no_pass_reason"] == "confirmation_wall_budget_insufficient"
    assert confirmation["budget"]["sufficient_for_attempt_2"] is False
    assert confirmation["budget"]["attempt_1_elapsed_wall_seconds"] == 880.0
    assert confirmation["budget"]["remaining_after_attempt_1_seconds"] == 20.0
    assert len(confirmation["attempts"]) == 1
    assert pr.find_sanitization_problems(report) == []


# --- PERF-R27: exceeded-cell-only confirmation and time decomposition -------


def _confirmation_group_cells(pr: types.ModuleType, group: str) -> tuple[str, ...]:
    groups = getattr(pr._runner, "SCENARIO_GROUPS", {})
    return tuple(groups.get(group, ()))


def _confirmation_group_doc(
    pr: types.ModuleType,
    reference: Any,
    *,
    role: str,
    cells: dict[str, dict[str, Any]],
    group: str,
) -> dict[str, Any]:
    """Build an arm result document as the runner emits for ``--scenario-group``."""
    revision = BASE if role == "base" else CANDIDATE
    selected = set(_confirmation_group_cells(pr, group))
    document_cells: dict[str, dict[str, Any]] = {}
    for name in ("baseline_1x", "read_3x"):
        if name in selected:
            document_cells[name] = cells[name]
        else:
            document_cells[name] = {
                "cell": name,
                "kind": "read",
                "status": "not_selected",
                "scenario_group": group,
                "selection_reason": (
                    "bounded scenario group excludes this approved cell; the "
                    "approved manifest declaration is unchanged"
                ),
            }
    return _make_run(
        document_cells,
        revision_sha=revision,
        reference_measured=reference.document["measured_reference"],
        scenario_group=group,
    )


def _narrowing_invoker(
    pr: types.ModuleType,
    doc_factory: Any,
    *,
    clock_schedule: dict[tuple[int, int], float],
) -> tuple[Any, list[list[str]], dict[str, float]]:
    """Deterministic invoker whose wall clock advances per arm invocation.

    ``clock_schedule[(attempt, arm_index)]`` sets the absolute monotonic time
    after that arm completes, modelling the observed hosted attempts exactly
    without depending on the number of ``monotonic()`` reads.
    """
    calls: list[list[str]] = []
    clock = {"t": 0.0}
    counts: dict[int, int] = {1: 0, 2: 0}

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        run_key = cli[cli.index("--run-key") + 1]
        attempt = 2 if "-r2-" in run_key else 1
        revision = cli[cli.index("--revision-sha") + 1]
        role = "base" if revision == BASE else "candidate"
        group = cli[cli.index("--scenario-group") + 1]
        document = doc_factory(role=role, attempt=attempt, group=group)
        output = Path(cli[cli.index("--output") + 1])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(document), encoding="utf-8")
        index = counts[attempt]
        counts[attempt] = index + 1
        key = (attempt, index)
        if key in clock_schedule:
            clock["t"] = clock_schedule[key]
        return 0, "", ""

    return invoker, calls, clock


def _run_narrowing_case(
    pr: types.ModuleType,
    tmp_path: Path,
    *,
    reference: Any,
    doc_factory: Any,
    clock_schedule: dict[tuple[int, int], float],
    run_key: str,
) -> tuple[dict[str, Any], list[list[str]]]:
    invoker, calls, clock = _narrowing_invoker(
        pr, doc_factory, clock_schedule=clock_schedule
    )
    report = pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity=_pull_request_lane(),
        scratch_root=tmp_path / f"scratch-{run_key}",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key=run_key,
        invocation_token="a" * 64,
        invoker=invoker,
        monotonic=lambda: clock["t"],
        reference=reference,
    )
    return report, calls


@pytest.mark.parametrize(
    (
        "attempt_1_elapsed",
        "exceeded_cell",
        "other_cell",
        "narrowed_group",
        "expected_required",
    ),
    [
        (457.294, "baseline_1x", "read_3x", "read_options_baseline_1x", 258.647),
        (451.715, "read_3x", "baseline_1x", "read_options_read_3x", 255.858),
    ],
)
def test_observed_pr9_timing_narrows_attempt_2_to_exceeded_cell_and_confirms(
    pr: types.ModuleType,
    tmp_path: Path,
    attempt_1_elapsed: float,
    exceeded_cell: str,
    other_cell: str,
    narrowed_group: str,
    expected_required: float,
) -> None:
    """Reproduce PR #9 run 52360506946 attempts 1/2 at 3ca4f403 (PERF-R27).

    At the observed attempt-1 elapsed the full second attempt does not fit the
    unchanged 900 s envelope; the guard narrows attempt 2 to the exceeded cell
    in ``[candidate, base]`` order on fresh isolated stacks and it completes
    within the envelope.
    """
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 140.0})

    def doc_factory(*, role: str, attempt: int, group: str) -> dict[str, Any]:
        cells: dict[str, dict[str, Any]] = {}
        for name in ("baseline_1x", "read_3x"):
            p95 = 125.0 if role == "candidate" and name == exceeded_cell else 100.0
            cells[name] = _make_cell(name, p95_full=p95)
        return _confirmation_group_doc(
            pr, reference, role=role, cells=cells, group=group
        )

    schedule = {
        (1, 0): round(attempt_1_elapsed / 2.0, 3),
        (1, 1): attempt_1_elapsed,
        (2, 0): round(attempt_1_elapsed + 100.0, 3),
        (2, 1): round(attempt_1_elapsed + 180.0, 3),
    }
    report, calls = _run_narrowing_case(
        pr,
        tmp_path,
        reference=reference,
        doc_factory=doc_factory,
        clock_schedule=schedule,
        run_key=f"ci-narrow-confirm-{attempt_1_elapsed}",
    )
    verdict = _verdict(report)
    assert verdict["status"] == "regression"
    assert verdict["reason_code"] == "regression_boundary_exceeded"
    assert report["exit_code"] == 1
    assert len(calls) == 4
    assert [call[call.index("--revision-sha") + 1] for call in calls] == [
        BASE,
        CANDIDATE,
        CANDIDATE,
        BASE,
    ]
    assert [call[call.index("--scenario-group") + 1] for call in calls] == [
        "read_options",
        "read_options",
        narrowed_group,
        narrowed_group,
    ]
    confirmation = report["regression_confirmation"]
    assert confirmation["trigger"] == "matched_boundary_regression"
    assert confirmation["outcome"] == "confirmed_regression"
    assert confirmation["attempts"][0]["arm_order"] == ["base", "candidate"]
    assert confirmation["attempts"][0]["scenario_group"] == "read_options"
    assert confirmation["attempts"][0]["measured_cells"] == [
        "baseline_1x",
        "read_3x",
    ]
    assert confirmation["attempts"][1]["arm_order"] == ["candidate", "base"]
    assert confirmation["attempts"][1]["scenario_group"] == narrowed_group
    assert confirmation["attempts"][1]["measured_cells"] == [exceeded_cell]
    assert confirmation["attempts"][1]["elapsed_wall_seconds"] == 180.0
    assert (
        confirmation["attempts"][0]["elapsed_wall_seconds"]
        + confirmation["attempts"][1]["elapsed_wall_seconds"]
        <= 900.0
    )
    budget = confirmation["budget"]
    assert budget["max_wall_seconds"] == 900
    assert budget["safety_margin_seconds"] == 30.0
    assert budget["attempt_1_elapsed_wall_seconds"] == attempt_1_elapsed
    assert budget["remaining_after_attempt_1_seconds"] == round(
        900.0 - attempt_1_elapsed, 3
    )
    assert budget["required_seconds"] == expected_required
    assert budget["sufficient_for_attempt_2"] is True
    assert budget["attempt_2_narrowed"] is True
    assert budget["attempt_2_cells"] == [exceeded_cell]
    assert budget["attempt_1_cells"] == ["baseline_1x", "read_3x"]
    assert budget["scope_fraction"] == 0.5
    assert budget["full_attempt_2_required_seconds"] == round(
        attempt_1_elapsed + 30.0, 3
    )
    assert budget["full_attempt_2_sufficient"] is False
    adjudication = confirmation["adjudication"]
    assert adjudication["attempt_2_narrowed"] is True
    assert adjudication["attempt_2_cells"] == [exceeded_cell]
    assert adjudication["not_remeasured_cells"] == [other_cell]
    assert adjudication["attempt_2_valid"] is True
    assert adjudication["attempt_1_exceedances_rescinded"] is False
    assert f"{exceeded_cell}:full_dashboard" in adjudication["confirmed_shapes"]
    confirmed_shape = next(
        entry
        for entry in confirmation["shapes"]
        if entry["cell"] == exceeded_cell and entry["shape"] == "full_dashboard"
    )
    assert confirmed_shape["disposition"] == "confirmed_regression"
    assert confirmed_shape["combined_ratio"] == 1.25
    assert confirmed_shape["re_measured"] is True
    assert confirmed_shape["attempt_1_disposition_standing"] is False
    non_exceeded_shape = next(
        entry
        for entry in confirmation["shapes"]
        if entry["cell"] == exceeded_cell and entry["shape"] == "options_only"
    )
    assert non_exceeded_shape["disposition"] == "within_boundary"
    assert non_exceeded_shape["attempt_1_disposition_standing"] is True
    assert non_exceeded_shape["combined_ratio"] is None
    standing_shapes = [
        entry for entry in confirmation["shapes"] if entry["cell"] == other_cell
    ]
    assert standing_shapes
    for entry in standing_shapes:
        assert entry["disposition"] == "within_boundary"
        assert entry["re_measured"] is False
        assert entry["attempt_1_disposition_standing"] is True
        assert len(entry["attempts"]) == 1
        assert entry["attempts"][0]["attempt"] == 1
    standing_counters = [
        entry for entry in confirmation["counters"] if entry["cell"] == other_cell
    ]
    assert standing_counters
    for entry in standing_counters:
        assert entry["disposition"] == "within_boundary"
        assert entry["re_measured"] is False
        assert entry["attempt_1_disposition_standing"] is True
        assert len(entry["attempts"]) == 1
    assert pr.find_sanitization_problems(report) == []
    serialized = json.dumps(report, sort_keys=True, allow_nan=False)
    assert "raw_ms" not in serialized
    assert len(serialized) < 200_000


@pytest.mark.parametrize("kind", ["shape", "counter"])
def test_narrowed_attempt_2_rescinds_attempt_1_exceedance_within_budget(
    pr: types.ModuleType, tmp_path: Path, kind: str
) -> None:
    overrides: dict[str, Any] = {"p95_full": 140.0}
    if kind == "counter":
        overrides = {"p95_full": 100.0, "sql_scale": 1.5}
    reference = _permitted_reference(pr, cell_overrides=overrides)

    def doc_factory(*, role: str, attempt: int, group: str) -> dict[str, Any]:
        cells: dict[str, dict[str, Any]] = {}
        for name in ("baseline_1x", "read_3x"):
            kwargs: dict[str, Any] = {}
            if kind == "shape":
                if role == "candidate" and name == "baseline_1x":
                    kwargs["p95_full"] = 125.0 if attempt == 1 else 90.0
            elif role == "candidate" and name == "baseline_1x" and attempt == 1:
                kwargs["sql_scale"] = 1.5
            cells[name] = _make_cell(name, **kwargs)
        return _confirmation_group_doc(
            pr, reference, role=role, cells=cells, group=group
        )

    schedule = {
        (1, 0): 228.647,
        (1, 1): 457.294,
        (2, 0): 557.294,
        (2, 1): 637.294,
    }
    report, calls = _run_narrowing_case(
        pr,
        tmp_path,
        reference=reference,
        doc_factory=doc_factory,
        clock_schedule=schedule,
        run_key=f"ci-narrow-rescind-{kind}",
    )
    verdict = _verdict(report)
    assert verdict["status"] == "pass"
    assert verdict["reason_code"] == "within_regression_boundary"
    assert report["exit_code"] == 0
    assert len(calls) == 4
    assert [call[call.index("--revision-sha") + 1] for call in calls] == [
        BASE,
        CANDIDATE,
        CANDIDATE,
        BASE,
    ]
    assert [call[call.index("--scenario-group") + 1] for call in calls] == [
        "read_options",
        "read_options",
        "read_options_baseline_1x",
        "read_options_baseline_1x",
    ]
    confirmation = report["regression_confirmation"]
    assert confirmation["outcome"] == "rescinded_pass"
    assert confirmation["reason"] == "attempt_1_exceedances_rescinded"
    adjudication = confirmation["adjudication"]
    assert adjudication["attempt_2_narrowed"] is True
    assert adjudication["attempt_2_cells"] == ["baseline_1x"]
    assert adjudication["not_remeasured_cells"] == ["read_3x"]
    assert adjudication["attempt_1_exceedances_rescinded"] is True
    assert adjudication["confirmed_shapes"] == []
    assert adjudication["confirmed_counters"] == []
    if kind == "shape":
        entry = next(
            item
            for item in confirmation["shapes"]
            if item["cell"] == "baseline_1x" and item["shape"] == "full_dashboard"
        )
        assert entry["attempts"][0]["boundary_exceeded"] is True
        assert entry["attempts"][1]["boundary_exceeded"] is False
        assert entry["combined_ratio"] == round((1.25 * 0.9) ** 0.5, 6)
        assert entry["combined_boundary_exceeded"] is False
        assert entry["disposition"] == "rescinded"
        assert entry["attempt_1_disposition_standing"] is False
    else:
        entry = next(
            item
            for item in confirmation["counters"]
            if item["cell"] == "baseline_1x"
            and item["metric"] == "sql.pg_delta.tup_fetched"
        )
        assert entry["attempts"][0]["boundary_exceeded"] is True
        assert entry["attempts"][1]["boundary_exceeded"] is False
        assert entry["boundary_exceeded_in_both"] is False
        assert entry["disposition"] == "rescinded"
        assert entry["attempt_1_disposition_standing"] is False
    standing_shapes = [
        item for item in confirmation["shapes"] if item["cell"] == "read_3x"
    ]
    assert standing_shapes
    for item in standing_shapes:
        assert item["disposition"] == "within_boundary"
        assert item["re_measured"] is False
        assert item["attempt_1_disposition_standing"] is True
    assert pr.find_sanitization_problems(report) == []


def test_narrowed_attempt_2_insufficient_budget_fails_closed_no_pass(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 140.0})

    def doc_factory(*, role: str, attempt: int, group: str) -> dict[str, Any]:
        cells: dict[str, dict[str, Any]] = {}
        for name in ("baseline_1x", "read_3x"):
            p95 = 125.0 if role == "candidate" and name == "baseline_1x" else 100.0
            cells[name] = _make_cell(name, p95_full=p95)
        return _confirmation_group_doc(
            pr, reference, role=role, cells=cells, group=group
        )

    report, calls = _run_narrowing_case(
        pr,
        tmp_path,
        reference=reference,
        doc_factory=doc_factory,
        clock_schedule={(1, 0): 380.0, (1, 1): 760.0},
        run_key="ci-narrow-budget",
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] == "confirmation_wall_budget_insufficient"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 2
    # Never a pass, never a third attempt: the narrowed attempt 2 never starts.
    assert len(calls) == 2
    confirmation = report["regression_confirmation"]
    assert confirmation["trigger"] == "matched_boundary_regression"
    assert confirmation["triggered"] is True
    assert confirmation["attempted"] is False
    assert confirmation["outcome"] == "no_pass"
    assert confirmation["reason"] == "wall_budget_insufficient_for_confirmation"
    assert confirmation["no_pass_reason"] == "confirmation_wall_budget_insufficient"
    budget = confirmation["budget"]
    assert budget["max_wall_seconds"] == 900
    assert budget["safety_margin_seconds"] == 30.0
    assert budget["attempt_1_elapsed_wall_seconds"] == 760.0
    assert budget["remaining_after_attempt_1_seconds"] == 140.0
    assert budget["required_seconds"] == 410.0
    assert budget["sufficient_for_attempt_2"] is False
    assert budget["attempt_2_narrowed"] is True
    assert budget["attempt_2_cells"] == ["baseline_1x"]
    assert budget["full_attempt_2_required_seconds"] == 790.0
    assert budget["full_attempt_2_sufficient"] is False
    assert len(confirmation["attempts"]) == 1
    assert pr.find_sanitization_problems(report) == []


def test_attempt_2_measures_both_cells_when_attempt_1_exceeds_in_both(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 140.0})

    def doc_factory(*, role: str, attempt: int, group: str) -> dict[str, Any]:
        p95 = 125.0 if role == "candidate" else 100.0
        cells = {
            name: _make_cell(name, p95_full=p95) for name in ("baseline_1x", "read_3x")
        }
        return _confirmation_group_doc(
            pr, reference, role=role, cells=cells, group=group
        )

    # Observed attempt 3 at 3ca4f403: attempt-1 elapsed 342.659 s, attempt 2
    # 271.987 s on both cells inside the 900 s envelope.
    schedule = {
        (1, 0): 171.33,
        (1, 1): 342.659,
        (2, 0): 478.653,
        (2, 1): 614.646,
    }
    report, calls = _run_narrowing_case(
        pr,
        tmp_path,
        reference=reference,
        doc_factory=doc_factory,
        clock_schedule=schedule,
        run_key="ci-narrow-both-fit",
    )
    verdict = _verdict(report)
    assert verdict["status"] == "regression"
    assert verdict["reason_code"] == "regression_boundary_exceeded"
    assert report["exit_code"] == 1
    assert len(calls) == 4
    assert [call[call.index("--scenario-group") + 1] for call in calls] == [
        "read_options",
        "read_options",
        "read_options",
        "read_options",
    ]
    confirmation = report["regression_confirmation"]
    assert confirmation["outcome"] == "confirmed_regression"
    assert confirmation["attempts"][1]["arm_order"] == ["candidate", "base"]
    assert confirmation["attempts"][1]["measured_cells"] == [
        "baseline_1x",
        "read_3x",
    ]
    assert confirmation["attempts"][1]["elapsed_wall_seconds"] == 271.987
    budget = confirmation["budget"]
    assert budget["attempt_1_elapsed_wall_seconds"] == 342.659
    assert budget["remaining_after_attempt_1_seconds"] == 557.341
    assert budget["required_seconds"] == 372.659
    assert budget["full_attempt_2_required_seconds"] == 372.659
    assert budget["full_attempt_2_sufficient"] is True
    assert budget["sufficient_for_attempt_2"] is True
    assert budget["attempt_2_narrowed"] is False
    assert budget["attempt_2_cells"] == ["baseline_1x", "read_3x"]
    assert budget["scope_fraction"] == 1.0
    adjudication = confirmation["adjudication"]
    assert adjudication["attempt_2_narrowed"] is False
    assert adjudication["not_remeasured_cells"] == []
    assert "baseline_1x:full_dashboard" in adjudication["confirmed_shapes"]
    assert "read_3x:full_dashboard" in adjudication["confirmed_shapes"]
    for entry in confirmation["shapes"]:
        assert entry["re_measured"] is True
        assert entry["attempt_1_disposition_standing"] is False
    for entry in confirmation["counters"]:
        assert entry["re_measured"] is True
        assert entry["attempt_1_disposition_standing"] is False
    assert pr.find_sanitization_problems(report) == []


def test_attempt_2_refuses_without_narrowing_when_both_cells_exceed_and_budget_is_short(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 140.0})

    def doc_factory(*, role: str, attempt: int, group: str) -> dict[str, Any]:
        p95 = 125.0 if role == "candidate" else 100.0
        cells = {
            name: _make_cell(name, p95_full=p95) for name in ("baseline_1x", "read_3x")
        }
        return _confirmation_group_doc(
            pr, reference, role=role, cells=cells, group=group
        )

    report, calls = _run_narrowing_case(
        pr,
        tmp_path,
        reference=reference,
        doc_factory=doc_factory,
        clock_schedule={(1, 0): 380.0, (1, 1): 760.0},
        run_key="ci-narrow-both-short",
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] == "confirmation_wall_budget_insufficient"
    assert report["exit_code"] == 2
    assert len(calls) == 2
    confirmation = report["regression_confirmation"]
    assert confirmation["outcome"] == "no_pass"
    assert confirmation["attempted"] is False
    budget = confirmation["budget"]
    assert budget["safety_margin_seconds"] == 30.0
    assert budget["required_seconds"] == 790.0
    assert budget["full_attempt_2_required_seconds"] == 790.0
    assert budget["sufficient_for_attempt_2"] is False
    assert budget["attempt_2_narrowed"] is False
    assert budget["attempt_2_cells"] == ["baseline_1x", "read_3x"]
    assert budget["scope_fraction"] == 1.0
    assert pr.find_sanitization_problems(report) == []


@pytest.mark.parametrize(
    (
        "attempt_elapsed",
        "remaining",
        "attempt_2_cells",
        "expected_required",
        "expected_sufficient",
        "expected_full_sufficient",
    ),
    [
        (457.294, 442.706, 2, 487.294, False, False),
        (457.294, 442.706, 1, 258.647, True, False),
        (451.715, 448.285, 1, 255.858, True, False),
        (580.0, 320.0, 1, 320.0, True, False),
        (580.001, 319.999, 1, 320.001, False, False),
        (760.0, 140.0, 1, 410.0, False, False),
        (760.0, 140.0, 2, 790.0, False, False),
        (880.0, 20.0, 2, 910.0, False, False),
        (342.659, 557.341, 2, 372.659, True, True),
        (342.659, 372.659, 2, 372.659, True, True),
        (342.659, 372.658, 2, 372.659, False, False),
    ],
)
def test_confirmation_budget_guard_scales_with_narrowed_attempt_2_scope(
    pr: types.ModuleType,
    attempt_elapsed: float,
    remaining: float,
    attempt_2_cells: int,
    expected_required: float,
    expected_sufficient: bool,
    expected_full_sufficient: bool,
) -> None:
    decision = pr._confirmation_budget_decision(
        envelope=pr.BOUNDED_PR_ENVELOPE,
        attempt_elapsed_seconds=attempt_elapsed,
        remaining_after_attempt_1_seconds=remaining,
        attempt_1_cells=2,
        attempt_2_cells=attempt_2_cells,
    )
    assert pr.REGRESSION_CONFIRMATION_BUDGET_SAFETY_MARGIN_SECONDS == 30.0
    assert pr.PR_ENVELOPE_MAX_WALL_SECONDS == 900
    assert decision["required_seconds"] == expected_required
    assert decision["sufficient"] is expected_sufficient
    assert decision["full_attempt_2_sufficient"] is expected_full_sufficient
    assert decision["remaining_seconds"] == round(remaining, 3)
    assert decision["safety_margin_seconds"] == 30.0
    assert decision["attempt_1_cells"] == 2
    assert decision["attempt_2_cells"] == attempt_2_cells
    assert decision["scope_fraction"] == round(attempt_2_cells / 2, 6)


def _with_cell_timings(
    cells: dict[str, dict[str, Any]],
    *,
    setup: dict[str, float],
    publication: dict[str, float],
    raw_samples_ms: list[float],
    duration_ms: float,
) -> dict[str, dict[str, Any]]:
    for cell in cells.values():
        cell["command"]["duration_ms"] = duration_ms
        cell["timings"]["setup"] = dict(setup)
        cell["timings"]["publication"] = dict(publication)
        for shape in cell["timings"]["shapes"].values():
            shape["raw_ms"] = list(raw_samples_ms)
    return cells


def test_report_carries_bounded_report_only_time_decomposition(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})

    def doc_factory(*, role: str, attempt: int, group: str) -> dict[str, Any]:
        cells = {
            name: _make_cell(name, p95_full=100.0)
            for name in ("baseline_1x", "read_3x")
        }
        _with_cell_timings(
            cells,
            setup={
                "image_build_ms": 20_000.0,
                "stack_ready_ms": 12_000.0,
                "migrate_ms": 2_000.0,
            },
            publication={
                "create_ms": 40.0,
                "upload_ms": 80.0,
                "finalize_ms": 45.0,
                "queue_wait_ms": 30.0,
                "publish_ms": 25.0,
            },
            raw_samples_ms=[100.0] * 30,
            duration_ms=50_000.0,
        )
        return _confirmation_group_doc(
            pr, reference, role=role, cells=cells, group=group
        )

    report, calls = _run_narrowing_case(
        pr,
        tmp_path,
        reference=reference,
        doc_factory=doc_factory,
        clock_schedule={(1, 0): 100.0, (1, 1): 200.0},
        run_key="ci-time-decomposition",
    )
    assert _verdict(report)["status"] == "pass"
    assert len(calls) == 2
    decomposition = report["regression_confirmation"]["diagnostics"][
        "time_decomposition"
    ]
    assert decomposition["gating"] is False
    assert decomposition["report_only"] is True
    assert "timings.setup" in decomposition["source"]
    assert len(decomposition["attempts"]) == 1
    attempt = decomposition["attempts"][0]
    assert attempt["attempt"] == 1
    assert attempt["arm_order"] == ["base", "candidate"]
    assert attempt["measured_cells"] == ["baseline_1x", "read_3x"]
    assert attempt["elapsed_wall_seconds"] == 200.0
    assert attempt["scenario_wall_seconds"] == 200.0
    assert attempt["unattributed_attempt_seconds"] == 0.0
    assert attempt["phases"] == {
        "build_seconds": 80.0,
        "stack_start_seconds": 40.0,
        "data_preparation_seconds": 8.88,
        "measurement_seconds": 24.0,
        "cleanup_seconds": 47.12,
    }
    assert [arm["arm"] for arm in attempt["arms"]] == ["base", "candidate"]
    cell = attempt["arms"][0]["cells"][0]
    assert cell == {
        "cell": "baseline_1x",
        "status": "passed",
        "scenario_wall_seconds": 50.0,
        "build_seconds": 20.0,
        "stack_start_seconds": 10.0,
        "data_preparation_seconds": 2.22,
        "measurement_seconds": 6.0,
        "cleanup_seconds": 11.78,
    }
    serialized = json.dumps(report, sort_keys=True, allow_nan=False)
    assert "raw_ms" not in serialized
    assert pr.find_sanitization_problems(report) == []


def test_time_decomposition_is_report_only_when_arm_timings_are_absent(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        return _stable_run(pr, revision=revision, p95=100.0, reference=reference)

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key="ci-time-missing",
    )
    assert _verdict(report)["status"] == "pass"
    assert len(calls) == 2
    decomposition = report["regression_confirmation"]["diagnostics"][
        "time_decomposition"
    ]
    assert decomposition["gating"] is False
    assert decomposition["report_only"] is True
    attempt = decomposition["attempts"][0]
    assert attempt["measured_cells"] == ["baseline_1x", "read_3x"]
    assert attempt["phases"] == {
        "build_seconds": None,
        "stack_start_seconds": None,
        "data_preparation_seconds": 72.66,
        "measurement_seconds": None,
        "cleanup_seconds": 0.0,
    }
    cell = attempt["arms"][0]["cells"][0]
    assert cell["build_seconds"] is None
    assert cell["stack_start_seconds"] is None
    assert cell["measurement_seconds"] is None
    assert cell["data_preparation_seconds"] == 18.165
    assert cell["cleanup_seconds"] == 0.0
    assert attempt["scenario_wall_seconds"] == 0.004
    assert attempt["unattributed_attempt_seconds"] >= 0.0
    assert pr.find_sanitization_problems(report) == []


def test_build_runner_argv_bounds_the_scenario_group_to_the_envelope(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    kwargs: dict[str, Any] = {
        "repo_root": tmp_path / "repo",
        "revision_sha": CANDIDATE,
        "output_path": tmp_path / "out.json",
        "scratch_root": tmp_path / "scratch",
        "origin": tmp_path / "origin",
        "run_key": "ci-group",
        "invocation_token": "a" * 64,
        "lane_identity": _pull_request_lane(),
        "envelope": pr.BOUNDED_PR_ENVELOPE,
        "workflow_sha": MERGE,
    }
    argv = pr.build_runner_argv(**kwargs, scenario_group="read_options_baseline_1x")
    assert argv[argv.index("--scenario-group") + 1] == "read_options_baseline_1x"
    with pytest.raises(pr.UsageError):
        pr.build_runner_argv(**kwargs, scenario_group="all")
    with pytest.raises(pr.UsageError):
        pr.build_runner_argv(**kwargs, scenario_group="ten_x")


def test_non_pr_envelope_keeps_no_regression_confirmation(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        p95 = 100.0 if role == "base" else 140.0
        return _stable_run(pr, revision=revision, p95=p95, reference=reference)

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key="ci-non-pr-confirm",
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
        selected_cells=("baseline_1x", "read_3x"),
    )
    assert _verdict(report)["status"] == "regression"
    assert len(calls) == 2
    confirmation = report["regression_confirmation"]
    assert confirmation["allowed"] is False
    assert confirmation["triggered"] is False
    assert confirmation["attempted"] is False
    assert confirmation["outcome"] == "not_triggered"
    assert confirmation["reason"] == "envelope_not_eligible"


# --- Arm evidence completeness and consistency controls ----------------------


def _owner_shaped_runs(
    pr: types.ModuleType, reference: Any
) -> tuple[dict[str, Any], dict[str, Any]]:
    return (
        _stable_run(pr, revision=BASE, p95=100.0, reference=reference),
        _stable_run(pr, revision=CANDIDATE, p95=100.0, reference=reference),
    )


def _required_cell(run: dict[str, Any], name: str = "baseline_1x") -> dict[str, Any]:
    return next(cell for cell in run["cells"] if cell.get("cell") == name)


_REVISION_MUTATIONS = frozenset({
    "missing_revisions",
    "missing_revision_sha",
    "wrong_revision_sha",
    "missing_origin",
    "unverified_origin",
    "wrong_origin_requested",
    "wrong_origin_head",
    "missing_origin_head",
})
_CLEANUP_FAILURE_MUTATIONS = frozenset({
    "failed_run_cleanup",
    "failed_cell_cleanup",
    "failed_cell_oracle_cleanup",
    "inconsistent_cell_cleanup",
})
_FAILED_EVIDENCE_MUTATIONS = frozenset({
    "failed_status",
    "failed_exit_code",
    "present_failures",
    "present_blockers",
    "failed_cell_status",
    "failed_cell_command",
    "present_cell_failures",
    "present_cell_blockers",
})
_ARM_EVIDENCE_MUTATIONS = sorted(
    _REVISION_MUTATIONS
    | _CLEANUP_FAILURE_MUTATIONS
    | _FAILED_EVIDENCE_MUTATIONS
    | {
        "missing_status",
        "missing_exit_code",
        "bool_exit_code",
        "missing_mode",
        "wrong_mode",
        "missing_failures",
        "missing_blockers",
        "missing_cleanup",
        "malformed_cleanup_passed",
        "missing_cleanup_passed",
        "missing_cleanup_absent",
        "cleanup_absent_false",
        "cleanup_down_failed",
        "present_cleanup_failures",
        "missing_cleanup_filesystem",
        "cleanup_scratch_not_removed",
        "cleanup_secret_not_removed",
        "cleanup_ownership_conflicts",
        "cleanup_kept_paths",
        "cleanup_retry_retained",
        "missing_cell_status",
        "missing_cell_command",
        "invalid_cell_command_duration",
        "malformed_cell_command_returncode",
        "missing_cell_failures",
        "missing_cell_blockers",
        "missing_cell_cleanup",
        "missing_cell_cleanup_passed",
        "missing_cell_oracle_cleanup",
    }
)


def _expected_arm_evidence_reason(mutation: str, arm: str) -> str:
    if mutation in _CLEANUP_FAILURE_MUTATIONS:
        return "cleanup_failed"
    if mutation in _REVISION_MUTATIONS:
        return f"{arm}_revision_mismatch"
    if mutation in _FAILED_EVIDENCE_MUTATIONS:
        return "arm_evidence_failed"
    return "invalid_arm_evidence"


def _apply_arm_evidence_mutation(run: dict[str, Any], mutation: str) -> None:
    protocol = run["revisions"]["origin"]
    cleanup = run.get("cleanup")
    cell = _required_cell(run)
    if mutation == "missing_status":
        run.pop("status")
    elif mutation == "failed_status":
        run["status"] = "failed"
    elif mutation == "missing_exit_code":
        run.pop("exit_code")
    elif mutation == "failed_exit_code":
        run["exit_code"] = 1
    elif mutation == "bool_exit_code":
        run["exit_code"] = True
    elif mutation == "missing_mode":
        run.pop("mode")
    elif mutation == "wrong_mode":
        run["mode"] = "smoke"
    elif mutation == "missing_failures":
        run.pop("failures")
    elif mutation == "present_failures":
        run["failures"] = ["arm_failed"]
    elif mutation == "missing_blockers":
        run.pop("blockers")
    elif mutation == "present_blockers":
        run["blockers"] = ["blocked"]
    elif mutation == "missing_revisions":
        run.pop("revisions")
    elif mutation == "missing_revision_sha":
        run["revisions"].pop("revision_sha")
    elif mutation == "wrong_revision_sha":
        run["revisions"]["revision_sha"] = "f" * 40
    elif mutation == "missing_origin":
        run["revisions"].pop("origin")
    elif mutation == "unverified_origin":
        protocol["verified"] = False
    elif mutation == "wrong_origin_requested":
        protocol["requested_sha"] = "f" * 40
    elif mutation == "wrong_origin_head":
        protocol["head"] = "f" * 40
    elif mutation == "missing_origin_head":
        protocol.pop("head")
    elif mutation == "missing_cleanup":
        run.pop("cleanup")
    elif mutation == "malformed_cleanup_passed":
        cleanup["passed"] = "true"
    elif mutation == "missing_cleanup_passed":
        cleanup.pop("passed")
    elif mutation == "failed_run_cleanup":
        cleanup["passed"] = False
    elif mutation == "missing_cleanup_absent":
        cleanup.pop("absent")
    elif mutation == "cleanup_absent_false":
        cleanup["absent"]["volumes"] = False
    elif mutation == "cleanup_down_failed":
        cleanup["down"] = "failed"
    elif mutation == "present_cleanup_failures":
        cleanup["failures"] = ["compose_cleanup_unproved"]
    elif mutation == "missing_cleanup_filesystem":
        cleanup.pop("filesystem")
    elif mutation == "cleanup_scratch_not_removed":
        cleanup["filesystem"]["scratch_removed"] = False
    elif mutation == "cleanup_secret_not_removed":
        cleanup["filesystem"]["secret_dir_removed"] = False
    elif mutation == "cleanup_ownership_conflicts":
        cleanup["filesystem"]["ownership_conflicts"] = ["conflict"]
    elif mutation == "cleanup_kept_paths":
        cleanup["filesystem"]["kept_paths"] = ["retained"]
    elif mutation == "cleanup_retry_retained":
        cleanup["filesystem"]["preserved_for_cleanup_retry"] = True
    elif mutation == "missing_cell_status":
        cell.pop("status")
    elif mutation == "failed_cell_status":
        cell["status"] = "failed"
    elif mutation == "missing_cell_command":
        cell.pop("command")
    elif mutation == "failed_cell_command":
        cell["command"]["returncode"] = 1
    elif mutation == "invalid_cell_command_duration":
        cell["command"]["duration_ms"] = -1.0
    elif mutation == "malformed_cell_command_returncode":
        cell["command"]["returncode"] = True
    elif mutation == "missing_cell_failures":
        cell.pop("failures")
    elif mutation == "present_cell_failures":
        cell["failures"] = ["scenario_exit:1"]
    elif mutation == "missing_cell_blockers":
        cell.pop("blockers")
    elif mutation == "present_cell_blockers":
        cell["blockers"] = ["blocked"]
    elif mutation == "missing_cell_cleanup":
        cell.pop("cleanup")
    elif mutation == "missing_cell_cleanup_passed":
        cell["cleanup"].pop("passed")
    elif mutation == "failed_cell_cleanup":
        cell["cleanup"]["passed"] = False
    elif mutation == "missing_cell_oracle_cleanup":
        cell["oracles"].pop("cleanup")
    elif mutation == "failed_cell_oracle_cleanup":
        cell["oracles"]["cleanup"]["passed"] = False
    elif mutation == "inconsistent_cell_cleanup":
        cell["oracles"]["cleanup"]["passed"] = False
    else:  # pragma: no cover - guards the parametrization itself
        raise AssertionError(f"unknown mutation {mutation}")


def _evaluate_owner_runs(
    pr: types.ModuleType,
    tmp_path: Path,
    base_run: dict[str, Any],
    candidate_run: dict[str, Any],
    reference: Any,
) -> dict[str, Any]:
    return pr.evaluate_comparison(
        candidate_run=candidate_run,
        base_run=base_run,
        reference=reference,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        envelope=pr.BOUNDED_PR_ENVELOPE,
        lane_identity=_pull_request_lane(),
        selected_cells=("baseline_1x", "read_3x"),
    )


def test_owner_shaped_arm_evidence_passes_with_complete_proof(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    base_run, candidate_run = _owner_shaped_runs(pr, reference)
    report = _evaluate_owner_runs(pr, tmp_path, base_run, candidate_run, reference)
    assert _verdict(report)["status"] == "pass"
    assert report["exit_code"] == 0
    assert report["arm_evidence"] == {"valid": True, "problems": []}


@pytest.mark.parametrize("arm", ["base", "candidate"])
@pytest.mark.parametrize("mutation", _ARM_EVIDENCE_MUTATIONS)
def test_incomplete_inconsistent_or_failed_arm_evidence_is_rejected_independently(
    pr: types.ModuleType,
    tmp_path: Path,
    arm: str,
    mutation: str,
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    base_run, candidate_run = _owner_shaped_runs(pr, reference)
    target = base_run if arm == "base" else candidate_run
    _apply_arm_evidence_mutation(target, mutation)
    report = _evaluate_owner_runs(pr, tmp_path, base_run, candidate_run, reference)
    verdict = _verdict(report)
    expected_reason = _expected_arm_evidence_reason(mutation, arm)
    assert verdict["status"] == "fail", (arm, mutation, verdict)
    assert verdict["reason_code"] == expected_reason, (arm, mutation, verdict)
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    evidence = report["arm_evidence"]
    assert evidence["valid"] is False
    assert evidence["problems"], (arm, mutation)
    assert all(problem["arm"] == arm for problem in evidence["problems"])
    assert pr.find_sanitization_problems(report) == []


@pytest.mark.parametrize("arm", ["base", "candidate"])
@pytest.mark.parametrize(
    "mutation",
    [
        "failed_status",
        "missing_exit_code",
        "wrong_revision_sha",
        "failed_run_cleanup",
        "cleanup_absent_false",
        "missing_cell_command",
    ],
)
def test_cli_compare_rejects_invalid_arm_evidence_with_reason_and_exit_code(
    pr: types.ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    arm: str,
    mutation: str,
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    base_run, candidate_run = _owner_shaped_runs(pr, reference)
    target = base_run if arm == "base" else candidate_run
    _apply_arm_evidence_mutation(target, mutation)
    base_path = tmp_path / f"base-{arm}-{mutation}.json"
    candidate_path = tmp_path / f"candidate-{arm}-{mutation}.json"
    output = tmp_path / "comparison.json"
    base_path.write_text(json.dumps(base_run), encoding="utf-8")
    candidate_path.write_text(json.dumps(candidate_run), encoding="utf-8")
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
    assert code == 1
    report = json.loads(output.read_text(encoding="utf-8"))
    expected_reason = _expected_arm_evidence_reason(mutation, arm)
    assert report["regression_verdict"]["status"] == "fail"
    assert report["regression_verdict"]["reason_code"] == expected_reason
    assert report["regression_verdict"]["gate_passed"] is False
    assert report["exit_code"] == 1
    assert report["arm_evidence"]["valid"] is False
    assert pr.find_sanitization_problems(report) == []
    capsys.readouterr()


@pytest.mark.parametrize("arm", ["base", "candidate"])
def test_invalid_attempt_two_evidence_is_not_rescinded_by_confirmation(
    pr: types.ModuleType, tmp_path: Path, arm: str
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 140.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        if attempt == 1:
            p95 = 100.0 if role == "base" else 125.0
        else:
            p95 = 100.0 if role == "base" else 90.0
        document = _stable_run(pr, revision=revision, p95=p95, reference=reference)
        if attempt == 2 and role == arm:
            document["status"] = "failed"
            document["exit_code"] = 1
        return document

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key=f"ci-invalid-attempt2-{arm}",
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] == "confirmation_attempt_invalid"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 2
    assert len(calls) == 4
    assert [call[call.index("--revision-sha") + 1] for call in calls] == [
        BASE,
        CANDIDATE,
        CANDIDATE,
        BASE,
    ]
    confirmation = report["regression_confirmation"]
    assert confirmation["outcome"] == "no_pass"
    assert confirmation["reason"] == "confirmation_attempt_invalid"
    assert confirmation["no_pass_reason"] == "arm_evidence_failed"
    assert confirmation["adjudication"]["attempt_2_valid"] is False
    assert pr.find_sanitization_problems(report) == []


@pytest.mark.parametrize("arm", ["base", "candidate"])
@pytest.mark.parametrize("invalid_attempt", [1, 2])
def test_invalid_arm_evidence_on_noise_retry_path_is_no_pass(
    pr: types.ModuleType,
    tmp_path: Path,
    arm: str,
    invalid_attempt: int,
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        if attempt == 1:
            cells = {
                name: _make_cell(
                    name,
                    p95_full=100.0,
                    duty_drift=0.16,
                    duty_busy=(0.10, 0.26),
                    noise_status="rejected",
                    noise_rejected=True,
                )
                for name in ("baseline_1x", "read_3x")
            }
            document = _make_run(
                cells,
                revision_sha=revision,
                reference_measured=reference.document["measured_reference"],
            )
        else:
            document = _stable_run(
                pr, revision=revision, p95=100.0, reference=reference
            )
        if attempt == invalid_attempt and role == arm:
            document["status"] = "failed"
            document["exit_code"] = 1
        return document

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key=f"ci-invalid-noise-{arm}-{invalid_attempt}",
    )
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "arm_evidence_failed"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    assert len(calls) == (2 if invalid_attempt == 1 else 4)
    assert report["arm_evidence"]["valid"] is False
    assert pr.find_sanitization_problems(report) == []


@pytest.mark.parametrize("arm", ["base", "candidate"])
def test_invalid_arm_evidence_is_not_hidden_by_fixed_reference_advisory(
    pr: types.ModuleType, tmp_path: Path, arm: str
) -> None:
    reference = pr.load_protected_reference(_REPO_ROOT)
    assert reference.comparison_permitted is False
    base_run, candidate_run = _owner_shaped_runs(pr, reference)
    target = base_run if arm == "base" else candidate_run
    target["status"] = "failed"
    target["exit_code"] = 1
    report = _evaluate_owner_runs(pr, tmp_path, base_run, candidate_run, reference)
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "arm_evidence_failed"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    assert report["comparisons"] == {}
    assert report["arm_evidence"]["valid"] is False
    assert pr.find_sanitization_problems(report) == []


def test_invalid_first_attempt_evidence_is_not_retried(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        document = _stable_run(pr, revision=revision, p95=100.0, reference=reference)
        if role == "candidate":
            document["cleanup"]["filesystem"]["scratch_removed"] = False
        return document

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key="ci-invalid-first",
    )
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "invalid_arm_evidence"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    assert len(calls) == 2
    assert report["confirmation_rerun"]["attempted"] is False
    assert report["arm_evidence"]["valid"] is False


def test_missing_required_arm_cell_remains_typed_unavailable_no_pass(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    base_run, candidate_run = _owner_shaped_runs(pr, reference)
    candidate_run["cells"] = [
        cell for cell in candidate_run["cells"] if cell.get("cell") != "baseline_1x"
    ]
    report = _evaluate_owner_runs(pr, tmp_path, base_run, candidate_run, reference)
    verdict = _verdict(report)
    assert verdict["status"] == "unavailable"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 2
    assert verdict["reason_code"] == "missing_required_measurement"


# --- Task 542: fixed-reference veto across PR confirmation -----------------
#
# PERF-R22 counterbalanced confirmation adjudicates the matched-base
# comparison only. A gating fixed-reference (cumulative-drift) regression is an
# independent veto on either attempt: it is never retried to clear it and
# never rescinded. The PERF-R18 advisory exception applies only while the
# protected reference has comparison_permitted false.


def test_permitted_fixed_reference_regression_on_attempt_1_is_not_retried_or_rescinded(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    """VI-512-perf-02 / R3: the reversal cannot erase a fixed reference veto."""
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        if attempt == 1:
            p95 = 100.0 if role == "base" else 125.0
        else:
            p95 = 100.0 if role == "base" else 90.0
        return _stable_run(pr, revision=revision, p95=p95, reference=reference)

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key="ci-fixed-veto-attempt1",
    )
    verdict = _verdict(report)
    assert verdict["status"] == "regression"
    assert verdict["reason_code"] == "regression_boundary_exceeded"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    # No reversal attempt may start to clear the gating fixed regression.
    assert len(calls) == 2
    assert [call[call.index("--revision-sha") + 1] for call in calls] == [
        BASE,
        CANDIDATE,
    ]
    matched = report["comparisons"]["matched_base"]
    fixed = report["comparisons"]["fixed_reference"]
    assert matched["verdict"] == "regression"
    assert fixed["verdict"] == "regression"
    assert fixed["gating"] is True
    assert fixed.get("advisory_exception") is None
    cell = matched["cells"]["baseline_1x"]
    full = next(entry for entry in cell["shapes"] if entry["shape"] == "full_dashboard")
    assert full["median_delta"]["base"] == 80.0
    assert full["median_delta"]["candidate"] == 100.0
    assert full["median_delta"]["relative_delta_fraction"] == 0.25
    confirmation = report["regression_confirmation"]
    assert confirmation["allowed"] is True
    assert confirmation["trigger"] is None
    assert confirmation["triggered"] is False
    assert confirmation["attempted"] is False
    assert confirmation["outcome"] == "not_triggered"
    assert confirmation["reason"] == "fixed_reference_regression"
    assert len(confirmation["attempts"]) == 1
    assert confirmation["attempts"][0]["arm_order"] == ["base", "candidate"]
    assert report["confirmation_rerun"]["attempted"] is False
    assert pr.find_sanitization_problems(report) == []


def test_permitted_fixed_reference_regression_on_attempt_2_confirms_regression(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    """A second-attempt-only fixed regression is never rescued as a pass."""
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        if attempt == 1:
            p95 = 90.0 if role == "base" else 105.0
        else:
            p95 = 110.0 if role == "base" else 112.0
        return _stable_run(pr, revision=revision, p95=p95, reference=reference)

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key="ci-fixed-veto-attempt2",
    )
    verdict = _verdict(report)
    assert verdict["status"] == "regression"
    assert verdict["reason_code"] == "regression_boundary_exceeded"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    assert len(calls) == 4
    assert [call[call.index("--revision-sha") + 1] for call in calls] == [
        BASE,
        CANDIDATE,
        CANDIDATE,
        BASE,
    ]
    matched = report["comparisons"]["matched_base"]
    fixed = report["comparisons"]["fixed_reference"]
    # Attempt 2's matched-base comparison was within boundary and rescinded,
    # but the fixed-reference regression remains gating and confirms failure.
    assert matched["verdict"] == "pass"
    assert matched["reason_code"] == "within_regression_boundary"
    assert fixed["verdict"] == "regression"
    assert fixed["gating"] is True
    confirmation = report["regression_confirmation"]
    assert confirmation["trigger"] == "matched_boundary_regression"
    assert confirmation["triggered"] is True
    assert confirmation["attempted"] is True
    assert confirmation["outcome"] == "confirmed_regression"
    assert confirmation["reason"] == "fixed_reference_regression"
    adjudication = confirmation["adjudication"]
    assert adjudication["confirmed_shapes"] == []
    assert adjudication["confirmed_counters"] == []
    assert adjudication["attempt_1_exceedances_rescinded"] is True
    assert adjudication["attempt_2_valid"] is True
    assert adjudication["invalid_reason"] is None
    shape = next(
        entry
        for entry in confirmation["shapes"]
        if entry["cell"] == "baseline_1x" and entry["shape"] == "full_dashboard"
    )
    assert shape["attempts"][0]["relative_delta_fraction"] == pytest.approx(
        0.166667, abs=1e-5
    )
    assert shape["attempts"][0]["boundary_exceeded"] is True
    assert shape["attempts"][1]["relative_delta_fraction"] == pytest.approx(
        0.018182, abs=1e-5
    )
    assert shape["attempts"][1]["boundary_exceeded"] is False
    assert shape["combined_boundary_exceeded"] is False
    assert shape["disposition"] == "rescinded"
    assert len(confirmation["attempts"]) == 2
    assert confirmation["attempts"][0]["arm_order"] == ["base", "candidate"]
    assert confirmation["attempts"][1]["arm_order"] == ["candidate", "base"]
    assert pr.find_sanitization_problems(report) == []


def test_permitted_fixed_reference_only_regression_is_not_retried(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    """A fixed-only regression is already a veto with no matched confirmation."""
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        p95 = 120.0 if role == "base" else 125.0
        return _stable_run(pr, revision=revision, p95=p95, reference=reference)

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key="ci-fixed-veto-only",
    )
    verdict = _verdict(report)
    assert verdict["status"] == "regression"
    assert verdict["reason_code"] == "regression_boundary_exceeded"
    assert "fixed_reference" in verdict["reason"]
    assert report["exit_code"] == 1
    assert len(calls) == 2
    matched = report["comparisons"]["matched_base"]
    fixed = report["comparisons"]["fixed_reference"]
    assert matched["verdict"] == "pass"
    assert fixed["verdict"] == "regression"
    confirmation = report["regression_confirmation"]
    assert confirmation["triggered"] is False
    assert confirmation["attempted"] is False
    assert confirmation["outcome"] == "not_triggered"
    assert confirmation["reason"] == "fixed_reference_regression"
    assert len(confirmation["attempts"]) == 1
    assert pr.find_sanitization_problems(report) == []


def test_permitted_reference_detects_cumulative_drift_across_comparisons(
    pr: types.ModuleType,
) -> None:
    """Cumulative drift above the unchanged +10 % boundary is gating."""
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    observed: list[tuple[str, int]] = []
    for p95 in (100.0, 104.0, 108.0, 112.1):
        report = _evaluate_pair(
            pr,
            base_kwargs={"p95_full": p95},
            candidate_kwargs={"p95_full": p95},
            reference=reference,
        )
        verdict = _verdict(report)
        observed.append((verdict["status"], report["exit_code"]))
        assert report["comparisons"]["matched_base"]["verdict"] == "pass"
        fixed = report["comparisons"]["fixed_reference"]
        assert fixed["gating"] is True
        if p95 <= 110.0:
            assert verdict["status"] == "pass"
            assert fixed["verdict"] == "pass"
            assert report["exit_code"] == 0
        else:
            assert verdict["status"] == "regression"
            assert verdict["reason_code"] == "regression_boundary_exceeded"
            assert "fixed_reference" in verdict["reason"]
            assert fixed["verdict"] == "regression"
            assert report["exit_code"] == 1
        assert pr.find_sanitization_problems(report) == []
    assert observed == [
        ("pass", 0),
        ("pass", 0),
        ("pass", 0),
        ("regression", 1),
    ]


def test_non_permitted_initial_reference_stays_advisory_across_confirmation(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    """PERF-R18 advisory remains non-gating while the reference is not permitted."""
    reference = _initial_reference(pr)
    assert reference.comparison_permitted is False

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        if attempt == 1:
            p95 = 100.0 if role == "base" else 125.0
        else:
            p95 = 100.0 if role == "base" else 90.0
        return _stable_run(pr, revision=revision, p95=p95, reference=reference)

    report, calls = _execute_cycling_case(
        pr,
        tmp_path,
        factory,
        reference=reference,
        run_key="ci-fixed-advisory-confirm",
    )
    verdict = _verdict(report)
    assert verdict["status"] == "pass"
    assert verdict["reason_code"] == "within_regression_boundary"
    assert verdict["gate_passed"] is True
    assert report["exit_code"] == 0
    assert len(calls) == 4
    fixed = report["comparisons"]["fixed_reference"]
    assert fixed["verdict"] == "inconclusive"
    assert fixed["reason_code"] == "reference_comparison_not_permitted"
    assert fixed["gating"] is False
    assert fixed["advisory_exception"]["gating"] is False
    assert (
        fixed["advisory_exception"]["reason_code"]
        == "reference_comparison_not_permitted"
    )
    confirmation = report["regression_confirmation"]
    assert confirmation["trigger"] == "matched_boundary_regression"
    assert confirmation["triggered"] is True
    assert confirmation["attempted"] is True
    assert confirmation["outcome"] == "rescinded_pass"
    assert confirmation["reason"] == "attempt_1_exceedances_rescinded"
    assert confirmation["adjudication"]["attempt_1_exceedances_rescinded"] is True
    assert confirmation["adjudication"]["attempt_2_valid"] is True
    assert report["confirmation_rerun"]["attempted"] is False
    assert pr.find_sanitization_problems(report) == []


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


def test_cli_compare_uses_real_reference_advisory_non_gating_for_uncalibrated_reference(
    pr: types.ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Approved contract (task 528): the initial reference's fixed comparison is
    advisory and non-gating, so a clean matched run passes while the real
    reference is still never treated as a calibrated threshold.

    Previously ``test_cli_compare_uses_real_reference_fail_closed_for_uncalibrated_reference``.
    """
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
    assert code == 0
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["regression_verdict"]["status"] == "pass"
    assert report["regression_verdict"]["gate_passed"] is True
    assert report["regression_verdict"]["reason_code"] == "within_regression_boundary"
    assert report["comparisons"]["matched_base"]["verdict"] == "pass"
    fixed = report["comparisons"]["fixed_reference"]
    assert fixed["verdict"] == "inconclusive"
    assert fixed["reason_code"] == "reference_comparison_not_permitted"
    assert fixed["gating"] is False
    advisory = fixed["advisory_exception"]
    assert advisory["status"] == "advisory"
    assert advisory["reason_code"] == "reference_comparison_not_permitted"
    assert advisory["gating"] is False
    assert advisory["owner"] == "tech-lead"
    assert advisory["authorization_authority"] == "product-owner"
    assert "comparison_permitted" in advisory["reentry_condition"]
    assert pr.find_sanitization_problems(report) == []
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


# --- Real scenario cell schema, publication shapes and lane/routing rework --


def _write_run_for_argv(
    argv: Any, cells: tuple[str, ...] = ("baseline_1x", "read_3x")
) -> None:
    cli = list(argv)
    output = Path(cli[cli.index("--output") + 1])
    revision = cli[cli.index("--revision-sha") + 1]
    documents = {name: _make_cell(name, p95_full=100.0) for name in cells}
    document = _make_run(documents, revision_sha=revision)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(document), encoding="utf-8")


def _write_result_invoker(calls: list[list[str]]) -> Any:
    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        _write_run_for_argv(cli)
        return 0, "", ""

    return invoker


def test_live_scenario_cell_schema_and_queue_depth_normalization(
    pr: types.ModuleType,
) -> None:
    baseline = _make_cell("baseline_1x", queue_depth=3)
    queue = baseline["resource"]["queue"]
    assert "max_depth" not in queue
    assert queue["depth_samples"]
    assert queue["oldest_wait_ms"] == {"unavailable": "oldest_job_read_unavailable"}
    assert "create_ms" in baseline["timings"]["publication"]
    assert "fresh_1x" not in baseline["timings"]["publication"]
    append = _make_cell("append")
    assert set(append["timings"]["publication"]) == {"fresh_1x", "append"}
    concurrent = _make_cell("concurrent_load")
    assert "create_ms" not in concurrent["timings"]["publication"]["append"]
    for name in SINGLE_OBSERVATION_CELLS:
        cell = _make_cell(name)
        timing = cell["timings"]["shapes"]["full_dashboard"]
        assert timing["n"] == 1
        assert timing["p95_ms"] is None
        assert timing["p95_method"] == "not_computed_below_15_samples"
    derived = pr._counter_values(baseline)["queue.max_depth"]
    assert derived.value == 3.0
    assert derived.required is True
    assert derived.unavailable_reason is None
    legacy = pr._counter_values(
        _make_cell("baseline_1x", queue_depth=5, queue_mode="max_depth")
    )["queue.max_depth"]
    assert legacy.value == 5.0
    missing = pr._counter_values(_make_cell("baseline_1x", queue_mode="missing"))[
        "queue.max_depth"
    ]
    assert missing.value is None
    assert missing.unavailable_reason == "queue_depth_unavailable"
    empty = pr._counter_values(_make_cell("baseline_1x", queue_mode="empty_samples"))[
        "queue.max_depth"
    ]
    assert empty.value is None
    assert empty.unavailable_reason == "queue_depth_samples_empty"


def test_real_scenario_standalone_cell_document_evaluates_in_both_sections(
    pr: types.ModuleType,
) -> None:
    def cell_document(name: str, p95: float, options: float) -> dict[str, Any]:
        document = _make_cell(name, p95_full=p95, p95_options=options)
        return {
            "schema_version": "mkobi.qualification-cell/v1",
            **document,
            "notes": [],
            "blockers": [],
        }

    base_run_doc = _make_run(
        {name: cell_document(name, 100.0, 40.0) for name in ("baseline_1x", "read_3x")},
        revision_sha=BASE,
    )
    candidate_run_doc = _make_run(
        {name: cell_document(name, 100.0, 40.0) for name in ("baseline_1x", "read_3x")},
        revision_sha=CANDIDATE,
    )
    snapshot = pr.normalize_run(cell_document("baseline_1x", 100.0, 40.0))
    assert snapshot is not None
    assert set(snapshot.cells) == {"baseline_1x"}
    reference = _permitted_reference(
        pr, cell_overrides={"p95_full": 100.0, "p95_options": 40.0}
    )
    report = pr.evaluate_comparison(
        candidate_run=candidate_run_doc,
        base_run=base_run_doc,
        reference=reference,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
    )
    verdict = _verdict(report)
    assert verdict["status"] == "pass"
    assert report["comparisons"]["matched_base"]["verdict"] == "pass"
    assert report["comparisons"]["fixed_reference"]["verdict"] == "pass"
    for section in ("matched_base", "fixed_reference"):
        cell = report["comparisons"][section]["cells"]["baseline_1x"]
        assert cell["verdict"] == "pass"
        assert cell["publication"]
        assert all(item["required"] is False for item in cell["missing_measurements"])
        assert "queue.max_depth" in {entry["metric"] for entry in cell["counters"]}


def test_missing_queue_depth_fails_closed(pr: types.ModuleType) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0, "queue_mode": "missing"},
        reference_cell_overrides={"p95_full": 100.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "missing_required_measurement"
    assert report["exit_code"] == 1


def test_first_stage_envelope_passes_with_permitted_noise_stable_reference(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "p95_options": 40.0},
        candidate_kwargs={"p95_full": 105.0, "p95_options": 42.0},
        reference_cell_overrides={"p95_full": 100.0, "p95_options": 40.0},
        cell_names=ALL_CELLS,
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
    )
    verdict = _verdict(report)
    assert verdict["status"] == "pass"
    assert verdict["gate_passed"] is True
    assert report["exit_code"] == 0
    assert report["comparisons"]["matched_base"]["verdict"] == "pass"
    assert report["comparisons"]["fixed_reference"]["verdict"] == "pass"
    for section in ("matched_base", "fixed_reference"):
        cells = report["comparisons"][section]["cells"]
        assert set(cells) == set(ALL_CELLS)
        for name in ALL_CELLS:
            cell = cells[name]
            assert cell["verdict"] == "pass"
            assert cell["publication"]
            assert all(
                item["required"] is False for item in cell["missing_measurements"]
            )
            metrics = {entry["metric"]: entry for entry in cell["counters"]}
            assert "queue.max_depth" in metrics
            full = next(
                entry for entry in cell["shapes"] if entry["shape"] == "full_dashboard"
            )
            if name in SINGLE_OBSERVATION_CELLS:
                assert full["comparison_basis"] == "single_observation_median"
                assert full["p95_valid"] is False
                assert (
                    full["p95_unavailable_reason"]
                    == "single_observation_not_applicable"
                )
                assert full["p95_regression"] is False
                assert full["median_delta"]["relative_delta_fraction"] == 0.05
                assert full["median_regression"] is False
            else:
                assert full["p95_valid"] is True
                assert full["p95_delta"]["relative_delta_fraction"] == 0.05
    publication_stages = {
        name: {
            entry["stage"]
            for entry in report["comparisons"]["matched_base"]["cells"][name][
                "publication"
            ]
        }
        for name in ALL_CELLS
    }
    for name in ("baseline_1x", "read_3x", "fresh"):
        assert "fresh_1x.publish_ms" in publication_stages[name]
        assert "fresh_1x.create_ms" in publication_stages[name]
    for name in ("append", "concurrent_load"):
        assert {"fresh_1x.publish_ms", "append.publish_ms"} <= publication_stages[name]
    assert "append.create_ms" not in publication_stages["concurrent_load"]


def test_single_observation_cell_median_regression_is_detected(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "p95_options": 40.0},
        candidate_kwargs={"p95_full": 130.0, "p95_options": 40.0},
        reference_cell_overrides={"p95_full": 100.0, "p95_options": 40.0},
        cell_names=ALL_CELLS,
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
    )
    assert _verdict(report)["status"] == "regression"
    assert report["exit_code"] == 1
    for name in SINGLE_OBSERVATION_CELLS:
        cell = report["comparisons"]["matched_base"]["cells"][name]
        full = next(
            entry for entry in cell["shapes"] if entry["shape"] == "full_dashboard"
        )
        assert full["comparison_basis"] == "single_observation_median"
        assert full["median_regression"] is True
        assert full["p95_valid"] is False
        assert cell["verdict"] == "regression"


def test_real_initial_510_reference_full_envelope_is_advisory_pass_for_clean_matched_run(
    pr: types.ModuleType,
) -> None:
    """Approved contract (task 528): a clean matched full-envelope run passes,
    while the fixed-reference comparison is still evaluated, recorded
    inconclusive and advisory/non-gating because the initial reference does not
    permit comparison.

    Previously ``test_real_initial_510_reference_full_envelope_is_inconclusive_never_pass``.
    """
    reference = pr.load_protected_reference(_REPO_ROOT)
    assert reference.comparison_permitted is False
    base_cells = {
        name: _make_cell(name, p95_full=100.0, p95_options=40.0) for name in ALL_CELLS
    }
    candidate_cells = {
        name: _make_cell(name, p95_full=100.0, p95_options=40.0) for name in ALL_CELLS
    }
    base_run = _make_run(
        base_cells,
        revision_sha=BASE,
        reference_measured=reference.measured,
        scenario_group="all",
    )
    candidate_run = _make_run(
        candidate_cells,
        revision_sha=CANDIDATE,
        reference_measured=reference.measured,
        scenario_group="all",
    )
    report = pr.evaluate_comparison(
        candidate_run=candidate_run,
        base_run=base_run,
        reference=reference,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
    )
    verdict = _verdict(report)
    assert verdict["status"] == "pass"
    assert verdict["gate_passed"] is True
    assert verdict["reason_code"] == "within_regression_boundary"
    assert report["exit_code"] == 0
    assert report["comparisons"]["matched_base"]["verdict"] == "pass"
    fixed = report["comparisons"]["fixed_reference"]
    assert fixed["verdict"] == "inconclusive"
    assert fixed["reference_comparison_permitted"] is False
    assert fixed["gating"] is False
    advisory = fixed["advisory_exception"]
    assert advisory["status"] == "advisory"
    assert advisory["reason_code"] == "reference_comparison_not_permitted"
    assert advisory["gating"] is False
    assert advisory["owner"] == "tech-lead"
    assert advisory["authorization_authority"] == "product-owner"
    assert "comparison_permitted" in advisory["reentry_condition"]
    assert pr.find_sanitization_problems(report) == []
    for name in ALL_CELLS:
        cell = fixed["cells"][name]
        assert cell["verdict"] == "inconclusive"
        assert "reference_comparison_not_permitted" in cell["reason_codes"]
        assert all(item["required"] is False for item in cell["missing_measurements"])
        assert all(
            item["metric"] != "queue.max_depth" for item in cell["missing_measurements"]
        )
        assert all(
            not (item["required"] and item["metric"].endswith(".p95_ms"))
            for item in cell["missing_measurements"]
        )
        assert cell["publication"]
        if name in SINGLE_OBSERVATION_CELLS:
            for entry in cell["shapes"]:
                if entry["shape"] in ("full_dashboard", "options_only"):
                    assert entry["comparison_basis"] == "single_observation_median"
    for name in ("baseline_1x", "read_3x", "fresh"):
        stages = {entry["stage"] for entry in fixed["cells"][name]["publication"]}
        assert "fresh_1x.publish_ms" in stages
    for name in ("append", "concurrent_load"):
        stages = {entry["stage"] for entry in fixed["cells"][name]["publication"]}
        assert {"fresh_1x.publish_ms", "append.publish_ms"} <= stages


def test_single_observation_cell_with_rejected_noise_is_inconclusive_not_missing(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "p95_options": 40.0},
        candidate_kwargs={
            "p95_full": 130.0,
            "p95_options": 40.0,
            "noise_status": "rejected",
            "noise_rejected": True,
            "duty_drift": 0.08,
            "duty_busy": (0.10, 0.20),
        },
        reference_cell_overrides={"p95_full": 100.0, "p95_options": 40.0},
        cell_names=ALL_CELLS,
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] == "noise_rejected"
    assert verdict["rerun_eligible"] is True
    assert report["exit_code"] == 2
    for name in SINGLE_OBSERVATION_CELLS:
        cell = report["comparisons"]["matched_base"]["cells"][name]
        assert cell["verdict"] == "inconclusive"
        assert "missing_required_measurement" not in cell["reason_codes"]
        assert "insufficient_samples" not in cell["reason_codes"]
        assert "noise_rejected" in cell["reason_codes"]
        assert all(item["required"] is False for item in cell["missing_measurements"])


def test_publication_stage_regression_drives_verdict_only_when_noise_stable(
    pr: types.ModuleType,
) -> None:
    base_kwargs = {"p95_full": 100.0, "p95_options": 40.0}
    reference_kwargs = {"p95_full": 100.0, "p95_options": 40.0}
    at_boundary = _evaluate_pair(
        pr,
        base_kwargs=base_kwargs,
        candidate_kwargs={
            "p95_full": 100.0,
            "p95_options": 40.0,
            "publication_scale": 1.10,
        },
        reference_cell_overrides=reference_kwargs,
    )
    assert _verdict(at_boundary)["status"] == "pass"
    # On pr_bounded a single-observation publication delta above +10% is
    # reported unchanged but advisory/non-gating (PERF-R20).
    over_boundary = _evaluate_pair(
        pr,
        base_kwargs=base_kwargs,
        candidate_kwargs={
            "p95_full": 100.0,
            "p95_options": 40.0,
            "publication_scale": 1.1001,
        },
        reference_cell_overrides=reference_kwargs,
    )
    assert _verdict(over_boundary)["status"] == "pass"
    assert over_boundary["exit_code"] == 0
    cell = over_boundary["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert cell["verdict"] == "pass"
    assert all(
        item["code"] != "regression_boundary_exceeded" for item in cell["failures"]
    )
    stage = next(
        entry
        for entry in cell["publication"]
        if entry["stage"] == "fresh_1x.publish_ms"
    )
    assert stage["regression_boundary_exceeded"] is False
    assert stage["reported_only"] is False
    assert stage["observed_boundary_exceeded"] is True
    assert stage["advisory"] is True
    assert stage["advisory_status"] == pr.PUBLICATION_STAGE_ADVISORY_STATUS
    assert stage["advisory_source"] == pr.PUBLICATION_STAGE_ADVISORY_SOURCE
    assert stage["gating"] is False
    assert "regression_boundary_exceeded" not in cell["reason_codes"]

    noisy = _evaluate_pair(
        pr,
        base_kwargs=base_kwargs,
        candidate_kwargs={
            "p95_full": 100.0,
            "p95_options": 40.0,
            "publication_scale": 1.50,
            "noise_status": "rejected",
            "noise_rejected": True,
            "duty_drift": 0.16,
            "duty_busy": (0.10, 0.20),
        },
        reference_cell_overrides=reference_kwargs,
    )
    noisy_verdict = _verdict(noisy)
    assert noisy_verdict["status"] == "inconclusive"
    assert noisy_verdict["reason_code"] == "noise_rejected"
    noisy_cell = noisy["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert noisy_cell["verdict"] == "inconclusive"
    noisy_stage = next(
        entry
        for entry in noisy_cell["publication"]
        if entry["stage"] == "fresh_1x.publish_ms"
    )
    assert noisy_stage["reported_only"] is True
    assert noisy_stage["regression_boundary_exceeded"] is False
    assert noisy_stage["observed_boundary_exceeded"] is True
    assert noisy_stage["advisory"] is False
    assert noisy_stage["gating"] is False

    # The first_stage_approved (scheduled/release) envelope keeps
    # publication-stage gating unchanged.
    first_stage = _evaluate_pair(
        pr,
        base_kwargs=base_kwargs,
        candidate_kwargs={
            "p95_full": 100.0,
            "p95_options": 40.0,
            "publication_scale": 1.1001,
        },
        reference_cell_overrides=reference_kwargs,
        cell_names=ALL_CELLS,
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
    )
    first_stage_verdict = _verdict(first_stage)
    assert first_stage_verdict["status"] == "regression"
    assert first_stage_verdict["reason_code"] == "regression_boundary_exceeded"
    assert first_stage["exit_code"] == 1
    first_stage_cell = first_stage["comparisons"]["matched_base"]["cells"][
        "baseline_1x"
    ]
    assert first_stage_cell["verdict"] == "regression"
    gating_stage = next(
        entry
        for entry in first_stage_cell["publication"]
        if entry["stage"] == "fresh_1x.publish_ms"
    )
    assert gating_stage["regression_boundary_exceeded"] is True
    assert gating_stage["observed_boundary_exceeded"] is True
    assert gating_stage["advisory"] is False
    assert gating_stage["advisory_status"] is None
    assert gating_stage["gating"] is True
    failure = next(
        item
        for item in first_stage_cell["failures"]
        if item["code"] == "regression_boundary_exceeded"
    )
    assert "fresh_1x.publish_ms" in failure["publication_stages"]

    # A multi-observation shape median > +10% still fails on pr_bounded even
    # though single-observation publication stages are advisory.
    median = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "p95_options": 40.0},
        candidate_kwargs={
            "p95_full": 130.0,
            "p95_options": 40.0,
            "publication_scale": 1.50,
        },
        reference_cell_overrides=reference_kwargs,
    )
    assert _verdict(median)["status"] == "regression"
    assert median["exit_code"] == 1
    median_cell = median["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    full = next(
        entry for entry in median_cell["shapes"] if entry["shape"] == "full_dashboard"
    )
    assert full["median_regression"] is True


def test_missing_required_metric_with_rejected_noise_fails_closed_without_rerun(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={
            "p95_full": 100.0,
            "omit_sql": ("tup_fetched",),
            "noise_status": "rejected",
            "noise_rejected": True,
            "duty_drift": 0.16,
            "duty_busy": (0.10, 0.20),
        },
        reference_cell_overrides={"p95_full": 100.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "missing_required_measurement"
    assert verdict["rerun_eligible"] is False
    assert report["exit_code"] == 1
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert cell["verdict"] == "fail"
    assert "missing_required_measurement" in cell["reason_codes"]
    assert "noise_rejected" in cell["reason_codes"]


# --- Runner invocation, lane identity, policy and timeouts ------------------


@pytest.mark.parametrize(
    ("returncode", "expected_status", "expected_reason", "expected_exit"),
    [
        (1, "fail", "runner_failed", 1),
        (2, "unavailable", "runner_unavailable", 2),
        (3, "fail", "runner_usage_error", 3),
        (4, "unavailable", "runner_blocked", 2),
    ],
)
def test_execute_comparison_maps_runner_failures_to_typed_reports(
    pr: types.ModuleType,
    tmp_path: Path,
    returncode: int,
    expected_status: str,
    expected_reason: str,
    expected_exit: int,
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        calls.append(list(argv))
        return returncode, "", "runner output"

    report = pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity=_pull_request_lane(),
        scratch_root=tmp_path / "scratch",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="ci-exit",
        invocation_token="a" * 64,
        invoker=invoker,
        reference=reference,
    )
    assert len(calls) == 1
    verdict = _verdict(report)
    assert verdict["status"] == expected_status
    assert verdict["reason_code"] == expected_reason
    assert verdict["reason_code"] != "missing_required_measurement"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == expected_exit
    assert report["runner_invocation_failure"] == {
        "arm": "base",
        "returncode": returncode,
        "classification": expected_reason,
        "stderr_excerpt": "runner output",
    }


def test_execute_comparison_timeout_is_typed_report_with_cleanup_evidence(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        if len(calls) == 1:
            _write_run_for_argv(cli)
            return 0, "", ""
        raise subprocess.TimeoutExpired(cmd="qualification_runner", timeout=timeout)

    report = pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity=_pull_request_lane(),
        scratch_root=tmp_path / "scratch",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="ci-timeout",
        invocation_token="a" * 64,
        invoker=invoker,
        reference=reference,
    )
    verdict = _verdict(report)
    assert len(calls) == 2
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "runner_timeout"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    assert report["runner_invocation_failure"] == {
        "arm": "candidate",
        "returncode": pr.RUNNER_TIMEOUT_RETURNCODE,
        "classification": "runner_timeout",
        "stderr_excerpt": "runner_timeout",
    }
    assert report["cleanup"]["base_passed"] is True


@pytest.mark.parametrize(
    ("returncode", "expected_status", "expected_reason", "expected_exit"),
    [
        (1, "fail", "runner_failed", 1),
        (2, "unavailable", "runner_unavailable", 2),
        (4, "unavailable", "runner_blocked", 2),
    ],
)
def test_runner_failure_attribution_surfaces_bounded_codes_and_drops_raw_data(
    pr: types.ModuleType,
    tmp_path: Path,
    returncode: int,
    expected_status: str,
    expected_reason: str,
    expected_exit: int,
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    stdout_document = {
        "status": "unavailable",
        "failures": [
            "production_parity: origin compose altered",
            "production_parity: origin compose altered",
        ],
        "error_code": "runner_failure_code",
        "measured": {"raw_ms": [111.111, 222.222]},
        "sample_array": [3333, 4444],
    }
    result_document = {
        "status": "unavailable",
        "failures": ["result_failure: origin override altered"],
        "error_code": "result_failure_code",
        "metrics": {"raw_ms": [555.555]},
    }

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        output = Path(cli[cli.index("--output") + 1])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result_document), encoding="utf-8")
        return returncode, json.dumps(stdout_document) + "\n", "fatal detail line"

    report = pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity=_pull_request_lane(),
        scratch_root=tmp_path / "scratch",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="ci-attribution",
        invocation_token="a" * 64,
        invoker=invoker,
        reference=reference,
    )
    verdict = _verdict(report)
    assert verdict["status"] == expected_status
    assert verdict["reason_code"] == expected_reason
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == expected_exit
    assert report["runner_invocation_failure"] == {
        "arm": "base",
        "returncode": returncode,
        "classification": expected_reason,
        "failures": [
            "production_parity: origin compose altered",
            "result_failure: origin override altered",
        ],
        "error_code": "runner_failure_code",
        "stderr_excerpt": "fatal detail line",
    }
    serialized = json.dumps(report, sort_keys=True)
    assert "111.111" not in serialized
    assert "555.555" not in serialized
    assert "raw_ms" not in serialized
    assert "sample_array" not in serialized
    assert pr.find_sanitization_problems(report) == []


def test_runner_failure_attribution_sanitizes_secrets_and_absolute_paths(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    secret_value = "synthetic-qual-secret-" + "s" * 24
    token_value = "ghp_" + "A" * 36
    stdout_document = {
        "failures": [
            f"origin /home/runner/work/repo failed with password={secret_value}",
            f"C:\\Users\\runner\\work\\repo\\compose.yml token: {token_value}",
            f"repo {_REPO_ROOT}/docker/docker-compose.yml Authorization: Bearer {secret_value}",
        ],
        "error_code": f"secret: {secret_value}",
    }
    result_document = {
        "failures": [
            f"result failure at /Users/runner/work/x with secret={secret_value}"
        ],
        "error_code": "result_code",
    }
    stderr_text = (
        f"stderr C:\\Users\\runner\\x password={secret_value} "
        f"{token_value} /home/runner/work/repo"
    )

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        output = Path(cli[cli.index("--output") + 1])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result_document), encoding="utf-8")
        return 2, json.dumps(stdout_document) + "\n", stderr_text

    report = pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity=_pull_request_lane(),
        scratch_root=tmp_path / "scratch",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="ci-sanitize",
        invocation_token="a" * 64,
        invoker=invoker,
        reference=reference,
    )
    text = json.dumps(report, sort_keys=True)
    assert secret_value not in text
    assert token_value not in text
    assert "C:\\\\Users" not in text
    assert "C:/Users" not in text
    assert "/home/runner" not in text
    assert "/Users/runner" not in text
    assert pr.find_sanitization_problems(report) == []
    failure = report["runner_invocation_failure"]
    assert failure["arm"] == "base"
    assert failure["classification"] == "runner_unavailable"
    assert failure["failures"]
    assert failure["error_code"] == "<redacted>"
    assert failure["stderr_excerpt"]
    assert secret_value not in failure["stderr_excerpt"]
    output = tmp_path / "report.json"
    assert pr.write_report(output, report) > 0
    assert len(output.read_bytes()) <= pr.ARTIFACT_MAX_BYTES


def test_cli_run_gate_output_prints_sanitized_runner_failure_summary(
    pr: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret_value = "gate-secret-" + "z" * 24
    stdout_document = {
        "status": "unavailable",
        "failures": [
            "production_parity: origin docker/docker-compose.yml differs "
            "from the workflow checkout"
        ],
        "error_code": "origin_production_parity_refused",
    }

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        return (
            2,
            json.dumps(stdout_document) + "\n",
            f"stderr at C:\\Users\\runner\\x password={secret_value}",
        )

    monkeypatch.setattr(pr, "_default_invoke_runner", invoker)
    output = tmp_path / "report.json"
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
        "ci-gate",
        "--invocation-token",
        "a" * 64,
        "--runner-policy",
        "local",
        "--output",
        str(output),
    ])
    captured = capsys.readouterr()
    assert code == 2
    output_text = captured.out
    assert secret_value not in output_text
    assert "C:\\Users" not in output_text
    assert "/home/runner" not in output_text
    lines = output_text.strip().splitlines()
    assert len(lines) == 2
    printed = json.loads(lines[0])
    assert printed["runner_invocation_failure"]["arm"] == "base"
    assert (
        printed["runner_invocation_failure"]["classification"] == "runner_unavailable"
    )
    assert (
        printed["runner_invocation_failure"]["error_code"]
        == "origin_production_parity_refused"
    )
    assert "runner_invocation_failure arm=base returncode=2" in lines[1]
    assert "classification=runner_unavailable" in lines[1]
    assert "error_code=origin_production_parity_refused" in lines[1]
    assert "origin docker/docker-compose.yml differs" in lines[1]
    report = json.loads(output.read_text(encoding="utf-8"))
    assert (
        report["runner_invocation_failure"]["failures"] == stdout_document["failures"]
    )
    assert pr.find_sanitization_problems(report) == []


def test_runner_failure_attribution_surfaces_per_cell_failures_and_check_details(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    candidate_document = {
        "status": "failed",
        "exit_code": 1,
        "cleanup": {"passed": True, "failures": []},
        "failures": ["read_3x:failed"],
        "cells": [
            {
                "cell": "baseline_1x",
                "status": "passed",
                "failures": [],
                "oracles": {
                    "correctness": {
                        "passed": True,
                        "checks": [{"name": "oracle:full_dashboard", "passed": True}],
                    }
                },
            },
            {
                "cell": "read_3x",
                "status": "failed",
                "failures": ["scenario_exit:1", "scenario_result_failure"],
                "oracles": {
                    "correctness": {
                        "passed": False,
                        "checks": [
                            {"name": "oracle:options_only", "passed": True},
                            {
                                "name": "failure:oracle_mismatch",
                                "passed": False,
                                "detail": "read_3x: field rows mismatch",
                            },
                            {"name": "failure:response_failure", "passed": False},
                        ],
                    }
                },
                "metrics": {"raw_ms": [111.111, 222.222]},
                "timings": {"shapes": {"read": {"raw_ms": [333.333]}}},
            },
        ],
    }
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        if len(calls) == 1:
            _write_run_for_argv(cli)
            return 0, "", ""
        output = Path(cli[cli.index("--output") + 1])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(candidate_document), encoding="utf-8")
        return 1, "", ""

    report = pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity=_pull_request_lane(),
        scratch_root=tmp_path / "scratch",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="ci-cell-attribution",
        invocation_token="a" * 64,
        invoker=invoker,
        reference=reference,
    )
    verdict = _verdict(report)
    assert len(calls) == 2
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "runner_failed"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    assert report["runner_invocation_failure"] == {
        "arm": "candidate",
        "returncode": 1,
        "classification": "runner_failed",
        "failures": ["read_3x:failed"],
        "cell_failures": [
            "read_3x:scenario_exit:1",
            "read_3x:scenario_result_failure",
            "read_3x:failure:oracle_mismatch: read_3x: field rows mismatch",
            "read_3x:failure:response_failure",
        ],
    }
    serialized = json.dumps(report, sort_keys=True)
    assert "111.111" not in serialized
    assert "222.222" not in serialized
    assert "333.333" not in serialized
    assert "raw_ms" not in serialized
    assert "oracle:options_only" not in serialized
    assert pr.find_sanitization_problems(report) == []


def test_runner_failure_attribution_sanitizes_and_bounds_per_cell_entries(
    pr: types.ModuleType,
) -> None:
    secret_value = "synthetic-cell-secret-" + "c" * 24
    token_value = "ghp_" + "D" * 36
    huge_detail = "detail " * 400
    document = {
        "failures": ["read_3x:failed"],
        "cells": [
            "not-a-cell",
            {"cell": 123, "failures": ["ignored"]},
            {
                "cell": "baseline_1x",
                "failures": "not-a-list",
                "oracles": {"correctness": {"checks": {"not": "a-list"}}},
            },
            {
                "cell": "read_3x",
                "failures": [
                    r"scenario_exit:1 at C:\Users\runner\work\x",
                    f"password={secret_value}",
                    17,
                    None,
                ],
                "oracles": {
                    "correctness": {
                        "passed": False,
                        "checks": [
                            "not-a-check",
                            {"name": "failure:missing_passed", "detail": "ignored"},
                            {"name": 42, "passed": False},
                            {
                                "name": "failure:passed",
                                "passed": True,
                                "detail": "must-not-appear",
                            },
                            {
                                "name": "failure:oracle_mismatch",
                                "passed": False,
                                "detail": (
                                    f"mismatch /Users/runner/work/x token "
                                    f"{token_value} password={secret_value}"
                                ),
                            },
                            {
                                "name": "failure:huge_detail",
                                "passed": False,
                                "detail": huge_detail,
                            },
                            {"name": "failure:no_detail", "passed": False},
                        ],
                    }
                },
                "metrics": {"raw_ms": [987.654, 321.123]},
                "timings": {"shapes": {"read": {"raw_ms": [444.444]}}},
            },
            {
                "cell": "append",
                "failures": [],
                "oracles": {
                    "correctness": {
                        "passed": False,
                        "checks": [
                            {"name": f"failure:extra_{index}", "passed": False}
                            for index in range(10)
                        ],
                    }
                },
            },
        ],
    }
    failure = pr._runner_failure_attribution(
        arm="candidate",
        returncode=1,
        classification="runner_failed",
        result_document=document,
        runner_stdout="",
        runner_stderr="",
    )
    assert failure["arm"] == "candidate"
    assert failure["failures"] == ["read_3x:failed"]
    cell_failures = failure["cell_failures"]
    assert len(cell_failures) == pr.FAILURE_ATTRIBUTION_MAX_ENTRIES - 1
    assert all(
        len(item) <= pr.FAILURE_ATTRIBUTION_MAX_TEXT_CHARS for item in cell_failures
    )
    assert cell_failures[0] == "read_3x:scenario_exit:1 at <path>"
    assert cell_failures[1] == "read_3x:<redacted>"
    assert any(
        item.startswith("read_3x:failure:oracle_mismatch:") for item in cell_failures
    )
    huge = next(
        item for item in cell_failures if item.startswith("read_3x:failure:huge_detail")
    )
    assert huge.endswith("...")
    assert len(huge) <= pr.FAILURE_ATTRIBUTION_MAX_TEXT_CHARS
    assert "read_3x:failure:no_detail" in cell_failures
    assert "append:failure:extra_0" in cell_failures
    assert "append:failure:extra_1" in cell_failures
    assert "append:failure:extra_2" not in cell_failures
    serialized = json.dumps(failure, sort_keys=True)
    assert secret_value not in serialized
    assert token_value not in serialized
    assert "C:\\\\Users" not in serialized
    assert "C:/Users" not in serialized
    assert "/Users/runner" not in serialized
    assert "987.654" not in serialized
    assert "321.123" not in serialized
    assert "444.444" not in serialized
    assert "raw_ms" not in serialized
    assert "must-not-appear" not in serialized
    assert "failure:passed" not in serialized
    assert "failure:missing_passed" not in serialized
    assert pr._failure_summary_line({"runner_invocation_failure": failure}) is not None
    bare = pr._runner_failure_attribution(
        arm="base",
        returncode=2,
        classification="runner_unavailable",
        result_document={"failures": ["production_parity_refused"]},
        runner_stdout="",
        runner_stderr="",
    )
    assert "cell_failures" not in bare


def test_cli_run_gate_output_prints_sanitized_per_cell_failure_summary(
    pr: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret_value = "cell-gate-secret-" + "y" * 24
    token_value = "ghp_" + "B" * 36
    candidate_document = {
        "status": "failed",
        "exit_code": 1,
        "cleanup": {"passed": True, "failures": []},
        "failures": ["read_3x:failed"],
        "cells": [
            {
                "cell": "read_3x",
                "status": "failed",
                "failures": ["scenario_exit:1"],
                "oracles": {
                    "correctness": {
                        "passed": False,
                        "checks": [
                            {
                                "name": "failure:oracle_mismatch",
                                "passed": False,
                                "detail": (
                                    f"read_3x: mismatch at C:\\Users\\runner\\work\\x "
                                    f"password={secret_value} token {token_value}"
                                ),
                            }
                        ],
                    }
                },
            }
        ],
    }
    calls: list[int] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        calls.append(1)
        cli = list(argv)
        if len(calls) == 1:
            _write_run_for_argv(cli)
            return 0, "", ""
        output = Path(cli[cli.index("--output") + 1])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(candidate_document), encoding="utf-8")
        return 1, "", ""

    monkeypatch.setattr(pr, "_default_invoke_runner", invoker)
    output = tmp_path / "report.json"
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
        "ci-cell-gate",
        "--invocation-token",
        "a" * 64,
        "--runner-policy",
        "local",
        "--output",
        str(output),
    ])
    captured = capsys.readouterr()
    assert code == 1
    output_text = captured.out
    assert secret_value not in output_text
    assert token_value not in output_text
    assert "C:\\Users" not in output_text
    assert "/Users/runner" not in output_text
    lines = output_text.strip().splitlines()
    assert len(lines) == 2
    printed = json.loads(lines[0])
    cell_failures = printed["runner_invocation_failure"]["cell_failures"]
    assert "read_3x:scenario_exit:1" in cell_failures
    assert any(
        item.startswith("read_3x:failure:oracle_mismatch:") for item in cell_failures
    )
    assert "cell_failures=" in lines[1]
    assert "read_3x:scenario_exit:1" in lines[1]
    assert "read_3x:failure:oracle_mismatch" in lines[1]
    assert "password=" not in lines[1]
    report = json.loads(output.read_text(encoding="utf-8"))
    assert pr.find_sanitization_problems(report) == []


def test_default_invoke_runner_timeout_returns_sentinel(
    pr: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_run(*args: Any, **kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd="qualification_runner", timeout=1.0)

    monkeypatch.setattr(pr.subprocess, "run", fake_run)
    assert pr._default_invoke_runner(["python", "runner"], Path("."), 1.0) == (
        pr.RUNNER_TIMEOUT_RETURNCODE,
        "",
        "runner_timeout",
    )


def test_wall_budget_exhausted_is_typed_no_pass(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        calls.append(list(argv))
        return 0, "", ""

    clock = iter([0.0, 901.0])
    report = pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity=_pull_request_lane(),
        scratch_root=tmp_path / "scratch",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="ci-budget",
        invocation_token="a" * 64,
        invoker=invoker,
        monotonic=lambda: next(clock),
        reference=reference,
    )
    assert calls == []
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "wall_budget_exhausted"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    assert report["confirmation_rerun"]["reason"] == "wall_budget_exhausted"


def test_wall_budget_exhausted_after_base_preserves_cleanup_evidence(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        _write_run_for_argv(cli)
        return 0, "", ""

    clock = iter([0.0, 0.0, 0.0, 950.0])
    report = pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity=_pull_request_lane(),
        scratch_root=tmp_path / "scratch",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="ci-budget-mid",
        invocation_token="a" * 64,
        invoker=invoker,
        monotonic=lambda: next(clock),
        reference=reference,
    )
    assert len(calls) == 1
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "wall_budget_exhausted"
    assert report["exit_code"] == 1
    assert report["runner_invocation_failure"]["arm"] == "candidate"
    assert (
        report["runner_invocation_failure"]["classification"] == "wall_budget_exhausted"
    )
    assert report["cleanup"]["base_passed"] is True


def test_execute_comparison_validates_lane_identity_before_invocation(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        calls.append(list(argv))
        return 0, "", ""

    with pytest.raises(pr.UsageError):
        pr.execute_comparison(
            repo_root=_REPO_ROOT,
            candidate_sha=CANDIDATE,
            base_sha=BASE,
            workflow_sha=MERGE,
            lane_identity={"lane": "schedule", "base_sha": BASE},
            scratch_root=tmp_path / "scratch",
            origin_base=tmp_path / "origin-base",
            origin_candidate=tmp_path / "origin-candidate",
            run_key="ci-invalid",
            invocation_token="a" * 64,
            invoker=invoker,
            reference=reference,
        )
    assert calls == []


def test_report_records_normalized_lane_identity_for_manual_dispatch(
    pr: types.ModuleType,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0},
        reference_cell_overrides={"p95_full": 100.0},
        lane_identity={"lane": "manual_dispatch"},
    )
    assert report["revisions"]["lane_identity"] == {
        "lane": "manual_dispatch",
        "event_name": "workflow_dispatch",
    }
    default_report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0},
        reference_cell_overrides={"p95_full": 100.0},
    )
    assert default_report["revisions"]["lane_identity"] == {
        "lane": "manual_dispatch",
        "event_name": "workflow_dispatch",
    }


@pytest.mark.parametrize(
    (
        "lane_identity",
        "expected_lane",
        "expected_ref",
        "expected_present",
        "expected_absent",
    ),
    [
        (
            {"lane": "manual_dispatch"},
            "manual_dispatch",
            None,
            ("--lane", "--event-name", "--runner-policy"),
            ("--lane-ref", "--base-sha", "--head-sha", "--merge-sha"),
        ),
        (
            {
                "lane": "pull_request",
                "ref": "refs/pull/7/merge",
                "base_sha": BASE,
                "head_sha": CANDIDATE,
            },
            "pull_request",
            "refs/pull/7/merge",
            (
                "--lane",
                "--event-name",
                "--lane-ref",
                "--base-sha",
                "--head-sha",
                "--runner-policy",
            ),
            ("--merge-sha",),
        ),
        (
            {"lane": "schedule", "ref": "refs/heads/main"},
            "schedule",
            "refs/heads/main",
            ("--lane", "--event-name", "--lane-ref", "--runner-policy"),
            ("--base-sha", "--head-sha", "--merge-sha"),
        ),
        (
            {"lane": "release", "ref": "refs/tags/v1.0.0"},
            "release",
            "refs/tags/v1.0.0",
            ("--lane", "--event-name", "--lane-ref", "--runner-policy"),
            ("--base-sha", "--head-sha", "--merge-sha"),
        ),
    ],
)
def test_build_runner_argv_is_lane_specific_and_runner_valid(
    pr: types.ModuleType,
    runner: types.ModuleType,
    tmp_path: Path,
    lane_identity: dict[str, Any],
    expected_lane: str,
    expected_ref: str | None,
    expected_present: tuple[str, ...],
    expected_absent: tuple[str, ...],
) -> None:
    argv = pr.build_runner_argv(
        repo_root=tmp_path / "repo",
        revision_sha=CANDIDATE,
        output_path=tmp_path / "out.json",
        scratch_root=tmp_path / "scratch",
        origin=tmp_path / "origin",
        run_key="ci-lane",
        invocation_token="a" * 64,
        lane_identity=lane_identity,
        envelope=pr.BOUNDED_PR_ENVELOPE,
        workflow_sha=MERGE,
        runner_policy="local",
    )
    assert argv[argv.index("--runner-policy") + 1] == "local"
    assert argv[argv.index("--lane") + 1] == expected_lane
    for flag in expected_present:
        assert flag in argv
    for flag in expected_absent:
        assert flag not in argv
    if expected_ref is not None:
        assert argv[argv.index("--lane-ref") + 1] == expected_ref
    parsed = runner._build_parser().parse_args(argv[2:])
    identity = runner._validate_lane_identity(parsed)
    assert identity.lane == expected_lane
    assert identity.to_dict() == pr.normalize_lane_identity(lane_identity)
    with pytest.raises(pr.UsageError):
        pr.build_runner_argv(
            repo_root=tmp_path / "repo",
            revision_sha=CANDIDATE,
            output_path=tmp_path / "out.json",
            scratch_root=tmp_path / "scratch",
            origin=tmp_path / "origin",
            run_key="ci-lane",
            invocation_token="a" * 64,
            lane_identity=lane_identity,
            runner_policy="unknown-policy",
        )


def test_cli_run_forwards_lane_identity_policy_and_records_runner_identity(
    pr: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cases = [
        (
            ["--lane", "manual_dispatch"],
            {"lane": "manual_dispatch", "event_name": "workflow_dispatch"},
            ("--base-sha", "--head-sha", "--merge-sha", "--lane-ref"),
        ),
        (
            ["--lane", "schedule", "--lane-ref", "refs/heads/main"],
            {"lane": "schedule", "event_name": "schedule", "ref": "refs/heads/main"},
            ("--base-sha", "--head-sha", "--merge-sha"),
        ),
        (
            [
                "--lane",
                "release",
                "--lane-ref",
                "refs/tags/v1.0.0",
            ],
            {"lane": "release", "event_name": "release", "ref": "refs/tags/v1.0.0"},
            ("--base-sha", "--head-sha", "--merge-sha"),
        ),
        (
            [
                "--lane",
                "pull_request",
                "--lane-ref",
                "refs/pull/7/merge",
                "--merge-sha",
                MERGE,
            ],
            _pull_request_lane(),
            (),
        ),
    ]
    for index, (lane_args, expected_identity, forbidden) in enumerate(cases):
        calls: list[list[str]] = []
        monkeypatch.setattr(pr, "_default_invoke_runner", _write_result_invoker(calls))
        output = tmp_path / f"cli-run-{index}.json"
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
            str(tmp_path / f"scratch-{index}"),
            "--run-key",
            f"ci-cli-{index}",
            "--invocation-token",
            "a" * 64,
            "--runner-policy",
            "local",
            "--output",
            str(output),
            *lane_args,
        ])
        capsys.readouterr()
        assert code == 0
        assert len(calls) == 2
        for call in calls:
            assert call[call.index("--runner-policy") + 1] == "local"
            for flag in forbidden:
                assert flag not in call
        report = json.loads(output.read_text(encoding="utf-8"))
        assert report["revisions"]["lane_identity"] == expected_identity
        assert report["regression_verdict"]["status"] == "pass"
        assert (
            report["regression_verdict"]["reason_code"] == "within_regression_boundary"
        )
        fixed = report["comparisons"]["fixed_reference"]
        assert fixed["gating"] is False
        assert fixed["advisory_exception"]["reason_code"] == (
            "reference_comparison_not_permitted"
        )
    # Unknown runner policy is a usage error before any invocation.
    calls = []
    monkeypatch.setattr(pr, "_default_invoke_runner", _write_result_invoker(calls))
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
        str(tmp_path / "scratch-policy"),
        "--run-key",
        "ci-policy",
        "--invocation-token",
        "a" * 64,
        "--lane",
        "schedule",
        "--lane-ref",
        "refs/heads/main",
        "--runner-policy",
        "unknown",
    ])
    capsys.readouterr()
    assert code == 3
    assert calls == []


@pytest.mark.parametrize(
    "lane_args",
    [
        ["--lane", "schedule"],
        ["--lane", "release"],
        ["--lane", "schedule", "--lane-ref", "refs/heads/main", "--merge-sha", MERGE],
        ["--lane", "pull_request"],
        ["--lane", "unknown"],
    ],
)
def test_cli_run_rejects_invalid_lane_identity_before_invocation(
    pr: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    lane_args: list[str],
) -> None:
    called: list[Any] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        called.append(list(argv))
        return 0, "", ""

    monkeypatch.setattr(pr, "_default_invoke_runner", invoker)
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
        "ci-invalid-lane",
        "--invocation-token",
        "a" * 64,
        *lane_args,
    ])
    capsys.readouterr()
    assert code == 3
    assert called == []


# --- Routing union, document validation and reference parity ----------------


@pytest.mark.parametrize(
    "path",
    [
        "src/mkobi/services/ingestion_batch_service.py",
        "src/mkobi/services/file_processing.py",
        "src/mkobi/db/repositories/ingestion_batch_repo.py",
        "src/mkobi/workers/tasks.py",
    ],
)
def test_full_envelope_ingestion_paths_select_all_cells(
    pr: types.ModuleType, path: str
) -> None:
    result = pr.route_impact(
        base_sha=BASE,
        candidate_sha=CANDIDATE,
        changed_paths=[path],
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
    )
    assert result.decision is pr.RouteDecision.RUNTIME_REQUIRED
    assert result.reason_code == "performance_relevant_change"
    assert result.scenarios == ALL_CELLS
    assert any(
        reason.path_class == "ingestion-publication-path" for reason in result.reasons
    )


def test_full_envelope_service_union_includes_broad_backend_class(
    pr: types.ModuleType,
) -> None:
    result = pr.route_impact(
        base_sha=BASE,
        candidate_sha=CANDIDATE,
        changed_paths=["src/mkobi/services/dashboard_query_service.py"],
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
    )
    assert result.decision is pr.RouteDecision.RUNTIME_REQUIRED
    assert result.scenarios == ALL_CELLS
    classes = {reason.path_class for reason in result.reasons}
    assert classes == {"query-read-path", "backend-runtime"}


def test_routing_document_validation_fails_closed_on_empty_or_partial_scenarios(
    pr: types.ModuleType,
) -> None:
    envelope = pr.BOUNDED_PR_ENVELOPE
    valid = pr.route_impact(
        base_sha=BASE,
        candidate_sha=CANDIDATE,
        changed_paths=["src/mkobi/app.py"],
        envelope=envelope,
    ).to_dict()
    assert valid["scenarios"] == ["baseline_1x", "read_3x"]
    empty = pr.validate_routing_document({**valid, "scenarios": []}, envelope=envelope)
    assert empty.decision is pr.RouteDecision.INVALID_ROUTING
    assert empty.gate_passed is False
    for code in (
        "missing_scope_escalated",
        "empty_scope_escalated",
        "unmapped_or_cross_cutting",
        "unresolvable_path",
    ):
        partial = {**valid, "reason_code": code, "scenarios": ["baseline_1x"]}
        result = pr.validate_routing_document(partial, envelope=envelope)
        assert result.decision is pr.RouteDecision.INVALID_ROUTING
        assert result.gate_passed is False
    escalated = {
        **valid,
        "reason_code": "unmapped_or_cross_cutting",
        "scenarios": ["baseline_1x", "read_3x"],
    }
    accepted = pr.validate_routing_document(escalated, envelope=envelope)
    assert accepted.decision is pr.RouteDecision.RUNTIME_REQUIRED
    subset = pr.validate_routing_document(
        {**valid, "scenarios": ["baseline_1x"]}, envelope=envelope
    )
    assert subset.decision is pr.RouteDecision.RUNTIME_REQUIRED
    full_envelope = pr.APPROVED_FIRST_STAGE_ENVELOPE
    full_valid = pr.route_impact(
        base_sha=BASE,
        candidate_sha=CANDIDATE,
        changed_paths=["unknown/path.txt"],
        envelope=full_envelope,
    ).to_dict()
    assert full_valid["scenarios"] == list(ALL_CELLS)
    accepted_full = pr.validate_routing_document(full_valid, envelope=full_envelope)
    assert accepted_full.decision is pr.RouteDecision.RUNTIME_REQUIRED
    partial_full = {
        **full_valid,
        "reason_code": "empty_scope_escalated",
        "scenarios": ["fresh"],
    }
    assert (
        pr.validate_routing_document(partial_full, envelope=full_envelope).decision
        is pr.RouteDecision.INVALID_ROUTING
    )
    assert (
        pr.validate_routing_document(
            {**full_valid, "scenarios": []}, envelope=full_envelope
        ).decision
        is pr.RouteDecision.INVALID_ROUTING
    )


def test_routing_invalid_changed_paths_shape_fails_closed(
    pr: types.ModuleType,
) -> None:
    for bad in ("src/mkobi/app.py", 123, {"path": "src/mkobi/app.py"}):
        result = pr.route_impact(
            base_sha=BASE, candidate_sha=CANDIDATE, changed_paths=bad
        )
        assert result.decision is pr.RouteDecision.INVALID_ROUTING
        assert result.reason_code == "invalid_changed_paths_shape"
        assert result.gate_passed is False
        assert result.scenarios == ()


def test_routing_allowlist_is_disjoint_from_performance_classes(
    pr: types.ModuleType,
) -> None:
    for entry in pr.NON_IMPACT_ALLOWLIST:
        for value in entry.values:
            for class_name, prefixes, _scenarios in pr._PERFORMANCE_CLASSES:
                if entry.match == "prefix":
                    for prefix in prefixes:
                        assert not value.startswith(prefix), (entry, value, class_name)
                        assert not prefix.startswith(value), (entry, value, class_name)
                else:
                    sample = f"sample{value}"
                    for prefix in prefixes:
                        assert not (sample == prefix or sample.startswith(prefix)), (
                            entry,
                            value,
                            class_name,
                        )


def test_reference_comparison_applies_same_correctness_and_cleanup_checks(
    pr: types.ModuleType,
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    document = reference.document
    assert isinstance(document, dict)
    document["measured_reference"]["cells"]["baseline_1x"]["oracles"]["cleanup"][
        "passed"
    ] = False
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0},
        reference=reference,
    )
    verdict = _verdict(report)
    assert verdict["status"] == "invalid_reference"
    assert report["exit_code"] == 1
    fixed_cell = report["comparisons"]["fixed_reference"]["cells"]["baseline_1x"]
    assert fixed_cell["verdict"] == "fail"
    failure_codes = {item["code"] for item in fixed_cell["failures"]}
    assert "reference_correctness_or_cleanup_failed" in failure_codes
    assert "reference_cleanup_failed" in failure_codes


# --- Bounded fixed-reference gating exception (task 528) ---------------------
#
# Product Owner bounded exception (2026-12-21, po-decisions-4): while the
# protected reference does not permit comparison (the initial/noise-rejected
# 510 reference with ``comparison_permitted: false``), the fixed-reference
# comparison is still evaluated and recorded ``inconclusive`` but is advisory
# and non-gating. The overall verdict is driven by the matched base/candidate
# comparison and the deterministic guards; all active checks stay enabled, and
# automatic re-entry restores gating once the reseeded reference records
# ``comparison_permitted: true`` with no code toggle.


def _initial_reference(pr: types.ModuleType) -> Any:
    reference = pr.load_protected_reference(_REPO_ROOT)
    assert reference.verified is True
    assert reference.comparison_permitted is False
    return reference


def test_bounded_exception_initial_reference_clean_matched_run_passes_advisory(
    pr: types.ModuleType,
) -> None:
    """(a) Initial reference plus a clean matched run passes with advisory record."""
    reference = _initial_reference(pr)
    report = _evaluate_pair(
        pr,
        reference=reference,
        base_kwargs={"p95_full": 100.0, "p95_options": 40.0},
        candidate_kwargs={"p95_full": 105.0, "p95_options": 42.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "pass"
    assert verdict["gate_passed"] is True
    assert verdict["reason_code"] == "within_regression_boundary"
    assert report["exit_code"] == 0
    assert "advisory" in verdict["reason"]
    assert "reference_comparison_not_permitted" in verdict["reason"]
    assert report["comparisons"]["matched_base"]["verdict"] == "pass"
    fixed = report["comparisons"]["fixed_reference"]
    assert fixed["verdict"] == "inconclusive"
    assert fixed["reason_code"] == "reference_comparison_not_permitted"
    assert fixed["reference_comparison_permitted"] is False
    assert fixed["gating"] is False
    advisory = fixed["advisory_exception"]
    assert advisory["status"] == "advisory"
    assert advisory["reason_code"] == "reference_comparison_not_permitted"
    assert advisory["gating"] is False
    assert advisory["owner"] == "tech-lead"
    assert advisory["authorization_authority"] == "product-owner"
    assert isinstance(advisory["reason"], str) and advisory["reason"]
    assert "independently reviewed reseed" in advisory["reentry_condition"]
    assert "comparison_permitted true" in advisory["reentry_condition"]
    assert "no code toggle" in advisory["reentry_condition"]
    assert pr.find_sanitization_problems(report) == []


def test_bounded_exception_initial_reference_matched_regression_still_fails(
    pr: types.ModuleType,
) -> None:
    """(b) Initial reference plus a matched-base regression still fails."""
    reference = _initial_reference(pr)
    report = _evaluate_pair(
        pr,
        reference=reference,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 130.0},
    )
    verdict = _verdict(report)
    assert report["comparisons"]["matched_base"]["verdict"] == "regression"
    assert verdict["status"] == "regression"
    assert verdict["reason_code"] == "regression_boundary_exceeded"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    assert "matched_base" in verdict["reason"]
    fixed = report["comparisons"]["fixed_reference"]
    assert fixed["gating"] is False
    assert fixed["verdict"] == "inconclusive"
    assert pr.find_sanitization_problems(report) == []


def test_bounded_exception_initial_reference_matched_inconclusive_is_no_pass(
    pr: types.ModuleType,
) -> None:
    """(c) Initial reference plus matched inconclusive/missing/noise-rejected is no-pass."""
    reference = _initial_reference(pr)
    insufficient = _evaluate_pair(
        pr,
        reference=reference,
        base_kwargs={"p95_full": 100.0, "n": 10},
        candidate_kwargs={"p95_full": 100.0, "n": 10},
    )
    insufficient_verdict = _verdict(insufficient)
    assert insufficient_verdict["status"] == "inconclusive"
    assert insufficient_verdict["reason_code"] == "insufficient_samples"
    assert insufficient_verdict["gate_passed"] is False
    assert insufficient["exit_code"] == 2
    assert insufficient["comparisons"]["matched_base"]["verdict"] == "inconclusive"
    noisy = _evaluate_pair(
        pr,
        reference=reference,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={
            "p95_full": 100.0,
            "noise_status": "rejected",
            "noise_rejected": True,
            "aa_drift": 0.155,
        },
    )
    noisy_verdict = _verdict(noisy)
    assert noisy_verdict["status"] == "inconclusive"
    assert noisy_verdict["reason_code"] == "noise_rejected"
    assert noisy_verdict["gate_passed"] is False
    assert noisy["exit_code"] == 2
    missing = _evaluate_pair(
        pr,
        reference=reference,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0, "omit_sql": ("tup_fetched",)},
    )
    missing_verdict = _verdict(missing)
    assert missing_verdict["status"] == "fail"
    assert missing_verdict["reason_code"] == "missing_required_measurement"
    assert missing_verdict["gate_passed"] is False
    assert missing["exit_code"] == 1
    for report in (insufficient, noisy, missing):
        assert report["comparisons"]["fixed_reference"]["gating"] is False
        assert (
            report["comparisons"]["fixed_reference"]["advisory_exception"]["gating"]
            is False
        )
        assert report["exit_code"] != 0
        assert pr.find_sanitization_problems(report) == []


def test_bounded_exception_permitted_reseeded_reference_restores_gating_regression(
    pr: types.ModuleType,
) -> None:
    """(d) A permitted (reseeded) reference restores gating: reference regression fails."""
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 125.0},
        candidate_kwargs={"p95_full": 126.0},
        reference_cell_overrides={"p95_full": 110.0},
        reference_permitted=True,
    )
    verdict = _verdict(report)
    fixed = report["comparisons"]["fixed_reference"]
    assert fixed["gating"] is True
    assert fixed.get("advisory_exception") is None
    assert fixed["verdict"] == "regression"
    assert fixed["reason_code"] == "regression_boundary_exceeded"
    assert report["comparisons"]["matched_base"]["verdict"] == "pass"
    assert verdict["status"] == "regression"
    assert verdict["reason_code"] == "regression_boundary_exceeded"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    assert "fixed_reference" in verdict["reason"]
    assert "advisory" not in verdict["reason"]
    assert pr.find_sanitization_problems(report) == []


def test_bounded_exception_permitted_reference_inconclusive_is_no_pass(
    pr: types.ModuleType,
) -> None:
    """(e) A permitted reference with a fixed-reference inconclusive cell is no-pass."""
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0},
        reference_cell_overrides={
            "p95_full": 100.0,
            "noise_status": "rejected",
            "noise_rejected": True,
        },
        reference_permitted=True,
    )
    verdict = _verdict(report)
    fixed = report["comparisons"]["fixed_reference"]
    assert fixed["gating"] is True
    assert fixed.get("advisory_exception") is None
    assert fixed["verdict"] == "inconclusive"
    assert fixed["reason_code"] == "reference_cell_noise_rejected"
    assert report["comparisons"]["matched_base"]["verdict"] == "pass"
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] == "reference_cell_noise_rejected"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 2
    assert pr.find_sanitization_problems(report) == []


def test_bounded_exception_does_not_change_invalid_reference_correctness_cleanup(
    pr: types.ModuleType,
) -> None:
    """(f) Invalid-reference, correctness and cleanup failures stay unchanged."""
    broken = pr.ProtectedReference(
        identity=None,
        identity_problems=(pr.ReferenceIdentityProblem("reference_missing", "absent"),),
        document=None,
    )
    invalid_report = pr.evaluate_comparison(
        candidate_run=None,
        base_run=None,
        reference=broken,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
    )
    assert _verdict(invalid_report)["status"] == "invalid_reference"
    assert _verdict(invalid_report)["reason_code"] == "invalid_reference"
    assert invalid_report["exit_code"] == 1

    reference = _initial_reference(pr)
    correctness = _evaluate_pair(
        pr,
        reference=reference,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 50.0, "correctness": False},
    )
    assert _verdict(correctness)["status"] == "fail"
    assert _verdict(correctness)["reason_code"] == "correctness_failed"
    assert correctness["exit_code"] == 1

    cleanup = _evaluate_pair(
        pr,
        reference=reference,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0, "cleanup": False},
    )
    assert _verdict(cleanup)["status"] == "fail"
    assert _verdict(cleanup)["reason_code"] == "cleanup_failed"
    assert cleanup["exit_code"] == 1


def test_bounded_exception_keeps_every_active_matched_check_enabled(
    pr: types.ModuleType,
) -> None:
    """No active matched check is disabled, weakened or made advisory by the exception."""
    reference = _initial_reference(pr)
    at_boundary = _evaluate_pair(
        pr,
        reference=reference,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 110.0},
    )
    assert _verdict(at_boundary)["status"] == "pass"
    over_boundary = _evaluate_pair(
        pr,
        reference=reference,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 110.001},
    )
    over_verdict = _verdict(over_boundary)
    assert over_verdict["status"] == "regression"
    assert over_verdict["gate_passed"] is False
    assert over_boundary["exit_code"] == 1
    sql_regression = _evaluate_pair(
        pr,
        reference=reference,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0, "sql_scale": 1.50},
    )
    assert _verdict(sql_regression)["status"] == "regression"
    assert sql_regression["comparisons"]["matched_base"]["verdict"] == "regression"
    bound = _evaluate_pair(
        pr,
        reference=reference,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0, "scratch": 4 * 1024**3},
    )
    assert _verdict(bound)["status"] == "fail"
    assert _verdict(bound)["reason_code"] == "resource_bound_exceeded"
    assert bound["exit_code"] == 1
    noise = _evaluate_pair(
        pr,
        reference=reference,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={
            "p95_full": 100.0,
            "noise_status": "rejected",
            "noise_rejected": True,
            "aa_drift": 0.155,
        },
    )
    assert _verdict(noise)["status"] == "inconclusive"
    assert noise["exit_code"] == 2
    missing = _evaluate_pair(
        pr,
        reference=reference,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0, "omit_sql": ("tup_fetched",)},
    )
    assert _verdict(missing)["status"] == "fail"
    assert _verdict(missing)["reason_code"] == "missing_required_measurement"
    assert missing["exit_code"] == 1
    for report in (
        at_boundary,
        over_boundary,
        sql_regression,
        bound,
        noise,
        missing,
    ):
        fixed = report["comparisons"]["fixed_reference"]
        assert fixed["gating"] is False
        assert fixed["advisory_exception"]["gating"] is False
        assert pr.find_sanitization_problems(report) == []


# --- PR-lane evidence calibration (task 529; PO decision 2026-12-22, PERF-R19) ---
#
# Three bounded calibrations from hosted evidence (run 50866171266 attempt 2):
# (1) CPU-percent counters require BOTH the +10% relative boundary AND an
#     absolute increase > 5.0 percentage points; every other counter keeps the
#     relative-only boundary;
# (2) the shape regression verdict is median-gated, with p95 reported and the
#     absolute dia_200ms_p95 target verdict unchanged and separate;
# (3) the noise threshold is envelope-aware: 10% on pr_bounded, 5% on every
#     other envelope and for the reference/qualification rule.
# All active checks stay enabled.


def _counter_entry(
    report: dict[str, Any],
    metric: str,
    *,
    section: str = "matched_base",
    cell: str = "baseline_1x",
) -> dict[str, Any]:
    entries = report["comparisons"][section]["cells"][cell]["counters"]
    return next(entry for entry in entries if entry["metric"] == metric)


def test_cpu_percent_noise_below_absolute_floor_does_not_regress(
    pr: types.ModuleType,
) -> None:
    # Observed baseline_1x noise: 2.68% -> 3.13% (+0.45 pp, +16.79%) did not
    # exceed the calibrated boundary and must not trip the verdict.
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "cpu": 2.68},
        candidate_kwargs={"p95_full": 100.0, "cpu": 3.13},
        reference_cell_overrides={"p95_full": 100.0, "cpu": 2.68},
    )
    assert _verdict(report)["status"] == "pass"
    assert _verdict(report)["gate_passed"] is True
    assert report["exit_code"] == 0
    entry = _counter_entry(report, "resource_peaks.app.peak_cpu_percent")
    assert entry["unit"] == "percent"
    assert entry["base"] == 2.68
    assert entry["candidate"] == 3.13
    assert entry["delta"] == 0.45
    assert entry["relative_delta_fraction"] == pytest.approx(0.16791, abs=1e-4)
    assert entry["relative_boundary_exceeded"] is True
    assert entry["absolute_floor_percentage_points"] == 5.0
    assert entry["absolute_floor_exceeded"] is False
    assert entry["regression_boundary_exceeded"] is False
    assert "absolute increase > 5.0 percentage points" in entry["boundary_rule"]
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert cell["verdict"] == "pass"
    assert "regression_boundary_exceeded" not in cell["reason_codes"]

    # Observed read_3x redis: 4.33 -> 6.45 (+2.12 pp, +49%) also does not exceed
    # because the absolute floor is unmet.
    redis_report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "cpu": 4.33},
        candidate_kwargs={"p95_full": 100.0, "cpu": 6.45},
        reference_cell_overrides={"p95_full": 100.0, "cpu": 4.33},
    )
    assert _verdict(redis_report)["status"] == "pass"
    redis_entry = _counter_entry(redis_report, "resource_peaks.redis.peak_cpu_percent")
    assert redis_entry["delta"] == 2.12
    assert redis_entry["relative_delta_fraction"] == pytest.approx(0.48961, abs=1e-4)
    assert redis_entry["relative_boundary_exceeded"] is True
    assert redis_entry["absolute_floor_exceeded"] is False
    assert redis_entry["regression_boundary_exceeded"] is False

    # Improvements (decreases) are never flagged.
    improvement = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "cpu": 20.0},
        candidate_kwargs={"p95_full": 100.0, "cpu": 10.0},
        reference_cell_overrides={"p95_full": 100.0, "cpu": 20.0},
    )
    assert _verdict(improvement)["status"] == "pass"
    improved = _counter_entry(improvement, "resource_peaks.app.peak_cpu_percent")
    assert improved["direction"] == "decrease"
    assert improved["regression_boundary_exceeded"] is False


def test_cpu_percent_requires_both_boundaries_to_regress(
    pr: types.ModuleType,
) -> None:
    # Observed read_3x app: 18.88 -> 23.91 (+5.03 pp, +26.6%) DOES exceed.
    app_report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "cpu": 18.88},
        candidate_kwargs={"p95_full": 100.0, "cpu": 23.91},
        reference_cell_overrides={"p95_full": 100.0, "cpu": 18.88},
    )
    assert _verdict(app_report)["status"] == "regression"
    assert app_report["exit_code"] == 1
    app_entry = _counter_entry(app_report, "resource_peaks.app.peak_cpu_percent")
    assert app_entry["delta"] == 5.03
    assert app_entry["relative_boundary_exceeded"] is True
    assert app_entry["absolute_floor_exceeded"] is True
    assert app_entry["regression_boundary_exceeded"] is True
    assert app_report["comparisons"]["matched_base"]["verdict"] == "regression"

    # Observed read_3x db: 36.67 -> 42.2 (+5.53 pp, +15.1%) DOES exceed.
    db_report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "cpu": 36.67},
        candidate_kwargs={"p95_full": 100.0, "cpu": 42.2},
        reference_cell_overrides={"p95_full": 100.0, "cpu": 36.67},
    )
    assert _verdict(db_report)["status"] == "regression"
    db_entry = _counter_entry(db_report, "resource_peaks.db.peak_cpu_percent")
    assert db_entry["delta"] == 5.53
    assert db_entry["relative_boundary_exceeded"] is True
    assert db_entry["absolute_floor_exceeded"] is True
    assert db_entry["regression_boundary_exceeded"] is True

    # Exactly +10% relative does not exceed the strictly-greater relative rule,
    # even with a large absolute increase.
    at_relative = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "cpu": 100.0},
        candidate_kwargs={"p95_full": 100.0, "cpu": 110.0},
        reference_cell_overrides={"p95_full": 100.0, "cpu": 100.0},
    )
    assert _verdict(at_relative)["status"] == "pass"
    at_relative_entry = _counter_entry(
        at_relative, "resource_peaks.app.peak_cpu_percent"
    )
    assert at_relative_entry["relative_boundary_exceeded"] is False
    assert at_relative_entry["absolute_floor_exceeded"] is True
    assert at_relative_entry["regression_boundary_exceeded"] is False

    # Exactly +5.0 percentage points does not exceed the strictly-greater floor.
    at_floor = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "cpu": 10.0},
        candidate_kwargs={"p95_full": 100.0, "cpu": 15.0},
        reference_cell_overrides={"p95_full": 100.0, "cpu": 10.0},
    )
    assert _verdict(at_floor)["status"] == "pass"
    at_floor_entry = _counter_entry(at_floor, "resource_peaks.app.peak_cpu_percent")
    assert at_floor_entry["relative_boundary_exceeded"] is True
    assert at_floor_entry["absolute_floor_exceeded"] is False
    assert at_floor_entry["regression_boundary_exceeded"] is False

    over_floor = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "cpu": 10.0},
        candidate_kwargs={"p95_full": 100.0, "cpu": 15.001},
        reference_cell_overrides={"p95_full": 100.0, "cpu": 10.0},
    )
    assert _verdict(over_floor)["status"] == "regression"
    over_floor_entry = _counter_entry(over_floor, "resource_peaks.app.peak_cpu_percent")
    assert over_floor_entry["absolute_floor_exceeded"] is True
    assert over_floor_entry["regression_boundary_exceeded"] is True


def test_non_percent_counters_keep_relative_only_boundary(
    pr: types.ModuleType,
) -> None:
    # Storage/database bytes, SQL counts and queue depth keep the relative-only
    # boundary; memory MiB additionally requires the 32 MiB absolute floor
    # (PERF-R20). 100 -> 140 MiB (+40 MiB, +40%) exceeds both conditions.
    report = _evaluate_pair(
        pr,
        base_kwargs={
            "p95_full": 100.0,
            "mem_mib": 100.0,
            "scratch": 100,
            "queue_depth": 1,
            "database_bytes": 1000,
        },
        candidate_kwargs={
            "p95_full": 100.0,
            "mem_mib": 140.0,
            "scratch": 130,
            "queue_depth": 2,
            "database_bytes": 1300,
            "sql_scale": 1.2,
        },
        reference_cell_overrides={"p95_full": 100.0, "mem_mib": 100.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "regression"
    assert report["exit_code"] == 1
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    exceeded = {
        entry["metric"]: entry
        for entry in cell["counters"]
        if entry.get("regression_boundary_exceeded") is True
    }
    for metric in (
        "storage.peak_owned_scratch_bytes",
        "database_bytes",
        "queue.max_depth",
        "sql.pg_delta.tup_fetched",
    ):
        assert metric in exceeded
        entry = exceeded[metric]
        assert entry["unit"] != "percent"
        assert "boundary_rule" not in entry
        assert "absolute_floor_percentage_points" not in entry
        assert "absolute_floor_mib" not in entry
        assert "absolute_floor_exceeded" not in entry
    memory = exceeded["resource_peaks.app.peak_memory_mib"]
    assert memory["unit"] == "MiB"
    assert memory["delta"] == 40.0
    assert memory["relative_delta_fraction"] == pytest.approx(0.4, abs=1e-6)
    assert "absolute increase > 32.0 MiB" in memory["boundary_rule"]
    assert memory["relative_boundary_exceeded"] is True
    assert memory["absolute_floor_mib"] == 32.0
    assert memory["absolute_floor_exceeded"] is True
    assert memory["regression_boundary_exceeded"] is True


def test_memory_mib_counters_require_relative_and_absolute_32_mib_floor(
    pr: types.ModuleType,
) -> None:
    # Observed read_3x noise: 4.4 -> 5.5 MiB (+1.1 MiB, +25%) does not exceed.
    observed = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "mem_mib": 4.4},
        candidate_kwargs={"p95_full": 100.0, "mem_mib": 5.5},
        reference_cell_overrides={"p95_full": 100.0, "mem_mib": 4.4},
    )
    assert _verdict(observed)["status"] == "pass"
    assert observed["exit_code"] == 0
    entry = _counter_entry(observed, "resource_peaks.app.peak_memory_mib")
    assert entry["unit"] == "MiB"
    assert entry["base"] == 4.4
    assert entry["candidate"] == 5.5
    assert entry["delta"] == 1.1
    assert entry["relative_delta_fraction"] == pytest.approx(0.25, abs=1e-6)
    assert entry["boundary_rule"] == (
        "relative > +10% AND absolute increase > 32.0 MiB"
    )
    assert entry["relative_boundary_exceeded"] is True
    assert entry["absolute_floor_mib"] == 32.0
    assert entry["absolute_floor_exceeded"] is False
    assert entry["regression_boundary_exceeded"] is False
    cell = observed["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert cell["verdict"] == "pass"
    assert "regression_boundary_exceeded" not in cell["reason_codes"]

    # 100 -> 140 MiB (+40 MiB, +40%) exceeds both conditions.
    regressed = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "mem_mib": 100.0},
        candidate_kwargs={"p95_full": 100.0, "mem_mib": 140.0},
        reference_cell_overrides={"p95_full": 100.0, "mem_mib": 100.0},
    )
    assert _verdict(regressed)["status"] == "regression"
    assert regressed["exit_code"] == 1
    regressed_entry = _counter_entry(regressed, "resource_peaks.app.peak_memory_mib")
    assert regressed_entry["delta"] == 40.0
    assert regressed_entry["relative_boundary_exceeded"] is True
    assert regressed_entry["absolute_floor_exceeded"] is True
    assert regressed_entry["regression_boundary_exceeded"] is True

    # Exactly +32.0 MiB stays within the boundary (strictly greater required).
    at_floor = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "mem_mib": 100.0},
        candidate_kwargs={"p95_full": 100.0, "mem_mib": 132.0},
        reference_cell_overrides={"p95_full": 100.0, "mem_mib": 100.0},
    )
    assert _verdict(at_floor)["status"] == "pass"
    at_floor_entry = _counter_entry(at_floor, "resource_peaks.app.peak_memory_mib")
    assert at_floor_entry["delta"] == 32.0
    assert at_floor_entry["relative_boundary_exceeded"] is True
    assert at_floor_entry["absolute_floor_exceeded"] is False
    assert at_floor_entry["regression_boundary_exceeded"] is False

    over_floor = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "mem_mib": 100.0},
        candidate_kwargs={"p95_full": 100.0, "mem_mib": 132.001},
        reference_cell_overrides={"p95_full": 100.0, "mem_mib": 100.0},
    )
    assert _verdict(over_floor)["status"] == "regression"
    over_floor_entry = _counter_entry(over_floor, "resource_peaks.app.peak_memory_mib")
    assert over_floor_entry["absolute_floor_exceeded"] is True
    assert over_floor_entry["regression_boundary_exceeded"] is True

    # Exactly +10% relative stays within the boundary even with a large
    # absolute increase.
    at_relative = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "mem_mib": 1000.0},
        candidate_kwargs={"p95_full": 100.0, "mem_mib": 1100.0},
        reference_cell_overrides={"p95_full": 100.0, "mem_mib": 1000.0},
    )
    assert _verdict(at_relative)["status"] == "pass"
    at_relative_entry = _counter_entry(
        at_relative, "resource_peaks.app.peak_memory_mib"
    )
    assert at_relative_entry["relative_boundary_exceeded"] is False
    assert at_relative_entry["absolute_floor_exceeded"] is True
    assert at_relative_entry["regression_boundary_exceeded"] is False

    # A missing required memory counter remains fail-closed missing evidence.
    base_cells = {
        name: _make_cell(name, p95_full=100.0) for name in ("baseline_1x", "read_3x")
    }
    candidate_cells = {
        name: _make_cell(name, p95_full=100.0) for name in ("baseline_1x", "read_3x")
    }
    candidate_cells["baseline_1x"]["resource"]["services"]["app"].pop("peak_memory_mib")
    missing = _evaluate_cell_pair(pr, base_cells, candidate_cells)
    assert _verdict(missing)["status"] == "fail"
    assert _verdict(missing)["reason_code"] == "missing_required_measurement"
    missing_cell = missing["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    missing_metric = next(
        item
        for item in missing_cell["missing_measurements"]
        if item["metric"] == "resource_peaks.app.peak_memory_mib"
    )
    assert missing_metric["required"] is True


def test_shape_regression_verdict_is_median_gated_with_p95_reported(
    pr: types.ModuleType,
) -> None:
    base_cells = {
        name: _make_cell(name, p95_full=100.0) for name in ("baseline_1x", "read_3x")
    }
    candidate_cells = {
        name: _make_cell(name, p95_full=100.0) for name in ("baseline_1x", "read_3x")
    }
    # Observed read_3x options pattern: p95 +13.3% but median +1.1% at n=30.
    for cell in candidate_cells.values():
        _set_shape_timing(cell, "full_dashboard", p95=113.3, median=80.88)
    report = _evaluate_cell_pair(pr, base_cells, candidate_cells)
    assert _verdict(report)["status"] == "pass"
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    full = next(entry for entry in cell["shapes"] if entry["shape"] == "full_dashboard")
    assert full["p95_valid"] is True
    assert full["p95_delta"]["relative_delta_fraction"] == pytest.approx(
        0.133, abs=1e-6
    )
    assert full["p95_regression"] is True
    assert full["median_delta"]["relative_delta_fraction"] == pytest.approx(
        0.011, abs=1e-6
    )
    assert full["median_regression"] is False
    assert cell["verdict"] == "pass"
    assert "regression_boundary_exceeded" not in cell["reason_codes"]


def test_shape_median_above_boundary_regresses_with_p95_within(
    pr: types.ModuleType,
) -> None:
    base_cells = {
        name: _make_cell(name, p95_full=100.0) for name in ("baseline_1x", "read_3x")
    }
    # Exactly +10% on the median passes the strictly-greater boundary.
    at_boundary_cells = {
        name: _make_cell(name, p95_full=100.0) for name in ("baseline_1x", "read_3x")
    }
    for cell in at_boundary_cells.values():
        _set_shape_timing(cell, "full_dashboard", p95=101.0, median=88.0)
    at_boundary = _evaluate_cell_pair(pr, base_cells, at_boundary_cells)
    assert _verdict(at_boundary)["status"] == "pass"
    at_cell = at_boundary["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    at_full = next(
        entry for entry in at_cell["shapes"] if entry["shape"] == "full_dashboard"
    )
    assert at_full["median_delta"]["relative_delta_fraction"] == 0.1
    assert at_full["median_regression"] is False
    assert at_full["p95_regression"] is False

    # Median > +10% (p95 within) is a regression driven by the median.
    over_cells = {
        name: _make_cell(name, p95_full=100.0) for name in ("baseline_1x", "read_3x")
    }
    for cell in over_cells.values():
        _set_shape_timing(cell, "full_dashboard", p95=101.0, median=88.001)
    over = _evaluate_cell_pair(pr, base_cells, over_cells)
    assert _verdict(over)["status"] == "regression"
    assert over["exit_code"] == 1
    over_cell = over["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    over_full = next(
        entry for entry in over_cell["shapes"] if entry["shape"] == "full_dashboard"
    )
    assert over_full["median_regression"] is True
    assert over_full["p95_delta"]["relative_delta_fraction"] == pytest.approx(
        0.01, abs=1e-6
    )
    assert over_full["p95_regression"] is False
    assert over_cell["verdict"] == "regression"


def test_absolute_target_verdict_still_comes_from_p95_under_median_gating(
    pr: types.ModuleType,
) -> None:
    base_cells = {
        name: _make_cell(name, p95_full=100.0, p95_options=40.0)
        for name in ("baseline_1x", "read_3x")
    }
    candidate_cells = {
        name: _make_cell(name, p95_full=100.0, p95_options=40.0)
        for name in ("baseline_1x", "read_3x")
    }
    for cell in candidate_cells.values():
        # Options p95 rises to 250 ms (target miss) while the median stays
        # within the +10% boundary (36.0 ms, unchanged).
        _set_shape_timing(cell, "options_only", p95=250.0, median=36.0)
    report = _evaluate_cell_pair(pr, base_cells, candidate_cells)
    verdict = _verdict(report)
    assert verdict["status"] == "pass"
    assert verdict["gate_passed"] is True
    target = report["target_verdict"]["dia_200ms_p95"]
    assert target["status"] == "miss"
    assert target["observed_p95_ms"] == 250.0
    assert target["target_ms"] == 200.0
    assert report["target_verdict"]["affects_gate"] is False
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    options = next(
        entry for entry in cell["shapes"] if entry["shape"] == "options_only"
    )
    assert options["median_regression"] is False
    assert options["p95_regression"] is True
    assert options["p95_valid"] is True


# --- Task 543: per-read absolute target visibility -------------------------


@pytest.mark.parametrize(
    (
        "baseline_options",
        "read_options",
        "expected_status",
        "expected_source",
        "expected_missed",
    ),
    [
        (40.0, 40.0, "met", "baseline_1x", []),
        (250.0, 250.0, "miss", "baseline_1x", ["baseline_1x", "read_3x"]),
        (40.0, 250.0, "miss", "read_3x", ["read_3x"]),
        (250.0, 40.0, "miss", "baseline_1x", ["baseline_1x"]),
    ],
)
def test_each_selected_read_target_is_reported_independently_of_order(
    pr: types.ModuleType,
    baseline_options: float,
    read_options: float,
    expected_status: str,
    expected_source: str,
    expected_missed: list[str],
) -> None:
    options = {"baseline_1x": baseline_options, "read_3x": read_options}
    base_cells = {
        name: _make_cell(name, p95_full=100.0, p95_options=value)
        for name, value in options.items()
    }
    candidate_cells = {
        name: _make_cell(name, p95_full=100.0, p95_options=value)
        for name, value in options.items()
    }
    reference = _permitted_reference(
        pr, cell_overrides={"p95_full": 100.0, "p95_options": 250.0}
    )
    report = _evaluate_cell_pair(pr, base_cells, candidate_cells, reference=reference)
    verdict = _verdict(report)
    # Flat matched arms keep their regression outcome; the absolute target is
    # reported separately and never affects the gate.
    assert verdict["status"] == "pass"
    assert verdict["gate_passed"] is True
    assert report["exit_code"] == 0
    target_section = report["target_verdict"]
    assert target_section["affects_gate"] is False
    target = target_section["dia_200ms_p95"]
    assert target["status"] == expected_status
    assert target["target_ms"] == 200.0
    assert target["observed_p95_ms"] == max(baseline_options, read_options)
    assert target["source_cell"] == expected_source
    assert target["scope"] == "selected_read_cells_options_only"
    assert target["measured_cells"] == ["baseline_1x", "read_3x"]
    assert target["missed_cells"] == expected_missed
    assert target["unavailable_cells"] == []
    assert target["bounded_fixture_only"] is True
    assert list(target["per_read"]) == ["baseline_1x", "read_3x"]
    for name, value in options.items():
        entry = target["per_read"][name]
        assert entry["cell"] == name
        assert entry["shape"] == "options_only"
        assert entry["scope"] == "read_cell_options_only"
        assert entry["status"] == ("miss" if value > 200.0 else "met")
        assert entry["target_ms"] == 200.0
        assert entry["observed_p95_ms"] == value
        assert entry["recorded_p95_ms"] == value
        assert entry["p95_valid"] is True
        assert entry["p95_method"] == pr.P95_METHOD
        assert entry["p95_unavailable_reason"] is None
        assert entry["n"] == 30
        assert entry["warmups"] == 3
        assert entry["bounded_fixture_only"] is True
    assert pr.find_sanitization_problems(report) == []


@pytest.mark.parametrize(
    ("candidate_full", "expected_status", "expected_exit"),
    [(100.0, "pass", 0), (130.0, "regression", 1)],
)
def test_flat_250_ms_options_target_miss_keeps_regression_outcome_visible(
    pr: types.ModuleType,
    candidate_full: float,
    expected_status: str,
    expected_exit: int,
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "p95_options": 250.0},
        candidate_kwargs={"p95_full": candidate_full, "p95_options": 250.0},
        reference_cell_overrides={"p95_full": 100.0, "p95_options": 250.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == expected_status
    assert report["exit_code"] == expected_exit
    assert verdict["gate_passed"] is (expected_status == "pass")
    target_section = report["target_verdict"]
    assert target_section["affects_gate"] is False
    target = target_section["dia_200ms_p95"]
    assert target["status"] == "miss"
    assert target["observed_p95_ms"] == 250.0
    assert target["missed_cells"] == ["baseline_1x", "read_3x"]
    assert target["unavailable_cells"] == []
    for name in ("baseline_1x", "read_3x"):
        entry = target["per_read"][name]
        assert entry["status"] == "miss"
        assert entry["observed_p95_ms"] == 250.0
        assert entry["p95_valid"] is True
    assert pr.find_sanitization_problems(report) == []


@pytest.mark.parametrize(
    ("unavailable_kind", "expected_reason", "expected_recorded", "expected_n"),
    [
        ("insufficient", "insufficient_samples", None, 10),
        ("wrong_method", "p95_method_not_nearest_rank", 250.0, 30),
        ("missing_shape", "options_only_missing", None, None),
        ("missing_cell", "cell_missing", None, None),
    ],
)
def test_unavailable_read_target_observation_stays_explicit_never_met(
    pr: types.ModuleType,
    unavailable_kind: str,
    expected_reason: str,
    expected_recorded: float | None,
    expected_n: int | None,
) -> None:
    base_cells = {
        name: _make_cell(name, p95_full=100.0, p95_options=40.0)
        for name in ("baseline_1x", "read_3x")
    }
    candidate_cells = {
        name: _make_cell(name, p95_full=100.0, p95_options=40.0)
        for name in ("baseline_1x", "read_3x")
    }
    if unavailable_kind == "insufficient":
        candidate_cells["read_3x"] = _make_cell(
            "read_3x", p95_full=100.0, p95_options=250.0, n=10
        )
    elif unavailable_kind == "wrong_method":
        candidate_cells["read_3x"] = _make_cell(
            "read_3x",
            p95_full=100.0,
            p95_options=250.0,
            p95_method="linear_interpolation",
        )
    elif unavailable_kind == "missing_shape":
        candidate_cells["read_3x"]["timings"]["shapes"].pop("options_only")
    elif unavailable_kind == "missing_cell":
        candidate_cells.pop("read_3x")
    reference = _permitted_reference(
        pr, cell_overrides={"p95_full": 100.0, "p95_options": 40.0}
    )
    report = _evaluate_cell_pair(pr, base_cells, candidate_cells, reference=reference)
    target_section = report["target_verdict"]
    assert target_section["affects_gate"] is False
    target = target_section["dia_200ms_p95"]
    assert target["status"] == "unmeasured"
    assert target["measured_cells"] == ["baseline_1x"]
    assert target["missed_cells"] == []
    assert target["unavailable_cells"] == ["read_3x"]
    assert target["observed_p95_ms"] == 40.0
    assert target["source_cell"] == "baseline_1x"
    baseline_entry = target["per_read"]["baseline_1x"]
    assert baseline_entry["status"] == "met"
    assert baseline_entry["observed_p95_ms"] == 40.0
    read_entry = target["per_read"]["read_3x"]
    assert read_entry["cell"] == "read_3x"
    assert read_entry["scope"] == "read_cell_options_only"
    assert read_entry["status"] == "unmeasured"
    assert read_entry["observed_p95_ms"] is None
    assert read_entry["recorded_p95_ms"] == expected_recorded
    assert read_entry["p95_valid"] is False
    assert read_entry["p95_unavailable_reason"] == expected_reason
    assert read_entry["n"] == expected_n
    assert read_entry["bounded_fixture_only"] is True
    assert "unmeasured" in target["note"]
    assert pr.find_sanitization_problems(report) == []


def test_all_read_target_observations_insufficient_stay_unmeasured(
    pr: types.ModuleType,
) -> None:
    base_cells = {
        name: _make_cell(name, p95_full=100.0, p95_options=40.0, n=10)
        for name in ("baseline_1x", "read_3x")
    }
    candidate_cells = {
        name: _make_cell(name, p95_full=100.0, p95_options=40.0, n=10)
        for name in ("baseline_1x", "read_3x")
    }
    reference = _permitted_reference(
        pr, cell_overrides={"p95_full": 100.0, "p95_options": 40.0}
    )
    report = _evaluate_cell_pair(pr, base_cells, candidate_cells, reference=reference)
    target = report["target_verdict"]["dia_200ms_p95"]
    assert target["status"] == "unmeasured"
    assert target["observed_p95_ms"] is None
    assert target["source_cell"] is None
    assert target["measured_cells"] == []
    assert target["missed_cells"] == []
    assert target["unavailable_cells"] == ["baseline_1x", "read_3x"]
    for name in ("baseline_1x", "read_3x"):
        entry = target["per_read"][name]
        assert entry["status"] == "unmeasured"
        assert entry["p95_valid"] is False
        assert entry["p95_unavailable_reason"] == "insufficient_samples"
        assert entry["observed_p95_ms"] is None
        assert entry["recorded_p95_ms"] is None
        assert entry["n"] == 10


def test_target_scope_marks_non_read_cells_not_applicable(
    pr: types.ModuleType,
) -> None:
    reference = _permitted_reference(
        pr,
        cell_overrides={"p95_full": 100.0, "p95_options": 250.0},
        cell_names=ALL_CELLS,
    )
    base_cells = {
        name: _make_cell(name, p95_full=100.0, p95_options=250.0) for name in ALL_CELLS
    }
    candidate_cells = {
        name: _make_cell(name, p95_full=100.0, p95_options=250.0) for name in ALL_CELLS
    }
    report = _evaluate_cell_pair(
        pr,
        base_cells,
        candidate_cells,
        reference=reference,
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
        cell_names=ALL_CELLS,
    )
    target = report["target_verdict"]["dia_200ms_p95"]
    assert target["status"] == "miss"
    assert target["measured_cells"] == ["baseline_1x", "read_3x"]
    assert target["missed_cells"] == ["baseline_1x", "read_3x"]
    assert target["unavailable_cells"] == []
    assert list(target["per_read"]) == list(ALL_CELLS)
    for name in SINGLE_OBSERVATION_CELLS:
        entry = target["per_read"][name]
        assert entry["cell"] == name
        assert entry["scope"] == "outside_read_scope"
        assert entry["status"] == "not_applicable"
        assert entry["p95_valid"] is False
        assert entry["p95_unavailable_reason"] == "not_a_read_cell"
        assert entry["observed_p95_ms"] is None
    assert report["target_verdict"]["affects_gate"] is False
    assert pr.find_sanitization_problems(report) == []


def test_pr_lane_noise_threshold_admits_observed_eight_percent_drift(
    pr: types.ModuleType,
) -> None:
    # Observed read_3x candidate A/A drift 11.82% on pr_bounded is stable and
    # permits the comparison (15% PR-lane threshold, PERF-R19/PERF-R20).
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "aa_drift": 0.1182},
        candidate_kwargs={"p95_full": 101.5, "aa_drift": 0.1182},
        reference_cell_overrides={"p95_full": 100.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "pass"
    assert verdict["gate_passed"] is True
    assert report["exit_code"] == 0
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert cell["verdict"] == "pass"
    assert cell["noise"]["status"] == "stable"
    assert cell["noise"]["comparison_permitted"] is True
    assert cell["noise"]["rule"]["max_drift_fraction"] == 0.15
    assert cell["noise"]["rule"]["basis"] == "envelope:pr_bounded"
    assert cell["noise"]["rule"]["source"] == pr.NOISE_RULE_SOURCE
    assert cell["noise"]["base"]["aa_median_drift_fraction"] == pytest.approx(0.1182)
    assert cell["noise"]["base"]["status"] == "stable"
    assert cell["noise"]["base"]["rule"]["max_drift_fraction"] == 0.15
    assert cell["noise"]["candidate"]["rule"]["max_drift_fraction"] == 0.15

    # Exactly 15% is admitted; the envelope field is the effective threshold.
    at_threshold_cell = _make_cell("baseline_1x", aa_drift=0.15)
    admitted = pr.re_evaluate_noise(
        at_threshold_cell,
        envelope=pr.BOUNDED_PR_ENVELOPE,
    )
    assert admitted["status"] == "stable"
    assert admitted["rule"]["max_drift_fraction"] == 0.15
    assert admitted["rule"]["basis"] == "envelope:pr_bounded"
    # Without an envelope the unchanged 5% reference rule applies.
    reference_rule = pr.re_evaluate_noise(at_threshold_cell)
    assert reference_rule["status"] == "rejected"
    assert reference_rule["rule"]["max_drift_fraction"] == 0.05
    assert reference_rule["rule"]["basis"] == "reference_rule"


def test_pr_lane_noise_above_ten_percent_is_inconclusive_no_pass(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "aa_drift": 0.155},
        candidate_kwargs={"p95_full": 130.0, "aa_drift": 0.155},
        reference_cell_overrides={"p95_full": 100.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] == "noise_rejected"
    assert verdict["gate_passed"] is False
    assert verdict["rerun_eligible"] is True
    assert report["exit_code"] == 2
    assert "15%" in verdict["reason"]
    assert "PERF-R19/PERF-R20" in verdict["reason"]
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert cell["verdict"] == "inconclusive"
    assert cell["noise"]["status"] == "rejected"
    assert cell["noise"]["comparison_permitted"] is False
    assert cell["noise"]["rule"]["max_drift_fraction"] == 0.15

    # The existing bounded confirmation limit stays at one rerun (two attempts).
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})

    def factory(*, role: str, attempt: int) -> dict[str, Any]:
        revision = BASE if role == "base" else CANDIDATE
        cells = {
            name: _make_cell(name, p95_full=100.0, aa_drift=0.155)
            for name in ("baseline_1x", "read_3x")
        }
        return _make_run(
            cells,
            revision_sha=revision,
            reference_measured=reference.document["measured_reference"],
        )

    invoker, calls = _fake_cycle_invoker(pr, factory)
    executed = pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity=_pull_request_lane(),
        scratch_root=tmp_path / "scratch",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key="ci-calibration",
        invocation_token="a" * 64,
        invoker=invoker,
        reference=reference,
    )
    executed_verdict = _verdict(executed)
    assert executed_verdict["status"] == "inconclusive"
    assert executed_verdict["reason_code"] == "noise_rejected"
    assert executed_verdict["gate_passed"] is False
    assert executed["exit_code"] == 2
    assert executed["confirmation_rerun"]["attempted"] is True
    assert executed["confirmation_rerun"]["attempts"] == 2
    assert executed["confirmation_rerun"]["reason"] == "rerun_limit_reached"
    assert len(calls) == 4
    assert pr.find_sanitization_problems(executed) == []


def test_non_pr_envelope_keeps_five_percent_noise_rule(
    pr: types.ModuleType, runner: types.ModuleType
) -> None:
    report = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0, "aa_drift": 0.082761},
        candidate_kwargs={"p95_full": 100.0, "aa_drift": 0.082761},
        reference_cell_overrides={"p95_full": 100.0},
        cell_names=ALL_CELLS,
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] == "noise_rejected"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 2
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert cell["verdict"] == "inconclusive"
    assert cell["noise"]["status"] == "rejected"
    assert cell["noise"]["rule"]["max_drift_fraction"] == 0.05
    assert cell["noise"]["rule"]["basis"] == "envelope:first_stage_approved"
    assert report["policy"]["noise_thresholds"]["application_envelope"] == (
        "first_stage_approved"
    )
    assert report["policy"]["noise_thresholds"][
        "envelope_noise_max_drift_fraction"
    ] == (0.05)
    # The reference / qualification runner 5% rule and default are unchanged.
    assert pr.NOISE_MAX_DRIFT_FRACTION == 0.05
    assert runner.NOISE_MAX_DRIFT_FRACTION == 0.05
    outcome = runner.evaluate_noise(
        stats={"aa_median_drift_fraction": 0.06},
        duty_probe=None,
    )
    assert outcome["rule"]["max_drift_fraction"] == 0.05
    assert outcome["status"] == "rejected"
    stable = runner.evaluate_noise(
        stats={"aa_median_drift_fraction": 0.04},
        duty_probe=None,
    )
    assert stable["status"] == "stable"


# --- Task 531: envelope-aware noise re-evaluation and per-attempt retry ----
#
# Fixes to PERF-R20's implementation (not new policy, no decision-register row):
# (1) on pr_bounded the raw cell noise components (A/A median drift and host
#     duty-cycle drift) are re-evaluated against the declared 15% envelope
#     threshold and the scenario's recorded 5%-rule rejection is not honoured;
#     non-PR envelopes keep the 5% rule, >15% is still rejected -> inconclusive
#     -> no-pass, unavailable/missing evidence stays fail-closed and the
#     reference comparison semantics are unchanged;
# (2) the transient stack:up_app retry allowance resets per comparison attempt
#     (one retry per arm per attempt) within the unchanged 900 s wall budget
#     with per-attempt/arm records; no other failure class is retried.


def test_pr_bounded_re_evaluates_recorded_five_percent_rejection_from_raw_components(
    pr: types.ModuleType,
) -> None:
    """Attempt-2-like recorded 5%-rule rejection is admitted at the 15% envelope."""
    reference = _initial_reference(pr)
    report = _evaluate_pair(
        pr,
        reference=reference,
        base_kwargs={
            "p95_full": 100.0,
            "p95_options": 40.0,
            "aa_drift": 0.050634,
            "duty_drift": 0.005,
            "duty_busy": (0.005, 0.005),
            "noise_status": "rejected",
            "noise_rejected": True,
        },
        candidate_kwargs={
            "p95_full": 101.36,
            "p95_options": 42.316,
            "aa_drift": 0.0336,
            "duty_drift": 0.005,
            "duty_busy": (0.005, 0.005),
            "noise_status": "stable",
        },
    )
    verdict = _verdict(report)
    assert verdict["status"] == "pass"
    assert verdict["gate_passed"] is True
    assert verdict["reason_code"] == "within_regression_boundary"
    assert report["exit_code"] == 0
    assert report["comparisons"]["matched_base"]["verdict"] == "pass"
    for name in ("baseline_1x", "read_3x"):
        cell = report["comparisons"]["matched_base"]["cells"][name]
        assert cell["verdict"] == "pass"
        assert "noise_rejected" not in cell["reason_codes"]
        noise = cell["noise"]
        assert noise["status"] == "stable"
        assert noise["comparison_permitted"] is True
        assert noise["rule"]["max_drift_fraction"] == 0.15
        assert noise["rule"]["basis"] == "envelope:pr_bounded"
        base_noise = noise["base"]
        assert base_noise["status"] == "stable"
        assert base_noise["comparison_permitted"] is True
        assert base_noise["recorded_status"] == "rejected"
        assert base_noise["recorded_rejected"] is True
        assert base_noise["raw_components_available"] is True
        assert base_noise["re_evaluation_basis"] == (
            "raw_components_at_envelope_threshold"
        )
        assert base_noise["aa_median_drift_fraction"] == pytest.approx(0.050634)
        aa_component = next(
            item for item in base_noise["components"] if item["component"] == "aa_probe"
        )
        assert aa_component["passed"] is True
        assert aa_component["threshold"] == 0.15
        assert noise["candidate"]["status"] == "stable"
        assert noise["candidate"]["re_evaluation_basis"] == (
            "raw_components_at_envelope_threshold"
        )
        assert noise["candidate"]["aa_median_drift_fraction"] == pytest.approx(0.0336)
        shapes = {entry["shape"]: entry for entry in cell["shapes"]}
        assert shapes["full_dashboard"]["median_regression"] is False
        assert shapes["options_only"]["median_regression"] is False
        assert shapes["full_dashboard"]["median_delta"][
            "relative_delta_fraction"
        ] == pytest.approx(0.0136)
        assert shapes["options_only"]["median_delta"][
            "relative_delta_fraction"
        ] == pytest.approx(0.0579)
        publication = {entry["stage"]: entry for entry in cell["publication"]}
        assert publication["fresh_1x.publish_ms"]["advisory"] is True
        assert publication["fresh_1x.publish_ms"]["gating"] is False
    fixed = report["comparisons"]["fixed_reference"]
    assert fixed["verdict"] == "inconclusive"
    assert fixed["gating"] is False
    assert fixed["reference_comparison_permitted"] is False
    advisory = fixed["advisory_exception"]
    assert advisory["status"] == "advisory"
    assert advisory["reason_code"] == "reference_comparison_not_permitted"
    assert advisory["gating"] is False
    assert advisory["owner"] == "tech-lead"
    assert advisory["authorization_authority"] == "product-owner"
    assert pr.find_sanitization_problems(report) == []


def test_pr_bounded_recorded_rejection_still_rejected_above_fifteen_percent(
    pr: types.ModuleType,
) -> None:
    """Raw A/A drift > 15% stays rejected -> inconclusive -> no-pass despite recording."""
    report = _evaluate_pair(
        pr,
        base_kwargs={
            "p95_full": 100.0,
            "aa_drift": 0.16,
            "noise_status": "rejected",
            "noise_rejected": True,
        },
        candidate_kwargs={"p95_full": 100.0},
        reference_cell_overrides={"p95_full": 100.0},
    )
    verdict = _verdict(report)
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] == "noise_rejected"
    assert verdict["gate_passed"] is False
    assert verdict["rerun_eligible"] is True
    assert report["exit_code"] == 2
    cell = report["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert cell["verdict"] == "inconclusive"
    assert cell["noise"]["status"] == "rejected"
    assert cell["noise"]["comparison_permitted"] is False
    assert cell["noise"]["rule"]["max_drift_fraction"] == 0.15
    assert cell["noise"]["base"]["status"] == "rejected"
    assert cell["noise"]["base"]["recorded_status"] == "rejected"
    assert cell["noise"]["base"]["aa_median_drift_fraction"] == pytest.approx(0.16)
    assert cell["noise"]["base"]["re_evaluation_basis"] == (
        "raw_components_at_envelope_threshold"
    )
    assert cell["noise"]["candidate"]["status"] == "stable"
    assert pr.find_sanitization_problems(report) == []


def test_pr_bounded_duty_and_cross_arm_drift_above_fifteen_percent_rejected(
    pr: types.ModuleType,
) -> None:
    """Host duty-cycle or cross-arm busy drift > 15% rejects even when A/A <= 15%."""
    host = _evaluate_pair(
        pr,
        base_kwargs={
            "p95_full": 100.0,
            "aa_drift": 0.01,
            "duty_drift": 0.01,
            "noise_status": "rejected",
            "noise_rejected": True,
        },
        candidate_kwargs={
            "p95_full": 100.0,
            "aa_drift": 0.01,
            "duty_drift": 0.16,
            "noise_status": "rejected",
            "noise_rejected": True,
        },
        reference_cell_overrides={"p95_full": 100.0},
    )
    host_verdict = _verdict(host)
    assert host_verdict["status"] == "inconclusive"
    assert host_verdict["reason_code"] == "noise_rejected"
    assert host["exit_code"] == 2
    host_cell = host["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert host_cell["noise"]["base"]["status"] == "stable"
    assert host_cell["noise"]["candidate"]["status"] == "rejected"
    assert host_cell["noise"]["candidate"]["re_evaluation_basis"] == (
        "raw_components_at_envelope_threshold"
    )

    cross = _evaluate_pair(
        pr,
        base_kwargs={
            "p95_full": 100.0,
            "aa_drift": 0.01,
            "duty_busy": (0.10, 0.10),
            "noise_status": "rejected",
            "noise_rejected": True,
        },
        candidate_kwargs={
            "p95_full": 100.0,
            "aa_drift": 0.01,
            "duty_busy": (0.30, 0.30),
            "noise_status": "rejected",
            "noise_rejected": True,
        },
        reference_cell_overrides={"p95_full": 100.0},
    )
    cross_verdict = _verdict(cross)
    assert cross_verdict["status"] == "inconclusive"
    assert cross_verdict["reason_code"] == "noise_rejected"
    assert cross["exit_code"] == 2
    cross_cell = cross["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert cross_cell["noise"]["status"] == "rejected"
    assert cross_cell["noise"]["comparison_permitted"] is False
    assert cross_cell["noise"]["cross_arm_duty_drift_fraction"] == pytest.approx(0.2)
    assert cross_cell["noise"]["cross_arm_drift_rejected"] is True
    assert cross_cell["noise"]["base"]["status"] == "stable"
    assert cross_cell["noise"]["candidate"]["status"] == "stable"


def test_pr_bounded_unavailable_or_missing_noise_evidence_fails_closed(
    pr: types.ModuleType,
) -> None:
    """Recorded unavailable or absent raw noise evidence never becomes stable."""
    recorded_unavailable = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0, "noise_status": "unavailable"},
        reference_cell_overrides={"p95_full": 100.0},
    )
    verdict = _verdict(recorded_unavailable)
    assert verdict["status"] == "inconclusive"
    assert verdict["reason_code"] in ("noise_unavailable", "noise_rejected")
    assert verdict["gate_passed"] is False
    assert recorded_unavailable["exit_code"] == 2
    cell = recorded_unavailable["comparisons"]["matched_base"]["cells"]["baseline_1x"]
    assert cell["verdict"] == "inconclusive"
    assert cell["noise"]["candidate"]["status"] == "unavailable"
    assert cell["noise"]["candidate"]["comparison_permitted"] is False

    missing_evidence = _make_cell("baseline_1x")
    missing_evidence["noise"]["aa_probe"] = {}
    missing_evidence["noise"]["host_duty_cycle"] = {"available": False}
    for shape in missing_evidence["timings"]["shapes"].values():
        shape.pop("aa_median_drift_fraction", None)
    re_evaluated = pr.re_evaluate_noise(
        missing_evidence,
        envelope=pr.BOUNDED_PR_ENVELOPE,
    )
    assert re_evaluated["status"] == "unavailable"
    assert re_evaluated["stable"] is False
    assert re_evaluated["comparison_permitted"] is False
    assert re_evaluated["raw_components_available"] is False
    assert re_evaluated["rule"]["max_drift_fraction"] == 0.15

    paired = _evaluate_cell_pair(
        pr,
        base_cells={
            "baseline_1x": _make_cell("baseline_1x", p95_full=100.0),
            "read_3x": _make_cell("read_3x", p95_full=100.0),
        },
        candidate_cells={
            "baseline_1x": missing_evidence,
            "read_3x": _make_cell("read_3x", p95_full=100.0),
        },
    )
    paired_verdict = _verdict(paired)
    assert paired_verdict["status"] == "inconclusive"
    assert paired_verdict["reason_code"] == "noise_unavailable"
    assert paired_verdict["gate_passed"] is False
    assert paired["exit_code"] == 2


def test_non_pr_envelope_keeps_recorded_rejection_and_runner_rule(
    pr: types.ModuleType,
) -> None:
    """Non-PR envelopes keep the 5% rule where recorded rejection is honoured."""
    recorded = _make_cell(
        "baseline_1x",
        noise_status="rejected",
        noise_rejected=True,
    )
    pr_bounded = pr.re_evaluate_noise(recorded, envelope=pr.BOUNDED_PR_ENVELOPE)
    assert pr_bounded["status"] == "stable"
    assert pr_bounded["re_evaluation_basis"] == "raw_components_at_envelope_threshold"
    assert pr_bounded["rule"]["max_drift_fraction"] == 0.15
    non_pr = pr.re_evaluate_noise(
        recorded,
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
    )
    assert non_pr["status"] == "rejected"
    assert non_pr["comparison_permitted"] is False
    assert non_pr["recorded_status"] == "rejected"
    assert non_pr["re_evaluation_basis"] == "recorded_status_and_envelope_rule"
    assert non_pr["rule"]["max_drift_fraction"] == 0.05
    assert non_pr["rule"]["basis"] == "envelope:first_stage_approved"
    reference_rule = pr.re_evaluate_noise(recorded)
    assert reference_rule["status"] == "rejected"
    assert reference_rule["rule"]["max_drift_fraction"] == 0.05
    assert reference_rule["rule"]["basis"] == "reference_rule"


def test_calibration_keeps_every_active_check_failing(pr: types.ModuleType) -> None:
    matched = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 130.0},
        reference_cell_overrides={"p95_full": 100.0},
    )
    assert _verdict(matched)["status"] == "regression"
    assert matched["exit_code"] == 1

    correctness = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 50.0, "correctness": False},
        reference_cell_overrides={"p95_full": 100.0},
    )
    assert _verdict(correctness)["status"] == "fail"
    assert _verdict(correctness)["reason_code"] == "correctness_failed"
    assert correctness["exit_code"] == 1

    cleanup = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0, "cleanup": False},
        reference_cell_overrides={"p95_full": 100.0},
    )
    assert _verdict(cleanup)["status"] == "fail"
    assert _verdict(cleanup)["reason_code"] == "cleanup_failed"
    assert cleanup["exit_code"] == 1

    missing = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={"p95_full": 100.0, "omit_sql": ("tup_fetched",)},
        reference_cell_overrides={"p95_full": 100.0},
    )
    assert _verdict(missing)["status"] == "fail"
    assert _verdict(missing)["reason_code"] == "missing_required_measurement"
    assert missing["exit_code"] == 1

    invalid_reference = pr.evaluate_comparison(
        candidate_run=None,
        base_run=None,
        reference=pr.ProtectedReference(
            identity=None,
            identity_problems=(
                pr.ReferenceIdentityProblem("reference_missing", "absent"),
            ),
            document=None,
        ),
        candidate_sha=CANDIDATE,
        base_sha=BASE,
    )
    assert _verdict(invalid_reference)["status"] == "invalid_reference"
    assert _verdict(invalid_reference)["reason_code"] == "invalid_reference"
    assert invalid_reference["exit_code"] == 1

    skipped = _evaluate_pair(
        pr,
        routing=pr.route_impact(
            base_sha=BASE,
            candidate_sha=CANDIDATE,
            changed_paths=["docs/06-backend/testing.md"],
        ),
    )
    assert _verdict(skipped)["status"] == "skip_non_impact"
    failed_skip = _evaluate_pair(
        pr,
        routing=pr.route_impact(
            base_sha=BASE,
            candidate_sha=CANDIDATE,
            changed_paths=["docs/06-backend/testing.md"],
        ),
        deterministic_checks_passed=False,
    )
    assert _verdict(failed_skip)["status"] == "fail"
    assert failed_skip["exit_code"] == 1

    noisy = _evaluate_pair(
        pr,
        base_kwargs={"p95_full": 100.0},
        candidate_kwargs={
            "p95_full": 100.0,
            "noise_status": "rejected",
            "noise_rejected": True,
            "aa_drift": 0.155,
        },
        reference_cell_overrides={"p95_full": 100.0},
    )
    assert _verdict(noisy)["status"] == "inconclusive"
    assert noisy["exit_code"] == 2

    for report in (
        matched,
        correctness,
        cleanup,
        missing,
        invalid_reference,
        skipped,
        failed_skip,
        noisy,
    ):
        assert pr.find_sanitization_problems(report) == []


# --- PR-lane design calibration and bounded transient harness retry ---------


def _calibrated_transient_detail() -> str:
    return (
        "app/rq-worker failed to become healthy | ps[app=exited/exit=1] | "
        "logs:app[ERROR worker exited]"
    )


def _stack_health_failure_document(cell: str = "baseline_1x") -> dict[str, Any]:
    detail = _calibrated_transient_detail()
    return {
        "status": "failed",
        "exit_code": 1,
        "cleanup": {"passed": True, "failures": []},
        "failures": [f"{cell}:failed"],
        "cells": [
            {
                "cell": cell,
                "status": "failed",
                "failures": [],
                "oracles": {
                    "correctness": {
                        "passed": False,
                        "checks": [
                            {"name": "stack:up_app", "passed": False, "detail": detail},
                            {
                                "name": "failure:stack:up_app",
                                "passed": False,
                                "detail": detail,
                            },
                        ],
                    }
                },
            }
        ],
    }


def _write_stable_run_for_argv(
    argv: Any,
    reference: Any,
    *,
    p95: float = 100.0,
) -> None:
    cli = list(argv)
    output = Path(cli[cli.index("--output") + 1])
    revision = cli[cli.index("--revision-sha") + 1]
    cells = {
        name: _make_cell(name, p95_full=p95) for name in ("baseline_1x", "read_3x")
    }
    document = _make_run(
        cells,
        revision_sha=revision,
        reference_measured=reference.document["measured_reference"],
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(document), encoding="utf-8")


def _execute_retry_case(
    pr: types.ModuleType,
    tmp_path: Path,
    invoker: Any,
    *,
    run_key: str,
    envelope: Any = None,
    reference: Any = None,
    selected_cells: tuple[str, ...] | None = None,
    monotonic: Any = None,
) -> dict[str, Any]:
    active_reference = reference or _permitted_reference(
        pr, cell_overrides={"p95_full": 100.0}
    )
    kwargs: dict[str, Any] = {}
    if monotonic is not None:
        kwargs["monotonic"] = monotonic
    if selected_cells is not None:
        kwargs["selected_cells"] = selected_cells
    return pr.execute_comparison(
        repo_root=_REPO_ROOT,
        candidate_sha=CANDIDATE,
        base_sha=BASE,
        workflow_sha=MERGE,
        lane_identity=_pull_request_lane(),
        scratch_root=tmp_path / f"scratch-{run_key}",
        origin_base=tmp_path / "origin-base",
        origin_candidate=tmp_path / "origin-candidate",
        run_key=run_key,
        invocation_token="a" * 64,
        invoker=invoker,
        envelope=envelope or pr.BOUNDED_PR_ENVELOPE,
        reference=active_reference,
        **kwargs,
    )


def test_calibrated_noise_rule_attribution_is_tech_lead_design(
    pr: types.ModuleType,
) -> None:
    assert pr.NOISE_RULE_SOURCE == (
        "PERF-R19/PERF-R20 / Tech Lead PR-lane calibration decision under the "
        "Product Owner regression-detection requirement"
    )
    assert "Product Owner PR-lane calibration decision 2026-12-22" not in (
        pr.NOISE_RULE_SOURCE
    )
    assert "po-decisions-5" not in pr.NOISE_RULE_SOURCE
    rule = pr._noise_rule(
        envelope=pr.BOUNDED_PR_ENVELOPE,
        max_drift_fraction=pr.PR_ENVELOPE_NOISE_MAX_DRIFT_FRACTION,
    )
    assert rule["max_drift_fraction"] == 0.15
    assert rule["source"] == pr.NOISE_RULE_SOURCE
    assert "15%" in rule["text"]
    assert "envelope:pr_bounded" in rule["text"]
    reference_rule = pr._noise_rule(
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
        max_drift_fraction=pr.NOISE_MAX_DRIFT_FRACTION,
    )
    assert reference_rule["max_drift_fraction"] == 0.05
    assert reference_rule["source"] == pr.NOISE_RULE_SOURCE
    # The 528 fixed-reference advisory fields are unchanged by this calibration.
    advisory = _permitted_reference(
        pr, comparison_permitted=False
    ).fixed_reference_advisory()
    assert advisory is not None
    assert advisory["status"] == "advisory"
    assert advisory["gating"] is False
    assert advisory["owner"] == "tech-lead"
    assert advisory["authorization_authority"] == "product-owner"


def test_transient_stack_up_app_failure_retries_base_arm_once_and_continues(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        output = Path(cli[cli.index("--output") + 1])
        revision = cli[cli.index("--revision-sha") + 1]
        run_key = cli[cli.index("--run-key") + 1]
        if revision == BASE and "stackretry" not in run_key:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(
                json.dumps(_stack_health_failure_document("baseline_1x")),
                encoding="utf-8",
            )
            return 1, "", ""
        _write_stable_run_for_argv(cli, reference)
        return 0, "", ""

    report = _execute_retry_case(
        pr, tmp_path, invoker, run_key="ci-retry-base", reference=reference
    )
    assert len(calls) == 3
    revisions = [call[call.index("--revision-sha") + 1] for call in calls]
    assert revisions == [BASE, BASE, CANDIDATE]
    keys = [call[call.index("--run-key") + 1] for call in calls]
    assert "stackretry" in keys[1]
    assert keys[0] != keys[1]
    assert _verdict(report)["status"] == "pass"
    assert report["exit_code"] == 0
    retry = report["harness_retry"]
    assert retry["allowed"] is True
    assert retry["arm"] == "base"
    assert retry["attempt"] == 1
    assert retry["transient_reason"] == pr.TRANSIENT_STACK_RETRY_REASON
    assert retry["attempted"] is True
    assert retry["attempts"] == 1
    assert retry["performed"] is True
    assert retry["skipped"] is False
    assert retry["skip_reason"] is None
    assert retry["outcome"] == "succeeded"
    assert retry["max_wall_seconds"] == 900
    assert retry["max_retries_per_arm"] == 1
    assert retry["remaining_wall_seconds"] is not None
    assert retry["remaining_wall_seconds"] > 0
    assert len(retry["records"]) == 1
    record = retry["records"][0]
    assert record["attempt"] == 1
    assert record["arm"] == "base"
    assert record["transient_reason"] == pr.TRANSIENT_STACK_RETRY_REASON
    assert record["attempted"] is True
    assert record["performed"] is True
    assert record["skipped"] is False
    assert record["outcome"] == "succeeded"
    assert record["max_wall_seconds"] == 900
    assert record["remaining_wall_seconds"] > 0
    assert report["confirmation_rerun"]["attempted"] is False
    assert pr.find_sanitization_problems(report) == []


def test_transient_stack_up_app_failure_retries_candidate_arm_once_and_continues(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        output = Path(cli[cli.index("--output") + 1])
        revision = cli[cli.index("--revision-sha") + 1]
        run_key = cli[cli.index("--run-key") + 1]
        if revision == CANDIDATE and "stackretry" not in run_key:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(
                json.dumps(_stack_health_failure_document("read_3x")),
                encoding="utf-8",
            )
            return 1, "", ""
        _write_stable_run_for_argv(cli, reference)
        return 0, "", ""

    report = _execute_retry_case(
        pr, tmp_path, invoker, run_key="ci-retry-candidate", reference=reference
    )
    assert len(calls) == 3
    revisions = [call[call.index("--revision-sha") + 1] for call in calls]
    assert revisions == [BASE, CANDIDATE, CANDIDATE]
    assert _verdict(report)["status"] == "pass"
    assert report["exit_code"] == 0
    retry = report["harness_retry"]
    assert retry["arm"] == "candidate"
    assert retry["attempt"] == 1
    assert retry["attempted"] is True
    assert retry["attempts"] == 1
    assert retry["outcome"] == "succeeded"
    assert len(retry["records"]) == 1
    assert retry["records"][0]["attempt"] == 1
    assert retry["records"][0]["arm"] == "candidate"
    assert retry["records"][0]["outcome"] == "succeeded"
    assert retry["records"][0]["max_wall_seconds"] == 900
    assert report["confirmation_rerun"]["attempted"] is False
    assert pr.find_sanitization_problems(report) == []


def test_transient_stack_up_app_failure_twice_fails_typed_with_retry_recorded(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        output = Path(cli[cli.index("--output") + 1])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(_stack_health_failure_document("baseline_1x")),
            encoding="utf-8",
        )
        return 1, "", ""

    report = _execute_retry_case(
        pr, tmp_path, invoker, run_key="ci-retry-twice", reference=reference
    )
    assert len(calls) == 2
    revisions = [call[call.index("--revision-sha") + 1] for call in calls]
    assert revisions == [BASE, BASE]
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "runner_failed"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    retry = report["harness_retry"]
    assert retry["arm"] == "base"
    assert retry["attempt"] == 1
    assert retry["attempted"] is True
    assert retry["attempts"] == 1
    assert retry["outcome"] == "failed"
    assert retry["skipped"] is False
    assert len(retry["records"]) == 1
    assert retry["records"][0]["attempt"] == 1
    assert retry["records"][0]["arm"] == "base"
    assert retry["records"][0]["attempted"] is True
    assert retry["records"][0]["outcome"] == "failed"
    failure = report["runner_invocation_failure"]
    assert failure["arm"] == "base"
    assert failure["classification"] == "runner_failed"
    assert any(
        pr.TRANSIENT_STACK_HEALTH_FAILURE_MARKER in entry
        for entry in failure.get("cell_failures", [])
    )
    assert pr.find_sanitization_problems(report) == []


def test_transient_stack_up_app_retry_is_skipped_when_budget_insufficient(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        output = Path(cli[cli.index("--output") + 1])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(_stack_health_failure_document("baseline_1x")),
            encoding="utf-8",
        )
        return 1, "", ""

    clock = iter([0.0, 0.0, 0.0, 901.0])
    report = _execute_retry_case(
        pr,
        tmp_path,
        invoker,
        run_key="ci-retry-budget",
        reference=reference,
        monotonic=lambda: next(clock),
    )
    assert len(calls) == 1
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "runner_failed"
    assert report["exit_code"] == 1
    retry = report["harness_retry"]
    assert retry["arm"] == "base"
    assert retry["attempt"] == 1
    assert retry["attempted"] is False
    assert retry["attempts"] == 0
    assert retry["performed"] is False
    assert retry["skipped"] is True
    assert retry["skip_reason"] == "insufficient_remaining_wall_budget"
    assert retry["reason"] == "wall_budget_insufficient_for_retry"
    assert retry["outcome"] == "skipped"
    assert retry["remaining_wall_seconds"] == -1.0
    assert retry["max_wall_seconds"] == 900
    assert len(retry["records"]) == 1
    assert retry["records"][0]["attempt"] == 1
    assert retry["records"][0]["skipped"] is True
    assert retry["records"][0]["skip_reason"] == "insufficient_remaining_wall_budget"
    assert retry["records"][0]["outcome"] == "skipped"
    assert retry["records"][0]["max_wall_seconds"] == 900
    failure = report["runner_invocation_failure"]
    assert failure["arm"] == "base"
    assert failure["classification"] == "runner_failed"
    assert pr.find_sanitization_problems(report) == []


def test_transient_stack_up_app_retry_is_not_used_on_first_stage_envelope(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        output = Path(cli[cli.index("--output") + 1])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(_stack_health_failure_document("baseline_1x")),
            encoding="utf-8",
        )
        return 1, "", ""

    report = _execute_retry_case(
        pr,
        tmp_path,
        invoker,
        run_key="ci-retry-first-stage",
        reference=reference,
        envelope=pr.APPROVED_FIRST_STAGE_ENVELOPE,
        selected_cells=("baseline_1x", "read_3x"),
    )
    assert len(calls) == 1
    assert _verdict(report)["status"] == "fail"
    assert report["exit_code"] == 1
    retry = report["harness_retry"]
    assert retry["allowed"] is False
    assert retry["attempted"] is False
    assert retry["arm"] == "base"
    assert retry["attempt"] == 1
    assert retry["transient_reason"] == pr.TRANSIENT_STACK_RETRY_REASON
    assert retry["reason"] == "envelope_not_eligible"
    assert len(retry["records"]) == 1
    assert retry["records"][0]["attempt"] == 1
    assert retry["records"][0]["reason"] == "envelope_not_eligible"
    assert retry["records"][0]["attempted"] is False


@pytest.mark.parametrize(
    ("failure_document", "expected_calls"),
    [
        (
            {
                "failures": ["missing_required_measurement"],
                "cells": [],
            },
            2,
        ),
        (
            {
                "failures": ["invalid_reference"],
                "cells": [],
            },
            2,
        ),
        (
            {
                "failures": ["baseline_1x:failed"],
                "cells": [
                    {
                        "cell": "baseline_1x",
                        "status": "failed",
                        "failures": ["scenario_exit:1"],
                        "oracles": {
                            "correctness": {
                                "passed": False,
                                "checks": [
                                    {
                                        "name": "failure:oracle_mismatch",
                                        "passed": False,
                                        "detail": "baseline_1x: rows mismatch",
                                    }
                                ],
                            }
                        },
                    }
                ],
            },
            2,
        ),
        (
            {
                "failures": ["read_3x:failed"],
                "cells": [
                    {
                        "cell": "read_3x",
                        "status": "failed",
                        "failures": ["scenario_exit:1"],
                    }
                ],
            },
            2,
        ),
    ],
)
def test_no_retry_for_non_transient_failures(
    pr: types.ModuleType,
    tmp_path: Path,
    failure_document: dict[str, Any],
    expected_calls: int,
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        revision = cli[cli.index("--revision-sha") + 1]
        if revision == BASE:
            _write_stable_run_for_argv(cli, reference)
            return 0, "", ""
        output = Path(cli[cli.index("--output") + 1])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(failure_document), encoding="utf-8")
        return 1, "", ""

    report = _execute_retry_case(
        pr,
        tmp_path,
        invoker,
        run_key=f"ci-no-retry-{expected_calls}",
        reference=reference,
    )
    assert len(calls) == expected_calls
    assert _verdict(report)["status"] == "fail"
    assert report["exit_code"] == 1
    retry = report["harness_retry"]
    assert retry["attempted"] is False
    assert retry["skipped"] is False
    assert retry["arm"] is None
    assert retry["attempt"] is None
    assert retry["records"] == []
    assert retry["reason"] == "not_needed"


def test_no_retry_for_usage_or_blocked_exit_even_with_stack_marker(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    marker = pr.TRANSIENT_STACK_HEALTH_FAILURE_MARKER
    for returncode, expected_reason in (
        (3, "runner_usage_error"),
        (4, "runner_blocked"),
    ):
        calls: list[list[str]] = []

        def invoker(
            argv: Any,
            cwd: Path,
            timeout: float,
            *,
            _returncode: int = returncode,
            _calls: list[list[str]] = calls,
        ) -> tuple[int, str, str]:
            _calls.append(list(argv))
            stdout = json.dumps({"failures": [marker]})
            return _returncode, stdout, ""

        report = _execute_retry_case(
            pr,
            tmp_path,
            invoker,
            run_key=f"ci-no-retry-rc-{returncode}",
            reference=reference,
        )
        assert len(calls) == 1
        assert _verdict(report)["reason_code"] == expected_reason
        retry = report["harness_retry"]
        assert retry["attempted"] is False
        assert retry["skipped"] is False
        assert retry["records"] == []
        assert retry["reason"] == "not_needed"


def test_transient_stack_up_app_unavailable_runner_is_retried_once(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    calls: list[list[str]] = []
    marker = pr.TRANSIENT_STACK_HEALTH_FAILURE_MARKER

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        return 2, json.dumps({"failures": [f"baseline_1x:{marker}"]}), ""

    report = _execute_retry_case(
        pr, tmp_path, invoker, run_key="ci-retry-unavailable", reference=reference
    )
    assert len(calls) == 2
    assert report["harness_retry"]["attempted"] is True
    assert report["harness_retry"]["attempts"] == 1
    assert report["harness_retry"]["outcome"] == "failed"
    assert report["harness_retry"]["attempt"] == 1
    assert len(report["harness_retry"]["records"]) == 1
    assert report["harness_retry"]["records"][0]["attempt"] == 1
    assert report["harness_retry"]["records"][0]["outcome"] == "failed"
    assert _verdict(report)["reason_code"] == "runner_unavailable"
    assert report["exit_code"] == 2
    assert pr.find_sanitization_problems(report) == []


def test_no_retry_for_regression_boundary_failure(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 140.0})
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        revision = cli[cli.index("--revision-sha") + 1]
        p95 = 100.0 if revision == BASE else 140.0
        _write_stable_run_for_argv(cli, reference, p95=p95)
        return 0, "", ""

    report = _execute_retry_case(
        pr, tmp_path, invoker, run_key="ci-no-retry-regression", reference=reference
    )
    assert len(calls) == 4
    assert _verdict(report)["status"] == "regression"
    assert report["regression_confirmation"]["attempted"] is True
    assert report["regression_confirmation"]["outcome"] == "confirmed_regression"
    assert report["exit_code"] == 1
    retry = report["harness_retry"]
    assert retry["attempted"] is False
    assert retry["skipped"] is False
    assert retry["records"] == []
    assert retry["reason"] == "not_needed"


def test_transient_stack_retry_resets_per_attempt_on_confirmation_rerun(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        output = Path(cli[cli.index("--output") + 1])
        revision = cli[cli.index("--revision-sha") + 1]
        run_key = cli[cli.index("--run-key") + 1]
        output.parent.mkdir(parents=True, exist_ok=True)
        if revision == BASE and "stackretry" not in run_key:
            output.write_text(
                json.dumps(_stack_health_failure_document("baseline_1x")),
                encoding="utf-8",
            )
            return 1, "", ""
        if "-r2-" in run_key:
            _write_stable_run_for_argv(cli, reference)
            return 0, "", ""
        cells = {
            name: _make_cell(name, p95_full=100.0, aa_drift=0.16)
            for name in ("baseline_1x", "read_3x")
        }
        document = _make_run(
            cells,
            revision_sha=revision,
            reference_measured=reference.document["measured_reference"],
        )
        output.write_text(json.dumps(document), encoding="utf-8")
        return 0, "", ""

    report = _execute_retry_case(
        pr,
        tmp_path,
        invoker,
        run_key="ci-retry-per-attempt",
        reference=reference,
    )
    assert len(calls) == 6
    revisions = [call[call.index("--revision-sha") + 1] for call in calls]
    assert revisions == [BASE, BASE, CANDIDATE, BASE, BASE, CANDIDATE]
    verdict = _verdict(report)
    assert verdict["status"] == "pass"
    assert verdict["gate_passed"] is True
    assert report["exit_code"] == 0
    confirmation = report["confirmation_rerun"]
    assert confirmation["attempted"] is True
    assert confirmation["attempts"] == 2
    assert confirmation["reason"] == "inconclusive_confirmation_rerun"
    retry = report["harness_retry"]
    assert retry["attempt"] == 2
    assert retry["arm"] == "base"
    assert retry["attempted"] is True
    assert retry["outcome"] == "succeeded"
    assert retry["max_wall_seconds"] == 900
    records = retry["records"]
    assert len(records) == 2
    assert [record["attempt"] for record in records] == [1, 2]
    assert [record["arm"] for record in records] == ["base", "base"]
    assert all(record["attempted"] is True for record in records)
    assert all(record["attempts"] == 1 for record in records)
    assert all(record["performed"] is True for record in records)
    assert all(record["skipped"] is False for record in records)
    assert all(record["outcome"] == "succeeded" for record in records)
    assert all(record["max_wall_seconds"] == 900 for record in records)
    assert all(record["remaining_wall_seconds"] > 0 for record in records)
    assert records[0]["reason"] == pr.TRANSIENT_STACK_RETRY_REASON
    assert records[1]["transient_reason"] == pr.TRANSIENT_STACK_RETRY_REASON
    assert pr.find_sanitization_problems(report) == []


def test_no_retry_on_confirmation_rerun_for_non_transient_failure(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(pr, cell_overrides={"p95_full": 100.0})
    calls: list[list[str]] = []
    oracle_failure = {
        "status": "failed",
        "exit_code": 1,
        "cleanup": {"passed": True, "failures": []},
        "failures": ["baseline_1x:failed"],
        "cells": [
            {
                "cell": "baseline_1x",
                "status": "failed",
                "failures": ["scenario_exit:1"],
                "oracles": {
                    "correctness": {
                        "passed": False,
                        "checks": [
                            {
                                "name": "failure:oracle_mismatch",
                                "passed": False,
                                "detail": "baseline_1x: rows mismatch",
                            }
                        ],
                    }
                },
            }
        ],
    }

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        output = Path(cli[cli.index("--output") + 1])
        revision = cli[cli.index("--revision-sha") + 1]
        run_key = cli[cli.index("--run-key") + 1]
        output.parent.mkdir(parents=True, exist_ok=True)
        if revision == BASE and "stackretry" not in run_key and "-r2-" not in run_key:
            output.write_text(
                json.dumps(_stack_health_failure_document("baseline_1x")),
                encoding="utf-8",
            )
            return 1, "", ""
        if "-r2-" in run_key and revision == CANDIDATE:
            output.write_text(json.dumps(oracle_failure), encoding="utf-8")
            return 1, "", ""
        if "-r2-" in run_key:
            _write_stable_run_for_argv(cli, reference)
            return 0, "", ""
        cells = {
            name: _make_cell(name, p95_full=100.0, aa_drift=0.16)
            for name in ("baseline_1x", "read_3x")
        }
        document = _make_run(
            cells,
            revision_sha=revision,
            reference_measured=reference.document["measured_reference"],
        )
        output.write_text(json.dumps(document), encoding="utf-8")
        return 0, "", ""

    report = _execute_retry_case(
        pr,
        tmp_path,
        invoker,
        run_key="ci-no-retry-confirmation",
        reference=reference,
    )
    assert len(calls) == 5
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "runner_failed"
    assert report["exit_code"] == 1
    records = report["harness_retry"]["records"]
    assert len(records) == 1
    assert records[0]["attempt"] == 1
    assert records[0]["arm"] == "base"
    assert records[0]["attempted"] is True
    failure = report["runner_invocation_failure"]
    assert failure["arm"] == "candidate"
    assert failure["classification"] == "runner_failed"
    assert any("oracle_mismatch" in entry for entry in failure.get("cell_failures", []))
    assert pr.find_sanitization_problems(report) == []


def test_cli_run_gate_output_surfaces_bounded_harness_retry(
    pr: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    reference = pr.load_protected_reference(_REPO_ROOT)
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        output = Path(cli[cli.index("--output") + 1])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(_stack_health_failure_document("baseline_1x")),
            encoding="utf-8",
        )
        return 1, "", ""

    monkeypatch.setattr(pr, "_default_invoke_runner", invoker)
    monkeypatch.setattr(pr, "load_protected_reference", lambda _root: reference)
    output = tmp_path / "report.json"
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
        "ci-retry-gate",
        "--invocation-token",
        "a" * 64,
        "--runner-policy",
        "local",
        "--output",
        str(output),
    ])
    assert code == 1
    assert len(calls) == 2
    captured = capsys.readouterr()
    lines = captured.out.strip().splitlines()
    printed = json.loads(lines[0])
    assert printed["harness_retry"]["attempted"] is True
    assert printed["harness_retry"]["arm"] == "base"
    assert printed["harness_retry"]["attempt"] == 1
    assert len(printed["harness_retry"]["records"]) == 1
    assert any(line.startswith("harness_retry ") for line in lines)
    retry_line = next(line for line in lines if line.startswith("harness_retry "))
    assert "arm=base" in retry_line
    assert "attempt=1" in retry_line
    assert "attempted=true" in retry_line
    assert "attempts=1" in retry_line
    assert "max_wall_seconds=900" in retry_line
    assert "records=1" in retry_line
    record_lines = [line for line in lines if line.startswith("harness_retry_record ")]
    assert len(record_lines) == 1
    assert "attempt=1" in record_lines[0]
    assert "arm=base" in record_lines[0]
    assert "attempted=true" in record_lines[0]
    assert "outcome=failed" in record_lines[0]
    assert "max_wall_seconds=900" in record_lines[0]
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["harness_retry"]["outcome"] == "failed"
    assert pr.find_sanitization_problems(report) == []


# --- Task 544: first-stage qualification comparison integration -----------


def _bound_lane_identity(
    lane: str = "schedule",
) -> dict[str, Any]:
    if lane == "schedule":
        return {
            "lane": "schedule",
            "event_name": "schedule",
            "ref": "refs/heads/main",
        }
    if lane == "manual_dispatch":
        return {"lane": "manual_dispatch", "event_name": "workflow_dispatch"}
    return {
        "lane": "release",
        "event_name": "release",
        "ref": "refs/tags/v1.0.0",
    }


def _bound_reference_binding(
    pr: types.ModuleType,
    lane_identity: dict[str, Any],
    *,
    workflow_sha: str = CANDIDATE,
    manifest_path: str | None = None,
    manifest_sha256: str | None = None,
    run_id: str = "123456",
    run_attempt: str = "2",
) -> dict[str, Any]:
    lane = pr.normalize_lane_identity(lane_identity)
    path = manifest_path or pr.MANIFEST_REL_PATH
    digest = manifest_sha256 or pr.REFERENCE_IDENTITY_PIN["manifest_sha256"]
    return {
        "schema_version": "mkobi.qualification-reference-binding/v1",
        "base_sha": pr.RECORDED_REFERENCE_REVISION,
        "candidate_sha": workflow_sha,
        "workflow_sha": workflow_sha,
        "reference_sha256": pr.REFERENCE_IDENTITY_PIN["reference_content_sha256"],
        "manifest_path": path,
        "manifest_sha256": digest,
        "lane": lane["lane"],
        "event_name": lane["event_name"],
        "lane_ref": lane.get("ref"),
        "lane_identity": lane,
        "run_id": run_id,
        "run_attempt": run_attempt,
        "capacity_claim": "none",
    }


def _bound_run_document(
    pr: types.ModuleType,
    reference: Any,
    *,
    revision: str,
    lane_identity: dict[str, Any],
    workflow_sha: str = CANDIDATE,
    p95_full: float = 100.0,
    p95_options: float = 40.0,
    manifest_path: str | None = None,
    manifest_sha256: str | None = None,
    run_id: str = "123456",
    run_attempt: str = "2",
    github_ref: str | None = None,
) -> dict[str, Any]:
    lane = pr.normalize_lane_identity(lane_identity)
    cells = {
        name: _make_cell(name, p95_full=p95_full, p95_options=p95_options)
        for name in ALL_CELLS
    }
    document = _make_run(
        cells,
        revision_sha=revision,
        reference_measured=reference.document["measured_reference"],
        scenario_group="all",
    )
    for cell in document["cells"]:
        cell["metrics"]["targets"] = {
            "dia_200ms_p95": {
                "status": "met",
                "target_ms": 200.0,
                "observed_p95_ms": p95_options,
                "bounded_fixture_only": True,
            },
            "task_362": "blocked",
        }
    document["revisions"]["workflow_sha"] = workflow_sha
    document["revisions"]["lane_identity"] = lane
    path = manifest_path or pr.MANIFEST_REL_PATH
    digest = manifest_sha256 or pr.REFERENCE_IDENTITY_PIN["manifest_sha256"]
    document["manifest_path"] = path
    document["manifest_sha256"] = digest
    document["manifest_binding"] = {
        "checked_out_revision_sha": revision,
        "origin_head": revision,
        "workflow_sha": workflow_sha,
        "manifest_path": path,
        "manifest_sha256": digest,
        "binding": "manifest file hashed from the exact checked-out revision",
    }
    observed_ref = github_ref or lane.get("ref") or "refs/heads/main"
    document["github"] = {
        "workflow": "performance-qualification",
        "run_id": run_id,
        "run_attempt": run_attempt,
        "event_name": lane["event_name"],
        "ref": observed_ref,
        "ref_name": "main",
        "sha": workflow_sha,
        "repository": "manicko/mkobi",
    }
    document["reference_binding"] = _bound_reference_binding(
        pr,
        lane_identity,
        workflow_sha=workflow_sha,
        manifest_path=path,
        manifest_sha256=digest,
        run_id=run_id,
        run_attempt=run_attempt,
    )
    return document


def _bound_invoker(
    pr: types.ModuleType,
    reference: Any,
    lane_identity: dict[str, Any],
    *,
    workflow_sha: str = CANDIDATE,
    p95_full: float = 100.0,
    p95_options: float = 40.0,
    mutate: Any = None,
) -> tuple[Any, list[list[str]]]:
    calls: list[list[str]] = []

    def invoker(argv: Any, cwd: Path, timeout: float) -> tuple[int, str, str]:
        cli = list(argv)
        calls.append(cli)
        revision = cli[cli.index("--revision-sha") + 1]
        output = Path(cli[cli.index("--output") + 1])
        role = "base" if revision == pr.RECORDED_REFERENCE_REVISION else "candidate"
        document = _bound_run_document(
            pr,
            reference,
            revision=revision,
            lane_identity=lane_identity,
            workflow_sha=workflow_sha,
            p95_full=p95_full,
            p95_options=p95_options,
        )
        if mutate is not None:
            replacement = mutate(role, document)
            if isinstance(replacement, Mapping):
                document = replacement
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(document), encoding="utf-8")
        return 0, "", ""

    return invoker, calls


def _execute_bound(
    pr: types.ModuleType,
    tmp_path: Path,
    reference: Any,
    lane_identity: dict[str, Any] | None = None,
    *,
    workflow_sha: str | None = CANDIDATE,
    base_sha: str | None = None,
    manifest_path: str | None = None,
    p95_full: float = 100.0,
    p95_options: float = 40.0,
    mutate: Any = None,
    monotonic: Any = None,
    run_key: str = "ci-qual-bound",
) -> tuple[dict[str, Any], list[list[str]]]:
    lane = lane_identity or _bound_lane_identity()
    invoker, calls = _bound_invoker(
        pr,
        reference,
        lane,
        workflow_sha=workflow_sha if workflow_sha is not None else CANDIDATE,
        p95_full=p95_full,
        p95_options=p95_options,
        mutate=mutate,
    )
    kwargs: dict[str, Any] = {
        "repo_root": _REPO_ROOT,
        "candidate_sha": CANDIDATE,
        "base_sha": base_sha or pr.RECORDED_REFERENCE_REVISION,
        "workflow_sha": workflow_sha,
        "lane_identity": lane,
        "scratch_root": tmp_path / "scratch",
        "origin_base": tmp_path / "qualification-base-origin",
        "origin_candidate": tmp_path / "qualification-origin",
        "run_key": run_key,
        "invocation_token": "a" * 64,
        "envelope": pr.APPROVED_FIRST_STAGE_ENVELOPE,
        "invoker": invoker,
        "reference": reference,
        "manifest_path": manifest_path or pr.MANIFEST_REL_PATH,
    }
    if monotonic is not None:
        kwargs["monotonic"] = monotonic
    return pr.execute_comparison(**kwargs), calls


def test_cli_reference_binding_reports_verified_protected_baseline(
    pr: types.ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "reference-binding.json"
    code = pr.main([
        "reference-binding",
        "--manifest",
        pr.MANIFEST_REL_PATH,
        "--output",
        str(output),
    ])
    assert code == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["schema_version"] == "mkobi.qualification-reference-binding/v1"
    assert document["status"] == "valid"
    assert document["base_sha"] == pr.RECORDED_REFERENCE_REVISION
    assert document["reference_path"] == pr.REFERENCE_REL_PATH
    assert (
        document["reference_sha256"]
        == pr.REFERENCE_IDENTITY_PIN["reference_content_sha256"]
    )
    assert document["manifest_path"] == pr.MANIFEST_REL_PATH
    assert document["manifest_sha256"] == pr.REFERENCE_IDENTITY_PIN["manifest_sha256"]
    assert document["recorded_provenance"]["candidate_revision"] == (
        pr.RECORDED_REFERENCE_REVISION
    )
    assert document["problems"] == []
    assert document["capacity_claim"] == "none"
    assert capsys.readouterr().out.strip()
    assert pr.find_sanitization_problems(document) == []


def test_cli_reference_binding_rejects_unbound_manifest(
    pr: types.ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "reference-binding-invalid.json"
    code = pr.main([
        "reference-binding",
        "--manifest",
        "manifests/not-the-approved-manifest.json",
        "--output",
        str(output),
    ])
    assert code == 1
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "invalid"
    assert document["base_sha"] == pr.RECORDED_REFERENCE_REVISION
    assert any(
        problem["code"] == "manifest_binding_mismatch"
        for problem in document["problems"]
    )
    assert capsys.readouterr().out.strip()


def test_first_stage_schedule_comparison_binds_protected_reference_and_retains_evidence(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = pr.load_protected_reference(_REPO_ROOT)
    assert reference.verified is True
    assert reference.comparison_permitted is False
    report, calls = _execute_bound(pr, tmp_path, reference)
    verdict = _verdict(report)
    assert verdict["status"] == "pass"
    assert verdict["gate_passed"] is True
    assert report["exit_code"] == 0
    assert len(calls) == 2
    assert [call[call.index("--revision-sha") + 1] for call in calls] == [
        pr.RECORDED_REFERENCE_REVISION,
        CANDIDATE,
    ]
    assert [call[call.index("--origin") + 1] for call in calls] == [
        str(tmp_path / "qualification-base-origin"),
        str(tmp_path / "qualification-origin"),
    ]
    for call in calls:
        assert call[call.index("--lane") + 1] == "schedule"
        assert call[call.index("--event-name") + 1] == "schedule"
        assert call[call.index("--lane-ref") + 1] == "refs/heads/main"
        assert call[call.index("--manifest") + 1] == pr.MANIFEST_REL_PATH
        assert call[call.index("--workflow-sha") + 1] == CANDIDATE
        assert (
            call[call.index("--reference-base-sha") + 1]
            == pr.RECORDED_REFERENCE_REVISION
        )
        assert (
            call[call.index("--reference-sha256") + 1]
            == (pr.REFERENCE_IDENTITY_PIN["reference_content_sha256"])
        )
    binding = report["reference_binding"]
    assert binding["status"] == "valid"
    assert binding["base_sha"] == pr.RECORDED_REFERENCE_REVISION
    assert binding["candidate_sha"] == CANDIDATE
    assert binding["workflow_sha"] == CANDIDATE
    assert (
        binding["reference_sha256"]
        == (pr.REFERENCE_IDENTITY_PIN["reference_content_sha256"])
    )
    assert binding["manifest_path"] == pr.MANIFEST_REL_PATH
    assert binding["manifest_sha256"] == pr.REFERENCE_IDENTITY_PIN["manifest_sha256"]
    assert binding["lane"] == "schedule"
    assert binding["event_name"] == "schedule"
    assert binding["lane_ref"] == "refs/heads/main"
    assert binding["run"] == {"run_id": "123456", "run_attempt": "2"}
    assert binding["observed_ref"] == "refs/heads/main"
    evidence = report["qualification_evidence"]
    assert evidence["schema_version"] == "mkobi.qualification-comparison-evidence/v1"
    assert evidence["capacity_claim"] == "none"
    assert (
        evidence["reference_sha256"]
        == (pr.REFERENCE_IDENTITY_PIN["reference_content_sha256"])
    )
    assert set(evidence["arms"]) == {"base", "candidate"}
    for arm in ("base", "candidate"):
        arm_evidence = evidence["arms"][arm]
        assert arm_evidence["available"] is True
        assert arm_evidence["manifest_path"] == pr.MANIFEST_REL_PATH
        assert (
            arm_evidence["manifest_sha256"]
            == (pr.REFERENCE_IDENTITY_PIN["manifest_sha256"])
        )
        assert set(arm_evidence["cells"]) == set(ALL_CELLS)
        cell = arm_evidence["cells"]["baseline_1x"]
        assert cell["metrics"]["targets"]["dia_200ms_p95"]["status"] == "met"
        assert cell["oracles"]["correctness"]["passed"] is True
        assert cell["oracles"]["cleanup"]["passed"] is True
        assert cell["noise"]["status"] == "stable"
        assert cell["cleanup"]["passed"] is True
    fixed = report["comparisons"]["fixed_reference"]
    assert fixed["verdict"] == "inconclusive"
    assert fixed["gating"] is False
    assert fixed["advisory_exception"]["reason_code"] == (
        "reference_comparison_not_permitted"
    )
    assert report["target_verdict"]["affects_gate"] is False
    assert report["target_verdict"]["dia_200ms_p95"]["status"] == "met"
    assert pr.find_sanitization_problems(report) == []


@pytest.mark.parametrize("lane_name", ["manual_dispatch", "release"])
def test_first_stage_manual_and_release_lanes_bind_reference(
    pr: types.ModuleType, tmp_path: Path, lane_name: str
) -> None:
    reference = pr.load_protected_reference(_REPO_ROOT)
    lane = _bound_lane_identity(lane_name)
    report, calls = _execute_bound(
        pr, tmp_path, reference, lane, run_key=f"ci-{lane_name}"
    )
    assert len(calls) == 2
    binding = report["reference_binding"]
    assert binding["status"] == "valid"
    assert binding["lane"] == lane_name
    assert binding["event_name"] == lane["event_name"]
    assert binding["lane_ref"] == (lane.get("ref") or "refs/heads/main")
    assert report["exit_code"] == 0
    assert pr.find_sanitization_problems(report) == []


@pytest.mark.parametrize(
    ("overrides", "expected_code"),
    [
        ({"base_sha": "1" * 40}, "base_revision_mismatch"),
        ({"workflow_sha": None}, "reference_binding_mismatch"),
        ({"workflow_sha": MERGE}, "reference_binding_mismatch"),
        (
            {"manifest_path": "manifests/not-approved.json"},
            "manifest_binding_mismatch",
        ),
    ],
)
def test_bound_first_stage_comparison_fails_closed_before_invocation(
    pr: types.ModuleType,
    tmp_path: Path,
    overrides: dict[str, Any],
    expected_code: str,
) -> None:
    reference = pr.load_protected_reference(_REPO_ROOT)
    report, calls = _execute_bound(pr, tmp_path, reference, **overrides)
    assert calls == []
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["gate_passed"] is False
    assert verdict["reason_code"] in (
        "reference_binding_mismatch",
        "reference_binding_unavailable",
    )
    assert report["exit_code"] == 1
    binding = report["reference_binding"]
    assert binding["status"] == "invalid"
    assert any(problem["code"] == expected_code for problem in binding["problems"])
    assert pr.find_sanitization_problems(report) == []


def test_bound_comparison_fails_closed_on_unverifiable_reference_provenance(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    broken = pr.ProtectedReference(
        identity=None,
        identity_problems=(pr.ReferenceIdentityProblem("reference_missing", "absent"),),
        document=None,
    )
    report, calls = _execute_bound(pr, tmp_path, broken)
    assert calls == []
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "reference_binding_unavailable"
    assert report["exit_code"] == 1
    assert report["reference_binding"]["status"] == "invalid"
    assert any(
        problem["code"] == "reference_unverified"
        for problem in report["reference_binding"]["problems"]
    )

    real = pr.load_protected_reference(_REPO_ROOT)
    mutated_document = copy.deepcopy(dict(real.document))
    mutated_document["measured_reference"].pop("candidate_revision")
    mutated = pr.ProtectedReference(
        identity=real.identity,
        identity_problems=(),
        document=mutated_document,
    )
    report_missing, calls_missing = _execute_bound(pr, tmp_path, mutated)
    assert calls_missing == []
    missing_verdict = _verdict(report_missing)
    assert missing_verdict["status"] == "fail"
    assert missing_verdict["reason_code"] == "reference_binding_unavailable"
    assert any(
        problem["code"] == "reference_provenance_missing"
        for problem in report_missing["reference_binding"]["problems"]
    )
    assert pr.find_sanitization_problems(report) == []
    assert pr.find_sanitization_problems(report_missing) == []


@pytest.mark.parametrize(
    ("mutation", "expected_detail"),
    [
        ("base_manifest_digest", "manifest digest"),
        ("candidate_workflow_sha", "workflow revision"),
        ("candidate_run_id", "run/attempt"),
        ("candidate_event", "event name"),
        ("candidate_lane_identity", "lane identity"),
        ("candidate_ref", "observed ref"),
    ],
)
def test_bound_comparison_rejects_mismatched_arm_result_binding(
    pr: types.ModuleType,
    tmp_path: Path,
    mutation: str,
    expected_detail: str,
) -> None:
    reference = pr.load_protected_reference(_REPO_ROOT)

    def mutate(role: str, document: dict[str, Any]) -> dict[str, Any]:
        if mutation == "base_manifest_digest" and role == "base":
            document["manifest_sha256"] = "f" * 64
        elif mutation == "candidate_workflow_sha" and role == "candidate":
            document["revisions"]["workflow_sha"] = MERGE
        elif mutation == "candidate_run_id" and role == "candidate":
            document["github"]["run_id"] = "999999"
        elif mutation == "candidate_event" and role == "candidate":
            document["github"]["event_name"] = "workflow_dispatch"
        elif mutation == "candidate_lane_identity" and role == "candidate":
            document["revisions"]["lane_identity"] = {
                "lane": "schedule",
                "event_name": "schedule",
                "ref": "refs/heads/other",
            }
        elif mutation == "candidate_ref" and role == "candidate":
            document["github"]["ref"] = "refs/heads/other"
        return document

    report, calls = _execute_bound(pr, tmp_path, reference, mutate=mutate)
    assert len(calls) == 2
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "reference_binding_mismatch"
    assert verdict["gate_passed"] is False
    assert report["exit_code"] == 1
    problems = report["reference_binding"]["problems"]
    assert problems
    assert all(problem["code"] == "arm_binding_mismatch" for problem in problems)
    assert any(expected_detail in problem["detail"] for problem in problems)
    assert pr.find_sanitization_problems(report) == []


def test_bound_comparison_preserves_permitted_fixed_reference_gating(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = _permitted_reference(
        pr, cell_overrides={"p95_full": 100.0}, cell_names=ALL_CELLS
    )
    assert reference.comparison_permitted is True
    report, calls = _execute_bound(
        pr, tmp_path, reference, p95_full=125.0, p95_options=40.0
    )
    assert len(calls) == 2
    verdict = _verdict(report)
    assert verdict["status"] == "regression"
    assert verdict["reason_code"] == "regression_boundary_exceeded"
    assert report["exit_code"] == 1
    matched = report["comparisons"]["matched_base"]
    fixed = report["comparisons"]["fixed_reference"]
    assert matched["verdict"] == "pass"
    assert fixed["verdict"] == "regression"
    assert fixed["gating"] is True
    assert fixed.get("advisory_exception") is None
    assert "fixed_reference" in verdict["reason"]
    assert report["reference_binding"]["status"] == "valid"
    assert pr.find_sanitization_problems(report) == []


def test_bound_comparison_budget_and_cleanup_failures_cannot_pass(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = pr.load_protected_reference(_REPO_ROOT)
    clock = iter([0.0, 9001.0])
    report, calls = _execute_bound(
        pr, tmp_path, reference, monotonic=lambda: next(clock)
    )
    assert calls == []
    verdict = _verdict(report)
    assert verdict["status"] == "fail"
    assert verdict["reason_code"] == "wall_budget_exhausted"
    assert report["exit_code"] == 1
    assert report["reference_binding"]["status"] == "valid"

    def mutate_cleanup(role: str, document: dict[str, Any]) -> dict[str, Any]:
        if role == "candidate":
            document["cleanup"]["passed"] = False
        return document

    cleanup_report, cleanup_calls = _execute_bound(
        pr, tmp_path / "cleanup", reference, mutate=mutate_cleanup
    )
    assert len(cleanup_calls) == 2
    cleanup_verdict = _verdict(cleanup_report)
    assert cleanup_verdict["status"] == "fail"
    assert cleanup_verdict["reason_code"] == "cleanup_failed"
    assert cleanup_report["exit_code"] == 1
    assert cleanup_report["reference_binding"]["status"] == "valid"
    assert pr.find_sanitization_problems(report) == []
    assert pr.find_sanitization_problems(cleanup_report) == []


def test_bound_comparison_keeps_manual_lane_observed_ref_and_run_attempt(
    pr: types.ModuleType, tmp_path: Path
) -> None:
    reference = pr.load_protected_reference(_REPO_ROOT)
    lane = _bound_lane_identity("manual_dispatch")
    report, calls = _execute_bound(pr, tmp_path, reference, lane)
    assert len(calls) == 2
    binding = report["reference_binding"]
    assert binding["status"] == "valid"
    assert binding["lane"] == "manual_dispatch"
    assert binding["event_name"] == "workflow_dispatch"
    assert binding["lane_ref"] == "refs/heads/main"
    assert binding["observed_ref"] == "refs/heads/main"
    assert binding["run"] == {"run_id": "123456", "run_attempt": "2"}
    assert pr.find_sanitization_problems(report) == []


def test_cli_run_first_stage_schedule_uses_bound_comparison(
    pr: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    reference = pr.load_protected_reference(_REPO_ROOT)
    lane = _bound_lane_identity("schedule")
    invoker, calls = _bound_invoker(pr, reference, lane)
    monkeypatch.setattr(pr, "_default_invoke_runner", invoker)
    monkeypatch.setattr(pr, "load_protected_reference", lambda _root: reference)
    output = tmp_path / "comparison.json"
    code = pr.main([
        "run",
        "--candidate-sha",
        CANDIDATE,
        "--base-sha",
        pr.RECORDED_REFERENCE_REVISION,
        "--workflow-sha",
        CANDIDATE,
        "--origin-base",
        str(tmp_path / "qualification-base-origin"),
        "--origin-candidate",
        str(tmp_path / "qualification-origin"),
        "--scratch-root",
        str(tmp_path / "scratch"),
        "--run-key",
        "ci-cli-qual-bound",
        "--invocation-token",
        "a" * 64,
        "--lane",
        "schedule",
        "--event-name",
        "schedule",
        "--lane-ref",
        "refs/heads/main",
        "--envelope",
        "first_stage_approved",
        "--manifest",
        pr.MANIFEST_REL_PATH,
        "--output",
        str(output),
    ])
    assert code == 0
    assert len(calls) == 2
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["reference_binding"]["status"] == "valid"
    assert report["qualification_evidence"]["arms"]["base"]["available"] is True
    assert report["regression_verdict"]["status"] == "pass"
    assert report["target_verdict"]["dia_200ms_p95"]["status"] == "met"
    assert pr.find_sanitization_problems(report) == []
    capsys.readouterr()
