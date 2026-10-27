"""Closed public and internal contracts for durable managed ingestion."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mkobi.models.dashboard_package import DashboardPackageBinding, DashboardPackageDataState
from mkobi.models.enums import (
    ErrorCode,
    FileExtensionEnum,
    IngestionBatchStatus,
    IngestionDeliveryStatus,
    IngestionMemberStatus,
    IngestionCleanupStatus,
)


class BatchContract(BaseModel):
    """Validated immutable operation input."""

    model_config = ConfigDict(extra="forbid", frozen=True)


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
    filename: str = Field(min_length=1, max_length=255)
    extension: FileExtensionEnum

    @model_validator(mode="after")
    def csv_only(self) -> "BatchMemberDeclaration":
        if self.extension not in (FileExtensionEnum.CSV, FileExtensionEnum.CSV_GZ):
            raise ValueError("Batch inputs must be CSV or CSV.gz")
        return self

    @property
    def original_reference(self) -> str:
        """Immutable relative locator derived exclusively from server identity."""
        return f"originals/{self.id}.{self.extension.value.lstrip('.')}"


class BatchAdmission(BatchContract):
    """Fixed complete inventory, declared before any file write."""

    id: UUID
    context: FrozenBatchContext
    members: tuple[BatchMemberDeclaration, ...] = Field(min_length=1, max_length=64)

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
    source_rows: int = Field(default=0, ge=0)
    eligible_rows: int = Field(default=0, ge=0)
    excluded_rows: int = Field(default=0, ge=0)
    aggregate_rows: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def source_population(self) -> "BatchCounts":
        if self.eligible_rows + self.excluded_rows != self.source_rows:
            raise ValueError("Eligible and excluded counts must equal source rows")
        return self


class BatchPreparation(BatchContract):
    references: tuple[str, ...]
    expanded_bytes: int = Field(ge=0)
    intermediate_bytes: int = Field(ge=0)
    counts: BatchCounts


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
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    dims: dict[str, str | int | float | bool | None]
    metrics: dict[str, float]


class PreparedGraphChunk(BatchContract):
    graph_id: UUID
    records: tuple[PreparedAggregateRecord, ...]

class BatchInput(BatchContract):
    """A client may declare only a display name and a supported input kind."""

    filename: str = Field(min_length=1, max_length=255)
    extension: FileExtensionEnum

    @model_validator(mode="after")
    def supported_input(self) -> "BatchInput":
        if self.extension not in (FileExtensionEnum.CSV, FileExtensionEnum.CSV_GZ):
            raise ValueError("Batch inputs must be CSV or CSV.gz")
        if not self.filename.lower().endswith("." + self.extension.value.lstrip(".")):
            raise ValueError("Filename must match declared input kind")
        if any(c in self.filename for c in ("/", "\\", "\0")) or self.filename in (".", ".."):
            raise ValueError("Filename must be a display basename")
        return self


class BatchCreateRequest(BatchContract):
    members: tuple[BatchInput, ...] = Field(min_length=1, max_length=64)


class BatchLoadRequest(BatchContract):
    generation: int = Field(ge=1)
    warning_revision: int = Field(ge=0)


class BatchMemberStatus(BatchContract):
    id: UUID
    ordinal: int
    filename: str
    extension: FileExtensionEnum
    status: "IngestionMemberStatus"
    counts: BatchCounts | None = None
    error: BatchFailure | None = None


class BatchStatus(BatchContract):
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
    cleanup_status: "IngestionCleanupStatus"
    cleanup_error: BatchFailure | None = None
    error: BatchFailure | None = None
    result: BatchPublicationResult | None = None
    delivery_uncertain: bool | None = None


class BatchClearResult(BatchContract):
    dashboard_id: UUID
    data_state: "DashboardPackageDataState"
