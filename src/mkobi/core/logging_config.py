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
from pathlib import Path
from typing import Any, Final

STDOUT_STREAM: Final = "ext://sys.stdout"
STDERR_STREAM: Final = "ext://sys.stderr"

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


class JSONFormatter(logging.Formatter):
    """JSON formatter for structured logging."""

    def __init__(
        self,
        *args: Any,
        service: str = DEFAULT_SERVICE_NAME,
        **kwargs: Any,
    ) -> None:
        """Initialize the formatter.

        Args:
            *args: Positional arguments forwarded to ``logging.Formatter``.
            service: Service label written to every event. The API process and
                the worker use ``"mkobi"``; the deployed migration CLI uses
                ``"migrate"``.
            **kwargs: Keyword arguments forwarded to ``logging.Formatter``.
        """
        super().__init__(*args, **kwargs)
        self._service = service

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


def setup_logging(
    log_level: str = "INFO",
    log_file: str | None = None,
    json_logging: bool = True,
    *,
    stream: str = STDOUT_STREAM,
    service: str = DEFAULT_SERVICE_NAME,
) -> None:
    """Configure application logging.

    Args:
        log_level: Logging level (INFO, WARNING, ERROR). Defaults to "INFO".
        log_file: Optional path to log file. If None, no file handler is added.
        json_logging: If True, use JSON formatting. Otherwise, use standard format.
        stream: Console handler stream. Defaults to stdout, where the API
            process and the RQ worker have always written their events.
        service: Service label written to every JSON event.
    """
    # Determine formatter
    if json_logging:
        formatter_name = "json"
        formatters: dict[str, Any] = {
            "json": {
                "()": JSONFormatter,
                "datefmt": "%Y-%m-%d %H:%M:%S",
                "service": service,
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

    handlers: dict[str, Any] = {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": formatter_name,
            "level": log_level,
            "stream": stream,
        },
    }

    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handlers["file"] = {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(log_path),
            "maxBytes": 10 * 1024 * 1024,  # 10MB
            "backupCount": 5,
            "formatter": formatter_name,
            "level": log_level,
            "encoding": "utf-8",
        }

    logging_config: dict[str, Any] = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": formatters,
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

    logging.config.dictConfig(logging_config)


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
