"""Declared numeric-blank diagnostics served by the managed batch status.

Every expectation is a literal derived by hand from the source rows written in
the test. The module covers the public contract a client reconciles: the member
diagnostics a prepared batch computes inside its counting pass, the JSONB payload
the member row persists, and the ``blank_numeric_cells`` field the batch status
route serializes for the upload UI of task 126.
"""

import json
import re
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import select, update

from mkobi.api.deps import get_db_dependency, get_ingestion_batch_service
from mkobi.api.routes.ingestion_batches import router
from mkobi.config import ManagedBatchSettings, get_config
from mkobi.data.processing.package_batch import prepare_batch
from mkobi.db.models.ingestion_batch import IngestionBatchMember
from mkobi.db.models.user import User
from mkobi.models.enums import IngestionMemberStatus, UserRole
from mkobi.models.ingestion_batch import (
    BatchStatus,
    blank_diagnostics_of,
)
from mkobi.services.ingestion_batch_service import IngestionBatchService
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
from mkobi.utils.exceptions import add_exception_handlers
from tests.dashboard_packages import test_batch_publication as publication
from tests.dashboard_packages.test_batch_preparation import batch_input
from tests.dashboard_packages.test_theiss_preprocessing import source_row

managed_case = publication.managed_case
package_env = publication.package_env

BLANK = ""


def _row(**changes: str | None) -> dict[str, str | None]:
    """A source row whose every declared numeric cell is blank unless changed."""
    blank = {
        "RtgPerSum": BLANK,
        "StandRtgPerSum": BLANK,
        "SalesRtgPerSum": BLANK,
        "StandSalesRtgPerSum": BLANK,
        "adStandardDuration": BLANK,
    }
    return source_row(**(blank | changes))


def _member(prepared, ordinal: int):
    """The prepared member the declaration at ``ordinal`` produced."""
    member = next(
        item
        for item in prepared.members
        if item.member_id == prepared.members[ordinal].member_id
    )
    assert member.preparation.blank_numeric_cells is not None, (
        "a blank member owes diagnostics"
    )
    return member


def _prepare(tmp_path, member_rows):
    inputs = batch_input(tmp_path, member_rows)
    return inputs, prepare_batch(*inputs, ManagedBatchSettings(chunk_rows=2))


def _diagnostics(member):
    value = member.preparation.blank_numeric_cells
    assert value is not None
    return value.model_dump(mode="json")


# --- Preparation -------------------------------------------------------------


def test_exact_totals_with_bounded_columns_and_samples(tmp_path):
    """Totals stay exact while the samples are capped and flagged as truncated."""
    columns = (
        "RtgPerSum",
        "StandRtgPerSum",
        "SalesRtgPerSum",
        "StandSalesRtgPerSum",
        "adStandardDuration",
    )
    # Four all-blank records, then fifty records each blanking one column.
    rows = [_row() for _ in range(4)]
    rows.extend(source_row(**{column: BLANK}) for column in columns * 10)
    expected_affected = 4 + 50
    expected_cells = 4 * len(columns) + 50

    inputs, result = _prepare(tmp_path, [rows])
    diagnostics = _diagnostics(result.members[0])

    assert diagnostics["affected_rows"] == expected_affected == 54
    assert diagnostics["blank_cells"] == expected_cells == 70
    assert len(diagnostics["samples"]) == 3
    assert diagnostics["details_truncated"] is True
    per_column = {item["header"]: item["count"] for item in diagnostics["columns"]}
    assert per_column == {
        "RtgPerSum": 4 + 10,
        "StandRtgPerSum": 4 + 10,
        "SalesRtgPerSum": 4 + 10,
        "StandSalesRtgPerSum": 4 + 10,
        "adStandardDuration": 4 + 10,
    }
    # Every column fits, so the omitted detail is exactly the extra records.
    assert sum(per_column.values()) == diagnostics["blank_cells"] == 70
    assert [sample["record_ordinal"] for sample in diagnostics["samples"]] == [1, 2, 3]
    assert diagnostics["samples"][0]["columns"] == list(columns)
    assert result.members[0].preparation.counts.source_rows == 54


def test_columns_are_capped_while_totals_stay_exact():
    """Fifty-one blank headers cannot fit in fifty details."""
    from mkobi.models.ingestion_batch import (
        BlankNumericCellColumn,
        BlankNumericCellDiagnostics,
    )

    capped = BlankNumericCellDiagnostics(
        affected_rows=1,
        blank_cells=51,
        columns=tuple(
            BlankNumericCellColumn(header=f"H{index:02d}", count=1)
            for index in range(50)
        ),
        samples=(),
        details_truncated=True,
    )
    assert len(capped.columns) == 50 and capped.details_truncated
    assert capped.blank_cells == 51
    with pytest.raises(ValidationError):
        BlankNumericCellDiagnostics(
            affected_rows=1,
            blank_cells=51,
            columns=tuple(
                BlankNumericCellColumn(header=f"H{index:02d}", count=1)
                for index in range(51)
            ),
            samples=(),
            details_truncated=True,
        )


def test_decimals_that_are_blanklike_but_supplied_are_not_diagnostics(tmp_path):
    """Only a blank declared numeric cell is diagnosed; a supplied zero is not."""
    rows = [
        source_row(RtgPerSum="0", StandRtgPerSum="  ", SalesRtgPerSum="0,0"),
        source_row(),
    ]
    inputs, result = _prepare(tmp_path, [rows])
    diagnostics = _diagnostics(result.members[0])
    assert diagnostics["affected_rows"] == 1
    # The whitespace-only cell is blank by the shared rule; the zeros are not.
    assert diagnostics["blank_cells"] == 1
    assert diagnostics["columns"] == [{"header": "StandRtgPerSum", "count": 1}]
    assert diagnostics["samples"] == [
        {"record_ordinal": 1, "columns": ["StandRtgPerSum"]},
    ]


def _quoted_record(char: str) -> str:
    """One source record with a quoted line break inside a text cell."""
    record = _row()
    record["targetAudience"] = f"Adults{char}with a line break"
    values = ["" if value is None else str(value) for value in record.values()]
    return ";".join(f'"{value}"' if char in value else value for value in values)


def test_quoted_multiline_csv_counts_records_not_physical_lines(tmp_path):
    """A quoted line break inside one record never shifts the one-based ordinal."""
    # The line break sits in a non-required text cell, so the header stays plain
    # while one record spans two physical lines.
    header = ";".join(source_row())
    plain = lambda record: ";".join(
        f'"{record.get(name) or ""}"'
        if name == "targetAudience"
        else str(record.get(name) or "")
        for name in source_row()
    )
    body = "\n".join([
        plain(source_row()),
        plain(_row()),
        _quoted_record("\n"),
        plain(_row(RtgPerSum="5")),
    ])
    payload = (header + "\n" + body + "\n").encode("utf-8")
    assert payload.count(b"\n") == 6, (
        "the fixture spans more physical lines than records"
    )
    admission, claim, staging = _bare_batch(tmp_path, [[source_row()]])
    staging.create_parent(admission.members[0].original_reference).write_bytes(payload)
    result = prepare_batch(
        admission, claim, staging, ManagedBatchSettings(chunk_rows=2)
    )
    diagnostics = _diagnostics(result.members[0])
    assert result.members[0].preparation.counts.source_rows == 4
    assert diagnostics["affected_rows"] == 3
    assert diagnostics["blank_cells"] == 14
    assert [sample["record_ordinal"] for sample in diagnostics["samples"]] == [2, 3, 4]


def _bare_batch(tmp_path, member_rows):
    """A one-member plain-CSV admission whose payload the caller writes."""
    inputs = batch_input(tmp_path, member_rows)
    admission, claim, staging = inputs
    staging.resolve(admission.members[0].original_reference).unlink()
    return admission, claim, staging


def test_multiple_blanks_on_one_record_count_once_per_record(tmp_path):
    """One affected record with four blank cells is 1 record and 4 cells."""
    inputs, result = _prepare(
        tmp_path,
        [
            [
                _row(RtgPerSum=BLANK, sales_blank=None)
                | {
                    "SalesRtgPerSum": BLANK,
                }
            ]
        ],
    )
    diagnostics = _diagnostics(result.members[0])
    assert diagnostics["affected_rows"] == 1
    assert diagnostics["blank_cells"] == 5
    assert len(diagnostics["samples"]) == 1
    assert diagnostics["samples"][0] == {
        "record_ordinal": 1,
        "columns": [
            "RtgPerSum",
            "StandRtgPerSum",
            "SalesRtgPerSum",
            "StandSalesRtgPerSum",
            "adStandardDuration",
        ],
    }


def test_blanks_inside_eligibility_skipped_records_are_counted(tmp_path):
    """A record the eligibility rule drops still carries its diagnostics."""
    rows = [
        source_row(RtgPerSum="7"),
        _row(Competitor="no"),
        _row(Competitor="no", RtgPerSum="3"),
    ]
    inputs, result = _prepare(tmp_path, [rows])
    diagnostics = _diagnostics(result.members[0])
    counts = result.members[0].preparation.counts
    assert diagnostics["affected_rows"] == 2
    assert diagnostics["blank_cells"] == 9
    assert [sample["record_ordinal"] for sample in diagnostics["samples"]] == [2, 3]
    assert (counts.source_rows, counts.eligible_rows, counts.excluded_rows) == (3, 1, 2)


def test_run_without_blanks_reports_no_diagnostics(tmp_path):
    """A clean run publishes no object at all, never an empty one."""
    inputs, result = _prepare(tmp_path, [[source_row(), source_row(RtgPerSum="5")]])
    assert result.members[0].preparation.blank_numeric_cells is None
    assert (
        blank_diagnostics_of(result.members[0].preparation.model_dump(mode="json"))
        is None
    )


@pytest.mark.parametrize(
    "changes",
    [{"adTypeName": BLANK}, {"StandSalesRtgPerSum": "not-a-number"}],
)
def test_non_numeric_blank_and_malformed_number_are_not_diagnostics(tmp_path, changes):
    """Only a blank declared numeric cell is diagnosed; other refusals stay refusals."""
    from mkobi.models.enums import ErrorCode
    from mkobi.utils.exceptions import AppException

    inputs = batch_input(tmp_path, [[source_row(**changes)]])
    with pytest.raises(AppException) as raised:
        prepare_batch(*inputs, ManagedBatchSettings())
    assert raised.value.code == ErrorCode.VALIDATION_ERROR


def test_a_differently_cased_numeric_header_is_refused_not_diagnosed(tmp_path):
    """The diagnostics and the v2 processor share one exact resolution.

    A ``rtgpersum`` header must reach the same verdict in both consumers. The
    preparation path refuses it as a missing required column, exactly as the
    processor's required-header barrier does, instead of silently diagnosing a
    case-folded guess that the processor would never parse.
    """
    from mkobi.models.enums import ErrorCode
    from mkobi.utils.exceptions import AppException

    header = ";".join(source_row(RtgPerSum=BLANK)).replace("RtgPerSum", "rtgpersum")
    body = ";".join(str(source_row(RtgPerSum=BLANK)[name]) for name in source_row())
    admission, claim, staging = _bare_batch(tmp_path, [[source_row()]])
    staging.create_parent(admission.members[0].original_reference).write_text(
        header + "\n" + body + "\n",
        encoding="utf-8",
    )
    with pytest.raises(AppException) as raised:
        prepare_batch(admission, claim, staging, ManagedBatchSettings(chunk_rows=2))
    assert raised.value.code == ErrorCode.VALIDATION_ERROR


# --- Persisted payload and status projection ---------------------------------


def test_preparation_counts_invariant_survives_diagnostics(tmp_path):
    """Diagnostics are a separate counter beside the untouched row accounting."""
    rows = [[_row(), source_row(Competitor="no")], [_row(RtgPerSum="4")]]
    inputs, result = _prepare(tmp_path, rows)
    for member in result.members:
        counts = member.preparation.counts
        assert counts.eligible_rows + counts.excluded_rows == counts.source_rows
        diagnostics = member.preparation.blank_numeric_cells
        if diagnostics is not None:
            assert diagnostics.affected_rows <= counts.source_rows


def _legacy_payload() -> dict[str, int]:
    return {
        "source_rows": 2,
        "eligible_rows": 1,
        "excluded_rows": 1,
        "aggregate_rows": 0,
    }


async def test_status_projects_diagnostics_and_accepts_a_legacy_payload(managed_case):
    """A new wrapper and an older bare-counts row both project without error."""
    maker, service, activated, _ = managed_case

    async with maker() as db:
        batch = await publication.admit(managed_case, [[_row()]])
    run = await publication.run(managed_case, batch)
    assert run.status.value == "completed"
    member = run.members[0]
    assert member.blank_numeric_cells is not None
    assert member.blank_numeric_cells.affected_rows == 1
    assert member.blank_numeric_cells.blank_cells == 5
    assert member.counts.source_rows == member.counts.eligible_rows == 1

    async with maker() as db:
        await db.execute(
            update(IngestionBatchMember)
            .where(IngestionBatchMember.id == member.id)
            .values(counts=_legacy_payload())
        )
        await db.commit()
    legacy = await publication.status_of(managed_case, batch.id)
    assert legacy.members[0].counts.source_rows == 2
    assert legacy.members[0].blank_numeric_cells is None


async def test_member_payload_is_one_object_with_the_two_keys(managed_case):
    """The persisted JSONB carries the wrapper the projection reads back."""
    maker, _, _, _ = managed_case
    batch = await publication.admit(managed_case, [[_row(RtgPerSum=BLANK)]])
    await publication.run(managed_case, batch)
    async with maker() as db:
        stored = await db.scalar(
            select(IngestionBatchMember.counts).where(
                IngestionBatchMember.batch_id == batch.id
            )
        )
    assert set(stored) == {"counts", "blank_numeric_cells"}
    assert stored["counts"]["source_rows"] == 1
    assert stored["blank_numeric_cells"]["affected_rows"] == 1


async def test_diagnostics_survive_a_status_refresh_and_terminal_publication(
    managed_case,
):
    """A second read and the completed state serve the same evidence."""
    maker, service, activated, _ = managed_case
    batch = await publication.admit(managed_case, [[_row()]])
    completed = await publication.run(managed_case, batch)
    first = completed.members[0].blank_numeric_cells
    assert completed.status.value == "completed"
    async with maker() as db:
        refreshed = await service.status(activated.dashboard_id, batch.id, db)
        again = await service.status(activated.dashboard_id, batch.id, db)
    assert refreshed.members[0].blank_numeric_cells == first
    assert again.members[0].blank_numeric_cells == first
    assert first is not None and first.blank_cells == 5


async def test_invalidation_clears_the_member_payload(managed_case):
    """A re-preparation generation nulls counts and its diagnostics together."""
    from sqlalchemy import update

    from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository

    maker, _, _, _ = managed_case
    batch = await publication.admit(managed_case, [[_row()]])
    await publication.run(managed_case, batch)
    async with maker() as db:
        # The completed members are the ones a re-preparation retires.
        await db.execute(
            update(IngestionBatchMember)
            .where(IngestionBatchMember.batch_id == batch.id)
            .values(status=IngestionMemberStatus.PREPARED)
        )
        await IngestionBatchRepository()._invalidate_outputs(batch.id, db)
        await db.commit()
        stored = await db.scalar(
            select(IngestionBatchMember.counts).where(
                IngestionBatchMember.batch_id == batch.id
            )
        )
    assert stored is None
    cleared = await publication.status_of(managed_case, batch.id)
    assert cleared.members[0].blank_numeric_cells is None
    assert cleared.members[0].counts is None


# --- Wire contract -----------------------------------------------------------


class _BlankNumericCellColumn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    header: str
    count: int


class _BlankNumericCellSample(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_ordinal: int
    columns: list[str]


class _BlankNumericCellDiagnostics(BaseModel):
    model_config = ConfigDict(extra="forbid")
    affected_rows: int
    blank_cells: int
    columns: list[_BlankNumericCellColumn]
    samples: list[_BlankNumericCellSample]
    details_truncated: bool


def _chain(value: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = value[key]
    return value


async def test_serialized_route_response_matches_the_frontend_diagnostics_shape(
    managed_case,
):
    """The UI reads exactly these keys; nothing else may appear in the member."""
    maker, service, _, _ = managed_case
    batch = await publication.admit(managed_case, [[_row()]])
    await publication.run(managed_case, batch)

    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(router)

    async def database():
        async with maker() as db:
            yield db

    app.dependency_overrides[get_db_dependency] = database
    app.dependency_overrides[get_ingestion_batch_service] = lambda: service
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(
            f"/dashboards/{batch.dashboard_id}/ingestion-batches/{batch.id}"
        )
    assert response.status_code == 200, response.text
    body = response.json()
    member = body["members"][0]
    assert set(member) == {
        "id",
        "ordinal",
        "filename",
        "extension",
        "status",
        "counts",
        "error",
        "blank_numeric_cells",
    }
    diagnostics = _BlankNumericCellDiagnostics.model_validate(
        member["blank_numeric_cells"]
    )
    assert diagnostics.affected_rows == 1 and diagnostics.blank_cells == 5
    assert body["status"] == "completed"
    # Nothing a client must never receive: no absolute path and no cell content.
    serialized = json.dumps(body)
    assert str(get_config().upload.temp_dir) not in serialized
    assert not re.search(r"[A-Za-z]:\\\\|\\\\\\\\", serialized), (
        "an absolute path leaked"
    )
    # No cell value travels: only header labels and record numbers do.
    for header in (
        "Competitor",
        "researchDate",
        "targetAudience",
        "articleLevel4Name",
        "tvCompanyName",
        "YES",
    ):
        assert header not in json.dumps(member["blank_numeric_cells"])
    assert "2024-01-03" not in json.dumps(member["blank_numeric_cells"])
    # And the batch status model itself round-trips the same payload.
    assert BatchStatus.model_validate(body).members[0].blank_numeric_cells is not None


async def test_blank_member_response_carries_no_cell_value_or_path(managed_case):
    """A malformed value never reaches the wire; only header labels and numbers."""
    maker, service, _, _ = managed_case
    batch = await publication.admit(
        managed_case, [[_row(RtgPerSum=BLANK, targetAudience="Secret audience value")]]
    )
    await publication.run(managed_case, batch)
    async with maker() as db:
        payload = await service.status(batch.dashboard_id, batch.id, db)
    serialized = payload.model_dump_json()
    assert "Secret audience value" not in serialized


@pytest.mark.parametrize("blank", [None, {}])
def test_non_blank_diagnostics_object_is_refused(blank):
    """The closed model refuses an object that omits a required key."""
    from mkobi.models.ingestion_batch import BlankNumericCellDiagnostics

    with pytest.raises(ValidationError):
        BlankNumericCellDiagnostics.model_validate(blank or {"affected_rows": 0})
    with pytest.raises(ValidationError):
        BlankNumericCellDiagnostics.model_validate({
            "affected_rows": 1,
            "blank_cells": 1 - 1 + 0,
            "columns": [],
            "samples": [],
            "details_truncated": False,
            "extra": 1,
        })


async def test_another_user_cannot_read_the_batch_status(managed_case):
    """Status is dashboard-authorised: a foreign actor is refused."""
    from uuid import uuid4

    from sqlalchemy import delete

    from mkobi.utils.exceptions import AppException

    maker, service, activated, config = managed_case
    batch = await publication.admit(managed_case, [[_row()]])
    await publication.run(managed_case, batch)
    other = User(
        id=uuid4(),
        email=f"{uuid4()}@batch.example.com",
        password_hash="unused",
        role=UserRole.VIEWER,
    )
    async with maker() as db:
        db.add(other)
        await db.commit()
    try:
        stranger = IngestionBatchService(ManagedDashboardGuard(other.id), config=config)
        async with maker() as db:
            with pytest.raises(AppException):
                await stranger.status(activated.dashboard_id, batch.id, db)
            await db.rollback()
        # The owner still reads the very same evidence.
        owner = await publication.status_of(managed_case, batch.id)
        assert owner.members[0].blank_numeric_cells is not None
    finally:
        async with maker() as db:
            await db.execute(delete(User).where(User.id == other.id))
            await db.commit()
