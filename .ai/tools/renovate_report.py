"""Classify a Renovate local-platform report into a maintenance verdict.

Renovate's own exit code cannot separate the states that matter for a weekly
report-only check: a ``--dry-run=lookup`` run exits ``0`` when it resolved a
candidate, when it resolved nothing and when a lookup failed, and an
``--dry-run=extract`` run exits ``0`` after listing packages without looking up a
single version. This module reads the structured report that
``reportType=file`` + ``reportPath`` produce and derives one verdict per run:

===== ===========================================================
Code  Meaning
===== ===========================================================
0     every dependency was looked up and no update candidate exists
1     every dependency was looked up and at least one candidate exists
2     unavailable in any form: missing or unparseable report, Renovate
      config problem, nothing extracted, a dependency that was never
      looked up, or a failed lookup -- never a clean week
3     usage error (bad, empty or missing arguments)
===== ===========================================================

Precedence is ``2 -> 1 -> 0``. A dependency without an ``updates`` key was
never looked up, so an extract-mode report can never earn ``0``, and a
dependency with a non-empty ``warnings`` list is a failed lookup, so a partially
failed run publishes its candidates and still exits ``2``.

Only the report shape is load-bearing::

    {"problems": [...],
     "repositories": {"local": {
         "problems": [...],
         "packageFiles": {"npm": [{"packageFile": "package.json",
                                   "deps": [{"depName": "lodash",
                                             "currentValue": "4.17.20",
                                             "currentVersion": "4.17.20",
                                             "updates": [...],
                                             "warnings": [...]}]}]},
         "libYearsWithStatus": {...}}}}

Log text (``flattened updates found``), ``branches`` (always empty on the local
platform) and the Renovate exit code are deliberately never consulted.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Never

logger = logging.getLogger(__name__)

# Exit codes are part of the public contract shared with the workflow.
EXIT_CLEAN = 0
EXIT_CANDIDATES = 1
EXIT_UNAVAILABLE = 2
EXIT_USAGE = 3

JSON_SCHEMA_VERSION = 1


class Verdict(StrEnum):
    """Every terminal state of one report classification."""

    CANDIDATES = "candidates"
    ZERO_UPDATES = "zero_updates"
    UNAVAILABLE = "unavailable"
    LOOKUP_SKIPPED = "lookup_skipped"
    NOT_EXTRACTED = "not_extracted"
    CONFIG_ERROR = "config_error"
    REPORT_MISSING = "report_missing"


_EXIT_CODES: dict[Verdict, int] = {
    Verdict.CANDIDATES: EXIT_CANDIDATES,
    Verdict.ZERO_UPDATES: EXIT_CLEAN,
    Verdict.UNAVAILABLE: EXIT_UNAVAILABLE,
    Verdict.LOOKUP_SKIPPED: EXIT_UNAVAILABLE,
    Verdict.NOT_EXTRACTED: EXIT_UNAVAILABLE,
    Verdict.CONFIG_ERROR: EXIT_UNAVAILABLE,
    Verdict.REPORT_MISSING: EXIT_UNAVAILABLE,
}


class UsageError(Exception):
    """Raised when the caller supplied unusable arguments."""


class _UsageParser(argparse.ArgumentParser):
    """Argument parser that reports problems as :class:`UsageError`."""

    def error(self, message: str) -> Never:
        raise UsageError(message)


@dataclass(frozen=True)
class Candidate:
    """One actionable update entry for one dependency."""

    dep_name: str
    current: str
    candidate: str
    update_type: str
    manager: str
    package_file: str


@dataclass(frozen=True)
class Classification:
    """The verdict plus the evidence a reviewer needs to act on it."""

    verdict: Verdict
    exit_code: int
    detail: str
    candidates: tuple[Candidate, ...] = ()
    warnings: tuple[str, ...] = ()
    dependency_count: int = 0
    looked_up: int = 0
    not_looked_up: int = 0
    package_file_count: int = 0
    problem_count: int = 0
    repositories: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# Report traversal
# ---------------------------------------------------------------------------


def _as_mapping(value: Any) -> Mapping[str, Any]:
    """Return ``value`` when it is a mapping, otherwise an empty mapping."""
    return value if isinstance(value, Mapping) else {}


def _as_sequence(value: Any) -> list[Any]:
    """Return ``value`` when it is a list, otherwise an empty list."""
    return value if isinstance(value, list) else []


def _iter_package_files(
    report: Mapping[str, Any],
) -> Iterator[tuple[str, Mapping[str, Any]]]:
    """Yield ``(manager, package file record)`` for every extracted package file."""
    for repo in _as_mapping(report.get("repositories")).values():
        repository = _as_mapping(repo)
        for manager, files in _as_mapping(repository.get("packageFiles")).items():
            for entry in _as_sequence(files):
                yield str(manager), _as_mapping(entry)


def _iter_dependencies(
    report: Mapping[str, Any],
) -> Iterator[tuple[str, str, Mapping[str, Any]]]:
    """Yield ``(manager, package file name, dependency)`` for every dependency."""
    for manager, package_file in _iter_package_files(report):
        name = str(package_file.get("packageFile") or "")
        for dep in _as_sequence(package_file.get("deps")):
            yield manager, name, _as_mapping(dep)


def _problem_count(report: Mapping[str, Any]) -> int:
    """Return the number of config problems on the report and its repositories."""
    total = len(_as_sequence(report.get("problems")))
    for repo in _as_mapping(report.get("repositories")).values():
        total += len(_as_sequence(_as_mapping(repo).get("problems")))
    return total


def _warning_text(warning: Mapping[str, Any]) -> str:
    """Return the message of one dependency warning record."""
    message = warning.get("message") or warning.get("msg")
    return str(message) if message else "lookup warning without a message"


def _candidate_rows(
    manager: str, package_file: str, dep: Mapping[str, Any]
) -> list[Candidate]:
    """Return one row per ``updates`` entry of ``dep``."""
    dep_name = str(dep.get("depName") or package_file or "unknown")
    current = str(dep.get("currentVersion") or dep.get("currentValue") or "")
    rows: list[Candidate] = []
    for update in _as_sequence(dep.get("updates")):
        record = _as_mapping(update)
        target = record.get("newValue") or record.get("newVersion")
        rows.append(
            Candidate(
                dep_name=dep_name,
                current=current,
                candidate=str(target or ""),
                update_type=str(record.get("updateType") or ""),
                manager=manager,
                package_file=package_file,
            )
        )
    return rows


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------


def _decide(
    *,
    problem_count: int,
    package_file_count: int,
    dependency_count: int,
    not_looked_up: int,
    candidate_count: int,
    warning_count: int,
) -> tuple[Verdict, str]:
    """Return the ordered verdict and its one-line reason.

    The order is deliberate: a config problem makes every other number
    untrustworthy, an empty extraction is not a scan, a dependency without
    ``updates`` was never looked up, and a failed lookup is never clean even
    when other dependencies produced candidates.
    """
    if problem_count:
        return (
            Verdict.CONFIG_ERROR,
            f"{problem_count} Renovate config problem(s); the report is not trustworthy",
        )
    if package_file_count == 0:
        return (
            Verdict.NOT_EXTRACTED,
            "no package files were extracted; nothing was checked",
        )
    if not_looked_up:
        return (
            Verdict.LOOKUP_SKIPPED,
            f"{not_looked_up} of {dependency_count} dependencies carry no 'updates' "
            "key; the run extracted packages without looking up versions",
        )
    if warning_count and candidate_count:
        return (
            Verdict.UNAVAILABLE,
            f"{candidate_count} actionable candidate(s) found but {warning_count} "
            "lookup(s) failed; a partially failed lookup is never clean",
        )
    if warning_count:
        return (
            Verdict.UNAVAILABLE,
            f"{warning_count} lookup(s) failed and no candidate was resolved",
        )
    if candidate_count:
        return (
            Verdict.CANDIDATES,
            f"{candidate_count} actionable update candidate(s)",
        )
    if dependency_count == 0:
        return (
            Verdict.ZERO_UPDATES,
            f"no dependencies were extracted from {package_file_count} package "
            "file(s); review the report",
        )
    return (
        Verdict.ZERO_UPDATES,
        f"all {dependency_count} dependencies were looked up and none has an update",
    )


def classify_report(
    report: Mapping[str, Any] | None, *, source_error: str | None = None
) -> Classification:
    """Return the verdict for one parsed Renovate report.

    ``report`` is ``None`` when the artifact could not be read or parsed and
    ``source_error`` then explains why. Nothing is inferred from the file
    system, the Renovate exit code or the log stream.
    """
    if report is None or not isinstance(report, Mapping):
        return Classification(
            verdict=Verdict.REPORT_MISSING,
            exit_code=EXIT_UNAVAILABLE,
            detail=source_error or "the report is missing or is not a JSON object",
        )

    candidates: list[Candidate] = []
    warnings: list[str] = []
    dependency_count = 0
    looked_up = 0
    not_looked_up = 0

    for manager, package_file, dep in _iter_dependencies(report):
        dependency_count += 1
        if "updates" in dep:
            looked_up += 1
            candidates.extend(_candidate_rows(manager, package_file, dep))
        else:
            not_looked_up += 1
        for warning in _as_sequence(dep.get("warnings")):
            warnings.append(_warning_text(_as_mapping(warning)))

    package_file_count = sum(1 for _ in _iter_package_files(report))
    problem_count = _problem_count(report)
    verdict, detail = _decide(
        problem_count=problem_count,
        package_file_count=package_file_count,
        dependency_count=dependency_count,
        not_looked_up=not_looked_up,
        candidate_count=len(candidates),
        warning_count=len(warnings),
    )
    return Classification(
        verdict=verdict,
        exit_code=_EXIT_CODES[verdict],
        detail=detail,
        candidates=tuple(candidates),
        warnings=tuple(warnings),
        dependency_count=dependency_count,
        looked_up=looked_up,
        not_looked_up=not_looked_up,
        package_file_count=package_file_count,
        problem_count=problem_count,
        repositories=tuple(
            str(name) for name in _as_mapping(report.get("repositories"))
        ),
    )


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def _cell(value: str) -> str:
    """Return ``value`` safe for one markdown table cell."""
    return value.replace("|", "\\|").replace("\n", " ").strip() or "-"


def render_markdown(classification: Classification, *, report_label: str) -> str:
    """Render the classification as the reviewer-facing report."""
    lines = [
        "## Renovate update report",
        "",
        f"- Verdict: `{classification.verdict}` (exit {classification.exit_code})",
        f"- Report: `{report_label}`",
    ]
    if classification.repositories:
        lines.append(
            "- Repositories: "
            + ", ".join(f"`{name}`" for name in classification.repositories)
        )
    lines.extend([
        f"- Dependencies extracted: {classification.dependency_count} "
        f"({classification.looked_up} looked up, "
        f"{classification.not_looked_up} without lookup data)",
        f"- Package files: {classification.package_file_count}",
        f"- Actionable candidates: {len(classification.candidates)}",
        f"- Failed lookups: {len(classification.warnings)}",
        "",
    ])
    if classification.candidates:
        lines.extend([
            "| Dependency | Current | Candidate | Update type "
            "| Manager / package file |",
            "| --- | --- | --- | --- | --- |",
        ])
        for candidate in classification.candidates:
            lines.append(
                f"| `{_cell(candidate.dep_name)}` | `{_cell(candidate.current)}` "
                f"| `{_cell(candidate.candidate)}` | `{_cell(candidate.update_type)}` "
                f"| `{_cell(candidate.manager)}` / `{_cell(candidate.package_file)}` |"
            )
        lines.append("")
    if classification.warnings:
        lines.extend(["### Failed lookups", ""])
        lines.extend(f"- {warning}" for warning in classification.warnings)
        lines.append("")
    lines.append(
        f"Verdict: `{classification.verdict}` (exit {classification.exit_code}) "
        f"- {classification.detail}"
    )
    return "\n".join(lines) + "\n"


def render_json(classification: Classification, *, report_label: str) -> dict[str, Any]:
    """Return the machine-readable verdict document."""
    return {
        "schema_version": JSON_SCHEMA_VERSION,
        "verdict": str(classification.verdict),
        "exit_code": classification.exit_code,
        "detail": classification.detail,
        "report": report_label,
        "repositories": list(classification.repositories),
        "dependency_count": classification.dependency_count,
        "looked_up": classification.looked_up,
        "not_looked_up": classification.not_looked_up,
        "package_file_count": classification.package_file_count,
        "problem_count": classification.problem_count,
        "candidate_count": len(classification.candidates),
        "warning_count": len(classification.warnings),
        "candidates": [asdict(candidate) for candidate in classification.candidates],
        "warnings": list(classification.warnings),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def load_report(path: Path) -> tuple[Mapping[str, Any] | None, str | None]:
    """Return ``(report, error)``; ``report`` is ``None`` when unusable."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return None, f"cannot read {path}: {exc}"
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, f"{path} is not valid JSON: {exc}"
    if not isinstance(payload, Mapping):
        return None, f"{path} does not contain a JSON object"
    return payload, None


def _build_parser() -> _UsageParser:
    """Return the CLI parser."""
    parser = _UsageParser(
        prog="renovate_report.py",
        description="Classify a Renovate report into a maintenance verdict.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--report",
        dest="report",
        required=True,
        help="Path of the Renovate JSON report (reportType=file).",
    )
    parser.add_argument(
        "--summary",
        dest="summary",
        default=None,
        help="Write the markdown report here instead of stdout.",
    )
    parser.add_argument(
        "--json-out",
        dest="json_out",
        default=None,
        help="Write the machine-readable verdict here.",
    )
    return parser


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Parse ``argv`` and validate the derived values."""
    options = _build_parser().parse_args(argv)
    if not str(options.report).strip():
        raise UsageError("--report requires a path")
    return options


def _write_text(path: Path, text: str) -> None:
    """Write ``text`` with a fixed newline convention, creating parents."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _run(options: argparse.Namespace) -> int:
    """Classify one report, write the artifacts and return the exit code."""
    report_path = Path(options.report).expanduser()
    report, error = load_report(report_path)
    classification = classify_report(report, source_error=error)
    label = report_path.as_posix()

    markdown = render_markdown(classification, report_label=label)
    if options.summary:
        _write_text(Path(options.summary).expanduser(), markdown)
    else:
        # No logging call: the rendered report is this tool's product, and
        # logging would prefix every line with a level name.
        sys.stdout.write(markdown)
        sys.stdout.flush()
    if options.json_out:
        document = render_json(classification, report_label=label)
        _write_text(
            Path(options.json_out).expanduser(),
            json.dumps(document, indent=2) + "\n",
        )

    log = logger.info
    if classification.exit_code == EXIT_UNAVAILABLE:
        log = logger.error
    elif classification.exit_code == EXIT_CANDIDATES:
        log = logger.warning
    log(
        "Renovate report: %s (exit %d); %s",
        classification.verdict,
        classification.exit_code,
        classification.detail,
    )
    for warning in classification.warnings:
        logger.warning("failed lookup: %s", warning)
    return classification.exit_code


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return its process exit code."""
    try:
        options = _parse_args(argv)
    except UsageError as exc:
        logger.error("usage error: %s", exc)
        return EXIT_USAGE
    try:
        return _run(options)
    except Exception:  # noqa: BLE001 - the CLI must never crash into "clean"
        logger.exception("Renovate report classification failed unexpectedly")
        return EXIT_UNAVAILABLE


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(message)s",
        stream=sys.stderr,
    )
    raise SystemExit(main())
