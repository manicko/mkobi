"""Code-first classification of upload failures by the route's error mapper.

The upload route maps an exception raised during admission to an
``AppException`` carrying an ``ErrorCode``. The mapper is type-first: an
exception carrying a usable ``ErrorCode`` is classified by that code, and a
code-less exception degrades to the one generic ``VALIDATION_ERROR`` fallback.
No substring table over exception text remains (DP-209).
"""

import pytest

from mkobi.api.routes.upload import _handle_value_error
from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import AppException
from mkobi.workers.data_worker import _map_processing_error_to_code


class TestUploadValueErrorClassification:
    """Classification of upload admission failures by ``_handle_value_error``."""

    @pytest.mark.parametrize(
        ("error", "expected"),
        [
            # Type-first: an AppException carrying a code is classified by it,
            # even when its message text would have matched a different branch of
            # the retired substring table.
            pytest.param(
                AppException(
                    code=ErrorCode.VALIDATION_ERROR, detail="rate limit details absent"
                ),
                ErrorCode.VALIDATION_ERROR,
                id="app_exception_validation_error_misleading_text",
            ),
            pytest.param(
                AppException(
                    code=ErrorCode.INVALID_FILE_TYPE, detail="exceeds nothing"
                ),
                ErrorCode.INVALID_FILE_TYPE,
                id="app_exception_invalid_file_type_misleading_text",
            ),
            # Typed file codes now decided at the source keep their code through
            # admission.
            pytest.param(
                AppException(code=ErrorCode.FILE_TOO_LARGE, detail="too large"),
                ErrorCode.FILE_TOO_LARGE,
                id="app_exception_file_too_large",
            ),
            pytest.param(
                AppException(
                    code=ErrorCode.FILE_PROCESSING_ERROR, detail="read failed"
                ),
                ErrorCode.FILE_PROCESSING_ERROR,
                id="app_exception_file_processing_error",
            ),
            pytest.param(
                AppException(code=ErrorCode.FILE_UPLOAD_ERROR, detail="missing"),
                ErrorCode.FILE_UPLOAD_ERROR,
                id="app_exception_file_upload_error",
            ),
            # Code-less exceptions all degrade to the single generic fallback.
            # Message text no longer selects a class: "mime", "size", "rate
            # limit" and "extension" were the retired substring rows.
            pytest.param(
                ValueError("Invalid MIME type"),
                ErrorCode.VALIDATION_ERROR,
                id="value_error_mime_text_not_classified",
            ),
            pytest.param(
                ValueError("Unsupported extension"),
                ErrorCode.VALIDATION_ERROR,
                id="value_error_extension_text_not_classified",
            ),
            pytest.param(
                ValueError("File size exceeds the max allowed"),
                ErrorCode.VALIDATION_ERROR,
                id="value_error_size_text_not_classified",
            ),
            pytest.param(
                ValueError("rate limit reached"),
                ErrorCode.VALIDATION_ERROR,
                id="value_error_rate_limit_text_not_classified",
            ),
            pytest.param(
                ValueError("unidentified problem"),
                ErrorCode.VALIDATION_ERROR,
                id="value_error_generic_fallback",
            ),
        ],
    )
    def test_maps_by_code_first_then_generic_fallback(self, error, expected):
        """Every row of the (exception, code) table classifies as expected."""
        with pytest.raises(AppException) as exc_info:
            _handle_value_error(error)
        assert exc_info.value.code == expected

    def test_every_emitted_code_is_a_mapped_error_code_member(self):
        """Classifier output can never drift from the ErrorCode enum."""
        emitted: list[ErrorCode] = []
        for error in [
            AppException(code=ErrorCode.INVALID_FILE_TYPE, detail="x"),
            AppException(code=ErrorCode.FILE_TOO_LARGE, detail="x"),
            AppException(code=ErrorCode.FILE_PROCESSING_ERROR, detail="x"),
            AppException(code=ErrorCode.FILE_UPLOAD_ERROR, detail="x"),
            ValueError("unidentified problem"),
        ]:
            with pytest.raises(AppException) as exc_info:
                _handle_value_error(error)
            emitted.append(exc_info.value.code)
        valid = {code.value for code in ErrorCode}
        assert {code.value for code in emitted} <= valid


class TestOneFailureClassMapsToTheSameCode:
    """DP-209: the admission and background boundaries agree on one code."""

    @pytest.mark.parametrize(
        "code",
        [
            ErrorCode.VALIDATION_ERROR,
            ErrorCode.FILE_TOO_LARGE,
            ErrorCode.INVALID_FILE_TYPE,
            ErrorCode.FILE_PROCESSING_ERROR,
            ErrorCode.FILE_UPLOAD_ERROR,
        ],
    )
    def test_one_failure_class_maps_to_the_same_code_on_both_paths(self, code):
        """A typed source failure carries the same code through both boundaries.

        The source now raises ``AppException`` with its domain code. Because both
        boundaries are type-first, ``_handle_value_error`` (admission) and
        ``_map_processing_error_to_code`` (background) report that one code,
        independent of the detail's wording.
        """
        error = AppException(code=code, detail="a deliberately misleading detail")

        with pytest.raises(AppException) as exc_info:
            _handle_value_error(error)
        admission_code = exc_info.value.code
        background_code = _map_processing_error_to_code(error)

        assert admission_code == code
        assert background_code == code.value
