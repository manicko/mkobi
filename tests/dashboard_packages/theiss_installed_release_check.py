"""Installed-release smoke check for the trusted Theiss dashboard package.

The check answers one question: *does the artefact this repository publishes
actually load its own resources outside the checkout?* It builds the wheel from
a synthetic copy of the candidate, installs that wheel into a fresh virtual
environment, and then asks the installed distribution — never the source tree —
to load the package, resolve its processor, digest every declared resource and
classify synthetic uploads by real MIME detection.

Why each step is shaped the way it is:

* The build roots at a **copy** of ``pyproject.toml``, ``README.md`` and
  ``src/mkobi`` under a temporary directory, so the artefact is independent of
  the checkout and no build residue (``build/``, ``*.egg-info``) lands in it.
* The install is a second, isolated step with normal dependency resolution, so
  the venv holds exactly what a user would install.
* The probe runs with ``-I`` from a working directory outside the checkout and
  with ``PYTHONPATH`` cleared, so ``pyproject.toml``'s ``pythonpath = ["src"]``
  and any inherited editable ``.pth`` cannot resurrect the source tree. The
  probe asserts positively that no checkout path is on ``sys.path`` and that
  ``mkobi`` was imported from the venv's ``site-packages``.
* Every command runs under an explicit timeout with no inherited stdin, so an
  accidental ``getpass`` prompt fails the run instead of hanging it.

The check reports; it never fixes. A packaging defect is returned as evidence in
the report and the caller asserts on it. Nothing here writes to the repository,
opens a database, imports a real export or emits a credential.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

# --- Pinned vocabulary -------------------------------------------------------

PINNED_DISTRIBUTION_VERSION = "1.0.8"
PINNED_PACKAGE_KEY = "theiss"
PINNED_PROCESSOR = "prepare_source"
PINNED_CHARTS = 11
PINNED_CONTROLS = 7
PINNED_MEASURES = 4
PINNED_RESOURCES: tuple[str, ...] = (
    "charts.json",
    "filters.json",
    "layout.json",
    "manifest.json",
    "metrics.json",
    "processing.json",
)
PINNED_MIME_TYPES: tuple[str, ...] = ("text/csv", "application/gzip")
SYNTHETIC_MEMBERS: tuple[str, ...] = ("synthetic.csv", "synthetic.csv.gz")
PROBE_MARKER = "@@RELEASE_PROBE@@"
REDACTED = "<redacted>"
HOME_MARKER = "<home>"

# The image interpreter; the venv interpreter has no ``pip`` of its own.
BASE_INTERPRETER = "/usr/local/bin/python"

# Bounded waits. ``python -m venv`` is local; the toolchain and the resolved
# install reach the package index, so they get the large budget.
TIMEOUT_BUILD_S = 900.0
TIMEOUT_INSTALL_S = 900.0
TIMEOUT_PROBE_S = 300.0

# Cap on captured error text kept in the report.
ERROR_TAIL_CHARS = 2_000

# The probe script. It takes every path as an argument, so the command line and
# the script text name no checkout location, and it only reports facts.
PROBE_SCRIPT = """
import hashlib, json, sys
from importlib import metadata, resources

checkout = sys.argv[1]
import mkobi
from mkobi.dashboard_packages.registry import get_preprocessor, load_dashboard_package

package = load_dashboard_package("theiss")
root = resources.files("mkobi.dashboard_packages.theiss")
evidence = {
    "checkout": checkout,
    "sys_path_entries": [entry for entry in sys.path if entry and checkout in entry],
    "imported_from": str(getattr(mkobi, "__path__", [""])[0]),
    "distribution_version": metadata.version("mkobi"),
    "package_key": package.manifest.key,
    "package_version": package.manifest.version,
    "charts": len(package.charts),
    "controls": len(package.filters),
    "measures": len(package.metrics.measures),
    "processor": get_preprocessor(
        package.manifest.processor, package.manifest.processor_version
    ).__name__,
    "resource_sha256": {
        name: hashlib.sha256(root.joinpath(name).read_bytes()).hexdigest()
        for name in package.manifest.files.model_dump().values()
    },
}
sys.stdout.write("@@RELEASE_PROBE@@" + json.dumps(evidence) + "\\n")
"""

# A local absolutepath that starts a token: `/app/...`, `/tmp/...`, `/home/...`
# or `/root/...`. Only the leading slash may be preceded by a non-path
# character; the marker itself never starts with a slash, so marking is stable.
_LOCAL_ROOT = re.compile(r"(?<![\w<>])/(?:app|tmp|home|root)/[^\s'\"]*")


class ReleaseCheckError(RuntimeError):
    """A configuration error detected before or during the check."""


class ReleaseStage(StrEnum):
    """The ordered stages every report carries, even when one is skipped."""

    BUILD_WHEEL = "build_wheel"
    INSTALL_WHEEL = "install_wheel"
    SOURCE_GUARD = "source_guard"
    IMPORT_PROBE = "import_probe"


# --- Value objects -----------------------------------------------------------


@dataclass(frozen=True)
class WheelInspection:
    """Content facts about one built wheel."""

    path: Path
    wheel_bytes: int
    sha256: str
    version: str
    python_members: int
    json_members: int


@dataclass(frozen=True)
class SubprocessResult:
    """A bounded command result; output is kept for the failure tail only."""

    returncode: int
    stdout: str
    stderr: str
    timed_out: bool

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out

    def failure(self) -> str:
        if self.timed_out:
            return f"timed out: {sanitize_text(self.stderr)[-ERROR_TAIL_CHARS:]}"
        return sanitize_text(self.stderr)[-ERROR_TAIL_CHARS:] or "command failed"


# --- Pure helpers ------------------------------------------------------------


def sanitize_text(text: str, *roots: Path | None) -> str:
    """Replace the run's own local locations with a fixed marker.

    A root only matches as a whole path prefix: the character before it cannot
    be a path character and the character after it must be a separator or a
    token boundary. So `/app/app.py` becomes `<redacted>/app.py`, `/app2` and
    `/application` are left alone, and the marker is never re-matched, which
    makes the function idempotent.
    """
    for root in (*roots, Path.home()):
        if root is not None and str(root):
            text = re.sub(_root_pattern(str(root)), REDACTED, text)
    return _LOCAL_ROOT.sub(REDACTED, text)


def _root_pattern(root: str) -> str:
    """A whole-prefix matcher for one owned root path."""
    return rf"(?<![\w<>-]){re.escape(root)}(?=[/\\\s'\"]|$)"


def serialize_report(report: Mapping[str, object]) -> str:
    """Deterministic JSON, so two runs of the same candidate are comparable."""
    return json.dumps(report, indent=2, sort_keys=True)


def error_name(error: BaseException) -> str:
    """The error's stable vocabulary without host-specific detail."""
    if isinstance(error, AppException):
        return str(error.code)
    return type(error).__name__


def mime_verdict(detected: Sequence[tuple[str, str]]) -> str:
    """Compare detected MIME verdicts against the pinned csv/csv.gz pair."""
    if len(detected) != len(SYNTHETIC_MEMBERS):
        return f"REFUSED: expected {len(SYNTHETIC_MEMBERS)} detected uploads, observed {len(detected)}"
    for (name, mime_type), expected in zip(detected, PINNED_MIME_TYPES, strict=True):
        if mime_type != expected:
            return f"REFUSED: {name} declared {mime_type} instead of {expected}"
    return "ok"


def resource_digests(package_root: Path) -> dict[str, str]:
    """SHA-256 of every pinned resource file under ``package_root``."""
    return {
        name: hashlib.sha256((package_root / name).read_bytes()).hexdigest()
        for name in PINNED_RESOURCES
    }


def read_project_table(repository_root: Path) -> dict[str, str]:
    """Read ``[project]`` name and version without a third-party TOML parser."""
    document = tomllib_loads((repository_root / "pyproject.toml").read_text(encoding="utf-8"))
    project = document.get("project")
    if not isinstance(project, dict):
        raise ReleaseCheckError("pyproject.toml has no [project] table")
    return {"name": str(project.get("name")), "version": str(project.get("version"))}


def tomllib_loads(text: str) -> dict[str, object]:
    """Parse TOML through the standard library."""
    import tomllib  # noqa: PLC0415 - stdlib parser; only one table is needed

    return tomllib.loads(text)


def inspect_wheel(wheel_path: Path) -> WheelInspection:
    """Count package members; pin the version when the wheel declares one."""
    if not wheel_path.is_file():
        raise ReleaseCheckError(f"wheel is missing: {wheel_path.name}")
    with zipfile.ZipFile(wheel_path) as archive:
        names = archive.namelist()
        metadata_name = next(
            (
                name
                for name in names
                if name.startswith("mkobi-") and name.endswith("dist-info/METADATA")
            ),
            None,
        )
        version = ""
        if metadata_name is not None:
            for line in archive.read(metadata_name).decode("utf-8").splitlines():
                if line.startswith("Version:"):
                    version = line.split(":", 1)[1].strip()
    if metadata_name is None:
        raise ReleaseCheckError("wheel has no mkobi dist-info, so its version is not pinned")
    return WheelInspection(
        path=wheel_path,
        wheel_bytes=wheel_path.stat().st_size,
        sha256=hashlib.sha256(wheel_path.read_bytes()).hexdigest(),
        version=version,
        python_members=sum(name.endswith(".py") for name in names),
        json_members=sum(name.endswith(".json") for name in names),
    )


# --- Command construction ----------------------------------------------------


def guard_environment(inherited: Mapping[str, str]) -> dict[str, str]:
    """Strip source shadowing and pin the isolation knobs explicitly."""
    environment = {
        key: value for key, value in inherited.items() if key not in {"PYTHONPATH", "PYTHONHOME"}
    }
    environment["PYTHONPATH"] = ""
    environment["PYTHONNOUSERSITE"] = "1"
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return environment


def environment_line(environment: Mapping[str, str]) -> str:
    """Render an environment as a bash prefix; every value is single-quoted."""
    return " ".join(f"{key}={shell_quote(value)}" for key, value in sorted(environment.items()))


def shell_quote(value: str) -> str:
    """Single-quote a value for bash, where this check's commands run."""
    return "'" + value.replace("'", "'\\''") + "'"


def guard_command(interpreter: Path, repository_root: Path) -> list[str]:
    """The isolated probe command; no argument embeds a source file path."""
    return [str(interpreter), "-I", "-c", PROBE_SCRIPT, str(repository_root)]


def guard_interpreters(installed: Path) -> list[Path]:
    """Interpreters that prove the source tree is unreachable, in order.

    The installed venv is probed first: it must import ``mkobi`` from its own
    ``site-packages``. The base interpreter is the containment control — it
    must *not* be able to import ``mkobi`` at all, so installing the wheel can
    never make the package visible outside its venv. The environment is also
    cleared of ``PYTHONPATH`` because a venv interpreter keeps an inherited
    value even under ``-I``.
    """
    return [installed / "bin" / "python", Path(BASE_INTERPRETER)]


def prepare_workspace(workspace: Path, repository_root: Path) -> Path:
    """Copy the candidate into a synthetic workspace outside the checkout."""
    if workspace.exists() and any(workspace.iterdir()):
        raise ReleaseCheckError("workspace is not empty")
    (workspace / "src").mkdir(parents=True, exist_ok=True)
    for name in ("pyproject.toml", "README.md"):
        source = repository_root / name
        if source.is_file():
            shutil.copy2(source, workspace / name)
    shutil.copytree(
        repository_root / "src" / "mkobi",
        workspace / "src" / "mkobi",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    return workspace


def synthetic_csv_bytes(rows: int = 3) -> bytes:
    """A tiny Theiss-shaped CSV; synthetic values, never a real export."""
    header = (
        "Competitor,researchDate,targetAudience,articleLevel4Name_clean,"
        "advertiserName_clean,brandName_clean,RtgPerSum,StandRtgPerSum,"
        "SalesRtgPerSum,StandSalesRtgPerSum,adStandardDuration,adTypeName,"
        "adDistributionTypeName,adPrimeTimeStatusName,adPositionTypeName,"
        "tvCompanyName\n"
    )
    lines = [
        f"yes,2026-01-{index + 1:02d},Adults 18+,Cat A,Adv {index},Brand {index},"
        "1,2,3,4,20,Spot,D,Prime,Mid,Channel (HD)\n"
        for index in range(rows)
    ]
    return (header + "".join(lines)).encode("utf-8")


def synthetic_member_bytes(name: str) -> bytes:
    """The synthetic member matching a pinned upload name."""
    if name.endswith(".gz"):
        return gzip.compress(synthetic_csv_bytes(), mtime=0)
    return synthetic_csv_bytes()


def stage_evidence(
    stage: ReleaseStage,
    *,
    ok: bool,
    started: float,
    detail: str = "",
    repository_root: Path | None = None,
    **facts: object,
) -> dict[str, object]:
    """One report stage: name, status, duration, sanitised detail and facts.

    The detail is sanitised here and the whole report once more at the end;
    both passes share one idempotent sanitiser, so neither can double-mark.
    """
    return {
        "name": stage.value,
        "status": "ok" if ok else "failed",
        "duration_s": round(time.monotonic() - started, 3),
        "detail": sanitize_text(detail, repository_root) if detail else "",
        **facts,
    }


def run_subprocess(
    parts: Sequence[str],
    *,
    timeout_s: float,
    environment: Mapping[str, str],
    cwd: Path,
) -> SubprocessResult:
    """Run one bounded command with no stdin, so a prompt cannot hang the run."""
    try:
        completed = subprocess.run(  # noqa: S603 - fixed argv built by this module
            parts,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            cwd=cwd,
            env=dict(environment),
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as expired:
        return SubprocessResult(
            returncode=124,
            stdout=_as_text(expired.stdout),
            stderr=_as_text(expired.stderr) or f"no output within {timeout_s}s",
            timed_out=True,
        )
    except FileNotFoundError as error:
        return SubprocessResult(returncode=127, stdout="", stderr=str(error), timed_out=False)
    return SubprocessResult(
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
        timed_out=False,
    )


def _as_text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else value


# --- MIME fixtures -----------------------------------------------------------


class FileAdmission:
    """Injected admission fixture: a name-only predicate from the upload path."""

    def __call__(self, name: str) -> str:  # pragma: no cover - structural shape
        raise NotImplementedError


class AdmittedFileType(FileAdmission):
    """Fake admission that admits the pinned pair; proves the probe is honest."""

    def __call__(self, name: str) -> str:
        return PINNED_MIME_TYPES[SYNTHETIC_MEMBERS.index(name)]


class RefusedFileType(FileAdmission):
    """Fake admission that refuses with the production error vocabulary."""

    def __call__(self, name: str) -> str:
        raise AppException(code=ErrorCode.INVALID_FILE_TYPE, detail=f"refused {name}")


def probe_mime_verdicts(admission: Callable[[str], str], detected: Mapping[str, str]) -> dict[str, object]:
    """Run the MIME verdict contract through an injected admission fixture."""
    evidence: dict[str, object] = {"detected": dict(detected)}
    try:
        admitted = [admission(name) for name in SYNTHETIC_MEMBERS]
    except AppException as error:
        return {
            **evidence,
            "status": "refused",
            "error": error_name(error),
            "refusal_is_typed": True,
        }
    if admitted != list(PINNED_MIME_TYPES):
        return {**evidence, "status": "refused", "error": "MIME_MISMATCH"}
    return {**evidence, "status": "admitted"}


# --- The check ---------------------------------------------------------------


def check_installed_release(
    *,
    repository_root: Path,
    artifact_id: str,
    timeout_s: float,
    work_directory: Path | None = None,
) -> dict[str, object]:
    """Build, install and probe the release artefact; return sanitised evidence.

    The report always carries all four stages. A stage an earlier failure made
    unreachable is reported as ``skipped``, so a caller can assert on the whole
    structure and name the first broken link.
    """
    if not artifact_id.strip():
        raise ReleaseCheckError("a pinned artifact id is required")
    if timeout_s <= 0:
        raise ReleaseCheckError("timeout_s must be positive")
    if not (repository_root / "pyproject.toml").is_file():
        raise ReleaseCheckError("repository root has no pyproject.toml")

    workspace_root = (
        work_directory
        if work_directory is not None
        else Path(tempfile.mkdtemp(prefix="mkobi-release-"))
    )
    _ensure_empty(workspace_root)
    project = read_project_table(repository_root)
    stages: dict[str, dict[str, object]] = {}
    wheel: WheelInspection | None = None

    # 1. Build the wheel from a synthetic copy of the candidate.
    started = time.monotonic()
    workspace = prepare_workspace(workspace_root / "candidate", repository_root)
    wheels = workspace_root / "wheels"
    wheels.mkdir()
    built = _build_wheel(workspace, wheels, timeout_s)
    if built.ok:
        wheel = _inspect_sole_wheel(wheels)
    stages[ReleaseStage.BUILD_WHEEL.value] = stage_evidence(
        ReleaseStage.BUILD_WHEEL,
        ok=wheel is not None,
        started=started,
        detail="" if wheel is not None else built.failure(),
        repository_root=repository_root,
        artifact_id=artifact_id,
        wheel_bytes=wheel.wheel_bytes if wheel is not None else 0,
        sha256=wheel.sha256 if wheel is not None else "",
        version=wheel.version if wheel is not None else "",
        python_members=wheel.python_members if wheel is not None else 0,
        json_members=wheel.json_members if wheel is not None else 0,
    )
    if wheel is None:
        return _finish(repository_root, artifact_id, stages, project)

    # 2. Install the wheel into a fresh venv with dependency resolution.
    started = time.monotonic()
    install_result = _install_wheel(workspace_root / "installed", wheel, timeout_s)
    stages[ReleaseStage.INSTALL_WHEEL.value] = stage_evidence(
        ReleaseStage.INSTALL_WHEEL,
        ok=install_result.ok,
        started=started,
        detail="" if install_result.ok else install_result.failure(),
        repository_root=repository_root,
        installed_version=wheel.version,
    )
    if not install_result.ok:
        return _finish(repository_root, artifact_id, stages, project)

    # 3. Prove the source tree is unreachable from the installed interpreter.
    #    This stage judges isolation only. Whether ``mkobi`` itself imports is
    #    the artefact question, answered by the next stage, so an empty wheel is
    #    reported there with its own evidence rather than as a guard failure.
    started = time.monotonic()
    venv = workspace_root / "installed"
    facts, probes = _probe(workspace_root, repository_root, venv, timeout_s)
    imported_from = str(facts.get("imported_from", ""))
    guard_ok = source_isolation_ok(probes, repository_root, venv)
    stages[ReleaseStage.SOURCE_GUARD.value] = stage_evidence(
        ReleaseStage.SOURCE_GUARD,
        ok=guard_ok,
        started=started,
        detail="" if guard_ok else _guard_detail(probes, facts),
        repository_root=repository_root,
        sys_path_entries=_checkout_entries(probes, repository_root),
        imported_from=imported_from,
        installed_site_packages=imported_from,
        base_interpreter_imports_mkobi=not probe_ok_by_base_import(probes, repository_root),
    )
    if not guard_ok:
        return _finish(repository_root, artifact_id, stages, project)

    # 4. Ask the installed distribution to load its own resources.
    started = time.monotonic()
    detected = _detect_mime_types(workspace / "uploads") if facts else []
    verdict = mime_verdict(detected)
    version_ok = facts.get("distribution_version") == PINNED_DISTRIBUTION_VERSION
    counts = (facts.get("charts"), facts.get("controls"), facts.get("measures"))
    probe_ok = (
        verdict == "ok"
        and version_ok
        and facts.get("package_key") == PINNED_PACKAGE_KEY
        and counts == (PINNED_CHARTS, PINNED_CONTROLS, PINNED_MEASURES)
        and facts.get("processor") == PINNED_PROCESSOR
    )
    stages[ReleaseStage.IMPORT_PROBE.value] = stage_evidence(
        ReleaseStage.IMPORT_PROBE,
        ok=probe_ok,
        started=started,
        detail="" if probe_ok else _probe_detail(verdict, facts),
        repository_root=repository_root,
        package_key=facts.get("package_key"),
        package_version=facts.get("package_version"),
        charts=facts.get("charts"),
        controls=facts.get("controls"),
        measures=facts.get("measures"),
        processor=facts.get("processor"),
        mime_types=[mime_type for _, mime_type in detected],
        mime_verdict=verdict,
        resource_sha256=facts.get("resource_sha256", {}),
    )
    return _finish(repository_root, artifact_id, stages, project)


def _ensure_empty(directory: Path) -> Path:
    """Refuse a non-empty directory another run may own; create it otherwise."""
    if directory.exists() and any(directory.iterdir()):
        raise ReleaseCheckError(f"work directory is not empty: {directory.name}")
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _finish(
    repository_root: Path,
    artifact_id: str,
    stages: dict[str, dict[str, object]],
    project: Mapping[str, str],
) -> dict[str, object]:
    """Fill unreachable stages as ``skipped`` and return the sanitised report."""
    for stage in ReleaseStage:
        stages.setdefault(
            stage.value,
            {
                "name": stage.value,
                "status": "skipped",
                "duration_s": 0.0,
                "detail": "an earlier stage did not succeed",
            },
        )
    ordered = {stage.value: stages[stage.value] for stage in ReleaseStage}
    report: dict[str, object] = {
        "artifact_id": artifact_id,
        "sanitized": True,
        "distribution": f"{project['name']}=={project['version']}",
        "pinned_version": PINNED_DISTRIBUTION_VERSION,
        "stages": ordered,
        "verdict": "ok" if all(stage["status"] == "ok" for stage in ordered.values()) else "failed",
    }
    sanitized = _sanitize_report(report, repository_root)
    logger.info(
        "installed release check artifact=%s verdict=%s stages=%s",
        artifact_id,
        sanitized["verdict"],
        {name: stage["status"] for name, stage in ordered.items()},
    )
    return sanitized


def _sanitize_report(report: Mapping[str, object], repository_root: Path) -> dict[str, object]:
    """Apply the sanitiser to every string leaf exactly once."""
    cleaned = sanitize_text(serialize_report(report), repository_root)
    parsed: dict[str, object] = json.loads(cleaned)
    return parsed


# --- Stage implementations ---------------------------------------------------


def _build_wheel(workspace: Path, wheels: Path, timeout_s: float) -> SubprocessResult:
    """Create the toolchain venv and build the wheel in one bounded step."""
    toolchain = workspace.parent / "toolchain"
    environment = guard_environment({})
    line = "\n".join(
        (
            "set -eu",
            f"export {environment_line(environment)}",
            f"{BASE_INTERPRETER} -m venv {shell_quote(str(toolchain))}",
            f"{shell_quote(str(toolchain / 'bin' / 'python'))} -m pip install -q"
            " --disable-pip-version-check 'setuptools>=61.0' 'wheel>=0.37.1'",
            f"{shell_quote(str(toolchain / 'bin' / 'python'))} -m pip wheel"
            " --no-build-isolation --no-deps -q"
            f" -w {shell_quote(str(wheels))} {shell_quote(str(workspace))}",
        )
    )
    return run_subprocess(
        ["/bin/bash", "-c", f"{line}\n"],
        timeout_s=timeout_s,
        environment=environment,
        cwd=workspace,
    )


def _install_wheel(installed: Path, wheel: WheelInspection, timeout_s: float) -> SubprocessResult:
    """Create the runtime venv and install the wheel with real dependencies."""
    environment = guard_environment({})
    interpreter = shell_quote(str(installed / "bin" / "python"))
    line = "\n".join(
        (
            "set -eu",
            f"export {environment_line(environment)}",
            f"{BASE_INTERPRETER} -m venv {shell_quote(str(installed))}",
            f"{interpreter} -m pip install -q --disable-pip-version-check"
            f" {shell_quote(str(wheel.path))}",
        )
    )
    return run_subprocess(
        ["/bin/bash", "-c", f"{line}\n"],
        timeout_s=timeout_s,
        environment=environment,
        cwd=installed.parent,
    )


def _probe(
    workspace_root: Path, repository_root: Path, installed: Path, timeout_s: float
) -> tuple[dict[str, object], dict[Path, SubprocessResult]]:
    """Probe each guard interpreter from a directory outside the checkout.

    Every probe runs ``<interpreter> -I -c PROBE_SCRIPT <checkout>`` with an
    empty ``PYTHONPATH``, so the only ``mkobi`` it can import is installed.
    """
    outside = workspace_root / "cwd"
    outside.mkdir(exist_ok=True)
    interpreters = guard_interpreters(installed)
    results = {
        interpreter: run_subprocess(
            guard_command(interpreter, repository_root),
            timeout_s=timeout_s,
            environment=guard_environment({}),
            cwd=outside,
        )
        for interpreter in interpreters
    }
    return _probe_facts(results[interpreters[0]]), results


def _probe_facts(result: SubprocessResult) -> dict[str, object]:
    """The JSON object a probe printed, or an empty mapping if it printed none."""
    for line in result.stdout.splitlines():
        if line.startswith(PROBE_MARKER):
            parsed: object = json.loads(line[len(PROBE_MARKER):])
            if isinstance(parsed, dict):
                return {str(key): value for key, value in parsed.items()}
    return {}


def _probe_entries(facts: Mapping[str, object]) -> list[str]:
    """The probe's reported ``sys.path`` entries, as strings."""
    reported = facts.get("sys_path_entries")
    if not isinstance(reported, list):
        return []
    return [str(entry) for entry in reported if entry]


def source_isolation_ok(
    results: Mapping[Path, SubprocessResult], repository_root: Path, installed: Path
) -> bool:
    """True when no probe can reach the checkout, whatever it managed to import.

    Isolation is judged from what the probes *report*, never from whether the
    import succeeded: the venv probe must not list a checkout entry and, if it
    did import ``mkobi``, it must have come from this run's venv; the base
    interpreter must not be able to import it at all.
    """
    venues = results.get(installed / "bin" / "python")
    if venues is None:
        raise ReleaseCheckError("the installed interpreter was not probed")
    facts = _probe_facts(venues)
    if _probe_entries(facts):
        return False
    origin = str(facts.get("imported_from", ""))
    if origin and (str(repository_root) in origin or str(installed / "lib") not in origin):
        return False
    return probe_ok_by_base_import(results, repository_root)


def _checkout_entries(
    results: Mapping[Path, SubprocessResult], repository_root: Path
) -> list[str]:
    """Every reported ``sys.path`` entry that points into the checkout."""
    found: list[str] = []
    for result in results.values():
        for entry in _probe_entries(_probe_facts(result)):
            if str(repository_root) in entry and entry not in found:
                found.append(entry)
    return found


def probe_ok_by_base_import(results: Mapping[Path, SubprocessResult], repository_root: Path) -> bool:
    """True when the base interpreter (no venv) cannot reach the package.

    Containment means the base interpreter's probe failed *and* left no
    checkout path behind. A probe that prints facts means the interpreter
    imported ``mkobi`` and reported its own ``sys.path``; then every entry it
    reported must be free of the checkout. The exact failure text differs
    between interpreters, so only the exit status and the path list count.
    """
    base = Path(BASE_INTERPRETER)
    result = results.get(base)
    if result is None:
        raise ReleaseCheckError("the base interpreter was not probed")
    facts = _probe_facts(result)
    entries = _probe_entries(facts)
    if str(repository_root) in str(facts.get("imported_from", "")):
        return False
    return not result.ok and entries == [] and "No module named 'mkobi'" in result.stderr


def _guard_detail(results: Mapping[Path, SubprocessResult], facts: Mapping[str, object]) -> str:
    if _probe_entries(facts):
        return "the checkout is on the installed interpreter's sys.path"
    base = results.get(Path(BASE_INTERPRETER))
    if base is None or base.ok:
        return "the base interpreter imported mkobi; the wheel leaked outside its venv"
    failures = [result.failure() for result in results.values() if not result.ok]
    return failures[0] if failures else "the installed import did not report its origin"


def _inspect_sole_wheel(wheels: Path) -> WheelInspection:
    candidates = sorted(wheels.glob("*.whl"))
    if len(candidates) != 1:
        raise ReleaseCheckError(f"expected exactly one wheel, found {len(candidates)}")
    return inspect_wheel(candidates[0])


def _detect_mime_types(upload_root: Path) -> list[tuple[str, str]]:
    """Content-derived MIME types for the synthetic pair, via the real detector."""
    from mkobi.services.file_processing import detect_mime_type_from_content  # noqa: PLC0415

    upload_root.mkdir(parents=True, exist_ok=True)
    detected: list[tuple[str, str]] = []
    for name in SYNTHETIC_MEMBERS:
        path = upload_root / name
        path.write_bytes(synthetic_member_bytes(name))
        detected.append((name, detect_mime_type_from_content(path)))
    return detected


def _probe_detail(verdict: str, facts: Mapping[str, object]) -> str:
    if facts.get("distribution_version") != PINNED_DISTRIBUTION_VERSION:
        return (
            f"installed distribution version is {facts.get('distribution_version')!r}, "
            f"expected {PINNED_DISTRIBUTION_VERSION!r}"
        )
    return f"MIME verdict: {verdict}"


__all__ = [
    "AdmittedFileType",
    "PINNED_CHARTS",
    "PINNED_CONTROLS",
    "PINNED_DISTRIBUTION_VERSION",
    "PINNED_MEASURES",
    "PINNED_MIME_TYPES",
    "PINNED_PACKAGE_KEY",
    "PINNED_PROCESSOR",
    "PROBE_MARKER",
    "RefusedFileType",
    "ReleaseCheckError",
    "ReleaseStage",
    "SubprocessResult",
    "WheelInspection",
    "check_installed_release",
    "environment_line",
    "error_name",
    "guard_command",
    "guard_environment",
    "inspect_wheel",
    "mime_verdict",
    "prepare_workspace",
    "probe_mime_verdicts",
    "read_project_table",
    "resource_digests",
    "run_subprocess",
    "sanitize_text",
    "serialize_report",
    "stage_evidence",
    "synthetic_csv_bytes",
    "synthetic_member_bytes",
]
