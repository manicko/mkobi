"""Checked bounded preparation of frozen managed-dashboard daily bases.

This synchronous module owns no database session, queue, publication or lease.
Only grouped scalar/chunk outputs leave Polars' lazy execution boundary.
"""

import functools
from collections.abc import Callable, Generator, Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any, BinaryIO, cast
from uuid import UUID, uuid4

import polars as pl
from polars.exceptions import PanicException as _PolarsPanicException

from mkobi.config import ManagedBatchSettings
from mkobi.dashboard_packages.models import (
    DashboardPackageDefinition,
    PackageProcessingDefinition,
)
from mkobi.dashboard_packages.registry import Preprocessor, get_preprocessor
from mkobi.dashboard_packages.theiss.numeric_input import (
    numeric_fields,
    resolve_source_columns,
)
from mkobi.dashboard_packages.theiss.preprocessing import metrics_definition
from mkobi.data.loaders.loader import CSVLoader
from mkobi.models.data import LoaderConfig
from mkobi.models.enums import ErrorCode
from mkobi.models.ingestion_batch import (
    BLANK_COLUMNS_MAX,
    BLANK_SAMPLES_MAX,
    COVERAGE_KEY,
    AcceptedExecutionPolicy,
    AggregateCoverage,
    BatchAdmission,
    BatchCounts,
    BatchMemberDeclaration,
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
    effective_chunk_rows,
)
from mkobi.utils import staging_capacity
from mkobi.utils.batch_staging import BatchStaging
from mkobi.utils.exceptions import AppException, ManagedExpandedLimitError

# The eligible-fact count of a merged key, summed across the members that fed it.
_FACTS_COLUMN = "__mkobi_eligible_facts"

# The per-row fact contribution the reduction sums into `_FACTS_COLUMN`.
_CONTRIBUTION_FACTS = "__mkobi_contribution_facts"

# The per-record evidence of the blank pass: each declared numeric field's
# blank flag, the record's one-based ordinal and the header labels it blanked.
# Only the member being prepared reads them; no stored part carries them.
_BLANK_ORDINAL_PREFIX = "__mkobi_record_ordinal"
_BLANK_CELLS_COLUMN = "__mkobi_blank_cells"
_BLANK_LABELS_COLUMN = "__mkobi_blank_labels"

# Python's ``str.strip()`` whitespace class — exactly ``str.isspace()`` — which
# the shipped ``is_blank_numeric`` strips. Polars' default ``strip_chars()``
# follows the Unicode ``White_Space`` property, which omits the four separators
# U+001C-U+001F that Python counts as whitespace, so the set is named explicitly
# here and the equivalence test derives the same set from ``str.isspace()``.
_BLANK_WHITESPACE = (
    "\t\n\x0b\x0c\r\x1c\x1d\x1e\x1f \x85\xa0\u1680"
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000"
)


class _Budget:
    """Cumulative emitted rows/bytes; deletion never refunds this execution.

    The row and byte ceilings come from the batch's admitted workload snapshot,
    never from the live settings, so a deployment change cannot alter an accepted
    batch. ``chunk_rows`` stays live tuning, already capped by the admitted row
    budget.

    Two row counters are kept and exactly one of them is a ceiling:

    * ``published_rows`` is charged for the merged parts the batch publishes and
      is the only counter compared with ``policy.max_aggregate_rows``.
    * ``intermediate_rows`` is the intermediate work volume — member parts plus
      merged parts — reported as evidence and never compared with any ceiling.

    ``max_intermediate_bytes`` remains the sole bound on the artefacts those
    passes write; it is charged before every parquet write.
    """

    def __init__(
        self,
        policy: AcceptedExecutionPolicy,
        chunk_rows: int,
        check_cancelled: Callable[[], None] | None,
    ) -> None:
        self.policy = policy
        self.chunk_rows = chunk_rows
        self.check_cancelled = check_cancelled
        self.published_rows = 0
        self.intermediate_rows = 0
        self.bytes = 0
        self.failure: AppException | None = None

    def check(self) -> None:
        if self.check_cancelled is not None:
            self.check_cancelled()

    def charge_intermediate_rows(self, count: int) -> None:
        """Account a member's part rows as intermediate work only."""
        self.check()
        self.intermediate_rows += count

    def charge_published_rows(self, count: int) -> None:
        """Account the merged rows this batch publishes against its ceiling."""
        self.check()
        if self.published_rows + count > self.policy.max_aggregate_rows:
            raise AppException(
                code=ErrorCode.FILE_TOO_LARGE,
                detail="Managed aggregate row budget exceeded",
            )
        self.published_rows += count
        # A merged part is intermediate work too, so the reported volume still
        # covers both passes without being compared with the row ceiling.
        self.intermediate_rows += count

    def charge_bytes(self, count: int) -> None:
        if self.bytes + count > self.policy.max_intermediate_bytes:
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


def _materialize(source: pl.LazyFrame, budget: _Budget) -> pl.DataFrame:
    """Read one member's CSV rows exactly once into a single materialized frame.

    ``checked_scan`` already validated the archive and the expanded size, and
    ``checked_batches`` stays the only execution door, so this is the member's
    one full decode. Cancellation is observed between the yielded batches — the
    only cancellation point inside a member's parse — through the existing
    ``_Budget.check`` seam. A header-only member yields no batches; its empty
    frame is built from the checked reader schema so the later projection sees
    the columns a zero-row read would have produced.
    """
    frames: list[pl.DataFrame] = []
    iterator = CSVLoader.checked_batches(source, budget.chunk_rows)
    try:
        for frame in iterator:
            budget.check()
            frames.append(frame)
    finally:
        iterator.close()
    if not frames:
        return pl.DataFrame(schema=source.collect_schema())
    return pl.concat(frames, rechunk=False)


def _source_columns(
    source: pl.DataFrame | pl.LazyFrame, processing: PackageProcessingDefinition
) -> dict[str, str]:
    """Map each declared numeric canonical field to its raw column, exactly.

    This delegates to the one resolution the v2 processor also uses, so the
    diagnostics can never diagnose a header the processor would refuse. A declared
    header the reader spells in another case therefore stays unresolved: looking it
    up fails the read exactly as the processor's required-header barrier does, which
    is the honest outcome, not a silently guessed column.

    Both frame kinds are accepted because both expose ``collect_schema``: the
    preparation path passes its materialized frame and diagnostics callers may
    pass a lazy plan.
    """
    numeric = set(numeric_fields(processing))
    resolved = resolve_source_columns(processing, source.collect_schema().names())
    return {field: raw for field, raw in resolved.items() if field in numeric}


def _blank_flag(raw: str, separator: str, field: str) -> pl.Expr:
    """One declared numeric column's blank flag, per record of this reader.

    The predicate is one vectorised expression over the materialised frame, not
    a Python call per cell. A token is blank exactly when it is null, empty, or
    whitespace-only under ``str.strip()`` — the same class ``is_blank_numeric``
    strips. A column the reader typed as all-null is cast to text first so every
    cell reads as null and keeps ``fill_null``'s "no token is blank" outcome,
    matching the shipped predicate's ``skip_nulls=False`` treatment. The
    separator is carried for signature parity with ``is_blank_numeric``; it never
    changes whether a token is blank.
    """
    del separator
    return (
        pl
        .col(raw)
        .cast(pl.String)
        .str.strip_chars(_BLANK_WHITESPACE)
        .eq(pl.lit(""))
        .fill_null(pl.lit(True))
        .alias(field)
    )


def _blank_evidence(
    source: pl.DataFrame, processing: PackageProcessingDefinition
) -> pl.DataFrame:
    """Every declared numeric field's blank flag, one row per data record.

    The projection keeps only what the evidence needs, so a numeric cell value
    never leaves the reader. A record is identified by its one-based position in
    reader order, header excluded, so a record quoted over several physical
    lines is still one record. Every declared flag is projected together in one
    pass over the materialized records instead of one pass per field.
    """
    columns = _source_columns(source, processing)
    separator = processing.decimal_separator
    evidence = source.select([
        _blank_flag(raw, separator, field) for field, raw in columns.items()
    ])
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
    labels = {
        item.field: item.source
        for item in processing.fields
        if item.field in numeric_fields(processing)
    }
    per_record = evidence.with_columns(
        pl
        .concat_list([
            pl.when(pl.col(field)).then(pl.lit(label))
            for field, label in labels.items()
        ])
        .list.drop_nulls()
        .alias(_BLANK_LABELS_COLUMN)
    ).with_columns(
        pl
        .col(_BLANK_LABELS_COLUMN)
        .list.len()
        .cast(pl.Int64)
        .alias(_BLANK_CELLS_COLUMN)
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
        labelled
        .group_by("header")
        .len(name="count")
        .sort(["count", "header"], descending=[True, False])
        .rows()
    )
    samples = (
        per_record
        .filter(pl.col(_BLANK_CELLS_COLUMN) > 0)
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


@functools.cache
def _pairing(measures: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    """The declared raw/standard duration families a chart's measures form.

    A family pairs its two supplied sums so a ratio over them is read only from
    facts that observed both. A chart that binds neither member of a family
    declares no pair.

    The result is cached because the packaged Theiss ``metrics.json`` this reads
    is an immutable package resource for the lifetime of the process; it is the
    packaged definition, deliberately not the batch's frozen ``binding.snapshot``.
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


# Invariant of the global reduction
# --------------------------------
# 1. A stored measure equals the sum over the facts that observed it.
# 2. It is null exactly when no fact observed it.
# 3. An explicit ``0.0`` is an observation, so it is never conflated with (2).
# 4. The result depends only on the facts, never on how they were partitioned
#    into members or parts.
#
# The encoding that makes (1)-(4) hold together, and why the obvious one fails:
# Polars ``sum`` over floats is **never** null — an all-null column sums to
# ``0.0`` — so the merged value can neither be ``sum`` alone (it would turn "no
# observation" into an observed zero) nor be gated on a re-derived value. Two
# independent quantities are therefore carried through every reduction:
#
#   ``__mkobi_sum_<m>``      the observation sum, null only when nothing observed
#   ``__mkobi_observed_<m>`` how many facts observed ``m`` (``0`` is a real count)
#
# and the value is ``observed > 0 ? sum : null``. ``observed`` is summed from the
# per-row contributions, so a split cannot change it, and ``0.0`` keeps a positive
# count and survives as an observed zero. Counters are summed as floats so that a
# key stating no coverage stays null instead of collapsing to an integer ``0``.
#
# A legacy row (written before coverage existed) carries no counters. Its present
# measure is an observed value, so it contributes the value once and states no
# coverage: its counts stay null, which means "not stated" and never ``0``. A
# merged key therefore keeps every legacy value and reports only the coverage that
# was actually recorded.


def _as_contributions(
    source: pl.LazyFrame,
    measures: tuple[str, ...],
    pairs: tuple[tuple[str, str], ...],
) -> pl.LazyFrame:
    """State every row as one fact contribution to the reduction.

    Three row shapes reach the reduction, and each is normalised to the same
    quantities: ``fact`` (source facts this row stands for), ``observed`` and
    ``sum`` per measure, and ``joint``/``joint raw``/``joint standard`` per pair.

    * A loose source fact (a member's row): one fact, and a measure is observed
      when its cell is not null.
    * A covered row written by the member reduction: the counters it carries,
      which already stand for the facts behind it.
    * A legacy row, which predates coverage: its measures are observed values
      (the legacy contract stored no nulls) and it states **no coverage**, so its
      fact and observation counts are null. A null count is not ``0``: zero means
      "measured and observed nothing".

    Stating the contributions per row is what makes the module invariant hold: a
    merged measure is the sum of the rows' ``sum`` column and is null exactly when
    every row is null for it. An observed ``0.0`` is a contribution, so it counts
    and survives a merge; nothing is re-derived from a value.
    """
    names = set(source.collect_schema().names())
    covered_columns = all(_sum_column(name) in names for name in measures)
    if covered_columns:
        # A row is legacy when it states no carried sum at all. Covering a whole
        # part, or one row beside covered rows, is the same rule.
        legacy: pl.Expr = (
            pl.col(_FACTS_COLUMN).is_null() if _FACTS_COLUMN in names else pl.lit(True)
        )
    else:
        # A bare frame of loose facts states its own coverage.
        legacy = pl.lit(False)
    present = pl.when(legacy).then(None).otherwise(pl.lit(1.0, dtype=pl.Float64))
    if _FACTS_COLUMN in names:
        facts = (
            pl.when(legacy).then(None).otherwise(pl.col(_FACTS_COLUMN).cast(pl.Float64))
        )
    else:
        facts = present
    stated: list[pl.Expr] = [facts.alias(_CONTRIBUTION_FACTS)]
    for name in measures:
        # A legacy row states its measure only as the plain value the pre-coverage
        # contract stored, so that value becomes its observation sum. A covered
        # row uses the carried sum it wrote; the two are combined per row.
        if covered_columns:
            carried = pl.col(_sum_column(name)).cast(pl.Float64)
            values = (
                pl.when(legacy).then(pl.col(name).cast(pl.Float64)).otherwise(carried)
            )
        else:
            values = pl.col(name).cast(pl.Float64)
        if _count_column(name) in names:
            counts = (
                pl
                .when(legacy)
                .then(None)
                .otherwise(pl.col(_count_column(name)).cast(pl.Float64))
            )
        else:
            counts = present * pl.col(name).is_not_null().cast(pl.Float64)
        stated += [
            counts.alias(_count_column(name)),
            values.alias(_sum_column(name)),
        ]
    for raw, standard in pairs:
        joint, raw_sum, standard_sum = _pair_columns(raw, standard)
        if joint in names:
            stated += [
                pl
                .when(legacy)
                .then(None)
                .otherwise(pl.col(joint).cast(pl.Float64))
                .alias(joint),
                pl.col(raw_sum).cast(pl.Float64).alias(raw_sum),
                pl.col(standard_sum).cast(pl.Float64).alias(standard_sum),
            ]
            continue
        observed = pl.col(raw).is_not_null() & pl.col(standard).is_not_null()
        stated += [
            (present * observed.cast(pl.Float64)).alias(joint),
            pl.when(observed).then(pl.col(raw)).otherwise(None).alias(raw_sum),
            pl
            .when(observed)
            .then(pl.col(standard))
            .otherwise(None)
            .alias(standard_sum),
        ]
    return source.with_columns(stated)


def _group(
    source: pl.LazyFrame,
    dimensions: tuple[str, ...],
    measures: tuple[str, ...],
) -> pl.LazyFrame:
    """Aggregate every dimension key into the observation sums of the contract.

    A member's facts and the merge of the members' parts run through this one
    reduction, so the aggregate cannot depend on how the facts were partitioned.
    The value of a measure is the sum of the per-row ``sum`` contributions (see
    the invariant above), never a value re-derived from a count.
    """
    pairs = _pairing(measures)
    source = _as_contributions(source, measures, pairs)
    contributions: list[pl.Expr] = [
        pl.col(_CONTRIBUTION_FACTS).sum().alias(_FACTS_COLUMN)
    ]
    contributions += [
        pl.col(_count_column(name)).sum().alias(_count_column(name))
        for name in measures
    ]
    contributions += [
        pl.col(_sum_column(name)).sum().alias(_sum_column(name)) for name in measures
    ]
    for raw, standard in pairs:
        joint, raw_sum, standard_sum = _pair_columns(raw, standard)
        contributions += [
            pl.col(joint).sum().alias(joint),
            pl.col(raw_sum).sum().alias(raw_sum),
            pl.col(standard_sum).sum().alias(standard_sum),
        ]
    aggregated = source.group_by(list(dimensions)).agg(contributions)
    # The value is the observation sum, and it is null exactly when no row
    # observed the measure. The count is the *observation* count of the same
    # contributions, so ``0.0`` from an unobserved measure (a Polars float sum is
    # never null) cannot be mistaken for an observed zero: an observed zero has a
    # positive count and keeps its real ``0.0``.
    return aggregated.with_columns([
        pl
        .when(pl.col(_count_column(name)) > 0)
        .then(pl.col(_sum_column(name)))
        .otherwise(None)
        .cast(pl.Float64)
        .alias(name)
        for name in measures
    ])


def _write_parts(
    source: pl.LazyFrame,
    graph: PreparedGraph,
    claim: ExecutionClaim,
    staging: BatchStaging,
    budget: _Budget,
    *,
    published: bool = False,
) -> PreparedGraph:
    """Write one graph's parts, accounting each frame's rows as it is emitted.

    The member pass (``published=False``) charges only the intermediate work
    volume; the merge pass (``published=True``) additionally charges the merged
    rows the batch publishes against the admitted aggregate row ceiling.

    The member's observed dates are not collected here: the preparation path
    reads them once from the materialised canonical frame, so this writer sees
    only the reduction it was handed.
    """
    parts: list[PreparedGraphPart] = []
    iterator = CSVLoader.checked_batches(source, budget.chunk_rows)
    try:
        for output in iterator:
            for frame in output.iter_slices(budget.chunk_rows):
                if frame.is_empty():
                    continue
                if published:
                    budget.charge_published_rows(frame.height)
                else:
                    budget.charge_intermediate_rows(frame.height)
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
                    if staging_capacity.is_storage_exhausted(exc):
                        # The shared staging volume filled while this part was
                        # written: answer the same retryable capacity code the
                        # upload paths publish instead of a generic fault.
                        raise staging_capacity.storage_unavailable_error(
                            "the staging volume is out of space"
                        ) from exc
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
    finally:
        iterator.close()
    return cast(PreparedGraph, graph.model_copy(update={"parts": tuple(parts)}))


def merge_parts(
    parts: Sequence[Path | str],
    dimensions: tuple[str, ...],
    measures: tuple[str, ...],
) -> pl.LazyFrame:
    """Merge every member's parts of one chart by the global reduction.

    The merge is :func:`_group` over the concatenated parts, so a member and the
    final key are reduced by one rule and the result cannot depend on how the
    facts were partitioned into members. Parts are read diagonally because a
    legacy part lacks the counter columns a covered part writes; its absence is
    then completed explicitly by the reduction rather than guessed by Polars.

    A part is addressed by its staging path, which the caller resolves; both the
    resolved ``Path`` and a plain string are accepted because the reader does.

    The parts do not all share a schema: a legacy part holds only the dimensions
    and the measures, while a covered part also writes its counters. Reading them
    diagonally with a fixed first schema would make the result depend on which
    part happened to be scanned first — a legacy part read first would reject
    every covered part's counters. The union schema is therefore computed from
    every part and passed explicitly, so the merge is order independent.
    """
    paths = [str(part) for part in parts]
    union = _union_schema(paths)
    return _group(
        pl.scan_parquet(paths, schema=union, missing_columns="insert"),
        dimensions,
        measures,
    )


def _union_schema(paths: Sequence[str]) -> dict[str, pl.DataType] | None:
    """The union of every part's columns, so a scan never depends on file order."""
    schema: dict[str, pl.DataType] = {}
    for path in paths:
        for name, dtype in pl.read_parquet_schema(path).items():
            schema.setdefault(name, dtype)
    return schema


def _prepare_member(
    declaration: BatchMemberDeclaration,
    path: Path,
    loader: CSVLoader,
    *,
    processing: PackageProcessingDefinition,
    processor: Preprocessor,
    templates: tuple[PreparedGraph, ...],
    claim: ExecutionClaim,
    staging: BatchStaging,
    budget: _Budget,
    incoming_dates: set[date],
) -> PreparedMember:
    """Prepare one member inside a scope that releases its frames on return.

    The raw reader records, their blank evidence and the materialised canonical
    frame are locals of this function. The canonical transformation is executed
    exactly once (``_materialize`` over the processor's plan, through the checked
    boundary, consuming every batch), and every stored graph reduces that one
    frame; the frames are released before the reductions, so the live set during
    the graph loop is the canonical frame plus one reduction's intermediates.
    The returned ``PreparedMember`` carries only artifact references and counts,
    so no frame or lazy reference to this member stays reachable once the next
    member starts scanning.
    """
    try:
        source, expanded = loader.checked_scan(
            path,
            separator=processing.delimiter,
            encoding=processing.encoding,
            has_header=True,
        )
    except AppException as exc:
        # ``checked_scan`` raises the size refusal with the exact effective
        # allowance already computed (min of the per-member and remaining
        # batch-total limits). Translate only that code; the original text stays
        # in the private cause/log chain.
        if exc.code is ErrorCode.FILE_TOO_LARGE:
            raise ManagedExpandedLimitError(loader.config.max_file_size) from exc
        raise
    raw = _materialize(source, budget)
    try:
        # The blank evidence reads every record of the source, so a record the
        # processor later drops still reports what its cells carried.
        evidence = _blank_evidence(raw, processing)
    except (pl.exceptions.PolarsError, ValueError) as exc:
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR, detail="Invalid managed source values"
        ) from exc
    # The metadata-only length plan is independent of the materialized parse, so
    # this compares two different executions of the same reader.
    source_rows = _count(source, budget.chunk_rows)
    if len(evidence) != source_rows:
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail="Managed source batch boundaries do not cover every record",
        )
    diagnostics = _blank_diagnostics(evidence, processing)
    try:
        canonical_plan = processor(raw.lazy())
    except (pl.exceptions.PolarsError, ValueError) as exc:
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR, detail="Invalid managed source schema"
        ) from exc
    # One execution of the canonical transformation per member, through the same
    # bounded door as every other read. ``_materialize`` consumes every checked
    # batch and concatenates them -- never a single ``next(...)`` chunk -- so the
    # whole member is transformed once, the ``map_batches`` barriers keep mapping
    # their refusal to ``VALIDATION_ERROR``, and the eligible count is the
    # materialised frame's height rather than a second pass over the plan.
    canonical = _materialize(canonical_plan, budget)
    eligible_rows = canonical.height
    if "date" not in canonical.columns:
        # Every stored graph declares ``date``, so the canonical frame always
        # carries it. A package whose graph omitted it is a definition-contract
        # failure that validation must refuse; classify it here instead of
        # letting the writer raise a bare ``KeyError``.
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail="Canonical frame lacks the declared date dimension",
        )
    # The member's observed dates are collected once from the canonical frame,
    # not once per stored graph from each part frame. Because every graph
    # declares ``date``, this is the same union the per-part collection produced.
    incoming_dates.update(canonical["date"].unique().to_list())
    # Release the raw source and its evidence before the reductions so the peak
    # the member carries is the canonical frame plus one reduction, not all three
    # frames at once.
    del raw, evidence
    before_rows, before_bytes = budget.intermediate_rows, budget.bytes
    graphs = tuple(
        _write_parts(
            _group(canonical.lazy(), graph.dimensions, graph.measure_ids),
            graph,
            claim,
            staging,
            budget,
        )
        for graph in templates
    )
    counts = BatchCounts(
        source_rows=source_rows,
        eligible_rows=eligible_rows,
        excluded_rows=source_rows - eligible_rows,
        aggregate_rows=budget.intermediate_rows - before_rows,
    )
    return PreparedMember(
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


def _graph_templates(
    definition: DashboardPackageDefinition,
    graph_ids: Mapping[str, UUID],
) -> tuple[PreparedGraph, ...]:
    """One prepared template per distinct stored graph, in declaration order.

    The definition contract already refuses a share whose data identity (graph
    type, dimensions, measures, orientation) disagrees, so every chart resolving
    to one stored graph renders identical keys. Preparing one template per stored
    graph therefore produces each key once instead of once per chart; the
    per-chart id the template carries is the first declaring chart and is used
    only to join a member's parts back to the same template.
    """
    templates: list[PreparedGraph] = []
    seen: set[str] = set()
    for chart in definition.charts:
        key = chart.stored_graph_key
        if key in seen:
            continue
        seen.add(key)
        templates.append(
            PreparedGraph(
                chart_id=chart.id,
                graph_id=graph_ids[key],
                dimensions=tuple(chart.dimensions),
                measure_ids=tuple(chart.measure_ids),
                parts=(),
            )
        )
    return tuple(templates)


def prepare_batch(
    admission: BatchAdmission,
    claim: ExecutionClaim,
    staging: BatchStaging,
    settings: ManagedBatchSettings,
    *,
    on_member_prepared: Callable[[PreparedMember], None] | None = None,
    check_cancelled: Callable[[], None] | None = None,
) -> PreparedBatch:
    """Prepare every required member, then globally reduce exact graph/dims keys.

    ``settings`` supplies live tuning only: the reader chunk size, itself capped by
    the admitted aggregate row budget. Every workload ceiling comes from the
    admission's resolved policy, whose per-member compressed bound is already
    effective for its version: a version 2 snapshot is authoritative and a version
    1 or NULL row already took the live legacy minimum in the shared resolver. No
    live upload cap is read here.
    """
    if claim.batch_id != admission.id or staging.root != staging.base / str(
        admission.id
    ):
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail="Managed preparation ownership mismatch",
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
    if set(binding.runtime_ids.graphs) != {
        chart.stored_graph_key for chart in definition.charts
    }:
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail="Frozen graph identities are incomplete",
        )
    templates = _graph_templates(definition, binding.runtime_ids.graphs)
    policy = admission.policy
    member_compressed_limit = policy.max_member_compressed_bytes
    budget = _Budget(
        policy, effective_chunk_rows(policy, settings.chunk_rows), check_cancelled
    )
    members: list[PreparedMember] = []
    compressed_total = expanded_total = source_total = eligible_total = 0
    incoming_dates: set[date] = set()
    for declaration in admission.members:
        budget.check()
        path = staging.resolve(declaration.original_reference)
        compressed = path.stat().st_size
        compressed_total += compressed
        if (
            compressed > member_compressed_limit
            or compressed_total > policy.max_total_compressed_bytes
        ):
            raise AppException(
                code=ErrorCode.FILE_TOO_LARGE,
                detail="Managed compressed byte budget exceeded",
            )
        remaining = policy.max_total_expanded_bytes - expanded_total
        if remaining <= 0:
            raise AppException(
                code=ErrorCode.FILE_TOO_LARGE,
                detail="Managed expanded byte budget exceeded",
            )
        loader = CSVLoader(
            LoaderConfig(
                max_file_size=min(policy.max_member_expanded_bytes, remaining),
                required_columns=[
                    field.source
                    for field in definition.processing.fields
                    if field.required
                ],
            )
        )
        member = _prepare_member(
            declaration,
            path,
            loader,
            processing=definition.processing,
            processor=processor,
            templates=templates,
            claim=claim,
            staging=staging,
            budget=budget,
            incoming_dates=incoming_dates,
        )
        expanded_total += member.preparation.expanded_bytes
        members.append(member)
        source_total += member.preparation.counts.source_rows
        eligible_total += member.preparation.counts.eligible_rows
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
                merge_parts(inputs, template.dimensions, template.measure_ids),
                template,
                claim,
                staging,
                budget,
                published=True,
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
        intermediate_rows=budget.intermediate_rows,
        intermediate_bytes=budget.bytes,
    )


def _stated_count(value: float | None) -> int | None:
    """Render a summed counter as an integer count, or null when none is stated.

    The reduction sums counters as floats so an all-null key stays null instead
    of collapsing to a Polars integer zero. A counter that is null therefore
    means "this key states no coverage", which is not the observed count ``0``.
    """
    return None if value is None else int(value)


def _stored_coverage(row: dict[str, Any], measures: tuple[str, ...]) -> dict[str, Any]:
    """Project one aggregated row's carried counts into the reserved object.

    The object is validated by :class:`AggregateCoverage` at the record
    boundary, so a reader receives exactly the contract: counts per measure and,
    per declared pair, its joint count and its jointly observed sums. A key fed
    only by rows that predate coverage keeps every count null rather than
    claiming a zero.
    """
    pairs: dict[str, PairObservation] = {}
    for raw, standard in _pairing(measures):
        joint, raw_sum, standard_sum = _pair_columns(raw, standard)
        # A pair sum is only stated where the pair was jointly observed: a float
        # sum of all-null parts is 0.0, so the joint count alone decides, and a
        # missing joint count withholds the sums rather than asserting a zero.
        observed = _stated_count(row[joint])
        pairs[_pair_key(raw, standard)] = PairObservation(
            joint_observed=observed,
            raw_sum=row[raw_sum] if observed else None,
            standard_sum=row[standard_sum] if observed else None,
        )
    coverage: dict[str, Any] = AggregateCoverage(
        eligible_facts=_stated_count(row[_FACTS_COLUMN]),
        measures={
            name: MeasureObservation(observed=_stated_count(row[_count_column(name)]))
            for name in measures
        },
        pairs=pairs,
    ).model_dump(mode="json")
    return coverage


def aggregate_record(
    row: dict[str, Any],
    dimensions: tuple[str, ...],
    measures: tuple[str, ...],
) -> PreparedAggregateRecord:
    """The stored record of one globally merged row.

    One rule builds every record: each declared measure is the value the merge
    produced — a real ``float`` or ``null`` — and the reserved coverage key holds
    the counts of the same row. Dimensions are rendered JSON-safe here, once.
    """
    dims: dict[str, Any] = {
        name: row[name].isoformat() if isinstance(row[name], date) else row[name]
        for name in dimensions
    }
    metrics: dict[str, float | None | dict[str, Any]] = {
        name: row[name] for name in measures
    }
    metrics[COVERAGE_KEY] = _stored_coverage(row, measures)
    return PreparedAggregateRecord(dims=dims, metrics=metrics)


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
                            records.append(
                                aggregate_record(
                                    row, graph.dimensions, graph.measure_ids
                                )
                            )
                        if records:
                            yield PreparedGraphChunk(
                                graph_id=graph.graph_id, records=tuple(records)
                            )
            finally:
                iterator.close()
