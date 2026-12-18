"""Synthetic bounded preparation and complete exact-key merge checks."""

import csv
import dataclasses
import gzip
import inspect
import io
import json
from collections.abc import Iterator
from datetime import date
from uuid import uuid4

import polars as pl
import pytest
from pydantic import BaseModel

from mkobi.config import ManagedBatchSettings
from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.data.processing import package_batch
from mkobi.data.processing.package_batch import (
    iter_prepared_graph_chunks,
    prepare_batch,
)
from mkobi.models.dashboard_package import (
    DashboardPackageBinding,
    DashboardPackageRuntimeIds,
    definition_fingerprints,
)
from mkobi.models.enums import ErrorCode, FileExtensionEnum, PackageProcessorVersion
from mkobi.models.ingestion_batch import (
    BatchAdmission,
    BatchMemberDeclaration,
    ExecutionClaim,
    FrozenBatchContext,
    execution_policy_snapshot,
)
from mkobi.utils.batch_staging import BatchStaging
from mkobi.utils.exceptions import AppException, ManagedExpandedLimitError
from tests.dashboard_packages import test_package_lifecycle as lifecycle
from tests.dashboard_packages.test_theiss_preprocessing import source_row

package_env = lifecycle.package_env


def _effective(settings, live_max_file_size):
    """The version 2 snapshot a new admission freezes under a live legacy cap."""
    from mkobi.models.ingestion_batch import effective_execution_policy_snapshot

    return effective_execution_policy_snapshot(settings, live_max_file_size)


def input_bytes(rows):
    fieldnames = list(rows[0]) if rows else list(source_row())
    text = io.StringIO(newline="")
    writer = csv.DictWriter(
        text, fieldnames=fieldnames, delimiter=";", lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue().encode("utf-8")


def batch_input(
    tmp_path, member_rows, compressed=False, *, policy=None, collapsed=False
):
    packaged = load_dashboard_package("theiss")
    full, data = definition_fingerprints(packaged)
    if collapsed:
        # The packaged definition's shared stored graph (G01-G04 -> one graph id)
        # is the canonical post-collapse binding: ``runtime_ids.graphs`` is keyed
        # by the stored-graph local key, so there are eight templates.
        definition = packaged
        graphs = {chart.stored_graph_key: uuid4() for chart in packaged.charts}
    else:
        # These preparation cases exercise the pre-collapse per-chart binding:
        # one stored graph per chart. The packaged definition now declares a
        # shared stored graph (G01-G04), so strip that runtime-only declaration
        # to rebuild the frozen eleven-graph snapshot an un-migrated dashboard
        # still holds. The fingerprints are unaffected because `stored_graph` is
        # excluded from both.
        definition = packaged.model_copy(
            update={
                "charts": [
                    chart.model_copy(update={"stored_graph": None})
                    for chart in packaged.charts
                ]
            }
        )
        graphs = {c.id: uuid4() for c in definition.charts}
    m = definition.manifest
    binding = DashboardPackageBinding(
        package_key=m.key,
        schema_version=m.schema_version,
        version=m.version,
        processor_key=m.processor,
        processor_version=m.processor_version,
        snapshot=definition,
        fingerprint=full,
        data_contract_fingerprint=data,
        definition_revision=1,
        runtime_ids=DashboardPackageRuntimeIds(graphs=graphs),
    )
    admission = BatchAdmission(
        id=uuid4(),
        context=FrozenBatchContext(
            dashboard_id=uuid4(), uploader_id=uuid4(), binding=binding, reset_epoch=0
        ),
        members=tuple(
            BatchMemberDeclaration(
                id=uuid4(),
                ordinal=i,
                filename=f"display{i}.csv",
                extension=FileExtensionEnum.CSV_GZ
                if compressed
                else FileExtensionEnum.CSV,
            )
            for i in range(len(member_rows))
        ),
        policy=policy or execution_policy_snapshot(ManagedBatchSettings()),
    )
    claim = ExecutionClaim(batch_id=admission.id, generation=1, token=uuid4())
    staging = BatchStaging(tmp_path, admission.id)
    for member, rows in zip(admission.members, member_rows, strict=True):
        payload = input_bytes(rows)
        staging.create_parent(member.original_reference).write_bytes(
            gzip.compress(payload) if compressed else payload
        )
    return admission, claim, staging


def frozen(inputs, settings):
    """The same prepared inputs with an admission frozen to ``settings``.

    Preparation reads its ceilings from the admission's resolved policy, so a
    test that states a budget states it directly. The version 2 freeze at
    admission is proven in its own test.
    """
    admission, claim, staging = inputs
    return (
        admission.model_copy(update={"policy": execution_policy_snapshot(settings)}),
        claim,
        staging,
    )


def test_actual_polars_subtotal_global_merge_parquet_round_trip(tmp_path):
    inputs = batch_input(
        tmp_path,
        [[source_row(RtgPerSum="100")], [source_row(RtgPerSum="150")]],
        compressed=True,
    )
    result = prepare_batch(*inputs, ManagedBatchSettings(chunk_rows=1))
    chunks = list(iter_prepared_graph_chunks(result, inputs[2], 1))
    assert len(result.graphs) == len(chunks) == 11
    assert result.counts.source_rows == result.counts.eligible_rows == 2
    assert result.counts.aggregate_rows == 11
    assert result.intermediate_rows == 33
    assert all(c.records[0].metrics["RtgPerSum"] == 250 for c in chunks)


def test_collapsed_stored_graph_prepares_one_template_per_graph_id(tmp_path):
    """Four charts sharing one stored graph prepare one template, not four.

    The canonical collapsed binding keys ``runtime_ids.graphs`` by the stored-graph
    local key, so preparation emits one template per graph id; the shared base
    grain is grouped once and its key is unique at the chunk boundary.
    """
    inputs = batch_input(tmp_path, [[source_row()]], collapsed=True)
    admission, _, staging = inputs
    graphs = admission.context.binding.runtime_ids.graphs
    assert len(graphs) == 8
    result = prepare_batch(*inputs, ManagedBatchSettings(chunk_rows=1))
    assert len(result.graphs) == len({graph.graph_id for graph in result.graphs}) == 8
    assert len(result.members[0].graphs) == 8
    chunks = list(iter_prepared_graph_chunks(result, staging, 1))
    seen = set()
    for chunk in chunks:
        for record in chunk.records:
            key = (chunk.graph_id, json.dumps(record.dims, sort_keys=True))
            assert key not in seen
            seen.add(key)
    # The shared base grain is produced exactly once, carrying the single-record
    # value rather than a multiple of it.
    shared = graphs["annual-brand-volume"]
    shared_chunks = [chunk for chunk in chunks if chunk.graph_id == shared]
    assert len(shared_chunks) == 1
    assert shared_chunks[0].records[0].metrics["RtgPerSum"] == 100.5
    # Every declared stored graph still appears exactly once.
    assert {chunk.graph_id for chunk in chunks} == set(graphs.values())


def test_all_graph_grains_four_measures_variants_and_truthful_counts(tmp_path):
    inputs = batch_input(
        tmp_path,
        [
            [
                source_row(
                    RtgPerSum="100",
                    StandRtgPerSum="40",
                    SalesRtgPerSum="200",
                    StandSalesRtgPerSum="80",
                    adStandardDuration="0",
                ),
                source_row(Competitor="no", RtgPerSum="999", researchDate="broken"),
                source_row(
                    targetAudience="Other",
                    tvCompanyName="Channel (Internet)",
                    RtgPerSum="7",
                ),
                source_row(
                    targetAudience="Adults",
                    tvCompanyName="Channel (Internet)",
                    RtgPerSum="9",
                ),
                source_row(
                    targetAudience="Other",
                    tvCompanyName="Channel (Network)",
                    RtgPerSum="13",
                ),
            ],
            [
                source_row(
                    RtgPerSum="150",
                    StandRtgPerSum="30",
                    SalesRtgPerSum="450",
                    StandSalesRtgPerSum="90",
                    adStandardDuration="0",
                ),
                source_row(researchDate="2024-01-04", RtgPerSum="11"),
            ],
        ],
        compressed=True,
    )
    admission, _, staging = inputs
    notifications = []
    result = prepare_batch(
        *inputs,
        ManagedBatchSettings(chunk_rows=1),
        on_member_prepared=notifications.append,
    )
    assert (
        result.counts.source_rows == 7
        and result.counts.eligible_rows == 6
        and result.counts.excluded_rows == 1
    )
    assert len(result.graphs) == 11 and len(notifications) == 2
    assert result.incoming_dates == (date(2024, 1, 3), date(2024, 1, 4))
    assert sum(m.preparation.counts.source_rows for m in result.members) == 7
    assert (
        sum(m.preparation.intermediate_bytes for m in result.members)
        < result.intermediate_bytes
    )
    graphs = {graph.graph_id: graph for graph in result.graphs}
    seen, matches = set(), []
    for chunk in iter_prepared_graph_chunks(result, staging, 1):
        assert len(chunk.records) == 1
        graph = graphs[chunk.graph_id]
        assert (
            chunk.graph_id
            == admission.context.binding.runtime_ids.graphs[graph.chart_id]
        )
        for record in chunk.records:
            key = (chunk.graph_id, json.dumps(record.dims, sort_keys=True))
            assert key not in seen
            seen.add(key)
            assert set(record.dims) == set(graph.dimensions)
            assert record.dims["brand"] == "Clean brand"
            json.dumps(record.model_dump(), allow_nan=False)
            if (
                record.dims["date"] == "2024-01-03"
                and record.dims["audience"] == "Adults"
            ):
                matches.append(record)
                values = {name: record.metrics[name] for name in graph.measure_ids}
                if graph.chart_id == "duration-mix":
                    # The raw-channel drop merges the Network and Internet facts
                    # into one base key; the duration grain splits them by 0 vs 10.
                    if record.dims["duration_seconds"] == 0:
                        assert values == {
                            "RtgPerSum": 250.0,
                            "StandRtgPerSum": 70.0,
                            "SalesRtgPerSum": 650.0,
                            "StandSalesRtgPerSum": 170.0,
                        }
                    else:
                        assert values == {
                            "RtgPerSum": 9.0,
                            "StandRtgPerSum": 50.25,
                            "SalesRtgPerSum": 300.75,
                            "StandSalesRtgPerSum": 125.125,
                        }
                else:
                    assert values == {
                        "RtgPerSum": 259.0,
                        "StandRtgPerSum": 120.25,
                        "SalesRtgPerSum": 950.75,
                        "StandSalesRtgPerSum": 295.125,
                    }
                if "prime_status" in record.dims:
                    assert record.dims["prime_status"] == "Unknown"
    assert len(matches) == 12 and len(seen) == result.counts.aggregate_rows == 34
    for member in result.members:
        assert member.preparation.references == tuple(
            p.reference for graph in member.graphs for p in graph.parts
        )
    assert all(
        staging.resolve(m.original_reference).exists() for m in admission.members
    )


def test_zero_eligible_preserves_source_counts_and_explicit_empty_outputs(tmp_path):
    inputs = batch_input(
        tmp_path, [[source_row(Competitor="no", researchDate="bad", RtgPerSum="bad")]]
    )
    result = prepare_batch(*inputs, ManagedBatchSettings())
    assert result.counts.source_rows == result.counts.excluded_rows == 1
    assert result.counts.eligible_rows == result.counts.aggregate_rows == 0
    assert len(result.graphs) == 11 and all(not graph.parts for graph in result.graphs)
    assert (
        len(result.members[0].graphs) == 11
        and result.members[0].preparation.counts.source_rows == 1
    )
    assert (
        result.intermediate_rows == result.intermediate_bytes == 0
        and result.incoming_dates == ()
    )
    assert list(iter_prepared_graph_chunks(result, inputs[2], 1)) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"Competitor": "maybe"},
        {"researchDate": "2024-02-31"},
        {"adTypeName": ""},
        {"StandSalesRtgPerSum": "invalid"},
        {"adStandardDuration": "invalid"},
        {"StandRtgPerSum": "inf"},
    ],
)
def test_invalid_retained_fields_cannot_be_projected_away(tmp_path, changes):
    inputs = batch_input(tmp_path, [[source_row(**changes)]])
    with pytest.raises(AppException) as raised:
        prepare_batch(*inputs, ManagedBatchSettings())
    assert raised.value.code == ErrorCode.VALIDATION_ERROR
    assert not list(inputs[2].root.rglob("*.parquet"))


def test_malformed_retained_token_stays_a_typed_validation_error(tmp_path):
    """A malformed retained numeric token refuses through the checked door.

    The single canonical materialisation still runs inside
    ``CSVLoader.checked_batches``, so the ``map_batches`` barrier's plain
    ``ValueError`` is mapped to ``AppException(VALIDATION_ERROR)`` before any
    part exists. A naive ``processor(raw.lazy()).collect()`` would let an
    untyped ``ValueError``/``PolarsError`` escape from a Polars thread, so this
    asserts the typed class and the checked-boundary detail: the test fails on
    that implementation rather than passing by accident.
    """
    inputs = batch_input(tmp_path, [[source_row(StandSalesRtgPerSum="1O,5")]])
    with pytest.raises(AppException) as raised:
        prepare_batch(*inputs, ManagedBatchSettings())
    assert raised.value.code is ErrorCode.VALIDATION_ERROR
    # The typed detail comes from the checked reader, not from a bare Polars error.
    assert raised.value.detail == "Invalid managed source values"
    assert not list(inputs[2].root.rglob("*.parquet"))


def test_missing_required_schema_and_unknown_version_fail_before_output(tmp_path):
    row = source_row()
    del row["adTypeName"]
    inputs = batch_input(tmp_path, [[row]])
    with pytest.raises(AppException):
        prepare_batch(*inputs, ManagedBatchSettings())
    admission, claim, staging = batch_input(tmp_path / "version", [[source_row()]])
    binding = admission.context.binding.model_copy(deep=True)
    binding.processor_version = 99
    binding.snapshot.manifest.processor_version = 99
    admission = admission.model_copy(
        update={"context": admission.context.model_copy(update={"binding": binding})}
    )
    with pytest.raises(AppException, match="Unsupported frozen processor version"):
        prepare_batch(admission, claim, staging, ManagedBatchSettings())
    assert not list(staging.root.rglob("*.parquet"))


@pytest.mark.parametrize(
    "budget",
    [
        "member_compressed",
        "total_compressed",
        "member_expanded",
        "total_expanded",
        "max_aggregate_rows",
        "max_intermediate_bytes",
    ],
)
def test_cumulative_budgets_refuse_and_preserve_originals(tmp_path, budget):
    inputs = batch_input(
        tmp_path, [[source_row()], [source_row(RtgPerSum="150")]], compressed=True
    )
    admission, _, staging = inputs
    compressed = staging.resolve(admission.members[0].original_reference).stat().st_size
    expanded = len(input_bytes([source_row()]))
    values = {"chunk_rows": 1}
    if budget == "member_compressed":
        values["max_member_compressed_bytes"] = compressed - 1
    elif budget == "total_compressed":
        values.update(
            max_member_compressed_bytes=compressed,
            max_total_compressed_bytes=compressed,
        )
    elif budget == "member_expanded":
        values["max_member_expanded_bytes"] = expanded - 1
    elif budget == "total_expanded":
        values.update(
            max_member_expanded_bytes=expanded, max_total_expanded_bytes=expanded
        )
    elif budget == "max_aggregate_rows":
        # The ceiling compares only the merged rows the batch publishes: two
        # members sharing one canonical key publish 11 merged rows while their
        # parts total 22, so a cap below 11 (and at least chunk_rows) refuses.
        values["max_aggregate_rows"] = 10
    else:
        values["max_intermediate_bytes"] = 10
    settings = ManagedBatchSettings(**values)
    with pytest.raises(AppException) as raised:
        prepare_batch(*frozen(inputs, settings), settings)
    assert raised.value.code == ErrorCode.FILE_TOO_LARGE
    assert all(
        staging.resolve(m.original_reference).exists() for m in admission.members
    )
    assert not list(staging.root.rglob("*.partial"))
    assert sum(p.stat().st_size for p in staging.root.rglob("*.parquet")) <= values.get(
        "max_intermediate_bytes", 128 * 1024**2
    )


@pytest.mark.parametrize(
    ("max_aggregate_rows", "refused"),
    [
        (12, False),  # the merged count is strictly below the ceiling
        (11, False),  # the merged count is exactly at the ceiling
        (10, True),  # the merged count is one row over the ceiling
    ],
)
def test_admitted_row_budget_compares_published_rows_not_member_parts(
    tmp_path, max_aggregate_rows, refused
):
    """The admitted row ceiling bounds the merged rows the batch publishes.

    Both members carry the same canonical key, so the member parts sum to 22
    rows (eleven stored graphs each) while the merged graphs hold 11. Charging
    the member parts would refuse this batch at any ceiling below 22 even though
    the store publishes only 11; the ceiling is therefore compared with the
    merged rows alone, and the intermediate volume keeps its own byte bound.
    """
    inputs = batch_input(tmp_path, [[source_row()], [source_row()]], compressed=True)
    settings = ManagedBatchSettings(chunk_rows=1, max_aggregate_rows=max_aggregate_rows)
    if refused:
        with pytest.raises(AppException) as raised:
            prepare_batch(*frozen(inputs, settings), settings)
        assert raised.value.code is ErrorCode.FILE_TOO_LARGE
        assert raised.value.detail == "Managed aggregate row budget exceeded"
        # A refusal never leaves an in-flight part behind, and preparation never
        # publishes: the batch stays unstated rather than partially stored.
        assert not list(inputs[2].root.rglob("*.partial"))
        return

    result = prepare_batch(*frozen(inputs, settings), settings)
    merged_rows = sum(part.rows for graph in result.graphs for part in graph.parts)
    member_rows = sum(
        member.preparation.counts.aggregate_rows for member in result.members
    )
    # The member-part sum exceeds the admitted ceiling; the merged count does not.
    assert member_rows == 22 and member_rows > settings.max_aggregate_rows
    assert merged_rows == 11 and merged_rows <= settings.max_aggregate_rows
    # The three counters stay honest: the batch reports what it stores, and each
    # member still reports its own part rows.
    assert result.counts.aggregate_rows == merged_rows
    assert [member.preparation.counts.aggregate_rows for member in result.members] == [
        11,
        11,
    ]
    assert not list(inputs[2].root.rglob("*.partial"))


def test_preparation_reads_compressed_bounds_from_the_admitted_policy(tmp_path):
    """An accepted compressed bound wins over the live managed setting, both ways."""
    rows = [source_row()]
    admission, claim, staging = batch_input(
        tmp_path / "accepted", [rows], compressed=True
    )
    compressed = staging.resolve(admission.members[0].original_reference).stat().st_size
    narrow = ManagedBatchSettings(
        max_member_compressed_bytes=compressed - 1,
        max_total_compressed_bytes=compressed - 1,
    )
    # The batch was admitted wider than the deployment now says: it still prepares.
    result = prepare_batch(admission, claim, staging, narrow)
    assert result.members[0].preparation.expanded_bytes > 0

    # The batch was admitted narrower than the deployment now says: it is refused.
    wider = ManagedBatchSettings()
    with pytest.raises(AppException) as raised:
        prepare_batch(
            *frozen(batch_input(tmp_path / "refused", [rows], compressed=True), narrow),
            wider,
        )
    assert raised.value.code is ErrorCode.FILE_TOO_LARGE
    assert raised.value.detail == "Managed compressed byte budget exceeded"


def _large_rows():
    """Repeated synthetic rows, enough to exceed a whole-MiB legacy cap."""
    return [source_row() for _ in range(5_000)]


def test_preparation_uses_the_resolved_effective_bound_per_version(tmp_path):
    """Preparation enforces the resolved bound: frozen for V2, live for V1/NULL."""
    from mkobi.models.ingestion_batch import (
        AcceptedExecutionPolicy,
        execution_policy_of,
    )

    rows = _large_rows()

    def large_inputs(name):
        admission, claim, staging = batch_input(tmp_path / name, [rows])
        compressed = (
            staging.resolve(admission.members[0].original_reference).stat().st_size
        )
        assert compressed > 1024**2
        return admission, claim, staging

    managed = ManagedBatchSettings(
        max_member_compressed_bytes=4 * 1024**2,
        max_total_compressed_bytes=8 * 1024**2,
    )

    # Direction A: admitted under a 1 MiB legacy cap, then the cap is raised.
    # The frozen effective value stays 1 MiB, so preparation refuses the member.
    frozen_cap = _effective(managed, 1 * 1024**2)
    assert frozen_cap.max_member_compressed_bytes == 1 * 1024**2
    raised = execution_policy_of(
        frozen_cap.model_dump(mode="json"), managed, 100 * 1024**2
    )
    admission, claim, staging = large_inputs("raised")
    with pytest.raises(AppException) as refused:
        prepare_batch(
            admission.model_copy(update={"policy": raised}),
            claim,
            staging,
            ManagedBatchSettings(),
        )
    assert refused.value.code is ErrorCode.FILE_TOO_LARGE
    assert refused.value.detail == "Managed compressed byte budget exceeded"

    # Direction B: admitted under the managed 4 MiB bound, then the cap drops.
    # The frozen effective value stays 4 MiB, so preparation admits the member.
    frozen_managed = _effective(managed, 100 * 1024**2)
    assert frozen_managed.max_member_compressed_bytes == 4 * 1024**2
    lowered = execution_policy_of(
        frozen_managed.model_dump(mode="json"), managed, 1 * 1024**2
    )
    admission, claim, staging = large_inputs("lowered")
    result = prepare_batch(
        admission.model_copy(update={"policy": lowered}),
        claim,
        staging,
        ManagedBatchSettings(),
    )
    assert result.members[0].preparation.expanded_bytes > 0

    # Version 1 keeps the live legacy minimum.
    version_one = AcceptedExecutionPolicy(
        version=1, **frozen_managed.model_dump(exclude={"version"})
    )
    resolved_v1 = execution_policy_of(
        version_one.model_dump(mode="json"), managed, 1 * 1024**2
    )
    assert resolved_v1.max_member_compressed_bytes == 1 * 1024**2
    admission, claim, staging = large_inputs("version-one")
    with pytest.raises(AppException) as refused_v1:
        prepare_batch(
            admission.model_copy(update={"policy": resolved_v1}),
            claim,
            staging,
            ManagedBatchSettings(),
        )
    assert refused_v1.value.detail == "Managed compressed byte budget exceeded"

    # A NULL row keeps tracking the live managed and legacy bounds.
    resolved_null = execution_policy_of(None, managed, 1 * 1024**2)
    assert resolved_null.max_member_compressed_bytes == 1 * 1024**2
    admission, claim, staging = large_inputs("null")
    with pytest.raises(AppException) as refused_null:
        prepare_batch(
            admission.model_copy(update={"policy": resolved_null}),
            claim,
            staging,
            ManagedBatchSettings(),
        )
    assert refused_null.value.detail == "Managed compressed byte budget exceeded"
    allowed_null = execution_policy_of(None, managed, 100 * 1024**2)
    assert allowed_null.max_member_compressed_bytes == 4 * 1024**2
    admission, claim, staging = large_inputs("null-wide")
    result = prepare_batch(
        admission.model_copy(update={"policy": allowed_null}),
        claim,
        staging,
        ManagedBatchSettings(),
    )
    assert result.members[0].preparation.expanded_bytes > 0


def test_rebuilt_admission_carries_the_admitted_budget_through_a_restart(tmp_path):
    """A fresh worker pass rebuilds the snapshot, not the changed live settings."""
    from mkobi.db.models.ingestion_batch import IngestionBatch, IngestionBatchMember
    from mkobi.models.ingestion_batch import execution_policy_of
    from mkobi.workers.ingestion_batch_worker import rebuild_admission

    rows = [source_row()]
    admission, claim, staging = batch_input(tmp_path, [rows], compressed=True)
    batch = IngestionBatch(
        id=admission.id,
        context=admission.context.model_dump(mode="json"),
        expected_members=1,
        accepted_execution_policy=admission.policy.model_dump(mode="json"),
    )
    members = [
        IngestionBatchMember(
            id=member.id,
            batch_id=admission.id,
            ordinal=member.ordinal,
            filename=member.filename,
            original_reference=member.original_reference,
        )
        for member in admission.members
    ]
    live = ManagedBatchSettings(
        chunk_rows=1,
        max_member_compressed_bytes=1,
        max_total_compressed_bytes=1,
        max_member_expanded_bytes=1,
        max_total_expanded_bytes=1,
        max_intermediate_bytes=1,
        max_aggregate_rows=1,
    )
    # A wide live legacy cap keeps this version 1 payload at its stored bound; the
    # version 2 freeze ignoring a moved cap is proven in the preparation suite.
    policy = execution_policy_of(batch.accepted_execution_policy, live, 1024**3)
    rebuilt = rebuild_admission(batch, admission.context, members, policy)

    result = prepare_batch(rebuilt, claim, staging, live)

    assert rebuilt.policy == admission.policy
    assert result.counts.source_rows == 1
    assert result.counts.aggregate_rows == 11


def test_live_chunk_rows_are_capped_by_the_admitted_row_budget(tmp_path):
    """The admitted row budget caps live reader tuning and refuses its own overrun.

    The live chunk size is ``min(chunk_rows, max_aggregate_rows)``; the same
    admitted ceiling is then compared with the merged rows this batch publishes
    (eleven stored graphs), so a batch publishing more than the ceiling refuses.
    """
    from mkobi.models.ingestion_batch import effective_chunk_rows

    policy = execution_policy_snapshot(
        ManagedBatchSettings(chunk_rows=10, max_aggregate_rows=10)
    )
    assert effective_chunk_rows(policy, 2_000) == 10
    inputs = batch_input(tmp_path, [[source_row()]])
    with pytest.raises(AppException) as raised:
        prepare_batch(
            inputs[0].model_copy(update={"policy": policy}),
            inputs[1],
            inputs[2],
            ManagedBatchSettings(chunk_rows=2_000),
        )
    assert raised.value.code is ErrorCode.FILE_TOO_LARGE
    assert raised.value.detail == "Managed aggregate row budget exceeded"


def test_expanded_limit_exact_bound_succeeds_and_one_byte_over_is_typed(tmp_path):
    """The effective allowance is inclusive; one byte over is a reviewed refusal."""
    rows = [source_row()]
    expanded = len(input_bytes(rows))
    settings = ManagedBatchSettings(
        max_member_expanded_bytes=expanded,
        max_total_expanded_bytes=expanded,
    )
    result = prepare_batch(
        *frozen(batch_input(tmp_path / "exact", [rows], compressed=True), settings),
        settings,
    )
    assert result.members[0].preparation.expanded_bytes == expanded

    over = batch_input(tmp_path / "over", [rows], compressed=True)
    over_settings = ManagedBatchSettings(
        max_member_expanded_bytes=expanded - 1,
        max_total_expanded_bytes=expanded - 1,
    )
    with pytest.raises(ManagedExpandedLimitError) as raised:
        prepare_batch(*frozen(over, over_settings), over_settings)
    assert raised.value.code is ErrorCode.FILE_TOO_LARGE
    assert raised.value.limit_bytes == expanded - 1
    assert raised.value.detail == (
        "Expanded input exceeds the effective configured limit of "
        f"{expanded - 1} bytes. Check the managed per-file and batch-total "
        "expanded limits."
    )
    assert isinstance(raised.value.__cause__, AppException)


def test_second_member_reports_the_remaining_batch_allowance(tmp_path):
    """The published number is min(member allowance, remaining batch total).

    Negative control for the configured member maximum: the second member sees
    only the smaller remaining batch allowance, so substituting
    ``max_member_expanded_bytes`` would name the wrong number.
    """
    rows = [source_row(), source_row()]
    expanded = len(input_bytes([rows[0]]))
    settings = ManagedBatchSettings(
        max_member_expanded_bytes=expanded,
        max_total_expanded_bytes=expanded * 2 - 1,
    )
    with pytest.raises(ManagedExpandedLimitError) as raised:
        prepare_batch(
            *frozen(
                batch_input(tmp_path, [[rows[0]], [rows[1]]], compressed=True),
                settings,
            ),
            settings,
        )
    assert raised.value.limit_bytes == expanded - 1
    assert raised.value.limit_bytes < settings.max_member_expanded_bytes
    assert f"limit of {expanded - 1} bytes" in raised.value.detail


def test_exhausted_batch_total_keeps_the_untyped_generic_error(tmp_path):
    """Documented scope: ``remaining <= 0`` is refused before the loader exists."""
    rows = [source_row(), source_row()]
    expanded = len(input_bytes([rows[0]]))
    settings = ManagedBatchSettings(
        max_member_expanded_bytes=expanded,
        max_total_expanded_bytes=expanded,
    )
    with pytest.raises(AppException) as raised:
        prepare_batch(
            *frozen(
                batch_input(tmp_path, [[rows[0]], [rows[1]]], compressed=True),
                settings,
            ),
            settings,
        )
    assert not isinstance(raised.value, ManagedExpandedLimitError)
    assert raised.value.code is ErrorCode.FILE_TOO_LARGE
    assert raised.value.detail == "Managed expanded byte budget exceeded"


@pytest.mark.parametrize("value", [0, -1])
def test_managed_expanded_limit_error_rejects_non_positive(value):
    with pytest.raises(ValueError):
        ManagedExpandedLimitError(value)


def test_write_failure_closes_partial_and_preserves_other_execution(
    tmp_path, monkeypatch
):
    inputs = batch_input(tmp_path, [[source_row()]])
    staging = inputs[2]
    sentinel = staging.generation_reference(2, uuid4(), "sentinel.parquet")
    staging.create_parent(sentinel).write_bytes(b"protected")

    def broken_write(frame, stream, **kwargs):
        stream.write(b"partial")
        raise OSError("Synthetic disk failure")

    monkeypatch.setattr(pl.DataFrame, "write_parquet", broken_write)
    with pytest.raises(OSError, match="Synthetic disk failure"):
        prepare_batch(*inputs, ManagedBatchSettings())
    assert staging.resolve(sentinel).read_bytes() == b"protected"
    assert not list(staging.root.rglob("*.partial"))
    assert staging.resolve(inputs[0].members[0].original_reference).exists()


def test_byte_accounting_includes_partial_attempts_without_refund():
    policy = execution_policy_snapshot(ManagedBatchSettings(max_intermediate_bytes=10))
    budget = package_batch._Budget(policy, 2_000, None)
    stream = io.BytesIO()
    writer = package_batch._BoundedWriter(stream, budget)
    writer.write(b"123456")
    stream.seek(0)
    stream.truncate(0)
    with pytest.raises(AppException) as raised:
        writer.write(b"12345")
    assert raised.value.code == ErrorCode.FILE_TOO_LARGE
    assert budget.bytes == 6 and stream.getvalue() == b""


def test_identity_mismatch_missing_original_and_cancellation(tmp_path):
    admission, claim, staging = batch_input(tmp_path, [[source_row()]])
    with pytest.raises(AppException):
        prepare_batch(
            admission,
            claim.model_copy(update={"batch_id": uuid4()}),
            staging,
            ManagedBatchSettings(),
        )
    with pytest.raises(AppException):
        prepare_batch(
            admission, claim, BatchStaging(tmp_path, uuid4()), ManagedBatchSettings()
        )

    def cancelled():
        raise RuntimeError("Cancelled by caller")

    with pytest.raises(RuntimeError, match="Cancelled by caller"):
        prepare_batch(
            admission, claim, staging, ManagedBatchSettings(), check_cancelled=cancelled
        )
    staging.resolve(admission.members[0].original_reference).unlink()
    with pytest.raises(FileNotFoundError):
        prepare_batch(admission, claim, staging, ManagedBatchSettings())


def test_intermediate_bytes_include_subtotals_and_global_merge(tmp_path):
    original = batch_input(
        tmp_path / "measure", [[source_row()], [source_row(RtgPerSum="150")]]
    )
    measured = prepare_batch(*original, ManagedBatchSettings(chunk_rows=1))
    expected = sum(part.bytes for graph in measured.graphs for part in graph.parts)
    expected += sum(
        part.bytes
        for member in measured.members
        for graph in member.graphs
        for part in graph.parts
    )
    assert expected == measured.intermediate_bytes
    assert expected == sum(
        p.stat().st_size for p in original[2].root.rglob("*.parquet")
    )
    limited = batch_input(
        tmp_path / "limited", [[source_row()], [source_row(RtgPerSum="150")]]
    )
    limited_settings = ManagedBatchSettings(
        chunk_rows=1, max_intermediate_bytes=expected - 1
    )
    with pytest.raises(AppException) as raised:
        prepare_batch(*frozen(limited, limited_settings), limited_settings)
    assert raised.value.code == ErrorCode.FILE_TOO_LARGE
    assert (
        sum(p.stat().st_size for p in limited[2].root.rglob("*.parquet"))
        <= expected - 1
    )
    assert not list(limited[2].root.rglob("*.partial"))


def test_nonfinite_group_sum_refused(tmp_path):
    inputs = batch_input(
        tmp_path, [[source_row(RtgPerSum="1e308"), source_row(RtgPerSum="1e308")]]
    )
    with pytest.raises(AppException) as raised:
        prepare_batch(*inputs, ManagedBatchSettings())
    assert raised.value.code == ErrorCode.VALIDATION_ERROR


def test_narrow_parquet_writer_panic_is_typed(tmp_path, monkeypatch):
    from polars.exceptions import PanicException

    inputs = batch_input(tmp_path, [[source_row()]])

    def panicking_write(*args, **kwargs):
        raise PanicException("Synthetic writer panic")

    monkeypatch.setattr(pl.DataFrame, "write_parquet", panicking_write)
    with pytest.raises(AppException) as raised:
        prepare_batch(*inputs, ManagedBatchSettings())
    assert raised.value.code == ErrorCode.INVALID_FILE_TYPE
    assert not list(inputs[2].root.rglob("*.partial"))


def test_pairing_resolution_is_cached_per_distinct_measure_tuple():
    """Two calls with one tuple plus a different tuple resolve twice, not thrice."""
    from mkobi.dashboard_packages import declarations

    declarations._resolve_duration_pairs.cache_clear()
    metrics = load_dashboard_package("theiss").metrics
    shared = (
        "RtgPerSum",
        "StandRtgPerSum",
        "SalesRtgPerSum",
        "StandSalesRtgPerSum",
    )
    other = ("RtgPerSum",)
    pairs = declarations.duration_pairs(metrics, shared)
    assert ("RtgPerSum", "StandRtgPerSum") in pairs
    assert declarations.duration_pairs(metrics, shared) == pairs
    assert declarations.duration_pairs(metrics, other) == ()
    info = declarations._resolve_duration_pairs.cache_info()
    assert (info.hits, info.misses) == (1, 2)


def test_preparation_resolves_each_distinct_chart_measure_tuple_once(
    tmp_path, monkeypatch
):
    """A two-member batch resolves the frozen definition once per distinct tuple."""
    inputs = batch_input(tmp_path, [[source_row()], [source_row(RtgPerSum="150")]])
    distinct = {
        tuple(chart.measure_ids) for chart in inputs[0].context.binding.snapshot.charts
    }
    resolutions = []
    original = package_batch.duration_pairs

    def counting_pairs(metrics, measures):
        resolutions.append(measures)
        return original(metrics, measures)

    monkeypatch.setattr(package_batch, "duration_pairs", counting_pairs)
    prepare_batch(*inputs, ManagedBatchSettings(chunk_rows=1))
    assert len(resolutions) == len(distinct)
    assert set(resolutions) == distinct


def _demo_definition() -> DashboardPackageDefinition:
    """A minimal non-Theiss package with no duration families or Theiss keys."""
    documents = {
        "manifest": {
            "key": "demo_fixture",
            "schema_version": 1,
            "version": "1.0.0",
            "title": "Demo Fixture",
            "processor": "demo_fixture_v1",
            "processor_version": 2,
            "required_capabilities": ["measure_selection"],
            "files": {
                "processing": "processing.json",
                "metrics": "metrics.json",
                "charts": "charts.json",
                "filters": "filters.json",
                "layout": "layout.json",
            },
        },
        "processing": {
            "delimiter": ",",
            "encoding": "utf-8",
            "decimal_separator": ".",
            "date_format": "%Y-%m-%d",
            "fields": [
                {"source": "Date", "field": "date", "parser": "date"},
                {"source": "Brand", "field": "brand", "parser": "text"},
                {"source": "Views", "field": "views", "parser": "decimal"},
            ],
            "derived_fields": [],
            "base_grain": ["date", "brand"],
        },
        "metrics": {
            "default": "views",
            "measures": [
                {
                    "id": "views",
                    "label": "Views",
                    "field": "views",
                    "family": "ordinary",
                    "standardized": False,
                    "reduction": "sum",
                }
            ],
        },
        "charts": [
            {
                "id": "views-by-brand",
                "code": "G01",
                "title": "Views by brand",
                "kind": "grouped_bar",
                "orientation": "v",
                "period": "calendar_year",
                "dimensions": ["date", "brand"],
                "measure_ids": ["views"],
                "denominator": "none",
                "segment_labels": "absolute",
            }
        ],
        "filters": [],
        "layout": {
            "top_filter_ids": [],
            "sections": [
                {
                    "id": "main",
                    "chart_ids": ["views-by-brand"],
                    "filter_ids": [],
                }
            ],
            "stack_on_narrow_screens": True,
        },
    }
    return DashboardPackageDefinition.model_validate_json(json.dumps(documents))


def _demo_preprocessor(source: pl.LazyFrame) -> pl.LazyFrame:
    return source.select(
        pl.col("Date").cast(pl.String).str.strptime(pl.Date, "%Y-%m-%d").alias("date"),
        pl.col("Brand").cast(pl.String).str.strip_chars().alias("brand"),
        pl
        .col("Views")
        .cast(pl.String)
        .str.strip_chars()
        .cast(pl.Float64)
        .alias("views"),
    )


def _demo_admission(tmp_path):
    definition = _demo_definition()
    manifest = definition.manifest
    full, data = definition_fingerprints(definition)
    binding = DashboardPackageBinding(
        package_key=manifest.key,
        schema_version=manifest.schema_version,
        version=manifest.version,
        processor_key=manifest.processor,
        processor_version=manifest.processor_version,
        snapshot=definition,
        fingerprint=full,
        data_contract_fingerprint=data,
        definition_revision=1,
        runtime_ids=DashboardPackageRuntimeIds(
            graphs={chart.stored_graph_key: uuid4() for chart in definition.charts}
        ),
    )
    admission = BatchAdmission(
        id=uuid4(),
        context=FrozenBatchContext(
            dashboard_id=uuid4(), uploader_id=uuid4(), binding=binding, reset_epoch=0
        ),
        members=(
            BatchMemberDeclaration(
                id=uuid4(),
                ordinal=0,
                filename="demo.csv",
                extension=FileExtensionEnum.CSV,
            ),
        ),
        policy=execution_policy_snapshot(ManagedBatchSettings()),
    )
    claim = ExecutionClaim(batch_id=admission.id, generation=1, token=uuid4())
    staging = BatchStaging(tmp_path, admission.id)
    staging.create_parent(admission.members[0].original_reference).write_bytes(
        b"Date,Brand,Views\n2024-01-03,Alpha,10\n2024-01-04,Beta,20\n"
    )
    return admission, claim, staging


def test_preparation_of_a_non_theiss_definition_without_pairs_succeeds(
    tmp_path, monkeypatch
):
    """The shared preparation path carries no Theiss or duration assumptions."""
    from mkobi.dashboard_packages import registry

    monkeypatch.setattr(
        registry,
        "_PROCESSORS",
        dict(registry._PROCESSORS)
        | {
            (
                "demo_fixture_v1",
                PackageProcessorVersion.BLANK_NUMERIC_IS_NULL,
            ): _demo_preprocessor
        },
    )
    monkeypatch.setattr(
        registry,
        "_PROCESSOR_KEYS",
        frozenset(registry._PROCESSOR_KEYS) | {"demo_fixture_v1"},
    )
    admission, claim, staging = _demo_admission(tmp_path)
    result = prepare_batch(admission, claim, staging, ManagedBatchSettings())
    assert len(result.graphs) == 1
    graph = result.graphs[0]
    assert graph.measure_pairs == ()
    chunks = list(iter_prepared_graph_chunks(result, staging, 10))
    assert len(chunks) == 1
    by_date = {record.dims["date"]: record for record in chunks[0].records}
    assert set(by_date) == {"2024-01-03", "2024-01-04"}
    for record in by_date.values():
        coverage = record.metrics["__mkobi_coverage"]
        assert coverage["pairs"] == {}
        assert coverage["measures"]["views"] == {"observed": 1}
    assert by_date["2024-01-03"].metrics["views"] == 10.0
    assert by_date["2024-01-04"].metrics["views"] == 20.0


def _csv_plan_kind(frame: pl.LazyFrame) -> str | None:
    """Classify one Polars execution: CSV data decode, metadata length, other.

    The gzip archive preflight is not a Polars execution, so it never reaches
    here. A plan over an in-memory frame or Parquet carries no ``Csv`` node and
    is excluded. Of the two CSV shapes, Polars renders the metadata-only
    ``select(len)`` as a ``FAST COUNT (Csv)`` root, while a plan that must read
    column values renders ``Csv SCAN``. The schema alone cannot tell them apart:
    the filtered canonical count also projects a single ``count`` column, so the
    plan node itself is the discriminator.
    """
    plan = frame.explain()
    if "Csv" not in plan:
        return None
    return "length" if "FAST COUNT (Csv)" in plan else "decode"


@pytest.fixture
def csv_executions(monkeypatch):
    """Count source-CSV plan executions by kind across ``prepare_batch``."""
    counts = {"decode": 0, "length": 0}
    original_collect = pl.LazyFrame.collect
    original_batches = pl.LazyFrame.collect_batches

    def record(frame: pl.LazyFrame) -> None:
        kind = _csv_plan_kind(frame)
        if kind is not None:
            counts[kind] += 1

    def counting_collect(self, *args, **kwargs):
        record(self)
        return original_collect(self, *args, **kwargs)

    def counting_batches(self, *args, **kwargs):
        record(self)
        return original_batches(self, *args, **kwargs)

    monkeypatch.setattr(pl.LazyFrame, "collect", counting_collect)
    monkeypatch.setattr(pl.LazyFrame, "collect_batches", counting_batches)
    return counts


def test_each_member_source_csv_plan_is_decoded_once(tmp_path, csv_executions):
    """Two members decode their source exactly once each, plus one length plan."""
    inputs = batch_input(tmp_path, [[source_row()], [source_row(RtgPerSum="150")]])
    snapshots = []
    result = prepare_batch(
        *inputs,
        ManagedBatchSettings(chunk_rows=1),
        on_member_prepared=lambda member: snapshots.append(dict(csv_executions)),
    )
    assert len(snapshots) == 2
    assert snapshots[0] == {"decode": 1, "length": 1}
    assert snapshots[1] == {"decode": 2, "length": 2}
    assert csv_executions == {"decode": 2, "length": 2}
    assert result.counts.source_rows == 2


def _canonical_execution_kind(frame: pl.LazyFrame) -> str | None:
    """Classify one execution as the canonical transform, the reader, or other.

    The processor's ``map_batches`` barriers render as ``OPAQUE_PYTHON`` in the
    rendered plan; a plan rooted at the raw CSV scan still carries a ``Csv``
    node. The canonical transformation is therefore the only ``OPAQUE_PYTHON``
    plan that is not a CSV scan, and it is counted once per execution whether
    that execution is the materialisation itself or (pre-change) a graph
    reduction replaying the lazy plan over the raw frame.
    """
    plan = frame.explain()
    if "Csv" in plan:
        return None
    return "canonical" if "OPAQUE_PYTHON" in plan else None


@pytest.fixture
def canonical_executions(monkeypatch):
    """Count canonical-transformation executions across ``prepare_batch``."""
    counts = {"canonical": 0}
    original_collect = pl.LazyFrame.collect
    original_batches = pl.LazyFrame.collect_batches

    def record(frame: pl.LazyFrame) -> None:
        if _canonical_execution_kind(frame) == "canonical":
            counts["canonical"] += 1

    def counting_collect(self, *args, **kwargs):
        record(self)
        return original_collect(self, *args, **kwargs)

    def counting_batches(self, *args, **kwargs):
        record(self)
        return original_batches(self, *args, **kwargs)

    monkeypatch.setattr(pl.LazyFrame, "collect", counting_collect)
    monkeypatch.setattr(pl.LazyFrame, "collect_batches", counting_batches)
    return counts


def test_canonical_transformation_executes_once_per_member(
    tmp_path, canonical_executions
):
    """Each member runs the canonical transform once and reuses the one frame.

    The packaged binding collapses to eight stored graphs, so the pre-change
    shape executed the transformation nine times per member (one eligible count
    plus eight graph reductions; measured per member by the probe this test
    carries). The counter proves the change by execution, not by reading: the
    canonical plan runs exactly once per member and the eligible count is the
    materialised frame's height, while all eight stored graphs still reduce that
    single frame.
    """
    inputs = batch_input(
        tmp_path, [[source_row()], [source_row(RtgPerSum="150")]], collapsed=True
    )
    snapshots: list[dict[str, int]] = []
    result = prepare_batch(
        *inputs,
        ManagedBatchSettings(chunk_rows=1),
        on_member_prepared=lambda member: snapshots.append(dict(canonical_executions)),
    )
    # One canonical execution per member, regardless of how many graphs follow.
    assert len(result.members[0].graphs) == 8
    assert snapshots == [{"canonical": 1}, {"canonical": 2}]
    assert canonical_executions == {"canonical": 2}
    # The single materialisation is the eligible count: one row per member.
    assert result.counts.eligible_rows == 2
    assert [member.preparation.counts.eligible_rows for member in result.members] == [
        1,
        1,
    ]


def test_header_only_member_prepares_an_empty_batch(tmp_path):
    """A member with a header and no data records prepares cleanly and empty."""
    inputs = batch_input(tmp_path, [[]])
    result = prepare_batch(*inputs, ManagedBatchSettings())
    assert result.counts.source_rows == 0
    assert result.counts.eligible_rows == 0
    assert result.counts.excluded_rows == 0
    assert result.counts.aggregate_rows == 0
    assert len(result.graphs) == 11
    assert all(not graph.parts for graph in result.graphs)
    assert len(result.members) == 1
    assert len(result.members[0].graphs) == 11
    assert all(not graph.parts for graph in result.members[0].graphs)
    assert result.members[0].preparation.blank_numeric_cells is None
    assert result.incoming_dates == ()
    assert list(iter_prepared_graph_chunks(result, inputs[2], 1)) == []


_FRAME_TYPES = (pl.DataFrame, pl.LazyFrame, pl.Series, pl.Expr)


def _reachable_objects(value: object) -> Iterator[object]:
    """Yield ``value`` and every object reachable through containers and models."""
    seen: set[int] = set()
    pending: list[object] = [value]
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        yield current
        if isinstance(current, _FRAME_TYPES):
            continue
        if isinstance(
            current, (str, bytes, int, float, complex, bool, type(None), date)
        ):
            continue
        if isinstance(current, dict):
            pending.extend(current.values())
        elif isinstance(current, (tuple, list, set, frozenset)):
            pending.extend(current)
        elif isinstance(current, BaseModel):
            pending.extend(
                getattr(current, name) for name in type(current).model_fields
            )
            pending.extend(vars(current).values())
        elif dataclasses.is_dataclass(current) and not isinstance(current, type):
            pending.extend(
                getattr(current, field.name) for field in dataclasses.fields(current)
            )
        elif hasattr(current, "__dict__"):
            pending.extend(vars(current).values())


def _assert_metadata_only(value: object) -> None:
    """No frame, lazy plan, series or expression may be reachable from ``value``."""
    leaked = [
        type(item).__name__
        for item in _reachable_objects(value)
        if isinstance(item, _FRAME_TYPES)
    ]
    assert leaked == [], f"prepared metadata reached frames: {leaked}"


def test_prepared_results_expose_metadata_only(tmp_path):
    """Per-member and batch results carry references and counts, never frames.

    Peak process memory is task 187's gate; this asserts the structural property
    that makes it possible: the per-member scope returns metadata only, so no
    materialized frame, lazy canonical plan, series or expression belongs to the
    object graph of either a ``PreparedMember`` or the ``PreparedBatch``.
    """
    inputs = batch_input(tmp_path, [[source_row()], [source_row(RtgPerSum="150")]])
    members = []
    result = prepare_batch(
        *inputs,
        ManagedBatchSettings(chunk_rows=1),
        on_member_prepared=members.append,
    )
    assert len(members) == 2
    for member in members:
        _assert_metadata_only(member)
    _assert_metadata_only(result)


def _caller_names() -> list[str]:
    """The names of the active Python frames, innermost first."""
    names: list[str] = []
    frame = inspect.currentframe()
    try:
        while frame is not None:
            names.append(frame.f_code.co_name)
            frame = frame.f_back
    finally:
        del frame
    return names


def test_cancellation_is_raised_inside_the_member_parse(tmp_path, csv_executions):
    """The mid-parse check fires after the first batch, not after the loop.

    A check placed once after the collect loop would also carry ``_materialize``
    on its stack, so this records the batches the member's reader actually yielded
    at each cancellation: the member-boundary call sees none, and the raise must
    happen after exactly one yielded batch, with one decode and no length plan.
    """
    inputs = batch_input(
        tmp_path,
        [[source_row(), source_row(RtgPerSum="150"), source_row(RtgPerSum="250")]],
    )
    batches = {"yielded": 0}
    original = package_batch.CSVLoader.__dict__["checked_batches"]

    def counting_batches(source, chunk_rows):
        for frame in original.__func__(source, chunk_rows):
            batches["yielded"] += 1
            yield frame

    package_batch.CSVLoader.checked_batches = staticmethod(counting_batches)
    observed: list[tuple[list[str], dict[str, int], int]] = []

    def cancelled():
        stack = _caller_names()
        observed.append((stack, dict(csv_executions), batches["yielded"]))
        if "_materialize" in stack:
            raise RuntimeError("Cancelled inside the member parse")

    try:
        with pytest.raises(RuntimeError, match="Cancelled inside the member parse"):
            prepare_batch(
                *inputs,
                ManagedBatchSettings(chunk_rows=1),
                check_cancelled=cancelled,
            )
    finally:
        package_batch.CSVLoader.checked_batches = original
    assert len(observed) == 2
    boundary_stack, _boundary_counts, boundary_batches = observed[0]
    parse_stack, parse_counts, parse_batches = observed[1]
    assert "_materialize" not in boundary_stack
    assert "_materialize" in parse_stack
    assert parse_counts == {"decode": 1, "length": 0}
    assert boundary_batches == 0
    assert parse_batches == 1
    assert not list(inputs[2].root.rglob("*.parquet"))


def test_preparation_reads_more_members_than_the_current_deployment_limit(tmp_path):
    """An accepted inventory above the current count still prepares.

    The admission is the persisted inventory the worker rebuilds; preparation
    must not re-apply the live deployment count, or lowering ``max_members``
    after acceptance would strand a batch that was already admitted.
    """
    inputs = batch_input(tmp_path, [[] for _ in range(65)])
    result = prepare_batch(*inputs, ManagedBatchSettings(max_members=16))
    assert len(result.members) == 65
    assert result.counts.source_rows == 0


@pytest.fixture
async def worker_case(package_env, tmp_path, monkeypatch):
    """A DB-backed managed batch wired to the real worker settlement path."""
    from sqlalchemy import delete

    from mkobi.config import get_config
    from mkobi.db.models.ingestion_batch import IngestionBatch
    from mkobi.services.ingestion_batch_service import IngestionBatchService
    from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard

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
                delete(IngestionBatch).where(
                    IngestionBatch.context["dashboard_id"].astext
                    == str(activated.dashboard_id)
                )
            )
            await db.commit()


@pytest.mark.parametrize("corruption", ["truncated", "gap"])
async def test_corrupt_stored_inventory_fails_without_publication(
    worker_case, corruption
):
    """A corrupt stored inventory settles ``FAILED`` and publishes nothing.

    The rebuild refuses the row set as an owned processing failure, so the job
    never reaches preparation or publication and the terminal state is the
    worker's existing ``FAILED`` settlement -- no raw ``ValidationError`` escapes
    and no aggregate row is written.
    """
    from sqlalchemy import delete, update

    from mkobi.db.models.ingestion_batch import IngestionBatchMember
    from mkobi.models.enums import IngestionBatchStatus as State
    from tests.dashboard_packages import test_batch_publication as publication

    maker, _, _, _ = worker_case
    batch = await publication.admit(
        worker_case, [[source_row()], [source_row(RtgPerSum="150")]]
    )
    assert batch.status == State.QUEUED
    before = await publication.snapshot(worker_case)
    async with maker() as db:
        if corruption == "truncated":
            await db.execute(
                delete(IngestionBatchMember).where(
                    IngestionBatchMember.batch_id == batch.id,
                    IngestionBatchMember.ordinal == 1,
                )
            )
        else:
            await db.execute(
                update(IngestionBatchMember)
                .where(
                    IngestionBatchMember.batch_id == batch.id,
                    IngestionBatchMember.ordinal == 1,
                )
                .values(ordinal=5)
            )
        await db.commit()

    result = await publication.run(worker_case, batch)

    assert result.status == State.FAILED
    assert result.result is None
    assert await publication.snapshot(worker_case) == before
