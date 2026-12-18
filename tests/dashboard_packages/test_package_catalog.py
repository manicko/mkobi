"""Validated-release catalog: trusted registration, search, ordering and paging.

Every test exercises the callable module, never HTTP, so the search, sort and
page logic is provable headlessly. Catalog construction admits each registered
release through the trusted registry; the process cache is keyed by the
registration snapshot and cleared per test so no state leaks between cases.
"""

import json
import sys
from collections.abc import Iterator
from dataclasses import dataclass, replace

import pytest
from pydantic import ValidationError

from mkobi.dashboard_packages import catalog, registry
from mkobi.dashboard_packages.models import DashboardPackageManifest
from mkobi.dashboard_packages.release import ValidatedDashboardPackage
from mkobi.models.dashboard_package_catalog import (
    DashboardPackageCatalogQuery,
    DashboardPackageManifestPivot,
    DashboardPackageManifestSnapshot,
)
from mkobi.models.enums import EnvironmentEnum

ENVIRONMENT = EnvironmentEnum.TEST


@pytest.fixture(autouse=True)
def isolated_cache(monkeypatch) -> Iterator[None]:
    """Give each test a fresh process cache and the real registrations."""
    monkeypatch.setattr(catalog, "_CACHE", None)
    yield


def _manifest(key: str, title: str, version: str = "1.0.0") -> DashboardPackageManifest:
    """Build a valid manifest for a synthetic registration.

    Only the identity fields vary; the rest mirror the real Theiss manifest so a
    registration can be added without any API conditional.
    """
    source = registry.load_package_manifest("theiss")
    return DashboardPackageManifest.model_validate({
        **source.model_dump(mode="json"),
        "key": key,
        "title": title,
        "version": version,
    })


@dataclass(frozen=True, slots=True)
class _RecordingReader:
    """Counts every validated-release read during catalog construction."""

    releases: dict[str, ValidatedDashboardPackage]
    reads: list[str]

    def __call__(self, key: str) -> ValidatedDashboardPackage:
        self.reads.append(key)
        return self.releases[key]


def _install(
    monkeypatch, manifests: dict[str, DashboardPackageManifest]
) -> _RecordingReader:
    """Register the given manifests as validated release readers."""
    base = registry.load_package_release("theiss")
    releases = {
        key: replace(base, key=key, manifest=manifest)
        for key, manifest in manifests.items()
    }
    reader = _RecordingReader(releases=releases, reads=[])
    anchors = {
        key: registry.TrustedPackageAnchor(
            key=key,
            anchor=f"test.{key}",
            processors=("theiss_v1",),
        )
        for key in manifests
    }
    monkeypatch.setattr(registry, "TRUSTED_PACKAGES", anchors)
    monkeypatch.setattr(registry, "load_package_release", reader)
    return reader


def _catalog_of(*descriptors: tuple[str, str, str]) -> catalog.DashboardPackageCatalog:
    """Build a catalog directly from (key, title, version) descriptors."""
    return catalog.DashboardPackageCatalog(
        snapshot=DashboardPackageManifestSnapshot(
            descriptors=tuple(
                DashboardPackageManifestPivot(key=key, title=title, version=version)
                for key, title, version in descriptors
            )
        )
    )


def _query(**kwargs) -> DashboardPackageCatalogQuery:
    return DashboardPackageCatalogQuery(**kwargs)


class TestRealRegistration:
    """The installed Theiss is discoverable through the trusted table."""

    def test_theiss_is_discoverable_with_its_declared_identity(self) -> None:
        page = catalog.search_packages(_query(), ENVIRONMENT)
        theiss = next(item for item in page.items if item.key == "theiss")
        assert theiss.title == "Theiss"
        assert theiss.version == "2.0.0"
        assert page.total_count == len({
            anchor.key for anchor in registry.trusted_packages().values()
        })
        assert "demo" in {item.key for item in page.items}

    def test_production_environment_excludes_the_development_demo(self) -> None:
        production = catalog.search_packages(_query(), EnvironmentEnum.PRODUCTION)
        assert [item.key for item in production.items] == ["theiss"]
        assert production.total_count == 1

    def test_second_registration_appears_without_api_conditionals(
        self, monkeypatch
    ) -> None:
        reader = _install(
            monkeypatch,
            {
                "theiss": registry.load_package_manifest("theiss"),
                "catalog_fixture": _manifest("catalog_fixture", "Catalog Fixture"),
            },
        )
        page = catalog.search_packages(_query(), ENVIRONMENT)
        assert [item.key for item in page.items] == ["catalog_fixture", "theiss"]
        assert page.items[0].title == "Catalog Fixture"
        assert page.items[0].version == "1.0.0"
        assert reader.reads == ["theiss", "catalog_fixture"]


class TestSearch:
    """Matching is a trimmed, case-folded substring of title or key."""

    def test_empty_query_matches_everything(self) -> None:
        page = _catalog_of(
            ("alpha", "Alpha", "1.0.0"),
            ("beta", "Beta", "2.0.0"),
            ("gamma", "Gamma", "3.0.0"),
        ).page(_query())
        assert [item.key for item in page.items] == ["alpha", "beta", "gamma"]
        assert page.total_count == 3

    @pytest.mark.parametrize("raw", ["  ALPHA  ", "alpha", "Alpha", "\tAlPhA\n"])
    def test_mixed_case_and_whitespace_are_normalised(self, raw: str) -> None:
        page = _catalog_of(("alpha", "Alpha", "1.0.0"), ("beta", "Beta", "1.0.0")).page(
            _query(q=raw)
        )
        assert [item.key for item in page.items] == ["alpha"]

    def test_search_matches_title_and_key_independently(self) -> None:
        catalog_under_test = _catalog_of(
            ("volume-watch", "Weekly Volume Watch", "1.0.0"),
            ("brand-mix", "Spectrum", "1.0.0"),
            ("other", "Unrelated", "1.0.0"),
        )
        by_title = catalog_under_test.page(_query(q="volume"))
        assert [item.key for item in by_title.items] == ["volume-watch"]
        by_key = catalog_under_test.page(_query(q="brand"))
        assert [item.key for item in by_key.items] == ["brand-mix"]
        no_match = catalog_under_test.page(_query(q="wavelength"))
        assert no_match.items == [] and no_match.total_count == 0

    def test_duplicate_titles_tie_break_by_key(self) -> None:
        catalog_under_test = _catalog_of(
            ("zulu", "Shared Title", "1.0.0"),
            ("alpha", "Shared Title", "1.0.0"),
            ("mike", "Shared Title", "1.0.0"),
        )
        page = catalog_under_test.page(_query(q="shared"))
        assert [item.key for item in page.items] == ["alpha", "mike", "zulu"]
        assert page.total_count == 3


class TestPaging:
    """Ordering is (title.casefold(), key); total_count precedes slicing."""

    def test_multiple_pages_cover_the_relation_once(self) -> None:
        entries = [
            (key, f"Title {index}", "1.0.0")
            for index, key in enumerate(["a", "b", "c", "d", "e"])
        ]
        catalog_under_test = _catalog_of(*entries)
        first = catalog_under_test.page(_query(offset=0, limit=2))
        second = catalog_under_test.page(_query(offset=2, limit=2))
        third = catalog_under_test.page(_query(offset=4, limit=2))
        assert [item.key for item in first.items] == ["a", "b"]
        assert [item.key for item in second.items] == ["c", "d"]
        assert [item.key for item in third.items] == ["e"]
        assert {first.total_count, second.total_count, third.total_count} == {5}
        assert first.offset == 0 and second.offset == 2 and third.offset == 4
        assert first.limit == second.limit == third.limit == 2

    def test_beyond_end_offset_returns_no_items_with_full_total(self) -> None:
        page = _catalog_of(("a", "A", "1.0.0"), ("b", "B", "1.0.0")).page(
            _query(offset=10, limit=20)
        )
        assert page.items == []
        assert page.total_count == 2
        assert page.offset == 10


class TestLargeSyntheticCatalog:
    """A 10000-entry catalog is bounded and never loses a match."""

    def test_bounded_page_reports_the_complete_relation(self) -> None:
        entries = [
            (f"pkg-{index:05d}", f"Package {index:05d}", "1.0.0")
            for index in range(10_000)
        ]
        catalog_under_test = _catalog_of(*entries)
        page = catalog_under_test.page(_query(offset=9_980, limit=20))
        assert len(page.items) == 20
        assert page.items[0].key == "pkg-09980"
        assert page.items[-1].key == "pkg-09999"
        assert page.total_count == 10_000
        # A narrower query still counts the complete matching relation, not the page.
        matches = catalog_under_test.page(_query(q="pkg-0000", limit=100))
        assert matches.total_count == 10
        assert len(matches.items) == 10

    def test_page_never_exceeds_the_requested_limit(self) -> None:
        entries = [
            (f"pkg-{index:05d}", f"Package {index:05d}", "1.0.0")
            for index in range(10_000)
        ]
        catalog_under_test = _catalog_of(*entries)
        for limit in (1, 17, 100):
            page = catalog_under_test.page(_query(limit=limit))
            assert len(page.items) == limit
            assert page.total_count == 10_000


class TestInvalidBounds:
    """Out-of-range query values are rejected at the boundary model."""

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("q", "x" * 201),
            ("offset", -1),
            ("limit", 0),
            ("limit", 101),
        ],
    )
    def test_invalid_query_values_fail_validation(self, field: str, value) -> None:
        with pytest.raises(ValidationError):
            DashboardPackageCatalogQuery(**{field: value})

    def test_boundary_values_are_accepted(self) -> None:
        query = DashboardPackageCatalogQuery(q="x" * 200, offset=0, limit=100)
        assert len(query.q or "") == 200 and query.limit == 100
        assert DashboardPackageCatalogQuery().model_dump() == {
            "q": None,
            "offset": 0,
            "limit": 20,
        }


class TestValidatedReleaseReads:
    """Construction admits each registered release; browsing reuses one snapshot."""

    def test_construction_admits_every_registered_release_once(
        self, monkeypatch
    ) -> None:
        reader = _install(
            monkeypatch, {"theiss": registry.load_package_manifest("theiss")}
        )
        monkeypatch.setattr(catalog, "_CACHE", None)

        built = catalog.build_catalog(ENVIRONMENT)
        assert reader.reads == ["theiss"]
        # Repeated searches and pages reuse the immutable snapshot: no re-read.
        for offset in range(0, 60, 20):
            built.page(_query(q="the", offset=offset))
            built.page(_query(q="THEISS", offset=offset))
        assert reader.reads == ["theiss"]

    def test_process_cache_admits_releases_once_across_calls(self, monkeypatch) -> None:
        reader = _install(
            monkeypatch, {"theiss": registry.load_package_manifest("theiss")}
        )
        monkeypatch.setattr(catalog, "_CACHE", None)

        first = catalog.search_packages(_query(), ENVIRONMENT)
        second = catalog.search_packages(_query(q="theiss"), ENVIRONMENT)
        assert reader.reads == ["theiss"]
        assert first.model_dump() == second.model_dump()

    def test_cache_rebuilds_when_the_registration_snapshot_changes(
        self, monkeypatch
    ) -> None:
        manifests = {"theiss": registry.load_package_manifest("theiss")}
        fixture = _manifest("catalog_fixture", "Catalog Fixture")
        _install(monkeypatch, manifests)
        monkeypatch.setattr(catalog, "_CACHE", None)
        assert [
            item.key for item in catalog.search_packages(_query(), ENVIRONMENT).items
        ] == ["theiss"]
        _install(monkeypatch, {**manifests, "catalog_fixture": fixture})
        assert [
            item.key for item in catalog.search_packages(_query(), ENVIRONMENT).items
        ] == [
            "catalog_fixture",
            "theiss",
        ]

    def test_catalog_exposes_no_definition_fields(self) -> None:
        item = catalog.search_packages(_query(), ENVIRONMENT).items[0]
        assert set(item.model_dump()) == {"key", "title", "version"}


class TestFailuresAreVisible:
    """Invalid trusted data fails loudly instead of being omitted."""

    def test_invalid_manifest_propagates_instead_of_being_dropped(
        self, monkeypatch, tmp_path
    ) -> None:
        package_root = tmp_path / "mkobi_broken_anchor"
        package_root.mkdir()
        valid = registry.load_package_manifest("theiss")
        invalid_manifest = DashboardPackageManifest.model_validate({
            **valid.model_dump(mode="json"),
            "key": "broken",
            "title": "Valid",
        }).model_dump(mode="json")
        invalid_manifest["title"] = ""
        (package_root / "manifest.json").write_text(
            json.dumps(invalid_manifest), encoding="utf-8"
        )
        monkeypatch.delitem(sys.modules, package_root.name, raising=False)
        monkeypatch.syspath_prepend(str(tmp_path))
        monkeypatch.setitem(
            registry.TRUSTED_PACKAGES,
            "broken",
            registry.TrustedPackageAnchor(
                key="broken", anchor=package_root.name, processors=("theiss_v1",)
            ),
        )
        monkeypatch.setattr(catalog, "_CACHE", None)
        with pytest.raises(ValidationError):
            catalog.build_catalog(ENVIRONMENT)

    def test_manifest_key_mismatch_fails_visibly(self, monkeypatch, tmp_path) -> None:
        package_root = tmp_path / "mkobi_fixture_anchor"
        package_root.mkdir()
        real_manifest = registry.load_package_manifest("theiss")
        (package_root / "manifest.json").write_text(
            real_manifest.model_copy(update={"key": "other"}).model_dump_json(),
            encoding="utf-8",
        )
        # The anchor is fixed and trusted; only the packaged bytes disagree.
        monkeypatch.delitem(sys.modules, package_root.name, raising=False)
        monkeypatch.syspath_prepend(str(tmp_path))
        monkeypatch.setitem(
            registry.TRUSTED_PACKAGES,
            "theiss",
            registry.TrustedPackageAnchor(key="theiss", anchor=package_root.name),
        )
        with pytest.raises(ValueError, match="Manifest key does not match"):
            catalog.build_catalog(ENVIRONMENT)
        with pytest.raises(ValueError, match="Manifest key does not match"):
            registry.load_dashboard_package("theiss")


class TestUnknownKeysFailBeforeResourceAccess:
    """Path-like or unregistered keys never reach the filesystem."""

    @pytest.mark.parametrize(
        "key",
        ["unknown", "../theiss", "theiss/manifest.json", "os.system", "", "Theiss"],
    )
    def test_unknown_and_path_like_keys_are_refused(
        self, monkeypatch, key: str
    ) -> None:
        def forbidden_access(*args, **kwargs):
            pytest.fail("Untrusted key reached resource access")

        monkeypatch.setattr(registry, "files", forbidden_access)
        with pytest.raises(ValueError, match="Unknown dashboard package"):
            registry.resolve_package_anchor(key)
        with pytest.raises(ValueError, match="Unknown dashboard package"):
            registry.load_package_manifest(key)

    def test_full_load_rejects_an_unsupported_processor_version(
        self, monkeypatch
    ) -> None:
        valid = registry.load_package_manifest("theiss")
        unsupported = DashboardPackageManifest.model_validate({
            **valid.model_dump(mode="json"),
            "processor_version": 99,
        })
        monkeypatch.setattr(registry, "load_package_manifest", lambda key: unsupported)
        with pytest.raises(ValueError, match="version"):
            registry.load_dashboard_package("theiss")
