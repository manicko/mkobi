"""Callable, HTTP-free projection, filtering, sorting and paging of packages.

Browsing reads only the trusted manifests. Full definitions remain lazy and are
loaded by the apply path; nothing here loads charts, metrics, filters, layout or
processing documents.
"""

import threading
from collections.abc import Mapping
from dataclasses import dataclass

from mkobi.dashboard_packages import registry
from mkobi.dashboard_packages.models import DashboardPackageManifest
from mkobi.models.dashboard_package_catalog import (
    DashboardPackageCatalogPage,
    DashboardPackageCatalogQuery,
    DashboardPackageDescriptor,
    DashboardPackageManifestPivot,
    DashboardPackageManifestSnapshot,
)


def _registered_manifests() -> Mapping[str, DashboardPackageManifest]:
    """Read and validate each registered package manifest exactly once per call."""
    # Trusted registrations are read from the registry module at call time so a
    # reviewed addition (or a test-only registration) is visible without changing
    # any API conditional.
    return {
        anchor.key: registry.load_package_manifest(anchor.key)
        for anchor in registry.trusted_packages().values()
    }


@dataclass(frozen=True, slots=True)
class DashboardPackageCatalog:
    """Immutable manifest-only catalog with pure search and paging."""

    snapshot: DashboardPackageManifestSnapshot

    def matching(
        self, query: DashboardPackageCatalogQuery
    ) -> tuple[tuple[DashboardPackageManifestPivot, ...], int]:
        """Return every matching descriptor sorted stably and the total count.

        The query is trimmed and case-folded; an empty query matches all. Sorting
        happens before paging, so ``total_count`` describes the complete relation.
        """
        needle = (query.q or "").strip().casefold()
        matches = [
            descriptor
            for descriptor in self.snapshot.descriptors
            if needle in descriptor.title.casefold()
            or needle in descriptor.key.casefold()
        ]
        matches.sort(
            key=lambda descriptor: (descriptor.title.casefold(), descriptor.key)
        )
        return tuple(matches), len(matches)

    def page(self, query: DashboardPackageCatalogQuery) -> DashboardPackageCatalogPage:
        """Slice one bounded page; an offset past the end returns no items."""
        matches, total = self.matching(query)
        window = matches[query.offset : query.offset + query.limit]
        return DashboardPackageCatalogPage(
            items=[
                DashboardPackageDescriptor(
                    key=descriptor.key,
                    title=descriptor.title,
                    version=descriptor.version,
                )
                for descriptor in window
            ],
            total_count=total,
            offset=query.offset,
            limit=query.limit,
        )


_CACHE: DashboardPackageCatalog | None = None
_CACHE_LOCK = threading.Lock()


def build_catalog() -> DashboardPackageCatalog:
    """Build a fresh catalog from the trusted manifests; invalid data fails visibly."""
    return DashboardPackageCatalog(
        snapshot=DashboardPackageManifestSnapshot.from_manifests(
            _registered_manifests()
        )
    )


def get_catalog() -> DashboardPackageCatalog:
    """Return the process-lifetime catalog, built once from the trusted manifests."""
    global _CACHE
    with _CACHE_LOCK:
        if _CACHE is None:
            _CACHE = build_catalog()
        return _CACHE


def search_packages(query: DashboardPackageCatalogQuery) -> DashboardPackageCatalogPage:
    """Search the cached catalog; repeated calls reuse the same descriptor snapshot."""
    return get_catalog().page(query)
