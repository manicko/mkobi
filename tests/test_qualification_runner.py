"""Deterministic tests for the canonical qualification runner.

No Docker or hosted Actions are started. A fake process seam and injected
resource probes exercise the suitability fail-closed checks, the bounded
synthetic smoke, cleanup proof, noise rejection, input/manifest validation and
the first-stage cell contract.
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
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
import yaml

_REPO_ROOT = Path(__file__).resolve().parents[1]
_RUNNER_PATH = _REPO_ROOT / ".ai" / "tools" / "qualification_runner.py"
_REVISION = "a" * 40
_GIB = 1024**3
_MIB = 1024**2
_INVOCATION_TOKEN = "a" * 64
_OTHER_INVOCATION_TOKEN = "b" * 64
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
        self.scratch.mkdir()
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
        shutil.copyfile(
            _REPO_ROOT / "docker" / "docker-compose.qualification.yml",
            self.origin / "docker" / "docker-compose.qualification.yml",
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


class DiskProbe:
    """Injectable filesystem probe with mutable free space for stage tests."""

    def __init__(
        self,
        *,
        free: int = 10 * _GIB,
        total: int = 32 * _GIB,
        fail_tokens: set[str] | None = None,
        free_by_token: dict[str, int] | None = None,
    ) -> None:
        self.free = free
        self.total = total
        self.fail_tokens = set(fail_tokens or ())
        self.free_by_token = dict(free_by_token or {})
        self.calls: list[Path] = []

    def __call__(self, path: Path) -> Any:
        self.calls.append(Path(path))
        text = str(path).lower()
        if any(token.lower() in text for token in self.fail_tokens):
            raise OSError("simulated unreadable filesystem")
        free = self.free
        for token, value in self.free_by_token.items():
            if token.lower() in text:
                free = value
        return _DiskUsage(total=self.total, used=self.total - free, free=free)


class FakeHost:
    """Stateful process seam for git, docker, compose and synthetic psql/redis."""

    def __init__(
        self,
        layout: Layout,
        *,
        origin_head: str | None = None,
        workflow_head: str | None = None,
        origin_toplevel: Path | None = None,
        workflow_toplevel: Path | None = None,
        docker_root: str | None = "/var/lib/docker",
    ) -> None:
        self.layout = layout
        self.origin = layout.origin.resolve()
        self.repo = layout.repo.resolve()
        self.origin_head = origin_head if origin_head is not None else layout.revision
        self.workflow_head = (
            workflow_head if workflow_head is not None else layout.revision
        )
        self.origin_toplevel = (
            Path(origin_toplevel).resolve()
            if origin_toplevel is not None
            else self.origin
        )
        self.workflow_toplevel = (
            Path(workflow_toplevel).resolve()
            if workflow_toplevel is not None
            else self.repo
        )
        self.docker_root = docker_root
        self.calls: list[list[str]] = []
        self.cwds: list[tuple[list[str], Path | None]] = []
        self.db_created = False
        self.db_dropped = False
        self.query_index = 0
        self.leftover = False
        self.wrong_correctness = False
        self.server_version_num = 180002
        self.fail_compose_down = False
        self.after_pull: Any = None
        self.after_seed: Any = None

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
            if "--show-toplevel" in args:
                if target == self.origin:
                    return 0, str(self.origin_toplevel) + "\n", ""
                if target == self.repo:
                    return 0, str(self.workflow_toplevel) + "\n", ""
                return 1, "", "fatal: not a git repository"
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
        if args[:3] == ["docker", "info", "--format"]:
            if self.docker_root is None:
                return 1, "", "docker info unavailable"
            return 0, self.docker_root + "\n", ""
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
        if "pull" in args:
            if self.after_pull is not None:
                self.after_pull()
            return 0, "", ""
        if "down" in args and self.fail_compose_down:
            return 1, "", "simulated compose down failure"
        if "config" in args or "up" in args or "down" in args:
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
            if self.after_seed is not None:
                self.after_seed()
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
        "QUALIFICATION_INVOCATION_TOKEN": _INVOCATION_TOKEN,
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
    disk_probe: DiskProbe | None = None,
    memory_total: int = 8 * _GIB,
    memory_available: int = 6 * _GIB,
    cpu: int | None = 2,
    duty: Any = None,
) -> tuple[Any, SecretFactory]:
    secrets = SecretFactory()
    probe = disk_probe if disk_probe is not None else DiskProbe(free=free)
    active_env = env if env is not None else _hosted_env(host.layout.revision)
    deps = runner.RunnerDeps(
        process_runner=host,
        disk_usage=probe,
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
    token: str = _INVOCATION_TOKEN,
) -> list[str]:
    revision = revision or layout.revision
    return [
        "--mode",
        mode,
        "--revision-sha",
        revision,
        "--workflow-sha",
        workflow_sha or revision,
        "--invocation-token",
        token,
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


def _write_suitability_report(
    runner: types.ModuleType,
    layout: Layout,
    deps: Any,
    *,
    mode: str = "smoke",
    manifest: str | None = None,
    name: str = "suitability.json",
) -> Path:
    path = layout.root / name
    args = [
        "suitability",
        *_common_args(layout, mode=mode),
        "--output",
        str(path),
    ]
    if manifest is not None:
        args.extend(["--manifest", manifest])
    assert runner.main(args, deps=deps) == 0
    return path


def _nested_value(depth: int, leaf: Any = "leaf") -> Any:
    value: Any = leaf
    for _ in range(depth):
        value = [value]
    return value


def _scenario_manifest(
    runner: types.ModuleType,
    layout: Layout,
    script: str,
    *,
    name: str = "manifest.json",
) -> str:
    cells = [
        {
            "name": cell_name,
            "kind": runner.FIRST_STAGE_CELL_KINDS[cell_name],
            "scenario": {
                "command": [sys.executable, "-c", script],
                "timeout_seconds": 30,
            },
        }
        for cell_name in runner.APPROVED_FIRST_STAGE_CELLS
    ]
    return layout.write_manifest(_valid_manifest_dict(cells=cells), name=name)


def _valid_manifest_dict(
    *, cells: list[dict[str, Any]] | None = None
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
    assert result["manifest_path"] is None
    assert result["manifest_binding"]["checked_out_revision_sha"] == layout.revision
    assert result["manifest_binding"]["manifest_sha256"] == result["manifest_sha256"]
    assert result["suitability"]["budgets"]["scratch_budget_bytes"] == 3 * _GIB
    assert result["suitability"]["resources"]["disk"]["scratch"]["available"] is True
    assert (
        result["suitability"]["resources"]["disk"]["docker_data"]["available"] is True
    )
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
    storage = run["metrics"]["storage"]
    assert storage["scratch_budget_bytes"] == 3 * _GIB
    assert storage["effective_scratch_budget_bytes"] == 3 * _GIB
    assert storage["reserve_bytes"] == 6 * _GIB
    assert storage["peak_used_bytes"]["scratch"] == 22 * _GIB
    assert storage["peak_used_bytes"]["docker_data"] == 22 * _GIB
    assert storage["minimum_free_bytes"]["scratch"] == 10 * _GIB
    assert storage["minimum_free_bytes"]["docker_data"] == 10 * _GIB
    assert [sample["stage"] for sample in storage["disk_samples"]] == [
        "before_pull",
        "after_pull",
        "after_up",
        "after_seed",
        "end",
    ]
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


def test_disposable_redis_files_are_container_readable_and_env_stays_private(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    chmod_calls: list[tuple[str, int]] = []

    def record_chmod(path: Any, mode: int) -> None:
        chmod_calls.append((Path(path).name, mode))

    monkeypatch.setattr(runner.os, "chmod", record_chmod)
    output = layout.root / "result.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)], deps=deps
    )
    assert code == 0
    assert ("redis.conf", runner.CONTAINER_READABLE_SECRET_MODE) in chmod_calls
    assert ("redis_password", runner.CONTAINER_READABLE_SECRET_MODE) in chmod_calls
    assert ("qualification.env", runner.PRIVATE_FILE_MODE) in chmod_calls
    assert ("qualification-123456-2", 0o700) in chmod_calls
    assert runner.CONTAINER_READABLE_SECRET_MODE == 0o644
    assert runner.PRIVATE_FILE_MODE == 0o600
    assert "redis.conf:ro" in (
        layout.repo / "docker" / "docker-compose.qualification.yml"
    ).read_text(encoding="utf-8")


def test_suitability_first_stage_accepts_manifest_and_smoke_rejects_it(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "suitability-first-stage.json"
    code = runner.main(
        [
            "suitability",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            "manifest.json",
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["mode"] == "first-stage"
    assert document["verdict"] == "passed"
    assert document["passed"] is True
    assert _compose_provisioning_calls(host) == []
    missing_manifest = runner.main(
        ["suitability", *_common_args(layout, mode="first-stage")], deps=deps
    )
    assert missing_manifest == 3
    smoke_with_manifest = runner.main(
        [
            "suitability",
            *_common_args(layout, mode="smoke"),
            "--manifest",
            "manifest.json",
        ],
        deps=deps,
    )
    assert smoke_with_manifest == 3


def test_supplied_suitability_report_matching_identity_passes_smoke(
    runner: types.ModuleType, layout: Layout
) -> None:
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(runner, layout, report_deps)
    run_host = FakeHost(layout)
    run_deps, _ = _deps(runner, run_host)
    output = layout.root / "result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout),
            "--suitability",
            str(report_path),
            "--output",
            str(output),
        ],
        deps=run_deps,
    )
    assert code == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "passed"
    assert document["suitability_identity"]["passed"] is True
    assert document["suitability_identity"]["runner_policy"] == "hosted"
    assert any(
        check["name"] == "github_hosted_runner" and check["passed"]
        for check in document["suitability_identity"]["checks"]
    )
    revision_checkouts = {
        Path(cwd).resolve()
        for call, cwd in run_host.cwds
        if call[:2] == ["git", "rev-parse"]
    }
    assert layout.repo.resolve() in revision_checkouts
    assert layout.origin.resolve() in revision_checkouts
    assert any("up" in call for call in _compose_provisioning_calls(run_host))


def test_supplied_suitability_report_rejects_mismatched_dispatch_sha(
    runner: types.ModuleType, layout: Layout
) -> None:
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(runner, layout, report_deps)
    run_host = FakeHost(layout)
    run_deps, _ = _deps(
        runner,
        run_host,
        env=_hosted_env(layout.revision, GITHUB_SHA="c" * 40),
    )
    output = layout.root / "result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout),
            "--suitability",
            str(report_path),
            "--output",
            str(output),
        ],
        deps=run_deps,
    )
    assert code == 2
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "unavailable"
    assert document["suitability_identity"]["passed"] is False
    assert any(
        "revision_matches_dispatch_sha" in failure for failure in document["failures"]
    )
    assert _compose_provisioning_calls(run_host) == []
    revision_checkouts = {
        Path(cwd).resolve()
        for call, cwd in run_host.cwds
        if call[:2] == ["git", "rev-parse"]
    }
    assert layout.repo.resolve() in revision_checkouts
    assert layout.origin.resolve() in revision_checkouts


@pytest.mark.parametrize(
    ("host_kwargs", "expected_failure"),
    [
        ({"origin_head": "d" * 40}, "origin_revision"),
        ({"workflow_head": "e" * 40}, "workflow_checkout_revision"),
    ],
)
def test_supplied_suitability_report_rejects_checkout_head_mismatch(
    runner: types.ModuleType,
    layout: Layout,
    host_kwargs: dict[str, str],
    expected_failure: str,
) -> None:
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(runner, layout, report_deps)
    run_host = FakeHost(layout, **host_kwargs)
    run_deps, _ = _deps(runner, run_host)
    output = layout.root / "result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout),
            "--suitability",
            str(report_path),
            "--output",
            str(output),
        ],
        deps=run_deps,
    )
    assert code == 2
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "unavailable"
    assert any(expected_failure in failure for failure in document["failures"])
    assert _compose_provisioning_calls(run_host) == []


def test_supplied_suitability_report_rejects_stale_run_identity(
    runner: types.ModuleType, layout: Layout
) -> None:
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(runner, layout, report_deps)
    run_host = FakeHost(layout)
    run_deps, _ = _deps(
        runner,
        run_host,
        env=_hosted_env(layout.revision, GITHUB_RUN_ID="999999"),
    )
    output = layout.root / "result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout),
            "--suitability",
            str(report_path),
            "--output",
            str(output),
        ],
        deps=run_deps,
    )
    assert code == 2
    document = json.loads(output.read_text(encoding="utf-8"))
    assert any("report_github_identity" in failure for failure in document["failures"])
    assert _compose_provisioning_calls(run_host) == []


def test_supplied_first_stage_suitability_report_mismatch_blocks_scenario(
    runner: types.ModuleType, layout: Layout
) -> None:
    sentinel = layout.root / "scenario-ran.txt"
    script = f"from pathlib import Path; Path({str(sentinel)!r}).write_text('ran')"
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
    manifest_name = layout.write_manifest(_valid_manifest_dict(cells=cells))
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(
        runner,
        layout,
        report_deps,
        mode="first-stage",
        manifest=manifest_name,
        name="first-stage-suitability.json",
    )
    run_host = FakeHost(layout)
    run_deps, _ = _deps(
        runner,
        run_host,
        env=_hosted_env(layout.revision, GITHUB_SHA="c" * 40),
    )
    output = layout.root / "result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            manifest_name,
            "--suitability",
            str(report_path),
            "--output",
            str(output),
        ],
        deps=run_deps,
    )
    assert code == 2
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "unavailable"
    assert not sentinel.exists()
    assert not any(call[:1] == [sys.executable] for call in run_host.calls)
    assert _compose_provisioning_calls(run_host) == []


def test_supplied_first_stage_suitability_report_matching_identity_reaches_manifest(
    runner: types.ModuleType, layout: Layout
) -> None:
    manifest_name = layout.write_manifest(_valid_manifest_dict())
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(
        runner,
        layout,
        report_deps,
        mode="first-stage",
        manifest=manifest_name,
        name="first-stage-suitability.json",
    )
    run_host = FakeHost(layout)
    run_deps, _ = _deps(runner, run_host)
    output = layout.root / "result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            manifest_name,
            "--suitability",
            str(report_path),
            "--output",
            str(output),
        ],
        deps=run_deps,
    )
    assert code == 4
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "blocked"
    assert document["suitability_identity"]["passed"] is True
    assert len(document["blockers"]) == 5


def test_nested_plain_directory_is_rejected_as_checkout_root(
    runner: types.ModuleType, layout: Layout
) -> None:
    nested = layout.repo / "qualification-origin"
    (nested / "docker").mkdir(parents=True)
    shutil.copyfile(
        layout.repo / "docker" / "docker-compose.yml",
        nested / "docker" / "docker-compose.yml",
    )

    original_origin = layout.origin
    try:
        layout.origin = nested
        fresh_host = FakeHost(layout, origin_toplevel=layout.repo)
        fresh_deps, _ = _deps(runner, fresh_host)
        fresh_output = layout.root / "suitability.json"
        fresh_code = runner.main(
            [
                "suitability",
                *_common_args(layout),
                "--output",
                str(fresh_output),
            ],
            deps=fresh_deps,
        )
        assert fresh_code == 2
        fresh_document = json.loads(fresh_output.read_text(encoding="utf-8"))
        assert fresh_document["verdict"] == "refused"
        origin_check = next(
            check
            for check in fresh_document["checks"]
            if check["name"] == "origin_revision"
        )
        assert origin_check["passed"] is False
        assert "root" in origin_check["detail"].lower()
        assert _compose_provisioning_calls(fresh_host) == []

        layout.origin = original_origin
        report_host = FakeHost(layout)
        report_deps, _ = _deps(runner, report_host)
        report_path = _write_suitability_report(
            runner, layout, report_deps, name="nested-suitability.json"
        )
        layout.origin = nested
        reused_host = FakeHost(layout, origin_toplevel=layout.repo)
        reused_deps, _ = _deps(runner, reused_host)
        reused_output = layout.root / "result.json"
        reused_code = runner.main(
            [
                "run",
                *_common_args(layout),
                "--suitability",
                str(report_path),
                "--output",
                str(reused_output),
            ],
            deps=reused_deps,
        )
        assert reused_code == 2
        reused_document = json.loads(reused_output.read_text(encoding="utf-8"))
        assert reused_document["status"] == "unavailable"
        assert any(
            "origin_revision" in failure for failure in reused_document["failures"]
        )
        assert _compose_provisioning_calls(reused_host) == []
    finally:
        layout.origin = original_origin


def test_real_git_checkout_root_rejects_nested_directory_and_accepts_worktree(
    runner: types.ModuleType, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(cwd: Path, *args: str) -> str:
        completed = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        return completed.stdout.strip()

    git(repo, "init", "-q")
    git(repo, "config", "user.email", "qualification-test@example.invalid")
    git(repo, "config", "user.name", "Qualification Test")
    (repo / "file.txt").write_text("synthetic", encoding="utf-8")
    git(repo, "add", "file.txt")
    git(repo, "-c", "commit.gpgsign=false", "commit", "-q", "--no-verify", "-m", "init")
    sha = git(repo, "rev-parse", "HEAD")
    nested = repo / "plain" / "nested"
    nested.mkdir(parents=True)
    worktree = tmp_path / "worktree"
    deps = runner.RunnerDeps()
    try:
        ok, head, reason = runner._verify_git_head(deps, "repo", repo, sha)
        assert ok is True
        assert head == sha
        assert reason is None
        nested_ok, _, nested_reason = runner._verify_git_head(
            deps, "origin", nested, sha
        )
        assert nested_ok is False
        assert nested_reason is not None
        assert "root" in nested_reason.lower()
        git(repo, "worktree", "add", "-q", "--detach", str(worktree), sha)
        wt_ok, wt_head, wt_reason = runner._verify_git_head(
            deps, "origin", worktree, sha
        )
        assert wt_ok is True
        assert wt_head == sha
        assert wt_reason is None
    finally:
        if worktree.exists():
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(worktree)],
                cwd=repo,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )


def test_supplied_suitability_report_rejects_live_self_hosted_runner(
    runner: types.ModuleType, layout: Layout
) -> None:
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(runner, layout, report_deps)
    run_host = FakeHost(layout)
    run_deps, _ = _deps(
        runner,
        run_host,
        env=_hosted_env(layout.revision, RUNNER_ENVIRONMENT="self-hosted"),
    )
    output = layout.root / "result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout),
            "--suitability",
            str(report_path),
            "--output",
            str(output),
        ],
        deps=run_deps,
    )
    assert code == 2
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "unavailable"
    failed = {
        check["name"]
        for check in document["suitability_identity"]["checks"]
        if not check["passed"]
    }
    assert "github_hosted_runner" in failed
    assert any("github_hosted_runner" in failure for failure in document["failures"])
    assert _compose_provisioning_calls(run_host) == []


def test_supplied_first_stage_report_self_hosted_blocks_before_manifest_load(
    runner: types.ModuleType, layout: Layout
) -> None:
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(
        runner,
        layout,
        report_deps,
        mode="first-stage",
        manifest="missing-manifest.json",
        name="first-stage-suitability.json",
    )
    run_host = FakeHost(layout)
    run_deps, _ = _deps(
        runner,
        run_host,
        env=_hosted_env(layout.revision, RUNNER_ENVIRONMENT="self-hosted"),
    )
    output = layout.root / "result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            "missing-manifest.json",
            "--suitability",
            str(report_path),
            "--output",
            str(output),
        ],
        deps=run_deps,
    )
    assert code == 2
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "unavailable"
    assert "blockers" not in document
    assert any("github_hosted_runner" in failure for failure in document["failures"])
    assert _compose_provisioning_calls(run_host) == []
    assert not any(call[:1] == [sys.executable] for call in run_host.calls)


def test_malformed_supplied_suitability_report_returns_structured_unavailable(
    runner: types.ModuleType, layout: Layout
) -> None:
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(
        runner, layout, report_deps, name="valid-suitability.json"
    )
    base_report = json.loads(report_path.read_text(encoding="utf-8"))
    mutations = [
        lambda report: report.update({"revisions": []}),
        lambda report: report.update({"revisions": ["not-a-dict"]}),
        lambda report: report.update({"revisions": "wrong"}),
        lambda report: report.update({"mode": []}),
        lambda report: report.update({"schema_version": 123}),
        lambda report: report.update({"verdict": {}}),
        lambda report: report.update({"passed": "yes"}),
        lambda report: report.update({"runner": []}),
        lambda report: report.update({"github": []}),
        lambda report: report.update({"budgets": []}),
        lambda report: report["budgets"].update({"scratch_budget_bytes": []}),
        lambda report: report["budgets"].update({"disk_free_bytes": "big"}),
        lambda report: report.update({"resources": []}),
        lambda report: report.update({"production_parity": []}),
        lambda report: report["production_parity"]["declared_images"].update({
            "db": []
        }),
        lambda report: report["production_parity"]["declared_limits"]["db"].update({
            "cpus": []
        }),
        lambda report: report.update({"tools": []}),
        lambda report: report.update({"checks": {}}),
        lambda report: report.update({"failures": {}}),
        lambda report: report["revisions"].update({"origin": []}),
        lambda report: report.update({"revisions": {"revision_sha": []}}),
    ]
    for index, mutate in enumerate(mutations):
        malformed = copy.deepcopy(base_report)
        mutate(malformed)
        malformed_path = layout.root / f"malformed-{index}.json"
        malformed_path.write_text(json.dumps(malformed), encoding="utf-8")
        host = FakeHost(layout)
        deps, _ = _deps(runner, host)
        output = layout.root / f"malformed-result-{index}.json"
        code = runner.main(
            [
                "run",
                *_common_args(layout),
                "--suitability",
                str(malformed_path),
                "--output",
                str(output),
            ],
            deps=deps,
        )
        assert code == 2, index
        document = json.loads(output.read_text(encoding="utf-8"))
        assert document["status"] == "unavailable", index
        assert document["failures"], index
        assert document["error_code"] == "suitability_report_invalid_schema", index
        assert document["error_codes"] == ["suitability_report_invalid_schema"], index
        assert _compose_provisioning_calls(host) == [], index


def test_first_stage_nested_malformed_suitability_report_blocks_before_manifest(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest_loads: list[str] = []
    original_load_manifest = runner.load_first_stage_manifest

    def spy_load_manifest(request: Any) -> Any:
        manifest_loads.append(str(request.manifest))
        return original_load_manifest(request)

    monkeypatch.setattr(runner, "load_first_stage_manifest", spy_load_manifest)
    sentinel = layout.root / "nested-scenario-ran.txt"
    script = f"from pathlib import Path; Path({str(sentinel)!r}).write_text('ran')"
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
    manifest_name = layout.write_manifest(_valid_manifest_dict(cells=cells))
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(
        runner,
        layout,
        report_deps,
        mode="first-stage",
        manifest=manifest_name,
        name="first-stage-valid.json",
    )
    base_report = json.loads(report_path.read_text(encoding="utf-8"))
    nested_mutations = [
        lambda report: report["resources"].update({"disk": []}),
        lambda report: report["resources"]["disk"].update({"scratch": []}),
        lambda report: report["resources"]["disk"].update({"docker_data": []}),
        lambda report: report["resources"]["disk"].update({
            "free_floor_bytes": "not-an-int"
        }),
        lambda report: report["resources"]["disk"]["scratch"].update({
            "available": "yes"
        }),
        lambda report: report["resources"]["disk"]["scratch"].update({
            "free_bytes": []
        }),
        lambda report: report["resources"]["disk"]["docker_data"].update({
            "used_bytes": "big"
        }),
        lambda report: report["resources"].update({"memory": []}),
        lambda report: report["resources"]["memory"].update({"total_bytes": []}),
        lambda report: report["resources"].update({"cpu_count": "two"}),
        lambda report: report["production_parity"].update({"limits": []}),
        lambda report: report["production_parity"]["limits"].update({"db": []}),
        lambda report: report["production_parity"]["limits"]["db"].update({"cpus": []}),
        lambda report: report["production_parity"]["limits"]["db"].update({
            "memory_bytes": "one"
        }),
        lambda report: report["production_parity"].update({"deviations": {}}),
        lambda report: report["production_parity"].update({"declared_images": []}),
        lambda report: report["production_parity"]["declared_images"].update({
            "db": []
        }),
        lambda report: report["production_parity"]["declared_limits"].update({
            "db": []
        }),
        lambda report: report["production_parity"]["declared_limits"]["db"].update({
            "cpus": []
        }),
        lambda report: report["production_parity"]["declared_limits"]["db"].update({
            "memory_bytes": "one"
        }),
        lambda report: report["production_parity"]["declared_images"].pop("db"),
        lambda report: report["revisions"]["origin"].update({"head": []}),
        lambda report: report["revisions"].update({"workflow_sha": []}),
        lambda report: report["runner"].update({"policy": []}),
        lambda report: report["github"].update({"run_id": []}),
        lambda report: report["budgets"].update({"wall_budget_seconds": []}),
        lambda report: report["budgets"].update({"free_floor_bytes": None}),
        lambda report: report["tools"].update({"docker_version": []}),
        lambda report: report["checks"].append("not-a-mapping"),
        lambda report: report["failures"].append(42),
        lambda report: report.update({"generated_at": []}),
    ]
    for index, mutate in enumerate(nested_mutations):
        malformed = copy.deepcopy(base_report)
        mutate(malformed)
        malformed_path = layout.root / f"nested-malformed-{index}.json"
        malformed_path.write_text(json.dumps(malformed), encoding="utf-8")
        host = FakeHost(layout)
        deps, _ = _deps(runner, host)
        output = layout.root / f"nested-malformed-result-{index}.json"
        code = runner.main(
            [
                "run",
                *_common_args(layout, mode="first-stage"),
                "--manifest",
                manifest_name,
                "--suitability",
                str(malformed_path),
                "--output",
                str(output),
            ],
            deps=deps,
        )
        assert code == 2, index
        document = json.loads(output.read_text(encoding="utf-8"))
        assert document["status"] == "unavailable", index
        assert document["error_code"] == "suitability_report_invalid_schema", index
        assert document["error_codes"] == ["suitability_report_invalid_schema"], index
        assert "blockers" not in document, index
        assert not sentinel.exists(), index
        assert not any(call[:1] == [sys.executable] for call in host.calls), index
        assert _compose_provisioning_calls(host) == [], index
    assert manifest_loads == []


@pytest.mark.parametrize(
    ("payload", "expected_code"),
    [
        (b"\xff\xfe\xf0not-utf8", "suitability_report_invalid_utf8"),
        (b"{not valid json", "suitability_report_invalid_json"),
        (b"[]", "suitability_report_not_object"),
        (b"[" * 12000 + b"]" * 12000, "suitability_report_invalid_json"),
        (('{"n": ' + "9" * 5000 + "}").encode(), "suitability_report_invalid_json"),
        (b'{"a": NaN}', "suitability_report_invalid_json"),
        (b'{"a": Infinity}', "suitability_report_invalid_json"),
        (b'{"a": -Infinity}', "suitability_report_invalid_json"),
    ],
)
def test_suitability_report_decode_and_parse_failures_are_structured(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
    payload: bytes,
    expected_code: str,
) -> None:
    report_path = layout.root / f"{expected_code}.json"
    report_path.write_bytes(payload)
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / f"{expected_code}-result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout),
            "--suitability",
            str(report_path),
            "--output",
            str(output),
        ],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 2
    assert "Traceback" not in captured.out
    assert "Traceback" not in captured.err
    assert payload[:8].decode("latin-1") not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "unavailable"
    assert document["error_code"] == expected_code
    assert document["error_codes"] == [expected_code]
    assert document["failures"]
    assert host.calls == []
    assert _compose_provisioning_calls(host) == []
    assert not any(call[:1] == [sys.executable] for call in host.calls)


@pytest.mark.parametrize("mode", ["smoke", "first-stage"])
@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_suitability_report_blocks_before_execution(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: str,
    bad_value: float,
) -> None:
    manifest_loads: list[str] = []
    original_load_manifest = runner.load_first_stage_manifest

    def spy_load_manifest(request: Any) -> Any:
        manifest_loads.append(str(request.manifest))
        return original_load_manifest(request)

    monkeypatch.setattr(runner, "load_first_stage_manifest", spy_load_manifest)
    manifest_name = layout.write_manifest(_valid_manifest_dict())
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(
        runner,
        layout,
        report_deps,
        mode=mode,
        manifest=manifest_name if mode == "first-stage" else None,
        name=f"{mode}-finite-valid.json",
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["production_parity"]["limits"]["db"]["cpus"] = bad_value
    malformed_path = layout.root / f"{mode}-non-finite.json"
    malformed_path.write_text(json.dumps(report, allow_nan=True), encoding="utf-8")
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / f"{mode}-non-finite-result.json"
    args = [
        "run",
        *_common_args(layout, mode=mode),
        "--suitability",
        str(malformed_path),
        "--output",
        str(output),
    ]
    if mode == "first-stage":
        args.extend(["--manifest", manifest_name])
    code = runner.main(args, deps=deps)
    captured = capsys.readouterr()
    assert code == 2
    assert "Traceback" not in captured.out
    assert "Traceback" not in captured.err
    assert "NaN" not in captured.out + captured.err
    assert "Infinity" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "unavailable"
    assert document["error_code"] == "suitability_report_invalid_json"
    assert document["error_codes"] == ["suitability_report_invalid_json"]
    assert "blockers" not in document
    assert manifest_loads == []
    assert host.calls == []


def test_oversized_suitability_report_is_bounded_and_structured(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    base_report = _write_suitability_report(
        runner, layout, report_deps, name="oversized-valid-base.json"
    )
    oversized = layout.root / "oversized-valid-prefix.json"
    oversized.write_bytes(
        base_report.read_bytes() + b" " * (runner.MAX_SUITABILITY_REPORT_BYTES + 1)
    )
    target = oversized.resolve()
    read_sizes: list[int] = []
    original_open = Path.open

    class TrackingReader:
        def __init__(self, inner: Any) -> None:
            self._inner = inner

        def __enter__(self) -> TrackingReader:
            return self

        def __exit__(self, *exc: Any) -> None:
            self._inner.close()

        def read(self, size: int = -1) -> bytes:
            read_sizes.append(size)
            return self._inner.read(size)

    def tracking_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        handle = original_open(self, *args, **kwargs)
        if self.resolve() == target:
            return TrackingReader(handle)
        return handle

    monkeypatch.setattr(Path, "open", tracking_open)
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "oversized-result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout),
            "--suitability",
            str(oversized),
            "--output",
            str(output),
        ],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 2
    assert "Traceback" not in captured.out
    assert "Traceback" not in captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "unavailable"
    assert document["error_code"] == "suitability_report_too_large"
    assert document["error_codes"] == ["suitability_report_too_large"]
    assert read_sizes == [runner.MAX_SUITABILITY_REPORT_BYTES + 1]
    assert host.calls == []
    assert _compose_provisioning_calls(host) == []


@pytest.mark.parametrize("mode", ["smoke", "first-stage"])
def test_suitability_report_depth_bound_blocks_before_execution(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: str,
) -> None:
    manifest_loads: list[str] = []
    original_load_manifest = runner.load_first_stage_manifest

    def spy_load_manifest(request: Any) -> Any:
        manifest_loads.append(str(request.manifest))
        return original_load_manifest(request)

    monkeypatch.setattr(runner, "load_first_stage_manifest", spy_load_manifest)
    manifest_name = layout.write_manifest(_valid_manifest_dict())
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(
        runner,
        layout,
        report_deps,
        mode=mode,
        manifest=manifest_name if mode == "first-stage" else None,
        name=f"{mode}-depth-valid.json",
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["extra"] = _nested_value(991)
    malformed_path = layout.root / f"{mode}-deep-report.json"
    malformed_path.write_text(json.dumps(report), encoding="utf-8")
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / f"{mode}-deep-report-result.json"
    args = [
        "run",
        *_common_args(layout, mode=mode),
        "--suitability",
        str(malformed_path),
        "--output",
        str(output),
    ]
    if mode == "first-stage":
        args.extend(["--manifest", manifest_name])
    code = runner.main(args, deps=deps)
    captured = capsys.readouterr()
    assert code == 2
    assert "Traceback" not in captured.out
    assert "Traceback" not in captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "unavailable"
    assert document["error_code"] == "suitability_report_too_deep"
    assert document["error_codes"] == ["suitability_report_too_deep"]
    assert "blockers" not in document
    assert manifest_loads == []
    assert host.calls == []
    assert _compose_provisioning_calls(host) == []


@pytest.mark.parametrize(
    ("mode", "expected_code", "expected_status"),
    [("smoke", 0, "passed"), ("first-stage", 4, "blocked")],
)
def test_accepted_depth_suitability_report_serializes(
    runner: types.ModuleType,
    layout: Layout,
    mode: str,
    expected_code: int,
    expected_status: str,
) -> None:
    manifest_name = layout.write_manifest(_valid_manifest_dict())
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(
        runner,
        layout,
        report_deps,
        mode=mode,
        manifest=manifest_name if mode == "first-stage" else None,
        name=f"{mode}-accepted-depth-valid.json",
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["extra"] = _nested_value(16)
    accepted_path = layout.root / f"{mode}-accepted-depth.json"
    accepted_path.write_text(json.dumps(report), encoding="utf-8")
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / f"{mode}-accepted-depth-result.json"
    args = [
        "run",
        *_common_args(layout, mode=mode),
        "--suitability",
        str(accepted_path),
        "--output",
        str(output),
    ]
    if mode == "first-stage":
        args.extend(["--manifest", manifest_name])
    code = runner.main(args, deps=deps)
    assert code == expected_code
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == expected_status
    assert document["suitability"]["extra"] == _nested_value(16)


@pytest.mark.parametrize("mode", ["smoke", "first-stage"])
@pytest.mark.parametrize(
    "location",
    [
        "declared_images",
        "declared_limits",
        "limits",
        "declared_limits_nested",
        "limits_nested",
    ],
)
def test_schema_diagnostics_never_echo_report_keys(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: str,
    location: str,
) -> None:
    sentinel = "s" * 32768 + "-sentinel-key"
    manifest_loads: list[str] = []
    original_load_manifest = runner.load_first_stage_manifest

    def spy_load_manifest(request: Any) -> Any:
        manifest_loads.append(str(request.manifest))
        return original_load_manifest(request)

    monkeypatch.setattr(runner, "load_first_stage_manifest", spy_load_manifest)
    manifest_name = layout.write_manifest(_valid_manifest_dict())
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(
        runner,
        layout,
        report_deps,
        mode=mode,
        manifest=manifest_name if mode == "first-stage" else None,
        name=f"{mode}-echo-valid.json",
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    parity = report["production_parity"]
    if location == "declared_images":
        parity["declared_images"][sentinel] = []
    elif location == "declared_limits":
        parity["declared_limits"][sentinel] = []
    elif location == "limits":
        parity["limits"][sentinel] = []
    elif location == "declared_limits_nested":
        parity["declared_limits"]["db"][sentinel] = []
    else:
        parity["limits"]["db"][sentinel] = []
    malformed_path = layout.root / f"{mode}-echo-{location}.json"
    malformed_path.write_text(json.dumps(report), encoding="utf-8")
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / f"{mode}-echo-{location}-result.json"
    args = [
        "run",
        *_common_args(layout, mode=mode),
        "--suitability",
        str(malformed_path),
        "--output",
        str(output),
    ]
    if mode == "first-stage":
        args.extend(["--manifest", manifest_name])
    code = runner.main(args, deps=deps)
    captured = capsys.readouterr()
    assert code == 2
    assert "Traceback" not in captured.out
    assert "Traceback" not in captured.err
    artifact = output.read_text(encoding="utf-8")
    assert sentinel not in captured.out + captured.err + artifact
    assert len(artifact) < 8192
    document = json.loads(artifact)
    assert document["status"] == "unavailable"
    assert document["error_code"] == "suitability_report_invalid_schema"
    assert "blockers" not in document
    assert manifest_loads == []
    assert host.calls == []


def test_missing_suitability_report_is_structured_unavailable(
    runner: types.ModuleType, layout: Layout
) -> None:
    report_path = layout.root / "does-not-exist.json"
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "missing-result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout),
            "--suitability",
            str(report_path),
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 2
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "unavailable"
    assert document["error_code"] == "suitability_report_not_found"
    assert document["error_codes"] == ["suitability_report_not_found"]
    assert _compose_provisioning_calls(host) == []


def test_unreadable_suitability_report_is_structured_unavailable(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report_path = layout.root / "unreadable.json"
    report_path.write_text("{}", encoding="utf-8")
    target = report_path.resolve()
    original_open = Path.open

    def deny_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        if self.resolve() == target:
            raise PermissionError("simulated unreadable report")
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny_open)
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "unreadable-result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout),
            "--suitability",
            str(report_path),
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 2
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "unavailable"
    assert document["error_code"] == "suitability_report_unreadable"
    assert document["error_codes"] == ["suitability_report_unreadable"]
    assert _compose_provisioning_calls(host) == []


def test_runner_raw_input_length_bounds(
    runner: types.ModuleType,
) -> None:
    sha = "a" * 40
    padded_sha = sha + " " * (runner.RAW_SHA_INPUT_MAX_CHARS - len(sha))
    assert runner._validate_sha(padded_sha, "--revision-sha") == sha
    with pytest.raises(runner.UsageError):
        runner._validate_sha(padded_sha + " ", "--revision-sha")
    manifest = "manifests/first-stage.json"
    padded_manifest = (
        " " * (runner.RAW_MANIFEST_INPUT_MAX_CHARS - len(manifest)) + manifest
    )
    assert runner._validate_manifest_path(padded_manifest, "first-stage") == Path(
        manifest
    )
    with pytest.raises(runner.UsageError):
        runner._validate_manifest_path(" " + padded_manifest, "first-stage")
    padded_empty = " " * runner.RAW_MANIFEST_INPUT_MAX_CHARS
    assert runner._validate_manifest_path(padded_empty, "smoke") is None
    with pytest.raises(runner.UsageError):
        runner._validate_manifest_path(padded_empty + " ", "smoke")


@pytest.mark.parametrize(
    ("path", "accepted"),
    [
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
    ],
)
def test_runner_manifest_path_rules(
    runner: types.ModuleType, path: str, accepted: bool
) -> None:
    if accepted:
        assert runner._validate_manifest_path(path, "first-stage") == Path(path)
    else:
        with pytest.raises(runner.UsageError):
            runner._validate_manifest_path(path, "first-stage")
    with pytest.raises(runner.UsageError):
        runner._validate_manifest_path(path, "smoke")


def test_failed_smoke_retains_disk_history_until_failure(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    probe = DiskProbe(free=10 * _GIB)
    deps, _ = _deps(runner, host, disk_probe=probe)
    host.after_seed = lambda: probe.free_by_token.update({"scratch": 5 * _GIB})
    output = layout.root / "result.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)], deps=deps
    )
    assert code == 1
    document = json.loads(output.read_text(encoding="utf-8"))
    assert any(
        "disk_reserve_exceeded_scratch_at_after_seed" in failure
        for failure in document["run"]["failures"]
    )
    storage = document["run"]["metrics"]["storage"]
    assert [sample["stage"] for sample in storage["disk_samples"]] == [
        "before_pull",
        "after_pull",
        "after_up",
        "after_seed",
    ]
    assert storage["last_sample_stage"] == "after_seed"
    assert storage["sample_count"] == 4
    assert storage["reserve_bytes"] == 6 * _GIB
    assert storage["min_scratch_bytes"] == 1 * _GIB
    assert storage["scratch_budget_bytes"] == 3 * _GIB
    assert storage["effective_scratch_budget_bytes"] == 3 * _GIB
    assert storage["disk_free_after_bytes"] == 5 * _GIB
    assert storage["minimum_free_bytes"]["scratch"] == 5 * _GIB
    assert storage["minimum_free_bytes"]["docker_data"] == 10 * _GIB
    assert storage["peak_used_bytes"]["scratch"] == 27 * _GIB
    assert document["run"]["cleanup"]["passed"] is True


def test_suitability_fails_closed_when_docker_data_filesystem_unreadable(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    probe = DiskProbe(fail_tokens={"docker"})
    deps, _ = _deps(runner, host, disk_probe=probe)
    output = layout.root / "suitability.json"
    code = runner.main(
        ["suitability", *_common_args(layout), "--output", str(output)], deps=deps
    )
    assert code == 2
    document = json.loads(output.read_text(encoding="utf-8"))
    check = next(
        c for c in document["checks"] if c["name"] == "docker_data_disk_envelope"
    )
    assert check["passed"] is False
    assert check["measured"]["available"] is False
    assert check["measured"]["enforced"] is True
    assert document["resources"]["disk"]["docker_data"]["available"] is False
    assert document["resources"]["disk"]["docker_data"]["reason"]
    assert _compose_provisioning_calls(host) == []


def test_post_pull_disk_pressure_stops_the_smoke_before_start(
    runner: types.ModuleType, layout: Layout, monkeypatch: pytest.MonkeyPatch
) -> None:
    cases = [
        (
            {"scratch": 5 * _GIB},
            "disk_reserve_exceeded_scratch_at_after_pull",
        ),
        (
            {"docker": 5 * _GIB},
            "disk_reserve_exceeded_docker_data_at_after_pull",
        ),
        (
            {"scratch": 6 * _GIB + 512 * _MIB},
            "disk_scratch_headroom_below_minimum_at_after_pull",
        ),
    ]
    for token_free, expected_failure in cases:
        host = FakeHost(layout)
        probe = DiskProbe(free=10 * _GIB)
        deps, _ = _deps(runner, host, disk_probe=probe)

        def pull_effect(
            token_free: dict[str, int] = token_free, probe: DiskProbe = probe
        ) -> None:
            probe.free_by_token.update(token_free)

        host.after_pull = pull_effect
        output = layout.root / f"{expected_failure}.json"
        code = runner.main(
            ["run", *_common_args(layout), "--output", str(output)], deps=deps
        )
        assert code == 1
        document = json.loads(output.read_text(encoding="utf-8"))
        assert any(
            expected_failure in failure for failure in document["run"]["failures"]
        )
        assert not any("up" in call for call in _compose_provisioning_calls(host))
        assert document["run"]["cleanup"]["passed"] is True

    host = FakeHost(layout)
    probe = DiskProbe(free=10 * _GIB)
    deps, _ = _deps(runner, host, disk_probe=probe)
    host.after_pull = lambda: probe.free_by_token.update({
        "scratch": 7 * _GIB + 512 * _MIB
    })
    monkeypatch.setattr(runner, "_directory_bytes", lambda _paths: (2 * _GIB, None))
    output = layout.root / "scratch-allowance-exceeded.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)], deps=deps
    )
    assert code == 1
    document = json.loads(output.read_text(encoding="utf-8"))
    assert any(
        "scratch_allowance_exceeded_at_after_pull" in failure
        for failure in document["run"]["failures"]
    )


def test_post_pull_reading_shrinks_effective_scratch_budget(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    probe = DiskProbe(free=10 * _GIB)
    deps, _ = _deps(runner, host, disk_probe=probe)
    host.after_pull = lambda: setattr(probe, "free", 7 * _GIB + 512 * _MIB)
    output = layout.root / "result.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)], deps=deps
    )
    assert code == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    storage = document["run"]["metrics"]["storage"]
    assert storage["effective_scratch_budget_bytes"] == 1 * _GIB + 512 * _MIB
    after_pull = next(
        sample for sample in storage["disk_samples"] if sample["stage"] == "after_pull"
    )
    assert after_pull["scratch"]["free_bytes"] == 7 * _GIB + 512 * _MIB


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
    filesystem = document["run"]["cleanup"]["filesystem"]
    assert filesystem["preserved_for_cleanup_retry"] is True
    run_dir = layout.scratch / "123456-2"
    secret_dir = layout.repo / "docker" / "secrets" / "qualification-123456-2"
    assert (run_dir / "qualification.env").is_file()
    assert secret_dir.is_dir()
    for value in secrets.values:
        assert value not in output.read_text(encoding="utf-8")
    # The fallback cleanup step can now retry Compose teardown and prove absence.
    host.leftover = False
    retry_output = layout.root / "cleanup.json"
    retry = runner.main(
        [
            "cleanup",
            "--repo-root",
            str(layout.repo),
            "--scratch-root",
            str(layout.scratch),
            "--run-key",
            "123456-2",
            "--output",
            str(retry_output),
        ],
        deps=deps,
    )
    assert retry == 0
    retry_document = json.loads(retry_output.read_text(encoding="utf-8"))
    assert retry_document["passed"] is True
    assert retry_document["down"] == "removed"
    assert not run_dir.exists()
    assert not secret_dir.exists()


def test_compose_down_failure_preserves_state_for_fallback_retry(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    host.fail_compose_down = True
    deps, _ = _deps(runner, host)
    output = layout.root / "result.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)], deps=deps
    )
    assert code == 1
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["run"]["cleanup"]["compose"]["status"] == "failed"
    assert (
        document["run"]["cleanup"]["filesystem"]["preserved_for_cleanup_retry"] is True
    )
    run_dir = layout.scratch / "123456-2"
    secret_dir = layout.repo / "docker" / "secrets" / "qualification-123456-2"
    assert (run_dir / "qualification.env").is_file()
    assert secret_dir.is_dir()
    assert (run_dir / runner.OWNERSHIP_MARKER_NAME).is_file()
    assert (secret_dir / runner.OWNERSHIP_MARKER_NAME).is_file()
    host.fail_compose_down = False
    retry_output = layout.root / "cleanup.json"
    retry = runner.main(
        [
            "cleanup",
            "--repo-root",
            str(layout.repo),
            "--scratch-root",
            str(layout.scratch),
            "--run-key",
            "123456-2",
            "--output",
            str(retry_output),
        ],
        deps=deps,
    )
    assert retry == 0
    assert not run_dir.exists()
    assert not secret_dir.exists()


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
    assert document["manifest_path"] == "manifest.json"
    assert document["manifest_binding"]["manifest_path"] == "manifest.json"
    assert document["manifest_binding"]["manifest_sha256"] is None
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
    document = _valid_manifest_dict()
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


def test_first_stage_manifest_rejects_non_finite_extra_field_before_execution(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    executed: list[bool] = []
    original_run = runner._run_first_stage

    def spy_run(*args: Any, **kwargs: Any) -> Any:
        executed.append(True)
        return original_run(*args, **kwargs)

    monkeypatch.setattr(runner, "_run_first_stage", spy_run)
    document = _valid_manifest_dict()
    raw = json.dumps(document)
    assert raw.endswith("}")
    manifest_path = layout.origin / "manifest.json"
    manifest_path.write_text(raw[:-1] + ', "extra": 1e400}', encoding="utf-8")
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
    captured = capsys.readouterr()
    assert code == 3
    assert executed == []
    artifact = output.read_text(encoding="utf-8")
    assert "1e400" not in artifact + captured.out + captured.err
    result = json.loads(artifact)
    assert result["status"] == "invalid"
    assert result["failures"] == ["manifest is not valid finite JSON"]
    assert not any(
        "up" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )
    assert not any(call[:1] == [sys.executable] for call in host.calls)


def test_first_stage_without_scenarios_reports_specific_cell_blockers(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    manifest_name = layout.write_manifest(_valid_manifest_dict())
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
    expected_manifest_sha = hashlib.sha256(
        (layout.origin / manifest_name).read_bytes()
    ).hexdigest()
    assert document["manifest_path"] == manifest_name
    assert document["manifest_sha256"] == expected_manifest_sha
    assert document["manifest_binding"] == {
        "checked_out_revision_sha": layout.revision,
        "origin_head": layout.revision,
        "workflow_sha": layout.revision,
        "manifest_path": manifest_name,
        "manifest_sha256": expected_manifest_sha,
        "binding": (
            "manifest file hashed from the exact checked-out revision; "
            "manifest embeds no revision field"
        ),
    }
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
        "context = json.loads(\n"
        "    Path(os.environ['MKOBI_QUALIFICATION_CONTEXT']).read_text(encoding='utf-8')\n"
        ")\n"
        "Path(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text(json.dumps({\n"
        "  'schema_version': 'mkobi.qualification-cell/v1',\n"
        "  'cell': cell,\n"
        "  'status': 'passed',\n"
        "  'metrics': {\n"
        "    'env_file_exists': Path(os.environ['MKOBI_QUALIFICATION_ENV_FILE']).is_file(),\n"
        "    'context_exists': Path(os.environ['MKOBI_QUALIFICATION_CONTEXT']).is_file(),\n"
        "    'revision': os.environ['MKOBI_QUALIFICATION_REVISION_SHA'],\n"
        "    'manifest_path': context['manifest_path'],\n"
        "    'manifest_sha256': context['manifest_sha256'],\n"
        "    'scratch_budget_bytes': context['disk_allowance']['scratch_budget_bytes'],\n"
        "    'reserve_bytes': context['disk_allowance']['reserve_bytes'],\n"
        "    'env_scratch_budget': int(os.environ['MKOBI_QUALIFICATION_SCRATCH_BUDGET_BYTES']),\n"
        "    'env_disk_reserve': int(os.environ['MKOBI_QUALIFICATION_DISK_RESERVE_BYTES']),\n"
        "    'env_manifest_path': os.environ['MKOBI_QUALIFICATION_MANIFEST_PATH'],\n"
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
    manifest_name = layout.write_manifest(_valid_manifest_dict(cells=cells))
    expected_manifest_sha = hashlib.sha256(
        (layout.origin / manifest_name).read_bytes()
    ).hexdigest()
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
    assert document["manifest_path"] == manifest_name
    assert document["manifest_sha256"] == expected_manifest_sha
    assert document["manifest_binding"]["origin_head"] == layout.revision
    assert document["manifest_binding"]["manifest_sha256"] == expected_manifest_sha
    assert len(document["cells"]) == 5
    for cell in document["cells"]:
        assert cell["status"] == "passed"
        assert cell["metrics"]["env_file_exists"] is True
        assert cell["metrics"]["context_exists"] is True
        assert cell["metrics"]["revision"] == layout.revision
        assert cell["metrics"]["manifest_path"] == manifest_name
        assert cell["metrics"]["manifest_sha256"] == expected_manifest_sha
        assert cell["metrics"]["scratch_budget_bytes"] == 3 * _GIB
        assert cell["metrics"]["reserve_bytes"] == 6 * _GIB
        assert cell["metrics"]["env_scratch_budget"] == 3 * _GIB
        assert cell["metrics"]["env_disk_reserve"] == 6 * _GIB
        assert cell["metrics"]["env_manifest_path"] == manifest_name
        assert cell["oracles"] == {"passed": True}
        assert cell["cleanup"]["passed"] is True
        assert cell["host_probe"]["report_only"] is True
        assert cell["host_probe"]["gating"] is False
        for side in ("before", "after"):
            sample = cell["host_probe"][side]
            assert isinstance(sample["available"], bool)
            assert sample["gating"] is False
            assert sample["report_only"] is True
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


@pytest.mark.parametrize("literal", ["float('nan')", "float('inf')", "float('-inf')"])
def test_first_stage_scenario_non_finite_metric_marks_failure_and_writes_result(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
    literal: str,
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    script = (
        "import json, os\n"
        "from pathlib import Path\n"
        "cell = os.environ['MKOBI_QUALIFICATION_CELL']\n"
        "payload = {\n"
        "    'schema_version': 'mkobi.qualification-cell/v1',\n"
        "    'cell': cell,\n"
        "    'status': 'passed',\n"
        "    'metrics': {'value': NON_FINITE},\n"
        "}\n"
        "Path(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text(\n"
        "    json.dumps(payload), encoding='utf-8'\n"
        ")\n"
    ).replace("NON_FINITE", literal)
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
    manifest_name = layout.write_manifest(_valid_manifest_dict(cells=cells))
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
    captured = capsys.readouterr()
    assert code == 1
    assert output.is_file()
    artifact = output.read_text(encoding="utf-8")
    assert "NaN" not in artifact + captured.out + captured.err
    assert "Infinity" not in artifact + captured.out + captured.err
    document = json.loads(artifact)
    assert document["status"] == "failed"
    assert document["capacity_claim"] == "none"
    assert len(document["cells"]) == 5
    for cell in document["cells"]:
        assert cell["status"] == "failed"
        assert "scenario_result_unparseable" in cell["failures"]
        assert cell["cleanup"]["passed"] is True
    assert len([call for call in host.calls if call[:1] == [sys.executable]]) == 5
    assert document["cleanup"]["passed"] is True


def test_first_stage_accepted_depth_scenario_result_serializes(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    script = (
        "import json, os\n"
        "from pathlib import Path\n"
        "cell = os.environ['MKOBI_QUALIFICATION_CELL']\n"
        "nested = 'leaf'\n"
        "for _ in range(16):\n"
        "    nested = [nested]\n"
        "payload = {\n"
        "    'schema_version': 'mkobi.qualification-cell/v1',\n"
        "    'cell': cell,\n"
        "    'status': 'passed',\n"
        "    'metrics': {'nested': nested},\n"
        "}\n"
        "Path(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text(\n"
        "    json.dumps(payload), encoding='utf-8'\n"
        ")\n"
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
    manifest_name = layout.write_manifest(_valid_manifest_dict(cells=cells))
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
    for cell in document["cells"]:
        assert cell["status"] == "passed"
        value = cell["metrics"]["nested"]
        depth = 0
        while isinstance(value, list):
            value = value[0]
            depth += 1
        assert depth == 16
        assert value == "leaf"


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


@pytest.mark.parametrize("literal", ["0x" + "f" * 3800, "9" * 3800])
def test_first_stage_yaml_huge_integer_rejected_before_execution(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    literal: str,
) -> None:
    executed: list[bool] = []
    original_run = runner._run_first_stage

    def spy_run(*args: Any, **kwargs: Any) -> Any:
        executed.append(True)
        return original_run(*args, **kwargs)

    monkeypatch.setattr(runner, "_run_first_stage", spy_run)
    base = yaml.safe_dump(_valid_manifest_dict(), sort_keys=False)
    (layout.origin / "manifest.yaml").write_text(
        base + f"extra: {literal}\n", encoding="utf-8"
    )
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            "manifest.yaml",
            "--output",
            str(output),
        ],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 3
    assert executed == []
    artifact = output.read_text(encoding="utf-8")
    assert literal[:32] not in artifact + captured.out + captured.err
    assert len(artifact) < 20000
    result = json.loads(artifact)
    assert result["status"] == "invalid"
    assert result["failures"] == [
        "manifest contains an integer beyond the serialization bound"
    ]
    assert not any(
        "up" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )
    assert not any(call[:1] == [sys.executable] for call in host.calls)


def test_first_stage_manifest_metadata_error_is_structured(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    executed: list[bool] = []
    original_run = runner._run_first_stage

    def spy_run(*args: Any, **kwargs: Any) -> Any:
        executed.append(True)
        return original_run(*args, **kwargs)

    monkeypatch.setattr(runner, "_run_first_stage", spy_run)
    manifest_path = (layout.origin / "manifest.json").resolve()
    manifest_path.write_text(json.dumps(_valid_manifest_dict()), encoding="utf-8")
    original_is_file = Path.is_file

    def deny_is_file(self: Path) -> bool:
        if self.resolve() == manifest_path:
            raise PermissionError("simulated manifest metadata denial")
        return original_is_file(self)

    monkeypatch.setattr(Path, "is_file", deny_is_file)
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
    captured = capsys.readouterr()
    assert code == 3
    assert "Traceback" not in captured.out + captured.err
    assert executed == []
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["status"] == "invalid"
    assert result["failures"] == ["manifest is unreadable"]
    assert not any(
        "up" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )


def test_first_stage_scenario_result_metadata_error_is_structured(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    script = (
        "import json, os\n"
        "from pathlib import Path\n"
        "cell = os.environ['MKOBI_QUALIFICATION_CELL']\n"
        "Path(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text(\n"
        "    json.dumps({\n"
        "        'schema_version': 'mkobi.qualification-cell/v1',\n"
        "        'cell': cell,\n"
        "        'status': 'passed',\n"
        "        'metrics': {'ok': True},\n"
        "    }), encoding='utf-8'\n"
        ")\n"
    )
    manifest_name = _scenario_manifest(runner, layout, script)
    scratch_run_root = (layout.scratch / "123456-2").resolve()
    original_is_file = Path.is_file

    def deny_is_file(self: Path) -> bool:
        resolved = self.resolve()
        if self.name == "result.json" and scratch_run_root in resolved.parents:
            raise PermissionError("simulated scenario metadata denial")
        return original_is_file(self)

    monkeypatch.setattr(Path, "is_file", deny_is_file)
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
    assert code == 1
    assert output.is_file()
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert len(document["cells"]) == 5
    for cell in document["cells"]:
        assert cell["status"] == "failed"
        assert "scenario_result_unreadable" in cell["failures"]
        assert cell["cleanup"]["passed"] is True
    assert len([call for call in host.calls if call[:1] == [sys.executable]]) == 5
    assert document["cleanup"]["passed"] is True


def test_first_stage_scenario_subprocess_decode_error_is_structured(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    original_process = deps.process_runner

    def decode_failing_process(
        argv: Sequence[str],
        cwd: Path | None,
        env: Mapping[str, str] | None,
        timeout: float | None,
    ) -> tuple[int, str, str]:
        if argv and argv[0] == sys.executable:
            raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "simulated decode failure")
        return original_process(argv, cwd, env, timeout)

    deps.process_runner = decode_failing_process
    manifest_name = _scenario_manifest(
        runner,
        layout,
        "import os\nfrom pathlib import Path\nPath(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text('{}', encoding='utf-8')\n",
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
    assert code == 1
    assert output.is_file()
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert len(document["cells"]) == 5
    for cell in document["cells"]:
        assert cell["status"] == "failed"
        assert "scenario_unavailable:process_decode_error" in cell["failures"]
        assert cell["cleanup"]["passed"] is True
    assert document["cleanup"]["passed"] is True


def test_first_stage_manifest_reader_is_bounded_and_rejects_oversized(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executed: list[bool] = []
    original_run = runner._run_first_stage

    def spy_run(*args: Any, **kwargs: Any) -> Any:
        executed.append(True)
        return original_run(*args, **kwargs)

    monkeypatch.setattr(runner, "_run_first_stage", spy_run)
    target = (layout.origin / "manifest.json").resolve()
    target.write_bytes(
        json.dumps(_valid_manifest_dict()).encode("utf-8")
        + b" " * (runner.MAX_MANIFEST_BYTES + 1)
    )
    read_sizes: list[int] = []
    original_open = Path.open

    class TrackingReader:
        def __init__(self, inner: Any) -> None:
            self._inner = inner

        def __enter__(self) -> TrackingReader:
            return self

        def __exit__(self, *exc: Any) -> None:
            self._inner.close()

        def read(self, size: int = -1) -> bytes:
            read_sizes.append(size)
            return self._inner.read(size)

    def tracking_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        handle = original_open(self, *args, **kwargs)
        if self.resolve() == target:
            return TrackingReader(handle)
        return handle

    monkeypatch.setattr(Path, "open", tracking_open)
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
    assert code == 3
    assert executed == []
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["status"] == "invalid"
    assert result["failures"] == ["manifest exceeds the 512 KiB bound"]
    assert read_sizes == [runner.MAX_MANIFEST_BYTES + 1]


def test_scenario_result_reader_is_bounded(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = (layout.root / "scenario-result.json").resolve()
    target.write_bytes(b"{}" + b" " * (runner.MAX_SCENARIO_RESULT_BYTES + 1))
    read_sizes: list[int] = []
    original_open = Path.open

    class TrackingReader:
        def __init__(self, inner: Any) -> None:
            self._inner = inner

        def __enter__(self) -> TrackingReader:
            return self

        def __exit__(self, *exc: Any) -> None:
            self._inner.close()

        def read(self, size: int = -1) -> bytes:
            read_sizes.append(size)
            return self._inner.read(size)

    def tracking_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        handle = original_open(self, *args, **kwargs)
        if self.resolve() == target:
            return TrackingReader(handle)
        return handle

    monkeypatch.setattr(Path, "open", tracking_open)
    parsed, failure = runner._load_scenario_result(target)
    assert parsed is None
    assert failure == "scenario_result_too_large"
    assert read_sizes == [runner.MAX_SCENARIO_RESULT_BYTES + 1]


def test_suitability_report_metadata_error_is_structured(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    report_path = (layout.root / "report.json").resolve()
    report_path.write_text("{}", encoding="utf-8")
    original_is_file = Path.is_file

    def deny_is_file(self: Path) -> bool:
        if self.resolve() == report_path:
            raise PermissionError("simulated report metadata denial")
        return original_is_file(self)

    monkeypatch.setattr(Path, "is_file", deny_is_file)
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout),
            "--suitability",
            str(report_path),
            "--output",
            str(output),
        ],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 2
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "unavailable"
    assert document["error_code"] == "suitability_report_unreadable"
    assert host.calls == []


def test_manifest_unapproved_cell_name_never_echoes(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    executed: list[bool] = []
    original_run = runner._run_first_stage

    def spy_run(*args: Any, **kwargs: Any) -> Any:
        executed.append(True)
        return original_run(*args, **kwargs)

    monkeypatch.setattr(runner, "_run_first_stage", spy_run)
    sentinel = "s" * 32768 + "-cell"
    document = _valid_manifest_dict()
    document["cells"][0]["name"] = sentinel
    manifest_name = layout.write_manifest(document)
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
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
    captured = capsys.readouterr()
    assert code == 3
    assert executed == []
    artifact = output.read_text(encoding="utf-8")
    assert sentinel not in artifact + captured.out + captured.err
    assert len(artifact) < 20000
    result = json.loads(artifact)
    assert result["status"] == "invalid"
    assert result["failures"]
    assert "cells[0]" in result["failures"][0]
    assert sentinel not in result["failures"][0]
    assert not any(
        "up" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )
    assert not any(call[:1] == [sys.executable] for call in host.calls)


def test_first_stage_scenario_wrong_schema_does_not_copy_metrics(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    script = (
        "import json, os\n"
        "from pathlib import Path\n"
        "cell = os.environ['MKOBI_QUALIFICATION_CELL']\n"
        "payload = {\n"
        "    'schema_version': 'mkobi.qualification-cell/wrong',\n"
        "    'cell': cell,\n"
        "    'status': 'passed',\n"
        "    'metrics': {'sentinel': 'z' * 32768},\n"
        "}\n"
        "Path(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text(\n"
        "    json.dumps(payload), encoding='utf-8'\n"
        ")\n"
    )
    manifest_name = _scenario_manifest(runner, layout, script)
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
    captured = capsys.readouterr()
    sentinel = "z" * 32768
    assert code == 1
    artifact = output.read_text(encoding="utf-8")
    assert sentinel not in artifact + captured.out + captured.err
    assert len(artifact) < 20000
    document = json.loads(artifact)
    assert document["status"] == "failed"
    assert len(document["cells"]) == 5
    for cell in document["cells"]:
        assert cell["status"] == "failed"
        assert "scenario_result_schema_mismatch" in cell["failures"]
        assert "metrics" not in cell
        assert cell["cleanup"]["passed"] is True
    assert document["cleanup"]["passed"] is True
    assert len([call for call in host.calls if call[:1] == [sys.executable]]) == 5


@pytest.mark.parametrize("mode", ["smoke", "first-stage"])
def test_identity_rejection_artifact_is_sanitized_and_bounded(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
    mode: str,
) -> None:
    sentinel = "i" * 32768 + "-identity"
    manifest_name = layout.write_manifest(_valid_manifest_dict())
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(
        runner,
        layout,
        report_deps,
        mode=mode,
        manifest=manifest_name if mode == "first-stage" else None,
        name=f"{mode}-identity-valid.json",
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["github"]["run_id"] = sentinel
    malformed_path = layout.root / f"{mode}-stale-identity.json"
    malformed_path.write_text(json.dumps(report), encoding="utf-8")
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / f"{mode}-stale-identity-result.json"
    args = [
        "run",
        *_common_args(layout, mode=mode),
        "--suitability",
        str(malformed_path),
        "--output",
        str(output),
    ]
    if mode == "first-stage":
        args.extend(["--manifest", manifest_name])
    code = runner.main(args, deps=deps)
    captured = capsys.readouterr()
    assert code == 2
    artifact = output.read_text(encoding="utf-8")
    assert sentinel not in artifact + captured.out + captured.err
    assert len(artifact) < 8192
    document = json.loads(artifact)
    assert document["status"] == "unavailable"
    assert "suitability" not in document
    assert document["suitability_identity"]["passed"] is False
    assert "report_github_identity" in document["suitability_identity"]["failure_codes"]
    assert any("report_github_identity" in failure for failure in document["failures"])
    assert _compose_provisioning_calls(host) == []
    assert not any(call[:1] == [sys.executable] for call in host.calls)


def test_suitability_handler_propagates_artifact_serialization_failure(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "suitability.json"
    original_dump = runner._dump_result

    def forcing_dump(path: Path | None, document: Mapping[str, Any]) -> bool:
        return original_dump(path, {**dict(document), "unserializable": object()})

    monkeypatch.setattr(runner, "_dump_result", forcing_dump)
    code = runner.main(
        ["suitability", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 1
    lines = [line for line in captured.out.splitlines() if line.strip()]
    summary = json.loads(lines[-1])
    assert summary["output_written"] is False
    artifact = json.loads(output.read_text(encoding="utf-8"))
    assert artifact["status"] == "failed"
    assert artifact["exit_code"] == 1
    assert artifact["failures"] == ["result_serialization_failed"]


def test_cleanup_handler_propagates_artifact_serialization_failure(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "cleanup.json"
    original_dump = runner._dump_result

    def forcing_dump(path: Path | None, document: Mapping[str, Any]) -> bool:
        return original_dump(path, {**dict(document), "unserializable": object()})

    monkeypatch.setattr(runner, "_dump_result", forcing_dump)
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
    assert code == 1
    artifact = json.loads(output.read_text(encoding="utf-8"))
    assert artifact["status"] == "failed"
    assert artifact["exit_code"] == 1
    assert artifact["failures"] == ["result_serialization_failed"]


def test_first_stage_yaml_anchors_aliases_and_cycle_are_rejected(
    runner: types.ModuleType, layout: Layout
) -> None:
    shared = [1, 2]
    manifest_document = _valid_manifest_dict()
    manifest_document["extra_a"] = shared
    manifest_document["extra_b"] = shared
    alias_text = yaml.safe_dump(manifest_document, sort_keys=False)
    assert "&" in alias_text and "*" in alias_text
    (layout.origin / "alias.yaml").write_text(alias_text, encoding="utf-8")
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "alias-result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            "alias.yaml",
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 3
    alias_result = json.loads(output.read_text(encoding="utf-8"))
    assert alias_result["status"] == "invalid"
    assert alias_result["failures"] == [
        "manifest YAML anchors and aliases are not supported"
    ]
    assert not any(
        "up" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )
    assert not any(call[:1] == [sys.executable] for call in host.calls)

    cycle_text = (
        yaml.safe_dump(_valid_manifest_dict(), sort_keys=False)
        + "extra: &loop [*loop]\n"
    )
    (layout.origin / "cycle.yaml").write_text(cycle_text, encoding="utf-8")
    cycle_host = FakeHost(layout)
    cycle_deps, _ = _deps(runner, cycle_host)
    cycle_output = layout.root / "cycle-result.json"
    cycle_code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            "cycle.yaml",
            "--output",
            str(cycle_output),
        ],
        deps=cycle_deps,
    )
    assert cycle_code == 3
    cycle_result = json.loads(cycle_output.read_text(encoding="utf-8"))
    assert cycle_result["status"] == "invalid"
    assert cycle_result["failures"] == [
        "manifest YAML anchors and aliases are not supported"
    ]
    assert not any(
        "up" in call for call in cycle_host.calls if call[:2] == ["docker", "compose"]
    )
    assert not any(call[:1] == [sys.executable] for call in cycle_host.calls)


def test_first_stage_yaml_merge_key_bomb_rejected_pre_execution(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    executed: list[bool] = []
    original_run = runner._run_first_stage

    def spy_run(*args: Any, **kwargs: Any) -> Any:
        executed.append(True)
        return original_run(*args, **kwargs)

    monkeypatch.setattr(runner, "_run_first_stage", spy_run)
    merge_lines = [
        "merged:",
        "  <<: {a: 1, b: 2, c: 3}",
    ]
    merge_text = (
        yaml.safe_dump(_valid_manifest_dict(), sort_keys=False)
        + "\n".join(merge_lines)
        + "\n"
    )
    assert len(merge_text.encode("utf-8")) < 1024
    (layout.origin / "merge.yaml").write_text(merge_text, encoding="utf-8")
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "merge-result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            "merge.yaml",
            "--output",
            str(output),
        ],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 3
    assert executed == []
    artifact = output.read_text(encoding="utf-8")
    assert len(artifact) < 20000
    assert "Traceback" not in captured.out + captured.err
    result = json.loads(artifact)
    assert result["status"] == "invalid"
    assert result["failures"] == ["manifest YAML merge keys are not supported"]
    assert not any(
        "up" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )
    assert not any(call[:1] == [sys.executable] for call in host.calls)


def test_large_alias_style_manifest_cannot_produce_oversized_result(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executed: list[bool] = []
    original_run = runner._run_first_stage

    def spy_run(*args: Any, **kwargs: Any) -> Any:
        executed.append(True)
        return original_run(*args, **kwargs)

    monkeypatch.setattr(runner, "_run_first_stage", spy_run)
    shared_value = "y" * 4000
    extra_lines = ["shared: &shared", f"  - {shared_value}"]
    extra_lines.extend(f"alias_{index}: *shared" for index in range(300))
    manifest_text = (
        yaml.safe_dump(_valid_manifest_dict(), sort_keys=False)
        + "\n".join(extra_lines)
        + "\n"
    )
    (layout.origin / "alias-bomb.yaml").write_text(manifest_text, encoding="utf-8")
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "alias-bomb-result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            "alias-bomb.yaml",
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 3
    assert executed == []
    assert output.stat().st_size < 20000
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["status"] == "invalid"
    assert result["failures"] == ["manifest YAML anchors and aliases are not supported"]
    assert not any(
        "up" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )


def test_accepted_manifest_result_fits_retained_bound_with_newline_accounting(
    runner: types.ModuleType, layout: Layout
) -> None:
    manifest_document = _valid_manifest_dict()
    manifest_document["extra_note"] = "line one\nline two\n"
    manifest_document["extra_unicode"] = "caf\u00e9"
    manifest_name = layout.write_manifest(manifest_document)
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "accepted-result.json"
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
    artifact_text = output.read_text(encoding="utf-8")
    document = json.loads(artifact_text)
    assert document["status"] == "blocked"
    rendered = json.dumps(document, indent=2, sort_keys=True, allow_nan=False)
    assert output.stat().st_size == runner._artifact_encoded_size(rendered)
    assert output.stat().st_size <= runner.MAX_RESULT_ARTIFACT_BYTES


@pytest.mark.parametrize("literal", ["0x" + "f" * 800, "9" * 800])
def test_manifest_integer_bound_respects_active_int_str_limit(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    literal: str,
) -> None:
    executed: list[bool] = []
    original_run = runner._run_first_stage

    def spy_run(*args: Any, **kwargs: Any) -> Any:
        executed.append(True)
        return original_run(*args, **kwargs)

    monkeypatch.setattr(runner, "_run_first_stage", spy_run)
    base = yaml.safe_dump(_valid_manifest_dict(), sort_keys=False)
    (layout.origin / "manifest.yaml").write_text(
        base + f"extra: {literal}\n", encoding="utf-8"
    )
    previous = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(640)
    try:
        host = FakeHost(layout)
        deps, _ = _deps(runner, host)
        output = layout.root / "result.json"
        code = runner.main(
            [
                "run",
                *_common_args(layout, mode="first-stage"),
                "--manifest",
                "manifest.yaml",
                "--output",
                str(output),
            ],
            deps=deps,
        )
    finally:
        sys.set_int_max_str_digits(previous)
    captured = capsys.readouterr()
    assert code == 3
    assert executed == []
    artifact = output.read_text(encoding="utf-8")
    assert literal[:32] not in artifact + captured.out + captured.err
    assert len(artifact) < 20000
    result = json.loads(artifact)
    assert result["status"] == "invalid"
    assert result["failures"]
    assert result["failures"][0] in {
        "manifest contains an integer beyond the serialization bound",
        "manifest is not valid finite YAML",
    }
    assert not any(
        "up" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )
    assert not any(call[:1] == [sys.executable] for call in host.calls)


def test_manifest_alias_expanded_size_is_bounded(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    executed: list[bool] = []
    original_run = runner._run_first_stage

    def spy_run(*args: Any, **kwargs: Any) -> Any:
        executed.append(True)
        return original_run(*args, **kwargs)

    monkeypatch.setattr(runner, "_run_first_stage", spy_run)
    shared_value = "x" * 4000
    extra_lines = ["shared: &shared", f"  - {shared_value}"]
    extra_lines.extend(f"alias_{index}: *shared" for index in range(300))
    manifest_text = (
        yaml.safe_dump(_valid_manifest_dict(), sort_keys=False)
        + "\n".join(extra_lines)
        + "\n"
    )
    assert len(manifest_text.encode("utf-8")) < runner.MAX_MANIFEST_BYTES
    (layout.origin / "manifest.yaml").write_text(manifest_text, encoding="utf-8")
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            "manifest.yaml",
            "--output",
            str(output),
        ],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 3
    assert executed == []
    artifact = output.read_text(encoding="utf-8")
    assert shared_value not in artifact + captured.out + captured.err
    assert len(artifact) < 20000
    result = json.loads(artifact)
    assert result["status"] == "invalid"
    assert result["failures"] == ["manifest YAML anchors and aliases are not supported"]
    assert not any(
        "up" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )
    assert not any(call[:1] == [sys.executable] for call in host.calls)


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_default_process_runner_reports_invalid_child_byte_as_decode_error(
    runner: types.ModuleType,
    capsys: pytest.CaptureFixture[str],
    stream: str,
) -> None:
    target = "sys.stdout" if stream == "stdout" else "sys.stderr"
    code = f"import sys\n{target}.buffer.write(b'\\xff')\n{target}.buffer.flush()\n"
    deps = runner.RunnerDeps()
    outcome = runner._run(deps, [sys.executable, "-c", code], timeout=30)
    captured = capsys.readouterr()
    assert outcome.returncode is None
    assert outcome.unavailable == "process_decode_error"
    assert outcome.stdout == ""
    assert outcome.stderr == ""
    assert "Exception in thread" not in captured.err
    assert "Traceback" not in captured.err


def test_cleanup_env_metadata_error_is_structured(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    target = (layout.scratch / "123456-2" / "qualification.env").resolve()
    original_is_file = Path.is_file

    def deny_is_file(self: Path) -> bool:
        if self.resolve() == target:
            raise PermissionError("simulated cleanup metadata denial")
        return original_is_file(self)

    monkeypatch.setattr(Path, "is_file", deny_is_file)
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
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    artifact = json.loads(output.read_text(encoding="utf-8"))
    assert artifact["passed"] is False
    assert any("compose_down_unproved" in item for item in artifact["failures"])
    assert not any(
        "down" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )


@pytest.mark.parametrize("handler", ["suitability", "run", "cleanup"])
def test_handler_output_path_resolution_error_is_structured(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    handler: str,
) -> None:
    output = (layout.root / "result.json").resolve()
    original_resolve = Path.resolve

    def deny_resolve(self: Path, *args: Any, **kwargs: Any) -> Path:
        if str(self) == str(output):
            raise PermissionError("simulated output resolution denial")
        return original_resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", deny_resolve)
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    if handler == "suitability":
        args = ["suitability", *_common_args(layout), "--output", str(output)]
    elif handler == "run":
        args = ["run", *_common_args(layout), "--output", str(output)]
    else:
        args = [
            "cleanup",
            "--repo-root",
            str(layout.repo),
            "--scratch-root",
            str(layout.scratch),
            "--run-key",
            "123456-2",
            "--output",
            str(output),
        ]
    code = runner.main(args, deps=deps)
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    lines = [line for line in captured.out.splitlines() if line.strip()]
    summary = json.loads(lines[-1])
    assert summary["status"] == "failed"
    assert summary["failures"] == ["output_path_unresolved"]
    artifact = json.loads(output.read_text(encoding="utf-8"))
    assert artifact["status"] == "failed"
    assert artifact["exit_code"] == 1
    assert artifact["failures"] == ["output_path_unresolved"]
    assert host.calls == []


def test_cli_unknown_option_sentinel_is_sanitized(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sentinel = "--" + "u" * 1024 + "-unknown"
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    for argv in (
        [sentinel],
        ["run", *_common_args(layout), sentinel],
    ):
        code = runner.main(argv, deps=deps)
        captured = capsys.readouterr()
        assert code == 3
        assert sentinel not in captured.out + captured.err
        assert "Traceback" not in captured.out + captured.err
        summary = json.loads(captured.out.strip().splitlines()[-1])
        assert summary == {
            "status": "invalid",
            "error": "invalid command-line arguments",
        }


@pytest.mark.parametrize("mode", ["smoke", "first-stage"])
@pytest.mark.parametrize("head_field", ["origin_head", "workflow_head"])
def test_fresh_identity_rejection_artifact_is_sanitized_and_bounded(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
    mode: str,
    head_field: str,
) -> None:
    sentinel = "h" * 32768 + "-head"
    manifest_name = layout.write_manifest(_valid_manifest_dict())
    host_kwargs = {head_field: sentinel}
    host = FakeHost(layout, **host_kwargs)
    deps, _ = _deps(runner, host)
    output = layout.root / f"{mode}-{head_field}-result.json"
    args = [
        "run",
        *_common_args(layout, mode=mode),
        "--output",
        str(output),
    ]
    if mode == "first-stage":
        args.extend(["--manifest", manifest_name])
    code = runner.main(args, deps=deps)
    captured = capsys.readouterr()
    assert code == 2
    artifact = output.read_text(encoding="utf-8")
    assert sentinel not in artifact + captured.out + captured.err
    assert len(artifact) < 8192
    document = json.loads(artifact)
    assert document["status"] == "unavailable"
    assert "suitability" not in document
    expected_failure = (
        "origin_revision"
        if head_field == "origin_head"
        else "workflow_checkout_revision"
    )
    assert expected_failure in document["failure_codes"]
    assert any(expected_failure in failure for failure in document["failures"])
    assert _compose_provisioning_calls(host) == []
    assert not any(call[:1] == [sys.executable] for call in host.calls)


@pytest.mark.parametrize("head_field", ["origin_head", "workflow_head"])
def test_fresh_suitability_command_never_echoes_git_head_sentinel(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
    head_field: str,
) -> None:
    sentinel = "g" * 32768 + "-git-head"
    host = FakeHost(layout, **{head_field: sentinel})
    deps, _ = _deps(runner, host)
    output = layout.root / f"suitability-{head_field}.json"
    code = runner.main(
        ["suitability", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 2
    artifact = output.read_text(encoding="utf-8")
    assert sentinel not in artifact + captured.out + captured.err
    assert len(artifact) < 20000
    assert "Traceback" not in captured.out + captured.err


@pytest.mark.parametrize("rejection", ["cell_mismatch", "status_invalid"])
def test_first_stage_scenario_rejected_payload_not_copied(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
    rejection: str,
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    if rejection == "cell_mismatch":
        cell_expression = "'other-cell'"
        status_expression = "'passed'"
        expected_failure = "scenario_result_cell_mismatch"
    else:
        cell_expression = "cell"
        status_expression = "'unexpected'"
        expected_failure = "scenario_result_status_invalid"
    script = (
        "import json, os\n"
        "from pathlib import Path\n"
        "cell = os.environ['MKOBI_QUALIFICATION_CELL']\n"
        "payload = {\n"
        "    'schema_version': 'mkobi.qualification-cell/v1',\n"
        f"    'cell': {cell_expression},\n"
        f"    'status': {status_expression},\n"
        "    'metrics': {'sentinel': 'q' * 32768},\n"
        "}\n"
        "Path(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text(\n"
        "    json.dumps(payload), encoding='utf-8'\n"
        ")\n"
    )
    manifest_name = _scenario_manifest(runner, layout, script)
    output = layout.root / f"rejected-{rejection}.json"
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
    captured = capsys.readouterr()
    sentinel = "q" * 32768
    assert code == 1
    artifact = output.read_text(encoding="utf-8")
    assert sentinel not in artifact + captured.out + captured.err
    assert len(artifact) < 20000
    document = json.loads(artifact)
    assert document["status"] == "failed"
    for cell in document["cells"]:
        assert cell["status"] == "failed"
        assert expected_failure in cell["failures"]
        assert "metrics" not in cell
        assert cell["cleanup"]["passed"] is True
    assert document["cleanup"]["passed"] is True


def test_result_artifact_size_bound_writes_minimal_failure(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "MAX_RESULT_ARTIFACT_BYTES", 256)
    output = layout.root / "bounded-result.json"
    ok = runner._dump_result(
        output,
        {
            "schema_version": runner.SCHEMA_VERSION,
            "status": "passed",
            "failures": ["x" * 1000],
        },
    )
    assert ok is False
    artifact = json.loads(output.read_text(encoding="utf-8"))
    assert artifact["status"] == "failed"
    assert artifact["failures"] == ["result_serialization_failed"]


@pytest.mark.parametrize("handler", ["suitability", "run"])
def test_scratch_ancestor_metadata_error_is_structured(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    handler: str,
) -> None:
    scratch_path = layout.scratch.resolve()
    original_exists = Path.exists

    def deny_exists(self: Path) -> bool:
        if self.resolve() == scratch_path:
            raise PermissionError("simulated scratch metadata denial")
        return original_exists(self)

    monkeypatch.setattr(Path, "exists", deny_exists)
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / f"{handler}-scratch-error.json"
    if handler == "suitability":
        args = ["suitability", *_common_args(layout), "--output", str(output)]
    else:
        args = ["run", *_common_args(layout), "--output", str(output)]
    code = runner.main(args, deps=deps)
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    artifact = json.loads(output.read_text(encoding="utf-8"))
    assert artifact["status"] == "failed"
    assert artifact["exit_code"] == 1
    assert artifact["error_code"] == "filesystem_error"
    assert artifact["failures"] == ["filesystem_error"]
    summary = json.loads(captured.out.strip().splitlines()[-1])
    assert summary["status"] == "failed"
    assert summary["error_code"] == "filesystem_error"


def test_first_stage_manifest_resolution_metadata_error_is_structured(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    target = (layout.origin / "manifest.json").resolve()
    target.write_text(json.dumps(_valid_manifest_dict()), encoding="utf-8")
    original_resolve = Path.resolve

    def deny_resolve(self: Path, *args: Any, **kwargs: Any) -> Path:
        if str(self) == str(target):
            raise PermissionError("simulated manifest resolution denial")
        return original_resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", deny_resolve)
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "manifest-resolution-error.json"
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
    captured = capsys.readouterr()
    assert code == 3
    assert "Traceback" not in captured.out + captured.err
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["status"] == "invalid"
    assert result["failures"] == ["manifest is unreadable"]
    assert not any(
        "up" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )
    assert not any(call[:1] == [sys.executable] for call in host.calls)


def test_smoke_teardown_metadata_error_is_structured(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_dir = (layout.scratch / "123456-2").resolve()
    original_exists = Path.exists

    def deny_exists(self: Path) -> bool:
        if self.resolve() == run_dir:
            raise PermissionError("simulated smoke teardown metadata denial")
        return original_exists(self)

    monkeypatch.setattr(Path, "exists", deny_exists)
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "smoke-teardown-error.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["status"] == "failed"
    assert result["cleanup"]["passed"] is False
    assert "filesystem_cleanup_unproved" in result["cleanup"]["failures"]
    assert output.stat().st_size < 100000


def test_first_stage_cell_teardown_metadata_error_is_structured(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    script = (
        "import json, os\n"
        "from pathlib import Path\n"
        "cell = os.environ['MKOBI_QUALIFICATION_CELL']\n"
        "Path(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text(\n"
        "    json.dumps({\n"
        "        'schema_version': 'mkobi.qualification-cell/v1',\n"
        "        'cell': cell,\n"
        "        'status': 'passed',\n"
        "        'metrics': {'ok': True},\n"
        "    }), encoding='utf-8'\n"
        ")\n"
    )
    manifest_name = _scenario_manifest(runner, layout, script)
    scratch_run_root = (layout.scratch / "123456-2").resolve()
    cell_names = set(runner.APPROVED_FIRST_STAGE_CELLS)
    original_exists = Path.exists

    def deny_exists(self: Path) -> bool:
        if self.parent.resolve() == scratch_run_root and self.name in cell_names:
            raise PermissionError("simulated cell teardown metadata denial")
        return original_exists(self)

    monkeypatch.setattr(Path, "exists", deny_exists)
    output = layout.root / "cell-teardown-error.json"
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
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert len(document["cells"]) == 5
    for cell in document["cells"]:
        assert cell["status"] == "failed"
        assert "cell_cleanup_unproved" in cell["failures"]
        assert cell["cleanup"]["passed"] is False
    assert document["cleanup"]["passed"] is True


@pytest.mark.parametrize("handler", ["suitability", "run", "cleanup"])
def test_generic_unexpected_handler_exception_is_structured(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    handler: str,
) -> None:
    sentinel = "unexpected-handler-exception-sentinel"

    def boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(sentinel)

    if handler == "cleanup":
        monkeypatch.setattr(runner, "_cleanup_project", boom)
        args = [
            "cleanup",
            "--repo-root",
            str(layout.repo),
            "--scratch-root",
            str(layout.scratch),
            "--run-key",
            "123456-2",
        ]
    else:
        monkeypatch.setattr(runner, "collect_suitability", boom)
        args = [handler, *_common_args(layout)]
    output = layout.root / f"{handler}-unexpected-error.json"
    args.extend(["--output", str(output)])
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    code = runner.main(args, deps=deps)
    captured = capsys.readouterr()
    assert code == 1
    artifact_text = output.read_text(encoding="utf-8")
    assert sentinel not in artifact_text + captured.out + captured.err
    assert "Traceback" not in captured.out + captured.err
    artifact = json.loads(artifact_text)
    assert artifact["status"] == "failed"
    assert artifact["exit_code"] == 1
    assert artifact["error_code"] == "unexpected_error"
    assert artifact["failures"] == ["unexpected_error"]


@pytest.mark.parametrize(
    ("env_field", "failing_check"),
    [
        ("GITHUB_SHA", "revision_matches_dispatch_sha"),
        ("GITHUB_WORKFLOW", "workflow_identity"),
    ],
)
def test_standalone_suitability_identity_sentinels_are_sanitized(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
    env_field: str,
    failing_check: str,
) -> None:
    env_value = (
        "s" * 32768 + "-sha" if env_field == "GITHUB_SHA" else "w" * 32768 + "-workflow"
    )
    host = FakeHost(layout)
    deps, _ = _deps(
        runner,
        host,
        env=_hosted_env(layout.revision, **{env_field: env_value}),
    )
    output = layout.root / f"suitability-{env_field}.json"
    code = runner.main(
        ["suitability", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 2
    artifact = output.read_text(encoding="utf-8")
    assert env_value not in artifact + captured.out + captured.err
    assert len(artifact) < 8192
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(artifact)
    assert document["verdict"] == "refused"
    assert document["passed"] is False
    assert failing_check in document["failure_codes"]
    assert "github" not in document
    assert "runner" not in document
    assert "revisions" not in document


def test_standalone_suitability_parity_memory_sentinel_is_sanitized(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sentinel = "memory-" + "m" * 32768
    for root in (layout.repo, layout.origin):
        compose_path = root / "docker" / "docker-compose.yml"
        text = compose_path.read_text(encoding="utf-8")
        original = '"${DB_MEMORY_BYTES:-1073741824}"'
        assert original in text
        compose_path.write_text(
            text.replace(original, f'"{sentinel}"', 1), encoding="utf-8"
        )
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "suitability-parity-memory.json"
    code = runner.main(
        ["suitability", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 2
    artifact = output.read_text(encoding="utf-8")
    assert sentinel not in artifact + captured.out + captured.err
    assert len(artifact) < 8192
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(artifact)
    assert document["verdict"] == "refused"
    assert document["passed"] is False
    assert any(
        "unrecognised memory value" in failure for failure in document["failures"]
    )
    assert any(
        check["name"] == "production_parity" and check["passed"] is False
        for check in document["checks"]
    )


def test_result_fallback_preserves_cells_and_teardown_evidence(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "MAX_RESULT_ARTIFACT_BYTES", 2000)
    output = layout.root / "compact-result.json"
    document = {
        "schema_version": runner.SCHEMA_VERSION,
        "generated_at": "2026-12-20T00:00:00Z",
        "mode": "first-stage",
        "status": "passed",
        "exit_code": 0,
        "capacity_claim": "none",
        "manifest": {"big": "x" * 50000},
        "cells": [
            {
                "cell": "baseline_1x",
                "cell_kind": "read",
                "status": "passed",
                "metrics": {"big": "x" * 5000},
                "cleanup": {"passed": True, "checks": {"scratch_removed": True}},
            }
        ],
        "cleanup": {"passed": True, "failures": []},
        "failures": [],
    }
    ok = runner._dump_result(output, document)
    assert ok is False
    artifact = json.loads(output.read_text(encoding="utf-8"))
    assert artifact["status"] == "failed"
    assert artifact["exit_code"] == 1
    assert "result_artifact_truncated" in artifact["failures"]
    assert artifact["cleanup"] == {"passed": True, "failures": []}
    assert artifact["truncated"] is True
    assert len(artifact["cells"]) == 1
    assert artifact["cells"][0]["cell"] == "baseline_1x"
    assert artifact["cells"][0]["cell_kind"] == "read"
    assert artifact["cells"][0]["status"] == "passed"
    assert artifact["cells"][0]["cleanup"] == {
        "passed": True,
        "checks": {"scratch_removed": True},
    }
    assert "metrics" in artifact["cells"][0]["truncated_fields"]


def test_smoke_incomplete_scratch_accounting_fails_closed(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_root = (layout.scratch / "123456-2").resolve()
    nested_dir = (run_root / "nested").resolve()
    original_scandir = os.scandir
    denied = False
    nested_target = os.path.normcase(os.fspath(nested_dir))

    def deny_nested_scandir(path: Any) -> Any:
        nonlocal denied
        if isinstance(path, (str, bytes, os.PathLike)):
            candidate = os.path.normcase(os.path.abspath(os.fspath(path)))
            if candidate == nested_target and not denied:
                denied = True
                raise PermissionError("simulated nested enumeration denial")
        return original_scandir(path)

    def create_nested() -> None:
        nested_dir.mkdir(parents=True, exist_ok=True)
        (nested_dir / "payload.bin").write_bytes(b"x" * 1024)

    monkeypatch.setattr(os, "scandir", deny_nested_scandir)
    host = FakeHost(layout)
    host.after_pull = create_nested
    deps, _ = _deps(runner, host)
    output = layout.root / "scratch-accounting-error.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    assert code == 1
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert any(
        "scratch_accounting_unavailable_at_after_pull" in failure
        for failure in document["failures"]
    )
    storage = document["run"]["metrics"]["storage"]
    assert storage["owned_scratch_accounting"] == "unavailable"
    assert storage["owned_scratch_error"] == "owned_scratch_metadata_unavailable"
    assert [sample["stage"] for sample in storage["disk_samples"]] == [
        "before_pull",
        "after_pull",
    ]
    after_pull = storage["disk_samples"][1]
    assert after_pull["owned_scratch_bytes"] is None
    assert after_pull["owned_scratch_accounting"] == "unavailable"
    assert after_pull["owned_scratch_error"] == "owned_scratch_metadata_unavailable"
    assert document["cleanup"]["passed"] is True
    assert document["run"]["cleanup"]["passed"] is True
    assert not run_root.exists()
    assert not (layout.repo / "docker" / "secrets" / "qualification-123456-2").exists()


@pytest.mark.parametrize(
    "key_yaml",
    [
        "extra:\n  ? !!merge {a: 1}\n  : value\n",
        "extra:\n  ? !!merge [a, b]\n  : value\n",
    ],
)
def test_manifest_yaml_explicit_merge_tags_on_collection_keys_rejected(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    key_yaml: str,
) -> None:
    executed: list[bool] = []
    original_run = runner._run_first_stage

    def spy_run(*args: Any, **kwargs: Any) -> Any:
        executed.append(True)
        return original_run(*args, **kwargs)

    constructed: list[bool] = []
    original_safe_load = runner.yaml.safe_load

    def spy_safe_load(*args: Any, **kwargs: Any) -> Any:
        constructed.append(True)
        return original_safe_load(*args, **kwargs)

    monkeypatch.setattr(runner, "_run_first_stage", spy_run)
    monkeypatch.setattr(runner.yaml, "safe_load", spy_safe_load)
    manifest_text = yaml.safe_dump(_valid_manifest_dict(), sort_keys=False) + key_yaml
    (layout.origin / "manifest.yaml").write_text(manifest_text, encoding="utf-8")
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "explicit-merge-result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            "manifest.yaml",
            "--output",
            str(output),
        ],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 3
    assert executed == []
    assert constructed == []
    assert "Traceback" not in captured.out + captured.err
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["status"] == "invalid"
    assert result["failures"] == ["manifest YAML merge keys are not supported"]
    assert not any(
        "up" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )


def test_result_fallback_preserves_smoke_cleanup_and_disk_history(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "MAX_RESULT_ARTIFACT_BYTES", 6000)
    output = layout.root / "smoke-compact-result.json"
    detailed_cleanup = {
        "database": {"status": "dropped", "absent_verified": True},
        "compose": {
            "status": "removed",
            "absent": {"containers": True, "volumes": True, "networks": True},
        },
        "filesystem": {
            "scratch_removed": True,
            "secret_dir_removed": True,
            "preserved_for_cleanup_retry": False,
        },
        "failures": [],
        "passed": True,
    }
    storage = {
        "scratch_high_water_bytes": 123,
        "owned_scratch_accounting": "complete",
        "disk_samples": [
            {"stage": "before_pull", "owned_scratch_bytes": 0},
            {"stage": "end", "owned_scratch_bytes": 123},
        ],
        "sample_count": 2,
    }
    document = {
        "schema_version": runner.SCHEMA_VERSION,
        "generated_at": "2026-12-20T00:00:00Z",
        "mode": "smoke",
        "status": "passed",
        "exit_code": 0,
        "capacity_claim": "none",
        "suitability": {"big": "x" * 100000},
        "manifest": {"big": "x" * 10000},
        "cleanup": {"passed": True, "failures": []},
        "run": {
            "status": "passed",
            "failures": [],
            "cleanup": detailed_cleanup,
            "metrics": {
                "storage": storage,
                "queue_depth": 0,
                "resident_memory_mib": {},
            },
            "timings": {"x": 1},
            "refusals": {},
            "correctness": {},
            "production_parity": {},
            "resources": {},
            "steps": ["x"] * 100,
        },
        "failures": [],
    }
    ok = runner._dump_result(output, document)
    assert ok is False
    assert output.stat().st_size <= 6000
    artifact = json.loads(output.read_text(encoding="utf-8"))
    assert artifact["truncated"] is True
    assert artifact["status"] == "failed"
    assert artifact["exit_code"] == 1
    assert "result_artifact_truncated" in artifact["failures"]
    assert artifact["cleanup"] == {"passed": True, "failures": []}
    assert artifact["run"]["cleanup"] == detailed_cleanup
    assert artifact["run"]["metrics"]["storage"] == storage
    assert "steps" in artifact["run"]["truncated_fields"]
    assert "suitability" not in artifact
    assert "manifest" not in artifact


def test_result_fallback_preserves_all_five_cell_statuses_and_cleanup(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "MAX_RESULT_ARTIFACT_BYTES", 8000)
    output = layout.root / "five-cells-compact.json"
    cells = [
        {
            "cell": name,
            "cell_kind": runner.FIRST_STAGE_CELL_KINDS[name],
            "status": "passed",
            "metrics": {"huge": "x" * 70000},
            "cleanup": {"passed": True, "checks": {"scratch_removed": True}},
            "failures": [],
        }
        for name in runner.APPROVED_FIRST_STAGE_CELLS
    ]
    document = {
        "schema_version": runner.SCHEMA_VERSION,
        "generated_at": "2026-12-20T00:00:00Z",
        "mode": "first-stage",
        "status": "passed",
        "exit_code": 0,
        "capacity_claim": "none",
        "manifest": {"big": "x" * 100000},
        "cells": cells,
        "cleanup": {"passed": True, "failures": []},
        "failures": [],
    }
    ok = runner._dump_result(output, document)
    assert ok is False
    assert output.stat().st_size <= 8000
    artifact = json.loads(output.read_text(encoding="utf-8"))
    assert artifact["truncated"] is True
    assert len(artifact["cells"]) == 5
    for index, name in enumerate(runner.APPROVED_FIRST_STAGE_CELLS):
        assert artifact["cells"][index]["cell"] == name
        assert artifact["cells"][index]["status"] == "passed"
        assert artifact["cells"][index]["cleanup"] == {
            "passed": True,
            "checks": {"scratch_removed": True},
        }
        assert "metrics" in artifact["cells"][index]["truncated_fields"]


def test_result_renderer_streams_and_aborts_oversized_document(
    runner: types.ModuleType,
) -> None:
    document = {
        "cells": [
            {"metrics": {"values": [0] * 20000}, "cleanup": {"passed": True}}
            for _ in range(5)
        ],
        "cleanup": {"passed": True},
    }
    rendered, ok = runner._render_within_cap(document, 1000)
    assert rendered is None
    assert ok is False


def test_parser_default_path_resolution_error_is_structured(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    original_resolve = Path.resolve

    def deny_resolve(self: Path, *args: Any, **kwargs: Any) -> Path:
        if self.name == "qualification_runner.py":
            raise PermissionError("simulated parser default path denial")
        return original_resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", deny_resolve)
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    code = runner.main(["run", "--mode", "smoke"], deps=deps)
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    summary = json.loads(captured.out.strip().splitlines()[-1])
    assert summary["status"] == "failed"
    assert summary["exit_code"] == 1
    assert summary["error_code"] == "filesystem_error"
    assert summary["failures"] == ["filesystem_error"]


@pytest.mark.parametrize("failure_mode", ["shared_writer", "write_text"])
def test_failure_emitter_does_not_depend_on_failing_result_writer(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failure_mode: str,
) -> None:
    output = layout.root / f"failure-emitter-{failure_mode}.json"

    def failing_collect(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("simulated handler failure")

    monkeypatch.setattr(runner, "collect_suitability", failing_collect)
    if failure_mode == "shared_writer":

        def failing_dump(path: Path | None, document: Mapping[str, Any]) -> bool:
            raise ValueError("simulated shared writer failure")

        monkeypatch.setattr(runner, "_dump_result", failing_dump)
    else:
        original_write_text = Path.write_text

        def failing_write_text(self: Path, *args: Any, **kwargs: Any) -> int:
            if self.resolve() == output.resolve():
                raise ValueError("simulated result write failure")
            return original_write_text(self, *args, **kwargs)

        monkeypatch.setattr(Path, "write_text", failing_write_text)
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    summary = json.loads(captured.out.strip().splitlines()[-1])
    assert summary["status"] == "failed"
    assert summary["error_code"] == "unexpected_error"
    if failure_mode == "shared_writer":
        artifact = json.loads(output.read_text(encoding="utf-8"))
        assert artifact["status"] == "failed"
        assert artifact["exit_code"] == 1
        assert artifact["error_code"] == "unexpected_error"
        assert artifact["failures"] == ["unexpected_error"]


def test_first_stage_partial_setup_failure_cleans_up_and_keeps_evidence(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    manifest_name = _scenario_manifest(
        runner,
        layout,
        "import os\nfrom pathlib import Path\nPath(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text('{}', encoding='utf-8')\n",
    )
    secret_dir = (
        layout.repo / "docker" / "secrets" / "qualification-123456-2"
    ).resolve()
    redis_conf = (secret_dir / "redis.conf").resolve()
    original_write_text = Path.write_text

    def deny_write_text(self: Path, *args: Any, **kwargs: Any) -> int:
        if self.resolve() == redis_conf:
            raise PermissionError("simulated redis.conf write denial")
        return original_write_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", deny_write_text)
    host = FakeHost(layout)
    host.leftover = True
    deps, _ = _deps(runner, host)
    output = layout.root / "partial-setup-failure.json"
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
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert document["exit_code"] == 1
    assert document["error_code"] == "filesystem_error"
    assert document["failures"] == ["filesystem_error"]
    assert document["cleanup"]["passed"] is True
    assert document["cleanup"]["filesystem"]["scratch_removed"] is True
    assert document["cleanup"]["filesystem"]["secret_dir_removed"] is True
    assert not (layout.scratch / "123456-2").exists()
    assert not secret_dir.exists()
    assert not redis_conf.exists()
    assert not (secret_dir / "redis_password").exists()
    assert not any(
        "down" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )
    assert not any(call[:2] == ["docker", "ps"] for call in host.calls)


def test_smoke_non_finite_timing_response_is_sanitized_and_retains_evidence(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    original_psql = host._psql

    def patched_psql(sql: str) -> tuple[int, str, str]:
        if "EXPLAIN (ANALYZE, FORMAT JSON)" in sql:
            return 0, '[{"Execution Time": 1e309}]', ""
        return original_psql(sql)

    host._psql = patched_psql
    deps, _ = _deps(runner, host)
    output = layout.root / "non-finite-timing.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 1
    artifact_text = output.read_text(encoding="utf-8")
    assert "1e309" not in artifact_text + captured.out + captured.err
    assert "Infinity" not in artifact_text + captured.out + captured.err
    assert "NaN" not in artifact_text + captured.out + captured.err
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(artifact_text)
    assert document["status"] == "failed"
    assert any("timing_parse_failed" in failure for failure in document["failures"])
    timings = document["run"]["timings"]
    assert timings["unavailable_samples"] == (
        runner.SMOKE_WARMUP_SAMPLES + runner.SMOKE_MEASURED_SAMPLES
    )
    assert timings["unavailable_labels"] == ["timing_parse_failed"]
    assert timings["samples_ms"] == []
    cleanup = document["run"]["cleanup"]
    assert cleanup["database"]["status"] == "dropped"
    assert cleanup["database"]["absent_verified"] is True
    assert cleanup["compose"]["status"] == "removed"
    assert cleanup["compose"]["absent"] == {
        "containers": True,
        "volumes": True,
        "networks": True,
    }
    assert cleanup["filesystem"]["scratch_removed"] is True
    assert cleanup["filesystem"]["secret_dir_removed"] is True
    storage = document["run"]["metrics"]["storage"]
    assert [sample["stage"] for sample in storage["disk_samples"]] == [
        "before_pull",
        "after_pull",
        "after_up",
        "after_seed",
        "end",
    ]


def test_compact_fallback_sanitizes_non_finite_timing_and_preserves_evidence(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "MAX_RESULT_ARTIFACT_BYTES", 6000)
    output = layout.root / "compact-non-finite-timing.json"
    detailed_cleanup = {
        "database": {"status": "dropped", "absent_verified": True},
        "compose": {
            "status": "removed",
            "absent": {"containers": True, "volumes": True, "networks": True},
        },
        "filesystem": {
            "scratch_removed": True,
            "secret_dir_removed": True,
            "preserved_for_cleanup_retry": False,
        },
        "failures": [],
        "passed": True,
    }
    storage = {
        "owned_scratch_accounting": "complete",
        "disk_samples": [{"stage": "end", "owned_scratch_bytes": 1}],
        "sample_count": 1,
    }
    document = {
        "schema_version": runner.SCHEMA_VERSION,
        "generated_at": "2026-12-20T00:00:00Z",
        "mode": "smoke",
        "status": "failed",
        "exit_code": 1,
        "capacity_claim": "none",
        "suitability": {"big": "x" * 100000},
        "cleanup": {"passed": True, "failures": []},
        "run": {
            "status": "failed",
            "failures": ["timing_parse_failed"],
            "cleanup": detailed_cleanup,
            "timings": {
                "samples_ms": [1.0, float("inf")],
                "unavailable_samples": 1,
            },
            "metrics": {"storage": storage},
        },
        "failures": ["timing_parse_failed"],
    }
    ok = runner._dump_result(output, document)
    assert ok is False
    assert output.stat().st_size <= 6000
    artifact_text = output.read_text(encoding="utf-8")
    assert "Infinity" not in artifact_text
    assert "NaN" not in artifact_text
    artifact = json.loads(artifact_text)
    assert artifact["truncated"] is True
    assert artifact["run"]["cleanup"] == detailed_cleanup
    assert artifact["run"]["metrics"]["storage"] == storage
    assert artifact["run"]["timings"]["samples_ms"] == [
        1.0,
        {"unavailable": "non_finite"},
    ]
    assert "timings" in artifact["run"]["truncated_fields"]


def test_first_stage_reused_namespace_collision_leaves_existing_files_untouched(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    manifest_name = _scenario_manifest(
        runner,
        layout,
        "import os\nfrom pathlib import Path\nPath(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text('{}', encoding='utf-8')\n",
    )
    run_root = layout.scratch / "123456-2"
    run_root.mkdir(parents=True)
    env_file = run_root / "qualification.env"
    env_file.write_text("PRE_EXISTING_ENV=1\n", encoding="utf-8")
    marker = run_root / "marker.txt"
    marker.write_text("keep", encoding="utf-8")
    secret_dir = layout.repo / "docker" / "secrets" / "qualification-123456-2"
    secret_dir.mkdir(parents=True)
    secret_marker = secret_dir / "redis_password"
    secret_marker.write_text("preexisting-password", encoding="utf-8")
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "namespace-collision.json"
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
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert document["exit_code"] == 1
    assert document["error_code"] == "filesystem_error"
    assert document["failures"] == ["filesystem_error"]
    assert document["cleanup"]["filesystem"]["owned_paths"] == []
    assert env_file.read_text(encoding="utf-8") == "PRE_EXISTING_ENV=1\n"
    assert marker.read_text(encoding="utf-8") == "keep"
    assert secret_marker.read_text(encoding="utf-8") == "preexisting-password"
    assert run_root.is_dir()
    assert secret_dir.is_dir()
    assert not any(
        "down" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )
    assert not any(call[:2] == ["docker", "ps"] for call in host.calls)


@pytest.mark.parametrize("mode", ["smoke", "first-stage"])
def test_fallback_cleanup_refuses_collision_namespace_without_touching_files(
    runner: types.ModuleType,
    layout: Layout,
    mode: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    manifest_name = (
        _scenario_manifest(runner, layout, "raise SystemExit(0)\n")
        if mode == "first-stage"
        else None
    )
    run_root = layout.scratch / "123456-2"
    run_root.mkdir(parents=True)
    env_file = run_root / "qualification.env"
    env_file.write_text("PRE_EXISTING_ENV=1\n", encoding="utf-8")
    marker = run_root / "pre-existing.txt"
    marker.write_text("keep", encoding="utf-8")
    secret_dir = layout.repo / "docker" / "secrets" / "qualification-123456-2"
    secret_dir.mkdir(parents=True)
    secret_marker = secret_dir / "redis_password"
    secret_marker.write_text("preexisting-password", encoding="utf-8")
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / f"{mode}-collision-run.json"
    args = ["run", *_common_args(layout, mode=mode)]
    if manifest_name is not None:
        args.extend(["--manifest", manifest_name])
    args.extend(["--output", str(output)])
    code = runner.main(args, deps=deps)
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    assert not (run_root / runner.OWNERSHIP_MARKER_NAME).exists()
    assert not (secret_dir / runner.OWNERSHIP_MARKER_NAME).exists()
    assert env_file.read_text(encoding="utf-8") == "PRE_EXISTING_ENV=1\n"
    assert marker.read_text(encoding="utf-8") == "keep"
    assert secret_marker.read_text(encoding="utf-8") == "preexisting-password"
    calls_before_cleanup = len(host.calls)
    cleanup_output = layout.root / f"{mode}-collision-cleanup.json"
    cleanup_code = runner.main(
        [
            "cleanup",
            "--repo-root",
            str(layout.repo),
            "--scratch-root",
            str(layout.scratch),
            "--run-key",
            "123456-2",
            "--output",
            str(cleanup_output),
        ],
        deps=deps,
    )
    captured_cleanup = capsys.readouterr()
    assert cleanup_code == 1
    assert "Traceback" not in captured_cleanup.out + captured_cleanup.err
    cleanup_document = json.loads(cleanup_output.read_text(encoding="utf-8"))
    assert cleanup_document["passed"] is False
    assert cleanup_document["ownership"] == "unowned"
    assert cleanup_document["down"] == "not_required"
    assert cleanup_document["failures"] == ["namespace_ownership_unowned"]
    assert host.calls[calls_before_cleanup:] == []
    assert env_file.read_text(encoding="utf-8") == "PRE_EXISTING_ENV=1\n"
    assert marker.read_text(encoding="utf-8") == "keep"
    assert secret_marker.read_text(encoding="utf-8") == "preexisting-password"
    assert run_root.is_dir()
    assert secret_dir.is_dir()


def test_cleanup_refuses_mismatched_ownership_marker_without_compose_down(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(
        runner, host, env=_hosted_env(layout.revision, GITHUB_RUN_ATTEMPT="2")
    )
    run_root = layout.scratch / "123456-2"
    run_root.mkdir(parents=True)
    run_root.joinpath("qualification.env").write_text(
        "QUALIFICATION_RUN_KEY=123456-2\n", encoding="utf-8"
    )
    secret_dir = layout.repo / "docker" / "secrets" / "qualification-123456-2"
    secret_dir.mkdir(parents=True)
    marker_document = runner._ownership_marker_document(
        run_key="123456-2",
        repo_root=layout.repo.resolve(),
        scratch_root=layout.scratch.resolve(),
        env=deps.env,
        invocation_token=_INVOCATION_TOKEN,
    )
    marker_text = json.dumps(marker_document, sort_keys=True) + "\n"
    for directory in (run_root, secret_dir):
        (directory / runner.OWNERSHIP_MARKER_NAME).write_text(
            marker_text, encoding="utf-8"
        )
    other_deps, _ = _deps(
        runner, host, env=_hosted_env(layout.revision, GITHUB_RUN_ATTEMPT="3")
    )
    output = layout.root / "cleanup-mismatch.json"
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
        deps=other_deps,
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["passed"] is False
    assert document["ownership"] == "mismatch"
    assert document["failures"] == ["namespace_ownership_mismatch"]
    assert document["down"] == "not_required"
    assert host.calls == []
    assert run_root.is_dir()
    assert secret_dir.is_dir()
    assert (run_root / runner.OWNERSHIP_MARKER_NAME).is_file()
    assert (secret_dir / runner.OWNERSHIP_MARKER_NAME).is_file()


def test_first_stage_context_write_denial_cleans_owned_paths_before_process(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    manifest_name = _scenario_manifest(
        runner,
        layout,
        "from pathlib import Path\nimport os\n"
        "Path(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text('{}', "
        "encoding='utf-8')\n",
    )
    first_cell = runner.APPROVED_FIRST_STAGE_CELLS[0]
    context_path = (layout.scratch / "123456-2" / first_cell / "context.json").resolve()
    original_write_text = Path.write_text

    def deny_context_write(self: Path, *args: Any, **kwargs: Any) -> int:
        if self.resolve() == context_path:
            raise PermissionError("simulated context.json write denial")
        return original_write_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", deny_context_write)
    host = FakeHost(layout)
    host.leftover = True
    deps, _ = _deps(runner, host)
    output = layout.root / "context-write-denial.json"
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
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert document["error_code"] == "filesystem_error"
    assert document["failures"] == ["filesystem_error"]
    assert document["cleanup"]["passed"] is True
    filesystem = document["cleanup"]["filesystem"]
    assert filesystem["owned_paths"] == ["run_dir", "staging_dir", "secret_dir"]
    assert filesystem["scratch_removed"] is True
    assert filesystem["secret_dir_removed"] is True
    assert filesystem["preserved_for_cleanup_retry"] is False
    run_root = layout.scratch / "123456-2"
    secret_dir = layout.repo / "docker" / "secrets" / "qualification-123456-2"
    assert not run_root.exists()
    assert not secret_dir.exists()
    assert not any(call[:1] == [sys.executable] for call in host.calls)
    assert not any(call[:2] == ["docker", "ps"] for call in host.calls)
    assert not any(
        "down" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )


def test_smoke_401_digit_execution_time_is_unavailable_and_retains_end_sample(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    original_psql = host._psql

    def patched_psql(sql: str) -> tuple[int, str, str]:
        if "EXPLAIN (ANALYZE, FORMAT JSON)" in sql:
            return 0, '[{"Execution Time": ' + "9" * 401 + "}]", ""
        return original_psql(sql)

    host._psql = patched_psql
    deps, _ = _deps(runner, host)
    output = layout.root / "huge-timing.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)], deps=deps
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert any("timing_parse_failed" in failure for failure in document["failures"])
    timings = document["run"]["timings"]
    assert timings["samples_ms"] == []
    assert timings["unavailable_samples"] == (
        runner.SMOKE_WARMUP_SAMPLES + runner.SMOKE_MEASURED_SAMPLES
    )
    storage = document["run"]["metrics"]["storage"]
    assert [sample["stage"] for sample in storage["disk_samples"]] == [
        "before_pull",
        "after_pull",
        "after_up",
        "after_seed",
        "end",
    ]
    assert document["run"]["cleanup"]["passed"] is True


def test_smoke_oversized_inspect_cpu_is_unavailable_and_retains_end_sample(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    original_inspect = host._inspect

    def patched_inspect(args: list[str]) -> tuple[int, str, str]:
        if args[-1].startswith("db"):
            return (
                0,
                json.dumps({
                    "nano_cpus": 10**400,
                    "memory": 1_073_741_824,
                    "cpu_quota": 0,
                    "cpu_period": 0,
                    "status": "running",
                }),
                "",
            )
        return original_inspect(args)

    host._inspect = patched_inspect
    deps, _ = _deps(runner, host)
    output = layout.root / "oversized-inspect-cpu.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)], deps=deps
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert "db_limits_unparseable" in document["failures"]
    observed = document["run"]["production_parity"]["observed_limits"]
    assert observed["db"] == {"unavailable": "db_limits_unparseable"}
    storage = document["run"]["metrics"]["storage"]
    assert storage["disk_samples"][-1]["stage"] == "end"
    assert document["run"]["cleanup"]["passed"] is True


def test_smoke_finite_overflowing_timing_drift_is_unavailable_without_compaction(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    original_psql = host._psql
    measured_values = [1e-308, 1e-308, 1e-308, 1e-308, 3_000_000, 3_000_000, 3_000_000]
    calls = {"count": 0}

    def patched_psql(sql: str) -> tuple[int, str, str]:
        if "EXPLAIN (ANALYZE, FORMAT JSON)" in sql:
            index = calls["count"]
            calls["count"] += 1
            if index < runner.SMOKE_WARMUP_SAMPLES:
                value = 1.0
            else:
                value = measured_values[index - runner.SMOKE_WARMUP_SAMPLES]
            return 0, json.dumps([{"Execution Time": value}]), ""
        return original_psql(sql)

    host._psql = patched_psql
    deps, _ = _deps(runner, host)
    output = layout.root / "overflow-timing-drift.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)], deps=deps
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    artifact_text = output.read_text(encoding="utf-8")
    assert "Infinity" not in artifact_text
    assert "NaN" not in artifact_text
    document = json.loads(artifact_text)
    assert document["status"] == "failed"
    assert document.get("truncated") is not True
    timings = document["run"]["timings"]
    assert timings["stats"] == {
        "count": 7,
        "unavailable": "timing_statistics_unavailable",
    }
    assert timings["unavailable_samples"] == 7
    assert timings["unavailable_labels"] == ["timing_statistics_unavailable"]
    assert len(timings["samples_ms"]) == 7
    assert document["run"]["metrics"]["storage"]["disk_samples"][-1]["stage"] == "end"
    assert document["run"]["cleanup"]["passed"] is True


def test_smoke_non_finite_database_size_is_typed_unavailable(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    original_psql = host._psql

    def patched_psql(sql: str) -> tuple[int, str, str]:
        if "pg_database_size" in sql:
            return 0, "NaN\n", ""
        return original_psql(sql)

    host._psql = patched_psql
    deps, _ = _deps(runner, host)
    output = layout.root / "non-finite-db-size.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)], deps=deps
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert "database_size_unparseable" in document["failures"]
    metrics = document["run"]["metrics"]
    assert metrics["database_size_bytes"] == {
        "unavailable": "database_size_unparseable"
    }
    assert metrics["storage"]["disk_samples"][-1]["stage"] == "end"
    assert document["run"]["cleanup"]["passed"] is True


def test_smoke_non_finite_queue_depth_continues_to_end_sample(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    original_redis = host._redis

    def patched_redis(command: str) -> tuple[int, str, str]:
        if "LLEN" in command:
            return 0, "Infinity\n", ""
        return original_redis(command)

    host._redis = patched_redis
    deps, _ = _deps(runner, host)
    output = layout.root / "non-finite-queue-depth.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)], deps=deps
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert "queue_depth_unparseable" in document["failures"]
    metrics = document["run"]["metrics"]
    assert metrics["queue_depth"] == {"unavailable": "queue_depth_unparseable"}
    assert metrics["storage"]["disk_samples"][-1]["stage"] == "end"
    assert document["run"]["cleanup"]["passed"] is True


def test_compact_writer_sanitizes_mixed_metric_keys_and_preserves_evidence(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "MAX_RESULT_ARTIFACT_BYTES", 6000)
    output = layout.root / "compact-mixed-keys.json"
    detailed_cleanup = {
        "database": {"status": "dropped", "absent_verified": True},
        "compose": {
            "status": "removed",
            "absent": {"containers": True, "volumes": True, "networks": True},
        },
        "filesystem": {
            "scratch_removed": True,
            "secret_dir_removed": True,
            "preserved_for_cleanup_retry": False,
        },
        "failures": [],
        "passed": True,
    }
    storage = {
        "owned_scratch_accounting": "complete",
        "disk_samples": [{"stage": "end", "owned_scratch_bytes": 1}],
        "sample_count": 1,
    }
    document = {
        "schema_version": runner.SCHEMA_VERSION,
        "generated_at": "2026-12-20T00:00:00Z",
        "mode": "smoke",
        "status": "failed",
        "exit_code": 1,
        "capacity_claim": "none",
        "suitability": {"big": "x" * 100000},
        "cleanup": {"passed": True, "failures": []},
        "run": {
            "status": "failed",
            "failures": [],
            "cleanup": detailed_cleanup,
            "metrics": {
                "storage": storage,
                7: "non-string metric key",
                "huge_field": "y" * 100000,
            },
        },
        "failures": [],
    }
    ok = runner._dump_result(output, document)
    assert ok is False
    artifact_text = output.read_text(encoding="utf-8")
    artifact = json.loads(artifact_text)
    assert artifact["truncated"] is True
    assert artifact["run"]["cleanup"] == detailed_cleanup
    assert artifact["run"]["metrics"]["storage"] == storage
    truncated = artifact["run"]["metrics"]["truncated_fields"]
    assert all(isinstance(item, str) for item in truncated)
    assert truncated == sorted(truncated)
    assert "huge_field" in truncated
    assert any(item.startswith("<int:") for item in truncated)


@pytest.mark.parametrize("mode", ["smoke", "first-stage"])
def test_second_invocation_with_different_token_refuses_cleanup(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
    mode: str,
) -> None:
    if mode == "first-stage":
        script = (
            "import json, os\n"
            "from pathlib import Path\n"
            "cell = os.environ['MKOBI_QUALIFICATION_CELL']\n"
            "Path(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text(\n"
            "    json.dumps({'schema_version': 'mkobi.qualification-cell/v1',\n"
            "                'cell': cell, 'status': 'passed'}), encoding='utf-8')\n"
        )
        manifest_name = _scenario_manifest(runner, layout, script)
    else:
        manifest_name = None
    first_host = FakeHost(layout)
    first_host.fail_compose_down = True
    first_deps, _ = _deps(runner, first_host)
    first_output = layout.root / f"{mode}-retained-run.json"
    first_args = ["run", *_common_args(layout, mode=mode)]
    if manifest_name is not None:
        first_args.extend(["--manifest", manifest_name])
    first_args.extend(["--output", str(first_output)])
    first_code = runner.main(first_args, deps=first_deps)
    capsys.readouterr()
    assert first_code == 1
    run_dir = layout.scratch / "123456-2"
    secret_dir = layout.repo / "docker" / "secrets" / "qualification-123456-2"
    assert run_dir.is_dir()
    assert secret_dir.is_dir()
    env_file = run_dir / "qualification.env"
    marker_run = run_dir / runner.OWNERSHIP_MARKER_NAME
    marker_secret = secret_dir / runner.OWNERSHIP_MARKER_NAME
    assert env_file.is_file()
    assert marker_run.is_file()
    assert marker_secret.is_file()
    marker_bytes = marker_run.read_bytes()
    marker_document = json.loads(marker_bytes.decode("utf-8"))
    assert marker_document["invocation_token"] == _INVOCATION_TOKEN

    second_host = FakeHost(layout)
    second_deps, _ = _deps(runner, second_host)
    second_output = layout.root / f"{mode}-second-collision.json"
    second_args = ["run", *_common_args(layout, mode=mode)]
    if manifest_name is not None:
        second_args.extend(["--manifest", manifest_name])
    second_args.extend(["--output", str(second_output)])
    second_code = runner.main(second_args, deps=second_deps)
    captured = capsys.readouterr()
    assert second_code == 1
    assert "Traceback" not in captured.out + captured.err
    assert _compose_provisioning_calls(second_host) == []
    assert not any(call[:1] == [sys.executable] for call in second_host.calls)
    assert marker_run.read_bytes() == marker_bytes
    assert marker_secret.is_file()
    assert env_file.is_file()

    calls_before_cleanup = len(second_host.calls)
    cleanup_output = layout.root / f"{mode}-second-cleanup.json"
    cleanup_code = runner.main(
        [
            "cleanup",
            "--repo-root",
            str(layout.repo),
            "--scratch-root",
            str(layout.scratch),
            "--run-key",
            "123456-2",
            "--invocation-token",
            _OTHER_INVOCATION_TOKEN,
            "--output",
            str(cleanup_output),
        ],
        deps=second_deps,
    )
    captured_cleanup = capsys.readouterr()
    assert cleanup_code == 1
    assert "Traceback" not in captured_cleanup.out + captured_cleanup.err
    cleanup_document = json.loads(cleanup_output.read_text(encoding="utf-8"))
    assert cleanup_document["passed"] is False
    assert cleanup_document["ownership"] == "mismatch"
    assert cleanup_document["failures"] == ["namespace_ownership_mismatch"]
    assert cleanup_document["down"] == "not_required"
    assert second_host.calls[calls_before_cleanup:] == []
    assert marker_run.read_bytes() == marker_bytes
    assert marker_secret.is_file()
    assert env_file.is_file()
    assert run_dir.is_dir()
    assert secret_dir.is_dir()


@pytest.mark.parametrize("race_target", ["run_dir", "secret_dir"])
def test_smoke_mkdir_race_leaves_competing_namespace_untouched(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    race_target: str,
) -> None:
    run_root = (layout.scratch / "123456-2").resolve()
    secret_dir = (
        layout.repo / "docker" / "secrets" / "qualification-123456-2"
    ).resolve()
    original_mkdir = Path.mkdir
    injected = {"done": False}

    def racing_mkdir(self: Path, *args: Any, **kwargs: Any) -> None:
        target = self.resolve()
        if not injected["done"] and race_target == "run_dir" and target == run_root:
            injected["done"] = True
            original_mkdir(run_root, parents=True, exist_ok=True)
            (run_root / "competing.txt").write_text("keep", encoding="utf-8")
            original_mkdir(secret_dir, parents=True, exist_ok=True)
            (secret_dir / "competing-secret.txt").write_text(
                "keep-secret", encoding="utf-8"
            )
        elif (
            not injected["done"]
            and race_target == "secret_dir"
            and target == secret_dir
        ):
            injected["done"] = True
            original_mkdir(secret_dir, parents=True, exist_ok=True)
            (secret_dir / "competing-secret.txt").write_text(
                "keep-secret", encoding="utf-8"
            )
        return original_mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", racing_mkdir)
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / f"mkdir-race-{race_target}.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert injected["done"] is True
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert document["run"]["status"] == "failed"
    assert not any(
        "run_unexpected_error:ValueError" in failure
        for failure in document["run"]["failures"]
    )
    assert _compose_provisioning_calls(host) == []
    assert not any(call[:1] == [sys.executable] for call in host.calls)
    filesystem = document["run"]["cleanup"]["filesystem"]
    if race_target == "run_dir":
        assert (run_root / "competing.txt").read_text(encoding="utf-8") == "keep"
        assert (secret_dir / "competing-secret.txt").read_text(encoding="utf-8") == (
            "keep-secret"
        )
        assert filesystem["owned_paths"] == []
        assert not (run_root / runner.OWNERSHIP_MARKER_NAME).exists()
        assert not (secret_dir / runner.OWNERSHIP_MARKER_NAME).exists()
    else:
        assert not run_root.exists()
        assert (secret_dir / "competing-secret.txt").read_text(encoding="utf-8") == (
            "keep-secret"
        )
        assert filesystem["owned_paths"] == ["run_dir", "staging_dir"]
        assert filesystem["preserved_for_cleanup_retry"] is False
        assert filesystem["scratch_removed"] is True


def test_smoke_removal_failure_keeps_marker_and_retry_cleans(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "scratch-removal-failure.json"
    run_dir = (layout.scratch / "123456-2").resolve()
    env_target = (run_dir / "qualification.env").resolve()
    secret_dir = layout.repo / "docker" / "secrets" / "qualification-123456-2"
    original_unlink = os.unlink
    failed = {"done": False}

    def flaky_unlink(path: Any, *args: Any, **kwargs: Any) -> Any:
        target = Path(path)
        try:
            resolved = target.resolve()
        except OSError:
            resolved = target
        if resolved == env_target and not failed["done"]:
            failed["done"] = True
            raise OSError("simulated scratch removal failure")
        return original_unlink(path, *args, **kwargs)

    original_write_bytes = Path.write_bytes

    def deny_marker_recreation(
        self: Path, data: bytes, *args: Any, **kwargs: Any
    ) -> int:
        if self.name == runner.OWNERSHIP_MARKER_NAME:
            raise PermissionError("simulated marker recreation denial")
        return original_write_bytes(self, data, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", flaky_unlink)
    monkeypatch.setattr(Path, "write_bytes", deny_marker_recreation)
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert failed["done"] is True
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert "filesystem_cleanup_unproved" in document["cleanup"]["failures"]
    filesystem = document["run"]["cleanup"]["filesystem"]
    assert filesystem["preserved_for_cleanup_retry"] is True
    assert filesystem["ownership_marker_present"] is True
    assert (run_dir / "qualification.env").is_file()
    marker = run_dir / runner.OWNERSHIP_MARKER_NAME
    assert marker.is_file()
    assert json.loads(marker.read_text(encoding="utf-8"))["invocation_token"] == (
        _INVOCATION_TOKEN
    )
    assert not secret_dir.exists()

    retry_output = layout.root / "scratch-removal-retry.json"
    retry = runner.main(
        [
            "cleanup",
            "--repo-root",
            str(layout.repo),
            "--scratch-root",
            str(layout.scratch),
            "--run-key",
            "123456-2",
            "--output",
            str(retry_output),
        ],
        deps=deps,
    )
    assert retry == 0
    retry_document = json.loads(retry_output.read_text(encoding="utf-8"))
    assert retry_document["ownership"] == "owned"
    assert retry_document["passed"] is True
    assert not run_dir.exists()
    assert not secret_dir.exists()


def test_first_stage_clock_failure_before_spawn_uses_local_cleanup(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    manifest_name = _scenario_manifest(
        runner,
        layout,
        "from pathlib import Path\nimport os\n"
        "Path(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text('{}', "
        "encoding='utf-8')\n",
    )
    host = FakeHost(layout)
    host.leftover = True
    deps, _ = _deps(runner, host)
    real_monotonic = deps.monotonic
    calls = {"count": 0}

    def flaky_monotonic() -> float:
        calls["count"] += 1
        if calls["count"] == 3:
            raise OSError("simulated clock read failure")
        return real_monotonic()

    deps.monotonic = flaky_monotonic
    output = layout.root / "clock-failure.json"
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
    captured = capsys.readouterr()
    assert calls["count"] == 3
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert document["error_code"] == "filesystem_error"
    assert document["failures"] == ["filesystem_error"]
    assert document["cleanup"]["passed"] is True
    filesystem = document["cleanup"]["filesystem"]
    assert filesystem["owned_paths"] == ["run_dir", "staging_dir", "secret_dir"]
    assert filesystem["scratch_removed"] is True
    assert filesystem["secret_dir_removed"] is True
    assert not (layout.scratch / "123456-2").exists()
    assert not (layout.repo / "docker" / "secrets" / "qualification-123456-2").exists()
    assert not any(call[:1] == [sys.executable] for call in host.calls)
    assert not any(call[:2] == ["docker", "ps"] for call in host.calls)
    assert not any(
        "down" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )


def test_smoke_5000_digit_postgres_setting_is_typed_and_not_unexpected(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    original_psql = host._psql

    def patched_psql(sql: str) -> tuple[int, str, str]:
        if "current_setting('server_version_num')" in sql:
            return 0, "9" * 5000 + "|100|3\n", ""
        return original_psql(sql)

    host._psql = patched_psql
    deps, _ = _deps(runner, host)
    output = layout.root / "huge-postgres-setting.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert "postgres_settings_out_of_range" in document["failures"]
    assert not any(
        failure.startswith("run_unexpected_error") for failure in document["failures"]
    )
    assert document["run"]["cleanup"]["passed"] is True


def test_smoke_infinite_disk_counter_retains_failing_sample_and_cleans(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    probe = DiskProbe(free=10 * _GIB)
    deps, _ = _deps(runner, host, disk_probe=probe)

    def set_infinite() -> None:
        probe.free = float("inf")

    host.after_pull = set_infinite
    output = layout.root / "infinite-disk-counter.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert "disk_probe_unavailable_scratch_at_after_pull" in document["failures"]
    assert not any(
        failure.startswith("run_unexpected_error") for failure in document["failures"]
    )
    storage = document["run"]["metrics"]["storage"]
    assert [sample["stage"] for sample in storage["disk_samples"]] == [
        "before_pull",
        "after_pull",
    ]
    after_pull = storage["disk_samples"][1]
    assert after_pull["scratch"]["available"] is False
    assert after_pull["scratch"]["reason"] == "disk_usage_non_finite"
    assert document["cleanup"]["passed"] is True
    assert document["run"]["cleanup"]["passed"] is True


def test_smoke_fractional_inspect_limits_are_rejected_not_truncated(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    original_inspect = host._inspect

    def patched_inspect(args: list[str]) -> tuple[int, str, str]:
        if args[-1].startswith("db"):
            return (
                0,
                json.dumps({
                    "nano_cpus": 1_000_000_000.5,
                    "memory": 1_073_741_824.5,
                    "cpu_quota": 0,
                    "cpu_period": 0,
                    "status": "running",
                }),
                "",
            )
        return original_inspect(args)

    host._inspect = patched_inspect
    deps, _ = _deps(runner, host)
    output = layout.root / "fractional-inspect.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert "db_limits_unparseable" in document["failures"]
    observed = document["run"]["production_parity"]["observed_limits"]
    assert observed["db"] == {"unavailable": "db_limits_unparseable"}
    assert document["run"]["cleanup"]["passed"] is True


@pytest.mark.parametrize("stats_line", ["-1.0MiB / 1GiB\n", "-1e-320B / 1GiB\n"])
def test_smoke_negative_resident_memory_is_unavailable_and_fails(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
    stats_line: str,
) -> None:
    class NegativeStatsHost(FakeHost):
        def __call__(
            self,
            argv: Sequence[str],
            cwd: Path | None,
            env: Mapping[str, str] | None,
            timeout: float | None,
        ) -> tuple[int, str, str]:
            if list(argv)[:2] == ["docker", "stats"]:
                return 0, stats_line, ""
            return super().__call__(argv, cwd, env, timeout)

    host = NegativeStatsHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / "negative-resident-memory.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert "db_memory_unparseable" in document["failures"]
    assert "redis_memory_unparseable" in document["failures"]
    resident = document["run"]["metrics"]["resident_memory_mib"]
    assert resident["db"] == {"unavailable": "db_memory_unparseable"}
    assert resident["redis"] == {"unavailable": "redis_memory_unparseable"}
    assert "mib" not in resident["db"]
    assert "mib" not in resident["redis"]
    storage = document["run"]["metrics"]["storage"]
    assert storage["disk_samples"][-1]["stage"] == "end"
    assert document["run"]["cleanup"]["passed"] is True


@pytest.mark.parametrize("mode", ["smoke", "first-stage"])
def test_staging_mkdir_race_preserves_competing_staging_both_modes(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: str,
) -> None:
    manifest_name = (
        _scenario_manifest(runner, layout, "raise SystemExit(0)\n")
        if mode == "first-stage"
        else None
    )
    run_root = (layout.scratch / "123456-2").resolve()
    staging_dir = (run_root / "staging").resolve()
    sentinel = staging_dir / "competing.txt"
    original_mkdir = Path.mkdir
    injected = {"done": False}

    def racing_mkdir(self: Path, *args: Any, **kwargs: Any) -> None:
        target = self.resolve()
        if not injected["done"] and target == staging_dir:
            injected["done"] = True
            original_mkdir(staging_dir, parents=True, exist_ok=True)
            sentinel.write_text("keep-staging", encoding="utf-8")
        return original_mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", racing_mkdir)
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    output = layout.root / f"staging-race-{mode}.json"
    args = ["run", *_common_args(layout, mode=mode)]
    if manifest_name is not None:
        args.extend(["--manifest", manifest_name])
    args.extend(["--output", str(output)])
    code = runner.main(args, deps=deps)
    captured = capsys.readouterr()
    assert injected["done"] is True
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    cleanup_result = (
        document["run"]["cleanup"] if mode == "smoke" else document["cleanup"]
    )
    assert cleanup_result["passed"] is False
    assert "run_dir_unowned_child_conflict" in cleanup_result["failures"]
    filesystem = cleanup_result["filesystem"]
    assert filesystem["owned_paths"] == ["run_dir"]
    assert "run_dir" in filesystem["kept_paths"]
    assert "staging_dir" in filesystem["kept_paths"]
    assert filesystem["ownership_conflicts"] == ["staging_dir_not_owned"]
    assert filesystem["ownership_marker_present"] is True
    assert filesystem["preserved_for_cleanup_retry"] is False
    assert sentinel.read_text(encoding="utf-8") == "keep-staging"
    assert run_root.is_dir()
    assert _compose_provisioning_calls(host) == []
    assert not any(call[:1] == [sys.executable] for call in host.calls)


def test_cleanup_rechecks_secret_ownership_created_during_teardown(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    run_root = (layout.scratch / "123456-2").resolve()
    run_root.mkdir(parents=True)
    env_file = run_root / "qualification.env"
    env_file.write_text("QUALIFICATION_RUN_KEY=123456-2\n", encoding="utf-8")
    secret_dir = (
        layout.repo / "docker" / "secrets" / "qualification-123456-2"
    ).resolve()
    run_marker = runner._ownership_marker_document(
        run_key="123456-2",
        repo_root=layout.repo.resolve(),
        scratch_root=layout.scratch.resolve(),
        env=deps.env,
        invocation_token=_INVOCATION_TOKEN,
    )
    (run_root / runner.OWNERSHIP_MARKER_NAME).write_text(
        json.dumps(run_marker), encoding="utf-8"
    )
    original_compose = host._compose
    injected = {"done": False}

    def racing_compose(args: list[str]) -> tuple[int, str, str]:
        result = original_compose(args)
        if "down" in args and not injected["done"]:
            injected["done"] = True
            secret_dir.mkdir(parents=True, exist_ok=True)
            (secret_dir / "sentinel.txt").write_text("keep-secret", encoding="utf-8")
            competing_marker = runner._ownership_marker_document(
                run_key="123456-2",
                repo_root=layout.repo.resolve(),
                scratch_root=layout.scratch.resolve(),
                env=deps.env,
                invocation_token=_OTHER_INVOCATION_TOKEN,
            )
            (secret_dir / runner.OWNERSHIP_MARKER_NAME).write_text(
                json.dumps(competing_marker), encoding="utf-8"
            )
        return result

    host._compose = racing_compose
    output = layout.root / "cleanup-racing-secret.json"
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
    captured = capsys.readouterr()
    assert injected["done"] is True
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    summary = json.loads(captured.out.strip().splitlines()[-1])
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["passed"] is False
    assert document["ownership"] == "mismatch"
    assert summary["ownership"] == document["ownership"]
    assert summary["status"] == "failed"
    filesystem = document["filesystem"]
    assert filesystem["scratch_removed"] is True
    assert filesystem["secret_dir_removed"] is False
    assert filesystem["kept_paths"] == ["secret_dir"]
    assert filesystem["ownership_checks"] == {
        "scratch": "owned",
        "secret_dir": "mismatch",
    }
    assert filesystem["ownership_marker_present"] is True
    assert filesystem["preserved_for_cleanup_retry"] is False
    assert "mkobi-qual-123456-2:secret_dir_mismatch_preserved" in document["failures"]
    assert not run_root.exists()
    assert (secret_dir / "sentinel.txt").read_text(encoding="utf-8") == "keep-secret"
    assert (secret_dir / runner.OWNERSHIP_MARKER_NAME).is_file()


def test_owned_cleanup_unlinks_marker_last_and_is_idempotent(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    run_root = (layout.scratch / "123456-2").resolve()
    secret_dir = (
        layout.repo / "docker" / "secrets" / "qualification-123456-2"
    ).resolve()
    run_root.mkdir(parents=True)
    secret_dir.mkdir(parents=True)
    env_file = run_root / "qualification.env"
    env_file.write_text("QUALIFICATION_RUN_KEY=123456-2\n", encoding="utf-8")
    redis_conf = secret_dir / "redis.conf"
    redis_conf.write_text("dir /data\n", encoding="utf-8")
    for directory in (run_root, secret_dir):
        marker = runner._ownership_marker_document(
            run_key="123456-2",
            repo_root=layout.repo.resolve(),
            scratch_root=layout.scratch.resolve(),
            env=deps.env,
            invocation_token=_INVOCATION_TOKEN,
        )
        (directory / runner.OWNERSHIP_MARKER_NAME).write_text(
            json.dumps(marker), encoding="utf-8"
        )
    original_unlink = os.unlink
    unlinked: list[Path] = []

    def recording_unlink(path: Any, *args: Any, **kwargs: Any) -> Any:
        candidate = Path(path)
        if run_root in candidate.parents or candidate == run_root:
            unlinked.append(candidate.resolve())
        elif secret_dir in candidate.parents or candidate == secret_dir:
            unlinked.append(candidate.resolve())
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", recording_unlink)
    output = layout.root / "cleanup-order.json"
    args = [
        "cleanup",
        "--repo-root",
        str(layout.repo),
        "--scratch-root",
        str(layout.scratch),
        "--run-key",
        "123456-2",
        "--output",
        str(output),
    ]
    code = runner.main(args, deps=deps)
    capsys.readouterr()
    assert code == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["passed"] is True
    assert document["ownership"] == "owned"
    run_marker = run_root / runner.OWNERSHIP_MARKER_NAME
    secret_marker = secret_dir / runner.OWNERSHIP_MARKER_NAME
    assert env_file.resolve() in unlinked
    assert run_marker.resolve() in unlinked
    assert redis_conf.resolve() in unlinked
    assert secret_marker.resolve() in unlinked
    assert unlinked.index(run_marker.resolve()) > unlinked.index(env_file.resolve())
    assert unlinked.index(secret_marker.resolve()) > unlinked.index(
        redis_conf.resolve()
    )
    second_output = layout.root / "cleanup-order-second.json"
    second_code = runner.main(
        [
            "cleanup",
            "--repo-root",
            str(layout.repo),
            "--scratch-root",
            str(layout.scratch),
            "--run-key",
            "123456-2",
            "--output",
            str(second_output),
        ],
        deps=deps,
    )
    capsys.readouterr()
    assert second_code == 0
    second_document = json.loads(second_output.read_text(encoding="utf-8"))
    assert second_document["passed"] is True
    assert second_document["ownership"] == "no_namespace"


def test_first_stage_launch_file_not_found_uses_local_cleanup(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    host.leftover = True
    deps, _ = _deps(runner, host)
    original_process = deps.process_runner

    def launch_failing_process(
        argv: Sequence[str],
        cwd: Path | None,
        env: Mapping[str, str] | None,
        timeout: float | None,
    ) -> tuple[int, str, str]:
        if argv and argv[0] == sys.executable:
            raise FileNotFoundError("simulated missing scenario executable")
        return original_process(argv, cwd, env, timeout)

    deps.process_runner = launch_failing_process
    manifest_name = _scenario_manifest(runner, layout, "raise SystemExit(0)\n")
    output = layout.root / "launch-file-not-found.json"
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
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert len(document["cells"]) == 5
    for cell in document["cells"]:
        assert cell["status"] == "failed"
        assert "scenario_unavailable:FileNotFoundError" in cell["failures"]
        assert cell["cleanup"]["passed"] is True
        assert cell["cleanup"]["checks"] == {"not_required": True}
    assert document["cleanup"]["passed"] is True
    filesystem = document["cleanup"]["filesystem"]
    assert filesystem["owned_paths"] == ["run_dir", "staging_dir", "secret_dir"]
    assert filesystem["scratch_removed"] is True
    assert filesystem["secret_dir_removed"] is True
    assert filesystem["preserved_for_cleanup_retry"] is False
    assert not (layout.scratch / "123456-2").exists()
    assert not (layout.repo / "docker" / "secrets" / "qualification-123456-2").exists()
    assert not any(call[:1] == [sys.executable] for call in host.calls)
    assert not any(call[:2] == ["docker", "ps"] for call in host.calls)
    assert not any(call[:4] == ["docker", "volume", "ls", "-q"] for call in host.calls)
    assert not any(call[:4] == ["docker", "network", "ls", "-q"] for call in host.calls)
    assert not any(
        "down" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )


def test_first_stage_ambiguous_launch_os_error_retains_docker_cleanup(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    host.leftover = True
    deps, _ = _deps(runner, host)
    original_process = deps.process_runner

    def ambiguous_process(
        argv: Sequence[str],
        cwd: Path | None,
        env: Mapping[str, str] | None,
        timeout: float | None,
    ) -> tuple[int, str, str]:
        if argv and argv[0] == sys.executable:
            raise OSError("simulated ambiguous post-spawn failure")
        return original_process(argv, cwd, env, timeout)

    deps.process_runner = ambiguous_process
    manifest_name = _scenario_manifest(runner, layout, "raise SystemExit(0)\n")
    output = layout.root / "launch-ambiguous-os-error.json"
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
    capsys.readouterr()
    assert code == 1
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert document["cleanup"]["passed"] is False
    assert document["cleanup"]["filesystem"]["preserved_for_cleanup_retry"] is True
    assert any(
        "down" in call for call in host.calls if call[:2] == ["docker", "compose"]
    )
    assert (layout.scratch / "123456-2").is_dir()
    assert (layout.repo / "docker" / "secrets" / "qualification-123456-2").is_dir()


def test_smoke_huge_finite_timing_samples_are_out_of_range_and_fail(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    original_psql = host._psql

    def patched_psql(sql: str) -> tuple[int, str, str]:
        if "EXPLAIN (ANALYZE, FORMAT JSON)" in sql:
            return 0, json.dumps([{"Execution Time": 1e308}]), ""
        return original_psql(sql)

    host._psql = patched_psql
    deps, _ = _deps(runner, host)
    output = layout.root / "out-of-range-timing.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert "timing_sample_out_of_range" in document["failures"]
    timings = document["run"]["timings"]
    assert timings["samples_ms"] == []
    assert timings["unavailable_samples"] == (
        runner.SMOKE_WARMUP_SAMPLES + runner.SMOKE_MEASURED_SAMPLES
    )
    assert timings["unavailable_labels"] == ["timing_sample_out_of_range"]
    assert timings["stats"] == {"count": 0}
    assert document["run"]["metrics"]["storage"]["disk_samples"][-1]["stage"] == "end"
    assert document["run"]["cleanup"]["passed"] is True


def test_smoke_inconsistent_disk_counters_are_unavailable_and_retain_sample(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    state = {"inconsistent": False}

    def disk_usage(_target: Path) -> Any:
        if state["inconsistent"]:
            return _DiskUsage(total=_GIB, used=0, free=10 * _GIB)
        return _DiskUsage(total=32 * _GIB, used=22 * _GIB, free=10 * _GIB)

    deps.disk_usage = disk_usage
    host.after_pull = lambda: state.update(inconsistent=True)
    output = layout.root / "inconsistent-disk-counters.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert "disk_probe_unavailable_scratch_at_after_pull" in document["failures"]
    storage = document["run"]["metrics"]["storage"]
    assert [sample["stage"] for sample in storage["disk_samples"]] == [
        "before_pull",
        "after_pull",
    ]
    after_pull = storage["disk_samples"][1]
    assert after_pull["scratch"]["available"] is False
    assert after_pull["scratch"]["reason"] == "disk_usage_free_exceeds_total"
    assert document["cleanup"]["passed"] is True


def test_explicit_invocation_token_whitespace_raw_bound_not_bypassed(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    for index, token in enumerate((" " * 1025, "   ", "\t" * 1025)):
        output = layout.root / f"token-whitespace-{index}.json"
        code = runner.main(
            [
                "run",
                *_common_args(layout, token=token),
                "--output",
                str(output),
            ],
            deps=deps,
        )
        captured = capsys.readouterr()
        assert code == 3
        assert "Traceback" not in captured.out + captured.err
        document = json.loads(output.read_text(encoding="utf-8"))
        assert document["status"] == "invalid"
        assert _compose_provisioning_calls(host) == []
        assert not any(call[:1] == [sys.executable] for call in host.calls)
    with pytest.raises(runner.UsageError):
        runner._resolve_invocation_token(
            " " * 1025, {"QUALIFICATION_INVOCATION_TOKEN": _INVOCATION_TOKEN}
        )


def test_smoke_cleanup_preserves_secret_replaced_during_teardown(
    runner: types.ModuleType,
    layout: Layout,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    secret_dir = (
        layout.repo / "docker" / "secrets" / "qualification-123456-2"
    ).resolve()
    original_compose = host._compose
    injected = {"done": False}

    def racing_compose(args: list[str]) -> tuple[int, str, str]:
        result = original_compose(args)
        if "down" in args and not injected["done"]:
            injected["done"] = True
            shutil.rmtree(secret_dir)
            secret_dir.mkdir(parents=True, exist_ok=True)
            (secret_dir / "competitor.txt").write_text("keep", encoding="utf-8")
            competitor_marker = runner._ownership_marker_document(
                run_key="123456-2",
                repo_root=layout.repo.resolve(),
                scratch_root=layout.scratch.resolve(),
                env=deps.env,
                invocation_token=_OTHER_INVOCATION_TOKEN,
            )
            (secret_dir / runner.OWNERSHIP_MARKER_NAME).write_text(
                json.dumps(competitor_marker), encoding="utf-8"
            )
        return result

    host._compose = racing_compose
    output = layout.root / "smoke-secret-replaced.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert injected["done"] is True
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    assert document["run"]["status"] == "failed"
    cleanup = document["run"]["cleanup"]
    assert cleanup["passed"] is False
    assert "secret_dir_mismatch_preserved" in cleanup["failures"]
    assert "filesystem_cleanup_unproved" in cleanup["failures"]
    filesystem = cleanup["filesystem"]
    assert filesystem["scratch_removed"] is True
    assert filesystem["secret_dir_removed"] is False
    assert filesystem["kept_paths"] == ["secret_dir"]
    assert filesystem["ownership_checks"]["secret_dir"] == "mismatch"
    assert filesystem["ownership_conflicts"] == ["secret_dir_mismatch"]
    assert filesystem["ownership_marker_present"] is True
    assert filesystem["preserved_for_cleanup_retry"] is False
    assert not (layout.scratch / "123456-2").exists()
    assert (secret_dir / "competitor.txt").read_text(encoding="utf-8") == "keep"
    assert (secret_dir / runner.OWNERSHIP_MARKER_NAME).is_file()


@pytest.mark.parametrize("mode", ["smoke", "first-stage"])
@pytest.mark.parametrize("replaced", ["run_dir", "staging_dir", "secret_dir"])
def test_partial_setup_cleanup_preserves_replaced_owned_path(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: str,
    replaced: str,
) -> None:
    manifest_name = (
        _scenario_manifest(runner, layout, "raise SystemExit(0)\n")
        if mode == "first-stage"
        else None
    )
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    run_root = (layout.scratch / "123456-2").resolve()
    staging_dir = (run_root / "staging").resolve()
    secret_dir = (
        layout.repo / "docker" / "secrets" / "qualification-123456-2"
    ).resolve()
    redis_conf = (secret_dir / "redis.conf").resolve()
    original_write_text = Path.write_text
    injected = {"done": False}

    def replace_owned_path() -> Path:
        target = {
            "run_dir": run_root,
            "staging_dir": staging_dir,
            "secret_dir": secret_dir,
        }[replaced]
        shutil.rmtree(target)
        target.mkdir(parents=True, exist_ok=True)
        (target / "competitor.txt").write_text("keep-competitor", encoding="utf-8")
        marker_document = runner._ownership_marker_document(
            run_key="123456-2",
            repo_root=layout.repo.resolve(),
            scratch_root=layout.scratch.resolve(),
            env=deps.env,
            invocation_token=_OTHER_INVOCATION_TOKEN,
        )
        (target / runner.OWNERSHIP_MARKER_NAME).write_text(
            json.dumps(marker_document), encoding="utf-8"
        )
        return target

    def intercept_write_text(self: Path, *args: Any, **kwargs: Any) -> int:
        if self.resolve() == redis_conf:
            if not injected["done"]:
                injected["done"] = True
                replace_owned_path()
            raise PermissionError("simulated redis.conf write denial")
        return original_write_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", intercept_write_text)
    output = layout.root / f"partial-replaced-{mode}-{replaced}.json"
    args = ["run", *_common_args(layout, mode=mode)]
    if manifest_name is not None:
        args.extend(["--manifest", manifest_name])
    args.extend(["--output", str(output)])
    code = runner.main(args, deps=deps)
    captured = capsys.readouterr()
    assert injected["done"] is True
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    cleanup = document["run"]["cleanup"] if mode == "smoke" else document["cleanup"]
    assert cleanup["passed"] is False
    assert f"{replaced}_mismatch_preserved" in cleanup["failures"]
    filesystem = cleanup["filesystem"]
    assert replaced in filesystem["kept_paths"]
    assert f"{replaced}_mismatch" in filesystem["ownership_conflicts"]
    assert filesystem["preserved_for_cleanup_retry"] is False
    target = {
        "run_dir": run_root,
        "staging_dir": staging_dir,
        "secret_dir": secret_dir,
    }[replaced]
    assert (target / "competitor.txt").read_text(encoding="utf-8") == (
        "keep-competitor"
    )
    assert (target / runner.OWNERSHIP_MARKER_NAME).is_file()
    assert _compose_provisioning_calls(host) == []
    assert not any(call[:1] == [sys.executable] for call in host.calls)


@pytest.mark.parametrize("mode", ["smoke", "first-stage"])
def test_owned_staging_removal_failure_is_retryable_not_conflict(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: str,
) -> None:
    """
    Owned staging removal failures must stay retryable with truthful proof.
    """
    manifest_name = (
        _scenario_manifest(runner, layout, "raise SystemExit(0)\n")
        if mode == "first-stage"
        else None
    )
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    staging_dir = (layout.scratch / "123456-2" / "staging").resolve()
    staging_marker = (staging_dir / runner.OWNERSHIP_MARKER_NAME).resolve()
    secret_dir = layout.repo / "docker" / "secrets" / "qualification-123456-2"
    redis_conf = (Path(secret_dir) / "redis.conf").resolve()
    original_write_text = Path.write_text
    deny = {"active": False}

    if mode == "first-stage":

        def deny_redis_write(self: Path, *args: Any, **kwargs: Any) -> int:
            if self.resolve() == redis_conf and not deny["active"]:
                deny["active"] = True
                raise PermissionError("simulated redis.conf write denial")
            return original_write_text(self, *args, **kwargs)

        monkeypatch.setattr(Path, "write_text", deny_redis_write)
    else:
        # Trigger a smoke partial-setup failure after markers are written.
        def deny_redis_write_smoke(self: Path, *args: Any, **kwargs: Any) -> int:
            if self.resolve() == redis_conf and not deny["active"]:
                deny["active"] = True
                raise PermissionError("simulated redis.conf write denial")
            return original_write_text(self, *args, **kwargs)

        monkeypatch.setattr(Path, "write_text", deny_redis_write_smoke)

    original_unlink = os.unlink
    failed = {"done": False}

    def flaky_unlink(path: Any, *args: Any, **kwargs: Any) -> Any:
        target = Path(path)
        try:
            resolved = target.resolve()
        except OSError:
            resolved = target
        if resolved == staging_marker and not failed["done"]:
            failed["done"] = True
            raise OSError("simulated staged marker unlink failure")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", flaky_unlink)
    output = layout.root / f"owned-staging-failure-{mode}.json"
    args = ["run", *_common_args(layout, mode=mode)]
    if manifest_name is not None:
        args.extend(["--manifest", manifest_name])
    args.extend(["--output", str(output)])
    code = runner.main(args, deps=deps)
    captured = capsys.readouterr()
    assert failed["done"] is True
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    cleanup = document["run"]["cleanup"] if mode == "smoke" else document["cleanup"]
    assert cleanup["passed"] is False
    assert "staging_dir_removal_unproved" in cleanup["failures"]
    assert "run_dir_child_removal_unproved" in cleanup["failures"]
    filesystem = cleanup["filesystem"]
    assert filesystem["preserved_for_cleanup_retry"] is True
    assert filesystem["ownership_conflicts"] == []
    assert filesystem["ownership_marker_present"] is True
    assert "ownership marker retained" in filesystem["reason"]
    assert (staging_dir / runner.OWNERSHIP_MARKER_NAME).is_file()
    assert (layout.scratch / "123456-2" / runner.OWNERSHIP_MARKER_NAME).is_file()
    assert staging_dir.is_dir()
    assert not Path(secret_dir).exists()

    retry_output = layout.root / f"owned-staging-failure-retry-{mode}.json"
    retry = runner.main(
        [
            "cleanup",
            "--repo-root",
            str(layout.repo),
            "--scratch-root",
            str(layout.scratch),
            "--run-key",
            "123456-2",
            "--output",
            str(retry_output),
        ],
        deps=deps,
    )
    capsys.readouterr()
    assert retry == 0
    retry_document = json.loads(retry_output.read_text(encoding="utf-8"))
    assert retry_document["passed"] is True
    assert not (layout.scratch / "123456-2").exists()
    assert not Path(secret_dir).exists()


def test_fallback_cleanup_owned_staging_removal_failure_is_retryable(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    run_root = (layout.scratch / "123456-2").resolve()
    staging_dir = (run_root / "staging").resolve()
    secret_dir = (
        layout.repo / "docker" / "secrets" / "qualification-123456-2"
    ).resolve()
    run_root.mkdir(parents=True)
    staging_dir.mkdir(parents=True)
    secret_dir.mkdir(parents=True)
    (run_root / "qualification.env").write_text(
        "QUALIFICATION_RUN_KEY=123456-2\n", encoding="utf-8"
    )
    (secret_dir / "redis.conf").write_text("dir /data\n", encoding="utf-8")
    marker_document = runner._ownership_marker_document(
        run_key="123456-2",
        repo_root=layout.repo.resolve(),
        scratch_root=layout.scratch.resolve(),
        env=deps.env,
        invocation_token=_INVOCATION_TOKEN,
    )
    marker_text = json.dumps(marker_document, sort_keys=True) + "\n"
    for directory in (run_root, staging_dir, secret_dir):
        (directory / runner.OWNERSHIP_MARKER_NAME).write_text(
            marker_text, encoding="utf-8"
        )
    staging_marker = (staging_dir / runner.OWNERSHIP_MARKER_NAME).resolve()
    original_unlink = os.unlink
    failed = {"done": False}

    def flaky_unlink(path: Any, *args: Any, **kwargs: Any) -> Any:
        target = Path(path)
        try:
            resolved = target.resolve()
        except OSError:
            resolved = target
        if resolved == staging_marker and not failed["done"]:
            failed["done"] = True
            raise OSError("simulated staged marker unlink failure")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", flaky_unlink)
    output = layout.root / "fallback-staging-failure.json"
    args = [
        "cleanup",
        "--repo-root",
        str(layout.repo),
        "--scratch-root",
        str(layout.scratch),
        "--run-key",
        "123456-2",
        "--output",
        str(output),
    ]
    code = runner.main(args, deps=deps)
    captured = capsys.readouterr()
    assert failed["done"] is True
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    summary = json.loads(captured.out.strip().splitlines()[-1])
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["passed"] is False
    assert summary["ownership"] == document["ownership"]
    assert "mkobi-qual-123456-2:staging_dir_removal_unproved" in document["failures"]
    assert "mkobi-qual-123456-2:scratch_child_removal_unproved" in document["failures"]
    filesystem = document["filesystem"]
    assert filesystem["preserved_for_cleanup_retry"] is True
    assert filesystem["ownership_conflicts"] == []
    assert filesystem["ownership_marker_present"] is True
    assert "ownership marker retained" in filesystem["reason"]
    assert staging_marker.is_file()
    assert (run_root / runner.OWNERSHIP_MARKER_NAME).is_file()

    retry_output = layout.root / "fallback-staging-retry.json"
    retry = runner.main(
        [
            "cleanup",
            "--repo-root",
            str(layout.repo),
            "--scratch-root",
            str(layout.scratch),
            "--run-key",
            "123456-2",
            "--output",
            str(retry_output),
        ],
        deps=deps,
    )
    capsys.readouterr()
    assert retry == 0
    retry_document = json.loads(retry_output.read_text(encoding="utf-8"))
    assert retry_document["passed"] is True
    assert not run_root.exists()
    assert not secret_dir.exists()


def test_smoke_finalizer_owned_staging_removal_failure_is_retryable(
    runner: types.ModuleType,
    layout: Layout,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    staging_marker = (
        layout.scratch / "123456-2" / "staging" / runner.OWNERSHIP_MARKER_NAME
    ).resolve()
    original_unlink = os.unlink
    failed = {"done": False}

    def flaky_unlink(path: Any, *args: Any, **kwargs: Any) -> Any:
        target = Path(path)
        try:
            resolved = target.resolve()
        except OSError:
            resolved = target
        if resolved == staging_marker and not failed["done"]:
            failed["done"] = True
            raise OSError("simulated staged marker unlink failure")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", flaky_unlink)
    output = layout.root / "smoke-finalizer-staging-failure.json"
    code = runner.main(
        ["run", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert failed["done"] is True
    assert code == 1
    assert "Traceback" not in captured.out + captured.err
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["status"] == "failed"
    cleanup = document["run"]["cleanup"]
    assert cleanup["passed"] is False
    assert "staging_dir_removal_unproved" in cleanup["failures"]
    assert "run_dir_child_removal_unproved" in cleanup["failures"]
    assert "filesystem_cleanup_unproved" in cleanup["failures"]
    filesystem = cleanup["filesystem"]
    assert filesystem["preserved_for_cleanup_retry"] is True
    assert filesystem["ownership_conflicts"] == []
    assert filesystem["ownership_marker_present"] is True
    assert "ownership marker retained" in filesystem["reason"]
    assert (layout.scratch / "123456-2" / runner.OWNERSHIP_MARKER_NAME).is_file()
    assert staging_marker.is_file()

    retry_output = layout.root / "smoke-finalizer-staging-retry.json"
    retry = runner.main(
        [
            "cleanup",
            "--repo-root",
            str(layout.repo),
            "--scratch-root",
            str(layout.scratch),
            "--run-key",
            "123456-2",
            "--output",
            str(retry_output),
        ],
        deps=deps,
    )
    capsys.readouterr()
    assert retry == 0
    retry_document = json.loads(retry_output.read_text(encoding="utf-8"))
    assert retry_document["passed"] is True
    assert not (layout.scratch / "123456-2").exists()
    assert not (layout.repo / "docker" / "secrets" / "qualification-123456-2").exists()


# --- Pure helpers -----------------------------------------------------------


def test_host_throughput_probe_is_bounded_report_only_and_typed_unavailable(
    runner: types.ModuleType, tmp_path: Path
) -> None:
    missing = runner.host_throughput_probe(proc_stat_path=tmp_path / "missing")
    assert missing["available"] is False
    assert missing["unavailable_reason"] == "proc_stat_unavailable"
    assert missing["gating"] is False
    assert missing["report_only"] is True
    assert missing["ops_per_second"] is None

    empty = tmp_path / "empty-stat"
    empty.write_text("", encoding="utf-8")
    malformed_empty = runner.host_throughput_probe(proc_stat_path=empty)
    assert malformed_empty["available"] is False
    assert malformed_empty["unavailable_reason"] == "proc_stat_malformed"

    malformed = tmp_path / "bad-stat"
    malformed.write_text("not-cpu 1 2 3\n", encoding="utf-8")
    malformed_probe = runner.host_throughput_probe(proc_stat_path=malformed)
    assert malformed_probe["available"] is False
    assert malformed_probe["unavailable_reason"] == "proc_stat_malformed"

    directory = tmp_path / "stat-dir"
    directory.mkdir()
    directory_probe = runner.host_throughput_probe(proc_stat_path=directory)
    assert directory_probe["available"] is False
    assert directory_probe["unavailable_reason"] == "proc_stat_unavailable"

    valid = tmp_path / "stat"
    valid.write_text("cpu 1 2 3 4\n", encoding="utf-8")
    clock_values = iter([10.0, 10.5])
    probe = runner.host_throughput_probe(
        proc_stat_path=valid,
        clock=lambda: next(clock_values),
        iterations=100,
    )
    assert probe["available"] is True
    assert probe["unavailable_reason"] is None
    assert probe["method"] == runner.HOST_PROBE_METHOD
    assert probe["iterations"] == 100
    assert probe["elapsed_ms"] == 500.0
    assert probe["ops_per_second"] == 200.0
    assert probe["gating"] is False
    assert probe["report_only"] is True

    zero_clock = iter([1.0, 1.0])
    zero_probe = runner.host_throughput_probe(
        proc_stat_path=valid,
        clock=lambda: next(zero_clock),
        iterations=10,
    )
    assert zero_probe["available"] is False
    assert zero_probe["unavailable_reason"] == "probe_elapsed_invalid"

    def failing_clock() -> float:
        raise RuntimeError("clock unavailable")

    failed_probe = runner.host_throughput_probe(
        proc_stat_path=valid,
        clock=failing_clock,
        iterations=10,
    )
    assert failed_probe["available"] is False
    assert failed_probe["unavailable_reason"] == "probe_failed"
    assert failed_probe["gating"] is False

    invalid_probe = runner.host_throughput_probe(
        proc_stat_path=valid,
        iterations=0,
    )
    assert invalid_probe["available"] is False
    assert invalid_probe["unavailable_reason"] == "invalid_iterations"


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


def test_numeric_parsers_reject_overflow_and_non_finite_values() -> None:
    module = _load_runner()
    huge = "9" * 401
    assert module._parse_explain_execution_ms(f'[{{"Execution Time": {huge}}}]') is None
    assert (
        module._parse_inspect_limits(
            json.dumps({
                "nano_cpus": 10**400,
                "memory": 1024,
                "cpu_quota": 0,
                "cpu_period": 0,
                "status": "running",
            })
        )
        is None
    )
    assert module._parse_nonnegative_int_metric("NaN") == (None, "unparseable")
    assert module._parse_nonnegative_int_metric(huge) == (None, "out_of_range")
    assert module.run_stats([1e-308] * 4 + [1e308] * 3) == {
        "count": 7,
        "unavailable": "timing_statistics_unavailable",
    }


def test_numeric_range_and_type_guards_reject_fractional_negative_and_huge(
    tmp_path: Path,
) -> None:
    module = _load_runner()
    assert module._coerce_nonnegative_int_value(float("inf")) == (None, "non_finite")
    assert module._coerce_nonnegative_int_value(1.5) == (None, "fractional")
    assert module._coerce_nonnegative_int_value(-1) == (None, "negative")
    assert module._coerce_nonnegative_int_value(True) == (None, "invalid_type")
    assert module._coerce_nonnegative_int_value(1.0) == (None, "invalid_type")
    assert (
        module._parse_inspect_limits(
            json.dumps({
                "nano_cpus": 1_000_000_000.5,
                "memory": 1024,
                "cpu_quota": 0,
                "cpu_period": 0,
                "status": "running",
            })
        )
        is None
    )
    assert (
        module._parse_inspect_limits(
            json.dumps({
                "nano_cpus": 0,
                "memory": -1,
                "cpu_quota": 0,
                "cpu_period": 0,
                "status": "running",
            })
        )
        is None
    )
    assert module._parse_memory_mib("-1.0MiB / 1GiB") is None
    assert module._parse_memory_mib("InfinityMiB / 1GiB") is None
    assert module._parse_memory_mib("NaNMiB / 1GiB") is None
    with pytest.raises(ValueError):
        module._parse_memory_bytes(-1)
    with pytest.raises(ValueError):
        module._parse_memory_bytes(1.5)
    with pytest.raises(ValueError):
        module._parse_memory_bytes("1.5B")
    assert (
        module._parse_proc_meminfo(
            "MemTotal:       " + "9" * 5000 + " kB\nMemAvailable:    512 kB\n"
        )
        is None
    )
    proc_stat = tmp_path / "proc_stat"
    proc_stat.write_text("cpu  " + " ".join(["9" * 5000] * 8) + "\n", encoding="utf-8")
    assert module._read_proc_stat_cpu(proc_stat) is None
    faulty = types.SimpleNamespace(
        disk_usage=lambda _target: types.SimpleNamespace(
            free=float("inf"), total=32 * _GIB, used=float("inf")
        )
    )
    probe = module._probe_disk_usage(faulty, tmp_path)
    assert probe == {"available": False, "reason": "disk_usage_non_finite"}
    fractional = types.SimpleNamespace(
        disk_usage=lambda _target: types.SimpleNamespace(
            free=1.5, total=32 * _GIB, used=1
        )
    )
    probe_fractional = module._probe_disk_usage(fractional, tmp_path)
    assert probe_fractional == {"available": False, "reason": "disk_usage_fractional"}
    inconsistent = types.SimpleNamespace(
        disk_usage=lambda _target: types.SimpleNamespace(
            free=10 * _GIB, total=_GIB, used=0
        )
    )
    assert module._probe_disk_usage(inconsistent, tmp_path) == {
        "available": False,
        "reason": "disk_usage_free_exceeds_total",
    }
    zero_total = types.SimpleNamespace(
        disk_usage=lambda _target: types.SimpleNamespace(free=0, total=0, used=0)
    )
    assert module._probe_disk_usage(zero_total, tmp_path) == {
        "available": False,
        "reason": "disk_usage_total_nonpositive",
    }
    over_components = types.SimpleNamespace(
        disk_usage=lambda _target: types.SimpleNamespace(
            free=6 * _GIB, total=10 * _GIB, used=6 * _GIB
        )
    )
    assert module._probe_disk_usage(over_components, tmp_path) == {
        "available": False,
        "reason": "disk_usage_components_exceed_total",
    }
    assert module._parse_explain_execution_ms('[{"Execution Time": 1e308}]') is None
    assert module._parse_memory_mib("-1e-320B / 1GiB") is None
    assert module._parse_memory_bytes("1073741824") == 1073741824
    assert module._parse_memory_bytes("1.5g") == 1610612736
    with pytest.raises(ValueError):
        module._parse_memory_bytes("1073741824.00000001B")
    with pytest.raises(ValueError):
        module._parse_memory_bytes(1073741824.0)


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


# --- Event-neutral callable entry point and bounded scenario group (task 515) -


def _lane_args(
    layout: Layout,
    *,
    mode: str = "smoke",
    revision: str,
    workflow_sha: str,
    lane: str,
    event_name: str | None = None,
    lane_ref: str | None = None,
    base_sha: str | None = None,
    head_sha: str | None = None,
    merge_sha: str | None = None,
    scenario_group: str | None = None,
) -> list[str]:
    args = [
        "--mode",
        mode,
        "--revision-sha",
        revision,
        "--workflow-sha",
        workflow_sha,
        "--invocation-token",
        _INVOCATION_TOKEN,
        "--origin",
        str(layout.origin),
        "--runner-policy",
        "hosted",
        "--repo-root",
        str(layout.repo),
        "--scratch-root",
        str(layout.scratch),
        "--run-key",
        "123456-2",
        "--lane",
        lane,
    ]
    for flag, value in (
        ("--event-name", event_name),
        ("--lane-ref", lane_ref),
        ("--base-sha", base_sha),
        ("--head-sha", head_sha),
        ("--merge-sha", merge_sha),
        ("--scenario-group", scenario_group),
    ):
        if value is not None:
            args.extend([flag, value])
    return args


def test_pull_request_lane_accepts_explicit_head_base_merge_identity(
    runner: types.ModuleType, layout: Layout
) -> None:
    base = "b" * 40
    head = "d" * 40
    merge = "e" * 40
    host = FakeHost(layout, origin_head=head, workflow_head=merge)
    env = _hosted_env(
        merge,
        GITHUB_EVENT_NAME="pull_request",
        GITHUB_WORKFLOW="ci",
        GITHUB_REF="refs/pull/42/merge",
        GITHUB_REF_NAME="42/merge",
        GITHUB_SHA=merge,
    )
    deps, _ = _deps(runner, host, env=env)
    output = layout.root / "pr-suitability.json"
    code = runner.main(
        [
            "suitability",
            *_lane_args(
                layout,
                revision=head,
                workflow_sha=merge,
                lane="pull_request",
                event_name="pull_request",
                lane_ref="refs/pull/42/merge",
                base_sha=base,
                head_sha=head,
                merge_sha=merge,
            ),
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["verdict"] == "passed"
    assert document["revisions"]["revision_sha"] == head
    assert document["revisions"]["workflow_sha"] == merge
    assert document["revisions"]["lane_identity"] == {
        "lane": "pull_request",
        "event_name": "pull_request",
        "ref": "refs/pull/42/merge",
        "base_sha": base,
        "head_sha": head,
        "merge_sha": merge,
    }
    passed_checks = {check["name"] for check in document["checks"] if check["passed"]}
    assert {"lane_event_name", "pull_request_ref", "run_identity"} <= passed_checks


@pytest.mark.parametrize(
    ("overrides", "failing_check"),
    [
        ({"GITHUB_EVENT_NAME": "push"}, "lane_event_name"),
        ({"GITHUB_REF": "refs/pull/43/merge"}, "pull_request_ref"),
        ({"GITHUB_SHA": "f" * 40}, "merge_sha_matches_github_sha"),
        ({"RUNNER_ENVIRONMENT": "self-hosted"}, "github_hosted_runner"),
    ],
)
def test_pull_request_lane_rejects_live_identity_mismatch(
    runner: types.ModuleType,
    layout: Layout,
    overrides: dict[str, str],
    failing_check: str,
) -> None:
    base = "b" * 40
    head = "d" * 40
    merge = "e" * 40
    host = FakeHost(layout, origin_head=head, workflow_head=merge)
    base_env = _hosted_env(
        merge,
        GITHUB_EVENT_NAME="pull_request",
        GITHUB_WORKFLOW="ci",
        GITHUB_REF="refs/pull/42/merge",
        GITHUB_REF_NAME="42/merge",
        GITHUB_SHA=merge,
    )
    env = {**base_env, **overrides}
    deps, _ = _deps(runner, host, env=env)
    output = layout.root / f"pr-rejected-{failing_check}.json"
    code = runner.main(
        [
            "suitability",
            *_lane_args(
                layout,
                revision=head,
                workflow_sha=merge,
                lane="pull_request",
                event_name="pull_request",
                lane_ref="refs/pull/42/merge",
                base_sha=base,
                head_sha=head,
                merge_sha=merge,
            ),
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 2
    document = json.loads(output.read_text(encoding="utf-8"))
    failed = {check["name"] for check in document["checks"] if not check["passed"]}
    assert failing_check in failed
    assert _compose_provisioning_calls(host) == []


def test_pull_request_lane_rejects_undeclared_revision_before_any_process(
    runner: types.ModuleType, layout: Layout
) -> None:
    base = "b" * 40
    head = "d" * 40
    merge = "e" * 40
    host = FakeHost(layout, origin_head=head, workflow_head=merge)
    env = _hosted_env(
        merge,
        GITHUB_EVENT_NAME="pull_request",
        GITHUB_WORKFLOW="ci",
        GITHUB_REF="refs/pull/42/merge",
        GITHUB_REF_NAME="42/merge",
        GITHUB_SHA=merge,
    )
    deps, _ = _deps(runner, host, env=env)
    args = [
        "suitability",
        *_lane_args(
            layout,
            revision="c" * 40,
            workflow_sha=merge,
            lane="pull_request",
            event_name="pull_request",
            lane_ref="refs/pull/42/merge",
            base_sha=base,
            head_sha=head,
            merge_sha=merge,
        ),
    ]
    assert runner.main(args, deps=deps) == 3
    assert host.calls == []
    # Invalid lane identity shapes are refused before any process as well.
    bad = [
        "suitability",
        *_lane_args(
            layout,
            revision=head,
            workflow_sha=merge,
            lane="pull_request",
            event_name="workflow_dispatch",
            lane_ref="refs/pull/42/merge",
            base_sha=base,
            head_sha=head,
            merge_sha=merge,
        ),
    ]
    assert runner.main(bad, deps=deps) == 3
    assert host.calls == []


def test_schedule_lane_accepts_scheduled_ref(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    env = _hosted_env(
        layout.revision,
        GITHUB_EVENT_NAME="schedule",
        GITHUB_WORKFLOW="performance-qualification",
        GITHUB_REF="refs/heads/main",
        GITHUB_REF_NAME="main",
    )
    deps, _ = _deps(runner, host, env=env)
    output = layout.root / "schedule-suitability.json"
    code = runner.main(
        [
            "suitability",
            *_lane_args(
                layout,
                revision=layout.revision,
                workflow_sha=layout.revision,
                lane="schedule",
                event_name="schedule",
                lane_ref="refs/heads/main",
            ),
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["revisions"]["lane_identity"] == {
        "lane": "schedule",
        "event_name": "schedule",
        "ref": "refs/heads/main",
    }
    assert any(
        check["name"] == "schedule_ref" and check["passed"]
        for check in document["checks"]
    )


def test_release_lane_accepts_approved_release_ref(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    env = _hosted_env(
        layout.revision,
        GITHUB_EVENT_NAME="release",
        GITHUB_WORKFLOW="performance-qualification",
        GITHUB_REF="refs/tags/v1.2.3",
        GITHUB_REF_NAME="v1.2.3",
    )
    deps, _ = _deps(runner, host, env=env)
    output = layout.root / "release-suitability.json"
    code = runner.main(
        [
            "suitability",
            *_lane_args(
                layout,
                revision=layout.revision,
                workflow_sha=layout.revision,
                lane="release",
                event_name="release",
                lane_ref="refs/tags/v1.2.3",
            ),
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["revisions"]["lane_identity"]["lane"] == "release"
    assert any(
        check["name"] == "release_ref" and check["passed"]
        for check in document["checks"]
    )


def test_manual_lane_still_rejects_pull_request_event(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    env = _hosted_env(
        layout.revision,
        GITHUB_EVENT_NAME="pull_request",
        GITHUB_WORKFLOW="ci",
        GITHUB_REF="refs/pull/1/merge",
        GITHUB_REF_NAME="1/merge",
    )
    deps, _ = _deps(runner, host, env=env)
    output = layout.root / "manual-pr-rejected.json"
    code = runner.main(
        ["suitability", *_common_args(layout), "--output", str(output)],
        deps=deps,
    )
    assert code == 2
    document = json.loads(output.read_text(encoding="utf-8"))
    failed = {check["name"] for check in document["checks"] if not check["passed"]}
    assert "workflow_dispatch_event" in failed
    assert "workflow_identity" in failed


def test_manual_lane_rejects_pull_request_identity_fields_before_any_process(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    args = [
        "suitability",
        *_common_args(layout),
        "--head-sha",
        "d" * 40,
    ]
    assert runner.main(args, deps=deps) == 3
    assert host.calls == []


def test_supplied_suitability_report_rejects_lane_identity_mismatch(
    runner: types.ModuleType, layout: Layout
) -> None:
    report_host = FakeHost(layout)
    report_deps, _ = _deps(runner, report_host)
    report_path = _write_suitability_report(
        runner, layout, report_deps, name="manual-suitability.json"
    )
    base = "b" * 40
    head = "d" * 40
    merge = "e" * 40
    report = json.loads(report_path.read_text(encoding="utf-8"))
    # Keep the report schema-valid for the request revision but keep the
    # original manual lane identity so only the lane binding rejects it.
    report["revisions"]["revision_sha"] = head
    report["revisions"]["origin"]["requested_sha"] = head
    mismatched_report = layout.root / "manual-lane-for-pr.json"
    mismatched_report.write_text(json.dumps(report), encoding="utf-8")
    report_path = mismatched_report
    run_host = FakeHost(layout, origin_head=head, workflow_head=merge)
    env = _hosted_env(
        merge,
        GITHUB_EVENT_NAME="pull_request",
        GITHUB_WORKFLOW="ci",
        GITHUB_REF="refs/pull/9/merge",
        GITHUB_REF_NAME="9/merge",
        GITHUB_SHA=merge,
    )
    run_deps, _ = _deps(runner, run_host, env=env)
    output = layout.root / "pr-result.json"
    code = runner.main(
        [
            "run",
            *_lane_args(
                layout,
                revision=head,
                workflow_sha=merge,
                lane="pull_request",
                event_name="pull_request",
                lane_ref="refs/pull/9/merge",
                base_sha=base,
                head_sha=head,
                merge_sha=merge,
            ),
            "--suitability",
            str(report_path),
            "--output",
            str(output),
        ],
        deps=run_deps,
    )
    assert code == 2
    document = json.loads(output.read_text(encoding="utf-8"))
    assert any("report_lane_identity" in failure for failure in document["failures"])
    assert _compose_provisioning_calls(run_host) == []


def test_bounded_read_options_scenario_group_runs_only_read_cells(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    script = (
        "import json, os\n"
        "from pathlib import Path\n"
        "cell = os.environ['MKOBI_QUALIFICATION_CELL']\n"
        "Path(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text(json.dumps({\n"
        "  'schema_version': 'mkobi.qualification-cell/v1',\n"
        "  'cell': cell,\n"
        "  'status': 'passed',\n"
        "  'metrics': {'cell_seen': cell},\n"
        "  'oracles': {'correctness': {'passed': True, 'checks': []}},\n"
        "}), encoding='utf-8')\n"
    )
    manifest_name = _scenario_manifest(runner, layout, script)
    output = layout.root / "bounded-result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            manifest_name,
            "--scenario-group",
            "read_options",
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["scenario_group"] == "read_options"
    statuses = {cell["cell"]: cell["status"] for cell in document["cells"]}
    assert statuses == {
        "baseline_1x": "passed",
        "read_3x": "passed",
        "fresh": "not_selected",
        "append": "not_selected",
        "concurrent_load": "not_selected",
    }
    for cell in document["cells"]:
        if cell["status"] == "not_selected":
            assert cell["scenario_group"] == "read_options"
            assert "selection_reason" in cell
        else:
            assert cell["metrics"]["cell_seen"] == cell["cell"]
    scenario_calls = [call for call in host.calls if call[:1] == [sys.executable]]
    assert len(scenario_calls) == 2
    assert document["cleanup"]["passed"] is True


def test_unapproved_scenario_group_is_rejected_before_any_process(
    runner: types.ModuleType, layout: Layout
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    manifest_name = layout.write_manifest(_valid_manifest_dict())
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            manifest_name,
            "--scenario-group",
            "ten_x",
        ],
        deps=deps,
    )
    assert code == 3
    assert host.calls == []


@pytest.mark.parametrize(
    ("group", "selected_cell"),
    [
        ("read_options_baseline_1x", "baseline_1x"),
        ("read_options_read_3x", "read_3x"),
    ],
)
def test_bounded_single_read_cell_scenario_groups_run_only_that_cell(
    runner: types.ModuleType,
    layout: Layout,
    group: str,
    selected_cell: str,
) -> None:
    host = FakeHost(layout)
    deps, _ = _deps(runner, host)
    script = (
        "import json, os\n"
        "from pathlib import Path\n"
        "cell = os.environ['MKOBI_QUALIFICATION_CELL']\n"
        "Path(os.environ['MKOBI_QUALIFICATION_OUTPUT']).write_text(json.dumps({\n"
        "  'schema_version': 'mkobi.qualification-cell/v1',\n"
        "  'cell': cell,\n"
        "  'status': 'passed',\n"
        "  'metrics': {'cell_seen': cell},\n"
        "  'oracles': {'correctness': {'passed': True, 'checks': []}},\n"
        "}), encoding='utf-8')\n"
    )
    manifest_name = _scenario_manifest(runner, layout, script)
    output = layout.root / f"{group}-result.json"
    code = runner.main(
        [
            "run",
            *_common_args(layout, mode="first-stage"),
            "--manifest",
            manifest_name,
            "--scenario-group",
            group,
            "--output",
            str(output),
        ],
        deps=deps,
    )
    assert code == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["scenario_group"] == group
    statuses = {cell["cell"]: cell["status"] for cell in document["cells"]}
    assert statuses == {
        name: ("passed" if name == selected_cell else "not_selected")
        for name in runner.APPROVED_FIRST_STAGE_CELLS
    }
    scenario_calls = [call for call in host.calls if call[:1] == [sys.executable]]
    assert len(scenario_calls) == 1
    assert document["cleanup"]["passed"] is True


def test_scenario_groups_never_widen_the_approved_first_stage_cells(
    runner: types.ModuleType,
) -> None:
    approved = set(runner.APPROVED_FIRST_STAGE_CELLS)
    for name, cells in runner.SCENARIO_GROUPS.items():
        assert cells, name
        assert len(set(cells)) == len(cells), name
        assert set(cells) <= approved, name
    assert runner.SCENARIO_GROUPS["all"] == runner.APPROVED_FIRST_STAGE_CELLS
    assert runner.SCENARIO_GROUPS["read_options"] == ("baseline_1x", "read_3x")
    assert runner.SCENARIO_GROUPS["read_options_baseline_1x"] == ("baseline_1x",)
    assert runner.SCENARIO_GROUPS["read_options_read_3x"] == ("read_3x",)


# --- Cross-revision production parity (task 526) --------------------------


def _parity_request(
    runner: types.ModuleType,
    layout: Layout,
    *,
    revision: str,
    workflow_sha: str | None,
    lane: Any = None,
) -> Any:
    return runner.QualificationRequest(
        mode="smoke",
        revision_sha=revision,
        workflow_sha=workflow_sha,
        origin=layout.origin,
        manifest=None,
        runner_policy="local",
        repo_root=layout.repo,
        scratch_root=layout.scratch,
        run_key="123456-2",
        invocation_token=_INVOCATION_TOKEN,
        lane=lane or runner.LaneIdentity(),
    )


def _pull_request_identity(
    runner: types.ModuleType, *, base: str, head: str, merge: str
) -> Any:
    return runner.LaneIdentity(
        lane="pull_request",
        event_name="pull_request",
        lane_ref="refs/pull/42/merge",
        base_sha=base,
        head_sha=head,
        merge_sha=merge,
    )


def _strip_app_revision_env(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert "APP__REVISION" in text
    stripped = (
        "\n".join(line for line in text.splitlines() if "APP__REVISION" not in line)
        + "\n"
    )
    path.write_text(stripped, encoding="utf-8")


def _copy_origin_override(layout: Layout) -> Path:
    target = layout.origin / "docker" / "docker-compose.qualification.yml"
    shutil.copyfile(layout.repo / "docker" / "docker-compose.qualification.yml", target)
    return target


@pytest.mark.parametrize("arm", ["base", "head"])
def test_cross_revision_pull_request_parity_accepts_benign_env_only_difference(
    runner: types.ModuleType, layout: Layout, arm: str
) -> None:
    base = "b" * 40
    head = "d" * 40
    merge = "e" * 40
    _strip_app_revision_env(layout.origin / "docker" / "docker-compose.yml")
    _copy_origin_override(layout)
    request = _parity_request(
        runner,
        layout,
        revision=base if arm == "base" else head,
        workflow_sha=merge,
        lane=_pull_request_identity(runner, base=base, head=head, merge=merge),
    )
    parity, problems = runner._production_parity(request)
    assert problems == []
    assert parity["postgres_image"] == runner.PRODUCTION_DB_IMAGE
    assert parity["redis_image"] == runner.PRODUCTION_REDIS_IMAGE
    assert parity["limits"] == runner.PRODUCTION_LIMITS
    assert parity["declared_images"]["db"] == runner.PRODUCTION_DB_IMAGE
    assert parity["declared_images"]["redis"] == runner.PRODUCTION_REDIS_IMAGE
    assert parity["declared_limits"] == runner.PRODUCTION_LIMITS
    assert (
        parity["compose_sha256"]["origin"] != parity["compose_sha256"]["workflow_root"]
    )


def test_manual_dispatch_and_same_revision_keep_byte_equality_contract(
    runner: types.ModuleType, layout: Layout
) -> None:
    base = "b" * 40
    head = "d" * 40
    merge = "e" * 40
    manual_request = _parity_request(
        runner,
        layout,
        revision=layout.revision,
        workflow_sha=layout.revision,
    )
    _parity, problems = runner._production_parity(manual_request)
    assert problems == []
    _strip_app_revision_env(layout.origin / "docker" / "docker-compose.yml")
    _parity, problems = runner._production_parity(manual_request)
    expected = (
        f"origin {Path('docker', 'docker-compose.yml')} differs from the "
        "workflow checkout"
    )
    assert problems == [expected]

    same_revision_request = _parity_request(
        runner,
        layout,
        revision=merge,
        workflow_sha=merge,
        lane=_pull_request_identity(runner, base=base, head=head, merge=merge),
    )
    _parity, problems = runner._production_parity(same_revision_request)
    assert problems == [expected]


@pytest.mark.parametrize(
    ("mutated_side", "mutation", "expected"),
    [
        (
            "workflow",
            (
                "3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650",
                "0" * 64,
            ),
            "production compose image for db does not match the approved pin",
        ),
        (
            "origin",
            (
                "858f009f9709ce576febc734aa78b8f6d624b82571f9ddb6bda4377c833b3499",
                "1" * 64,
            ),
            "origin: production compose image for redis does not match the approved pin",
        ),
        (
            "workflow",
            ("DB_CPUS:-1.0", "DB_CPUS:-2.0"),
            "production compose limits for db do not match the approved limits",
        ),
        (
            "origin",
            ("DB_MEMORY_BYTES:-1073741824", "DB_MEMORY_BYTES:-2147483648"),
            "origin: production compose limits for db do not match the approved limits",
        ),
        (
            "origin",
            ("WORKER_MEMORY_BYTES:-536870912", "WORKER_MEMORY_BYTES:-1073741824"),
            "origin: production compose limits for rq-worker do not match the approved limits",
        ),
    ],
)
def test_cross_revision_parity_fails_closed_on_changed_pin_or_limit(
    runner: types.ModuleType,
    layout: Layout,
    mutated_side: str,
    mutation: tuple[str, str],
    expected: str,
) -> None:
    base = "b" * 40
    head = "d" * 40
    merge = "e" * 40
    _copy_origin_override(layout)
    root = layout.repo if mutated_side == "workflow" else layout.origin
    compose = root / "docker" / "docker-compose.yml"
    text = compose.read_text(encoding="utf-8")
    assert mutation[0] in text
    compose.write_text(text.replace(*mutation), encoding="utf-8")
    request = _parity_request(
        runner,
        layout,
        revision=base,
        workflow_sha=merge,
        lane=_pull_request_identity(runner, base=base, head=head, merge=merge),
    )
    _parity, problems = runner._production_parity(request)
    assert expected in problems


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("image", "mkobi/app:altered"),
        ("build", "."),
        ("deploy", "{}"),
        ("mem_limit", "2g"),
        ("memswap_limit", "3g"),
    ],
)
def test_cross_revision_parity_fails_closed_on_origin_override_pin_alteration(
    runner: types.ModuleType,
    layout: Layout,
    key: str,
    value: str,
) -> None:
    base = "b" * 40
    head = "d" * 40
    merge = "e" * 40
    override = _copy_origin_override(layout)
    override.write_text(f"services:\n  app:\n    {key}: {value}\n", encoding="utf-8")
    request = _parity_request(
        runner,
        layout,
        revision=base,
        workflow_sha=merge,
        lane=_pull_request_identity(runner, base=base, head=head, merge=merge),
    )
    _parity, problems = runner._production_parity(request)
    assert "origin: qualification override alters pin/limit keys" in problems


@pytest.mark.parametrize(
    ("case", "expected_prefix"),
    [
        (
            "missing_compose",
            f"origin checkout is missing {Path('docker', 'docker-compose.yml')}",
        ),
        ("unparseable_compose", "origin production compose is not parseable:"),
        (
            "missing_override",
            "origin checkout is missing "
            f"{Path('docker', 'docker-compose.qualification.yml')}",
        ),
        (
            "unparseable_override",
            "origin qualification override is not parseable:",
        ),
    ],
)
def test_cross_revision_parity_fails_closed_on_missing_or_unparseable_origin_files(
    runner: types.ModuleType,
    layout: Layout,
    case: str,
    expected_prefix: str,
) -> None:
    base = "b" * 40
    head = "d" * 40
    merge = "e" * 40
    compose = layout.origin / "docker" / "docker-compose.yml"
    override = layout.origin / "docker" / "docker-compose.qualification.yml"
    if case == "missing_compose":
        _copy_origin_override(layout)
        compose.unlink()
    elif case == "unparseable_compose":
        _copy_origin_override(layout)
        compose.write_text("services: [unclosed\n", encoding="utf-8")
    elif case == "missing_override":
        override.unlink()
    else:
        override.write_text("services: [unclosed\n", encoding="utf-8")
    request = _parity_request(
        runner,
        layout,
        revision=base,
        workflow_sha=merge,
        lane=_pull_request_identity(runner, base=base, head=head, merge=merge),
    )
    _parity, problems = runner._production_parity(request)
    assert any(problem.startswith(expected_prefix) for problem in problems)


def test_cross_revision_pull_request_suitability_passes_with_benign_difference(
    runner: types.ModuleType, layout: Layout
) -> None:
    base = "b" * 40
    head = "d" * 40
    merge = "e" * 40
    _strip_app_revision_env(layout.origin / "docker" / "docker-compose.yml")
    _copy_origin_override(layout)
    host = FakeHost(layout, origin_head=base, workflow_head=merge)
    env = _hosted_env(
        merge,
        GITHUB_EVENT_NAME="pull_request",
        GITHUB_WORKFLOW="ci",
        GITHUB_REF="refs/pull/42/merge",
        GITHUB_REF_NAME="42/merge",
        GITHUB_SHA=merge,
    )
    deps, _ = _deps(runner, host, env=env)
    output = layout.root / "cross-revision-suitability.json"
    code = runner.main(
        [
            "suitability",
            *_lane_args(
                layout,
                revision=base,
                workflow_sha=merge,
                lane="pull_request",
                event_name="pull_request",
                lane_ref="refs/pull/42/merge",
                base_sha=base,
                head_sha=head,
                merge_sha=merge,
            ),
            "--output",
            str(output),
        ],
        deps=deps,
    )
    document = json.loads(output.read_text(encoding="utf-8"))
    assert code == 0, document.get("failures")
    assert document["verdict"] == "passed"
    parity_check = next(
        check for check in document["checks"] if check["name"] == "production_parity"
    )
    assert parity_check["passed"] is True
    parity = document["production_parity"]
    assert parity["limits"] == runner.PRODUCTION_LIMITS
    assert (
        parity["compose_sha256"]["origin"] != parity["compose_sha256"]["workflow_root"]
    )


# --- Task 544: protected-reference-bound base arm --------------------------

_REFERENCE_BASE_SHA = "20d87c24c1514b983c980ddde2b84096f77176e6"
_REFERENCE_DIGEST = "d9167f4d6ab18179b9eba9d705036ba2eb593b6fcb64b962233e7069b14865b5"
_REFERENCE_MANIFEST_PATH = (
    "tests/dashboard_packages/fixtures/qualification-first-stage.manifest.yml"
)
_REFERENCE_MANIFEST_DIGEST = (
    "780cab456193016d1084627ff6e116cf24db6fb099616da36d18fc99eaaac91b"
)


def _install_reference_files(layout: Layout) -> None:
    for relative in (
        "tests/dashboard_packages/fixtures/qualification-first-stage.reference.json",
        _REFERENCE_MANIFEST_PATH,
        "tests/dashboard_packages/qualification_first_stage_fixture.py",
    ):
        destination = layout.repo / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_REPO_ROOT / relative, destination)


def _bound_request_argv(
    layout: Layout,
    *,
    lane: str = "schedule",
    event_name: str = "schedule",
    lane_ref: str | None = "refs/heads/main",
    mode: str = "first-stage",
    revision: str = _REFERENCE_BASE_SHA,
    workflow_sha: str = "2" * 40,
    manifest: str | None = _REFERENCE_MANIFEST_PATH,
    reference_base_sha: str | None = _REFERENCE_BASE_SHA,
    reference_sha256: str | None = _REFERENCE_DIGEST,
    lane_base: str | None = None,
    lane_head: str | None = None,
) -> list[str]:
    args = [
        "run",
        "--mode",
        mode,
        "--revision-sha",
        revision,
        "--workflow-sha",
        workflow_sha,
        "--origin",
        str(layout.origin),
        "--runner-policy",
        "hosted",
        "--repo-root",
        str(layout.repo),
        "--scratch-root",
        str(layout.scratch),
        "--run-key",
        "123456-2",
        "--invocation-token",
        _INVOCATION_TOKEN,
        "--lane",
        lane,
        "--event-name",
        event_name,
    ]
    if lane_ref is not None:
        args.extend(["--lane-ref", lane_ref])
    if manifest is not None:
        args.extend(["--manifest", manifest])
    if reference_base_sha is not None:
        args.extend(["--reference-base-sha", reference_base_sha])
    if reference_sha256 is not None:
        args.extend(["--reference-sha256", reference_sha256])
    if lane_base is not None:
        args.extend(["--base-sha", lane_base])
    if lane_head is not None:
        args.extend(["--head-sha", lane_head])
    return args


@pytest.mark.parametrize(
    ("lane", "event_name", "lane_ref", "github_event", "github_ref"),
    [
        ("schedule", "schedule", "refs/heads/main", "schedule", "refs/heads/main"),
        (
            "manual_dispatch",
            "workflow_dispatch",
            None,
            "workflow_dispatch",
            "refs/heads/main",
        ),
        ("release", "release", "refs/tags/v1.0.0", "release", "refs/tags/v1.0.0"),
    ],
)
def test_reference_bound_first_stage_request_accepts_approved_lanes(
    runner: types.ModuleType,
    layout: Layout,
    lane: str,
    event_name: str,
    lane_ref: str | None,
    github_event: str,
    github_ref: str,
) -> None:
    _install_reference_files(layout)
    candidate = "2" * 40
    parser = runner._build_parser()
    args = parser.parse_args(
        _bound_request_argv(
            layout,
            lane=lane,
            event_name=event_name,
            lane_ref=lane_ref,
            workflow_sha=candidate,
        )
    )
    env = _hosted_env(
        candidate,
        GITHUB_EVENT_NAME=github_event,
        GITHUB_WORKFLOW="performance-qualification",
        GITHUB_REF=github_ref,
        GITHUB_REF_NAME="main",
    )
    request = runner.validate_request(args, env=env, secret_factory=SecretFactory())
    assert request.mode == "first-stage"
    assert request.revision_sha == _REFERENCE_BASE_SHA
    assert request.workflow_sha == candidate
    assert request.reference_binding == runner.ReferenceBinding(
        base_sha=_REFERENCE_BASE_SHA,
        reference_sha256=_REFERENCE_DIGEST,
        manifest_path=_REFERENCE_MANIFEST_PATH,
        manifest_sha256=_REFERENCE_MANIFEST_DIGEST,
    )
    assert request.lane.lane == lane
    assert request.lane.event_name == event_name
    assert request.lane.lane_ref == lane_ref


@pytest.mark.parametrize(
    ("overrides", "expected_fragment"),
    [
        ({"reference_base_sha": None}, "supplied together"),
        ({"reference_sha256": None}, "supplied together"),
        ({"reference_base_sha": "1" * 40}, "does not match"),
        ({"reference_sha256": "f" * 64}, "does not match"),
        ({"manifest": "manifests/not-approved.json"}, "manifest binding"),
        ({"mode": "smoke", "manifest": None}, "only valid for --mode first-stage"),
        (
            {
                "lane": "pull_request",
                "event_name": "pull_request",
                "lane_ref": "refs/pull/42/merge",
                "revision": "b" * 40,
                "lane_base": "a" * 40,
                "lane_head": "b" * 40,
            },
            "only valid on the schedule",
        ),
    ],
)
def test_reference_bound_request_rejects_invalid_authority(
    runner: types.ModuleType,
    layout: Layout,
    overrides: dict[str, Any],
    expected_fragment: str,
) -> None:
    _install_reference_files(layout)
    candidate = "2" * 40
    parser = runner._build_parser()
    args = parser.parse_args(
        _bound_request_argv(layout, workflow_sha=candidate, **overrides)
    )
    env = _hosted_env(
        candidate,
        GITHUB_EVENT_NAME="schedule",
        GITHUB_WORKFLOW="performance-qualification",
        GITHUB_REF="refs/heads/main",
        GITHUB_REF_NAME="main",
    )
    with pytest.raises(runner.UsageError, match=expected_fragment):
        runner.validate_request(args, env=env, secret_factory=SecretFactory())


def test_reference_bound_base_arm_passes_identity_check_while_unbound_fails(
    runner: types.ModuleType, layout: Layout
) -> None:
    candidate = "2" * 40
    host = FakeHost(layout, origin_head=_REFERENCE_BASE_SHA, workflow_head=candidate)
    env = _hosted_env(
        candidate,
        GITHUB_EVENT_NAME="schedule",
        GITHUB_WORKFLOW="performance-qualification",
        GITHUB_REF="refs/heads/main",
        GITHUB_REF_NAME="main",
    )
    deps, _ = _deps(runner, host, env=env)
    lane = runner.LaneIdentity(
        lane="schedule", event_name="schedule", lane_ref="refs/heads/main"
    )
    request = runner.QualificationRequest(
        mode="first-stage",
        revision_sha=_REFERENCE_BASE_SHA,
        workflow_sha=candidate,
        origin=layout.origin,
        manifest=Path(_REFERENCE_MANIFEST_PATH),
        runner_policy="hosted",
        repo_root=layout.repo,
        scratch_root=layout.scratch,
        run_key="123456-2",
        invocation_token=_INVOCATION_TOKEN,
        lane=lane,
    )
    _revisions, _checks, failures = runner._identity_verification(request, deps)
    assert any(
        failure.startswith("revision_matches_dispatch_sha") for failure in failures
    )
    bound = runner.QualificationRequest(
        mode="first-stage",
        revision_sha=_REFERENCE_BASE_SHA,
        workflow_sha=candidate,
        origin=layout.origin,
        manifest=Path(_REFERENCE_MANIFEST_PATH),
        runner_policy="hosted",
        repo_root=layout.repo,
        scratch_root=layout.scratch,
        run_key="123456-2",
        invocation_token=_INVOCATION_TOKEN,
        lane=lane,
        reference_binding=runner.ReferenceBinding(
            base_sha=_REFERENCE_BASE_SHA,
            reference_sha256=_REFERENCE_DIGEST,
            manifest_path=_REFERENCE_MANIFEST_PATH,
            manifest_sha256=_REFERENCE_MANIFEST_DIGEST,
        ),
    )
    revisions, checks, bound_failures = runner._identity_verification(bound, deps)
    assert bound_failures == []
    assert revisions["revision_sha"] == _REFERENCE_BASE_SHA
    assert revisions["workflow_sha"] == candidate
    assert any(
        check["name"] == "revision_matches_dispatch_sha" and check["passed"]
        for check in checks
    )
    record = runner._reference_binding_record(
        bound,
        {
            "github": {"run_id": "123456", "run_attempt": "2"},
            "manifest_path": _REFERENCE_MANIFEST_PATH,
            "manifest_sha256": _REFERENCE_MANIFEST_DIGEST,
        },
        env,
    )
    assert record == {
        "schema_version": "mkobi.qualification-reference-binding/v1",
        "base_sha": _REFERENCE_BASE_SHA,
        "candidate_sha": candidate,
        "workflow_sha": candidate,
        "reference_sha256": _REFERENCE_DIGEST,
        "manifest_path": _REFERENCE_MANIFEST_PATH,
        "manifest_sha256": _REFERENCE_MANIFEST_DIGEST,
        "lane": "schedule",
        "event_name": "schedule",
        "lane_ref": "refs/heads/main",
        "run_id": "123456",
        "run_attempt": "2",
        "capacity_claim": "none",
    }
