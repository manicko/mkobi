"""Import-time vocabulary guards for the ErrorCode tables (CQ-105).

``_ERROR_CODE_STATUS_MAP`` and ``_ERROR_CODE_TITLE_MAP`` in
``mkobi.utils.exceptions`` must each key exactly the ``ErrorCode`` member set.
A member missing from either table is silently served a fallback at request
time (HTTP 500 for the status map, the generic ``"Error"`` title for the
titles), which is a deployment-time defect reported as the wrong thing.

These tests pin two properties:

* the shipped invariant holds for the real tables, and
* the guard helper actually detects drift, so the guard is not vacuous.

The second is a direct unit test of ``_assert_error_vocabulary_is_complete``
against a deliberately mismatched table. The helper reads the module-level
tables, so the drift is injected by monkeypatching one of them on the module
and restoring it after the call.
"""

import pytest
from starlette.status import HTTP_503_SERVICE_UNAVAILABLE

from mkobi.models.enums import ErrorCode
from mkobi.utils import exceptions as exceptions_module
from mkobi.utils.exceptions import (
    _ERROR_CODE_STATUS_MAP,
    _ERROR_CODE_TITLE_MAP,
    _assert_error_vocabulary_is_complete,
)


class TestShippedVocabularyInvariant:
    """The shipped tables key exactly the ErrorCode member set."""

    def test_status_map_keys_equal_error_code_set(self):
        assert set(_ERROR_CODE_STATUS_MAP) == set(ErrorCode)

    def test_title_map_keys_equal_error_code_set(self):
        assert set(_ERROR_CODE_TITLE_MAP) == set(ErrorCode)

    def test_guard_passes_on_shipped_tables(self):
        """The import-time guard accepts the tables actually shipped."""
        _assert_error_vocabulary_is_complete()


class TestGuardDetectsDrift:
    """A deliberately mismatched table is detected, not silently accepted."""

    def test_missing_status_mapping_is_detected(self, monkeypatch):
        truncated = dict(_ERROR_CODE_STATUS_MAP)
        removed = next(iter(truncated))
        del truncated[removed]
        monkeypatch.setattr(
            exceptions_module, "_ERROR_CODE_STATUS_MAP", truncated
        )
        with pytest.raises(RuntimeError, match="status map drift"):
            _assert_error_vocabulary_is_complete()

    def test_unexpected_status_key_is_detected(self, monkeypatch):
        extended = dict(_ERROR_CODE_STATUS_MAP)
        extended["NOT_A_REAL_CODE"] = 500  # type: ignore[index]
        monkeypatch.setattr(
            exceptions_module, "_ERROR_CODE_STATUS_MAP", extended
        )
        with pytest.raises(RuntimeError, match="status map drift"):
            _assert_error_vocabulary_is_complete()

    def test_missing_title_mapping_is_detected(self, monkeypatch):
        truncated = dict(_ERROR_CODE_TITLE_MAP)
        removed = next(iter(truncated))
        del truncated[removed]
        monkeypatch.setattr(
            exceptions_module, "_ERROR_CODE_TITLE_MAP", truncated
        )
        with pytest.raises(RuntimeError, match="title map drift"):
            _assert_error_vocabulary_is_complete()


class TestUploadQueueUnavailableContract:
    """The admission-pressure refusal is a stable retryable problem code.

    The gate publishes this contract before it refuses any intake, so the status
    and title are pinned here: a silent re-mapping to 500 or a title change would
    otherwise reach the wire and the generated client unnoticed.
    """

    def test_maps_to_503_service_unavailable(self):
        assert (
            _ERROR_CODE_STATUS_MAP[ErrorCode.UPLOAD_QUEUE_UNAVAILABLE]
            == HTTP_503_SERVICE_UNAVAILABLE
        )

    def test_title_is_stable(self):
        assert (
            _ERROR_CODE_TITLE_MAP[ErrorCode.UPLOAD_QUEUE_UNAVAILABLE]
            == "Upload queue unavailable"
        )


class TestUploadStorageUnavailableContract:
    """The staging-capacity refusal is a stable retryable problem code.

    B09 publishes this contract before any capacity guard raises it, so the
    status and title are pinned here: a silent re-mapping to 500 or a title
    change would otherwise reach the wire and the generated client unnoticed.
    """

    def test_maps_to_503_service_unavailable(self):
        assert (
            _ERROR_CODE_STATUS_MAP[ErrorCode.UPLOAD_STORAGE_UNAVAILABLE]
            == HTTP_503_SERVICE_UNAVAILABLE
        )

    def test_title_is_stable(self):
        assert (
            _ERROR_CODE_TITLE_MAP[ErrorCode.UPLOAD_STORAGE_UNAVAILABLE]
            == "Upload storage unavailable"
        )
