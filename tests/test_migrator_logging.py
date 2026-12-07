"""OPS-026: the deployed migrate CLI logs structured events to stderr.

Two layers are pinned here. The helper-level probe proves the configuration the
``migrate`` service opts into writes one JSON event per original logging event
to stderr with the expected timestamp/logger/service fields and leaves stdout
untouched. The CLI-level test runs a real offline ``alembic upgrade --sql`` with
and without the opt-in and asserts the rendered SQL on stdout is unchanged while
each Alembic event becomes exactly one structured record on stderr.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

from mkobi.core.logging_config import (
    MIGRATE_JSON_LOGGING_ENV,
    MIGRATE_LOGGING_OPT_IN_ENV,
    MIGRATE_LOG_LEVEL_ENV,
    MIGRATE_SERVICE_NAME,
)

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DEPLOYMENT_COMPOSE = _PROJECT_ROOT / "docker" / "docker-compose.yml"
_TIMEOUT_SECONDS = 300
_OFFLINE_DATABASE_URL = "postgresql://offline:offline@127.0.0.1:1/bidb"
_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
_PLAIN_EVENT = re.compile(
    r"^(?P<level>[A-Z]+)\s+\[(?P<logger>[^\]]+)\] (?P<message>.*)$"
)

# Emits exactly what ``alembic/env.py`` emits on the online path (the advisory
# lock acquisition), through the configuration the deployed migrator installs.
_HELPER_PROBE = """
import logging

from mkobi.core.logging_config import setup_migrator_logging

setup_migrator_logging()
logging.getLogger("alembic.env").info(
    "Acquired migration advisory lock %s", 42
)
"""


def _clean_env(overrides: dict[str, str]) -> dict[str, str]:
    """Return the ambient environment without any logging or URL settings.

    The test container exports ``LOGGING__LEVEL=WARNING`` for the app suite;
    inheriting it would silently change the migrator's level and make the
    parity assertion vacuous.
    """
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("LOGGING__") and key != MIGRATE_LOGGING_OPT_IN_ENV
    }
    env.pop("DATABASE_URL", None)
    env["DATABASE_URL"] = _OFFLINE_DATABASE_URL
    env.update(overrides)
    return env


def _run(
    argv: list[str],
    overrides: dict[str, str],
    *,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a command and fail with its stderr when it does not exit cleanly."""
    completed = subprocess.run(
        argv,
        cwd=str(cwd or _PROJECT_ROOT),
        env=_clean_env(overrides),
        capture_output=True,
        text=True,
        timeout=_TIMEOUT_SECONDS,
    )
    assert completed.returncode == 0, (
        f"{argv} exited {completed.returncode}\n"
        f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
    )
    return completed


def _run_offline(overrides: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Render the migration chain as static SQL (no database connection)."""
    return _run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        overrides,
    )


def _structured_events(stderr: str) -> list[dict[str, Any]]:
    """Parse every non-empty stderr line as one JSON event."""
    events: list[dict[str, Any]] = []
    for line in stderr.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        parsed = json.loads(stripped)
        assert isinstance(parsed, dict), f"not a JSON object: {stripped!r}"
        events.append(parsed)
    return events


def _plain_alembic_events(stderr: str) -> list[tuple[str, str]]:
    """Return ``(logger, message)`` for the plain-format Alembic events."""
    events: list[tuple[str, str]] = []
    for line in stderr.splitlines():
        match = _PLAIN_EVENT.match(line)
        if match is None:
            continue
        logger = match.group("logger")
        if logger.startswith("alembic."):
            events.append((logger, match.group("message")))
    return events


def _structured_alembic_events(
    events: list[dict[str, Any]],
) -> list[tuple[str, str]]:
    """Return ``(logger, message)`` for the structured Alembic events."""
    return [
        (event["logger"], event["message"])
        for event in events
        if str(event["logger"]).startswith("alembic.")
    ]


class TestDeployedMigrateService:
    """The deployment wiring supplies exactly what ``env.py`` reads."""

    def test_compose_declares_the_opt_in_and_explicit_settings(self) -> None:
        """The base ``migrate`` service opts in and projects the two settings."""
        document = yaml.safe_load(_DEPLOYMENT_COMPOSE.read_text(encoding="utf-8"))
        environment = document["services"]["migrate"]["environment"]

        assert environment[MIGRATE_LOGGING_OPT_IN_ENV] == "true"
        assert environment[MIGRATE_LOG_LEVEL_ENV] == "${LOGGING__LEVEL:-INFO}"
        assert environment[MIGRATE_JSON_LOGGING_ENV] == (
            "${LOGGING__JSON_LOGGING:-true}"
        )
        assert "LOGGING__LOG_FILE" not in environment


class TestMigratorLoggingHelper:
    """The configured handler's contract, probed in a fresh interpreter."""

    def test_env_py_event_is_one_json_record_on_stderr(self) -> None:
        """One ``alembic.env`` event becomes one stderr record; stdout stays empty."""
        completed = _run(
            [sys.executable, "-c", _HELPER_PROBE],
            {
                MIGRATE_LOG_LEVEL_ENV: "INFO",
                MIGRATE_JSON_LOGGING_ENV: "true",
            },
        )

        assert completed.stdout == "", "structured events must not reach stdout"
        events = _structured_events(completed.stderr)
        assert len(events) == 1, completed.stderr

        event = events[0]
        assert _TIMESTAMP.match(event["timestamp"]), event["timestamp"]
        assert event["logger"] == "alembic.env"
        assert event["service"] == MIGRATE_SERVICE_NAME
        assert event["level"] == "INFO"
        assert event["message"] == "Acquired migration advisory lock 42"


class TestOfflineMigrationOutput:
    """A real offline run keeps SQL on stdout and events on stderr."""

    def test_opt_in_adds_one_structured_event_per_alembic_event(self) -> None:
        """Structured mode mirrors the plain Alembic events, field for field."""
        baseline = _run_offline({})
        structured = _run_offline({
            MIGRATE_LOGGING_OPT_IN_ENV: "true",
            MIGRATE_LOG_LEVEL_ENV: "INFO",
            MIGRATE_JSON_LOGGING_ENV: "true",
        })

        baseline_events = _plain_alembic_events(baseline.stderr)
        assert baseline_events, "the baseline run must emit Alembic events"

        events = _structured_events(structured.stderr)
        structured_events = _structured_alembic_events(events)

        assert structured_events == baseline_events, (
            "every original logging event must survive as exactly one "
            "structured event"
        )

        for event in events:
            assert _TIMESTAMP.match(event["timestamp"]), event["timestamp"]
            assert event["logger"]
            assert event["service"] == MIGRATE_SERVICE_NAME
            assert event["level"]

    def test_rendered_sql_on_stdout_is_unchanged_and_json_free(self) -> None:
        """The opt-in changes stderr only; stdout stays consumable SQL."""
        baseline = _run_offline({})
        structured = _run_offline({
            MIGRATE_LOGGING_OPT_IN_ENV: "true",
            MIGRATE_LOG_LEVEL_ENV: "INFO",
            MIGRATE_JSON_LOGGING_ENV: "true",
        })

        assert structured.stdout == baseline.stdout
        assert structured.stdout.startswith("BEGIN;"), structured.stdout[:200]
        assert "CREATE TABLE alembic_version" in structured.stdout
        for line in structured.stdout.splitlines():
            if line.strip():
                assert not line.lstrip().startswith('{"timestamp"'), (
                    "structured events must not leak into the SQL stream"
                )
