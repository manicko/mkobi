"""Immutable release identity and its validated package record.

The release digest identifies one complete validated package release: every
semantic and provisioning resource, including stored-graph mappings, plus the
reviewed processor and validation-hook identities. It is deliberately separate
from the definition and retained-data fingerprints, which keep driving the
definition-change and reset fences.
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID, uuid5

import polars as pl

from mkobi.dashboard_packages.models import (
    DashboardPackageDefinition,
    DashboardPackageManifest,
)
from mkobi.models.enums import PackageSemanticTag

RELEASE_DIGEST_SCHEMA = "mkobi.dashboard_package.release/v1"

#: Fixed namespace for the deterministic PostgreSQL identity of one release.
#: Computed from the release key, schema version, manifest version and digest,
#: so every projection of the same reviewed release resolves the same row id.
RELEASE_ID_NAMESPACE = UUID("8f0d9c52-3a16-5d67-9e14-7a2c4b6f8d10")

Preprocessor = Callable[[pl.LazyFrame], pl.LazyFrame]


@dataclass(frozen=True, slots=True)
class ValidatedDashboardPackage:
    """One trusted package release that passed the complete admission gate."""

    key: str
    manifest: DashboardPackageManifest
    definition: DashboardPackageDefinition
    processor_key: str
    processor_version: int
    processor_semantics: PackageSemanticTag
    preprocessor: Preprocessor
    preprocessor_name: str
    validation_hook_name: str | None
    digest: str


def release_identifier(
    key: str, schema_version: int, version: str, digest: str
) -> UUID:
    """Return the deterministic UUIDv5 identity of one validated release row."""
    return uuid5(RELEASE_ID_NAMESPACE, f"{key}:{schema_version}:{version}:{digest}")


def validated_release_identifier(release: ValidatedDashboardPackage) -> UUID:
    """Return the deterministic identity of one admitted package release."""
    return release_identifier(
        release.manifest.key,
        release.manifest.schema_version,
        release.manifest.version,
        release.digest,
    )


def callable_identity(function: Callable[..., object] | None) -> str | None:
    """Return the stable reviewed identity of a hook callable, or ``None``."""
    if function is None:
        return None
    return f"{function.__module__}.{function.__qualname__}"


def _canonical_fingerprint(value: object) -> str:
    """Hash one deterministic JSON value without mutable database serialization."""
    payload = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def release_digest(
    definition: DashboardPackageDefinition,
    *,
    processor_key: str,
    processor_version: int,
    processor_semantics: PackageSemanticTag,
    preprocessor: Preprocessor,
    validation_hook: Callable[[DashboardPackageDefinition], None] | None,
) -> str:
    """Return the canonical SHA-256 identity of one validated package release.

    The document is built from the validated model dump, so formatting and
    key-order differences in source resources do not change the identity. Every
    semantic and provisioning resource is included, including each chart's
    ``stored_graph`` mapping; processor key, version and retained-data semantics
    and the reviewed preprocessor and validation-hook identities are included
    too. Hook identity is ``module.qualname``, never source bytes: changing a
    reviewed hook's implementation semantics requires a package release version
    bump.
    """
    document = {
        "digest_schema": RELEASE_DIGEST_SCHEMA,
        "package_key": definition.manifest.key,
        "manifest": definition.manifest.model_dump(mode="json"),
        "processing": definition.processing.model_dump(mode="json"),
        "metrics": definition.metrics.model_dump(mode="json"),
        "charts": [chart.model_dump(mode="json") for chart in definition.charts],
        "filters": [control.model_dump(mode="json") for control in definition.filters],
        "layout": definition.layout.model_dump(mode="json"),
        "processor": {
            "key": processor_key,
            "version": processor_version,
            "semantics": processor_semantics.value,
            "preprocessor": callable_identity(preprocessor),
        },
        "validation_hook": callable_identity(validation_hook),
    }
    return _canonical_fingerprint(document)
