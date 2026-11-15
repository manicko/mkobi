"""Fixed trusted resource and processor registry; no executable user paths."""

import json
from collections.abc import Callable
from importlib.resources import files
from typing import cast

import polars as pl

from mkobi.dashboard_packages.models import (
    DashboardPackageDefinition,
    DashboardPackageManifest,
    PackageProcessorContract,
)
from mkobi.dashboard_packages.theiss.preprocessing import prepare_source, prepare_source_v2
from mkobi.models.enums import PackageProcessorVersion, PackageSemanticTag

Preprocessor = Callable[[pl.LazyFrame], pl.LazyFrame]

_LEGACY = PackageProcessorVersion.BLANK_NUMERIC_REJECTED

# The one trusted version table: a reviewed processor version and the retained
# data contract it implements. Never an executable user-supplied path.
_SEMANTICS: dict[PackageProcessorVersion, PackageSemanticTag] = {
    PackageProcessorVersion.BLANK_NUMERIC_REJECTED: PackageSemanticTag.BLANK_NUMERIC_REJECTED,
    PackageProcessorVersion.BLANK_NUMERIC_IS_NULL: PackageSemanticTag.BLANK_NUMERIC_IS_NULL,
}
_PROCESSORS: dict[tuple[str, PackageProcessorVersion], Preprocessor] = {
    ("theiss_v1", PackageProcessorVersion.BLANK_NUMERIC_REJECTED): prepare_source,
    ("theiss_v1", PackageProcessorVersion.BLANK_NUMERIC_IS_NULL): prepare_source_v2,
}
_PROCESSOR_KEYS = frozenset(key for key, _version in _PROCESSORS)


def processor_contract(
    key: str, version: PackageProcessorVersion
) -> PackageProcessorContract:
    """Return the declared retained-data contract of one supported version."""
    if (key, version) not in _PROCESSORS:
        raise ValueError(f"Unknown trusted preprocessor version: {key!r} version {version.number}")
    contract: PackageProcessorContract = PackageProcessorContract.model_validate(
        {"processor": key, "version": version, "semantics": _SEMANTICS[version]}
    )
    return contract


def get_preprocessor(key: str, version: int | None = None) -> Preprocessor:
    """Resolve only the exact reviewed processor version, never an executable path."""
    if key not in _PROCESSOR_KEYS:
        raise ValueError(f"Unknown trusted preprocessor: {key!r}")
    if version is None:
        return _PROCESSORS[(key, _LEGACY)]
    known = [item for item in PackageProcessorVersion if item.number == version]
    processor = _PROCESSORS.get((key, known[0])) if known else None
    if processor is None:
        raise ValueError(f"Unknown trusted preprocessor version: {key!r} version {version}")
    return processor


def load_dashboard_package(key: str) -> DashboardPackageDefinition:
    """Load and validate every resource relative to a fixed package anchor."""
    if key != "theiss":
        raise ValueError(f"Unknown dashboard package: {key!r}")
    root = files("mkobi.dashboard_packages.theiss")
    manifest = DashboardPackageManifest.model_validate_json(
        root.joinpath("manifest.json").read_text(encoding="utf-8")
    )
    if manifest.key != key:
        raise ValueError("Manifest key does not match its registered package")
    get_preprocessor(manifest.processor, manifest.processor_version)
    documents: dict[str, object] = {"manifest": manifest.model_dump(mode="json")}
    for role, filename in manifest.files.model_dump().items():
        documents[role] = json.loads(root.joinpath(filename).read_text(encoding="utf-8"))
    return cast(
        DashboardPackageDefinition,
        DashboardPackageDefinition.model_validate_json(json.dumps(documents)),
    )

