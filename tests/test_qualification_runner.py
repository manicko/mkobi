"""Deterministic tests for the canonical qualification runner.

No Docker or hosted Actions are started. A fake process seam and injected
resource probes exercise the suitability fail-closed checks, the bounded
synthetic smoke, cleanup proof, noise rejection, input/manifest validation and
the first-stage cell contract.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import time
import types
from collections import namedtuple
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_RUNNER_PATH = _REPO_ROOT / ".ai" / "tools" / "qualification_runner.py"
_REVISION = "a" * 40
_GIB = 1024**3
_MIB = 1024**2
_DiskUsage = namedtuple("DiskUsage", "total used free")


def _load_runner() -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(
        "qualification_runner_under_test", _RUNNER_PATH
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


class Layout:
    """Temporary workflow checkout, disposable origin and scratch root."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.repo = root / "repo"
        self.origin = root / "origin"
        self.scratch = root / "scratch"
        (self.repo / "docker").mkdir(parents=True)
        (self.origin / "docker").mkdir(parents=True)
        shutil.copyfile(
            _REPO_ROOT / "docker" / "docker-compose.yml",
            self.repo / "docker" / "docker-compose.yml",
        )
        shutil.copyfile(
            _REPO_ROOT / "docker" / "docker-compose.qualification.yml",
            self.repo / "docker" / "docker-compose.qualification.yml",
        )
        shutil.copyfile(
            _REPO_ROOT / "docker" / "docker-compose.yml",
            self.origin / "docker" / "docker-compose.yml",
        )
        self.revision = _REVISION

    def write_manifest(
        self, document: dict[str, Any], name: str = "manifest.json"
    ) -> str:
        (self.origin / name).write_text(json.dumps(document), encoding="utf-8")
        return name


@pytest.fixture
def layout(tmp_path: Path) -> Layout:
    return Layout(tmp_path)


class SecretFactory:
    """Generate deterministic synthetic credentials and retain them for checks."""

    def __init__(self) -> None:
        self.values: list[str] = []
        self._index = 0

    def __call__(self) -> str:
        self._index += 1
        value = f"synthetic-qual-secret-{self._index:02d}-" + "0" * 40
        self.values.append(value)
        return value


class FakeHost:
    """Stateful process seam for git, docker, compose and synthetic psql/redis."""

    def __init__(
        self,
        layout: Layout,
        *,
        origin_head: str | None = None,
        workflow_head: str | None = None,
    ) -> None:
        self.layout = layout
        self.origin = layout.origin.resolve()
        self.repo = layout.repo.resolve()
        self.origin_head = origin_head if origin_head is not None else layout.revision
        self.workflow_head = (
            workflow_head if workflow_head is not None else layout.revision
        )
        self.calls: list[list[str]] = []
        self.cwds: list[tuple[list[str], Path | None]] = []
        self.db_created = False
        self.db_dropped = False
        self.query_index = 0
        self.leftover = False
        self.wrong_correctness = False
        self.server_version_num = 180002

    def __call__(
        self,
        argv: Sequence[str],
        cwd: Path | None,
        env: Mapping[str, str] | None,
        timeout: float | None,
    ) -> tuple[int, str, str]:
        args = list(argv)
        self.calls.append(args)
        self.cwds.append((args, cwd))
        if args[:2] == ["git", "rev-parse"]:
            target = Path(cwd).resolve() if cwd is not None else None
            if target == self.origin:
                return 0, self.origin_head + "\n", ""
            if target == self.repo:
                return 0, self.workflow_head + "\n", ""
            return 0, "0" * 40 + "\n", ""
        if args[:2] == ["git", "--version"]:
            return 0, "git version 2.43.0\n", ""
        if args[:1] == ["uv"]:
            return 0, "uv 0.11.16\n", ""
        if args[:2] == ["docker", "version"]:
            return 0, "29.10.2\n", ""
        if args[:3] == ["docker", "compose", "version"]:
            return 0, "Docker Compose version v2.40.0\n", ""
        if args[:1] == [sys.executable]:
            completed = subprocess.run(
                args,
                cwd=str(cwd) if cwd is not None else None,
                env=dict(env) if env is not None else None,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            return completed.returncode, completed.stdout, completed.stderr
        if args[:2] == ["docker", "compose"]:
            return self._compose(args)
        if args[:2] == ["docker", "inspect"]:
            return self._inspect(args)
        if args[:2] == ["docker", "stats"]:
            return 0, "64.5MiB / 1GiB\n", ""
        is_resource_list = (
            args[:2] == ["docker", "ps"]
            or args[:3] == ["docker", "volume", "ls"]
            or args[:3] == ["docker", "network", "ls"]
        )
        if is_resource_list:
            if self.leftover:
                return 0, "leftover-resource\n", ""
            return 0, "", ""
        return 0, "", ""

    def _compose(self, args: list[str]) -> tuple[int, str, str]:
        if "config" in args or "pull" in args or "up" in args or "down" in args:
            return 0, "", ""
        if "ps" in args and "-q" in args:
            service = args[-1]
            return 0, f"{service}-container-id\n", ""
        if "exec" in args:
            if "psql" in args:
                return self._psql(args[-1])
            if "redis" in args:
                return self._redis(args[-1])
        return 0, "", ""

    def _psql(self, sql: str) -> tuple[int, str, str]:
        if "current_setting('server_version_num')" in sql:
            return 0, f"{self.server_version_num}|100|3\n", ""
        if sql.startswith("CREATE DATABASE"):
            self.db_created = True
            return 0, "", ""
        if sql.startswith("DROP DATABASE"):
            self.db_dropped = True
            return 0, "", ""
        if "FROM pg_database WHERE datname" in sql:
            return 0, ("0\n" if self.db_dropped else "1\n"), ""
        if sql.startswith("CREATE TABLE"):
            return 0, "", ""
        if sql == "SELECT count(*), sum(value) FROM qualification_probe":
            if self.wrong_correctness:
                return 0, "1999|2001000\n", ""
            return 0, "2000|2001000\n", ""
        if sql == "SELECT 1 / 0":
            return 1, "", "ERROR: division by zero\n"
        if "EXPLAIN (ANALYZE, FORMAT JSON)" in sql:
            self.query_index += 1
            value = 1.0 + (self.query_index % 3) * 0.01
            return 0, json.dumps([{"Execution Time": value}]), ""
        if "pg_database_size" in sql:
            return 0, "123456\n", ""
        return 0, "", ""

    def _redis(self, command: str) -> tuple[int, str, str]:
        if "wrong-qualification-probe" in command:
            return 1, "WRONGPASS invalid password\n", ""
        if "LLEN" in command:
            return 0, "0\n", ""
        if "ping" in command:
            return 0, "PONG\n", ""
        return 0, "", ""

    def _inspect(self, args: list[str]) -> tuple[int, str, str]:
        identifier = args[-1]
        if identifier.startswith("db"):
            nano_cpus, memory = 1_000_000_000, 1_073_741_824
        else:
            nano_cpus, memory = 500_000_000, 268_435_456
        payload = {
            "nano_cpus": nano_cpus,
            "memory": memory,
            "cpu_quota": 0,
            "cpu_period": 0,
            "status": "running",
        }
        return 0, json.dumps(payload), ""


def _hosted_env(revision: str, **overrides: str) -> dict[str, str]:
    env = {
        "GITHUB_ACTIONS": "true",
        "RUNNER_ENVIRONMENT": "github-hosted",
        "RUNNER_OS": "Linux",
        "RUNNER_ARCH": "X64",
        "ImageOS": "ubuntu24",
        "ImageVersion": "20261220.1",
        "GITHUB_WORKFLOW": "performance-qualification",
        "GITHUB_RUN_ID": "123456",
        "GITHUB_RUN_ATTEMPT": "2",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_REF_NAME": "main",
        "GITHUB_SHA": revision,
        "GITHUB_REPOSITORY": "example/mkobi",
    }
    env.update(overrides)
    return env


def _duty(runner: types.ModuleType, *, drift: float = 0.01) -> Any:
    return runner.DutyCycleProbe(
        busy_fractions=(0.10, 0.10 + drift),
        steal_fractions=(0.0, 0.0),
        drift_fraction=drift,
        max_busy_fraction=0.10 + drift,
        max_steal_fraction=0.0,
    )


def _deps(
    runner: types.ModuleType,
    host: FakeHost,
    *,
    env: Mapping[str, str] | None = None,
    free: int = 10 * _GIB,
    memory_total: int = 8 * _GIB,
    memory_available: int = 6 * _GIB,
    cpu: int | None = 2,
    duty: Any = None,
) -> tuple[Any, SecretFactory]:
    secrets = SecretFactory()
    usage = _DiskUsage(total=32 * _GIB, used=32 * _GIB - free, free=free)
    active_env = env if env is not None else _hosted_env(host.layout.revision)
    deps = runner.RunnerDeps(
        process_runner=host,
        disk_usage=lambda _path: usage,
        memory_reader=lambda: runner.MemoryInfo(memory_total, memory_available),
        cpu_counter=lambda: cpu,
        duty_cycle_reader=lambda: duty if duty is not None else _duty(runner),
        secret_factory=secrets,
        env=active_env,
        monotonic=time.monotonic,
    )
    return deps, secrets


def _compose_provisioning_calls(host: FakeHost) -> list[list[str]]:
    return [
        call
        for call in host.calls
        if call[:2] == ["docker", "compose"]
        and any(
            token in call for token in ("config", "pull", "up", "down", "exec", "ps")
        )
        and "version" not in call
    ]


def _common_args(
    layout: Layout,
    *,
    mode: str = "smoke",
    revision: str | None = None,
    workflow_sha: str | None = None,
    origin: Path | None = None,
    repo_root: Path | None = None,
    scratch_root: Path | None = None,
) -> list[str]:
    revision = revision or layout.revision
    return [
        "--mode",
        mode,
        "--revision-sha",
        revision,
        "--workflow-sha",
        workflow_sha or revision,
        "--origin",
        str(origin or layout.origin),
        "--runner-policy",
        "hosted",
        "--repo-root",
        str(repo_root or layout.repo),
        "--scratch-root",
        str(scratch_root or layout.scratch),
        "--run-key",
        "123456-2",
    ]


def _valid_manifest_dict(
    revision: str, *, cells: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    if cells is None:
        cells = [
            {"name": "baseline_1x", "kind": "read", "samples": 15},
            {"name": "read_3x", "kind": "read", "samples": 15},
            {"name": "fresh", "kind": "publication"},
            {"name": "append", "kind": "publication"},
            {"name": "concurrent_load", "kind": "concurrency"},
        ]
    return {
        "schema_version": "mkobi.qualification-manifest/v1",
        "mode": "first-stage",
        "revision_sha": revision,
        "budget_seconds": 3600,
        "recipe": {"name": "theiss-first-stage", "sha256": "b" * 64},
        "cells": cells,
    }


# --- Smoke and suitability --------------------------------------------------


def test_smoke_run_passes_and_writes_sanitized_result(
    runner: types.ModuleType, layout: Layout, capsys: pytest.CaptureFixture[str]
) -> None:
    host = FakeHost(layout)
    deps, secrets = _deps(runner, host)
    output = layout.root / "out" / "result.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)], deps=deps
    )
    assert code == 0, capsys.readouterr().out
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["schema_version"] == runner.SCHEMA_VERSION
    assert result["mode"] == "smoke"
    assert result["status"] == "passed"
    assert result["capacity_claim"] == "none"
    assert result["revisions"]["revision_sha"] == layout.revision
    assert result["runner"]["class"] == "github-hosted"
    assert result["github"]["run_id"] == "123456"
    assert result["github"]["run_attempt"] == "2"
    assert result["github"]["event_name"] == "workflow_dispatch"
    assert result["github"]["ref"] == "refs/heads/main"
    assert result["manifest"]["recipe"]["sha256"]
    assert result["manifest_sha256"]
    assert result["suitability"]["budgets"]["scratch_budget_bytes"] == 3 * _GIB
    assert result["suitability"]["production_parity"]["limits"] == (
        runner.PRODUCTION_LIMITS
    )
    run = result["run"]
    assert run["status"] == "passed"
    assert run["correctness"]["passed"] is True
    assert run["refusals"]["postgres_division_by_zero"]["passed"] is True
    assert run["refusals"]["redis_wrong_auth"]["passed"] is True
    assert run["timings"]["measured_samples"] == 7
    assert run["timings"]["stats"]["count"] == 7
    assert run["timings"]["scope"].startswith("synthetic suitability smoke")
    assert run["metrics"]["queue_depth"] == 0
    assert run["metrics"]["database_size_bytes"] == 123456
    assert run["metrics"]["resident_memory_mib"]["db"]["mib"] == 64.5
    assert run["metrics"]["storage"]["scratch_budget_bytes"] == 3 * _GIB
    assert run["resources"]["project"] == "mkobi-qual-123456-2"
    assert run["resources"]["database_name"] == "qual_123456_2"
    assert run["resources"]["queue_name"] == "qual_123456_2"
    assert result["noise"]["status"] == "stable"
    assert result["noise"]["comparison_permitted"] is True
    assert result["noise"]["capacity_claim_allowed"] is False
    assert result["cleanup"]["passed"] is True
    assert run["cleanup"]["passed"] is True
    assert run["cleanup"]["compose"]["absent"] == {
        "containers": True,
        "volumes": True,
        "networks": True,
    }
    assert any(call[-1] == "down" or "down" in call for call in host.calls)
    assert any(
        call[:2] == ["docker", "ps"] and "--filter" in call for call in host.calls
    )
    captured = capsys.readouterr().out
    artifact_text = output.read_text(encoding="utf-8")
    for value in secrets.values:
        assert value not in artifact_text
        assert value not in captured
    assert "DATABASE__PASSWORD" not in artifact_text
    assert not (layout.scratch / "123456-2").exists()
    assert not (layout.repo / "docker" / "secrets" / "qualification-123456-2").exists()


def test_suitability_fails_closed_on_measured_disk_floor(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    free = 6 * _GIB + 512 * _MIB
    deps, _ = _deps(runner, host, free=free)
    output = layout.root / "suitability.json"
    code = runner.main(
        ["suitability", *_common_args(layout), "--output", str(output)], deps=deps
    )
    assert code == 2
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["verdict"] == "refused"
    assert document["passed"] is False
    check = next(c for c in document["checks"] if c["name"] == "disk_envelope")
    assert check["passed"] is False
    assert check["measured"]["free_bytes"] == free
    assert check["measured"]["reserve_bytes"] == 6 * _GIB
    assert check["measured"]["scratch_budget_bytes"] == 512 * _MIB
    assert any("measured free" in failure for failure in document["failures"])
    assert _compose_provisioning_calls(host) == []


@pytest.mark.parametrize(
    ("overrides", "failing_check"),
    [
        ({"RUNNER_ENVIRONMENT": "self-hosted"}, "github_hosted_runner"),
        ({"GITHUB_EVENT_NAME": "push"}, "workflow_dispatch_event"),
        ({"GITHUB_WORKFLOW": "ci"}, "workflow_identity"),
        ({"GITHUB_RUN_ID": ""}, "run_identity"),
    ],
)
def test_suitability_rejects_unapproved_runner_or_trigger(
    runner: types.ModuleType,
    layout: Layout,
    overrides: dict[str, str],
    failing_check: str,
) -> None:
    host = FakeHost(layout)
    env = _hosted_env(layout.revision, **overrides)
    deps, _ = _deps(runner, host, env=env)
    output = layout.root / f"{failing_check}.json"
    code = runner.main(
        ["suitability", *_common_args(layout), "--output", str(output)], deps=deps
    )
    assert code == 2
    document = json.loads(output.read_text(encoding="utf-8"))
    failed = {check["name"] for check in document["checks"] if not check["passed"]}
    assert failing_check in failed
    assert _compose_provisioning_calls(host) == []


def test_suitability_rejects_revision_not_matching_dispatch(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(
        runner,
        host,
        env=_hosted_env(layout.revision, GITHUB_SHA="c" * 40),
    )
    code = runner.main(["suitability", *_common_args(layout)], deps=deps)
    assert code == 2


def test_origin_revision_mismatch_is_unavailable_and_does_not_provision(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout, origin_head="d" * 40)
    deps, _ = _deps(runner, host)
    output = layout.root / "result.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)], deps=deps
    )
    assert code == 2
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "unavailable"
    assert _compose_provisioning_calls(host) == []


def test_cleanup_leftover_fails_the_smoke(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    host.leftover = True
    deps, secrets = _deps(runner, host)
    output = layout.root / "result.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)], deps=deps
    )
    assert code == 1
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert document["cleanup"]["passed"] is False
    assert "compose_cleanup_unproved" in document["cleanup"]["failures"]
    assert document["run"]["cleanup"]["passed"] is False
    for value in secrets.values:
        assert value not in output.read_text(encoding="utf-8")


def test_noise_rejection_fails_the_smoke_and_blocks_comparison(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host, duty=_duty(runner, drift=0.2))
    output = layout.root / "result.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)], deps=deps
    )
    assert code == 1
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert document["noise"]["status"] == "rejected"
    assert document["noise"]["comparison_permitted"] is False
    assert document["noise"]["capacity_claim_allowed"] is False
    assert "noise_rule_rejected" in document["failures"]


def test_probe_failure_marks_run_failed_and_still_proves_cleanup(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    host.wrong_correctness = True
    deps, secrets = _deps(runner, host)
    output = layout.root / "result.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)], deps=deps
    )
    assert code == 1
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["run"]["correctness"]["passed"] is False
    assert document["run"]["status"] == "failed"
    assert document["cleanup"]["passed"] is True
    assert document["run"]["cleanup"]["passed"] is True
    assert any("down" in call for call in host.calls)
    assert not (layout.scratch / "123456-2").exists()
    for value in secrets.values:
        assert value not in output.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("args_patch", "expected_code"),
    [
        ({"mode": "campaign"}, 3),
        ({"revision": "abc"}, 3),
        ({"mode": "smoke", "extra": ["--manifest", "manifest.json"]}, 3),
        ({"mode": "first-stage"}, 3),
        ({"mode": "first-stage", "extra": ["--manifest", "../x.json"]}, 3),
    ],
)
def test_invalid_dispatch_shape_is_rejected_before_any_process(
    runner: types.ModuleType,
    layout: Layout,
    args_patch: dict[str, Any],
    expected_code: int,
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    mode = args_patch.get("mode", "smoke")
    revision = args_patch.get("revision", layout.revision)
    args = [
        "run",
        *_common_args(layout, mode=mode, revision=revision),
        *args_patch.get("extra", []),
    ]
    code = runner.main(args, deps=deps)
    assert code == expected_code
    assert host.calls == []


def test_unknown_mode_is_rejected_before_any_process(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    args = ["run", *_common_args(layout, mode="full-matrix")]
    assert runner.main(args, deps=deps) == 3
    assert host.calls == []


# --- First-stage contract ---------------------------------------------------


def test_first_stage_missing_manifest_is_a_specific_blocker(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            "manifest.json",
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 4
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "blocked"
    assert document["blockers"][0]["code"] == "manifest_missing"
    assert document["blockers"][0]["owner"] == "510"
    assert not any(
        "up" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda doc: doc.update({"budget_seconds": 600}),
        lambda doc: doc.update({"budget_seconds": 6000}),
        lambda doc: doc.update({"revision_sha": "e" * 40}),
        lambda doc: doc["cells"].append({
            "name": "soak_10x",
            "kind": "read",
            "samples": 15,
        }),
        lambda doc: doc["cells"].pop(),
        lambda doc: doc["cells"][0].update({"kind": "publication"}),
        lambda doc: doc.update({"recipe": {"name": "x", "sha256": "short"}}),
    ],
)
def test_first_stage_manifest_contract_rejects_unapproved_scope(
    runner: types.ModuleType, layout: Layout, mutate: Any
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    document = _valid_manifest_dict(layout.revision)
    mutate(document)
    manifest_name = layout.write_manifest(document)
    output = layout.root / "result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            manifest_name,
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 3
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["status"] == "invalid"
    assert result["failures"]
    assert not any(
        "up" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )


def test_first_stage_without_scenarios_reports_specific_cell_blockers(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    manifest_name = layout.write_manifest(_valid_manifest_dict(layout.revision))
    output = layout.root / "result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            manifest_name,
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 4
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "blocked"
    assert document["capacity_claim"] == "none"
    assert len(document["blockers"]) == 5
    assert {blocker["cell"] for blocker in document["blockers"]} == set(
        runner.APPROVED_FIRST_STAGE_CELLS
    )
    assert {blocker["owner"] for blocker in document["blockers"]} == {"510"}
    assert {blocker["code"] for blocker in document["blockers"]} == {
        "cell_scenario_not_declared"
    }
    assert all(cell["status"] == "blocked" for cell in document["cells"])
    assert not any(
        "up" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )


def test_first_stage_runs_manifest_declared_scenario_and_proves_cleanup(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    deps, secrets = _deps(runner, host)
    script = (
        "import json, os\n"
        "from pathlib import Path\n"
        "cell = os.environ['MKOBI_QUALIFICATION_CELL']\n"
        "Path(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text(json.dumps({\n"
        "  'schema_version': 'mkobi.qualification-cell/v1',\n"
        "  'cell': cell,\n"
        "  'status': 'passed',\n"
        "  'metrics': {\n"
        "    'env_file_exists': Path(os.environ['MKOBI_QUALIFICATION_ENV_FILE']).is_file(),\n"
        "    'context_exists': Path(os.environ['MKOBI_QUALIFICATION_CONTEXT']).is_file(),\n"
        "    'revision': os.environ['MKOBI_QUALIFICATION_REVISION_SHA'],\n"
        "  },\n"
        "  'oracles': {'passed': True},\n"
        "}), encoding='utf-8')\n"
    )
    cells = [
        {
            "name": name,
            "kind": runner.FIRST_STAGE_CELL_KINDS[name],
            "scenario": {
                "command": [sys.executable, "-c", script],
                "timeout_seconds": 30,
            },
        }
        for name in runner.APPROVED_FIRST_STAGE_CELLS
    ]
    manifest_name = layout.write_manifest(
        _valid_manifest_dict(layout.revision, cells=cells)
    )
    output = layout.root / "result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            manifest_name,
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "passed"
    assert document["capacity_claim"] == "none"
    assert len(document["cells"]) == 5
    for cell in document["cells"]:
        assert cell["status"] == "passed"
        assert cell["metrics"]["env_file_exists"] is True
        assert cell["metrics"]["context_exists"] is True
        assert cell["metrics"]["revision"] == layout.revision
        assert cell["oracles"] == {"passed": True}
        assert cell["cleanup"]["passed"] is True
    assert document["cleanup"]["passed"] is True
    scenario_calls = [
        (call, cwd) for call, cwd in host.cwds if call[:1] == [sys.executable]
    ]
    assert len(scenario_calls) == 5
    assert all(
        Path(cwd).resolve() == layout.origin.resolve() for _call, cwd in scenario_calls
    )
    assert not (layout.scratch / "123456-2").exists()
    assert not (layout.repo / "docker" / "secrets" / "qualification-123456-2").exists()
    artifact_text = output.read_text(encoding="utf-8")
    for value in secrets.values:
        assert value not in artifact_text


def test_cleanup_subcommand_is_idempotent_and_proves_absence(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "cleanup.json"
    code = runner.main(
        [
            "cleanup",
            "--repo-root",
            str(layout.repo),
            "--scratch-root",
            str(layout.scratch),
            "--run-key",
            "123456-2",
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["passed"] is True
    assert document["down"] == "not_required"
    assert document["absent"] == {
        "containers": True,
        "volumes": True,
        "networks": True,
    }


# --- Pure helpers -----------------------------------------------------------


def test_run_stats_reports_nearest_rank_p95_and_aa_drift() -> None:
    module = _load_runner()
    stats = module.run_stats([1, 2, 3, 4, 5, 6, 7])
    assert stats["count"] == 7
    assert stats["median_ms"] == 4
    assert stats["p95_ms"] == 7
    assert stats["min_ms"] == 1
    assert stats["max_ms"] == 7
    assert stats["spread_ms"] == 6
    assert stats["aa_median_drift_fraction"] == 1.0


def test_meminfo_and_inspect_parsers() -> None:
    module = _load_runner()
    memory = module._parse_proc_meminfo(
        "MemTotal:       1024 kB\nMemAvailable:    512 kB\n"
    )
    assert memory is not None
    assert memory.total_bytes == 1024 * 1024
    assert memory.available_bytes == 512 * 1024
    limits = module._parse_inspect_limits(
        json.dumps({
            "nano_cpus": 0,
            "memory": 1024,
            "cpu_quota": 100000,
            "cpu_period": 100000,
            "status": "running",
        })
    )
    assert limits == {
        "cpus": 1.0,
        "memory_bytes": 1024,
        "status": "running",
    }
    assert module._parse_explain_execution_ms('[{"Execution Time": 12.5}]') == 12.5
    assert module._parse_memory_mib("64.5MiB / 1GiB") == 64.5


def test_noise_rule_rejects_more_than_five_percent_drift(
    runner: types.ModuleType,
) -> None:
    stable = runner.evaluate_noise(
        stats={"aa_median_drift_fraction": 0.05},
        duty_probe=_duty(runner, drift=0.01),
    )
    assert stable["status"] == "stable"
    rejected = runner.evaluate_noise(
        stats={"aa_median_drift_fraction": 0.051},
        duty_probe=_duty(runner, drift=0.01),
    )
    assert rejected["status"] == "rejected"
    assert rejected["comparison_permitted"] is False
    unavailable = runner.evaluate_noise(
        stats={"aa_median_drift_fraction": 0.01}, duty_probe=None
    )
    assert unavailable["status"] == "stable"
    duty_component = next(
        item
        for item in unavailable["components"]
        if item["component"] == "host_duty_cycle"
    )
    assert duty_component["available"] is False
