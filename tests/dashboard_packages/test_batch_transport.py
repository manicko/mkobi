"""Verify managed batch transports: unique RQ delivery and the bounded admission body."""

import asyncio
import json
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from rq.job import Job, JobStatus
from sqlalchemy import select
from starlette.requests import Request

from mkobi.api.deps import get_db_dependency, get_ingestion_batch_service
from mkobi.api.routes.ingestion_batches import (
    ADMISSION_TOO_LARGE_DETAIL,
    AdmissionJsonGuardRoute,
    router,
)
from mkobi.core import task_queue
from mkobi.db.models.user import User
from mkobi.models.enums import ErrorCode, IngestionDeliveryStatus as Delivery
from mkobi.models.ingestion_admission_limits import (
    ADMISSION_JSON_CEILING_BYTES,
    DERIVED_MAX_DESCRIPTOR_COUNT,
    admission_json_budget,
    admission_json_requirement,
)
from mkobi.models.ingestion_batch import BATCH_FILENAME_MAX_CHARS, batch_job_id
from mkobi.utils.exceptions import AppException, add_exception_handlers
from tests import test_task_queue as legacy_queue
from tests.dashboard_packages import test_batch_publication as publication
from tests.dashboard_packages.test_batch_preparation import input_bytes
from tests.dashboard_packages.test_theiss_preprocessing import source_row

coherent_config = legacy_queue.coherent_config
managed_case = publication.managed_case
package_env = publication.package_env


@pytest.fixture
async def delivery_case(coherent_config):
    batch_id = uuid4()
    job_id = batch_job_id(batch_id, 1)
    queue = task_queue.get_rq_queue()
    try:
        yield batch_id, job_id, queue
    finally:
        queue.remove(job_id)
        if queue.connection.exists(Job.key_for(job_id)):
            Job.fetch(job_id, connection=queue.connection).delete()


async def test_real_redis_unique_concurrent_delivery_and_explicit_timeout(
    delivery_case,
):
    batch_id, job_id, queue = delivery_case
    missing = await task_queue.inspect_batch_delivery(batch_id, 1, job_id)
    assert missing.status == Delivery.MISSING
    observations = await asyncio.gather(
        *(task_queue.ensure_batch_delivery(batch_id, 1, job_id, 900) for _ in range(6))
    )
    assert all(o.status == Delivery.PENDING for o in observations)
    assert queue.job_ids.count(job_id) == 1
    job = Job.fetch(job_id, connection=queue.connection)
    assert job.func_name == task_queue.BATCH_WORKER_FUNCTION
    assert job.args == (str(batch_id), 1) and job.kwargs == {}
    assert (
        job.timeout == task_queue.managed_delivery_timeout(900)
        and job.origin == task_queue.DEFAULT_QUEUE_NAME
    )
    for status, expected in (
        (JobStatus.STARTED, Delivery.RUNNING),
        (JobStatus.FINISHED, Delivery.TERMINAL),
        (JobStatus.FAILED, Delivery.TERMINAL),
        (JobStatus.CANCELED, Delivery.TERMINAL),
        (JobStatus.DEFERRED, Delivery.PENDING),
        (JobStatus.SCHEDULED, Delivery.PENDING),
    ):
        job.set_status(status)
        assert (
            await task_queue.inspect_batch_delivery(batch_id, 1, job_id)
        ).status == expected
        assert (
            await task_queue.ensure_batch_delivery(batch_id, 1, job_id, 900)
        ).status == expected


@pytest.mark.parametrize("mismatch", ["function", "arguments", "queue"])
async def test_duplicate_identity_mismatch_never_reports_success(
    delivery_case, mismatch
):
    batch_id, job_id, queue = delivery_case
    function = (
        "builtins.len" if mismatch == "function" else task_queue.BATCH_WORKER_FUNCTION
    )
    arguments = (str(uuid4()), 1) if mismatch == "arguments" else (str(batch_id), 1)
    job = queue.enqueue(function, *arguments, job_id=job_id)
    if mismatch == "queue":
        job.origin = "foreign-queue"
        job.save()
    with pytest.raises(AppException) as raised:
        await task_queue.ensure_batch_delivery(batch_id, 1, job_id, 900)
    assert raised.value.code == ErrorCode.INVALID_TRANSITION
    assert queue.job_ids.count(job_id) == 1


async def test_unknown_state_and_broker_outage_are_not_missing(
    delivery_case, monkeypatch
):
    batch_id, job_id, queue = delivery_case
    queue.enqueue(task_queue.BATCH_WORKER_FUNCTION, str(batch_id), 1, job_id=job_id)
    with monkeypatch.context() as scoped:
        scoped.setattr(Job, "get_status", lambda *args, **kwargs: JobStatus.CREATED)
        with pytest.raises(AppException) as unknown:
            await task_queue.inspect_batch_delivery(batch_id, 1, job_id)
        assert unknown.value.code == ErrorCode.FILE_PROCESSING_ERROR

    def unavailable():
        raise ConnectionError("sensitive-broker-address")

    with monkeypatch.context() as scoped:
        scoped.setattr(task_queue, "get_rq_queue", unavailable)
        with pytest.raises(AppException) as outage:
            await task_queue.ensure_batch_delivery(batch_id, 1, job_id, 900)
        assert "sensitive" not in outage.value.detail
        assert outage.value.code == ErrorCode.FILE_PROCESSING_ERROR


async def test_invalid_id_or_timeout_never_reaches_transport(monkeypatch):
    def forbidden():
        pytest.fail("Invalid options reached Redis")

    monkeypatch.setattr(task_queue, "get_rq_queue", forbidden)
    batch_id = uuid4()
    with pytest.raises(AppException):
        await task_queue.ensure_batch_delivery(batch_id, 1, "foreign", 900)
    with pytest.raises(AppException):
        await task_queue.ensure_batch_delivery(
            batch_id, 1, batch_job_id(batch_id, 1), 0
        )


# ---------------------------------------------------------------------------
# Admission JSON byte guard (task 218)
#
# FastAPI decodes the JSON body before it solves dependencies, so the bound has
# to run inside the route handler. "Refused before the parser" is proven by
# instrumenting the parser entry (``Request.json``), never by timing.
# ---------------------------------------------------------------------------

#: The one route the guard is attached to, as declared on the prefixed router.
GUARDED_PATH = "/dashboards/{dashboard_id}/ingestion-batches"

#: A supplementary code point: six JSON-escaped ASCII bytes per surrogate half.
SUPPLEMENTARY = "\U0001F4C4"


@pytest.fixture
async def admission_case(managed_case, monkeypatch):
    """Mount the ingestion router over the case's service and raised policy.

    The guard resolves the same cached settings the service factory defaults to,
    and this case drives the service with an explicit copy, so the route module
    is pointed at that copy instead of the process singleton.
    """
    maker, service, activated, config = managed_case
    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(router)

    async def database():
        async with maker() as db:
            await db.scalar(
                select(User.id).where(User.id == service.guard.actor_user_id)
            )
            yield db

    app.dependency_overrides[get_db_dependency] = database
    app.dependency_overrides[get_ingestion_batch_service] = lambda: service
    monkeypatch.setattr("mkobi.api.routes.ingestion_batches.get_config", lambda: config)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client, app, f"/dashboards/{activated.dashboard_id}", config


@pytest.fixture
def parser_entry(monkeypatch):
    """Fail the test the moment FastAPI reaches JSON decoding."""

    async def forbidden(self):
        raise AssertionError("the admission guard must refuse before JSON decoding")

    monkeypatch.setattr(Request, "json", forbidden)


def _record_json(monkeypatch) -> list[Any]:
    """Record every JSON document FastAPI decodes, without changing decoding."""
    seen: list[Any] = []
    original = Request.json

    async def recording(self):
        document = await original(self)
        seen.append(document)
        return document

    monkeypatch.setattr(Request, "json", recording)
    return seen


async def _deliver(app, path: str, *, headers, chunks):
    """Deliver one POST over raw ASGI, emitting one ``http.request`` per chunk.

    Returns the response status, its headers, its body, and the chunks the
    application actually pulled from ``receive``, so "refused early" is an
    observed fact rather than a timing claim.
    """
    pending = list(chunks)
    delivered: list[bytes] = []

    async def receive():
        if not pending:
            return {"type": "http.disconnect"}
        chunk = pending.pop(0)
        delivered.append(chunk)
        return {"type": "http.request", "body": chunk, "more_body": bool(pending)}

    sent: list[dict[str, Any]] = []

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [
            (name.lower().encode(), value.encode()) for name, value in headers.items()
        ],
        "client": ("127.0.0.1", 54321),
        "server": ("testserver", 80),
    }
    await app(scope, receive, send)
    start = next(item for item in sent if item["type"] == "http.response.start")
    body = b"".join(
        item.get("body", b"")
        for item in sent
        if item["type"] == "http.response.body"
    )
    response_headers = {
        name.decode().lower(): value.decode() for name, value in start["headers"]
    }
    return start["status"], response_headers, body, delivered


def test_admission_envelope_arithmetic_is_pinned_to_the_descriptor_contract():
    assert BATCH_FILENAME_MAX_CHARS == 255
    assert admission_json_budget(64) == 204096
    assert admission_json_budget(500) == 1594064
    assert admission_json_budget(501) == 1597252
    assert admission_json_requirement(658) > ADMISSION_JSON_CEILING_BYTES
    assert admission_json_budget(658) == ADMISSION_JSON_CEILING_BYTES
    assert DERIVED_MAX_DESCRIPTOR_COUNT == 657
    assert (
        admission_json_requirement(DERIVED_MAX_DESCRIPTOR_COUNT)
        <= ADMISSION_JSON_CEILING_BYTES
    )
    assert (
        admission_json_requirement(DERIVED_MAX_DESCRIPTOR_COUNT + 1)
        > ADMISSION_JSON_CEILING_BYTES
    )


async def test_long_supplementary_filenames_fit_the_envelope_at_policy_500(
    admission_case, monkeypatch
):
    client, _, base, config = admission_case
    config.managed_batch.max_members = 500
    longest = SUPPLEMENTARY * (BATCH_FILENAME_MAX_CHARS - len(".csv")) + ".csv"
    payload = json.dumps(
        {"members": [{"filename": longest, "extension": "csv"} for _ in range(500)]}
    ).encode()
    assert len(longest) == BATCH_FILENAME_MAX_CHARS
    # The escaped supplementary code points are why the per-member allowance is
    # twelve bytes per character: this document is far past a raw UTF-8 budget.
    assert len(payload) > admission_json_budget(64)
    assert len(payload) <= admission_json_budget(500)
    decoded = _record_json(monkeypatch)

    response = await client.post(
        base + "/ingestion-batches",
        content=payload,
        headers={"content-type": "application/json"},
    )

    assert response.status_code != 413, response.text
    assert len(decoded) == 1, "the whole document must reach the parser"
    assert [
        len(member["filename"]) for member in decoded[0]["members"]
    ] == [BATCH_FILENAME_MAX_CHARS] * 500
    assert decoded[0]["members"][0]["filename"] == longest


async def test_501_short_names_still_fit_the_byte_budget(admission_case, monkeypatch):
    client, _, base, config = admission_case
    config.managed_batch.max_members = 501
    payload = json.dumps(
        {
            "members": [
                {"filename": f"member{index}.csv", "extension": "csv"}
                for index in range(501)
            ]
        }
    ).encode()
    assert len(payload) <= admission_json_budget(501)
    decoded = _record_json(monkeypatch)

    response = await client.post(
        base + "/ingestion-batches",
        content=payload,
        headers={"content-type": "application/json"},
    )

    assert response.status_code != 413, response.text
    assert len(decoded) == 1
    assert len(decoded[0]["members"]) == 501


async def test_accepted_create_still_returns_201(admission_case):
    client, _, base, _ = admission_case

    created = await client.post(
        base + "/ingestion-batches",
        json={"members": [{"filename": "small.csv", "extension": "csv"}]},
    )

    assert created.status_code == 201, created.text
    assert [member["filename"] for member in created.json()["members"]] == [
        "small.csv"
    ]


async def test_declared_oversized_length_is_refused_before_any_body(
    admission_case, parser_entry
):
    _, app, base, config = admission_case
    budget = admission_json_budget(config.managed_batch.max_members)

    status, headers, body, delivered = await _deliver(
        app,
        base + "/ingestion-batches",
        headers={
            "content-type": "application/json",
            "content-length": str(budget + 1),
        },
        chunks=[b"{}"],
    )

    assert status == 413
    assert headers["content-type"] == "application/problem+json"
    problem = json.loads(body)
    assert problem["status"] == 413
    assert problem["code"] == ErrorCode.FILE_TOO_LARGE
    assert problem["detail"] == ADMISSION_TOO_LARGE_DETAIL
    assert delivered == [], "a declared oversized length must refuse before any read"


async def test_chunked_overflow_is_refused_before_json_decode(
    admission_case, parser_entry
):
    _, app, base, config = admission_case
    budget = admission_json_budget(config.managed_batch.max_members)
    chunk = b"x" * budget

    status, _headers, body, delivered = await _deliver(
        app,
        base + "/ingestion-batches",
        headers={
            "content-type": "application/json",
            "transfer-encoding": "chunked",
        },
        chunks=[chunk, chunk, chunk],
    )

    assert status == 413, "a chunked body declares no length and must be counted"
    assert len(delivered) == 2, "the guard stops at the first chunk past the budget"
    assert json.loads(body)["code"] == ErrorCode.FILE_TOO_LARGE


async def test_misleading_content_length_cannot_deliver_an_oversized_body(
    admission_case, parser_entry
):
    _, app, base, config = admission_case
    budget = admission_json_budget(config.managed_batch.max_members)

    status, _headers, _body, delivered = await _deliver(
        app,
        base + "/ingestion-batches",
        headers={"content-type": "application/json", "content-length": "2"},
        chunks=[b"x" * (budget + 1)],
    )

    assert status == 413
    assert len(delivered) == 1


async def test_body_exactly_at_the_budget_reaches_the_parser(
    admission_case, monkeypatch
):
    _, app, base, config = admission_case
    budget = admission_json_budget(config.managed_batch.max_members)
    decoded = _record_json(monkeypatch)

    status, _headers, body, delivered = await _deliver(
        app,
        base + "/ingestion-batches",
        headers={"content-type": "application/json"},
        chunks=[b"x" * budget],
    )

    assert status == 422, body
    assert len(delivered) == 1
    assert decoded == [], "the boundary body is decoded (and rejected) by the parser"
    assert json.loads(body)["code"] == ErrorCode.VALIDATION_ERROR


def test_guard_is_attached_to_the_create_route_alone():
    guarded = [
        route for route in router.routes if isinstance(route, AdmissionJsonGuardRoute)
    ]

    assert [route.path for route in guarded] == [GUARDED_PATH]
    assert guarded[0].methods == {"POST"}


async def test_member_upload_is_outside_the_json_guard(admission_case):
    client, _, base, config = admission_case
    created = await client.post(
        base + "/ingestion-batches",
        json={"members": [{"filename": "padded.csv", "extension": "csv"}]},
    )
    assert created.status_code == 201, created.text
    value = created.json()
    member = f"{base}/ingestion-batches/{value['id']}/members/{value['members'][0]['id']}"
    budget = admission_json_budget(config.managed_batch.max_members)
    payload = input_bytes([source_row() for _ in range(2000)])
    assert len(payload) > budget, "the upload must exceed the admission byte budget"

    uploaded = await client.put(
        member, files={"file": ("padded.csv", payload, "text/csv")}
    )

    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["uploaded_members"] == 1
