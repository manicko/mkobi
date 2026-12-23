"""Policy and shape tests for the performance qualification lane.

The lane is a Product Owner-controlled GitHub Actions workflow: manual
``workflow_dispatch`` on an approved revision and the approved weekly schedule
(Monday 06:17 UTC, cron ``17 6 * * 1``), standard hosted Ubuntu, read-only
permissions, pinned actions, bounded timeout and artifact retention, a single
corrected revision with a disposable origin, and a production-parity compose
override that never relaxes production pins. These tests grade the committed
files without running Actions or Docker.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import types
from pathlib import Path
from typing import Any

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parents[1]
_WORKFLOW_PATH = _REPO_ROOT / ".github" / "workflows" / "performance-qualification.yml"
_QUALIFICATION_COMPOSE = _REPO_ROOT / "docker" / "docker-compose.qualification.yml"
_PRODUCTION_COMPOSE = _REPO_ROOT / "docker" / "docker-compose.yml"
_RUNNER_PATH = _REPO_ROOT / ".ai" / "tools" / "qualification_runner.py"

_PINNED_ACTIONS = {
    "actions/checkout": "fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09",
    "astral-sh/setup-uv": "36300bab3f61b84e19f32b6bd26b7897f3c7e951",
    "actions/upload-artifact": "cf430e030ddbb5b0abf93d22962f4752f3646cd9",
}

_ALLOWED_DISPATCH_ERROR_CODES = {
    "event_payload_unavailable",
    "event_name_invalid",
    "mode_invalid",
    "revision_sha_invalid",
    "dispatch_sha_invalid",
    "manifest_path_unexpected",
    "manifest_path_invalid",
    "revision_dispatch_mismatch",
    "schedule_ref_invalid",
}

_APPROVED_SCHEDULE_CRON = "17 6 * * 1"
_APPROVED_SCHEDULE_REF = "refs/heads/main"
_APPROVED_FIRST_STAGE_MANIFEST = (
    "tests/dashboard_packages/fixtures/qualification-first-stage.manifest.yml"
)

_MANIFEST_PATH_CASES = [
    ("manifest.json", True),
    ("manifests/first-stage.yaml", True),
    ("a/b/c.yml", True),
    ("manifest.JSON", True),
    ("manifests/.yaml", False),
    (".json", False),
    ("../manifest.json", False),
    ("manifests/../manifest.json", False),
    ("/absolute/manifest.json", False),
    ("manifests//manifest.json", False),
    ("manifests/./manifest.json", False),
    ("./manifest.json", False),
    ("manifests/", False),
    ("manifests\\manifest.json", False),
    ("manifests/manifest:1.json", False),
    ("manifests/manifest.txt", False),
    ("x" * 1020 + ".json", False),
]


def _load_runner() -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(
        "qualification_runner_contract", _RUNNER_PATH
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
def workflow() -> dict[str, Any]:
    document = yaml.safe_load(_WORKFLOW_PATH.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def _triggers(workflow: dict[str, Any]) -> dict[str, Any]:
    # PyYAML resolves the unquoted YAML 1.1 key ``on`` as boolean true.
    triggers = workflow.get("on", workflow.get(True))
    assert isinstance(triggers, dict)
    return triggers


def _job(workflow: dict[str, Any]) -> dict[str, Any]:
    jobs = workflow["jobs"]
    assert isinstance(jobs, dict) and len(jobs) == 1
    return next(iter(jobs.values()))


def _steps(workflow: dict[str, Any]) -> list[dict[str, Any]]:
    steps = _job(workflow)["steps"]
    assert isinstance(steps, list)
    return steps


def _step_run_texts(workflow: dict[str, Any]) -> str:
    return "\n".join(str(step.get("run", "")) for step in _steps(workflow))


def test_workflow_is_manual_dispatch_and_approved_weekly_schedule_with_bounded_inputs(
    workflow: dict[str, Any],
) -> None:
    triggers = _triggers(workflow)
    assert set(triggers) == {"workflow_dispatch", "schedule"}
    # No pull_request, push, release or other trigger is authorized.
    for forbidden in ("pull_request", "push", "release", "pull_request_target"):
        assert forbidden not in triggers
    assert triggers["schedule"] == [{"cron": _APPROVED_SCHEDULE_CRON}]
    dispatch = triggers["workflow_dispatch"]
    inputs = dispatch["inputs"]
    assert set(inputs) == {"mode", "revision_sha", "manifest_path"}
    mode = inputs["mode"]
    assert mode["type"] == "choice"
    assert mode["default"] == "smoke"
    assert mode["options"] == ["smoke", "first-stage"]
    revision = inputs["revision_sha"]
    assert revision["required"] is True
    assert revision["type"] == "string"
    assert "default" not in revision
    manifest = inputs["manifest_path"]
    assert manifest["required"] is False
    assert manifest["type"] == "string"
    assert manifest.get("default", "") == ""


def test_workflow_schedule_and_release_authority_contract(
    workflow: dict[str, Any],
) -> None:
    job = _job(workflow)
    assert job["runs-on"] == "ubuntu-24.04"
    assert job["timeout-minutes"] == 120
    triggers = _triggers(workflow)
    assert triggers["schedule"] == [{"cron": _APPROVED_SCHEDULE_CRON}]
    # The scheduled run always uses the fixed first-stage scope and approved
    # manifest; no matrix or separate periodic-testing framework exists.
    assert set(workflow["jobs"]) == {"performance-qualification"}
    assert "strategy" not in job
    dispatch_step = next(
        step
        for step in _steps(workflow)
        if "Validate dispatch inputs" in step.get("name", "")
    )
    run_text = str(dispatch_step["run"])
    assert '"tests/dashboard_packages/fixtures/"' in run_text
    assert '"qualification-first-stage.manifest.yml"' in run_text
    assert (_REPO_ROOT / _APPROVED_FIRST_STAGE_MANIFEST).is_file()
    assert f'"{_APPROVED_SCHEDULE_REF}"' in run_text
    assert 'mode = "first-stage"' in run_text
    assert "workflow_dispatch" in run_text and "schedule" in run_text
    text = _WORKFLOW_PATH.read_text(encoding="utf-8")
    assert "R513-SCHEDULE-AUTHORITY" in text
    assert "R513-HOSTED-ACTIONS" in text
    assert "Maintainer" in text
    assert "60 days" in text
    assert "5400 s" in text
    assert "120-minute workflow timeout" in text
    assert "90 minutes" in text


def test_workflow_request_is_the_corrected_revision_only(
    workflow: dict[str, Any],
) -> None:
    text = _WORKFLOW_PATH.read_text(encoding="utf-8")
    triggers = _triggers(workflow)
    dispatch = triggers["workflow_dispatch"]
    # No operator input selects a base revision: the immutable qualified
    # baseline is bound from the verified protected reference provenance.
    assert set(dispatch["inputs"]) == {"mode", "revision_sha", "manifest_path"}
    assert "base_sha" not in dispatch["inputs"]
    assert "qualified revision" in text or "exact revision" in text
    # The dispatched SHA pins the candidate/revision checkout and comparison.
    assert "GITHUB_SHA" in text
    assert "revision_sha must equal the dispatched" in text
    assert "ref: ${{ steps.dispatch.outputs.revision_sha }}" in text
    # The base origin is pinned to the protected reference binding resolved
    # after checkout/install, not to an arbitrary workflow input.
    baseline_step = next(
        step
        for step in _steps(workflow)
        if step.get("name") == "Resolve protected qualification baseline"
    )
    assert baseline_step.get("id") == "baseline"
    assert baseline_step.get("if") == "steps.dispatch.outputs.mode == 'first-stage'"
    assert ".ai/tools/performance_regression.py reference-binding" in str(
        baseline_step["run"]
    )
    assert '--manifest "${QUALIFICATION_MANIFEST_PATH}"' in str(baseline_step["run"])
    assert "base_sha=${base_sha}" in str(baseline_step["run"])
    assert "GITHUB_OUTPUT" in str(baseline_step["run"])
    base_checkout = next(
        step
        for step in _steps(workflow)
        if step.get("name") == "Check out the disposable protected baseline origin"
    )
    assert base_checkout.get("if") == "steps.dispatch.outputs.mode == 'first-stage'"
    assert base_checkout["with"]["ref"] == "${{ steps.baseline.outputs.base_sha }}"
    assert base_checkout["with"]["path"] == "qualification-base-origin"
    assert base_checkout["with"]["persist-credentials"] is False
    assert base_checkout["with"]["fetch-depth"] == 1
    run_step = next(
        step
        for step in _steps(workflow)
        if step.get("name") == "Run approved qualification mode"
    )
    run_text = str(run_step["run"])
    assert '--base-sha "${QUALIFICATION_BASE_SHA}"' in run_text
    assert "--origin-base qualification-base-origin" in run_text
    assert "--envelope first_stage_approved" in run_text
    assert '--manifest "${QUALIFICATION_MANIFEST_PATH}"' in run_text
    assert ".ai/tools/performance_regression.py run" in run_text
    assert run_step["env"]["QUALIFICATION_BASE_SHA"] == (
        "${{ steps.baseline.outputs.base_sha }}"
    )


def test_workflow_permissions_and_credentials_are_read_only(
    workflow: dict[str, Any],
) -> None:
    assert workflow["permissions"] == {"contents": "read"}
    job = _job(workflow)
    assert "permissions" not in job
    text = _WORKFLOW_PATH.read_text(encoding="utf-8")
    assert not re.search(r"\bsecrets\s*\.", text)
    assert "github.token" not in text
    assert "GH_TOKEN" not in text
    assert "GH_READ_TOKEN" not in text
    assert not re.search(r"\bgh\s+(workflow|run|api|pr|secret)\b", text)


def test_workflow_actions_are_sha_pinned_and_checkouts_disable_credentials(
    workflow: dict[str, Any],
) -> None:
    for step in _steps(workflow):
        uses = step.get("uses")
        if not uses:
            continue
        action, _, pin = uses.partition("@")
        assert action in _PINNED_ACTIONS, uses
        assert re.fullmatch(r"[0-9a-f]{40}", pin), uses
        assert pin == _PINNED_ACTIONS[action], uses
        if action == "actions/checkout":
            options = step.get("with") or {}
            assert options.get("persist-credentials") is False, step


def test_workflow_is_bounded_and_artifacts_are_sanitized_and_retained(
    workflow: dict[str, Any],
) -> None:
    job = _job(workflow)
    assert job["runs-on"] == "ubuntu-24.04"
    timeout = job["timeout-minutes"]
    assert isinstance(timeout, int)
    assert timeout == 120
    concurrency = workflow["concurrency"]
    assert concurrency["group"] == "performance-qualification"
    assert concurrency["cancel-in-progress"] is False
    env = workflow["env"]
    small_report_retention = int(env["QUALIFICATION_SMALL_REPORT_RETENTION_DAYS"])
    bulky_artifact_retention = int(env["QUALIFICATION_BULKY_ARTIFACT_RETENTION_DAYS"])
    assert small_report_retention == 30
    assert bulky_artifact_retention == 7
    uploads = [
        s
        for s in _steps(workflow)
        if s.get("uses", "").startswith("actions/upload-artifact@")
    ]
    assert len(uploads) == 1
    upload = uploads[0]
    assert upload["if"] == "always()"
    options = upload["with"]
    retention = options["retention-days"]
    assert isinstance(retention, int) and 1 <= retention <= 30
    assert retention == small_report_retention
    assert options["if-no-files-found"] == "warn"
    assert "run_id" in options["name"] and "run_attempt" in options["name"]
    paths = [line.strip() for line in options["path"].splitlines() if line.strip()]
    assert paths
    for path in paths:
        assert path.startswith("${{ runner.temp }}/qualification/")
        assert path.endswith(".json")
        assert ".env" not in path and "secrets" not in path
    # The approved lane produces only small sanitized reports; any other upload
    # must stay within the 7-day bulky-artifact cap.
    for other in uploads:
        other_name = str(other["with"]["name"])
        other_retention = other["with"]["retention-days"]
        assert isinstance(other_retention, int)
        if not other_name.startswith("performance-qualification-"):
            assert other_retention <= bulky_artifact_retention
        else:
            assert other_retention == small_report_retention
    text = _WORKFLOW_PATH.read_text(encoding="utf-8").lower()
    assert "continue-on-error" not in text
    assert "retry" not in text


def test_workflow_runs_suitability_then_mode_then_cleanup(
    workflow: dict[str, Any],
) -> None:
    steps = _steps(workflow)
    names = [str(step.get("name", "")) for step in steps]
    assert any("Validate dispatch inputs" in name for name in names)
    assert any("Suitability and boot check" in name for name in names)
    assert any("Run approved qualification mode" in name for name in names)
    cleanup_steps = [
        step
        for step in steps
        if "Clean up qualification resources" in step.get("name", "")
    ]
    assert len(cleanup_steps) == 1
    assert cleanup_steps[0].get("if") == "always()"
    suitability = next(
        step for step in steps if "Suitability and boot check" in step.get("name", "")
    )
    run_step = next(
        step
        for step in steps
        if "Run approved qualification mode" in step.get("name", "")
    )
    run_text = str(run_step["run"])
    suitability_text = str(suitability["run"])
    assert "--runner-policy hosted" in suitability_text
    assert "--origin qualification-origin" in suitability_text
    assert "--revision-sha" in suitability_text
    assert '--invocation-token "${QUALIFICATION_INVOCATION_TOKEN}"' in suitability_text
    assert 'if [ -n "${QUALIFICATION_MANIFEST_PATH}" ]; then' in suitability_text
    assert 'args+=(--manifest "${QUALIFICATION_MANIFEST_PATH}")' in suitability_text
    assert '--lane "${QUALIFICATION_LANE}"' in suitability_text
    assert '--event-name "${QUALIFICATION_EVENT_NAME}"' in suitability_text
    assert 'if [ -n "${QUALIFICATION_LANE_REF}" ]; then' in suitability_text
    assert 'args+=(--lane-ref "${QUALIFICATION_LANE_REF}")' in suitability_text
    suitability_args_index = suitability_text.index("args=(")
    suitability_mode_index = suitability_text.index('--mode "${QUALIFICATION_MODE}"')
    suitability_revision_index = suitability_text.index(
        '--revision-sha "${QUALIFICATION_REVISION_SHA}"'
    )
    suitability_lane_index = suitability_text.index('--lane "${QUALIFICATION_LANE}"')
    suitability_lane_conditional_index = suitability_text.index(
        'if [ -n "${QUALIFICATION_LANE_REF}" ]; then'
    )
    suitability_conditional_index = suitability_text.index(
        'if [ -n "${QUALIFICATION_MANIFEST_PATH}" ]; then'
    )
    suitability_append_index = suitability_text.index(
        'args+=(--manifest "${QUALIFICATION_MANIFEST_PATH}")'
    )
    suitability_fixture_index = suitability_text.index(
        "\nfi\n", suitability_append_index
    )
    suitability_invocation_index = suitability_text.index(
        "uv run --no-sync python .ai/tools/qualification_runner.py "
        'suitability "${args[@]}"'
    )
    assert (
        suitability_args_index
        < suitability_mode_index
        < suitability_revision_index
        < suitability_lane_index
    )
    assert suitability_lane_conditional_index < suitability_conditional_index
    assert suitability_mode_index < suitability_conditional_index
    assert suitability_revision_index < suitability_conditional_index
    assert (
        suitability_conditional_index
        < suitability_append_index
        < suitability_fixture_index
        < suitability_invocation_index
    )
    env = run_step["env"]
    assert env["QUALIFICATION_MODE"] == "${{ steps.dispatch.outputs.mode }}"
    assert (
        env["QUALIFICATION_REVISION_SHA"]
        == "${{ steps.dispatch.outputs.revision_sha }}"
    )
    assert env["QUALIFICATION_BASE_SHA"] == "${{ steps.baseline.outputs.base_sha }}"
    assert (
        env["QUALIFICATION_MANIFEST_PATH"]
        == "${{ steps.dispatch.outputs.manifest_path }}"
    )
    assert (
        env["QUALIFICATION_INVOCATION_TOKEN"]
        == "${{ steps.dispatch.outputs.invocation_token }}"
    )
    assert env["QUALIFICATION_LANE"] == "${{ steps.dispatch.outputs.lane }}"
    assert env["QUALIFICATION_EVENT_NAME"] == "${{ steps.dispatch.outputs.event_name }}"
    assert env["QUALIFICATION_LANE_REF"] == "${{ steps.dispatch.outputs.lane_ref }}"
    # First-stage uses the shared 515 comparison with both bound origins.
    comparison_index = run_text.index("comparison_args=(")
    candidate_index = run_text.index('--candidate-sha "${QUALIFICATION_REVISION_SHA}"')
    base_index = run_text.index('--base-sha "${QUALIFICATION_BASE_SHA}"')
    origin_base_index = run_text.index("--origin-base qualification-base-origin")
    origin_candidate_index = run_text.index("--origin-candidate qualification-origin")
    envelope_index = run_text.index("--envelope first_stage_approved")
    manifest_index = run_text.index('--manifest "${QUALIFICATION_MANIFEST_PATH}"')
    comparison_invocation_index = run_text.index(
        "uv run --no-sync python .ai/tools/performance_regression.py run "
        '"${comparison_args[@]}"'
    )
    assert (
        comparison_index
        < candidate_index
        < base_index
        < origin_base_index
        < origin_candidate_index
        < envelope_index
        < manifest_index
        < comparison_invocation_index
    )
    assert '--lane "${QUALIFICATION_LANE}"' in run_text
    assert '--event-name "${QUALIFICATION_EVENT_NAME}"' in run_text
    assert 'if [ -n "${QUALIFICATION_LANE_REF}" ]; then' in run_text
    assert 'comparison_args+=(--lane-ref "${QUALIFICATION_LANE_REF}")' in run_text
    assert "--runner-policy hosted" in run_text
    assert '--output "${RUNNER_TEMP}/qualification/result.json"' in run_text
    # Smoke keeps its existing single-revision runner invocation and args.
    smoke_args_index = run_text.index(
        "args=(", run_text.index("else", comparison_invocation_index)
    )
    smoke_mode_index = run_text.index(
        '--mode "${QUALIFICATION_MODE}"', smoke_args_index
    )
    smoke_revision_index = run_text.index(
        '--revision-sha "${QUALIFICATION_REVISION_SHA}"', smoke_args_index
    )
    smoke_lane_index = run_text.index(
        '--lane "${QUALIFICATION_LANE}"', smoke_args_index
    )
    smoke_conditional_index = run_text.index(
        'if [ -n "${QUALIFICATION_MANIFEST_PATH}" ]; then', smoke_args_index
    )
    smoke_append_index = run_text.index(
        'args+=(--manifest "${QUALIFICATION_MANIFEST_PATH}")',
        smoke_args_index,
    )
    smoke_fixture_index = run_text.index("\n  fi\n", smoke_append_index)
    smoke_invocation_index = run_text.index(
        'uv run --no-sync python .ai/tools/qualification_runner.py run "${args[@]}"',
        smoke_fixture_index,
    )
    assert smoke_args_index < smoke_mode_index < smoke_revision_index < smoke_lane_index
    assert smoke_conditional_index < smoke_append_index < smoke_fixture_index
    assert smoke_fixture_index < smoke_invocation_index
    assert "--origin qualification-origin" in run_text
    assert '--suitability "${RUNNER_TEMP}/qualification/suitability.json"' in run_text
    assert (
        "uv run --no-sync python .ai/tools/qualification_runner.py "
        'suitability "${args[@]}"'
    ) in suitability["run"]
    assert (
        '--output "${RUNNER_TEMP}/qualification/suitability.json"' in suitability["run"]
    )
    assert "--suitability" not in suitability["run"]
    cleanup_run = cleanup_steps[0]["run"]
    assert "qualification_runner.py cleanup" in cleanup_run
    assert (
        cleanup_steps[0]["env"]["QUALIFICATION_INVOCATION_TOKEN"]
        == "${{ steps.dispatch.outputs.invocation_token }}"
    )
    assert '--invocation-token "${QUALIFICATION_INVOCATION_TOKEN}"' in cleanup_run
    assert '[ -n "${QUALIFICATION_INVOCATION_TOKEN}" ]' in cleanup_run
    assert "${run_dir}/.qualification-ownership.json" in cleanup_run
    assert "${secret_dir}/.qualification-ownership.json" in cleanup_run
    for suffix in ("", "-base", "-candidate", "-r2-base", "-r2-candidate"):
        assert f'"{suffix}"' in cleanup_run
    assert '--run-key "${key}"' in cleanup_run
    assert 'if [ -f "${run_dir}/qualification.env" ]' not in cleanup_run
    assert '|| [ -d "${secret_dir}" ]' not in cleanup_run
    dispatch_step = next(
        step for step in steps if "Validate dispatch inputs" in step.get("name", "")
    )
    assert dispatch_step.get("id") == "dispatch"
    assert not dispatch_step.get("env")
    origin_checkout = next(
        step for step in steps if "disposable revision origin" in step.get("name", "")
    )
    assert (
        origin_checkout["with"]["ref"] == "${{ steps.dispatch.outputs.revision_sha }}"
    )
    upload = next(
        step
        for step in steps
        if step.get("uses", "").startswith("actions/upload-artifact@")
    )
    assert "${{ steps.dispatch.outputs.mode }}" in upload["with"]["name"]
    ordered_names = [
        "Validate dispatch inputs",
        "Check out the workflow revision",
        "Check out the disposable revision origin",
        "Set up uv",
        "Verify the toolchain contract",
        "Provision the local .env file",
        "Install the locked Python environment",
        "Resolve protected qualification baseline",
        "Check out the disposable protected baseline origin",
        "Suitability and boot check",
        "Run approved qualification mode",
        "Clean up qualification resources",
        "Upload sanitized qualification artifacts",
    ]
    indices = []
    for expected_name in ordered_names:
        matches = [
            index
            for index, step in enumerate(steps)
            if step.get("name") == expected_name
        ]
        assert len(matches) == 1, expected_name
        indices.append(matches[0])
    assert indices == sorted(indices)


def test_workflow_has_no_raw_dispatch_input_interpolation(
    workflow: dict[str, Any],
) -> None:
    text = _WORKFLOW_PATH.read_text(encoding="utf-8")
    raw_expression = re.compile(r"\$\{\{\s*(?:inputs\.|github\.event\.inputs)")
    assert not raw_expression.search(text)
    for step in _steps(workflow):
        for value in step.get("env", {}).values():
            assert not raw_expression.search(str(value))
        run_text = str(step.get("run", ""))
        assert not raw_expression.search(run_text)
        assert "github.event.inputs" not in run_text
    job_env = _job(workflow).get("env", {})
    for value in job_env.values():
        assert not raw_expression.search(str(value))
    workflow_env = workflow.get("env", {})
    for value in workflow_env.values():
        assert not raw_expression.search(str(value))


def _dispatch_validator(
    workflow: dict[str, Any],
    tmp_path: Path,
    *,
    mode: str,
    revision_sha: str,
    manifest_path: str,
    dispatch_sha: str,
    event_name: str = "workflow_dispatch",
    github_ref: str = _APPROVED_SCHEDULE_REF,
) -> tuple[subprocess.CompletedProcess[str], dict[str, Any], dict[str, str]]:
    step = next(
        item
        for item in _steps(workflow)
        if "Validate dispatch inputs" in str(item.get("name", ""))
    )
    match = re.search(r"<<'PY'\n(.*?)\nPY(?:\n|$)", str(step["run"]), re.S)
    assert match is not None
    tmp_path.mkdir(parents=True, exist_ok=True)
    event_path = tmp_path / "event.json"
    if event_name == "schedule":
        payload = {"schedule": _APPROVED_SCHEDULE_CRON}
    else:
        payload = {
            "inputs": {
                "mode": mode,
                "revision_sha": revision_sha,
                "manifest_path": manifest_path,
            }
        }
    event_path.write_text(json.dumps(payload), encoding="utf-8")
    destination = tmp_path / "dispatch.json"
    github_output = tmp_path / "github-output.txt"
    env = dict(os.environ)
    env.update({
        "GITHUB_EVENT_PATH": str(event_path),
        "GITHUB_EVENT_NAME": event_name,
        "GITHUB_REF": github_ref,
        "GITHUB_SHA": dispatch_sha,
        "GITHUB_OUTPUT": str(github_output),
    })
    completed = subprocess.run(
        [sys.executable, "-c", match.group(1), str(destination)],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
    )
    outputs: dict[str, str] = {}
    if github_output.is_file():
        for line in github_output.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                outputs[key] = value
    return completed, json.loads(destination.read_text(encoding="utf-8")), outputs


def _dispatch_raw_text(
    completed: subprocess.CompletedProcess[str], directory: Path
) -> str:
    output_file = directory / "github-output.txt"
    return (
        (directory / "dispatch.json").read_text(encoding="utf-8")
        + completed.stdout
        + completed.stderr
        + (output_file.read_text(encoding="utf-8") if output_file.is_file() else "")
    )


def test_dispatch_validation_emits_only_validated_fields_and_bounded_errors(
    workflow: dict[str, Any], tmp_path: Path
) -> None:
    sha = "a" * 40
    completed, valid, outputs = _dispatch_validator(
        workflow,
        tmp_path / "valid",
        mode="smoke",
        revision_sha=sha,
        manifest_path="",
        dispatch_sha=sha,
    )
    assert completed.returncode == 0
    assert valid["status"] == "valid"
    assert valid["event_name"] == "workflow_dispatch"
    assert valid["lane"] == "manual_dispatch"
    assert valid["lane_ref"] == ""
    assert valid["mode"] == "smoke"
    assert valid["revision_sha"] == sha
    assert valid["manifest_path"] == ""
    assert valid["dispatch_sha"] == sha
    assert "does not embed its own commit SHA" in valid["manifest_binding"]
    assert valid["error_codes"] == []
    assert valid["errors"] == []
    token = valid["invocation_token"]
    assert re.fullmatch(r"[0-9a-f]{64}", token)
    assert outputs == {
        "event_name": "workflow_dispatch",
        "lane": "manual_dispatch",
        "lane_ref": "",
        "mode": "smoke",
        "revision_sha": sha,
        "manifest_path": "",
        "dispatch_sha": sha,
        "invocation_token": token,
    }

    completed_ft, valid_ft, outputs_ft = _dispatch_validator(
        workflow,
        tmp_path / "valid-first-stage",
        mode="first-stage",
        revision_sha=sha,
        manifest_path="manifests/first-stage.json",
        dispatch_sha=sha,
    )
    assert completed_ft.returncode == 0
    assert valid_ft["status"] == "valid"
    assert valid_ft["mode"] == "first-stage"
    assert valid_ft["manifest_path"] == "manifests/first-stage.json"
    assert outputs_ft["manifest_path"] == "manifests/first-stage.json"
    token_ft = valid_ft["invocation_token"]
    assert re.fullmatch(r"[0-9a-f]{64}", token_ft)
    assert token_ft != token
    assert outputs_ft["invocation_token"] == token_ft
    assert set(outputs_ft) == {
        "event_name",
        "lane",
        "lane_ref",
        "mode",
        "revision_sha",
        "manifest_path",
        "dispatch_sha",
        "invocation_token",
    }
    assert outputs_ft["event_name"] == "workflow_dispatch"
    assert outputs_ft["lane"] == "manual_dispatch"
    assert outputs_ft["lane_ref"] == ""

    invalid_dir = tmp_path / "invalid"
    invalid_dir.mkdir()
    completed, invalid, outputs_invalid = _dispatch_validator(
        workflow,
        invalid_dir,
        mode="bad-mode-RAWMODE",
        revision_sha="SHORTRAWTOKEN",
        manifest_path="../../RAWMANIFEST.json",
        dispatch_sha="not-a-sha-RAWDISPATCH",
    )
    assert completed.returncode != 0
    raw = _dispatch_raw_text(completed, invalid_dir)
    for token in ("RAWMODE", "SHORTRAWTOKEN", "RAWMANIFEST", "RAWDISPATCH"):
        assert token not in raw
    assert outputs_invalid == {}
    assert invalid["status"] == "invalid"
    assert set(invalid) == {
        "schema_version",
        "status",
        "error_codes",
        "errors",
        "checks",
    }
    assert set(invalid["checks"]) == {
        "mode",
        "revision_sha",
        "manifest_path",
        "dispatch_sha",
    }
    assert all(value is False for value in invalid["checks"].values())
    assert set(invalid["error_codes"]) == {
        "mode_invalid",
        "revision_sha_invalid",
        "dispatch_sha_invalid",
    }
    assert set(invalid["error_codes"]) <= _ALLOWED_DISPATCH_ERROR_CODES
    assert len(invalid["errors"]) == len(invalid["error_codes"])
    assert all(
        isinstance(error, str) and 0 < len(error) < 200 for error in invalid["errors"]
    )


def test_dispatch_validation_accepts_only_the_approved_weekly_schedule(
    workflow: dict[str, Any], tmp_path: Path
) -> None:
    sha = "c" * 40
    completed, document, outputs = _dispatch_validator(
        workflow,
        tmp_path / "schedule",
        mode="smoke",
        revision_sha="",
        manifest_path="",
        dispatch_sha=sha,
        event_name="schedule",
        github_ref=_APPROVED_SCHEDULE_REF,
    )
    assert completed.returncode == 0
    assert document["status"] == "valid"
    assert document["event_name"] == "schedule"
    assert document["lane"] == "schedule"
    assert document["lane_ref"] == _APPROVED_SCHEDULE_REF
    assert document["mode"] == "first-stage"
    assert document["revision_sha"] == sha
    assert document["dispatch_sha"] == sha
    assert document["manifest_path"] == _APPROVED_FIRST_STAGE_MANIFEST
    assert document["error_codes"] == []
    assert document["errors"] == []
    token = document["invocation_token"]
    assert re.fullmatch(r"[0-9a-f]{64}", token)
    assert outputs == {
        "event_name": "schedule",
        "lane": "schedule",
        "lane_ref": _APPROVED_SCHEDULE_REF,
        "mode": "first-stage",
        "revision_sha": sha,
        "manifest_path": _APPROVED_FIRST_STAGE_MANIFEST,
        "dispatch_sha": sha,
        "invocation_token": token,
    }

    wrong_ref_completed, wrong_ref, wrong_ref_outputs = _dispatch_validator(
        workflow,
        tmp_path / "schedule-wrong-ref",
        mode="smoke",
        revision_sha="",
        manifest_path="",
        dispatch_sha=sha,
        event_name="schedule",
        github_ref="refs/heads/feature",
    )
    assert wrong_ref_completed.returncode != 0
    assert wrong_ref["status"] == "invalid"
    assert "schedule_ref_invalid" in wrong_ref["error_codes"]
    assert set(wrong_ref["error_codes"]) <= _ALLOWED_DISPATCH_ERROR_CODES
    assert wrong_ref_outputs == {}

    bad_sha_dir = tmp_path / "schedule-bad-sha"
    bad_sha_completed, bad_sha, bad_sha_outputs = _dispatch_validator(
        workflow,
        bad_sha_dir,
        mode="smoke",
        revision_sha="",
        manifest_path="",
        dispatch_sha="SHORTRAWSHA",
        event_name="schedule",
    )
    assert bad_sha_completed.returncode != 0
    assert bad_sha["status"] == "invalid"
    assert "dispatch_sha_invalid" in bad_sha["error_codes"]
    assert "revision_sha_invalid" in bad_sha["error_codes"]
    assert set(bad_sha["error_codes"]) <= _ALLOWED_DISPATCH_ERROR_CODES
    assert bad_sha_outputs == {}
    raw = _dispatch_raw_text(bad_sha_completed, bad_sha_dir)
    assert "SHORTRAWSHA" not in raw


@pytest.mark.parametrize(
    "event_name", ["pull_request", "push", "release", "workflow_run"]
)
def test_dispatch_validation_rejects_unapproved_events(
    workflow: dict[str, Any], tmp_path: Path, event_name: str
) -> None:
    sha = "a" * 40
    directory = tmp_path / f"event-{event_name}"
    completed, document, outputs = _dispatch_validator(
        workflow,
        directory,
        mode="smoke",
        revision_sha=sha,
        manifest_path="",
        dispatch_sha=sha,
        event_name=event_name,
    )
    assert completed.returncode != 0
    assert document["status"] == "invalid"
    assert document["error_codes"] == ["event_name_invalid"]
    assert set(document["error_codes"]) <= _ALLOWED_DISPATCH_ERROR_CODES
    assert outputs == {}
    assert event_name not in _dispatch_raw_text(completed, directory)


@pytest.mark.parametrize(
    (
        "mode",
        "revision_sha",
        "manifest_path",
        "dispatch_sha",
        "expected_codes",
        "failed_checks",
        "sentinels",
    ),
    [
        (
            "bad-mode-RAWMODE",
            "a" * 40,
            "",
            "a" * 40,
            {"mode_invalid"},
            {"mode"},
            ("RAWMODE",),
        ),
        (
            "smoke",
            "SHORTRAWTOKEN",
            "",
            "a" * 40,
            {"revision_sha_invalid"},
            {"revision_sha"},
            ("SHORTRAWTOKEN",),
        ),
        (
            "smoke",
            "a" * 40,
            "RAWMANIFEST.json",
            "a" * 40,
            {"manifest_path_unexpected"},
            {"manifest_path"},
            ("RAWMANIFEST",),
        ),
        (
            "first-stage",
            "a" * 40,
            "manifests/.yaml",
            "a" * 40,
            {"manifest_path_invalid"},
            {"manifest_path"},
            ("manifests/.yaml",),
        ),
        (
            "first-stage",
            "a" * 40,
            "../../RAWMANIFEST.json",
            "a" * 40,
            {"manifest_path_invalid"},
            {"manifest_path"},
            ("RAWMANIFEST",),
        ),
        (
            "smoke",
            "a" * 40,
            "",
            "b" * 40,
            {"revision_dispatch_mismatch"},
            set(),
            ("b" * 40,),
        ),
    ],
)
def test_dispatch_validation_rejects_single_invalid_fields(
    workflow: dict[str, Any],
    tmp_path: Path,
    mode: str,
    revision_sha: str,
    manifest_path: str,
    dispatch_sha: str,
    expected_codes: set[str],
    failed_checks: set[str],
    sentinels: tuple[str, ...],
) -> None:
    directory = tmp_path / "single"
    completed, document, outputs = _dispatch_validator(
        workflow,
        directory,
        mode=mode,
        revision_sha=revision_sha,
        manifest_path=manifest_path,
        dispatch_sha=dispatch_sha,
    )
    assert completed.returncode != 0
    raw = _dispatch_raw_text(completed, directory)
    for sentinel in sentinels:
        assert sentinel not in raw
    assert outputs == {}
    assert document["status"] == "invalid"
    assert set(document["error_codes"]) == expected_codes
    assert set(document["error_codes"]) <= _ALLOWED_DISPATCH_ERROR_CODES
    failed = {name for name, passed in document["checks"].items() if not passed}
    assert failed == failed_checks
    assert len(document["errors"]) == len(document["error_codes"])
    assert all(
        isinstance(error, str) and 0 < len(error) < 200 for error in document["errors"]
    )


@pytest.mark.parametrize(("path", "accepted"), _MANIFEST_PATH_CASES)
def test_dispatch_and_runner_manifest_path_validators_agree(
    workflow: dict[str, Any],
    runner: types.ModuleType,
    tmp_path: Path,
    path: str,
    accepted: bool,
) -> None:
    sha = "a" * 40
    completed, document, outputs = _dispatch_validator(
        workflow,
        tmp_path,
        mode="first-stage",
        revision_sha=sha,
        manifest_path=path,
        dispatch_sha=sha,
    )
    assert (completed.returncode == 0) is accepted
    if accepted:
        assert document["status"] == "valid"
        assert document["manifest_path"] == path
        assert outputs["manifest_path"] == path
    else:
        assert document["status"] == "invalid"
        assert "manifest_path_invalid" in document["error_codes"]
        assert set(document["error_codes"]) <= _ALLOWED_DISPATCH_ERROR_CODES
        assert outputs == {}
    if accepted:
        assert runner._validate_manifest_path(path, "first-stage") == Path(path)
    else:
        with pytest.raises(runner.UsageError):
            runner._validate_manifest_path(path, "first-stage")


def test_dispatch_and_runner_raw_input_length_bounds_agree(
    workflow: dict[str, Any],
    runner: types.ModuleType,
    tmp_path: Path,
) -> None:
    sha = "a" * 40
    padded_sha = sha + " " * (runner.RAW_SHA_INPUT_MAX_CHARS - len(sha))
    completed, document, outputs = _dispatch_validator(
        workflow,
        tmp_path / "revision-edge",
        mode="smoke",
        revision_sha=padded_sha,
        manifest_path="",
        dispatch_sha=sha,
    )
    assert completed.returncode == 0
    assert document["status"] == "valid"
    assert outputs["revision_sha"] == sha
    assert runner._validate_sha(padded_sha, "--revision-sha") == sha

    over_sha = padded_sha + " "
    completed, document, outputs = _dispatch_validator(
        workflow,
        tmp_path / "revision-over",
        mode="smoke",
        revision_sha=over_sha,
        manifest_path="",
        dispatch_sha=sha,
    )
    assert completed.returncode != 0
    assert document["status"] == "invalid"
    assert "revision_sha_invalid" in document["error_codes"]
    assert outputs == {}
    with pytest.raises(runner.UsageError):
        runner._validate_sha(over_sha, "--revision-sha")

    manifest = "manifests/first-stage.json"
    padded_manifest = (
        " " * (runner.RAW_MANIFEST_INPUT_MAX_CHARS - len(manifest)) + manifest
    )
    completed, document, outputs = _dispatch_validator(
        workflow,
        tmp_path / "manifest-edge",
        mode="first-stage",
        revision_sha=sha,
        manifest_path=padded_manifest,
        dispatch_sha=sha,
    )
    assert completed.returncode == 0
    assert document["status"] == "valid"
    assert document["manifest_path"] == manifest
    assert outputs["manifest_path"] == manifest
    assert runner._validate_manifest_path(padded_manifest, "first-stage") == Path(
        manifest
    )

    over_manifest = " " + padded_manifest
    completed, document, outputs = _dispatch_validator(
        workflow,
        tmp_path / "manifest-over",
        mode="first-stage",
        revision_sha=sha,
        manifest_path=over_manifest,
        dispatch_sha=sha,
    )
    assert completed.returncode != 0
    assert "manifest_path_invalid" in document["error_codes"]
    assert outputs == {}
    with pytest.raises(runner.UsageError):
        runner._validate_manifest_path(over_manifest, "first-stage")

    padded_empty = " " * runner.RAW_MANIFEST_INPUT_MAX_CHARS
    completed, document, outputs = _dispatch_validator(
        workflow,
        tmp_path / "empty-edge",
        mode="smoke",
        revision_sha=sha,
        manifest_path=padded_empty,
        dispatch_sha=sha,
    )
    assert completed.returncode == 0
    assert document["status"] == "valid"
    assert outputs["manifest_path"] == ""
    assert runner._validate_manifest_path(padded_empty, "smoke") is None

    over_empty = padded_empty + " "
    completed, document, outputs = _dispatch_validator(
        workflow,
        tmp_path / "empty-over",
        mode="smoke",
        revision_sha=sha,
        manifest_path=over_empty,
        dispatch_sha=sha,
    )
    assert completed.returncode != 0
    assert "manifest_path_invalid" in document["error_codes"]
    assert outputs == {}
    with pytest.raises(runner.UsageError):
        runner._validate_manifest_path(over_empty, "smoke")

    long_path = "dir/" + "b" * 1021 + ".json"
    assert len(long_path) <= runner.RAW_MANIFEST_INPUT_MAX_CHARS
    assert len(long_path) > runner.STRIPPED_MANIFEST_PATH_MAX_CHARS
    completed, document, outputs = _dispatch_validator(
        workflow,
        tmp_path / "manifest-trim-over",
        mode="first-stage",
        revision_sha=sha,
        manifest_path=long_path,
        dispatch_sha=sha,
    )
    assert completed.returncode != 0
    assert "manifest_path_invalid" in document["error_codes"]
    assert outputs == {}
    with pytest.raises(runner.UsageError):
        runner._validate_manifest_path(long_path, "first-stage")


def test_qualification_compose_is_a_minimal_pin_preserving_override(
    runner: types.ModuleType,
) -> None:
    document = runner._load_compose_document(_QUALIFICATION_COMPOSE)
    services = document["services"]
    assert set(services) == {
        "db",
        "migrate",
        "app",
        "rq-worker",
        "redis",
        "queue-metrics",
        "nginx",
    }
    forbidden = {"image", "build", "deploy", "mem_limit", "memswap_limit", "ports"}
    for name, body in services.items():
        assert not (forbidden & set(body)), name
        labels = body["labels"]
        assert labels["com.mkobi.qualification"] == "performance-qualification"
        assert "${QUALIFICATION_RUN_KEY" in labels["com.mkobi.qualification.run"]
        assert (
            "${QUALIFICATION_REVISION_SHA" in labels["com.mkobi.qualification.revision"]
        )
    for name in ("migrate", "app", "rq-worker", "redis"):
        volumes = services[name]["volumes"]
        joined = " ".join(volumes)
        assert "${QUALIFICATION_SECRET_DIR" in joined, name
        assert "./secrets/redis_password" not in joined
        assert "./secrets/redis.conf" not in joined
    # Production compose remains the single source for limits and image pins.
    assert (
        runner._check_override_preserves_production_pins(_QUALIFICATION_COMPOSE) == []
    )


def test_production_compose_pins_match_runner_constants(
    runner: types.ModuleType,
) -> None:
    pins, problems = runner._extract_production_parity(_PRODUCTION_COMPOSE)
    assert problems == []
    assert pins["images"]["db"] == runner.PRODUCTION_DB_IMAGE
    assert pins["images"]["redis"] == runner.PRODUCTION_REDIS_IMAGE
    assert pins["limits"] == runner.PRODUCTION_LIMITS
    assert runner.PRODUCTION_LIMITS == {
        "db": {"cpus": 1.0, "memory_bytes": 1_073_741_824},
        "app": {"cpus": 1.0, "memory_bytes": 1_073_741_824},
        "rq-worker": {"cpus": 0.5, "memory_bytes": 536_870_912},
        "redis": {"cpus": 0.5, "memory_bytes": 268_435_456},
    }


def test_mode_bounds_use_measured_disk_not_rejected_proposal_limits(
    runner: types.ModuleType,
) -> None:
    for mode in ("smoke", "first-stage"):
        settings = runner.MODE_SETTINGS[mode]
        assert settings.min_free_disk_bytes < 20 * runner.GIB
        assert settings.max_scratch_bytes < 10 * runner.GIB
        assert (
            settings.min_free_disk_bytes + settings.min_scratch_bytes <= 7 * runner.GIB
        )
    assert runner.APPROVED_FIRST_STAGE_BUDGET_SECONDS == (3600, 5400)
    assert runner.APPROVED_FIRST_STAGE_CELLS == (
        "baseline_1x",
        "read_3x",
        "fresh",
        "append",
        "concurrent_load",
    )
    assert runner.NOISE_MAX_DRIFT_FRACTION == 0.05


def test_workflow_smoke_mode_skips_reference_binding_and_comparison(
    workflow: dict[str, Any],
) -> None:
    steps = _steps(workflow)
    baseline = next(
        step
        for step in steps
        if step.get("name") == "Resolve protected qualification baseline"
    )
    base_checkout = next(
        step
        for step in steps
        if step.get("name") == "Check out the disposable protected baseline origin"
    )
    assert baseline.get("if") == "steps.dispatch.outputs.mode == 'first-stage'"
    assert base_checkout.get("if") == "steps.dispatch.outputs.mode == 'first-stage'"
    branch = str(baseline["id"]) == "baseline"
    assert branch
    assert baseline["env"]["QUALIFICATION_MANIFEST_PATH"] == (
        "${{ steps.dispatch.outputs.manifest_path }}"
    )
    run_step = next(
        step for step in steps if step.get("name") == "Run approved qualification mode"
    )
    run_text = str(run_step["run"])
    assert 'if [ "${QUALIFICATION_MODE}" = "first-stage" ]; then' in run_text
    comparison_text, smoke_text = run_text.split("\nelse\n", 1)
    assert "performance_regression.py run" in comparison_text
    assert "qualification_runner.py run" not in comparison_text
    assert "qualification_runner.py run" in smoke_text
    assert "performance_regression.py run" not in smoke_text
    assert '--mode "${QUALIFICATION_MODE}"' in smoke_text
    assert '--manifest "${QUALIFICATION_MANIFEST_PATH}"' in smoke_text
    # Smoke dispatch requires an empty manifest path.
    dispatch = _triggers(workflow)["workflow_dispatch"]["inputs"]
    assert set(dispatch) == {"mode", "revision_sha", "manifest_path"}
    upload = next(
        step
        for step in steps
        if step.get("uses", "").startswith("actions/upload-artifact@")
    )
    assert upload["if"] == "always()"
    assert "${{ runner.temp }}/qualification/result.json" in upload["with"]["path"]


def test_workflow_cleanup_covers_each_comparison_arm_namespace(
    workflow: dict[str, Any],
) -> None:
    cleanup = next(
        step
        for step in _steps(workflow)
        if step.get("name") == "Clean up qualification resources"
    )
    assert cleanup.get("if") == "always()"
    run_text = str(cleanup["run"])
    assert 'for suffix in "" "-base" "-candidate" "-r2-base" "-r2-candidate"; do' in (
        run_text
    )
    assert 'key="${QUALIFICATION_RUN_KEY}${suffix}"' in run_text
    assert 'run_dir="${RUNNER_TEMP}/qualification/work/${key}"' in run_text
    assert 'secret_dir="docker/secrets/qualification-${key}"' in run_text
    assert '[ -f "${run_dir}/.qualification-ownership.json" ]' in run_text
    assert '[ -f "${secret_dir}/.qualification-ownership.json" ]' in run_text
    assert '--run-key "${key}"' in run_text
    assert "cleanup${suffix}.json" in run_text
    upload = next(
        step
        for step in _steps(workflow)
        if step.get("uses", "").startswith("actions/upload-artifact@")
    )
    paths = str(upload["with"]["path"])
    for name in (
        "reference-binding.json",
        "result.json",
        "cleanup.json",
        "cleanup-base.json",
        "cleanup-candidate.json",
        "cleanup-r2-base.json",
        "cleanup-r2-candidate.json",
    ):
        assert f"${{{{ runner.temp }}}}/qualification/{name}" in paths
    assert upload["with"]["retention-days"] == 30
