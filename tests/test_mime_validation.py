"""Tests for server-side MIME type validation.

These tests verify that MIME type detection from file content works correctly
and rejects spoofed Content-Type headers.

Host premise: the suite now runs against libmagic. python-magic is a hard
startup dependency enforced by main.check_dependencies, and no heuristic
fallback exists, so the expected verdicts are the test container's libmagic
verdicts and are not host-dependent.

RESIDUAL VAL-06-012 (recorded here; the plan-side Appendix D entry is written by
the Tech Lead). The MIME admission surface's CLAIM was verified by phase 06, but
phase 06 also preserved a residual: the ADMISSION THRESHOLD itself was
unmeasured. libmagic decides text/csv versus text/plain partly on
newline-termination and a minimum data-record count, and every pre-existing
real-detector buffer sat comfortably ABOVE that boundary (terminated with >= 3
records), so neither side of the threshold was pinned by an assertion. The
boundary buffers in ``TestMimeTypeDetectionFunction`` below pin it:
  - terminated shape:   1 data record -> text/plain (refused); 2 -> text/csv (admitted)
  - unterminated shape: 2 data records -> text/plain (refused); 3 -> text/csv (admitted)
Measured against the test container's libmagic. The coverage question (whether
every admission branch is exercised) belongs to ART-101's remediation; this
module adds no new finding ID.
"""

from pathlib import Path

import pytest


class TestMimeTypeDetectionFunction:
    """Unit tests for detect_mime_type_from_content function."""

    def test_detect_csv_mime(self, tmp_path: Path) -> None:
        """Detect MIME type returns text/csv for valid CSV content."""
        from mkobi.services.file_processing import detect_mime_type_from_content

        csv_file = tmp_path / "test.csv"
        csv_file.write_bytes(b"name,value\nfoo,1\nbar,2\n")

        detected = detect_mime_type_from_content(csv_file)
        assert detected == "text/csv"

    def test_detect_gzip_mime(self, tmp_path: Path) -> None:
        """Detect MIME type returns application/gzip for valid gzip content."""
        from mkobi.services.file_processing import detect_mime_type_from_content

        gz_file = tmp_path / "test.csv.gz"
        gz_file.write_bytes(b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\xff")

        detected = detect_mime_type_from_content(gz_file)
        assert detected == "application/gzip"

    def test_detect_executable_mime(self, tmp_path: Path) -> None:
        """Detect MIME type returns executable type for ELF binary."""
        from mkobi.services.file_processing import detect_mime_type_from_content

        elf_file = tmp_path / "malicious.csv"
        elf_file.write_bytes(b"\x7fELF\x02\x01\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00")

        detected = detect_mime_type_from_content(elf_file)
        # libmagic in the test image reports application/octet-stream for this
        # 16-byte ELF header. The old "executable or octet-stream" allowance was
        # a host-branch allowance with no fallback left to justify it.
        assert detected == "application/octet-stream"

    def test_detect_plain_text_mime(self, tmp_path: Path) -> None:
        """Detect MIME type returns appropriate type for plain text content."""
        from mkobi.services.file_processing import detect_mime_type_from_content

        text_file = tmp_path / "text.csv"
        text_file.write_bytes(b"just some plain text without csv structure")

        detected = detect_mime_type_from_content(text_file)
        # The "application/octet-stream" alternative was the deleted fallback's
        # return and is now unreachable; libmagic reports text/plain.
        assert detected == "text/plain"

    def test_terminated_boundary_one_record_now_admitted_via_structural_fallback(
        self, tmp_path: Path
    ) -> None:
        """Terminated shape at 1 data record: libmagic says text/plain, fallback admits.

        VAL-06-012 boundary buffer, reconciled with ART-101's remediation.
        libmagic still reports text/plain for ``b"name,value\\nfoo,1\\n"`` (the
        residual threshold this module pins is unchanged), but the structural
        fallback in ``validate_mime_type`` re-checks it with Polars and admits it
        as TEXT_CSV because it parses to >= 2 comma-separated columns.
        """
        from mkobi.models.enums import MimeTypeEnum
        from mkobi.services.file_processing import (
            detect_mime_type_from_content,
            validate_mime_type,
        )

        csv_file = tmp_path / "one_record.csv"
        csv_file.write_bytes(b"name,value\nfoo,1\n")

        assert detect_mime_type_from_content(csv_file) == "text/plain"
        assert validate_mime_type(csv_file) == MimeTypeEnum.TEXT_CSV

    def test_terminated_boundary_two_records_admitted(self, tmp_path: Path) -> None:
        """Terminated shape at 2 data records sits AT the boundary (admitted).

        VAL-06-012 boundary buffer. One more terminated record than the refused
        case above flips libmagic to text/csv, so the real admission path admits
        it. Together the pair pins the terminated threshold exactly.
        """
        from mkobi.models.enums import MimeTypeEnum
        from mkobi.services.file_processing import (
            detect_mime_type_from_content,
            validate_mime_type,
        )

        csv_file = tmp_path / "two_records.csv"
        csv_file.write_bytes(b"name,value\nfoo,1\nbar,2\n")

        assert detect_mime_type_from_content(csv_file) == "text/csv"
        assert validate_mime_type(csv_file) == MimeTypeEnum.TEXT_CSV

    def test_unterminated_boundary_two_records_now_admitted_via_structural_fallback(
        self, tmp_path: Path
    ) -> None:
        """Unterminated shape at 2 data records: libmagic says text/plain, fallback admits.

        VAL-06-012 boundary buffer, reconciled with ART-101's remediation.
        libmagic still reports text/plain without a trailing newline, but the
        structural fallback admits it as TEXT_CSV (>= 2 comma-separated columns).
        """
        from mkobi.models.enums import MimeTypeEnum
        from mkobi.services.file_processing import (
            detect_mime_type_from_content,
            validate_mime_type,
        )

        csv_file = tmp_path / "unterminated_two.csv"
        csv_file.write_bytes(b"name,value\nfoo,1\nbar,2")

        assert detect_mime_type_from_content(csv_file) == "text/plain"
        assert validate_mime_type(csv_file) == MimeTypeEnum.TEXT_CSV

    def test_comma_free_plain_text_still_refused(self, tmp_path: Path) -> None:
        """A comma-free text/plain buffer is still refused (the gate is not loosened).

        ART-101 regression. The structural fallback only admits input that
        parses to >= 2 comma-separated columns. A plain-prose buffer with no
        commas parses to one column, so it stays a refusal and escapes as
        ``AppException(ErrorCode.INVALID_FILE_TYPE)`` — preserving the deliberate
        "plain text without csv structure" rejection.
        """
        from mkobi.models.enums import ErrorCode
        from mkobi.services.file_processing import validate_mime_type
        from mkobi.utils.exceptions import AppException

        csv_file = tmp_path / "plain_text.csv"
        csv_file.write_bytes(b"hello world\nfoo bar\nbaz qux\n")

        with pytest.raises(AppException) as exc_info:
            validate_mime_type(csv_file)
        assert exc_info.value.code == ErrorCode.INVALID_FILE_TYPE

    def test_unterminated_boundary_three_records_admitted(self, tmp_path: Path) -> None:
        """Unterminated shape at 3 data records sits AT the boundary (admitted).

        VAL-06-012 boundary buffer. One more unterminated record than the refused
        case above flips libmagic to text/csv, so the real admission path admits
        it. Together the pair pins the unterminated threshold exactly.
        """
        from mkobi.models.enums import MimeTypeEnum
        from mkobi.services.file_processing import (
            detect_mime_type_from_content,
            validate_mime_type,
        )

        csv_file = tmp_path / "unterminated_three.csv"
        csv_file.write_bytes(b"name,value\nfoo,1\nbar,2\nbaz,3")

        assert detect_mime_type_from_content(csv_file) == "text/csv"
        assert validate_mime_type(csv_file) == MimeTypeEnum.TEXT_CSV


class TestValidateMimeType:
    """Unit tests for validate_mime_type function.

    ``validate_mime_type`` returns the detector's admitted verdict (D-06-P = (a)):
    the caller derives the stored extension from it. A disallowed verdict escapes
    as ``AppException(ErrorCode.INVALID_FILE_TYPE)``, the project's own error type.
    """

    def test_validate_csv_mime_passes(
        self, tmp_path: Path, valid_csv_content: bytes
    ) -> None:
        """validate_mime_type should pass and return the detected CSV MIME type."""
        from mkobi.models.enums import MimeTypeEnum
        from mkobi.services.file_processing import validate_mime_type

        csv_file = tmp_path / "test.csv"
        csv_file.write_bytes(valid_csv_content)

        # Should not raise; the return is the verdict the naming rule consumes.
        detected = validate_mime_type(csv_file)
        assert detected == MimeTypeEnum.TEXT_CSV

    def test_validate_gzip_mime_passes(self, tmp_path: Path) -> None:
        """validate_mime_type should pass and return a gzip MIME type."""
        from mkobi.models.enums import MimeTypeEnum
        from mkobi.services.file_processing import validate_mime_type

        gz_file = tmp_path / "test.csv.gz"
        gz_file.write_bytes(b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\xff")

        # Should not raise; both gzip members map to .csv.gz.
        detected = validate_mime_type(gz_file)
        assert detected in (
            MimeTypeEnum.APPLICATION_GZIP,
            MimeTypeEnum.APPLICATION_X_GZIP,
        )

    def test_validate_invalid_mime_raises(self, tmp_path: Path) -> None:
        """validate_mime_type should raise AppException(INVALID_FILE_TYPE)."""
        from mkobi.models.enums import ErrorCode
        from mkobi.services.file_processing import validate_mime_type
        from mkobi.utils.exceptions import AppException

        elf_file = tmp_path / "malicious.csv"
        elf_file.write_bytes(b"\x7fELF\x02\x01\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00")

        with pytest.raises(AppException) as exc_info:
            validate_mime_type(elf_file)
        assert exc_info.value.code == ErrorCode.INVALID_FILE_TYPE
        assert "Detected MIME type" in exc_info.value.detail


class TestConfiguredCsvSeparator:
    def test_small_semicolon_csv_uses_explicit_trusted_separator(self, tmp_path):
        from mkobi.services.file_processing import validate_file

        path = tmp_path / "small.csv"
        path.write_text("field;value\nalpha;beta\n", encoding="utf-8")
        size, mime = validate_file(
            path, "small.csv", "image/png", 1024, csv_separator=";"
        )
        assert size > 0 and mime.extension.value == "csv"

    def test_plain_single_column_is_still_refused(self, tmp_path):
        from mkobi.services.file_processing import validate_file
        from mkobi.utils.exceptions import AppException

        path = tmp_path / "spoof.csv"
        path.write_text("plain text without delimiters\n", encoding="utf-8")
        with pytest.raises(AppException):
            validate_file(path, "spoof.csv", "text/csv", 1024, csv_separator=";")
