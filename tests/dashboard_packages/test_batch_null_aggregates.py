"""Null-preserving aggregation and published metric coverage across members.

Every expectation here is a literal number derived by hand from the source rows
written in the test, never from the production reduction. The module exercises
the observable publication contract: the prepared record a member or the global
merge yields, and the JSONB row a reader finally sees.
"""

import gzip
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import polars as pl
import pytest
from pydantic import ValidationError
from sqlalchemy import select

from mkobi.config import ManagedBatchSettings, get_config
from mkobi.data.processing.package_batch import (
    aggregate_record,
    iter_prepared_graph_chunks,
    merge_parts,
    prepare_batch,
)
from mkobi.data.storage.manager import StorageManager
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.graphs import Graph
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.db.models.user import User
from mkobi.models.enums import (
    ErrorCode,
    FileExtensionEnum,
    GraphType,
    IngestionBatchStatus as State,
    UserRole,
)
from mkobi.models.ingestion_batch import (
    AggregateCoverage,
    BatchCreateRequest,
    BatchInput,
    PairObservation,
    PreparedAggregateRecord,
    coverage_of,
)
from mkobi.services.ingestion_batch_service import IngestionBatchService
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
from mkobi.utils.exceptions import AppException
from mkobi.workers.ingestion_batch_worker import run_ingestion_batch
from tests.dashboard_packages import test_package_lifecycle as lifecycle
from tests.dashboard_packages.test_batch_preparation import batch_input, input_bytes
from tests.dashboard_packages.test_theiss_preprocessing import source_row
from tests.template_release_support import THEISS_RELEASE_ID

package_env = lifecycle.package_env

BLANK = ""
MEASURES = ("RtgPerSum", "StandRtgPerSum", "SalesRtgPerSum", "StandSalesRtgPerSum")


_TARGET_CHART_ID = "annual-brand-volume"


def _records_by_date(result, staging) -> dict[str, dict[str, Any]]:
    """Every merged record of the daily-base chart, keyed by its retained date."""
    target = next(
        graph.graph_id for graph in result.graphs if graph.chart_id == _TARGET_CHART_ID
    )
    return {
        record.dims["date"]: record.model_dump()
        for chunk in iter_prepared_graph_chunks(result, staging, 50)
        if chunk.graph_id == target
        for record in chunk.records
    }


def _prepare(tmp_path, member_rows):
    inputs = batch_input(tmp_path, member_rows)
    return inputs, prepare_batch(*inputs, ManagedBatchSettings())


def _row(**changes: str | None) -> dict[str, str | None]:
    """A source row whose four ratings and duration are blank unless changed."""
    blank = {
        "RtgPerSum": BLANK,
        "StandRtgPerSum": BLANK,
        "SalesRtgPerSum": BLANK,
        "StandSalesRtgPerSum": BLANK,
        "adStandardDuration": BLANK,
    }
    return source_row(**(blank | changes))


def test_all_null_measure_is_null_not_zero(tmp_path):
    """A group whose declared numeric cells are all blank is unobserved, not zero."""
    inputs, result = _prepare(tmp_path, [[_row()]])
    records = _records_by_date(result, inputs[2])
    assert list(records) == ["2024-01-03"]
    metrics = records["2024-01-03"]["metrics"]
    assert all(metrics[name] is None for name in MEASURES)
    assert metrics["RtgPerSum"] != 0.0
    coverage = metrics["__mkobi_coverage"]
    assert coverage["measures"]["RtgPerSum"] == {"observed": 0}
    assert coverage["pairs"]["RtgPerSum__StandRtgPerSum"] == {
        "joint_observed": 0,
        "raw_sum": None,
        "standard_sum": None,
    }


def test_mixed_group_sums_only_observations(tmp_path):
    """A mixed group sums the supplied cells and counts exactly those."""
    rows = [
        [
            _row(RtgPerSum="10", StandRtgPerSum=BLANK),
            _row(RtgPerSum="32,5", StandRtgPerSum="1,5"),
        ]
    ]
    inputs, result = _prepare(tmp_path, rows)
    metrics = _records_by_date(result, inputs[2])["2024-01-03"]["metrics"]
    assert metrics["RtgPerSum"] == 42.5
    assert metrics["StandRtgPerSum"] == 1.5
    assert metrics["SalesRtgPerSum"] is None
    coverage = metrics["__mkobi_coverage"]
    assert coverage["eligible_facts"] == 2
    assert coverage["measures"]["RtgPerSum"] == {"observed": 2}
    assert coverage["measures"]["StandRtgPerSum"] == {"observed": 1}
    assert coverage["measures"]["SalesRtgPerSum"] == {"observed": 0}


def test_explicit_zero_is_an_observation_distinct_from_all_null(tmp_path):
    """A supplied zero is observed; an all-blank group is not."""
    inputs, result = _prepare(tmp_path, [[_row(RtgPerSum="0")]])
    metrics = _records_by_date(result, inputs[2])["2024-01-03"]["metrics"]
    assert metrics["RtgPerSum"] == 0.0
    assert metrics["StandRtgPerSum"] is None
    coverage = metrics["__mkobi_coverage"]
    assert coverage["measures"]["RtgPerSum"]["observed"] == 1
    assert coverage["measures"]["StandRtgPerSum"]["observed"] == 0


def test_jointly_observed_pair_split_survives_member_and_global_merge(tmp_path):
    """A pair is observed only where both its measures are; sums add across members."""
    rows = [
        [_row(RtgPerSum="10", StandRtgPerSum="4")],
        [
            _row(RtgPerSum="20", StandRtgPerSum=BLANK),
            _row(RtgPerSum="30", StandRtgPerSum="6"),
        ],
    ]
    inputs, result = _prepare(tmp_path, rows)
    metrics = _records_by_date(result, inputs[2])["2024-01-03"]["metrics"]
    assert metrics["RtgPerSum"] == 60.0
    assert metrics["StandRtgPerSum"] == 10.0
    coverage = metrics["__mkobi_coverage"]
    assert coverage["eligible_facts"] == 3
    assert coverage["measures"]["RtgPerSum"] == {"observed": 3}
    assert coverage["measures"]["StandRtgPerSum"] == {"observed": 2}
    pair = coverage["pairs"]["RtgPerSum__StandRtgPerSum"]
    assert pair == {"joint_observed": 2, "raw_sum": 40.0, "standard_sum": 10.0}
    assert pair["joint_observed"] <= min(
        coverage["measures"]["RtgPerSum"]["observed"],
        coverage["measures"]["StandRtgPerSum"]["observed"],
    )
    sales = coverage["pairs"]["SalesRtgPerSum__StandSalesRtgPerSum"]
    assert sales["joint_observed"] == coverage["measures"]["SalesRtgPerSum"]["observed"]


def test_v1_binding_still_refuses_a_blank_declared_number(tmp_path):
    """The rejecting processor version keeps its contract through the worker."""
    admission, claim, staging = batch_input(tmp_path, [[_row()]])
    binding = admission.context.binding.model_copy(deep=True)
    binding.processor_version = 1
    binding.snapshot.manifest.processor_version = 1
    admission = admission.model_copy(
        update={"context": admission.context.model_copy(update={"binding": binding})}
    )
    with pytest.raises(AppException) as raised:
        prepare_batch(admission, claim, staging, ManagedBatchSettings())
    assert raised.value.code == ErrorCode.VALIDATION_ERROR
    assert not list(staging.root.rglob("*.parquet"))


def test_counts_invariant_holds_with_blank_member(tmp_path):
    """Blanks are observations of a row, never an exclusion."""
    rows = [
        [_row(), source_row(Competitor="no", RtgPerSum="9")],
        [_row(RtgPerSum="7")],
    ]
    inputs, result = _prepare(tmp_path, rows)
    counts = result.counts
    assert counts.eligible_rows + counts.excluded_rows == counts.source_rows
    assert (counts.source_rows, counts.eligible_rows, counts.excluded_rows) == (3, 2, 1)
    for member in result.members:
        assert (
            member.preparation.counts.eligible_rows
            + member.preparation.counts.excluded_rows
            == member.preparation.counts.source_rows
        )


def test_nonfinite_measure_still_refused_with_nulls_allowed(tmp_path):
    """Relaxing the guard must not admit an infinite aggregate."""
    inputs = batch_input(
        tmp_path,
        [[_row(RtgPerSum="1e308"), _row(RtgPerSum="1e308")]],
    )
    with pytest.raises(AppException) as raised:
        prepare_batch(*inputs, ManagedBatchSettings())
    assert raised.value.code == ErrorCode.VALIDATION_ERROR


# --- Partition invariance ----------------------------------------------------


def _prepared_parts(tmp_path, name: str, member_rows) -> tuple[Any, list[str]]:
    """Prepare one member set and return the target chart's template and parts."""
    directory = tmp_path / name
    directory.mkdir()
    admission, claim, staging = batch_input(directory, member_rows)
    prepared = prepare_batch(admission, claim, staging, ManagedBatchSettings())
    template = next(
        graph for graph in prepared.graphs if graph.chart_id == _TARGET_CHART_ID
    )
    return template, [staging.resolve(part.reference) for part in template.parts]


def _aggregate(tmp_path, name: str, member_rows) -> dict[str, dict[str, Any]]:
    """The stored metric object per date for one member set.

    The merge is the production :func:`merge_parts` and each row is rendered by
    the production :func:`aggregate_record`, so the comparison is made on exactly
    what a consumer receives.
    """
    template, parts = _prepared_parts(tmp_path, name, member_rows)
    frame = merge_parts(
        parts, template.dimensions, template.measure_ids, template.measure_pairs
    ).collect(engine="streaming")
    return {
        record.dims["date"]: record.metrics
        for row in frame.iter_rows(named=True)
        for record in [
            aggregate_record(
                row, template.dimensions, template.measure_ids, template.measure_pairs
            )
        ]
    }


@pytest.mark.parametrize(
    "members",
    [
        pytest.param([[_row(RtgPerSum="0"), _row(RtgPerSum="5")]], id="whole"),
        pytest.param(
            [[_row(RtgPerSum="0")], [_row(RtgPerSum="5")]],
            id="observed-zero-then-nonzero",
        ),
        pytest.param([[_row()], [_row()], [_row()]], id="all-null-in-every-member"),
        pytest.param(
            [[_row(RtgPerSum="10")], [_row(StandRtgPerSum="4")]],
            id="measure-in-one-member",
        ),
        pytest.param(
            [
                [_row(RtgPerSum="10", StandRtgPerSum="4")],
                [_row(RtgPerSum="20")],
                [_row(RtgPerSum="30", StandRtgPerSum="6")],
            ],
            id="jointly-observed-pair-differs",
        ),
    ],
)
def test_aggregate_is_invariant_to_the_member_partition(tmp_path, members):
    """A merged aggregate equals the aggregate of the same facts prepared whole.

    The invariant of ``_group``: a stored measure is the sum over its
    observations and is null exactly when there are none, whatever the member
    partition. It fails if a merge re-uses a lifted value instead of the
    observation sum, or if an observed ``0.0`` is mistaken for no observation.
    """
    whole = _aggregate(tmp_path, "whole", [sum(members, [])])
    merged = _aggregate(tmp_path, "split", members)
    assert set(merged) == {"2024-01-03"}
    assert merged == whole


def test_observed_zero_merged_with_nonzero_keeps_the_observation(tmp_path):
    """A carried ``0.0`` observation adds zero and still counts as observed."""
    metrics = _aggregate(
        tmp_path, "carried-zero", [[_row(RtgPerSum="0")], [_row(RtgPerSum="5")]]
    )["2024-01-03"]
    assert metrics["RtgPerSum"] == 5.0
    assert metrics["SalesRtgPerSum"] is None
    coverage = metrics["__mkobi_coverage"]
    assert coverage["measures"]["RtgPerSum"] == {"observed": 2}
    assert coverage["measures"]["SalesRtgPerSum"] == {"observed": 0}


def test_all_null_member_never_observes_a_zero(tmp_path):
    """An all-null part must not turn an unobserved measure into ``0.0``."""
    metrics = _aggregate(tmp_path, "null-part", [[_row()], [_row(RtgPerSum="8")]])[
        "2024-01-03"
    ]
    assert metrics["RtgPerSum"] == 8.0
    assert metrics["StandRtgPerSum"] is None
    coverage = metrics["__mkobi_coverage"]
    assert coverage["measures"]["StandRtgPerSum"] == {"observed": 0}
    assert coverage["eligible_facts"] == 2


def _legacy_part(tmp_path, covered, template) -> str:
    """Write one legacy-shaped part for the same key as a covered part.

    The legacy row carries the pre-coverage shape — plain finite measure values
    and no counters — which is exactly what a row written before coverage
    existed looks like once it reaches the merge.
    """
    legacy = tmp_path / "legacy.parquet"
    template_frame = (
        merge_parts(
            covered, template.dimensions, template.measure_ids, template.measure_pairs
        )
        .select([*template.dimensions, *template.measure_ids])
        .collect(engine="streaming")
    )
    legacy_row = {
        **{name: template_frame[name][0] for name in template.dimensions},
        "RtgPerSum": 3.0,
        "StandRtgPerSum": 1.0,
        "SalesRtgPerSum": None,
        "StandSalesRtgPerSum": None,
    }
    pl.DataFrame(
        [legacy_row],
        schema={name: template_frame.schema[name] for name in template.dimensions}
        | {name: pl.Float64 for name in template.measure_ids},
    ).write_parquet(legacy)
    return str(legacy)


def _aggregate_over(parts, template) -> dict[str, dict[str, Any]]:
    frame = merge_parts(
        parts, template.dimensions, template.measure_ids, template.measure_pairs
    ).collect(engine="streaming")
    return {
        record.dims["date"]: record.metrics
        for row in frame.iter_rows(named=True)
        for record in [
            aggregate_record(
                row, template.dimensions, template.measure_ids, template.measure_pairs
            )
        ]
    }


LEGACY_METRICS = {
    # A legacy value is counted once and its coverage stays "not stated" (null),
    # never an invented 0.
    "RtgPerSum": 13.0,
    "StandRtgPerSum": 5.0,
    "SalesRtgPerSum": None,
    "StandSalesRtgPerSum": None,
    "__mkobi_coverage": {
        "eligible_facts": 1,
        "measures": {
            "RtgPerSum": {"observed": 1},
            "StandRtgPerSum": {"observed": 1},
            "SalesRtgPerSum": {"observed": 0},
            "StandSalesRtgPerSum": {"observed": 0},
        },
        "pairs": {
            "RtgPerSum__StandRtgPerSum": {
                "joint_observed": 1,
                "raw_sum": 10.0,
                "standard_sum": 4.0,
            },
            "SalesRtgPerSum__StandSalesRtgPerSum": {
                "joint_observed": 0,
                "raw_sum": None,
                "standard_sum": None,
            },
        },
    },
}


def test_a_legacy_part_merges_as_observed_values(tmp_path):
    """A legacy row's finite measure is one observation with no known coverage.

    The legacy contract stored a measure only when it existed, so a legacy part
    contributes each present measure exactly once and contributes no counts: its
    coverage is unknown, never an invented zero. The covered member states one
    observed fact, and the legacy row adds its value without adding a fact it
    never recorded, so the merged row states exactly the known coverage.
    """
    template, covered = _prepared_parts(
        tmp_path, "covered", [[_row(RtgPerSum="10", StandRtgPerSum="4")]]
    )
    legacy = _legacy_part(tmp_path, covered, template)
    assert _aggregate_over([covered[0], legacy], template) == {
        "2024-01-03": LEGACY_METRICS
    }


def test_legacy_and_covered_parts_are_order_independent(tmp_path):
    """Swapping which member is legacy changes no value and no count.

    The mixed-store contract is a function of the rows, not of the order the
    parts arrive in, so the merged aggregate and its coverage must be equal.
    """
    template, covered = _prepared_parts(
        tmp_path, "covered", [[_row(RtgPerSum="10", StandRtgPerSum="4")]]
    )
    legacy = _legacy_part(tmp_path, covered, template)
    forward = _aggregate_over([covered[0], legacy], template)
    reversed_parts = _aggregate_over([legacy, covered[0]], template)
    assert forward == reversed_parts == {"2024-01-03": LEGACY_METRICS}


# --- Publication -------------------------------------------------------------


@pytest.fixture
async def managed_case(package_env, tmp_path, monkeypatch):
    maker, actor, _ = package_env
    activated = await lifecycle.activate(package_env)
    config = get_config().model_copy(deep=True)
    config.upload.temp_dir = str(tmp_path)
    service = IngestionBatchService(ManagedDashboardGuard(actor), config=config)

    async def deliver(*args, **kwargs):
        return None

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_service.ensure_batch_delivery", deliver
    )
    try:
        yield maker, service, activated, config
    finally:
        async with maker() as db:
            await db.execute(
                IngestionBatch.__table__.delete().where(
                    IngestionBatch.context["dashboard_id"].astext
                    == str(activated.dashboard_id)
                )
            )
            await db.execute(
                AggregatedData.__table__.delete().where(
                    AggregatedData.dashboard_id == activated.dashboard_id
                )
            )
            await db.commit()


async def _publish(case, rows):
    maker, service, activated, config = case
    async with maker() as db:
        status = await service.create(
            activated.dashboard_id,
            BatchCreateRequest(
                members=tuple(
                    BatchInput(
                        filename=f"m{i}.csv.gz", extension=FileExtensionEnum.CSV_GZ
                    )
                    for i in range(len(rows))
                )
            ),
            db,
        )
        for member, records in zip(status.members, rows, strict=True):
            payload = gzip.compress(input_bytes(records))

            async def chunks(data=payload):
                for offset in range(0, len(data), 8192):
                    yield data[offset : offset + 8192]

            await service.upload_member(
                activated.dashboard_id,
                status.id,
                member.id,
                chunks(),
                "application/gzip",
                db,
            )
        batch = await service.finalize(activated.dashboard_id, status.id, db)
    await run_ingestion_batch(batch.id, batch.generation, maker=maker, config=config)
    return batch


async def _stored_rows(case):
    maker, _, activated, _ = case
    async with maker() as db:
        return (
            await db.execute(
                select(
                    AggregatedData.graph_id, AggregatedData.dims, AggregatedData.metrics
                ).where(AggregatedData.dashboard_id == activated.dashboard_id)
            )
        ).all()


async def test_published_row_keeps_null_and_coverage_object_verbatim(managed_case):
    """The database keeps a real JSON null and a nested object, not a string."""
    batch = await _publish(
        managed_case,
        [
            [_row(StandRtgPerSum="5")],
            [_row(RtgPerSum="12", StandRtgPerSum="6")],
        ],
    )
    maker, _, activated, _ = managed_case
    async with maker() as db:
        row = await db.get(IngestionBatch, batch.id)
        assert row is not None and row.status == State.COMPLETED
        stored = (
            (
                await db.execute(
                    select(AggregatedData.metrics).where(
                        AggregatedData.dashboard_id == activated.dashboard_id
                    )
                )
            )
            .scalars()
            .all()
        )
    assert stored
    assert all(item["RtgPerSum"] == 12.0 for item in stored)
    assert all(item["StandRtgPerSum"] == 11.0 for item in stored)
    assert all(isinstance(item["__mkobi_coverage"], dict) for item in stored)
    coverage = stored[0]["__mkobi_coverage"]
    assert coverage["measures"]["RtgPerSum"] == {"observed": 1}
    assert coverage["measures"]["StandRtgPerSum"] == {"observed": 2}
    assert coverage["eligible_facts"] == 2


async def test_all_null_measure_publishes_as_json_null(managed_case):
    """A wholly blank measure reaches the reader as a JSON null, never 0.0."""
    await _publish(managed_case, [[_row()]])
    rows = await _stored_rows(managed_case)
    assert rows
    # Only the rows this test published are visible on its own dashboard.
    for item in rows:
        assert set(item.metrics) == set(MEASURES) | {"__mkobi_coverage"}
        assert all(item.metrics[name] is None for name in MEASURES)
        assert item.metrics["__mkobi_coverage"]["measures"]["RtgPerSum"] == {
            "observed": 0
        }


# --- Storage and legacy ------------------------------------------------------


@pytest.fixture
async def owned_dashboard(managed_case):
    """An owner plus the list of dashboard/graph pairs a storage test creates."""
    maker, _, _, _ = managed_case
    created: list[tuple[Any, Any]] = []
    async with maker() as db:
        owner = uuid4()
        db.add(
            User(
                id=owner,
                email=f"{owner}@owner.example.com",
                password_hash="unused",
                role=UserRole.ADMIN,
            )
        )
        await db.commit()
    try:
        yield maker, owner, created
    finally:
        async with maker() as db:
            for dashboard_id, graph_id in created:
                await db.execute(
                    AggregatedData.__table__.delete().where(
                        AggregatedData.dashboard_id == dashboard_id
                    )
                )
                await db.execute(Graph.__table__.delete().where(Graph.id == graph_id))
                await db.execute(
                    Dashboard.__table__.delete().where(Dashboard.id == dashboard_id)
                )
            await db.execute(User.__table__.delete().where(User.id == owner))
            await db.commit()


@asynccontextmanager
async def owned_graph(maker, owner, created) -> AsyncIterator[tuple[Any, Any, Any]]:
    """Persist one dashboard owning one graph, for the body to write into."""
    dashboard_id, graph_id = uuid4(), uuid4()
    created.append((dashboard_id, graph_id))
    async with maker() as db:
        db.add(
            Dashboard(
                id=dashboard_id,
                name=f"cov-{dashboard_id}",
                created_by=owner,
                template_release_id=THEISS_RELEASE_ID,
            )
        )
        db.add(
            Graph(
                id=graph_id,
                dashboard_id=dashboard_id,
                name="cov graph",
                type=GraphType.BAR,
            )
        )
        await db.commit()
        yield db, dashboard_id, graph_id


COVERAGE = {
    "eligible_facts": 2,
    "measures": {
        "RtgPerSum": {"observed": 0},
        "StandRtgPerSum": {"observed": 1},
        "SalesRtgPerSum": {"observed": 2},
        "StandSalesRtgPerSum": {"observed": 2},
    },
    "pairs": {
        "RtgPerSum__StandRtgPerSum": {
            "joint_observed": 0,
            "raw_sum": None,
            "standard_sum": None,
        },
        "SalesRtgPerSum__StandSalesRtgPerSum": {
            "joint_observed": 2,
            "raw_sum": 4.5,
            "standard_sum": 1.5,
        },
    },
}


async def _persist_metrics(maker, owner, created, metrics) -> dict[str, Any]:
    """Write one aggregate on a fresh dashboard and read back that exact row.

    The dashboard and graph are created by this call, so the row read back is
    the row written here and never one another test left behind.
    """
    async with owned_graph(maker, owner, created) as (db, dashboard_id, graph_id):
        await StorageManager(db).save_aggregates(
            dashboard_id,
            [
                {
                    "graph_id": graph_id,
                    "dims": {"date": "2024-01-03"},
                    "metrics": metrics,
                }
            ],
            clear_old=False,
        )
        await db.commit()
        stored = await db.execute(
            select(
                AggregatedData.dashboard_id,
                AggregatedData.graph_id,
                AggregatedData.metrics,
            ).where(AggregatedData.dashboard_id == dashboard_id)
        )
        rows = stored.all()
    assert [(row.dashboard_id, row.graph_id) for row in rows] == [
        (dashboard_id, graph_id)
    ]
    return rows[0].metrics


async def test_storage_publishes_null_and_nested_coverage_verbatim(owned_dashboard):
    """``save_aggregates`` writes the null and the nested object unchanged."""
    maker, owner, created = owned_dashboard
    metrics = {
        "RtgPerSum": None,
        "StandRtgPerSum": 0.0,
        "SalesRtgPerSum": 1.5,
        "StandSalesRtgPerSum": None,
        "__mkobi_coverage": COVERAGE,
    }
    stored = await _persist_metrics(maker, owner, created, metrics)
    assert stored == metrics
    assert stored["RtgPerSum"] is None
    assert isinstance(stored["__mkobi_coverage"], dict)
    assert coverage_of(stored) is not None


async def test_legacy_record_without_coverage_publishes_and_reads_unchanged(
    owned_dashboard,
):
    """A legacy-shaped record keeps its exact stored value; no key is invented."""
    maker, owner, created = owned_dashboard
    legacy = dict(zip(MEASURES, (100.5, 50.25, 300.75, 125.125), strict=True))
    record = PreparedAggregateRecord(dims={"date": "2024-01-03"}, metrics=legacy)
    assert coverage_of(record.metrics) is None
    stored = await _persist_metrics(maker, owner, created, record.metrics)
    assert stored == legacy
    assert "__mkobi_coverage" not in stored
    assert coverage_of(stored) is None


# --- Coverage contract -------------------------------------------------------


def _coverage(**changes: Any) -> AggregateCoverage:
    """A consistent two-measure coverage object, with one field overridden."""
    base = {
        "eligible_facts": 2,
        "measures": {
            "RtgPerSum": {"observed": 1},
            "StandRtgPerSum": {"observed": 1},
        },
        "pairs": {
            "RtgPerSum__StandRtgPerSum": {
                "joint_observed": 1,
                "raw_sum": 10.0,
                "standard_sum": 4.0,
            }
        },
    }
    return AggregateCoverage.model_validate(base | changes)


def test_coverage_accepts_its_consistent_shape():
    """The documented shape is accepted unchanged."""
    coverage = _coverage()
    assert coverage.eligible_facts == 2
    joint = coverage.pairs["RtgPerSum__StandRtgPerSum"].joint_observed
    assert joint == 1


def test_null_population_still_refuses_a_joint_over_its_marginal():
    """A null population withholds one comparison, never the pair invariant."""
    with pytest.raises(ValidationError, match="joint pair count exceeds"):
        _coverage(eligible_facts=None, measures={"StandRtgPerSum": {"observed": 0}})


def test_null_population_still_refuses_a_count_over_a_stated_population():
    """A stated population bound still applies on every non-null count."""
    with pytest.raises(ValidationError, match="exceeds eligible facts"):
        _coverage(eligible_facts=1, measures={"RtgPerSum": {"observed": 2}})


def test_pair_sums_are_stated_exactly_when_jointly_observed():
    """A joint count without its sums, or sums without a joint count, refuse."""
    with pytest.raises(ValidationError, match="states both of its sums"):
        PairObservation(joint_observed=2, raw_sum=1.0, standard_sum=None)
    with pytest.raises(ValidationError, match="no pair sums"):
        PairObservation(joint_observed=0, raw_sum=1.0, standard_sum=1.0)
    with pytest.raises(ValidationError, match="no pair sums"):
        PairObservation(joint_observed=None, raw_sum=1.0, standard_sum=None)
    assert PairObservation(joint_observed=None).raw_sum is None
