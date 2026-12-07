"""Contract tests for the Renovate report classifier.

``.ai/tools/renovate_report.py`` exists because Renovate's exit code cannot
distinguish "no updates available" from "the lookups never happened": a
``--dry-run=lookup`` run exits ``0`` for a candidate, for zero updates and for a
failed lookup alike, and an extract-mode report omits the ``updates`` key
entirely. The classifier turns the structured report into one of four states, so
every case here asserts both the process exit code and the ``verdict`` recorded
in the machine-readable output.

The classifier is loaded with ``importlib.util.spec_from_file_location`` (the
same recipe ``tests/test_dependency_scan.py`` uses for the scan wrapper). Every
payload is a trimmed copy of the real report schema:

``repositories.<name>.packageFiles.<manager>[].deps[]`` with
``updates``/``warnings``/``currentVersion``/``skipReason`` on each dependency,
``problems`` on the report and on each repository, and an optional
``libYearsWithStatus`` summary.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import types
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_CLASSIFIER_PATH = _REPO_ROOT / ".ai" / "tools" / "renovate_report.py"


def _load_classifier() -> types.ModuleType:
    """Load the tracked classifier from ``.ai/tools`` in-process."""
    if not _CLASSIFIER_PATH.is_file():
        raise RuntimeError(
            f"missing the Renovate report classifier at {_CLASSIFIER_PATH}"
        )
    spec = importlib.util.spec_from_file_location("renovate_report", _CLASSIFIER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load the classifier at {_CLASSIFIER_PATH}")
    module = importlib.util.module_from_spec(spec)
    # Dataclasses resolve their module by name; register it before executing.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def classifier() -> types.ModuleType:
    """Return the loaded classifier module."""
    return _load_classifier()


def _dep(
    name: str,
    current_value: str,
    *,
    current_version: str | None = None,
    updates: list[dict[str, Any]] | None = None,
    warnings: list[dict[str, Any]] | None = None,
    looked_up: bool = True,
) -> dict[str, Any]:
    """Return one dependency record in the real report shape.

    ``looked_up=False`` reproduces the extract-mode artifact: Renovate writes
    ``depName``/``currentValue``/``datasource`` and omits ``updates`` entirely.
    """
    dep: dict[str, Any] = {
        "depName": name,
        "currentValue": current_value,
        "datasource": "npm",
    }
    if looked_up:
        dep["updates"] = list(updates or [])
        dep["warnings"] = list(warnings or [])
    if current_version is not None:
        dep["currentVersion"] = current_version
    return dep


def _report(
    deps: list[dict[str, Any]],
    *,
    problems: list[dict[str, Any]] | None = None,
    repo_problems: list[dict[str, Any]] | None = None,
    package_files: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return one local-platform report containing ``deps``."""
    repository: dict[str, Any] = {
        "problems": list(repo_problems or []),
        "branches": [],
    }
    if package_files is None:
        repository["packageFiles"] = {
            "npm": [{"packageFile": "package.json", "deps": deps}]
        }
    else:
        repository["packageFiles"] = package_files
    return {"problems": list(problems or []), "repositories": {"local": repository}}


def _run(
    classifier: types.ModuleType,
    directory: Path,
    payload: Any,
    *,
    report_name: str = "renovate-report.json",
) -> tuple[int, str, dict[str, Any]]:
    """Run the CLI over ``payload`` and return ``(exit, summary, verdict json)``."""
    report_path = directory / report_name
    summary_path = directory / "summary.md"
    json_path = directory / "verdict.json"
    if isinstance(payload, str):
        report_path.write_text(payload, encoding="utf-8")
    elif payload is not None:
        report_path.write_text(json.dumps(payload), encoding="utf-8")

    exit_code = classifier.main([
        "--report",
        str(report_path),
        "--summary",
        str(summary_path),
        "--json-out",
        str(json_path),
    ])

    summary = summary_path.read_text(encoding="utf-8") if summary_path.is_file() else ""
    recorded = json.loads(json_path.read_text(encoding="utf-8"))
    return exit_code, summary, recorded


def test_candidates_are_actionable(
    classifier: types.ModuleType, tmp_path: Path
) -> None:
    """One resolved update is an actionable candidate and exits 1."""
    payload = _report([
        _dep(
            "lodash",
            "4.17.20",
            current_version="4.17.20",
            updates=[
                {
                    "newVersion": "4.18.1",
                    "newValue": "4.18.1",
                    "updateType": "minor",
                    "branchName": "renovate/lodash-monorepo",
                }
            ],
        )
    ])

    exit_code, summary, recorded = _run(classifier, tmp_path, payload)

    assert exit_code == classifier.EXIT_CANDIDATES == 1
    assert recorded["verdict"] == "candidates"
    assert recorded["candidate_count"] == 1
    assert recorded["candidates"][0] == {
        "dep_name": "lodash",
        "current": "4.17.20",
        "candidate": "4.18.1",
        "update_type": "minor",
        "manager": "npm",
        "package_file": "package.json",
    }
    assert (
        "| `lodash` | `4.17.20` | `4.18.1` | `minor` | `npm` / `package.json` |"
        in summary
    )


def test_zero_updates_after_completed_lookups(
    classifier: types.ModuleType, tmp_path: Path
) -> None:
    """Empty ``updates`` and empty ``warnings`` is the only clean state."""
    payload = _report([
        _dep("lodash", "4.18.1", current_version="4.18.1", updates=[], warnings=[])
    ])

    exit_code, summary, recorded = _run(classifier, tmp_path, payload)

    assert exit_code == classifier.EXIT_CLEAN == 0
    assert recorded["verdict"] == "zero_updates"
    assert recorded["looked_up"] == 1
    assert recorded["candidate_count"] == 0


def test_zero_dependencies_is_named_not_a_normal_zero_update_week(
    classifier: types.ModuleType, tmp_path: Path
) -> None:
    """Package files without dependencies stay advisory but say what happened."""
    payload = _report(
        [], package_files={"npm": [{"packageFile": "package.json", "deps": []}]}
    )

    exit_code, summary, recorded = _run(classifier, tmp_path, payload)

    assert exit_code == classifier.EXIT_CLEAN == 0
    assert recorded["verdict"] == "zero_updates"
    assert recorded["dependency_count"] == 0
    assert recorded["package_file_count"] == 1
    assert "no dependencies were extracted from 1 package file(s)" in recorded["detail"]
    assert "were looked up" not in recorded["detail"]
    assert "no dependencies were extracted from 1 package file(s)" in summary


def test_failed_lookup_is_unavailable_not_zero(
    classifier: types.ModuleType, tmp_path: Path
) -> None:
    """A lookup warning with no candidates must never read as a clean week."""
    payload = _report([
        _dep(
            "definitely-not-a-real-package-mkobi-xyz",
            "1.0.0",
            updates=[],
            warnings=[
                {
                    "topic": "lookup",
                    "message": (
                        "Failed to look up npm package "
                        "definitely-not-a-real-package-mkobi-xyz: no-result"
                    ),
                }
            ],
        )
    ])

    exit_code, summary, recorded = _run(classifier, tmp_path, payload)

    assert exit_code == classifier.EXIT_UNAVAILABLE == 2
    assert recorded["verdict"] == "unavailable"
    assert recorded["warning_count"] == 1
    assert "zero_updates" not in summary
    assert "Failed to look up npm package" in summary


def test_missing_updates_key_is_lookup_skipped(
    classifier: types.ModuleType, tmp_path: Path
) -> None:
    """An extract-mode report has no ``updates`` key; that is not zero updates."""
    payload = _report([_dep("lodash", "4.17.20", looked_up=False)])

    exit_code, summary, recorded = _run(classifier, tmp_path, payload)

    assert exit_code == classifier.EXIT_UNAVAILABLE == 2
    assert recorded["verdict"] == "lookup_skipped"
    assert recorded["not_looked_up"] == 1
    assert recorded["looked_up"] == 0


@pytest.mark.parametrize("level", ["repository", "report"])
def test_problems_are_config_errors(
    classifier: types.ModuleType, tmp_path: Path, level: str
) -> None:
    """A Renovate config problem is unavailable, wherever it is recorded."""
    problem = {"msg": "Repository has invalid config", "level": 50}
    payload = _report(
        [],
        problems=[problem] if level == "report" else None,
        repo_problems=[problem] if level == "repository" else None,
        package_files={},
    )

    exit_code, _, recorded = _run(classifier, tmp_path, payload)

    assert exit_code == classifier.EXIT_UNAVAILABLE == 2
    assert recorded["verdict"] == "config_error"
    assert recorded["problem_count"] == 1


def test_empty_package_files_is_not_extracted(
    classifier: types.ModuleType, tmp_path: Path
) -> None:
    """No package files means nothing was extracted, not that nothing is stale."""
    payload = _report([], package_files={})

    exit_code, _, recorded = _run(classifier, tmp_path, payload)

    assert exit_code == classifier.EXIT_UNAVAILABLE == 2
    assert recorded["verdict"] == "not_extracted"


def test_missing_report_is_unavailable(
    classifier: types.ModuleType, tmp_path: Path
) -> None:
    """An absent report is unavailable and still produces an artifact."""
    exit_code, summary, recorded = _run(classifier, tmp_path, None)

    assert exit_code == classifier.EXIT_UNAVAILABLE == 2
    assert recorded["verdict"] == "report_missing"
    assert "report_missing" in summary


def test_unparseable_report_is_unavailable(
    classifier: types.ModuleType, tmp_path: Path
) -> None:
    """A truncated report is unavailable and the CLI does not raise."""
    exit_code, _, recorded = _run(
        classifier, tmp_path, '{"problems": [', report_name="truncated.json"
    )

    assert exit_code == classifier.EXIT_UNAVAILABLE == 2
    assert recorded["verdict"] == "report_missing"


def test_candidates_with_failed_lookups_stay_visible_but_fail(
    classifier: types.ModuleType, tmp_path: Path
) -> None:
    """Candidates are published, and a partially failed lookup is never clean."""
    payload = _report([
        _dep(
            "lodash",
            "4.17.20",
            current_version="4.17.20",
            updates=[
                {
                    "newVersion": "4.18.1",
                    "newValue": "4.18.1",
                    "updateType": "minor",
                }
            ],
        ),
        _dep(
            "definitely-not-a-real-package-mkobi-xyz",
            "1.0.0",
            updates=[],
            warnings=[
                {
                    "topic": "lookup",
                    "message": (
                        "Failed to look up npm package "
                        "definitely-not-a-real-package-mkobi-xyz: no-result"
                    ),
                }
            ],
        ),
    ])

    exit_code, summary, recorded = _run(classifier, tmp_path, payload)

    assert exit_code == classifier.EXIT_UNAVAILABLE == 2
    assert recorded["verdict"] == "unavailable"
    assert recorded["candidate_count"] == 1
    assert "4.18.1" in summary
    assert "1 actionable candidate" in summary


def test_cli_reports_usage_and_missing_report_without_traceback(
    tmp_path: Path,
) -> None:
    """The process contract holds without the in-process seam."""
    missing = tmp_path / "absent.json"
    completed = subprocess.run(
        [
            sys.executable,
            str(_CLASSIFIER_PATH),
            "--report",
            str(missing),
            "--summary",
            str(tmp_path / "summary.md"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 2
    assert "Traceback" not in completed.stderr
    assert (tmp_path / "summary.md").is_file()

    usage = subprocess.run(
        [sys.executable, str(_CLASSIFIER_PATH)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert usage.returncode == 3
    assert "Traceback" not in usage.stderr
