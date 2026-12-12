"""Closed public and internal contracts for durable managed ingestion."""

import hashlib
import json
import math
from collections.abc import Mapping
from datetime import date, datetime
from enum import StrEnum
from typing import Any, Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from mkobi.models.dashboard_package import (
    DashboardPackageBinding,
    DashboardPackageDataState,
)
from mkobi.models.enums import (
    ErrorCode,
    FileExtensionEnum,
    IngestionBatchStatus,
    IngestionCleanupStatus,
    IngestionDeliveryStatus,
    IngestionMemberStatus,
    OverlapLevel,
)

# The reserved metric key carrying observation counts beside the measures. Its
# ``__mkobi_`` prefix cannot equal a declared measure id (a ``LocalId`` starts
# with a letter), so a reader that addresses measures by name never matches it.
COVERAGE_KEY = "__mkobi_coverage"

# Maximum display-name length of one declared member, in Unicode code points.
# One bound serves both declarations -- the accepted inventory and the public
# create request -- and the admission JSON envelope derives its per-member
# allowance from this same published bound, so the three cannot drift apart.
BATCH_FILENAME_MAX_CHARS = 255

# The input kinds a managed batch admits. One named set serves the accepted
# inventory declaration, the public create request and the published
# capabilities, so a client cannot be offered a kind the server refuses.
MANAGED_BATCH_EXTENSIONS: tuple[FileExtensionEnum, ...] = (
    FileExtensionEnum.CSV,
    FileExtensionEnum.CSV_GZ,
)

# Floor of the per-actor managed member-transfer quota, in attempts per window.
# An internal technical bound, never a deployment setting: it is the abuse guard
# this path already had, and it must not shrink. The companion window is fixed
# protocol behaviour at the service call site, not a knob either.
MANAGED_UPLOAD_ATTEMPT_FLOOR = 100


class BatchContract(BaseModel):
    """Validated immutable operation input."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class AcceptedExecutionPolicy(BatchContract):
    """The workload budget one admission freezes for its whole lifetime.

    ``version`` states what ``max_member_compressed_bytes`` means, and it is the
    only per-version difference:

    * **version 2** -- the current admission -- stores the *effective* per-member
      compressed bound: the managed bound under the legacy ``upload.max_file_size``
      cap that was live at admission. Readers use it as stored, so a later cap
      change never narrows an accepted batch.
    * **version 1** -- rows accepted before the effective snapshot -- stores the
      managed bound alone. Readers still apply the live legacy cap as a minimum,
      the compatibility path those rows were accepted under.

    Apart from that meaning, a stored snapshot is a closed value: the inherited
    ``extra="forbid"`` / ``frozen=True`` contract refuses an unknown field instead
    of smuggling it into trusted policy. Only the admitted workload bounds are
    frozen. Deployment tuning that must keep moving -- the execution lease,
    heartbeat, database timeouts and cleanup pacing -- is deliberately absent.
    """

    version: Literal[1, 2]
    max_member_compressed_bytes: int = Field(gt=0)
    max_total_compressed_bytes: int = Field(gt=0)
    max_member_expanded_bytes: int = Field(gt=0)
    max_total_expanded_bytes: int = Field(gt=0)
    max_intermediate_bytes: int = Field(gt=0)
    max_aggregate_rows: int = Field(gt=0)
    execution_duration_seconds: int = Field(gt=0)


class WorkloadBudgetSource(Protocol):
    """The live managed bounds a snapshot freezes, as the settings expose them."""

    max_member_compressed_bytes: int
    max_total_compressed_bytes: int
    max_member_expanded_bytes: int
    max_total_expanded_bytes: int
    max_intermediate_bytes: int
    max_aggregate_rows: int
    job_timeout_seconds: int


class AcceptedExecutionPolicyError(ValueError):
    """A stored accepted workload policy is not a shape this build trusts.

    Raised instead of a raw pydantic error so ingestion paths convert it to their
    owned failure. An unknown or future version, a missing bound or an extra field
    is corrupt inventory: it is never coerced, defaulted or silently upgraded. The
    message never repeats the stored payload.
    """


def accepted_execution_policy_of(
    payload: dict[str, Any] | None,
) -> AcceptedExecutionPolicy | None:
    """Return the stored workload policy of one batch, or ``None`` when legacy.

    A NULL column predates the snapshot and stays ``None``, so the caller resolves
    it through the one explicit legacy path. Anything stored is validated strictly.
    """
    if payload is None:
        return None
    try:
        stored: AcceptedExecutionPolicy = AcceptedExecutionPolicy.model_validate(
            payload
        )
    except ValidationError as exc:
        raise AcceptedExecutionPolicyError(
            "Stored managed batch workload policy is not readable"
        ) from exc
    return stored


def _policy_from_limits(
    limits: WorkloadBudgetSource,
    *,
    version: Literal[1, 2],
    max_member_compressed_bytes: int,
) -> AcceptedExecutionPolicy:
    """One workload value from the live managed bounds and a stated member bound."""
    return AcceptedExecutionPolicy(
        version=version,
        max_member_compressed_bytes=max_member_compressed_bytes,
        max_total_compressed_bytes=limits.max_total_compressed_bytes,
        max_member_expanded_bytes=limits.max_member_expanded_bytes,
        max_total_expanded_bytes=limits.max_total_expanded_bytes,
        max_intermediate_bytes=limits.max_intermediate_bytes,
        max_aggregate_rows=limits.max_aggregate_rows,
        execution_duration_seconds=limits.job_timeout_seconds,
    )


def execution_policy_snapshot(limits: WorkloadBudgetSource) -> AcceptedExecutionPolicy:
    """The live managed bounds as a version 1 value: the legacy NULL resolution.

    A NULL row predates the snapshot and follows the live bounds exactly as it
    always did. That is the one legacy path: no historical value is fabricated and
    no row is backfilled. A new admission freezes
    :func:`effective_execution_policy_snapshot` instead.
    """
    return _policy_from_limits(
        limits,
        version=1,
        max_member_compressed_bytes=limits.max_member_compressed_bytes,
    )


def effective_execution_policy_snapshot(
    limits: WorkloadBudgetSource, live_max_file_size_bytes: int
) -> AcceptedExecutionPolicy:
    """The version 2 snapshot a new admission freezes, with its effective bound.

    The per-member compressed bound is the managed budget under the legacy upload
    cap that is live at admission -- the same ``min`` the legacy upload route
    enforces. Storing the effective value is what keeps an accepted batch usable
    when a deployment later moves that cap. The other bounds have no legacy lower
    bound and are frozen as the managed values.
    """
    return _policy_from_limits(
        limits,
        version=2,
        max_member_compressed_bytes=min(
            live_max_file_size_bytes, limits.max_member_compressed_bytes
        ),
    )


def execution_policy_of(
    payload: dict[str, Any] | None,
    limits: WorkloadBudgetSource,
    live_max_file_size_bytes: int,
) -> AcceptedExecutionPolicy:
    """The effective workload policy of one batch, resolved in this one place.

    The stored version decides the per-member compressed bound, and this is the
    only place that rule exists:

    * a version 2 payload is already effective and is returned unchanged;
    * a version 1 payload keeps ``min(live upload cap, stored managed bound)``;
    * a NULL payload resolves through the live managed bounds under the same live
      legacy minimum, the documented legacy path.

    Callers use the returned ``max_member_compressed_bytes`` directly and never
    re-apply a live cap, so a version 2 batch cannot be narrowed after acceptance.
    """
    stored = accepted_execution_policy_of(payload)
    if stored is None:
        stored = execution_policy_snapshot(limits)
    if stored.version == 2:
        return stored
    resolved: AcceptedExecutionPolicy = stored.model_copy(
        update={
            "max_member_compressed_bytes": min(
                live_max_file_size_bytes, stored.max_member_compressed_bytes
            )
        }
    )
    return resolved


def effective_chunk_rows(policy: AcceptedExecutionPolicy, live_chunk_rows: int) -> int:
    """The live reader chunk size, capped by the admitted aggregate row budget."""
    return min(live_chunk_rows, policy.max_aggregate_rows)


def managed_upload_attempt_allowance(max_members: int, expected_members: int) -> int:
    """The per-actor member-transfer budget one authorized batch may spend.

    The floor keeps the abuse guard a small batch already had, ``max_members``
    covers a batch admitted at the operator-qualified count, and the persisted
    ``expected_members`` keeps that budget when a deployment lowers
    ``max_members`` after acceptance. Their maximum is the only value that can
    never refuse a member the inventory already accepted.
    """
    return max(MANAGED_UPLOAD_ATTEMPT_FLOOR, max_members, expected_members)


class FrozenBatchContext(BatchContract):
    """Accepted definition and identities survive target deletion."""

    dashboard_id: UUID
    uploader_id: UUID
    binding: DashboardPackageBinding
    reset_epoch: int = Field(ge=0)


class BatchMemberDeclaration(BatchContract):
    """Client filenames are display text, never filesystem locators."""

    id: UUID
    ordinal: int = Field(ge=0)
    filename: str = Field(min_length=1, max_length=BATCH_FILENAME_MAX_CHARS)
    extension: FileExtensionEnum

    @model_validator(mode="after")
    def csv_only(self) -> "BatchMemberDeclaration":
        if self.extension not in MANAGED_BATCH_EXTENSIONS:
            raise ValueError("Batch inputs must be CSV or CSV.gz")
        return self

    @property
    def original_reference(self) -> str:
        """Immutable relative locator derived exclusively from server identity."""
        return f"originals/{self.id}.{self.extension.value.lstrip('.')}"


class BatchAdmission(BatchContract):
    """Fixed complete inventory and workload policy, declared before any file write.

    ``policy`` is the admitted workload snapshot: the accepted request freezes its
    bounds once, so a later deployment change cannot alter this batch. Only a
    stored legacy row has no snapshot; it resolves through
    :func:`execution_policy_of` before it becomes an admission again.
    """

    id: UUID
    context: FrozenBatchContext
    members: tuple[BatchMemberDeclaration, ...] = Field(min_length=1)
    policy: AcceptedExecutionPolicy

    @model_validator(mode="after")
    def ordered_unique_members(self) -> "BatchAdmission":
        if [m.ordinal for m in self.members] != list(range(len(self.members))):
            raise ValueError("Member ordinals must be contiguous and ordered")
        if len({m.id for m in self.members}) != len(self.members):
            raise ValueError("Member identities must be unique")
        return self


class ExecutionClaim(BatchContract):
    batch_id: UUID
    generation: int = Field(ge=1)
    token: UUID


class CleanupClaim(BatchContract):
    batch_id: UUID
    token: UUID


class BatchCounts(BatchContract):
    """Source, eligible and aggregate row counts of one member or a whole batch.

    ``aggregate_rows`` means the same thing on both carriers but names a
    different population: on a prepared member it is that member's own part
    rows, and on the prepared batch it is the stored (merged) rows the batch
    publishes. The intermediate work volume is reported separately as
    ``PreparedBatch.intermediate_rows`` and is not this count.
    """

    source_rows: int = Field(default=0, ge=0)
    eligible_rows: int = Field(default=0, ge=0)
    excluded_rows: int = Field(default=0, ge=0)
    aggregate_rows: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def source_population(self) -> "BatchCounts":
        if self.eligible_rows + self.excluded_rows != self.source_rows:
            raise ValueError("Eligible and excluded counts must equal source rows")
        return self


#: Declared numeric header labels per member, in the first observed order.
BLANK_COLUMNS_MAX = 50
#: Affected data records per member, in ascending record ordinal.
BLANK_SAMPLES_MAX = 3
#: A header label is a resource name, never a whole cell: a longer one is cut
#: with an ellipsis so the response stays bounded whatever the source declares.
BLANK_HEADER_MAX_LENGTH = 120

#: Seconds a client should keep observing a managed batch beyond the managed
#: execution allowance, covering queue wait and deadline settlement.
#:
#: ``BatchStatus.observation_window_seconds`` is the batch's admitted execution
#: duration plus this allowance, so the approved 2400-second B07 deployment
#: advertises a 2700-second client window. That window deliberately outlives the
#: broker: delivery asks RQ for the admitted duration plus 60
#: (``MANAGED_DELIVERY_GRACE_SECONDS``) = 2460, clamped to the remaining batch
#: lifetime,
#: and RQ's monitor force-kills the work horse 60 seconds after that, so the
#: effective kill under B07 is 2400 + 60 + 60 = 2520. The extra ~180 seconds are
#: intentional, not a mistake and not an instruction for the client to stop at
#: 2520: after the kill the server still has to roll the publication back and
#: record the terminal settlement, and a slow status read issued around the kill
#: keeps observing until that settlement is visible.
#:
#: It is a recommendation for the observer: it starts no server timer and
#: promises no completion. It lives here, beside the other named bounds, so the
#: policy is independent of the dashboard package, the import source and the
#: endpoint.
OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS = 300


def bounded_header(value: str) -> str:
    """One single-line, bounded header label."""
    single_line = " ".join(value.split())
    if len(single_line) <= BLANK_HEADER_MAX_LENGTH:
        return single_line
    return f"{single_line[: BLANK_HEADER_MAX_LENGTH - 1]}\u2026"


class BlankNumericCellColumn(BatchContract):
    """One declared numeric header that carried at least one blank cell."""

    header: str = Field(min_length=1, max_length=BLANK_HEADER_MAX_LENGTH)
    count: int = Field(ge=0)


class BlankNumericCellSample(BatchContract):
    """One affected data record, named by its position only, never its values."""

    record_ordinal: int = Field(ge=1)
    columns: tuple[str, ...]


class BlankNumericCellDiagnostics(BatchContract):
    """Bounded evidence of declared numeric blanks in one member's source.

    The counters are exact even when the details are cut: ``affected_rows``
    counts the data records with at least one blank declared numeric cell and
    ``blank_cells`` counts the cells. Neither is ever folded into
    :class:`BatchCounts`, so ``eligible_rows + excluded_rows == source_rows``
    states the row accounting alone.
    """

    affected_rows: int = Field(ge=0)
    blank_cells: int = Field(ge=0)
    columns: tuple[BlankNumericCellColumn, ...] = Field(max_length=BLANK_COLUMNS_MAX)
    samples: tuple[BlankNumericCellSample, ...] = Field(max_length=BLANK_SAMPLES_MAX)
    details_truncated: bool

    @model_validator(mode="after")
    def details_never_exceed_totals(self) -> "BlankNumericCellDiagnostics":
        if self.affected_rows == 0 and self.blank_cells == 0:
            if self.columns or self.samples:
                raise ValueError(
                    "Diagnostics without an affected record carry no details"
                )
        if self.affected_rows > self.blank_cells:
            raise ValueError("Blank cells cannot be fewer than affected records")
        if len(self.samples) > self.affected_rows:
            raise ValueError("Sampled records cannot exceed affected records")
        if sum(item.count for item in self.columns) > self.blank_cells:
            raise ValueError("Column counts cannot exceed the blank cell total")
        return self


class MemberPreparationCounts(BatchContract):
    """The one JSONB object a prepared member persists in its ``counts`` column."""

    counts: BatchCounts
    blank_numeric_cells: BlankNumericCellDiagnostics | None = None


def _legacy_counts(payload: dict[str, Any]) -> BatchCounts:
    """Read the pre-diagnostic payload: a bare :class:`BatchCounts` dump."""
    validated: BatchCounts = BatchCounts.model_validate(payload)
    return validated


def blank_diagnostics_of(
    payload: dict[str, Any] | None,
) -> BlankNumericCellDiagnostics | None:
    """Return the stored diagnostics of one member payload, or ``None``.

    A payload written before this contract is a bare row accounting and carries
    no diagnostics; it stays exactly readable rather than being reinterpreted.
    """
    if not payload or "counts" not in payload:
        return None
    stored = payload.get("blank_numeric_cells")
    if stored is None:
        return None
    if isinstance(stored, BlankNumericCellDiagnostics):
        return stored
    validated: BlankNumericCellDiagnostics = BlankNumericCellDiagnostics.model_validate(
        stored
    )
    return validated


def member_counts_of(payload: dict[str, Any] | None) -> BatchCounts | None:
    """Return the row accounting of one member payload, tolerating the legacy shape."""
    if not payload:
        return None
    if "counts" in payload:
        return _legacy_counts(payload["counts"])
    return _legacy_counts(payload)


class BatchPreparation(BatchContract):
    references: tuple[str, ...]
    expanded_bytes: int = Field(ge=0)
    intermediate_bytes: int = Field(ge=0)
    counts: BatchCounts
    blank_numeric_cells: BlankNumericCellDiagnostics | None = None

    def persisted_counts(self) -> MemberPreparationCounts:
        """The exact object the member's ``counts`` JSONB column stores."""
        return MemberPreparationCounts(
            counts=self.counts, blank_numeric_cells=self.blank_numeric_cells
        )


class BatchPublicationResult(BatchContract):
    counts: BatchCounts
    published_revision: int | None = Field(default=None, ge=1)
    incoming_dates: tuple[date, ...] = ()


class BatchFailure(BatchContract):
    """Only reviewed client-safe detail belongs in this value."""

    code: ErrorCode
    detail: str = Field(min_length=1, max_length=1000)


class DeliveryObservation(BatchContract):
    batch_id: UUID
    generation: int = Field(ge=1)
    job_id: str
    status: IngestionDeliveryStatus


class RecoveryObservation(BatchContract):
    """Exact observed claim prevents stale reconciliation revoking renewal."""

    batch_id: UUID
    generation: int = Field(ge=1)
    status: IngestionBatchStatus
    token: UUID | None
    lease_deadline: datetime | None


def batch_job_id(batch_id: UUID, generation: int) -> str:
    """Stable broker identity persisted before submission."""
    if generation < 1:
        raise ValueError("Delivery generation must be positive")
    return f"managed-batch-{batch_id}-{generation}"


class PreparedGraphPart(BatchContract):
    """One bounded completed file, owned by exactly one execution."""

    reference: str
    generation: int = Field(ge=1)
    token: UUID
    rows: int = Field(ge=1)
    bytes: int = Field(ge=1)


class PreparedGraph(BatchContract):
    chart_id: str
    graph_id: UUID
    dimensions: tuple[str, ...]
    measure_ids: tuple[str, ...]
    parts: tuple[PreparedGraphPart, ...]


class PreparedMember(BatchContract):
    member_id: UUID
    preparation: BatchPreparation
    graphs: tuple[PreparedGraph, ...]


class PreparedBatch(BatchContract):
    """One prepared batch: its members, merged graphs and their counters.

    ``counts.aggregate_rows`` is the stored-row count the batch publishes.
    ``intermediate_rows`` is the intermediate work volume — member parts plus
    merged parts — reported as capacity evidence and never compared with a
    ceiling; the admitted aggregate row ceiling is compared with the merged
    rows in ``counts.aggregate_rows`` alone.
    """

    batch_id: UUID
    generation: int = Field(ge=1)
    token: UUID
    members: tuple[PreparedMember, ...]
    graphs: tuple[PreparedGraph, ...]
    counts: BatchCounts
    incoming_dates: tuple[date, ...]
    intermediate_rows: int = Field(ge=0)
    intermediate_bytes: int = Field(ge=0)


class PreparedAggregateRecord(BatchContract):
    """One globally unique aggregate: its dimension values and stored metrics.

    ``metrics`` is the exact object persisted in the row's JSONB column. Every
    declared measure is a real ``float`` or a ``null``; the reserved
    ``__mkobi_coverage`` key, when present, carries the observation counts of
    the same row. A missing measure stays a JSON ``null`` rather than a zero.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    dims: dict[str, str | int | float | bool | None]
    metrics: dict[str, float | None | dict[str, Any]]


class MeasureObservation(BatchContract):
    """How many facts in one group carried an observation of a measure.

    A null count means the row does not state coverage for this measure, which
    happens when a key is fed only by rows written before coverage existed. It
    never means "zero observations": an observed count of zero is ``0``.
    """

    observed: int | None = Field(default=None, ge=0)


def enforce_pair_sum_parity(
    joint_observed: int | None,
    raw_sum: float | None,
    standard_sum: float | None,
) -> None:
    """Refuse a pair whose sums and joint count do not state the same facts.

    The single implementation of two arms of the ``__mkobi_coverage`` contract: a
    pair that was never jointly observed (a null *or zero* joint count) states no
    sums, and a jointly observed pair states both of them. ``PairObservation``'s
    validator and the dict-level store check both call this function, so the rule
    cannot fork between the model and the write boundary.

    Args:
        joint_observed: The pair's joint count, or ``None`` when unstated.
        raw_sum: The raw-duration sum over the jointly observed facts.
        standard_sum: The standard-duration sum over the same facts.

    Raises:
        ValueError: With the arm's sentence, unchanged from the model validator.
    """
    sums = (raw_sum, standard_sum)
    if not joint_observed:
        if any(value is not None for value in sums):
            raise ValueError("A pair without a joint observation has no pair sums")
        return
    if any(value is None for value in sums):
        raise ValueError("A jointly observed pair states both of its sums")


class PairObservation(BatchContract):
    """How many facts observed both measures of one raw/standard duration pair.

    A ratio over the pair is readable only where both members were observed, so
    the two sums reduce over the jointly observed facts alone. Those sums exist
    exactly when the joint count is positive, and a null sum states that the pair
    was never jointly observed instead of asserting a zero total. A null joint
    count means the row does not state pair coverage at all, and then both sums
    are withheld too.
    """

    joint_observed: int | None = Field(default=None, ge=0)
    raw_sum: float | None = Field(default=None, allow_inf_nan=False)
    standard_sum: float | None = Field(default=None, allow_inf_nan=False)

    @model_validator(mode="after")
    def sums_state_exactly_the_joint_observation(self) -> "PairObservation":
        enforce_pair_sum_parity(self.joint_observed, self.raw_sum, self.standard_sum)
        return self


def _pair_measures(key: str, measures: Mapping[str, Any]) -> tuple[str, ...]:
    """The marginal measures a stored ``<raw>__<standard>`` pair key names."""
    raw, separator, standard = key.partition("__")
    if not separator:
        return ()
    return tuple(name for name in (raw, standard) if name in measures)


def enforce_population_invariants(
    *,
    eligible_facts: int | None,
    observed: Mapping[str, int | None],
    joints: Mapping[str, int | None],
) -> None:
    """Refuse a coverage object whose counts contradict its population.

    The single implementation of two arms of the contract: no observed or joint
    count exceeds ``eligible_facts``, and no joint pair count exceeds either of
    its marginal measure counts. ``AggregateCoverage``'s validator and the
    dict-level store check both call this function over the same extracted
    counts, so the two cannot drift apart.

    Args:
        eligible_facts: The row's stated population, or ``None`` when unstated.
        observed: Each measure's observed count, by measure name.
        joints: Each pair's joint count, by pair key.

    Raises:
        ValueError: With the arm's sentence, unchanged from the model validator.
    """
    if eligible_facts is not None:
        for count in observed.values():
            if count is not None and count > eligible_facts:
                raise ValueError("Observed count exceeds eligible facts")
        for count in joints.values():
            if count is not None and count > eligible_facts:
                raise ValueError("Observed count exceeds eligible facts")
    for key, joint in joints.items():
        if joint is None:
            continue
        for measure in _pair_measures(key, observed):
            marginal = observed.get(measure)
            if marginal is not None and joint > marginal:
                raise ValueError(
                    "A joint pair count exceeds its measure observation count"
                )


class AggregateCoverage(BatchContract):
    """Observation counts carried beside the measures of one stored aggregate.

    The counts are summed across members and lifted into the reserved
    ``__mkobi_coverage`` key of the very same ``metrics`` JSONB object, so one
    stored row states both its values and how much of the source they cover.
    An explicit stored zero is an observation; an all-blank group is not.

    Every count is optional so a key fed only by pre-coverage rows can state that
    it covers an unknown number of facts. ``None`` is "not stated" and is never
    interchangeable with ``0``, which is a real, observed fact count.

    The invariants are total: a null count withholds only the comparison it would
    take part in, and every relation among the non-null counts is still enforced.
    A joint pair count never exceeds either of its marginal measure counts, since
    a fact cannot observe both measures without observing each of them.
    """

    eligible_facts: int | None = Field(default=None, ge=0)
    measures: dict[str, MeasureObservation]
    pairs: dict[str, PairObservation]

    @model_validator(mode="after")
    def counts_within_their_population(self) -> "AggregateCoverage":
        enforce_population_invariants(
            eligible_facts=self.eligible_facts,
            observed={name: item.observed for name, item in self.measures.items()},
            joints={key: pair.joint_observed for key, pair in self.pairs.items()},
        )
        return self


def coverage_of(metrics: dict[str, Any]) -> AggregateCoverage | None:
    """Return the stored coverage object of one aggregate, or ``None`` when legacy.

    A legacy row predates the reserved key and stays exactly readable: no count
    is invented and no value is reinterpreted.
    """
    stored = metrics.get(COVERAGE_KEY)
    if stored is None:
        return None
    if isinstance(stored, AggregateCoverage):
        return stored
    validated: AggregateCoverage = AggregateCoverage.model_validate(stored)
    return validated


def _measure_keys(metrics: Mapping[str, Any]) -> set[str]:
    """The declared measure names of one stored ``metrics`` document."""
    return set(metrics) - {COVERAGE_KEY}


def _stated_sum(first: int | None, second: int | None) -> int | None:
    """Sum two stated counts; an unstated side withholds the sum entirely."""
    if first is None or second is None:
        return None
    return first + second


def _observed_of(coverage: AggregateCoverage | None, measure: str) -> int | None:
    """The observed count of one measure, or ``None`` when the row is unstated."""
    if coverage is None:
        return None
    observation = coverage.measures.get(measure)
    return None if observation is None else observation.observed


def _validate_measure_value(measure: str, value: Any, observed: int | None) -> None:
    """Refuse a stored value that disagrees with its observation count.

    A stored or incoming row states a value exactly when it observed the measure:
    a non-null value with zero observations, or a null value with a positive
    count, is malformed and refused rather than guessed. An unstated count
    (``None``, a legacy row) withholds the comparison.
    """
    if observed is None:
        return
    if value is not None and observed == 0:
        raise ValueError(
            f"Stored measure {measure!r} carries a value with zero observations"
        )
    if value is None and observed > 0:
        raise ValueError(
            f"Stored measure {measure!r} carries observations but no value"
        )


_COVERAGE_FIELDS = frozenset({"eligible_facts", "measures", "pairs"})
_OBSERVATION_FIELDS = frozenset({"observed"})
_PAIR_FIELDS = frozenset({"joint_observed", "raw_sum", "standard_sum"})


def _is_count(value: Any) -> bool:
    """A count the coverage contract admits: ``None`` or a non-negative int."""
    return value is None or (type(value) is int and value >= 0)


def _is_sum(value: Any) -> bool:
    """A pair sum the coverage contract admits: ``None``, an int, or a finite float."""
    if value is None or type(value) is int:
        return True
    return type(value) is float and math.isfinite(value)


def _is_shape_certain_coverage(stored: Any) -> bool:
    """Whether a stored coverage document can be checked without Pydantic.

    "Certain" is deliberately narrow: a mapping with exactly the contract's keys,
    observation mappings with exactly ``observed``, pair mappings with a non-empty
    subset of their three fields, counts that are non-negative ints (never a
    ``bool``) and sums that are finite numbers. Anything else -- a missing or
    extra key, a wrong type, a negative count, a bool, a non-finite sum, a nested
    surprise -- is not certain and takes the model path, so its verdict and its
    error stay Pydantic's by construction.
    """
    if not isinstance(stored, dict) or stored.keys() != _COVERAGE_FIELDS:
        return False
    if not _is_count(stored["eligible_facts"]):
        return False
    measures = stored["measures"]
    if not isinstance(measures, dict):
        return False
    for name, observation in measures.items():
        if not isinstance(name, str):
            return False
        if not isinstance(observation, dict):
            return False
        if observation.keys() != _OBSERVATION_FIELDS:
            return False
        if not _is_count(observation["observed"]):
            return False
    pairs = stored["pairs"]
    if not isinstance(pairs, dict):
        return False
    for key, pair in pairs.items():
        if not isinstance(key, str) or not isinstance(pair, dict):
            return False
        if not pair or not pair.keys() <= _PAIR_FIELDS:
            return False
        if "joint_observed" in pair and not _is_count(pair["joint_observed"]):
            return False
        for field in ("raw_sum", "standard_sum"):
            if field in pair and not _is_sum(pair[field]):
                return False
    return True


def _validate_certain_coverage(stored: dict[str, Any]) -> None:
    """Run the coverage arms over a shape-certain document, constructing nothing.

    Order is the model's: nested pair models are built before the coverage object,
    so every pair's sums are checked first, then the population invariants.
    """
    pairs = stored["pairs"]
    for pair in pairs.values():
        enforce_pair_sum_parity(
            pair.get("joint_observed"), pair.get("raw_sum"), pair.get("standard_sum")
        )
    enforce_population_invariants(
        eligible_facts=stored["eligible_facts"],
        observed={
            name: observation["observed"]
            for name, observation in stored["measures"].items()
        },
        joints={key: pair.get("joint_observed") for key, pair in pairs.items()},
    )


def validate_additive_metrics(metrics: Mapping[str, Any]) -> None:
    """Refuse one row whose stored values disagree with its coverage counts.

    One contract, two paths. A coverage document that is shape-certain is checked
    by the same shared functions the models use, over the values read out of the
    dict, with nothing constructed; every other shape -- a legacy row with no
    coverage, an already-validated model instance, or a document the model would
    have to coerce or refuse -- takes the unchanged ``coverage_of`` path, so its
    verdict and its error are the model's.
    """
    stored = metrics.get(COVERAGE_KEY)
    if isinstance(stored, dict) and _is_shape_certain_coverage(stored):
        _validate_certain_coverage(stored)
        observations = stored["measures"]
        for measure in _measure_keys(metrics):
            observation = observations.get(measure)
            observed = None if observation is None else observation["observed"]
            _validate_measure_value(measure, metrics.get(measure), observed)
        return
    coverage = coverage_of(dict(metrics))
    for measure in _measure_keys(metrics):
        _validate_measure_value(
            measure, metrics.get(measure), _observed_of(coverage, measure)
        )


def merge_additive_metrics(
    existing: Mapping[str, Any],
    incoming: Mapping[str, Any],
) -> dict[str, Any]:
    """Additively merge one stored managed aggregate with an incoming row.

    The managed contract stores only additive primitives, so the merged row is
    exact: measure values and their observation counts, pair joint counts and
    their jointly observed sums, ``eligible_facts`` and the reserved coverage
    object all combine by addition under the stated/unstated rule (a null count
    on either side withholds the merged count). A derived value (share, average,
    AWW, summary mean) is never stored, so none is ever summed.

    Both rows must carry the same measure names; a differing key set means the
    rows are not the same managed contract and is refused. When either side lacks
    the coverage object entirely, the merged row omits it so the reader keeps
    legacy value-only arithmetic. A malformed value/observation pair is refused
    (see :func:`_validate_measure_value`).
    """
    existing_keys = _measure_keys(existing)
    incoming_keys = _measure_keys(incoming)
    if existing_keys != incoming_keys:
        raise ValueError(
            "Additive merge requires identical measure key sets: "
            f"{sorted(existing_keys)} != {sorted(incoming_keys)}"
        )
    validate_additive_metrics(existing)
    validate_additive_metrics(incoming)
    existing_coverage = coverage_of(dict(existing))
    incoming_coverage = coverage_of(dict(incoming))
    merged: dict[str, Any] = {}
    observations: dict[str, int | None] = {}
    for measure in sorted(existing_keys):
        observed = _stated_sum(
            _observed_of(existing_coverage, measure),
            _observed_of(incoming_coverage, measure),
        )
        observations[measure] = observed
        existing_value = existing.get(measure)
        incoming_value = incoming.get(measure)
        if existing_value is None and incoming_value is None:
            merged[measure] = None
        elif observed is not None and observed == 0:
            merged[measure] = None
        else:
            merged[measure] = float(existing_value or 0.0) + float(
                incoming_value or 0.0
            )
    if existing_coverage is None or incoming_coverage is None:
        return merged
    merged[COVERAGE_KEY] = _merge_coverage(
        existing_coverage, incoming_coverage, observations
    )
    return merged


def _merge_coverage(
    existing: AggregateCoverage,
    incoming: AggregateCoverage,
    observations: Mapping[str, int | None],
) -> dict[str, Any]:
    """Combine two stated coverage objects by the additive stated/unstated rule."""
    pairs = {
        key: _merge_pair(key, existing, incoming)
        for key in sorted(set(existing.pairs) | set(incoming.pairs))
    }
    merged = AggregateCoverage(
        eligible_facts=_stated_sum(existing.eligible_facts, incoming.eligible_facts),
        measures={
            measure: MeasureObservation(observed=observed)
            for measure, observed in observations.items()
        },
        pairs=pairs,
    )
    dumped: dict[str, Any] = merged.model_dump(mode="json")
    return dumped


def _merge_pair(
    key: str,
    existing: AggregateCoverage,
    incoming: AggregateCoverage,
) -> PairObservation:
    """Combine one pair: sums exist exactly when the merged joint count is positive."""
    existing_pair = existing.pairs.get(key)
    incoming_pair = incoming.pairs.get(key)
    joint = _stated_sum(
        None if existing_pair is None else existing_pair.joint_observed,
        None if incoming_pair is None else incoming_pair.joint_observed,
    )
    if not joint:
        return PairObservation(joint_observed=joint, raw_sum=None, standard_sum=None)
    raw_sum = float(
        existing_pair.raw_sum if existing_pair and existing_pair.raw_sum else 0.0
    ) + float(incoming_pair.raw_sum if incoming_pair and incoming_pair.raw_sum else 0.0)
    standard_sum = float(
        existing_pair.standard_sum
        if existing_pair and existing_pair.standard_sum
        else 0.0
    ) + float(
        incoming_pair.standard_sum
        if incoming_pair and incoming_pair.standard_sum
        else 0.0
    )
    return PairObservation(
        joint_observed=joint,
        raw_sum=raw_sum,
        standard_sum=standard_sum,
    )


class PreparedGraphChunk(BatchContract):
    graph_id: UUID
    records: tuple[PreparedAggregateRecord, ...]


class BatchInput(BatchContract):
    """A client may declare only a display name and a supported input kind."""

    filename: str = Field(min_length=1, max_length=BATCH_FILENAME_MAX_CHARS)
    extension: FileExtensionEnum

    @model_validator(mode="after")
    def supported_input(self) -> "BatchInput":
        if self.extension not in MANAGED_BATCH_EXTENSIONS:
            raise ValueError("Batch inputs must be CSV or CSV.gz")
        if not self.filename.lower().endswith("." + self.extension.value.lstrip(".")):
            raise ValueError("Filename must match declared input kind")
        if any(c in self.filename for c in ("/", "\\", "\0")) or self.filename in (
            ".",
            "..",
        ):
            raise ValueError("Filename must be a display basename")
        return self


class BatchCreateRequest(BatchContract):
    members: tuple[BatchInput, ...] = Field(min_length=1)


class BatchLoadRequest(BatchContract):
    generation: int = Field(ge=1)
    warning_revision: int = Field(ge=0)
    #: The digest of the overlap report the user confirmed. Required to load a
    #: ``KEY_OVERLAP`` batch; a missing or stale digest is refused with the
    #: current report so the user re-confirms against the current state.
    report_digest: str | None = None


class GraphOverlap(BatchContract):
    """One segment graph's contribution to an APPEND overlap report.

    ``matching`` is the aggregate-key intersection that decides a Level 3
    warning. ``identical`` is a diagnostic only: it counts incoming rows whose
    whole ``metrics`` document -- including ``__mkobi_coverage`` -- is exactly
    equal to the stored row. It is never a decision input, never a proof of
    duplication, and never enters the confirmation digest. The probe covers the
    most detailed grain the package declares (``chart.segment_field is not
    None``), not every graph by name.
    """

    graph_id: UUID
    chart_id: str
    dimensions: tuple[str, ...]
    incoming: int = Field(ge=0)
    matching: int = Field(ge=0)
    new: int = Field(ge=0)
    identical: int = Field(ge=0)


class AggregateOverlapRows(BatchContract):
    """Aggregate-row totals across the segment graphs and their per-graph rows."""

    incoming: int = Field(ge=0)
    matching: int = Field(ge=0)
    new: int = Field(ge=0)
    identical: int = Field(ge=0)
    per_graph: tuple[GraphOverlap, ...] = ()


class OverlapReport(BatchContract):
    """The typed APPEND overlap report the publication transaction persists.

    The level is decided by aggregated keys: ``confirmation_required`` is true
    only for ``KEY_OVERLAP``, where the batch waits for an explicit
    ``Append anyway``. ``date_overlap`` publishes with an informational notice
    and no decision; ``none`` is silent. ``identical`` and the per-graph counts
    are diagnostics only and never decide a level.

    ``digest`` identifies the warning the user decided on, computed from the
    decision-relevant content (see :func:`overlap_report_digest`). ``confirm_load``
    verifies the echoed digest once against the persisted report; the same value
    is compared at publication, so a decision content change re-requests the
    confirmation while a drifting exact-equality count does not.
    """

    level: OverlapLevel
    incoming_dates: tuple[date, ...] = ()
    overlapping_dates: tuple[date, ...] = ()
    aggregate_rows: AggregateOverlapRows
    excluded_chart_ids: tuple[str, ...] = ()
    confirmation_required: bool
    digest: str


def overlap_report_digest(report: Mapping[str, Any]) -> str:
    """Digest the decision-relevant content of one overlap report.

    The digest identifies the warning the user decided on, not the byte-identical
    report: the level, the incoming and overlapping dates, the excluded charts,
    the confirmation requirement, and the aggregate ``incoming`` and ``matching``
    totals. It deliberately excludes the per-graph and total ``identical`` counts
    (and every other drifting diagnostic), so a re-preparation of the same batch
    -- which can move an exact metric-equality count without changing any
    decision -- yields the same digest and keeps the confirmation valid. A
    genuine change (a different level, date set, excluded set, confirmation
    requirement, or incoming/matching count) still changes the digest and
    re-requests the decision. ``identical`` must never enter this digest.
    """
    aggregate = report.get("aggregate_rows") or {}
    decision = {
        "level": report.get("level"),
        "incoming_dates": report.get("incoming_dates") or [],
        "overlapping_dates": report.get("overlapping_dates") or [],
        "excluded_chart_ids": report.get("excluded_chart_ids") or [],
        "confirmation_required": report.get("confirmation_required"),
        "incoming": aggregate.get("incoming"),
        "matching": aggregate.get("matching"),
    }
    encoded = json.dumps(decision, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def build_overlap_report(
    report: Mapping[str, Any] | None,
) -> OverlapReport | None:
    """Parse one persisted overlap report and attach its computed digest."""
    if not report:
        return None
    built: OverlapReport = OverlapReport.model_validate({
        **dict(report),
        "digest": overlap_report_digest(report),
    })
    return built


class BatchStage(StrEnum):
    """What the managed server is doing now. Observational only, never a fence.

    ``status`` stays the authoritative state machine. A stage answers "what is
    the server doing right now" and is deliberately allowed to express the one
    state the state machine cannot commit: member preparation has finished and
    the atomic finalization is running (``FINALIZING``), which the committed
    status still reports as ``preparing``.
    """

    ADMITTING = "admitting"
    QUEUED = "queued"
    PREPARING = "preparing"
    FINALIZING = "finalizing"
    AWAITING_CONFIRMATION = "awaiting_confirmation"


#: A batch's stage span chain is bounded: at most these many ordered spans, with
#: at most one still open. One attempt has at most one span per stage, so five at
#: most; the headroom keeps a legacy or extended chain readable without a new
#: bound. Owned-artifact cleanup is deliberately not a stage: it runs only after
#: a terminal settlement, when no execution stage is current.
MAX_BATCH_STAGE_SPANS = 8

#: Statuses after which no execution stage is current. A terminal batch falls
#: back to its ``status``; the projection then reports no ``stage``.
TERMINAL_BATCH_STATES: tuple["IngestionBatchStatus", ...] = (
    IngestionBatchStatus.COMPLETED,
    IngestionBatchStatus.FAILED,
    IngestionBatchStatus.CANCELLED,
    IngestionBatchStatus.EXPIRED,
)


class BatchStageSpan(BatchContract):
    """One observed stage boundary of the current attempt, on the DB clock.

    ``ended_at`` is ``None`` for the stage the server is in now; a completed or
    superseded span states the instant the next stage began (or ``finished_at``
    for the last span of a terminal batch). A missing span means "unknown",
    never "zero".
    """

    stage: BatchStage
    started_at: datetime
    ended_at: datetime | None = None


class BatchMemberStatus(BatchContract):
    id: UUID
    ordinal: int
    filename: str
    extension: FileExtensionEnum
    status: "IngestionMemberStatus"
    counts: BatchCounts | None = None
    error: BatchFailure | None = None
    # Published preparation evidence; ``None`` when the member carries none, and
    # never a failure reason of its own.
    blank_numeric_cells: BlankNumericCellDiagnostics | None = None
    #: When this member entered ``PREPARING``; ``None`` for a member that has not
    #: started preparation (``declared``/``uploaded``) or a legacy row.
    preparing_started_at: datetime | None = None
    #: When this member became ``PREPARED``; ``None`` unless the member is
    #: ``PREPARED``/``COMPLETED``.
    prepared_at: datetime | None = None

    @model_validator(mode="after")
    def prepared_instant_matches_status(self) -> "BatchMemberStatus":
        if self.prepared_at is not None and self.status not in (
            IngestionMemberStatus.PREPARED,
            IngestionMemberStatus.COMPLETED,
        ):
            raise ValueError(
                "A prepared instant requires a prepared or completed member"
            )
        return self


class BatchStatus(BatchContract):
    """Public progress of one managed batch with its database-clock timing.

    ``admission_deadline`` is the absolute instant the admission window closes,
    persisted when the batch was admitted. ``server_time`` is the database
    instant, read with ``clock_timestamp()`` in the same status transaction, at
    which that persisted deadline was observed. Both therefore share the
    PostgreSQL clock basis; neither comes from the API process clock.

    A client derives its remaining admission window from the pair
    (``admission_deadline - server_time``), accounting for its own transport
    latency, and never rebases that window onto its local clock: the persisted
    deadline is the authority for every later read.
    """

    id: UUID
    dashboard_id: UUID
    generation: int
    status: IngestionBatchStatus
    members: tuple[BatchMemberStatus, ...]
    uploaded_members: int
    prepared_members: int
    progress: int = Field(ge=0, le=100)
    warning_revision: int | None = None
    incoming_dates: tuple[date, ...] = ()
    #: The typed APPEND overlap report the publication transaction persisted, or
    #: ``None`` for a batch that never ran detection. ``confirmation_required``
    #: tells the client whether a Load is still owed; the digest is what a Load
    #: must echo back.
    overlap: OverlapReport | None = None
    cleanup_status: "IngestionCleanupStatus"
    cleanup_error: BatchFailure | None = None
    error: BatchFailure | None = None
    result: BatchPublicationResult | None = None
    delivery_uncertain: bool | None = None
    #: Absolute admission cutoff persisted at admission, on the database clock.
    #: A client subtracts :attr:`server_time` from it to obtain the remaining
    #: window and never rebases that window onto its own clock.
    admission_deadline: datetime | None = None
    #: The database clock instant that observed :attr:`admission_deadline`,
    #: read with ``clock_timestamp()`` inside the status transaction. A client
    #: uses it only as the origin of the remaining window.
    server_time: datetime
    #: Recommended seconds to keep observing this batch: the admitted managed
    #: execution duration plus :data:`OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS`.
    #: A hint for the client only -- it starts no server timer and is not a
    #: completion promise. Optional so an older or partial projection stays valid.
    observation_window_seconds: int | None = Field(default=None, gt=0)
    #: When the admission was created (database clock). Optional so a legacy
    #: projection without it still validates.
    created_at: datetime | None = None
    #: When a terminal settlement recorded the batch outcome (database clock).
    finished_at: datetime | None = None
    #: The current observational stage, or ``None`` when the batch is terminal,
    #: the owning execution lease is dead, or the row predates stage instants.
    stage: BatchStage | None = None
    #: Present exactly when :attr:`stage` is present: the instant that stage began.
    stage_started_at: datetime | None = None
    #: The current attempt's ordered stage spans (at most one open), newest last.
    stages: tuple[BatchStageSpan, ...] = ()
    #: How many execution attempts the batch has recorded. ``None`` for a legacy
    #: projection; states that earlier runs preceded the current span chain.
    attempts: int | None = None

    @model_validator(mode="after")
    def stage_is_coherent(self) -> "BatchStatus":
        """The stage projection is additive and self-consistent, or absent."""
        if self.stage is None and self.stage_started_at is not None:
            raise ValueError("A stage start requires a stage")
        if self.stage is not None and self.stage_started_at is None:
            raise ValueError("A stage requires a stage start")
        if self.status in TERMINAL_BATCH_STATES and self.stage is not None:
            raise ValueError("A terminal batch has no current stage")
        if len(self.stages) > MAX_BATCH_STAGE_SPANS:
            raise ValueError("A batch carries too many stage spans")
        starts = [span.started_at for span in self.stages]
        if starts != sorted(starts):
            raise ValueError("Stage spans must be ordered by their start instant")
        open_spans = [span for span in self.stages if span.ended_at is None]
        if len(open_spans) > 1:
            raise ValueError("At most one stage span may be open")
        if open_spans:
            if self.stage is None:
                raise ValueError("An open stage span requires a current stage")
            if open_spans[0].stage != self.stage:
                raise ValueError("The open stage span must match the current stage")
        return self


class BatchCapabilities(BatchContract):
    """The effective upload policy one managed dashboard advertises.

    These are the only values a client needs to validate a draft admission: the
    effective member count, the effective compressed bounds (the member bound a
    new admission would freeze under the live deployment upload cap), the input
    kinds the server accepts and the admission window. It deliberately publishes
    no wider settings, worker topology, credentials or unrelated policy, so the
    public contract cannot leak deployment internals. Every bound is resolved from
    the same effective-policy derivation a real admission freezes.
    """

    max_members: int = Field(ge=1)
    #: The effective per-member compressed bound a new admission freezes: the
    #: managed bound under the deployment upload cap that is live right now.
    max_member_compressed_bytes: int = Field(gt=0)
    max_total_compressed_bytes: int = Field(gt=0)
    accepted_extensions: tuple[FileExtensionEnum, ...]
    admission_timeout_seconds: int = Field(gt=0)


class BatchClearResult(BatchContract):
    dashboard_id: UUID
    data_state: "DashboardPackageDataState"
