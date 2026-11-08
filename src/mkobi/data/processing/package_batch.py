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
from mkobi.data.loaders.loader import CSVLoader
from mkobi.models.data import LoaderConfig
from mkobi.models.enums import ErrorCode
from mkobi.models.ingestion_batch import (
    BatchAdmission,
    BatchCounts,
    BatchPreparation,
    ExecutionClaim,
    PreparedAggregateRecord,
    PreparedBatch,
    PreparedGraph,
    PreparedGraphChunk,
    PreparedGraphPart,
    PreparedMember,
)
from mkobi.utils.batch_staging import BatchStaging
from mkobi.utils.exceptions import AppException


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


def _group(
    source: pl.LazyFrame, dimensions: tuple[str, ...], measures: tuple[str, ...]
) -> pl.LazyFrame:
    return source.group_by(list(dimensions)).agg([
        pl.col(name).sum().alias(name) for name in measures
    ])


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
                        pl.col(name).is_finite() for name in graph.measure_ids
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
        source_rows = _count(source, settings.chunk_rows)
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
                            metrics = {
                                name: float(row[name]) for name in graph.measure_ids
                            }
                            records.append(
                                PreparedAggregateRecord(dims=dims, metrics=metrics)
                            )
                        if records:
                            yield PreparedGraphChunk(
                                graph_id=graph.graph_id, records=tuple(records)
                            )
            finally:
                iterator.close()
