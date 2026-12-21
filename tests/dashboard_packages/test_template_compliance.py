"""Mandatory common Template Compliance matrix for every registered package.

This module is the registry-parameterized gate that the ``template-compliance``
Makefile target runs alongside focused existing suites. Every test is bounded
and uses tiny deterministic fixtures; one session fixture builds the real
project wheel once from a temporary copy, unpacks it into an isolated
``site-packages`` and probes both registered releases from that installed
location. The operator-gated, explicitly deselected ``release`` harness remains
separate (B2).

The off-by-default ``compliance_control`` fixture reads
``MKOBI_TEMPLATE_COMPLIANCE_CONTROL`` (only passed into the container by
``template-compliance --negative-control <class>``) and injects an in-memory or
temporary fault so the mandatory command fails deliberately.
"""

from __future__ import annotations

import ast
import csv
import fnmatch
import gzip
import io
import json
import os
import re
import shutil
import subprocess
import sys
import sysconfig
import tomllib
import zipfile
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, replace
from importlib.resources import files as resource_files
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select, text

from mkobi.dashboard_packages import registry
from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.dashboard_packages.release import (
    release_identifier,
    validated_release_identifier,
)
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.models.dashboard_package import DashboardPackageApplyRequest
from mkobi.models.enums import (
    ErrorCode,
    IngestionBatchStatus as State,
    OverlapLevel,
    PackageAppendPolicy,
)
from mkobi.utils.exceptions import AppException
from tests.dashboard_packages import test_package_lifecycle as lifecycle
from tests.template_release_support import (
    DEMO_RELEASE_ID,
    THEISS_RELEASE_ID,
    release_id_for_key,
)

package_env = lifecycle.package_env

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
REGISTERED_KEYS = tuple(registry.trusted_packages())
FORBIDDEN_PACKAGE_IMPORTS = (
    "mkobi.api",
    "mkobi.db",
    "mkobi.workers",
    "mkobi.core.task_queue",
    "mkobi.services",
    "mkobi.main",
    "mkobi.app",
)
CONTROL_ENV = "MKOBI_TEMPLATE_COMPLIANCE_CONTROL"
CONTROL_CLASSES = (
    "missing-resource",
    "malformed-resource",
    "unsupported-capability",
    "rejected-hook",
    "forbidden-dependency",
    "unbound-provisioning",
)

#: Extra files scanned by the transitive dependency guard; only the deliberate
#: negative control populates it (with a temporary file).
_EXTRA_DEPENDENCY_SCAN_PATHS: list[Path] = []


# ---------------------------------------------------------------------------
# Installed resource views and source payload helpers
# ---------------------------------------------------------------------------


class _ResourceEntry:
    """Minimal installed-resource entry exposing ``read_text``."""

    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read_text(self, encoding: str = "utf-8") -> str:
        return self._payload.decode(encoding)


class _ResourceDirectory:
    """An installed directory holding only the packaged resource files."""

    def __init__(
        self, payloads: dict[str, bytes], *, absent: frozenset[str] = frozenset()
    ) -> None:
        self._payloads = payloads
        self._absent = absent

    def joinpath(self, name: str) -> _ResourceEntry:
        if name in self._absent or name not in self._payloads:
            raise FileNotFoundError(name)
        return _ResourceEntry(self._payloads[name])


def _install_resource_directory(
    monkeypatch: pytest.MonkeyPatch,
    payloads: dict[str, bytes],
    *,
    absent: frozenset[str] = frozenset(),
) -> None:
    monkeypatch.setattr(
        registry,
        "files",
        lambda package: _ResourceDirectory(payloads, absent=absent),
    )


def _install_demo_resource_directory(
    monkeypatch: pytest.MonkeyPatch,
    payloads: dict[str, bytes],
    *,
    absent: frozenset[str] = frozenset(),
) -> None:
    """Scope a deliberate Demo fault to the Demo package only."""
    original = registry.files
    demo_anchor = registry.trusted_packages()["demo"].anchor

    def scoped(package: str) -> Any:
        if package != demo_anchor:
            return original(package)
        return _ResourceDirectory(payloads, absent=absent)

    monkeypatch.setattr(registry, "files", scoped)


def _package_source_payloads(key: str) -> dict[str, bytes]:
    """Read the real packaged source files without going through ``registry.files``."""
    anchor = registry.trusted_packages()[key]
    root = resource_files(anchor.anchor)
    manifest = json.loads(
        root.joinpath(anchor.manifest_file).read_text(encoding="utf-8")
    )
    names = {anchor.manifest_file, *manifest["files"].values()}
    return {
        name: root.joinpath(name).read_text(encoding="utf-8").encode("utf-8")
        for name in sorted(names)
    }


# ---------------------------------------------------------------------------
# Deliberate negative-control seam (off by default)
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def compliance_control(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Inject one deliberate candidate-side fault when a control class is set."""
    value = os.environ.get(CONTROL_ENV, "")
    if not value:
        return
    if value not in CONTROL_CLASSES:
        pytest.fail(f"Unknown template compliance control: {value!r}")

    if value == "missing-resource":
        payloads = _package_source_payloads("demo")
        _install_demo_resource_directory(
            monkeypatch, payloads, absent=frozenset({"metrics.json"})
        )
    elif value == "malformed-resource":
        payloads = _package_source_payloads("demo")
        payloads["charts.json"] = b"["
        _install_demo_resource_directory(monkeypatch, payloads)
    elif value == "unsupported-capability":
        payloads = _package_source_payloads("demo")
        manifest = json.loads(payloads["manifest.json"])
        manifest["required_capabilities"] = ["unsupported_capability"]
        payloads["manifest.json"] = json.dumps(manifest).encode("utf-8")
        _install_demo_resource_directory(monkeypatch, payloads)
    elif value == "rejected-hook":
        anchor = registry.trusted_packages()["demo"]

        def rejecting(_definition: DashboardPackageDefinition) -> None:
            raise ValueError("deliberate rejected hook")

        monkeypatch.setitem(
            registry.TRUSTED_PACKAGES, "demo", replace(anchor, validate=rejecting)
        )
    elif value == "forbidden-dependency":
        probe = tmp_path / "injected_forbidden_dependency.py"
        probe.write_text("import mkobi.api\n", encoding="utf-8")
        monkeypatch.setattr(
            sys.modules[__name__], "_EXTRA_DEPENDENCY_SCAN_PATHS", [probe]
        )
    elif value == "unbound-provisioning":
        from mkobi.services.dashboard_service import DashboardService

        monkeypatch.setattr(
            DashboardService,
            "create_dashboard",
            lambda *args, **kwargs: None,
            raising=False,
        )


# ---------------------------------------------------------------------------
# Built-wheel installed artifact proof (task 503)
# ---------------------------------------------------------------------------

_WHEEL_BUILD_SCRIPT = """\
import sys

for entry in reversed(sys.argv[1:-1]):
    sys.path.insert(0, entry)
from setuptools import build_meta

print(build_meta.build_wheel(sys.argv[-1]))
"""

_INSTALLED_PROBE_SCRIPT = """\
import json
import sys
from importlib.metadata import distribution
from importlib.resources import files
from pathlib import Path

installed = Path(sys.argv[1]).resolve()
source_root = Path(sys.argv[2]).resolve()
extra_paths = [Path(value).resolve() for value in sys.argv[3:]]
sys.path[:] = [str(installed), *(str(path) for path in extra_paths), *sys.path]

for entry in sys.path:
    candidate = Path(entry or ".").resolve()
    if candidate == source_root or source_root in candidate.parents:
        raise SystemExit(f"source checkout remains on sys.path: {candidate}")


def under_installed(path):
    resolved = Path(path).resolve()
    if resolved != installed and installed not in resolved.parents:
        raise SystemExit(f"path outside installed artifact: {resolved}")
    return str(resolved)


import mkobi
from mkobi.dashboard_packages import registry

distribution_root = under_installed(distribution("mkobi").locate_file(""))
module_files = {
    "mkobi": [under_installed(path) for path in mkobi.__path__],
    "registry": under_installed(registry.__file__),
}
releases = {}
for key in sorted(registry.trusted_packages()):
    release = registry.load_package_release(key)
    anchor = registry.trusted_packages()[key]
    root = files(anchor.anchor)
    resources = {"manifest.json": under_installed(root.joinpath("manifest.json"))}
    for filename in sorted(release.manifest.files.model_dump().values()):
        resources[filename] = under_installed(root.joinpath(filename))
    releases[key] = {
        "digest": release.digest,
        "manifest_version": release.manifest.version,
        "processor_key": release.processor_key,
        "processor_version": release.processor_version,
        "resources": resources,
    }

print(
    json.dumps(
        {
            "distribution_root": distribution_root,
            "module_files": module_files,
            "releases": releases,
        }
    )
)
"""


@dataclass(frozen=True, slots=True)
class BuiltWheelArtifact:
    """One real project wheel and its isolated unpacked installation."""

    wheel: Path
    installed: Path


def _site_packages() -> tuple[Path, ...]:
    """Return the current environment's site-packages roots for the probes."""
    paths = sysconfig.get_paths()
    roots: list[Path] = []
    for key in ("purelib", "platlib"):
        value = paths.get(key)
        if value:
            root = Path(value).resolve()
            if root not in roots:
                roots.append(root)
    return tuple(roots)


def _isolated_env() -> dict[str, str]:
    """Return a subprocess environment with package indexes and proxies off."""
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env["PIP_NO_INDEX"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    env["UV_OFFLINE"] = "1"
    return env


@pytest.fixture(scope="session")
def built_wheel_artifact(
    tmp_path_factory: pytest.TempPathFactory,
) -> BuiltWheelArtifact:
    """Build the real wheel once from a temporary copy and unpack it isolated."""
    project = tomllib.loads(
        (REPOSITORY_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    expected_name = (
        f"{project['project']['name']}-{project['project']['version']}-py3-none-any.whl"
    )
    workspace = tmp_path_factory.mktemp("built-wheel")
    source_copy = workspace / "source"
    source_copy.mkdir()
    shutil.copy2(REPOSITORY_ROOT / "pyproject.toml", source_copy / "pyproject.toml")
    shutil.copy2(REPOSITORY_ROOT / "README.md", source_copy / "README.md")
    shutil.copytree(
        REPOSITORY_ROOT / "src",
        source_copy / "src",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    wheel_dir = workspace / "wheel"
    wheel_dir.mkdir()

    command = [
        sys.executable,
        "-S",
        "-B",
        "-E",
        "-c",
        _WHEEL_BUILD_SCRIPT,
        *(str(path) for path in _site_packages()),
        str(wheel_dir),
    ]
    built = subprocess.run(
        command,
        cwd=source_copy,
        env=_isolated_env(),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert built.returncode == 0, (
        f"real wheel build failed (exit {built.returncode}):\n"
        f"{built.stdout}\n{built.stderr}"
    )
    wheels = sorted(wheel_dir.glob("*.whl"))
    assert [wheel.name for wheel in wheels] == [expected_name], (
        built.stdout,
        built.stderr,
    )
    wheel = wheels[0]
    with zipfile.ZipFile(wheel) as archive:
        members = frozenset(archive.namelist())
        for key in REGISTERED_KEYS:
            manifest_name = f"mkobi/dashboard_packages/{key}/manifest.json"
            assert manifest_name in members
            manifest = json.loads(archive.read(manifest_name).decode("utf-8"))
            for filename in manifest["files"].values():
                member = f"mkobi/dashboard_packages/{key}/{filename}"
                assert member in members, f"wheel omits {member}"
        installed = workspace / "site-packages"
        installed.mkdir()
        archive.extractall(installed)
    if os.environ.get(CONTROL_ENV) == "missing-resource":
        # The deliberate missing-resource control also removes this resource
        # from the extracted install so the installed probe fails explicitly.
        (installed / "mkobi/dashboard_packages/demo/metrics.json").unlink()
    return BuiltWheelArtifact(wheel=wheel, installed=installed)


def _run_installed_probe(
    installed: Path,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    """Run the same installed-artifact load in an isolated interpreter."""
    command = [
        sys.executable,
        "-S",
        "-B",
        "-E",
        "-c",
        _INSTALLED_PROBE_SCRIPT,
        str(installed),
        str((REPOSITORY_ROOT / "src").resolve()),
        *(str(path) for path in _site_packages()),
    ]
    return subprocess.run(
        command,
        cwd=cwd,
        env=_isolated_env(),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_built_wheel_isolated_imports_and_resources(
    built_wheel_artifact: BuiltWheelArtifact,
    tmp_path: Path,
) -> None:
    """The built wheel loads Theiss and Demo only from its isolated install."""
    probe = _run_installed_probe(built_wheel_artifact.installed, tmp_path)
    assert probe.returncode == 0, f"{probe.stdout}\n{probe.stderr}"
    evidence = json.loads(probe.stdout)
    installed = built_wheel_artifact.installed.resolve()
    assert Path(evidence["distribution_root"]).is_relative_to(installed)
    assert Path(evidence["module_files"]["registry"]).is_relative_to(installed)
    assert evidence["module_files"]["mkobi"]
    assert all(
        Path(path).is_relative_to(installed)
        for path in evidence["module_files"]["mkobi"]
    )
    assert set(evidence["releases"]) == set(REGISTERED_KEYS)
    for key in REGISTERED_KEYS:
        release = registry.load_package_release(key)
        found = evidence["releases"][key]
        assert found["digest"] == release.digest
        assert found["manifest_version"] == release.manifest.version
        assert found["processor_key"] == release.processor_key
        assert found["processor_version"] == release.processor_version
        assert set(found["resources"]) == {
            "manifest.json",
            *release.manifest.files.model_dump().values(),
        }
        assert all(
            Path(path).is_relative_to(installed) for path in found["resources"].values()
        )


def test_built_wheel_missing_installed_resource_fails_same_probe(
    built_wheel_artifact: BuiltWheelArtifact,
    tmp_path: Path,
) -> None:
    """A declared resource missing from the installed artifact fails explicitly."""
    damaged = tmp_path / "damaged-site-packages"
    damaged.mkdir()
    with zipfile.ZipFile(built_wheel_artifact.wheel) as archive:
        archive.extractall(damaged)
    missing = damaged / "mkobi" / "dashboard_packages" / "demo" / "metrics.json"
    assert missing.is_file()
    missing.unlink()

    probe = _run_installed_probe(damaged, tmp_path)
    diagnostic = f"{probe.stdout}\n{probe.stderr}"
    assert probe.returncode != 0, diagnostic
    assert "metrics.json" in diagnostic
    assert "demo" in diagnostic
    assert "FileNotFoundError" in diagnostic or "No such file" in diagnostic


# ---------------------------------------------------------------------------
# Admission, installed layout, manifest controls and identity
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("key", REGISTERED_KEYS)
def test_registered_release_source_and_installed_layout_admission(
    key: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Every publishable release loads from source and a synthetic installation."""
    anchor = registry.trusted_packages()[key]
    assert anchor.key == key
    payloads = _package_source_payloads(key)
    manifest = registry.load_package_manifest(key)
    declared = {anchor.manifest_file, *manifest.files.model_dump().values()}
    assert set(payloads) == declared
    assert manifest.key == key

    project = tomllib.loads(
        (REPOSITORY_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    package_data = project["tool"]["setuptools"]["package-data"]
    assert package_data.get("*") == ["*.json"]
    find = project["tool"]["setuptools"]["packages"]["find"]
    assert find["where"] == ["src"]
    assert find["include"] == ["mkobi", "mkobi.*"]
    assert find["namespaces"] is True
    for filename in sorted(declared):
        assert any(
            fnmatch.fnmatch(filename, pattern) for pattern in package_data["*"]
        ), filename
        json.loads(payloads[filename].decode("utf-8"))

    release = registry.load_package_release(key)
    again = registry.load_package_release(key)
    assert release.key == key == release.manifest.key == anchor.key
    assert release.processor_key == release.manifest.processor
    assert release.processor_version == release.manifest.processor_version
    assert release.manifest.append_policy is PackageAppendPolicy.DATE_ONLY
    assert re.fullmatch(r"[0-9a-f]{64}", release.digest)
    assert release.digest == again.digest
    assert release.definition.model_dump(mode="json") == again.definition.model_dump(
        mode="json"
    )
    assert release.preprocessor is again.preprocessor
    assert sorted(release.definition.manifest.files.model_dump().values()) == sorted(
        manifest.files.model_dump().values()
    )

    layout_root = tmp_path / "site-packages" / "installed_package"
    layout_root.mkdir(parents=True)
    for filename, data in payloads.items():
        (layout_root / filename).write_bytes(data)
    monkeypatch.chdir(tmp_path)
    reads: list[str] = []

    class _RecordingLayout:
        def joinpath(self, name: str) -> Path:
            reads.append(name)
            return layout_root.joinpath(name)

    monkeypatch.setattr(registry, "files", lambda package: _RecordingLayout())
    installed = registry.load_package_release(key)
    assert installed.digest == release.digest
    assert installed.definition.model_dump(
        mode="json"
    ) == release.definition.model_dump(mode="json")
    assert set(reads) == declared


@pytest.mark.parametrize("key", REGISTERED_KEYS)
def test_registered_release_missing_or_malformed_resource_is_refused(
    key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A missing declared file or malformed JSON refuses admission without partial load."""
    payloads = _package_source_payloads(key)
    manifest = json.loads(payloads["manifest.json"])
    declared = sorted(payloads)
    declared_resources = sorted(manifest["files"].values())

    for missing in declared:
        _install_resource_directory(monkeypatch, payloads, absent=frozenset({missing}))
        with pytest.raises(FileNotFoundError, match=re.escape(missing)):
            registry.load_package_release(key)

    for filename in declared_resources:
        malformed = dict(payloads)
        malformed[filename] = b"["
        _install_resource_directory(monkeypatch, malformed)
        with pytest.raises(json.JSONDecodeError):
            registry.load_package_release(key)


@pytest.mark.parametrize("key", REGISTERED_KEYS)
def test_registered_release_manifest_capability_and_processor_controls(
    key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Capabilities, processors and APPEND declarations refuse with attributable causes."""
    anchors = registry.trusted_packages()
    other_processor = next(
        processor
        for other in anchors.values()
        if other.key != key
        for processor in other.processors
    )
    original_payloads = _package_source_payloads(key)
    original_manifest = json.loads(original_payloads["manifest.json"])

    def install(mutate: Any) -> None:
        manifest = json.loads(json.dumps(original_manifest))
        mutate(manifest)
        payloads = dict(original_payloads)
        payloads["manifest.json"] = json.dumps(manifest).encode("utf-8")
        _install_resource_directory(monkeypatch, payloads)

    def unknown_capability(manifest: dict[str, Any]) -> None:
        manifest["required_capabilities"] = [
            *manifest["required_capabilities"],
            "unsupported_capability",
        ]

    install(unknown_capability)
    with pytest.raises(ValidationError, match="unsupported_capability"):
        registry.load_package_release(key)

    def duplicate_capability(manifest: dict[str, Any]) -> None:
        existing = list(manifest["required_capabilities"])
        manifest["required_capabilities"] = [existing[0], existing[0], *existing[1:]]

    install(duplicate_capability)
    with pytest.raises(ValidationError, match="Duplicate required capabilities"):
        registry.load_package_release(key)

    def unowned_processor(manifest: dict[str, Any]) -> None:
        manifest["processor"] = other_processor

    install(unowned_processor)
    with pytest.raises(
        ValueError,
        match=re.escape(
            f"Processor {other_processor!r} is not registered for package {key!r}"
        ),
    ):
        registry.load_package_release(key)

    def unknown_processor(manifest: dict[str, Any]) -> None:
        manifest["processor"] = "unregistered_processor_v1"

    install(unknown_processor)
    with pytest.raises(ValueError, match="Unknown trusted preprocessor"):
        registry.load_package_release(key)

    def unknown_processor_version(manifest: dict[str, Any]) -> None:
        manifest["processor_version"] = 99

    install(unknown_processor_version)
    with pytest.raises(ValueError, match="Unknown trusted preprocessor version"):
        registry.load_package_release(key)

    def missing_append_policy(manifest: dict[str, Any]) -> None:
        manifest.pop("append_policy", None)

    install(missing_append_policy)
    with pytest.raises(
        ValueError,
        match=re.escape(f"Package {key!r} must declare an APPEND policy"),
    ):
        registry.load_package_release(key)

    def reserved_full_key(manifest: dict[str, Any]) -> None:
        manifest["append_policy"] = "full_key"

    install(reserved_full_key)
    with pytest.raises(
        ValidationError,
        match="APPEND policy 'full_key' is not supported in this release",
    ):
        registry.load_package_release(key)


@pytest.mark.parametrize("key", REGISTERED_KEYS)
def test_registered_release_rejected_hook_is_attributable(
    key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rejecting reviewed hook is wrapped with the package key and reason."""
    anchor = registry.trusted_packages()[key]

    def rejecting(_definition: DashboardPackageDefinition) -> None:
        raise ValueError("deliberate rejected hook")

    monkeypatch.setitem(
        registry.TRUSTED_PACKAGES, key, replace(anchor, validate=rejecting)
    )
    with pytest.raises(
        ValueError,
        match=re.escape(f"Package {key!r} validation failed: deliberate rejected hook"),
    ):
        registry.load_package_release(key)


@pytest.mark.parametrize("key", [k for k in REGISTERED_KEYS if k != "theiss"])
def test_non_theiss_registered_release_is_distinct_from_theiss(key: str) -> None:
    """A second release uses different fields, grain and measures without Theiss data."""
    theiss = registry.load_package_release("theiss")
    release = registry.load_package_release(key)
    assert release.manifest.key != theiss.manifest.key
    assert release.digest != theiss.digest
    assert release.definition.processing.base_grain != (
        theiss.definition.processing.base_grain
    )
    assert {measure.id for measure in release.definition.metrics.measures}.isdisjoint({
        measure.id for measure in theiss.definition.metrics.measures
    })
    assert release.definition.model_dump(mode="json") != theiss.definition.model_dump(
        mode="json"
    )

    if key == "demo":
        serialized = json.dumps(release.definition.model_dump(mode="json"))
        for token in (
            "RtgPerSum",
            "StandRtgPerSum",
            "SalesRtgPerSum",
            "StandSalesRtgPerSum",
            "duration_seconds",
            "entity_scope_v2",
            "competitor",
            "theiss",
        ):
            assert token not in serialized
        assert release.definition.metrics.duration_families == []
        assert release.definition.metrics.duration_scale_seconds is None
        assert release.definition.processing.eligibility_field is None
        assert release.definition.processing.channel_suffix is None
        assert release.processor_key == "demo_v1"
        assert release.manifest.version == "1.0.0"


def _module_level_dict_literal(tree: ast.Module, name: str) -> ast.Dict:
    for node in tree.body:
        targets: list[str] = []
        value: ast.expr | None = None
        if isinstance(node, ast.Assign):
            targets = [
                target.id for target in node.targets if isinstance(target, ast.Name)
            ]
            value = node.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.value is not None
        ):
            targets = [node.target.id]
            value = node.value
        else:
            continue
        if name in targets and isinstance(value, ast.Dict):
            return value
    raise AssertionError(f"{name} dict literal not found in registry.py")


def test_registered_release_projection_identities_are_unique() -> None:
    """Registration and projection identities are unique with no duplicate literal keys."""
    from mkobi.db.template_release_projection import registered_release_rows

    anchors = registry.trusted_packages()
    releases = {key: registry.load_package_release(key) for key in anchors}
    rows = registered_release_rows()
    assert len(rows) == len(anchors)
    assert [row["package_key"] for row in rows] == list(anchors)
    by_key = {row["package_key"]: row for row in rows}
    ids: set[str] = set()
    versions: set[tuple[str, str]] = set()
    digests: set[str] = set()
    for key, release in releases.items():
        assert release.key == anchors[key].key == key == release.manifest.key
        expected_id = release_identifier(
            release.manifest.key,
            release.manifest.schema_version,
            release.manifest.version,
            release.digest,
        )
        assert validated_release_identifier(release) == expected_id
        assert str(expected_id) not in ids
        ids.add(str(expected_id))
        version_key = (release.manifest.key, release.manifest.version)
        assert version_key not in versions
        versions.add(version_key)
        assert release.digest not in digests
        digests.add(release.digest)
        row = by_key[key]
        assert row["id"] == expected_id
        assert row["schema_version"] == release.manifest.schema_version
        assert row["version"] == release.manifest.version
        assert row["processor_key"] == release.processor_key
        assert row["processor_version"] == release.processor_version
        assert row["release_digest"] == release.digest
        assert row["definition"]["manifest"]["append_policy"] == "date_only"

    copied = registry.trusted_packages()
    copied.pop(next(iter(copied)))
    assert set(registry.trusted_packages()) == set(anchors)

    registry_tree = ast.parse(
        (REPOSITORY_ROOT / "src/mkobi/dashboard_packages/registry.py").read_text(
            encoding="utf-8"
        )
    )
    for name, expected_size in (
        ("TRUSTED_PACKAGES", len(anchors)),
        ("_PROCESSORS", len(registry._PROCESSORS)),
    ):
        literal = _module_level_dict_literal(registry_tree, name)
        keys = [ast.dump(key) for key in literal.keys if key is not None]
        assert len(keys) == expected_size, name
        assert len(keys) == len(set(keys)), f"duplicate literal keys in {name}"


# ---------------------------------------------------------------------------
# Architecture: package dependency direction and shared preparation leaves
# ---------------------------------------------------------------------------


def _module_name_for(path: Path, source_root: Path) -> str | None:
    try:
        relative = path.resolve().relative_to(source_root.resolve())
    except ValueError:
        return None
    parts = list(relative.with_suffix("").parts)
    if not parts:
        return None
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) or None


def _imported_module_names(
    path: Path,
    module_name: str | None,
    *,
    include_from_members: bool = True,
) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    package_parts: list[str] | None = None
    if module_name:
        if path.name == "__init__.py":
            package_parts = module_name.split(".")
        else:
            package_parts = module_name.split(".")[:-1]
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            base = module
            if node.level:
                if package_parts is None:
                    resolved = [*module.split(".")] if module else []
                else:
                    keep = len(package_parts) - (node.level - 1)
                    prefix = package_parts[:keep] if keep > 0 else []
                    resolved = [
                        *prefix,
                        *(module.split(".") if module else []),
                    ]
                base = ".".join(part for part in resolved if part)
            if base:
                names.add(base)
            if include_from_members:
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    candidate = f"{base}.{alias.name}" if base else alias.name
                    names.add(candidate)
    return names


def _assert_no_forbidden_imports(
    scan_paths: list[Path], module_files: dict[str, Path]
) -> None:
    violations: list[str] = []

    def forbidden(name: str) -> bool:
        return any(
            name == prefix or name.startswith(f"{prefix}.")
            for prefix in FORBIDDEN_PACKAGE_IMPORTS
        )

    for path in scan_paths:
        module_name = _module_name_for(path, REPOSITORY_ROOT / "src")
        queue: deque[str] = deque(_imported_module_names(path, module_name))
        visited: set[str] = set()
        while queue:
            name = queue.popleft()
            if name in visited:
                continue
            visited.add(name)
            if forbidden(name):
                violations.append(f"{path}: {name}")
                continue
            local = module_files.get(name)
            if local is not None:
                local_name = _module_name_for(local, REPOSITORY_ROOT / "src")
                for imported in _imported_module_names(local, local_name):
                    if imported not in visited:
                        queue.append(imported)
    assert not violations, "Forbidden package imports:\n" + "\n".join(
        sorted(set(violations))
    )


def assert_no_forbidden_package_imports() -> None:
    """Transitive package imports never reach routes, ORM, queue or service layers.

    Single owner for the trusted-package forbidden-import guard: the owner test
    below and the delegated resource-contract test both call this function. The
    deliberate ``forbidden-dependency`` control adds its temporary probe through
    ``_EXTRA_DEPENDENCY_SCAN_PATHS``.
    """
    source_root = REPOSITORY_ROOT / "src"
    package_root = source_root / "mkobi" / "dashboard_packages"
    package_paths = sorted(package_root.rglob("*.py"))
    assert package_paths
    module_files = {
        name: path
        for path in sorted(source_root.rglob("*.py"))
        if (name := _module_name_for(path, source_root)) is not None
    }
    _assert_no_forbidden_imports(
        [*package_paths, *_EXTRA_DEPENDENCY_SCAN_PATHS], module_files
    )


def assert_shared_preparation_imports_only_shared_package_leaves() -> None:
    """The shared batch path imports only shared package leaves, never Theiss.

    Single owner for the shared-preparation leaf guard, delegated to by
    ``tests/dashboard_packages/test_resource_contracts.py``.
    """
    path = (
        REPOSITORY_ROOT / "src" / "mkobi" / "data" / "processing" / "package_batch.py"
    )
    module_name = _module_name_for(path, REPOSITORY_ROOT / "src")
    names = _imported_module_names(path, module_name, include_from_members=False)
    assert not any(name.startswith("mkobi.dashboard_packages.theiss") for name in names)
    package_imports = {
        name for name in names if name.startswith("mkobi.dashboard_packages")
    }
    assert package_imports <= {
        "mkobi.dashboard_packages.declarations",
        "mkobi.dashboard_packages.models",
        "mkobi.dashboard_packages.registry",
    }, package_imports


def test_package_import_graph_never_reaches_application_layers() -> None:
    """Transitive package imports never reach routes, ORM, queue or service layers."""
    assert_no_forbidden_package_imports()


def test_shared_preparation_imports_only_shared_package_leaves() -> None:
    """The shared batch path imports only shared package leaves, never Theiss."""
    assert_shared_preparation_imports_only_shared_package_leaves()


# ---------------------------------------------------------------------------
# Registry-wide preparation witness and derived-coverage structural checks
# ---------------------------------------------------------------------------


def _sample_source_row(processing: Any) -> dict[str, str]:
    """Build one valid source row from a package's own processing declaration."""
    from mkobi.models.enums import PackageParser

    row: dict[str, str] = {}
    for item in processing.fields:
        if item.parser == PackageParser.DATE:
            value = "2024-01-03"
        elif item.parser == PackageParser.DECIMAL:
            value = f"1{processing.decimal_separator}5" if item.required else ""
        elif item.parser == PackageParser.ELIGIBILITY:
            value = processing.eligibility_value or "yes"
        else:
            value = "Value"
        row[item.source] = value
    return row


def _registered_batch_input(
    definition: Any, row: dict[str, str], tmp_path: Path, *, members: int = 2
) -> tuple[Any, Any, Any]:
    from mkobi.config import ManagedBatchSettings
    from mkobi.models.dashboard_package import (
        DashboardPackageBinding,
        DashboardPackageRuntimeIds,
        definition_fingerprints,
    )
    from mkobi.models.enums import FileExtensionEnum
    from mkobi.models.ingestion_batch import (
        BatchAdmission,
        BatchMemberDeclaration,
        ExecutionClaim,
        FrozenBatchContext,
        execution_policy_snapshot,
    )
    from mkobi.utils.batch_staging import BatchStaging

    fingerprint, data_fingerprint = definition_fingerprints(definition)
    manifest = definition.manifest
    graph_keys = {chart.stored_graph_key for chart in definition.charts}
    binding = DashboardPackageBinding(
        package_key=manifest.key,
        schema_version=manifest.schema_version,
        version=manifest.version,
        processor_key=manifest.processor,
        processor_version=manifest.processor_version,
        snapshot=definition,
        fingerprint=fingerprint,
        data_contract_fingerprint=data_fingerprint,
        definition_revision=1,
        runtime_ids=DashboardPackageRuntimeIds(
            graphs={key: uuid4() for key in graph_keys}
        ),
    )
    admission = BatchAdmission(
        id=uuid4(),
        context=FrozenBatchContext(
            dashboard_id=uuid4(),
            uploader_id=uuid4(),
            binding=binding,
            reset_epoch=0,
        ),
        members=tuple(
            BatchMemberDeclaration(
                id=uuid4(),
                ordinal=index,
                filename=f"member{index}.csv",
                extension=FileExtensionEnum.CSV,
            )
            for index in range(members)
        ),
        policy=execution_policy_snapshot(ManagedBatchSettings()),
    )
    claim = ExecutionClaim(batch_id=admission.id, generation=1, token=uuid4())
    staging = BatchStaging(tmp_path, admission.id)
    text = io.StringIO(newline="")
    writer = csv.DictWriter(
        text,
        fieldnames=list(row),
        delimiter=definition.processing.delimiter,
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerow(row)
    payload = text.getvalue().encode("utf-8")
    for member in admission.members:
        staging.create_parent(member.original_reference).write_bytes(payload)
    return admission, claim, staging


def _canonical_execution_counts(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """Count canonical-transformation executions across ``prepare_batch``."""
    import polars as pl

    counts = {"canonical": 0}
    original_collect = pl.LazyFrame.collect
    original_batches = pl.LazyFrame.collect_batches

    def record(frame: Any) -> None:
        plan = frame.explain()
        if "Csv" not in plan and "OPAQUE_PYTHON" in plan:
            counts["canonical"] += 1

    def counting_collect(self: Any, *args: Any, **kwargs: Any) -> Any:
        record(self)
        return original_collect(self, *args, **kwargs)

    def counting_batches(self: Any, *args: Any, **kwargs: Any) -> Any:
        record(self)
        return original_batches(self, *args, **kwargs)

    monkeypatch.setattr(pl.LazyFrame, "collect", counting_collect)
    monkeypatch.setattr(pl.LazyFrame, "collect_batches", counting_batches)
    return counts


def _single_pass_problems(counts: dict[str, int], member_count: int) -> list[str]:
    executed = counts.get("canonical", 0)
    if executed != member_count:
        return [
            "canonical transformation executed "
            f"{executed} times for {member_count} members"
        ]
    return []


def _derived_coverage_problems(definition: Any, columns: Sequence[str]) -> list[str]:
    """Compare canonical columns and chart references with the declaration."""
    processing = definition.processing
    declared = {
        item.field
        for item in processing.fields
        if item.field != processing.eligibility_field
    } | set(processing.derived_fields)
    observed = set(columns)
    problems: list[str] = []
    if observed != declared:
        problems.append(
            "canonical columns mismatch: "
            f"missing={sorted(declared - observed)} extra={sorted(observed - declared)}"
        )
    measure_fields = {
        measure.id: measure.field for measure in definition.metrics.measures
    }
    for chart in definition.charts:
        missing_dimensions = sorted(set(chart.dimensions) - observed)
        if missing_dimensions:
            problems.append(f"{chart.id}: missing dimensions {missing_dimensions}")
        for measure_id in chart.measure_ids:
            field = measure_fields.get(measure_id)
            if field is None or field not in observed:
                problems.append(f"{chart.id}: missing measure field {measure_id}")
    return problems


@pytest.mark.parametrize("key", REGISTERED_KEYS)
def test_registered_release_preparation_is_single_pass_with_derived_coverage(
    key: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every template transforms once per member and covers its declared fields."""
    import polars as pl

    from mkobi.config import ManagedBatchSettings
    from mkobi.data.processing.package_batch import prepare_batch

    release = registry.load_package_release(key)
    definition = release.definition
    row = _sample_source_row(definition.processing)
    canonical = release.preprocessor(pl.DataFrame([row]).lazy()).collect()
    assert canonical.height == 1
    assert _derived_coverage_problems(definition, canonical.columns) == []

    admission, claim, staging = _registered_batch_input(definition, row, tmp_path)
    counts = _canonical_execution_counts(monkeypatch)
    result = prepare_batch(
        admission, claim, staging, ManagedBatchSettings(chunk_rows=1)
    )
    assert _single_pass_problems(counts, len(admission.members)) == []
    assert counts["canonical"] == len(admission.members) == 2
    graph_keys = {chart.stored_graph_key for chart in definition.charts}
    assert (
        len(result.graphs)
        == len({graph.graph_id for graph in result.graphs})
        == len(graph_keys)
    )
    assert all(len(member.graphs) == len(graph_keys) for member in result.members)
    assert result.counts.source_rows == len(admission.members)
    assert result.counts.eligible_rows == len(admission.members)
    assert result.counts.excluded_rows == 0


@pytest.mark.parametrize("key", REGISTERED_KEYS)
def test_registry_structural_helpers_reject_injected_violations(key: str) -> None:
    """Negative control: missing derived coverage and replayed transforms fail."""
    release = registry.load_package_release(key)
    definition = release.definition
    processing = definition.processing
    declared_columns = [
        *(
            item.field
            for item in processing.fields
            if item.field != processing.eligibility_field
        ),
        *processing.derived_fields,
    ]
    assert _derived_coverage_problems(definition, declared_columns) == []
    assert _derived_coverage_problems(definition, declared_columns[:-1]) != []
    assert _single_pass_problems({"canonical": 2}, 1) != []
    assert _single_pass_problems({"canonical": 1}, 1) == []


def test_canonical_execution_counter_detects_replayed_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Negative control: executing the canonical plan twice fails single-pass."""
    import polars as pl

    counts = _canonical_execution_counts(monkeypatch)
    plan = pl.DataFrame({"value": [1]}).lazy().map_batches(lambda batch: batch)
    plan.collect()
    assert _single_pass_problems(counts, 1) == []
    plan.collect()
    assert _single_pass_problems(counts, 1) == [
        "canonical transformation executed 2 times for 1 members"
    ]


# ---------------------------------------------------------------------------
# Database, API and seeder unbound-provisioning guards
# ---------------------------------------------------------------------------


def _sqlstate(error: BaseException) -> str | None:
    current: object | None = error
    for _ in range(8):
        if current is None:
            return None
        state = getattr(current, "sqlstate", None) or getattr(current, "pgcode", None)
        if state:
            return str(state)
        current = getattr(current, "orig", None) or current.__cause__
    return None


async def _expect_sql_error(
    engine: Any, sql: str, params: dict[str, Any] | None = None
) -> tuple[BaseException, str | None]:
    with pytest.raises(Exception) as excinfo:
        async with engine.begin() as connection:
            await connection.execute(text(sql), params or {})
    return excinfo.value, _sqlstate(excinfo.value)


async def test_database_requires_installed_release_and_rejects_release_mutation(
    async_session_maker: Any,
) -> None:
    """The schema and repository refuse unbound rows and outside-apply release edits."""
    engine = async_session_maker.kw["bind"]
    marker = uuid4().hex
    names = {
        f"compliance-missing-{marker}",
        f"compliance-null-{marker}",
        f"compliance-unknown-{marker}",
        f"compliance-valid-{marker}",
        f"compliance-no-release-{marker}",
    }
    missing_name, null_name, unknown_name, valid_name, no_release_name = sorted(names)
    try:
        missing_error, missing_state = await _expect_sql_error(
            engine,
            "INSERT INTO dashboards (name) VALUES (:name)",
            {"name": missing_name},
        )
        assert missing_state == "23502"
        assert "template_release_id" in str(missing_error)

        null_error, null_state = await _expect_sql_error(
            engine,
            "INSERT INTO dashboards (name, template_release_id) VALUES (:name, NULL)",
            {"name": null_name},
        )
        assert null_state == "23502"
        assert "template_release_id" in str(null_error)

        unknown_error, unknown_state = await _expect_sql_error(
            engine,
            "INSERT INTO dashboards (name, template_release_id) VALUES (:name, :rid)",
            {"name": unknown_name, "rid": uuid4()},
        )
        assert unknown_state == "23503"
        assert "foreign key" in str(unknown_error).lower()

        valid_id = uuid4()
        async with engine.begin() as connection:
            release_id = await connection.scalar(
                text(
                    "SELECT id FROM dashboard_template_releases "
                    "WHERE package_key = 'theiss'"
                )
            )
            assert release_id is not None
            assert release_id == THEISS_RELEASE_ID
            await connection.execute(
                text(
                    "INSERT INTO dashboards (id, name, template_release_id) "
                    "VALUES (:id, :name, :rid)"
                ),
                {"id": valid_id, "name": valid_name, "rid": release_id},
            )

        update_error, update_state = await _expect_sql_error(
            engine,
            "UPDATE dashboards SET template_release_id = :rid WHERE id = :id",
            {"rid": uuid4(), "id": valid_id},
        )
        assert update_state == "23503"
        assert "foreign key" in str(update_error).lower()

        repo = DashboardRepository()
        async with async_session_maker() as db:
            with pytest.raises(AppException) as create_refusal:
                await repo.create(db, name=no_release_name)
            assert create_refusal.value.code == ErrorCode.VALIDATION_ERROR
            assert "template release" in create_refusal.value.detail
            await db.rollback()
            with pytest.raises(AppException) as update_refusal:
                await repo.update(valid_id, db, template_release_id=DEMO_RELEASE_ID)
            assert update_refusal.value.code == ErrorCode.VALIDATION_ERROR
            assert "package apply" in update_refusal.value.detail
            await db.rollback()

        async with engine.connect() as connection:
            stored = await connection.scalar(
                text("SELECT template_release_id FROM dashboards WHERE id = :id"),
                {"id": valid_id},
            )
            unbound = await connection.scalar(
                text("SELECT count(*) FROM dashboards WHERE name = :name"),
                {"name": no_release_name},
            )
        assert stored == THEISS_RELEASE_ID
        assert unbound == 0
    finally:
        async with engine.begin() as connection:
            for name in names:
                await connection.execute(
                    text("DELETE FROM dashboards WHERE name = :name"),
                    {"name": name},
                )


async def _owned_counts(maker: Any) -> dict[str, int]:
    from mkobi.db.models.access import DashboardAccess
    from mkobi.db.models.filters import Filter
    from mkobi.db.models.graphs import Graph
    from mkobi.db.models.layout import Layout
    from mkobi.db.models.processing_configs import ProcessingConfig

    async with maker() as db:
        return {
            model.__name__: int(
                await db.scalar(select(func.count()).select_from(model)) or 0
            )
            for model in (
                Dashboard,
                Layout,
                Graph,
                Filter,
                DashboardAccess,
                ProcessingConfig,
            )
        }


async def test_no_unbound_creation_api_or_callable(
    async_session_maker: Any,
) -> None:
    """Blank creation has no callable, no POST collection route and no update field."""
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    from mkobi.api.routes.dashboards import router as dashboard_router
    from mkobi.app import API_PREFIX
    from mkobi.main import app as application
    from mkobi.models.dashboard import DashboardUpdate
    from mkobi.services.dashboard_service import DashboardService

    assert not hasattr(DashboardService, "create_dashboard"), (
        "blank creation callable reintroduced on DashboardService"
    )
    assert "template_release_id" not in DashboardUpdate.model_fields
    assert "config" not in DashboardUpdate.model_fields
    with pytest.raises(ValidationError):
        DashboardUpdate.model_validate({
            "name": "Refused",
            "template_release_id": str(uuid4()),
        })

    collection_path = f"{API_PREFIX}/dashboards/"
    mounted = [
        route
        for route in application.routes
        if getattr(route, "path", None) == collection_path
    ]
    mounted_methods = {
        method for route in mounted for method in getattr(route, "methods", set())
    }
    assert "GET" in mounted_methods, mounted_methods
    assert "POST" not in mounted_methods, mounted_methods

    before = await _owned_counts(async_session_maker)
    minimal = FastAPI()
    minimal.include_router(dashboard_router)
    async with AsyncClient(
        transport=ASGITransport(app=minimal), base_url="http://test"
    ) as client:
        response = await client.post(
            "/dashboards/",
            json={
                "name": "Forged managed dashboard",
                "config": {
                    "graph_types": ["bar"],
                    "package_data_state": {"status": "empty", "reset_epoch": 0},
                },
            },
        )
    assert response.status_code == 405, response.text
    assert await _owned_counts(async_session_maker) == before

    repo = DashboardRepository()
    async with async_session_maker() as db:
        with pytest.raises(AppException) as refusal:
            await repo.update(uuid4(), db, template_release_id=uuid4())
    assert refusal.value.code == ErrorCode.VALIDATION_ERROR
    assert "package apply" in refusal.value.detail


async def test_seeder_provisions_only_release_bound_demo(
    package_env: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Seeder creation goes through package apply; refusal leaves no unbound row."""
    from sqlalchemy import delete

    from mkobi.config import get_config
    from mkobi.db.models.aggregated_data import AggregatedData
    from mkobi.db.models.filters import Filter
    from mkobi.db.models.ingestion_batch import IngestionBatch
    from mkobi.db.models.layout import Layout
    from mkobi.db.models.user import User
    from mkobi.db.seeders import demo_dashboard
    from mkobi.db.seeders.test_media_dash import ensure_test_media_dash
    from mkobi.services.dashboard_package_service import DashboardPackageService
    from mkobi.services.managed_dashboard_guard import package_binding

    maker, actor, _ = package_env
    async with maker() as db:
        user = await db.get(User, actor)
        assert user is not None
        user.is_active = True
        await db.commit()
    config = get_config().model_copy(deep=True)
    config.upload.temp_dir = str(tmp_path)
    monkeypatch.setattr(demo_dashboard, "get_config", lambda: config)

    async def deliver(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_service.ensure_batch_delivery", deliver
    )

    async def apply_failure(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("injected package apply failure")

    async with maker() as db:
        before_demo = await db.scalar(
            select(func.count()).select_from(Dashboard).where(Dashboard.name == "Demo")
        )
        before_actor = await db.scalar(
            select(func.count())
            .select_from(Dashboard)
            .where(Dashboard.created_by == actor)
        )
    try:
        with monkeypatch.context() as failing:
            failing.setattr(DashboardPackageService, "apply", apply_failure)
            with pytest.raises(RuntimeError, match="injected package apply failure"):
                await demo_dashboard.ensure_demo_dashboard(actor_user_id=actor)
            with pytest.raises(RuntimeError, match="injected package apply failure"):
                await ensure_test_media_dash(actor_user_id=actor)
        async with maker() as db:
            after_demo = await db.scalar(
                select(func.count())
                .select_from(Dashboard)
                .where(Dashboard.name == "Demo")
            )
            after_actor = await db.scalar(
                select(func.count())
                .select_from(Dashboard)
                .where(Dashboard.created_by == actor)
            )
        assert after_demo == before_demo
        assert after_actor == before_actor

        result = await demo_dashboard.ensure_demo_dashboard(actor_user_id=actor)
        assert result["action"] == "created"
        assert result["data"] == "queued"
        assert result["batch_id"] is not None
        assert result["release_id"] == str(DEMO_RELEASE_ID)
        async with maker() as db:
            dashboard = await db.get(Dashboard, result["dashboard_id"])
            assert dashboard is not None
            assert dashboard.name == "Demo"
            assert dashboard.template_release_id == DEMO_RELEASE_ID
            binding = package_binding(dashboard.config)
            assert binding is not None
            assert binding.package_key == "demo"
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(Dashboard)
                    .where(Dashboard.name == "test_media_dash")
                )
                == 0
            )
    finally:
        async with maker() as db:
            ids = set(
                await db.scalars(
                    select(Dashboard.id).where(Dashboard.created_by == actor)
                )
            )
            if ids:
                await db.execute(
                    delete(AggregatedData).where(AggregatedData.dashboard_id.in_(ids))
                )
                await db.execute(
                    delete(IngestionBatch).where(IngestionBatch.dashboard_id.in_(ids))
                )
                await db.execute(delete(Dashboard).where(Dashboard.id.in_(ids)))
                for identity in ids:
                    await db.execute(
                        delete(Filter).where(Filter.name.startswith(f"pkg.{identity}."))
                    )
                    await db.execute(
                        delete(Layout).where(Layout.name.startswith(f"pkg.{identity}."))
                    )
            await db.commit()


# ---------------------------------------------------------------------------
# First-write package apply binding for every registered release
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("key", REGISTERED_KEYS)
async def test_package_apply_binds_release_and_complete_config_for_each_registered_release(
    package_env: Any, key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """First write for every release carries its release id and complete binding."""
    maker, _actor, service = package_env
    created: list[dict[str, Any]] = []
    updates: list[dict[str, Any]] = []
    real_create = service.dashboard_repo.create
    real_update = service.dashboard_repo.update

    async def spy_create(db: Any, **kwargs: Any) -> Any:
        created.append(dict(kwargs))
        return await real_create(db, **kwargs)

    async def spy_update(id: Any, db: Any, **kwargs: Any) -> Any:
        updates.append(dict(kwargs))
        return await real_update(id, db, **kwargs)

    monkeypatch.setattr(service.dashboard_repo, "create", spy_create)
    monkeypatch.setattr(service.dashboard_repo, "update", spy_update)
    async with maker() as db:
        result = await service.apply(key, DashboardPackageApplyRequest(), db)
        await db.commit()

    release = registry.load_package_release(key)
    assert len(created) == 1
    insert = created[0]
    assert insert["template_release_id"] == release_id_for_key(key)
    config = insert["config"]
    assert config["package_binding"]["package_key"] == key
    assert config["package_binding"]["fingerprint"] == result.binding.fingerprint
    assert config["package_data_state"]["status"] == "empty"
    assert config["title"] == release.definition.manifest.title
    assert config["graph_types"]
    assert all("config" not in call for call in updates)
    assert [set(call) for call in updates] == [{"layout_id"}]

    async with maker() as observer:
        row = await observer.get(Dashboard, result.dashboard_id)
        assert row is not None
        assert row.template_release_id == release_id_for_key(key)
        assert row.layout_id == result.binding.runtime_ids.layouts["layout"]
        assert row.config["package_binding"] == result.binding.model_dump(mode="json")
        assert row.config["package_data_state"]["status"] == "empty"
        if key == "demo":
            serialized = json.dumps(result.binding.model_dump(mode="json"))
            for theiss_only in (
                "RtgPerSum",
                "StandRtgPerSum",
                "duration_seconds",
                "entity_scope_v2",
                "theiss",
            ):
                assert theiss_only not in serialized
    assert result.binding.package_key == key
    assert result.binding.version == release.manifest.version


# ---------------------------------------------------------------------------
# Demo second-batch date-mode warning and cancel
# ---------------------------------------------------------------------------


async def _admit_csv_batch(
    maker: Any, batch_service: Any, dashboard_id: Any, payload: bytes
) -> Any:
    from mkobi.models.enums import FileExtensionEnum
    from mkobi.models.ingestion_batch import BatchCreateRequest, BatchInput

    compressed = gzip.compress(payload)
    async with maker() as db:
        created = await batch_service.create(
            dashboard_id,
            BatchCreateRequest(
                members=(
                    BatchInput(
                        filename="demo.csv.gz",
                        extension=FileExtensionEnum.CSV_GZ,
                    ),
                )
            ),
            db,
        )
        member = created.members[0]

        async def chunks():
            for offset in range(0, len(compressed), 8192):
                yield compressed[offset : offset + 8192]

        await batch_service.upload_member(
            dashboard_id,
            created.id,
            member.id,
            chunks(),
            "application/gzip",
            db,
        )
        return await batch_service.finalize(dashboard_id, created.id, db)


async def _demo_snapshot(maker: Any, dashboard_id: Any) -> tuple[Any, tuple[Any, Any]]:
    from mkobi.db.models.aggregated_data import AggregatedData
    from mkobi.services.managed_dashboard_guard import package_data_state

    async with maker() as db:
        rows = (
            await db.execute(
                select(
                    AggregatedData.graph_id,
                    AggregatedData.dims,
                    AggregatedData.metrics,
                )
                .where(AggregatedData.dashboard_id == dashboard_id)
                .order_by(AggregatedData.id)
            )
        ).all()
        dashboard = await db.get(Dashboard, dashboard_id)
        assert dashboard is not None
        state = package_data_state(dashboard.config)
        return list(rows), (state.published_revision, state.reset_epoch)


async def test_demo_second_batch_date_warning_and_cancel_preserve_data(
    package_env: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The distinct Demo release executes the declared date-only warning and cancel."""
    from sqlalchemy import delete

    from mkobi.config import get_config
    from mkobi.dashboard_packages.demo.fixture import fixture_csv
    from mkobi.db.models.aggregated_data import AggregatedData
    from mkobi.db.models.ingestion_batch import IngestionBatch
    from mkobi.services.ingestion_batch_service import IngestionBatchService
    from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
    from mkobi.workers.ingestion_batch_worker import run_ingestion_batch

    maker, actor, service = package_env
    async with maker() as db:
        activated = await service.apply("demo", DashboardPackageApplyRequest(), db)
        await db.commit()
    assert activated.binding.package_key == "demo"
    config = get_config().model_copy(deep=True)
    config.upload.temp_dir = str(tmp_path)
    batch_service = IngestionBatchService(ManagedDashboardGuard(actor), config=config)

    async def deliver(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_service.ensure_batch_delivery", deliver
    )
    try:
        first = await _admit_csv_batch(
            maker, batch_service, activated.dashboard_id, fixture_csv()
        )
        await run_ingestion_batch(
            first.id, first.generation, maker=maker, config=config
        )
        async with maker() as db:
            first_status = await batch_service.status(
                activated.dashboard_id, first.id, db
            )
        assert first_status.status == State.COMPLETED, first_status.error
        assert first_status.result is not None
        assert first_status.result.published_revision == 1
        assert first_status.result.counts.source_rows == 6
        assert first_status.result.counts.eligible_rows == 6
        before_rows, before_state = await _demo_snapshot(maker, activated.dashboard_id)
        assert before_rows
        assert before_state[0] == 1

        overlapping_csv = (
            b"Date,Audience,Brand,Views,Reactions\n2025-01-06,Adults,Alpha,5,1\n"
        )
        second = await _admit_csv_batch(
            maker, batch_service, activated.dashboard_id, overlapping_csv
        )
        await run_ingestion_batch(
            second.id, second.generation, maker=maker, config=config
        )
        async with maker() as db:
            warned = await batch_service.status(activated.dashboard_id, second.id, db)
            report = await db.scalar(
                select(IngestionBatch.overlap_report).where(
                    IngestionBatch.id == second.id
                )
            )
        assert warned.status == State.AWAITING_CONFIRMATION, warned.error
        assert warned.warning_revision is not None
        assert warned.overlap is not None
        assert warned.overlap.level is OverlapLevel.DATE_OVERLAP
        assert warned.overlap.confirmation_required is True
        assert report is not None
        assert report["level"] == "date_overlap"
        assert report["confirmation_required"] is True
        assert report["overlapping_dates"] == ["2025-01-06"]
        assert report["incoming_dates"] == ["2025-01-06"]
        assert report["aggregate_rows"] == {
            "incoming": 0,
            "matching": 0,
            "new": 0,
            "identical": 0,
            "per_graph": [],
        }
        assert report["excluded_chart_ids"] == sorted(
            chart.id for chart in activated.binding.snapshot.charts
        )
        after_warning = await _demo_snapshot(maker, activated.dashboard_id)
        assert after_warning == (before_rows, before_state)

        async with maker() as db:
            cancelled = await batch_service.cancel(
                activated.dashboard_id, second.id, db
            )
        assert cancelled.status == State.CANCELLED
        after_cancel = await _demo_snapshot(maker, activated.dashboard_id)
        assert after_cancel == (before_rows, before_state)
        assert after_cancel[1] == before_state
    finally:
        async with maker() as db:
            await db.execute(
                delete(AggregatedData).where(
                    AggregatedData.dashboard_id == activated.dashboard_id
                )
            )
            await db.execute(
                delete(IngestionBatch).where(
                    IngestionBatch.dashboard_id == activated.dashboard_id
                )
            )
            await db.commit()
