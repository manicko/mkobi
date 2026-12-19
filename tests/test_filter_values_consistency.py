"""Effective filter resolution, readiness verdict and probe-plan tests.

The Generic upload/filter-values/aggregate endpoints are retired. The pure
effective-filter resolver, readiness rule and repository probe plans remain
shared internals and are pinned here.
"""

from typing import Any
from uuid import UUID, uuid4

import pytest

from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.dashboard_filter_repo import DashboardFilterRepository
from mkobi.db.repositories.dashboard_filter_values_repo import (
    DashboardFilterValuesRepository,
)
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.filter_repo import FilterRepository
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


async def _readiness_subject(
    async_db_session,
    user_id: UUID,
    *,
    field: str = "region",
    control_name: str | None = None,
) -> dict[str, Any]:
    """A standalone dashboard with one bound filter stored under ``field``."""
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
        self, async_db_session, admin_async_test_engine, test_user: dict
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
        # and the bound would fail with test order. Task 499 migrations run as
        # admin, so owner-only ANALYZE uses the admin connection.
        async with admin_async_test_engine.connect() as connection:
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
