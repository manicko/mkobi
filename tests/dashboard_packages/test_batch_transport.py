"""Verify unique managed delivery against the actual pinned RQ/Redis transport."""

import asyncio
from uuid import uuid4

import pytest
from rq.job import Job, JobStatus

from mkobi.core import task_queue
from mkobi.models.enums import ErrorCode, IngestionDeliveryStatus as Delivery
from mkobi.models.ingestion_batch import batch_job_id
from mkobi.utils.exceptions import AppException
from tests import test_task_queue as legacy_queue

coherent_config = legacy_queue.coherent_config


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
