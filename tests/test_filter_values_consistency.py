"""Filter values consistency tests after upload processing.

Tests that filter values are correctly updated after both OVERWRITE and APPEND uploads.
Filter values are extracted from aggregated data and should reflect all available values
in the dashboard's data.
"""

from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import status
from httpx import AsyncClient

from mkobi.core.security import hash_password
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.dashboard_filter_repo import DashboardFilterRepository
from mkobi.db.repositories.dashboard_filter_values_repo import (
    DashboardFilterValuesRepository,
)
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.filter_repo import FilterRepository
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.models.dashboard import (
    EffectiveFilterConflictReason,
    EffectiveFilterOrigin,
    EvaluableFilterType,
    FilterAvailability,
    FilterUnavailableReason,
)
from mkobi.models.enums import DashboardPermission, FilterType, GraphType
from mkobi.models.filters import FilterRead
from mkobi.services.effective_filters import (
    canonical_filter_field,
    filter_readiness,
    resolve_effective_filters,
)
from tests.template_release_support import THEISS_RELEASE_ID


@pytest.fixture(autouse=True)
def per_user_upload_tree(tmp_path, monkeypatch):
    """Route the configured staging root at a test-owned directory.

    Both the upload admission route and the processing service resolve their
    directory through ``get_user_temp_dir`` under
    ``<UploadSettings.temp_dir>/users``. Redirecting the configured root --
    rather than faking the imported helper -- keeps the real resolver in play
    and keeps tests off the host cache. Returns the ``users`` segment so a test
    can locate artefacts at ``base / str(user_id)``.

    What is redirected: ``mkobi.config.get_config`` (the resolver's lazy import
    target) plus the modules this test's path binds ``get_config`` in at
    import -- ``api.routes.upload`` (its capacity root and reserve),
    ``services.file_processing`` and ``services.data_service``. What is not:
    the filter read path imports lazily or takes its config as an argument, and
    infrastructure readers such as ``core.task_queue`` keep their own bindings.
    """
    from mkobi.config import get_config
    from mkobi.utils.file_utils import USERS_SEGMENT

    root = tmp_path / "staging"
    real_settings = get_config()
    settings = real_settings.model_copy(
        update={
            "upload": real_settings.upload.model_copy(update={"temp_dir": str(root)})
        }
    )
    for target in (
        "mkobi.config.get_config",
        "mkobi.api.routes.upload.get_config",
        "mkobi.services.file_processing.get_config",
        "mkobi.services.data_service.get_config",
    ):
        monkeypatch.setattr(target, lambda: settings)
    return root / USERS_SEGMENT


@pytest.fixture
def filter_csv_content() -> bytes:
    """CSV content with multiple filter dimensions for testing filter values."""
    return b"""category,region,sales,profit
Electronics,North,100,25
Electronics,South,150,37
Clothing,North,200,50
Clothing,South,180,42
Books,East,75,19
"""


@pytest.fixture
async def dashboard_with_filters(async_db_session, owner_user):
    """Create test dashboard with graph and filters for filter values tests."""
    filter_repo = FilterRepository()
    dashboard_filter_repo = DashboardFilterRepository()

    from mkobi.db.repositories.graph_repo import GraphRepository
    from mkobi.models.graph import GraphCreate
    from mkobi.services.graph_service import GraphService

    unique_suffix = uuid4().hex[:8]

    # Create dashboard with unique name
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"filter_test_dashboard_{unique_suffix}",
        description="Dashboard for filter values tests",
        template_release_id=THEISS_RELEASE_ID,
    )

    # Create graph with NO dimensions (filters will provide dimensions)
    graph_service = GraphService(GraphRepository())
    graph = await graph_service.create(
        GraphCreate(
            name=f"filter_test_graph_{unique_suffix}",
            type=GraphType.TABLE,
            dashboard_id=dashboard.id,
            config={},
            dimensions=[],
            metrics=["sales", "profit"],
        ),
        db=async_db_session,
    )

    # Create filters with names matching CSV columns
    # Using names that match the data columns: "region" and "category"
    region_filter = await filter_repo.get_by_name("region", async_db_session)
    if region_filter is None:
        region_filter = await filter_repo.create(
            db=async_db_session,
            name="region",
            type=FilterType.SELECT,
            config={"field": "region"},
        )

    category_filter = await filter_repo.get_by_name("category", async_db_session)
    if category_filter is None:
        category_filter = await filter_repo.create(
            db=async_db_session,
            name="category",
            type=FilterType.SELECT,
            config={"field": "category"},
        )

    # Bind filters to dashboard
    await dashboard_filter_repo.bind_filter(
        dashboard_id=dashboard.id,
        filter_id=region_filter.id,
        db=async_db_session,
    )
    await dashboard_filter_repo.bind_filter(
        dashboard_id=dashboard.id,
        filter_id=category_filter.id,
        db=async_db_session,
    )

    await async_db_session.commit()

    return {
        "dashboard": dashboard,
        "graph": graph,
    }


@pytest.fixture
async def owner_user(async_db_session):
    """Create test user as dashboard owner for tests."""
    user = await UserRepository().create(
        db=async_db_session,
        email=f"owner_{uuid4().hex[:8]}@example.com",
        password_hash=hash_password("TestPass123!"),
        role="admin",
    )
    await async_db_session.commit()
    return user


@pytest.mark.asyncio
def _bound_filter(
    name: str,
    *,
    field: str | None = None,
    type_label: str = "select",
    config: dict[str, Any] | None = None,
    filter_id: UUID | None = None,
) -> FilterRead:
    """Build a prepared bound-filter DTO without any database access."""
    config_dict = dict(config or {})
    if field is not None:
        config_dict["field"] = field
    return FilterRead(
        id=filter_id or uuid4(),
        name=name,
        type=FilterType(type_label),
        config=config_dict,
    )


class TestEffectiveFilterResolution:
    """The pure effective-filter resolver: no session, no repository, no I/O.

    Every case here calls ``resolve_effective_filters`` directly. If the
    resolver ever needed a session these tests could not construct their inputs,
    which is the point: the one database read belongs to the repository and the
    resolver receives prepared ``FilterRead`` definitions.
    """

    def test_config_only_declaration_publishes_a_definition(self) -> None:
        """A declared field with no binding is a config-only definition."""
        result = resolve_effective_filters([{"field": "year", "type": "select"}], [])

        assert [definition.field for definition in result.definitions] == ["year"]
        definition = result.definitions[0]
        assert definition.origins == [EffectiveFilterOrigin.CONFIG]
        assert definition.filter_id is None
        assert definition.type is EvaluableFilterType.SELECT
        assert definition.multi is False
        assert result.conflicts == []

    def test_binding_only_filter_is_keyed_by_its_config_field(self) -> None:
        """A bound filter is keyed by ``config.field`` when it is present."""
        bound = _bound_filter("Region control", field="region")

        result = resolve_effective_filters([], [bound])

        assert [definition.field for definition in result.definitions] == ["region"]
        definition = result.definitions[0]
        assert definition.origins == [EffectiveFilterOrigin.BINDING]
        assert definition.filter_id == bound.id
        # The display name stays separate from the canonical field.
        assert definition.name == "Region control"

    def test_binding_without_a_config_field_is_keyed_by_its_name(self) -> None:
        """A legacy bound row with no ``config.field`` falls back to its name."""
        bound = _bound_filter("region")

        result = resolve_effective_filters([], [bound])

        assert [definition.field for definition in result.definitions] == ["region"]

    def test_bound_name_equal_to_a_declared_field_collapses_onto_that_field(
        self,
    ) -> None:
        """An old bound-name key joins the declaration it exactly names."""
        bound = _bound_filter("region")
        declared = [{"field": "region", "type": "select"}]

        result = resolve_effective_filters(declared, [bound])

        assert len(result.definitions) == 1
        definition = result.definitions[0]
        assert definition.field == "region"
        assert definition.origins == [
            EffectiveFilterOrigin.CONFIG,
            EffectiveFilterOrigin.BINDING,
        ]
        assert definition.filter_id == bound.id
        assert result.conflicts == []

    def test_bound_name_that_is_not_exactly_a_declared_field_stays_separate(
        self,
    ) -> None:
        """No trim, case folding or fuzzy merge: two controls, not one guess."""
        bound = _bound_filter("region")
        declared = [{"field": "Region", "type": "select"}]

        result = resolve_effective_filters(declared, [bound])

        assert [definition.field for definition in result.definitions] == [
            "Region",
            "region",
        ]
        assert result.definitions[0].origins == [EffectiveFilterOrigin.CONFIG]
        assert result.definitions[1].origins == [EffectiveFilterOrigin.BINDING]

    def test_matching_definition_prefers_dashboard_configuration_metadata(
        self,
    ) -> None:
        """A declared + bound field takes its control metadata from the declaration."""
        declared = [
            {
                "field": "region",
                "type": "multiselect",
                "name": "Declared Region",
                "source": "dims",
                "options": ["north", "south"],
                "default": "north",
            }
        ]
        bound = _bound_filter(
            "Bound Region",
            field="region",
            type_label="select",
            config={"source": "metrics", "options": ["east"], "default": "east"},
        )

        result = resolve_effective_filters(declared, [bound])

        assert len(result.definitions) == 1
        definition = result.definitions[0]
        assert definition.origins == [
            EffectiveFilterOrigin.CONFIG,
            EffectiveFilterOrigin.BINDING,
        ]
        assert definition.type is EvaluableFilterType.MULTISELECT
        assert definition.multi is True
        assert definition.name == "Declared Region"
        assert definition.source == "dims"
        assert [option.value for option in definition.options] == ["north", "south"]
        assert definition.default == ["north"]
        assert definition.filter_id == bound.id

    def test_two_declarations_for_one_field_with_the_same_type_collapse(self) -> None:
        """Equivalent declarations collapse; the first declaration wins."""
        declared = [
            {"field": "year", "type": "select", "options": [2020]},
            {"field": "year", "type": "select", "options": [2021]},
        ]

        result = resolve_effective_filters(declared, [])

        assert len(result.definitions) == 1
        assert [option.value for option in result.definitions[0].options] == [2020]
        assert result.conflicts == []

    def test_two_declarations_for_one_field_with_different_types_conflict(
        self,
    ) -> None:
        """Contradictory declarations are reported and publish no control."""
        declared = [
            {"field": "year", "type": "select"},
            {"field": "year", "type": "multiselect"},
        ]

        result = resolve_effective_filters(declared, [])

        assert result.definitions == []
        assert [conflict.reason for conflict in result.conflicts] == [
            EffectiveFilterConflictReason.CONFLICTING_DECLARATIONS
        ]
        conflict = result.conflicts[0]
        assert conflict.field == "year"
        assert conflict.sources[0].origin == EffectiveFilterOrigin.CONFIG
        assert conflict.sources[0].type == "select"

    def test_duplicate_bindings_are_reported_and_collapse_to_one_control(self) -> None:
        """Two bindings for one field become one control plus an advisory."""
        first_id = UUID("00000000-0000-0000-0000-000000000001")
        second_id = UUID("00000000-0000-0000-0000-000000000002")
        first = _bound_filter("region", field="region", filter_id=second_id)
        second = _bound_filter("region", field="region", filter_id=first_id)

        result = resolve_effective_filters([], [first, second])

        assert len(result.definitions) == 1
        # The surviving filter is the first in ``(name, id)`` order.
        assert result.definitions[0].filter_id == first_id
        assert [conflict.reason for conflict in result.conflicts] == [
            EffectiveFilterConflictReason.DUPLICATE_BINDINGS
        ]
        assert [source.origin for source in result.conflicts[0].sources] == [
            EffectiveFilterOrigin.BINDING,
            EffectiveFilterOrigin.BINDING,
        ]

    def test_binding_only_duplicates_with_different_storage_types_conflict(
        self,
    ) -> None:
        """With no declaration to arbitrate, disagreeing storage types block."""
        one = _bound_filter("region", field="region", type_label="select")
        other = _bound_filter("area", field="region", type_label="multiselect")

        result = resolve_effective_filters([], [one, other])

        assert result.definitions == []
        assert [conflict.reason for conflict in result.conflicts] == [
            EffectiveFilterConflictReason.CONFLICTING_BINDINGS
        ]
        assert [source.type for source in result.conflicts[0].sources] == [
            "multiselect",
            "select",
        ]

    def test_a_range_storage_type_is_reported_not_published(self) -> None:
        """A stored ``range`` binding is a conflict, never a control."""
        bound = _bound_filter("price", field="price", type_label="range")

        result = resolve_effective_filters([], [bound])

        assert result.definitions == []
        assert [conflict.reason for conflict in result.conflicts] == [
            EffectiveFilterConflictReason.FILTER_TYPE_NOT_EVALUABLE
        ]
        assert result.conflicts[0].sources[0].type == "range"
        assert result.conflicts[0].sources[0].filter_id == bound.id

    def test_a_range_declared_type_is_reported_not_published(self) -> None:
        """A stored ``range`` declaration is a conflict, never a control."""
        result = resolve_effective_filters([{"field": "price", "type": "range"}], [])

        assert result.definitions == []
        assert [conflict.reason for conflict in result.conflicts] == [
            EffectiveFilterConflictReason.FILTER_TYPE_NOT_EVALUABLE
        ]
        source = result.conflicts[0].sources[0]
        assert source.origin == EffectiveFilterOrigin.CONFIG
        assert source.type == "range"

    def test_resolution_is_deterministic_for_a_permuted_binding_list(self) -> None:
        """The bound sequence's order never changes the projection."""
        early = UUID("00000000-0000-0000-0000-00000000000a")
        late = UUID("00000000-0000-0000-0000-00000000000b")
        bindings = [
            _bound_filter("zeta", field="zeta", filter_id=late),
            _bound_filter("region", field="region", filter_id=late),
            _bound_filter("region", field="region", filter_id=early),
        ]

        forward = resolve_effective_filters(
            [{"field": "year", "type": "date"}], bindings
        )
        backward = resolve_effective_filters(
            [{"field": "year", "type": "date"}], list(reversed(bindings))
        )

        assert forward.model_dump() == backward.model_dump()
        assert [definition.field for definition in forward.definitions] == [
            "year",
            "region",
            "zeta",
        ]

    def test_empty_inputs_publish_empty_lists(self) -> None:
        """``None`` and ``[]`` declarations both publish an empty projection."""
        for declared in (None, []):
            result = resolve_effective_filters(declared, [])
            assert result.definitions == []
            assert result.conflicts == []

    def test_malformed_stored_elements_are_skipped_without_raising(self) -> None:
        """Legacy JSONB never turns the detail read into a 500 surface.

        A non-mapping element, an element without a field, a present-but-null
        ``options``, a nested-list option and an object default are all
        tolerated: the malformed parts are skipped and the publishable field
        still appears.
        """
        declared = [
            "not-a-mapping",
            {"type": "select"},
            {
                "field": "region",
                "type": "select",
                "options": None,
                "default": {"nested": "object"},
            },
            {"field": "bad", "type": "select", "options": [[1, 2], None]},
        ]

        result = resolve_effective_filters(declared, [])

        assert [definition.field for definition in result.definitions] == [
            "region",
            "bad",
        ]
        assert result.definitions[0].options == []
        # The key was present and non-null, so a default was declared; nothing in
        # it is usable, which is an explicit empty selection, not "no default".
        assert result.definitions[0].default == []
        assert result.definitions[1].options == []
        assert result.conflicts == []


class TestSubmittedKeyAlias:
    """The D4 submitted-key alias: exact field, unambiguous name, else unchanged."""

    def test_exact_field_is_unchanged(self) -> None:
        """A key that already names an effective field passes through."""
        assert canonical_filter_field("region", ["region"], []) == "region"

    def test_unambiguous_bound_name_resolves_to_its_field(self) -> None:
        """An old bound-name key maps to the one field its binding names."""
        bound = _bound_filter("Region Control", field="region")

        assert canonical_filter_field("Region Control", ["region"], [bound]) == "region"

    def test_two_bindings_for_one_field_resolve(self) -> None:
        """Two bindings under one name but the same field are not ambiguous."""
        first = _bound_filter("Region Control", field="region")
        second = _bound_filter("Region Control", field="region")

        assert (
            canonical_filter_field("Region Control", ["region"], [first, second])
            == "region"
        )

    def test_ambiguous_bound_name_is_never_guessed(self) -> None:
        """A name two bindings map to two different fields passes through."""
        first = _bound_filter("Region Control", field="region")
        second = _bound_filter("Region Control", field="area")

        assert (
            canonical_filter_field(
                "Region Control", ["region", "area"], [first, second]
            )
            == "Region Control"
        )

    def test_unknown_key_passes_through(self) -> None:
        """A key naming no field and no binding stays verbatim (permissive)."""
        bound = _bound_filter("Region Control", field="region")

        assert canonical_filter_field("unknown", ["region"], [bound]) == "unknown"


class TestFilterValuesConsistency:
    """Tests for filter values consistency after upload in different modes."""

    async def test_filter_values_after_overwrite(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        owner_user,
        dashboard_with_filters,
        filter_csv_content: bytes,
        test_user: dict,
        per_user_upload_tree: Path,
    ) -> None:
        """Test filter values match uploaded data after OVERWRITE mode upload.

        Verifies that after an OVERWRITE upload:
        1. Filter values are cleared and rebuilt from new data
        2. Only the new data's categories are present in filter values
        """
        from mkobi.workers.data_worker import process_csv_background

        dashboard = dashboard_with_filters["dashboard"]

        # Grant edit access to test user
        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=owner_user.id,
            dashboard_id=dashboard.id,
            permission=DashboardPermission.EDIT,
        )
        await async_db_session.commit()

        upload_dir = per_user_upload_tree / str(test_user["id"])
        upload_dir.mkdir(parents=True, exist_ok=True)

        # Upload CSV file in OVERWRITE mode
        import tempfile

        with tempfile.NamedTemporaryFile(mode="wb", suffix=".csv", delete=False) as f:
            f.write(filter_csv_content)
            tmp_path = Path(f.name)

        try:
            with open(tmp_path, "rb") as f:
                upload_response = await authenticated_client.post(
                    f"/upload/{dashboard.id}?mode=overwrite",
                    files={"file": ("test_data.csv", f, "text/csv")},
                )

            assert upload_response.status_code == status.HTTP_201_CREATED
            task_id = upload_response.json()["task_id"]

            # Process the CSV file
            task_file = upload_dir / f"{task_id}.csv"
            result = await process_csv_background(
                file_path_str=str(task_file),
                task_id=str(task_id),
                dashboard_id_str=str(dashboard.id),
                processing_config_dict=None,
                mode="overwrite",
                db_session=async_db_session,
            )

            assert result["success"] is True

            # Verify filter values after OVERWRITE
            filter_values_repo = DashboardFilterValuesRepository()
            category_values = await filter_values_repo.get_filter_values(
                dashboard_id=dashboard.id,
                filter_name="category",
                db=async_db_session,
            )

            expected_categories = {"Books", "Clothing", "Electronics"}
            assert set(category_values) == expected_categories, (
                f"Expected categories {expected_categories}, got {set(category_values)}"
            )

            region_values = await filter_values_repo.get_filter_values(
                dashboard_id=dashboard.id,
                filter_name="region",
                db=async_db_session,
            )

            expected_regions = {"East", "North", "South"}
            assert set(region_values) == expected_regions, (
                f"Expected regions {expected_regions}, got {set(region_values)}"
            )
        finally:
            tmp_path.unlink(missing_ok=True)

    async def test_filter_values_after_append(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        owner_user,
        dashboard_with_filters,
        test_user: dict,
        per_user_upload_tree: Path,
    ) -> None:
        """Test filter values include all data after APPEND mode upload.

        Verifies that after an APPEND upload:
        1. Filter values are rebuilt from all accumulated data
        2. Values from both uploads are present in filter values
        """
        from mkobi.workers.data_worker import process_csv_background

        dashboard = dashboard_with_filters["dashboard"]

        # Grant edit access to test user
        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=owner_user.id,
            dashboard_id=dashboard.id,
            permission=DashboardPermission.EDIT,
        )
        await async_db_session.commit()

        upload_dir = per_user_upload_tree / str(test_user["id"])
        upload_dir.mkdir(parents=True, exist_ok=True)

        # First upload - categories Electronics, Clothing; regions North, South
        first_csv = b"""category,region,sales,profit
Electronics,North,100,25
Clothing,South,200,50
"""

        # Second upload - categories Books (new), Electronics (existing); East, West (new regions)
        second_csv = b"""category,region,sales,profit
Books,East,75,19
Electronics,West,150,37
"""

        import tempfile

        # Upload first file in APPEND mode
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".csv", delete=False) as f:
            f.write(first_csv)
            first_tmp = Path(f.name)

        try:
            with open(first_tmp, "rb") as f:
                upload_response = await authenticated_client.post(
                    f"/upload/{dashboard.id}?mode=append",
                    files={"file": ("first_data.csv", f, "text/csv")},
                )

            task_id_1 = upload_response.json()["task_id"]
            task_file_1 = upload_dir / f"{task_id_1}.csv"
            await process_csv_background(
                file_path_str=str(task_file_1),
                task_id=str(task_id_1),
                dashboard_id_str=str(dashboard.id),
                processing_config_dict=None,
                mode="append",
                db_session=async_db_session,
            )

            # Upload second file in APPEND mode
            with tempfile.NamedTemporaryFile(
                mode="wb", suffix=".csv", delete=False
            ) as f:
                f.write(second_csv)
                second_tmp = Path(f.name)

            try:
                with open(second_tmp, "rb") as f:
                    upload_response = await authenticated_client.post(
                        f"/upload/{dashboard.id}?mode=append",
                        files={"file": ("second_data.csv", f, "text/csv")},
                    )

                task_id_2 = upload_response.json()["task_id"]
                task_file_2 = upload_dir / f"{task_id_2}.csv"
                result = await process_csv_background(
                    file_path_str=str(task_file_2),
                    task_id=str(task_id_2),
                    dashboard_id_str=str(dashboard.id),
                    processing_config_dict=None,
                    mode="append",
                    db_session=async_db_session,
                )

                assert result["success"] is True

                # Verify filter values after APPEND - should have all categories
                filter_values_repo = DashboardFilterValuesRepository()
                category_values = await filter_values_repo.get_filter_values(
                    dashboard_id=dashboard.id,
                    filter_name="category",
                    db=async_db_session,
                )

                expected_categories = {"Books", "Clothing", "Electronics"}
                assert set(category_values) == expected_categories, (
                    f"Expected all categories {expected_categories}, got {set(category_values)}"
                )

                # Verify all regions are present
                region_values = await filter_values_repo.get_filter_values(
                    dashboard_id=dashboard.id,
                    filter_name="region",
                    db=async_db_session,
                )

                expected_regions = {"East", "North", "South", "West"}
                assert set(region_values) == expected_regions, (
                    f"Expected all regions {expected_regions}, got {set(region_values)}"
                )
            finally:
                second_tmp.unlink(missing_ok=True)
        finally:
            first_tmp.unlink(missing_ok=True)


class TestCanonicalFieldRoundTrip:
    """T-B27-1/T-B27-6: storage, options, wire key and predicate name one field.

    A bound filter whose ``name`` differs from its ``config.field`` must publish
    the field end to end: the stored ``dims`` key, the
    ``dashboard_filter_values.filter_name`` option key, the
    ``GET /filter-values?filter_name=<field>`` answer, the aggregate request key
    and the repository predicate. The filter-only field is deliberately absent
    from the chart's own axes so the grouping rule is exercised too.
    """

    async def test_bound_name_differs_from_field_round_trips(
        self, authenticated_client: AsyncClient, async_db_session
    ) -> None:
        import json

        import polars as pl
        from sqlalchemy import select

        from mkobi.db.models.aggregated_data import AggregatedData
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.workers.data_worker import _store_aggregates

        suffix = uuid4().hex[:8]
        control_name = f"Region Control {suffix}"
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"canonical_round_trip_{suffix}",
            description="canonical field round trip",
            template_release_id=THEISS_RELEASE_ID,
        )
        await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name=f"canonical_graph_{suffix}",
            type=GraphType.TABLE,
            config={"x": "category"},
            dimensions=["category"],
            metrics=["sales"],
        )
        region_filter = await FilterRepository().create(
            db=async_db_session,
            name=control_name,
            type=FilterType.SELECT,
            config={"field": "region"},
        )
        await DashboardFilterRepository().bind_filter(
            dashboard_id=dashboard.id,
            filter_id=region_filter.id,
            db=async_db_session,
        )
        await async_db_session.commit()

        # ``region`` is a filter-only field: it is not on the chart's axes.
        await _store_aggregates(
            df=pl.DataFrame({
                "category": ["A", "A", "B"],
                "region": ["North", "South", "North"],
                "sales": [10, 20, 30],
            }),
            dashboard_id=dashboard.id,
            task_id=str(uuid4()),
            mode="overwrite",
            db_session=async_db_session,
        )
        await async_db_session.commit()

        stored = (
            (
                await async_db_session.execute(
                    select(AggregatedData.dims).where(
                        AggregatedData.dashboard_id == dashboard.id
                    )
                )
            )
            .scalars()
            .all()
        )
        assert stored, "the upload must store rows"
        assert all("region" in dims for dims in stored), (
            "a filter-only field must enter every chart's group-by"
        )
        assert all(control_name not in dims for dims in stored), (
            "the bound filter's display name is never a storage key"
        )

        repo = DashboardFilterValuesRepository()
        assert await repo.get_filter_values(
            dashboard.id, "region", async_db_session
        ) == ["North", "South"]
        assert (
            await repo.get_filter_values(dashboard.id, control_name, async_db_session)
            == []
        )

        options = await authenticated_client.get(
            f"/dashboards/{dashboard.id}/filter-values",
            params={"filter_name": "region"},
        )
        assert options.status_code == status.HTTP_200_OK
        assert set(options.json()["values"]) == {"North", "South"}

        # The canonical field is accepted as an aggregate request key.
        by_field = await authenticated_client.get(
            "/data/aggregated",
            params={
                "dashboard_id": str(dashboard.id),
                "filters": json.dumps({"region": "North"}),
            },
        )
        assert by_field.status_code == status.HTTP_200_OK
        by_field_graphs = by_field.json()["graphs"]
        assert by_field_graphs[0]["returned_rows"] == 2
        assert "region" in by_field_graphs[0]["dimensions"]

        # The old bound-name key resolves through the D4 alias to the same field.
        by_name = await authenticated_client.get(
            "/data/aggregated",
            params={
                "dashboard_id": str(dashboard.id),
                "filters": json.dumps({control_name: "North"}),
            },
        )
        assert by_name.status_code == status.HTTP_200_OK
        assert by_name.json()["graphs"][0]["returned_rows"] == 2


# ---------------------------------------------------------------------------
# CHT-015 readiness: one rule, two surfaces, four distinct answers
# ---------------------------------------------------------------------------


async def _readiness_subject(
    async_db_session,
    user_id: UUID,
    *,
    field: str = "region",
    control_name: str | None = None,
) -> dict[str, Any]:
    """A standalone dashboard with one bound filter stored under ``field``.

    The bound filter's ``name`` deliberately differs from its field, so the
    pre-cutover storage key is knowable and a mixed generation is detectable.
    """
    from mkobi.db.repositories.graph_repo import GraphRepository

    suffix = uuid4().hex[:8]
    name = control_name or f"Control {suffix}"
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"readiness_{suffix}",
        config={
            "graph_types": ["bar"],
            "filters": [{"field": field, "type": "select"}],
        },
        template_release_id=THEISS_RELEASE_ID,
    )
    assert dashboard is not None
    graph = await GraphRepository().create(
        db=async_db_session,
        dashboard_id=dashboard.id,
        name=f"readiness_graph_{suffix}",
        type=GraphType.TABLE,
        config={"x": "category"},
        dimensions=["category"],
        metrics=["sales"],
    )
    assert graph is not None
    bound = await FilterRepository().create(
        db=async_db_session,
        name=name,
        type=FilterType.SELECT,
        config={"field": field},
    )
    assert bound is not None
    await DashboardFilterRepository().bind_filter(
        dashboard_id=dashboard.id, filter_id=bound.id, db=async_db_session
    )
    await AccessRepository().grant_access(
        db=async_db_session,
        user_id=user_id,
        dashboard_id=dashboard.id,
        permission=DashboardPermission.VIEW,
    )
    await async_db_session.commit()
    return {
        "dashboard": dashboard,
        "graph": graph,
        "field": field,
        "control_name": name,
    }


async def _store_rows(
    async_db_session, subject: dict[str, Any], dims_rows: list[dict[str, Any]]
) -> None:
    """Store one aggregate row per ``dims`` mapping through the canonical store."""
    from mkobi.data.storage.manager import StorageManager

    await StorageManager(db=async_db_session).save_aggregates(
        dashboard_id=subject["dashboard"].id,
        aggregates=[
            {
                "graph_id": subject["graph"].id,
                "dims": dims,
                "metrics": {"sales": 10 + index},
            }
            for index, dims in enumerate(dims_rows)
        ],
        clear_old=True,
    )
    await async_db_session.commit()


async def _publish_vocabulary(
    async_db_session, subject: dict[str, Any], values: list[str]
) -> None:
    """Publish the option vocabulary the worker would have written for the field."""
    await DashboardFilterValuesRepository().save_filter_values(
        subject["dashboard"].id, subject["field"], values, async_db_session
    )
    await async_db_session.commit()


async def _detail_definition(
    authenticated_client: AsyncClient, dashboard_id: UUID
) -> dict[str, Any]:
    """The one published definition on the dashboard detail read."""
    response = await authenticated_client.get(f"/dashboards/{dashboard_id}")
    assert response.status_code == status.HTTP_200_OK, response.text
    definitions = response.json()["effective_filters"]["definitions"]
    assert len(definitions) == 1, definitions
    return definitions[0]


async def _filtered_response(
    authenticated_client: AsyncClient, dashboard_id: UUID, filters: dict[str, Any]
) -> Any:
    import json

    return await authenticated_client.get(
        "/data/aggregated",
        params={"dashboard_id": str(dashboard_id), "filters": json.dumps(filters)},
    )


class TestFilterReadinessVerdict:
    """The pure readiness rule: vocabulary first, degraded evidence only on silence."""

    def test_published_vocabulary_is_ready_without_degraded_evidence(self) -> None:
        """One indexed seek settles readiness; the aggregate probe is not needed."""
        verdict = filter_readiness(vocabulary_present=True)

        assert verdict.availability is FilterAvailability.READY
        assert verdict.reason is None

    def test_no_stored_rows_is_no_data_not_unavailable(self) -> None:
        """Zero rows is the ordinary empty answer, never a conflict."""
        verdict = filter_readiness(
            vocabulary_present=False,
            has_rows=False,
            key_present=False,
            legacy_key_present=False,
        )

        assert verdict.availability is FilterAvailability.NO_DATA
        assert verdict.reason is None

    def test_rows_without_the_key_is_the_absent_dimension(self) -> None:
        """Rows exist but the canonical key does not: the old generation."""
        verdict = filter_readiness(
            vocabulary_present=False,
            has_rows=True,
            key_present=False,
            legacy_key_present=False,
        )

        assert verdict.availability is FilterAvailability.UNAVAILABLE
        assert verdict.reason is FilterUnavailableReason.DIMENSION_ABSENT

    def test_rows_with_a_null_key_and_no_legacy_key_is_ready(self) -> None:
        """A present key holding only JSON null is a real, addressable dimension."""
        verdict = filter_readiness(
            vocabulary_present=False,
            has_rows=True,
            key_present=True,
            legacy_key_present=False,
        )

        assert verdict.availability is FilterAvailability.READY
        assert verdict.reason is None

    def test_both_generations_present_is_generation_mixed(self) -> None:
        """A known old key alongside the canonical key is a mixed generation."""
        verdict = filter_readiness(
            vocabulary_present=False,
            has_rows=True,
            key_present=True,
            legacy_key_present=True,
        )

        assert verdict.availability is FilterAvailability.UNAVAILABLE
        assert verdict.reason is FilterUnavailableReason.GENERATION_MIXED

    def test_missing_degraded_evidence_is_refused(self) -> None:
        """A silent vocabulary without the aggregate probe must not guess."""
        with pytest.raises(ValueError, match="presence probe is required"):
            filter_readiness(vocabulary_present=False)


class TestFilterReadinessEnforcement:
    """The four answers stay distinct, and the detail verdict equals the refusal."""

    async def test_missing_canonical_key_refuses_filtered_and_keeps_unfiltered(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Old generation: the filtered read is a named 409, unfiltered stays 200."""
        subject = await _readiness_subject(async_db_session, test_user["id"])
        # The stored rows predate the canonical key: they carry ``category`` only.
        await _store_rows(
            async_db_session, subject, [{"category": "A"}, {"category": "B"}]
        )
        dashboard_id = subject["dashboard"].id

        definition = await _detail_definition(authenticated_client, dashboard_id)
        assert definition["availability"] == FilterAvailability.UNAVAILABLE.value
        assert (
            definition["unavailable_reason"]
            == FilterUnavailableReason.DIMENSION_ABSENT.value
        )

        filtered = await _filtered_response(
            authenticated_client, dashboard_id, {"region": "North"}
        )
        assert filtered.status_code == status.HTTP_409_CONFLICT
        assert filtered.headers["content-type"].startswith("application/problem+json")
        problem = filtered.json()
        assert problem["code"] == "DASHBOARD_FILTER_DIMENSION_UNAVAILABLE"
        assert problem["title"] == "Filter dimension unavailable pending rebuild"
        # The denied detail names exactly these members: no row count and no
        # configured limit travels with the refusal.
        assert set(problem["details"]) == {
            "dashboard_id",
            "field",
            "declared_type",
            "state",
            "remedy",
        }
        assert problem["details"]["dashboard_id"] == str(dashboard_id)
        assert problem["details"]["field"] == "region"
        assert problem["details"]["declared_type"] == "select"
        assert problem["details"]["state"] == "dimension_absent"
        assert "re-run processing" in problem["details"]["remedy"].lower()

        unfiltered = await authenticated_client.get(
            "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
        )
        assert unfiltered.status_code == status.HTTP_200_OK
        assert unfiltered.json()["graphs"][0]["returned_rows"] == 2

    async def test_rebuilt_data_with_an_unmatched_value_is_an_empty_chart(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A legitimate value with no matches is an ordinary empty result."""
        subject = await _readiness_subject(async_db_session, test_user["id"])
        await _store_rows(
            async_db_session,
            subject,
            [
                {"category": "A", "region": "North"},
                {"category": "B", "region": "South"},
            ],
        )
        dashboard_id = subject["dashboard"].id

        definition = await _detail_definition(authenticated_client, dashboard_id)
        assert definition["availability"] == FilterAvailability.READY.value
        assert definition["unavailable_reason"] is None

        response = await _filtered_response(
            authenticated_client, dashboard_id, {"region": "West"}
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["graphs"][0]["returned_rows"] == 0

    async def test_no_stored_rows_is_no_data_on_both_surfaces(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Zero rows is published as ``no_data`` and never refused."""
        subject = await _readiness_subject(async_db_session, test_user["id"])
        dashboard_id = subject["dashboard"].id

        definition = await _detail_definition(authenticated_client, dashboard_id)
        assert definition["availability"] == FilterAvailability.NO_DATA.value
        assert definition["unavailable_reason"] is None

        response = await _filtered_response(
            authenticated_client, dashboard_id, {"region": "North"}
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["graphs"][0]["returned_rows"] == 0

    async def test_all_null_vocabulary_is_ready_and_a_concrete_value_is_empty(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """An all-null dimension is addressable: vocabulary empty but the key exists."""
        subject = await _readiness_subject(async_db_session, test_user["id"])
        await _store_rows(
            async_db_session,
            subject,
            [
                {"category": "A", "region": None},
                {"category": "B", "region": None},
            ],
        )
        dashboard_id = subject["dashboard"].id

        definition = await _detail_definition(authenticated_client, dashboard_id)
        assert definition["availability"] == FilterAvailability.READY.value
        assert definition["unavailable_reason"] is None

        response = await _filtered_response(
            authenticated_client, dashboard_id, {"region": "North"}
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["graphs"][0]["returned_rows"] == 0

    async def test_mixed_generation_is_refused_with_the_known_old_key(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Both the canonical key and the known old key exist: generation_mixed.

        The canonical rows here carry a JSON ``null`` value, so the option
        vocabulary is silent and the degraded arm runs; the old bound-name key is
        still present on the same rows, which is exactly the undetectable-in-append
        hazard the predicate closes where the old key is knowable.
        """
        subject = await _readiness_subject(async_db_session, test_user["id"])
        legacy_key = subject["control_name"]
        await _store_rows(
            async_db_session,
            subject,
            [
                {"category": "A", "region": None, legacy_key: "North"},
                {"category": "B", "region": None, legacy_key: "South"},
            ],
        )
        dashboard_id = subject["dashboard"].id

        definition = await _detail_definition(authenticated_client, dashboard_id)
        assert definition["availability"] == FilterAvailability.UNAVAILABLE.value
        assert (
            definition["unavailable_reason"]
            == FilterUnavailableReason.GENERATION_MIXED.value
        )

        # Submitting the old bound name resolves to the field and still refuses.
        response = await _filtered_response(
            authenticated_client, dashboard_id, {legacy_key: "North"}
        )
        assert response.status_code == status.HTTP_409_CONFLICT
        details = response.json()["details"]
        assert details["state"] == "generation_mixed"
        assert details["field"] == "region"
        assert details["submitted_key"] == legacy_key

    async def test_published_vocabulary_is_ready_and_serves_the_filtered_rows(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The normal arm: a published option vocabulary answers readiness at once."""
        subject = await _readiness_subject(async_db_session, test_user["id"])
        await _store_rows(
            async_db_session,
            subject,
            [
                {"category": "A", "region": "North"},
                {"category": "B", "region": "South"},
            ],
        )
        await _publish_vocabulary(async_db_session, subject, ["North", "South"])
        dashboard_id = subject["dashboard"].id

        definition = await _detail_definition(authenticated_client, dashboard_id)
        assert definition["availability"] == FilterAvailability.READY.value

        response = await _filtered_response(
            authenticated_client, dashboard_id, {"region": "North"}
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["graphs"][0]["returned_rows"] == 1

    async def test_one_rule_two_surfaces_agree_on_every_dataset(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The published availability and the enforced answer are one verdict.

        Each dataset is probed twice: the detail read's ``availability`` and the
        filtered request's status. An ``unavailable`` verdict must be refused
        with the 409; ``ready`` and ``no_data`` must be served.
        """
        datasets: list[tuple[str, list[dict[str, Any]]]] = [
            ("absent", [{"category": "A"}]),
            ("null", [{"category": "A", "region": None}]),
            ("ready", [{"category": "A", "region": "North"}]),
        ]

        for label, rows in datasets:
            subject = await _readiness_subject(async_db_session, test_user["id"])
            await _store_rows(async_db_session, subject, [dict(row) for row in rows])
            dashboard_id = subject["dashboard"].id

            definition = await _detail_definition(authenticated_client, dashboard_id)
            response = await _filtered_response(
                authenticated_client, dashboard_id, {"region": "North"}
            )

            if definition["availability"] == FilterAvailability.UNAVAILABLE.value:
                assert response.status_code == status.HTTP_409_CONFLICT, label
            else:
                assert response.status_code == status.HTTP_200_OK, label

            if label == "absent":
                assert definition["availability"] == "unavailable"
                assert response.status_code == status.HTTP_409_CONFLICT
            elif label == "null":
                assert definition["availability"] == "ready"
                assert response.status_code == status.HTTP_200_OK
            else:
                assert definition["availability"] == "ready"
                assert response.json()["graphs"][0]["returned_rows"] == 1

    async def test_package_bound_dashboard_never_answers_the_dimension_refusal(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """The package refusal keeps precedence over the readiness refusal."""
        from mkobi.dashboard_packages.registry import load_dashboard_package
        from mkobi.models.dashboard_package import (
            DashboardPackageBinding,
            DashboardPackageRuntimeIds,
        )

        suffix = uuid4().hex[:8]
        snapshot = load_dashboard_package("theiss")
        binding = DashboardPackageBinding(
            package_key="theiss",
            schema_version=snapshot.manifest.schema_version,
            version=snapshot.manifest.version,
            processor_key=snapshot.manifest.processor,
            processor_version=snapshot.manifest.processor_version,
            snapshot=snapshot,
            fingerprint="0" * 64,
            data_contract_fingerprint="0" * 64,
            definition_revision=1,
            runtime_ids=DashboardPackageRuntimeIds(),
        )
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"readiness_package_{suffix}",
            config={
                "graph_types": ["bar"],
                "filters": [{"field": "region", "type": "select"}],
                "package_binding": binding.model_dump(mode="json"),
            },
            template_release_id=THEISS_RELEASE_ID,
        )
        assert dashboard is not None
        await AccessRepository().grant_access(
            db=async_db_session,
            user_id=test_user["id"],
            dashboard_id=dashboard.id,
            permission=DashboardPermission.VIEW,
        )
        await async_db_session.commit()

        response = await _filtered_response(
            authenticated_client, dashboard.id, {"region": "North"}
        )

        assert response.status_code == status.HTTP_409_CONFLICT
        assert response.json()["code"] == "DASHBOARD_PACKAGE_QUERY_REQUIRED"
        assert response.json()["details"]["use"]["path"].endswith("/package-query")

    async def test_unfiltered_read_never_pays_a_readiness_probe(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """A dashboard with declared filters still serves its unfiltered chart."""
        subject = await _readiness_subject(async_db_session, test_user["id"])
        await _store_rows(async_db_session, subject, [{"category": "A"}])
        dashboard_id = subject["dashboard"].id

        response = await authenticated_client.get(
            "/data/aggregated", params={"dashboard_id": str(dashboard_id)}
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["graphs"][0]["returned_rows"] == 1


class TestReadinessProbePlans:
    """Real-PostgreSQL access paths for both probe arms (T-B28-8).

    The assertion is on the plan's chosen access path, never on latency. The
    vocabulary arm must reach ``idx_dashboard_filter_values_lookup``. The
    presence arm must stay index-bounded and scan-free: on the real schema the
    planner bounds the three existence subqueries with the existing
    ``dashboard_id`` index prefix and applies the jsonb key test as a filter, so
    the dashboard's slice is what bounds the probe. The key predicate's own GIN
    access path is recorded separately, without the dashboard prefix, because
    that is the statement shape where the planner can only choose
    ``idx_aggregated_data_dims_gin``. ``seqscan`` is disabled for the session so
    each plan states the index the schema offers instead of the scan a
    three-row table would otherwise invite.
    """

    async def test_both_probe_arms_reach_their_indexes(
        self, async_db_session, async_test_engine, test_user: dict
    ) -> None:
        import json

        from sqlalchemy import Text, literal, select, text

        from mkobi.db.models.aggregated_data import AggregatedData
        from mkobi.db.repositories.aggregated_data_repo import (
            AggregatedDataRepository,
        )
        from mkobi.db.repositories.dashboard_filter_values_repo import (
            DashboardFilterValuesRepository,
        )

        subject = await _readiness_subject(async_db_session, test_user["id"])
        await _store_rows(
            async_db_session,
            subject,
            [
                {"category": "A", "region": "North"},
                {"category": "B", "region": "South"},
            ],
        )
        await _publish_vocabulary(async_db_session, subject, ["North", "South"])
        dashboard_id = subject["dashboard"].id

        await async_db_session.execute(text("SET LOCAL enable_seqscan = off"))

        def _plan(statement: Any) -> str:
            compiled = statement.compile(
                dialect=async_db_session.bind.dialect,
                compile_kwargs={"literal_binds": True},
            )
            return str(compiled)

        async def _explain(statement: Any) -> str:
            sql = _plan(statement)
            explained = await async_db_session.execute(
                text(f"EXPLAIN (FORMAT JSON) {sql}")
            )
            return json.dumps(explained.scalar_one())

        vocabulary_plan = await _explain(
            DashboardFilterValuesRepository.present_filter_names_statement(
                dashboard_id, [subject["field"]]
            )
        )
        presence_statement = AggregatedDataRepository.dimension_presence_statement(
            dashboard_id,
            subject["field"],
            legacy_fields=(subject["control_name"],),
        )
        presence_plan = await _explain(presence_statement)
        key_plan = await _explain(
            select(literal(1))
            .where(AggregatedData.dims.op("?")(literal(subject["field"], Text)))
            .limit(1)
        )

        # Arm 1: the unique lookup index answers (dashboard_id, filter_name).
        assert "idx_dashboard_filter_values_lookup" in vocabulary_plan, vocabulary_plan

        # Arm 2: every subquery is index-bounded by the dashboard prefix and the
        # jsonb key test rides as a filter; no sequential scan anywhere.
        assert "Seq Scan" not in presence_plan, presence_plan
        assert "Index" in presence_plan, presence_plan
        assert "dashboard_id" in presence_plan, presence_plan
        assert "dims ? " in presence_plan, presence_plan

        # The key predicate's own access path: the existing jsonb GIN index.
        assert "idx_aggregated_data_dims_gin" in key_plan, key_plan

        # A plan name is not the assertion: execute the statement the readiness
        # rule runs, at the planner's own settings (the plans above were taken
        # with the sequential scan disabled, which is why they are shape evidence
        # only), and check what it answers and what it reads.
        #
        # The execution is isolated the same way ``tests/test_aggregated_dims_index_gate.py``
        # isolates its populated measurements: one rolled-back transaction hides
        # every other dashboard's aggregated rows and re-takes the statistics, so
        # the bound below is about this fixture and not about the rows earlier
        # modules left in the shared test database. Without it a sequential scan
        # invited by the fixture's two rows would filter whatever else is stored
        # and the bound would fail with test order.
        async with async_test_engine.connect() as connection:
            transaction = await connection.begin()
            try:
                await connection.execute(
                    text(
                        "delete from aggregated_data where dashboard_id <> "
                        "CAST(:keep AS uuid)"
                    ),
                    {"keep": str(dashboard_id)},
                )
                await connection.execute(text("analyze aggregated_data"))
                executed = await connection.execute(
                    text(
                        "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "
                        f"{_plan(presence_statement)}"
                    )
                )
                raw_plan = executed.scalar_one()
            finally:
                await transaction.rollback()
        executed_plan = json.loads(raw_plan) if isinstance(raw_plan, str) else raw_plan

        def _filtered_rows(node: dict[str, Any]) -> float:
            """The largest ``Rows Removed by Filter`` anywhere in a plan tree."""
            total = (node.get("Rows Removed by Filter") or 0) * (
                node.get("Actual Loops") or 1
            )
            for child in node.get("Plans") or []:
                total = max(total, _filtered_rows(child))
            return total

        answer = await AggregatedDataRepository().dimension_presence(
            dashboard_id,
            subject["field"],
            async_db_session,
            legacy_fields=(subject["control_name"],),
        )
        assert answer == (True, True, False), answer
        assert executed_plan[0]["Execution Time"] < 250.0, executed_plan[0]
        assert _filtered_rows(executed_plan[0]["Plan"]) <= 10, executed_plan[0]["Plan"]
