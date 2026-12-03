"""Repeatable Trivy dependency and container-image scan.

This is the product behind ``.\\Makefile.ps1 scan``. It scans the three tracked
lockfiles and any caller-supplied image references with a pinned Trivy container
image and writes attributable reports:

* ``<out>/<target>.json`` -- the raw Trivy JSON report, one per target
* ``<out>/summary.json`` -- scanner identity, database freshness, per-target
  verdicts, image identities, lockfile hashes and the final verdict
* ``<out>/summary.md`` -- the same result rendered for a human reviewer

The exit contract is the reason this file exists:

===== ===========================================================
Code  Meaning
===== ===========================================================
0     every target completed and no finding reached ``-Severity``
1     every target completed and at least one finding reached it
2     unavailable: scanner, database, report, image or lockfile
      problem -- never a clean result
3     usage error (bad, empty or missing arguments)
===== ===========================================================

Precedence is ``2 -> 1 -> 0``. No path returns ``0`` without a parsed report
and fresh-enough advisory-database metadata: an empty scanner result is not
evidence of a clean scan.

Trivy 0.77.0 does not put the database block into the JSON report (``Metadata``
is absent for filesystem scans and ``Metadata.DB`` is null for image scans), so
freshness is read from the cache's ``db/metadata.json`` that the scanner itself
writes. The exact keys are recorded in ``summary.json`` and are not assumed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# The pinned scanner image. The digest is the multi-platform index digest that
# was resolved and pulled while this task was implemented; the platform manifest
# is selected by the Docker daemon. ``-TrivyImage`` exists only for a documented
# future bump and the effective value is echoed into ``summary.json``.
TRIVY_IMAGE = (
    "ghcr.io/aquasecurity/trivy:0.77.0"
    "@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36"
)

# The three tracked lockfiles. A missing one is a usage error, never a skipped
# target: silently scanning two of three locks would look clean.
DEFAULT_LOCKFILES: tuple[str, ...] = (
    "uv.lock",
    "package-lock.json",
    "frontend/package-lock.json",
)

DEFAULT_SEVERITY = "HIGH,CRITICAL"

# Stable cache location so repeated runs reuse the downloaded advisory database.
DEFAULT_CACHE_DIR = Path(".ai/tmp/scan/trivy-cache")

# Exit codes are part of the public contract.
EXIT_CLEAN = 0
EXIT_FINDINGS = 1
EXIT_UNAVAILABLE = 2
EXIT_USAGE = 3

_SEVERITY_ORDER = ("UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL")

# Container mount points; the repository, cache and output directory are mounted
# at fixed paths so the scanner arguments are host-independent.
_SCAN_MOUNT = "/scan"
_CACHE_MOUNT = "/cache"
_OUT_MOUNT = "/out"

# Docker Desktop on Windows accepts this bind form for the engine socket; image
# scans need it because ``trivy image`` inspects the local daemon.
_DOCKER_SOCKET_MOUNT = "/var/run/docker.sock:/var/run/docker.sock"

# A per-target cap keeps ``summary.md`` readable; the raw report retains every
# finding and ``summary.json`` records all of them.
_MARKDOWN_FINDING_LIMIT = 50

# Release attribution is not the same as a registry-promoted digest. This note
# is repeated in every summary so a repo digest observed on a local build is not
# mistaken for the "exact qualified image digest" a release handoff needs.
_RELEASE_IDENTITY_NOTE = (
    "Locally built project images are identified by image ID plus git revision. "
    "On the containerd image store a repo digest may repeat the image ID without "
    "the image ever being pushed; that is not a registry-promoted artifact and "
    "does not by itself satisfy a release handoff based on exact qualified image "
    "digests."
)

ProcessRunner = Callable[[Sequence[str]], tuple[int, str, str]]


class UsageError(Exception):
    """Raised when the caller supplied unusable arguments."""


class ReportError(Exception):
    """Raised when a scanner report exists but cannot be interpreted."""


class _UsageParser(argparse.ArgumentParser):
    """Argument parser that reports problems as :class:`UsageError`."""

    def error(self, message: str) -> None:  # noqa: D401 - argparse contract
        raise UsageError(message)


# ---------------------------------------------------------------------------
# Process seam
# ---------------------------------------------------------------------------


def _default_process_runner(argv: Sequence[str]) -> tuple[int, str, str]:
    """Run one process without a shell and return ``(code, stdout, stderr)``."""
    try:
        completed = subprocess.run(
            list(argv), capture_output=True, text=True, check=False
        )
    except FileNotFoundError as exc:
        return 127, "", str(exc)
    return completed.returncode, completed.stdout, completed.stderr


def _repo_root() -> Path:
    """Return the repository root that holds this script under ``.ai/tools``."""
    return Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------


def _build_parser() -> _UsageParser:
    """Return the CLI parser, accepting both PowerShell and POSIX spellings."""
    parser = _UsageParser(
        prog="run_dependency_scan.py",
        description="Scan tracked lockfiles and supplied images with pinned Trivy.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "-Images",
        "--images",
        dest="images",
        default=None,
        help="Comma-separated exact image references to scan.",
    )
    parser.add_argument(
        "-Severity",
        "--severity",
        dest="severity",
        default=DEFAULT_SEVERITY,
        help=f"Comma-separated severity floor (default: {DEFAULT_SEVERITY}).",
    )
    parser.add_argument(
        "-Output",
        "--output",
        dest="output",
        default=None,
        help="Report directory (default: .ai/tmp/scan/<UTC-stamp>).",
    )
    parser.add_argument(
        "-TrivyImage",
        "--trivy-image",
        dest="trivy_image",
        default=TRIVY_IMAGE,
        help="Pinned scanner image (default: the module constant).",
    )
    parser.add_argument(
        "-Offline",
        "--offline",
        dest="offline",
        action="store_true",
        help="Skip the database update; require a warm cache.",
    )
    parser.add_argument(
        "-AllowStaleDb",
        "--allow-stale-db",
        dest="allow_stale_db",
        action="store_true",
        help="Permit a database past NextUpdate (reported, not hidden).",
    )
    return parser


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Parse ``argv`` and validate the derived values."""
    options = _build_parser().parse_args(argv)

    if options.images is not None:
        references = [
            part.strip() for part in options.images.split(",") if part.strip()
        ]
        if not references:
            raise UsageError("-Images/--images requires at least one reference")
        options.image_refs = references
    else:
        options.image_refs = []

    severities = [
        part.strip().upper() for part in options.severity.split(",") if part.strip()
    ]
    if not severities:
        raise UsageError("-Severity/--severity requires at least one value")
    unknown = sorted(set(severities) - set(_SEVERITY_ORDER))
    if unknown:
        raise UsageError(f"unknown severity value(s): {', '.join(unknown)}")
    options.severity_set = frozenset(severities)
    return options


# ---------------------------------------------------------------------------
# Helpers: hashing, timestamps, identities
# ---------------------------------------------------------------------------


def _utc_stamp(moment: datetime) -> str:
    """Return ``moment`` in second-precision ``...Z`` form."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_timestamp(value: Any) -> datetime | None:
    """Return an aware UTC datetime for an ISO-8601 value, or ``None``."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _sha256(path: Path) -> str:
    """Return the hex SHA-256 of ``path``."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_revision(runner: ProcessRunner, repo_root: Path) -> str:
    """Return the short HEAD revision of ``repo_root``, or ``"unknown"``."""
    try:
        code, stdout, _ = runner(
            ["git", "-C", str(repo_root), "rev-parse", "--short", "HEAD"]
        )
    except OSError:
        return "unknown"
    revision = stdout.strip()
    return revision if code == 0 and revision else "unknown"


def _git_worktree_clean(
    runner: ProcessRunner, repo_root: Path
) -> bool | None:
    """Return whether ``repo_root`` was clean at scan time, or ``None``."""
    try:
        code, stdout, _ = runner(["git", "-C", str(repo_root), "status", "--porcelain"])
    except OSError:
        return None
    if code != 0:
        return None
    return not stdout.strip()


def _daemon_snapshot(runner: ProcessRunner) -> dict[str, str]:
    """Return the daemon's storage driver as observed by ``docker info``.

    The containerd image store is why a locally built image can carry a
    ``RepoDigests`` entry equal to its image ID without ever being pushed; the
    record lets a reader interpret that digest correctly.
    """
    driver = "unknown"
    driver_type = "unknown"
    code, stdout, _ = runner(["docker", "info", "--format", "{{json .}}"])
    if code == 0:
        try:
            document = json.loads(stdout)
        except json.JSONDecodeError:
            document = None
        if isinstance(document, dict):
            observed_driver = document.get("Driver")
            if isinstance(observed_driver, str) and observed_driver:
                driver = observed_driver
            status = document.get("DriverStatus")
            if isinstance(status, list):
                for pair in status:
                    if (
                        isinstance(pair, list)
                        and len(pair) == 2
                        and pair[0] == "driver-type"
                        and isinstance(pair[1], str)
                    ):
                        driver_type = pair[1]
    return {"storage_driver": driver, "driver_type": driver_type}


def _scanner_version(image: str) -> str:
    """Return the tag portion of a pinned scanner reference."""
    without_digest = image.split("@", 1)[0]
    last = without_digest.rsplit("/", 1)[-1]
    return last.split(":", 1)[1] if ":" in last else "unknown"


def _lock_report_slug(relative: Path) -> str:
    """Return the report slug for a tracked lockfile."""
    if relative.name == "uv.lock":
        base = "uv-lock"
    elif relative.name.endswith(".json"):
        base = relative.name[: -len(".json")]
    else:
        base = relative.stem
    if relative.parent != Path("."):
        base = f"{relative.parent.as_posix()}-{base}"
    return re.sub(r"[^A-Za-z0-9-]+", "-", base).strip("-")


def _image_report_slug(reference: str) -> str:
    """Return the report slug for an image reference."""
    base = reference.split("@", 1)[0]
    slug = re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-")
    if "@sha256:" in reference:
        slug = f"{slug}-{reference.rsplit('@sha256:', 1)[1][:12]}"
    return f"image-{slug}"


def _resolve_image(reference: str, runner: ProcessRunner) -> dict[str, Any] | None:
    """Return a recorded immutable identity for ``reference``, or ``None``.

    ``docker image inspect`` is the authority. A digest-pinned reference carries
    its own identity; a tag-only reference (a local build) is identified by the
    image ID plus the recorded git revision, and the missing registry manifest
    digest is stated explicitly rather than implied.
    """
    code, stdout, _ = runner(["docker", "image", "inspect", reference])
    if code != 0:
        return None
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
        return None
    record = payload[0]
    image_id = record.get("Id")
    if not isinstance(image_id, str) or not image_id:
        return None
    repo_digests = record.get("RepoDigests") or []
    if not isinstance(repo_digests, list):
        repo_digests = []
    return {
        "requested_ref": reference,
        "image_id": image_id,
        "repo_digests": repo_digests,
        "digest_pinned": "@sha256:" in reference,
    }


# ---------------------------------------------------------------------------
# Helpers: reports, severity and dev dependencies
# ---------------------------------------------------------------------------


def _load_report(
    path: Path, threshold: frozenset[str]
) -> tuple[list[dict[str, Any]], set[str]]:
    """Parse one Trivy JSON report and return ``(findings, package_names)``.

    Only vulnerabilities whose severity is in ``threshold`` become findings.
    ``Packages`` is the scanner inventory used to prove development-dependency
    coverage; it is collected regardless of findings.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ReportError("report_missing") from exc
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ReportError("report_unparseable") from exc
    if not isinstance(document, dict):
        raise ReportError("report_unparseable")
    results = document.get("Results")
    if "SchemaVersion" not in document or not isinstance(results, list):
        raise ReportError("report_unparseable")

    findings: list[dict[str, Any]] = []
    packages: set[str] = set()
    for result in results:
        if not isinstance(result, dict):
            continue
        for package in result.get("Packages") or []:
            name = package.get("Name") if isinstance(package, dict) else None
            if isinstance(name, str) and name:
                packages.add(name.lower())
        for vulnerability in result.get("Vulnerabilities") or []:
            if not isinstance(vulnerability, dict):
                continue
            severity = str(vulnerability.get("Severity", "")).upper()
            if severity not in threshold:
                continue
            findings.append(
                {
                    "severity": severity,
                    "vulnerability_id": vulnerability.get("VulnerabilityID"),
                    "package": vulnerability.get("PkgName"),
                    "installed_version": vulnerability.get("InstalledVersion"),
                    "fixed_version": vulnerability.get("FixedVersion") or None,
                    "title": vulnerability.get("Title"),
                }
            )
    findings.sort(
        key=lambda finding: (
            -_SEVERITY_ORDER.index(finding["severity"])
            if finding["severity"] in _SEVERITY_ORDER
            else 0,
            str(finding["vulnerability_id"]),
        )
    )
    return findings, packages


def _requirement_name(requirement: str) -> str | None:
    """Return the package name from a PEP 508-style requirement string."""
    match = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)", requirement)
    return match.group(1).lower() if match else None


def _uv_dev_names(manifest: Path) -> list[str]:
    """Return the packages named in ``[dependency-groups].dev``."""
    if not manifest.is_file():
        return []
    try:
        document = tomllib.loads(manifest.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError):
        return []
    groups = document.get("dependency-groups")
    if not isinstance(groups, dict):
        return []
    entries = groups.get("dev")
    if not isinstance(entries, list):
        return []
    names: set[str] = set()
    for entry in entries:
        if isinstance(entry, str):
            name = _requirement_name(entry)
            if name:
                names.add(name)
    return sorted(names)


def _npm_dev_names(manifest: Path) -> list[str]:
    """Return dev-only package names declared by an npm ``package.json``."""
    if not manifest.is_file():
        return []
    try:
        document = json.loads(manifest.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    if not isinstance(document, dict):
        return []
    dev = document.get("devDependencies")
    runtime = document.get("dependencies")
    dev_names = set(dev) if isinstance(dev, dict) else set()
    runtime_names = set(runtime) if isinstance(runtime, dict) else set()
    return sorted(
        name.lower() for name in dev_names - runtime_names if isinstance(name, str)
    )


def _dev_dependency_evidence(
    lock_relative: Path, repo_root: Path, packages: set[str]
) -> dict[str, Any]:
    """Record one declared development dependency and whether it was scanned.

    The candidate comes from the manifest, never from the report, so a report
    that silently omitted development dependencies cannot manufacture coverage.
    """
    if lock_relative.name == "uv.lock":
        manifest = repo_root / "pyproject.toml"
        candidates = _uv_dev_names(manifest)
    else:
        manifest = (repo_root / lock_relative).parent / "package.json"
        candidates = _npm_dev_names(manifest)
    detected = [name for name in candidates if name in packages]
    return {
        "manifest": manifest.relative_to(repo_root).as_posix()
        if manifest.is_file()
        else None,
        "candidate": detected[0] if detected else (candidates[0] if candidates else None),
        "detected": bool(detected),
        "declared_count": len(candidates),
    }


# ---------------------------------------------------------------------------
# Scanner invocation
# ---------------------------------------------------------------------------


def _trivy_prefix(
    image: str,
    repo_root: Path,
    cache_dir: Path,
    out_dir: Path,
    *,
    docker_socket: bool,
) -> list[str]:
    """Return the shared ``docker run`` prefix for one scan."""
    argv = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{repo_root}:{_SCAN_MOUNT}:ro",
        "-v",
        f"{cache_dir}:{_CACHE_MOUNT}",
        "-v",
        f"{out_dir}:{_OUT_MOUNT}",
    ]
    if docker_socket:
        argv += ["-v", _DOCKER_SOCKET_MOUNT]
    argv += [image]
    return argv


def _scan_lockfile(
    lock_relative: Path,
    *,
    repo_root: Path,
    cache_dir: Path,
    out_dir: Path,
    options: argparse.Namespace,
    runner: ProcessRunner,
) -> dict[str, Any]:
    """Scan one lockfile and return its target record."""
    lock_path = repo_root / lock_relative
    report_name = f"{_lock_report_slug(lock_relative)}.json"
    record: dict[str, Any] = {
        "target": lock_relative.as_posix(),
        "kind": "lockfile",
        "report": report_name,
        "sha256": _sha256(lock_path),
    }

    argv = _trivy_prefix(
        options.trivy_image, repo_root, cache_dir, out_dir, docker_socket=False
    )
    argv += [
        "fs",
        "--cache-dir",
        _CACHE_MOUNT,
        "--scanners",
        "vuln",
        "--format",
        "json",
        "--output",
        f"{_OUT_MOUNT}/{report_name}",
    ]
    if options.offline:
        argv.append("--skip-db-update")
    argv += ["--include-dev-deps", f"{_SCAN_MOUNT}/{lock_relative.as_posix()}"]

    logger.info("Scanning lockfile %s", lock_relative.as_posix())
    code, _, stderr = runner(argv)
    if code != 0:
        record.update(
            status="unavailable",
            error="scanner_failed",
            detail=stderr.strip()[:2000] or f"scanner exit {code}",
            findings=[],
            finding_count=0,
        )
        return record

    try:
        findings, packages = _load_report(out_dir / report_name, options.severity_set)
    except ReportError as exc:
        record.update(
            status="unavailable",
            error=str(exc),
            findings=[],
            finding_count=0,
        )
        return record

    record.update(
        status="findings" if findings else "clean",
        error=None,
        findings=findings,
        finding_count=len(findings),
        dev_dependency=_dev_dependency_evidence(lock_relative, repo_root, packages),
    )
    return record


def _scan_image(
    reference: str,
    identity: dict[str, Any],
    *,
    repo_root: Path,
    cache_dir: Path,
    out_dir: Path,
    options: argparse.Namespace,
    runner: ProcessRunner,
    revision: str,
    worktree_clean: bool | None,
) -> dict[str, Any]:
    """Scan one resolved image and return its target record."""
    report_name = f"{_image_report_slug(reference)}.json"
    record: dict[str, Any] = {
        "target": reference,
        "kind": "image",
        "report": report_name,
        "identity": dict(identity),
    }
    if not identity["digest_pinned"]:
        worktree_state = (
            "clean"
            if worktree_clean is True
            else ("dirty" if worktree_clean is False else "unknown")
        )
        record["identity"]["identity_gap"] = (
            "local build: the observed repo digest (when present) repeats the "
            "image ID and is not a registry-promoted manifest digest; identity "
            f"is the image ID at git revision {revision} (worktree at scan: "
            f"{worktree_state}); this does not satisfy a release handoff based "
            "on exact qualified image digests"
        )

    argv = _trivy_prefix(
        options.trivy_image, repo_root, cache_dir, out_dir, docker_socket=True
    )
    argv += [
        "image",
        "--cache-dir",
        _CACHE_MOUNT,
        "--scanners",
        "vuln",
        "--format",
        "json",
        "--output",
        f"{_OUT_MOUNT}/{report_name}",
    ]
    if options.offline:
        argv.append("--skip-db-update")
    argv.append(reference)

    logger.info("Scanning image %s", reference)
    code, _, stderr = runner(argv)
    if code != 0:
        record.update(
            status="unavailable",
            error="scanner_failed",
            detail=stderr.strip()[:2000] or f"scanner exit {code}",
            findings=[],
            finding_count=0,
        )
        return record

    try:
        findings, _ = _load_report(out_dir / report_name, options.severity_set)
    except ReportError as exc:
        record.update(
            status="unavailable",
            error=str(exc),
            findings=[],
            finding_count=0,
        )
        return record

    record.update(
        status="findings" if findings else "clean",
        error=None,
        findings=findings,
        finding_count=len(findings),
    )
    return record


# ---------------------------------------------------------------------------
# Database freshness
# ---------------------------------------------------------------------------


def _cache_warm(cache_dir: Path) -> bool:
    """Return whether the cache holds both the advisory DB and its metadata."""
    db_dir = cache_dir / "db"
    return (db_dir / "metadata.json").is_file() and (db_dir / "trivy.db").is_file()


def _read_db_metadata(cache_dir: Path) -> dict[str, Any] | None:
    """Return the scanner-written database metadata, or ``None``."""
    path = cache_dir / "db" / "metadata.json"
    if not path.is_file():
        return None
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    return document if isinstance(document, dict) else None


def _db_snapshot(
    metadata: dict[str, Any] | None, *, allow_stale: bool, now: datetime
) -> dict[str, Any]:
    """Return the database block recorded in ``summary.json``."""
    if metadata is None:
        return {
            "status": "missing",
            "version": None,
            "updated_at": None,
            "next_update": None,
            "downloaded_at": None,
        }
    next_update = _parse_timestamp(metadata.get("NextUpdate"))
    if next_update is None:
        status = "unknown"
    elif now > next_update:
        status = "stale_allowed" if allow_stale else "stale"
    else:
        status = "fresh"
    return {
        "status": status,
        "version": metadata.get("Version"),
        "updated_at": metadata.get("UpdatedAt"),
        "next_update": metadata.get("NextUpdate"),
        "downloaded_at": metadata.get("DownloadedAt"),
    }


# ---------------------------------------------------------------------------
# Summary rendering
# ---------------------------------------------------------------------------


def _verdict_for(
    targets: Sequence[dict[str, Any]], db: dict[str, Any]
) -> tuple[str, int]:
    """Return ``(verdict, exit_code)`` with precedence ``2 -> 1 -> 0``."""
    if db["status"] in {"missing", "stale", "unknown", "offline_unavailable"}:
        return "unavailable", EXIT_UNAVAILABLE
    if any(target["status"] == "unavailable" for target in targets):
        return "unavailable", EXIT_UNAVAILABLE
    if any(target["status"] == "findings" for target in targets):
        return "findings", EXIT_FINDINGS
    return "clean", EXIT_CLEAN


def _collect_errors(
    targets: Sequence[dict[str, Any]], db: dict[str, Any]
) -> list[dict[str, Any]]:
    """Return the errors that make a run unavailable."""
    errors: list[dict[str, Any]] = []
    for target in targets:
        if target["status"] == "unavailable":
            errors.append(
                {
                    "target": target["target"],
                    "reason": target.get("error") or "unavailable",
                }
            )
    if db["status"] in {"missing", "stale", "unknown", "offline_unavailable"}:
        errors.append({"target": "trivy-db", "reason": db["status"]})
    return errors


def _render_markdown(summary: dict[str, Any]) -> str:
    """Render ``summary.json`` as a human-readable report."""
    lines: list[str] = []
    lines.append(f"# Dependency and image scan: {summary['verdict']}")
    lines.append("")
    lines.append(f"- Verdict: `{summary['verdict']}` (exit {summary['exit_code']})")
    lines.append(f"- Generated: {summary['generated_at']}")
    lines.append(f"- Git revision: `{summary['git_revision']}`")
    worktree = summary.get("git_worktree_clean")
    worktree_state = "clean" if worktree is True else ("dirty" if worktree is False else "unknown")
    lines.append(f"- Working tree at scan: {worktree_state}")
    daemon = summary.get("daemon") or {}
    lines.append(
        f"- Daemon storage: {daemon.get('storage_driver', 'unknown')} "
        f"({daemon.get('driver_type', 'unknown')})"
    )
    lines.append(
        f"- Scanner: `{summary['scanner']['image']}` (Trivy {summary['scanner']['version']})"
    )
    lines.append(
        f"- Severity threshold: {', '.join(summary['severity_threshold'])}"
    )
    lines.append(f"- Mode: {'offline' if summary['offline'] else 'online'}")
    lines.append(
        "- Baseline policy: exit 1 is a completed scan with findings and does not "
        "block adoption; exit 2 is unavailable and is never a clean result."
    )
    lines.append("")
    lines.append("## Advisory database")
    lines.append("")
    lines.append(f"- Status: `{summary['db']['status']}`")
    lines.append(f"- Version: {summary['db']['version']}")
    lines.append(f"- Updated at: {summary['db']['updated_at']}")
    lines.append(f"- Next update: {summary['db']['next_update']}")
    lines.append(f"- Downloaded at: {summary['db']['downloaded_at']}")
    lines.append("")
    lines.append("## Targets")
    lines.append("")
    lines.append("| Target | Kind | Status | Findings | Identity |")
    lines.append("| --- | --- | --- | --- | --- |")
    for target in summary["targets"]:
        identity = target.get("sha256")
        if target["kind"] == "image":
            identity = target.get("identity", {}).get("image_id")
        lines.append(
            f"| `{target['target']}` | {target['kind']} | {target['status']} | "
            f"{target.get('finding_count', 0)} | `{identity or ''}` |"
        )
    lines.append("")

    image_targets = [
        target for target in summary["targets"] if target["kind"] == "image"
    ]
    identified = [target for target in image_targets if target.get("identity")]
    if identified:
        lines.append("## Image identities")
        lines.append("")
        lines.append("| Reference | Image ID | Repo digests | Digest-pinned |")
        lines.append("| --- | --- | --- | --- |")
        for target in identified:
            identity = target["identity"]
            repo_digests = ", ".join(identity.get("repo_digests") or []) or "none"
            lines.append(
                f"| `{target['target']}` | `{identity.get('image_id', '')}` | "
                f"{repo_digests} | {identity.get('digest_pinned')} |"
            )
        lines.append("")
        for target in identified:
            gap = target["identity"].get("identity_gap")
            if gap:
                lines.append(f"- `{target['target']}`: {gap}")
        lines.append("")

    lines.append("## Development-dependency coverage")
    lines.append("")
    lines.append("| Lockfile | Manifest | Candidate | Detected |")
    lines.append("| --- | --- | --- | --- |")
    for target in summary["targets"]:
        evidence = target.get("dev_dependency")
        if not evidence:
            continue
        lines.append(
            f"| `{target['target']}` | `{evidence['manifest']}` | "
            f"`{evidence['candidate']}` | {evidence['detected']} |"
        )
    lines.append("")

    lines.append("## Findings at or above threshold")
    lines.append("")
    any_findings = False
    for target in summary["targets"]:
        findings = target.get("findings") or []
        if not findings:
            continue
        any_findings = True
        lines.append(f"### `{target['target']}`")
        lines.append("")
        lines.append("| Severity | Advisory | Package | Installed | Fixed | Title |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for finding in findings[:_MARKDOWN_FINDING_LIMIT]:
            fixed = finding.get("fixed_version") or "not fixed"
            title = str(finding.get("title") or "").replace("|", "\\|")
            lines.append(
                f"| {finding['severity']} | {finding['vulnerability_id']} | "
                f"`{finding['package']}` | {finding['installed_version']} | "
                f"{fixed} | {title} |"
            )
        if len(findings) > _MARKDOWN_FINDING_LIMIT:
            lines.append("")
            lines.append(
                f"Showing {_MARKDOWN_FINDING_LIMIT} of {len(findings)} findings; "
                f"see `{target['report']}` for the complete report."
            )
        lines.append("")
    if not any_findings:
        lines.append("No finding reached the configured severity threshold.")
        lines.append("")

    if summary["errors"]:
        lines.append("## Errors")
        lines.append("")
        for error in summary["errors"]:
            lines.append(f"- `{error['target']}`: {error['reason']}")
        lines.append("")
    return "\n".join(lines)


def _write_summary(out_dir: Path, summary: dict[str, Any]) -> None:
    """Write ``summary.json`` and ``summary.md`` into ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    (out_dir / "summary.md").write_text(
        _render_markdown(summary), encoding="utf-8", newline="\n"
    )


def _build_summary(
    *,
    verdict: str,
    exit_code: int,
    now: datetime,
    revision: str,
    worktree_clean: bool | None,
    daemon: dict[str, str],
    scanner: dict[str, str],
    options: argparse.Namespace,
    db: dict[str, Any],
    targets: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Build the summary document shared by every exit path.

    Key order is part of the artifact contract: the offline-unavailable path and
    the completed-scan path must serialize the same document shape, so a future
    field is added here exactly once.
    """
    return {
        "schema_version": 1,
        "generated_at": _utc_stamp(now),
        "verdict": verdict,
        "exit_code": exit_code,
        "git_revision": revision,
        "git_worktree_clean": worktree_clean,
        "daemon": daemon,
        "release_identity_note": _RELEASE_IDENTITY_NOTE,
        "scanner": scanner,
        "severity_threshold": [
            severity for severity in _SEVERITY_ORDER if severity in options.severity_set
        ],
        "offline": options.offline,
        "allow_stale_db": options.allow_stale_db,
        "db": db,
        "targets": list(targets),
        "errors": _collect_errors(targets, db),
    }


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def _default_output_dir(repo_root: Path, now: datetime) -> Path:
    """Return the default report directory for one run."""
    return repo_root / ".ai/tmp/scan" / now.strftime("%Y%m%dT%H%M%SZ")


def _validate_lockfiles(repo_root: Path) -> list[Path]:
    """Return the tracked lockfiles, rejecting a missing one as a usage error."""
    missing = [
        relative for relative in DEFAULT_LOCKFILES if not (repo_root / relative).is_file()
    ]
    if missing:
        raise UsageError(
            "missing required lockfile(s): " + ", ".join(sorted(missing))
        )
    return [Path(relative) for relative in DEFAULT_LOCKFILES]


def _resolve_output_dir(
    options: argparse.Namespace, repo_root: Path, now: datetime
) -> Path:
    """Return the requested report directory or the timestamped default."""
    if options.output:
        return Path(options.output).expanduser().resolve()
    return _default_output_dir(repo_root, now)


def _offline_unavailable_db() -> dict[str, Any]:
    """Return the database block for a cache-missing offline run."""
    return {
        "status": "offline_unavailable",
        "version": None,
        "updated_at": None,
        "next_update": None,
        "downloaded_at": None,
    }


def _offline_unavailable_targets(
    lockfiles: Sequence[Path], image_refs: Sequence[str], repo_root: Path
) -> list[dict[str, Any]]:
    """Return the unscanned target records for a cache-missing offline run."""
    targets = [
        {
            "target": relative.as_posix(),
            "kind": "lockfile",
            "report": f"{_lock_report_slug(relative)}.json",
            "sha256": _sha256(repo_root / relative),
            "status": "unavailable",
            "error": "db_unavailable_offline",
            "findings": [],
            "finding_count": 0,
        }
        for relative in lockfiles
    ]
    targets += [
        {
            "target": reference,
            "kind": "image",
            "report": f"{_image_report_slug(reference)}.json",
            "status": "unavailable",
            "error": "db_unavailable_offline",
            "findings": [],
            "finding_count": 0,
        }
        for reference in image_refs
    ]
    return targets


def _resolve_identities(
    references: Sequence[str], runner: ProcessRunner
) -> list[tuple[str, dict[str, Any] | None]]:
    """Resolve every image reference to its recorded identity, or ``None``."""
    return [(reference, _resolve_image(reference, runner)) for reference in references]


def _run_targets(
    lockfiles: Sequence[Path],
    identities: Sequence[tuple[str, dict[str, Any] | None]],
    *,
    repo_root: Path,
    cache_dir: Path,
    out_dir: Path,
    options: argparse.Namespace,
    runner: ProcessRunner,
    revision: str,
    worktree_clean: bool | None,
) -> list[dict[str, Any]]:
    """Scan every lockfile and resolved image, preserving target order."""
    targets: list[dict[str, Any]] = []
    for relative in lockfiles:
        targets.append(
            _scan_lockfile(
                relative,
                repo_root=repo_root,
                cache_dir=cache_dir,
                out_dir=out_dir,
                options=options,
                runner=runner,
            )
        )
    for reference, identity in identities:
        if identity is None:
            targets.append(
                {
                    "target": reference,
                    "kind": "image",
                    "report": f"{_image_report_slug(reference)}.json",
                    "status": "unavailable",
                    "error": "image_unresolvable",
                    "findings": [],
                    "finding_count": 0,
                }
            )
            continue
        targets.append(
            _scan_image(
                reference,
                identity,
                repo_root=repo_root,
                cache_dir=cache_dir,
                out_dir=out_dir,
                options=options,
                runner=runner,
                revision=revision,
                worktree_clean=worktree_clean,
            )
        )
    return targets


def _run(
    options: argparse.Namespace,
    runner: ProcessRunner,
    repo_root: Path,
    cache_dir: Path,
) -> int:
    """Execute one scan run and return the process exit code."""
    now = datetime.now(UTC)
    out_dir = _resolve_output_dir(options, repo_root, now)
    lockfiles = _validate_lockfiles(repo_root)
    revision = _git_revision(runner, repo_root)
    worktree_clean = _git_worktree_clean(runner, repo_root)
    daemon = _daemon_snapshot(runner)
    scanner = {
        "image": options.trivy_image,
        "version": _scanner_version(options.trivy_image),
    }

    if options.offline and not _cache_warm(cache_dir):
        targets = _offline_unavailable_targets(
            lockfiles, options.image_refs, repo_root
        )
        db = _offline_unavailable_db()
        summary = _build_summary(
            verdict="unavailable",
            exit_code=EXIT_UNAVAILABLE,
            now=now,
            revision=revision,
            worktree_clean=worktree_clean,
            daemon=daemon,
            scanner=scanner,
            options=options,
            db=db,
            targets=targets,
        )
        _write_summary(out_dir, summary)
        logger.error("Offline scan requested with an empty Trivy cache")
        return EXIT_UNAVAILABLE

    identities = _resolve_identities(options.image_refs, runner)
    targets = _run_targets(
        lockfiles,
        identities,
        repo_root=repo_root,
        cache_dir=cache_dir,
        out_dir=out_dir,
        options=options,
        runner=runner,
        revision=revision,
        worktree_clean=worktree_clean,
    )
    db = _db_snapshot(
        _read_db_metadata(cache_dir), allow_stale=options.allow_stale_db, now=now
    )
    verdict, exit_code = _verdict_for(targets, db)
    summary = _build_summary(
        verdict=verdict,
        exit_code=exit_code,
        now=now,
        revision=revision,
        worktree_clean=worktree_clean,
        daemon=daemon,
        scanner=scanner,
        options=options,
        db=db,
        targets=targets,
    )
    _write_summary(out_dir, summary)
    logger.info("Scan verdict: %s (exit %d); reports in %s", verdict, exit_code, out_dir)
    return exit_code


def main(
    argv: Sequence[str] | None = None,
    *,
    process_runner: ProcessRunner | None = None,
    repo_root: Path | None = None,
    cache_dir: Path | None = None,
) -> int:
    """Run the scan CLI and return its process exit code."""
    try:
        options = _parse_args(argv)
        repository = Path(repo_root) if repo_root is not None else _repo_root()
        cache = (
            Path(cache_dir)
            if cache_dir is not None
            else repository / DEFAULT_CACHE_DIR
        )
        return _run(options, process_runner or _default_process_runner, repository, cache)
    except UsageError as exc:
        logger.error("usage error: %s", exc)
        return EXIT_USAGE
    except Exception:  # noqa: BLE001 - the CLI must never crash into "findings"
        logger.exception("scan failed unexpectedly")
        return EXIT_UNAVAILABLE


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(message)s",
        stream=sys.stderr,
    )
    raise SystemExit(main())
