"""Code-first classification of upload admission failures.

The upload route maps an exception raised during admission to an
``AppException`` carrying an ``ErrorCode``. A typed ``AppException`` never
reaches ``_handle_value_error``: the route re-raises it with its own code,
detail and headers. The helper classifies only code-less exceptions into the one
generic ``VALIDATION_ERROR`` fallback -- no substring table over exception text
remains (DP-209). The typed cross-boundary agreement is proven at route level in
``tests/test_upload_api.py``.
"""

import pytest

from mkobi.api.routes.upload import _handle_value_error
from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import AppException


class TestUploadValueErrorClassification:
    """The code-less fallback of the upload admission classifier."""

    @pytest.mark.parametrize(
        "error",
        [
            # Code-less exceptions all degrade to the single generic fallback.
            # Message text no longer selects a class: "mime", "size", "rate
            # limit" and "extension" were the retired substring rows.
            pytest.param(
                ValueError("Invalid MIME type"),
                id="value_error_mime_text_not_classified",
            ),
            pytest.param(
                ValueError("Unsupported extension"),
                id="value_error_extension_text_not_classified",
            ),
            pytest.param(
                ValueError("File size exceeds the max allowed"),
                id="value_error_size_text_not_classified",
            ),
            pytest.param(
                ValueError("rate limit reached"),
                id="value_error_rate_limit_text_not_classified",
            ),
            pytest.param(
                ValueError("unidentified problem"),
                id="value_error_generic_fallback",
            ),
        ],
    )
    def test_code_less_failures_degrade_to_the_generic_fallback(self, error):
        """Every code-less failure yields the one generic safe response."""
        with pytest.raises(AppException) as exc_info:
            _handle_value_error(error)

        assert exc_info.value.code == ErrorCode.VALIDATION_ERROR
        # The response detail is the fixed generic sentence, never the
        # exception's text: the text can carry a path or other internal state.
        assert exc_info.value.detail == "Validation error"

    def test_generic_fallback_code_is_an_error_code_member(self):
        """The only code the helper emits can never drift from the enum."""
        with pytest.raises(AppException) as exc_info:
            _handle_value_error(ValueError("unidentified problem"))

        assert exc_info.value.code in set(ErrorCode)
