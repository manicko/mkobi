"""Callable, HTTP-free projection, filtering, sorting and paging of packages.

Browsing builds from the complete validated release of every registered trusted
key through the shared admission gate. An invalid release fails construction
visibly and is never silently omitted; repeated browsing reuses the immutable
cached descriptor snapshot while the registration snapshot is unchanged.
"""

import threading
from collections.abc import Mapping
from dataclasses import dataclass

from mkobi.dashboard_packages import registry
from mkobi.dashboard_packages.release import ValidatedDashboardPackage
from mkobi.models.dashboard_package_catalog import (
    DashboardPackageCatalogPage,
    DashboardPackageCatalogQuery,
    DashboardPackageDescriptor,
    DashboardPackageManifestPivot,
    DashboardPackageManifestSnapshot,
)


def _validated_releases() -> Mapping[str, ValidatedDashboardPackage]:
    """Admit one validated release for every registered trusted key."""
    # Trusted registrations are read from the registry module at call time so a
    # reviewed addition (or a test-only registration) is visible without changing
    # any API conditional.
    return {
        anchor.key: registry.load_package_release(anchor.key)
        for anchor in registry.trusted_packages().values()
    }


def _registration_key() -> tuple[tuple[object, ...], ...]:
    """A stable cache key for the current trusted registration snapshot."""
    return tuple(
        (
            anchor.key,
            anchor.anchor,
            anchor.manifest_file,
            anchor.processors,
            anchor.validate,
        )
        for anchor in registry.trusted_packages().values()
    )


@dataclass(frozen=True, slots=True)
class DashboardPackageCatalog:
    """Immutable catalog of validated releases with pure search and paging."""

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
_CACHE_KEY: tuple[tuple[object, ...], ...] | None = None
_CACHE_LOCK = threading.Lock()


def build_catalog() -> DashboardPackageCatalog:
    """Build a fresh catalog from validated releases; invalid data fails visibly."""
    releases = _validated_releases()
    return DashboardPackageCatalog(
        snapshot=DashboardPackageManifestSnapshot.from_manifests({
            key: release.manifest for key, release in releases.items()
        })
    )


def get_catalog() -> DashboardPackageCatalog:
    """Return the process-lifetime catalog for the current registration snapshot."""
    global _CACHE, _CACHE_KEY
    key = _registration_key()
    with _CACHE_LOCK:
        if _CACHE is None or _CACHE_KEY != key:
            _CACHE = build_catalog()
            _CACHE_KEY = key
        return _CACHE


def search_packages(query: DashboardPackageCatalogQuery) -> DashboardPackageCatalogPage:
    """Search the cached catalog; repeated calls reuse the same descriptor snapshot."""
    return get_catalog().page(query)
