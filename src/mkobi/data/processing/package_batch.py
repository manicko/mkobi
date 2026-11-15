"""Checked bounded preparation of frozen managed-dashboard daily bases.

This synchronous module owns no database session, queue, publication or lease.
Only grouped scalar/chunk outputs leave Polars' lazy execution boundary.
"""

from collections.abc import Callable, Generator
from datetime import date
from typing import Any, BinaryIO, cast
from uuid import uuid4

import polars as pl
from polars.exceptions import PanicException as _PolarsPanicException

from mkobi.config import ManagedBatchSettings
from mkobi.dashboard_packages.registry import get_preprocessor
from mkobi.dashboard_packages.theiss.numeric_input import (
    is_blank_numeric,
    numeric_fields,
)
from mkobi.dashboard_packages.theiss.preprocessing import metrics_definition
from mkobi.dashboard_packages.models import PackageProcessingDefinition
from mkobi.data.loaders.loader import CSVLoader
from mkobi.models.data import LoaderConfig
from mkobi.models.enums import ErrorCode
from mkobi.models.ingestion_batch import (
    BLANK_COLUMNS_MAX,
    BLANK_SAMPLES_MAX,
    COVERAGE_KEY,
    AggregateCoverage,
    BatchAdmission,
    BatchCounts,
    BatchPreparation,
    BlankNumericCellColumn,
    BlankNumericCellDiagnostics,
    BlankNumericCellSample,
    ExecutionClaim,
    MeasureObservation,
    PairObservation,
    PreparedAggregateRecord,
    PreparedBatch,
    PreparedGraph,
    PreparedGraphChunk,
    PreparedGraphPart,
    PreparedMember,
    bounded_header,
)
from mkobi.utils.batch_staging import BatchStaging
from mkobi.utils.exceptions import AppException

# The eligible-fact count of a merged key, summed across the members that fed it.
_FACTS_COLUMN = "__mkobi_eligible_facts"

# The per-record evidence of the blank pass: each declared numeric field's
# blank flag, the record's one-based ordinal and the header labels it blanked.
# Only the member being prepared reads them; no stored part carries them.
_BLANK_FLAG_COLUMN = "__mkobi_blank_flag"
_BLANK_ORDINAL_PREFIX = "__mkobi_record_ordinal"
_BLANK_CELLS_COLUMN = "__mkobi_blank_cells"
_BLANK_LABELS_COLUMN = "__mkobi_blank_labels"


class _Budget:
    """Cumulative emitted rows/bytes; deletion never refunds this execution."""

    def __init__(
        self, settings: ManagedBatchSettings, check_cancelled: Callable[[], None] | None
    ) -> None:
        self.settings = settings
        self.check_cancelled = check_cancelled
        self.rows = 0
        self.bytes = 0
        self.failure: AppException | None = None

    def check(self) -> None:
        if self.check_cancelled is not None:
            self.check_cancelled()

    def charge_rows(self, count: int) -> None:
        self.check()
        if self.rows + count > self.settings.max_aggregate_rows:
            raise AppException(
                code=ErrorCode.FILE_TOO_LARGE,
                detail="Managed aggregate row budget exceeded",
            )
        self.rows += count

    def charge_bytes(self, count: int) -> None:
        if self.bytes + count > self.settings.max_intermediate_bytes:
            self.failure = AppException(
                code=ErrorCode.FILE_TOO_LARGE,
                detail="Managed intermediate byte budget exceeded",
            )
            raise self.failure
        # Reserve before the write, including a failed or partially successful write.
        self.bytes += count


class _BoundedWriter:
    """Polars writes directly to this unbuffered byte-accounted file object."""

    def __init__(self, stream: BinaryIO, budget: _Budget) -> None:
        self.stream = stream
        self.budget = budget

    def write(self, data: bytes) -> int:
        self.budget.charge_bytes(len(data))
        return self.stream.write(data)

    def flush(self) -> None:
        self.stream.flush()

    def tell(self) -> int:
        return self.stream.tell()

    def writable(self) -> bool:
        return True


def _count(source: pl.LazyFrame, chunk_rows: int) -> int:
    iterator = CSVLoader.checked_batches(
        source.select(pl.len().alias("count")), chunk_rows
    )
    try:
        return sum(int(frame.item()) for frame in iterator)
    finally:
        iterator.close()


def _source_columns(
    source: pl.LazyFrame, processing: PackageProcessingDefinition
) -> dict[str, str]:
    """Map each declared numeric canonical field to one raw column the reader holds.

    The processor projects a raw header to its canonical name. For the
    diagnostics, a source name the reader spells in another case or around
    padding is still the same declared header: an exact name wins, otherwise the
    single folded name that agrees is used, otherwise the declared source name
    is kept so an absent header fails the read instead of being diagnosed.
    """
    names = source.collect_schema().names()
    folded: dict[str, list[str]] = {}
    for name in names:
        folded.setdefault(name.strip().lower(), []).append(name)
    resolved: dict[str, str] = {}
    for item in processing.fields:
        if item.field in numeric_fields(processing):
            candidates = folded.get(item.source.strip().lower(), [])
            resolved[item.field] = (
                item.source
                if item.source in names or len(candidates) != 1
                else candidates[0]
            )
    return resolved


def _blank_flag(source: pl.LazyFrame, raw: str, separator: str) -> pl.DataFrame:
    """One declared numeric column's blank flag, per record of this reader.

    The shared predicate runs once per record. A null token — including the
    blank cell of a column the reader typed as all-null — reaches the predicate
    as exactly that, because ``skip_nulls`` keeps it visible as "no token".
    """
    flags: pl.DataFrame = source.select(
        pl.col(raw)
        .map_elements(
            lambda cell, separator=separator: is_blank_numeric(cell, separator),
            return_dtype=pl.Boolean,
            skip_nulls=False,
        )
        .fill_null(pl.lit(True))
        .alias(_BLANK_FLAG_COLUMN)
    ).collect(engine="streaming")
    return flags


def _blank_evidence(
    source: pl.LazyFrame, processing: PackageProcessingDefinition
) -> pl.DataFrame:
    """Every declared numeric field's blank flag, one row per data record.

    The projection keeps only what the evidence needs, so a numeric cell value
    never leaves the reader. A record is identified by its one-based position in
    reader order, header excluded, so a record quoted over several physical
    lines is still one record.
    """
    columns = _source_columns(source, processing)
    separator = processing.decimal_separator
    flags = [
        _blank_flag(source, raw, separator)[_BLANK_FLAG_COLUMN]
        for raw in columns.values()
    ]
    evidence = pl.DataFrame(
        {field: flag for field, flag in zip(columns, flags, strict=True)}
    )
    return evidence.with_row_index(_BLANK_ORDINAL_PREFIX, offset=1)


def _blank_diagnostics(
    evidence: pl.DataFrame,
    processing: PackageProcessingDefinition,
) -> BlankNumericCellDiagnostics | None:
    """Count declared numeric blanks over every parsed data record of one member.

    The pass runs on the unselected source, before the eligibility rule, so a
    record the processor drops still reports what its numeric cells carried. The
    counters are exact whatever the bounds hold; only the columns and the
    samples are cut, and ``details_truncated`` states exactly that.
    """
    labels = {item.field: item.source for item in processing.fields
              if item.field in numeric_fields(processing)}
    per_record = evidence.with_columns(
        pl.concat_list([
            pl.when(pl.col(field)).then(pl.lit(label))
            for field, label in labels.items()
        ])
        .list.drop_nulls()
        .alias(_BLANK_LABELS_COLUMN)
    ).with_columns(
        pl.col(_BLANK_LABELS_COLUMN).list.len().cast(pl.Int64).alias(_BLANK_CELLS_COLUMN)
    )
    totals = per_record.select(
        (pl.col(_BLANK_CELLS_COLUMN) > 0).sum().alias("affected_rows"),
        pl.col(_BLANK_CELLS_COLUMN).sum().alias("blank_cells"),
    ).row(0)
    affected_rows, blank_cells = int(totals[0]), int(totals[1])
    if affected_rows == 0 and blank_cells == 0:
        return None
    labelled = per_record.select(
        pl.col(_BLANK_LABELS_COLUMN).explode().alias("header")
    ).filter(pl.col("header").str.len_chars() > 0)
    per_column = (
        labelled.group_by("header")
        .len(name="count")
        .sort(["count", "header"], descending=[True, False])
        .rows()
    )
    samples = (
        per_record.filter(pl.col(_BLANK_CELLS_COLUMN) > 0)
        .sort(_BLANK_ORDINAL_PREFIX)
        .head(BLANK_SAMPLES_MAX)
        .select(_BLANK_ORDINAL_PREFIX, _BLANK_LABELS_COLUMN)
        .rows()
    )
    distinct_columns = int(labelled.select(pl.col("header").n_unique()).item())
    return BlankNumericCellDiagnostics(
        affected_rows=affected_rows,
        blank_cells=blank_cells,
        columns=tuple(
            BlankNumericCellColumn(header=bounded_header(header), count=count)
            for header, count in per_column[:BLANK_COLUMNS_MAX]
        ),
        samples=tuple(
            BlankNumericCellSample(
                record_ordinal=ordinal,
                columns=tuple(bounded_header(label) for label in record_labels),
            )
            for ordinal, record_labels in samples
        ),
        details_truncated=distinct_columns > BLANK_COLUMNS_MAX
        or affected_rows > BLANK_SAMPLES_MAX,
    )


def _count_column(name: str) -> str:
    """The observation count of one measure in a group or merged key."""
    return f"__mkobi_observed_{name}"


def _sum_column(name: str) -> str:
    """The raw sum of one measure before the unobserved lift makes it null."""
    return f"__mkobi_sum_{name}"


def _pair_columns(raw: str, standard: str) -> tuple[str, str, str]:
    """The joint count, the joint raw sum and the joint standard sum of one pair."""
    key = f"{raw}__{standard}"
    return (
        f"__mkobi_joint_{key}",
        f"__mkobi_joint_raw_{key}",
        f"__mkobi_joint_standard_{key}",
    )


def _pair_key(raw: str, standard: str) -> str:
    """The stored pair key: the raw measure then the standard one."""
    return f"{raw}__{standard}"


def _pairing(measures: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    """The declared raw/standard duration families a chart's measures form.

    A family pairs its two supplied sums so a ratio over them is read only from
    facts that observed both. A chart that binds neither member of a family
    declares no pair.
    """
    metrics = metrics_definition()
    by_id = {measure.id: measure for measure in metrics.measures}
    bound = set(measures)
    return tuple(
        (family.raw_measure, family.standard_measure)
        for family in metrics.duration_families
        if {family.raw_measure, family.standard_measure} <= bound
        and not by_id[family.raw_measure].standardized
        and by_id[family.standard_measure].standardized
    )


def _group(
    source: pl.LazyFrame, dimensions: tuple[str, ...], measures: tuple[str, ...]
) -> pl.LazyFrame:
    """Aggregate every dimension key, keeping an unobserved group distinct.

    A measure reduces to the sum of its observations **and** an observation
    count; a group with no observation carries null, never ``0.0``, because a
    supplied zero is itself an observation.

    The same function reduces a member's facts and the merge of the members'
    parts, so every part states its own contribution. A fact contributes one to
    each counter; an already-reduced row contributes the counts it carries, one
    per fact it was built from. The counters are therefore sums either way, and
    a merge never recounts the rows of a part.
    """
    pairs = _pairing(measures)
    schema = set(source.collect_schema().names())
    carried = _FACTS_COLUMN in schema and all(
        _count_column(name) in schema for name in measures
    )
    counts = {name: _count_column(name) for name in measures}
    if carried:
        contributions: list[pl.Expr] = [
            pl.col(_FACTS_COLUMN).sum().alias(_FACTS_COLUMN)
        ]
        contributions += [
            pl.col(counts[name]).sum().alias(counts[name]) for name in measures
        ]
        contributions += [
            pl.col(_sum_column(name)).sum().alias(_sum_column(name))
            for name in measures
        ]
        contributions += [
            pl.col(column).sum().alias(column)
            for raw, standard in pairs
            for column in _pair_columns(raw, standard)
        ]
    else:
        contributions = [pl.len().alias(_FACTS_COLUMN)]
        contributions += [pl.col(name).count().alias(counts[name]) for name in measures]
        contributions += [
            pl.col(name).sum().alias(_sum_column(name)) for name in measures
        ]
        for raw, standard in pairs:
            joint, raw_sum, standard_sum = _pair_columns(raw, standard)
            observed = pl.col(raw).is_not_null() & pl.col(standard).is_not_null()
            contributions += [
                observed.sum().alias(joint),
                pl.when(observed).then(pl.col(raw)).sum().alias(raw_sum),
                pl.when(observed).then(pl.col(standard)).sum().alias(standard_sum),
            ]
    aggregated = source.group_by(list(dimensions)).agg(contributions)
    # An unobserved measure and an unobserved joint sum are null, not zero. A
    # pair sum is observed only where its joint count is positive, so a merge of
    # members whose pair was never jointly observed stays unobserved.
    lifts = [
        pl.when(pl.col(counts[name]) > 0)
        .then(pl.col(_sum_column(name)))
        .otherwise(None)
        .alias(name)
        for name in measures
    ]
    for raw, standard in pairs:
        joint, raw_sum, standard_sum = _pair_columns(raw, standard)
        lifts += [
            pl.when(pl.col(joint) > 0)
            .then(pl.col(column))
            .otherwise(None)
            .alias(column)
            for column in (raw_sum, standard_sum)
        ]
    return aggregated.with_columns(lifts)


def _write_parts(
    source: pl.LazyFrame,
    graph: PreparedGraph,
    claim: ExecutionClaim,
    staging: BatchStaging,
    budget: _Budget,
    dates: set[date] | None = None,
) -> PreparedGraph:
    parts: list[PreparedGraphPart] = []
    iterator = CSVLoader.checked_batches(source, budget.settings.chunk_rows)
    try:
        for output in iterator:
            for frame in output.iter_slices(budget.settings.chunk_rows):
                if frame.is_empty():
                    continue
                budget.charge_rows(frame.height)
                if not frame.select(
                    pl.all_horizontal([
                        pl.col(name).is_null() | pl.col(name).is_finite()
                        for name in graph.measure_ids
                    ]).all()
                ).item():
                    raise AppException(
                        code=ErrorCode.VALIDATION_ERROR,
                        detail="Nonfinite managed aggregate measure",
                    )
                reference = staging.generation_reference(
                    claim.generation, claim.token, f"{uuid4()}.parquet"
                )
                partial = reference + ".partial"
                path = staging.create_parent(partial)
                before = budget.bytes
                try:
                    with path.open("xb", buffering=0) as stream:
                        frame.write_parquet(
                            _BoundedWriter(stream, budget), compression="zstd"
                        )
                    staging.publish_partial(partial, reference)
                except BaseException as exc:
                    # Limit failures can be wrapped by the Rust writer. Preserve
                    # the original classified refusal and remove only this partial.
                    staging.remove(partial)
                    if budget.failure is not None:
                        raise budget.failure from exc
                    if isinstance(exc, _PolarsPanicException):
                        raise AppException(
                            code=ErrorCode.INVALID_FILE_TYPE,
                            detail="Managed Parquet writer failed",
                        ) from exc
                    raise
                part = PreparedGraphPart(
                    reference=reference,
                    generation=claim.generation,
                    token=claim.token,
                    rows=frame.height,
                    bytes=budget.bytes - before,
                )
                parts.append(part)
                if dates is not None:
                    dates.update(frame["date"].to_list())
    finally:
        iterator.close()
    return cast(PreparedGraph, graph.model_copy(update={"parts": tuple(parts)}))


def prepare_batch(
    admission: BatchAdmission,
    claim: ExecutionClaim,
    staging: BatchStaging,
    settings: ManagedBatchSettings,
    *,
    on_member_prepared: Callable[[PreparedMember], None] | None = None,
    check_cancelled: Callable[[], None] | None = None,
) -> PreparedBatch:
    """Prepare every required member, then globally reduce exact graph/dims keys."""
    if claim.batch_id != admission.id or staging.root != staging.base / str(
        admission.id
    ):
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail="Managed preparation ownership mismatch",
        )
    if len(admission.members) > settings.max_members:
        raise AppException(
            code=ErrorCode.FILE_TOO_LARGE, detail="Managed member count exceeded"
        )
    binding = admission.context.binding
    definition = binding.snapshot
    if (
        binding.processor_key != definition.manifest.processor
        or binding.processor_version != definition.manifest.processor_version
    ):
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR, detail="Frozen processor identity mismatch"
        )
    try:
        processor = get_preprocessor(binding.processor_key, binding.processor_version)
    except ValueError as exc:
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail="Unsupported frozen processor version",
        ) from exc
    if set(binding.runtime_ids.graphs) != {chart.id for chart in definition.charts}:
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail="Frozen graph identities are incomplete",
        )
    templates = tuple(
        PreparedGraph(
            chart_id=chart.id,
            graph_id=binding.runtime_ids.graphs[chart.id],
            dimensions=tuple(chart.dimensions),
            measure_ids=tuple(chart.measure_ids),
            parts=(),
        )
        for chart in definition.charts
    )
    budget = _Budget(settings, check_cancelled)
    members: list[PreparedMember] = []
    compressed_total = expanded_total = source_total = eligible_total = 0
    incoming_dates: set[date] = set()
    for declaration in admission.members:
        budget.check()
        path = staging.resolve(declaration.original_reference)
        compressed = path.stat().st_size
        compressed_total += compressed
        if (
            compressed > settings.max_member_compressed_bytes
            or compressed_total > settings.max_total_compressed_bytes
        ):
            raise AppException(
                code=ErrorCode.FILE_TOO_LARGE,
                detail="Managed compressed byte budget exceeded",
            )
        remaining = settings.max_total_expanded_bytes - expanded_total
        if remaining <= 0:
            raise AppException(
                code=ErrorCode.FILE_TOO_LARGE,
                detail="Managed expanded byte budget exceeded",
            )
        loader = CSVLoader(
            LoaderConfig(
                max_file_size=min(settings.max_member_expanded_bytes, remaining),
                required_columns=[
                    field.source
                    for field in definition.processing.fields
                    if field.required
                ],
            )
        )
        source, expanded = loader.checked_scan(
            path,
            separator=definition.processing.delimiter,
            encoding=definition.processing.encoding,
            has_header=True,
        )
        expanded_total += expanded
        try:
            # The blank evidence reads every record of the source, so a record
            # the processor later drops still reports what its cells carried.
            evidence = _blank_evidence(source, definition.processing)
        except (pl.exceptions.PolarsError, ValueError) as exc:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR, detail="Invalid managed source values"
            ) from exc
        source_rows = _count(source, settings.chunk_rows)
        if len(evidence) != source_rows:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Managed source batch boundaries do not cover every record",
            )
        diagnostics = _blank_diagnostics(evidence, definition.processing)
        try:
            canonical = processor(source)
        except (pl.exceptions.PolarsError, ValueError) as exc:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR, detail="Invalid managed source schema"
            ) from exc
        eligible_rows = _count(canonical, settings.chunk_rows)
        before_rows, before_bytes = budget.rows, budget.bytes
        graphs = tuple(
            _write_parts(
                _group(canonical, graph.dimensions, graph.measure_ids),
                graph,
                claim,
                staging,
                budget,
                incoming_dates,
            )
            for graph in templates
        )
        counts = BatchCounts(
            source_rows=source_rows,
            eligible_rows=eligible_rows,
            excluded_rows=source_rows - eligible_rows,
            aggregate_rows=budget.rows - before_rows,
        )
        member = PreparedMember(
            member_id=declaration.id,
            graphs=graphs,
            preparation=BatchPreparation(
                references=tuple(
                    part.reference for graph in graphs for part in graph.parts
                ),
                expanded_bytes=expanded,
                intermediate_bytes=budget.bytes - before_bytes,
                counts=counts,
                blank_numeric_cells=diagnostics,
            ),
        )
        members.append(member)
        source_total += source_rows
        eligible_total += eligible_rows
        if on_member_prepared is not None:
            on_member_prepared(member)
    merged: list[PreparedGraph] = []
    final_rows = 0
    for template in templates:
        budget.check()
        inputs = [
            staging.resolve(part.reference)
            for member in members
            for graph in member.graphs
            if graph.chart_id == template.chart_id
            for part in graph.parts
        ]
        if inputs:
            graph = _write_parts(
                _group(
                    pl.scan_parquet(inputs), template.dimensions, template.measure_ids
                ),
                template,
                claim,
                staging,
                budget,
            )
        else:
            graph = template
        merged.append(graph)
        final_rows += sum(part.rows for part in graph.parts)
    return PreparedBatch(
        batch_id=admission.id,
        generation=claim.generation,
        token=claim.token,
        members=tuple(members),
        graphs=tuple(merged),
        counts=BatchCounts(
            source_rows=source_total,
            eligible_rows=eligible_total,
            excluded_rows=source_total - eligible_total,
            aggregate_rows=final_rows,
        ),
        incoming_dates=tuple(sorted(incoming_dates)),
        intermediate_rows=budget.rows,
        intermediate_bytes=budget.bytes,
    )


def _stored_coverage(
    row: dict[str, Any], measures: tuple[str, ...]
) -> dict[str, Any]:
    """Project one aggregated row's carried counts into the reserved object.

    The object is validated by :class:`AggregateCoverage` at the record
    boundary, so a reader receives exactly the contract: counts per measure and,
    per declared pair, its joint count and its jointly observed sums.
    """
    pairs: dict[str, PairObservation] = {}
    for raw, standard in _pairing(measures):
        joint, raw_sum, standard_sum = _pair_columns(raw, standard)
        pairs[_pair_key(raw, standard)] = PairObservation(
            joint_observed=row[joint],
            raw_sum=row[raw_sum],
            standard_sum=row[standard_sum],
        )
    coverage: dict[str, Any] = AggregateCoverage(
        eligible_facts=row[_FACTS_COLUMN],
        measures={
            name: MeasureObservation(observed=row[_count_column(name)])
            for name in measures
        },
        pairs=pairs,
    ).model_dump(mode="json")
    return coverage


def iter_prepared_graph_chunks(
    prepared: PreparedBatch,
    staging: BatchStaging,
    chunk_rows: int,
) -> Generator[PreparedGraphChunk, None, None]:
    """Yield bounded JSON-safe records from already globally unique merged keys.

    A real generator, so it is typed as one: the worker closes it in a
    ``finally`` block to release the streamed parquet batch, which requires the
    ``close()`` method a ``Generator`` exposes and a bare ``Iterator`` does not.
    """
    if chunk_rows <= 0 or staging.root != staging.base / str(prepared.batch_id):
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail="Invalid prepared batch chunk context",
        )
    for graph in prepared.graphs:
        for part in graph.parts:
            prefix = f"generations/{prepared.generation}/{prepared.token}/"
            if (
                part.generation != prepared.generation
                or part.token != prepared.token
                or not part.reference.startswith(prefix)
                or "/" in part.reference[len(prefix) :]
                or not part.reference[len(prefix) :].endswith(".parquet")
            ):
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail="Prepared graph artifact ownership mismatch",
                )
            source = pl.scan_parquet(staging.resolve(part.reference))
            iterator = CSVLoader.checked_batches(source, chunk_rows)
            try:
                for output in iterator:
                    for frame in output.iter_slices(chunk_rows):
                        records: list[PreparedAggregateRecord] = []
                        for row in frame.iter_rows(named=True):
                            dims: dict[str, Any] = {
                                name: row[name].isoformat()
                                if isinstance(row[name], date)
                                else row[name]
                                for name in graph.dimensions
                            }
                            metrics: dict[str, float | None | dict[str, Any]] = {
                                name: row[name] for name in graph.measure_ids
                            }
                            metrics[COVERAGE_KEY] = _stored_coverage(
                                row, graph.measure_ids
                            )
                            records.append(
                                PreparedAggregateRecord(dims=dims, metrics=metrics)
                            )
                        if records:
                            yield PreparedGraphChunk(
                                graph_id=graph.graph_id, records=tuple(records)
                            )
            finally:
                iterator.close()

