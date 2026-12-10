"""Tests for credential-handle redaction in the application access log.

The credential-bearing ``GET /api/v1/admin/temp-passwords/{retrieval_token}``
operation used to carry the one-time credential handle in the request line, so
the server's access record would otherwise hold it verbatim for the life of the
log. The operation has been retired (task 287) and the handle is accepted only in
a POST body, so the rule below has no producing route; it is retained as defence
in depth so a replayed legacy request cannot put a handle in the log. The
redaction is a scoped rule over the temporary-password route family: only the
handle segment is replaced, with a fixed marker, and the surrounding client
address, method, path prefix, query string, HTTP version and status code are
preserved.

Two layers are pinned here:

* the pure rewrite (:func:`redact_credential_paths`), so the rule is testable
  without any logging infrastructure, and
* the installed configuration, so the filter is actually attached to the
  handlers that emit access and application records -- console and file, JSON
  and standard.

The rule is route-family based and therefore independent of whether the route
exists: a request for the retired path, which now ends in ``404``, is redacted
exactly like the served one used to be.
"""

from __future__ import annotations

import io
import json
import logging
import logging.config
from pathlib import Path

from mkobi.core.logging_config import (
    CREDENTIAL_HANDLE_PLACEHOLDER,
    CredentialPathRedactionFilter,
    build_logging_config,
    redact_credential_paths,
    setup_logging,
)

# A non-secret fixture marker used in place of a real handle. Nothing in this
# module ever uses a credential, so the marker is safe to publish.
MARKER = "fixtureHandle7c1e9a"

# The retired credential path, as it appears in a uvicorn access record when a
# legacy client replays the request.
RETIRED_PATH = f"/api/v1/admin/temp-passwords/{MARKER}"

# The form uvicorn passes to its access logger: client, method, path, version,
# status. Kept as one constant so the emitted-record tests and the pure-function
# tests describe the same line.
ACCESS_RECORD_FORMAT = '%s - "%s %s HTTP/%s" %d'


def _access_line(path: str, status_code: int, method: str = "GET") -> str:
    """Return the message uvicorn would format for one access record."""
    return ACCESS_RECORD_FORMAT % ("10.0.0.5:51234", method, path, "1.1", status_code)


def _collector(logger_name: str, level: int = logging.DEBUG) -> list[logging.LogRecord]:
    """Attach a collector handler to ``logger_name`` and return its records.

    The application configures every ``mkobi.*`` logger with ``propagate=False``,
    so pytest's root ``caplog`` handler never sees these records; attaching to
    the emitting logger is the project's established capture pattern.
    """
    logger = logging.getLogger(logger_name)
    records: list[logging.LogRecord] = []

    class _Collector(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    collector = _Collector(level=level)
    collector._collector_target = logger  # type: ignore[attr-defined]
    logger.addHandler(collector)
    return records


def _release_collector(logger_name: str) -> None:
    """Detach the collector attached by :func:`_collector`."""
    logger = logging.getLogger(logger_name)
    for handler in list(logger.handlers):
        if getattr(handler, "_collector_target", None) is not None:
            logger.removeHandler(handler)


class TestRedactCredentialPaths:
    """The pure rewrite: scoped, preserving, idempotent."""

    def test_redacts_the_retired_credential_path(self) -> None:
        """The handle is replaced and the rest of the access line is kept."""
        redacted = redact_credential_paths(_access_line(RETIRED_PATH, 200))

        assert MARKER not in redacted
        assert redacted == _access_line(
            f"/api/v1/admin/temp-passwords/{CREDENTIAL_HANDLE_PLACEHOLDER}", 200
        )
        # Method, prefix and status survive verbatim.
        assert "GET" in redacted
        assert "/api/v1/admin/temp-passwords/" in redacted
        assert redacted.endswith(" 200")

    def test_redacts_an_unknown_handle_on_the_404_path(self) -> None:
        """The rule does not depend on the handle existing or the route serving."""
        unknown = "/api/v1/admin/temp-passwords/never-issued-handle"
        redacted = redact_credential_paths(_access_line(unknown, 404))

        assert "never-issued-handle" not in redacted
        assert (
            f"/api/v1/admin/temp-passwords/{CREDENTIAL_HANDLE_PLACEHOLDER}" in redacted
        )
        assert redacted.endswith(" 404")

    def test_preserves_the_query_string(self) -> None:
        """Only the handle segment is rewritten; the query string is untouched."""
        redacted = redact_credential_paths(_access_line(f"{RETIRED_PATH}?trace=1", 200))

        assert MARKER not in redacted
        assert (
            f"/api/v1/admin/temp-passwords/{CREDENTIAL_HANDLE_PLACEHOLDER}?trace=1"
            in (redacted)
        )

    def test_redacts_a_percent_encoded_separator(self) -> None:
        """An encoded separator cannot smuggle a fragment past the rule."""
        redacted = redact_credential_paths(
            _access_line("/api/v1/admin/temp-passwords/fixture%2Fhandle", 200)
        )

        assert "fixture" not in redacted
        assert f"{CREDENTIAL_HANDLE_PLACEHOLDER}" in redacted

    def test_does_not_over_redact_other_paths(self) -> None:
        """An ordinary dashboard path, UUID or numeric, is returned unchanged."""
        for path in (
            "/api/v1/dashboards/3f2a6c1e-4b7d-4e0a-9d2f-8c5b1a7e6f30",
            "/api/v1/dashboards/42",
            "/api/v1/admin/temp-passwords",
        ):
            assert redact_credential_paths(_access_line(path, 200)) == _access_line(
                path, 200
            )

    def test_leaves_a_message_without_a_path_untouched(self) -> None:
        """A plain message has no handle-shaped segment and is unchanged."""
        message = "Admin temp password retrieval succeeded: admin_user_id=abc"

        assert redact_credential_paths(message) == message

    def test_redacts_every_occurrence(self) -> None:
        """Two occurrences in one message are both rewritten."""
        message = f"first {RETIRED_PATH} then /api/v1/admin/temp-passwords/{MARKER}"
        redacted = redact_credential_paths(message)

        assert MARKER not in redacted
        assert redacted.count(CREDENTIAL_HANDLE_PLACEHOLDER) == 2

    def test_is_idempotent(self) -> None:
        """Applying the rule twice changes nothing beyond the first pass."""
        once = redact_credential_paths(_access_line(RETIRED_PATH, 200))

        assert redact_credential_paths(once) == once


class TestCredentialPathRedactionFilter:
    """The filter mutates the record before any formatter sees it."""

    def _record(self, msg: str, args: tuple[object, ...] = ()) -> logging.LogRecord:
        return logging.LogRecord(
            name="uvicorn.access",
            level=logging.INFO,
            pathname=__file__,
            lineno=0,
            msg=msg,
            args=args,
            exc_info=None,
        )

    def test_redacts_a_formatted_record(self) -> None:
        """A uvicorn-shaped record is redacted and keeps its record identity."""
        record = self._record(
            ACCESS_RECORD_FORMAT,
            ("10.0.0.5:51234", "GET", RETIRED_PATH, "1.1", 200),
        )

        assert CredentialPathRedactionFilter().filter(record) is True
        message = record.getMessage()
        assert MARKER not in message
        assert (
            f"/api/v1/admin/temp-passwords/{CREDENTIAL_HANDLE_PLACEHOLDER}" in message
        )
        assert message.endswith(" 200")

    def test_keeps_records_with_non_string_arguments(self) -> None:
        """An integer argument is rendered, not raised on."""
        record = self._record(
            ACCESS_RECORD_FORMAT, ("peer", "POST", RETIRED_PATH, "1.1", 201)
        )

        assert CredentialPathRedactionFilter().filter(record) is True
        assert MARKER not in record.getMessage()
        assert record.getMessage().endswith(" 201")

    def test_keeps_a_malformed_record_without_raising(self) -> None:
        """A broken format/argument pair is left alone; the filter never raises."""
        record = self._record("%d", ("not-a-number",))

        assert CredentialPathRedactionFilter().filter(record) is True
        assert record.msg == "%d"
        assert record.args == ("not-a-number",)

    def test_keeps_an_unrelated_record(self) -> None:
        """A record without a credential path is not rewritten."""
        record = self._record(
            ACCESS_RECORD_FORMAT,
            ("peer", "GET", "/api/v1/dashboards/42", "1.1", 200),
        )

        assert CredentialPathRedactionFilter().filter(record) is True
        assert record.getMessage() == 'peer - "GET /api/v1/dashboards/42 HTTP/1.1" 200'


class TestInstalledLoggingConfiguration:
    """The production configuration attaches the filter to every handler."""

    def test_build_logging_config_attaches_the_filter_to_every_handler(self) -> None:
        """Console and file handlers declare the redaction filter in both formats."""
        for json_logging in (True, False):
            logging_config = build_logging_config(
                log_level="INFO",
                log_file=None,
                json_logging=json_logging,
            )
            assert (
                logging_config["filters"]["credential_path_redaction"]["()"]
                is CredentialPathRedactionFilter
            )
            assert logging_config["handlers"]["console"]["filters"] == [
                "credential_path_redaction"
            ]

            file_config = build_logging_config(
                log_level="INFO",
                log_file="tmp/logs/access.log",
                json_logging=json_logging,
            )
            assert file_config["handlers"]["file"]["filters"] == [
                "credential_path_redaction"
            ]

    def test_live_access_logger_redacts_its_records(self) -> None:
        """``uvicorn.access`` emits redacted lines once the real setup has run."""
        access_logger = logging.getLogger("uvicorn.access")
        original_level = access_logger.level
        setup_logging(log_level="INFO", log_file=None, json_logging=False)
        stream_handler = _first_stream_handler(access_logger)
        buffer = io.StringIO()
        original_stream = stream_handler.stream
        stream_handler.stream = buffer
        try:
            access_logger.setLevel(logging.INFO)
            access_logger.info(
                ACCESS_RECORD_FORMAT, "10.0.0.5:51234", "GET", RETIRED_PATH, "1.1", 200
            )
            access_logger.info(
                ACCESS_RECORD_FORMAT,
                "10.0.0.5:51234",
                "GET",
                "/api/v1/admin/temp-passwords/never-issued-handle",
                "1.1",
                404,
            )
        finally:
            stream_handler.stream = original_stream
            access_logger.setLevel(original_level)
            _restore_application_logging()

        emitted = buffer.getvalue()
        assert MARKER not in emitted
        assert "never-issued-handle" not in emitted
        assert (
            f"/api/v1/admin/temp-passwords/{CREDENTIAL_HANDLE_PLACEHOLDER}" in emitted
        )
        assert " 200" in emitted
        assert " 404" in emitted

    def test_live_file_handler_redacts_json_records(self, tmp_path: Path) -> None:
        """The file handler redacts too, proven through the JSON formatter."""
        log_file = tmp_path / "application.log"
        setup_logging(log_level="INFO", log_file=str(log_file), json_logging=True)
        try:
            logging.getLogger("mkobi.api").info(
                ACCESS_RECORD_FORMAT, "10.0.0.5:51234", "GET", RETIRED_PATH, "1.1", 200
            )
        finally:
            _restore_application_logging()

        payload = json.loads(log_file.read_text(encoding="utf-8").strip())
        assert MARKER not in payload["message"]
        assert (
            f"/api/v1/admin/temp-passwords/{CREDENTIAL_HANDLE_PLACEHOLDER}"
            in payload["message"]
        )


class TestConfiguredRotation:
    """D5: the two rotation settings reach the live handler and bound the family."""

    def test_build_logging_config_uses_the_configured_rotation(self) -> None:
        logging_config = build_logging_config(
            log_level="INFO",
            log_file="tmp/logs/access.log",
            json_logging=False,
            file_max_bytes=123_456,
            file_backup_count=2,
        )

        assert logging_config["handlers"]["file"]["maxBytes"] == 123_456
        assert logging_config["handlers"]["file"]["backupCount"] == 2

    def test_setup_logging_reaches_the_live_handler_and_rolls(
        self, tmp_path: Path
    ) -> None:
        import logging.handlers

        log_file = tmp_path / "application.log"
        try:
            setup_logging(
                log_level="INFO",
                log_file=str(log_file),
                json_logging=False,
                file_max_bytes=200,
                file_backup_count=1,
            )
            handler = next(
                candidate
                for candidate in logging.getLogger("mkobi").handlers
                if isinstance(candidate, logging.handlers.RotatingFileHandler)
            )
            assert handler.maxBytes == 200
            assert handler.backupCount == 1

            logger = logging.getLogger("mkobi.rotation")
            for _ in range(60):
                logger.info("x" * 50)
            handler.flush()
        finally:
            _restore_application_logging()

        family = [path for path in tmp_path.iterdir() if path.is_file()]
        total = sum(path.stat().st_size for path in family)
        # One writer, maxBytes * (backupCount + 1) plus at most one in-flight
        # record that triggered the rollover.
        assert total <= 200 * 2 + 200
        assert (tmp_path / "application.log.1").exists()


def _first_stream_handler(logger: logging.Logger) -> logging.StreamHandler:
    """Return the first stream handler attached to ``logger``."""
    for handler in logger.handlers:
        if isinstance(handler, logging.StreamHandler):
            return handler
    raise AssertionError("uvicorn.access has no stream handler after setup_logging")


def _restore_application_logging() -> None:
    """Reinstall the configuration the application installed at import time."""
    from mkobi.config import get_config

    config = get_config()
    setup_logging(
        log_level=config.log_level,
        log_file=config.log_file,
        json_logging=config.logging.json_logging,
    )
