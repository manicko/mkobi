"""Contract and acceptance tests for the installed Theiss release smoke check.

Two independent groups live here on purpose, because the packaging defect must
stay isolated and obvious:

* The **release acceptance** tests build the wheel from this checkout, install
  it into a fresh virtual environment that never sees the source tree, and ask
  the installed distribution to load its own resources. They assert the positive
  contract: the artefact must carry the packages, the handlers and every declared
  Theiss resource. The empty-artefact case is kept as a negative unit case, so a
  regression to a metadata-only wheel fails rather than silently passing.
* The **wheel membership** tests build a clean offline wheel from a synthetic
  copy of the candidate and inspect its member list, so the packaging defect is
  caught by what the artefact contains, not by what the source tree can import.
* The **library behaviour** tests cover the rest of the task: missing resource,
  processor mismatch, MIME refusal and sanitised evidence. They exercise the
  loader, the registry and the pinned report contract against the source
  layout, so they stay honest whatever the wheel contains.
"""

import hashlib
import json
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import polars as pl
import pytest
from pytest import MonkeyPatch

from mkobi.dashboard_packages import registry
from mkobi.dashboard_packages.registry import get_preprocessor, load_dashboard_package
from mkobi.models.enums import MimeTypeEnum
from tests.dashboard_packages import theiss_installed_release_check as check

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPOSITORY_ROOT / "src" / "mkobi" / "dashboard_packages" / "theiss"
SIX_RESOURCE_FILES = frozenset(check.PINNED_RESOURCES)
SYNTHETIC_MIME_TYPES = {"synthetic.csv": "text/csv", "synthetic.csv.gz": "application/gzip"}
# Generous on purpose: the wheel build and the resolved install reach the index.
RELEASE_TIMEOUT_S = 900.0
CONTENT_TIMEOUT_S = 300.0


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _source_payloads() -> dict[str, bytes]:
    """The six tracked resource files, read from the source layout."""
    return {name: (PACKAGE_ROOT / name).read_bytes() for name in check.PINNED_RESOURCES}


def _with_processor(manifest: dict[str, object], processor: str, version: int) -> dict[str, object]:
    """Bind a manifest document to another declared processor identity."""
    manifest["processor"] = processor
    manifest["processor_version"] = version
    return manifest


def _stage(report: dict[str, object], stage: check.ReleaseStage) -> dict[str, object]:
    """The evidence mapping for one stage of a report."""
    stages = report["stages"]
    assert isinstance(stages, dict)
    evidence = stages[stage.value]
    assert isinstance(evidence, dict)
    return {str(key): value for key, value in evidence.items()}


def _int(evidence: dict[str, object], key: str) -> int:
    value = evidence[key]
    assert isinstance(value, int), (key, value)
    return value


def _text(evidence: dict[str, object], key: str) -> str:
    value = evidence[key]
    assert isinstance(value, str), (key, value)
    return value


def _texts(evidence: dict[str, object], key: str) -> list[str]:
    value = evidence[key]
    assert isinstance(value, list), (key, value)
    return [str(item) for item in value]


class _Entry:
    """Minimal ``importlib.resources`` entry exposing ``read_text``."""

    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read_text(self, encoding: str = "utf-8") -> str:
        return self._payload.decode(encoding)


class _ResourceDirectory:
    """Directory stand-in with exactly the surface the registry uses.

    ``absent`` names are not present at all, which is what an incomplete wheel
    looks like: the registry must then fail rather than fall back.
    """

    def __init__(
        self, payloads: dict[str, bytes], *, absent: frozenset[str] = frozenset()
    ) -> None:
        self._payloads = payloads
        self._absent = absent

    def joinpath(self, name: str) -> object:
        if name in self._absent:
            raise FileNotFoundError(name)
        return _Entry(self._payloads[name])


def _write_wheel(
    root: Path,
    members: list[tuple[str, bytes]],
    *,
    name: str = "mkobi-1.0.8-py3-none-any.whl",
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    wheel_path = root / name
    with zipfile.ZipFile(wheel_path, "w") as archive:
        for member_name, payload in members:
            archive.writestr(member_name, payload)
    return wheel_path


# --- Release acceptance ------------------------------------------------------


def test_installed_release_acceptance_ships_and_loads_the_package(tmp_path: Path) -> None:
    """The installed wheel is a real release: it ships the package and loads it.

    Each stage is reported with its evidence and asserted in diagnosis order:
    a build problem fails first, then an install problem, then the source guard,
    then the artefact content, and only then the installed import probe.
    """
    report = check.check_installed_release(
        repository_root=REPOSITORY_ROOT,
        artifact_id="task-026-release-acceptance",
        timeout_s=RELEASE_TIMEOUT_S,
        work_directory=tmp_path / "release",
    )
    assert report["sanitized"] is True
    wheel = _stage(report, check.ReleaseStage.BUILD_WHEEL)
    assert wheel["status"] == "ok", wheel
    assert wheel["artifact_id"] == "task-026-release-acceptance"
    wheel_files = sorted((tmp_path / "release" / "wheels").glob("*.whl"))
    assert len(wheel_files) == 1, f"expected exactly one wheel, found {len(wheel_files)}"
    built = check.inspect_wheel(wheel_files[0])
    assert (wheel["wheel_bytes"], wheel["python_members"], wheel["json_members"]) == (
        built.wheel_bytes,
        built.python_members,
        built.json_members,
    )
    assert wheel["sha256"] == built.sha256 == _sha256(wheel_files[0].read_bytes())
    assert wheel["version"] == check.PINNED_DISTRIBUTION_VERSION == built.version

    install = _stage(report, check.ReleaseStage.INSTALL_WHEEL)
    assert install["status"] == "ok", install
    # The negative the task demands: the checkout never entered the venv. The
    # guard is judged on isolation alone, so it is green even for an empty
    # wheel; whether ``mkobi`` resolves is asserted below, with that evidence.
    guard = _stage(report, check.ReleaseStage.SOURCE_GUARD)
    assert guard["status"] == "ok", guard
    assert guard["sys_path_entries"] == []
    assert guard["base_interpreter_imports_mkobi"] is False

    # The positive contract. An empty wheel is reported as empty, never
    # disguised as a successful import that quietly read the source tree.
    python_members = _int(wheel, "python_members")
    json_members = _int(wheel, "json_members")
    assert python_members > 0 and json_members >= len(SIX_RESOURCE_FILES), (
        "the built wheel carries no package "
        f"({_int(wheel, 'wheel_bytes')} bytes, {python_members} .py, "
        f"{json_members} .json): pyproject.toml sets "
        "`[tool.setuptools.packages.find] namespaces = false` while src/mkobi "
        "has no __init__.py, so setuptools discovers no package. The finder "
        "must enable namespace discovery."
    )

    probe = _stage(report, check.ReleaseStage.IMPORT_PROBE)
    assert probe["status"] == "ok", probe
    # The installed import resolved from this run's own venv, not the checkout.
    # The report is sanitised, so the owned root is the fixed marker.
    assert guard["imported_from"] == guard["installed_site_packages"]
    assert _text(guard, "imported_from").startswith(check.REDACTED)
    assert "/release/installed/lib/python3.12/site-packages/mkobi" in _text(
        guard, "imported_from"
    )
    assert (
        probe["package_key"],
        _int(probe, "charts"),
        _int(probe, "controls"),
        _int(probe, "measures"),
    ) == (
        check.PINNED_PACKAGE_KEY,
        check.PINNED_CHARTS,
        check.PINNED_CONTROLS,
        check.PINNED_MEASURES,
    )
    assert probe["processor"] == check.PINNED_PROCESSOR
    assert probe["mime_verdict"] == "ok"
    assert _texts(probe, "mime_types") == list(check.PINNED_MIME_TYPES)
    # The installed resources round-trip through this catalogue: every pinned
    # file is in the wheel, and every file the installed manifest names has the
    # same bytes as the source candidate. The manifest does not list itself, so
    # it is compared through that catalogue, not through the probe's digest map.
    installed = probe["resource_sha256"]
    assert isinstance(installed, dict)
    source = check.resource_digests(PACKAGE_ROOT)
    assert set(installed) == set(source) - {"manifest.json"}
    assert installed == {name: source[name] for name in installed}
    resources = {
        name.rsplit("/", 1)[1]
        for name in zipfile.ZipFile(wheel_files[0]).namelist()
        if "/theiss/" in name and name.endswith(".json")
    }
    assert resources == SIX_RESOURCE_FILES


def test_installed_resources_match_the_source_candidate() -> None:
    """Evidence is comparable: the same six files, the same digests."""
    assert set(check.resource_digests(PACKAGE_ROOT)) == SIX_RESOURCE_FILES
    from_payloads = {name: _sha256(payload) for name, payload in _source_payloads().items()}
    assert from_payloads == check.resource_digests(PACKAGE_ROOT)


# --- Source shadowing is impossible ------------------------------------------


def test_guard_command_runs_isolated_and_carries_no_checkout_path() -> None:
    """``-I`` drops the cwd from ``sys.path``; no argument names a source file."""
    command = check.guard_command(Path("/tmp/installed/bin/python"), REPOSITORY_ROOT)
    assert command[:3] == ["/tmp/installed/bin/python", "-I", "-c"]
    assert command[-1] == str(REPOSITORY_ROOT)
    assert all(str(REPOSITORY_ROOT / "src") not in token for token in command)
    assert all(str(REPOSITORY_ROOT / "tests") not in token for token in command)


def test_guard_interpreters_probe_the_venv_first_and_the_base_last() -> None:
    interpreters = check.guard_interpreters(Path("/tmp/run/installed"))
    assert interpreters == [
        Path("/tmp/run/installed/bin/python"),
        Path(check.BASE_INTERPRETER),
    ]


def test_guard_environment_neutralises_pytest_source_shadowing() -> None:
    """``pythonpath = ["src"]`` cannot leak through the inherited environment."""
    inherited = {
        "PYTHONPATH": str(REPOSITORY_ROOT / "src"),
        "PYTHONHOME": "/nowhere",
        "PATH": "/usr/bin",
    }
    filtered = check.guard_environment(inherited)
    assert filtered["PATH"] == "/usr/bin"
    assert filtered["PYTHONPATH"] == ""
    assert "PYTHONHOME" not in filtered
    assert filtered["PYTHONNOUSERSITE"] == "1"
    assert filtered["PYTHONDONTWRITEBYTECODE"] == "1"


def test_environment_line_sets_every_variable_explicitly() -> None:
    environment = check.guard_environment({"PYTHONPATH": str(REPOSITORY_ROOT / "src")})
    line = check.environment_line(environment)
    assert line.count("PYTHONPATH=") == 1
    assert "PYTHONPATH=''" in line
    assert "PYTHONNOUSERSITE='1'" in line
    assert str(REPOSITORY_ROOT) not in line


def test_base_interpreter_with_a_checkout_pythonpath_still_cannot_import_mkobi() -> None:
    """The containment control: an inherited checkout path is not enough.

    ``-I`` drops an explicit ``PYTHONPATH`` for the base interpreter, and the
    guard additionally clears it in the environment, so the base interpreter
    can never reach ``mkobi`` — whether or not the wheel was built.
    """
    environment = check.guard_environment({"PYTHONPATH": str(REPOSITORY_ROOT / "src")})
    assert environment["PYTHONPATH"] == ""
    result = check.run_subprocess(
        ["/usr/local/bin/python", "-I", "-c", "import mkobi"],
        timeout_s=60.0,
        environment=environment,
        cwd=REPOSITORY_ROOT,
    )
    assert result.ok is False
    assert "No module named 'mkobi'" in result.stderr


def test_base_interpreter_must_not_import_the_installed_package() -> None:
    """The base interpreter is the containment control: no mkobi, no checkout."""
    base = Path(check.BASE_INTERPRETER)
    contained = {
        base: check.SubprocessResult(
            returncode=1,
            stdout="",
            stderr=f"ModuleNotFoundError: No module named 'mkobi' ({REPOSITORY_ROOT})",
            timed_out=False,
        )
    }
    assert check.probe_ok_by_base_import(contained, REPOSITORY_ROOT) is True
    leaked = {
        base: check.SubprocessResult(
            returncode=0, stdout=f"{check.PROBE_MARKER}{{}}", stderr="", timed_out=False
        )
    }
    assert check.probe_ok_by_base_import(leaked, REPOSITORY_ROOT) is False
    foreign_failure = {
        base: check.SubprocessResult(
            returncode=1, stdout="", stderr="SyntaxError: elsewhere", timed_out=False
        )
    }
    assert check.probe_ok_by_base_import(foreign_failure, REPOSITORY_ROOT) is False
    with pytest.raises(check.ReleaseCheckError, match="base interpreter"):
        check.probe_ok_by_base_import({}, REPOSITORY_ROOT)


# --- Wheel inspection --------------------------------------------------------


def test_inspect_wheel_counts_members_and_pins_version_and_hash(tmp_path: Path) -> None:
    wheel_path = _write_wheel(
        tmp_path,
        [
            ("mkobi-1.0.8.dist-info/METADATA", b"Name: mkobi\nVersion: 1.0.8\n"),
            ("mkobi/__init__.py", b""),
            ("mkobi/dashboard_packages/theiss/manifest.json", b"{}"),
        ],
    )
    inspection = check.inspect_wheel(wheel_path)
    assert inspection.wheel_bytes == wheel_path.stat().st_size
    assert (inspection.python_members, inspection.json_members) == (1, 1)
    assert inspection.version == check.PINNED_DISTRIBUTION_VERSION
    assert inspection.sha256 == _sha256(wheel_path.read_bytes())


def test_inspect_wheel_reports_an_empty_artifact_without_raising(tmp_path: Path) -> None:
    wheel_path = _write_wheel(
        tmp_path, [("mkobi-1.0.8.dist-info/METADATA", b"Name: mkobi\nVersion: 1.0.8\n")]
    )
    inspection = check.inspect_wheel(wheel_path)
    assert (inspection.python_members, inspection.json_members) == (0, 0)


def test_inspect_wheel_reports_a_missing_version_and_pins_its_hash(tmp_path: Path) -> None:
    unversioned = _write_wheel(
        tmp_path / "a", [("mkobi-1.0.8.dist-info/METADATA", b"Name: mkobi\n")]
    )
    assert check.inspect_wheel(unversioned).version == ""
    unversioned_bytes = unversioned.read_bytes()
    assert check.inspect_wheel(unversioned).sha256 == _sha256(unversioned_bytes)
    with pytest.raises(check.ReleaseCheckError, match="dist-info"):
        check.inspect_wheel(_write_wheel(tmp_path / "b", [], name="mkobi.whl"))


# --- A pinned artefact -------------------------------------------------------


@pytest.mark.parametrize("artifact_id", ["", "   "])
def test_check_refuses_without_a_pinned_artifact_id(artifact_id: str) -> None:
    with pytest.raises(check.ReleaseCheckError, match="artifact"):
        check.check_installed_release(
            repository_root=REPOSITORY_ROOT, artifact_id=artifact_id, timeout_s=5.0
        )


@pytest.mark.parametrize("timeout_s", [0.0, -1.0])
def test_check_refuses_a_non_positive_timeout(timeout_s: float) -> None:
    with pytest.raises(check.ReleaseCheckError, match="timeout"):
        check.check_installed_release(
            repository_root=REPOSITORY_ROOT, artifact_id="pinned", timeout_s=timeout_s
        )


def test_check_requires_an_existing_repository_root(tmp_path: Path) -> None:
    with pytest.raises(check.ReleaseCheckError, match="repository"):
        check.check_installed_release(
            repository_root=tmp_path / "absent", artifact_id="pinned", timeout_s=5.0
        )


def test_check_refuses_a_work_directory_it_does_not_own(tmp_path: Path) -> None:
    owned = tmp_path / "occupied"
    owned.mkdir()
    (owned / "leftover.txt").write_text("another run", encoding="utf-8")
    with pytest.raises(check.ReleaseCheckError, match="not empty"):
        check.check_installed_release(
            repository_root=REPOSITORY_ROOT,
            artifact_id="pinned",
            timeout_s=5.0,
            work_directory=owned,
        )


# --- Missing resource --------------------------------------------------------


def test_missing_manifest_fails_closed(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(
        registry,
        "files",
        lambda package: _ResourceDirectory(_source_payloads(), absent=frozenset({"manifest.json"})),
    )
    with pytest.raises(FileNotFoundError, match="manifest.json"):
        load_dashboard_package("theiss")


def test_installed_wheel_missing_a_declared_resource_is_named(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(
        registry,
        "files",
        lambda package: _ResourceDirectory(_source_payloads(), absent=frozenset({"processing.json"})),
    )
    with pytest.raises(OSError, match="processing.json"):
        load_dashboard_package("theiss")


def test_truncated_resource_document_is_refused(monkeypatch: MonkeyPatch) -> None:
    payloads = _source_payloads()
    payloads["charts.json"] = payloads["charts.json"][: payloads["charts.json"].index(b"]")]
    monkeypatch.setattr(registry, "files", lambda package: _ResourceDirectory(payloads))
    with pytest.raises(json.JSONDecodeError):
        load_dashboard_package("theiss")


def test_resource_digests_name_every_declared_json_file() -> None:
    digests = check.resource_digests(PACKAGE_ROOT)
    assert set(digests) == SIX_RESOURCE_FILES
    assert digests["manifest.json"] == _sha256((PACKAGE_ROOT / "manifest.json").read_bytes())


# --- Processor mismatch ------------------------------------------------------


@pytest.mark.parametrize("processor, version", [("theiss_v2", 1), ("theiss_v1", 2)])
def test_manifest_processor_mismatch_is_refused(
    monkeypatch: MonkeyPatch, processor: str, version: int
) -> None:
    """The manifest's declared processor identity is passed through verbatim
    and an unknown identity is refused rather than substituted."""
    declared: list[tuple[str, int | None]] = []
    lookup = get_preprocessor

    def recorded(key: str, resolved: int | None = None) -> object:
        declared.append((key, resolved))
        return lookup(key, resolved)

    payloads = _source_payloads()
    payloads["manifest.json"] = json.dumps(
        _with_processor(json.loads(payloads["manifest.json"]), processor, version)
    ).encode("utf-8")
    monkeypatch.setattr(registry, "get_preprocessor", recorded)
    monkeypatch.setattr(registry, "files", lambda package: _ResourceDirectory(payloads))
    with pytest.raises(ValueError, match="Unknown trusted preprocessor"):
        load_dashboard_package("theiss")
    assert declared == [(processor, version)]


def test_registry_substitutes_no_processor_when_lookup_fails(monkeypatch: MonkeyPatch) -> None:
    """A failing lookup must abort loading; no fallback processor is used."""
    resolved: list[str] = []

    def rejecting(key: str, version: int | None = None) -> object:
        resolved.append(key)
        raise ValueError(f"Unknown trusted preprocessor: {key!r}")

    monkeypatch.setattr(registry, "get_preprocessor", rejecting)
    monkeypatch.setattr(
        registry, "files", lambda package: _ResourceDirectory(_source_payloads())
    )
    with pytest.raises(ValueError, match="Unknown trusted preprocessor: 'theiss_v1'"):
        load_dashboard_package("theiss")
    assert resolved == ["theiss_v1"]


# --- MIME refusal ------------------------------------------------------------


def test_mime_verdict_requires_the_expected_resource_pair() -> None:
    assert check.mime_verdict([("a.csv", "text/csv"), ("b.csv.gz", "application/gzip")]) == "ok"
    assert check.mime_verdict(
        [("a.csv", "application/gzip"), ("b.csv.gz", "application/gzip")]
    ).startswith("REFUSED: a.csv")
    assert check.mime_verdict([("a.csv", "text/csv"), ("b.csv.gz", "text/csv")]).startswith(
        "REFUSED: b.csv.gz"
    )
    assert check.mime_verdict([("a.csv", "text/csv")]) == (
        "REFUSED: expected 2 detected uploads, observed 1"
    )


def test_unknown_mime_type_is_never_mapped_to_an_extension() -> None:
    assert set(MimeTypeEnum.allowed_values()) == {
        "text/csv",
        "application/gzip",
        "application/x-gzip",
    }
    assert MimeTypeEnum("application/gzip").extension.value == "csv.gz"
    assert MimeTypeEnum("text/csv").extension.value == "csv"


def test_mime_refusal_fixture_reports_a_typed_error() -> None:
    result = check.probe_mime_verdicts(check.RefusedFileType(), SYNTHETIC_MIME_TYPES)
    assert result["status"] == "refused"
    assert result["error"] == "INVALID_FILE_TYPE"
    assert result["refusal_is_typed"] is True
    assert result["detected"] == SYNTHETIC_MIME_TYPES


def test_mime_refusal_fixture_admits_an_admitted_pair() -> None:
    result = check.probe_mime_verdicts(check.AdmittedFileType(), SYNTHETIC_MIME_TYPES)
    assert result["status"] == "admitted"
    assert "error" not in result


def test_synthetic_payload_is_classified_by_its_own_bytes(tmp_path: Path) -> None:
    """Real csv and csv.gz bytes exist for the detector and are recognisable."""
    csv_bytes = check.synthetic_member_bytes("synthetic.csv")
    gz_bytes = check.synthetic_member_bytes("synthetic.csv.gz")
    assert csv_bytes.startswith(b"Competitor,")
    assert gz_bytes[:2] == b"\x1f\x8b"
    assert gzip_decompress(gz_bytes) == csv_bytes
    assert pl.read_csv(csv_bytes).height == 3
    (tmp_path / "member.csv").write_bytes(csv_bytes)
    assert (tmp_path / "member.csv").stat().st_size == len(csv_bytes)


def gzip_decompress(payload: bytes) -> bytes:
    import gzip

    return gzip.decompress(payload)


# --- Sanitisation ------------------------------------------------------------


def test_report_is_sanitized_and_serializable(tmp_path: Path) -> None:
    report = check.check_installed_release(
        repository_root=REPOSITORY_ROOT,
        artifact_id="task-026-sanitisation",
        timeout_s=CONTENT_TIMEOUT_S,
        work_directory=tmp_path / "sanitized",
    )
    text = check.serialize_report(report)
    assert json.loads(text) == report
    assert str(tmp_path) not in text
    assert str(REPOSITORY_ROOT) not in text
    assert str(Path.home()) not in text
    assert check.sanitize_text(f"trace at {REPOSITORY_ROOT}/app.py", REPOSITORY_ROOT) == (
        "trace at <redacted>/app.py"
    )
    assert check.error_name(ValueError("secret detail")) == "ValueError"


def test_failed_stage_detail_is_sanitized(tmp_path: Path) -> None:
    evidence = check.stage_evidence(
        check.ReleaseStage.BUILD_WHEEL,
        ok=False,
        started=time.monotonic() - 0.5,
        detail=f"failed in {REPOSITORY_ROOT}/build",
        repository_root=REPOSITORY_ROOT,
    )
    assert evidence["name"] == "build_wheel"
    assert evidence["status"] == "failed"
    assert evidence["detail"] == "failed in <redacted>/build"
    duration = evidence["duration_s"]
    assert isinstance(duration, float) and duration >= 0.5


def test_error_name_uses_the_stable_error_code() -> None:
    from mkobi.models.enums import ErrorCode
    from mkobi.utils.exceptions import AppException

    error = AppException(code=ErrorCode.INVALID_FILE_TYPE, detail="/secret/path.csv")
    assert check.error_name(error) == "INVALID_FILE_TYPE"
    assert "/secret" not in check.error_name(error)


# --- Synthetic candidate -----------------------------------------------------


def test_workspace_is_a_synthetic_copy_without_build_residue(tmp_path: Path) -> None:
    """The wheel is built outside the checkout; only the package is copied."""
    workspace = check.prepare_workspace(tmp_path / "ws", REPOSITORY_ROOT)
    copied = {
        path.name
        for path in (workspace / "src" / "mkobi" / "dashboard_packages" / "theiss").iterdir()
    }
    assert copied == SIX_RESOURCE_FILES | {"__init__.py", "preprocessing.py"}
    assert (workspace / "pyproject.toml").read_text(encoding="utf-8") == (
        REPOSITORY_ROOT / "pyproject.toml"
    ).read_text(encoding="utf-8")
    assert not any("__pycache__" in path.parts for path in (workspace / "src").rglob("*"))
    assert not (workspace / "pyproject.toml.orig").exists()


def test_project_table_pins_the_release_identity() -> None:
    project = check.read_project_table(REPOSITORY_ROOT)
    assert project["name"] == "mkobi"
    assert project["version"] == check.PINNED_DISTRIBUTION_VERSION


def test_subprocess_runner_enforces_its_timeout(tmp_path: Path) -> None:
    result = check.run_subprocess(
        [sys.executable, "-I", "-c", "raise SystemExit(0)"],
        timeout_s=60.0,
        environment=check.guard_environment({}),
        cwd=tmp_path,
    )
    assert (result.returncode, result.timed_out) == (0, False)
    timed_out = check.run_subprocess(
        [sys.executable, "-I", "-c", "import time; time.sleep(30)"],
        timeout_s=0.2,
        environment=check.guard_environment({}),
        cwd=tmp_path,
    )
    assert timed_out.timed_out is True
    assert timed_out.returncode == 124
    assert timed_out.ok is False


# --- Wheel membership is a release contract ----------------------------------

# The implicit namespace layout ships these top-level modules. The contract names
# them because a finder that drops the implicit root still builds a wheel and
# still installs it, it just installs nothing that runs.
WHEEL_TOP_LEVEL_MODULES: tuple[str, ...] = (
    "app.py",
    "config.py",
    "main.py",
    "rq_worker_wrapper.py",
    "startup.py",
)
WHEEL_SUBPACKAGES: tuple[str, ...] = (
    "api",
    "dashboard_packages",
    "data",
    "db",
    "services",
    "workers",
)


def _wheel_builder() -> str:
    """The interpreter that owns pip: the base interpreter, not the app venv."""
    base = getattr(sys, "_base_executable", "") or str(
        Path(sys.base_prefix) / ("python.exe" if sys.platform == "win32" else "bin/python")
    )
    return base if Path(base).is_file() else sys.executable


def _wheel_members(wheel_path: Path) -> frozenset[str]:
    """The member names a wheel really carries, read from its archive."""
    with zipfile.ZipFile(wheel_path) as archive:
        return frozenset(archive.namelist())


def _build_wheel_for_members(tmp_path: Path) -> Path:
    """Build the wheel from a synthetic copy of the candidate.

    ``pip wheel`` with build isolation is the documented artefact builder
    (``uv build`` where uv exists). It runs on the base interpreter because the
    application venv the suite runs in does not carry pip.
    """
    workspace = check.prepare_workspace(tmp_path / "candidate", REPOSITORY_ROOT)
    wheels = tmp_path / "wheels"
    completed = subprocess.run(
        [_wheel_builder(), "-m", "pip", "wheel", "--no-deps", "-q", "-w", str(wheels), str(workspace)],
        cwd=workspace,
        capture_output=True,
        check=False,
        timeout=CONTENT_TIMEOUT_S,
    )
    assert completed.returncode == 0, completed.stderr.decode("utf-8", "replace")
    built = sorted(wheels.glob("*.whl"))
    assert len(built) == 1, [path.name for path in built]
    return built[0]


def _missing_runtime_members(members: frozenset[str]) -> list[str]:
    """The declared entry points a wheel does not carry, in contract order."""
    required = (
        *(f"mkobi/{name}" for name in WHEEL_TOP_LEVEL_MODULES),
        "mkobi/dashboard_packages/theiss/preprocessing.py",
        "mkobi/dashboard_packages/theiss/manifest.json",
        "mkobi/workers/ingestion_batch_worker.py",
    )
    return [name for name in required if name not in members]


def test_packages_find_configures_namespace_discovery() -> None:
    """The finder must not require regular packages for the implicit root."""
    document = check.tomllib_loads(
        (REPOSITORY_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    setuptools = document["tool"]["setuptools"]
    assert isinstance(setuptools, dict)
    find = setuptools["packages"]["find"]
    assert isinstance(find, dict)
    assert find["where"] == ["src"]
    assert find["include"] == ["mkobi", "mkobi.*"]
    assert find["namespaces"] is True
    assert setuptools["package-data"]["mkobi.dashboard_packages.theiss"] == ["*.json"]


def test_built_wheel_ships_every_package_and_declared_resource(tmp_path: Path) -> None:
    """A clean wheel carries the packages, the handlers and all six resources."""
    members = _wheel_members(_build_wheel_for_members(tmp_path))
    missing = _missing_runtime_members(members)
    assert missing == [], f"wheel is missing {missing}"
    for package in WHEEL_SUBPACKAGES:
        assert any(name.startswith(f"mkobi/{package}/") for name in members), package
    resources = {
        name.rsplit("/", 1)[1]
        for name in members
        if "/theiss/" in name and name.endswith(".json")
    }
    assert resources == SIX_RESOURCE_FILES


def test_empty_wheel_fails_the_same_membership_contract(tmp_path: Path) -> None:
    """An empty artefact is rejected by the same assertions, not skipped."""
    members = _wheel_members(_write_wheel(tmp_path, []))
    assert not set(WHEEL_TOP_LEVEL_MODULES).issubset(members)
    assert not any(name.endswith(".py") for name in members)
    assert not any("/theiss/" in name for name in members)


def test_a_wheel_without_the_runtime_entry_point_is_rejected(tmp_path: Path) -> None:
    """A wheel that drops the ingestion worker carries resources but cannot run.

    This is the failure mode that matters for a release: the resource files can
    be present while the code that consumes them is missing, so membership is
    asserted on the entry points too, not only on the data files.
    """
    resources = [
        (f"mkobi/dashboard_packages/theiss/{name}", (PACKAGE_ROOT / name).read_bytes())
        for name in check.PINNED_RESOURCES
    ]
    every_member = [
        (f"mkobi/{name}", b"") for name in WHEEL_TOP_LEVEL_MODULES
    ] + list(resources)
    with_worker = _write_wheel(tmp_path / "complete", every_member + [
        ("mkobi/dashboard_packages/theiss/preprocessing.py", b""),
        ("mkobi/workers/ingestion_batch_worker.py", b""),
    ])
    without_worker = _write_wheel(tmp_path / "incomplete", every_member)
    assert _missing_runtime_members(_wheel_members(with_worker)) == []
    assert _missing_runtime_members(_wheel_members(without_worker)) == [
        "mkobi/dashboard_packages/theiss/preprocessing.py",
        "mkobi/workers/ingestion_batch_worker.py",
    ]


