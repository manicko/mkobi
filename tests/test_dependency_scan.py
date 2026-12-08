"""Contract tests for the repeatable Trivy dependency and image scan wrapper.

The wrapper is a plain host script (``.ai/tools/run_dependency_scan.py``) whose
product is its exit contract: ``0`` clean, ``1`` completed with findings, ``2``
unavailable (never clean), ``3`` usage error. A fake scanner must not be able to
earn a clean result by returning nothing, so every case asserts both the exit
code and the ``summary.json`` verdict.

The wrapper is loaded with ``importlib.util.spec_from_file_location`` (the same
recipe ``tests/test_agent_entry_documentation.py`` uses for the inventory
generator). A single injected process seam, ``(argv) -> (returncode, stdout,
stderr)``, replaces Docker and Trivy. Every other path stays real: the wrapper
reads real lockfiles, parses real report files and writes a real ``summary.json``
in a temporary workspace. The final case spawns the script as a process to prove
the CLI contract without the seam.

The Trivy report fed to the seam is a **recorded capture**, not a hand-authored
payload. ``tests/fixtures/dependency_scan/uv-lock-trivy-0.77.0.json`` is the
unmodified output of the pinned scanner for a minimal uv project whose
``uv.lock`` carries ``jinja2==2.11.2`` and ``setuptools==65.0.0`` as direct
dependencies and ``pytest`` in ``[dependency-groups].dev``. It was captured
with::

    docker run --rm -v <project>:/scan:ro -v <cache>:/cache -v <out>:/out \
      ghcr.io/aquasecurity/trivy:0.77.0 fs --cache-dir /cache --scanners vuln \
      --format json --output /out/uv-lock.json --include-dev-deps /scan/uv.lock

Because the shape is the scanner's own, the projection assertions below fail if
the wrapper stops mapping a finding field, stops reading the ``Packages``
inventory, or filters by the wrong severity floor.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import types
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SCANNER_PATH = _REPO_ROOT / ".ai" / "tools" / "run_dependency_scan.py"
_RECORDED_REPORT = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "dependency_scan"
    / "uv-lock-trivy-0.77.0.json"
)

ProcessRunner = Callable[[Sequence[str]], tuple[int, str, str]]

# A far-future update instant keeps a fixture database "fresh" for the lifetime
# of the suite; a past one would make every fixture stale.
_FRESH_DB = {
    "Version": 2,
    "UpdatedAt": "2026-12-03T13:06:23.121645681Z",
    "NextUpdate": "2999-01-01T00:00:00.000000000Z",
    "DownloadedAt": "2026-12-03T14:38:32.798667337Z",
}


def _load_scanner() -> types.ModuleType:
    """Load the tracked scan wrapper from ``.ai/tools`` in-process."""
    spec = importlib.util.spec_from_file_location("run_dependency_scan", _SCANNER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(
            f"cannot load the dependency scan wrapper at {_SCANNER_PATH}"
        )
    module = importlib.util.module_from_spec(spec)
    # Dataclasses and pickling resolve their module by name; register it first.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def scanner() -> types.ModuleType:
    """Return the loaded wrapper module."""
    return _load_scanner()


class Workspace:
    """A disposable repository root and report directory for one test."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.repo = root / "repo"
        self.out = root / "out"
        self.cache = root / "cache"
        self.repo.mkdir(parents=True)
        (self.repo / "frontend").mkdir()
        self.out.mkdir()
        # The three tracked lockfiles. Their content is irrelevant to the
        # wrapper beyond existence and hashing; the report is what matters.
        (self.repo / "uv.lock").write_text(
            "version = 1\nrevision = 3\n", encoding="utf-8"
        )
        (self.repo / "package-lock.json").write_text(
            '{"lockfileVersion": 3, "packages": {}}\n', encoding="utf-8"
        )
        (self.repo / "frontend" / "package-lock.json").write_text(
            '{"lockfileVersion": 2, "packages": {}}\n', encoding="utf-8"
        )
        (self.repo / "package.json").write_text(
            json.dumps({"devDependencies": {"eslint": "9.0.0"}}), encoding="utf-8"
        )
        (self.repo / "frontend" / "package.json").write_text(
            json.dumps({"devDependencies": {"vite": "7.0.0"}}), encoding="utf-8"
        )
        (self.repo / "pyproject.toml").write_text(
            '[dependency-groups]\ndev = [\n    "pytest>=9.0.0",\n]\n',
            encoding="utf-8",
        )

    def summary(self) -> dict[str, Any]:
        """Return the parsed ``summary.json`` for this run."""
        return json.loads((self.out / "summary.json").read_text(encoding="utf-8"))


def _report() -> dict[str, Any]:
    """Load the recorded Trivy 0.77.0 report captured for the fixture project.

    The file is the scanner's own output; nothing in it is written to satisfy a
    test, so a report the wrapper misreads cannot silently look correct.
    """
    return json.loads(_RECORDED_REPORT.read_text(encoding="utf-8"))


def _fake_process(
    workspace: Workspace,
    *,
    report: Any = None,
    returncode: int = 0,
    stderr: str = "",
    write_report: bool = True,
    write_db: bool = True,
    db_metadata: dict[str, Any] | None = None,
    inspect_returncode: int = 0,
    inspect_payload: list[dict[str, Any]] | None = None,
    calls: list[list[str]] | None = None,
) -> ProcessRunner:
    """Return a process seam that fakes Git, Docker and Trivy deterministically."""

    def runner(argv: Sequence[str]) -> tuple[int, str, str]:
        args = list(argv)
        if calls is not None:
            calls.append(args)
        if args[:1] == ["git"] and "rev-parse" in args:
            return 0, "abc1234\n", ""
        if args[:1] == ["git"] and "status" in args:
            return 0, "", ""
        if args[:2] == ["docker", "info"]:
            return (
                0,
                json.dumps({
                    "Driver": "overlayfs",
                    "DriverStatus": [["driver-type", "io.containerd.snapshotter.v1"]],
                }),
                "",
            )
        if args[:3] == ["docker", "image", "inspect"]:
            if inspect_returncode != 0:
                return inspect_returncode, "", "No such image"
            payload = inspect_payload or [
                {
                    "Id": "sha256:" + "a" * 64,
                    "RepoDigests": ["mkobi/app@sha256:" + "a" * 64],
                }
            ]
            return 0, json.dumps(payload), ""
        if "run" in args and "--output" in args:
            output = args[args.index("--output") + 1]
            name = output.rsplit("/", 1)[-1]
            if write_report:
                content = (
                    report
                    if isinstance(report, str)
                    else json.dumps(report if report is not None else _report())
                )
                (workspace.out / name).write_text(content, encoding="utf-8")
            if write_db:
                db_dir = workspace.cache / "db"
                db_dir.mkdir(parents=True, exist_ok=True)
                (db_dir / "metadata.json").write_text(
                    json.dumps(db_metadata or _FRESH_DB), encoding="utf-8"
                )
                (db_dir / "trivy.db").write_bytes(b"database")
            return returncode, "", stderr
        return 0, "", ""

    return runner


def _run(
    scanner: types.ModuleType,
    workspace: Workspace,
    runner: ProcessRunner,
    *extra: str,
) -> int:
    """Run the wrapper against the workspace and return its exit code."""
    argv = ["-Output", str(workspace.out), *extra]
    return scanner.main(
        argv,
        process_runner=runner,
        repo_root=workspace.repo,
        cache_dir=workspace.cache,
    )


class TestDependencyScanExitContract:
    """Each case pins one exit path and the matching summary verdict."""

    def test_high_finding_exits_one_and_reports_findings(
        self, scanner: types.ModuleType, tmp_path: Path
    ) -> None:
        workspace = Workspace(tmp_path)
        runner = _fake_process(workspace, report=_report())
        assert _run(scanner, workspace, runner) == 1
        summary = workspace.summary()
        assert summary["verdict"] == "findings"
        assert summary["exit_code"] == 1
        target = summary["targets"][0]
        assert target["status"] == "findings"
        assert target["finding_count"] == 3
        # Only the HIGH findings clear the default floor; the capture also holds
        # MEDIUM and LOW records that must not become findings.
        assert {finding["vulnerability_id"] for finding in target["findings"]} == {
            "CVE-2022-40897",
            "CVE-2024-6345",
            "CVE-2025-47273",
        }
        first = target["findings"][0]
        assert first["severity"] == "HIGH"
        assert first["vulnerability_id"] == "CVE-2022-40897"
        assert first["package"] == "setuptools"
        assert first["installed_version"] == "65.0.0"
        assert first["fixed_version"] == "65.5.1"
        assert first["title"]
        # The package inventory is projected from the same recorded report; the
        # declared dev dependency is proved detected, not assumed.
        assert target["dev_dependency"] == {
            "manifest": "pyproject.toml",
            "candidate": "pytest",
            "detected": True,
            "declared_count": 1,
        }

    def test_findings_below_the_severity_floor_are_clean(
        self, scanner: types.ModuleType, tmp_path: Path
    ) -> None:
        workspace = Workspace(tmp_path)
        recorded = _report()
        # The capture carries nine findings; "clean" must come from the floor,
        # never from an empty report.
        assert recorded["Results"][0]["Vulnerabilities"]
        runner = _fake_process(workspace, report=recorded)
        assert _run(scanner, workspace, runner, "-Severity", "CRITICAL") == 0
        summary = workspace.summary()
        assert summary["verdict"] == "clean"
        assert summary["exit_code"] == 0
        assert summary["db"]["status"] == "fresh"
        assert summary["daemon"]["driver_type"] == "io.containerd.snapshotter.v1"
        assert summary["git_worktree_clean"] is True
        assert summary["release_identity_note"]
        target = summary["targets"][0]
        assert target["status"] == "clean"
        assert target["findings"] == []
        assert target["finding_count"] == 0
        assert target["dev_dependency"]["detected"] is True

    def test_scanner_failure_exits_two(
        self, scanner: types.ModuleType, tmp_path: Path
    ) -> None:
        workspace = Workspace(tmp_path)
        runner = _fake_process(workspace, returncode=1, stderr="scan failed")
        assert _run(scanner, workspace, runner) == 2
        summary = workspace.summary()
        assert summary["verdict"] == "unavailable"
        assert summary["exit_code"] == 2

    def test_success_without_report_exits_two(
        self, scanner: types.ModuleType, tmp_path: Path
    ) -> None:
        workspace = Workspace(tmp_path)
        runner = _fake_process(workspace, write_report=False)
        assert _run(scanner, workspace, runner) == 2
        summary = workspace.summary()
        assert summary["verdict"] == "unavailable"
        assert any(t["error"] == "report_missing" for t in summary["targets"])

    def test_truncated_report_exits_two(
        self, scanner: types.ModuleType, tmp_path: Path
    ) -> None:
        workspace = Workspace(tmp_path)
        runner = _fake_process(workspace, report='{"SchemaVersion": 2, "Results": [')
        assert _run(scanner, workspace, runner) == 2
        summary = workspace.summary()
        assert summary["verdict"] == "unavailable"
        assert any(t["error"] == "report_unparseable" for t in summary["targets"])

    def test_missing_db_metadata_exits_two(
        self, scanner: types.ModuleType, tmp_path: Path
    ) -> None:
        workspace = Workspace(tmp_path)
        runner = _fake_process(workspace, write_db=False)
        assert _run(scanner, workspace, runner) == 2
        summary = workspace.summary()
        assert summary["verdict"] == "unavailable"
        assert summary["db"]["status"] == "missing"

    def test_unresolvable_image_exits_two_naming_the_ref(
        self, scanner: types.ModuleType, tmp_path: Path
    ) -> None:
        workspace = Workspace(tmp_path)
        runner = _fake_process(workspace, inspect_returncode=1)
        assert _run(scanner, workspace, runner, "-Images", "mkobi/nginx:local") == 2
        summary = workspace.summary()
        assert summary["verdict"] == "unavailable"
        assert "mkobi/nginx:local" in json.dumps(summary)

    def test_offline_with_empty_cache_exits_two(
        self, scanner: types.ModuleType, tmp_path: Path
    ) -> None:
        workspace = Workspace(tmp_path)
        calls: list[list[str]] = []
        runner = _fake_process(workspace, calls=calls)
        assert _run(scanner, workspace, runner, "-Offline") == 2
        summary = workspace.summary()
        assert summary["verdict"] == "unavailable"
        assert summary["db"]["status"] == "offline_unavailable"
        # The DB guard fires before any scanner invocation: nothing can be
        # mistaken for a completed scan against an absent database.
        assert not any("run" in call for call in calls)

    def test_missing_lockfile_is_a_usage_error(
        self, scanner: types.ModuleType, tmp_path: Path
    ) -> None:
        workspace = Workspace(tmp_path)
        (workspace.repo / "uv.lock").unlink()
        runner = _fake_process(workspace)
        assert _run(scanner, workspace, runner) == 3

    def test_empty_images_argument_is_a_process_usage_error(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(_SCANNER_PATH), "--images", ""],
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 3, completed.stderr
