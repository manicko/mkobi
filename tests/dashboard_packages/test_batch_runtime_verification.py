"""Measured read path and refusal matrix for ``_verify_runtime``.

The capture harness observes the real PostgreSQL statements executed while
``IngestionBatchService._verify_runtime`` checks one frozen definition. It is
deliberately local: ``query_fixtures.capture_query_reads`` filters on
``aggregated_data`` only and is shared by twenty dashboard-query call sites, so
extending it here would change their semantics.

Only SELECT statements that touch the five verifier tables are counted. Every
authorization, timeout, lease and locked-read statement is executed outside the
counted window and is therefore never folded into the verification count.
"""

import json
import logging
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, event, insert, select, update
from sqlalchemy.orm import raiseload

from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter, dashboard_filters
from mkobi.db.models.graphs import Graph
from mkobi.db.models.layout import Layout
from mkobi.db.models.processing_configs import ProcessingConfig
from mkobi.models.dashboard_package import DashboardPackageApplyRequest
from mkobi.models.enums import ErrorCode, IngestionBatchStatus as State
from mkobi.services.dashboard_package_service import (
    _filter_projection,
    _graph_projection,
)
from mkobi.services.ingestion_batch_service import IngestionBatchService
from mkobi.services.managed_dashboard_guard import (
    ManagedDashboardGuard,
    package_binding,
)
from mkobi.utils.exceptions import AppException
from tests.dashboard_packages import (
    test_batch_publication as publication,
    test_package_lifecycle as lifecycle,
)
from tests.template_release_support import THEISS_RELEASE_ID

package_env = lifecycle.package_env
managed_case = publication.managed_case
logger = logging.getLogger(__name__)

VERIFICATION_SELECT_LIMIT = 5

# ``dashboard_filters`` must stay distinct from ``filters``; word boundaries keep
# ``_`` from matching inside the longer association-table token.
_VERIFIER_TABLE = re.compile(
    r"\b(graphs|filters|dashboard_filters|layouts|processing_configs)\b"
)


def _is_verification_select(statement: str) -> bool:
    """A counted read is a SELECT over one of the five verifier tables."""
    normalized = " ".join(statement.split()).lower()
    return normalized.startswith("select") and bool(_VERIFIER_TABLE.search(normalized))


@contextmanager
def capture_verification_selects(maker: Any) -> Iterator[list[str]]:
    """Record executed verification SELECTs without touching their results."""
    engine = maker.kw["bind"].sync_engine
    statements: list[str] = []

    def record(
        _connection: Any,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        _context: Any,
        _executemany: bool,
    ) -> None:
        if _is_verification_select(statement):
            statements.append(statement)

    event.listen(engine, "after_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(engine, "after_cursor_execute", record)


def _captured_report(label: str, statements: list[str]) -> str:
    """Expose the captured SQL so a count regression names its own statements."""
    lines = [f"{label}: {len(statements)} verification SELECTs captured"]
    lines.extend(
        f"  {index}. {statement}" for index, statement in enumerate(statements, 1)
    )
    return "\n".join(lines)


async def _verification_selects(
    maker: Any, service: IngestionBatchService, dashboard_id: UUID
) -> list[str]:
    """Run only the verification body inside the counted window."""
    async with maker() as db:
        target = await db.scalar(
            select(Dashboard)
            .where(Dashboard.id == dashboard_id)
            .options(raiseload("*"))
        )
        assert target is not None
        binding = package_binding(target.config)
        assert binding is not None
        with capture_verification_selects(maker) as statements:
            await service._verify_runtime(target, binding, db)
        await db.rollback()
    return statements


def _ingestion_service(actor: UUID) -> IngestionBatchService:
    return IngestionBatchService(ManagedDashboardGuard(actor_user_id=actor))


# Four profile charts keep ``profile-year`` in scope and include the exact
# base-grain ``weekly-weight-scatter`` canonical period source; none is the
# entity-scope duration-profile shape, so the derived definition is a strict,
# valid subset.
_SMALL_CHART_IDS = (
    "ad-type-mix",
    "distribution-mix",
    "prime-mix",
    "weekly-weight-scatter",
)


def _small_definition() -> DashboardPackageDefinition:
    """Derive a smaller, fully valid definition from the trusted Theiss package.

    ``apply`` resolves its definition only through ``_load_definition``, so a
    per-instance patch provisions real graph/filter/layout/processing rows and a
    real ``dashboard_filters`` association without editing the registry.
    """
    base = load_dashboard_package("theiss")
    charts = [chart for chart in base.charts if chart.id in _SMALL_CHART_IDS]
    chart_ids = [chart.id for chart in charts]
    filters = [
        control.model_copy(update={"chart_ids": chart_ids}) for control in base.filters
    ]
    first, second = base.layout.sections[0], base.layout.sections[1]
    layout = base.layout.model_copy(
        update={
            "sections": [
                first.model_copy(
                    update={
                        "id": "overview",
                        "chart_ids": ["ad-type-mix", "distribution-mix"],
                        "filter_ids": [],
                    }
                ),
                second.model_copy(
                    update={
                        "id": "profile",
                        "chart_ids": ["prime-mix", "weekly-weight-scatter"],
                        "filter_ids": ["profile-year"],
                    }
                ),
            ]
        }
    )
    manifest = base.manifest.model_copy(
        update={"key": "theiss-small", "version": "2.0.1", "title": "Theiss Small"}
    )
    derived = base.model_copy(
        update={
            "manifest": manifest,
            "charts": charts,
            "filters": filters,
            "layout": layout,
        }
    )
    # model_copy does not re-run validators; round-trip the JSON document (the
    # same boundary the binding restores through) so a drifted fixture fails at
    # setup instead of producing an unusable binding.
    document = json.dumps(derived.model_dump(mode="json"))
    return DashboardPackageDefinition.model_validate_json(document)


@pytest.fixture
async def small_package_env(package_env, monkeypatch):
    """Provision the derived definition through the real service and clean up via
    ``package_env``: the created dashboard, its ``pkg.{id}.``-prefixed filters and
    layouts, its cascading graphs and processing config, and the actor user."""
    maker, actor, service = package_env
    definition = _small_definition()
    monkeypatch.setattr(service, "_load_definition", lambda _key: definition)
    async with maker() as db:
        # The derived definition exercises a smaller runtime shape through the
        # test seam; the trusted relational release is the registered Theiss one.
        applied = await service.apply(
            "theiss",
            DashboardPackageApplyRequest(name=f"Theiss small {uuid4().hex[:8]}"),
            db,
        )
        await db.commit()
    yield maker, actor, applied


async def test_theiss_verification_scope_uses_at_most_five_selects(package_env):
    """A valid Theiss verification must batch its per-item reads into five."""
    maker, actor, _ = package_env
    activated = await lifecycle.activate(package_env)
    statements = await _verification_selects(
        maker, _ingestion_service(actor), activated.dashboard_id
    )
    assert len(statements) <= VERIFICATION_SELECT_LIMIT, _captured_report(
        "Theiss", statements
    )


async def test_derived_definition_provisions_a_smaller_real_shape(small_package_env):
    """The second definition is real and differently sized, not Theiss twice."""
    _, _, applied = small_package_env
    binding = applied.binding
    assert len(binding.runtime_ids.graphs) == len(_SMALL_CHART_IDS)
    assert len(binding.runtime_ids.filters) == 4
    assert set(binding.runtime_ids.layouts) == {"layout"}


async def test_query_count_is_constant_across_definition_sizes(
    package_env, small_package_env
):
    """More charts change the rows, never the number of verification SELECTs."""
    maker, actor, _ = package_env
    theiss = await lifecycle.activate(package_env)
    theiss_statements = await _verification_selects(
        maker, _ingestion_service(actor), theiss.dashboard_id
    )
    small_maker, small_actor, applied = small_package_env
    small_statements = await _verification_selects(
        small_maker, _ingestion_service(small_actor), applied.dashboard_id
    )
    assert len(theiss_statements) <= VERIFICATION_SELECT_LIMIT, _captured_report(
        "Theiss", theiss_statements
    )
    assert len(small_statements) <= VERIFICATION_SELECT_LIMIT, _captured_report(
        "Theiss small", small_statements
    )
    assert len(theiss_statements) == len(small_statements), (
        f"query count is not constant: Theiss={len(theiss_statements)} "
        f"small={len(small_statements)}\n"
        f"{_captured_report('Theiss', theiss_statements)}\n"
        f"{_captured_report('Theiss small', small_statements)}"
    )


async def _load_target(db: Any, dashboard_id: UUID) -> Dashboard:
    target = await db.scalar(
        select(Dashboard).where(Dashboard.id == dashboard_id).options(raiseload("*"))
    )
    assert target is not None
    return target


async def _expect_verification_refusal(
    maker: Any, service: IngestionBatchService, dashboard_id: UUID
) -> AppException:
    """Call only the verification body and require the transition fence."""
    async with maker() as db:
        target = await _load_target(db, dashboard_id)
        binding = package_binding(target.config)
        assert binding is not None
        with pytest.raises(AppException) as raised:
            await service._verify_runtime(target, binding, db)
        await db.rollback()
    assert raised.value.code == ErrorCode.INVALID_TRANSITION
    return raised.value


def _first_runtime_ids(binding: Any, dashboard_id: UUID) -> tuple[UUID, UUID, UUID]:
    graph_key = next(iter(_graph_projection(binding.snapshot)))
    filter_key = next(iter(_filter_projection(binding.snapshot, dashboard_id)))
    return (
        binding.runtime_ids.graphs[graph_key],
        binding.runtime_ids.filters[filter_key],
        binding.runtime_ids.layouts["layout"],
    )


async def _foreign_dashboard(db: Any, actor: UUID) -> UUID:
    """A disposable dashboard that shares no rows with the verified instance."""
    identity = uuid4()
    db.add(
        Dashboard(
            id=identity,
            name=f"foreign {identity}",
            config={},
            created_by=actor,
            template_release_id=THEISS_RELEASE_ID,
        )
    )
    await db.flush()
    return identity


async def _tamper(
    db: Any, actor: UUID, dashboard_id: UUID, binding: Any, case: str
) -> None:
    graph_id, filter_id, layout_id = _first_runtime_ids(binding, dashboard_id)
    if case == "missing graph row":
        await db.execute(delete(Graph).where(Graph.id == graph_id))
    elif case == "changed graph field":
        await db.execute(
            update(Graph).where(Graph.id == graph_id).values(name=f"tampered {uuid4()}")
        )
    elif case == "graph on another dashboard":
        foreign = await _foreign_dashboard(db, actor)
        await db.execute(
            update(Graph).where(Graph.id == graph_id).values(dashboard_id=foreign)
        )
    elif case == "missing filter row":
        await db.execute(delete(Filter).where(Filter.id == filter_id))
    elif case == "changed filter field":
        await db.execute(
            update(Filter)
            .where(Filter.id == filter_id)
            .values(config={"field": "tampered", "source": "dims", "multi": False})
        )
    elif case == "missing association":
        await db.execute(
            delete(dashboard_filters).where(
                dashboard_filters.c.filter_id == filter_id,
                dashboard_filters.c.dashboard_id == dashboard_id,
            )
        )
    elif case == "extra foreign association":
        foreign = await _foreign_dashboard(db, actor)
        await db.execute(
            insert(dashboard_filters).values(dashboard_id=foreign, filter_id=filter_id)
        )
    elif case == "changed layout definition":
        await db.execute(
            update(Layout)
            .where(Layout.id == layout_id)
            .values(definition={"tampered": True})
        )
    elif case == "changed processing config":
        await db.execute(
            update(ProcessingConfig)
            .where(ProcessingConfig.dashboard_id == dashboard_id)
            .values(settings={"tampered": True})
        )
    else:  # pragma: no cover - the parametrization is the closed case list
        raise AssertionError(f"unknown refusal case {case!r}")
    await db.commit()


REFUSAL_CASES = (
    "missing graph row",
    "changed graph field",
    "graph on another dashboard",
    "missing filter row",
    "changed filter field",
    "missing association",
    "extra foreign association",
    "changed layout definition",
    "changed processing config",
)


@pytest.mark.parametrize("case", REFUSAL_CASES)
async def test_every_runtime_guard_refuses_tampering(package_env, case):
    """Each prior field, membership and ownership guard still refuses."""
    maker, actor, _ = package_env
    activated = await lifecycle.activate(package_env)
    async with maker() as db:
        target = await _load_target(db, activated.dashboard_id)
        binding = package_binding(target.config)
        assert binding is not None
        await _tamper(db, actor, activated.dashboard_id, binding, case)
    await _expect_verification_refusal(
        maker, _ingestion_service(actor), activated.dashboard_id
    )


async def test_second_verification_observes_a_mutation_not_stale_reads(package_env):
    """Per-attempt reads: the second call must see the changed row."""
    maker, actor, _ = package_env
    activated = await lifecycle.activate(package_env)
    service = _ingestion_service(actor)
    first = await _verification_selects(maker, service, activated.dashboard_id)
    assert len(first) <= VERIFICATION_SELECT_LIMIT, _captured_report("Theiss", first)
    async with maker() as db:
        target = await _load_target(db, activated.dashboard_id)
        binding = package_binding(target.config)
        assert binding is not None
        graph_id = next(iter(binding.runtime_ids.graphs.values()))
        await db.execute(
            update(Graph)
            .where(Graph.id == graph_id)
            .values(name=f"mutated between attempts {uuid4()}")
        )
        await db.commit()
    with pytest.raises(AppException) as raised:
        await _verification_selects(maker, service, activated.dashboard_id)
    assert raised.value.code == ErrorCode.INVALID_TRANSITION


async def test_tampering_before_publication_commits_no_revision_or_rows(managed_case):
    """A refused verification leaves the prior revision and rows untouched."""
    maker, _, activated, _ = managed_case
    batch = await publication.admit(managed_case, [[publication.source_row()]])
    async with maker() as db:
        graph_id = next(iter(activated.binding.runtime_ids.graphs.values()))
        await db.execute(
            update(Graph)
            .where(Graph.id == graph_id)
            .values(name=f"tampered before publication {uuid4()}")
        )
        await db.commit()
    result = await publication.run(managed_case, batch)
    assert result.status == State.FAILED and result.result is None
    rows, state, _ = await publication.snapshot(managed_case)
    assert not rows
    assert state.published_revision is None


async def test_repeated_verification_counts_and_timings_on_owned_data(package_env):
    """Repeat identical verifications: constant statements, recorded timings."""
    maker, actor, _ = package_env
    activated = await lifecycle.activate(package_env)
    service = _ingestion_service(actor)
    counts: list[int] = []
    timings: list[float] = []
    previous_level = logger.level
    logger.setLevel(logging.INFO)
    try:
        for _ in range(5):
            started = time.perf_counter()
            statements = await _verification_selects(
                maker, service, activated.dashboard_id
            )
            timings.append(time.perf_counter() - started)
            counts.append(len(statements))
        logger.info(
            "verification statements=%s timings_seconds=%s",
            counts,
            [round(value, 4) for value in timings],
        )
    finally:
        logger.setLevel(previous_level)
    assert len(set(counts)) == 1 and counts[0] <= VERIFICATION_SELECT_LIMIT, (
        _captured_report("Theiss repeated", statements)
    )
    assert all(value > 0 for value in timings)


async def test_fence_statements_stay_outside_the_verification_count(package_env):
    """The verification actually runs in the window and stays separate from fences."""
    maker, actor, _ = package_env
    activated = await lifecycle.activate(package_env)
    service = _ingestion_service(actor)
    verification: list[str] = []
    fences: list[str] = []
    engine = maker.kw["bind"].sync_engine

    def record(
        _connection: Any,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        _context: Any,
        _executemany: bool,
    ) -> None:
        if _is_verification_select(statement):
            verification.append(statement)
        else:
            fences.append(" ".join(statement.split()).lower())

    event.listen(engine, "after_cursor_execute", record)
    try:
        async with maker() as db:
            await service.managed_target(activated.dashboard_id, db, lock=True)
            await db.rollback()
    finally:
        event.remove(engine, "after_cursor_execute", record)
    # An empty list would mean the final verification never ran; requiring a
    # non-empty window keeps this evidence from passing vacuously if a future
    # regression drops or skips the call inside ``managed_target``.
    assert verification, (
        "managed_target must execute the verification inside the counted window"
    )
    assert 1 <= len(verification) <= VERIFICATION_SELECT_LIMIT, _captured_report(
        "Theiss managed_target", verification
    )
    assert any("set_config" in statement for statement in fences)
    assert any("from dashboards" in statement for statement in fences)
    assert any("from users" in statement for statement in fences)
    # The classifier, not luck, is what keeps the categories disjoint: pin it so
    # a reclassification fails loudly instead of silently mixing the counts.
    assert not any(_is_verification_select(statement) for statement in fences)
