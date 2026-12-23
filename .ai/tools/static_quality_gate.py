r"""Bounded frontend static-quality comparison against the reviewed manifest.

This is the callable checker behind the canonical ``.\Makefile.ps1
static-quality`` host target (task 516). The 514 static-quality tools produce
machine-readable reports:

* ``knip`` (pinned 6.57.0, NODE reporter ``json``) reports unused files,
  dependencies, devDependencies, exports and types for ``frontend/``;
* ``jscpd`` (pinned 5.4.4, JSON reporter) reports clone pairs at 20 lines /
  100 tokens across ``src/mkobi`` and ``frontend/src``.

The checker compares the *blocking* tool findings with the single committed
exception manifest ``tests/fixtures/static_quality_exceptions.json``:

* knip blocking categories are ``files``, ``dependencies`` and
  ``devDependencies``. ``exports`` and ``types`` stay advisory (counted, never
  failing). The reviewed baseline is 1 unused file and 0 unused dependencies;
  a new unused file or dependency is an unlisted violation.
* jscpd clone pairs are matched to the reviewed baseline by a content
  fingerprint (format, exact normalized fragment, line/token lengths and kind)
  together with the normalized pair of involved repository-relative paths.
  Each reviewed identity may match at most one report occurrence, so a fourth
  occurrence in a reviewed pair, a replayed duplicate, a changed fragment at
  constant count, an unreviewed same-file clone and a new pair all fail. A
  genuine reduction (fewer occurrences or fewer reviewed pairs) passes; the
  reviewed entries themselves are preserved and may only be reduced through a
  reviewed manifest change.

Manifest schema, metadata, expiry and path validation reuse the existing 514
logic in ``tests/test_architecture_hygiene.py`` instead of duplicating it.

Exit contract: ``0`` clean, ``1`` findings (unlisted violation or stale
entry), ``2`` unavailable/invalid tool report, ``3`` usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
_HYGIENE_MODULE_PATH = _REPO_ROOT / "tests" / "test_architecture_hygiene.py"

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_UNAVAILABLE = 2
EXIT_USAGE = 3

MAX_REPORT_BYTES = 8 * 1024 * 1024

_FRONTEND_GATE = "frontend-static-quality"
_KNIP_FILE_RULE = "knip-unused-file"
_JSCPD_CLONE_RULE = "jscpd-clone-pair"
_CLONE_FINGERPRINT_RE = re.compile(r"^[0-9a-f]{16}$")

#: knip issue categories that are blocking per the approved 2026-12-21 scope.
_BLOCKING_DEPENDENCY_CATEGORIES = ("dependencies", "devDependencies")
_KNOWN_KNIP_ISSUE_FIELDS = frozenset({
    "file",
    "files",
    "dependencies",
    "devDependencies",
    "exports",
    "types",
})
_KNIP_PATH_PREFIX = "frontend/"


def _load_hygiene_module() -> Any:
    """Load the 514 pure-AST hygiene module (imports no ``mkobi`` module)."""
    name = "mkobi_static_quality_hygiene_contract"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, _HYGIENE_MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {_HYGIENE_MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@dataclass(frozen=True)
class FrontendStaticQualityResult:
    """Outcome of one knip/jscpd report comparison."""

    problems: tuple[str, ...]
    observed_knip_files: tuple[str, ...]
    observed_knip_dependencies: tuple[str, ...]
    advisory_exports: int
    advisory_types: int
    observed_clone_pairs: tuple[tuple[str, ...], ...]
    matched_manifest_entries: int

    @property
    def passed(self) -> bool:
        return not self.problems


@dataclass(frozen=True)
class _CloneOccurrence:
    """One observed jscpd clone occurrence with its reviewed content identity."""

    paths: tuple[str, ...]
    fingerprint: str
    lines: int
    tokens: int


def _jscpd_clone_fingerprint(
    *,
    format_name: str,
    fragment: str,
    lines: int,
    tokens: int,
    kind: str | None = None,
) -> str:
    """Return the reviewed content fingerprint of one jscpd clone occurrence.

    The fragment identity excludes absolute line positions so normal line drift
    does not invalidate a reviewed clone; it includes the language format,
    normalized fragment text, line/token lengths and clone kind. The reviewed
    path pair is matched separately and each identity matches at most once.
    """
    normalized_fragment = fragment.replace("\r\n", "\n").replace("\r", "\n")
    payload = json.dumps(
        {
            "format": format_name,
            "fragment": normalized_fragment,
            "kind": kind,
            "lines": lines,
            "tokens": tokens,
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def _normalise_path(value: object, prefix: str) -> str | None:
    """Return a safe repo-relative POSIX path, or None when the shape is bad."""
    if not isinstance(value, str):
        return None
    text = value.strip().replace("\\", "/")
    if not text or len(text) > 1024:
        return None
    while text.startswith("./"):
        text = text[2:]
    if prefix and not text.startswith(prefix):
        text = f"{prefix}{text}"
    if text.startswith("/") or ":" in text:
        return None
    segments = text.split("/")
    if any(segment in ("", ".", "..") for segment in segments):
        return None
    return text


def _json_mapping(
    value: object, label: str, problems: list[str]
) -> Mapping[str, Any] | None:
    if not isinstance(value, Mapping):
        problems.append(f"malformed {label}: expected a JSON object")
        return None
    return value


def _json_list(value: object, label: str, problems: list[str]) -> Sequence[Any]:
    if not isinstance(value, list):
        problems.append(f"malformed {label}: expected a JSON array")
        return ()
    return value


def _knip_findings(
    report: object,
    *,
    prefix: str,
    problems: list[str],
) -> tuple[list[str], list[str], int, int]:
    """Return ``(unused_files, unused_dependencies, exports, types)``."""
    document = _json_mapping(report, "knip report", problems)
    if document is None:
        return [], [], 0, 0
    suppressed = document.get("suppressed", [])
    if suppressed:
        problems.append(
            "knip report carries suppressed findings; suppressions are not "
            "permitted, use the reviewed exception manifest"
        )
    issues = _json_list(document.get("issues"), "knip report.issues", problems)
    unused_files: list[str] = []
    unused_dependencies: list[str] = []
    exports = 0
    types = 0
    for index, raw_issue in enumerate(issues):
        issue = _json_mapping(raw_issue, f"knip issue[{index}]", problems)
        if issue is None:
            continue
        for key, value in issue.items():
            if key not in _KNOWN_KNIP_ISSUE_FIELDS and value:
                problems.append(
                    f"unexpected knip issue category {key!r} in issue[{index}]"
                )
        file_value = issue.get("file")
        issue_file = _normalise_path(file_value, prefix) if file_value else None

        for raw_file in _json_list(
            issue.get("files", []), f"knip issue[{index}].files", problems
        ):
            item = _json_mapping(raw_file, f"knip issue[{index}].files item", problems)
            if item is None:
                continue
            path = _normalise_path(item.get("name") or issue_file, prefix)
            if path is None:
                problems.append(f"malformed knip unused-file entry in issue[{index}]")
                continue
            unused_files.append(path)

        for category in _BLOCKING_DEPENDENCY_CATEGORIES:
            for raw_dep in _json_list(
                issue.get(category, []),
                f"knip issue[{index}].{category}",
                problems,
            ):
                item = _json_mapping(
                    raw_dep, f"knip issue[{index}].{category} item", problems
                )
                if item is None:
                    continue
                name = item.get("name")
                if not isinstance(name, str) or not name.strip():
                    problems.append(
                        f"malformed knip {category} entry in issue[{index}]"
                    )
                    continue
                location = issue_file or "frontend/package.json"
                unused_dependencies.append(f"{category}:{name.strip()} ({location})")

        exports += len(
            _json_list(
                issue.get("exports", []), f"knip issue[{index}].exports", problems
            )
        )
        types += len(
            _json_list(issue.get("types", []), f"knip issue[{index}].types", problems)
        )
    return sorted(set(unused_files)), sorted(set(unused_dependencies)), exports, types


def _manifest_path_identities(
    entries: Sequence[Any],
    *,
    rule: str,
    problems: list[str],
) -> list[tuple[str, ...]]:
    """Return the normalized path identities of one frontend manifest rule."""
    identities: list[tuple[str, ...]] = []
    for index, raw_entry in enumerate(entries):
        if not isinstance(raw_entry, Mapping):
            continue
        if raw_entry.get("gate") != _FRONTEND_GATE or raw_entry.get("rule") != rule:
            continue
        if rule == _KNIP_FILE_RULE:
            path = raw_entry.get("path")
            normalized = _normalise_path(path, "")
            if normalized is None:
                problems.append(
                    f"malformed {_FRONTEND_GATE}/{rule} entry[{index}] path"
                )
                continue
            identities.append((normalized,))
            continue
        paths = raw_entry.get("paths")
        if not isinstance(paths, list) or not paths:
            problems.append(f"malformed {_FRONTEND_GATE}/{rule} entry[{index}] paths")
            continue
        normalized_paths = [_normalise_path(item, "") for item in paths]
        if any(item is None for item in normalized_paths):
            problems.append(f"malformed {_FRONTEND_GATE}/{rule} entry[{index}] paths")
            continue
        identities.append(
            tuple(sorted({item for item in normalized_paths if item is not None}))
        )
    return identities


def _manifest_clone_identities(
    entries: Sequence[Any],
    *,
    problems: list[str],
) -> list[tuple[str, tuple[str, ...]]]:
    """Return ``(fingerprint, paths)`` reviewed clone identities."""
    identities: list[tuple[str, tuple[str, ...]]] = []
    for index, raw_entry in enumerate(entries):
        if not isinstance(raw_entry, Mapping):
            continue
        if (
            raw_entry.get("gate") != _FRONTEND_GATE
            or raw_entry.get("rule") != _JSCPD_CLONE_RULE
        ):
            continue
        fingerprint = raw_entry.get("fingerprint")
        if not isinstance(fingerprint, str) or not _CLONE_FINGERPRINT_RE.fullmatch(
            fingerprint
        ):
            problems.append(
                f"malformed {_FRONTEND_GATE}/{_JSCPD_CLONE_RULE} "
                f"entry[{index}] fingerprint"
            )
            continue
        paths = raw_entry.get("paths")
        if not isinstance(paths, list) or not 1 <= len(paths) <= 2:
            problems.append(
                f"malformed {_FRONTEND_GATE}/{_JSCPD_CLONE_RULE} entry[{index}] paths"
            )
            continue
        normalized_paths = [_normalise_path(item, "") for item in paths]
        if any(item is None for item in normalized_paths):
            problems.append(
                f"malformed {_FRONTEND_GATE}/{_JSCPD_CLONE_RULE} entry[{index}] paths"
            )
            continue
        normalized = tuple(
            sorted({item for item in normalized_paths if item is not None})
        )
        if not normalized:
            problems.append(
                f"malformed {_FRONTEND_GATE}/{_JSCPD_CLONE_RULE} entry[{index}] paths"
            )
            continue
        identities.append((fingerprint, normalized))
    return identities


def _jscpd_pairs(
    report: object,
    *,
    prefix: str,
    problems: list[str],
) -> list[_CloneOccurrence]:
    """Return the reviewed-identity occurrence for each observed clone pair."""
    document = _json_mapping(report, "jscpd report", problems)
    if document is None:
        return []
    duplicates = _json_list(
        document.get("duplicates"), "jscpd report.duplicates", problems
    )
    occurrences: list[_CloneOccurrence] = []
    for index, raw_duplicate in enumerate(duplicates):
        duplicate = _json_mapping(raw_duplicate, f"jscpd duplicate[{index}]", problems)
        if duplicate is None:
            continue
        names: list[str] = []
        for side in ("firstFile", "secondFile"):
            file_doc = _json_mapping(
                duplicate.get(side), f"jscpd duplicate[{index}].{side}", problems
            )
            if file_doc is None:
                continue
            path = _normalise_path(file_doc.get("name"), prefix)
            if path is None:
                problems.append(f"malformed jscpd duplicate[{index}].{side} file path")
                continue
            names.append(path)
        if len(names) != 2:
            continue
        format_value = duplicate.get("format")
        if not isinstance(format_value, str) or not format_value.strip():
            problems.append(f"malformed jscpd duplicate[{index}].format")
            continue
        fragment = duplicate.get("fragment")
        if not isinstance(fragment, str) or not fragment:
            problems.append(f"malformed jscpd duplicate[{index}].fragment")
            continue
        lines = duplicate.get("lines")
        if not isinstance(lines, int) or isinstance(lines, bool) or lines < 0:
            problems.append(f"malformed jscpd duplicate[{index}].lines")
            continue
        tokens = duplicate.get("tokens")
        if not isinstance(tokens, int) or isinstance(tokens, bool) or tokens < 0:
            problems.append(f"malformed jscpd duplicate[{index}].tokens")
            continue
        kind_value = duplicate.get("kind")
        kind = kind_value if isinstance(kind_value, str) else None
        fingerprint = _jscpd_clone_fingerprint(
            format_name=format_value.strip(),
            fragment=fragment,
            lines=lines,
            tokens=tokens,
            kind=kind,
        )
        occurrences.append(
            _CloneOccurrence(
                paths=tuple(sorted(set(names))),
                fingerprint=fingerprint,
                lines=lines,
                tokens=tokens,
            )
        )
    return occurrences


def _clone_description(
    identity: tuple[str, ...], lines: int | None, tokens: int | None
) -> str:
    if len(identity) == 1:
        subject = f"{identity[0]} (intra-file)"
    else:
        subject = " <-> ".join(identity)
    details: list[str] = []
    if lines is not None:
        details.append(f"{lines} lines")
    if tokens is not None:
        details.append(f"{tokens} tokens")
    suffix = f" ({', '.join(details)})" if details else ""
    return f"{subject}{suffix}"


def evaluate_frontend_static_quality(
    *,
    repo_root: Path,
    knip_report: object,
    jscpd_report: object,
    manifest_entries: Sequence[Any] | None = None,
    today: date | None = None,
    knip_path_prefix: str = _KNIP_PATH_PREFIX,
    clone_path_prefix: str = "",
) -> FrontendStaticQualityResult:
    """Compare knip/jscpd reports with the reviewed exception manifest."""
    problems: list[str] = []
    hygiene = _load_hygiene_module()
    effective_today = today or date.today()
    raw_manifest: Any = None
    if manifest_entries is None:
        try:
            raw_manifest = hygiene._load_manifest(repo_root)
        except (OSError, ValueError, TypeError) as error:
            problems.append(f"exception manifest is unreadable: {type(error).__name__}")
            entries: list[Any] = []
        else:
            if (
                isinstance(raw_manifest, Mapping)
                and raw_manifest.get("schema_version") != 1
            ):
                problems.append("exception manifest schema_version must be 1")
            entries = list(hygiene._manifest_entries(raw_manifest))
    else:
        entries = list(manifest_entries)
    problems.extend(
        hygiene._manifest_schema_problems(entries, repo_root, effective_today)
    )

    unused_files, unused_dependencies, exports, types = _knip_findings(
        knip_report, prefix=knip_path_prefix, problems=problems
    )
    for dependency in unused_dependencies:
        problems.append(f"unlisted knip blocking dependency finding: {dependency}")
    knip_manifest = _manifest_path_identities(
        entries, rule=_KNIP_FILE_RULE, problems=problems
    )
    expected_knip: set[tuple[str, ...]] = set()
    for identity in knip_manifest:
        if identity in expected_knip:
            problems.append(
                f"duplicate knip-unused-file manifest baseline: {identity[0]}"
            )
        expected_knip.add(identity)
    observed_knip = {(path,) for path in unused_files}
    for (path,) in sorted(observed_knip - expected_knip):
        problems.append(f"unlisted knip unused file: {path}")
    for (path,) in sorted(expected_knip - observed_knip):
        problems.append(f"stale knip-unused-file exception: {path}")

    observed_clone_records = _jscpd_pairs(
        jscpd_report, prefix=clone_path_prefix, problems=problems
    )
    clone_manifest_records = _manifest_clone_identities(entries, problems=problems)
    clone_manifest_counts: dict[tuple[str, tuple[str, ...]], int] = {}
    for fingerprint, paths in clone_manifest_records:
        identity = (fingerprint, paths)
        if identity in clone_manifest_counts:
            problems.append(
                "duplicate jscpd-clone-pair manifest baseline: "
                f"{fingerprint} " + " <-> ".join(paths)
            )
        clone_manifest_counts[identity] = 1
    manifest_path_pairs = {paths for _fingerprint, paths in clone_manifest_counts}
    remaining_clone_identities = dict(clone_manifest_counts)
    matched_clone_occurrences = 0
    for occurrence in observed_clone_records:
        identity = (occurrence.fingerprint, occurrence.paths)
        if remaining_clone_identities.get(identity, 0) > 0:
            remaining_clone_identities[identity] -= 1
            matched_clone_occurrences += 1
            continue
        description = _clone_description(
            occurrence.paths, occurrence.lines, occurrence.tokens
        )
        if identity in clone_manifest_counts:
            problems.append(
                "duplicate jscpd clone occurrence of reviewed baseline: "
                f"{description} (fingerprint {occurrence.fingerprint})"
            )
        elif occurrence.paths in manifest_path_pairs:
            problems.append(
                "unlisted jscpd clone fragment in reviewed pair: "
                f"{description} (fingerprint {occurrence.fingerprint})"
            )
        else:
            problems.append("unlisted jscpd clone pair: " + description)
    observed_clone_pairs = tuple(
        sorted({occurrence.paths for occurrence in observed_clone_records})
    )

    matched = len(observed_knip & expected_knip) + matched_clone_occurrences
    return FrontendStaticQualityResult(
        problems=tuple(dict.fromkeys(problems)),
        observed_knip_files=tuple(
            sorted(observed_knip_path for (observed_knip_path,) in observed_knip)
        ),
        observed_knip_dependencies=tuple(unused_dependencies),
        advisory_exports=exports,
        advisory_types=types,
        observed_clone_pairs=observed_clone_pairs,
        matched_manifest_entries=matched,
    )


def _parse_finite_json(raw: bytes, label: str) -> object:
    def reject_constant(token: str) -> Any:
        raise ValueError(f"non-finite JSON number {token} in {label}")

    return json.loads(raw.decode("utf-8"), parse_constant=reject_constant)


def _load_report(path_text: str, label: str) -> tuple[object | None, str | None]:
    path = Path(path_text)
    try:
        raw = path.read_bytes()
    except OSError as error:
        return None, f"{label} is unreadable: {type(error).__name__}"
    if len(raw) > MAX_REPORT_BYTES:
        return None, f"{label} exceeds the bounded report size"
    try:
        return _parse_finite_json(raw, label), None
    except (UnicodeDecodeError, ValueError, RecursionError) as error:
        return None, f"{label} is not valid JSON: {type(error).__name__}"


def _write_line(text: str) -> None:
    sys.stdout.write(text + "\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="static_quality_gate.py",
        description=(
            "Compare knip and jscpd tool reports with the reviewed "
            "static-quality exception manifest."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="Check knip and jscpd reports")
    check.add_argument("--repo-root", default=str(_REPO_ROOT))
    check.add_argument("--knip-report", required=True)
    check.add_argument("--jscpd-report", required=True)
    check.add_argument("--today", default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = _build_parser().parse_args(list(argv) if argv is not None else None)
    except SystemExit as error:  # argparse usage
        return EXIT_USAGE if error.code else EXIT_OK
    if args.command != "check":
        _write_line("static-quality gate: unknown command")
        return EXIT_USAGE
    repo_root = Path(args.repo_root).resolve()
    if not repo_root.is_dir():
        _write_line(
            f"[FAIL] static-quality: repo root is not a directory: {args.repo_root}"
        )
        return EXIT_USAGE
    try:
        today = date.fromisoformat(args.today) if args.today else date.today()
    except ValueError:
        _write_line(
            f"[FAIL] static-quality: --today is not an ISO date: {args.today!r}"
        )
        return EXIT_USAGE

    unavailable: list[str] = []
    knip_report, knip_error = _load_report(args.knip_report, "knip report")
    if knip_error is not None:
        unavailable.append(knip_error)
    jscpd_report, jscpd_error = _load_report(args.jscpd_report, "jscpd report")
    if jscpd_error is not None:
        unavailable.append(jscpd_error)
    if unavailable:
        for problem in unavailable:
            _write_line(f"[UNAVAILABLE] static-quality: {problem}")
        return EXIT_UNAVAILABLE

    result = evaluate_frontend_static_quality(
        repo_root=repo_root,
        knip_report=knip_report,
        jscpd_report=jscpd_report,
        today=today,
    )
    for problem in result.problems:
        _write_line(f"[FAIL] static-quality: {problem}")
    _write_line(
        "static-quality frontend: "
        f"knip unused_files={len(result.observed_knip_files)} "
        f"unused_dependencies={len(result.observed_knip_dependencies)} "
        f"advisory_exports={result.advisory_exports} "
        f"advisory_types={result.advisory_types}; "
        f"jscpd clone_pairs={len(result.observed_clone_pairs)} "
        f"matched_manifest_entries={result.matched_manifest_entries}; "
        f"verdict: {len(result.problems)} fail"
    )
    return EXIT_OK if result.passed else EXIT_FINDINGS


if __name__ == "__main__":  # pragma: no cover - CLI entry
    raise SystemExit(main())
