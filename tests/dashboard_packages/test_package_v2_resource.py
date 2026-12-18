"""The packaged Theiss resource is the accepted DV2 design at processor version 2.

The design roles (manifest, processing, charts, filters, layout) must ship the
trusted design fixture byte for byte; metrics stay at the V1 bytes pinned by
commit ``95a1152d``. The manifest moved to processor version 2 (a blank declared
numeric cell is null), and the processing contract moved with the grain that no
longer stores the raw channel; a v1 -> v2 upgrade therefore needs data
acknowledgement. Every runtime identity is still preserved.

The V1 baseline is frozen as recorded evidence: its four role digests, its two
fingerprints and a binding carrying those literal identities. The V1
presentation is not re-validated here because the current package model already
encodes the accepted V2 contract.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from uuid import uuid4

import pytest

from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.db.models.dashboard import Dashboard
from mkobi.models.dashboard_package import (
    DashboardPackageApplyRequest,
    DashboardPackageBinding,
    DashboardPackagePreviewRequest,
    DashboardPackageRuntimeIds,
    definition_fingerprints,
)
from mkobi.models.dashboard_query import (
    DashboardPackageQueryRequest,
    ExpectedGeneration,
)
from mkobi.models.enums import (
    DashboardPackageCapability,
    ErrorCode,
    PackageChartKind,
    PackageDenominator,
    PackagePeriodPolicy,
)
from mkobi.models.ingestion_batch import FrozenBatchContext
from mkobi.utils.exceptions import AppException
from tests.dashboard_packages import query_fixtures as fx
from tests.dashboard_packages.test_package_lifecycle import package_env as package_env
from tests.dashboard_packages.test_resource_contracts import THEISS_FINGERPRINTS

pytestmark = pytest.mark.usefixtures("setup_test_database")

OVERRIDE_ROLES = ("manifest", "charts", "filters", "layout")

V1_DEFINITION_FINGERPRINT = (
    "dfb63bdcd02df5679d1fcb4e1d38862e6f5b0539238739cb9eb89cc9d5158b57"
)
V1_DATA_FINGERPRINT = "51c1ae87e03e8287333a5f2fa207be5e59016e8b50737c9a68d1e5347b4e52c0"
# The packaged retained-data contract is the trusted fixture's, never a literal.
PACKAGED_DATA_FINGERPRINT = THEISS_FINGERPRINTS[1]

# Rollback baseline: the V1 resource bytes committed at 95a1152d.
V1_FILE_SHA256 = {
    "manifest.json": "46c82b804141781695ef1cb63e2961dc662c3de224307b15d88a88dcc5d9ff66",
    "charts.json": "da4d571b71025d26778408c40157778192a22110c4c4233716aa972b279bf83e",
    "filters.json": "10234b4b4ec4a114d17ba10824fa6101f824cfcb6715bb3322d08bfc6994d0e0",
    "layout.json": "43fc7f1a0da85a2762a41b46ab5789af747bfbe63f602eb9a3bfe2ebe3564048",
    # Inherited roles: never edited by the accepted design.
    "metrics.json": "aba2e725ab74da56cd80a5876aeccb2d39faf02a64342d13abc20d0264cd946d",
    "processing.json": "1a899983b79daa3d6db98e0dda6b481cb3663268644279223869cc8656c8f348",
}
# The shipped manifest now selects processor version 2 (blank numeric is null).
PACKAGED_MANIFEST_SHA256 = (
    "2a78d430158cb5fa03d785bf91af1bda87fba8f063730e6c4e5dd66bb297947f"
)

# Chart storage order, IDs, dimensions and measure IDs are frozen by the
# accepted contract (plan 26 line 219); only presentation fields may move.
CHART_ORDER = [
    "annual-brand-volume",
    "annual-brand-share",
    "brand-year-comparison",
    "weekly-brand-comparison",
    "duration-mix",
    "ad-type-mix",
    "distribution-mix",
    "prime-mix",
    "position-mix",
    "channel-mix",
    "weekly-weight-scatter",
]
MEASURE_IDS = ["RtgPerSum", "StandRtgPerSum", "SalesRtgPerSum", "StandSalesRtgPerSum"]
BASE_DIMENSIONS = [
    "date",
    "audience",
    "category",
    "advertiser",
    "brand",
]
SEGMENT_FIELDS = {
    "duration-mix": "duration_seconds",
    "ad-type-mix": "ad_type",
    "distribution-mix": "distribution",
    "prime-mix": "prime_status",
    "position-mix": "position",
    "channel-mix": "channel",
}
# Periods that are identical in V1 and V2; only G03 and G11 were adjudicated to move.
STABLE_PERIODS = {
    "annual-brand-volume": PackagePeriodPolicy.CALENDAR_YEAR,
    "annual-brand-share": PackagePeriodPolicy.CALENDAR_YEAR,
    "weekly-brand-comparison": PackagePeriodPolicy.ISO_WEEK_PREVIOUS_YEAR,
    "duration-mix": PackagePeriodPolicy.PROFILE_YEAR,
    "ad-type-mix": PackagePeriodPolicy.PROFILE_YEAR,
    "distribution-mix": PackagePeriodPolicy.PROFILE_YEAR,
    "prime-mix": PackagePeriodPolicy.PROFILE_YEAR,
    "position-mix": PackagePeriodPolicy.PROFILE_YEAR,
    "channel-mix": PackagePeriodPolicy.PROFILE_YEAR,
}


def _package_dir() -> Path:
    """The shipped package directory resolved from this test module."""
    return (
        Path(__file__).resolve().parents[2]
        / "src"
        / "mkobi"
        / "dashboard_packages"
        / "theiss"
    )


def _fixture_dir() -> Path:
    """The trusted accepted DV2 design fixture."""
    return Path(__file__).parent / "fixtures" / "theiss_design_v2"


def _blob_digest(path: Path) -> str:
    """SHA-256 of the file's committed form (LF line endings)."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _retained_dimensions(chart_id: str) -> list[str]:
    """The retained dimension grain, extended only by the chart's segment field."""
    return BASE_DIMENSIONS + (
        [SEGMENT_FIELDS[chart_id]] if chart_id in SEGMENT_FIELDS else []
    )


def _v1_binding(
    runtime_ids: DashboardPackageRuntimeIds | None = None,
) -> DashboardPackageBinding:
    """A frozen V1 binding: literal V1 fingerprints with the shipped retained files.

    Only the retained-data roles are part of the binding here; the definition
    fingerprint is the recorded V1 hash, which is the evidence rollback needs.
    """
    snapshot = load_dashboard_package("theiss").model_copy(
        update={
            "manifest": load_dashboard_package("theiss").manifest.model_copy(
                update={"version": "1.0.0", "processor_version": 1}
            )
        }
    )
    return DashboardPackageBinding(
        package_key="theiss",
        schema_version=snapshot.manifest.schema_version,
        version="1.0.0",
        processor_key=snapshot.manifest.processor,
        processor_version=1,
        snapshot=snapshot,
        fingerprint=V1_DEFINITION_FINGERPRINT,
        data_contract_fingerprint=V1_DATA_FINGERPRINT,
        definition_revision=1,
        runtime_ids=runtime_ids
        or DashboardPackageRuntimeIds(
            graphs={chart.id: uuid4() for chart in snapshot.charts}
        ),
    )


async def _bind(maker, binding: DashboardPackageBinding, dashboard_id) -> None:
    """Overwrite one dashboard's stored binding with ``binding``."""
    async with maker() as db:
        row = await db.get(Dashboard, dashboard_id)
        config = dict(row.config)
        config["package_binding"] = binding.model_dump(mode="json")
        row.config = config
        await db.commit()


# --- Packaged resource bytes -------------------------------------------------


def test_packaged_resource_is_the_trusted_design_over_the_inherited_metrics() -> None:
    """Every design role ships the fixture bytes; only metrics stay at V1 bytes.

    The manifest moved to processor version 2 and the processing contract moved with
    the reduced grain, so both leave the V1 baseline; metrics remain inherited.
    """
    package, fixture = _package_dir(), _fixture_dir()
    for role in (*OVERRIDE_ROLES, "processing"):
        packaged = _blob_digest(package / f"{role}.json")
        assert packaged == _blob_digest(fixture / f"{role}.json"), role
        if role == "manifest":
            assert packaged == PACKAGED_MANIFEST_SHA256
        else:
            assert packaged != V1_FILE_SHA256[f"{role}.json"], role
    assert _blob_digest(package / "metrics.json") == V1_FILE_SHA256["metrics.json"]


def test_packaged_manifest_declares_the_accepted_v2_capability() -> None:
    """Version, schema, processor identity and exactly one V2 capability marker."""
    manifest = load_dashboard_package("theiss").manifest
    shipped = json.loads((_package_dir() / "manifest.json").read_text(encoding="utf-8"))
    assert shipped["version"] == "2.0.0"
    assert shipped["append_policy"] == "date_only"
    assert manifest.schema_version == 1
    assert manifest.key == "theiss"
    assert manifest.append_policy.value == "date_only"
    assert (manifest.processor, manifest.processor_version) == ("theiss_v1", 2)
    assert manifest.files.model_dump() == {
        "processing": "processing.json",
        "metrics": "metrics.json",
        "charts": "charts.json",
        "filters": "filters.json",
        "layout": "layout.json",
    }
    marker = DashboardPackageCapability.ENTITY_SCOPE_V2.value
    assert manifest.required_capabilities.count(marker) == 1


def test_packaged_resource_moves_both_the_definition_and_the_retained_data_contract() -> (
    None
):
    """Processor version 2 changes the retained contract, so both hashes move.

    A v1 import and a v2 import cannot be mixed: the retained-data fingerprint
    differs, which fences old bindings through the existing compatibility path.
    """
    definition_hash, data_hash = definition_fingerprints(
        load_dashboard_package("theiss")
    )
    assert data_hash == PACKAGED_DATA_FINGERPRINT
    assert data_hash != V1_DATA_FINGERPRINT
    assert definition_hash != V1_DEFINITION_FINGERPRINT


def test_packaged_resource_keeps_stable_chart_identities_and_storage_order() -> None:
    """Chart IDs, order, dimensions and measure IDs survive the presentation change."""
    charts = load_dashboard_package("theiss").charts
    assert [chart.id for chart in charts] == CHART_ORDER
    assert [chart.code for chart in charts] == [
        f"G{index:02}" for index in range(1, 12)
    ]
    for chart in charts:
        assert chart.measure_ids == MEASURE_IDS, chart.id
        assert list(chart.dimensions) == _retained_dimensions(chart.id), chart.id
    by_id = {chart.id: chart for chart in charts}
    # The two adjudicated presentation changes are the only period or denominator moves.
    assert by_id["brand-year-comparison"].period == PackagePeriodPolicy.COMPARABLE_YTD
    scatter = by_id["weekly-weight-scatter"]
    assert scatter.kind == PackageChartKind.SCATTER
    assert scatter.period == PackagePeriodPolicy.PROFILE_YEAR
    assert scatter.denominator == PackageDenominator.OBSERVED_WEEKS
    assert scatter.scatter is None
    for chart_id, period in STABLE_PERIODS.items():
        assert by_id[chart_id].period == period, chart_id


# --- Preview and apply -------------------------------------------------------


async def test_preview_reports_the_packaged_fingerprints_without_acknowledgement(
    package_env,
) -> None:
    """Preview recomputes the packaged definition and needs no data acknowledgement."""
    maker, _, service = package_env
    definition_hash, data_hash = definition_fingerprints(
        load_dashboard_package("theiss")
    )
    async with maker() as db:
        preview = await service.preview("theiss", DashboardPackagePreviewRequest(), db)
    assert preview.fingerprint == definition_hash
    assert preview.data_contract_fingerprint == data_hash == PACKAGED_DATA_FINGERPRINT
    assert preview.fingerprint != V1_DEFINITION_FINGERPRINT
    assert preview.requires_acknowledgement is False
    assert len([change for change in preview.changes if change.entity == "graph"]) == 8


async def test_apply_activates_the_packaged_resource_without_data_invalidation(
    package_env,
) -> None:
    """Activation keeps every runtime ID and the empty data epoch untouched."""
    maker, _, service = package_env
    async with maker() as db:
        activated = await service.apply("theiss", DashboardPackageApplyRequest(), db)
        await db.commit()
    binding = activated.binding
    assert activated.changed is True
    assert (
        binding.fingerprint,
        binding.data_contract_fingerprint,
    ) == definition_fingerprints(binding.snapshot)
    assert binding.fingerprint != V1_DEFINITION_FINGERPRINT
    assert binding.data_contract_fingerprint == PACKAGED_DATA_FINGERPRINT
    assert binding.version == "2.0.0"
    assert binding.definition_revision == 1
    assert activated.data_state.reset_epoch == 0
    assert len(binding.runtime_ids.graphs) == 8
    assert [row.heading for row in binding.snapshot.layout.sections if row.heading] == [
        "01 · Рынок и динамика",
        "02 · Структура размещения",
    ]


async def test_repeated_apply_of_the_packaged_resource_is_a_noop(package_env) -> None:
    """A second apply writes nothing and returns the identical frozen binding."""
    maker, _, service = package_env
    async with maker() as db:
        first = await service.apply("theiss", DashboardPackageApplyRequest(), db)
        await db.commit()
        again = await service.apply(
            "theiss", DashboardPackageApplyRequest(dashboard_id=first.dashboard_id), db
        )
        await db.commit()
    assert again.changed is False
    assert again.binding == first.binding
    assert again.binding.definition_revision == 1
    assert again.data_state == first.data_state


# --- Compatibility of older artifacts ---------------------------------------


async def test_old_definition_binding_is_refused_as_generation_conflict(
    package_env,
) -> None:
    """A dashboard still bound to the V1 definition is a stale generation."""
    maker, actor, service = package_env
    async with maker() as db:
        current = await service.apply("theiss", DashboardPackageApplyRequest(), db)
        await db.commit()
    old_binding = _v1_binding(runtime_ids=current.binding.runtime_ids)
    await _bind(maker, old_binding, current.dashboard_id)
    # The old binding stays readable and round-trips unchanged.
    restored = DashboardPackageBinding.model_validate_json(
        old_binding.model_dump_json()
    )
    assert restored == old_binding
    assert restored.fingerprint == V1_DEFINITION_FINGERPRINT
    query = fx.build_service(maker, actor)
    # A client that observed the packaged V2 activation is now stale.
    expected = ExpectedGeneration(
        published_revision=None,
        reset_epoch=0,
        definition_revision=current.binding.definition_revision,
        fingerprint=current.binding.fingerprint,
    )
    with pytest.raises(AppException) as error:
        await query.query(
            current.dashboard_id,
            DashboardPackageQueryRequest(
                audience=fx.AUDIENCE,
                entity_scope={"dimension_mode": "brand", "entity_ids": []},
                chart_ids=[fx.chart_id_for(current.binding.snapshot, "G01")],
                expected_generation=expected,
            ),
        )
    assert error.value.code == ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT


async def test_v1_bound_dashboard_previews_an_acknowledged_packaged_upgrade(
    package_env,
) -> None:
    """A v1 -> v2 upgrade changes retained semantics, so it needs acknowledgement."""
    maker, _, service = package_env
    async with maker() as db:
        current = await service.apply("theiss", DashboardPackageApplyRequest(), db)
        await db.commit()
    old_binding = _v1_binding(runtime_ids=current.binding.runtime_ids)
    await _bind(maker, old_binding, current.dashboard_id)
    async with maker() as db:
        preview = await service.preview(
            "theiss",
            DashboardPackagePreviewRequest(dashboard_id=current.dashboard_id),
            db,
        )
    assert preview.requires_acknowledgement is True
    assert preview.data_contract_fingerprint == PACKAGED_DATA_FINGERPRINT
    assert preview.fingerprint != V1_DEFINITION_FINGERPRINT
    assert preview.definition_revision == old_binding.definition_revision + 1


def test_queued_v1_frozen_batch_remains_readable_after_the_packaged_upgrade() -> None:
    """A batch frozen under the V1 binding keeps its own retained contract.

    The packaged definition now carries the version 2 contract, so the frozen v1
    batch is fenced from mixing with new imports rather than reinterpreted.
    """
    frozen = FrozenBatchContext(
        dashboard_id=uuid4(),
        uploader_id=uuid4(),
        binding=_v1_binding(),
        reset_epoch=0,
    )
    restored = FrozenBatchContext.model_validate_json(frozen.model_dump_json())
    assert restored == frozen
    assert restored.binding.fingerprint == V1_DEFINITION_FINGERPRINT
    assert restored.binding.data_contract_fingerprint == V1_DATA_FINGERPRINT
    assert restored.binding.processor_version == 1
    assert [chart.id for chart in restored.binding.snapshot.charts] == CHART_ORDER
    # The packaged definition moved to version 2, so the two cannot be mixed.
    assert (
        definition_fingerprints(load_dashboard_package("theiss"))[1]
        == PACKAGED_DATA_FINGERPRINT
    )
