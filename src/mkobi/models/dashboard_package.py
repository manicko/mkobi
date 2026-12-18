"""Persisted package lifecycle and authenticated operation contracts."""

import hashlib
import json
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.dashboard_packages.release import (
    RELEASE_DIGEST_SCHEMA as RELEASE_DIGEST_SCHEMA,
    release_digest as release_digest,
)
from mkobi.models.dashboard_name import DashboardName
from mkobi.models.enums import PackageDataStatus, PackageDiffAction, PackageEntityKind


class LifecycleModel(BaseModel):
    """Closed JSON-serializable lifecycle boundary."""

    model_config = ConfigDict(extra="forbid")


class DashboardPackageRuntimeIds(LifecycleModel):
    """Immutable local identities mapped to instance-owned runtime objects."""

    graphs: dict[str, UUID] = Field(default_factory=dict)
    filters: dict[str, UUID] = Field(default_factory=dict)
    layouts: dict[str, UUID] = Field(default_factory=dict)


class DashboardPackageBinding(LifecycleModel):
    """Complete activated definition; publication state lives separately."""

    package_key: str
    schema_version: int
    version: str
    processor_key: str
    processor_version: int
    snapshot: DashboardPackageDefinition
    fingerprint: str
    data_contract_fingerprint: str
    definition_revision: int = Field(ge=1)
    runtime_ids: DashboardPackageRuntimeIds

    @field_validator("snapshot", mode="before")
    @classmethod
    def restore_snapshot(cls, value: Any) -> Any:
        """JSONB dictionaries retain the strict resource's JSON validation semantics."""
        if isinstance(value, dict):
            return DashboardPackageDefinition.model_validate_json(json.dumps(value))
        return value


class DashboardPackageDataState(LifecycleModel):
    """B03 publication/reset contract; an epoch fences work from older definitions."""

    published_revision: int | None = Field(default=None, ge=1)
    reset_epoch: int = Field(default=0, ge=0)
    published_contract_fingerprint: str | None = None
    status: PackageDataStatus = PackageDataStatus.EMPTY


class DashboardPackagePreviewRequest(LifecycleModel):
    """Only registry keys in the route can select definitions."""

    dashboard_id: UUID | None = None


class DashboardPackageApplyRequest(DashboardPackagePreviewRequest):
    """Explicit consent to invalidate data when retained semantics change.

    ``description`` is creation metadata only: a request that targets an
    existing instance may omit it (synchronization preserves the current
    metadata), but supplying it explicitly is refused by the service.
    """

    name: DashboardName | None = None
    description: str | None = Field(default=None, max_length=200)
    acknowledge_data_invalidation: bool = False


class DashboardPackageChange(LifecycleModel):
    """Inspectable semantic or runtime repair operation."""

    entity: PackageEntityKind
    local_key: str
    action: PackageDiffAction
    runtime_id: UUID | None = None
    preserves_identity: bool = True
    data_impact: bool = False


class DashboardPackagePreview(LifecycleModel):
    """Recomputed under the coordination lock before apply."""

    package_key: str
    dashboard_id: UUID | None
    fingerprint: str
    data_contract_fingerprint: str
    changes: list[DashboardPackageChange]
    requires_acknowledgement: bool
    definition_revision: int


class DashboardPackageApplyResult(LifecycleModel):
    """No ORM objects escape the route's commit boundary."""

    dashboard_id: UUID
    changed: bool
    binding: DashboardPackageBinding
    data_state: DashboardPackageDataState
    preview: DashboardPackagePreview


def canonical_fingerprint(value: Any) -> str:
    """Hash a deterministic JSON value without mutable database serialization."""
    payload = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def definition_fingerprints(definition: DashboardPackageDefinition) -> tuple[str, str]:
    """Separate complete definition identity from retained additive data semantics.

    ``stored_graph`` is runtime identity, exactly like the graph runtime ids: it
    selects which host row a chart publishes into. Both hashes are computed over
    the document without that key, so declaring or changing it never changes an
    existing package's complete-definition or retained-data identity. The data
    contract already projects only each chart's id, dimensions and measures.

    These fingerprints drive the existing definition-change and retained-data
    reset fences. The immutable release identity is :func:`release_digest`, which
    covers every semantic and provisioning resource, including ``stored_graph``
    mappings, plus the reviewed processor and validation-hook identities; it is
    never a replacement for either fingerprint.
    """
    document = definition.model_dump(mode="json")
    for chart in document["charts"]:
        chart.pop("stored_graph", None)
    data_contract = {
        "processor": definition.manifest.processor,
        "processor_version": definition.manifest.processor_version,
        "processing": document["processing"],
        "measures": [
            item.model_dump(mode="json", exclude={"label"})
            for item in definition.metrics.measures
        ],
        "charts": [
            {
                "id": item.id,
                "dimensions": item.dimensions,
                "measure_ids": item.measure_ids,
            }
            for item in definition.charts
        ],
    }
    return canonical_fingerprint(document), canonical_fingerprint(data_contract)
