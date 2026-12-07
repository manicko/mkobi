"""Logging configuration for the application.

Sets up structured JSON logging with console and optional file handlers.
Provides consistent logging across the application with proper log levels.
"""

import json
import logging
import logging.config
import re
from pathlib import Path
from typing import Any, Final

# The fixed marker that replaces a credential-shaped path segment. A single
# literal, so a reader can grep for the placeholder and so repeated redaction is
# idempotent: the marker itself is replaced by the same marker.
CREDENTIAL_HANDLE_PLACEHOLDER: Final[str] = "[redacted]"

# The credential-shaped route family. The one-time temporary-password handle is
# the final path segment of ``/temp-passwords/<handle>`` on the deprecated GET
# retrieval operation (mounted as ``/api/v1/admin/temp-passwords/<handle>``). The
# rule is anchored on the route family rather than on a value shape, so it does
# not depend on the segment looking numeric or UUID-shaped and it still matches
# when the route does not exist -- an unknown handle that ends in a 404 is
# redacted exactly like a served one. The segment is matched up to the next
# delimiter, so the path prefix, the query string, the HTTP version and the
# status code around it are preserved verbatim.
_TEMP_PASSWORD_PATH_SEGMENT: Final[re.Pattern[str]] = re.compile(
    r"(?P<prefix>/temp-passwords/)(?P<handle>[^/\s\"'?#]+)"
)


def redact_credential_paths(message: str) -> str:
    """Return ``message`` with every temporary-password handle segment redacted.

    Pure function: the same input always produces the same output, non-credential
    paths are returned unchanged, and applying it twice yields the same result as
    applying it once. Only the handle segment of the temporary-password retrieval
    route family is rewritten; every other part of the recorded message (client
    address, method, path prefix, query string, HTTP version, status code) is
    preserved.

    Args:
        message: A formatted log message, typically an access-log line.

    Returns:
        The message with each ``/temp-passwords/<handle>`` segment replaced by
        ``/temp-passwords/[redacted]``.
    """

    def _replace(match: re.Match[str]) -> str:
        return f"{match.group('prefix')}{CREDENTIAL_HANDLE_PLACEHOLDER}"

    return _TEMP_PASSWORD_PATH_SEGMENT.sub(_replace, message)


class CredentialPathRedactionFilter(logging.Filter):
    """Redact credential-shaped path segments from a record before emission.

    The filter rewrites the formatted record message in place and drops the
    formatting arguments once they have been rendered, so both the JSON and the
    standard formatter (and any later handler in the chain) observe the redacted
    text. It never drops a record: :meth:`filter` always returns ``True``.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """Redact ``record`` in place and keep it.

        Args:
            record: The log record about to be emitted.

        Returns:
            Always ``True``; redaction must not suppress a record.
        """
        try:
            message = record.getMessage()
        except (KeyError, TypeError, ValueError):
            # A malformed format/argument pair is the emitter's problem, not the
            # filter's: leave the record untouched rather than raising inside
            # the logging call and hiding the original event.
            return True
        redacted = redact_credential_paths(message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


class JSONFormatter(logging.Formatter):
    """JSON formatter for structured logging."""

    def format(self, record: logging.LogRecord) -> str:
        """Format log record as JSON.

        Args:
            record: Log record to format.

        Returns:
            JSON string with log fields.
        """
        log_record: dict[str, Any] = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "service": "mkobi",
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
        }
        # Add extra fields from record (for structured logging)
        # Extra fields are set via logger.info("msg", extra={"key": "value"})
        if hasattr(record, "__dict__"):
            extra_fields = {
                k: v
                for k, v in record.__dict__.items()
                if k
                not in [
                    "name",
                    "msg",
                    "args",
                    "levelname",
                    "levelno",
                    "pathname",
                    "filename",
                    "module",
                    "exc_info",
                    "exc_text",
                    "stack_info",
                    "lineno",
                    "funcName",
                    "created",
                    "msecs",
                    "relativeCreated",
                    "thread",
                    "threadName",
                    "processName",
                    "process",
                    "message",
                    "asctime",
                ]
            }
            log_record.update(extra_fields)
        if record.exc_info:
            log_record["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_record)


def build_logging_config(
    log_level: str = "INFO",
    log_file: str | None = None,
    json_logging: bool = True,
) -> dict[str, Any]:
    """Build the ``dictConfig`` mapping installed by :func:`setup_logging`.

    Kept separate from the installation call so the configuration -- including
    the credential-path redaction filter attached to every handler -- is
    inspectable without mutating the process-wide logging state.

    Args:
        log_level: Logging level (INFO, WARNING, ERROR). Defaults to "INFO".
        log_file: Optional path to log file. If None, no file handler is added.
        json_logging: If True, use JSON formatting. Otherwise, use standard format.

    Returns:
        A ``logging.config.dictConfig`` mapping.
    """
    # Determine formatter
    if json_logging:
        formatter_name = "json"
        formatters: dict[str, Any] = {
            "json": {
                "()": JSONFormatter,
                "datefmt": "%Y-%m-%d %H:%M:%S",
            },
        }
    else:
        formatter_name = "standard"
        formatters = {
            "standard": {
                "format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
                "datefmt": "%Y-%m-%d %H:%M:%S",
            },
        }

    # Every handler carries the redaction filter, so the format that is actually
    # deployed -- JSON or standard, console or file -- cannot silently skip it.
    handler_filters = ["credential_path_redaction"]

    handlers: dict[str, Any] = {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": formatter_name,
            "level": log_level,
            "stream": "ext://sys.stdout",
            "filters": list(handler_filters),
        },
    }

    if log_file:
        log_path = Path(log_file)
        handlers["file"] = {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(log_path),
            "maxBytes": 10 * 1024 * 1024,  # 10MB
            "backupCount": 5,
            "formatter": formatter_name,
            "level": log_level,
            "encoding": "utf-8",
            "filters": list(handler_filters),
        }

    logging_config: dict[str, Any] = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": formatters,
        "filters": {
            "credential_path_redaction": {
                "()": CredentialPathRedactionFilter,
            },
        },
        "handlers": handlers,
        "loggers": {
            "mkobi": {
                "handlers": list(handlers.keys()),
                "level": log_level,
                "propagate": False,
            },
            "mkobi.api": {
                "handlers": list(handlers.keys()),
                "level": log_level,
                "propagate": False,
            },
            "mkobi.data": {
                "handlers": list(handlers.keys()),
                "level": log_level,
                "propagate": False,
            },
            "mkobi.db": {
                "handlers": list(handlers.keys()),
                "level": log_level,
                "propagate": False,
            },
            "mkobi.services": {
                "handlers": list(handlers.keys()),
                "level": log_level,
                "propagate": False,
            },
            "mkobi.core": {
                "handlers": list(handlers.keys()),
                "level": log_level,
                "propagate": False,
            },
            "mkobi.workers": {
                "handlers": list(handlers.keys()),
                "level": log_level,
                "propagate": False,
            },
            "uvicorn": {
                "handlers": ["console"],
                "level": "INFO",
                "propagate": False,
            },
            "uvicorn.error": {
                "handlers": list(handlers.keys()),
                "level": "WARNING",
                "propagate": False,
            },
            "uvicorn.access": {
                "handlers": ["console"],
                "level": "INFO",
                "propagate": False,
            },
        },
        "root": {
            "handlers": list(handlers.keys()),
            "level": log_level,
        },
    }

    return logging_config


def setup_logging(
    log_level: str = "INFO",
    log_file: str | None = None,
    json_logging: bool = True,
) -> None:
    """Configure application logging.

    Installs the configuration built by :func:`build_logging_config`. Every
    handler -- console and optional rotating file -- carries the
    credential-path redaction filter, and ``uvicorn.access`` is attached to the
    console handler, so the server's own access records are redacted too.

    Args:
        log_level: Logging level (INFO, WARNING, ERROR). Defaults to "INFO".
        log_file: Optional path to log file. If None, no file handler is added.
        json_logging: If True, use JSON formatting. Otherwise, use standard format.
    """
    if log_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    logging.config.dictConfig(
        build_logging_config(
            log_level=log_level,
            log_file=log_file,
            json_logging=json_logging,
        )
    )


def get_logger(name: str) -> logging.Logger:
    """Return a configured logger for the given module.

    Args:
        name: Module name (usually __name__).

    Returns:
        Configured Logger instance.
    """
    # Ensure the name is under mkobi namespace
    if not name.startswith("mkobi."):
        name = f"mkobi.{name}"
    return logging.getLogger(name)
