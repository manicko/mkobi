"""Fixed trusted resource and processor registry; no executable user paths."""

import json
from collections.abc import Callable
from importlib.resources import files
from typing import cast

import polars as pl

from mkobi.dashboard_packages.models import (
    DashboardPackageDefinition,
    DashboardPackageManifest,
)
from mkobi.dashboard_packages.theiss.preprocessing import prepare_source

Preprocessor = Callable[[pl.LazyFrame], pl.LazyFrame]


def get_preprocessor(key: str, version: int | None = None) -> Preprocessor:
    """Resolve only the exact reviewed processor version, never an executable path."""
    if key != "theiss_v1":
        raise ValueError(f"Unknown trusted preprocessor: {key!r}")
    if version is not None and version != 1:
        raise ValueError(f"Unknown trusted preprocessor version: {key!r} version {version}")
    return cast(Preprocessor, prepare_source)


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
