"""Logging configuration for the application and the deployed migrate CLI.

Sets up structured JSON logging with console and optional file handlers.
Provides consistent logging across the application with proper log levels.
The API process and the RQ worker write their events to stdout; the deployed
Alembic CLI opts into the same configuration with a stderr handler, so its
events never mix with the SQL an offline run renders to stdout.
"""

import json
import logging
import logging.config
import os
import re
from pathlib import Path
from typing import Any, Final

# The fixed marker that replaces a credential-shaped path segment. A single
# literal, so a reader can grep for the placeholder and so repeated redaction is
# idempotent: the marker itself is replaced by the same marker.
CREDENTIAL_HANDLE_PLACEHOLDER: Final[str] = "[redacted]"

# The credential-shaped route family. The one-time temporary-password handle used
# to be the final path segment of ``/temp-passwords/<handle>`` on the retired
# credential-bearing GET (mounted as ``/api/v1/admin/temp-passwords/<handle>``).
# That operation no longer exists -- the handle travels only in a request body --
# so this rule has no producing route. It is kept as defence in depth: a caller
# that reproduces the legacy request still gets a 404, and if any future surface
# ever puts a handle back into the request line the log stays clean. The rule is
# anchored on the route family rather than on a value shape, so it does not
# depend on the segment looking numeric or UUID-shaped, and it matches whether or
# not the route exists. The segment is matched up to the next delimiter, so the
# path prefix, the query string, the HTTP version and the status code around it
# are preserved verbatim.
_TEMP_PASSWORD_PATH_SEGMENT: Final[re.Pattern[str]] = re.compile(
    r"(?P<prefix>/temp-passwords/)(?P<handle>[^/\s\"'?#]+)"
)

STDOUT_STREAM: Final = "ext://sys.stdout"
STDERR_STREAM: Final = "ext://sys.stderr"

# The rotation shape a process uses when no configured value is supplied. These
# are the literals that used to be hardcoded in the file handler; the settings
# (``LOGGING__FILE_MAX_BYTES`` / ``LOGGING__FILE_BACKUP_COUNT``) default to the
# same numbers, so an operator who sets nothing keeps today's behaviour.
DEFAULT_FILE_MAX_BYTES: Final = 10 * 1024 * 1024
DEFAULT_FILE_BACKUP_COUNT: Final = 5

# Service label the API process and the RQ worker write to every JSON event.
DEFAULT_SERVICE_NAME: Final = "mkobi"

# The deployed ``migrate`` service sets this explicit marker to opt into the
# application's logging configuration. It is deliberately not a ``LOGGING__*``
# key: those values are also present in the app and worker services, whose
# in-process migrations (``DatabaseStarter`` -> ``alembic.command``) re-enter
# ``alembic/env.py`` and must keep the logging they already configured.
MIGRATE_LOGGING_OPT_IN_ENV: Final = "MKOBI_MIGRATE_STRUCTURED_LOGGING"
MIGRATE_LOG_LEVEL_ENV: Final = "LOGGING__LEVEL"
MIGRATE_JSON_LOGGING_ENV: Final = "LOGGING__JSON_LOGGING"
MIGRATE_SERVICE_NAME: Final = "migrate"

_TRUE_ENV_VALUES: Final = frozenset({"1", "true", "yes", "on"})
_FALSE_ENV_VALUES: Final = frozenset({"0", "false", "no", "off"})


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

    def __init__(
        self,
        *args: Any,
        service: str = DEFAULT_SERVICE_NAME,
        revision: str | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize the formatter.

        Args:
            *args: Positional arguments forwarded to ``logging.Formatter``.
            service: Service label written to every event. The API process and
                the worker use ``"mkobi"``; the deployed migration CLI uses
                ``"migrate"``.
            revision: Optional bounded deployment revision identity written to
                every event as ``deployed_revision``. ``None`` omits the field.
            **kwargs: Keyword arguments forwarded to ``logging.Formatter``.
        """
        super().__init__(*args, **kwargs)
        self._service = service
        self._revision = revision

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
            "service": self._service,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
        }
        if self._revision is not None:
            # Constant deployment context: one bounded identity on every
            # structured event, correlated with the build-info gauge and the
            # admin /health/detailed revision field.
            log_record["deployed_revision"] = self._revision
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
                    # The event's logger name is authoritative, so an ``extra``
                    # value cannot replace it.
                    "logger",
                ]
            }
            log_record.update(extra_fields)
        if record.exc_info:
            log_record["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_record)


def parse_env_flag(name: str, *, default: bool) -> bool:
    """Read a boolean environment value without constructing ``Settings``.

    Args:
        name: Environment variable name.
        default: Value returned when the variable is unset.

    Returns:
        The parsed boolean.

    Raises:
        ValueError: If the variable is set to a value that is not a boolean.
    """
    raw = os.environ.get(name)
    if raw is None:
        return default
    normalized = raw.strip().lower()
    if normalized in _TRUE_ENV_VALUES:
        return True
    if normalized in _FALSE_ENV_VALUES:
        return False
    raise ValueError(f"{name} must be a boolean value, got {raw!r}")


def build_logging_config(
    log_level: str = "INFO",
    log_file: str | None = None,
    json_logging: bool = True,
    *,
    stream: str = STDOUT_STREAM,
    service: str = DEFAULT_SERVICE_NAME,
    revision: str | None = None,
    file_max_bytes: int = DEFAULT_FILE_MAX_BYTES,
    file_backup_count: int = DEFAULT_FILE_BACKUP_COUNT,
) -> dict[str, Any]:
    """Build the ``dictConfig`` mapping installed by :func:`setup_logging`.

    Kept separate from the installation call so the configuration -- including
    the credential-path redaction filter attached to every handler -- is
    inspectable without mutating the process-wide logging state.

    Args:
        log_level: Logging level (INFO, WARNING, ERROR). Defaults to "INFO".
        log_file: Optional path to log file. If None, no file handler is added.
        json_logging: If True, use JSON formatting. Otherwise, use standard format.
        stream: Console handler stream. Defaults to stdout, where the API
            process and the RQ worker have always written their events.
        service: Service label written to every JSON event.
        revision: Optional deployment revision identity written as structured
            ``deployed_revision`` context on every JSON event.
        file_max_bytes: Rotate the active file at this size. Defaults to the
            previous hardcoded 10 MiB; a configured value reaches the live
            handler through :func:`setup_logging`.
        file_backup_count: Number of rolled files kept beside the active one.
            Defaults to the previous hardcoded 5.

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
                "service": service,
                "revision": revision,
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
            "stream": stream,
            "filters": list(handler_filters),
        },
    }

    if log_file:
        log_path = Path(log_file)
        handlers["file"] = {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(log_path),
            "maxBytes": file_max_bytes,
            "backupCount": file_backup_count,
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
    *,
    stream: str = STDOUT_STREAM,
    service: str = DEFAULT_SERVICE_NAME,
    revision: str | None = None,
    file_max_bytes: int = DEFAULT_FILE_MAX_BYTES,
    file_backup_count: int = DEFAULT_FILE_BACKUP_COUNT,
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
        stream: Console handler stream. Defaults to stdout, where the API
            process and the RQ worker have always written their events.
        service: Service label written to every JSON event.
        revision: Optional deployment revision identity written as structured
            ``deployed_revision`` context on every JSON event.
        file_max_bytes: Rotate the active file at this size.
        file_backup_count: Number of rolled files kept beside the active one.
    """
    if log_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    logging.config.dictConfig(
        build_logging_config(
            log_level=log_level,
            log_file=log_file,
            json_logging=json_logging,
            stream=stream,
            service=service,
            revision=revision,
            file_max_bytes=file_max_bytes,
            file_backup_count=file_backup_count,
        )
    )


def setup_migrator_logging() -> None:
    """Configure the deployed migration CLI from its explicit logging settings.

    Reads only ``LOGGING__LEVEL`` and ``LOGGING__JSON_LOGGING`` from the
    environment. Constructing ``Settings`` here would create the upload
    directory and validate every unrelated setting, which a migration run does
    not own.

    Events go to stderr with the ``migrate`` service label, and no file handler
    is installed, so ``alembic upgrade --sql`` keeps stdout consumable as
    rendered SQL. The caller decides *whether* to opt in; this helper only
    applies the configuration.
    """
    setup_logging(
        log_level=os.environ.get(MIGRATE_LOG_LEVEL_ENV, "INFO"),
        log_file=None,
        json_logging=parse_env_flag(MIGRATE_JSON_LOGGING_ENV, default=True),
        stream=STDERR_STREAM,
        service=MIGRATE_SERVICE_NAME,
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
