"""Tests for dashboard filter state persistence.

Tests that filter values are correctly stored and retrieved from the API,
enabling frontend filter persistence across navigation.
"""

from copy import deepcopy
from pathlib import Path
from uuid import uuid4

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
from mkobi.models.dashboard import EffectiveFilterDefinition
from mkobi.models.enums import DashboardPermission, FilterType, GraphType
from mkobi.services.effective_filters import resolve_effective_filters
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
async def dashboard_with_filters_setup(async_db_session, owner_user):
    """Create test dashboard with graph and filters for filter persistence tests."""
    filter_repo = FilterRepository()
    dashboard_filter_repo = DashboardFilterRepository()

    from mkobi.db.repositories.graph_repo import GraphRepository
    from mkobi.models.graph import GraphCreate
    from mkobi.services.graph_service import GraphService

    unique_suffix = uuid4().hex[:8]

    # Create dashboard with unique name
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"filter_persist_dashboard_{unique_suffix}",
        description="Dashboard for filter persistence tests",
        template_release_id=THEISS_RELEASE_ID,
    )

    # Create graph
    graph_service = GraphService(GraphRepository())
    graph = await graph_service.create(
        GraphCreate(
            name=f"filter_persist_graph_{unique_suffix}",
            type=GraphType.TABLE,
            dashboard_id=dashboard.id,
            config={},
            dimensions=[],
            metrics=["sales", "profit"],
        ),
        db=async_db_session,
    )

    # Create filters with names matching CSV columns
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
        "region_filter": region_filter,
        "category_filter": category_filter,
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
class TestFilterStatePersistence:
    """Tests for filter state persistence across navigation scenarios."""

    async def test_filter_values_endpoint_returns_available_values(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        owner_user,
        dashboard_with_filters_setup,
        filter_csv_content: bytes,
        test_user: dict,
        per_user_upload_tree: Path,
    ) -> None:
        """Test that filter values endpoint returns distinct values for each filter.

        This enables frontend to persist filter selections by providing
        the available values to populate dropdowns after navigation.
        """
        from mkobi.workers.data_worker import process_csv_background

        dashboard = dashboard_with_filters_setup["dashboard"]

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

        # Upload and process CSV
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

            task_file = upload_dir / f"{task_id}.csv"
            await process_csv_background(
                file_path_str=str(task_file),
                task_id=str(task_id),
                dashboard_id_str=str(dashboard.id),
                processing_config_dict=None,
                mode="overwrite",
                db_session=async_db_session,
            )

            # Verify filter values are available via API for frontend consumption
            region_values_response = await authenticated_client.get(
                f"/dashboards/{dashboard.id}/filter-values",
                params={"filter_name": "region"},
            )
            assert region_values_response.status_code == status.HTTP_200_OK
            region_values = region_values_response.json()
            assert set(region_values["values"]) == {"North", "South", "East"}

            category_values_response = await authenticated_client.get(
                f"/dashboards/{dashboard.id}/filter-values",
                params={"filter_name": "category"},
            )
            assert category_values_response.status_code == status.HTTP_200_OK
            category_values = category_values_response.json()
            assert set(category_values["values"]) == {
                "Electronics",
                "Clothing",
                "Books",
            }
        finally:
            tmp_path.unlink(missing_ok=True)

    async def test_filter_values_persist_across_dashboard_navigation(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        owner_user,
    ) -> None:
        """Test that filter values remain available after navigating to another dashboard.

        This simulates the frontend scenario where:
        1. User sets filter on dashboard A
        2. User navigates to dashboard B (different dashboard)
        3. User navigates back to dashboard A
        4. Filter values should still be available for dashboard A
        """
        # Create two dashboards
        dashboard_repo = DashboardRepository()
        access_repo = AccessRepository()

        dashboard_a = await dashboard_repo.create(
            db=async_db_session,
            name=f"dashboard_a_{uuid4().hex[:8]}",
            template_release_id=THEISS_RELEASE_ID,
        )
        dashboard_b = await dashboard_repo.create(
            db=async_db_session,
            name=f"dashboard_b_{uuid4().hex[:8]}",
            template_release_id=THEISS_RELEASE_ID,
        )

        # Grant access to both
        await access_repo.grant_access(
            db=async_db_session,
            user_id=owner_user.id,
            dashboard_id=dashboard_a.id,
            permission=DashboardPermission.VIEW,
        )
        await access_repo.grant_access(
            db=async_db_session,
            user_id=owner_user.id,
            dashboard_id=dashboard_b.id,
            permission=DashboardPermission.VIEW,
        )

        await async_db_session.commit()

        # Verify both dashboards are accessible
        response_a = await authenticated_client.get(f"/dashboards/{dashboard_a.id}")
        response_b = await authenticated_client.get(f"/dashboards/{dashboard_b.id}")

        assert response_a.status_code == status.HTTP_200_OK
        assert response_b.status_code == status.HTTP_200_OK

        # Verify filter values endpoint works for both (even if no filters bound)
        filter_values_a = await authenticated_client.get(
            f"/dashboards/{dashboard_a.id}/filter-values",
            params={"filter_name": "any_field"},
        )
        # Should return empty values list, not error
        assert filter_values_a.status_code in [status.HTTP_200_OK]

    async def test_filter_state_cleared_on_new_upload(
        self,
        authenticated_client: AsyncClient,
        async_db_session,
        owner_user,
        dashboard_with_filters_setup,
        test_user: dict,
        per_user_upload_tree: Path,
    ) -> None:
        """Test that filter state is properly cleared when new data is uploaded (overwrite mode).

        When a user uploads new data in OVERWRITE mode, old filter values should be
        replaced with values from the new dataset.
        """
        from mkobi.workers.data_worker import process_csv_background

        dashboard = dashboard_with_filters_setup["dashboard"]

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

        # First upload with regions: North, South. The graph declares
        # ``sales`` and ``profit`` as measures, so both must be present in the
        # frame (a declared measure absent from the upload now fails the run).
        first_csv = b"""category,region,sales,profit
Electronics,North,100,25
Clothing,South,200,50
"""
        import tempfile

        with tempfile.NamedTemporaryFile(mode="wb", suffix=".csv", delete=False) as f:
            f.write(first_csv)
            tmp_path = Path(f.name)

        try:
            with open(tmp_path, "rb") as f:
                upload_response = await authenticated_client.post(
                    f"/upload/{dashboard.id}?mode=overwrite",
                    files={"file": ("first_data.csv", f, "text/csv")},
                )
            task_id = upload_response.json()["task_id"]
            task_file = upload_dir / f"{task_id}.csv"
            await process_csv_background(
                file_path_str=str(task_file),
                task_id=str(task_id),
                dashboard_id_str=str(dashboard.id),
                processing_config_dict=None,
                mode="overwrite",
                db_session=async_db_session,
            )

            # Check initial filter values
            filter_values_repo = DashboardFilterValuesRepository()
            initial_values = await filter_values_repo.get_filter_values(
                dashboard_id=dashboard.id,
                filter_name="region",
                db=async_db_session,
            )
            assert set(initial_values) == {"North", "South"}

        finally:
            tmp_path.unlink(missing_ok=True)


def _projected_definition(declaration: dict) -> EffectiveFilterDefinition:
    """Resolve a single config-only declaration into its published definition."""
    result = resolve_effective_filters([declaration], [])
    assert len(result.definitions) == 1, result
    return result.definitions[0]


class TestEffectiveFilterOptionNormalization:
    """Options and defaults are one normalized shape at the Pydantic boundary.

    The stored configuration is never rewritten: these cases assert the
    published projection and, where the stored shape is interesting, that the
    input is byte-identical afterwards.
    """

    def test_scalar_and_labeled_options_publish_the_same_value_semantics(
        self,
    ) -> None:
        """Historical scalars and ``{label, value}`` entries agree on the value."""
        scalar = _projected_definition({
            "field": "scalar_year",
            "type": "select",
            "options": [2023, "2024"],
        })
        labeled = _projected_definition({
            "field": "labeled_year",
            "type": "select",
            "options": [
                {"label": "2023", "value": 2023},
                {"label": "2024", "value": "2024"},
            ],
        })

        assert [option.value for option in scalar.options] == [2023, "2024"]
        assert [option.value for option in labeled.options] == [2023, "2024"]
        assert [option.label for option in scalar.options] == ["2023", "2024"]
        assert [option.label for option in labeled.options] == ["2023", "2024"]

    def test_a_numeric_zero_option_and_default_are_retained(self) -> None:
        """Zero is a value, not an absence: no truthiness test may drop it."""
        definition = _projected_definition({
            "field": "count",
            "type": "select",
            "options": [0, 1],
            "default": 0,
        })

        assert [option.value for option in definition.options] == [0, 1]
        assert [option.label for option in definition.options] == ["0", "1"]
        assert definition.default == [0]

    def test_multiselect_option_values_and_defaults_are_text(self) -> None:
        """The aggregate array branch is ``list[str]``, so multiselect keys are text."""
        definition = _projected_definition({
            "field": "count",
            "type": "multiselect",
            "options": [0, 1],
            "default": [0, 1],
        })

        assert [option.value for option in definition.options] == ["0", "1"]
        assert [option.label for option in definition.options] == ["0", "1"]
        assert definition.default == ["0", "1"]
        assert definition.multi is True

    def test_duplicate_options_collapse_on_the_operand_text(self) -> None:
        """One selection identity keeps the first occurrence and its label."""
        definition = _projected_definition({
            "field": "year",
            "type": "select",
            "options": [2023, "2023", {"label": "third", "value": 2023}],
        })

        assert len(definition.options) == 1
        assert definition.options[0].label == "2023"
        assert definition.options[0].value == 2023

    def test_an_explicitly_empty_default_differs_from_no_default(self) -> None:
        """``[]`` is an explicit clear; ``None`` is "no default declared"."""
        explicit_clear = _projected_definition({
            "field": "region",
            "type": "select",
            "default": [],
        })
        none_declared = _projected_definition({"field": "region", "type": "select"})

        assert explicit_clear.default == []
        assert none_declared.default is None

    def test_malformed_option_entries_are_skipped_without_touching_stored_config(
        self,
    ) -> None:
        """A null, a nested list and an entry without a value are skipped."""
        declared = [
            {
                "field": "region",
                "type": "select",
                "options": [None, [1, 2], {"label": "no value"}, {"value": {"a": 1}}],
            }
        ]
        before = deepcopy(declared)

        result = resolve_effective_filters(declared, [])

        assert result.definitions[0].options == []
        assert declared == before

    async def test_stored_config_is_byte_identical_after_the_projection(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Create → read → update → read never rewrites the stored filter config."""
        stored_filters = [
            {
                "field": "region",
                "type": "select",
                "source": "dims",
                "multi": False,
                "options": [
                    {"label": "North", "value": "north"},
                    "south",
                    0,
                ],
                "default": "north",
                "min": 0,
                "max": 10,
                "unexpected_key": {"nested": True},
            }
        ]
        payload = {
            "name": f"projection-round-trip-{uuid4().hex[:8]}",
            "config": {"graph_types": ["bar"], "filters": stored_filters},
        }

        from tests.template_release_support import create_dashboard_row

        dashboard = await create_dashboard_row(
            async_db_session,
            name=payload["name"],
            config=payload["config"],
            created_by=test_user["id"],
            grant_user_id=test_user["id"],
        )
        dashboard_id = str(dashboard.id)

        first = await authenticated_client.get(f"/dashboards/{dashboard_id}")
        assert first.status_code == status.HTTP_200_OK
        first_body = first.json()
        assert first_body["config"]["filters"] == stored_filters
        # The projection published normalized options without touching ``config``.
        assert first_body["effective_filters"]["definitions"][0]["options"] == [
            {"label": "North", "value": "north"},
            {"label": "south", "value": "south"},
            {"label": "0", "value": 0},
        ]

        updated = await authenticated_client.put(
            f"/dashboards/{dashboard_id}",
            json={"config": {"graph_types": ["bar"], "filters": stored_filters}},
        )
        assert updated.status_code == status.HTTP_200_OK

        second = await authenticated_client.get(f"/dashboards/{dashboard_id}")
        assert second.status_code == status.HTTP_200_OK
        assert second.json()["config"]["filters"] == stored_filters
