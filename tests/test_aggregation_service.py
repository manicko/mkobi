"""Tests for AggregationService business logic."""

import datetime as dt
import typing
from unittest.mock import MagicMock
from uuid import uuid4

import polars as pl
import pytest

from mkobi.models.enums import AggregationFunctionEnum, ErrorCode
from mkobi.models.measure_keys import build_measure_key
from mkobi.services.aggregation_service import (
    _MAX_MISSING_CHART_NAMES,
    _MAX_MISSING_FIELD_NAMES_PER_GRAPH,
    AggregationService,
    _coerce_dim_value,
    _missing_declared_fields_detail,
)
from mkobi.utils.exceptions import AppException


class TestAggregationService:
    """Unit tests for AggregationService business logic."""

    @pytest.fixture
    def aggregation_service(self):
        """Create AggregationService instance."""
        return AggregationService()

    @pytest.fixture
    def sample_dataframe(self):
        """Create sample DataFrame for testing."""
        return pl.DataFrame({
            "category": ["A", "A", "B", "B", "C", "C"],
            "region": ["North", "South", "North", "South", "North", "South"],
            "sales": [100, 150, 200, 250, 300, 350],
            "profit": [10, 20, 30, 40, 50, 60],
        })

    def _make_graph_read(
        self,
        graph_id=None,
        dashboard_id=None,
        name="Test Graph",
        dimensions=None,
        metrics=None,
    ):
        """Create a mock GraphRead-like object for testing.

        ``dimensions``/``metrics`` default to one valid column each but an
        explicit empty list is preserved (a dimensionless chart is a valid
        configuration), so the caller must pass ``[]`` rather than rely on
        truthiness.
        """
        obj = MagicMock()
        obj.id = graph_id or uuid4()
        obj.dashboard_id = dashboard_id or uuid4()
        obj.name = name
        obj.dimensions = ["category"] if dimensions is None else dimensions
        obj.metrics = ["sales"] if metrics is None else metrics
        return obj

    # --- aggregate_for_dashboard tests ---

    async def test_aggregate_for_dashboard_basic(
        self, aggregation_service, sample_dataframe
    ):
        """Test basic aggregation with one graph."""
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["category"],
            metrics=["sales"],
        )

        results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=[],
        )

        assert len(results) > 0
        assert all("dashboard_id" in r for r in results)
        assert all("graph_id" in r for r in results)
        assert all("dims" in r for r in results)
        assert all("metrics" in r for r in results)

    async def test_aggregate_for_dashboard_multiple_graphs(
        self, aggregation_service, sample_dataframe
    ):
        """Test aggregation with multiple graphs."""
        dashboard_id = uuid4()
        graph1 = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["category"],
            metrics=["sales"],
        )
        graph2 = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["region"],
            metrics=["profit"],
        )

        results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph1, graph2],
            filter_fields=[],
        )

        # Should have results from both graphs
        assert len(results) >= 2

    async def test_aggregate_for_dashboard_with_dashboard_filters(
        self, aggregation_service, sample_dataframe
    ):
        """Test aggregation includes dashboard filter dimensions."""
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["category"],
            metrics=["sales"],
        )
        results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=["region"],
        )

        assert len(results) > 0
        # Region should be included in dimensions
        for r in results:
            assert "dims" in r

    async def test_aggregate_for_dashboard_deduplicates_shared_filter_name(
        self, aggregation_service, sample_dataframe
    ):
        """Test a graph dimension and filter sharing a name do not duplicate the key.

        Before the de-duplication fix the group key became ["region", "region"],
        which made Polars raise DuplicateError and every upload fail.
        """
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["region"],
            metrics=["sales"],
        )

        results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=["region"],
        )

        # Aggregation completes and yields exactly one row per distinct region.
        assert len(results) == 2
        regions = sorted(r["dims"]["region"] for r in results)
        assert regions == ["North", "South"]
        for r in results:
            assert list(r["dims"].keys()) == ["region"]

    async def test_aggregate_for_dashboard_dedup_preserves_first_seen_order(
        self, aggregation_service, sample_dataframe
    ):
        """Test the de-duplicated group key keeps graph dimensions first.

        The group key is de-duplicated in first-seen order, so graph dimensions
        stay ahead of filter-only names. An unordered construct such as set()
        would lose this order; the dims key order exposes it.
        """
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["region", "category"],
            metrics=["sales"],
        )

        results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=["category"],
        )

        assert len(results) > 0
        # Graph dimension "region" precedes "category"; "category" is not repeated.
        for r in results:
            assert list(r["dims"].keys()) == ["region", "category"]

    async def test_aggregate_for_dashboard_no_overlap_is_unchanged(
        self, aggregation_service, sample_dataframe
    ):
        """Test a dashboard with no overlapping filter keeps dims unchanged."""
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["category"],
            metrics=["sales"],
        )

        results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=["region"],
        )

        # No overlap: both distinct dims are kept in first-seen order, so the
        # de-duplication is a no-op for the common case (3 categories x 2 regions).
        assert len(results) == 6
        for r in results:
            assert list(r["dims"].keys()) == ["category", "region"]

    async def test_aggregate_for_dashboard_declaration_only_field_enters_group_by(
        self, aggregation_service, sample_dataframe
    ):
        """A declared-but-unbound field enters every chart's group-by.

        The field list is the resolver's effective set, not the bound-filter
        list: a declaration with no binding still supplies a dimension, so its
        key is stored even for a chart whose own axes exclude it. A field absent
        from the frame adds nothing.
        """
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["category"],
            metrics=["sales"],
        )

        results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=["region", "not_in_frame"],
        )

        # category x region, and the absent field is dropped rather than failing.
        assert len(results) == 6
        for r in results:
            assert list(r["dims"].keys()) == ["category", "region"]

    async def test_aggregate_for_dashboard_raises_for_absent_declared_dimension(
        self, aggregation_service, sample_dataframe
    ):
        """A declared dimension absent from the frame fails, not skips (DP-202).

        Re-derived from ``..._skips_missing_columns``: a declared graph
        dimension that is absent is a configuration/data mismatch. The service
        now raises ``PROCESSING_EMPTY_SELECTION`` naming the graph and the
        missing field before any aggregation, so the caller fails the run
        instead of silently shrinking the chart's grain.
        """
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            name="Sales by Missing",
            dimensions=["nonexistent_column"],
            metrics=["sales"],
        )

        with pytest.raises(AppException) as exc_info:
            await aggregation_service.aggregate_for_dashboard(
                df=sample_dataframe,
                graphs=[graph],
                filter_fields=[],
            )

        assert exc_info.value.code == ErrorCode.PROCESSING_EMPTY_SELECTION
        assert "Sales by Missing" in exc_info.value.detail
        assert "nonexistent_column" in exc_info.value.detail

    async def test_aggregate_for_dashboard_raises_for_absent_declared_metric(
        self, aggregation_service, sample_dataframe
    ):
        """A declared metric absent from the frame fails, not skips (DP-202).

        Re-derived from ``..._skips_no_metrics``: a declared graph metric that
        is absent raises ``PROCESSING_EMPTY_SELECTION`` naming the graph and the
        missing field.
        """
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            name="Metric Missing",
            dimensions=["category"],
            metrics=["nonexistent_metric"],
        )

        with pytest.raises(AppException) as exc_info:
            await aggregation_service.aggregate_for_dashboard(
                df=sample_dataframe,
                graphs=[graph],
                filter_fields=[],
            )

        assert exc_info.value.code == ErrorCode.PROCESSING_EMPTY_SELECTION
        assert "Metric Missing" in exc_info.value.detail
        assert "nonexistent_metric" in exc_info.value.detail

    async def test_dimensionless_graph_uses_filter_grain(
        self, aggregation_service, sample_dataframe
    ):
        """A chart with no declared dimensions aggregates by filter columns.

        An empty declared dimension list is valid for validation (DP-202). When
        a bound dashboard filter supplies the effective grouping, the chart
        aggregates by it instead of being skipped.
        """
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            name="Total by Category",
            dimensions=[],
            metrics=["sales"],
        )

        results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=["category"],
        )

        # Grouped by the filter column: A, B, C in the sample frame.
        assert len(results) == 3
        for r in results:
            assert list(r["dims"].keys()) == ["category"]

    async def test_aggregate_for_dashboard_returns_proper_structure(
        self, aggregation_service, sample_dataframe
    ):
        """Test aggregation returns correct data structure."""
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["category"],
            metrics=["sales"],
        )

        results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=[],
        )

        for r in results:
            assert isinstance(r["dims"], dict)
            assert isinstance(r["metrics"], dict)
            # All dim values should be native types (str, int, float, bool)
            for v in r["dims"].values():
                assert isinstance(v, (str, int, float, bool))

    # --- extract_filter_values tests ---

    async def test_extract_filter_values_basic(self, aggregation_service):
        """Test extracting filter values from aggregated records."""
        records = [
            {"dims": {"region": "North", "status": "active"}},
            {"dims": {"region": "South", "status": "inactive"}},
            {"dims": {"region": "North", "status": "active"}},
        ]

        filter_names = ["region", "status"]
        result = await aggregation_service.extract_filter_values(records, filter_names)

        assert "region" in result
        assert "status" in result
        assert sorted(result["region"]) == ["North", "South"]
        assert sorted(result["status"]) == ["active", "inactive"]

    async def test_extract_filter_values_empty_records(self, aggregation_service):
        """No records means no observed field, so no key is produced."""
        result = await aggregation_service.extract_filter_values([], ["region"])
        assert result == {}

    async def test_extract_filter_values_missing_filter_in_dims(
        self, aggregation_service
    ):
        """A field absent from every record's dims yields no key, not ``[]``."""
        records = [
            {"dims": {"region": "North"}},
        ]

        filter_names = ["region", "missing_filter"]
        result = await aggregation_service.extract_filter_values(records, filter_names)

        assert sorted(result["region"]) == ["North"]
        assert "missing_filter" not in result

    async def test_extract_filter_values_no_dims_key(self, aggregation_service):
        """Test extraction handles records without dims key gracefully."""
        records = [
            {"metrics": {"sales": 100}},
            {"dims": {"region": "South"}},
        ]

        filter_names = ["region"]
        result = await aggregation_service.extract_filter_values(records, filter_names)

        assert sorted(result["region"]) == ["South"]

    async def test_extract_filter_values_sorted_result(self, aggregation_service):
        """Test that extracted values are sorted."""
        records = [
            {"dims": {"region": "C"}},
            {"dims": {"region": "A"}},
            {"dims": {"region": "B"}},
        ]

        result = await aggregation_service.extract_filter_values(records, ["region"])

        assert result["region"] == ["A", "B", "C"]

    # --- Integration test ---

    async def test_full_aggregation_flow(self, aggregation_service):
        """Test full aggregation flow from DataFrame to records."""
        df = pl.DataFrame({
            "product": ["A", "A", "B"],
            "sales": [100, 200, 150],
            "quantity": [10, 20, 15],
        })

        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["product"],
            metrics=["sales", "quantity"],
        )

        records = await aggregation_service.aggregate_for_dashboard(
            df=df,
            graphs=[graph],
            filter_fields=[],
            metric_agg="sum",
        )

        assert len(records) == 2  # Two products

        # Check aggregation values
        record_a = next(r for r in records if r["dims"]["product"] == "A")
        assert record_a["metrics"]["sales_sum"] == 300
        assert record_a["metrics"]["quantity_sum"] == 30

    async def test_aggregate_for_dashboard_mean_aggregation(
        self, aggregation_service, sample_dataframe
    ):
        """Test mean aggregation type."""
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["category"],
            metrics=["sales"],
        )

        results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=[],
            metric_agg="mean",
        )

        assert len(results) > 0
        for r in results:
            # Check that metric key uses "mean" suffix
            assert any(k.endswith("_mean") for k in r["metrics"].keys())

    async def test_aggregate_for_dashboard_min_aggregation(
        self, aggregation_service, sample_dataframe
    ):
        """Test min aggregation type."""
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["category"],
            metrics=["sales"],
        )

        results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=[],
            metric_agg="min",
        )

        assert len(results) > 0
        for r in results:
            # Check that metric key uses "min" suffix
            assert any(k.endswith("_min") for k in r["metrics"].keys())

    async def test_aggregate_for_dashboard_max_aggregation(
        self, aggregation_service, sample_dataframe
    ):
        """Test max aggregation type."""
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["category"],
            metrics=["sales"],
        )

        results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=[],
            metric_agg="max",
        )

        assert len(results) > 0
        for r in results:
            # Check that metric key uses "max" suffix
            assert any(k.endswith("_max") for k in r["metrics"].keys())

    async def test_aggregate_for_dashboard_count_aggregation(
        self, aggregation_service, sample_dataframe
    ):
        """Test count aggregation type."""
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["category"],
            metrics=["sales"],
        )

        results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=[],
            metric_agg="count",
        )

        assert len(results) > 0
        for r in results:
            # Check that metric key uses "count" suffix and values are counts
            metric_key = next(k for k in r["metrics"].keys() if k.endswith("_count"))
            assert r["metrics"][metric_key] == 2  # Two rows per category in sample data

    @pytest.mark.parametrize(
        ("metric_agg", "expected_values"),
        [
            ("median", {"A": 125.0, "B": 225.0, "C": 325.0}),
            (
                "std",
                {
                    "A": 35.35533905932738,
                    "B": 35.35533905932738,
                    "C": 35.35533905932738,
                },
            ),
            ("var", {"A": 1250.0, "B": 1250.0, "C": 1250.0}),
            ("first", {"A": 100, "B": 200, "C": 300}),
            ("last", {"A": 150, "B": 250, "C": 350}),
        ],
    )
    async def test_aggregate_for_dashboard_newly_reachable_members_use_own_function(
        self, aggregation_service, sample_dataframe, metric_agg, expected_values
    ):
        """DP-018: every declared member stores its own value, not a sum.

        Before the fix ``_agg_fn_map`` held only five entries and unknown names
        fell back to sum while the output column kept the requested name, so a
        dashboard configured for ``median`` stored a sum under ``sales_median``.
        Each row here asserts the stored value is the named function's value.
        """
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["category"],
            metrics=["sales"],
        )

        results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=[],
            metric_agg=metric_agg,
        )

        assert len(results) == 3
        by_category = {r["dims"]["category"]: r["metrics"] for r in results}
        for category, expected in expected_values.items():
            # The key keeps the requested name and the value is that function's.
            assert by_category[category][f"sales_{metric_agg}"] == pytest.approx(
                expected
            )

    async def test_aggregate_for_dashboard_unknown_agg_falls_back_to_sum(
        self, aggregation_service, sample_dataframe
    ):
        """An unrecognised aggregation name raises VALIDATION_ERROR.

        Reversal of previously-asserted behaviour: this test was named
        ``..._falls_back_to_sum`` and asserted that an unknown name stored a sum
        under ``sales_unknown_func``. That silence *was* DP-018. The ruled
        policy resolves the name against ``AggregationFunctionEnum`` and raises
        ``AppException`` with ``VALIDATION_ERROR`` when it is not a member, so
        the test name is kept and its expectation is inverted.
        """
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["category"],
            metrics=["sales"],
        )

        with pytest.raises(AppException) as exc_info:
            await aggregation_service.aggregate_for_dashboard(
                df=sample_dataframe,
                graphs=[graph],
                filter_fields=[],
                metric_agg="unknown_func",
            )

        assert exc_info.value.code == ErrorCode.VALIDATION_ERROR

    async def test_aggregate_for_dashboard_normalises_case_and_whitespace(
        self, aggregation_service, sample_dataframe
    ):
        """A differently-cased, padded but otherwise valid name is accepted."""
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["category"],
            metrics=["sales"],
        )

        results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=[],
            metric_agg="  MEAN  ",
        )

        assert len(results) == 3
        for r in results:
            assert any(k.endswith("_mean") for k in r["metrics"].keys())

    async def test_aggregate_for_dashboard_accepts_enum_member(
        self, aggregation_service, sample_dataframe
    ):
        """The enum reaches the function map both as enum and as string.

        ``AggregationFunctionEnum`` is a ``StrEnum`` and compares equal to its
        value, so a string-keyed lookup cannot tell an enum member from a string
        and a type regression would be invisible. This asserts an enum member is
        accepted and produces the same result as its string value.
        """
        dashboard_id = uuid4()
        graph = self._make_graph_read(
            graph_id=uuid4(),
            dashboard_id=dashboard_id,
            dimensions=["category"],
            metrics=["sales"],
        )

        enum_results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=[],
            metric_agg=AggregationFunctionEnum.MEAN,
        )
        string_results = await aggregation_service.aggregate_for_dashboard(
            df=sample_dataframe,
            graphs=[graph],
            filter_fields=[],
            metric_agg="mean",
        )

        # group_by does not guarantee row order, so compare by category.
        enum_by_category = {r["dims"]["category"]: r["metrics"] for r in enum_results}
        string_by_category = {
            r["dims"]["category"]: r["metrics"] for r in string_results
        }
        assert enum_by_category == string_by_category
        expected = {"A": 125.0, "B": 225.0, "C": 325.0}
        for category, metrics in enum_by_category.items():
            assert metrics["sales_mean"] == pytest.approx(expected[category])

    # --- _apply_chart_sorting tests ---

    def test_apply_chart_sorting_x_chronological(self, aggregation_service):
        """Test chronological x-axis sorting using year/month columns."""
        df = pl.DataFrame({
            "year": [2024, 2024, 2023, 2023],
            "month": [3, 1, 12, 1],
            "month_label": ["Mar 2024", "Jan 2024", "Dec 2023", "Jan 2023"],
            "sales_sum": [100.0, 200.0, 300.0, 400.0],
        })

        result = aggregation_service._apply_chart_sorting(
            df,
            x_col="month_label",
            color_col=None,
            metric_cols=["sales"],
            metric_agg="sum",
        )

        # Should be sorted by year, month ascending
        assert result["month_label"][0] == "Jan 2023"
        assert result["month_label"][1] == "Dec 2023"
        assert result["month_label"][2] == "Jan 2024"
        assert result["month_label"][3] == "Mar 2024"

    def test_apply_chart_sorting_color_by_metric(self, aggregation_service):
        """Test color dimension sorting by total metric (descending)."""
        df = pl.DataFrame({
            "year": [2024, 2024, 2024, 2024],
            "month": [1, 1, 1, 1],
            "brand": ["A", "B", "A", "B"],
            "sales_sum": [100.0, 500.0, 200.0, 600.0],
        })

        result = aggregation_service._apply_chart_sorting(
            df,
            x_col="month_label",
            color_col="brand",
            metric_cols=["sales"],
            metric_agg="sum",
        )

        # Brand B has larger total (1100) than A (300), so B should come first
        # Within each brand, months are in order
        assert result["brand"][0] == "B"  # B has total 1100
        assert result["brand"][1] == "B"
        assert result["brand"][2] == "A"  # A has total 300
        assert result["brand"][3] == "A"

    def test_apply_chart_sorting_combined(self, aggregation_service):
        """Test combined x-axis chronological and color metric sorting."""
        df = pl.DataFrame({
            "year": [2024, 2024, 2023, 2023, 2024, 2024, 2023, 2023],
            "month": [1, 1, 12, 12, 3, 3, 11, 11],
            "brand": ["A", "B", "A", "B", "A", "B", "A", "B"],
            "sales_sum": [100.0, 500.0, 200.0, 600.0, 150.0, 550.0, 250.0, 650.0],
        })

        result = aggregation_service._apply_chart_sorting(
            df,
            x_col="month_label",
            color_col="brand",
            metric_cols=["sales"],
            metric_agg="sum",
        )

        # Brand B total = 500+600+550+650 = 2300, Brand A total = 100+200+150+250 = 700
        # B should come first (larger total), then A
        # Within each brand: ascending by year then month
        # For B: (2023, 11)=650, (2023, 12)=600, (2024, 1)=500, (2024, 3)=550
        # For A: (2023, 11)=250, (2023, 12)=200, (2024, 1)=100, (2024, 3)=150
        assert result["brand"][0] == "B"
        assert result["year"][0] == 2023
        assert result["month"][0] == 11

        assert result["brand"][1] == "B"
        assert result["year"][1] == 2023
        assert result["month"][1] == 12

        assert result["brand"][2] == "B"
        assert result["year"][2] == 2024
        assert result["month"][2] == 1

        assert result["brand"][3] == "B"
        assert result["year"][3] == 2024
        assert result["month"][3] == 3

        assert result["brand"][4] == "A"
        assert result["year"][4] == 2023
        assert result["month"][4] == 11

        assert result["brand"][5] == "A"
        assert result["year"][5] == 2023
        assert result["month"][5] == 12

        assert result["brand"][6] == "A"
        assert result["year"][6] == 2024
        assert result["month"][6] == 1

        assert result["brand"][7] == "A"
        assert result["year"][7] == 2024
        assert result["month"][7] == 3


class TestMeasureKeyBuilder:
    """The measure key is built once, in the vocabulary layer (task 297)."""

    @pytest.fixture
    def aggregation_service(self):
        """Create AggregationService instance."""
        return AggregationService()

    @staticmethod
    def _graph(metrics, dimensions=("category",)):
        """Build a minimal ``GraphRead``-like object for the aggregation call."""
        graph = MagicMock()
        graph.id = uuid4()
        graph.dashboard_id = uuid4()
        graph.name = "Keys"
        graph.dimensions = list(dimensions)
        graph.metrics = list(metrics)
        return graph

    def test_builder_is_the_single_formula(self) -> None:
        """``build_measure_key`` is the one ``f"{metric}_{agg}"`` spelling."""
        assert build_measure_key("sales", "MEAN") == "sales_mean"
        assert build_measure_key("sales", AggregationFunctionEnum.MEAN) == "sales_mean"
        assert build_measure_key("sales", "  mean  ") == "sales_mean"

    def test_builder_rejects_an_unknown_aggregation(self) -> None:
        """An unrecognised function fails typed, never silently as ``sum``."""
        with pytest.raises(AppException) as exc_info:
            build_measure_key("sales", "not_a_function")
        assert exc_info.value.code == ErrorCode.VALIDATION_ERROR

    async def test_service_measure_keys_match_the_builder(
        self, aggregation_service
    ) -> None:
        """The service writes exactly the builder's keys for the same inputs.

        The APPEND contract derives its expected set from this same builder, so
        one assertion pins the writer's spelling to the shared formula.
        """
        df = pl.DataFrame({"category": ["A", "B"], "sales": [1, 2], "profit": [3, 4]})
        graph = self._graph(["sales", "profit"])

        records = await aggregation_service.aggregate_for_dashboard(
            df=df, graphs=[graph], filter_fields=[], metric_agg="  MEAN  "
        )

        produced = set(records[0]["metrics"])
        expected = {
            build_measure_key("sales", "mean"),
            build_measure_key("profit", "mean"),
        }
        assert produced == expected

    async def test_helper_alias_is_excluded_like_the_append_contract(
        self, aggregation_service
    ) -> None:
        """``_``-prefixed helper aliases never reach the stored measure set.

        The APPEND expected set drops them with the same ``startswith("_")``
        filter; the service's stored-record projection drops them here.
        """
        df = pl.DataFrame({"category": ["A"], "sales": [1], "_helper": [9]})
        graph = self._graph(["sales", "_helper"])

        records = await aggregation_service.aggregate_for_dashboard(
            df=df, graphs=[graph], filter_fields=[], metric_agg="sum"
        )

        assert set(records[0]["metrics"]) == {build_measure_key("sales", "sum")}
        assert "_helper_sum" not in records[0]["metrics"]


class TestCoerceDimValue:
    """DP-103: ``_coerce_dim_value`` is injective, and nulls never reach sort.

    The service-layer coercion maps a missing or non-finite value to ``None`` (a
    real JSON ``null``) instead of ``""`` / the string ``"nan"``, and
    ``extract_filter_values`` skips ``None`` so it never hits ``sorted()`` and
    never becomes the literal string ``"None"``.
    """

    @pytest.fixture
    def aggregation_service(self):
        """Create AggregationService instance."""
        return AggregationService()

    def test_none_maps_to_none(self) -> None:
        """T10: a missing value coerces to ``None``, not ``""``."""
        assert _coerce_dim_value(None) is None

    @pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
    def test_non_finite_floats_map_to_none(self, value: float) -> None:
        """T10: ``nan``/``inf``/``-inf`` coerce to ``None``, not ``"nan"``."""
        assert _coerce_dim_value(value) is None

    def test_finite_scalars_keep_native_types(self) -> None:
        """T10: finite scalars pass through unchanged."""
        assert _coerce_dim_value(2.5) == 2.5
        assert _coerce_dim_value(5) == 5
        assert _coerce_dim_value(True) is True

    def test_date_and_datetime_use_isoformat(self) -> None:
        """T10: dates/datetimes keep the ``isoformat`` (``T``-separator) form."""
        assert _coerce_dim_value(dt.datetime(2024, 1, 1, 12, 30, 0)) == (
            "2024-01-01T12:30:00"
        )
        assert _coerce_dim_value(dt.date(2024, 1, 1)) == "2024-01-01"

    def test_plain_string_is_unchanged(self) -> None:
        """T10: a plain string is returned as-is."""
        assert _coerce_dim_value("North") == "North"

    async def test_extract_filter_values_skips_none(self, aggregation_service) -> None:
        """T11: null dims are excluded; no ``TypeError``; no ``"None"`` string.

        The mixed set would raise ``TypeError`` in ``sorted()`` if the ``None``
        were added, and the worker's later ``str()`` would persist the literal
        ``"None"``. Both a Python ``None`` and a JSON-null-derived ``None`` (the
        APPEND read path) are covered.
        """
        records = [
            {"dims": {"region": None}},
            {"dims": {"region": "North"}},
            {"dims": {"region": "South"}},
            {"dims": {"region": "North"}},
        ]

        result = await aggregation_service.extract_filter_values(records, ["region"])

        assert result["region"] == ["North", "South"]
        assert None not in result["region"]
        assert "None" not in result["region"]

    async def test_extract_filter_values_all_null_is_empty(
        self, aggregation_service
    ) -> None:
        """T11: a dimension whose values are all null yields an empty list."""
        records = [{"dims": {"region": None}}, {"dims": {"region": None}}]

        result = await aggregation_service.extract_filter_values(records, ["region"])

        assert result == {"region": []}

    def test_filter_value_type_annotation_is_unchanged(self) -> None:
        """T11: the declared return type is unchanged (no ``FilterValue`` widening)."""
        hints = typing.get_type_hints(AggregationService.extract_filter_values)
        assert hints["return"] == dict[str, list[str | int | float | bool]]


class TestMissingDeclaredFieldsDetail:
    """DP-202: the declared-field preflight detail is deterministic and bounded.

    The service composes the durable failure detail for charts whose declared
    dimensions or metrics are absent from the transformed frame. It must name
    charts and fields deterministically (sorted), cap both lists, and carry only
    identifiers -- never file contents.
    """

    def test_charts_and_fields_are_sorted(self) -> None:
        """Unsorted input yields sorted chart names and sorted field names."""
        detail = _missing_declared_fields_detail([
            ("Zeta Chart", ["sales", "category"]),
            ("Alpha Chart", ["profit"]),
        ])

        assert detail.index("Alpha Chart") < detail.index("Zeta Chart")
        assert detail.index("'category'") < detail.index("'sales'")
        # The deterministic ORDER of the two named fields is preserved.
        assert "chart 'Zeta Chart' is missing 'category', 'sales'" in detail

    def test_per_chart_field_cap(self) -> None:
        """Only the first N fields per chart are shown; the remainder is counted."""
        fields = [
            f"field_{i:02d}" for i in range(_MAX_MISSING_FIELD_NAMES_PER_GRAPH + 3)
        ]

        detail = _missing_declared_fields_detail([("Capped Chart", fields)])

        shown = fields[:_MAX_MISSING_FIELD_NAMES_PER_GRAPH]
        # Every shown field is named; the last field is not.
        assert all(f"'{name}'" in detail for name in shown)
        assert f"'{fields[-1]}'" not in detail
        assert "and 3 more" in detail

    def test_chart_cap(self) -> None:
        """Only the first N charts are shown; the remainder is counted."""
        charts = [
            (f"chart_{i:02d}", ["sales"]) for i in range(_MAX_MISSING_CHART_NAMES + 2)
        ]

        detail = _missing_declared_fields_detail(charts)

        assert f"chart '{charts[0][0]}'" in detail
        assert f"chart '{charts[_MAX_MISSING_CHART_NAMES - 1][0]}'" in detail
        assert f"chart '{charts[_MAX_MISSING_CHART_NAMES][0]}'" not in detail
        assert "and 2 more chart(s)" in detail

    def test_identifiers_only_and_bounded(self) -> None:
        """The detail carries identifiers only and is bounded by the caps."""
        charts = [(f"Chart {i}", [f"field_{j}" for j in range(20)]) for i in range(30)]
        detail = _missing_declared_fields_detail(charts)

        # Fixed framing sentences; identifiers only, never file contents.
        assert detail.startswith(
            "Declared chart fields are absent from the transformed data:"
        )
        assert detail.endswith("The upload was not applied; existing data was kept.")
        assert "\n" not in detail
        # Bounded by the caps: exactly the chart cap of chart entries is named,
        # and each names the field cap followed by a counted remainder (plus the
        # single chart-level "and N more chart(s)" summary).
        assert detail.count("chart '") == _MAX_MISSING_CHART_NAMES
        assert detail.count("and 10 more") == _MAX_MISSING_CHART_NAMES + 1
        assert detail.count("and 10 more chart(s)") == 1
