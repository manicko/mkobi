"""Durable package lifecycle interactions using independent root sessions."""

import json
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from mkobi.config import get_config
from mkobi.dashboard_packages.models import (
    DashboardPackageDefinition,
    DashboardPackageManifest,
)
from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.db.models.access import DashboardAccess
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter
from mkobi.db.models.graphs import Graph
from mkobi.db.models.layout import Layout
from mkobi.db.models.processing_configs import ProcessingConfig
from mkobi.db.models.user import User
from mkobi.db.repositories.dashboard_filter_values_repo import (
    DashboardFilterValuesRepository,
)
from mkobi.models.dashboard import DashboardConfig
from mkobi.models.dashboard_package import (
    DashboardPackageApplyRequest,
    DashboardPackagePreviewRequest,
    definition_fingerprints,
)
from mkobi.models.enums import (
    ErrorCode,
    GraphType,
    PackageDataStatus,
    PackageDiffAction,
    PackageEntityKind,
    UserRole,
)
from mkobi.services.dashboard_package_service import (
    DashboardPackageService,
    runtime_id,
)
from mkobi.services.managed_dashboard_guard import (
    ManagedDashboardGuard,
    package_binding,
)
from mkobi.utils.exceptions import AppException
from tests.dashboard_packages.test_resource_contracts import (
    THEISS_FINGERPRINTS,
    V1_THEISS_FINGERPRINTS,
    load_theiss_design_v2,
)


@pytest.fixture
async def package_env(async_session_maker, monkeypatch):
    """Own durable rows explicitly; never hide commits behind savepoints."""
    actor = uuid4()
    async with async_session_maker() as db:
        db.add(
            User(
                id=actor,
                email=f"{actor}@package.example.com",
                password_hash="unused",
                role=UserRole.ADMIN,
            )
        )
        await db.commit()
    service = DashboardPackageService(ManagedDashboardGuard(actor_user_id=actor))
    tracked_ids = set()
    original_apply = service.apply

    async def tracked_apply(*args, **kwargs):
        result = await original_apply(*args, **kwargs)
        tracked_ids.add(result.dashboard_id)
        return result

    monkeypatch.setattr(service, "apply", tracked_apply)
    try:
        yield async_session_maker, actor, service
    finally:
        async with async_session_maker() as db:
            ids = (
                set(
                    await db.scalars(
                        select(Dashboard.id).where(Dashboard.created_by == actor)
                    )
                )
                | tracked_ids
            )
            await db.execute(delete(Dashboard).where(Dashboard.id.in_(ids)))
            for identity in ids:
                await db.execute(
                    delete(Filter).where(Filter.name.startswith(f"pkg.{identity}."))
                )
                await db.execute(
                    delete(Layout).where(Layout.name.startswith(f"pkg.{identity}."))
                )
            await db.execute(delete(User).where(User.id == actor))
            await db.commit()


async def activate(env):
    """Publish one package definition through its caller-owned transaction."""
    maker, _, service = env
    async with maker() as db:
        result = await service.apply("theiss", DashboardPackageApplyRequest(), db)
        await db.commit()
        return result


async def _owned_counts(maker):
    """Count every table a package apply owns, in one observer session."""
    async with maker() as observer:
        return {
            model.__name__: await observer.scalar(
                select(func.count()).select_from(model)
            )
            for model in (
                Dashboard,
                Layout,
                Graph,
                Filter,
                DashboardAccess,
                ProcessingConfig,
            )
        }


async def test_preview_and_commit_free_activation(package_env):
    maker, _, service = package_env
    async with maker() as db:
        preview = await service.preview("theiss", DashboardPackagePreviewRequest(), db)
        # A fresh apply provisions one row per stored graph: G01-G04 collapse to
        # one BAR row and G11 keeps its own SCATTER row, so eight, not eleven.
        assert len([c for c in preview.changes if c.entity == "graph"]) == 8
        assert not list(await db.scalars(select(Dashboard)))
        result = await service.apply("theiss", DashboardPackageApplyRequest(), db)
        async with maker() as observer:
            assert await observer.get(Dashboard, result.dashboard_id) is None
        await db.commit()
    async with maker() as observer:
        dashboard = await observer.get(Dashboard, result.dashboard_id)
        restored = DashboardConfig.model_validate_json(
            DashboardConfig(**dashboard.config).model_dump_json()
        )
        assert restored.package_binding == result.binding
        graphs = list(
            await observer.scalars(
                select(Graph).where(Graph.dashboard_id == result.dashboard_id)
            )
        )
        assert len(graphs) == 8
        assert len(result.binding.runtime_ids.graphs) == 8
        assert sum(graph.type == GraphType.SCATTER for graph in graphs) == 1


async def test_noop_repairs_and_rename_swap_preserve_ids(package_env, monkeypatch):
    maker, _, service = package_env
    result = await activate(package_env)
    async with maker() as db:
        dashboard = await db.get(Dashboard, result.dashboard_id)
        before = dashboard.config
        again = await service.apply(
            "theiss", DashboardPackageApplyRequest(dashboard_id=dashboard.id), db
        )
        assert not again.changed
        assert dashboard.config == before
        assert again.binding.definition_revision == 1
        definition = service._load_definition("theiss").model_copy(deep=True)
        first, second = definition.charts[:2]
        first.title, second.title = second.title, first.title
        monkeypatch.setattr(service, "_load_definition", lambda _: definition)
        swapped = await service.apply(
            "theiss", DashboardPackageApplyRequest(dashboard_id=dashboard.id), db
        )
        await db.commit()
        assert swapped.binding.runtime_ids == result.binding.runtime_ids
        assert swapped.binding.definition_revision == 2
        assert swapped.data_state.reset_epoch == 0
        graph = await db.get(Graph, result.binding.runtime_ids.graphs[first.id])
        assert graph.name == first.title
        await db.delete(graph)
        await db.commit()
        repaired = await service.apply(
            "theiss", DashboardPackageApplyRequest(dashboard_id=dashboard.id), db
        )
        assert repaired.changed
        assert repaired.binding.runtime_ids == result.binding.runtime_ids
        await db.commit()


async def test_incompatible_requires_acknowledgement(package_env, monkeypatch):
    maker, _, service = package_env
    result = await activate(package_env)
    definition = service._load_definition("theiss").model_copy(deep=True)
    definition.processing.eligibility_value = "changed"
    monkeypatch.setattr(service, "_load_definition", lambda _: definition)
    async with maker() as db:
        with pytest.raises(AppException):
            await service.apply(
                "theiss",
                DashboardPackageApplyRequest(dashboard_id=result.dashboard_id),
                db,
            )
        await db.rollback()
        current = await db.get(Dashboard, result.dashboard_id)
        assert package_binding(current.config).definition_revision == 1
        applied = await service.apply(
            "theiss",
            DashboardPackageApplyRequest(
                dashboard_id=result.dashboard_id, acknowledge_data_invalidation=True
            ),
            db,
        )
        assert applied.data_state.status == PackageDataStatus.REUPLOAD_REQUIRED
        assert applied.data_state.reset_epoch == 1
        await db.commit()


async def test_late_activation_failure_rolls_back_all_children(
    package_env, monkeypatch
):
    maker, _, service = package_env
    original = service.dashboard_repo.update

    async def fail_binding(*args, **kwargs):
        await original(*args, **kwargs)
        raise RuntimeError("late binding failure")

    monkeypatch.setattr(service.dashboard_repo, "update", fail_binding)
    async with maker() as db:
        with pytest.raises(RuntimeError, match="late binding"):
            await service.apply("theiss", DashboardPackageApplyRequest(), db)
        await db.rollback()
    async with maker() as observer:
        assert not list(await observer.scalars(select(Dashboard)))
        assert not list(await observer.scalars(select(Graph)))
        assert not list(await observer.scalars(select(Filter)))
        assert not list(await observer.scalars(select(Layout)))


async def test_noop_and_presentation_sync_preserve_publication_data_acl_attribution(
    package_env, monkeypatch
):
    maker, actor, service = package_env
    result = await activate(package_env)
    graph_id = next(iter(result.binding.runtime_ids.graphs.values()))
    options = DashboardFilterValuesRepository()
    async with maker() as db:
        dashboard = await db.get(Dashboard, result.dashboard_id)
        state = {
            "status": "compatible",
            "published_revision": 1,
            "reset_epoch": 4,
            "published_contract_fingerprint": result.binding.data_contract_fingerprint,
        }
        dashboard.config = {**dashboard.config, "package_data_state": state}
        db.add(
            AggregatedData(
                dashboard_id=dashboard.id,
                graph_id=graph_id,
                dims={"year": "2026"},
                metrics={"value": 9},
            )
        )
        await options.save_filter_values(dashboard.id, "year", ["2026"], db)
        await db.commit()
        before_attribution = dashboard.created_by, dashboard.created_at
        before_acl = list(
            await db.scalars(
                select(DashboardAccess).where(
                    DashboardAccess.dashboard_id == dashboard.id
                )
            )
        )
        noop = await service.apply(
            "theiss", DashboardPackageApplyRequest(dashboard_id=dashboard.id), db
        )
        assert not noop.changed and noop.data_state.reset_epoch == 4
        definition = service._load_definition("theiss").model_copy(deep=True)
        definition.charts[0].title += " renamed"
        monkeypatch.setattr(service, "_load_definition", lambda _: definition)
        updated = await service.apply(
            "theiss", DashboardPackageApplyRequest(dashboard_id=dashboard.id), db
        )
        await db.commit()
        assert updated.binding.definition_revision == 2
        assert updated.data_state.model_dump(mode="json") == state
        assert updated.binding.runtime_ids == result.binding.runtime_ids
        assert (dashboard.created_by, dashboard.created_at) == before_attribution
        after_acl = list(
            await db.scalars(
                select(DashboardAccess).where(
                    DashboardAccess.dashboard_id == dashboard.id
                )
            )
        )
        assert [(a.user_id, a.permission) for a in after_acl] == [
            (a.user_id, a.permission) for a in before_acl
        ]
        assert after_acl[0].user_id == actor
        rows = list(
            await db.scalars(
                select(AggregatedData).where(
                    AggregatedData.dashboard_id == dashboard.id
                )
            )
        )
        assert (
            len(rows) == 1
            and rows[0].graph_id == graph_id
            and rows[0].metrics == {"value": 9}
        )
        assert await options.get_filter_values(dashboard.id, "year", db) == ["2026"]


async def test_apply_persists_description_in_the_same_transaction(package_env):
    maker, _, service = package_env
    async with maker() as db:
        result = await service.apply(
            "theiss",
            DashboardPackageApplyRequest(
                name="Described instance", description="Übersicht · январь"
            ),
            db,
        )
        # Not visible before the caller's commit: the description rides the same unit of work.
        async with maker() as observer:
            assert await observer.get(Dashboard, result.dashboard_id) is None
        await db.commit()
    async with maker() as observer:
        dashboard = await observer.get(Dashboard, result.dashboard_id)
        assert dashboard.name == "Described instance"
        assert dashboard.description == "Übersicht · январь"


async def test_apply_duplicate_name_through_service_flushes_and_rolls_back(package_env):
    maker, actor, service = package_env
    await activate(package_env)
    before = await _owned_counts(maker)
    async with maker() as db:
        with pytest.raises(IntegrityError):
            await service.apply(
                "theiss",
                DashboardPackageApplyRequest(
                    name="Theiss", description="loses the race"
                ),
                db,
            )
        await db.rollback()
        # Rollback-first restoration: the session is not poisoned after the violation.
        assert (
            await db.scalar(select(func.count()).select_from(Dashboard))
            == before["Dashboard"]
        )
    assert await _owned_counts(maker) == before


async def test_apply_late_failure_rolls_back_new_owned_artifacts(
    package_env, monkeypatch
):
    maker, _, service = package_env
    original = service.dashboard_repo.update

    async def fail_after_create(*args, **kwargs):
        await original(*args, **kwargs)
        raise RuntimeError("late route failure")

    monkeypatch.setattr(service.dashboard_repo, "update", fail_after_create)
    async with maker() as db:
        with pytest.raises(RuntimeError, match="late route failure"):
            await service.apply(
                "theiss",
                DashboardPackageApplyRequest(name="Late metadata", description="x"),
                db,
            )
        await db.rollback()
    async with maker() as observer:
        assert not list(await observer.scalars(select(Dashboard)))
        assert not list(await observer.scalars(select(Graph)))
        assert not list(await observer.scalars(select(Filter)))
        assert not list(await observer.scalars(select(Layout)))
        assert not list(await observer.scalars(select(DashboardAccess)))
        assert not list(await observer.scalars(select(ProcessingConfig)))


# --- chart ceiling at the package boundary ---------------------------------
#
# Theiss declares 11 charts. The ceiling check runs immediately after the
# preview, over GRAPH changes only, and compares the **resulting** count with
# the ceiling so an externally drifted dashboard cannot slip a creation through.


async def test_package_apply_above_the_ceiling_creates_no_dashboard_row(package_env):
    """A refused activation writes no dashboard, chart, grant or binding."""
    maker, _, service = package_env
    caps = get_config().data
    original = caps.max_graphs_per_dashboard
    caps.max_graphs_per_dashboard = 5
    try:
        async with maker() as db:
            with pytest.raises(AppException) as error:
                await service.apply("theiss", DashboardPackageApplyRequest(), db)
            await db.rollback()
        assert error.value.code == ErrorCode.DASHBOARD_CHART_LIMIT_EXCEEDED
        async with maker() as observer:
            assert not list(await observer.scalars(select(Dashboard)))
            assert not list(await observer.scalars(select(Graph)))
            assert not list(await observer.scalars(select(DashboardAccess)))
            assert not list(await observer.scalars(select(Filter)))
            assert not list(await observer.scalars(select(Layout)))
    finally:
        caps.max_graphs_per_dashboard = original


async def test_package_apply_uses_the_resulting_count_not_the_delta(package_env):
    """One restored chart at an already-drifted ceiling is refused.

    The preview sees one mapped chart missing (one CREATE) while an unmapped
    extra chart row keeps the stored count at the ceiling of eight. The delta
    (+1) would pass; the resulting count (nine) refuses.
    """
    maker, _, service = package_env
    result = await activate(package_env)
    caps = get_config().data
    original = caps.max_graphs_per_dashboard
    caps.max_graphs_per_dashboard = 8
    try:
        async with maker() as db:
            victim = next(iter(result.binding.runtime_ids.graphs.values()))
            await db.execute(delete(Graph).where(Graph.id == victim))
            db.add(
                Graph(
                    id=uuid4(),
                    dashboard_id=result.dashboard_id,
                    name="unmapped-extra",
                    type=GraphType.BAR,
                    config={},
                    dimensions=["category"],
                    metrics=["value"],
                )
            )
            await db.commit()
        async with maker() as db:
            with pytest.raises(AppException) as error:
                await service.apply(
                    "theiss",
                    DashboardPackageApplyRequest(dashboard_id=result.dashboard_id),
                    db,
                )
            await db.rollback()
        assert error.value.code == ErrorCode.DASHBOARD_CHART_LIMIT_EXCEEDED
        assert error.value.details["ceiling"] == 8
        assert error.value.details["resulting"] == 9
    finally:
        caps.max_graphs_per_dashboard = original


async def test_package_sync_net_removal_is_not_refused(package_env, monkeypatch):
    """Removing one chart and adding one at the ceiling is allowed.

    The resulting count is unchanged, so the ceiling is not exceeded even though
    a GRAPH creation is part of the preview.
    """
    maker, _, service = package_env
    result = await activate(package_env)
    definition = service._load_definition("theiss").model_copy(deep=True)
    replaced = definition.charts[-1]
    new_id = f"{replaced.id}-v2"
    new_chart = replaced.model_copy(
        update={"id": new_id, "code": f"{replaced.code}-v2"}
    )
    definition.charts = [*definition.charts[:-1], new_chart]
    definition.filters = [
        control.model_copy(
            update={
                "chart_ids": [
                    new_id if item == replaced.id else item
                    for item in control.chart_ids
                ]
            }
        )
        for control in definition.filters
    ]
    definition.layout.sections = [
        section.model_copy(
            update={
                "chart_ids": [
                    new_id if item == replaced.id else item
                    for item in section.chart_ids
                ]
            }
        )
        for section in definition.layout.sections
    ]
    monkeypatch.setattr(service, "_load_definition", lambda _: definition)
    caps = get_config().data
    original = caps.max_graphs_per_dashboard
    caps.max_graphs_per_dashboard = 8
    try:
        async with maker() as db:
            applied = await service.apply(
                "theiss",
                DashboardPackageApplyRequest(
                    dashboard_id=result.dashboard_id,
                    acknowledge_data_invalidation=True,
                ),
                db,
            )
            await db.commit()
        assert applied.changed is True
        assert new_id in applied.binding.runtime_ids.graphs
        async with maker() as observer:
            graphs = list(
                await observer.scalars(
                    select(Graph).where(Graph.dashboard_id == result.dashboard_id)
                )
            )
        assert len(graphs) == 8
    finally:
        caps.max_graphs_per_dashboard = original


# --- shared stored-graph identity -------------------------------------------
#
# A chart may declare the local key of the stored graph it publishes into. The
# four BAR base charts project one graph identity, so they can share one stored
# row; G11 keeps its own SCATTER row. The declaration is runtime identity, not
# contract, so it never enters either definition fingerprint.

SHARED_GRAPH_OWNER = "annual-brand-volume"
SHARED_GRAPH_CHART_IDS = (
    "annual-brand-share",
    "brand-year-comparison",
    "weekly-brand-comparison",
)


def shared_definition() -> DashboardPackageDefinition:
    """The packaged charts with the four base charts declaring one stored graph."""
    base = load_dashboard_package("theiss").model_copy(deep=True)
    charts = [
        chart.model_copy(update={"stored_graph": SHARED_GRAPH_OWNER})
        if chart.id in SHARED_GRAPH_CHART_IDS
        else chart
        for chart in base.charts
    ]
    derived = base.model_copy(update={"charts": charts})
    # Round-trip the JSON document so the share is validated exactly as the
    # trusted registry and a stored binding validate it.
    return DashboardPackageDefinition.model_validate_json(
        json.dumps(derived.model_dump(mode="json"))
    )


def _declared_definition(
    definition: DashboardPackageDefinition,
) -> DashboardPackageDefinition:
    """One valid explicit share: the second chart publishes into the first row."""
    owner = definition.charts[0]
    charts = [
        owner,
        definition.charts[1].model_copy(update={"stored_graph": owner.id}),
        *definition.charts[2:],
    ]
    return definition.model_copy(update={"charts": charts})


def pre_collapse_definition() -> DashboardPackageDefinition:
    """The post-drop design-v2 baseline of task 324: one stored graph per chart.

    The design-v2 fixture is the accepted *post-drop* definition. Stripping the
    stored-graph declaration reproduces the eleven-graph binding that an applied
    dashboard still holds until task 335 applies the collapse. Its data-contract
    fingerprint equals the accepted design-v2 one, so a pre-322 baseline (which
    still carries ``source_channel``) cannot be substituted silently.
    """
    document = load_theiss_design_v2().model_dump(mode="json")
    for chart in document["charts"]:
        chart.pop("stored_graph", None)
    return DashboardPackageDefinition.model_validate_json(json.dumps(document))


def _frozen_v1_definition() -> DashboardPackageDefinition:
    root = Path(__file__).parent / "fixtures" / "theiss_frozen_v1"
    manifest = DashboardPackageManifest.model_validate_json(
        (root / "manifest.json").read_text(encoding="utf-8")
    )
    document: dict[str, object] = {"manifest": manifest.model_dump(mode="json")}
    for role in ("processing", "metrics", "charts", "filters", "layout"):
        document[role] = json.loads((root / f"{role}.json").read_text(encoding="utf-8"))
    return DashboardPackageDefinition.model_validate_json(json.dumps(document))


def _conflicting_share(chart_id: str, field: str) -> str:
    """The valid shared definition, with one chart's shared identity perturbed."""
    document = shared_definition().model_dump(mode="json")
    for chart in document["charts"]:
        if chart["id"] != chart_id:
            continue
        if field == "orientation":
            chart["orientation"] = "h"
        elif field == "dimensions":
            chart["dimensions"] = list(reversed(chart["dimensions"]))
        elif field == "measure_ids":
            chart["measure_ids"] = list(reversed(chart["measure_ids"]))
        else:  # a SCATTER chart cannot project a BAR chart's identity
            chart["stored_graph"] = SHARED_GRAPH_OWNER
    return json.dumps(document)


def test_stored_graph_declaration_is_outside_the_definition_fingerprints() -> None:
    """Declaring a stored graph changes neither hash, for frozen v1 or design v2."""
    v1 = _frozen_v1_definition()
    assert definition_fingerprints(v1) == V1_THEISS_FINGERPRINTS
    declared_v1 = _declared_definition(v1)
    assert declared_v1.model_dump(mode="json")["charts"][1]["stored_graph"] is not None
    assert definition_fingerprints(declared_v1) == V1_THEISS_FINGERPRINTS
    v2 = load_theiss_design_v2()
    assert definition_fingerprints(v2) == THEISS_FINGERPRINTS
    declared_v2 = _declared_definition(v2)
    assert declared_v2.model_dump(mode="json")["charts"][1]["stored_graph"] is not None
    assert definition_fingerprints(declared_v2) == THEISS_FINGERPRINTS


async def test_collapsed_preview_reports_three_graph_removes_and_no_dashboard_change(
    package_env, monkeypatch
):
    """The collapse's diff against the eleven-graph baseline is three graph REMOVEs.

    The baseline is the post-drop design-v2 definition of task 324, applied one
    stored graph per chart. Declaring the collapse adds no DASHBOARD change
    because the declaration is stripped from both fingerprints; it removes the
    three redundant graph rows and advances ``definition_revision`` by one as the
    read fence. Nothing is applied here.
    """
    maker, _, service = package_env
    baseline = pre_collapse_definition()
    # Record the baseline's data-contract fingerprint so a pre-322 baseline
    # (which still carries ``source_channel``) cannot be substituted silently.
    assert definition_fingerprints(baseline)[1] == THEISS_FINGERPRINTS[1]
    assert "source_channel" not in baseline.processing.base_grain
    monkeypatch.setattr(service, "_load_definition", lambda _key: baseline)
    async with maker() as db:
        applied = await service.apply(
            "theiss", DashboardPackageApplyRequest(name="Pre-collapse baseline"), db
        )
        await db.commit()
    baseline_revision = applied.binding.definition_revision
    baseline_fingerprint = applied.binding.fingerprint
    baseline_data_fingerprint = applied.binding.data_contract_fingerprint
    assert len(applied.binding.runtime_ids.graphs) == 11

    monkeypatch.setattr(
        service, "_load_definition", lambda _key: load_dashboard_package("theiss")
    )
    async with maker() as db:
        preview = await service.preview(
            "theiss",
            DashboardPackagePreviewRequest(dashboard_id=applied.dashboard_id),
            db,
        )
        await db.rollback()

    removed = sorted(
        change.local_key
        for change in preview.changes
        if change.entity == PackageEntityKind.GRAPH
        and change.action == PackageDiffAction.REMOVE
    )
    assert removed == [
        "annual-brand-share",
        "brand-year-comparison",
        "weekly-brand-comparison",
    ]
    assert [
        change
        for change in preview.changes
        if change.entity == PackageEntityKind.GRAPH
        and change.action != PackageDiffAction.REMOVE
    ] == []
    assert [
        change
        for change in preview.changes
        if change.entity == PackageEntityKind.DASHBOARD
    ] == []
    assert preview.fingerprint == baseline_fingerprint
    assert preview.data_contract_fingerprint == baseline_data_fingerprint
    assert preview.requires_acknowledgement is False
    assert preview.definition_revision == baseline_revision + 1
    # Nothing was applied: the baseline binding is untouched.
    async with maker() as observer:
        dashboard = await observer.get(Dashboard, applied.dashboard_id)
    assert package_binding(dashboard.config) == applied.binding


async def test_pre_collapse_binding_keeps_every_chart_on_an_owned_graph(
    package_env, monkeypatch
):
    """An eleven-graph binding keeps resolving reads and accepts publication.

    Until task 335 applies the collapse, an existing dashboard still holds the
    frozen eleven-graph binding from the post-drop design-v2 baseline. Every
    chart resolves to its own owned graph, the single SCATTER chart resolves to
    the single SCATTER row, and the frozen graph map stays keyed by chart id and
    covers every declared chart - the exact precondition the batch publisher
    checks before it accepts a publication.
    """
    maker, _, service = package_env
    baseline = pre_collapse_definition()
    monkeypatch.setattr(service, "_load_definition", lambda _key: baseline)
    async with maker() as db:
        applied = await service.apply(
            "theiss", DashboardPackageApplyRequest(name="Pre-collapse binding"), db
        )
        await db.commit()
    snapshot = applied.binding.snapshot
    graphs = applied.binding.runtime_ids.graphs
    assert all(chart.stored_graph is None for chart in snapshot.charts)
    # Reads: every chart resolves to an owned row through its stored-graph key.
    resolved = {chart.id: graphs[chart.stored_graph_key] for chart in snapshot.charts}
    assert resolved == {chart.id: graphs[chart.id] for chart in snapshot.charts}
    assert len(set(resolved.values())) == 11
    # Publishing: the frozen graph map is keyed by chart id and covers every chart.
    assert set(graphs) == {chart.id for chart in snapshot.charts}
    scatter = next(chart for chart in snapshot.charts if chart.code == "G11")
    async with maker() as observer:
        rows = {
            row.id: row
            for row in await observer.scalars(
                select(Graph).where(Graph.dashboard_id == applied.dashboard_id)
            )
        }
    assert len(rows) == 11
    assert [
        identity for identity, row in rows.items() if row.type == GraphType.SCATTER
    ] == [resolved[scatter.id]]


async def test_shared_stored_graph_is_accepted_and_reapplies_as_a_noop(
    package_env, monkeypatch
):
    """A valid share provisions one row and a reapply reports no change."""
    maker, _, service = package_env
    definition = shared_definition()
    monkeypatch.setattr(service, "_load_definition", lambda _key: definition)
    async with maker() as db:
        applied = await service.apply(
            "theiss", DashboardPackageApplyRequest(name="Shared stored graph"), db
        )
        await db.commit()
    expected_keys = {chart.stored_graph_key for chart in definition.charts}
    assert len(expected_keys) == 8
    assert set(applied.binding.runtime_ids.graphs) == expected_keys
    assert applied.binding.runtime_ids.graphs[SHARED_GRAPH_OWNER] == runtime_id(
        applied.dashboard_id, "theiss", "graph", SHARED_GRAPH_OWNER
    )
    async with maker() as observer:
        graphs = list(
            await observer.scalars(
                select(Graph).where(Graph.dashboard_id == applied.dashboard_id)
            )
        )
    assert len(graphs) == 8
    assert sum(graph.type == GraphType.SCATTER for graph in graphs) == 1
    async with maker() as db:
        preview = await service.preview(
            "theiss",
            DashboardPackagePreviewRequest(dashboard_id=applied.dashboard_id),
            db,
        )
        assert preview.changes == []
        assert preview.definition_revision == 1
        again = await service.apply(
            "theiss",
            DashboardPackageApplyRequest(dashboard_id=applied.dashboard_id),
            db,
        )
        assert not again.changed
        assert again.binding.definition_revision == 1


@pytest.mark.parametrize(
    "chart_id, field",
    [
        ("annual-brand-share", "orientation"),
        ("annual-brand-share", "dimensions"),
        ("annual-brand-share", "measure_ids"),
        ("weekly-weight-scatter", "graph_type"),
    ],
)
def test_shared_stored_graph_refuses_a_conflicting_identity(chart_id, field) -> None:
    """A share is refused when type, dimensions, metrics or orientation disagree."""
    with pytest.raises(ValidationError, match="one data identity"):
        DashboardPackageDefinition.model_validate_json(
            _conflicting_share(chart_id, field)
        )


@pytest.mark.parametrize(
    "role, message",
    [
        ("filters", "Duplicate filter IDs"),
        ("layout", "Duplicate layout section IDs"),
    ],
)
def test_duplicate_control_and_layout_ids_are_still_refused(role, message) -> None:
    """The graph rule does not relax filter or layout identity."""
    document = load_dashboard_package("theiss").model_dump(mode="json")
    if role == "filters":
        document["filters"].append(document["filters"][0])
    else:
        document["layout"]["sections"].append(document["layout"]["sections"][0])
    with pytest.raises(ValidationError, match=message):
        DashboardPackageDefinition.model_validate_json(json.dumps(document))
