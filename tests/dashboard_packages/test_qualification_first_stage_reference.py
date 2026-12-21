"""Host-native tests for the first-stage manifest, reference and pure oracles.

No Docker stack, hosted Actions run or live service is used here. The tests
validate the committed manifest/reference contract, deterministic CSV/fixture
counts, independent exact oracles, wall-clock independence, statistics rules
and the sanitized cell-result contract.
"""

from __future__ import annotations

import ast
import csv
import hashlib
import importlib.util
import io
import json
import sys
import types
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from mkobi.dashboard_packages.theiss.preprocessing import prepare_source_v2
from mkobi.models.dashboard_query import DashboardPackageQueryResponse
from tests.dashboard_packages import (
    qualification_first_stage_fixture as qf,
    theiss_v2_value_oracle as value_oracle,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_RUNNER_PATH = _REPO_ROOT / ".ai" / "tools" / "qualification_runner.py"
_REGRESSION_TOOL_PATH = _REPO_ROOT / ".ai" / "tools" / "performance_regression.py"
_MANIFEST_REL = (
    "tests/dashboard_packages/fixtures/qualification-first-stage.manifest.yml"
)
_MANIFEST_PATH = _REPO_ROOT / _MANIFEST_REL
_REFERENCE_REL = (
    "tests/dashboard_packages/fixtures/qualification-first-stage.reference.json"
)
_REFERENCE_PATH = _REPO_ROOT / _REFERENCE_REL
_FIXTURE_MODULE_REL = "tests/dashboard_packages/qualification_first_stage_fixture.py"

# Frozen approved reference identity tuple (independent literal pin). Changing
# the protected reference or manifest without an independently reviewed,
# explicitly authorized reseed decision fails this deterministic guard.
APPROVED_REFERENCE_IDENTITY: dict[str, str] = {
    "reference_path": _REFERENCE_REL,
    "reference_content_sha256": (
        "d9167f4d6ab18179b9eba9d705036ba2eb593b6fcb64b962233e7069b14865b5"
    ),
    "reference_schema_version": "mkobi.qualification-reference/v1",
    "fixture_id": "theiss-first-stage-synthetic-v1",
    "recipe_name": "theiss-first-stage-synthetic-v1",
    "recipe_sha256": (
        "6152abea9430d3004ab086fd8bc02cab5024addc23074ceb038a863465767af6"
    ),
    "oracles_sha256": (
        "de4be91709ca886101465ff27ee40503a27063e9f79a31a9279fd635100761fd"
    ),
    "fixture_module_path": _FIXTURE_MODULE_REL,
    "fixture_module_sha256": (
        "2fb3c0aa23b856ee9b14af58939a1e96a582f9bac8de46ef625665b4ccdc4324"
    ),
    "manifest_path": _MANIFEST_REL,
    "manifest_sha256": (
        "780cab456193016d1084627ff6e116cf24db6fb099616da36d18fc99eaaac91b"
    ),
    "manifest_schema_version": "mkobi.qualification-manifest/v1",
    "recorded_revision": "20d87c24c1514b983c980ddde2b84096f77176e6",
    "recorded_workflow": "performance-qualification",
    "recorded_run_id": "50674529338",
    "recorded_run_attempt": "2",
    "reference_status": "completed",
    "capacity_claim": "none",
}


def _load_runner() -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(
        "qualification_runner_510_test", _RUNNER_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {_RUNNER_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def runner() -> types.ModuleType:
    return _load_runner()


@pytest.fixture(scope="module")
def regression_tool() -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(
        "performance_regression_515_test", _REGRESSION_TOOL_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {_REGRESSION_TOOL_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _canonical_lf_sha256(raw: bytes) -> str:
    """Canonical-LF content digest used for the protected identity tuple.

    On a Windows checkout with ``core.autocrlf=true`` the working-tree manifest
    and reference are CRLF while the recorded manifest digest (and the git
    blob) is the LF digest. Canonical LF hashing makes the identity independent
    of the checkout line endings; the recorded reference/manifest values are
    never changed.
    """
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


def _canonical_json_sha256(document: Any) -> str:
    encoded = json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _reference() -> dict[str, Any]:
    return json.loads(_REFERENCE_PATH.read_text(encoding="utf-8"))


# --- Protected reference identity pin guard ---------------------------------


def test_protected_reference_identity_is_pinned_and_runtime_verified(
    regression_tool: types.ModuleType,
) -> None:
    import yaml

    reference = _reference()
    manifest = yaml.safe_load(_MANIFEST_PATH.read_text(encoding="utf-8"))
    measured = reference["measured_reference"]
    hosted = measured["hosted_run"]
    recomputed = {
        "reference_path": _REFERENCE_REL,
        "reference_content_sha256": _canonical_lf_sha256(_REFERENCE_PATH.read_bytes()),
        "reference_schema_version": reference["schema_version"],
        "fixture_id": reference["fixture_id"],
        "recipe_name": reference["recipe"]["name"],
        "recipe_sha256": reference["recipe"]["sha256"],
        "oracles_sha256": _canonical_json_sha256(reference["oracles"]),
        "fixture_module_path": _FIXTURE_MODULE_REL,
        "fixture_module_sha256": _canonical_lf_sha256(
            (_REPO_ROOT / _FIXTURE_MODULE_REL).read_bytes()
        ),
        "manifest_path": _MANIFEST_REL,
        "manifest_sha256": _canonical_lf_sha256(_MANIFEST_PATH.read_bytes()),
        "manifest_schema_version": manifest["schema_version"],
        "recorded_revision": measured["candidate_revision"],
        "recorded_workflow": hosted["workflow"],
        "recorded_run_id": hosted["run_id"],
        "recorded_run_attempt": str(hosted["run_attempt"]),
        "reference_status": reference["reference_status"],
        "capacity_claim": reference["capacity_claim"],
    }
    assert recomputed == APPROVED_REFERENCE_IDENTITY
    # The runtime guard pins the same tuple independently of the fixture file.
    assert dict(regression_tool.REFERENCE_IDENTITY_PIN) == APPROVED_REFERENCE_IDENTITY
    assert (
        measured["manifest"]["sha256"] == APPROVED_REFERENCE_IDENTITY["manifest_sha256"]
    )
    assert reference["recipe"]["sha256"] == qf.recipe_sha256()
    before_reference = _REFERENCE_PATH.read_bytes()
    before_manifest = _MANIFEST_PATH.read_bytes()
    identity, problems = regression_tool.verify_reference_identity(_REPO_ROOT)
    assert problems == ()
    assert identity is not None
    assert (
        identity.content_sha256
        == APPROVED_REFERENCE_IDENTITY["reference_content_sha256"]
    )
    assert identity.manifest_sha256 == APPROVED_REFERENCE_IDENTITY["manifest_sha256"]
    assert identity.oracles_sha256 == APPROVED_REFERENCE_IDENTITY["oracles_sha256"]
    assert (
        identity.fixture_module_sha256
        == APPROVED_REFERENCE_IDENTITY["fixture_module_sha256"]
    )
    # Reading/verifying the reference is never a write.
    assert _REFERENCE_PATH.read_bytes() == before_reference
    assert _MANIFEST_PATH.read_bytes() == before_manifest
    # The 510 reference is initial/noise-rejected; it is never a calibrated baseline.
    assert measured["comparison_permitted"] is False
    assert reference["capacity_claim"] == "none"


# --- Manifest contract through the canonical runner --------------------------


def test_manifest_loads_through_first_stage_loader_with_exact_contract(
    tmp_path: Path, runner: types.ModuleType
) -> None:
    origin = tmp_path / "origin"
    manifest_target = origin / _MANIFEST_REL
    manifest_target.parent.mkdir(parents=True)
    manifest_target.write_bytes(_MANIFEST_PATH.read_bytes())
    repo = tmp_path / "repo"
    repo.mkdir()
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    request = runner.QualificationRequest(
        mode="first-stage",
        revision_sha="a" * 40,
        workflow_sha=None,
        origin=origin,
        manifest=Path(_MANIFEST_REL),
        runner_policy="local",
        repo_root=repo,
        scratch_root=scratch,
        run_key="local-test",
        invocation_token="a" * 64,
    )
    loaded = runner.load_first_stage_manifest(request)
    assert loaded.path == _MANIFEST_REL
    assert loaded.budget_seconds == 5400
    assert loaded.sha256 == hashlib.sha256(_MANIFEST_PATH.read_bytes()).hexdigest()
    assert "revision_sha" not in loaded.document
    assert loaded.document["schema_version"] == "mkobi.qualification-manifest/v1"
    assert loaded.document["mode"] == "first-stage"
    assert loaded.document["recipe"]["name"] == qf.RECIPE_NAME
    assert loaded.document["recipe"]["sha256"] == qf.recipe_sha256()
    assert "revision_sha" not in json.dumps(loaded.document, sort_keys=True)
    expected = [
        ("baseline_1x", "read", 30, 1500),
        ("read_3x", "read", 30, 720),
        ("fresh", "publication", 1, 900),
        ("append", "publication", 1, 900),
        ("concurrent_load", "concurrency", 1, 780),
    ]
    assert [cell.name for cell in loaded.cells] == [item[0] for item in expected]
    for cell, (name, kind, samples, timeout) in zip(
        loaded.cells, expected, strict=True
    ):
        assert cell.kind == kind
        assert cell.samples == samples
        assert cell.scenario is not None
        assert cell.scenario["timeout_seconds"] == timeout
        assert cell.scenario["command"] == [
            "python",
            "tests/dashboard_packages/qualification_first_stage_scenario.py",
            "--cell",
            name,
        ]
    assert sum(item[3] for item in expected) == 4800
    assert _MANIFEST_PATH.stat().st_size <= 512 * 1024


@pytest.mark.parametrize(
    "mutation",
    [
        "revision_sha",
        "extra_cell",
        "budget",
        "recipe_short_sha",
    ],
)
def test_manifest_mutations_are_refused_by_the_runner(
    tmp_path: Path, runner: types.ModuleType, mutation: str
) -> None:
    import yaml

    document = yaml.safe_load(_MANIFEST_PATH.read_text(encoding="utf-8"))
    if mutation == "revision_sha":
        document["revision_sha"] = "a" * 40
    elif mutation == "extra_cell":
        document["cells"].append({
            "name": "ten_x",
            "kind": "read",
            "samples": 1,
            "scenario": {"command": ["python", "-c", "pass"]},
        })
    elif mutation == "budget":
        document["budget_seconds"] = 5500
    elif mutation == "recipe_short_sha":
        document["recipe"]["sha256"] = "abc"
    origin = tmp_path / "origin"
    manifest_target = origin / _MANIFEST_REL
    manifest_target.parent.mkdir(parents=True)
    manifest_target.write_text(yaml.safe_dump(document), encoding="utf-8")
    request = runner.QualificationRequest(
        mode="first-stage",
        revision_sha="a" * 40,
        workflow_sha=None,
        origin=origin,
        manifest=Path(_MANIFEST_REL),
        runner_policy="local",
        repo_root=tmp_path,
        scratch_root=tmp_path,
        run_key="local-test",
        invocation_token="a" * 64,
    )
    with pytest.raises(runner.ManifestError):
        runner.load_first_stage_manifest(request)


# --- Reference contract and digest coupling ---------------------------------


def test_reference_schema_binds_manifest_recipe_and_measured_hosted_reference() -> None:
    reference = _reference()
    assert reference["schema_version"] == "mkobi.qualification-reference/v1"
    assert reference["fixture_id"] == qf.RECIPE_NAME
    assert reference["capacity_claim"] == "none"
    assert reference["reference_status"] == "completed"
    measured = reference["measured_reference"]
    assert isinstance(measured, dict)
    assert measured["capacity_claim"] == "none"
    assert measured["comparison_permitted"] is False
    assert measured["candidate_revision"] == (
        "20d87c24c1514b983c980ddde2b84096f77176e6"
    )
    assert measured["workflow_revision"] == measured["candidate_revision"]
    assert measured["manifest"]["path"] == _MANIFEST_REL
    assert measured["manifest"]["sha256"] == _canonical_lf_sha256(
        _MANIFEST_PATH.read_bytes()
    )
    assert measured["manifest"]["recipe_sha256"] == qf.recipe_sha256()
    assert measured["manifest"]["budget_seconds"] == 5400
    hosted = measured["hosted_run"]
    assert hosted["repository"] == "manicko/mkobi"
    assert hosted["workflow"] == "performance-qualification"
    assert hosted["run_id"] == "50674529338"
    assert hosted["run_attempt"] == 2
    assert hosted["event_name"] == "workflow_dispatch"
    assert hosted["status"] == "passed"
    assert hosted["exit_code"] == 0
    assert hosted["failures"] == []
    assert hosted["blockers"] == []
    assert hosted["artifact"]["name"] == (
        "performance-qualification-first-stage-50674529338-2"
    )
    assert hosted["artifact"]["id"] == "17411017977"
    assert hosted["artifact"]["files_sha256"] == {
        "dispatch.json": (
            "0ab40d9e9da2e4ff8d1746c09a6b6e291f3d82747c4121ce77d59ecd3be9d4f9"
        ),
        "result.json": (
            "e38b9a628848233294c26eb340743fd7ca455fe8e3bbe3718d968cf5ba25bf84"
        ),
        "suitability.json": (
            "caa815afffd8148ba109129ae35727aaa934621dacc2d1421bb0a40dbbe5d5e4"
        ),
    }
    assert measured["runner"]["class"] == "github-hosted"
    assert measured["runner"]["environment"] == "github-hosted"
    assert measured["runner"]["image_os"] == "ubuntu24"
    assert measured["runner"]["image_version"] == "20261129.29.1"
    assert measured["production_parity"]["started_services"] == [
        "db",
        "redis",
        "migrate",
        "app",
        "rq-worker",
    ]
    assert measured["production_parity"]["not_started_services"] == [
        "nginx",
        "queue-metrics",
    ]
    caveat = measured["attempt_1_caveat"]
    assert caveat["run_attempt"] == 1
    assert caveat["status"] == "failed"
    assert caveat["failed_cell"] == "read_3x"
    assert "stack:up_app" in caveat["failure"]
    assert caveat["result_sha256"] == (
        "3400f63c51f7932b7f09468ecc62608c90a515c1447d0f5cba3625c1348fb857"
    )
    assert set(measured["cells"]) == {
        "baseline_1x",
        "read_3x",
        "fresh",
        "append",
        "concurrent_load",
    }
    for cell in measured["cells"].values():
        assert cell["status"] == "passed"
        assert cell["oracle_passed"] is True
        assert cell["cleanup"]["passed"] is True
        assert cell["noise"]["comparison_permitted"] is False
        assert cell["noise"]["cell_status_affected"] is False
    cells = measured["cells"]
    assert cells["baseline_1x"]["shapes"]["full_dashboard"]["median_ms"] == 151.091
    assert cells["baseline_1x"]["shapes"]["full_dashboard"]["p95_ms"] == 253.972
    assert cells["baseline_1x"]["shapes"]["options_only"]["p95_ms"] == 32.967
    assert cells["read_3x"]["shapes"]["full_dashboard"]["p95_ms"] == 369.07
    assert cells["read_3x"]["shapes"]["options_only"]["p95_ms"] == 46.356
    assert cells["fresh"]["shapes"]["full_dashboard"]["p95_ms"] is None
    assert cells["fresh"]["shapes"]["options_only"]["p95_ms"] is None
    assert cells["append"]["shapes"]["full_dashboard"]["p95_ms"] is None
    assert cells["append"]["shapes"]["options_only"]["p95_ms"] is None
    concurrency = cells["concurrent_load"]["concurrency"]
    assert concurrency["total_requests"] == 34
    assert concurrency["window_seconds"] == 7.503
    assert concurrency["aggregate"]["p95_ms"] == 766.93
    assert concurrency["aggregate"]["median_ms"] == 258.843
    assert concurrency["revision_counts"] == {"revision_1": 3, "revision_2": 31}
    assert concurrency["mixed_generation_detected"] is False
    assert cells["baseline_1x"]["noise"]["status"] == "rejected"
    assert cells["read_3x"]["noise"]["status"] == "rejected"
    assert cells["fresh"]["noise"]["status"] == "rejected"
    assert cells["append"]["noise"]["status"] == "rejected"
    assert cells["concurrent_load"]["noise"]["status"] == "stable"
    assert measured["cleanup"]["passed"] is True
    assert measured["cleanup"]["all_cells_cleanup_passed"] is True
    assert measured["cleanup"]["absent"] == {
        "containers": True,
        "networks": True,
        "volumes": True,
    }
    assert "dashboard_id" not in json.dumps(measured)
    assert _REFERENCE_PATH.stat().st_size <= 512 * 1024
    recipe = reference["recipe"]
    assert recipe["name"] == qf.RECIPE_NAME
    assert recipe["version"] == qf.RECIPE_VERSION
    assert recipe["sha256"] == qf.recipe_sha256()
    assert recipe["document"] == qf.recipe_document()
    manifest = {
        "recipe": yaml_safe_load(_MANIFEST_PATH)["recipe"],
    }
    assert manifest["recipe"]["name"] == recipe["name"]
    assert manifest["recipe"]["sha256"] == recipe["sha256"]
    assert reference["oracles"]["canonical_dashboard_id"] == qf.CANONICAL_DASHBOARD_ID
    assert (
        reference["oracles"]["normalization"]
        == "drop only context.reference_date; exact comparison otherwise"
    )
    assert (
        reference["oracles"]["full_dashboard_request"] == qf.FULL_DASHBOARD_REQUEST_BODY
    )
    assert reference["oracles"]["options_request"] == qf.OPTIONS_REQUEST_BODY
    text = _REFERENCE_PATH.read_text(encoding="utf-8")
    for forbidden in (
        "ADMIN_PASSWORD",
        "DATABASE__PASSWORD",
        "MKOBI_APP_PASSWORD",
        "JWT__SECRET_KEY",
        "C:\\\\",
        "/Users/",
        "/home/",
    ):
        assert forbidden not in text


def yaml_safe_load(path: Path) -> dict[str, Any]:
    import yaml

    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def test_reference_oracle_hashes_and_counts_match_the_fixture_builder() -> None:
    reference = _reference()
    oracles = reference["oracles"]
    for name, state, revision in (
        ("fresh_1x", qf.OracleState.FRESH_1X, 1),
        ("read_3x", qf.OracleState.READ_3X, 1),
        ("post_append", qf.OracleState.POST_APPEND, 2),
    ):
        full = qf.expected_full_dashboard_response(
            state,
            dashboard_id=qf.CANONICAL_DASHBOARD_ID,
            published_revision=revision,
        )
        options = qf.expected_options_response(
            state,
            dashboard_id=qf.CANONICAL_DASHBOARD_ID,
            published_revision=revision,
        )
        assert oracles["full_dashboard_sha256"][name] == qf.query_response_sha256(full)
        assert oracles["options_sha256"][name] == qf.query_response_sha256(options)
        assert oracles["coverage"][name] == full["coverage"]
        assert oracles["total_returned_rows"][name] == full["total_returned_rows"]
        assert oracles["chart_row_counts"][name] == {
            chart["chart_id"]: {
                "status": chart["status"],
                "true_row_count": chart["true_row_count"],
                "returned_row_count": chart["returned_row_count"],
                "groups": [group["id"] for group in chart["groups"]],
            }
            for chart in full["charts"]
        }


def test_reference_targets_unmeasured_axes_and_protocol_are_honest() -> None:
    reference = _reference()
    targets = reference["target_provenance"]
    assert targets["dia_200ms_p95"]["target_ms"] == 200.0
    assert targets["dia_200ms_p95"]["status"] == "met"
    assert targets["dia_200ms_p95"]["bounded_fixture_only"] is True
    assert targets["dia_200ms_p95"]["observed_p95_ms"] == {
        "baseline_1x": 32.967,
        "read_3x": 46.356,
    }
    assert "269,892-row" in targets["dia_200ms_p95"]["note"]
    assert targets["obj_011_c1_10x_30s"]["status"] == "unmeasured"
    assert targets["obj_011_c2_refusal"]["status"] == "unmeasured"
    assert reference["oracles"]["refusal"]["refusal_status"] == "unmeasured"
    assert "caps not relaxed" in reference["oracles"]["refusal"]["reason"]
    assert targets["task_362"] == "blocked"
    measured = reference["measured_reference"]
    assert measured["targets"]["dia_200ms_p95"]["status"] == "met"
    assert measured["targets"]["dia_200ms_p95"]["target_ms"] == 200.0
    assert measured["targets"]["obj_011_c1_10x_30s"]["status"] == "unmeasured"
    assert measured["targets"]["obj_011_c2_refusal"]["status"] == "unmeasured"
    assert measured["targets"]["task_362"] == "blocked"
    assert measured["noise_summary"]["comparison_permitted"] is False
    protocol = reference["protocol"]
    assert protocol["budget_seconds"] == 5400
    assert protocol["cell_timeouts_seconds"] == {
        "baseline_1x": 1500,
        "read_3x": 720,
        "fresh": 900,
        "append": 900,
        "concurrent_load": 780,
    }
    sampling = protocol["sampling"]
    assert sampling["read_warmups"] == 3
    assert sampling["read_measured_samples"] == 30
    assert sampling["min_p95_samples"] == 15
    assert sampling["p95_method"] == "nearest_rank_ceil_0.95n"
    assert protocol["noise"]["max_drift_fraction"] == 0.05
    assert protocol["noise"]["aa_method"] == qf.AA_METHOD
    assert protocol["noise"]["comparison_permitted"] is False
    assert protocol["noise"]["cell_status_affected"] is False
    assert (
        protocol["resource_sampling"]["method"]
        == "docker_stats_no_stream_periodic_background_thread"
    )
    assert protocol["resource_sampling"]["interval_seconds"] == 5.0
    assert protocol["authentication"]["login_attempts_per_cell"] == 1
    assert protocol["authentication"]["rate_limit_retry"] is False
    assert protocol["capacity_claim"] == "none"
    assert protocol["sql_counters"]["live_statement_counts"] == "unavailable"
    unmeasured = set(protocol["unmeasured_axes"])
    for axis in (
        "obj_011_c1_10x_30s",
        "obj_011_c2_exact_cardinality_refusal",
        "distinct_cardinality_growth",
        "period_growth",
        "overlap_confirmation",
        "repeated_append",
        "soak_and_sustained_load",
        "export_render_apply_browser",
        "full_cartesian_matrix",
        "capacity_extrapolation",
    ):
        assert axis in unmeasured
    caps = protocol["production_parity"]
    assert caps["postgres_major"] == 18
    assert caps["max_connections"] == 100
    assert caps["superuser_reserved_connections"] == 3
    assert reference["oracles"]["refusal"]["unchanged_caps"] == {
        "max_rows_per_graph": 2000,
        "max_rows_total": 20000,
        "max_graphs_per_dashboard": 50,
        "managed_query_timeout_seconds": 30,
        "managed_query_teardown_grace_seconds": 3.0,
    }
    assert reference["fixture"]["variants"]["1x"]["batch_counts"] == {
        "source_rows": 2880,
        "eligible_rows": 2880,
        "excluded_rows": 0,
        "aggregate_rows": 23040,
    }
    assert reference["fixture"]["variants"]["3x"]["batch_counts"] == {
        "source_rows": 8640,
        "eligible_rows": 8640,
        "excluded_rows": 0,
        "aggregate_rows": 69120,
    }
    assert reference["fixture"]["variants"]["append"]["batch_counts"] == {
        "source_rows": 1440,
        "eligible_rows": 1440,
        "excluded_rows": 0,
        "aggregate_rows": 11520,
    }
    assert reference["fixture"]["states"]["post_append"]["stored_counts"] == {
        "graphs": 8,
        "rows_per_graph": 4320,
        "total_rows": 34560,
    }


# --- Deterministic fixture recipe -------------------------------------------


def test_member_csv_bytes_are_deterministic_and_header_correct() -> None:
    for variant in qf.FixtureVariant:
        first = qf.generate_members(variant)
        second = qf.generate_members(variant)
        assert first == second
        assert len(first) == 2
        spec = qf.variant_spec(variant)
        reference_digests = _reference()["fixture"]["variants"][variant.value][
            "member_digests"
        ]
        for filename, payload in first:
            assert qf.sha256_bytes(payload) == reference_digests[filename]
            text = payload.decode("utf-8")
            lines = text.splitlines()
            assert lines[0].split(";") == list(qf.CSV_HEADERS)
            assert len(lines) == 1 + spec.facts_per_member
            for row in lines[1:]:
                fields = row.split(";")
                assert len(fields) == len(qf.CSV_HEADERS)
                assert fields[0] == "YES"
                assert fields[6] == "10,0"
                assert fields[7] == "5,0"
                assert fields[8] == "20,0"
                assert fields[9] == "8,0"
                assert fields[-1] == "1,0"
            audience = qf.MEMBER_FILES[0 if filename == "member-a.csv" else 1][1]
            rows = list(csv.DictReader(io.StringIO(text), delimiter=qf.CSV_DELIMITER))
            assert rows and all(row["targetAudience"] == audience for row in rows)
            assert {row["researchDate"].split("-")[0] for row in rows} == (
                {"2024"} if variant is qf.FixtureVariant.APPEND else {"2025", "2026"}
            )


def test_fixture_counts_cardinalities_and_member_split_match_the_recipe() -> None:
    assert len(qf.BASE_DATES) == 180
    assert len(qf.APPEND_DATES) == 90
    assert set(qf.BASE_DATES).isdisjoint(qf.APPEND_DATES)
    assert all(day.startswith("2024-") for day in qf.APPEND_DATES)
    assert qf.expected_batch_counts(qf.FixtureVariant.BASE) == {
        "source_rows": 2880,
        "eligible_rows": 2880,
        "excluded_rows": 0,
        "aggregate_rows": 23040,
    }
    assert qf.expected_batch_counts(qf.FixtureVariant.TRIPLE) == {
        "source_rows": 8640,
        "eligible_rows": 8640,
        "excluded_rows": 0,
        "aggregate_rows": 69120,
    }
    assert qf.expected_batch_counts(qf.FixtureVariant.APPEND) == {
        "source_rows": 1440,
        "eligible_rows": 1440,
        "excluded_rows": 0,
        "aggregate_rows": 11520,
    }
    assert qf.expected_member_counts(qf.FixtureVariant.BASE)[0] == {
        "source_rows": 1440,
        "eligible_rows": 1440,
        "excluded_rows": 0,
        "aggregate_rows": 11520,
    }
    assert qf.expected_member_counts(qf.FixtureVariant.TRIPLE)[0] == {
        "source_rows": 4320,
        "eligible_rows": 4320,
        "excluded_rows": 0,
        "aggregate_rows": 34560,
    }
    assert qf.expected_member_counts(qf.FixtureVariant.APPEND)[0] == {
        "source_rows": 720,
        "eligible_rows": 720,
        "excluded_rows": 0,
        "aggregate_rows": 5760,
    }
    expected_distinct = {
        "dates": 180,
        "audiences": 2,
        "categories": 4,
        "advertisers": 2,
        "brands": 8,
        "segments": {
            "duration_seconds": 5,
            "ad_type": 4,
            "distribution": 3,
            "prime_status": 2,
            "position": 4,
            "channel": 4,
        },
    }
    assert qf.expected_distinct_counts(qf.FixtureVariant.BASE) == expected_distinct
    assert qf.expected_distinct_counts(qf.FixtureVariant.TRIPLE) == expected_distinct
    assert qf.expected_distinct_counts(qf.FixtureVariant.APPEND)["dates"] == 90
    assert qf.expected_stored_counts(qf.FixtureVariant.BASE, post_append=True) == {
        "graphs": 8,
        "rows_per_graph": 4320,
        "total_rows": 34560,
    }
    assert qf.expected_stored_counts(qf.FixtureVariant.TRIPLE) == {
        "graphs": 8,
        "rows_per_graph": 8640,
        "total_rows": 69120,
    }
    # 3x adds three category variants per brand at fixed distinct cardinality.
    records = qf.fact_records(qf.FixtureVariant.TRIPLE)
    assert len(records) == 8640
    per_key: dict[tuple[str, str, str], set[str]] = {}
    for record in records:
        key = (record["date"], record["audience"], record["brand"])
        per_key.setdefault(key, set()).add(record["category"])
    assert len(per_key) == 2880
    assert all(len(categories) == 3 for categories in per_key.values())


# --- Independent oracle values and wall-clock independence ------------------


def _charts(response: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {chart["chart_id"]: chart for chart in response["charts"]}


def _row_value(row: dict[str, Any], key: str = "value") -> float:
    return float(row["values"][key]["value"])


def test_fresh_1x_oracle_pins_hand_derived_chart_and_option_values() -> None:
    full = qf.expected_full_dashboard_response(qf.OracleState.FRESH_1X)
    charts = _charts(full)
    assert set(charts) == set(qf.CHART_ORDER)
    assert all(chart["status"] == "complete" for chart in charts.values())
    g01 = charts["annual-brand-volume"]
    rows = {
        (row["key"]["year"], row["key"]["group"]): _row_value(row)
        for row in g01["rows"]
    }
    for year in (2025, 2026):
        assert rows[(year, "brand:B01")] == 900.0
        assert rows[(year, "brand:B02")] == 900.0
        assert rows[(year, "others")] == 5400.0
    assert [a["value"]["value"] for a in g01["annotations"]] == [7200.0, 7200.0]
    g02 = charts["annual-brand-share"]
    share_rows = {
        (row["key"]["year"], row["key"]["group"]): _row_value(row, "share")
        for row in g02["rows"]
    }
    assert share_rows[(2025, "brand:B01")] == 0.125
    assert share_rows[(2025, "brand:B02")] == 0.125
    assert share_rows[(2025, "others")] == 0.75
    g03 = charts["brand-year-comparison"]
    assert g03["comparable_ytd"]["cutoff"] == "2026-03-31"
    assert [
        (w["year"], w["start"], w["end"]) for w in g03["comparable_ytd"]["windows"]
    ] == [
        (2025, "2025-01-01", "2025-03-31"),
        (2026, "2026-01-01", "2026-03-31"),
    ]
    g04 = charts["weekly-brand-comparison"]
    assert g04["true_row_count"] == 84
    first = {
        (r["key"]["iso_year"], r["key"]["iso_week"], r["key"]["group"]): _row_value(r)
        for r in g04["rows"][:3]
    }
    assert first[(2025, 1, "brand:B01")] == 50.0
    assert first[(2025, 1, "others")] == 300.0
    comparison = {
        (r["key"]["iso_year"], r["key"]["iso_week"], r["key"]["group"]): r["values"][
            "prior"
        ]
        for r in g04["comparisons"]
    }
    assert comparison[(2025, 1, "brand:B01")]["reason"] == "no_prior_data"
    assert comparison[(2026, 14, "brand:B01")]["value"] == 80.0
    assert g04["annotations"][0]["value"]["value"] == 400.0
    g05 = charts["duration-mix"]
    assert g05["true_row_count"] == 15
    assert all(_row_value(row) in (180.0, 1080.0) for row in g05["rows"])
    assert all(_row_value(row, "share") == 0.2 for row in g05["rows"])
    assert [a["value"]["value"] for a in g05["annotations"]] == [10.0, 10.0, 10.0]
    g10 = charts["channel-mix"]
    assert g10["segment_order"] == ["C1", "C2", "C3", "C4"]
    g11 = charts["weekly-weight-scatter"]
    assert g11["rows"] == []
    assert g11["true_row_count"] == 2
    assert g11["returned_row_count"] == 2
    point = g11["profile_scatter"]["points"][0]
    assert point["total_rating"] == 900.0
    assert point["observed_weeks"] == 14
    assert point["aww"] == pytest.approx(900.0 / 14)
    assert g11["profile_scatter"]["x_center"]["value"] == 14.0
    assert g11["profile_scatter"]["y_center"]["value"] == pytest.approx(7200.0 / 112)
    assert g11["metric_coverage"]["ratio_observed_weeks"] == 28
    assert full["coverage"] == {
        "coverage": "observed_only",
        "observed_start": "2025-01-01",
        "observed_end": "2026-03-31",
        "observed_date_count": 180,
        "observed_gaps": True,
    }
    assert full["total_returned_rows"] == sum(
        chart["returned_row_count"] for chart in full["charts"]
    )
    assert full["output_limit_reached"] is False
    assert full["entity_scope"] == {
        "dimension_mode": "brand",
        "category_ids": [],
        "entity_ids": ["B01", "B02"],
    }
    assert full["options"] == []
    options = qf.expected_options_response(qf.OracleState.FRESH_1X)
    assert options["charts"] == []
    pages = {page["control_id"]: page for page in options["options"]}
    assert list(pages) == list(qf.OPTIONS_CONTROL_ORDER)
    assert [value["value"] for value in pages["category"]["values"]] == [
        "C1",
        "C2",
        "C3",
        "C4",
    ]
    assert pages["audience"]["total_count"] == 1
    assert [value["value"] for value in pages["audience"]["values"]] == ["A2"]
    assert pages["audience"]["validity"]["valid"] == ["A1"]
    assert [value["value"] for value in pages["entity_ids"]["values"]] == list(
        qf.BRANDS
    )
    assert [value["value"] for value in pages["profile-year"]["values"]] == [
        "2025",
        "2026",
    ]
    assert pages["profile-year"]["validity"]["valid"] == ["2026"]
    assert [value["value"] for value in pages["period"]["values"]] == [
        "2025-01-01",
        "2026-03-31",
    ]
    assert pages["rating"]["total_count"] == 0
    assert pages["rating"]["values"] == []
    assert [value["value"] for value in pages["dimension_mode"]["values"]] == [
        "brand",
        "advertiser",
    ]
    assert pages["dimension_mode"]["validity"]["valid"] == ["brand"]
    assert options["coverage"]["coverage"] == "uncomputed"
    assert options["total_returned_rows"] == 0
    assert options["output_limit_reached"] is False


def test_3x_and_post_append_oracles_scale_exactly_and_keep_scope_limits() -> None:
    fresh_charts = _charts(qf.expected_full_dashboard_response(qf.OracleState.FRESH_1X))
    triple_charts = _charts(qf.expected_full_dashboard_response(qf.OracleState.READ_3X))
    fresh_rows = {
        (row["key"]["year"], row["key"]["group"]): _row_value(row)
        for row in fresh_charts["annual-brand-volume"]["rows"]
    }
    triple_rows = {
        (row["key"]["year"], row["key"]["group"]): _row_value(row)
        for row in triple_charts["annual-brand-volume"]["rows"]
    }
    assert triple_rows == {key: value * 3 for key, value in fresh_rows.items()}
    fresh_share = {
        (row["key"]["year"], row["key"]["group"]): _row_value(row, "share")
        for row in fresh_charts["annual-brand-share"]["rows"]
    }
    triple_share = {
        (row["key"]["year"], row["key"]["group"]): _row_value(row, "share")
        for row in triple_charts["annual-brand-share"]["rows"]
    }
    assert triple_share == fresh_share
    assert (
        triple_charts["annual-brand-volume"]["metric_coverage"]["observed_facts"]
        == 4320
    )
    assert triple_charts["duration-mix"]["metric_coverage"]["observed_facts"] == 2160
    assert (
        triple_charts["weekly-weight-scatter"]["metric_coverage"]["observed_facts"]
        == 540
    )
    assert triple_charts["weekly-weight-scatter"]["profile_scatter"]["points"][0][
        "aww"
    ] == pytest.approx(2700 / 14)
    assert (
        triple_charts["weekly-weight-scatter"]["profile_scatter"]["x_center"]["value"]
        == 14.0
    )
    assert triple_charts["weekly-weight-scatter"]["profile_scatter"]["y_center"][
        "value"
    ] == pytest.approx(21600 / 112)

    post = qf.expected_full_dashboard_response(qf.OracleState.POST_APPEND)
    post_charts = _charts(post)
    post_rows = {
        (row["key"]["year"], row["key"]["group"]): _row_value(row)
        for row in post_charts["annual-brand-volume"]["rows"]
    }
    for year in (2024, 2025, 2026):
        assert post_rows[(year, "brand:B01")] == 900.0
        assert post_rows[(year, "brand:B02")] == 900.0
        assert post_rows[(year, "others")] == 5400.0
    assert post_charts["annual-brand-volume"]["true_row_count"] == 9
    assert (
        post_charts["annual-brand-volume"]["metric_coverage"]["observed_facts"] == 2160
    )
    for chart_id in (
        "duration-mix",
        "ad-type-mix",
        "distribution-mix",
        "prime-mix",
        "position-mix",
        "channel-mix",
        "weekly-weight-scatter",
    ):
        assert post_charts[chart_id] == fresh_charts[chart_id]
    assert post_charts["weekly-brand-comparison"]["true_row_count"] == 123
    prior_2025_week1 = next(
        row
        for row in post_charts["weekly-brand-comparison"]["comparisons"]
        if row["key"] == {"iso_year": 2025, "iso_week": 1, "group": "brand:B01"}
    )
    assert prior_2025_week1["values"]["prior"]["value"] == 560.0
    prior_2025_week14 = next(
        row
        for row in post_charts["weekly-brand-comparison"]["comparisons"]
        if row["key"] == {"iso_year": 2025, "iso_week": 14, "group": "brand:B01"}
    )
    assert prior_2025_week14["values"]["prior"]["reason"] == "no_prior_data"
    assert post["coverage"]["observed_start"] == "2024-01-01"
    assert post["coverage"]["observed_date_count"] == 270
    options = qf.expected_options_response(
        qf.OracleState.POST_APPEND, published_revision=2
    )
    pages = {page["control_id"]: page for page in options["options"]}
    assert [value["value"] for value in pages["period"]["values"]] == [
        "2024-01-01",
        "2026-03-31",
    ]
    assert [value["value"] for value in pages["profile-year"]["values"]] == [
        "2024",
        "2025",
        "2026",
    ]
    assert options["generation"]["published_revision"] == 2


def test_oracle_is_wall_clock_independent_and_comparison_is_exact() -> None:
    early = qf.expected_full_dashboard_response(
        qf.OracleState.FRESH_1X, reference_date="2020-01-01"
    )
    late = qf.expected_full_dashboard_response(
        qf.OracleState.FRESH_1X, reference_date="2030-12-31"
    )
    assert early["charts"] == late["charts"]
    assert qf.compare_query_response(early, late) == []
    assert "reference_date" not in qf.normalize_query_response(early)["context"]
    assert "reference_date" in early["context"]
    mutated = json.loads(json.dumps(late))
    mutated["charts"][0]["rows"][0]["values"]["value"]["value"] = 900.1
    mismatch = qf.compare_query_response(early, mutated)
    assert mismatch and "rows[0]" in mismatch[0]
    other_field = json.loads(json.dumps(late))
    other_field["context"]["business_timezone"] = "Europe/Podgorica"
    assert qf.compare_query_response(early, other_field)
    options_early = qf.expected_options_response(
        qf.OracleState.FRESH_1X, reference_date="2020-01-01"
    )
    options_late = qf.expected_options_response(
        qf.OracleState.FRESH_1X, reference_date="2030-12-31"
    )
    assert qf.compare_query_response(options_early, options_late) == []


def test_historical_value_oracle_independently_matches_g01_annual_totals() -> None:
    rows: list[dict[str, str]] = []
    for _filename, payload in qf.generate_members(qf.FixtureVariant.BASE):
        reader = csv.DictReader(
            io.StringIO(payload.decode("utf-8")), delimiter=qf.CSV_DELIMITER
        )
        rows.extend(reader)
    source = value_oracle.raw_to_source(pl.DataFrame(rows))
    ctx = value_oracle.OracleContext(
        audience="A1",
        measure="RtgPerSum",
        entity_mode="brand",
        entity_selection=("B01", "B02"),
        reference_date=date(2026, 3, 31),
    )
    spec = dict(value_oracle.STANDARD_CHARTS["G01"])
    _, expectation = value_oracle.expected_chart(spec, source, ctx)
    independently_derived = {
        (int(row.key["year"]), str(row.key["group"])): float(row.value.value)
        for row in expectation.rows
    }
    charts = _charts(qf.expected_full_dashboard_response(qf.OracleState.FRESH_1X))
    first_party = {
        (int(row["key"]["year"]), str(row["key"]["group"])): _row_value(row)
        for row in charts["annual-brand-volume"]["rows"]
    }
    assert independently_derived == first_party


# --- Statistics and result contract -----------------------------------------


def test_stats_match_runner_nearest_rank_and_refuse_small_p95(
    runner: types.ModuleType,
) -> None:
    samples = [
        float(value)
        for value in (
            13,
            17,
            11,
            19,
            23,
            29,
            31,
            7,
            5,
            41,
            37,
            43,
            47,
            53,
            59,
            61,
            67,
            71,
            73,
            79,
            83,
            89,
            97,
            101,
            103,
            107,
            109,
            113,
            127,
            131,
        )
    ]
    ours = qf.run_stats(samples)
    theirs = runner.run_stats(samples)
    for key in (
        "count",
        "median_ms",
        "p95_ms",
        "min_ms",
        "max_ms",
        "spread_ms",
    ):
        assert ours[key] == theirs[key]
    assert ours["p95_method"] == qf.P95_METHOD
    # The A/A drift is temporal/pair-interleaved, not sorted dispersion.
    assert ours["aa_method"] == qf.AA_METHOD
    assert "chronological_half_median_drift_fraction" in ours
    assert "pair_interleaved_aa_drift_fraction" in ours
    small = qf.run_stats(samples[:14])
    assert small["p95_ms"] is None
    assert small["p95_method"] == "not_computed_below_15_samples"
    assert small["median_ms"] is not None
    unavailable = qf.run_stats([1.0, float("nan")])
    assert unavailable["unavailable"] == "timing_statistics_unavailable"
    assert qf.run_stats([]) == {"count": 0}


def test_temporal_aa_probe_ignores_alternating_order_artifact_and_catches_drift() -> (
    None
):
    alternating = [94.0, 106.0] * 15
    probe = qf.temporal_aa_probe(alternating)
    assert probe["available"] is True
    # Raw chronological splitting is parity-sensitive on exact alternation.
    assert probe["chronological_half_median_drift_fraction"] == pytest.approx(0.12)
    # The duplicate-pair interleaved A/A decision cancels the alternation artifact.
    assert probe["pair_interleaved_aa_drift_fraction"] == 0.0
    assert probe["aa_median_drift_fraction"] == 0.0
    stats = qf.run_stats(alternating)
    assert stats["aa_median_drift_fraction"] == 0.0
    assert stats["p95_ms"] is not None

    trend = [100.0 + 2.0 * index for index in range(30)]
    trend_probe = qf.temporal_aa_probe(trend)
    assert trend_probe["aa_median_drift_fraction"] > qf.NOISE_MAX_DRIFT_FRACTION
    assert (
        trend_probe["pair_interleaved_aa_drift_fraction"] > qf.NOISE_MAX_DRIFT_FRACTION
    )

    duplicate = qf.duplicate_interleaved_aa_drift([100.0] * 10, [120.0] * 10)
    assert duplicate["available"] is True
    assert duplicate["aa_median_drift_fraction"] == pytest.approx(20.0 / 110.0)
    same = qf.duplicate_interleaved_aa_drift([100.0] * 10, [100.0] * 10)
    assert same["aa_median_drift_fraction"] == 0.0


def test_expected_responses_round_trip_through_closed_query_response_model() -> None:
    for state, revision in (
        (qf.OracleState.FRESH_1X, 1),
        (qf.OracleState.READ_3X, 1),
        (qf.OracleState.POST_APPEND, 2),
    ):
        for payload in (
            qf.expected_full_dashboard_response(
                state,
                dashboard_id=qf.CANONICAL_DASHBOARD_ID,
                published_revision=revision,
            ),
            qf.expected_options_response(
                state,
                dashboard_id=qf.CANONICAL_DASHBOARD_ID,
                published_revision=revision,
            ),
        ):
            validated = DashboardPackageQueryResponse.model_validate(payload)
            dumped = validated.model_dump(mode="json")
            assert qf.compare_query_response(payload, dumped) == []


def test_generated_members_are_accepted_by_production_theiss_preprocessing() -> None:
    for variant in qf.FixtureVariant:
        rows: list[dict[str, str]] = []
        for _filename, payload in qf.generate_members(variant):
            rows.extend(
                csv.DictReader(
                    io.StringIO(payload.decode("utf-8")),
                    delimiter=qf.CSV_DELIMITER,
                )
            )
        prepared = prepare_source_v2(pl.DataFrame(rows).lazy()).collect()
        spec = qf.variant_spec(variant)
        assert prepared.height == spec.facts
        assert set(prepared["audience"].to_list()) == set(qf.AUDIENCES)
        assert set(prepared["brand"].to_list()) == set(qf.BRANDS)
        assert set(prepared["category"].to_list()) == set(qf.CATEGORIES)
        assert set(prepared["channel"].to_list()) == set(qf.SEGMENT_VALUES["channel"])
        assert set(prepared["duration_seconds"].to_list()) == {
            10.0,
            20.0,
            30.0,
            40.0,
            50.0,
        }
        assert prepared["RtgPerSum"].min() == 10.0
        assert prepared["StandSalesRtgPerSum"].max() == 8.0


def test_cell_result_builder_sanitizes_bounds_and_writes_atomically(
    tmp_path: Path,
) -> None:
    document = qf.build_cell_result(
        cell="baseline_1x",
        status="passed",
        metrics={
            "capacity_claim": "none",
            "bad_float": float("nan"),
            "bad_int": 1 << 80,
            "secret": "value-abcdef",
        },
        oracles={"correctness": {"passed": True, "checks": []}},
        notes=["done secret-abcdef"],
        noise={"capacity_claim": "none"},
        secrets=["secret-abcdef", "secret-abcdef"],
    )
    assert set(document) <= set(qf.ALLOWED_CELL_RESULT_KEYS)
    assert document["schema_version"] == "mkobi.qualification-cell/v1"
    assert document["metrics"]["bad_float"] == {"unavailable": "non_finite"}
    assert document["metrics"]["bad_int"] == {"unavailable": "int_range"}
    assert "secret-abcdef" not in json.dumps(document)
    assert document["notes"] == ["done [redacted]"]
    output = tmp_path / "nested" / "result.json"
    encoded = qf.write_cell_result(output, document)
    assert output.read_bytes() == encoded
    assert not (output.parent / f".{output.name}.tmp").exists()
    assert json.loads(output.read_text(encoding="utf-8")) == document
    blocked = qf.build_cell_result(
        cell="fresh",
        status="blocked",
        blockers=[{"code": "x", "detail": "y", "owner": "510"}],
    )
    assert blocked["blockers"][0]["owner"] == "510"
    with pytest.raises(qf.CellResultError):
        qf.build_cell_result(cell="unknown", status="passed")
    with pytest.raises(qf.CellResultError):
        qf.build_cell_result(cell="fresh", status="weird")
    with pytest.raises(qf.CellResultError):
        qf.build_cell_result(
            cell="fresh",
            status="passed",
            blockers=[{"code": "x"}],
        )
    with pytest.raises(qf.CellResultError):
        qf.build_cell_result(
            cell="fresh",
            status="passed",
            metrics={"huge": "x" * (1024 * 1024)},
        )
    invalid = dict(document)
    invalid["unexpected"] = True
    with pytest.raises(qf.CellResultError):
        qf.validate_cell_result(invalid)


def test_fixture_module_import_boundary_is_pure() -> None:
    source = Path(qf.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
    assert modules
    for forbidden in ("mkobi", "tests", "httpx", "sqlalchemy", "polars"):
        assert not [
            name
            for name in modules
            if name == forbidden or name.startswith(forbidden + ".")
        ], forbidden
    allowed_roots = {
        "__future__",
        "collections",
        "dataclasses",
        "datetime",
        "enum",
        "functools",
        "hashlib",
        "json",
        "math",
        "pathlib",
        "typing",
        "uuid",
    }
    for module in modules:
        assert module.split(".")[0] in allowed_roots, module
