"""Contract and selection tests for the task-516 PR assurance gates.

The workflow contract is graded from the committed ``.github/workflows/ci.yml``
without running Actions: triggers, permissions, concurrency, the six preserved
job handles with their pre-516 step shape, pinned action SHAs, the two new
always-reporting assurance jobs, bounded timeouts, cleanup and the 7-day
retained sanitized artifact contract.

The selection tests exercise 515's conservative typed routing and the two
canonical host entries: ``.\\Makefile.ps1 performance-gate`` (typed routing and
the bounded read/options envelope) and ``.\\Makefile.ps1 static-quality``
(pure-AST guards plus knip/jscpd compared with the single reviewed exception
manifest). Negative controls use isolated ``tmp_path`` fixtures and real
pinned tools; production files are never mutated.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import types
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from mkobi.config import is_valid_email_address

_REPO_ROOT = Path(__file__).resolve().parents[1]
_WORKFLOW_PATH = _REPO_ROOT / ".github" / "workflows" / "ci.yml"
_MAKEFILE = _REPO_ROOT / "Makefile.ps1"
_PERFORMANCE_REGRESSION = _REPO_ROOT / ".ai" / "tools" / "performance_regression.py"
_STATIC_QUALITY_GATE = _REPO_ROOT / ".ai" / "tools" / "static_quality_gate.py"
_REFERENCE_REL = (
    "tests/dashboard_packages/fixtures/qualification-first-stage.reference.json"
)
_MANIFEST_REL = (
    "tests/dashboard_packages/fixtures/qualification-first-stage.manifest.yml"
)
_FIXTURE_MODULE_REL = "tests/dashboard_packages/qualification_first_stage_fixture.py"

_BASE = "a" * 40
_HEAD = "b" * 40
_MERGE = "c" * 40

_PINNED_ACTIONS = {
    "actions/checkout": "fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09",
    "astral-sh/setup-uv": "36300bab3f61b84e19f32b6bd26b7897f3c7e951",
    "actions/setup-node": "8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce",
    "actions/upload-artifact": "cf430e030ddbb5b0abf93d22962f4752f3646cd9",
}

_EXISTING_HANDLES = (
    "ci-static-and-frontend",
    "ci-backend-tests",
    "ci-postgresql18-parity",
    "ci-config",
    "ci-deployable-images",
    "ci-host-contracts",
)

_ASSURANCE_HANDLES = ("ci-assurance-static", "ci-assurance-performance")

# Task 533 (PERF-04): every job that invokes `docker compose` installs this
# checksum-verified Compose release before its first compose invocation. The
# digest was verified against the official docker/compose v5.8.1 release assets
# (`.sha256`, `checksums.txt` and the published asset digest).
_COMPOSE_INSTALL_STEP = "Install the checksum-verified Docker Compose release"
_COMPOSE_VERSION = "5.8.1"
_COMPOSE_LINUX_X86_64_SHA256 = (
    "cf2713394ca63900da5d00e0be12045634cea93a504e1ab2f2ae24eed7f2d359"
)
_COMPOSE_INVOKING_HANDLES = (
    "ci-static-and-frontend",
    "ci-backend-tests",
    "ci-postgresql18-parity",
    "ci-config",
    "ci-deployable-images",
    "ci-assurance-performance",
)

# Contexts GitHub allows at ``jobs.<job_id>.env``. ``runner`` (and ``steps``,
# ``job``, ``secrets`` and friends) are step-only: a workflow using one there
# is rejected as invalid and runs zero jobs (hosted run 50837809894, ci.yml
# lines 946-947).
_JOBS_ENV_ALLOWED_CONTEXTS = frozenset({
    "github",
    "needs",
    "strategy",
    "matrix",
    "vars",
    "inputs",
})
_JOB_ENV_EXPRESSION = re.compile(r"\$\{\{(.*?)\}\}", re.DOTALL)
_STRING_LITERAL = re.compile(r"'[^']*'")
_EXPRESSION_IDENTIFIER = re.compile(r"(?<![\w.])([A-Za-z_][A-Za-z0-9_]*)\b(?!\s*\()")

# The six preserved handles keep their job identity, runner, timeout and step
# order. Task 533 (PERF-04) inserts the pinned Compose install step after the
# checkout in every compose-invoking job; `ci-host-contracts` does not invoke
# Compose and keeps its original step list.
_PRE_516_JOB_SHAPES: dict[str, dict[str, Any]] = {
    "ci-static-and-frontend": {
        "runs-on": "ubuntu-24.04",
        "timeout-minutes": 25,
        "steps": [
            "Check out the repository",
            _COMPOSE_INSTALL_STEP,
            "Set up uv",
            "Set up Node.js",
            "Verify the toolchain contract",
            "Provision the local .env file",
            "Install the locked Python environment",
            "Install the locked frontend dependencies",
            "Build the checked-out tools image",
            "Backend lint",
            "Backend type check",
            "Frontend lint",
            "Frontend tests",
            "Frontend build",
            "Tear down the development stack",
        ],
    },
    "ci-backend-tests": {
        "runs-on": "ubuntu-24.04",
        "timeout-minutes": 60,
        "steps": [
            "Check out the repository",
            _COMPOSE_INSTALL_STEP,
            "Set up uv",
            "Set up Node.js",
            "Verify the toolchain contract",
            "Pull the pinned test-service images",
            "Start the isolated test stack",
            "Build the checked-out test images",
            "Migrate the test database to head",
            "Migration drift check",
            "Template compliance",
            "Backend test suite (test-all)",
            "Tear down the test stack",
        ],
    },
    "ci-postgresql18-parity": {
        "runs-on": "ubuntu-24.04",
        "timeout-minutes": 25,
        "steps": [
            "Check out the repository",
            _COMPOSE_INSTALL_STEP,
            "Verify the Docker toolchain and the parity definition",
            "Pull the pinned production PostgreSQL image",
            "Build the pinned migration carrier",
            "Start PostgreSQL 18 with the production settings",
            "Assert the production server settings",
            "Migrate the parity database to head",
            "Smoke the locked asyncpg pair against PostgreSQL 18",
            "Tear down the parity database",
        ],
    },
    "ci-config": {
        "runs-on": "ubuntu-24.04",
        "timeout-minutes": 25,
        "steps": [
            "Check out the repository",
            _COMPOSE_INSTALL_STEP,
            "Set up uv",
            "Set up Node.js",
            "Verify the toolchain contract",
            "Provision the local .env file",
            "Install the locked Python environment",
            "Configuration drift (offline lane)",
            "Roadmap contract",
            "Install the locked frontend dependencies",
            "Build the candidate test image",
            "Contract drift (contracts lane)",
            "Render the deployment configuration (synthetic inputs)",
            "Resolve guarded-tier settings (synthetic inputs)",
            "Tear down the test stack",
        ],
    },
    "ci-deployable-images": {
        "runs-on": "ubuntu-24.04",
        "timeout-minutes": 35,
        "steps": [
            "Check out the repository",
            _COMPOSE_INSTALL_STEP,
            "Verify the toolchain contract",
            "Generate a TEST-ONLY edge certificate",
            "Build the deployable prod target",
            "Build the deployable frontend-nginx target",
            "Record the built image identities",
            "Render the edge configuration and run nginx -t",
            "Start the edge image read-only and confirm it serves over TLS",
            "Prepare the synthetic smoke environment",
            "Smoke the disposable production stack",
            "Tear down the disposable image smoke stack",
        ],
    },
    "ci-host-contracts": {
        "runs-on": "windows-latest",
        "timeout-minutes": 25,
        "steps": [
            "Check out the repository",
            "Set up uv",
            "Verify the Windows host prerequisites",
            "Provision the local .env file",
            "Install the locked Python environment",
            "Count the collected host contract cases",
            "Run the host contract modules",
            "Summarise the host contract evidence",
        ],
    },
}


def _load_module(name: str, path: Path) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def workflow() -> dict[str, Any]:
    document = yaml.safe_load(_WORKFLOW_PATH.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


@pytest.fixture(scope="module")
def pr() -> types.ModuleType:
    return _load_module("performance_regression_ci_contract", _PERFORMANCE_REGRESSION)


@pytest.fixture(scope="module")
def static_gate() -> types.ModuleType:
    return _load_module("static_quality_gate_ci_contract", _STATIC_QUALITY_GATE)


def _triggers(workflow: dict[Any, Any]) -> dict[str, Any]:
    triggers = workflow.get("on", workflow.get(True))
    assert isinstance(triggers, dict)
    return triggers


def _jobs(workflow: dict[str, Any]) -> dict[str, Any]:
    jobs = workflow["jobs"]
    assert isinstance(jobs, dict)
    return jobs


def _step_texts(job: dict[str, Any]) -> str:
    steps = job.get("steps", [])
    return "\n".join(str(step.get("run", "")) for step in steps)


def _job_uses(job: dict[str, Any]) -> list[str]:
    return [
        str(step["uses"])
        for step in job.get("steps", [])
        if isinstance(step, dict) and "uses" in step
    ]


def _function_body(makefile_text: str, function_name: str) -> str:
    lines = makefile_text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.startswith(f"function {function_name} "):
            start = index
            break
    assert start is not None, f"function {function_name} not found"
    body: list[str] = [lines[start]]
    for line in lines[start + 1 :]:
        body.append(line)
        if line.rstrip() == "}":
            break
    return "\n".join(body)


# --- Workflow contract -------------------------------------------------------


def test_workflow_triggers_are_preserved_with_no_push_and_no_path_filter(
    workflow: dict[str, Any],
) -> None:
    triggers = _triggers(workflow)
    assert set(triggers) == {"pull_request", "workflow_dispatch"}
    for trigger in triggers.values():
        if isinstance(trigger, dict):
            assert "paths" not in trigger
            assert "paths-ignore" not in trigger
    assert "push" not in triggers
    assert "schedule" not in triggers
    text = _WORKFLOW_PATH.read_text(encoding="utf-8")
    assert "continue-on-error" not in text
    assert "${{ secrets." not in text


def test_workflow_permissions_concurrency_and_toolchain_are_preserved(
    workflow: dict[str, Any],
) -> None:
    assert workflow["permissions"] == {"contents": "read"}
    concurrency = workflow["concurrency"]
    assert concurrency["group"] == (
        "ci-${{ github.workflow }}-${{ "
        "github.event.pull_request.number || github.ref }}"
    )
    assert concurrency["cancel-in-progress"] == (
        "${{ github.event_name == 'pull_request' }}"
    )
    env = workflow["env"]
    assert env["UV_VERSION"] == "0.11.16"
    assert env["NODE_VERSION"] == "24.23.0"
    assert env["NPM_VERSION"] == "11.21.3"
    assert env["PYTHON_VERSION"] == "3.12"
    assert env["UV_PYTHON"] == "3.12"
    for job in _jobs(workflow).values():
        assert "permissions" not in job


def test_six_existing_handles_keep_their_pre_516_shape(
    workflow: dict[str, Any],
) -> None:
    jobs = _jobs(workflow)
    assert set(jobs) == set(_EXISTING_HANDLES) | set(_ASSURANCE_HANDLES)
    for handle, expected in _PRE_516_JOB_SHAPES.items():
        job = jobs[handle]
        assert job["name"] == handle
        assert job["runs-on"] == expected["runs-on"]
        assert job["timeout-minutes"] == expected["timeout-minutes"]
        assert [step.get("name") for step in job["steps"]] == expected["steps"]
        assert "if" not in job
        checkout = next(
            step
            for step in job["steps"]
            if str(step.get("uses", "")).startswith("actions/checkout@")
        )
        assert checkout["with"]["persist-credentials"] is False
        assert checkout["with"]["fetch-depth"] == 1


def test_workflow_pins_the_checksum_verified_compose_release(
    workflow: dict[str, Any],
) -> None:
    env = workflow["env"]
    assert env["COMPOSE_VERSION"] == _COMPOSE_VERSION
    assert env["COMPOSE_LINUX_X86_64_SHA256"] == _COMPOSE_LINUX_X86_64_SHA256
    assert _COMPOSE_VERSION == "5.8.1"
    assert re.fullmatch(r"[0-9a-f]{64}", env["COMPOSE_LINUX_X86_64_SHA256"])


def _compose_invoking_handles(workflow: dict[str, Any]) -> set[str]:
    return {
        handle
        for handle, job in _jobs(workflow).items()
        if any(
            "docker compose" in str(step.get("run", ""))
            for step in job.get("steps", [])
        )
    }


def test_compose_invoking_jobs_install_and_verify_the_pinned_release_before_compose(
    workflow: dict[str, Any],
) -> None:
    jobs = _jobs(workflow)
    assert _compose_invoking_handles(workflow) == set(_COMPOSE_INVOKING_HANDLES)
    for handle in ("ci-assurance-static", "ci-host-contracts"):
        names = [step.get("name") for step in jobs[handle]["steps"]]
        assert _COMPOSE_INSTALL_STEP not in names, handle
        assert _COMPOSE_INSTALL_STEP not in _step_texts(jobs[handle]), handle

    for handle in _COMPOSE_INVOKING_HANDLES:
        steps = jobs[handle]["steps"]
        install_indices = [
            index
            for index, step in enumerate(steps)
            if step.get("name") == _COMPOSE_INSTALL_STEP
        ]
        assert len(install_indices) == 1, handle
        install_index = install_indices[0]
        install = steps[install_index]
        assert set(install) == {"name", "run"}, handle
        run = str(install["run"])
        assert "set -euo pipefail" in run, handle
        assert (
            "https://github.com/docker/compose/releases/download/"
            "v${COMPOSE_VERSION}/docker-compose-linux-x86_64" in run
        ), handle
        assert 'plugin_dir="${DOCKER_CONFIG:-${HOME}/.docker}/cli-plugins"' in run, (
            handle
        )
        assert 'plugin="${plugin_dir}/docker-compose"' in run, handle
        mkdir_command = 'mkdir -p "${plugin_dir}"'
        download_command = "curl --fail --location --silent --show-error --retry 3"
        assert mkdir_command in run, handle
        assert download_command in run, handle
        assert run.index(mkdir_command) < run.index(download_command), handle
        assert 'sha256sum "${plugin}.download"' in run, handle
        assert "${COMPOSE_LINUX_X86_64_SHA256}" in run, handle
        assert 'chmod 0755 "${plugin}.download"' in run, handle
        assert 'mv -f "${plugin}.download" "${plugin}"' in run, handle
        assert run.count("exit 1") >= 4, handle
        assert '"Docker Compose version v${COMPOSE_VERSION}"' in run, handle

        compose_indices = [
            index
            for index, step in enumerate(steps)
            if index != install_index and "docker compose" in str(step.get("run", ""))
        ]
        assert compose_indices, handle
        assert install_index < min(compose_indices), handle


def test_every_action_is_pinned_and_no_job_level_skip_hides_a_gate(
    workflow: dict[str, Any],
) -> None:
    for handle, job in _jobs(workflow).items():
        assert "if" not in job, handle
        for uses in _job_uses(job):
            action, _, ref = uses.partition("@")
            assert action in _PINNED_ACTIONS, (handle, uses)
            assert ref == _PINNED_ACTIONS[action], (handle, uses)
    for job in _jobs(workflow).values():
        for step in job["steps"]:
            if str(step.get("uses", "")).startswith("actions/checkout@"):
                assert step["with"]["persist-credentials"] is False


def test_new_assurance_jobs_are_always_reporting_and_bounded(
    workflow: dict[str, Any],
) -> None:
    jobs = _jobs(workflow)
    static_job = jobs["ci-assurance-static"]
    performance_job = jobs["ci-assurance-performance"]
    for handle, job in (
        ("ci-assurance-static", static_job),
        ("ci-assurance-performance", performance_job),
    ):
        assert job["name"] == handle
        assert "if" not in job
        assert job["runs-on"] == "ubuntu-24.04"
        assert isinstance(job["timeout-minutes"], int)
        assert job["timeout-minutes"] > 0
    assert static_job["timeout-minutes"] <= 25
    assert performance_job["timeout-minutes"] <= 15

    static_text = _step_texts(static_job)
    assert "Makefile.ps1 static-quality" in static_text
    assert "Makefile.ps1 uv-sync" in static_text
    assert "Makefile.ps1 fe-install" in static_text
    static_checkout = next(
        step
        for step in static_job["steps"]
        if str(step.get("uses", "")).startswith("actions/checkout@")
    )
    assert static_checkout["with"]["persist-credentials"] is False
    assert static_checkout["with"]["fetch-depth"] == 1

    performance_text = _step_texts(performance_job)
    assert "Makefile.ps1 performance-gate" in performance_text
    assert "qualification_runner.py cleanup" in performance_text
    assert "report.json" in performance_text
    assert "routing.json" in performance_text
    assert "event.json" in performance_text
    assert "missing or oversize required assurance artifacts" in performance_text
    assert "mkobi-test" not in performance_text
    performance_checkout = next(
        step
        for step in performance_job["steps"]
        if str(step.get("uses", "")).startswith("actions/checkout@")
    )
    assert performance_checkout["with"]["persist-credentials"] is False
    assert performance_checkout["with"]["fetch-depth"] == 0

    env = performance_job["env"]
    assert "github.event.pull_request.head.sha" in env["PERF_CANDIDATE_SHA"]
    assert "github.event.pull_request.base.sha" in env["PERF_BASE_SHA"]
    assert "github.sha" in env["PERF_MERGE_SHA"]
    assert "github.ref" in env["PERF_LANE_REF"]
    assert "PERF_SCRATCH_ROOT" not in env
    assert "PERF_ARTIFACT_DIR" not in env

    prepare = next(
        step
        for step in performance_job["steps"]
        if step.get("name") == "Prepare assurance evidence and invocation identity"
    )
    prepare_run = str(prepare["run"])
    assert 'scratch_root="${RUNNER_TEMP}/assurance-performance/work"' in prepare_run
    assert (
        'artifact_dir="${RUNNER_TEMP}/assurance-performance/artifacts"' in prepare_run
    )
    assert 'export PERF_SCRATCH_ROOT="${scratch_root}"' in prepare_run
    assert 'export PERF_ARTIFACT_DIR="${artifact_dir}"' in prepare_run
    assert "PERF_SCRATCH_ROOT=%s" in prepare_run
    assert "PERF_ARTIFACT_DIR=%s" in prepare_run
    assert '"${GITHUB_ENV}"' in prepare_run

    cleanup = next(
        step
        for step in performance_job["steps"]
        if step.get("name") == "Clean up performance gate resources"
    )
    assert cleanup["if"] == "always()"
    verify = next(
        step
        for step in performance_job["steps"]
        if step.get("name") == "Verify required assurance artifacts"
    )
    assert verify["if"] == "always()"
    upload = next(
        step
        for step in performance_job["steps"]
        if "uses" in step and str(step["uses"]).startswith("actions/upload-artifact@")
    )
    assert upload["if"] == "always()"
    assert upload["uses"] == (
        "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9"
    )
    assert upload["with"]["retention-days"] == 7
    assert upload["with"]["if-no-files-found"] == "error"
    upload_paths = str(upload["with"]["path"])
    for required in ("event.json", "routing.json", "report.json", "cleanup.json"):
        assert required in upload_paths


def _job_level_env_context_problems(workflow: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    for handle, job in _jobs(workflow).items():
        env = job.get("env", {})
        if not isinstance(env, dict):
            problems.append(f"{handle}: env is not a mapping")
            continue
        for name, value in env.items():
            for expression in _JOB_ENV_EXPRESSION.findall(str(value)):
                stripped = _STRING_LITERAL.sub("", expression)
                for context in _EXPRESSION_IDENTIFIER.findall(stripped):
                    if context not in _JOBS_ENV_ALLOWED_CONTEXTS:
                        problems.append(
                            f"{handle}.env.{name}: unavailable context {context!r}"
                        )
    return problems


def test_job_level_env_only_uses_contexts_available_at_jobs_env(
    workflow: dict[str, Any],
) -> None:
    assert _job_level_env_context_problems(workflow) == []

    for handle in _ASSURANCE_HANDLES:
        env = _jobs(workflow)[handle].get("env") or {}
        assert "PERF_SCRATCH_ROOT" not in env, handle
        assert "PERF_ARTIFACT_DIR" not in env, handle

    # Negative control: the rejected hosted shape must be caught.
    broken = copy.deepcopy(workflow)
    performance_env = broken["jobs"]["ci-assurance-performance"].setdefault("env", {})
    performance_env["PERF_SCRATCH_ROOT"] = (
        "${{ runner.temp }}/assurance-performance/work"
    )
    problems = _job_level_env_context_problems(broken)
    assert any(
        "ci-assurance-performance.env.PERF_SCRATCH_ROOT" in problem
        and "'runner'" in problem
        for problem in problems
    ), problems


def test_workflow_states_that_the_new_handles_need_a_po_protection_action() -> None:
    text = _WORKFLOW_PATH.read_text(encoding="utf-8")
    assert "Product Owner" in text
    assert "branch protection" in text
    assert "ci-assurance-static" in text
    assert "ci-assurance-performance" in text


def test_smoke_environment_uses_a_valid_admin_email(
    workflow: dict[str, Any],
) -> None:
    job = _jobs(workflow)["ci-deployable-images"]
    prepare = next(
        step
        for step in job["steps"]
        if step.get("name") == "Prepare the synthetic smoke environment"
    )
    run = str(prepare["run"])
    match = re.search(r'^ *echo "ADMIN_USERNAME=([^"]+)"', run, re.MULTILINE)
    assert match is not None, "the synthetic smoke env must set ADMIN_USERNAME"
    admin_username = match.group(1)
    assert admin_username == "ci-smoke-operator@ci-smoke.example"
    assert is_valid_email_address(admin_username)
    assert not admin_username.endswith((".invalid", ".test"))
    assert 'ADMIN_USERNAME=ci-smoke-operator"' not in run
    # Existing synthetic TLS/public host env stays unchanged.
    assert 'echo "NGINX_PUBLIC_HOST=ci-smoke.invalid"' in run
    assert "echo 'CORS_ORIGINS=[\"https://ci-smoke.invalid\"]'" in run
    assert "ports: !reset []" in run


def test_smoke_environment_generates_throwaway_redis_auth_material(
    workflow: dict[str, Any],
) -> None:
    job = _jobs(workflow)["ci-deployable-images"]
    prepare = next(
        step
        for step in job["steps"]
        if step.get("name") == "Prepare the synthetic smoke environment"
    )
    run = str(prepare["run"])
    assert "secret() { python3 -c" in run
    assert 'secrets_dir="docker/secrets"' in run
    assert 'mkdir -p "${secrets_dir}"' in run
    assert 'redis_password="$(secret)"' in run
    assert 'printf \'%s\' "${redis_password}" > "${secrets_dir}/redis_password"' in run
    assert (
        "printf 'dir /data\\nrequirepass %s\\n' \"${redis_password}\" "
        '> "${secrets_dir}/redis.conf"' in run
    )
    assert (
        'chmod 0644 "${secrets_dir}/redis_password" "${secrets_dir}/redis.conf"' in run
    )
    assert "unset redis_password" in run
    # Generated secret material is never echoed into env files or logs.
    assert "REDIS__PASSWORD=" not in run
    assert 'echo "${redis_password}"' not in run
    assert "cat ${secrets_dir}/redis_password" not in run
    # The disposable job never uploads generated secret material as an artifact.
    assert "upload-artifact" not in "\n".join(
        str(step.get("uses", "")) for step in job["steps"]
    )


def test_smoke_failure_prints_bounded_sanitized_diagnostics_and_cleans_up(
    workflow: dict[str, Any],
) -> None:
    job = _jobs(workflow)["ci-deployable-images"]
    smoke = next(
        step
        for step in job["steps"]
        if step.get("name") == "Smoke the disposable production stack"
    )
    run = str(smoke["run"])
    assert "set -euo pipefail" in run
    assert "cleanup() { compose down -v --remove-orphans" in run
    assert "trap on_exit EXIT" in run
    on_exit = run[run.index("on_exit() {") : run.index("trap on_exit EXIT")]
    assert 'if [ "${status}" -ne 0 ]; then' in on_exit
    assert "diagnostics || true" in on_exit
    assert on_exit.index("diagnostics || true") < on_exit.index("cleanup")
    assert "compose logs --no-color --tail=100 db redis migrate app nginx" in run
    assert "| tail -n 200" in run
    assert "| cut -c1-400" in run
    assert "| head -c 24000" in run
    assert "[REDACTED]" in run
    assert "/home/|/Users/|/root/" in run
    # Existing probes and teardown behavior remain.
    assert '":01BB" /proc/net/tcp' in run
    assert "Location: https://ci-smoke.invalid/" in run
    assert "wget -qO- http://127.0.0.1/health" in run
    assert "compose down -v --remove-orphans" in run
    tear_down = next(
        step
        for step in job["steps"]
        if step.get("name") == "Tear down the disposable image smoke stack"
    )
    assert tear_down["if"] == "always()"
    assert "down -v --remove-orphans || true" in str(tear_down["run"])


# --- Makefile canonical entries and fast path --------------------------------


def test_makefile_exposes_the_canonical_entries_and_fast_path() -> None:
    text = _MAKEFILE.read_text(encoding="utf-8")
    assert "'static-quality'   { Invoke-StaticQuality }" in text
    assert "'performance-gate' { Invoke-PerformanceGate -Argv $Rest }" in text

    static_body = _function_body(text, "Invoke-StaticQuality")
    assert "static_quality_gate.py" in static_body
    assert "static:knip" in static_body
    assert "static:jscpd" in static_body
    assert "--reporter json" in static_body
    assert "--reporters json" in static_body
    assert "tests/test_api_layering.py" in static_body
    assert "tests/test_architecture_hygiene.py" in static_body
    assert "--no-cov" in static_body

    fast_body = _function_body(text, "Invoke-TestFast")
    assert "tests/test_time_utils.py" in fast_body
    assert "tests/test_api_layering.py" in fast_body
    assert "tests/test_architecture_hygiene.py" in fast_body

    gate_body = _function_body(text, "Invoke-PerformanceGate")
    assert "performance_regression.py" in gate_body
    assert "'route'" in gate_body
    assert "'run'" in gate_body
    assert "pr_bounded" in gate_body
    assert "'--lane', 'pull_request'" in gate_body
    assert "worktree add --detach" in gate_body
    assert "worktree remove --force" in gate_body
    resolver = _function_body(text, "Resolve-PerformanceGateArguments")
    assert "PERF_BASE_SHA" in resolver
    assert "PERF_CANDIDATE_SHA" in resolver
    assert "'hosted'" in resolver


# --- Selection logic ---------------------------------------------------------


def test_unknown_shared_and_empty_scope_require_the_complete_bounded_suite(
    pr: types.ModuleType,
) -> None:
    cases = [
        (["unmapped/new-file.bin"], "unmapped_or_cross_cutting"),
        (["tests/conftest.py"], "unmapped_or_cross_cutting"),
        (["Makefile.ps1"], "performance_relevant_change"),
        (["src/mkobi/app.py"], "performance_relevant_change"),
        ([], "empty_scope_escalated"),
        (None, "missing_scope_escalated"),
    ]
    for paths, reason_code in cases:
        result = pr.route_impact(
            base_sha=_BASE,
            candidate_sha=_HEAD,
            changed_paths=paths,
            envelope=pr.BOUNDED_PR_ENVELOPE,
        )
        assert result.decision is pr.RouteDecision.RUNTIME_REQUIRED, paths
        assert result.reason_code == reason_code, paths
        assert result.scenarios == ("baseline_1x", "read_3x"), paths
        assert result.gate_passed is True
        validated = pr.validate_routing_document(
            result.to_dict(), envelope=pr.BOUNDED_PR_ENVELOPE
        )
        assert validated.decision is pr.RouteDecision.RUNTIME_REQUIRED

    mixed = pr.route_impact(
        base_sha=_BASE,
        candidate_sha=_HEAD,
        changed_paths=["docs/06-backend/testing.md", "src/mkobi/app.py"],
        envelope=pr.BOUNDED_PR_ENVELOPE,
    )
    assert mixed.decision is pr.RouteDecision.RUNTIME_REQUIRED
    assert mixed.scenarios == ("baseline_1x", "read_3x")


def test_docs_only_skip_is_recorded_and_never_skips_deterministic_checks(
    pr: types.ModuleType,
) -> None:
    result = pr.route_impact(
        base_sha=_BASE,
        candidate_sha=_HEAD,
        changed_paths=["docs/06-backend/testing.md"],
        envelope=pr.BOUNDED_PR_ENVELOPE,
    )
    assert result.decision is pr.RouteDecision.RUNTIME_SKIP_NON_IMPACT
    assert result.scenarios == ()
    document = result.to_dict()
    assert document["deterministic_checks"] == "required"
    assert document["test_shadow"] == "advisory_unchanged"
    validated = pr.validate_routing_document(document, envelope=pr.BOUNDED_PR_ENVELOPE)
    assert validated.decision is pr.RouteDecision.RUNTIME_SKIP_NON_IMPACT

    reference = pr.load_protected_reference(_REPO_ROOT)
    report = pr.evaluate_comparison(
        candidate_run=None,
        base_run=None,
        reference=reference,
        candidate_sha=_HEAD,
        base_sha=_BASE,
        envelope=pr.BOUNDED_PR_ENVELOPE,
        routing=result,
    )
    assert report["regression_verdict"]["status"] == "skip_non_impact"
    assert report["routing"]["deterministic_checks"] == "required"
    assert report["exit_code"] == 0

    failed = pr.evaluate_comparison(
        candidate_run=None,
        base_run=None,
        reference=reference,
        candidate_sha=_HEAD,
        base_sha=_BASE,
        envelope=pr.BOUNDED_PR_ENVELOPE,
        routing=result,
        deterministic_checks_passed=False,
    )
    assert failed["regression_verdict"]["status"] == "fail"
    assert failed["regression_verdict"]["reason_code"] == "deterministic_checks_failed"
    assert failed["exit_code"] == 1


def _reference_repo_copy(tmp_path: Path) -> Path:
    repo = tmp_path / "reference-repo"
    for relative in (_REFERENCE_REL, _MANIFEST_REL, _FIXTURE_MODULE_REL):
        target = repo / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((_REPO_ROOT / relative).read_bytes())
    reference_path = repo / _REFERENCE_REL
    reference_path.write_bytes(
        reference_path.read_bytes().replace(b"253.972", b"253.973")
    )
    return repo


def test_fail_closed_states_never_pass(pr: types.ModuleType, tmp_path: Path) -> None:
    reference = pr.load_protected_reference(_REPO_ROOT)
    invalid = pr.route_impact(
        base_sha="not-a-sha",
        candidate_sha=_HEAD,
        changed_paths=["docs/06-backend/testing.md"],
        envelope=pr.BOUNDED_PR_ENVELOPE,
    )
    assert invalid.decision is pr.RouteDecision.INVALID_ROUTING
    assert invalid.gate_passed is False
    assert (
        pr.validate_routing_document(
            invalid.to_dict(), envelope=pr.BOUNDED_PR_ENVELOPE
        ).decision
        is pr.RouteDecision.INVALID_ROUTING
    )
    invalid_report = pr.evaluate_comparison(
        candidate_run=None,
        base_run=None,
        reference=reference,
        candidate_sha=_HEAD,
        base_sha=_BASE,
        envelope=pr.BOUNDED_PR_ENVELOPE,
        routing=invalid,
    )
    assert invalid_report["regression_verdict"]["status"] == "fail"
    assert invalid_report["regression_verdict"]["reason_code"] == "invalid_routing"
    assert invalid_report["exit_code"] == 1

    required = pr.route_impact(
        base_sha=_BASE,
        candidate_sha=_HEAD,
        changed_paths=["src/mkobi/app.py"],
        envelope=pr.BOUNDED_PR_ENVELOPE,
    )
    missing_report = pr.evaluate_comparison(
        candidate_run=None,
        base_run=None,
        reference=reference,
        candidate_sha=_HEAD,
        base_sha=_BASE,
        envelope=pr.BOUNDED_PR_ENVELOPE,
        routing=required,
    )
    assert missing_report["regression_verdict"]["status"] == "fail"
    assert (
        missing_report["regression_verdict"]["reason_code"]
        == "missing_required_measurement"
    )
    assert missing_report["exit_code"] == 1

    invalid_reference = pr.load_protected_reference(_reference_repo_copy(tmp_path))
    assert invalid_reference.verified is False
    invalid_reference_report = pr.evaluate_comparison(
        candidate_run=None,
        base_run=None,
        reference=invalid_reference,
        candidate_sha=_HEAD,
        base_sha=_BASE,
        envelope=pr.BOUNDED_PR_ENVELOPE,
    )
    assert (
        invalid_reference_report["regression_verdict"]["status"] == "invalid_reference"
    )
    assert invalid_reference_report["exit_code"] == 1

    assert pr.report_exit_code(pr.RegressionVerdict.REGRESSION) == 1
    assert pr.report_exit_code(pr.RegressionVerdict.INCONCLUSIVE) == 2
    assert pr.report_exit_code(pr.RegressionVerdict.UNAVAILABLE) == 2
    assert pr.report_exit_code(pr.RegressionVerdict.INVALID_REFERENCE) == 1
    assert pr.report_exit_code(pr.RegressionVerdict.FAIL) == 1
    assert pr.report_exit_code(pr.RegressionVerdict.PASS) == 0
    assert pr.report_exit_code(pr.RegressionVerdict.SKIP_NON_IMPACT) == 0


# --- Static-quality gate fixtures -------------------------------------------


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _write_json(path: Path, document: Any) -> Path:
    return _write(path, json.dumps(document, indent=2) + "\n")


def _manifest_entry(gate: str, rule: str, **fields: Any) -> dict[str, Any]:
    return {
        "gate": gate,
        "rule": rule,
        **fields,
        "owner": "fixture-owner",
        "rationale": "negative-control fixture",
        "reentry": {"condition": "remove in fixture", "expires": "2099-01-01"},
    }


def _frontend_fixture(
    tmp_path: Path, static_gate: types.ModuleType
) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    root = tmp_path / "repo"
    _write(root / "frontend/src/unused.ts", "export const unused = 1\n")
    _write(root / "frontend/src/a.ts", "export const a = 1\n")
    _write(root / "frontend/src/b.ts", "export const b = 1\n")
    fragment = "export const shared = 1;\nexport const helper = 2;\n"
    fingerprint = static_gate._jscpd_clone_fingerprint(
        format_name="typescript",
        fragment=fragment,
        lines=25,
        tokens=120,
        kind="exact",
    )
    manifest = {
        "schema_version": 1,
        "entries": [
            _manifest_entry(
                "frontend-static-quality",
                "knip-unused-file",
                path="frontend/src/unused.ts",
            ),
            _manifest_entry(
                "frontend-static-quality",
                "jscpd-clone-pair",
                fingerprint=fingerprint,
                paths=["frontend/src/a.ts", "frontend/src/b.ts"],
            ),
        ],
    }
    _write_json(root / "tests/fixtures/static_quality_exceptions.json", manifest)
    knip_report = {
        "issues": [
            {
                "file": "src/unused.ts",
                "dependencies": [],
                "devDependencies": [],
                "exports": [{"name": "unused"}],
                "files": [{"name": "src/unused.ts"}],
                "types": [],
            }
        ],
        "suppressed": [],
    }
    jscpd_report = {
        "duplicates": [
            {
                "firstFile": {"name": "frontend\\src\\a.ts"},
                "secondFile": {"name": "frontend\\src\\b.ts"},
                "format": "typescript",
                "fragment": fragment,
                "kind": "exact",
                "lines": 25,
                "tokens": 120,
            }
        ],
        "statistics": {},
    }
    return root, knip_report, jscpd_report


def test_static_quality_checker_positive_fixture_passes(
    static_gate: types.ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, knip, jscpd = _frontend_fixture(tmp_path, static_gate)
    result = static_gate.evaluate_frontend_static_quality(
        repo_root=root,
        knip_report=knip,
        jscpd_report=jscpd,
        today=date(2026, 12, 21),
    )
    assert result.passed is True, result.problems
    assert result.observed_knip_files == ("frontend/src/unused.ts",)
    assert result.observed_knip_dependencies == ()
    assert result.advisory_exports == 1
    assert result.advisory_types == 0
    assert result.observed_clone_pairs == (("frontend/src/a.ts", "frontend/src/b.ts"),)
    assert result.matched_manifest_entries == 2

    knip_path = _write_json(tmp_path / "knip.json", knip)
    jscpd_path = _write_json(tmp_path / "jscpd.json", jscpd)
    code = static_gate.main([
        "check",
        "--repo-root",
        str(root),
        "--knip-report",
        str(knip_path),
        "--jscpd-report",
        str(jscpd_path),
        "--today",
        "2026-12-21",
    ])
    assert code == 0
    output = capsys.readouterr().out
    assert "verdict: 0 fail" in output


def test_static_quality_checker_fails_unlisted_findings_and_allows_genuine_reduction(
    static_gate: types.ModuleType, tmp_path: Path
) -> None:
    root, knip, jscpd = _frontend_fixture(tmp_path, static_gate)
    today = date(2026, 12, 21)

    extra_knip = copy.deepcopy(knip)
    extra_knip["issues"].append({
        "file": "src/new-unused.ts",
        "dependencies": [],
        "devDependencies": [],
        "exports": [],
        "files": [{"name": "src/new-unused.ts"}],
        "types": [],
    })
    result = static_gate.evaluate_frontend_static_quality(
        repo_root=root,
        knip_report=extra_knip,
        jscpd_report=jscpd,
        today=today,
    )
    assert result.passed is False
    assert result.problems == ("unlisted knip unused file: frontend/src/new-unused.ts",)

    dependency_knip = copy.deepcopy(knip)
    dependency_knip["issues"].append({
        "file": "package.json",
        "dependencies": [{"name": "left-pad", "line": 6, "col": 6, "pos": 95}],
        "devDependencies": [],
        "exports": [],
        "files": [],
        "types": [],
    })
    result = static_gate.evaluate_frontend_static_quality(
        repo_root=root,
        knip_report=dependency_knip,
        jscpd_report=jscpd,
        today=today,
    )
    assert result.problems == (
        "unlisted knip blocking dependency finding: "
        "dependencies:left-pad (frontend/package.json)",
    )

    extra_jscpd = copy.deepcopy(jscpd)
    extra_jscpd["duplicates"].append({
        "firstFile": {"name": "frontend\\src\\a.ts"},
        "secondFile": {"name": "frontend\\src\\c.ts"},
        "format": "typescript",
        "fragment": "export const c = 1;\nexport const cHelper = 2;\n",
        "kind": "exact",
        "lines": 21,
        "tokens": 105,
    })
    result = static_gate.evaluate_frontend_static_quality(
        repo_root=root,
        knip_report=knip,
        jscpd_report=extra_jscpd,
        today=today,
    )
    assert result.problems == (
        "unlisted jscpd clone pair: "
        "frontend/src/a.ts <-> frontend/src/c.ts (21 lines, 105 tokens)",
    )

    no_knip = copy.deepcopy(knip)
    no_knip["issues"] = []
    result = static_gate.evaluate_frontend_static_quality(
        repo_root=root,
        knip_report=no_knip,
        jscpd_report=jscpd,
        today=today,
    )
    assert result.problems == (
        "stale knip-unused-file exception: frontend/src/unused.ts",
    )

    no_jscpd = copy.deepcopy(jscpd)
    no_jscpd["duplicates"] = []
    result = static_gate.evaluate_frontend_static_quality(
        repo_root=root,
        knip_report=knip,
        jscpd_report=no_jscpd,
        today=today,
    )
    # A genuine reduction in clone occurrences passes without making the
    # reviewed baseline stale; the reviewed entries stay recorded until a
    # separate reviewed manifest change removes them.
    assert result.passed is True, result.problems
    assert result.problems == ()
    assert result.observed_clone_pairs == ()
    assert result.matched_manifest_entries == 1

    knip_path = _write_json(tmp_path / "knip.json", knip)
    # The CLI must fail on a new unlisted clone pair and return non-zero.
    jscpd_path = _write_json(tmp_path / "bad-jscpd.json", extra_jscpd)
    code = static_gate.main([
        "check",
        "--repo-root",
        str(root),
        "--knip-report",
        str(knip_path),
        "--jscpd-report",
        str(jscpd_path),
        "--today",
        "2026-12-21",
    ])
    assert code == 1


def test_static_quality_checker_fails_missing_metadata_expired_and_bad_reports(
    static_gate: types.ModuleType, tmp_path: Path
) -> None:
    root, knip, jscpd = _frontend_fixture(tmp_path, static_gate)
    entry = _manifest_entry(
        "frontend-static-quality",
        "knip-unused-file",
        path="frontend/src/unused.ts",
    )
    entry.pop("owner")
    entry["reentry"] = {"condition": "expired fixture", "expires": "2020-01-01"}
    clone_entry = _manifest_entry(
        "frontend-static-quality",
        "jscpd-clone-pair",
        fingerprint="0123456789abcdef",
        paths=["frontend/src/a.ts", "frontend/src/b.ts"],
    )
    result = static_gate.evaluate_frontend_static_quality(
        repo_root=root,
        knip_report=knip,
        jscpd_report=jscpd,
        manifest_entries=[entry, clone_entry],
        today=date(2026, 12, 21),
    )
    assert any("missing required field 'owner'" in item for item in result.problems)
    assert any("expired re-entry" in item for item in result.problems)

    malformed = _write(tmp_path / "malformed.json", "{not-json")
    valid_knip = _write_json(tmp_path / "knip.json", knip)
    valid_jscpd = _write_json(tmp_path / "jscpd.json", jscpd)
    assert (
        static_gate.main([
            "check",
            "--repo-root",
            str(root),
            "--knip-report",
            str(malformed),
            "--jscpd-report",
            str(valid_jscpd),
        ])
        == 2
    )
    assert (
        static_gate.main([
            "check",
            "--repo-root",
            str(root),
            "--knip-report",
            str(valid_knip),
            "--jscpd-report",
            str(tmp_path / "absent.json"),
        ])
        == 2
    )


def test_static_quality_checker_enforces_reviewed_clone_identity_and_count(
    static_gate: types.ModuleType, tmp_path: Path
) -> None:
    root, knip, jscpd = _frontend_fixture(tmp_path, static_gate)
    today = date(2026, 12, 21)
    original = jscpd["duplicates"][0]
    reviewed_fingerprint = static_gate._jscpd_clone_fingerprint(
        format_name=original["format"],
        fragment=original["fragment"],
        lines=original["lines"],
        tokens=original["tokens"],
        kind=original["kind"],
    )

    replayed = copy.deepcopy(jscpd)
    replayed["duplicates"].append(copy.deepcopy(original))
    result = static_gate.evaluate_frontend_static_quality(
        repo_root=root,
        knip_report=knip,
        jscpd_report=replayed,
        today=today,
    )
    assert result.passed is False
    assert any(
        problem.startswith("duplicate jscpd clone occurrence of reviewed baseline:")
        and reviewed_fingerprint in problem
        for problem in result.problems
    ), result.problems

    for field, replacement in (
        ("fragment", "export const replaced = 1;\nexport const body = 2;\n"),
        ("lines", 26),
        ("tokens", 121),
        ("format", "tsx"),
    ):
        changed = copy.deepcopy(jscpd)
        changed["duplicates"][0][field] = replacement
        result = static_gate.evaluate_frontend_static_quality(
            repo_root=root,
            knip_report=knip,
            jscpd_report=changed,
            today=today,
        )
        assert result.passed is False, field
        assert any(
            problem.startswith(
                "unlisted jscpd clone fragment in reviewed pair: "
                "frontend/src/a.ts <-> frontend/src/b.ts ("
            )
            and "tokens)" in problem
            for problem in result.problems
        ), (field, result.problems)
        assert result.matched_manifest_entries == 1

    fourth = copy.deepcopy(jscpd)
    fourth["duplicates"].append({
        "firstFile": {
            "name": "frontend\\src\\a.ts",
            "start": 500,
            "end": 700,
            "startLoc": {"line": 500, "column": 0, "position": 1000},
            "endLoc": {"line": 700, "column": 0, "position": 2000},
        },
        "secondFile": {
            "name": "frontend\\src\\b.ts",
            "start": 900,
            "end": 1100,
            "startLoc": {"line": 900, "column": 0, "position": 3000},
            "endLoc": {"line": 1100, "column": 0, "position": 4000},
        },
        "format": "typescript",
        "fragment": "export const injected = 1;\n".join(
            f"export const cloneLine{index} = {index};\\n" for index in range(20)
        ),
        "kind": "exact",
        "lines": 200,
        "tokens": 1200,
    })
    result = static_gate.evaluate_frontend_static_quality(
        repo_root=root,
        knip_report=knip,
        jscpd_report=fourth,
        today=today,
    )
    assert result.passed is False
    assert any(
        problem.startswith(
            "unlisted jscpd clone fragment in reviewed pair: "
            "frontend/src/a.ts <-> frontend/src/b.ts (200 lines, 1200 tokens)"
        )
        for problem in result.problems
    ), result.problems

    same_file = copy.deepcopy(jscpd)
    same_file["duplicates"].append({
        "firstFile": {"name": "frontend\\src\\a.ts"},
        "secondFile": {"name": "frontend\\src\\a.ts"},
        "format": "typescript",
        "fragment": "export const sameFile = 1;\nexport const sameBody = 2;\n",
        "kind": "exact",
        "lines": 22,
        "tokens": 110,
    })
    result = static_gate.evaluate_frontend_static_quality(
        repo_root=root,
        knip_report=knip,
        jscpd_report=same_file,
        today=today,
    )
    assert result.passed is False
    assert any(
        problem.startswith(
            "unlisted jscpd clone pair: frontend/src/a.ts (intra-file) "
            "(22 lines, 110 tokens)"
        )
        for problem in result.problems
    ), result.problems


def test_static_quality_checker_counts_same_file_clone_identity_and_reduction(
    static_gate: types.ModuleType, tmp_path: Path
) -> None:
    root, knip, jscpd = _frontend_fixture(tmp_path, static_gate)
    today = date(2026, 12, 21)
    manifest_path = root / "tests/fixtures/static_quality_exceptions.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    fragment = "const sameFileA = 1;\nconst sameFileB = 2;\n"
    fingerprint = static_gate._jscpd_clone_fingerprint(
        format_name="typescript",
        fragment=fragment,
        lines=20,
        tokens=100,
        kind="exact",
    )
    same_file_entry = _manifest_entry(
        "frontend-static-quality",
        "jscpd-clone-pair",
        fingerprint=fingerprint,
        paths=["frontend/src/a.ts"],
    )
    entries = [*manifest["entries"], same_file_entry]
    same_file = {
        "firstFile": {"name": "frontend\\src\\a.ts"},
        "secondFile": {"name": "frontend\\src\\a.ts"},
        "format": "typescript",
        "fragment": fragment,
        "kind": "exact",
        "lines": 20,
        "tokens": 100,
    }
    clean_report = copy.deepcopy(jscpd)
    clean_report["duplicates"] = [same_file]
    result = static_gate.evaluate_frontend_static_quality(
        repo_root=root,
        knip_report=knip,
        jscpd_report=clean_report,
        manifest_entries=entries,
        today=today,
    )
    assert result.passed is True, result.problems
    assert result.observed_clone_pairs == (("frontend/src/a.ts",),)
    assert result.matched_manifest_entries == 2

    # Adding a second occurrence of the reviewed same-file identity fails.
    replayed = copy.deepcopy(clean_report)
    replayed["duplicates"].append(copy.deepcopy(same_file))
    result = static_gate.evaluate_frontend_static_quality(
        repo_root=root,
        knip_report=knip,
        jscpd_report=replayed,
        manifest_entries=entries,
        today=today,
    )
    assert result.passed is False
    assert any(
        problem.startswith("duplicate jscpd clone occurrence of reviewed baseline:")
        for problem in result.problems
    ), result.problems

    # Replacing the fragment inside the reviewed same-file path fails.
    replaced = copy.deepcopy(clean_report)
    replaced["duplicates"][0]["fragment"] = "const replacement = 1;\n"
    result = static_gate.evaluate_frontend_static_quality(
        repo_root=root,
        knip_report=knip,
        jscpd_report=replaced,
        manifest_entries=entries,
        today=today,
    )
    assert result.passed is False
    assert any(
        problem.startswith(
            "unlisted jscpd clone fragment in reviewed pair: "
            "frontend/src/a.ts (intra-file) (20 lines, 100 tokens)"
        )
        for problem in result.problems
    ), result.problems

    # A genuine reduction across a multi-identity reviewed baseline passes.
    second_fragment = "const sameFileC = 3;\nconst sameFileD = 4;\n"
    second_fingerprint = static_gate._jscpd_clone_fingerprint(
        format_name="typescript",
        fragment=second_fragment,
        lines=21,
        tokens=105,
        kind="exact",
    )
    second_entry = _manifest_entry(
        "frontend-static-quality",
        "jscpd-clone-pair",
        fingerprint=second_fingerprint,
        paths=["frontend/src/a.ts"],
    )
    second_clone = {
        **same_file,
        "fragment": second_fragment,
        "lines": 21,
        "tokens": 105,
    }
    both_entries = [*entries, second_entry]
    both = copy.deepcopy(clean_report)
    both["duplicates"].append(second_clone)
    result = static_gate.evaluate_frontend_static_quality(
        repo_root=root,
        knip_report=knip,
        jscpd_report=both,
        manifest_entries=both_entries,
        today=today,
    )
    assert result.passed is True, result.problems
    assert result.matched_manifest_entries == 3
    reduced = copy.deepcopy(both)
    reduced["duplicates"] = [same_file]
    result = static_gate.evaluate_frontend_static_quality(
        repo_root=root,
        knip_report=knip,
        jscpd_report=reduced,
        manifest_entries=both_entries,
        today=today,
    )
    assert result.passed is True, result.problems
    assert result.matched_manifest_entries == 2


def _node_tool(path: Path) -> bool:
    return shutil.which("node") is not None and path.is_file()


_KNOB_JSCPD_JS = _REPO_ROOT / "frontend" / "node_modules" / "jscpd" / "run-jscpd.js"
_KNOB_KNIP_JS = _REPO_ROOT / "frontend" / "node_modules" / "knip" / "bin" / "knip.js"


@pytest.mark.skipif(
    not _node_tool(_KNOB_JSCPD_JS) or not _node_tool(_KNOB_KNIP_JS),
    reason="node and the pinned frontend static-quality tools are not installed",
)
def test_real_knip_and_jscpd_negative_controls_fail_unlisted(
    static_gate: types.ModuleType, tmp_path: Path
) -> None:
    node = shutil.which("node")
    assert node is not None

    jscpd_fixture = tmp_path / "jscpd-fixture"
    duplicated = (
        "\n".join(f"export const value{index} = {index};" for index in range(20)) + "\n"
    )
    _write(jscpd_fixture / "src/dup-a.ts", duplicated)
    _write(jscpd_fixture / "src/dup-b.ts", duplicated)
    jscpd_out = tmp_path / "jscpd-out"
    jscpd_proc = subprocess.run(
        [
            node,
            str(_KNOB_JSCPD_JS),
            "--min-lines",
            "20",
            "--min-tokens",
            "100",
            "--reporters",
            "json",
            "--output",
            str(jscpd_out),
            "src",
        ],
        cwd=jscpd_fixture,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    jscpd_report_path = jscpd_out / "jscpd-report.json"
    assert jscpd_report_path.is_file(), jscpd_proc.stderr
    jscpd_report = json.loads(jscpd_report_path.read_text(encoding="utf-8"))
    assert jscpd_report["duplicates"], jscpd_proc.stdout
    jscpd_result = static_gate.evaluate_frontend_static_quality(
        repo_root=jscpd_fixture,
        knip_report={"issues": [], "suppressed": []},
        jscpd_report=jscpd_report,
        manifest_entries=[],
        today=date(2026, 12, 21),
        knip_path_prefix="",
    )
    assert any(
        problem.startswith("unlisted jscpd clone pair:")
        for problem in jscpd_result.problems
    ), jscpd_result.problems

    # The same real tool output matches a reviewed content identity, while a
    # replayed occurrence or changed fragment at constant count is rejected.
    real_duplicate = jscpd_report["duplicates"][0]
    real_entry = _manifest_entry(
        "frontend-static-quality",
        "jscpd-clone-pair",
        fingerprint=static_gate._jscpd_clone_fingerprint(
            format_name=real_duplicate["format"],
            fragment=real_duplicate["fragment"],
            lines=real_duplicate["lines"],
            tokens=real_duplicate["tokens"],
            kind=real_duplicate.get("kind"),
        ),
        paths=["src/dup-a.ts", "src/dup-b.ts"],
    )
    clean_jscpd = static_gate.evaluate_frontend_static_quality(
        repo_root=jscpd_fixture,
        knip_report={"issues": [], "suppressed": []},
        jscpd_report=jscpd_report,
        manifest_entries=[real_entry],
        today=date(2026, 12, 21),
        knip_path_prefix="",
        clone_path_prefix="src/",
    )
    assert clean_jscpd.passed is True, clean_jscpd.problems
    assert clean_jscpd.matched_manifest_entries == 1

    replayed_jscpd_report = copy.deepcopy(jscpd_report)
    replayed_jscpd_report["duplicates"].append(copy.deepcopy(real_duplicate))
    replayed_jscpd = static_gate.evaluate_frontend_static_quality(
        repo_root=jscpd_fixture,
        knip_report={"issues": [], "suppressed": []},
        jscpd_report=replayed_jscpd_report,
        manifest_entries=[real_entry],
        today=date(2026, 12, 21),
        knip_path_prefix="",
        clone_path_prefix="src/",
    )
    assert replayed_jscpd.passed is False
    assert any(
        problem.startswith("duplicate jscpd clone occurrence of reviewed baseline:")
        for problem in replayed_jscpd.problems
    ), replayed_jscpd.problems

    changed_jscpd_report = copy.deepcopy(jscpd_report)
    changed_jscpd_report["duplicates"][0]["fragment"] = "export const changed = 1;\n"
    changed_jscpd = static_gate.evaluate_frontend_static_quality(
        repo_root=jscpd_fixture,
        knip_report={"issues": [], "suppressed": []},
        jscpd_report=changed_jscpd_report,
        manifest_entries=[real_entry],
        today=date(2026, 12, 21),
        knip_path_prefix="",
        clone_path_prefix="src/",
    )
    assert changed_jscpd.passed is False
    assert any(
        problem.startswith("unlisted jscpd clone fragment in reviewed pair:")
        for problem in changed_jscpd.problems
    ), changed_jscpd.problems

    knip_fixture = tmp_path / "knip-fixture"
    _write_json(
        knip_fixture / "package.json",
        {
            "name": "knip-fixture",
            "version": "1.0.0",
            "type": "module",
            "dependencies": {"left-pad": "1.3.0"},
        },
    )
    _write(knip_fixture / "src/index.ts", "export const value = 1;\n")
    _write(knip_fixture / "src/unused.ts", "export const dead = 2;\n")
    knip_proc = subprocess.run(
        [
            node,
            str(_KNOB_KNIP_JS),
            "--directory",
            str(knip_fixture),
            "--reporter",
            "json",
            "--no-config-hints",
        ],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert knip_proc.returncode != 0, knip_proc.stdout
    knip_report = json.loads(knip_proc.stdout)
    knip_result = static_gate.evaluate_frontend_static_quality(
        repo_root=knip_fixture,
        knip_report=knip_report,
        jscpd_report={"duplicates": []},
        manifest_entries=[],
        today=date(2026, 12, 21),
        knip_path_prefix="",
    )
    assert "unlisted knip unused file: src/unused.ts" in knip_result.problems
    assert any(
        problem.startswith(
            "unlisted knip blocking dependency finding: dependencies:left-pad"
        )
        for problem in knip_result.problems
    ), knip_result.problems


# --- Canonical performance gate through Makefile.ps1 ------------------------


def _run_makefile(
    args: list[str], *, env_extra: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    pwsh = shutil.which("pwsh")
    assert pwsh is not None
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("PERF_")
        and key
        not in {
            "QUALIFICATION_RUN_KEY",
            "QUALIFICATION_INVOCATION_TOKEN",
            "GITHUB_SHA",
            "GITHUB_REF",
            "GITHUB_RUN_ID",
            "GITHUB_RUN_ATTEMPT",
        }
    }
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [pwsh, "-NoProfile", "-File", str(_MAKEFILE), *args],
        cwd=_REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def _changed_paths_file(tmp_path: Path, paths: list[str], name: str = "paths") -> Path:
    return _write_json(tmp_path / f"{name}.json", paths)


@pytest.mark.skipif(
    shutil.which("pwsh") is None,
    reason="pwsh is required to exercise Makefile.ps1",
)
def test_canonical_performance_gate_route_only_selection(tmp_path: Path) -> None:
    cases = [
        (
            "unknown",
            ["unmapped/new-file.bin"],
            "runtime_required",
            ["baseline_1x", "read_3x"],
            "unmapped_or_cross_cutting",
        ),
        (
            "shared",
            ["tests/conftest.py"],
            "runtime_required",
            ["baseline_1x", "read_3x"],
            "unmapped_or_cross_cutting",
        ),
        (
            "empty",
            [],
            "runtime_required",
            ["baseline_1x", "read_3x"],
            "empty_scope_escalated",
        ),
        (
            "docs",
            ["docs/06-backend/testing.md"],
            "runtime_skip_non_impact",
            [],
            "reviewed_non_impact_allowlist",
        ),
    ]
    for name, paths, decision, scenarios, reason_code in cases:
        output_dir = tmp_path / name
        changed = _changed_paths_file(tmp_path, paths, name)
        proc = _run_makefile([
            "performance-gate",
            "--route-only",
            "--base-sha",
            _BASE,
            "--candidate-sha",
            _HEAD,
            "--changed-paths-file",
            str(changed),
            "--output-dir",
            str(output_dir),
        ])
        assert proc.returncode == 0, (name, proc.stdout, proc.stderr)
        document = json.loads((output_dir / "routing.json").read_text(encoding="utf-8"))
        assert document["decision"] == decision, name
        assert document["scenarios"] == scenarios, name
        assert document["reason_code"] == reason_code, name
        assert document["deterministic_checks"] == "required", name
        assert document["envelope"] == "pr_bounded", name


@pytest.mark.skipif(
    shutil.which("pwsh") is None,
    reason="pwsh is required to exercise Makefile.ps1",
)
def test_canonical_performance_gate_invalid_routing_fails_nonzero(
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "invalid"
    changed = _changed_paths_file(tmp_path, ["docs/06-backend/testing.md"])
    proc = _run_makefile([
        "performance-gate",
        "--route-only",
        "--base-sha",
        "not-a-sha",
        "--candidate-sha",
        _HEAD,
        "--changed-paths-file",
        str(changed),
        "--output-dir",
        str(output_dir),
    ])
    assert proc.returncode == 1, (proc.stdout, proc.stderr)
    document = json.loads((output_dir / "routing.json").read_text(encoding="utf-8"))
    assert document["decision"] == "invalid_routing"
    assert document["gate_passed"] is False


@pytest.mark.skipif(
    shutil.which("pwsh") is None,
    reason="pwsh is required to exercise Makefile.ps1",
)
def test_canonical_performance_gate_docs_only_skip_records_report(
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "out"
    scratch_root = tmp_path / "scratch"
    changed = _changed_paths_file(tmp_path, ["docs/06-backend/testing.md"])
    proc = _run_makefile([
        "performance-gate",
        "--base-sha",
        _BASE,
        "--candidate-sha",
        _HEAD,
        "--merge-sha",
        _MERGE,
        "--lane-ref",
        "refs/pull/7/merge",
        "--changed-paths-file",
        str(changed),
        "--output-dir",
        str(output_dir),
        "--scratch-root",
        str(scratch_root),
        "--run-key",
        "pr-test-skip",
        "--invocation-token",
        "e" * 64,
        "--runner-policy",
        "hosted",
    ])
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    report = json.loads((output_dir / "report.json").read_text(encoding="utf-8"))
    assert report["regression_verdict"]["status"] == "skip_non_impact"
    assert report["exit_code"] == 0
    assert report["routing"]["decision"] == "runtime_skip_non_impact"
    assert report["routing"]["deterministic_checks"] == "required"
    assert report["revisions"]["candidate_sha"] == _HEAD
    assert report["revisions"]["base_sha"] == _BASE
    assert report["revisions"]["lane_identity"]["lane"] == "pull_request"
    assert report["envelope"]["name"] == "pr_bounded"
    assert report["envelope"]["max_wall_seconds"] == 15 * 60
    assert report["envelope"]["max_confirmation_reruns"] == 1
    assert report["envelope"]["max_scratch_bytes"] == 3 * 1024 * 1024 * 1024
    assert report["artifact_policy"]["retention_days"] == 7
    assert not (scratch_root / "origins").exists()


@pytest.mark.skipif(
    shutil.which("pwsh") is None,
    reason="pwsh is required to exercise Makefile.ps1",
)
def test_canonical_performance_gate_full_invalid_identity_fails_nonzero(
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "full-invalid"
    scratch_root = tmp_path / "scratch"
    proc = _run_makefile([
        "performance-gate",
        "--base-sha",
        "bad-base",
        "--candidate-sha",
        _HEAD,
        "--output-dir",
        str(output_dir),
        "--scratch-root",
        str(scratch_root),
        "--runner-policy",
        "local",
    ])
    assert proc.returncode != 0
    routing = json.loads((output_dir / "routing.json").read_text(encoding="utf-8"))
    assert routing["decision"] == "invalid_routing"
    assert not (scratch_root / "origins").exists()
