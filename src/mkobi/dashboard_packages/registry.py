"""Fixed trusted resource and processor registry; no executable user paths."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from importlib.resources import files
from typing import cast

from mkobi.dashboard_packages.demo.preprocessing import (
    prepare_source as prepare_demo_source,
    prepare_source_v2 as prepare_demo_source_v2,
)
from mkobi.dashboard_packages.models import (
    DashboardPackageDefinition,
    DashboardPackageManifest,
    PackageProcessorContract,
)
from mkobi.dashboard_packages.release import (
    Preprocessor as Preprocessor,
    ValidatedDashboardPackage,
    callable_identity,
    release_digest,
)
from mkobi.dashboard_packages.theiss.preprocessing import (
    prepare_source,
    prepare_source_v2,
)
from mkobi.dashboard_packages.theiss.validation import validate_definition
from mkobi.models.enums import (
    EnvironmentEnum,
    PackageProcessorVersion,
    PackageSemanticTag,
)

_LEGACY = PackageProcessorVersion.BLANK_NUMERIC_REJECTED


@dataclass(frozen=True, slots=True)
class TrustedPackageAnchor:
    """Reviewed key paired with the fixed package it may load from.

    ``anchor`` names an importable package under ``mkobi.dashboard_packages``;
    it is a literal in this table and is never derived from a request value.
    ``processors`` names the reviewed processor keys this package owns,
    ``validate`` names its optional reviewed validation hook, and
    ``environments`` names the selection tiers allowed for activation. ``None``
    keeps the package available in every environment; admission itself stays
    environment-independent so validation covers every registered release.
    """

    key: str
    anchor: str
    manifest_file: str = "manifest.json"
    processors: tuple[str, ...] = ()
    validate: Callable[[DashboardPackageDefinition], None] | None = None
    environments: tuple[EnvironmentEnum, ...] | None = None


# The one trusted package table: listings and full loads resolve through it.
# Adding a package is a reviewed edit here plus the packaged resources, never a
# runtime upload, a directory scan or a caller-supplied path.
TRUSTED_PACKAGES: dict[str, TrustedPackageAnchor] = {
    "theiss": TrustedPackageAnchor(
        key="theiss",
        anchor="mkobi.dashboard_packages.theiss",
        processors=("theiss_v1",),
        validate=validate_definition,
    ),
    "demo": TrustedPackageAnchor(
        key="demo",
        anchor="mkobi.dashboard_packages.demo",
        processors=("demo_v1",),
        environments=(EnvironmentEnum.DEVELOPMENT, EnvironmentEnum.TEST),
    ),
}

# The one trusted version table: a reviewed processor version and the retained
# data contract it implements. Never an executable user-supplied path.
_SEMANTICS: dict[PackageProcessorVersion, PackageSemanticTag] = {
    PackageProcessorVersion.BLANK_NUMERIC_REJECTED: PackageSemanticTag.BLANK_NUMERIC_REJECTED,
    PackageProcessorVersion.BLANK_NUMERIC_IS_NULL: PackageSemanticTag.BLANK_NUMERIC_IS_NULL,
}
_PROCESSORS: dict[tuple[str, PackageProcessorVersion], Preprocessor] = {
    ("theiss_v1", PackageProcessorVersion.BLANK_NUMERIC_REJECTED): prepare_source,
    ("theiss_v1", PackageProcessorVersion.BLANK_NUMERIC_IS_NULL): prepare_source_v2,
    ("demo_v1", PackageProcessorVersion.BLANK_NUMERIC_REJECTED): prepare_demo_source,
    ("demo_v1", PackageProcessorVersion.BLANK_NUMERIC_IS_NULL): prepare_demo_source_v2,
}
_PROCESSOR_KEYS = frozenset(key for key, _version in _PROCESSORS)


def trusted_packages() -> dict[str, TrustedPackageAnchor]:
    """Return the reviewed key-to-anchor registrations; unknown keys never appear."""
    return dict(TRUSTED_PACKAGES)


def resolve_package_anchor(key: str) -> TrustedPackageAnchor:
    """Resolve a reviewed package key before any resource access.

    The lookup is exact membership in the trusted table, so a path-like or
    unknown key fails here and never reaches the filesystem.
    """
    anchor = TRUSTED_PACKAGES.get(key)
    if anchor is None:
        raise ValueError(f"Unknown dashboard package: {key!r}")
    return anchor


def package_available(key: str, environment: EnvironmentEnum) -> bool:
    """Return whether a reviewed package key is selectable in one environment."""
    anchor = resolve_package_anchor(key)
    return anchor.environments is None or environment in anchor.environments


def packages_available(environment: EnvironmentEnum) -> dict[str, TrustedPackageAnchor]:
    """Return the reviewed registrations eligible for one selection tier."""
    return {
        key: anchor
        for key, anchor in TRUSTED_PACKAGES.items()
        if anchor.environments is None or environment in anchor.environments
    }


def ensure_package_available(
    key: str, environment: EnvironmentEnum
) -> TrustedPackageAnchor:
    """Resolve a reviewed package and refuse activation outside its declared scope."""
    anchor = resolve_package_anchor(key)
    if anchor.environments is not None and environment not in anchor.environments:
        raise ValueError(
            f"Dashboard package {key!r} is not available in the "
            f"{environment.value!r} environment"
        )
    return anchor


def load_package_manifest(key: str) -> DashboardPackageManifest:
    """Read and validate only the manifest of one registered package."""
    anchor = resolve_package_anchor(key)
    root = files(anchor.anchor)
    manifest = cast(
        DashboardPackageManifest,
        DashboardPackageManifest.model_validate_json(
            root.joinpath(anchor.manifest_file).read_text(encoding="utf-8")
        ),
    )
    if manifest.key != key:
        raise ValueError(f"Manifest key does not match its registered package: {key!r}")
    return manifest


def _known_version(version: int) -> PackageProcessorVersion | None:
    return next(
        (item for item in PackageProcessorVersion if item.number == version), None
    )


def processor_contract(
    key: str, version: PackageProcessorVersion
) -> PackageProcessorContract:
    """Return the declared retained-data contract of one supported version."""
    if (key, version) not in _PROCESSORS:
        raise ValueError(
            f"Unknown trusted preprocessor version: {key!r} version {version.number}"
        )
    contract: PackageProcessorContract = PackageProcessorContract.model_validate({
        "processor": key,
        "version": version,
        "semantics": _SEMANTICS[version],
    })
    return contract


def get_preprocessor(key: str, version: int | None = None) -> Preprocessor:
    """Resolve only the exact reviewed processor version, never an executable path."""
    if key not in _PROCESSOR_KEYS:
        raise ValueError(f"Unknown trusted preprocessor: {key!r}")
    if version is None:
        return _PROCESSORS[(key, _LEGACY)]
    known = _known_version(version)
    processor = _PROCESSORS.get((key, known)) if known else None
    if processor is None:
        raise ValueError(
            f"Unknown trusted preprocessor version: {key!r} version {version}"
        )
    return processor


def _admit(key: str, anchor: TrustedPackageAnchor) -> ValidatedDashboardPackage:
    """Run the complete admission gate: resources, processor, hook and digest."""
    manifest = load_package_manifest(anchor.key)
    processor = get_preprocessor(manifest.processor, manifest.processor_version)
    if manifest.processor not in anchor.processors:
        raise ValueError(
            f"Processor {manifest.processor!r} is not registered for package {key!r}"
        )
    version = _known_version(manifest.processor_version)
    if version is None:
        raise ValueError(
            f"Unknown trusted preprocessor version: {manifest.processor!r} version {manifest.processor_version}"
        )
    contract = processor_contract(manifest.processor, version)
    root = files(anchor.anchor)
    documents: dict[str, object] = {"manifest": manifest.model_dump(mode="json")}
    for role, filename in manifest.files.model_dump().items():
        documents[role] = json.loads(
            root.joinpath(filename).read_text(encoding="utf-8")
        )
    definition = cast(
        DashboardPackageDefinition,
        DashboardPackageDefinition.model_validate_json(json.dumps(documents)),
    )
    if definition.manifest.append_policy is None:
        raise ValueError(f"Package {key!r} must declare an APPEND policy")
    if anchor.validate is not None:
        try:
            anchor.validate(definition)
        except ValueError as exc:
            raise ValueError(f"Package {key!r} validation failed: {exc}") from exc
    digest = release_digest(
        definition,
        processor_key=manifest.processor,
        processor_version=manifest.processor_version,
        processor_semantics=contract.semantics,
        preprocessor=processor,
        validation_hook=anchor.validate,
    )
    return ValidatedDashboardPackage(
        key=key,
        manifest=manifest,
        definition=definition,
        processor_key=manifest.processor,
        processor_version=manifest.processor_version,
        processor_semantics=contract.semantics,
        preprocessor=processor,
        preprocessor_name=cast(str, callable_identity(processor)),
        validation_hook_name=callable_identity(anchor.validate),
        digest=digest,
    )


def load_package_release(key: str) -> ValidatedDashboardPackage:
    """Resolve and admit one complete validated release through the trusted anchor."""
    anchor = resolve_package_anchor(key)
    return _admit(anchor.key, anchor)


def load_dashboard_package(key: str) -> DashboardPackageDefinition:
    """Load and validate every resource relative to a fixed package anchor."""
    return load_package_release(key).definition
