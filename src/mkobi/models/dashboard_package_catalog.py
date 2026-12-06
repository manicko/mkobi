"""Catalog boundary contracts for browsing trusted dashboard packages.

The route exposes a bounded, admin-authorized page of package descriptors. The
pivot is the manifest-only projection that lets a catalog report the package's
identity without loading charts, metrics, filters, layout or processing files.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

from mkobi.dashboard_packages.models import DashboardPackageManifest


@dataclass(frozen=True, slots=True)
class DashboardPackageManifestPivot:
    """Immutable manifest-only descriptor used by catalog construction."""

    key: str
    title: str
    version: str

    @classmethod
    def from_manifest(
        cls, manifest: DashboardPackageManifest
    ) -> "DashboardPackageManifestPivot":
        """Project the declared package identity without loading more resources."""
        return cls(key=manifest.key, title=manifest.title, version=manifest.version)


@dataclass(frozen=True, slots=True)
class DashboardPackageManifestSnapshot:
    """Process-lifetime manifest descriptors of every reviewed registration.

    The catalog owns one of these; it is intentionally not a mutable mapping and
    exposes only descriptors, never the manifests themselves.
    """

    descriptors: tuple[DashboardPackageManifestPivot, ...]

    @classmethod
    def from_manifests(
        cls, manifests: Mapping[str, DashboardPackageManifest]
    ) -> "DashboardPackageManifestSnapshot":
        """Build one descriptor per registered manifest, in registration order."""
        return cls(
            descriptors=tuple(
                DashboardPackageManifestPivot.from_manifest(manifest)
                for manifest in manifests.values()
            )
        )


class DashboardPackageDescriptor(BaseModel):
    """One discoverable package as an API consumer sees it."""

    model_config = ConfigDict(extra="forbid")

    key: str
    title: str
    version: str


class DashboardPackageCatalogQuery(BaseModel):
    """Bounded catalog query; defaults apply only when the parameter is omitted."""

    model_config = ConfigDict(extra="forbid")

    q: str | None = Field(default=None, max_length=200)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=20, ge=1, le=100)


class DashboardPackageCatalogPage(BaseModel):
    """One page of matching descriptors plus the complete matching count."""

    model_config = ConfigDict(extra="forbid")

    items: list[DashboardPackageDescriptor]
    total_count: int = Field(ge=0)
    offset: int = Field(ge=0)
    limit: int = Field(ge=1)
