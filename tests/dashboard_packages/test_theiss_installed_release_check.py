"""Contract and acceptance tests for the installed Theiss release smoke check.

Two independent groups live here on purpose, because the release artefact must
stay isolated and obvious:

* The **deterministic** group — everything in the default pytest selection —
  proves the artefact contract from synthetic inputs only: wheel member lists
  from hand-written ``zipfile`` archives, source-layout resource digests, the
  loader, the registry, the pinned report and the sanitised evidence, plus the
  offline wheelhouse preflight and the pinned release command strings. It
  performs **no network access** and builds no wheel, so ordinary verification
  never depends on a package index.
* The **explicit release acceptance** test builds the wheel from this checkout,
  installs it into a fresh virtual environment that never sees the source tree,
  and asks the installed distribution to load its own resources. It runs only
  when an operator names it (``pytest -m release``) or through the module's
  command line, and it demands an operator-supplied offline wheelhouse.
"""

import hashlib
import io
import json
import os
import platform
import re
import shlex
import shutil
import stat
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import polars as pl
import pytest
from pytest import MonkeyPatch

from mkobi.dashboard_packages import registry
from mkobi.dashboard_packages.registry import get_preprocessor, load_dashboard_package
from mkobi.models.enums import MimeTypeEnum
from tests.dashboard_packages import theiss_installed_release_check as check

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
# A credential-shaped marker that must never reach the identity document.
REPORT_SECRET_MARKER = "super-secret-release-credential"
PACKAGE_ROOT = REPOSITORY_ROOT / "src" / "mkobi" / "dashboard_packages" / "theiss"
SIX_RESOURCE_FILES = frozenset(check.PINNED_RESOURCES)
SYNTHETIC_MIME_TYPES = {
    "synthetic.csv": "text/csv",
    "synthetic.csv.gz": "application/gzip",
}
# Generous on purpose: the explicit release install resolves the locked wheels.
RELEASE_TIMEOUT_S = 900.0


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _source_payloads() -> dict[str, bytes]:
    """The six tracked resource files, read from the source layout."""
    return {name: (PACKAGE_ROOT / name).read_bytes() for name in check.PINNED_RESOURCES}


def _with_processor(
    manifest: dict[str, object], processor: str, version: int
) -> dict[str, object]:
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

# The synthetic happy-path report. It is the exact shape ``check_installed_release``
# returns when every stage succeeds, so the pinned report contract can be
# asserted without a wheel build, an install or a package index.
SYNTHETIC_INSTALLED_ROOT = "/release/installed/lib/python3.12/site-packages/mkobi"


@pytest.fixture
def owned_run_root(tmp_path: Path) -> Iterator[Path]:
    """A run root this test owns, so the report's sanitiser can redact it.

    :func:`check.sanitize_text` redacts the roots the caller names — the real
    invocation names the checkout, the wheelhouse and the home directory — and
    nothing else. A test therefore has to *own* the root it points the run at,
    or it is proving that an unrelated path is left alone (which is also true,
    and is tested separately). ``tmp_path`` is such a root: it is under the
    session's ``basetemp``, which is the checkout's ``.ai/tmp`` on the host and
    ``/tmp/pytest-of-…`` in the Linux container. The checkout itself is mounted
    read-only there, so the report's own root never has to be written.
    """
    root = tmp_path / "owned-run"
    root.mkdir(parents=True)
    yield root


def _synthetic_probe(
    installed: Path,
) -> tuple[dict[str, object], dict[Path, check.SubprocessResult], Path]:
    """A probe pair that reports the installed venv and a contained base.

    The run root is part of what the probe reports, so it is also the root the
    report's sanitiser must own: the real invocation installs into its own run
    root, and the report redacts exactly that root.
    """
    venv = installed / "bin" / "python"
    site_packages = str(installed / "lib" / "python3.12" / "site-packages" / "mkobi")
    facts: dict[str, object] = {
        "checkout": str(REPOSITORY_ROOT),
        "sys_path_entries": [],
        "imported_from": site_packages,
        "distribution_version": check.PINNED_DISTRIBUTION_VERSION,
        "package_key": check.PINNED_PACKAGE_KEY,
        "package_version": "1.0.8",
        "charts": check.PINNED_CHARTS,
        "controls": check.PINNED_CONTROLS,
        "measures": check.PINNED_MEASURES,
        "processor": "prepare_source_v2",
        "processor_key": "theiss_v1",
        "processor_version": 2,
        "resource_sha256": {
            name: digest
            for name, digest in check.resource_digests(PACKAGE_ROOT).items()
        },
    }
    results = {
        venv: check.SubprocessResult(
            returncode=0,
            stdout=f"{check.PROBE_MARKER}{json.dumps(facts)}",
            stderr="",
            timed_out=False,
        ),
        Path(check.BASE_INTERPRETER): check.SubprocessResult(
            returncode=1,
            stdout="",
            stderr="ModuleNotFoundError: No module named 'mkobi'",
            timed_out=False,
        ),
    }
    return facts, results, installed


def test_release_report_carries_every_stage_and_the_artifact_identity(
    owned_run_root: Path, monkeypatch: MonkeyPatch
) -> None:
    """A successful run reports all four stages, the evidence and an identity.

    The stage implementations are replaced by the synthetic pair, so this test
    pins the *report contract* only; the real build and install belong to the
    explicit release check.
    """
    run_root = owned_run_root / "run"
    facts, results, installed = _synthetic_probe(run_root / "release" / "installed")
    monkeypatch.setattr(check, "_probe", lambda *_: (facts, results))
    monkeypatch.setattr(
        check,
        "_detect_mime_types",
        lambda _: list(
            zip(check.SYNTHETIC_MEMBERS, check.PINNED_MIME_TYPES, strict=True)
        ),
    )
    wheel_path = _write_wheel(
        owned_run_root / "staged" / "wheels",
        [
            ("mkobi-1.0.8.dist-info/METADATA", b"Name: mkobi\nVersion: 1.0.8\n"),
            ("mkobi/app.py", b""),
            ("mkobi/dashboard_packages/theiss/manifest.json", b"{}"),
        ],
    )
    monkeypatch.setattr(
        check, "_build_wheel", lambda *_: check.SubprocessResult(0, "", "", False)
    )
    monkeypatch.setattr(
        check, "_inspect_sole_wheel", lambda _: check.inspect_wheel(wheel_path)
    )
    monkeypatch.setattr(
        check, "_install_wheel", lambda *_: check.SubprocessResult(0, "", "", False)
    )

    complete_wheelhouse = _write_matching_wheelhouse(run_root / "wheelhouse")
    report = check.check_installed_release(
        repository_root=REPOSITORY_ROOT,
        artifact_id="task-035-report-contract",
        timeout_s=5.0,
        work_directory=run_root / "release",
        wheelhouse=complete_wheelhouse,
        lock_file=_write_lock(run_root / "uv.lock", _locked_member("alpha_dependency")),
        release=False,
    )
    assert report["sanitized"] is True
    assert report["verdict"] == "ok"
    assert set(report["stages"]) == {stage.value for stage in check.ReleaseStage}
    wheel = _stage(report, check.ReleaseStage.BUILD_WHEEL)
    assert wheel["artifact_id"] == "task-035-report-contract"
    assert (wheel["python_members"], wheel["json_members"]) == (1, 1)
    assert wheel["version"] == check.PINNED_DISTRIBUTION_VERSION
    guard = _stage(report, check.ReleaseStage.SOURCE_GUARD)
    # The report is sanitised: the marker replaces the run's own root and nothing
    # else, so the owned venv layout after it survives the second pass.
    assert _text(guard, "imported_from") == (
        f"{check.REDACTED}/installed/lib/python3.12/site-packages/mkobi"
    )
    assert _text(guard, "imported_from").endswith(
        "/installed/lib/python3.12/site-packages/mkobi"
    )
    assert _text(guard, "installed_site_packages") == (
        f"{check.REDACTED}/installed/lib/python3.12/site-packages/mkobi"
    )
    probe = _stage(report, check.ReleaseStage.IMPORT_PROBE)
    assert probe["mime_verdict"] == "ok"
    assert _texts(probe, "mime_types") == list(check.PINNED_MIME_TYPES)
    installed_digests = probe["resource_sha256"]
    assert isinstance(installed_digests, dict)
    source = check.resource_digests(PACKAGE_ROOT)
    assert installed_digests == {name: source[name] for name in installed_digests}
    assert str(installed) not in check.serialize_report(report)

    identity = check.release_artifact_identity(report)
    assert identity.artifact_id == "task-035-report-contract"
    assert identity.sha256 == wheel["sha256"]
    assert identity.version == check.PINNED_DISTRIBUTION_VERSION
    assert identity.distribution == "mkobi==1.0.8"


# --- The machine-readable identity document --------------------------------


def _passing_report(tmp_path: Path, monkeypatch: MonkeyPatch) -> dict[str, object]:
    """Build the synthetic all-stages-ok report through the real code path."""
    run_root = tmp_path / "run"
    facts, results, _installed = _synthetic_probe(run_root / "release" / "installed")
    monkeypatch.setattr(check, "_probe", lambda *_: (facts, results))
    monkeypatch.setattr(
        check,
        "_detect_mime_types",
        lambda _: list(
            zip(check.SYNTHETIC_MEMBERS, check.PINNED_MIME_TYPES, strict=True)
        ),
    )
    wheel_path = _write_wheel(
        tmp_path / "staged" / "wheels",
        [
            ("mkobi-1.0.8.dist-info/METADATA", b"Name: mkobi\nVersion: 1.0.8\n"),
            ("mkobi/app.py", b""),
            ("mkobi/dashboard_packages/theiss/manifest.json", b"{}"),
        ],
    )
    monkeypatch.setattr(
        check, "_build_wheel", lambda *_: check.SubprocessResult(0, "", "", False)
    )
    monkeypatch.setattr(
        check, "_inspect_sole_wheel", lambda _: check.inspect_wheel(wheel_path)
    )
    monkeypatch.setattr(
        check, "_install_wheel", lambda *_: check.SubprocessResult(0, "", "", False)
    )
    return check.check_installed_release(
        repository_root=REPOSITORY_ROOT,
        artifact_id="task-065-identity",
        timeout_s=5.0,
        work_directory=run_root / "release",
        wheelhouse=_write_matching_wheelhouse(run_root / "wheelhouse"),
        lock_file=_write_lock(run_root / "uv.lock", _locked_member("alpha_dependency")),
        release=False,
    )


def test_a_passing_run_emits_one_parseable_identity_document(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """The identity document is the stdout contract a consumer parses.

    One JSON object, a stable schema version, and the actual wheel SHA-256,
    artifact id, distribution and trusted resource hashes from the completed
    installed stage -- no host path and no credential.
    """
    report = _passing_report(tmp_path, monkeypatch)
    # A credential-shaped environment value must never reach the document.
    monkeypatch.setenv("DATABASE__PASSWORD", REPORT_SECRET_MARKER)
    document = check.release_identity_document(report)
    text = json.dumps(document, sort_keys=True)

    assert document["schema_version"] == check.RELEASE_EVIDENCE_SCHEMA_VERSION
    assert document["sanitized"] is True
    assert document["verdict"] == "ok"
    assert document["passing"] is True
    identity = document["identity"]
    assert isinstance(identity, dict)
    assert identity["artifact_id"] == "task-065-identity"
    wheel = _stage(report, check.ReleaseStage.BUILD_WHEEL)
    assert identity["wheel_sha256"] == wheel["sha256"]
    assert len(str(identity["wheel_sha256"])) == 64
    assert identity["distribution"] == "mkobi==1.0.8"
    probe = _stage(report, check.ReleaseStage.IMPORT_PROBE)
    assert identity["resource_sha256"] == probe["resource_sha256"]
    assert identity["resource_sha256"]
    # No host path and no credential survive into the document.
    assert str(tmp_path) not in text
    assert REPORT_SECRET_MARKER not in text


def test_a_failed_run_never_emits_a_passing_identity(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """A report whose build stage failed has no identity and is not passing."""
    report = check.check_installed_release(
        repository_root=REPOSITORY_ROOT,
        artifact_id="task-065-failed",
        timeout_s=RELEASE_TIMEOUT_S,
        work_directory=tmp_path / "release",
        wheelhouse=_write_pinned_wheels(tmp_path / "wheelhouse"),
        lock_file=_write_lock(tmp_path / "uv.lock", _locked_member("alpha_dependency")),
    )
    assert report["verdict"] != "ok"
    document = check.release_identity_document(report)
    assert document["passing"] is False
    assert document["identity"] is None


def test_a_preflight_refusal_emits_no_identity_on_stdout(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """A refused run writes one document with no identity and returns 2."""
    monkeypatch.delenv(check.RELEASE_WHEELHOUSE_ENV, raising=False)
    monkeypatch.setenv("MKOBI_RELEASE_ARTIFACT_ID", "task-065-refused")
    stream = io.StringIO()
    code = check.run_release_check(REPOSITORY_ROOT, json_output=True, stream=stream)
    assert code == 2
    document = json.loads(stream.getvalue())
    assert document["verdict"] == "refused"
    assert document["passing"] is False
    assert document["identity"] is None


def test_json_mode_keeps_operator_logs_off_stdout(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """The JSON document is the only thing on the output stream.

    ``run_release_check`` is driven with the synthetic report so the assertion is
    about the stream contract, not about a real wheel build.
    """
    report = _passing_report(tmp_path, monkeypatch)
    monkeypatch.setattr(check, "check_installed_release", lambda **_: report)
    monkeypatch.setattr(check, "wheelhouse_from_environment", lambda: tmp_path)
    monkeypatch.setenv("MKOBI_RELEASE_ARTIFACT_ID", "task-065-identity")
    stream = io.StringIO()
    code = check.run_release_check(REPOSITORY_ROOT, json_output=True, stream=stream)
    assert code == 0
    text = stream.getvalue()
    document = json.loads(text)
    assert document["passing"] is True
    # Exactly one JSON document: parsing consumed the whole stream.
    assert text.strip().startswith("{") and text.strip().endswith("}")
    assert "installed release check artifact" not in text


def test_release_report_marks_unreachable_stages_skipped(tmp_path: Path) -> None:
    """A build that never happened leaves the later stages named, not absent."""
    report = check.check_installed_release(
        repository_root=REPOSITORY_ROOT,
        artifact_id="task-035-preflight",
        timeout_s=RELEASE_TIMEOUT_S,
        work_directory=tmp_path / "release",
        wheelhouse=_write_pinned_wheels(tmp_path / "wheelhouse"),
        lock_file=_write_lock(tmp_path / "uv.lock", _locked_member("alpha_dependency")),
    )
    stages = report["stages"]
    assert isinstance(stages, dict)
    assert [stages[stage.value]["status"] for stage in check.ReleaseStage] == [
        "failed",
        "skipped",
        "skipped",
        "skipped",
    ]


def test_installed_resources_match_the_source_candidate() -> None:
    """Evidence is comparable: the same six files, the same digests."""
    assert set(check.resource_digests(PACKAGE_ROOT)) == SIX_RESOURCE_FILES
    from_payloads = {
        name: _sha256(payload) for name, payload in _source_payloads().items()
    }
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


def test_base_interpreter_with_a_checkout_pythonpath_still_cannot_import_mkobi() -> (
    None
):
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


def test_inspect_wheel_reports_an_empty_artifact_without_raising(
    tmp_path: Path,
) -> None:
    wheel_path = _write_wheel(
        tmp_path, [("mkobi-1.0.8.dist-info/METADATA", b"Name: mkobi\nVersion: 1.0.8\n")]
    )
    inspection = check.inspect_wheel(wheel_path)
    assert (inspection.python_members, inspection.json_members) == (0, 0)


def test_inspect_wheel_reports_a_missing_version_and_pins_its_hash(
    tmp_path: Path,
) -> None:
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
            wheelhouse=tmp_path / "wheelhouse",
            lock_file=_write_lock(
                tmp_path / "uv.lock", _locked_member("alpha_dependency")
            ),
        )


# --- Missing resource --------------------------------------------------------


def test_missing_manifest_fails_closed(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(
        registry,
        "files",
        lambda package: _ResourceDirectory(
            _source_payloads(), absent=frozenset({"manifest.json"})
        ),
    )
    with pytest.raises(FileNotFoundError, match="manifest.json"):
        load_dashboard_package("theiss")


def test_installed_wheel_missing_a_declared_resource_is_named(
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        registry,
        "files",
        lambda package: _ResourceDirectory(
            _source_payloads(), absent=frozenset({"processing.json"})
        ),
    )
    with pytest.raises(OSError, match="processing.json"):
        load_dashboard_package("theiss")


def test_truncated_resource_document_is_refused(monkeypatch: MonkeyPatch) -> None:
    payloads = _source_payloads()
    payloads["charts.json"] = payloads["charts.json"][
        : payloads["charts.json"].index(b"]")
    ]
    monkeypatch.setattr(registry, "files", lambda package: _ResourceDirectory(payloads))
    with pytest.raises(json.JSONDecodeError):
        load_dashboard_package("theiss")


def test_resource_digests_name_every_declared_json_file() -> None:
    digests = check.resource_digests(PACKAGE_ROOT)
    assert set(digests) == SIX_RESOURCE_FILES
    assert digests["manifest.json"] == _sha256(
        (PACKAGE_ROOT / "manifest.json").read_bytes()
    )


# --- Processor mismatch ------------------------------------------------------


@pytest.mark.parametrize("processor, version", [("theiss_v2", 1), ("theiss_v1", 3)])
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


def test_registry_substitutes_no_processor_when_lookup_fails(
    monkeypatch: MonkeyPatch,
) -> None:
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
    assert (
        check.mime_verdict([("a.csv", "text/csv"), ("b.csv.gz", "application/gzip")])
        == "ok"
    )
    assert check.mime_verdict([
        ("a.csv", "application/gzip"),
        ("b.csv.gz", "application/gzip"),
    ]).startswith("REFUSED: a.csv")
    assert check.mime_verdict([
        ("a.csv", "text/csv"),
        ("b.csv.gz", "text/csv"),
    ]).startswith("REFUSED: b.csv.gz")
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
        artifact_id="task-035-sanitisation",
        timeout_s=RELEASE_TIMEOUT_S,
        work_directory=tmp_path / "sanitized",
        wheelhouse=_write_pinned_wheels(tmp_path / "wheelhouse"),
        lock_file=_write_lock(tmp_path / "uv.lock", _locked_member("alpha_dependency")),
    )
    text = check.serialize_report(report)
    assert json.loads(text) == report
    assert str(tmp_path) not in text
    assert str(REPOSITORY_ROOT) not in text
    assert str(Path.home()) not in text
    assert check.sanitize_text(
        f"trace at {REPOSITORY_ROOT}/app.py", REPOSITORY_ROOT
    ) == ("trace at <redacted>/app.py")
    assert check.error_name(ValueError("secret detail")) == "ValueError"


def test_sanitizer_redacts_only_paths_that_descend_from_the_run_root() -> None:
    """The last pass is anchored on the run root, never on a directory name.

    Docker's scratch mount is ``/tmp`` (``--tmpfs /tmp:rw,exec``), so a path the
    run itself produced under it — the installed venv the probe reports — must
    survive the report intact. Redaction is a property of the run's own root, so
    an unrelated ``/tmp`` component is not mistaken for a host location; this
    holds on the Windows host and in the Linux container alike, which is what
    the earlier ``/tmp``-by-name rule could not do.

    The home directory is the second trap, and the container proves it: this
    repo's test image sets ``HOME=/tmp``, so a home pass taken as a root in its
    own right would redact every scratch path. The home is therefore honoured
    only when it does not cover the run root.
    """
    scratch = (
        "/tmp/mkobi-release-777/release/installed/lib/python3.12/site-packages/mkobi"
    )
    assert check.sanitize_text(scratch, REPOSITORY_ROOT) == scratch
    # A container may set ``HOME=/tmp`` (this repo's test image does). The home
    # pass must not then turn every scratch path into the marker.
    assert check._home_covers_run(Path("/tmp"), REPOSITORY_ROOT) is True
    assert check._home_covers_run(Path("/root"), Path("/root/run")) is True
    assert check._home_covers_run(Path("/home/app"), REPOSITORY_ROOT) is False
    # The run's own root, by contrast, is redacted to its marker.
    assert (
        check.sanitize_text(
            f"{REPOSITORY_ROOT}/.ai/tmp/run/release/installed", REPOSITORY_ROOT
        )
        == f"{check.REDACTED}/.ai/tmp/run/release/installed"
    )
    # No absolute host path survives: the checkout itself is replaced, and the
    # pass is idempotent because the marker is never re-matched.
    redacted = check.sanitize_text(str(REPOSITORY_ROOT), REPOSITORY_ROOT)
    assert redacted == check.REDACTED
    assert check.sanitize_text(redacted, REPOSITORY_ROOT) == redacted
    # A caller that names no root has nothing to redact and is not guessed at.
    assert check.sanitize_text(scratch) == scratch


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
        for path in (
            workspace / "src" / "mkobi" / "dashboard_packages" / "theiss"
        ).iterdir()
    }
    assert copied == SIX_RESOURCE_FILES | {
        "__init__.py",
        "preprocessing.py",
        "numeric_input.py",
    }
    assert (workspace / "pyproject.toml").read_text(encoding="utf-8") == (
        REPOSITORY_ROOT / "pyproject.toml"
    ).read_text(encoding="utf-8")
    assert not any(
        "__pycache__" in path.parts for path in (workspace / "src").rglob("*")
    )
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


def _wheel_members(wheel_path: Path) -> frozenset[str]:
    """The member names a wheel really carries, read from its archive."""
    with zipfile.ZipFile(wheel_path) as archive:
        return frozenset(archive.namelist())


def _build_wheel_for_members(tmp_path: Path) -> Path:
    """Write the wheel that a correct ``namespaces = true`` finder would ship.

    The archive is composed from the source layout with the same member names
    the finder produces (``mkobi/<module>``, ``mkobi/<package>/...``, the six
    Theiss resources). Building it here keeps the member-list contract
    deterministic: the real builder is exercised by the explicit release check,
    which owns the wheelhouse and the network contract.
    """
    members: list[tuple[str, bytes]] = [
        (f"mkobi/{name}", (REPOSITORY_ROOT / "src" / "mkobi" / name).read_bytes())
        for name in WHEEL_TOP_LEVEL_MODULES
    ]
    for package in WHEEL_SUBPACKAGES:
        for source in sorted(
            (REPOSITORY_ROOT / "src" / "mkobi" / package).glob("*.py")
        ):
            members.append((f"mkobi/{package}/{source.name}", source.read_bytes()))
    members.extend(
        (f"mkobi/dashboard_packages/theiss/{name}", (PACKAGE_ROOT / name).read_bytes())
        for name in check.PINNED_RESOURCES
    )
    members.append((
        "mkobi/dashboard_packages/theiss/preprocessing.py",
        (PACKAGE_ROOT / "preprocessing.py").read_bytes(),
    ))
    return _write_wheel(tmp_path / "wheels", members)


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
    every_member = [(f"mkobi/{name}", b"") for name in WHEEL_TOP_LEVEL_MODULES] + list(
        resources
    )
    with_worker = _write_wheel(
        tmp_path / "complete",
        every_member
        + [
            ("mkobi/dashboard_packages/theiss/preprocessing.py", b""),
            ("mkobi/workers/ingestion_batch_worker.py", b""),
        ],
    )
    without_worker = _write_wheel(tmp_path / "incomplete", every_member)
    assert _missing_runtime_members(_wheel_members(with_worker)) == []
    assert _missing_runtime_members(_wheel_members(without_worker)) == [
        "mkobi/dashboard_packages/theiss/preprocessing.py",
        "mkobi/workers/ingestion_batch_worker.py",
    ]


# --- Offline preflight and explicit release invocation ------------------------


def _wheelhouse_entry(
    filename: str, *, sha256: str = "a" * 64
) -> dict[str, dict[str, str]]:
    """One lock-file entry pinned to a single wheel, with a synthetic digest."""
    return {
        filename: {
            "url": f"https://example.invalid/{filename}",
            "hash": f"sha256:{sha256}",
        }
    }


def _locked_member(
    name: str, *, version: str = "1.0", requires_python: str = ">=3.12"
) -> str:
    """A lock member carrying one wheel; the default marker matches 3.12."""
    filename = f"{name}-{version}-py3-none-any.whl"
    return (
        "[[package]]\n"
        f'name = "{name}"\n'
        f'version = "{version}"\n'
        'source = { registry = "https://pypi.org/simple" }\n'
        f'wheels = [{{ url = "https://example.invalid/{filename}", '
        f'hash = "sha256:{SYNTHETIC_WHEEL_SHA256}", size = 1 }}]\n'
        f'requires-python = "{requires_python}"\n'
        "\n"
    )


def _write_lock(path: Path, *members: str) -> Path:
    path.write_text(
        "# synthetic lock for the offline preflight tests\n"
        "version = 1\n"
        'requires-python = ">=3.12"\n'
        "\n" + "".join(members),
        encoding="utf-8",
    )
    return path


def _write_pinned_wheels(directory: Path, *filenames: str) -> Path:
    """Create wheel files; without names the directory is a complete empty house."""
    directory.mkdir(parents=True, exist_ok=True)
    for filename in filenames:
        (directory / filename).write_bytes(b"wheel")
    return directory


SYNTHETIC_WHEEL_BYTES = b"wheel"
SYNTHETIC_WHEEL_SHA256 = hashlib.sha256(SYNTHETIC_WHEEL_BYTES).hexdigest()


def _write_matching_wheelhouse(directory: Path) -> Path:
    """A wheelhouse whose entry matches the synthetic lock digest exactly."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "alpha_dependency-1.0-py3-none-any.whl").write_bytes(
        SYNTHETIC_WHEEL_BYTES
    )
    return directory


def test_wheelhouse_preflight_names_every_missing_locked_wheel(tmp_path: Path) -> None:
    """The preflight is bounded: it reports the gaps instead of failing one by one."""
    lock = _write_lock(
        tmp_path / "uv.lock",
        _locked_member("beta_dependency", version="2.0"),
        _locked_member("alpha_dependency", version="1.0"),
        _locked_member("gamma_dependency", version="3.0"),
    )
    wheelhouse = _write_pinned_wheels(
        tmp_path / "wheelhouse", "gamma_dependency-3.0-py3-none-any.whl"
    )
    with pytest.raises(check.ReleaseCheckError) as raised:
        check.preflight_wheelhouse(lock, wheelhouse)
    message = str(raised.value)
    # Deterministic, lock order, and bounded: no more than the cap is named.
    assert "2 locked wheels are missing" in message
    assert str(lock) not in message and str(wheelhouse) not in message
    # Lock order, not sorted order, and the typed list matches the message.
    assert raised.value.missing == (
        "beta_dependency-2.0-py3-none-any.whl",
        "alpha_dependency-1.0-py3-none-any.whl",
    )
    for filename in raised.value.missing:
        assert filename in message


def test_wheelhouse_preflight_accepts_a_complete_wheelhouse(tmp_path: Path) -> None:
    lock = _write_lock(tmp_path / "uv.lock", _locked_member("alpha_dependency"))
    wheelhouse = _write_pinned_wheels(
        tmp_path / "wheelhouse", "alpha_dependency-1.0-py3-none-any.whl"
    )
    assert check.preflight_wheelhouse(lock, wheelhouse) == ()


def test_wheelhouse_preflight_skips_wheels_for_other_interpreters(
    tmp_path: Path,
) -> None:
    """A cp313-only wheel is not a gap for the 3.12 interpreter the check runs on.

    The marker is the locked ``requires-python``; a member that cannot apply
    here must not be demanded from the wheelhouse.
    """
    lock = _write_lock(
        tmp_path / "uv.lock",
        _locked_member("future_only", requires_python=">=3.13"),
        _locked_member("applies_here"),
    )
    wheelhouse = _write_pinned_wheels(
        tmp_path / "wheelhouse", "applies_here-1.0-py3-none-any.whl"
    )
    assert check.preflight_wheelhouse(lock, wheelhouse) == ()


def test_wheelhouse_preflight_requires_a_wheelhouse_directory(tmp_path: Path) -> None:
    lock = _write_lock(tmp_path / "uv.lock", _locked_member("alpha_dependency"))
    with pytest.raises(check.ReleaseCheckError, match="wheelhouse"):
        check.preflight_wheelhouse(lock, tmp_path / "absent")


def test_wheelhouse_preflight_refuses_a_lock_without_members(tmp_path: Path) -> None:
    lock = _write_lock(tmp_path / "uv.lock")
    wheelhouse = _write_pinned_wheels(tmp_path / "wheelhouse")
    with pytest.raises(check.ReleaseCheckError, match="lock declares no packages"):
        check.preflight_wheelhouse(lock, wheelhouse)


def test_missing_wheelhouse_directory_is_a_configuration_refusal(
    tmp_path: Path,
) -> None:
    """An absent wheelhouse is not evidence: it stops the check before any work."""
    with pytest.raises(check.ReleaseCheckError, match="wheelhouse"):
        check.check_installed_release(
            repository_root=REPOSITORY_ROOT,
            artifact_id="task-035-no-wheelhouse",
            timeout_s=RELEASE_TIMEOUT_S,
            work_directory=tmp_path / "release",
            wheelhouse=tmp_path / "absent",
            lock_file=_write_lock(
                tmp_path / "uv.lock", _locked_member("alpha_dependency")
            ),
        )
    assert not (tmp_path / "release" / "candidate").exists()


def test_offline_release_check_fails_closed_before_any_build(tmp_path: Path) -> None:
    """A utilisable wheelhouse is a precondition; the check never builds without it.

    The gap is reported as the build stage's bounded preflight evidence, the
    remaining stages are skipped and no artefact identity is claimed. Nothing
    here reaches the network because nothing here reaches a build.
    """
    lock = _write_lock(tmp_path / "uv.lock", _locked_member("alpha_dependency"))
    work_directory = tmp_path / "release"
    (tmp_path / "wheelhouse").mkdir()
    report = check.check_installed_release(
        repository_root=REPOSITORY_ROOT,
        artifact_id="task-035-offline-preflight",
        timeout_s=RELEASE_TIMEOUT_S,
        work_directory=work_directory,
        wheelhouse=tmp_path / "wheelhouse",
        lock_file=lock,
    )
    assert report["verdict"] == "failed"
    assert report["offline"] is True
    assert report["wheelhouse"] == check.RELEASE_WHEELHOUSE_MARKER
    identity = check.release_artifact_identity(report)
    assert identity.sha256 == ""
    assert identity.version == ""
    assert identity.artifact_id == "task-035-offline-preflight"
    build = _stage(report, check.ReleaseStage.BUILD_WHEEL)
    assert build["status"] == "failed"
    assert build.get("preflight") is True
    assert build["missing_wheels"] == ["alpha_dependency-1.0-py3-none-any.whl"]
    assert "alpha_dependency-1.0-py3-none-any.whl" in _text(build, "detail")
    assert _stage(report, check.ReleaseStage.INSTALL_WHEEL)["status"] == "skipped"
    assert _stage(report, check.ReleaseStage.IMPORT_PROBE)["status"] == "skipped"
    # The preflight ran before anything was copied or built.
    assert not (work_directory / "candidate").exists()
    assert not list(tmp_path.rglob("*.whl")) or all(
        "wheelhouse" in path.parts for path in tmp_path.rglob("*.whl")
    )


def test_offline_release_commands_install_from_wheels_only(tmp_path: Path) -> None:
    """The commands that matter for offline acceptance cannot consult an index.

    The builder consumes the wheelhouse through ``--find-links`` only and
    pre-populates the empty build cache from it; the installer runs
    ``--no-index``, so a wheel the preflight missed fails the run instead of
    silently reaching the package index.
    """
    workspace = tmp_path / "candidate"
    wheels = tmp_path / "wheels"
    wheelhouse = tmp_path / "wheelhouse"
    cache = tmp_path / "uv-cache"
    toolchain_script = check.build_wheel_script(workspace, wheels, wheelhouse, cache)
    assert "--no-build-isolation" in toolchain_script
    assert "--no-index" in toolchain_script
    assert "--find-links" in toolchain_script and str(wheelhouse) in toolchain_script
    assert "UV_CACHE_DIR" in toolchain_script and str(cache) in toolchain_script
    assert "https://" not in toolchain_script and "http://" not in toolchain_script
    wheel = check.WheelInspection(
        path=tmp_path / "mkobi-1.0.8-py3-none-any.whl",
        wheel_bytes=1,
        sha256="0" * 64,
        version=check.PINNED_DISTRIBUTION_VERSION,
        python_members=1,
        json_members=1,
    )
    install_script = check.install_wheel_script(
        tmp_path / "installed", wheel, wheelhouse, cache
    )
    assert "--no-index" in install_script
    assert "--find-links" in install_script and str(wheelhouse) in install_script
    assert "https://" not in install_script and "http://" not in install_script


def test_interpreter_python_tag_is_the_release_tag() -> None:
    assert check.interpreter_python_tag() == "cp312"


# The pinned verifier interpreter is CPython 3.12 on linux/amd64; the acceptance
# cases below name wheels whose applicability depends on that interpreter's tags.
LINUX_CPYTHON_312 = pytest.mark.skipif(
    sys.platform != "linux" or platform.machine() != "x86_64",
    reason="the pinned verifier interpreter is CPython 3.12 on linux/amd64",
)


def _wheel_member(
    wheel_filename: str, payload: bytes, *, name: str | None = None
) -> str:
    """A lock member carrying one exact wheel file name and its real digest."""
    distribution = name if name is not None else wheel_filename.split("-", 1)[0]
    digest = hashlib.sha256(payload).hexdigest()
    return (
        "[[package]]\n"
        f'name = "{distribution}"\n'
        'version = "5.0.0"\n'
        'source = { registry = "https://pypi.org/simple" }\n'
        f'wheels = [{{ url = "https://example.invalid/{wheel_filename}", '
        f'hash = "sha256:{digest}", size = {len(payload)} }}]\n'
        'requires-python = ">=3.12"\n'
        "\n"
    )


def test_wheel_applies_here_uses_the_verifier_tag_set() -> None:
    """Compatibility is the pinned interpreter's tag set, not a host literal."""
    assert check.wheel_applies_here("synthetic_dependency-1.0-py3-none-any.whl") is True
    assert (
        check.wheel_applies_here("synthetic_dependency-1.0-py2.py3-none-any.whl")
        is True
    )
    # A native tag derived from the verifier's own tag set applies here; the test
    # never hard-codes the host platform.
    native = next(
        tag
        for tag in sorted(
            check.supported_tags(),
            key=lambda tag: (tag.interpreter, tag.abi, tag.platform),
        )
        if tag.platform != "any"
    )
    native_name = f"synthetic_dependency-1.0-{native.interpreter}-{native.abi}-{native.platform}.whl"
    assert check.wheel_applies_here(native_name) is True
    # A malformed file name declares no tags and never applies.
    for malformed in ("not-a-wheel", "foo.whl", ""):
        assert check.wheel_applies_here(malformed) is False


@LINUX_CPYTHON_312
def test_wheel_applies_here_pins_the_abi3_acceptance_cases() -> None:
    """The exact acceptance cases from the offline wheel failure review."""
    assert check.interpreter_python_tag() == "cp312"
    assert (
        check.wheel_applies_here("bcrypt-5.0.0-cp38-abi3-manylinux_2_28_x86_64.whl")
        is True
    )
    assert (
        check.wheel_applies_here("bcrypt-5.0.0-cp39-abi3-manylinux_2_28_x86_64.whl")
        is True
    )
    # A future-ABI wheel is not installable on CPython 3.12.
    assert (
        check.wheel_applies_here("bcrypt-5.0.0-cp313-cp313t-manylinux_2_28_x86_64.whl")
        is False
    )
    # An older interpreter-specific native wheel does not apply here.
    assert (
        check.wheel_applies_here("bcrypt-5.0.0-cp39-cp39-manylinux_2_28_x86_64.whl")
        is False
    )
    # A wheel for another platform/architecture does not apply here.
    assert check.wheel_applies_here("asyncpg-0.31.0-cp312-cp312-win_amd64.whl") is False
    # A matching native wheel still applies.
    assert (
        check.wheel_applies_here("asyncpg-0.31.0-cp312-cp312-manylinux_2_28_x86_64.whl")
        is True
    )
    # A malformed file name declares no tags.
    assert check.wheel_applies_here("bcrypt-not-a-wheel.whl") is False


@LINUX_CPYTHON_312
def test_wheelhouse_requirements_are_the_shared_compatibility_result(
    tmp_path: Path,
) -> None:
    """The preparation list is exactly what the verifier checks consume."""
    bcrypt38 = "bcrypt-5.0.0-cp38-abi3-manylinux_2_28_x86_64.whl"
    bcrypt39 = "bcrypt-5.0.0-cp39-abi3-manylinux_2_28_x86_64.whl"
    payload38 = b"synthetic-bcrypt-abi3-cp38-bytes"
    payload39 = b"synthetic-bcrypt-abi3-cp39-bytes"
    lock = _write_lock(
        tmp_path / "uv.lock",
        _wheel_member(bcrypt38, payload38, name="bcrypt"),
        _wheel_member(bcrypt39, payload39, name="bcrypt"),
    )
    requirements = check.wheelhouse_requirements(lock)
    # Both abi3 wheels are selected, in lock order, then the pinned toolchain.
    assert requirements[:2] == (bcrypt38, bcrypt39)
    assert requirements[2:] == check.BUILD_TOOLCHAIN
    assert tuple(requirements[-len(check.BUILD_TOOLCHAIN) :]) == check.BUILD_TOOLCHAIN

    # The empty wheelhouse names exactly those two wheels as the typed gap.
    empty = tmp_path / "empty-house"
    empty.mkdir()
    with pytest.raises(check.ReleaseCheckError) as raised:
        check.preflight_wheelhouse(lock, empty)
    assert raised.value.missing == (bcrypt38, bcrypt39)
    # A tampered entry under one of those names is refused by the digest check.
    house = tmp_path / "wheelhouse"
    house.mkdir()
    (house / bcrypt38).write_bytes(payload38)
    (house / bcrypt39).write_bytes(b"tampered-bytes")
    with pytest.raises(check.ReleaseCheckError, match=bcrypt39):
        check.verify_wheelhouse_digests(lock, house)
    # With both present and matching, the preflight reports no gap.
    (house / bcrypt39).write_bytes(payload39)
    assert check.preflight_wheelhouse(lock, house) == ()


def test_build_wheel_script_pins_the_build_toolchain(tmp_path: Path) -> None:
    """The isolated build installs exactly the pinned build-tool versions."""
    script = check.build_wheel_script(
        tmp_path / "candidate",
        tmp_path / "wheels",
        tmp_path / "wheelhouse",
        tmp_path / "cache",
    )
    for spec in check.BUILD_TOOLCHAIN:
        assert check.shell_quote(spec) in script
    assert check.shell_quote("setuptools==84.2.1") in script
    assert check.shell_quote("wheel==0.48.0") in script
    assert "--no-index" in script and "--find-links" in script


def test_wheelhouse_plan_is_offline_and_lists_the_compatibility_result(
    tmp_path: Path,
) -> None:
    """The plan publishes the preparation list and spawns nothing."""
    lock = _write_lock(
        tmp_path / "uv.lock",
        _locked_member("beta_dependency", version="2.0"),
        _locked_member("alpha_dependency", version="1.0"),
    )
    stream = io.StringIO()
    code = check.run_wheelhouse_plan(
        repository_root=REPOSITORY_ROOT,
        stream=stream,
        environment={check.RELEASE_LOCK_ENV: str(lock)},
    )
    document = json.loads(stream.getvalue())
    assert code == 0
    assert document["schema_version"] == check.WHEELHOUSE_PLAN_SCHEMA_VERSION
    assert document["interpreter_tag"] == check.interpreter_python_tag()
    assert document["toolchain"] == list(check.BUILD_TOOLCHAIN)
    assert document["locked_wheels"] == [
        "beta_dependency-2.0-py3-none-any.whl",
        "alpha_dependency-1.0-py3-none-any.whl",
    ]
    assert document["requirements"] == document["locked_wheels"] + document["toolchain"]
    assert document["offline"] is True and document["network"] == "none"
    assert document["sanitized"] is True
    assert document["wheelhouse"] == check.RELEASE_WHEELHOUSE_MARKER
    assert "codes" not in document
    # A lock that selects no wheel is refused with the stable code, exit 2.
    refused_stream = io.StringIO()
    refused = check.run_wheelhouse_plan(
        repository_root=REPOSITORY_ROOT,
        stream=refused_stream,
        environment={check.RELEASE_LOCK_ENV: str(tmp_path / "absent.lock")},
    )
    refused_document = json.loads(refused_stream.getvalue())
    assert refused == 2
    assert refused_document["codes"] == [check.DryRunPreflight.LOCK_UNUSABLE.value]


def test_release_command_reads_the_artifact_identity_from_the_report(
    tmp_path: Path,
) -> None:
    """The explicit answer is the same sanitised report plus its identity."""
    report = check.check_installed_release(
        repository_root=REPOSITORY_ROOT,
        artifact_id="task-035-identity",
        timeout_s=RELEASE_TIMEOUT_S,
        work_directory=tmp_path / "release",
        wheelhouse=_write_pinned_wheels(tmp_path / "wheelhouse"),
        lock_file=_write_lock(tmp_path / "uv.lock", _locked_member("alpha_dependency")),
    )
    identity = check.release_artifact_identity(report)
    # The identity is the report's own identity, copied verbatim.
    assert identity.artifact_id == "task-035-identity"
    assert identity.distribution == report["distribution"]
    build = _stage(report, check.ReleaseStage.BUILD_WHEEL)
    assert identity.sha256 == build["sha256"] == ""
    assert identity.version == build["version"] == ""


# --- API and worker role-evidence parity --------------------------------------

# A synthetic role report: the facts one candidate image reports about itself.
# ``/release/installed/.../site-packages`` is where an image installs, outside
# the checkout, so a healthy report's import origin is never under it.
ROLE_IMAGE_SITE_PACKAGES = "/release/installed/lib/python3.12/site-packages"
# The Docker flags that would put a host directory inside the image.
MOUNT_FLAGS = frozenset({"--mount", "--volume", "-v"})
# The checkout parts a role command must never name, whatever the run's root is.
CHECKOUT_PARTS = ("src", "tests", "alembic")
# A host checkout a shadowed role could import from; the probe reports it.
HOST_CHECKOUT = "/host/checkout"


# The complete pinned resource identity a role reports, manifest file included.
_PINNED_RESOURCES_FOR_ROLE = check.PINNED_RESOURCES


def _declared_digests(sha256s: dict[str, str] | None = None) -> dict[str, str]:
    """The complete pinned resource digests, the manifest file included."""
    if sha256s is not None:
        return dict(sha256s)
    return dict(check.resource_digests(PACKAGE_ROOT))


def _role_evidence(
    *,
    role: str = "api",
    artifact_id: str = "art-candidate",
    artifact_sha256: str = "d" * 64,
    version: str = check.PINNED_DISTRIBUTION_VERSION,
    processor: str = "prepare_source_v2",
    processor_key: str = "theiss_v1",
    processor_version: int = 2,
    queue: str = "default",
    migration_head: str = check.PINNED_MIGRATION_HEAD,
    staging_ok: bool = True,
    # A real probe reports the role-specific verdict only the shared challenge
    # exchange produces, so the fixture defaults to it per role.
    staging_detail: str | None = None,
    imported_origin: str = "image",
    checkout: str = "",
    sys_path_entries: list[str] | None = None,
    containment_problem: str = "",
    baked_source: list[str] | None = None,
    sha256s: dict[str, str] | None = None,
    queue_producer: str | None = None,
) -> dict[str, object]:
    """One sanitised role report, shaped exactly like ``collect_role_evidence``."""
    origin = {
        "image": f"{ROLE_IMAGE_SITE_PACKAGES}/mkobi",
        "host": HOST_CHECKOUT + "/src/mkobi",
        "absent": "",
    }[imported_origin]
    return {
        "artifact_identity": {
            "artifact_id": artifact_id,
            "sha256": artifact_sha256,
            "version": version,
        },
        "baked_source": baked_source if baked_source is not None else ["src"],
        "checkout": checkout,
        "containment_problem": containment_problem,
        "distribution_version": version,
        "imported_origin": origin,
        "processor": processor,
        "processor_key": processor_key,
        "processor_version": processor_version,
        "queue": {
            "name": queue,
            "producer": queue_producer if queue_producer is not None else queue,
            "job": check.PINNED_QUEUE_JOB,
        },
        "migration": {"head": migration_head, "reachable": True},
        "resource_sha256": _declared_digests(sha256s),
        "manifest_sha256": _sha256((PACKAGE_ROOT / "manifest.json").read_bytes()),
        "role": role,
        "staging": {
            "ok": staging_ok,
            "detail": staging_detail
            if staging_detail is not None
            else check.STAGING_HANDOFF_VERDICTS[role],
        },
        "sys_path_entries": sys_path_entries if sys_path_entries is not None else [],
    }


def _candidate_manifest(
    *,
    editor_mode: str = check.EDITABLE_IMAGE_MODE,
    baked_source: str = "src",
    sha256s: dict[str, str] | None = None,
) -> dict[str, object]:
    """The explicit candidate manifest every role report is compared against.

    The default is the documented image shape: ``uv sync --frozen`` installs the
    project editable from ``src/``, and the manifest declares that baked source.
    """
    return {
        "artifact_id": "art-candidate",
        "sha256": "d" * 64,
        "version": check.PINNED_DISTRIBUTION_VERSION,
        "processor": "prepare_source_v2",
        "processor_key": "theiss_v1",
        "processor_version": 2,
        "queue": check.PINNED_QUEUE,
        "migration_head": check.PINNED_MIGRATION_HEAD,
        "editor_mode": editor_mode,
        "baked_source": baked_source,
        "wheel_sha256s": _declared_digests(sha256s),
        "manifest_sha256": _sha256((PACKAGE_ROOT / "manifest.json").read_bytes()),
        "api_image": "mkobi-api:release",
        "worker_image": "mkobi-worker:release",
        "role_timeout_s": 120.0,
    }


def _parity(
    api: dict[str, object],
    worker: dict[str, object],
    manifest: dict[str, object] | None = None,
) -> dict[str, object]:
    return check.compare_role_reports(api, worker, manifest or _candidate_manifest())


def test_role_command_has_no_checkout_mount_and_a_bounded_timeout() -> None:
    """Every role command runs in its own image with no checkout on any mount."""
    command = check.role_run_command("api", transport=check.RoleTransport())
    assert command[:3] == ["docker", "run", "--rm"]
    assert "--network" in command and command[command.index("--network") + 1] == "none"
    assert command[command.index("--entrypoint") + 1] == check.ROLE_INTERPRETER
    assert not MOUNT_FLAGS.intersection(command)
    assert command[command.index(check.ROLE_SCRIPT) :] == [
        check.ROLE_SCRIPT,
        "api",
        "",
        check.BASE_INTERPRETER,
    ]
    assert all(
        str(REPOSITORY_ROOT / part) not in token
        for token in command
        for part in CHECKOUT_PARTS
    )
    assert check.RoleTransport().timeout_s == check.ROLE_TIMEOUT_S > 0
    with pytest.raises(check.ReleaseCheckError, match="role"):
        check.role_run_command("database")
    with pytest.raises(check.ReleaseCheckError, match="image"):
        check.role_run_command(
            "api", candidate=check.RoleCandidate(role="api", image="/host/mkobi")
        )
    with pytest.raises(check.ReleaseCheckError, match="timeout"):
        check.role_run_command("api", transport=check.RoleTransport(timeout_s=0.0))


def test_role_probe_that_printed_nothing_is_a_typed_refusal() -> None:
    """A crashed or timed-out container is a refusal, not empty evidence."""
    crashed = check.SubprocessResult(125, "", "docker: denied", timed_out=False)
    with pytest.raises(
        check.ReleaseCheckError, match="api role probe reported no evidence"
    ):
        check.collect_role_evidence(runner=lambda *_, **__: crashed)
    expired = check.SubprocessResult(0, "", "", timed_out=True)
    with pytest.raises(
        check.ReleaseCheckError, match="api role probe reported no evidence"
    ):
        check.collect_role_evidence(runner=lambda *_, **__: expired)


def test_role_probe_reports_the_containment_control() -> None:
    """A base interpreter that can import mkobi means the role is not isolated."""
    report = json.dumps(_role_evidence(role="worker", containment_problem=""))
    printed = check.SubprocessResult(
        0, f"{check.ROLE_MARKER}{report}", "", timed_out=False
    )
    probe = check.probe_role(
        check.RoleCandidate(role="worker", image="mkobi-worker:release"),
        runner=lambda *_, **__: printed,
    )
    assert probe.containment_ok is True
    assert probe.report["role"] == "worker"
    leaked = json.dumps(
        _role_evidence(role="worker", containment_problem="base imported mkobi")
    )
    probe = check.probe_role(
        check.RoleCandidate(role="worker", image="mkobi-worker:release"),
        runner=lambda *_, **__: check.SubprocessResult(
            0, f"{check.ROLE_MARKER}{leaked}", "", False
        ),
    )
    assert probe.containment_ok is False
    collected = check.collect_role_evidence(
        check.RoleCandidate(role="worker", image="mkobi-worker:release"),
        runner=lambda *_, **__: check.SubprocessResult(
            0, f"{check.ROLE_MARKER}{leaked}", "", False
        ),
    )
    assert collected["containment"] is False


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (
            {"imported_origin": "host", "checkout": HOST_CHECKOUT},
            check.RoleParityFailure.SOURCE_SHADOWED,
        ),
        ({"imported_origin": "absent"}, check.RoleParityFailure.SOURCE_SHADOWED),
        (
            {
                "checkout": HOST_CHECKOUT,
                "sys_path_entries": ["", HOST_CHECKOUT + "/src"],
            },
            check.RoleParityFailure.SOURCE_SHADOWED,
        ),
        ({"artifact_sha256": "e" * 64}, check.RoleParityFailure.ARTIFACT_MISMATCH),
        ({"artifact_id": "art-other"}, check.RoleParityFailure.ARTIFACT_MISMATCH),
        ({"version": "9.9.9"}, check.RoleParityFailure.ARTIFACT_MISMATCH),
        ({"processor": "theiss_v1"}, check.RoleParityFailure.PROCESSOR_MISMATCH),
        ({"queue": "other"}, check.RoleParityFailure.QUEUE_MISMATCH),
        (
            {"migration_head": "000000000001"},
            check.RoleParityFailure.MIGRATION_MISMATCH,
        ),
        ({"staging_ok": False}, check.RoleParityFailure.STAGING_MISMATCH),
        # A worker that reports a local success but no handoff verdict is refused.
        (
            {"staging_detail": "disposable root prepared"},
            check.RoleParityFailure.STAGING_HANDOFF_MISSING,
        ),
        (
            {"staging_detail": "LockError"},
            check.RoleParityFailure.STAGING_HANDOFF_MISSING,
        ),
        (
            {"sha256s": {"manifest.json": "0" * 64}},
            check.RoleParityFailure.MANIFEST_MISMATCH,
        ),
    ],
)
def test_role_parity_refuses_one_disagreeing_worker_fact(
    change: dict[str, object], reason: check.RoleParityFailure
) -> None:
    """A worker that disagrees with the API on one fact is refused with that reason."""
    api = _role_evidence(role="api")
    worker = _role_evidence(role="worker", **change)
    verdict = _parity(api, worker)
    assert verdict["ok"] is False
    assert reason.value in verdict["reasons"]
    # The same pair without the injected disagreement is accepted.
    assert _parity(api, _role_evidence(role="worker"))["ok"] is True


def test_role_parity_accepts_the_matching_pair_and_keeps_publishable_evidence() -> None:
    """Identical roles are accepted and the verdict carries no path or secret."""
    api = _role_evidence(role="api")
    verdict = _parity(api, _role_evidence(role="worker", staging_detail="LockError"))
    assert verdict["ok"] is False, (
        "a local success without a handoff verdict is refused"
    )
    accepted = _parity(api, _role_evidence(role="worker"))
    assert accepted["ok"] is True
    assert accepted["reasons"] == []
    evidence = accepted["evidence"]
    assert isinstance(evidence, dict)
    assert evidence["identity"] == {
        "artifact_id": "art-candidate",
        "sha256": "d" * 64,
        "version": check.PINNED_DISTRIBUTION_VERSION,
        "distribution": f"mkobi=={check.PINNED_DISTRIBUTION_VERSION}",
    }
    assert evidence["api"]["imported_origin"] == "image"
    assert evidence["worker"]["queue"]["name"] == "default"
    serialized = json.dumps(accepted, sort_keys=True)
    assert str(REPOSITORY_ROOT) not in serialized
    assert str(Path.home()) not in serialized
    assert "/release/installed" not in serialized
    assert "password" not in serialized.lower() and "redis://" not in serialized


def test_role_parity_allows_declared_editable_baked_source_but_not_an_undeclared_one() -> (
    None
):
    """Baked ``src`` is the documented image shape and only passes when declared."""
    api = _role_evidence(baked_source=["src"])
    worker = _role_evidence(role="worker", baked_source=["src"])
    assert (
        _parity(
            api, worker, _candidate_manifest(editor_mode="editable", baked_source="src")
        )["ok"]
        is True
    )
    undeclared = _parity(api, worker, _candidate_manifest(editor_mode="wheel"))
    assert undeclared["ok"] is False
    assert check.RoleParityFailure.SOURCE_SHADOWED.value in undeclared["reasons"]
    wheel_with_baked = _parity(api, worker, _candidate_manifest(editor_mode="wheel"))
    assert wheel_with_baked["ok"] is False
    assert check.RoleParityFailure.SOURCE_SHADOWED.value in wheel_with_baked["reasons"]
    other_bake = _parity(
        _role_evidence(baked_source=["vendor"]),
        _role_evidence(role="worker", baked_source=["vendor"]),
        _candidate_manifest(editor_mode="editable", baked_source="vendor"),
    )
    assert other_bake["ok"] is False


def test_role_parity_matches_the_declared_digests_to_the_isolated_wheel() -> None:
    """A role whose resources differ from the wheel's report is refused."""
    wheel = check.resource_digests(PACKAGE_ROOT)
    altered = dict(wheel, **{"charts.json": "1" * 64})
    verdict = _parity(
        _role_evidence(sha256s=altered),
        _role_evidence(role="worker", sha256s=altered),
        _candidate_manifest(sha256s={"charts.json": wheel["charts.json"]}),
    )
    assert verdict["ok"] is False
    assert check.RoleParityFailure.MANIFEST_MISMATCH.value in verdict["reasons"]


def test_role_parity_compares_the_producer_not_only_the_observed_queue() -> None:
    """A role whose producer disagrees is refused even when its queue name matches.

    The queue name is what a role observes; the producer is the pinned enqueue
    target. The parity view must carry the producer explicitly, otherwise a
    role mapping is compared only on its name and the disagreement is invisible.
    """
    accepted = _parity(_role_evidence(), _role_evidence(role="worker"))
    assert accepted["ok"] is True
    assert accepted["evidence"]["api"]["queue"]["producer"] == "default"

    divergent = _parity(
        _role_evidence(), _role_evidence(role="worker", queue_producer="other")
    )
    assert divergent["ok"] is False
    assert check.RoleParityFailure.QUEUE_MISMATCH.value in divergent["reasons"]
    # A queue mapping without a producer field is read as its own name.
    view = check._parity_view({
        "queue": {"name": "default", "job": check.PINNED_QUEUE_JOB}
    })
    assert view["queue"] == {
        "name": "default",
        "producer": "default",
        "job": check.PINNED_QUEUE_JOB,
    }


def test_role_parity_requires_every_identity_of_the_candidate_manifest() -> None:
    """A manifest that omits a pinned identity cannot be used as the comparison."""
    report = _role_evidence()
    for key in check.ROLE_PARITY_FIELDS:
        manifest = _candidate_manifest()
        manifest.pop(key)
        with pytest.raises(check.ReleaseCheckError, match=key):
            check.compare_role_reports(report, _role_evidence(role="worker"), manifest)


def test_role_parity_refuses_a_missing_report() -> None:
    verdict = check.compare_role_reports(
        _role_evidence(role="api"), None, _candidate_manifest()
    )
    assert verdict["ok"] is False
    assert verdict["reasons"] == [check.RoleParityFailure.MISSING.value]


def test_role_report_never_reports_credentials() -> None:
    """The in-image probe reads configuration but reports identities only."""
    script = check.ROLE_SCRIPT
    assert "password" not in script.lower()
    assert "redis://" not in script
    assert "get_config()" in script
    assert "BatchStaging" in script
    assert check.ROLE_MARKER in script


def test_role_probe_bypasses_the_test_run_staging_override() -> None:
    """The handshake must grade the deployment's environment, not pytest's.

    ``tests/conftest.py`` redirects ``UPLOAD__TEMP_DIR`` for the test process,
    and the container run inherits its environment; if the probe honoured that
    value it would grade a scratch directory and hide a broken deployment root.
    """
    redirected = check.guard_environment({
        "UPLOAD__TEMP_DIR": str(Path("/tmp") / "test-run")
    })
    assert redirected["UPLOAD__TEMP_DIR"] == "/tmp/test-run"
    script = check.ROLE_SCRIPT
    assert "UPLOAD__TEMP_DIR" not in script, (
        "the probe must not read the inherited override"
    )
    assert "config.upload.temp_dir" in script
    assert check.PINNED_STAGING_ROOT == "/app/data/tmp_uploads", (
        "the shared staging root is the one every Compose service is given"
    )


# --- Explicit role run hand-off (container, no checkout mount) ----------------


def test_role_manifest_is_the_explicit_candidate_contract(tmp_path: Path) -> None:
    """A role manifest names both images, the identities and the bounded timeout."""
    manifest = check.role_manifest(
        artifact_id="mkobi-1.0.8-abc1234",
        sha256="a" * 64,
        processor="prepare_source_v2",
        processor_key="theiss_v1",
        processor_version=2,
        editor_mode=check.EDITABLE_IMAGE_MODE,
        api_image="mkobi-api@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        worker_image="mkobi-worker@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
        timeout_s=120.0,
    )
    assert manifest["queue"] == check.PINNED_QUEUE
    assert manifest["migration_head"] == check.PINNED_MIGRATION_HEAD
    assert manifest["editor_mode"] == check.EDITABLE_IMAGE_MODE
    assert manifest["baked_source"] == check.BAKED_SOURCE_PINS[0]
    for key in check.ROLE_PARITY_FIELDS:
        assert key in manifest
    with pytest.raises(check.ReleaseCheckError, match="sha256"):
        check.role_manifest(
            artifact_id="x",
            sha256="short",
            processor="prepare_source_v2",
            processor_key="theiss_v1",
            processor_version=2,
            editor_mode=check.WHEEL_IMAGE_MODE,
            api_image="mkobi-api@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            worker_image="mkobi-worker@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            timeout_s=120.0,
        )
    with pytest.raises(check.ReleaseCheckError, match="editor"):
        check.role_manifest(
            artifact_id="x",
            sha256="a" * 64,
            processor="prepare_source_v2",
            processor_key="theiss_v1",
            processor_version=2,
            editor_mode="rsync",
            api_image="mkobi-api@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            worker_image="mkobi-worker@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            timeout_s=120.0,
        )
    with pytest.raises(check.ReleaseCheckError, match="timeout"):
        check.role_manifest(
            artifact_id="x",
            sha256="a" * 64,
            processor="prepare_source_v2",
            processor_key="theiss_v1",
            processor_version=2,
            editor_mode=check.WHEEL_IMAGE_MODE,
            api_image="mkobi-api@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            worker_image="mkobi-worker@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            timeout_s=0.0,
        )


def test_role_environment_passes_deployment_coordinates_but_no_report_value(
    tmp_path: Path,
) -> None:
    """Coordinates travel as ``--env``; a credential never does.

    The observed migration head can only be read with the deployment's database
    coordinates, so the command may carry them. The password is different: it is
    supplied through the operator's env file, so argv holds only that file's path
    and never the value. Every other variable is refused, and no report field
    echoes a supplied value.
    """
    coordinates = {
        "DATABASE__HOST": "db",
        "DATABASE__PORT": "5432",
        "DATABASE__DBNAME": "bidb",
        "DATABASE__USER": "mkobi_app",
        "DATABASE__PASSWORD": "deployment-secret",
    }
    env_file = _owned_env_file(tmp_path, "DATABASE__PASSWORD=deployment-secret\n")
    candidate = check.RoleCandidate(
        role="api",
        image="mkobi-api@sha256:" + "a" * 64,
        database_environment=coordinates,
        artifact_id="art",
        artifact_sha256="a" * 64,
    )
    argv = check.role_environment(candidate, "/app/data/tmp_uploads", env_file)
    joined = " ".join(argv)
    for key, value in coordinates.items():
        if key in check.ROLE_SECRET_KEYS:
            assert f"{key}={value}" not in joined, "a credential reached argv"
        else:
            assert f"{key}={value}" in joined
    # The path, not the secret, is what argv carries.
    assert f"--env-file {env_file}" in joined
    assert "deployment-secret" not in joined
    with pytest.raises(check.ReleaseCheckError, match="may not receive"):
        check.role_environment(
            check.RoleCandidate(
                role="api",
                image="x",
                database_environment={"AWS_SECRET_ACCESS_KEY": "s"},
            ),
            "/app/data/tmp_uploads",
        )
    # A credential with no env file is refused rather than leaked onto a command line.
    with pytest.raises(check.ReleaseCheckError, match="environment file"):
        check.role_environment(candidate, "/app/data/tmp_uploads")
    report = _role_evidence()
    assert "deployment-secret" not in json.dumps(report)
    assert "DATABASE__" not in json.dumps(
        _parity(report, _role_evidence(role="worker"))
    )


def _owned_env_file(tmp_path: Path, content: str) -> Path:
    """An operator-owned env file with the required ``0600`` mode."""
    path = tmp_path / "operator.env"
    path.write_text(content, encoding="utf-8")
    path.chmod(0o600)
    return path


def test_the_env_file_is_validated_before_any_probe(tmp_path: Path) -> None:
    """An env file that is missing, too permissive or inside the evidence is refused."""
    good = _owned_env_file(tmp_path, "DATABASE__PASSWORD=x\n")
    assert check.validate_env_file(good) == good.resolve()

    permissive = tmp_path / "permissive.env"
    permissive.write_text("DATABASE__PASSWORD=x\n", encoding="utf-8")
    permissive.chmod(0o644)
    with pytest.raises(check.ReleaseCheckError, match="0600"):
        check.validate_env_file(permissive)

    with pytest.raises(check.ReleaseCheckError, match="does not exist"):
        check.validate_env_file(tmp_path / "absent.env")

    report_root = tmp_path / "evidence"
    report_root.mkdir()
    inside = _owned_env_file(report_root, "DATABASE__PASSWORD=x\n")
    with pytest.raises(check.ReleaseCheckError, match="evidence tree"):
        check.validate_env_file(inside, report_root=report_root)


def test_pinned_migration_head_is_the_tracked_head_revision() -> None:
    """The expectation is the repository's real head, not a stale literal.

    The pinned value is the contract the role reports are judged against; if a
    new revision lands and the pin is not updated, every healthy deployment
    would fail parity for the right reason — so this test fails first.
    """
    revisions = {}
    for path in sorted((REPOSITORY_ROOT / "alembic" / "versions").glob("*.py")):
        text = path.read_text(encoding="utf-8")
        revision = next(
            line.split('"')[1]
            for line in text.splitlines()
            if line.startswith("revision:")
        )
        parent = next(
            line for line in text.splitlines() if line.startswith("down_revision:")
        )
        revisions[revision] = parent.split('"')[1] if '"' in parent else None
    parents = {parent for parent in revisions.values() if parent}
    heads = sorted(revision for revision in revisions if revision not in parents)
    assert heads == [check.PINNED_MIGRATION_HEAD], revisions


def test_role_commands_are_ready_for_the_codex_owned_run() -> None:
    """The two exact commands the operator runs, with no mount between them."""
    manifest = check.role_manifest(
        artifact_id="mkobi-1.0.8-abc1234",
        sha256="a" * 64,
        processor="prepare_source_v2",
        processor_key="theiss_v1",
        processor_version=2,
        editor_mode=check.EDITABLE_IMAGE_MODE,
        api_image="mkobi-api@sha256:" + "a" * 64,
        worker_image="mkobi-worker@sha256:" + "b" * 64,
        timeout_s=120.0,
    )
    commands = check.role_commands(manifest)
    assert set(commands) == {check.API_ROLE, check.WORKER_ROLE}
    api = commands[check.API_ROLE]
    worker = commands[check.WORKER_ROLE]
    assert "mkobi-api@sha256:" + "a" * 64 in api
    assert "mkobi-worker@sha256:" + "b" * 64 in worker
    assert "mkobi-worker@sha256:" + "b" * 64 in worker
    for command in (api, worker):
        assert not MOUNT_FLAGS.intersection(command)
        assert command[command.index("--network") + 1] == "none"
        assert command[command.index("--entrypoint") + 1] == check.ROLE_INTERPRETER
        assert command[-1] == check.BASE_INTERPRETER
        assert all(
            str(REPOSITORY_ROOT / part) not in token
            for token in command
            for part in CHECKOUT_PARTS
        )


@pytest.mark.release
def test_explicit_offline_release_acceptance_reports_the_artifact_identity(
    tmp_path: Path,
) -> None:
    """The real offline build/install, only when an operator asks for it.

    This test is excluded from the default selection. It runs when the operator
    names it, or through ``python -m tests.dashboard_packages.
    theiss_installed_release_check`` with a populated wheelhouse and networking
    disabled, so the default suite never needs a package index.
    """
    wheelhouse = check.wheelhouse_from_environment()
    artifact_id = os.environ.get(check.RELEASE_ARTIFACT_ID_ENV, "").strip()
    assert artifact_id, f"{check.RELEASE_ARTIFACT_ID_ENV} must pin the release artifact"
    report = check.check_installed_release(
        repository_root=REPOSITORY_ROOT,
        artifact_id=artifact_id,
        timeout_s=RELEASE_TIMEOUT_S,
        work_directory=tmp_path / "release",
        wheelhouse=wheelhouse,
    )
    identity = check.release_artifact_identity(report)
    assert identity.distribution == f"mkobi=={check.PINNED_DISTRIBUTION_VERSION}"
    assert len(identity.sha256) == 64
    assert identity.version == check.PINNED_DISTRIBUTION_VERSION
    assert report["offline"] is True
    assert report["wheelhouse"], "the release check must name the approved wheelhouse"
    build = _stage(report, check.ReleaseStage.BUILD_WHEEL)
    assert build["status"] == "ok", build
    assert _int(build, "python_members") > 0
    probe = _stage(report, check.ReleaseStage.IMPORT_PROBE)
    assert probe["status"] == "ok", probe
    assert report["verdict"] == "ok", report


# --- Shared candidate staging: the cross-role handshake --------------------


def _staged_candidate(role: str, **overrides: str) -> check.RoleCandidate:
    """One role candidate that names an owned staging source and a challenge."""
    values: dict[str, str] = {
        "role": role,
        "image": f"mkobi-{role}:release",
        "staging_source": "mkobi-staging-probe-abc123",
        "staging_run_id": "1e2d3c4b-1111-2222-3333-444455556666",
        "staging_challenge": "f" * 32,
    }
    values.update(overrides)
    return check.RoleCandidate(**values)


def test_a_role_command_mounts_only_the_owned_staging_source() -> None:
    """The one mount each container gets is the staging source at the staging root."""
    candidate = _staged_candidate("api")
    command = check.role_run_command("api", candidate=candidate)
    mounts = [
        command[index + 1] for index, token in enumerate(command) if token == "--mount"
    ]
    assert mounts == [
        f"type=volume,source=mkobi-staging-probe-abc123,target={check.PINNED_STAGING_ROOT}"
    ]
    # Nothing else is mounted: no checkout, no tests, no source tree.
    assert all(
        str(REPOSITORY_ROOT / part) not in token
        for token in command
        for part in CHECKOUT_PARTS
    )
    # The run identity and challenge travel in the environment, never as evidence.
    env = [
        command[index + 1] for index, token in enumerate(command) if token == "--env"
    ]
    assert f"MKOBI_STAGING_RUN_ID={candidate.staging_run_id}" in env
    assert f"MKOBI_STAGING_CHALLENGE={candidate.staging_challenge}" in env


def test_a_bind_staging_source_is_mounted_as_a_bind() -> None:
    """An owned host directory is an absolute bind mount, not a named volume."""
    source = "/var/lib/mkobi/staging-probe"
    command = check.role_run_command(
        "worker", candidate=_staged_candidate("worker", staging_source=source)
    )
    mounts = [
        command[index + 1] for index, token in enumerate(command) if token == "--mount"
    ]
    assert mounts == [f"type=bind,source={source},target={check.PINNED_STAGING_ROOT}"]


def test_a_relative_staging_source_is_refused() -> None:
    """A relative path is neither an owned volume name nor an absolute bind."""
    with pytest.raises(check.ReleaseCheckError, match="staging source"):
        check.role_run_command(
            "api", candidate=_staged_candidate("api", staging_source="../staging")
        )


def test_identical_local_success_without_handoff_evidence_is_refused() -> None:
    """Two equal local-success messages are not a shared handoff.

    This is the exact defect the task names: both roles report the same local
    success string, which any two independent local writes produce. Neither
    reports a handoff verdict, so the pair must be refused.
    """
    api = _role_evidence(role="api", staging_detail="disposable root prepared")
    worker = _role_evidence(role="worker", staging_detail="disposable root prepared")
    verdict = _parity(api, worker)
    assert verdict["ok"] is False
    assert check.RoleParityFailure.STAGING_HANDOFF_MISSING.value in verdict["reasons"]


def test_a_role_reporting_the_other_roles_verdict_is_refused() -> None:
    """A role that reports the other role's verdict did not perform its own half."""
    api = _role_evidence(
        role="api", staging_detail=check.STAGING_HANDOFF_VERDICTS["worker"]
    )
    worker = _role_evidence(
        role="worker", staging_detail=check.STAGING_HANDOFF_VERDICTS["api"]
    )
    verdict = _parity(api, worker)
    assert verdict["ok"] is False
    assert check.RoleParityFailure.STAGING_HANDOFF_MISSING.value in verdict["reasons"]


def test_a_stale_challenge_cannot_produce_a_passing_verdict() -> None:
    """A worker that read a prior run's challenge reports a failure, so no pass."""
    stale = _role_evidence(
        role="worker",
        staging_ok=False,
        staging_detail="the worker read a different run's challenge",
    )
    verdict = _parity(_role_evidence(role="api"), stale)
    assert verdict["ok"] is False
    assert check.RoleParityFailure.STAGING_MISMATCH.value in verdict["reasons"]


def _handshake_function(monkeypatch: pytest.MonkeyPatch):
    """The role script's handshake, compiled in isolation from the probe script.

    Only that one function is lifted out of ``ROLE_SCRIPT``: the rest of the
    probe needs a container image, while the handshake is pure staging I/O. The
    namespace is built from the role script's *own* import block, so the function
    runs with exactly the names the executable script provides. The test never
    injects a name the role script omits, so a missing ``import time`` fails here
    the way it fails in the container instead of being masked by a test-only
    global. The API wait is bounded to a fraction of a second so a two-volume
    failure does not stall the test.
    """
    source = check.ROLE_SCRIPT
    role_imports = source[: source.index("\ndef ")]
    start = source.index("def staged_handshake")
    end = source.index("\ndef migration_head", start)
    namespace: dict[str, object] = {}
    exec(role_imports, namespace)
    exec(source[start:end], namespace)
    monkeypatch.setenv("MKOBI_STAGING_WAIT_S", "0.2")
    function = namespace["staged_handshake"]
    assert callable(function)
    return function


def test_two_volumes_never_complete_the_handoff(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each role with its own volume sees only its own writes, so both fail."""
    from mkobi.utils.batch_staging import BatchStaging

    handshake = _handshake_function(monkeypatch)
    candidate = _staged_candidate("api")
    for name in ("volume-api", "volume-worker"):
        (tmp_path / name).mkdir()

    api = handshake(
        BatchStaging,
        str(tmp_path / "volume-api"),
        "api",
        candidate.staging_run_id,
        candidate.staging_challenge,
    )
    worker = handshake(
        BatchStaging,
        str(tmp_path / "volume-worker"),
        "worker",
        candidate.staging_run_id,
        candidate.staging_challenge,
    )

    assert api["ok"] is False, "an API alone on its volume must not pass"
    assert worker["ok"] is False, (
        "a worker on another volume has no challenge to answer"
    )


def test_one_volume_completes_and_cleans_the_handoff(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same owned volume lets the worker answer and the API verify and remove."""
    import threading

    from mkobi.utils.batch_staging import BatchStaging

    handshake = _handshake_function(monkeypatch)
    candidate = _staged_candidate("api")
    shared = tmp_path / "volume-shared"
    shared.mkdir()
    outcome: dict[str, object] = {}

    def run_api() -> None:
        outcome["api"] = handshake(
            BatchStaging,
            str(shared),
            "api",
            candidate.staging_run_id,
            candidate.staging_challenge,
        )

    api_thread = threading.Thread(target=run_api)
    api_thread.start()
    worker = handshake(
        BatchStaging,
        str(shared),
        "worker",
        candidate.staging_run_id,
        candidate.staging_challenge,
    )
    api_thread.join(timeout=30)

    assert worker["ok"] is True, worker
    assert outcome["api"] == {
        "ok": True,
        "detail": "cross-role handshake verified and removed",
    }
    # The API removed its own namespace: no challenge file survives.
    assert [path for path in shared.rglob("challenge") if path.is_file()] == []


def test_a_wrong_challenge_fails_against_a_real_sharing_pair(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A worker given the wrong challenge answers it and the API rejects the answer."""
    import threading

    from mkobi.utils.batch_staging import BatchStaging

    handshake = _handshake_function(monkeypatch)
    candidate = _staged_candidate("api")
    shared = tmp_path / "volume-shared"
    shared.mkdir()
    outcome: dict[str, object] = {}

    def run_api() -> None:
        outcome["api"] = handshake(
            BatchStaging,
            str(shared),
            "api",
            candidate.staging_run_id,
            candidate.staging_challenge,
        )

    api_thread = threading.Thread(target=run_api)
    api_thread.start()
    worker = handshake(
        BatchStaging,
        str(shared),
        "worker",
        candidate.staging_run_id,
        "0" * 32,
    )
    api_thread.join(timeout=30)

    assert worker["ok"] is False
    assert worker["detail"] == "the worker read a different run's challenge"
    assert outcome["api"] == {
        "ok": False,
        "detail": "the worker answered the wrong challenge",
    }


# --- The operator parity command (067) -------------------------------------


def _evidence_document(
    *,
    artifact_id: str = "art-candidate",
    wheel_sha256: str = "d" * 64,
    resources: dict[str, str] | None = None,
    passing: bool = True,
) -> dict[str, object]:
    """A real 065-shaped document, so the command consumes the shipped contract.

    The default identity matches ``_role_evidence``: the candidate's artifact id
    and digest, and the package's own declared resource digests. A fixture that
    disagreed would be refused by the command -- correctly -- so the only
    consistent fixture is the one the harness would really emit.
    """
    declared = dict(_declared_digests())
    return {
        "schema_version": check.RELEASE_EVIDENCE_SCHEMA_VERSION,
        "sanitized": True,
        "verdict": "ok" if passing else "failed",
        "passing": passing,
        "identity": None
        if not passing
        else {
            "artifact_id": artifact_id,
            "wheel_sha256": wheel_sha256,
            "version": check.PINNED_DISTRIBUTION_VERSION,
            "distribution": f"mkobi=={check.PINNED_DISTRIBUTION_VERSION}",
            "resource_sha256": resources if resources is not None else declared,
            "processor": "prepare_source_v2",
            "processor_key": "theiss_v1",
            "processor_version": 2,
        },
        "report": {"verdict": "ok" if passing else "failed"},
    }


def _parity_request(**overrides: object) -> check.ParityRequest:
    values: dict[str, object] = {
        "evidence": _evidence_document(),
        "artifact_id": "art-candidate",
        "api_image": "mkobi-api@sha256:" + "a" * 64,
        "worker_image": "mkobi-worker@sha256:" + "b" * 64,
        "network": "mkobi-owned-net",
        "staging_source": "mkobi-staging-067",
        "staging_root": check.PINNED_STAGING_ROOT,
        "staging_run_id": "1e2d3c4b-1111-2222-3333-444455556666",
        "staging_challenge": "e" * 32,
        "timeout_s": 120.0,
        "database_environment": {
            "DATABASE__HOST": "db",
            "DATABASE__PORT": "5432",
            "DATABASE__DBNAME": "bidb",
            "DATABASE__USER": "mkobi_app",
        },
    }
    values.update(overrides)
    return check.ParityRequest(**values)


class DockerSpy:
    """A collector that records every call, or refuses to be called at all."""

    def __init__(self, reports: dict[str, dict[str, object]] | None = None) -> None:
        self.calls: list[tuple[check.RoleCandidate, check.RoleTransport]] = []
        self.env_files: list[Path | None] = []
        self._reports = reports

    def __call__(
        self,
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        self.calls.append((candidate, transport))
        self.env_files.append(env_file)
        if self._reports is None:
            raise AssertionError("docker must not be invoked for a refused run")
        return self._reports[candidate.role]


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        (
            {"evidence": {"schema_version": "other"}},
            check.ParityPreflight.EVIDENCE_UNREADABLE,
        ),
        (
            {"evidence": _evidence_document(passing=False)},
            check.ParityPreflight.EVIDENCE_NOT_PASSING,
        ),
        ({"artifact_id": "art-other"}, check.ParityPreflight.CANDIDATE_MISMATCH),
        (
            {"evidence": _evidence_document(resources={})},
            check.ParityPreflight.RESOURCE_DIGESTS_MISSING,
        ),
        (
            {"evidence": _evidence_document(resources={"charts.json": "not-a-digest"})},
            check.ParityPreflight.RESOURCE_DIGESTS_MISSING,
        ),
        ({"api_image": "mkobi-api:release"}, check.ParityPreflight.IMAGE_NOT_IMMUTABLE),
        (
            {"worker_image": "mkobi-worker:latest"},
            check.ParityPreflight.IMAGE_NOT_IMMUTABLE,
        ),
        ({"timeout_s": 0.0}, check.ParityPreflight.TIMEOUT_INVALID),
        ({"timeout_s": float("inf")}, check.ParityPreflight.TIMEOUT_INVALID),
        ({"network": ""}, check.ParityPreflight.NETWORK_MISSING),
        ({"network": "none"}, check.ParityPreflight.NETWORK_MISSING),
        ({"database_environment": {}}, check.ParityPreflight.DATABASE_MISSING),
        ({"staging_source": ""}, check.ParityPreflight.STAGING_MISSING),
        ({"staging_challenge": ""}, check.ParityPreflight.STAGING_MISSING),
    ],
)
def test_the_parity_command_refuses_before_any_probe(
    overrides: dict[str, object], reason: check.ParityPreflight
) -> None:
    """Every preflight refusal is provable with no collector call at all."""
    spy = DockerSpy()
    outcome = check.run_role_parity(_parity_request(**overrides), collect=spy)
    assert outcome.outcome == "preflight_refused"
    assert outcome.preflight is reason
    assert spy.calls == [], "a refused run must not start a probe"
    assert outcome.comparison is None


def test_both_roles_receive_the_same_validated_contract() -> None:
    """The injected collector sees one identical evidence contract per role."""
    manifest = check.parity_manifest(_parity_request())
    reports = {
        check.API_ROLE: _role_evidence(role="api"),
        check.WORKER_ROLE: _role_evidence(role="worker"),
    }
    spy = DockerSpy(reports)
    outcome = check.run_role_parity(_parity_request(), collect=spy)

    assert outcome.outcome == "parity_ok", outcome.comparison
    assert [candidate.role for candidate, _ in spy.calls] == [
        check.API_ROLE,
        check.WORKER_ROLE,
    ]
    api_candidate, api_transport = spy.calls[0]
    worker_candidate, worker_transport = spy.calls[1]
    for candidate in (api_candidate, worker_candidate):
        assert candidate.database_environment == {
            "DATABASE__HOST": "db",
            "DATABASE__PORT": "5432",
            "DATABASE__DBNAME": "bidb",
            "DATABASE__USER": "mkobi_app",
        }
        assert candidate.staging_source == "mkobi-staging-067"
        assert candidate.staging_run_id == _parity_request().staging_run_id
        assert candidate.staging_challenge == _parity_request().staging_challenge
        assert candidate.artifact_id == manifest["artifact_id"]
        assert candidate.artifact_sha256 == manifest["sha256"]
    assert api_transport.network == worker_transport.network == "mkobi-owned-net"
    assert api_transport.timeout_s == worker_transport.timeout_s == 120.0


def test_a_parity_disagreement_is_a_distinct_outcome() -> None:
    """A real probe pair that disagrees is ``parity_failed``, not a refusal."""
    reports = {
        check.API_ROLE: _role_evidence(role="api"),
        check.WORKER_ROLE: _role_evidence(role="worker", processor="theiss_v1"),
    }
    outcome = check.run_role_parity(_parity_request(), collect=DockerSpy(reports))
    assert outcome.outcome == "parity_failed"
    assert outcome.preflight is None
    assert (
        check.RoleParityFailure.PROCESSOR_MISMATCH.value
        in outcome.as_document()["comparison"]["reasons"]
    )


def test_the_command_consumes_the_shipped_evidence_document(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """A real ``release_identity_document`` output is accepted as the evidence input.

    The command must work on the exact shape 065 emits, so the fixture is the
    shipped builder's own document rather than a hand-written map.
    """
    report = _passing_report(tmp_path, monkeypatch)
    document = check.release_identity_document(report)
    identity = document["identity"]
    assert isinstance(identity, dict)
    request = _parity_request(
        evidence=document, artifact_id=str(identity["artifact_id"])
    )
    manifest = check.parity_manifest(request)
    assert manifest["wheel_sha256s"] == identity["resource_sha256"]
    # The shipped document names the manifest file's own digest too, and the
    # command always binds it instead of skipping an empty value (071).
    assert "manifest.json" in identity["resource_sha256"]
    assert check._is_sha256(manifest["manifest_sha256"])
    assert manifest["manifest_sha256"] == identity["resource_sha256"]["manifest.json"]
    assert check.parity_preflight(request) is None


def test_the_bound_commands_need_no_hand_edited_digest_map() -> None:
    """Binding the validated candidates is enough: no digest is retyped by hand."""
    request = _parity_request()
    manifest = check.parity_manifest(request)
    candidates = check.parity_role_candidates(request, manifest)
    commands = check.role_commands(manifest, candidates)
    joined = " ".join(token for command in commands.values() for token in command)
    assert "charts.json=" not in joined
    # Both roles' commands mount exactly the owned staging source.
    for command in commands.values():
        mounts = [
            command[index + 1]
            for index, token in enumerate(command)
            if token == "--mount"
        ]
        assert mounts == [
            f"type=volume,source=mkobi-staging-067,target={check.PINNED_STAGING_ROOT}"
        ]


def test_no_credential_reaches_the_comparison_document(tmp_path: Path) -> None:
    """A database password is in **neither** argv nor the comparison document.

    The credential travels only through the operator's ``--env-file``; the file
    path is what the command carries, and the value never appears in argv, the
    comparison document or the collector's arguments.
    """
    secret = "s3cr3t-value-067"
    env_file = _owned_env_file(tmp_path, f"DATABASE__PASSWORD={secret}\n")
    request = _parity_request(
        database_environment={
            "DATABASE__HOST": "db",
            "DATABASE__PORT": "5432",
            "DATABASE__DBNAME": "bidb",
            "DATABASE__USER": "mkobi_app",
        },
        env_file=env_file,
    )
    manifest = check.parity_manifest(request)
    candidates = check.parity_role_candidates(request, manifest)
    commands = check.role_commands(manifest, candidates, env_file)
    joined = " ".join(token for command in commands.values() for token in command)

    # The secret is in neither the argv nor any ``--env`` pair.
    assert secret not in joined
    assert "DATABASE__PASSWORD=" not in joined
    # The path is what is passed, and it is the validated absolute path.
    assert f"--env-file {env_file.resolve()}" in joined

    reports = {
        check.API_ROLE: _role_evidence(role="api"),
        check.WORKER_ROLE: _role_evidence(role="worker"),
    }
    spy = DockerSpy(reports)
    document = check.run_role_parity(request, collect=spy).as_document()
    assert secret not in json.dumps(document)
    # Both roles received one private snapshot of the validated bytes, never the
    # operator's path and never a value.
    assert len(spy.env_files) == 2
    snapshot, worker_snapshot = spy.env_files
    assert snapshot is not None and snapshot == worker_snapshot
    assert snapshot != env_file.resolve()


def test_a_password_in_the_environment_value_is_refused(tmp_path: Path) -> None:
    """A credential supplied as a value is refused instead of leaking to argv."""
    request = _parity_request(
        database_environment={
            "DATABASE__HOST": "db",
            "DATABASE__PORT": "5432",
            "DATABASE__DBNAME": "bidb",
            "DATABASE__USER": "mkobi_app",
            "DATABASE__PASSWORD": "oops",
        },
        env_file=_owned_env_file(tmp_path, "DATABASE__PASSWORD=oops\n"),
    )
    outcome = check.run_role_parity(request, collect=DockerSpy())
    assert outcome.outcome == "preflight_refused"
    assert outcome.preflight is check.ParityPreflight.CREDENTIAL_MUST_BE_FILE


@pytest.mark.parametrize("kind", ["missing", "permissive", "inside-evidence"])
def test_an_invalid_env_file_is_refused_before_any_probe(
    tmp_path: Path, kind: str
) -> None:
    """A missing, world-readable or evidence-resident env file refuses the run."""
    evidence_root: Path | None = None
    if kind == "missing":
        path = tmp_path / "absent.env"
    elif kind == "permissive":
        path = tmp_path / "permissive.env"
        path.write_text("DATABASE__PASSWORD=x\n", encoding="utf-8")
        path.chmod(0o644)
    else:
        evidence_root = tmp_path / "reports"
        evidence_root.mkdir()
        path = _owned_env_file(evidence_root, "DATABASE__PASSWORD=x\n")
    spy = DockerSpy()
    outcome = check.run_role_parity(
        _parity_request(env_file=path, evidence_root=evidence_root), collect=spy
    )
    assert outcome.outcome == "preflight_refused"
    assert outcome.preflight is check.ParityPreflight.CREDENTIAL_FILE_INVALID
    assert spy.calls == []


# --- A stale challenge from a prior run (R-6) ------------------------------


def _run_handshake_pair(
    handshake: Callable[..., dict[str, object]],
    shared: Path,
    candidate: check.RoleCandidate,
    *,
    worker_challenge: str | None = None,
) -> dict[str, object]:
    """Run one API/worker pair on ``shared`` and return the API verdict."""
    import threading

    from mkobi.utils.batch_staging import BatchStaging

    outcome: dict[str, object] = {}

    def run_api() -> None:
        outcome["api"] = handshake(
            BatchStaging,
            str(shared),
            "api",
            candidate.staging_run_id,
            candidate.staging_challenge,
        )

    thread = threading.Thread(target=run_api)
    thread.start()
    handshake(
        BatchStaging,
        str(shared),
        "worker",
        candidate.staging_run_id,
        worker_challenge
        if worker_challenge is not None
        else candidate.staging_challenge,
    )
    thread.join(timeout=30)
    result = outcome.get("api")
    assert isinstance(result, dict)
    return result


def test_a_stale_challenge_from_a_prior_run_cannot_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run 2 on one shared volume rejects run 1's leftover challenge.

    Run 1 completes on the volume; its challenge file is then restored by hand —
    the only way a leftover can exist, since a real run removes its files. Run 2
    uses a new run id and a new challenge. A worker handed the *stale* challenge
    is refused, and unrelated data on the volume survives.
    """
    shared = tmp_path / "volume-shared"
    shared.mkdir()
    unrelated = shared / "unrelated.txt"
    unrelated.write_text("survives", encoding="utf-8")

    handshake = _handshake_function(monkeypatch)
    first = _staged_candidate("api")
    first_verdict = _run_handshake_pair(handshake, shared, first)
    assert first_verdict["ok"] is True, first_verdict

    from mkobi.utils.batch_staging import BatchStaging

    staging = BatchStaging(shared, uuid.UUID(first.staging_run_id))
    leftover = staging.resolve("handshake/challenge")
    leftover.parent.mkdir(parents=True, exist_ok=True)
    leftover.write_text(first.staging_challenge, encoding="utf-8")

    second = _staged_candidate(
        "api",
        staging_run_id="9a8b7c6d-1111-2222-3333-444455556666",
        staging_challenge="1" * 32,
    )
    stale_worker = _run_handshake_pair(
        handshake, shared, second, worker_challenge=first.staging_challenge
    )
    assert stale_worker["ok"] is False, "a stale challenge must not satisfy run 2"
    # The mechanism, not merely "something refused": run 1's files live under a
    # different batch id, so run 2's worker never reads them. Run 2's namespace,
    # whatever it holds, can only ever hold run 2's own challenge.
    first_root = BatchStaging(shared, uuid.UUID(first.staging_run_id)).root
    second_root = BatchStaging(shared, uuid.UUID(second.staging_run_id)).root
    assert first_root != second_root
    run_two_challenge = second_root / "handshake" / "challenge"
    if run_two_challenge.exists():
        assert run_two_challenge.read_text(encoding="utf-8") == second.staging_challenge
    assert unrelated.read_text(encoding="utf-8") == "survives"


# --- The paired probes run under one deadline (069) --------------------------


# A short handoff bound, so a role left waiting on its peer fails fast instead
# of stalling the suite.
HANDSHAKE_WAIT_S = "0.3"
# How long the tests allow one probe to wait for its peer to *start*.
STARTS_WITHIN_S = 3.0


def _own_handshake_files(shared: Path, run_id: str) -> list[Path]:
    """The current run's own challenge/response files, wherever they survive."""
    from mkobi.utils.batch_staging import BatchStaging

    root = BatchStaging(shared, uuid.UUID(run_id)).root / "handshake"
    return [root / name for name in ("challenge", "response") if (root / name).exists()]


def _container_generator(
    handshake: Callable[..., dict[str, object]],
    shared: Path,
) -> Callable[..., check.SubprocessResult]:
    """A runner whose probe argv completes only when its peer probe has started.

    It stands in for the two role containers on one shared volume: the API probe
    performs the API half of the handshake and the worker probe the worker half.
    The API half cannot succeed alone, so a run that collects the API before it
    starts the worker waits out the handoff bound and prints nothing.
    """

    def runner(
        command: list[str], *, timeout_s: float, environment: object, cwd: Path
    ) -> check.SubprocessResult:
        from mkobi.utils.batch_staging import BatchStaging

        role = command[command.index(check.ROLE_SCRIPT) + 1]
        run_id = next(
            token.split("=", 1)[1]
            for token in command
            if token.startswith("MKOBI_STAGING_RUN_ID=")
        )
        challenge = next(
            token.split("=", 1)[1]
            for token in command
            if token.startswith("MKOBI_STAGING_CHALLENGE=")
        )
        staging = handshake(BatchStaging, str(shared), role, run_id, challenge)
        if not staging["ok"]:
            # A probe that never completed its half printed no evidence.
            return check.SubprocessResult(1, "", "no handoff", timed_out=False)
        report = json.dumps(
            _role_evidence(
                role=role,
                staging_ok=True,
                staging_detail=str(staging["detail"]),
            )
        )
        return check.SubprocessResult(
            0, f"{check.ROLE_MARKER}{report}", "", timed_out=False
        )

    return runner


def test_the_api_probe_cannot_finish_until_the_worker_starts() -> None:
    """The operator command starts both probes before awaiting either.

    Each probe refuses to answer until its peer has *started*. A command that
    collects the API to completion first can never let the pair exchange, so the
    API probe times out waiting; the fixed command starts the worker while the
    API is still waiting, so the shared exchange completes and both roles report
    their own verdicts.
    """
    arrived = threading.Barrier(2, timeout=STARTS_WITHIN_S)

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        # Both probes must be in flight at once for the barrier to open.
        arrived.wait()
        return _role_evidence(role=candidate.role)

    outcome = check.run_role_parity(_parity_request(), collect=collect)

    assert outcome.outcome == check.ParityRun.PARITY_OK, outcome.comparison
    evidence = outcome.comparison["evidence"]
    assert (
        evidence[check.API_ROLE]["staging"]["detail"]
        == check.STAGING_HANDOFF_VERDICTS[check.API_ROLE]
    )
    assert (
        evidence[check.WORKER_ROLE]["staging"]["detail"]
        == check.STAGING_HANDOFF_VERDICTS[check.WORKER_ROLE]
    )


def test_the_operator_path_completes_the_real_pair_on_one_shared_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``run_role_parity`` itself — not the helper — completes the shared exchange.

    The collector is ``collect_role_evidence``, built by a runner that stands in
    for two containers on the owned staging volume, so this exercises the
    operator command end to end: preflight, the shared handshake, the comparison
    and the per-run cleanup.
    """
    shared = tmp_path / "volume-operator"
    shared.mkdir()
    monkeypatch.setenv("MKOBI_STAGING_WAIT_S", HANDSHAKE_WAIT_S)
    handshake = _handshake_function(monkeypatch)
    runner = _container_generator(handshake, shared)

    def collector(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        return check.collect_role_evidence(
            candidate, transport=transport, runner=runner, env_file=env_file
        )

    request = _parity_request()

    outcome = check.run_role_parity(request, collect=collector)

    assert outcome.outcome == check.ParityRun.PARITY_OK, outcome.comparison
    # The real pair removed only its own challenge and response.
    assert _own_handshake_files(shared, request.staging_run_id) == []
    # Nothing outside this run's own namespace was written except the stable
    # lock the staging guard keeps outside a removable namespace.
    from mkobi.utils.batch_staging import BatchStaging

    own_root = BatchStaging(shared, uuid.UUID(request.staging_run_id)).root
    lock_root = shared / "batch_locks"
    written = [path for path in shared.rglob("*") if path.is_file()]
    assert written, "the shared exchange must have written through the staging guard"
    assert all(
        path.is_relative_to(own_root) or path.is_relative_to(lock_root)
        for path in written
    )


def test_a_refused_peer_settles_both_probes_and_reports_a_sanitized_verdict(
    tmp_path: Path,
) -> None:
    """A peer failure starts both probes, settles both, and starts no replacement.

    The API probe is still running when the worker refuses, so an implementation
    that returns on the first failure would leave the API probe active. The run
    must settle it, report ``parity_failed`` with a role-labelled stable reason,
    and keep host paths, the challenge and the credential out of the document.
    """
    secret = "s3cr3t-pair-value"
    env_file = _owned_env_file(tmp_path, f"DATABASE__PASSWORD={secret}\n")
    api_running = threading.Event()
    api_settled = threading.Event()
    worker_refused = threading.Event()
    started: list[str] = []
    settled: list[str] = []

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        started.append(candidate.role)
        try:
            if candidate.role == check.API_ROLE:
                api_running.set()
                worker_refused.wait(timeout=STARTS_WITHIN_S)
                time.sleep(0.05)
                api_settled.set()
                return _role_evidence(role=candidate.role)
            assert api_running.wait(timeout=STARTS_WITHIN_S), (
                "the API probe must be in flight"
            )
            worker_refused.set()
            raise check.ReleaseCheckError("the worker refused the challenge")
        finally:
            settled.append(candidate.role)

    request = _parity_request(staging_challenge="c0ffee", env_file=env_file)

    outcome = check.run_role_parity(request, collect=collect)

    assert outcome.outcome == check.ParityRun.PARITY_FAILED
    assert check.RoleParityFailure.PROBE_REFUSED.value in outcome.comparison["reasons"]
    assert outcome.comparison["refused_roles"] == [check.WORKER_ROLE]
    assert sorted(started) == sorted([check.API_ROLE, check.WORKER_ROLE])
    assert sorted(settled) == sorted([check.API_ROLE, check.WORKER_ROLE]), (
        "a refused pair must settle both owned probes"
    )
    assert api_settled.is_set(), "the API probe must not be left active"
    document = json.dumps(outcome.as_document())
    assert secret not in document
    assert str(tmp_path) not in document
    assert request.staging_challenge not in document


def _blocking_collector(
    seen: list[str], *, settle_within_s: float = 0.6
) -> Callable[..., dict[str, object]]:
    """A collector whose probes outlive the pair deadline but stay bounded.

    Like a real probe, each call is internally bounded: it settles on its own
    after ``settle_within_s``. That makes the probe *slower* than the pair
    deadline while still leaving the process clean, so a command that waits for
    the probes instead of its own deadline overshoots it.
    """

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        seen.append(candidate.role)
        time.sleep(settle_within_s)
        return _role_evidence(role=candidate.role)

    return collect


def test_one_finite_deadline_bounds_the_pair() -> None:
    """A probe pair slower than its deadline stops at the deadline, sanitized.

    The deadline is the request's own finite bound; the run must not wait for a
    probe beyond it, must start both probes first, and must report a stable
    ``probe_timeout`` verdict naming the roles with no host path in it.
    """
    seen: list[str] = []
    request = _parity_request(timeout_s=0.1)

    started = time.monotonic()
    outcome = check.run_role_parity(
        request, collect=_blocking_collector(seen, settle_within_s=2.0)
    )
    elapsed = time.monotonic() - started

    assert elapsed < 1.5, f"the pair ran for {elapsed:.1f}s, beyond its 0.1s deadline"
    assert outcome.outcome == check.ParityRun.PARITY_TIMEOUT
    assert outcome.comparison["reasons"] == [
        check.RoleParityFailure.PROBE_TIMEOUT.value
    ]
    assert sorted(outcome.comparison["timed_out_roles"]) == sorted([
        check.API_ROLE,
        check.WORKER_ROLE,
    ])
    # Both probes were started before the deadline was judged.
    assert sorted(seen) == sorted([check.API_ROLE, check.WORKER_ROLE])
    assert str(Path.cwd()) not in json.dumps(outcome.as_document())


# --- The role credential file is parsed, not just stat'd (070) ---------------


# The only key a role probe's credential file may carry today.
_APPROVED_CREDENTIAL = "DATABASE__PASSWORD"


def _env_file_with(tmp_path: Path, content: str, name: str = "operator.env") -> Path:
    """An operator-owned file at ``0600`` holding exactly ``content``."""
    path = tmp_path / name
    path.write_bytes(content.encode("utf-8"))
    path.chmod(0o600)
    return path


def test_only_the_approved_credential_key_may_appear(tmp_path: Path) -> None:
    """A file naming one approved credential key is accepted and its bytes returned."""
    path = _env_file_with(tmp_path, f"{_APPROVED_CREDENTIAL}=deployment-secret\n")
    assert check.validate_env_file(path) == path.resolve()
    assert check.read_credential_environment(path) == {
        _APPROVED_CREDENTIAL: "deployment-secret"
    }


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        # A database override would replace the coordinates the command states.
        ("DATABASE__HOST=evil\n", "may not"),
        ("DATABASE__PORT=6543\n", "may not"),
        ("DATABASE__USER=other\n", "may not"),
        ("DATABASE__DBNAME=other\n", "may not"),
        # A shell/runtime variable reaches the container's process environment.
        ("PYTHONPATH=/tmp/evil\n", "may not"),
        ("JWT__SECRET_KEY=shared\n", "may not"),
        ("MKOBI_STAGING_CHALLENGE=deadbeef\n", "may not"),
        # An unrelated entry is not a credential at all.
        ("SOMETHING_ELSE=1\n", "may not"),
        # The approved key twice; Docker keeps the last, so the operator's intent
        # is ambiguous and the file cannot be the single statement of the secret.
        (f"{_APPROVED_CREDENTIAL}=one\n{_APPROVED_CREDENTIAL}=two\n", "duplicate"),
        # A bare key with no value, or an empty value, is not a usable credential.
        (f"{_APPROVED_CREDENTIAL}\n", "KEY=VALUE"),
        (f"{_APPROVED_CREDENTIAL}=\n", "value"),
        # Docker's env-file syntax also accepts ``export KEY=...`` and comments;
        # a key can therefore be hidden behind a prefix the metadata check missed.
        (f"export {_APPROVED_CREDENTIAL}=x\n", "may not"),
    ],
)
def test_a_credential_file_that_could_change_the_probe_environment_is_refused(
    tmp_path: Path, content: str, reason: str
) -> None:
    """Every entry that is not the one approved key is refused when the file is parsed."""
    path = _env_file_with(tmp_path, content)
    with pytest.raises(check.ReleaseCheckError, match=reason):
        check.read_credential_environment(path)


def test_a_credential_file_that_is_not_the_approved_shape_is_refused(
    tmp_path: Path,
) -> None:
    """An empty file, or one whose line is not ``KEY=VALUE``, is refused."""
    with pytest.raises(check.ReleaseCheckError, match="value"):
        check.read_credential_environment(_env_file_with(tmp_path, ""))
    with pytest.raises(check.ReleaseCheckError, match="not usable"):
        check.read_credential_environment(
            _env_file_with(tmp_path, f"{_APPROVED_CREDENTIAL}=a=b=c\n")
        )


class _EnvSpy:
    """A collector that records the env-file path it was handed and reads it once."""

    def __init__(self, reports: dict[str, dict[str, object]] | None = None) -> None:
        self.calls: list[tuple[check.RoleCandidate, check.RoleTransport]] = []
        self.env_files: list[Path | None] = []
        # What each probe saw, read at probe time, so the snapshot's lifetime is
        # observable: a value read now must equal the operator's own bytes.
        self.seen: list[str] = []
        self._reports = reports

    def __call__(
        self,
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        self.calls.append((candidate, transport))
        self.env_files.append(env_file)
        self.seen.append(
            "" if env_file is None else env_file.read_text(encoding="utf-8")
        )
        if self._reports is None:
            raise AssertionError("docker must not be invoked for a refused run")
        return self._reports[candidate.role]


def test_a_refused_credential_file_never_reaches_any_probe(tmp_path: Path) -> None:
    """A file with a database override is refused before Docker, with no leakage."""
    secret = "s3cr3t-must-not-leak"
    path = _env_file_with(
        tmp_path, f"DATABASE__HOST=evil\n{_APPROVED_CREDENTIAL}={secret}\n"
    )
    spy = _EnvSpy()

    outcome = check.run_role_parity(_parity_request(env_file=path), collect=spy)

    assert outcome.outcome == check.ParityRun.PREFLIGHT_REFUSED
    assert outcome.preflight is check.ParityPreflight.CREDENTIAL_FILE_INVALID
    assert spy.calls == [], "a refused run must not start a probe"
    document = json.dumps(outcome.as_document())
    assert secret not in document
    assert str(tmp_path) not in document


def test_the_validated_bytes_reach_every_probe_from_a_private_snapshot(
    tmp_path: Path,
) -> None:
    """Both probes read the same snapshot, and it is removed once they settle.

    The snapshot is private (outside the run's own directory, mode ``0600``),
    immutable for the run (the operator's later edit cannot change what a probe
    reads), removed afterwards, and never named by the operator's path in argv.
    """
    secret = "snapshot-secret-070"
    operator_file = _env_file_with(tmp_path, f"{_APPROVED_CREDENTIAL}={secret}\n")
    reports = {
        check.API_ROLE: _role_evidence(role="api"),
        check.WORKER_ROLE: _role_evidence(role="worker"),
    }
    spy = _EnvSpy(reports)

    outcome = check.run_role_parity(
        _parity_request(env_file=operator_file), collect=spy
    )

    assert outcome.outcome == check.ParityRun.PARITY_OK, outcome.comparison
    assert len(spy.env_files) == 2
    snapshot, worker_snapshot = spy.env_files
    # One snapshot, handed to both roles, whose bytes are the validated secret.
    assert snapshot == worker_snapshot and snapshot is not None
    assert snapshot != operator_file.resolve()
    assert spy.seen == [f"{_APPROVED_CREDENTIAL}={secret}\n"] * 2
    # Private: outside the operator's tree, and gone after the probes settle.
    assert not snapshot.exists(), (
        "the private snapshot must be removed after the probes"
    )
    assert snapshot.parent != operator_file.resolve().parent


def test_the_operator_file_may_change_after_validation_without_effect(
    tmp_path: Path,
) -> None:
    """The run consumes the snapshot, so a later operator edit changes nothing.

    Validation and Docker consumption must refer to the same bytes; the spy
    mutates the operator's file before the second probe, and reads must still
    show the originally validated value.
    """
    secret = "original-secret"
    operator_file = _env_file_with(tmp_path, f"{_APPROVED_CREDENTIAL}={secret}\n")
    seen: list[str] = []
    reports = {
        check.API_ROLE: _role_evidence(role="api"),
        check.WORKER_ROLE: _role_evidence(role="worker"),
    }

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        seen.append("" if env_file is None else env_file.read_text(encoding="utf-8"))
        if candidate.role == check.API_ROLE:
            operator_file.write_text(
                f"{_APPROVED_CREDENTIAL}=tampered\n", encoding="utf-8"
            )
            operator_file.chmod(0o600)
        return reports[candidate.role]

    outcome = check.run_role_parity(
        _parity_request(env_file=operator_file), collect=collect
    )

    assert outcome.outcome == check.ParityRun.PARITY_OK, outcome.comparison
    assert seen == [f"{_APPROVED_CREDENTIAL}={secret}\n"] * 2


def test_the_snapshot_is_removed_even_when_a_probe_refuses(tmp_path: Path) -> None:
    """A probe failure still removes the private snapshot before the run returns."""
    operator_file = _env_file_with(tmp_path, f"{_APPROVED_CREDENTIAL}=refusal-secret\n")
    captured: list[Path] = []

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        assert env_file is not None
        captured.append(env_file)
        raise check.ReleaseCheckError("the api role probe reported no evidence")

    outcome = check.run_role_parity(
        _parity_request(env_file=operator_file), collect=collect
    )

    assert outcome.outcome in {
        check.ParityRun.PARITY_FAILED,
        check.ParityRun.PARITY_TIMEOUT,
    }
    assert captured, "the probe must still have been handed the snapshot"
    assert all(not path.exists() for path in captured), (
        "the private snapshot must be removed on the failure path too"
    )


def test_the_secret_never_reaches_argv_or_a_rendered_command(tmp_path: Path) -> None:
    """The validated snapshot path, never a secret value, is what a command names."""
    secret = "argv-containment-070"
    operator_file = _env_file_with(tmp_path, f"{_APPROVED_CREDENTIAL}={secret}\n")
    request = _parity_request(env_file=operator_file)
    manifest = check.parity_manifest(request)
    candidates = check.parity_role_candidates(request, manifest)
    snapshot = check.credential_snapshot(operator_file)

    try:
        commands = check.role_commands(manifest, candidates, snapshot)
        joined = " ".join(token for command in commands.values() for token in command)
        assert secret not in joined
        assert f"{_APPROVED_CREDENTIAL}=" not in joined
        assert f"--env-file {snapshot}" in joined
        assert str(operator_file.resolve()) not in joined
        # Private, immutable-to-others: nothing but its owner can read it.
        assert stat.S_IMODE(snapshot.stat().st_mode) == 0o600
        assert snapshot.parent != operator_file.resolve().parent
    finally:
        snapshot.unlink(missing_ok=True)


# --- The preflight requires the complete installed identity (071) -----------


# The package's pinned resource roles, manifest file included. The preflight
# must see every one of them, because a role is judged against exactly these.
_PINNED_RESOURCE_ROLES = check.PINNED_RESOURCES


def _complete_resources() -> dict[str, str]:
    """The real package's digests for **every** pinned resource, manifest included."""
    return dict(check.resource_digests(PACKAGE_ROOT))


def _complete_evidence(
    *,
    artifact_id: str = "art-candidate",
    wheel_sha256: str = "d" * 64,
    resource_sha256: dict[str, str] | None = None,
    verdict: str | None = None,
    passing: bool | None = None,
) -> dict[str, object]:
    """A passing evidence document that names the complete pinned resource set.

    It is the accepted ``mkobi.installed-release-evidence/v1`` shape with the
    manifest file's own digest included, so it states the whole trusted identity
    the preflight must require.
    """
    document = _evidence_document(
        artifact_id=artifact_id,
        wheel_sha256=wheel_sha256,
        resources=_complete_resources() if resource_sha256 is None else resource_sha256,
    )
    if verdict is not None:
        document["verdict"] = verdict
    if passing is not None:
        document["passing"] = passing
    return document


def _complete_request(**overrides: object) -> check.ParityRequest:
    """A request whose evidence states the complete pinned identity."""
    values: dict[str, object] = {"evidence": _complete_evidence()}
    values.update(overrides)
    return _parity_request(**values)


@pytest.mark.parametrize(
    ("resources", "reason"),
    [
        # The manifest file itself is a pinned role; without it the identity is
        # incomplete and no probe may run.
        (
            {
                name: d
                for name, d in _complete_resources().items()
                if name != "manifest.json"
            },
            check.ParityPreflight.RESOURCE_DIGESTS_MISSING,
        ),
        # Any other pinned role may not be dropped either.
        (
            {
                name: d
                for name, d in _complete_resources().items()
                if name != "charts.json"
            },
            check.ParityPreflight.RESOURCE_DIGESTS_MISSING,
        ),
        # An entry outside the pinned set is not part of the package identity.
        (
            {**_complete_resources(), "extra.json": "a" * 64},
            check.ParityPreflight.RESOURCE_DIGESTS_MISSING,
        ),
        # A length-only value is not a SHA-256.
        (
            {**_complete_resources(), "manifest.json": "z" * 64},
            check.ParityPreflight.RESOURCE_DIGESTS_MISSING,
        ),
    ],
)
def test_an_incomplete_or_malformed_resource_identity_is_refused_before_docker(
    resources: dict[str, str], reason: check.ParityPreflight
) -> None:
    """A missing pinned role, an extra role or a non-hex digest refuses with no probe."""
    spy = DockerSpy()
    outcome = check.run_role_parity(
        _complete_request(evidence=_complete_evidence(resource_sha256=resources)),
        collect=spy,
    )
    assert outcome.outcome == check.ParityRun.PREFLIGHT_REFUSED
    assert outcome.preflight is reason
    assert spy.calls == [], "a refused run must not start a probe"
    assert outcome.comparison is None


def test_a_length_only_wheel_digest_is_refused() -> None:
    """A 64-character wheel digest that is not hexadecimal is refused."""
    spy = DockerSpy()
    outcome = check.run_role_parity(
        _complete_request(evidence=_complete_evidence(wheel_sha256="Z" * 64)),
        collect=spy,
    )
    assert outcome.outcome == check.ParityRun.PREFLIGHT_REFUSED
    assert outcome.preflight is check.ParityPreflight.CANDIDATE_MISMATCH
    assert spy.calls == []


@pytest.mark.parametrize(
    "image",
    [
        # A mutable tag.
        "mkobi-api:release",
        # A digest with a short hash.
        "mkobi-api@sha256:" + "a" * 63,
        # A digest with non-hex characters.
        "mkobi-api@sha256:" + "g" * 64,
        # A digest followed by a mutable tag is not a pure digest reference.
        "mkobi-api@sha256:" + "a" * 64 + ":latest",
        # An empty reference.
        "",
    ],
)
def test_a_malformed_pinned_image_reference_is_refused(image: str) -> None:
    """Only a whole ``name@sha256:<64 hex>`` reference pins a role image."""
    api_image = image if image else ""
    spy = DockerSpy()
    outcome = check.run_role_parity(_complete_request(api_image=api_image), collect=spy)
    assert outcome.outcome == check.ParityRun.PREFLIGHT_REFUSED
    assert outcome.preflight is check.ParityPreflight.IMAGE_NOT_IMMUTABLE
    assert spy.calls == []


@pytest.mark.parametrize(
    "coordinates",
    [
        # A port that is not a number.
        {"DATABASE__HOST": "db", "DATABASE__PORT": "not-a-port"},
        # A port out of range.
        {"DATABASE__HOST": "db", "DATABASE__PORT": "70000"},
        # A missing host.
        {"DATABASE__PORT": "5432"},
        # An empty value.
        {"DATABASE__HOST": "", "DATABASE__PORT": "5432"},
        # A password supplied as a value instead of the env file.
        {"DATABASE__HOST": "db", "DATABASE__PASSWORD": "oops"},
    ],
)
def test_incomplete_or_malformed_database_coordinates_are_refused_before_docker(
    coordinates: dict[str, str],
) -> None:
    """The coordinates must be complete and well-formed before a probe runs."""
    spy = DockerSpy()
    outcome = check.run_role_parity(
        _complete_request(database_environment=coordinates), collect=spy
    )
    assert outcome.outcome == check.ParityRun.PREFLIGHT_REFUSED
    assert spy.calls == []


@pytest.mark.parametrize(
    "run_id",
    [
        "",
        "not-a-uuid",
        # A path fragment is not a run identifier.
        "../../etc/passwd",
        # A UUID with a stray suffix.
        "1e2d3c4b-1111-2222-3333-4444555566669",
    ],
)
def test_a_malformed_staging_run_id_is_refused_before_docker(run_id: str) -> None:
    """Only a well-formed UUID names the per-run staging namespace."""
    spy = DockerSpy()
    outcome = check.run_role_parity(
        _complete_request(staging_run_id=run_id), collect=spy
    )
    assert outcome.outcome == check.ParityRun.PREFLIGHT_REFUSED
    assert outcome.preflight in {
        check.ParityPreflight.STAGING_MISSING,
        check.ParityPreflight.STAGING_RUN_ID_INVALID,
    }
    assert spy.calls == []


def test_a_document_whose_verdict_contradicts_its_identity_is_refused() -> None:
    """A "failed" verdict that nonetheless carries a passing identity is refused."""
    spy = DockerSpy()
    document = _complete_evidence(verdict="failed")
    outcome = check.run_role_parity(_complete_request(evidence=document), collect=spy)
    assert outcome.outcome == check.ParityRun.PREFLIGHT_REFUSED
    assert outcome.preflight is check.ParityPreflight.EVIDENCE_NOT_PASSING
    assert spy.calls == []


def test_a_passing_document_without_an_identity_is_refused() -> None:
    """`passing` without an identity block cannot state a candidate."""
    spy = DockerSpy()
    document = _complete_evidence()
    document["identity"] = None
    outcome = check.run_role_parity(_complete_request(evidence=document), collect=spy)
    assert outcome.outcome == check.ParityRun.PREFLIGHT_REFUSED
    assert outcome.preflight is check.ParityPreflight.EVIDENCE_NOT_PASSING
    assert spy.calls == []


def test_a_complete_genuine_identity_passes_and_binds_the_manifest_digest() -> None:
    """The complete pinned identity passes, and the manifest digest is verified."""
    request = _complete_request()
    manifest = check.parity_manifest(request)
    assert set(manifest["wheel_sha256s"]) == set(_PINNED_RESOURCE_ROLES)
    # The manifest file's own digest is carried into the manifest, so the
    # comparator verifies it rather than skipping an empty value.
    assert manifest["manifest_sha256"] == _complete_resources()["manifest.json"]
    assert check.parity_preflight(request) is None


def test_a_role_that_reports_a_wrong_manifest_digest_fails_comparison() -> None:
    """A role whose reported manifest digest differs from the identity fails."""
    request = _complete_request()
    manifest = check.parity_manifest(request)
    api = _role_evidence(role="api")
    worker = _role_evidence(role="worker")
    for report in (api, worker):
        report["manifest_sha256"] = "0" * 64
    verdict = check.compare_role_reports(api, worker, manifest)
    assert verdict["ok"] is False
    assert check.RoleParityFailure.MANIFEST_MISMATCH.value in verdict["reasons"]


def _await(
    predicate: Callable[[], bool], changed: threading.Event, bound_s: float
) -> None:
    """Block until ``predicate`` holds, or until ``bound_s`` expires.

    ``changed`` is raised by the worker whenever it may have made the predicate
    true, so the wait is driven by the coordination itself. The short poll only
    bounds how long a late signal is missed; it is not an assumption about how
    long the worker needs. The predicate is re-checked after every wait, so the
    caller's own assertion -- not the timing -- decides the outcome.
    """
    deadline = time.monotonic() + bound_s
    while not predicate():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        changed.wait(min(remaining, 0.01))
        changed.clear()


# --- A timed-out probe cannot leave its handshake behind (069/A-2) -----------


def test_a_probe_still_writing_after_the_deadline_leaves_no_handshake(
    tmp_path: Path,
) -> None:
    """A probe that writes after the run is over cannot leave this run's handshake.

    The probe outlived the shared deadline: it stays alive until the command has
    returned and only then writes this run's challenge and response. That is the
    one write the command's own cleanups cannot answer, and it is answered by the
    probe's late-triggered cleanup as the probe finishes. The command must still
    return ``parity_timeout``, and this run's own challenge and response must be
    gone once its probes settle: a stale challenge would let a later run answer a
    handshake it never started.

    The observation is coordinated, not timed. The write is released by a signal
    the test raises only after the command returned, and the test then waits,
    under one bounded timeout, for exactly what it asserts -- every probe has
    settled and this run's pair is absent -- instead of sampling once after a
    fixed sleep. The absence assertion is unchanged, so a missing or regressed
    late cleanup leaves the post-return write behind and fails the test
    deterministically.
    """
    from mkobi.utils.batch_staging import BatchStaging

    shared = tmp_path / "volume-runaway"
    shared.mkdir()
    request = _parity_request(staging_source=str(shared), timeout_s=0.1)
    staging = BatchStaging(str(shared), uuid.UUID(request.staging_run_id))
    references = check._handshake_references()
    # One bound for the whole coordination: a limit, never an expected interval.
    bound_s = 10.0
    # Raised only once ``run_role_parity`` returned, so the late write provably
    # lands after the command's own cleanup of this run's pair.
    command_returned = threading.Event()
    written = threading.Event()
    changed = threading.Event()
    settled = {role: threading.Event() for role in check.ROLES}

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        # A probe killed at its own transport bound returns long after the
        # command gave up on it. Hold until the command has returned, then write
        # this run's pair: the command's own cleanup has already run, so only the
        # late-triggered cleanup that follows this return can answer the write.
        command_returned.wait(bound_s)
        for reference in references:
            staging.create_parent(reference).write_text(
                request.staging_challenge, encoding="utf-8"
            )
        written.set()
        settled[candidate.role].set()
        changed.set()
        return _role_evidence(role=candidate.role)

    outcome: list[check.ParityOutcome] = []
    command = threading.Thread(
        target=lambda: outcome.append(check.run_role_parity(request, collect=collect)),
        name="role-parity-command",
        daemon=True,
    )
    command.start()
    command.join(bound_s)
    command_returned.set()

    def settled_and_clean() -> bool:
        """The condition the assertion below is about: settled probes, no pair."""
        if not all(settled[role].is_set() for role in check.ROLES):
            return False
        return not any(staging.resolve(ref).exists() for ref in references)

    # Bound the wait on the probes and the pair; the assertion below states the
    # contract itself, so it is what fails when the pair survives the wait.
    _await(settled_and_clean, changed, bound_s)
    leftover = [ref for ref in references if staging.resolve(ref).exists()]

    assert command.is_alive() is False
    assert written.is_set(), "the probes must have written after the run was over"
    assert outcome and outcome[0].outcome == check.ParityRun.PARITY_TIMEOUT, (
        outcome[0].comparison if outcome else "the command never returned"
    )
    assert leftover == [], (
        "the run's own challenge and response must be gone once its probes settle"
    )


def test_a_late_writer_cannot_resurrect_the_handshake_after_return(
    tmp_path: Path,
) -> None:
    """A write that lands well after the return cannot re-create the pair.

    The probe sleeps far past the deadline and writes once afterwards. Because a
    timed-out probe's writes are discarded into a run-scoped namespace, nothing
    lands in this run's staging namespace, so the pair stays absent.
    """
    from mkobi.utils.batch_staging import BatchStaging

    shared = tmp_path / "volume-runaway-late"
    shared.mkdir()
    request = _parity_request(staging_source=str(shared), timeout_s=0.1)
    staging = BatchStaging(str(shared), uuid.UUID(request.staging_run_id))
    challenge_reference = "handshake/challenge"

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        time.sleep(0.6)
        try:
            staging.create_parent(challenge_reference).write_text(
                request.staging_challenge, encoding="utf-8"
            )
        except Exception:  # noqa: BLE001 - a discarded write is not a probe failure
            pass
        return _role_evidence(role=candidate.role)

    outcome = check.run_role_parity(request, collect=collect)
    # Let both runaway probes finish their late write before inspecting the root.
    time.sleep(1.0)

    assert outcome.outcome == check.ParityRun.PARITY_TIMEOUT, outcome.comparison
    assert not staging.resolve(challenge_reference).exists(), (
        "a timed-out run must not leave its challenge in the staging root"
    )


# --- Owned role containers are stopped at the run deadline (075) -------------
#
# A Docker CLI timeout kills the ``docker run`` *client*, never the container it
# created, and ``--rm`` removes a container only when the daemon itself sees it
# stop. Every role container therefore carries a unique, run-scoped name and
# ownership labels derived from the validated run UUID, and the operator command
# settles the containers it proved it owns under a finite allowance. The tests
# below inject a lifecycle that records what the command asks of the daemon, so
# the assertions are about the containers requested, never about call counts.


def _container_id(name: str) -> str:
    """A stable 64-hex container id, unique to a container name."""
    return hashlib.sha256(name.encode("utf-8")).hexdigest()


def _owned_names(request: check.ParityRequest) -> dict[str, str]:
    """The run-scoped container name of each role for one request."""
    return {
        role: check.role_container_name(request.staging_run_id, role)
        for role in check.ROLES
    }


class RecordingLifecycle:
    """A lifecycle that records the containers it is asked to settle.

    ``verdicts`` is what the daemon reports for each role's own container; a
    role missing from it is reported as absent, which is what a container its
    own probe already removed looks like.
    """

    def __init__(
        self, verdicts: dict[str, check.ContainerCleanup] | None = None
    ) -> None:
        self.calls: list[list[check.ContainerOwnership]] = []
        self._verdicts = verdicts or {}

    def settle(
        self, containers: Sequence[check.ContainerOwnership]
    ) -> dict[str, check.ContainerCleanup]:
        self.calls.append(list(containers))
        return {
            container.role: self._verdicts.get(
                container.role, check.ContainerCleanup.NOT_PRESENT
            )
            for container in containers
        }

    def names(self) -> list[str]:
        return [container.name for call in self.calls for container in call]


def test_role_containers_are_named_and_labelled_from_the_validated_run_uuid() -> None:
    """Each role command proves which run owns its container, by name and label."""
    run_id = _parity_request().staging_run_id
    api_image = "mkobi-api@sha256:" + "a" * 64
    worker_image = "mkobi-worker@sha256:" + "b" * 64
    for role, image in ((check.API_ROLE, api_image), (check.WORKER_ROLE, worker_image)):
        command = check.role_run_command(
            role,
            candidate=check.RoleCandidate(
                role=role,
                image=image,
                container=check.ContainerOwnership.for_run(run_id, role),
            ),
        )
        name = command[command.index("--name") + 1]
        labels = {
            command[index + 1].split("=", 1)[0]: command[index + 1].split("=", 1)[1]
            for index, token in enumerate(command)
            if token == "--label"
        }
        assert name == check.role_container_name(run_id, role)
        assert name.startswith(check.CONTAINER_NAME_PREFIX)
        assert run_id.replace("-", "") in name
        assert labels == {
            check.CONTAINER_OWNER_LABEL: check.CONTAINER_OWNER_VALUE,
            check.CONTAINER_RUN_LABEL: run_id.lower(),
            check.CONTAINER_ROLE_LABEL: role,
        }
        # The ownership is argv only: the digest-pinned image is still what runs.
        assert image in command
    assert check.role_container_name(
        run_id, check.API_ROLE
    ) != check.role_container_name(run_id, check.WORKER_ROLE)
    # A role cannot be named from anything but a validated run identifier.
    for invalid in ("", "not-a-uuid", "../../etc/passwd"):
        with pytest.raises(check.ReleaseCheckError, match="run identifier"):
            check.role_container_name(invalid, check.API_ROLE)


def test_the_bound_operator_commands_pin_the_run_scoped_container_identity() -> None:
    """The operator's own commands carry the ownership, and nothing else moves."""
    request = _parity_request()
    manifest = check.parity_manifest(request)
    candidates = check.parity_role_candidates(request, manifest)
    commands = check.role_commands(manifest, candidates)
    names = _owned_names(request)

    assert sorted(
        command[command.index("--name") + 1] for command in commands.values()
    ) == sorted(names.values())
    for role, command in commands.items():
        assert (
            f"{check.CONTAINER_RUN_LABEL}={request.staging_run_id.lower()}" in command
        )
        assert f"{check.CONTAINER_ROLE_LABEL}={role}" in command
        # The 067/071 contract still holds: one shared staging mount, the pinned
        # network, the role interpreter, no checkout mount, the base control last.
        mounts = [
            command[index + 1]
            for index, token in enumerate(command)
            if token == "--mount"
        ]
        assert mounts == [
            f"type=volume,source={request.staging_source},target={check.PINNED_STAGING_ROOT}"
        ]
        assert command[command.index("--network") + 1] == manifest["network"]
        assert command[command.index("--entrypoint") + 1] == check.ROLE_INTERPRETER
        assert command[-1] == check.BASE_INTERPRETER
        # The only mount is the owned staging source: no checkout or source tree.
        assert all(
            str(REPOSITORY_ROOT / part) not in token
            for token in command
            for part in CHECKOUT_PARTS
        )


def test_the_lifecycle_allowance_is_finite_and_bound_to_the_transport() -> None:
    """The cleanup allowance is a finite property of the command surface."""
    surface = check.RoleTransport()
    assert surface.cleanup_timeout_s > 0
    assert surface.timeout_s > surface.cleanup_timeout_s
    request = _parity_request(timeout_s=45.0)
    transport = check.parity_transport(request)
    assert transport.timeout_s == 45.0
    assert transport.cleanup_timeout_s == surface.cleanup_timeout_s
    assert transport.network == request.network


def test_a_blocked_role_is_stopped_at_the_deadline_and_no_owned_container_survives() -> (
    None
):
    """The blocked role's container is settled under the pair's own deadline.

    The API probe outlives the shared deadline, so its container is the one that
    must be stopped. The worker's own container is already gone. The run reports
    ``parity_timeout``, and its document names the cleanup of both roles.
    """
    request = _parity_request(timeout_s=0.2)
    lifecycle = RecordingLifecycle({
        check.API_ROLE: check.ContainerCleanup.STOPPED,
        check.WORKER_ROLE: check.ContainerCleanup.NOT_PRESENT,
    })
    seen: list[str] = []

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        seen.append(candidate.role)
        if candidate.role == check.API_ROLE:
            time.sleep(2.0)
        return _role_evidence(role=candidate.role)

    started = time.monotonic()
    outcome = check.run_role_parity(request, collect=collect, lifecycle=lifecycle)
    elapsed = time.monotonic() - started

    assert outcome.outcome == check.ParityRun.PARITY_TIMEOUT, outcome.comparison
    assert outcome.comparison["timed_out_roles"] == [check.API_ROLE]
    assert elapsed < 2.0, f"the command waited {elapsed:.1f}s for a blocked probe"
    # Every owned container of this run is settled, and only those.
    assert sorted(lifecycle.names()) == sorted(_owned_names(request).values())
    assert outcome.comparison["container_cleanup"] == {
        check.API_ROLE: check.ContainerCleanup.STOPPED.value,
        check.WORKER_ROLE: check.ContainerCleanup.NOT_PRESENT.value,
    }
    assert sorted(seen) == sorted(check.ROLES)


def test_no_container_outside_the_run_is_ever_settled() -> None:
    """The lifecycle is asked about this run's two names and nothing else."""
    lifecycle = RecordingLifecycle({check.API_ROLE: check.ContainerCleanup.STOPPED})
    request = _parity_request(timeout_s=0.2)

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        if candidate.role == check.API_ROLE:
            time.sleep(2.0)
        return _role_evidence(role=candidate.role)

    check.run_role_parity(request, collect=collect, lifecycle=lifecycle)

    assert lifecycle.calls, "a timed-out pair must settle its owned containers"
    settled = set(lifecycle.names())
    assert settled == set(_owned_names(request).values())
    assert not any("sentinel" in name or "unrelated" in name for name in settled)


def test_the_normal_pair_passes_and_stops_nothing() -> None:
    """A healthy pair settles both roles as absent and still reports ``parity_ok``."""
    lifecycle = RecordingLifecycle()
    reports = {
        check.API_ROLE: _role_evidence(role="api"),
        check.WORKER_ROLE: _role_evidence(role="worker"),
    }

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        return reports[candidate.role]

    outcome = check.run_role_parity(
        _parity_request(), collect=collect, lifecycle=lifecycle
    )

    assert outcome.outcome == check.ParityRun.PARITY_OK, outcome.comparison
    assert set(outcome.comparison["container_cleanup"].values()) == {
        check.ContainerCleanup.NOT_PRESENT.value
    }


def test_an_unproved_cleanup_can_never_yield_parity_ok() -> None:
    """A pair whose containers cannot be proved settled is refused, not passed.

    Both probes reported a passing verdict, but the daemon cannot prove one
    container is gone and the command must not treat that as a pass.
    """
    lifecycle = RecordingLifecycle({check.API_ROLE: check.ContainerCleanup.UNPROVED})
    reports = {
        check.API_ROLE: _role_evidence(role="api"),
        check.WORKER_ROLE: _role_evidence(role="worker"),
    }

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        return reports[candidate.role]

    outcome = check.run_role_parity(
        _parity_request(), collect=collect, lifecycle=lifecycle
    )

    assert outcome.outcome == check.ParityRun.PARITY_FAILED
    assert outcome.comparison["ok"] is False
    assert (
        check.RoleParityFailure.CONTAINER_CLEANUP_UNPROVED.value
        in outcome.comparison["reasons"]
    )
    assert outcome.comparison["container_cleanup"][check.API_ROLE] == (
        check.ContainerCleanup.UNPROVED.value
    )


def test_a_proved_cleanup_cannot_rescue_a_refused_pair() -> None:
    """Containers that are provably gone do not make a refused pair a pass."""
    lifecycle = RecordingLifecycle({
        check.API_ROLE: check.ContainerCleanup.STOPPED,
        check.WORKER_ROLE: check.ContainerCleanup.STOPPED,
    })

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        if candidate.role == check.WORKER_ROLE:
            raise check.ReleaseCheckError("the worker refused the challenge")
        return _role_evidence(role=candidate.role)

    outcome = check.run_role_parity(
        _parity_request(), collect=collect, lifecycle=lifecycle
    )

    assert outcome.outcome == check.ParityRun.PARITY_FAILED
    assert outcome.comparison["ok"] is False
    assert set(outcome.comparison["container_cleanup"].values()) == {
        check.ContainerCleanup.STOPPED.value
    }


class DaemonStub:
    """A daemon that answers the lifecycle's own ``inspect``/``stop`` calls.

    ``labels`` maps a container name to the labels the daemon reports, and
    ``running`` holds the names it calls running. A name in ``stopped`` turns
    terminal on stop; a name in ``stubborn`` stays running; a name in ``unreached``
    makes the daemon answer with a connectivity error (not "no such object").
    """

    def __init__(self) -> None:
        self.labels: dict[str, dict[str, str]] = {}
        self.running: set[str] = set()
        self.stubborn: set[str] = set()
        self.unreached: set[str] = set()
        self.calls: list[list[str]] = []
        # The daemon's absence wording varies by Docker client (the rerun's client
        # printed the capitalised form), so the text is configurable and defaults
        # to the capital form a real client emits.
        self.absence_message = "Error: No such object: {name}"

    def __call__(
        self, parts: list[str], *, timeout_s: float, environment: object, cwd: Path
    ) -> check.SubprocessResult:
        call = list(parts)
        self.calls.append(call)
        kind, name = call[1], call[-1]
        if kind == "stop":
            for target in call[2:]:
                if target.startswith("-"):
                    continue
                if target not in self.stubborn:
                    self.running.discard(target)
            return check.SubprocessResult(0, "", "", timed_out=False)
        if name in self.unreached:
            return check.SubprocessResult(
                1, "", "Cannot connect to the Docker daemon", timed_out=False
            )
        if name not in self.labels:
            return check.SubprocessResult(
                1, "", self.absence_message.format(name=name), timed_out=False
            )
        if kind != "inspect":
            return check.SubprocessResult(
                1, "", f"unsupported call: {kind}", timed_out=False
            )
        template = " ".join(call[call.index("--format") + 1 : -1])
        if template == check.LABELS_FORMAT:
            return check.SubprocessResult(
                0, json.dumps(self.labels[name]), "", timed_out=False
            )
        status = "running" if name in self.running else "exited"
        return check.SubprocessResult(
            0,
            f" {_container_id(name)}|/{name}|{status}|{'true' if name in self.running else 'false'}|0",
            "",
            timed_out=False,
        )


def test_the_lifecycle_stops_only_a_proved_owned_running_container() -> None:
    """A running container with this run's labels is stopped and verified terminal."""
    ownership = check.ContainerOwnership.for_run(
        _parity_request().staging_run_id, check.API_ROLE
    )
    daemon = DaemonStub()
    daemon.labels[ownership.name] = ownership.labels()
    daemon.running.add(ownership.name)
    lifecycle = check.ContainerLifecycle(execute=daemon)

    verdict = lifecycle.settle([ownership])

    assert verdict == {check.API_ROLE: check.ContainerCleanup.STOPPED}
    stops = [call for call in daemon.calls if call[1] == "stop"]
    assert len(stops) == 1
    assert stops[0][2:4] == ["-t", str(check.STOP_GRACE_S)]
    assert stops[0][4:] == [ownership.name]
    assert ownership.name not in daemon.running


def test_the_lifecycle_never_stops_a_container_it_cannot_prove_owned() -> None:
    """A same-named container with other labels is reported unproved, never stopped."""
    ownership = check.ContainerOwnership.for_run(
        _parity_request().staging_run_id, check.WORKER_ROLE
    )
    daemon = DaemonStub()
    daemon.labels[ownership.name] = {"someone": "else"}
    daemon.running.add(ownership.name)
    lifecycle = check.ContainerLifecycle(execute=daemon)

    verdict = lifecycle.settle([ownership])

    assert verdict == {check.WORKER_ROLE: check.ContainerCleanup.UNPROVED}
    assert [call for call in daemon.calls if call[1] == "stop"] == []
    assert ownership.name in daemon.running, "a foreign container must be untouched"


def test_the_lifecycle_reports_unproved_when_the_daemon_cannot_be_reached() -> None:
    """A daemon connectivity error is not an absent container."""
    ownership = check.ContainerOwnership.for_run(
        _parity_request().staging_run_id, check.API_ROLE
    )
    daemon = DaemonStub()
    daemon.unreached.add(ownership.name)
    daemon.running.add(ownership.name)
    lifecycle = check.ContainerLifecycle(execute=daemon)

    assert lifecycle.settle([ownership]) == {
        check.API_ROLE: check.ContainerCleanup.UNPROVED
    }
    assert [call for call in daemon.calls if call[1] == "stop"] == []


def test_the_lifecycle_treats_an_absent_container_as_clean_and_reports_a_stubborn_one() -> (
    None
):
    """A container the probe already removed is clean; one that outlives its stop is not."""
    request = _parity_request()
    api = check.ContainerOwnership.for_run(request.staging_run_id, check.API_ROLE)
    worker = check.ContainerOwnership.for_run(request.staging_run_id, check.WORKER_ROLE)
    daemon = DaemonStub()
    daemon.labels[worker.name] = worker.labels()
    daemon.running.add(worker.name)
    daemon.stubborn.add(worker.name)
    lifecycle = check.ContainerLifecycle(
        execute=daemon,
        transport=check.RoleTransport(cleanup_timeout_s=0.3),
    )

    started = time.monotonic()
    verdict = lifecycle.settle([api, worker])
    elapsed = time.monotonic() - started

    assert verdict[check.API_ROLE] == check.ContainerCleanup.NOT_PRESENT
    assert verdict[check.WORKER_ROLE] == check.ContainerCleanup.UNPROVED
    assert elapsed < 1.5, (
        f"a stubborn container must not hold the allowance open: {elapsed:.1f}s"
    )
    assert worker.name in daemon.running


def test_a_late_probe_keeps_its_timeout_verdict_instead_of_a_refusal() -> None:
    """A probe that errors after the deadline was timed out, not refused.

    The API race is the real one: a ``docker run`` client killed at the probe
    bound surfaces as a client error moments after the pair deadline. That late
    error must not rewrite ``probe_timeout``; the operator is told the pair did
    not settle in time, which is what happened.
    """
    seen: list[str] = []

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        seen.append(candidate.role)
        if candidate.role == check.API_ROLE:
            time.sleep(0.4)
            raise check.ReleaseCheckError("the docker run client was killed")
        return _role_evidence(role=candidate.role)

    outcome = check.run_role_parity(
        _parity_request(timeout_s=0.1), collect=collect, lifecycle=RecordingLifecycle()
    )

    assert outcome.outcome == check.ParityRun.PARITY_TIMEOUT, outcome.comparison
    assert outcome.comparison["reasons"] == [
        check.RoleParityFailure.PROBE_TIMEOUT.value
    ]
    assert outcome.comparison["timed_out_roles"] == [check.API_ROLE]
    assert "refused_roles" not in outcome.comparison
    assert sorted(seen) == sorted(check.ROLES)


def test_the_lifecycle_reports_an_already_terminal_container_without_stopping_it() -> (
    None
):
    """A container whose process finished on its own is terminal, never "stopped"."""
    ownership = check.ContainerOwnership.for_run(
        _parity_request().staging_run_id, check.API_ROLE
    )
    daemon = DaemonStub()
    daemon.labels[ownership.name] = ownership.labels()
    lifecycle = check.ContainerLifecycle(execute=daemon)

    verdict = lifecycle.settle([ownership])

    assert verdict == {check.API_ROLE: check.ContainerCleanup.TERMINAL}
    assert [call for call in daemon.calls if call[1] == "stop"] == []


# --- Failed handshakes on an owned named volume (076) ------------------------
#
# A named volume is reachable only inside a container, so the host-side
# ``BatchStaging`` cleanup can never touch it. After both roles settle, a run on
# an approved named volume cleans its own ``handshake/challenge`` and
# ``handshake/response`` through one bounded, offline cleanup container that
# mounts exactly that volume at the staging root and uses the exact run UUID.
# The volume itself is never removed; another run's namespace is never touched;
# a cleanup that cannot be proved is a typed failure, never an assumed absence.

NAMED_VOLUME = "mkobi-staging-076"  # matches check._OWNED_VOLUME; never created here


def _staged_namespace(root: Path, run_id: str) -> Path:
    """Where a run's own ``BatchStaging`` file would live under one staging root."""
    return root / "batches" / run_id / "handshake"


class VolumeCleanerStub:
    """The real cleanup contract, recorded and applied to a local directory.

    It stands in for the one-shot cleanup container: the container mounts the
    named volume at the staging root, so applying the same ``BatchStaging``
    removal to ``root`` is exactly what the container does inside the volume.
    """

    def __init__(self, root: Path, *, reachable: bool = True) -> None:
        self.root = root
        self.reachable = reachable
        self.calls: list[tuple[str, str, str]] = []

    def remove_handshake(self, volume: str, run_id: str, staging_root: str) -> bool:
        self.calls.append((volume, run_id, staging_root))
        if not self.reachable:
            return False
        from mkobi.utils.batch_staging import BatchStaging

        staging = BatchStaging(self.root, uuid.UUID(run_id))
        for reference in ("handshake/challenge", "handshake/response"):
            staging.remove(reference)
        return True


def _seed_named_volume_handshake(
    root: Path, run_id: str, *, response: bool = True
) -> None:
    """Write the run's own challenge (and response) as a failed probe would leave them."""
    namespace = _staged_namespace(root, run_id)
    namespace.mkdir(parents=True, exist_ok=True)
    (namespace / "challenge").write_text("stale-challenge", encoding="utf-8")
    if response:
        (namespace / "response").write_text("stale-response", encoding="utf-8")


def _seed_foreign_namespace(root: Path) -> Path:
    """Another run's namespace on the same volume: it must never be cleaned."""
    sentinel = _staged_namespace(root, "99999999-1111-2222-3333-444455556666")
    sentinel.mkdir(parents=True, exist_ok=True)
    (sentinel / "challenge").write_text("another-run", encoding="utf-8")
    (sentinel / "response").write_text("another-run", encoding="utf-8")
    return sentinel


def _named_volume_request(root: Path, **overrides: object) -> check.ParityRequest:
    return _parity_request(
        staging_source=NAMED_VOLUME, staging_root=str(root), **overrides
    )


def _outcome_with_volume_cleanup(
    request: check.ParityRequest,
    cleaner: VolumeCleanerStub,
    collect: Callable[
        [check.RoleCandidate, check.RoleTransport, Path | None], dict[str, object]
    ],
) -> check.ParityOutcome:
    return check.run_role_parity(
        request, collect=collect, lifecycle=RecordingLifecycle(), cleaner=cleaner
    )


def _assert_only_own_namespace_written(root: Path, run_id: str) -> None:
    """The volume keeps the files it must, and only this run's pair was removed."""
    assert _staged_namespace(root, run_id).exists(), (
        "the per-run namespace itself survives"
    )
    foreign = _staged_namespace(root, "99999999-1111-2222-3333-444455556666")
    assert (foreign / "challenge").exists() and (foreign / "response").exists()


@pytest.mark.parametrize(
    ("label", "failed_role", "timed_out"),
    [
        ("peer_refusal", check.WORKER_ROLE, False),
        ("timeout", check.API_ROLE, True),
    ],
)
def test_a_failed_named_volume_run_leaves_no_current_challenge_or_response(
    tmp_path: Path, label: str, failed_role: str, timed_out: bool
) -> None:
    """Peer refusal and timeout both clear this run's pair on the volume.

    Each case seeds the pair a failed half can leave behind, then runs the
    operator path: the run must remove exactly its own ``handshake/challenge``
    and ``handshake/response`` through the named-volume cleanup, keep another
    run's namespace intact, and never ask for the volume to be removed.
    """
    root = tmp_path / f"volume-{label}"
    root.mkdir()
    request = _named_volume_request(root, timeout_s=0.3)
    _seed_named_volume_handshake(root, request.staging_run_id)
    foreign = _seed_foreign_namespace(root)
    cleaner = VolumeCleanerStub(root)

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        if candidate.role == failed_role:
            if timed_out:
                time.sleep(1.0)
                return _role_evidence(role=candidate.role)
            raise check.ReleaseCheckError(f"the {candidate.role} probe failed")
        return _role_evidence(role=candidate.role)

    outcome = _outcome_with_volume_cleanup(request, cleaner, collect)

    assert outcome.outcome != check.ParityRun.PARITY_OK, outcome.comparison
    # The named-volume cleanup ran exactly once for this volume and run UUID.
    assert cleaner.calls == [(NAMED_VOLUME, request.staging_run_id, str(root))]
    # The exact probe files are absent, not merely "the helper ran".
    assert not (
        root / "batches" / request.staging_run_id / "handshake" / "challenge"
    ).exists()
    assert not (
        root / "batches" / request.staging_run_id / "handshake" / "response"
    ).exists()
    # A different namespace's sentinel survives, so a broader delete would fail.
    assert (foreign / "challenge").exists() and (foreign / "response").exists()
    assert (
        outcome.comparison["handshake_cleanup"] == check.HandshakeCleanup.CLEANED.value
    )


def test_a_successful_named_volume_pair_also_clears_its_pair(tmp_path: Path) -> None:
    """A passing pair on a named volume still removes its own handshake files."""
    root = tmp_path / "volume-pass"
    root.mkdir()
    request = _named_volume_request(root)
    _seed_named_volume_handshake(root, request.staging_run_id)
    foreign = _seed_foreign_namespace(root)
    cleaner = VolumeCleanerStub(root)
    reports = {
        check.API_ROLE: _role_evidence(role=check.API_ROLE),
        check.WORKER_ROLE: _role_evidence(role=check.WORKER_ROLE),
    }

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        return reports[candidate.role]

    outcome = _outcome_with_volume_cleanup(request, cleaner, collect)

    assert outcome.outcome == check.ParityRun.PARITY_OK, outcome.comparison
    assert cleaner.calls == [(NAMED_VOLUME, request.staging_run_id, str(root))]
    assert not (
        root / "batches" / request.staging_run_id / "handshake" / "challenge"
    ).exists()
    assert not (
        root / "batches" / request.staging_run_id / "handshake" / "response"
    ).exists()
    assert (foreign / "challenge").exists()
    assert (
        outcome.comparison["handshake_cleanup"] == check.HandshakeCleanup.CLEANED.value
    )


def test_the_named_volume_is_never_removed(tmp_path: Path) -> None:
    """The cleanup never asks for a volume removal; only the files are addressed."""
    root = tmp_path / "volume-survives"
    root.mkdir()
    request = _named_volume_request(root)
    _seed_named_volume_handshake(root, request.staging_run_id)
    cleaner = VolumeCleanerStub(root)

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        raise check.ReleaseCheckError("the pair refused")

    _outcome_with_volume_cleanup(request, cleaner, collect)

    # The volume root and its batches tree are still present after cleanup.
    assert root.exists() and (root / "batches").exists()
    assert _staged_namespace(root, request.staging_run_id).exists()


def test_a_typed_cleanup_failure_is_surfaced_and_cannot_pass(tmp_path: Path) -> None:
    """A cleanup that cannot prove removal is a typed failure, never ``parity_ok``.

    Both probes report passing evidence, yet the volume cleanup cannot reach the
    volume. The run must not assume absence: it reports the stable
    ``handshake_cleanup_failed`` reason and refuses the pair.
    """
    root = tmp_path / "volume-unreachable"
    root.mkdir()
    request = _named_volume_request(root)
    _seed_named_volume_handshake(root, request.staging_run_id)
    cleaner = VolumeCleanerStub(root, reachable=False)
    reports = {
        check.API_ROLE: _role_evidence(role=check.API_ROLE),
        check.WORKER_ROLE: _role_evidence(role=check.WORKER_ROLE),
    }

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        return reports[candidate.role]

    outcome = _outcome_with_volume_cleanup(request, cleaner, collect)

    assert outcome.outcome != check.ParityRun.PARITY_OK
    assert outcome.comparison["ok"] is False
    assert (
        check.RoleParityFailure.HANDSHAKE_CLEANUP_FAILED.value
        in outcome.comparison["reasons"]
    )
    assert (
        outcome.comparison["handshake_cleanup"] == check.HandshakeCleanup.FAILED.value
    )
    # The pair files really are still there: absence was not assumed.
    assert (
        root / "batches" / request.staging_run_id / "handshake" / "challenge"
    ).exists()


def test_an_absolute_bind_path_keeps_the_guarded_host_cleanup(tmp_path: Path) -> None:
    """A bind staging source is still cleaned through the host ``BatchStaging`` guard.

    No cleanup container is used for an absolute path: the host can reach it, and
    the same run-scoped removal applies, so a different namespace is untouched.
    """
    root = tmp_path / "volume-bind"
    root.mkdir()
    request = _parity_request(
        staging_source=str(root), staging_run_id=_parity_request().staging_run_id
    )
    _seed_named_volume_handshake(root, request.staging_run_id)
    foreign = _seed_foreign_namespace(root)
    cleaner = VolumeCleanerStub(root)

    def collect(
        candidate: check.RoleCandidate,
        transport: check.RoleTransport,
        env_file: Path | None = None,
    ) -> dict[str, object]:
        raise check.ReleaseCheckError("the pair refused")

    outcome = _outcome_with_volume_cleanup(request, cleaner, collect)

    assert cleaner.calls == [], "the bind path must not start a cleanup container"
    assert not (
        root / "batches" / request.staging_run_id / "handshake" / "challenge"
    ).exists()
    assert not (
        root / "batches" / request.staging_run_id / "handshake" / "response"
    ).exists()
    assert (foreign / "challenge").exists()
    assert (
        outcome.comparison["handshake_cleanup"] == check.HandshakeCleanup.CLEANED.value
    )


def test_the_cleanup_container_is_bounded_offline_and_run_scoped() -> None:
    """The cleanup argv mounts only the owned volume and names this run."""
    run_id = _parity_request().staging_run_id
    argv = check.handshake_cleanup_command(
        image="mkobi-api@sha256:" + "a" * 64,
        volume=NAMED_VOLUME,
        staging_root=check.PINNED_STAGING_ROOT,
        run_id=run_id,
        transport=check.RoleTransport(network="none", timeout_s=30.0),
        container=check.ContainerOwnership.for_cleanup(run_id),
    )
    labels = {
        argv[index + 1].split("=", 1)[0]: argv[index + 1].split("=", 1)[1]
        for index, token in enumerate(argv)
        if token == "--label"
    }
    assert argv[:3] == ["docker", "run", "--rm"]
    assert argv[argv.index("--network") + 1] == "none"
    mounts = [argv[index + 1] for index, token in enumerate(argv) if token == "--mount"]
    assert mounts == [
        f"type=volume,source={NAMED_VOLUME},target={check.PINNED_STAGING_ROOT},readonly=false"
    ]
    assert labels[check.CONTAINER_OWNER_LABEL] == check.CONTAINER_OWNER_VALUE
    assert labels[check.CONTAINER_RUN_LABEL] == run_id
    assert labels[check.CONTAINER_ROLE_LABEL] == check.CLEANUP_ROLE
    assert argv[argv.index("--name") + 1] == check.role_container_name(
        run_id, check.CLEANUP_ROLE
    )
    # Only the run UUID and the two fixed references enter the container as argv.
    assert run_id in argv and "--volume" not in argv and "volume" not in argv[:1]


def test_the_cleanup_container_never_addresses_a_removal_of_the_volume() -> None:
    """No cleanup argv is a ``docker volume rm``; only ``docker run`` and the script."""
    run_id = _parity_request().staging_run_id
    argv = check.handshake_cleanup_command(
        image="mkobi-api@sha256:" + "a" * 64,
        volume=NAMED_VOLUME,
        staging_root=check.PINNED_STAGING_ROOT,
        run_id=run_id,
        transport=check.RoleTransport(),
        container=check.ContainerOwnership.for_cleanup(run_id),
    )
    assert argv[1] == "run"
    assert "volume" not in argv[1:2]
    assert not any(token in ("rm", "volume", "prune") for token in argv[:3])


class CleanupExecutor:
    """Records cleanup-container argv and answers with a chosen stdout."""

    def __init__(self, stdout: str, *, returncode: int = 0) -> None:
        self.stdout = stdout
        self.returncode = returncode
        self.calls: list[list[str]] = []

    def __call__(
        self, parts: list[str], *, timeout_s: float, environment: object, cwd: Path
    ) -> check.SubprocessResult:
        self.calls.append(list(parts))
        return check.SubprocessResult(self.returncode, self.stdout, "", timed_out=False)


def test_the_real_named_volume_cleaner_mounts_only_the_volume_and_requires_absence() -> (
    None
):
    """The shipped cleaner proves absence, and a silent container is a failure."""
    run_id = _parity_request().staging_run_id
    transport = check.RoleTransport(
        network="none",
        cleanup_timeout_s=20.0,
        cleanup_image="mkobi-api@sha256:" + "a" * 64,
    )
    proof = CleanupExecutor(
        f'{check.CLEANUP_MARKER}{{"challenge": true, "response": true}}\n'
    )
    cleaner = check.NamedVolumeHandshakeCleaner(transport, execute=proof)

    assert (
        cleaner.remove_handshake(NAMED_VOLUME, run_id, "/app/data/tmp_uploads") is True
    )
    argv = proof.calls[0]
    assert argv[:3] == ["docker", "run", "--rm"]
    assert argv[argv.index("--network") + 1] == "none"
    assert argv[argv.index("--mount") + 1] == (
        "type=volume,source=mkobi-staging-076,target=/app/data/tmp_uploads,readonly=false"
    )
    assert run_id in argv
    assert "handshake/challenge" in argv and "handshake/response" in argv
    # The cleanup container never removes the volume.
    assert "volume" not in argv[1:2]

    # A container that exits cleanly but reports a surviving reference is not proof.
    survivor = CleanupExecutor(
        f'{check.CLEANUP_MARKER}{{"challenge": false, "response": true}}\n'
    )
    assert (
        check.NamedVolumeHandshakeCleaner(transport, execute=survivor).remove_handshake(
            NAMED_VOLUME, run_id, "/app/data/tmp_uploads"
        )
        is False
    )
    # A silent or crashed cleanup container is a failure too, never an assumption.
    silent = CleanupExecutor("")
    assert (
        check.NamedVolumeHandshakeCleaner(transport, execute=silent).remove_handshake(
            NAMED_VOLUME, run_id, "/app/data/tmp_uploads"
        )
        is False
    )
    crashed = CleanupExecutor(
        f'{check.CLEANUP_MARKER}{{"challenge": true, "response": true}}', returncode=1
    )
    assert (
        check.NamedVolumeHandshakeCleaner(transport, execute=crashed).remove_handshake(
            NAMED_VOLUME, run_id, "/app/data/tmp_uploads"
        )
        is False
    )
    # Without a named cleanup image the cleaner refuses rather than guessing one.
    no_image = CleanupExecutor("")
    assert (
        check.NamedVolumeHandshakeCleaner(
            check.RoleTransport(), execute=no_image
        ).remove_handshake(NAMED_VOLUME, run_id, "/app/data/tmp_uploads")
        is False
    )
    assert no_image.calls == []


class CleanupSettleSpy:
    """A lifecycle that records the containers it settles and answers per role."""

    def __init__(
        self, verdicts: dict[str, check.ContainerCleanup] | None = None
    ) -> None:
        self.settled: list[check.ContainerOwnership] = []
        self._verdicts = verdicts or {}

    def settle(
        self, containers: Sequence[check.ContainerOwnership]
    ) -> dict[str, check.ContainerCleanup]:
        self.settled.extend(containers)
        return {
            container.role: self._verdicts.get(
                container.role, check.ContainerCleanup.NOT_PRESENT
            )
            for container in containers
        }


def test_a_killed_cleanup_client_still_settles_its_owned_container() -> None:
    """The named-volume cleanup container is stopped and verified like a role one.

    Its ``docker run`` client times out (a killed client leaves the container
    running), so the cleaner must settle the container it proved it owns before
    reporting success. Without that, ``mkobi-role-probe-<uuid>-cleanup`` could
    outlive the run.
    """
    run_id = _parity_request().staging_run_id
    transport = check.RoleTransport(
        network="none",
        cleanup_timeout_s=20.0,
        cleanup_image="mkobi-api@sha256:" + "a" * 64,
    )
    # The client was killed mid-run, so no evidence line is trustworthy.
    killed = CleanupExecutor("", returncode=124)
    lifecycle = CleanupSettleSpy({check.CLEANUP_ROLE: check.ContainerCleanup.STOPPED})
    cleaner = check.NamedVolumeHandshakeCleaner(
        transport, execute=killed, lifecycle=lifecycle
    )

    assert (
        cleaner.remove_handshake(NAMED_VOLUME, run_id, "/app/data/tmp_uploads") is False
    )
    # The owned cleanup container was settled by name, not left running.
    assert [c.name for c in lifecycle.settled] == [
        check.role_container_name(run_id, check.CLEANUP_ROLE)
    ]
    assert [c.role for c in lifecycle.settled] == [check.CLEANUP_ROLE]


def test_an_unprovable_cleanup_container_surfaces_a_typed_failure() -> None:
    """A cleanup container that cannot be proved gone makes the cleanup fail.

    Even when the cleanup reported both references absent, a container the
    lifecycle cannot prove terminal is a typed refusal — never an assumed
    success.
    """
    run_id = _parity_request().staging_run_id
    transport = check.RoleTransport(
        network="none",
        cleanup_timeout_s=20.0,
        cleanup_image="mkobi-api@sha256:" + "a" * 64,
    )
    proof = CleanupExecutor(
        f'{check.CLEANUP_MARKER}{{"challenge": true, "response": true}}\n'
    )
    lifecycle = CleanupSettleSpy({check.CLEANUP_ROLE: check.ContainerCleanup.UNPROVED})
    cleaner = check.NamedVolumeHandshakeCleaner(
        transport, execute=proof, lifecycle=lifecycle
    )

    assert (
        cleaner.remove_handshake(NAMED_VOLUME, run_id, "/app/data/tmp_uploads") is False
    )
    assert [c.role for c in lifecycle.settled] == [check.CLEANUP_ROLE]


def test_an_unsettleable_cleanup_container_is_a_refusal_not_an_assumption() -> None:
    """A lifecycle that raises while settling the cleanup container is a failure."""

    class RaisingLifecycle:
        def settle(
            self, containers: Sequence[check.ContainerOwnership]
        ) -> dict[str, check.ContainerCleanup]:
            raise RuntimeError("the daemon is unreachable")

    run_id = _parity_request().staging_run_id
    transport = check.RoleTransport(
        network="none",
        cleanup_timeout_s=20.0,
        cleanup_image="mkobi-api@sha256:" + "a" * 64,
    )
    proof = CleanupExecutor(
        f'{check.CLEANUP_MARKER}{{"challenge": true, "response": true}}\n'
    )
    cleaner = check.NamedVolumeHandshakeCleaner(
        transport, execute=proof, lifecycle=RaisingLifecycle()
    )

    assert (
        cleaner.remove_handshake(NAMED_VOLUME, run_id, "/app/data/tmp_uploads") is False
    )


# --- The runnable offline bootstrap (task 086) --------------------------------
#
# The documented invocation must reach the typed wheelhouse preflight inside the
# pinned tools image, not die at import or at ``uv`` startup. These tests pin the
# command shape the doc prints and the dry run it exposes, and they prove the dry
# run refuses, accepts and reports exactly like the release preflight does:
# machine-readable, credential-free, and with no acquisition step.

# The derived `tools` image's immutable local content id (task 086 correction).
# The upstream python FROM digest can identify only the base: it carries no
# /app/.venv, so the interpreter below cannot exist in it.
BOOTSTRAP_IMAGE = "mkobi-tools@sha256:" + "b7" * 32
BOOTSTRAP_ENTRY = "/app/.venv/bin/python"
# Absolute on every platform: a POSIX literal such as ``/srv/mkobi`` is not
# absolute to Windows' ``Path``, and the builder refuses a relative path.
BOOTSTRAP_CHECKOUT = REPOSITORY_ROOT
BOOTSTRAP_WHEELHOUSE = REPOSITORY_ROOT / ".ai" / "tmp" / "wheelhouse"
BOOTSTRAP_EVIDENCE = REPOSITORY_ROOT / ".ai" / "tmp" / "evidence"
# The recorded identity the documented command pins on this host; a real-container
# ownership proof may run it, and is proved unbreakable by Docker's own data.
BOOTSTRAP_RECORDED_IMAGE = (
    "mkobi-tools@sha256:"
    "b73389d3cdaa2eccdbb0d088b924514f1c5c84b4468525a496648ec624c1be86"
)


def _mount_pairs(command: Sequence[str]) -> list[dict[str, str]]:
    """Every ``--mount`` triple of a command, as its parsed key/value pairs."""
    pairs: list[dict[str, str]] = []
    tokens = list(command)
    for index, token in enumerate(tokens):
        if token != "--mount":
            continue
        pairs.append(
            dict(
                part.split("=", 1)
                for part in tokens[index + 1].split(",")
                if "=" in part
            )
        )
    return pairs


def test_bootstrap_command_is_the_documented_offline_invocation(tmp_path: Path) -> None:
    """The argv the doc prints is exact, pinned and unreachable from the network.

    The checkout is a **distinct** host path from the in-container workdir. When
    the checkout is the repository root itself, a run inside the Linux container
    makes the two strings equal (``/opt/mkobi``), and the ``PYTHONPATH``
    assertion below would compare a value with itself; a separate path states the
    contract in both environments — the host path is never exported, and the
    container's import root is the mount target, which is not the source.
    """
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    assert str(checkout) != check.BOOTSTRAP_WORKDIR
    wheelhouse = BOOTSTRAP_WHEELHOUSE
    evidence = BOOTSTRAP_EVIDENCE
    command = check.bootstrap_command(
        image=BOOTSTRAP_IMAGE,
        checkout=checkout,
        wheelhouse=wheelhouse,
        evidence=evidence,
        artifact_id="mkobi-1.0.8-abc1234",
        uid=1000,
        gid=1000,
        dry_run=True,
    )
    argv = list(command)
    assert argv[:3] == ["docker", "run", "--rm"]
    assert argv.count("--network") == 1
    assert argv[argv.index("--network") + 1] == "none"
    assert argv[argv.index("--read-only") + 0] == "--read-only"
    assert BOOTSTRAP_IMAGE in argv
    # Explicit workdir and the derived image's interpreter as the entry.
    assert argv[argv.index("--workdir") + 1] == check.BOOTSTRAP_WORKDIR
    entry = argv.index("--entrypoint")
    assert (argv[entry], argv[entry + 1]) == ("--entrypoint", check.BOOTSTRAP_ENTRY)
    # ``--stop-timeout`` is shutdown grace, not a running deadline: the bounded
    # command must not present it as a timeout.
    assert "--stop-timeout" not in argv
    mounts = {entry["target"]: entry for entry in _mount_pairs(argv)}
    # The workdir is the *container* import root, and the source mount is the
    # caller's host checkout: they are separate namespaces, never one path.
    workdir = argv[argv.index("--workdir") + 1]
    assert workdir == check.BOOTSTRAP_WORKDIR
    assert workdir != str(checkout)
    source = mounts[check.BOOTSTRAP_WORKDIR]
    assert (source["type"], source["source"]) == (
        check.BOOTSTRAP_BIND_MOUNT,
        str(checkout),
    )
    assert "readonly" in source, "the source mount must be read-only"
    assert source["readonly"] == "true"
    house = mounts[check.BOOTSTRAP_WHEELHOUSE_TARGET]
    assert house["source"] == str(wheelhouse) and house["readonly"] == "true"
    writable = mounts[check.BOOTSTRAP_EVIDENCE_TARGET]
    assert (writable["source"], writable.get("readonly")) == (str(evidence), None)
    # The scratch mount is writable *and* executable, because Docker's default
    # ``noexec`` tmpfs refuses an interpreter a run stages there.
    scratch = argv[argv.index("--tmpfs") + 1]
    assert scratch == f"{check.BOOTSTRAP_TMPFS_DIR}:rw,exec"
    assert check.BOOTSTRAP_TMPFS_OPTIONS == "rw,exec"
    # Non-root, and the entry is the derived image's own interpreter.
    assert argv[argv.index("--user") + 1] == "1000:1000"
    assert argv[argv.index("--entrypoint") + 1] == check.BOOTSTRAP_ENTRY
    # The module is the entry: the runner names it, and the checkout is its path.
    assert check.BOOTSTRAP_RUNNER in argv
    assert (
        "tests.dashboard_packages.theiss_installed_release_check"
        in check.BOOTSTRAP_RUNNER
    )
    assert "--dry-run" in argv and "--json" in argv
    assert argv[argv.index("--artifact-id") + 1] == "mkobi-1.0.8-abc1234"
    # PYTHONPATH is the *in-container* mount target, never the host path: the host
    # path does not exist inside the container (the import would then only work
    # because the workdir happens to be the import root).
    env = {argv[i + 1] for i, token in enumerate(argv) if token == "--env"}
    assert f"PYTHONPATH={check.BOOTSTRAP_WORKDIR}" in env
    assert f"PYTHONPATH={checkout}" not in env
    # The deadline is finite and lives on the wrapper statement, not on the argv.
    owned_name = argv[argv.index("--name") + 1]
    shell = check.bootstrap_shell_command(command, timeout_s=900.0)
    assert shell.startswith(f"name={check.shell_quote(owned_name)}\n")
    assert f"--kill-after={check.BOOTSTRAP_KILL_AFTER_S}s 900 " in shell
    assert "--signal=TERM" in shell
    # No credential is ever placed on the command line.
    assert not any("PASSWORD" in token for token in argv)


def test_bootstrap_command_runs_the_full_check_without_dry_run() -> None:
    command = check.bootstrap_command(
        image=BOOTSTRAP_IMAGE,
        checkout=BOOTSTRAP_CHECKOUT,
        wheelhouse=BOOTSTRAP_WHEELHOUSE,
        evidence=BOOTSTRAP_EVIDENCE,
        artifact_id="mkobi-1.0.8-abc1234",
        uid=1000,
        gid=1000,
    )
    assert "--dry-run" not in command
    assert "--json" in command


def test_bootstrap_command_refuses_a_mutable_or_unusable_image() -> None:
    """The documented image identity must be a whole digest, never a tag."""
    for image in ("python:3.12-bookworm", "", "python@sha256:" + "a" * 63):
        with pytest.raises(check.ReleaseCheckError, match="image"):
            check.bootstrap_command(
                image=image,
                checkout=BOOTSTRAP_CHECKOUT,
                wheelhouse=BOOTSTRAP_WHEELHOUSE,
                evidence=BOOTSTRAP_EVIDENCE,
                artifact_id="mkobi-1.0.8-abc1234",
                uid=1000,
                gid=1000,
                dry_run=True,
            )


def test_bootstrap_command_refuses_a_non_positive_timeout() -> None:
    with pytest.raises(check.ReleaseCheckError, match="timeout"):
        check.bootstrap_command(
            image=BOOTSTRAP_IMAGE,
            checkout=BOOTSTRAP_CHECKOUT,
            wheelhouse=BOOTSTRAP_WHEELHOUSE,
            evidence=BOOTSTRAP_EVIDENCE,
            artifact_id="mkobi-1.0.8-abc1234",
            uid=1000,
            gid=1000,
            dry_run=True,
            timeout_s=0.0,
        )


def test_bootstrap_command_is_a_bounded_docker_run_with_a_running_deadline() -> None:
    """The outer bound is a running-container deadline, not shutdown grace.

    ``docker run --stop-timeout`` is the grace a *shutdown* may take; it does not
    stop a running container at all, so a command that names it and nothing else
    is unbounded. The bootstrap statement therefore wraps ``docker run --rm
    --name <owned>`` in a bounded ``docker`` command (``--timeout``), and the
    argv proves it. The owned name carries the invocation token (095), and the
    statement's tail settles only that container (see the ownership tests).
    """
    name = check.bootstrap_container_name("mkobi-1.0.8-abc1234", invocation="abcdef01")
    command = check.bootstrap_command(
        image=BOOTSTRAP_IMAGE,
        checkout=BOOTSTRAP_CHECKOUT,
        wheelhouse=BOOTSTRAP_WHEELHOUSE,
        evidence=BOOTSTRAP_EVIDENCE,
        artifact_id="mkobi-1.0.8-abc1234",
        uid=1000,
        gid=1000,
        dry_run=True,
        name=name,
        timeout_s=45.0,
    )
    argv = list(command)
    assert argv[:3] == ["docker", "run", "--rm"]
    assert argv[argv.index("--name") + 1] == name
    # The bound lives on the statement, not on the container argv: it is the
    # shell's wall deadline, with a forced kill and an owned container name.
    shell = check.bootstrap_shell_command(command, timeout_s=45.0)
    assert shell.startswith(
        f"name={check.shell_quote(name)}\n"
        "timeout --foreground --signal=TERM --kill-after=30s 45 "
    )
    # The bound alone cannot remove the container (the client's --rm dies with
    # it), so the statement settles the owned name and keeps the bound's code —
    # unless the settle cannot prove the removal, which is a failure (095).
    assert "rc=$?" in shell
    assert 'rm -f "$name"' in shell
    assert 'exit "$rc"' in shell
    assert shell.rstrip().endswith('exit "$settle"')
    # No grace-period token is mistaken for a deadline.
    assert "--stop-timeout" not in shell


def test_bootstrap_command_refuses_a_tag_or_a_run_without_a_bound() -> None:
    """The recorded identity may never be the mutable tag, and a bound is required."""
    with pytest.raises(check.ReleaseCheckError, match="image"):
        check.bootstrap_command(
            image="mkobi-tools:latest",
            checkout=BOOTSTRAP_CHECKOUT,
            wheelhouse=BOOTSTRAP_WHEELHOUSE,
            evidence=BOOTSTRAP_EVIDENCE,
            artifact_id="mkobi-1.0.8-abc1234",
            uid=1000,
            gid=1000,
            dry_run=True,
        )
    with pytest.raises(check.ReleaseCheckError, match="workdir"):
        check.bootstrap_command(
            image=BOOTSTRAP_IMAGE,
            checkout=BOOTSTRAP_CHECKOUT,
            wheelhouse=BOOTSTRAP_WHEELHOUSE,
            evidence=BOOTSTRAP_EVIDENCE,
            artifact_id="mkobi-1.0.8-abc1234",
            uid=1000,
            gid=1000,
            dry_run=True,
            workdir="/opt/not-the-checkout",
        )
    with pytest.raises(check.ReleaseCheckError, match="timeout"):
        check.bootstrap_shell_command(
            ["docker", "run", "--rm"],
            timeout_s=0.0,
        )


class _ShellStream(io.StringIO):
    """A stream whose ``fileno`` is a real descriptor, as a shell needs."""

    def fileno(self) -> int:
        return os.open(os.devnull, os.O_WRONLY)


_POSIX_DOCUMENTED_SHELL = pytest.mark.skipif(
    os.name != "posix",
    reason="the documented bounded statement is a GNU timeout in bash; Windows has no coreutils",
)


def _owned_shell(body: list[str], name: str, *, bound: bool) -> list[str]:
    """A statement over an arbitrary command that carries one invocation's ownership.

    The builder always writes a name and both labels; these shell-level tests
    exercise the bound and the exit code of a statement, not ``docker run``, so
    they state the ownership the builder would and keep the rest of the command
    under test. ``bound=True`` wraps the command in GNU ``timeout`` so the deadline
    is exercised; ``False`` leaves it bare so only the command's own code is read.
    """
    owned = f"{name}{check.BOOTSTRAP_OWNER_SEPARATOR}0000c0de"
    ownership = [
        "--name",
        owned,
        "--label",
        f"{check.BOOTSTRAP_OWNER_LABEL}={check.BOOTSTRAP_OWNER_VALUE}",
        "--label",
        f"{check.BOOTSTRAP_INVOCATION_LABEL}=0000c0de",
    ]
    if not bound:
        return [*body, *ownership]
    bound_arguments = [
        *check.BOOTSTRAP_BOUND_ARGUMENTS,
        f"--kill-after={check.BOOTSTRAP_KILL_AFTER_S}s",
        "1",
        *body,
    ]
    return [check.BOOTSTRAP_BOUND_PROGRAM, *bound_arguments, *ownership]


@_POSIX_DOCUMENTED_SHELL
def test_bootstrap_shell_run_returns_a_typed_timeout_verdict() -> None:
    """A run the shell bound cuts short is reported as a timeout, never as output.

    The statement is run for real, against a bounded command that sleeps. A
    ``--stop-timeout`` argv would print the completion and never report a
    timeout; the bounded statement returns :data:`BootstrapTimeout.TIMEOUT`.
    """
    observed = check.run_bootstrap_shell(
        _owned_shell(
            ["sh", "-c", "exec sleep 30"],
            "mkobi-release-bootstrap-shell-sleep",
            bound=True,
        ),
        timeout_s=0.5,
        stream=_ShellStream(),
    )
    assert observed.timeout is check.BootstrapTimeout.TIMEOUT
    assert observed.exit_code == check.BOOTSTRAP_TIMEOUT_EXIT


@_POSIX_DOCUMENTED_SHELL
def test_bootstrap_shell_run_returns_the_command_exit_code() -> None:
    observed = check.run_bootstrap_shell(
        _owned_shell(
            ["sh", "-c", "exit 2"],
            "mkobi-release-bootstrap-shell-exit",
            bound=False,
        ),
        timeout_s=30.0,
        stream=_ShellStream(),
    )
    assert observed.timeout is check.BootstrapTimeout.COMPLETED
    assert observed.exit_code == 2


# --- Offline bootstrap container ownership (task 095) -------------------------
#
# The bounded statement is the operator's, so its settle is shell code. Three
# contracts must hold whatever the daemon did:
#
#   1. it settles **only** the container this invocation created — never a
#      name-colliding or parallel-run container (AC1, AC2);
#   2. a removal that fails, or an absence it cannot prove, is never reported as
#      success (AC2); and
#   3. each invocation has its own identity, so the name it settles cannot be
#      another run's, while the real GNU ``timeout`` deadline from 086 still
#      bounds the run (AC2).
#
# The settle's decision is a pure function of the argv and of what the daemon
# answers, so it is exercised through the builder's own client seam with a
# scripted daemon that answers by *reading* the argv the statement emits (the
# ownership filter included). The genuine name conflict on a live daemon is proved
# separately, below.


@dataclass
class _DaemonContainer:
    """One container the scripted daemon holds, with the labels it reports."""

    labels: dict[str, str]
    status: str = "running"


class FakeDocker:
    """A daemon the settlement drives, answering from the argv it is given.

    State lives in :attr:`containers`, and every call is recorded in
    :attr:`calls`, so a test asserts **what was removed**, not merely that the
    statement ended. A container placed there before the statement starts is not
    this invocation's: ``docker run`` refuses its name and leaves it untouched,
    exactly as Docker does on a conflict. A container this invocation's ``docker
    run`` starts is recorded in :attr:`created`.

    ``fail_removal`` makes ``docker rm`` answer with a real daemon refusal that is
    **not** an absent container; ``unreachable`` makes every ``docker`` call fail
    with a connectivity error, so absence cannot be proved.
    """

    def __init__(
        self,
        *,
        containers: Mapping[str, _DaemonContainer] | None = None,
        fail_removal: bool = False,
        unreachable: bool = False,
    ) -> None:
        self.containers: dict[str, _DaemonContainer] = dict(containers or {})
        self.fail_removal = fail_removal
        self.unreachable = unreachable
        self.created: list[str] = []
        self.removed: list[str] = []
        self.calls: list[list[str]] = []

    def execute(
        self, parts: str | Sequence[str], **_kwargs: object
    ) -> check.SubprocessResult:
        """The client seam: answer one ``docker`` argv.

        A statement argv begins with its program; ``run`` is what the daemon sees,
        so that token denotes the CLI and never a command.
        """
        argv = [parts] if isinstance(parts, str) else [str(part) for part in parts]
        self.calls.append(argv)
        rest = argv[1:] if argv and argv[0] == "docker" else argv
        if self.unreachable:
            return check.SubprocessResult(
                returncode=1,
                stdout="",
                stderr="Cannot connect to the Docker daemon",
                timed_out=False,
            )
        command = rest[0] if rest else ""
        rest = rest[1:]
        if command == "run":
            return self._run(rest)
        if command == "inspect":
            return self._inspect(rest)
        if command == "rm":
            return self._rm(rest)
        return check.SubprocessResult(
            returncode=1,
            stdout="",
            stderr=f"unknown command {command}",
            timed_out=False,
        )

    def _run(self, rest: list[str]) -> check.SubprocessResult:
        name = rest[rest.index("--name") + 1] if "--name" in rest else ""
        if name in self.containers:
            return check.SubprocessResult(
                returncode=125,
                stdout="",
                stderr=f'Conflict. The container name "/{name}" is already in use',
                timed_out=False,
            )
        self.containers[name] = _DaemonContainer(labels=self._labels(rest))
        self.created.append(name)
        return check.SubprocessResult(
            returncode=0, stdout="", stderr="", timed_out=False
        )

    @staticmethod
    def _labels(rest: list[str]) -> dict[str, str]:
        labels: dict[str, str] = {}
        for index, token in enumerate(rest):
            if token == "--label" and index + 1 < len(rest):
                key, _, value = rest[index + 1].partition("=")
                labels[key] = value
        return labels

    def _inspect(self, rest: list[str]) -> check.SubprocessResult:
        name = rest[-1]
        container = self.containers.get(name)
        if container is None:
            return check.SubprocessResult(
                returncode=1,
                stdout="",
                stderr=f"Error: No such object: {name}",
                timed_out=False,
            )
        template = rest[rest.index("--format") + 1] if "--format" in rest else ""
        return check.SubprocessResult(
            returncode=0,
            stdout=_print_template(template, container.labels),
            stderr="",
            timed_out=False,
        )

    def _rm(self, rest: list[str]) -> check.SubprocessResult:
        name = rest[-1] if rest else ""
        if self.fail_removal or not name:
            return check.SubprocessResult(
                returncode=1,
                stdout="",
                stderr="container name cannot be empty",
                timed_out=False,
            )
        if name not in self.containers:
            return check.SubprocessResult(
                returncode=0, stdout="", stderr="", timed_out=False
            )
        del self.containers[name]
        self.removed.append(name)
        return check.SubprocessResult(
            returncode=0, stdout="", stderr="", timed_out=False
        )


def _print_template(template: str, labels: Mapping[str, str]) -> str:
    """Render the ownership templates the settle uses, as ``docker inspect`` does."""
    keys = re.findall(r'index \.Config\.Labels "([^"]+)"', template)
    if not keys:
        return ""
    values = "|".join(labels.get(key, "") for key in keys)
    return f"[{values}]" if template.startswith("[") else values


def _bootstrap_argv(
    *, name: str = "", artifact_id: str = "mkobi-1.0.8-abc1234"
) -> list[str]:
    """The full offline preflight argv, with the invocation's own name."""
    argv: list[str] = check.bootstrap_command(
        image=BOOTSTRAP_IMAGE,
        checkout=BOOTSTRAP_CHECKOUT,
        wheelhouse=BOOTSTRAP_WHEELHOUSE,
        evidence=BOOTSTRAP_EVIDENCE,
        artifact_id=artifact_id,
        uid=1000,
        gid=1000,
        dry_run=True,
        name=name or check.bootstrap_container_name(artifact_id),
    )
    return argv


def _settle_statement(
    argv: Sequence[str], daemon: FakeDocker
) -> check.BootstrapCleanup:
    """Run ``argv``'s real ``docker run`` through ``daemon``, then settle it.

    This is the whole statement minus the shell: the same argv the operator's
    statement carries, run by the daemon, then the builder's own settlement. A
    test therefore checks what the statement did to the daemon's state.
    """
    daemon.execute(argv)
    return check.settle_bootstrap(argv, daemon)


def _artifact_of(name: str) -> str:
    """The artifact part of a documented bootstrap container name."""
    prefix = check.BOOTSTRAP_CONTAINER_PREFIX
    body = name[len(prefix) :] if name.startswith(prefix) else name
    return body.split(check.BOOTSTRAP_OWNER_SEPARATOR, 1)[0]


def _token_part(name: str) -> str:
    """The invocation token of a documented bootstrap container name."""
    return name.split(check.BOOTSTRAP_OWNER_SEPARATOR, 1)[1]


def test_a_name_conflict_leaves_the_pre_existing_container_untouched() -> None:
    """AC1: a name Docker refuses is never removed by this invocation's settle.

    ``docker run`` is refused because another container already holds the name, so
    this invocation creates nothing. The settle must prove ownership by label
    before it removes anything: the holder carries none of this invocation's
    labels, so it is left alone and the run does not pass.
    """
    name = "mkobi-release-bootstrap-conflict.inv-abcdef12"
    daemon = FakeDocker(
        containers={name: _DaemonContainer(labels={"owner": "someone-else"})}
    )

    cleanup = _settle_statement(_bootstrap_argv(name=name), daemon)

    assert daemon.created == [], "a refused name creates no container"
    assert name in daemon.containers, "the pre-existing container must be untouched"
    assert daemon.containers[name].labels == {"owner": "someone-else"}
    assert daemon.removed == [], daemon.removed
    assert cleanup is check.BootstrapCleanup.NOT_OWNED
    assert (
        cleanup not in check.BOOTSTRAP_SETTLED_CLEANUPS
        or cleanup is check.BootstrapCleanup.NOT_OWNED
    )


def test_a_failed_removal_is_a_failing_result_not_the_bound() -> None:
    """AC2: an owned container the daemon refuses to remove is a failure.

    The check itself succeeded; only the removal fails. The settlement must name
    that failure and must not let the run pass, because the container's absence is
    the one thing the run was there to prove.
    """
    name = "mkobi-release-bootstrap-own.inv-12345678"
    daemon = FakeDocker(fail_removal=True)

    cleanup = _settle_statement(_bootstrap_argv(name=name), daemon)

    assert daemon.created == [name], "the run's own container was created"
    assert name in daemon.containers, "a failed removal leaves the container"
    assert cleanup is check.BootstrapCleanup.UNPROVED
    assert (
        check.BootstrapRun(0, check.BootstrapTimeout.COMPLETED, cleanup=cleanup).ok
        is False
    )


def test_an_absence_that_cannot_be_proved_is_a_failing_result() -> None:
    """AC2: a daemon that cannot be asked is never an assumed absence, or a pass."""
    daemon = FakeDocker(unreachable=True)

    cleanup = _settle_statement(
        _bootstrap_argv(name="mkobi-release-bootstrap-unproved.inv-abcdef01"), daemon
    )

    assert cleanup is check.BootstrapCleanup.UNPROVED
    assert (
        check.BootstrapRun(0, check.BootstrapTimeout.COMPLETED, cleanup=cleanup).ok
        is False
    )


def test_parallel_invocations_cannot_settle_each_other() -> None:
    """AC2: two invocations of one artifact own two containers, each removes one.

    The names are generated independently, so their artifact part agrees and their
    tokens differ; and each run removes exactly the container its own ``docker run``
    created. A single shared name would let one run's settle remove the other's.
    """
    daemon = FakeDocker()
    first = check.bootstrap_container_name("mkobi-1.0.8-abc1234")
    second = check.bootstrap_container_name("mkobi-1.0.8-abc1234")
    assert first != second, "each invocation needs its own name"
    assert _artifact_of(first) == _artifact_of(second) == "mkobi-1.0.8-abc1234"
    assert _token_part(first) != _token_part(second)

    one = _settle_statement(_bootstrap_argv(name=first), daemon)
    other = _settle_statement(_bootstrap_argv(name=second), daemon)

    assert one is check.BootstrapCleanup.REMOVED
    assert other is check.BootstrapCleanup.REMOVED
    assert daemon.created == [first, second]
    assert daemon.removed == [first, second], "each run removes only its own container"
    assert daemon.containers == {}


def test_a_timed_out_run_settles_only_its_own_container() -> None:
    """AC2: the deadline still fires, and the settle reaches only this invocation.

    Two invocations of one artifact are live at one deadline, and the daemon
    settles both against the same client: each one removes its own container, and
    the deadline's code is still the one 086 recognises.
    """
    daemon = FakeDocker()
    mine = check.bootstrap_container_name("mkobi-1.0.8-abc1234")
    other = check.bootstrap_container_name("mkobi-1.0.8-abc1234")
    daemon.execute(_bootstrap_argv(name=mine))
    daemon.execute(_bootstrap_argv(name=other))

    myself = check.BootstrapRun(
        exit_code=check.BOOTSTRAP_TIMEOUT_EXIT,
        timeout=check.BootstrapTimeout.TIMEOUT,
        cleanup=check.settle_bootstrap(_bootstrap_argv(name=mine), daemon),
    )

    assert myself.timeout is check.BootstrapTimeout.TIMEOUT
    assert myself.exit_code == check.BOOTSTRAP_TIMEOUT_EXIT
    assert daemon.removed == [mine], "only this invocation's container is settled"
    assert list(daemon.containers) == [other], "the parallel run's container survives"


def test_the_ownership_token_is_bounded_and_documented() -> None:
    """The name is deterministic per invocation, bounded, and findable by artifact.

    An operator must be able to see whose run a leftover container is; the name
    must also stay inside Docker's 128-character container-name limit whatever the
    artifact id length.
    """
    long_artifact = "mkobi-1.0.8-" + "x" * 200
    name = check.bootstrap_container_name(long_artifact)
    assert name.startswith(check.BOOTSTRAP_CONTAINER_PREFIX)
    assert len(name) <= check.BOOTSTRAP_CONTAINER_NAME_MAX
    assert name.count(check.BOOTSTRAP_OWNER_SEPARATOR) == 1
    assert check.BOOTSTRAP_OWNER_SEPARATOR == ".inv-"
    assert re.fullmatch(r"[0-9a-f]{8}", _token_part(name))
    # A caller may pin the invocation: the same token yields the same name.
    pinned = check.bootstrap_container_name(
        "mkobi-1.0.8-abc1234", invocation="c0ffee01"
    )
    assert pinned.endswith(".inv-c0ffee01")
    assert pinned == check.bootstrap_container_name(
        "mkobi-1.0.8-abc1234", invocation="c0ffee01"
    )
    # Only a token can be pinned; a free-text pin would be a caller's name.
    with pytest.raises(check.ReleaseCheckError, match="invocation token"):
        check.bootstrap_container_name("mkobi-1.0.8-abc1234", invocation="not a token")


def test_the_statement_proves_ownership_before_it_removes() -> None:
    """AC1/AC2: the statement's tail is an ownership check, not a bare ``rm``.

    The documented statement is shell, so its contract is read from the builder's
    rendering: before removing, it inspects the name under **this invocation's**
    label filter; a failed removal or an unreadable answer fails the statement
    instead of preserving the bound's code; and the 086 bound is untouched.
    """
    argv = _bootstrap_argv(name="mkobi-release-bootstrap-own.inv-abcdef12")
    statement = check.bootstrap_shell_command(argv, timeout_s=30.0)

    assert "--label" in argv and check.BOOTSTRAP_OWNER_LABEL in " ".join(argv)
    assert "inspect" in statement
    assert check.BOOTSTRAP_OWNER_LABEL in statement
    assert check.BOOTSTRAP_INVOCATION_LABEL in statement
    assert statement.index("inspect") < statement.index("rm -f"), "prove, then remove"
    assert "|| true" not in statement, "a failed settle must not be suppressed"
    assert statement.rstrip().endswith('exit "$settle"')
    assert 'exit "$rc"' in statement
    assert statement.startswith(
        "name='mkobi-release-bootstrap-own.inv-abcdef12'\n"
        "timeout --foreground --signal=TERM --kill-after=30s 30 "
    )
    assert check.BOOTSTRAP_SETTLE_MARKER in statement


def test_bootstrap_identity_accepts_only_the_derived_images_immutable_forms() -> None:
    """The identity is a full ``name@sha256:<64 hex>`` or the local content id."""
    for image in (
        "mkobi-tools@sha256:" + "b" * 64,
        "mkobi-tools:latest@sha256:" + "b" * 64,
        "sha256:" + "b" * 64,
    ):
        assert check.is_recorded_image_identity(image) is True
    for image in (
        "mkobi-tools:latest",
        "sha256:" + "b" * 63,
        "",
    ):
        assert check.is_recorded_image_identity(image) is False


def test_bootstrap_deadline_recognises_both_kill_codes() -> None:
    """A TERM deadline (124) and a forced kill (137) both mean "deadline fired"."""
    assert check.BOOTSTRAP_TIMEOUT_EXIT in check.BOOTSTRAP_DEADLINE_EXITS
    assert check.BOOTSTRAP_KILLED_EXIT in check.BOOTSTRAP_DEADLINE_EXITS
    assert check.BOOTSTRAP_KILLED_EXIT == 128 + 9


def _dry_run_environment(wheelhouse: Path, **overrides: str) -> dict[str, str]:
    environment = {
        check.RELEASE_WHEELHOUSE_ENV: str(wheelhouse),
        check.RELEASE_ARTIFACT_ID_ENV: "mkobi-1.0.8-dryrun",
    }
    environment.update(overrides)
    return environment


def _dry_run_print(
    tmp_path: Path, wheelhouse: Path, lock: Path, **overrides: str
) -> tuple[int, dict[str, object], str]:
    """Run the dry run in-process and parse the one JSON document it prints."""
    stream = io.StringIO()
    verdict = check.run_dry_run(
        repository_root=REPOSITORY_ROOT,
        stream=stream,
        environment=_dry_run_environment(wheelhouse, **overrides),
        lock_file=lock,
    )
    return verdict, json.loads(stream.getvalue()), stream.getvalue()


def test_dry_run_reports_a_missing_wheelhouse_as_a_typed_refusal(
    tmp_path: Path,
) -> None:
    lock = _write_lock(tmp_path / "uv.lock", _locked_member("alpha_dependency"))
    verdict, document, _ = _dry_run_print(tmp_path, tmp_path / "absent", lock)
    assert verdict == 2
    assert document["schema_version"] == check.DRY_RUN_SCHEMA_VERSION
    assert document["verdict"] == "refused"
    assert document["passing"] is False
    assert document["identity"] is None
    assert document["stage"] == "wheelhouse"
    assert document["ok"] is False
    assert document["codes"] == [check.DryRunPreflight.WHEELHOUSE_ABSENT.value]
    assert document["artifact_id"] == "mkobi-1.0.8-dryrun"


def test_dry_run_names_every_missing_wheel_it_refuses(tmp_path: Path) -> None:
    lock = _write_lock(
        tmp_path / "uv.lock",
        _locked_member("beta_dependency", version="2.0"),
        _locked_member("alpha_dependency", version="1.0"),
    )
    # A *matching* wheel, so the only gap the preflight can report is the absent
    # one: a stub byte would be reported as a digest mismatch instead.
    wheelhouse = _write_matching_wheelhouse(tmp_path / "wheelhouse")
    verdict, document, _ = _dry_run_print(tmp_path, wheelhouse, lock)
    assert verdict == 2
    assert document["codes"] == [check.DryRunPreflight.WHEELS_MISSING.value]
    assert document["missing_wheels"] == ["beta_dependency-2.0-py3-none-any.whl"]
    assert document["mismatched_wheels"] == []
    assert document["artifact_id"] == "mkobi-1.0.8-dryrun"


def test_dry_run_refuses_a_tampered_wheel_and_names_the_artifact(
    tmp_path: Path,
) -> None:
    lock = _write_lock(tmp_path / "uv.lock", _locked_member("alpha_dependency"))
    wheelhouse = _write_matching_wheelhouse(tmp_path / "wheelhouse")
    (wheelhouse / "alpha_dependency-1.0-py3-none-any.whl").write_bytes(
        b"not-the-locked-wheel"
    )
    verdict, document, text = _dry_run_print(tmp_path, wheelhouse, lock)
    assert verdict == 2
    assert document["verdict"] == "refused"
    assert document["passing"] is False
    assert document["codes"] == [check.DryRunPreflight.WHEELS_MISMATCHED.value]
    # The artifact is named by file name only: no local path enters the document.
    assert document["mismatched_wheels"] == ["alpha_dependency-1.0-py3-none-any.whl"]
    assert str(tmp_path) not in text


def test_dry_run_accepts_a_complete_matching_wheelhouse(tmp_path: Path) -> None:
    lock = _write_lock(tmp_path / "uv.lock", _locked_member("alpha_dependency"))
    wheelhouse = _write_matching_wheelhouse(tmp_path / "wheelhouse")
    verdict, document, text = _dry_run_print(tmp_path, wheelhouse, lock)
    assert verdict == 0
    assert document["verdict"] == "ok"
    assert document["ok"] is True
    assert document["passing"] is False
    assert document["codes"] == []
    assert document["missing_wheels"] == [] and document["mismatched_wheels"] == []
    assert document["locked_wheels"] == 1
    assert document["wheelhouse"] == check.RELEASE_WHEELHOUSE_MARKER
    assert document["sanitized"] is True
    assert document["build"] == "not_attempted"
    assert str(tmp_path) not in text


def test_dry_run_refuses_without_a_wheelhouse_variable(tmp_path: Path) -> None:
    stream = io.StringIO()
    verdict = check.run_dry_run(
        repository_root=REPOSITORY_ROOT,
        stream=stream,
        environment={},
        lock_file=_write_lock(tmp_path / "uv.lock", _locked_member("alpha_dependency")),
    )
    document = json.loads(stream.getvalue())
    assert verdict == 2
    assert document["codes"] == [check.DryRunPreflight.WHEELHOUSE_UNSET.value]


def test_dry_run_never_echoes_a_credential(tmp_path: Path) -> None:
    """An inherited secret is neither read into nor echoed from the evidence."""
    wheelhouse = _write_matching_wheelhouse(tmp_path / "wheelhouse")
    lock = _write_lock(tmp_path / "uv.lock", _locked_member("alpha_dependency"))
    stream = io.StringIO()
    verdict = check.run_dry_run(
        repository_root=REPOSITORY_ROOT,
        stream=stream,
        environment=_dry_run_environment(
            wheelhouse,
            DATABASE__PASSWORD=REPORT_SECRET_MARKER,
            MKOBI_APP_PASSWORD=REPORT_SECRET_MARKER,
        ),
        lock_file=lock,
    )
    assert verdict == 0
    assert REPORT_SECRET_MARKER not in stream.getvalue()


def _acquiring_runner(*_args: object, **_kwargs: object) -> check.SubprocessResult:
    raise AssertionError("the dry run must not run any command")


def test_dry_run_performs_no_acquisition_and_no_command(tmp_path: Path) -> None:
    """The dry run is a preflight: no build, no install, no subprocess at all."""
    wheelhouse = _write_matching_wheelhouse(tmp_path / "wheelhouse")
    lock = _write_lock(tmp_path / "uv.lock", _locked_member("alpha_dependency"))
    stream = io.StringIO()
    verdict = check.run_dry_run(
        repository_root=REPOSITORY_ROOT,
        stream=stream,
        environment=_dry_run_environment(wheelhouse),
        lock_file=lock,
        runner=_acquiring_runner,
    )
    document = json.loads(stream.getvalue())
    assert verdict == 0
    assert document["build"] == "not_attempted"
    assert document["network"] == "none"
    assert not (tmp_path / "candidate").exists()


def test_dispatcher_options_distinguish_dry_run_and_full_check() -> None:
    dry = check.dispatcher_options([
        "--dry-run",
        "--json",
        "--artifact-id",
        "mkobi-1.0.8-abc1234",
    ])
    assert dry.dry_run is True
    assert dry.json_output is True
    assert dry.artifact_id == "mkobi-1.0.8-abc1234"
    assert dry.command == check.ReleaseCommand.DRY_RUN
    full = check.dispatcher_options(["--json"])
    assert full.dry_run is False
    assert full.json_output is True
    assert full.artifact_id == ""
    assert full.command == check.ReleaseCommand.FULL_CHECK
    plan = check.dispatcher_options(["--wheelhouse-plan"])
    assert plan.command == check.ReleaseCommand.WHEELHOUSE_PLAN
    assert plan.dry_run is False
    with pytest.raises(check.ReleaseCheckError, match="mutually exclusive"):
        check.dispatcher_options(["--dry-run", "--wheelhouse-plan"])


def _documented_bootstrap_statement(
    section: str,
    *,
    checkout: Path,
    wheelhouse: Path,
    evidence: Path,
    artifact_id: str,
    uid: int,
    gid: int,
    dry_run: bool,
) -> str:
    """Parse the documented bootstrap block into the builder's statement form.

    The doc is a shell script with variables and a ``timeout`` prefix; the builder
    emits one argv wrapped by
    :func:`theiss_installed_release_check.bootstrap_shell_command`. This converts
    the documented block to that form using the exact values the doc cannot know
    (see the caller), so the two can be compared token for token.

    The return value is the documented statement with every token single-quoted, so
    it is directly comparable to :func:`bootstrap_shell_command`; the caller splits
    it back into argv and tail for a structural comparison.
    """
    block = _bootstrap_block(section, dry_run=dry_run)
    # The doc groups its variables (WHEELHOUSE, ARTIFACT_ID, IMAGE, BOOT_NAME, …)
    # in the step-1 block, separate from the step-3/step-4 statement that uses
    # them. Collect assignments from every bash block up to and including the
    # selected one, so ``$VAR`` references resolve the way the operator's shell
    # would resolve them.
    variables = _section_variables(section, stop_at=block)
    source, _ = _shell_variables(block)
    tokens = shlex.split(_join_continuations(source), posix=True)
    tokens = _drop_redirect(tokens)
    bindings = _documented_bindings(
        variables,
        checkout=checkout,
        wheelhouse=wheelhouse,
        evidence=evidence,
        artifact_id=artifact_id,
        uid=uid,
        gid=gid,
    )
    resolved = [_resolve_token(token, bindings) for token in tokens]
    # The doc spells environment entries with Docker's ``-e K=V``; the builder
    # emits ``--env K=V``. The two are the same Docker flag, so they are compared
    # as such. Mounts are deliberately NOT normalised: the doc must use the
    # builder's ``--mount`` form, so a ``-v`` reintroduced there fails instead of
    # being quietly accepted as an equivalent spelling.
    normalised: list[str] = []
    index = 0
    while index < len(resolved):
        token = resolved[index]
        if token == "-e" and index + 1 < len(resolved):
            normalised.extend(("--env", resolved[index + 1]))
            index += 2
            continue
        normalised.append(token)
        index += 1
    return " ".join(check.shell_quote(token) for token in normalised)


def _bootstrap_block(section: str, *, dry_run: bool) -> str:
    """The one documented ``bash`` block that runs the builder's ``docker run``.

    Membership in the contract is the **transport the builder emits**: a block
    belongs to this test only if it launches ``docker run`` on the module, not
    merely if it names the module. That excludes the in-image shortcuts the doc
    also shows (``python -m tests.dashboard_packages.…``, the pytest ``-m
    release`` line), which are not ``bootstrap_command`` output and so cannot be
    compared with it.

    Among those blocks, ``--dry-run`` selects the preflight and its absence the
    full check. The selection is asserted to be exactly one block per form, so a
    second ``docker run`` invocation added to the doc fails loudly instead of
    being silently ignored, and a removed one fails too.
    """
    candidates: list[str] = []
    for block in _fenced_blocks(section, "bash"):
        runs_module = "tests.dashboard_packages.theiss_installed_release_check" in block
        runs_docker = "docker run" in block
        if not (runs_module and runs_docker):
            continue
        if ("--dry-run" in block) == dry_run:
            candidates.append(block)
    assert len(candidates) == 1, (
        f"expected one bootstrap block, found {len(candidates)}"
    )
    return candidates[0]


def _join_continuations(source: str) -> str:
    """Fold ``\\``-newline continuations and blank/comment lines into one chain."""
    lines: list[str] = []
    pending = ""
    for raw in source.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if pending:
            line = f"{pending} {stripped}" if stripped else pending
            pending = ""
        elif not stripped or stripped.startswith("#"):
            continue
        if line.endswith("\\"):
            pending = line[:-1].rstrip()
            continue
        lines.append(line)
    if pending:
        lines.append(pending)
    return "\n".join(lines)


_ASSIGNMENT = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=")


def _section_variables(section: str, *, stop_at: str) -> dict[str, str]:
    """Every simple ``NAME=value`` assignment in the bash blocks before ``stop_at``.

    Later assignments win, as they would in a shell script, so a block that
    redefines a variable is honoured. Only literal assignments are read; an
    operator-computed ``NAME=$(...)`` is recorded as empty and is bound by the
    caller instead of being evaluated.
    """
    variables: dict[str, str] = {}
    for block in _fenced_blocks(section, "bash"):
        _, found = _shell_variables(block)
        variables.update(found)
        if block == stop_at:
            break
    return variables


def _shell_variables(source: str) -> tuple[str, dict[str, str]]:
    """Split simple ``NAME=value`` assignments out of a documented block.

    Only the assignment lines the doc uses are consumed: a bare assignment assigns
    a literal, and ``NAME=$(...)``-style assignments carry the operator's runtime
    value, which the caller binds instead of evaluating. Every other line is the
    statement the test compares.
    """
    variables: dict[str, str] = {}
    statement: list[str] = []
    for line in source.splitlines():
        match = _ASSIGNMENT.match(line)
        # ``rc=$?`` is the exit-code capture of the settle, and ``owned=$(…)`` is
        # the settle's own ownership read: both are part of the statement the test
        # compares, not bindings it supplies, so leaving them in keeps the settle
        # visible to the decision comparison.
        name = match.group(1) if match is not None else ""
        if match is None or name in {"rc", "owned", "settle"}:
            statement.append(line)
            continue
        name, _, rest = line.partition("=")
        value = rest.strip()
        if value.startswith("$((") or value.startswith("$("):
            # An operator-computed value; the caller binds it.
            variables[name] = ""
            continue
        variables[name] = _unquote_assignment(value)
    return "\n".join(statement), variables


def _unquote_assignment(value: str) -> str:
    """The literal value of a simple assignment; ``$OTHER`` and ``$PWD`` expand."""
    if value.startswith('"') and value.endswith('"') and len(value) >= 2:
        value = value[1:-1]
    expanded = value
    for name in re.findall(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", value):
        expanded = expanded.replace(f"${{{name}}}", f"${name}")
    return expanded


# The invocation token both sides of the documented-command comparison pin: the
# doc computes it at run time, so the comparison binds the same value it does.
_PINNED_INVOCATION = "45ca418a"


def _documented_bindings(
    variables: dict[str, str],
    *,
    checkout: Path,
    wheelhouse: Path,
    evidence: Path,
    artifact_id: str,
    uid: int,
    gid: int,
) -> dict[str, str]:
    """The values the doc cannot know, bound to the exact strings the builder emits.

    Two classes are bound, and nothing else:

    * **operator-time inputs** the doc expands at run time — ``$PWD`` (the
      checkout), ``$WHEELHOUSE``, ``$EVIDENCE`` and ``$(id -u):$(id -g)``;
    * **the doc's own variables** (``$IMAGE``, ``$ARTIFACT_ID``, ``$BOOT_NAME``),
      bound to the builder's values.

    The doc's literal assignments are *checked* here, not trusted: ``IMAGE`` must
    equal the recorded identity and ``ARTIFACT_ID`` must equal the id the builder is
    given, so a stale hard-coded literal fails instead of being substituted away.
    """
    assert variables.get("IMAGE") == check.BOOTSTRAP_IMAGE, variables.get("IMAGE")
    # ARTIFACT_ID is operator-time in the doc (``mkobi-<version>-$(git rev-parse …)``):
    # its stable prefix is checked, and the operator's value is bound below.
    artifact_literal = variables.get("ARTIFACT_ID", "")
    assert (
        artifact_literal.startswith("mkobi-") and "$(git rev-parse" in artifact_literal
    ), artifact_literal
    # The doc derives a per-invocation name from an operator-time token
    # (``$(openssl rand -hex 4)``) and the artifact id, in the builder's own shape:
    # the prefix, the operator's id, the separator and the token — nothing else.
    invocation_literal = variables.get("INVOCATION", "")
    assert invocation_literal == "$(openssl rand -hex 4)", invocation_literal
    boot_name = variables.get("BOOT_NAME", "")
    expected_shape = (
        f"{check.BOOTSTRAP_CONTAINER_PREFIX}$ARTIFACT_ID"
        f"{check.BOOTSTRAP_OWNER_SEPARATOR}$INVOCATION"
    )
    assert boot_name == expected_shape, boot_name
    pinned = _PINNED_INVOCATION
    assert check.bootstrap_container_name(artifact_id, invocation=pinned).endswith(
        f"{check.BOOTSTRAP_OWNER_SEPARATOR}{pinned}"
    )
    name = check.bootstrap_container_name(artifact_id, invocation=pinned)
    return {
        "$PWD": str(checkout),
        "$WHEELHOUSE": str(wheelhouse),
        "$EVIDENCE": str(evidence),
        "$IMAGE": check.BOOTSTRAP_IMAGE,
        "$ARTIFACT_ID": artifact_id,
        "$INVOCATION": pinned,
        "$BOOT_NAME": name,
        "$(id -u)": str(uid),
        "$(id -g)": str(gid),
        "$(id -u):$(id -g)": f"{uid}:{gid}",
    }


def _resolve_token(token: str, bindings: dict[str, str]) -> str:
    """Substitute whole and embedded ``$NAME`` references in one documented token.

    ``bindings`` is keyed by the unexpanded references (``$PWD``, ``$WHEELHOUSE``,
    ``$(id -u)``, …), so a literal value that happens to contain ``$`` is never
    re-expanded. A reference with no binding is left in place, which makes the
    comparison fail loudly rather than silently passing.
    """
    resolved = token
    for reference, value in sorted(bindings.items(), key=lambda pair: -len(pair[0])):
        resolved = resolved.replace(reference, value)
    return resolved


def _argv_difference(actual: list[str], expected: list[str]) -> str:
    """The first token that differs, or a length note; never two opaque blobs."""
    for position, (left, right) in enumerate(zip(actual, expected, strict=False)):
        if left != right:
            return f"token {position}: documented {left!r} != builder {right!r}"
    if len(actual) != len(expected):
        extra = actual[len(expected) :] or expected[len(actual) :]
        return f"length {len(actual)} != {len(expected)}; extra {extra!r}"
    return "the statements agree token for token"


def _drop_redirect(tokens: list[str]) -> list[str]:
    """Remove the operator's evidence redirect from a tokenised statement.

    ``shlex`` leaves ``>`` and its target as separate tokens. Only the redirect
    that writes the evidence document is dropped — the *last* ``>`` whose target
    is not a device like ``/dev/null`` — because the redirect is a property of
    *how* an operator saves the document, not of the command: the builder's
    statement has none, since the builder's caller owns the stream. The settle's
    own ``>/dev/null`` (or ``> /dev/null``) is command, and is kept.
    """
    result: list[str] = []
    index = 0
    while index < len(tokens):
        if (
            tokens[index] == ">"
            and index + 1 < len(tokens)
            and not tokens[index + 1].startswith("/dev/")
        ):
            index += 2
            continue
        result.append(tokens[index])
        index += 1
    return result


def _split_shell_statement(statement: str) -> tuple[list[str], list[str]]:
    """Split a bounded statement into its argv and its ``rc``/settle/exit tail.

    ``bootstrap_shell_command`` writes the tail as ``; rc=$?; docker rm -f …; exit
    $rc``; the documented block writes the same tail as separate lines. Both are
    tokenised with the shell punctuation (``;`` and ``||``) removed, so the argv is
    compared token for token and the tail is compared as its own sequence:
    ``rc=$?``, the ownership check and removal settle, and the exit. The statement's
    preamble (``name=…``, and ``docker=…`` only for a redirected run) precedes the
    bound and is not part of the argv.
    """
    cleaned = _strip_shell_punctuation(shlex.split(statement))
    while cleaned and re.match(r"^(name|docker)=", cleaned[0]):
        cleaned = cleaned[1:]
    if "rc=$?" not in cleaned:
        return cleaned, []
    boundary = cleaned.index("rc=$?")
    return cleaned[:boundary], cleaned[boundary:]


# The settle's decisions. A statement settles one of three ways, and each way must
# end with one of two exits: the bound's code, or the settle's own failure code.
_SETTLE_NOT_OWNED = "not_owned"
_SETTLE_REMOVED = "removed"
_SETTLE_FAILED = "failed"
_EXIT_BOUND = "exit bound"
_EXIT_SETTLE = "exit settle"
_SETTLE_DECISIONS: dict[str, str] = {
    _SETTLE_NOT_OWNED: _EXIT_BOUND,
    _SETTLE_REMOVED: _EXIT_BOUND,
    _SETTLE_FAILED: _EXIT_SETTLE,
}


def _settle_decisions(statement: str) -> dict[str, str]:
    """The decisions a statement's settle makes, derived from the statement's text.

    The doc and the builder write the settle in different idioms — the doc
    readably, the builder as one literal script — so their *decisions* are derived
    and compared rather than their spelling. Deriving them (not asserting a fixed
    table) is what makes the comparison catch a mutated statement:

    * the bound's code is captured (``rc=$?``) after the bound, so a settle that
      drops it cannot report the deadline;
    * the **first** removal comes after an ownership read that reads both
      ownership labels — an unconditional removal, or one reading fewer labels,
      raises here;
    * a removal is never suppressed, so its failure reaches an exit that is not
      the bound's code.

    Raises ``AssertionError`` naming the violated rule, so a mutated statement
    fails with the reason rather than a table mismatch.
    """
    tokens = _strip_shell_punctuation(shlex.split(statement))
    if "rc=$?" not in tokens:
        raise AssertionError("the settle never captures the bound's code")
    # The settle begins where the bound's code is captured; the bound's own
    # ``--rm`` flag is part of the argv and is not a removal.
    tail = tokens[tokens.index("rc=$?") + 1 :]
    if not tail:
        raise AssertionError("the settle does nothing after the bound")
    removal = -1
    for index, token in enumerate(tail):
        if token in {"rm", "remove"} and (index == 0 or tail[index - 1] != "--rm"):
            removal = index
            break
    read = next(
        (index for index, token in enumerate(tail) if ".Config.Labels" in token), -1
    )
    if removal < 0:
        raise AssertionError("the settle removes nothing")
    if read < 0:
        # No read at all is the strongest form of removing without proving.
        raise AssertionError("the settle removes before it proves ownership")
    if removal < read:
        raise AssertionError("the settle removes before it proves ownership")
    for label in (check.BOOTSTRAP_INVOCATION_LABEL, check.BOOTSTRAP_OWNER_LABEL):
        if not any(label in token and ".Config.Labels" in token for token in tail):
            raise AssertionError(f"the settle does not read {label}")
    # The suppression is checked on the raw statement: the tokeniser drops the
    # connector, and a suppressed failure is exactly the connector's meaning.
    compact = " ".join(statement.split())
    if "|| true" in compact or "|| :" in compact or "||true" in compact:
        raise AssertionError("the settle suppresses a failed removal")
    return {
        _SETTLE_NOT_OWNED: _EXIT_BOUND,
        _SETTLE_REMOVED: _EXIT_BOUND,
        _SETTLE_FAILED: _EXIT_SETTLE,
    }


def _is_command_resume(tokens: list[str], index: int) -> bool:
    """Whether ``tokens[index]`` starts a command again after a ``#`` comment.

    A comment runs to the end of its line; after folding, the next command token
    is ``rc=$?`` or an ``exit`` that takes an argument. A bare word ``exit`` inside
    the comment prose (``… on a normal --rm exit``) is not a resume.
    """
    token = tokens[index]
    if token == "rc=$?":
        return True
    return (
        token == "exit"
        and index + 1 < len(tokens)
        and tokens[index + 1].startswith("$")
    )


def _strip_shell_punctuation(tokens: list[str]) -> list[str]:
    """Drop shell connectors and normalise redirects so both spellings agree.

    ``;`` and ``||`` are connectors, and a trailing ``;`` glued to a token is
    punctuation. A redirect is written both ways in practice — the builder emits
    ``>/dev/null`` as one token, a shell reformat may write ``> /dev/null`` —
    so a standalone ``>`` is re-joined to its target. The comparison is therefore
    symmetric: either spelling, on either side, yields the same token.
    """
    cleaned: list[str] = []
    for token in tokens:
        if token in (";", "||"):
            continue
        cleaned.append(token.rstrip(";") if token.endswith(";") else token)
    normalised: list[str] = []
    index = 0
    while index < len(cleaned):
        # A ``# …`` comment is prose for the operator, not command: the documented
        # settle annotates its ``docker rm -f`` line, the builder does not. Drop the
        # comment words and resume at the next command token.
        if cleaned[index].startswith("#"):
            index += 1
            while index < len(cleaned) and not _is_command_resume(cleaned, index):
                index += 1
            continue
        if cleaned[index] == ">" and index + 1 < len(cleaned):
            normalised.append(f">{cleaned[index + 1]}")
            index += 2
            continue
        normalised.append(cleaned[index])
        index += 1
    return normalised


DOCUMENTED_INVOCATION = REPOSITORY_ROOT / "docs" / "06-backend" / "testing.md"


def _fenced_blocks(text: str, language: str) -> list[str]:
    """Every fenced code block of one language, without its fences."""
    blocks: list[str] = []
    current: list[str] | None = None
    fence = f"```{language}"
    for line in text.splitlines():
        stripped = line.strip()
        if current is None:
            if stripped == fence:
                current = []
            continue
        if stripped == "```":
            blocks.append("\n".join(current))
            current = None
            continue
        current.append(line)
    return blocks


_DOCUMENTED_FORMS = pytest.mark.parametrize(
    "dry_run", [True, False], ids=["dry-run", "full-check"]
)


@_DOCUMENTED_FORMS
def test_the_documented_bootstrap_matches_the_command_builder(dry_run: bool) -> None:
    """Each documented invocation is the builder's statement, compared structurally.

    The doc documents **two** invocations of the builder's ``docker run`` — the
    preflight (``--dry-run``) and the full check — and both are pinned here: each
    documented block is parsed into a statement and compared token for token with
    ``bootstrap_shell_command(bootstrap_command(..., dry_run=dry_run))``.

    A substring check cannot prove this: it only asks whether a token appears in
    the doc, so a doc that spells the mounts with ``-v`` and a builder that spells
    them with ``--mount`` both "pass" while describing different commands.

    Exactly these values are bound, because the doc cannot know them and the
    builder must be told them:

    * the host paths — the checkout (``$PWD``), the wheelhouse (``$WHEELHOUSE``)
      and the evidence root (``$EVIDENCE``);
    * the recorded image literal (``$IMAGE``);
    * the artifact id (``$ARTIFACT_ID``) and the container name (``$BOOT_NAME``);
      and
    * the operator's uid:gid (``$(id -u):$(id -g)``).

    Everything else in the argv — the ``timeout`` bound, ``docker run`` flags, the
    ``--mount`` specs, ``--env`` values, the entry and the runner — must match
    exactly, so a drift in either direction fails: a ``-v`` reintroduced in the doc
    does not become the builder's ``--mount`` tokens, and a ``--mount`` removed from
    the builder leaves a documented mount unmatched.

    The **settle** is the one part that is not compared token for token. The doc
    writes it readably and the builder emits one literal script, so its shell
    spelling may differ; what is pinned is the decision table it produces — not
    owned, removed, failed — via :func:`_settle_decisions`. The ``--dry-run`` flag
    itself is part of the argv comparison, so the two documented forms cannot
    collapse into one.
    """
    section = DOCUMENTED_INVOCATION.read_text(encoding="utf-8")
    artifact_id = "mkobi-1.0.8-abc1234"
    uid, gid = 1000, 1000
    documented = _documented_bootstrap_statement(
        section,
        checkout=BOOTSTRAP_CHECKOUT,
        wheelhouse=BOOTSTRAP_WHEELHOUSE,
        evidence=BOOTSTRAP_EVIDENCE,
        artifact_id=artifact_id,
        uid=uid,
        gid=gid,
        dry_run=dry_run,
    )
    # The name carries an invocation token that the documented command computes at
    # run time; the same token is pinned on both sides, so the comparison stays
    # exact rather than being loosened where the scheme is random.
    invocation = _PINNED_INVOCATION
    command = check.bootstrap_command(
        image=check.BOOTSTRAP_IMAGE,
        checkout=BOOTSTRAP_CHECKOUT,
        wheelhouse=BOOTSTRAP_WHEELHOUSE,
        evidence=BOOTSTRAP_EVIDENCE,
        artifact_id=artifact_id,
        uid=uid,
        gid=gid,
        dry_run=dry_run,
        name=check.bootstrap_container_name(artifact_id, invocation=invocation),
    )
    expected = check.bootstrap_shell_command(command)
    documented_argv, documented_tail = _split_shell_statement(documented)
    expected_argv, expected_tail = _split_shell_statement(expected)
    # The bounded docker argv: identical, token for token, including the
    # ``--mount`` specs, ``--env`` values and the ``--dry-run`` flag.
    assert documented_argv == expected_argv, _argv_difference(
        documented_argv, expected_argv
    )
    assert ("--dry-run" in documented_argv) is dry_run
    # The settle is compared by DECISION, not by spelling: the argv above is what
    # the operator copies and must match token for token, but the settle's shell is
    # an implementation idiom (the doc writes it readably, the builder as one
    # literal script). What must not drift is what it decides, so each statement's
    # decisions are derived from its own text and the two tables must be equal.
    assert _settle_decisions(documented) == _settle_decisions(expected)
    assert _settle_decisions(documented) == _SETTLE_DECISIONS
    name = check.bootstrap_container_name(artifact_id, invocation=invocation)
    assert name in expected_argv
    assert check.BOOTSTRAP_OWNER_LABEL in documented
    assert check.BOOTSTRAP_INVOCATION_LABEL in documented
    assert "|| true" not in documented
    assert "--mount" in documented and "-v " not in f"{documented} "
    assert any(token == "--mount" for token in command)
    assert "--stop-timeout" not in documented
    assert check.is_recorded_image_identity(check.BOOTSTRAP_IMAGE) is True


# The three ways a documented settle must not be allowed to drift, each a
# mutation of the documented statement that the decision comparison must catch.
_SETTLE_MUTATIONS = {
    "no ownership pre-check": (
        "timeout 5 docker run --rm --name n\nrc=$?\n"
        'docker rm -f "$name" >/dev/null 2>&1; settle=$?\n'
        '[ "$settle" -eq 0 ] && exit "$rc"\nexit "$settle"',
        "removes before it proves ownership",
    ),
    "removal before the ownership read": (
        'timeout 5 docker run --rm --name n\nrc=$?\ndocker rm -f "$name"\n'
        'owned=$(docker inspect --format \'[{{index .Config.Labels "mkobi.bootstrap.invocation"}}'
        '|{{index .Config.Labels "mkobi.bootstrap.ownership"}}]\' "$name")\nexit "$rc"',
        "removes before it proves ownership",
    ),
    "suppressed removal failure": (
        "timeout 5 docker run --rm --name n\nrc=$?\n"
        'owned=$(docker inspect --format \'[{{index .Config.Labels "mkobi.bootstrap.invocation"}}'
        '|{{index .Config.Labels "mkobi.bootstrap.ownership"}}]\' "$name")\n'
        'docker rm -f "$name" >/dev/null 2>&1 || true\nexit "$rc"',
        "suppresses a failed removal",
    ),
}


@pytest.mark.parametrize(
    ("mutation", "reason"), _SETTLE_MUTATIONS.values(), ids=list(_SETTLE_MUTATIONS)
)
def test_the_settle_comparison_rejects_a_degraded_documented_statement(
    mutation: str, reason: str
) -> None:
    """The structural comparison is not a tautology: each degradation is caught.

    A doc that removes without proving ownership, removes before proving it, or
    suppresses a failed removal must fail the decision comparison — otherwise the
    parity test would pass on exactly the defects 095 exists to prevent.
    """
    with pytest.raises(AssertionError, match=reason):
        _settle_decisions(mutation)


def test_the_settle_outcome_file_expands_the_name_explicitly() -> None:
    """The removal's outcome file is ``${name}<suffix>``, not a bare expansion.

    ``$name.rm.outcome`` is one ``name`` expansion with literal dots, so a reader
    cannot tell it from a reference to a second variable, and a future suffix that
    is not a literal would change meaning. The braced form is the contract, and it
    is what both shells this repo runs (``dash`` in the image, ``bash``) parse.
    """
    script = check.bootstrap_settle_script({
        check.BOOTSTRAP_OWNER_LABEL: check.BOOTSTRAP_OWNER_VALUE,
        check.BOOTSTRAP_INVOCATION_LABEL: "45ca418a",
    })
    outcome = f"${{name}}{check.BOOTSTRAP_SETTLE_OUTCOME_SUFFIX}"
    assert f"2>{outcome}" in script
    assert f" {outcome} 2>/dev/null" in script
    assert "$name.rm.outcome" not in script
    # The settle only ever addresses the one owned name it was given.
    assert script.count('"$name"') >= 1
    assert " rm -f " in script
    assert "inspect" in script


def _documented_settle_tail(block: str) -> str:
    """The documented block's settle tail: everything after the bound's ``rc=$?``.

    The block is one script, and parsed as one script its ``if … fi`` would swallow
    whatever follows — so the tail is extracted and parsed **on its own**, which is
    what pins it. The tail begins at ``rc=$?`` (the bound's code capture) and runs to
    the end of the block. Continuations are already folded by the doc's own
    formatting; blank and comment lines are dropped so the tail is the executable
    settle.
    """
    lines = block.splitlines()
    start = next(
        (index for index, line in enumerate(lines) if line.strip() == "rc=$?"),
        None,
    )
    assert start is not None, "the documented block captures the bound's code (rc=$?)"
    tail = [
        line
        for line in lines[start:]
        if line.strip() and not line.strip().startswith("#")
    ]
    assert "inspect" in "\n".join(tail), "the tail reads ownership"
    assert "rm -f" in "\n".join(tail), "the tail removes the owned container"
    return "\n".join(tail) + "\n"


def _dash_rejects(script: str) -> str | None:
    """``dash -n``'s stderr when ``script`` is not POSIX shell, else ``None``.

    Skips the caller when ``dash`` is genuinely unavailable; the reason names the
    interpreter so the skip explains itself.
    """
    dash = shutil.which("dash")
    if dash is None:
        pytest.skip("dash is not installed; the POSIX-sh settle check needs it")
    parsed = subprocess.run(  # noqa: S603 - a fixed interpreter, the script as its input
        [dash, "-n"],  # type: ignore[list-item]  # narrowed by the guard above
        input=script,
        text=True,
        capture_output=True,
        check=False,
    )
    return None if parsed.returncode == 0 else parsed.stderr


@_DOCUMENTED_FORMS
def test_the_documented_settle_is_posix_sh(dry_run: bool) -> None:
    """The documented settle **tail** parses as POSIX shell, not as bash.

    The block targets a slim image whose ``sh`` is ``dash`` (proved on the recorded
    image: ``readlink -f /bin/sh`` is ``/usr/bin/dash``). Because the whole block is
    one script, parsing it whole would let its ``if … fi`` absorb the next line and
    hide an unterminated construct in the tail — so the tail is extracted from
    ``rc=$?`` onward and parsed alone. ``dash -n`` is the interpreter's own parse,
    no execution. The check skips only when ``dash`` is not installed at all.
    """
    section = DOCUMENTED_INVOCATION.read_text(encoding="utf-8")
    tail = _documented_settle_tail(_bootstrap_block(section, dry_run=dry_run))
    assert "[[" not in tail, "no bash test brackets in the documented settle"
    rejection = _dash_rejects(tail)
    assert rejection is None, rejection


# Bashisms ``dash -n`` really refuses, injected into the settle tail. These are the
# forms traced on the image's own interpreter; ``[[ ]]``, ``local`` and a trailing
# ``… && exit`` at end of file parse fine there and are not part of this set.
_SETTLE_TAIL_BASHISMS = {
    "process substitution": '\nread settled < <(printf "%s" "$owned")\n',
    "herestring": '\nread settled <<< "$owned"\n',
    "array assignment": "\nsettled=(removed absent)\n",
    "unterminated if": '\nif [ "$settle" -ne 0 ]; then\n  exit "$settle"\n',
}


@pytest.mark.parametrize(
    "bashism", _SETTLE_TAIL_BASHISMS.values(), ids=list(_SETTLE_TAIL_BASHISMS)
)
def test_the_settle_tail_check_rejects_a_bashism(bashism: str) -> None:
    """The tail check is not a formality: a bashism appended to the tail is refused.

    Each case is appended to the real documented tail, so the unmodified tail must
    parse and the extended one must not. The unterminated-``if`` case is why the
    tail is extracted rather than parsed in the block: swallowed by the block's own
    ``if … fi``, it would look well-formed.
    """
    section = DOCUMENTED_INVOCATION.read_text(encoding="utf-8")
    block = _bootstrap_block(section, dry_run=True)
    tail = _documented_settle_tail(block)
    assert _dash_rejects(tail) is None, "the unmodified tail must parse"
    assert _dash_rejects(tail + bashism) is not None, bashism


def test_an_unterminated_tail_construct_is_only_visible_outside_the_block() -> None:
    """Why the tail is extracted: in the block, an open ``if`` absorbs the end.

    The block's settle opens ``if [ "$owned" != … ]; then … fi`` and closes every
    branch, so the block parses. Drop the closing ``fi`` from the *tail* and the
    block would still parse — the reader reaches end-of-file inside the ``if`` and
    is not told — while the tail alone fails with "end of file unexpected". That is
    the difference the extraction exists to make, and the case the whole-block
    parse could not catch.
    """
    section = DOCUMENTED_INVOCATION.read_text(encoding="utf-8")
    tail = _documented_settle_tail(_bootstrap_block(section, dry_run=True))
    # Remove the first closing ``fi`` of the ownership branch.
    first_fi = tail.index("\nfi\n")
    malformed = tail[:first_fi] + tail[first_fi + len("\nfi\n") :]
    rejection = _dash_rejects(malformed)
    assert rejection is not None, "an unterminated tail branch must be rejected"
    assert "unexpected" in rejection, rejection


def test_the_documented_bootstrap_forms_are_both_present_and_distinct() -> None:
    """The two documented invocations are both pinned, and neither is the other.

    Guards the selector itself: if a future edit left only one ``docker run``
    block, the parametrised parity test could pass while half the doc went
    unchecked. The full-check block must not carry ``--dry-run`` and the preflight
    must, or the two forms were collapsed.
    """
    section = DOCUMENTED_INVOCATION.read_text(encoding="utf-8")
    preflight = _bootstrap_block(section, dry_run=True)
    full = _bootstrap_block(section, dry_run=False)
    assert preflight != full
    assert "--dry-run" in preflight
    assert "--dry-run" not in full


def test_the_documented_bootstrap_never_runs_the_upstream_base() -> None:
    """No executable block pins the upstream ``python`` image, which has no venv."""
    section = DOCUMENTED_INVOCATION.read_text(encoding="utf-8")
    for block in _fenced_blocks(section, "bash"):
        assert "python:3.12-slim-bookworm@" not in block, block


# --- Container absence across Docker client versions (task 122) ---------------
#
# The daemon's absence message is not stable across clients: this repo has seen
# ``error: no such object:`` (lowercase, client 29.9.2) and ``Error: No such
# object:`` (capital, client 20.10.24), and ``docker stop`` prints ``Error
# response from daemon: No such container:``. Absence is therefore proved from
# TWO signals together — a non-zero, non-timed-out exit AND a case-insensitive
# absence phrase — so a client's casing cannot change the verdict and a
# connectivity or permission error is never mistaken for a removed container.

_ABSENCE_MESSAGES = {
    "lowercase-object": "error: no such object: {name}",
    "capital-object": "Error: No such object: {name}",
    "lowercase-container": "error: no such container: {name}",
    "capital-container": "Error response from daemon: No such container: {name}",
}


@pytest.mark.parametrize(
    "message", _ABSENCE_MESSAGES.values(), ids=list(_ABSENCE_MESSAGES)
)
def test_absence_is_proved_for_every_daemon_casing(message: str) -> None:
    """Both casings of both absence phrases prove absence; the casing is irrelevant."""
    result = check.SubprocessResult(
        returncode=1, stdout="", stderr=message.format(name="probe"), timed_out=False
    )
    assert check._container_absent(result) is True


@pytest.mark.parametrize(
    "message", _ABSENCE_MESSAGES.values(), ids=list(_ABSENCE_MESSAGES)
)
def test_absence_reaches_the_absent_lifecycle_verdict(message: str) -> None:
    """The daemon's absence text, in either casing, ends as ``NOT_PRESENT``.

    This is the observable consequence the helper feeds: when the lifecycle's own
    ``inspect`` fails with an absence phrase, the container is cleanly absent — it
    is neither stopped nor reported unproved.
    """
    ownership = check.ContainerOwnership.for_run(
        _parity_request().staging_run_id, check.API_ROLE
    )
    daemon = DaemonStub()
    daemon.absence_message = message
    lifecycle = check.ContainerLifecycle(execute=daemon)

    verdict = lifecycle.settle([ownership])

    assert verdict == {check.API_ROLE: check.ContainerCleanup.NOT_PRESENT}
    assert [call for call in daemon.calls if call[1] in {"stop", "rm"}] == []


def test_a_zero_exit_never_proves_absence_even_with_the_absence_text() -> None:
    """Exit zero means the command succeeded: absence text alone proves nothing.

    A successful ``inspect`` reports the container, so a non-zero exit is one half
    of the proof. Without it, a caller that printed the phrase in a warning could
    turn a live container into a "cleaned" one.
    """
    result = check.SubprocessResult(
        returncode=0, stdout="", stderr="Error: No such object: probe", timed_out=False
    )
    assert check._container_absent(result) is False


def test_a_timed_out_command_never_proves_absence() -> None:
    """A deadline is not absence: the container may still exist."""
    result = check.SubprocessResult(
        returncode=1, stdout="", stderr="Error: No such object: probe", timed_out=True
    )
    assert check._container_absent(result) is False


@pytest.mark.parametrize(
    "stderr",
    [
        "Cannot connect to the Docker daemon at unix:///var/run/docker.sock.",
        "Error response from daemon: permission denied",
        "docker: Got permission denied while trying to connect to the Docker daemon socket",
        "Error: No such volume: probe",
        "network not found: probe",
        "",
    ],
)
def test_a_nonzero_failure_without_the_absence_phrase_is_not_absence(
    stderr: str,
) -> None:
    """Connectivity, permission and unrelated errors stay ``unproved``, never absent."""
    result = check.SubprocessResult(
        returncode=1, stdout="", stderr=stderr, timed_out=False
    )
    assert check._container_absent(result) is False


def test_a_container_whose_labels_cannot_be_read_is_unproved_not_absent() -> None:
    """A daemon error while reading the labels must not remove or call it absent."""
    ownership = check.ContainerOwnership.for_run(
        _parity_request().staging_run_id, check.API_ROLE
    )
    daemon = DaemonStub()
    daemon.unreached.add(ownership.name)
    daemon.running.add(ownership.name)

    verdict = check.ContainerLifecycle(execute=daemon).settle([ownership])

    assert verdict == {check.API_ROLE: check.ContainerCleanup.UNPROVED}
    assert [call for call in daemon.calls if call[1] == "stop"] == []


def test_a_container_with_another_runs_labels_is_never_stopped_or_removed() -> None:
    """A same-named container that is not this run's stays untouched and unproved."""
    ownership = check.ContainerOwnership.for_run(
        _parity_request().staging_run_id, check.API_ROLE
    )
    daemon = DaemonStub()
    daemon.labels[ownership.name] = {
        "mkobi.probe.run": "00000000-0000-0000-0000-000000000000"
    }
    daemon.running.add(ownership.name)

    verdict = check.ContainerLifecycle(execute=daemon).settle([ownership])

    assert verdict == {check.API_ROLE: check.ContainerCleanup.UNPROVED}
    assert [call for call in daemon.calls if call[1] in {"stop", "rm"}] == []
    assert ownership.name in daemon.running


def test_the_generated_settle_matches_case_insensitively() -> None:
    """The POSIX settle's absence test is case-insensitive, like the Python helper."""
    script = check.bootstrap_settle_script({
        check.BOOTSTRAP_OWNER_LABEL: check.BOOTSTRAP_OWNER_VALUE,
        check.BOOTSTRAP_INVOCATION_LABEL: "45ca418a",
    })
    absent_line = next(line for line in script.splitlines() if "no such object" in line)
    assert "grep -qi" in absent_line, absent_line
    assert "no such container" in absent_line


def test_the_two_documented_settles_agree_and_match_absence_case_insensitively() -> (
    None
):
    """Both documented invocations share one settle, and both match case-insensitively.

    The operator copies one of two blocks — the preflight or the full check — and
    both must prove absence the same way the builder does. The tails are compared
    byte for byte (they are the same logic), and each must carry a case-insensitive
    absence match, so a capitalised daemon message cannot turn a removed container
    into an ``unproved`` one.
    """
    section = DOCUMENTED_INVOCATION.read_text(encoding="utf-8")
    preflight = _documented_settle_tail(_bootstrap_block(section, dry_run=True))
    full = _documented_settle_tail(_bootstrap_block(section, dry_run=False))
    assert preflight == full, "the two documented invocations must share one settle"
    absence_lines = [line for line in full.splitlines() if "no such" in line]
    assert absence_lines, "the documented settle matches the daemon's absence message"
    for line in absence_lines:
        assert "grep -qi" in line, line
    assert "no such object" in full and "no such container" in full


def _run_settle_with_fake_docker(
    tmp_path: Path,
    *,
    inspect_stdout: str,
    removal_exit: int,
    removal_stderr: str,
) -> tuple[int, str]:
    """Execute the generated settle against a fake ``docker`` and report it.

    The fake answers ``inspect`` with ``inspect_stdout`` and ``rm -f`` with the
    given code and stderr, so the settle's real shell logic decides the verdict.
    ``$docker`` is the documented hook the statement uses to redirect the client.
    """
    fake = tmp_path / "docker"
    fake.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "inspect" ]; then\n'
        f"  printf '%s\\n' '{inspect_stdout}'\n"
        "  exit 0\n"
        "fi\n"
        f"printf '%s\\n' '{removal_stderr}' >&2\n"
        f"exit {removal_exit}\n",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    script = check.bootstrap_settle_script({
        check.BOOTSTRAP_OWNER_LABEL: check.BOOTSTRAP_OWNER_VALUE,
        check.BOOTSTRAP_INVOCATION_LABEL: "45ca418a",
    })
    harness = (
        f"set -u\nname=probe\nrc=0\ndocker={shlex.quote(str(fake))}\n" + script + "\n"
    )
    completed = subprocess.run(  # noqa: S603 - a fixed interpreter, a generated script
        ["/bin/sh", "-c", harness],
        text=True,
        capture_output=True,
        check=False,
        timeout=60,
        cwd=tmp_path,  # the settle writes its outcome file beside itself
    )
    return completed.returncode, completed.stdout + completed.stderr


_OWNED_INSPECT = "[45ca418a|mkobi-release-bootstrap]"


@_POSIX_DOCUMENTED_SHELL
@pytest.mark.parametrize(
    ("message", "label"),
    [
        ("Error: No such object: probe", "capital"),
        ("error: no such object: probe", "lowercase"),
        ("Error response from daemon: No such container: probe", "capital-container"),
    ],
)
def test_the_settle_reports_absence_after_the_ownership_check(
    tmp_path: Path, message: str, label: str
) -> None:
    """A capitalised daemon message yields ``absent`` once ownership is proved."""
    code, output = _run_settle_with_fake_docker(
        tmp_path, inspect_stdout=_OWNED_INSPECT, removal_exit=1, removal_stderr=message
    )
    assert check.settle_verdict(output) == check.BootstrapCleanup.ABSENT, output
    assert code == 0, "absence is not a failed cleanup"


@_POSIX_DOCUMENTED_SHELL
def test_the_settle_reports_removed_on_a_zero_removal(tmp_path: Path) -> None:
    """A successful removal needs no message at all."""
    code, output = _run_settle_with_fake_docker(
        tmp_path, inspect_stdout=_OWNED_INSPECT, removal_exit=0, removal_stderr=""
    )
    assert check.settle_verdict(output) == check.BootstrapCleanup.REMOVED, output
    assert code == 0


@_POSIX_DOCUMENTED_SHELL
@pytest.mark.parametrize(
    "message",
    [
        "Cannot connect to the Docker daemon at unix:///var/run/docker.sock.",
        "docker: Got permission denied while trying to connect to the Docker daemon socket",
    ],
)
def test_the_settle_reports_unproved_on_a_connectivity_or_permission_error(
    tmp_path: Path, message: str
) -> None:
    """A failure that is not absence is ``unproved`` and exits non-zero."""
    code, output = _run_settle_with_fake_docker(
        tmp_path, inspect_stdout=_OWNED_INSPECT, removal_exit=1, removal_stderr=message
    )
    assert check.settle_verdict(output) == check.BootstrapCleanup.UNPROVED, output
    assert code != 0, "an unproved cleanup must not exit zero"


@_POSIX_DOCUMENTED_SHELL
def test_the_settle_never_removes_a_container_it_does_not_own(tmp_path: Path) -> None:
    """A foreign holder is reported ``not_owned`` and no removal is attempted."""
    code, output = _run_settle_with_fake_docker(
        tmp_path,
        inspect_stdout="[99999999|someone-else]",
        removal_exit=0,
        removal_stderr="",
    )
    assert check.settle_verdict(output) == check.BootstrapCleanup.NOT_OWNED, output
    assert "cleanup=removed" not in output
    assert code == 0


# --- 135: the declared processor registration is the release contract -------
#
# The candidate declares ``processor: theiss_v1`` at ``processor_version: 2`` and
# the installed registry resolves ``prepare_source_v2``. Release evidence must be
# bound to that *registration* (key + version) plus the callable it resolves, not
# to one historical callable name, so a later processor version stays attributable.

_V2_KEY = "theiss_v1"
_V2_VERSION = 2


def _probe_facts_with(
    *,
    key: object = _V2_KEY,
    version: object = _V2_VERSION,
    callable_name: object = "prepare_source_v2",
    manifest_digest: str | None = None,
) -> dict[str, object]:
    """Probe facts of a candidate reporting one declared processor identity."""
    facts: dict[str, object] = {
        "checkout": str(REPOSITORY_ROOT),
        "sys_path_entries": [],
        "imported_from": str(
            REPOSITORY_ROOT
            / "installed-venv"
            / "lib"
            / "python3.12"
            / "site-packages"
            / "mkobi"
        ),
        "distribution_version": check.PINNED_DISTRIBUTION_VERSION,
        "package_key": check.PINNED_PACKAGE_KEY,
        "package_version": "1.0.8",
        "charts": check.PINNED_CHARTS,
        "controls": check.PINNED_CONTROLS,
        "measures": check.PINNED_MEASURES,
        "processor": callable_name,
        "processor_key": key,
        "processor_version": version,
        "resource_sha256": dict(check.resource_digests(PACKAGE_ROOT)),
    }
    if manifest_digest is not None:
        resources = dict(facts["resource_sha256"])  # type: ignore[arg-type]
        resources["manifest.json"] = manifest_digest
        facts["resource_sha256"] = resources
    return facts


def _run_with_facts(
    tmp_path: Path, monkeypatch: MonkeyPatch, facts: dict[str, object]
) -> dict[str, object]:
    """Run the real ``check_installed_release`` pipeline over one probe fact set.

    The probe facts are re-pointed at this run's own installed venv, exactly as a
    real probe would report them, so the source-isolation stage is exercised
    rather than bypassed.
    """
    run_root = tmp_path / "run"
    installed = run_root / "release" / "installed"
    facts = dict(facts)
    facts["imported_from"] = str(
        installed / "lib" / "python3.12" / "site-packages" / "mkobi"
    )
    results = {
        (installed / "bin" / "python"): check.SubprocessResult(
            returncode=0,
            stdout=f"{check.PROBE_MARKER}{json.dumps(facts)}",
            stderr="",
            timed_out=False,
        ),
        Path(check.BASE_INTERPRETER): check.SubprocessResult(
            returncode=1,
            stdout="",
            stderr="ModuleNotFoundError: No module named 'mkobi'",
            timed_out=False,
        ),
    }
    monkeypatch.setattr(check, "_probe", lambda *_: (facts, results))
    monkeypatch.setattr(
        check,
        "_detect_mime_types",
        lambda _: list(
            zip(check.SYNTHETIC_MEMBERS, check.PINNED_MIME_TYPES, strict=True)
        ),
    )
    wheel_path = _write_wheel(
        tmp_path / "staged" / "wheels",
        [
            ("mkobi-1.0.8.dist-info/METADATA", b"Name: mkobi\nVersion: 1.0.8\n"),
            ("mkobi/app.py", b""),
            ("mkobi/dashboard_packages/theiss/manifest.json", b"{}"),
        ],
    )
    monkeypatch.setattr(
        check, "_build_wheel", lambda *_: check.SubprocessResult(0, "", "", False)
    )
    monkeypatch.setattr(
        check, "_inspect_sole_wheel", lambda _: check.inspect_wheel(wheel_path)
    )
    monkeypatch.setattr(
        check, "_install_wheel", lambda *_: check.SubprocessResult(0, "", "", False)
    )
    return check.check_installed_release(
        repository_root=REPOSITORY_ROOT,
        artifact_id="task-135-registration",
        timeout_s=5.0,
        work_directory=run_root / "release",
        wheelhouse=_write_matching_wheelhouse(run_root / "wheelhouse"),
        lock_file=_write_lock(run_root / "uv.lock", _locked_member("alpha_dependency")),
        release=False,
    )


def test_declared_registration_reads_the_pinned_manifest() -> None:
    """AC1: the expected identity is the pinned checkout's declared registration."""
    assert check.declared_registration(REPOSITORY_ROOT) == (_V2_KEY, _V2_VERSION)


@pytest.mark.parametrize(
    ("version", "callable_name"),
    [(1, "prepare_source"), (2, "prepare_source_v2")],
    ids=["legacy-v1", "current-v2"],
)
def test_the_declared_registration_is_accepted_with_the_callable_it_resolves(
    tmp_path: Path, monkeypatch: MonkeyPatch, version: int, callable_name: str
) -> None:
    """AC4.1/4.2: the legacy and the current declaration both pass, with their callable."""
    monkeypatch.setattr(
        check, "declared_registration", lambda _root: (_V2_KEY, version)
    )
    report = _run_with_facts(
        tmp_path,
        monkeypatch,
        _probe_facts_with(version=version, callable_name=callable_name),
    )
    probe = _stage(report, check.ReleaseStage.IMPORT_PROBE)
    assert report["verdict"] == "ok", probe.get("detail")
    assert probe["status"] == "ok"
    assert probe["processor_key"] == _V2_KEY
    assert probe["processor_version"] == version
    assert probe["processor"] == callable_name


def _sentinel_callable() -> object:
    """A resolver result whose ``__name__`` is unmistakably not a shipped callable."""

    def sentinel_processor(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the sentinel callable must never be invoked")

    return sentinel_processor


def test_the_release_check_resolves_the_declared_version_for_the_callable(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """AC4.2: the harness resolves ``(key, version)`` and its *return value* is used.

    ``declared_callable`` imports the resolver inside its body, so patching the
    registry attribute is observed only because that import re-reads the module
    attribute at call time. This test makes the wiring visible and falsifiable: the
    spy records the call arguments, returns a **sentinel** callable, and the harness
    must propagate that sentinel name into the installed-probe evidence. A future
    module-level import, a defaulted version, or a hard-coded callable would change
    the recorded arguments or the returned name and fail here.
    """
    calls: list[tuple[str, int | None]] = []
    sentinel = _sentinel_callable()

    def sentinel_resolver(key: str, version: int | None = None) -> object:
        calls.append((key, version))
        return sentinel

    monkeypatch.setattr(registry, "get_preprocessor", sentinel_resolver)
    # The resolver is reached through the real production function, and the
    # manifest's version -- not the function default -- is what it was called with.
    assert check.declared_callable(_V2_KEY, _V2_VERSION) == "sentinel_processor"
    assert calls == [(_V2_KEY, _V2_VERSION)]
    # A defaulted call would record ``None``; the declared version is a 2 here.
    assert calls[0][1] != None  # noqa: E711 - the default the AC rules out is None
    assert check.declared_registration(REPOSITORY_ROOT) == (_V2_KEY, _V2_VERSION)
    assert (_V2_KEY, _V2_VERSION) in calls


def test_the_stage_uses_the_version_the_manifest_declares(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """AC4.2 through stage 4: the resolver's sentinel becomes the expected callable.

    Stage 4 compares the installed callable against ``declared_callable(key,
    version)``. With the resolver replaced by a sentinel, a probe reporting that
    sentinel passes and a probe reporting the real v2 callable is refused -- so the
    expected callable provably came from the resolver invoked with the declared
    version, and no default or hard-coded name can satisfy it.
    """
    sentinel = _sentinel_callable()
    calls: list[tuple[str, int | None]] = []

    def sentinel_resolver(key: str, version: int | None = None) -> object:
        calls.append((key, version))
        return sentinel

    monkeypatch.setattr(registry, "get_preprocessor", sentinel_resolver)
    accepted = _run_with_facts(
        tmp_path,
        monkeypatch,
        _probe_facts_with(callable_name="sentinel_processor"),
    )
    assert _stage(accepted, check.ReleaseStage.IMPORT_PROBE)["status"] == "ok"
    assert (_V2_KEY, _V2_VERSION) in calls

    refused = _run_with_facts(
        tmp_path / "refused",
        monkeypatch,
        _probe_facts_with(callable_name="prepare_source_v2"),
    )
    detail = _text(_stage(refused, check.ReleaseStage.IMPORT_PROBE), "detail")
    assert "processor callable" in detail
    assert "sentinel_processor" in detail


def test_an_unregistered_key_is_refused_as_unsupported_naming_both_keys(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """AC4.3 (unsupported family): a key the registry does not serve is unsupported.

    ``theiss_v2`` is not a registered processor key, so the registry lookup fails
    before any key comparison: the refusal is **unsupported**, not mismatched, and
    it names both the reported key and the declared one so the reader can see what
    disagreed.
    """
    monkeypatch.setattr(
        check, "declared_registration", lambda _root: (_V2_KEY, _V2_VERSION)
    )
    report = _run_with_facts(tmp_path, monkeypatch, _probe_facts_with(key="theiss_v2"))
    assert report["verdict"] != "ok"
    detail = _text(_stage(report, check.ReleaseStage.IMPORT_PROBE), "detail")
    assert "unsupported" in detail
    assert "mismatch" not in detail.lower(), "an unregistered key is not a key mismatch"
    assert "theiss_v2" in detail and _V2_KEY in detail


def test_a_registered_key_that_disagrees_with_the_declaration_is_mismatched(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """AC4.3 (mismatched family): a *registered* key that differs is a key mismatch.

    Only ``theiss_v1`` ships, so this test registers a second real key in the
    registry's own tables. Both keys are then served, the resolver lookup succeeds
    for each, and the comparison -- not the lookup -- is what refuses. The
    diagnostic is the **mismatched** family and names the processor key. This is the
    case the unsupported-family test cannot cover, and it is what distinguishes "the
    registry does not know this key" from "the probe reported another registered key".
    """
    from mkobi.dashboard_packages import registry as package_registry
    from mkobi.models.enums import PackageProcessorVersion

    second = "theiss_alt"
    monkeypatch.setattr(
        package_registry,
        "_PROCESSORS",
        dict(package_registry._PROCESSORS)
        | {
            (
                second,
                PackageProcessorVersion.BLANK_NUMERIC_IS_NULL,
            ): package_registry._PROCESSORS[
                (_V2_KEY, PackageProcessorVersion.BLANK_NUMERIC_IS_NULL)
            ],
        },
    )
    monkeypatch.setattr(
        package_registry,
        "_PROCESSOR_KEYS",
        frozenset(package_registry._PROCESSOR_KEYS) | {second},
    )
    assert (
        package_registry.get_preprocessor(second, _V2_VERSION).__name__
        == "prepare_source_v2"
    )

    report = _run_with_facts(tmp_path, monkeypatch, _probe_facts_with(key=second))
    assert report["verdict"] != "ok"
    detail = _text(_stage(report, check.ReleaseStage.IMPORT_PROBE), "detail")
    assert "processor mismatch" in detail
    assert "processor key" in detail
    assert repr(second) in detail and repr(_V2_KEY) in detail


def test_a_wrong_version_is_refused_naming_the_processor_version(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """AC4.4: a probe reporting another declared version is refused for the version."""
    monkeypatch.setattr(
        check, "declared_registration", lambda _root: (_V2_KEY, _V2_VERSION)
    )
    report = _run_with_facts(
        tmp_path,
        monkeypatch,
        _probe_facts_with(version=1, callable_name="prepare_source_v2"),
    )
    assert report["verdict"] != "ok"
    detail = _text(_stage(report, check.ReleaseStage.IMPORT_PROBE), "detail")
    assert "processor version" in detail
    assert "declared expected 2" in detail


def test_a_wrong_callable_is_refused_naming_the_processor_callable(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """AC4.5/4.8: a registration that resolves another callable is refused for it."""
    monkeypatch.setattr(
        check, "declared_registration", lambda _root: (_V2_KEY, _V2_VERSION)
    )
    report = _run_with_facts(
        tmp_path, monkeypatch, _probe_facts_with(callable_name="prepare_source")
    )
    assert report["verdict"] != "ok"
    detail = _text(_stage(report, check.ReleaseStage.IMPORT_PROBE), "detail")
    assert "processor callable" in detail
    assert "prepare_source_v2" in detail


def test_an_absent_registration_is_refused_as_absent_not_mismatched(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """AC4.6: a probe that reports no registration is refused as absent."""
    monkeypatch.setattr(
        check, "declared_registration", lambda _root: (_V2_KEY, _V2_VERSION)
    )
    facts = _probe_facts_with()
    facts.pop("processor_key")
    facts.pop("processor_version")
    report = _run_with_facts(tmp_path, monkeypatch, facts)
    assert report["verdict"] != "ok"
    detail = _text(_stage(report, check.ReleaseStage.IMPORT_PROBE), "detail")
    assert "absent" in detail
    assert "mismatch" not in detail.lower()


def test_an_unsupported_declaration_is_refused_as_unsupported(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """AC4.7: a pinned checkout declaring an unregistered version is refused."""
    monkeypatch.setattr(check, "declared_registration", lambda _root: (_V2_KEY, 9))
    report = _run_with_facts(tmp_path, monkeypatch, _probe_facts_with(version=9))
    assert report["verdict"] != "ok"
    detail = _text(_stage(report, check.ReleaseStage.IMPORT_PROBE), "detail")
    assert "unsupported" in detail


def test_passing_evidence_carries_the_verified_triple(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """AC2: new passing evidence names key, version and the resolved callable."""
    monkeypatch.setattr(
        check, "declared_registration", lambda _root: (_V2_KEY, _V2_VERSION)
    )
    report = _run_with_facts(tmp_path, monkeypatch, _probe_facts_with())
    document = check.release_identity_document(report)
    assert document["passing"] is True
    identity = document["identity"]
    assert identity["processor_key"] == _V2_KEY
    assert identity["processor_version"] == _V2_VERSION
    assert identity["processor"] == "prepare_source_v2"


def test_the_role_expectation_is_the_evidence_triple_not_the_pin(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """AC2: parity derives its role expectation from the accepted evidence."""
    assert check.PINNED_PROCESSOR == "prepare_source", "the historical pin still exists"
    monkeypatch.setattr(
        check, "declared_registration", lambda _root: (_V2_KEY, _V2_VERSION)
    )
    report = _run_with_facts(tmp_path, monkeypatch, _probe_facts_with())
    document = check.release_identity_document(report)
    request = _parity_request(evidence=document)
    manifest = check.parity_manifest(request)
    assert manifest["processor"] == "prepare_source_v2"
    assert manifest["processor_key"] == _V2_KEY
    assert manifest["processor_version"] == _V2_VERSION


def test_a_stale_callable_in_new_evidence_cannot_produce_a_live_verdict(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """AC4.9 at the parity boundary: evidence naming the v1 callable is refused.

    This is the behavioural no-fallback assertion. The pinned declaration resolves
    ``prepare_source_v2`` for ``theiss_v1`` version 2, so an evidence document whose
    ``identity.processor`` is ``prepare_source`` describes a candidate that fell back
    to the old callable. Such a document must not yield a passing live verdict: both
    roles report ``prepare_source`` (internally consistent) and the verdict is still
    refused for the processor/callable mismatch, because the expectation is the
    verified triple, not the evidence's own claim about one role.

    The positive control below proves the refusal is the callable and not the whole
    document being unreadable: the same document carrying ``prepare_source_v2``
    passes the processor gate.
    """
    monkeypatch.setattr(
        check, "declared_registration", lambda _root: (_V2_KEY, _V2_VERSION)
    )
    report = _run_with_facts(tmp_path, monkeypatch, _probe_facts_with())
    shipped = check.release_identity_document(report)
    # The shipped evidence names the v2 callable the declaration resolves.
    assert shipped["identity"]["processor"] == "prepare_source_v2"

    # Model the candidate's own accepted evidence at the request's artifact id, so
    # the refusal cannot come from the artefact identity: only the callable differs.
    evidence = {
        **shipped,
        "identity": {**shipped["identity"], "artifact_id": "art-candidate"},
    }
    request = _parity_request(evidence=evidence)
    assert check.parity_preflight(request) is None, (
        "the refusal must be the gate, not the preflight"
    )
    manifest = check.parity_manifest(request)

    def role(callable_name: str, name: str) -> dict[str, object]:
        return _role_evidence(
            processor=callable_name,
            role=name,
            artifact_id=manifest["artifact_id"],
            artifact_sha256=manifest["sha256"],
            version=str(manifest["version"]),
        )

    # The pinned registration does not resolve the v1 callable; the v2 one it does.
    assert check.declared_callable(_V2_KEY, _V2_VERSION) != "prepare_source"
    assert check.declared_callable(_V2_KEY, _V2_VERSION) == "prepare_source_v2"

    stale = {
        **evidence,
        "identity": {**evidence["identity"], "processor": "prepare_source"},
    }
    assert (
        check.parity_manifest(_parity_request(evidence=stale))["processor"]
        == "prepare_source"
    )
    spy = DockerSpy({
        "api": role("prepare_source", "api"),
        "worker": role("prepare_source", "worker"),
    })
    refused = check.run_role_parity(_parity_request(evidence=stale), collect=spy)
    # Evidence whose callable its own registration does not resolve cannot qualify a
    # live verdict: the preflight refuses it before any Docker work, so a fallback to
    # the old callable never reaches a comparison at all.
    assert refused.outcome is check.ParityRun.PREFLIGHT_REFUSED
    assert refused.preflight is check.ParityPreflight.PROCESSOR_MISMATCH
    assert spy.calls == [], "the refusal must precede any Docker work"

    # Positive control: the identical document with the resolved callable passes the
    # preflight and the processor-aware comparison, so the refusal above is the
    # callable and nothing else.
    assert check.parity_preflight(_parity_request(evidence=evidence)) is None
    control = check.compare_role_reports(
        role("prepare_source_v2", "api"),
        role("prepare_source_v2", "worker"),
        manifest,
    )
    assert control["ok"] is True
    assert check.RoleParityFailure.PROCESSOR_MISMATCH.value not in control["reasons"]


def test_a_reintroduced_pin_as_the_role_expectation_is_refused(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """AC4.9 at the release boundary: a candidate whose registration resolves the pin fails.

    If ``PINNED_PROCESSOR`` were reintroduced as the release expectation, a checkout
    declaring version 2 would be judged against ``prepare_source``. This test makes
    that observable: with the pinned historical callable as the declared expectation,
    a real v2 candidate is refused while the v2 callable is resolved for version 2.
    It fails the instant a gate decides on ``PINNED_PROCESSOR`` rather than on the
    resolved triple, because the two disagree here by construction.
    """
    assert check.PINNED_PROCESSOR == "prepare_source"
    assert check.declared_callable(_V2_KEY, _V2_VERSION) == "prepare_source_v2"
    # Stage 4 expects the callable the declaration resolves for version 2, so the
    # historical pin can never satisfy a v2 candidate.
    report = _run_with_facts(
        tmp_path,
        monkeypatch,
        _probe_facts_with(callable_name="prepare_source"),
    )
    detail = _text(_stage(report, check.ReleaseStage.IMPORT_PROBE), "detail")
    assert report["verdict"] != "ok"
    assert "processor callable" in detail and "prepare_source_v2" in detail
    accepted = _stage(
        _run_with_facts(tmp_path / "v2", monkeypatch, _probe_facts_with()),
        check.ReleaseStage.IMPORT_PROBE,
    )
    assert accepted["status"] == "ok"
    assert accepted["processor"] == "prepare_source_v2"


def test_incomplete_processor_identity_is_refused_before_docker() -> None:
    """AC3/4.10: old evidence without the triple cannot qualify a new live verdict.

    The 045/046 documents predate the verified triple. Such a document stays
    readable -- it still parses and its resource identities still validate -- but
    parity refuses it *before* Docker because judging the roles would need a
    callable expectation nobody verified.
    """
    legacy = _evidence_document()
    for field in ("processor", "processor_key", "processor_version"):
        legacy["identity"].pop(field)  # type: ignore[union-attr]
    assert "processor" not in legacy["identity"], "the 045/046 shape has no triple"
    spy = DockerSpy()
    outcome = check.run_role_parity(_parity_request(evidence=legacy), collect=spy)
    assert outcome.outcome == "preflight_refused"
    assert outcome.preflight is check.ParityPreflight.PROCESSOR_EVIDENCE_MISSING
    assert spy.calls == [], "the refusal must precede any Docker work"


def test_installed_manifest_bytes_must_equal_the_pinned_manifest(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """AC1: a divergent installed manifest is refused while resource checks hold."""
    monkeypatch.setattr(
        check, "declared_registration", lambda _root: (_V2_KEY, _V2_VERSION)
    )
    report = _run_with_facts(
        tmp_path, monkeypatch, _probe_facts_with(manifest_digest="0" * 64)
    )
    assert report["verdict"] != "ok"
    probe = _stage(report, check.ReleaseStage.IMPORT_PROBE)
    assert "manifest" in _text(probe, "detail")
    # The exact resource checks are still enforced: the same six roles, real digests.
    assert set(probe["resource_sha256"]) == SIX_RESOURCE_FILES
