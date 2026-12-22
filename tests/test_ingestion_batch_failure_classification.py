"""Pure classification contract for managed ingestion batch failure handling.

The worker's exception handler decides whether a stopped execution is its own
managed deadline. These tests pin the asyncio overlap case: an external
``CancelledError`` is never the deadline even when the owned ``asyncio.Timeout``
scope reports ``expired()``.
"""

from __future__ import annotations

import asyncio

import pytest

from mkobi.utils.exceptions import AppException
from mkobi.workers.ingestion_batch_worker import classify_failure


def test_external_cancellation_is_external_even_when_the_scope_expired() -> None:
    # Overlap: scope.expired() is true in EXPIRING/EXPIRED, but an external
    # cancellation makes the scope decline conversion to TimeoutError. The
    # pre-fix predicate treated this case as the deadline when the deadline had
    # passed; the fixed predicate always classifies it as external.
    for scope_expired in (False, True):
        for deadline, now in ((None, 50.0), (100.0, 50.0), (100.0, 150.0)):
            result = classify_failure(
                asyncio.CancelledError(),
                scope_expired=scope_expired,
                deadline=deadline,
                now=now,
            )
            assert result.external_cancel is True, (scope_expired, deadline, now)
            assert result.deadline_expired is False, (scope_expired, deadline, now)


@pytest.mark.parametrize(
    ("scope_expired", "deadline", "now", "expected_deadline"),
    [
        (True, 100.0, 150.0, True),
        (True, None, 50.0, True),
        (True, 100.0, 50.0, True),
        (False, 100.0, 150.0, True),
        (False, 100.0, 50.0, False),
        (False, None, 50.0, False),
    ],
)
def test_timeout_error_classification_preserves_the_owned_deadline(
    scope_expired: bool,
    deadline: float | None,
    now: float,
    expected_deadline: bool,
) -> None:
    result = classify_failure(
        TimeoutError(),
        scope_expired=scope_expired,
        deadline=deadline,
        now=now,
    )
    assert result.external_cancel is False
    assert result.deadline_expired is expected_deadline


@pytest.mark.parametrize(
    ("scope_expired", "deadline", "now", "expected_deadline"),
    [
        (False, 100.0, 50.0, False),
        (False, 100.0, 150.0, True),
        (True, None, 50.0, False),
        (True, 100.0, 150.0, True),
    ],
)
def test_unrelated_application_failure_keeps_the_existing_deadline_fallback(
    scope_expired: bool,
    deadline: float | None,
    now: float,
    expected_deadline: bool,
) -> None:
    result = classify_failure(
        AppException(detail="unrelated processing failure"),
        scope_expired=scope_expired,
        deadline=deadline,
        now=now,
    )
    assert result.external_cancel is False
    assert result.deadline_expired is expected_deadline
