"""Standalone configuration and contract drift checks (task 231).

``.\\Makefile.ps1 config-check`` exposes two explicit lanes. They are separate
because they need different execution environments, and neither may report a
clean result after skipping a check (L-1, L-13, plan 81 stop condition 18):

============= ==========================================================
Lane          What it proves, and where it runs
============= ==========================================================
``--offline`` configuration catalog / ENV-reference drift (task 229's
              ``--check``), the committed OpenAPI artifact, and scoped
              guards on the known policy copies and projections. Host
              native: **no Docker, no services**.
``--contracts``
              OpenAPI-to-TypeScript drift (task 223's pipeline): the
              committed OpenAPI document is compared with the live app in
              the pinned ``test-app`` image, then the generated modules are
              compared with that document using the host Node toolchain
              (``npm --prefix frontend run check``, Node 24 / npm 11 with
              ``frontend/node_modules`` installed by ``fe-install``).
============= ==========================================================

The ``test-app`` image carries the Python application but no Node runtime
(``docker/Dockerfile`` ``test`` stage), so the export half must run in the image
and the projection half runs where ``node`` and ``frontend/node_modules`` exist.
The lane as a whole requires the Docker engine: a missing engine, a missing
image or a missing host Node toolchain is ``2``, never ``0``.

Exit contract (the same one ``.ai/tools/run_dependency_scan.py`` exposes)::

    0  every requested check completed and found no drift
    1  every requested check completed and at least one drift/finding
    2  unavailable: a required check could not be performed, so the result
       is never clean (missing Docker engine, missing image, missing Node,
       partial checkout)
    3  usage error (bad, empty or conflicting arguments)

Precedence is ``2 -> 1 -> 0``.

Guard inventory and the documented exception list
--------------------------------------------------

The guards are deliberately scoped to the policy copies and projections that
tasks 217-235 made configurable. There is **no blanket numeric-literal ban**:
ordinary display constants, byte arithmetic and finite client budgets are not
findings.

* ``offline.catalog`` - task 229 generates ``.ai/context/config-catalog.json``,
  ``docs/99-reference/configuration-reference.md`` and the deployment matrix in
  ``docs/06-backend/configuration.md``; its own ``--check`` reports drift and
  writes nothing.
* ``offline.openapi-artifact`` - ``.ai/context/openapi.json`` must parse, match
  the canonical exporter serialisation, and still publish the contract
  projections the client consumes. A removed projection is a finding.
* ``offline.constraints-projection`` - ``frontend/src/shared/api/generated/
  constraints.ts`` must still export every projected bound, with the same value
  as the artifact. A removed export or a changed value is a finding.
* ``offline.generated-modules`` - both generated modules must keep their
  "generated, do not edit" headers.
* ``offline.managed-batch-compose`` - ``docker/docker-compose.yml`` must keep
  forwarding every supported ``MANAGED_BATCH__*`` key to both consumer services
  (``app`` and ``rq-worker``) through the ``${KEY:-default}`` form. A key that
  disappears, or a value that becomes a literal, is a finding.
* ``offline.batch-dto-bounds`` - the batch request DTOs must not restore a
  static deployment-derived ``maxItems`` (a ``max_length`` on the ``members``
  field) or a static ``max_members`` ceiling.
* ``offline.ui-limits`` - the upload feature in ``frontend/src`` must not
  reintroduce a hardcoded policy copy: ``MAX_BATCH_MEMBERS``, the fixed
  ``110_000`` admission budget, or a fictitious "maximum 100 MB" sentence.
* ``offline.spa-route-segments`` - the published SPA fallback vocabulary
  (``SPA_TOP_LEVEL_SEGMENTS`` in ``src/mkobi/app.py``) must equal, case
  sensitively and exactly, the first path segments the ``AppRoutes`` component
  declares in ``frontend/src/app/routes.tsx``. Both sides are read as source:
  the constant with :mod:`ast` and ``ast.literal_eval`` (never by importing the
  FastAPI application), the route module with a bracket-aware reader for
  literal ``path="..."`` attributes. Element-only containers, the root ``/``
  and the catch-all ``*`` are not segments; a ``path={expression}``, a path
  attribute outside ``AppRoutes`` or any construct the reader cannot classify is
  a finding, never a silent pass. Missing inputs are unavailable.

Exceptions (documented, never silently skipped):

* historical migrations (``alembic/versions/**``) and frozen fixtures
  (``.ai/plans/codex/*.json``, ``docker/docker-compose.b07.override.yml``) are
  frozen history or approved oracles, not live policy copies;
* independent test oracles under ``tests/`` and ``**/__tests__/**`` restate
  expected values on purpose, so the UI guard excludes them;
* design tokens (chart palettes, theme constants) are presentation values, not
  deployment policy;
* the derived admission envelope (``DERIVED_MAX_DESCRIPTOR_COUNT`` / ``657``)
  and the server filename bound (``BATCH_FILENAME_MAX_CHARS`` / ``255``) are
  intentional internal contracts owned by their modules;
* the dev override, the B07 overlay and the ``.env.*`` templates may carry a
  subset of keys with different values; only the base deployment file is a
  required consumer projection.
"""

from __future__ import annotations

import argparse
import ast
import json
import logging
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)

# Exit codes are part of the public contract.
EXIT_CLEAN = 0
EXIT_FINDINGS = 1
EXIT_UNAVAILABLE = 2
EXIT_USAGE = 3

LANE_OFFLINE = "offline"
LANE_CONTRACTS = "contracts"

STATUS_PASS = "pass"
STATUS_FAIL = "fail"
STATUS_UNAVAILABLE = "unavailable"

# ``(argv, cwd=...) -> (returncode, stdout, stderr)``.
ProcessRunner = Callable[..., tuple[int, str, str]]

# --- Tracked inputs ----------------------------------------------------------

CATALOG_GENERATOR = Path(".ai/tools/generate_config_catalog.py")
CONFIG_CATALOG = Path(".ai/context/config-catalog.json")
OPENAPI_DOCUMENT = Path(".ai/context/openapi.json")
CONFIGURATION_DOC = Path("docs/06-backend/configuration.md")
REFERENCE_DOC = Path("docs/99-reference/configuration-reference.md")
CONSTRAINTS_MODULE = Path("frontend/src/shared/api/generated/constraints.ts")
API_MODULE = Path("frontend/src/shared/api/generated/api.ts")
UPLOAD_DIR = Path("frontend/src/features/upload")
BASE_COMPOSE = Path("docker/docker-compose.yml")
BATCH_DTO = Path("src/mkobi/models/ingestion_batch.py")
SPA_APP_MODULE = Path("src/mkobi/app.py")
SPA_ROUTES_MODULE = Path("frontend/src/app/routes.tsx")
SPA_SEGMENTS_SYMBOL = "SPA_TOP_LEVEL_SEGMENTS"
NODE_CHECK_SCRIPT = Path("frontend/scripts/generate-api-types.mjs")
TEST_COMPOSE = Path("docker/docker-compose.test.yml")

# The offline lane needs a full checkout: every directory below is read.
OFFLINE_REQUIRED_DIRECTORIES: tuple[Path, ...] = (
    Path("src"),
    Path("docs"),
    Path("docker"),
    Path(".ai"),
    Path("frontend"),
)

# Consumer services that must forward the managed-batch policy, and the exact
# keys they must forward. Removing one from a consumer is a lost projection.
MANAGED_BATCH_CONSUMERS: tuple[str, ...] = ("app", "rq-worker")
MANAGED_BATCH_KEYS: tuple[str, ...] = (
    "MANAGED_BATCH__MAX_MEMBERS",
    "MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES",
    "MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES",
    "MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES",
    "MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES",
    "MANAGED_BATCH__MAX_INTERMEDIATE_BYTES",
    "MANAGED_BATCH__MAX_AGGREGATE_ROWS",
    "MANAGED_BATCH__CHUNK_ROWS",
    "MANAGED_BATCH__JOB_TIMEOUT_SECONDS",
    "MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS",
    "MANAGED_BATCH__EXECUTION_LEASE_SECONDS",
    "MANAGED_BATCH__HEARTBEAT_SECONDS",
    "MANAGED_BATCH__LIFETIME_SECONDS",
    "MANAGED_BATCH__MAX_ATTEMPTS",
    "MANAGED_BATCH__DB_STATEMENT_TIMEOUT_SECONDS",
    "MANAGED_BATCH__DB_LOCK_TIMEOUT_SECONDS",
    "MANAGED_BATCH__LEASE_SAFETY_MARGIN_SECONDS",
)

# The projected dashboard description and password policy schemas (task 225).
DASHBOARD_DESCRIPTION_SCHEMAS: tuple[str, ...] = ("DashboardCreate", "DashboardUpdate")
# The single published dashboard-name rule (QLT-001): the same neutral
# annotation backs all three write DTOs, so the projection rejects divergence.
DASHBOARD_NAME_FIELDS: tuple[tuple[str, str], ...] = (
    ("DashboardCreate", "name"),
    ("DashboardUpdate", "name"),
    ("DashboardPackageApplyRequest", "name"),
)
PASSWORD_POLICY_FIELDS: tuple[tuple[str, str], ...] = (
    ("RegisterRequest", "password"),
    ("ChangePasswordRequest", "new_password"),
    ("UserCreateRequest", "password"),
)
PASSWORD_POLICY_KEYS: tuple[str, ...] = (
    "minLength",
    "maxBytes",
    "requiresAsciiLetter",
    "requiresDecimalDigit",
)

# Managed-query projections (task 232).
MANAGED_QUERY_OPTION_SCHEMA = "QueryOptionControl"
MANAGED_QUERY_REQUEST_SCHEMA = "DashboardPackageQueryRequest"
MANAGED_SELECTION_ARRAY_FIELDS: tuple[str, ...] = ("advertisers", "display_brands")

# Hardcoded UI policy copies that must not come back (task 224).
UI_LIMIT_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "member-ceiling",
        re.compile(r"\bMAX_BATCH_MEMBERS\b"),
        "the member ceiling is announced by the upload capability; read "
        "policy.maxMembers instead of declaring a local constant",
    ),
    (
        "admission-budget",
        re.compile(r"(?<![\w.])110_?000(?![\w.])"),
        "the admission budget must derive from the advertised admission "
        "duration, not a fixed 110-second value",
    ),
    (
        "size-copy",
        re.compile(r"\bmaximum\s+100\s*mb\b|\b100\s*mb\s+maximum\b", re.IGNORECASE),
        "the size bound is deployment policy; show the advertised capability "
        "instead of a fictitious 100 MB maximum",
    ),
)

_TEST_FILE_MARKERS = (
    "/__tests__/",
    ".test.",
    ".spec.",
)

_GENERATED_MODULE_HEADER = "Do not make direct changes to the file."

_WHITESPACE = re.compile(r"\s+")

# Python writes this header for any uncaught exception. A tool that reports it
# never reached its own diagnostics, so the check could not be performed.
_TRACEBACK_MARKER = "Traceback (most recent call last)"


@dataclass(frozen=True)
class Check:
    """One named check and its verdict."""

    id: str
    status: str
    detail: str


class UsageError(Exception):
    """Raised when the caller supplied unusable arguments."""


class _UsageParser(argparse.ArgumentParser):
    """Argument parser that reports problems as :class:`UsageError`."""

    def error(self, message: str) -> None:  # noqa: D401 - argparse contract
        raise UsageError(message)


# ---------------------------------------------------------------------------
# Process and path seams
# ---------------------------------------------------------------------------


def _default_process_runner(argv: Sequence[str], *, cwd: str | None = None) -> tuple[int, str, str]:
    """Run one process without a shell and return ``(code, stdout, stderr)``."""
    try:
        completed = subprocess.run(
            list(argv), cwd=cwd, capture_output=True, text=True, check=False
        )
    except FileNotFoundError as exc:
        return 127, "", str(exc)
    return completed.returncode, completed.stdout, completed.stderr


def _repo_root() -> Path:
    """Return the repository root that holds this script under ``.ai/tools``."""
    return Path(__file__).resolve().parents[2]


def _tool_path(name: str) -> Path:
    """Return a sibling tool path, independent of the checked tree root."""
    return Path(__file__).resolve().parent / name


def _normalise_text(text: str) -> str:
    """Return ``text`` with CRLF line endings normalised to LF."""
    return text.replace("\r\n", "\n")


def _first_lines(text: str, limit: int = 8) -> str:
    """Return the first ``limit`` non-empty lines joined for a diagnostic."""
    lines = [line.strip() for line in _normalise_text(text).splitlines() if line.strip()]
    return " | ".join(lines[:limit])


def _detail(prefix: str, text: str) -> str:
    """Return a bounded diagnostic sentence."""
    body = _WHITESPACE.sub(" ", _first_lines(text)).strip()
    if not body:
        return prefix
    return f"{prefix}: {body[:800]}"


# ---------------------------------------------------------------------------
# Contract projections
# ---------------------------------------------------------------------------


def _schemas(document: Any) -> dict[str, Any] | None:
    """Return ``document["components"]["schemas"]`` or ``None``."""
    if not isinstance(document, dict):
        return None
    components = document.get("components")
    if not isinstance(components, dict):
        return None
    schemas = components.get("schemas")
    return schemas if isinstance(schemas, dict) else None


def _schema(schemas: dict[str, Any], name: str, problems: list[str]) -> Any:
    """Return one component schema, recording a missing schema."""
    schema = schemas.get(name)
    if not isinstance(schema, dict):
        problems.append(f"components.schemas.{name}: schema is missing")
        return None
    return schema


def _schema_property(
    schemas: dict[str, Any], schema_name: str, field_name: str, problems: list[str]
) -> Any:
    """Return one schema property, recording a missing property."""
    schema = _schema(schemas, schema_name, problems)
    if schema is None:
        return None
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        problems.append(f"{schema_name}: properties are missing")
        return None
    field = properties.get(field_name)
    if not isinstance(field, dict):
        problems.append(f"{schema_name}.{field_name}: property is missing")
        return None
    return field


def _as_int(value: Any, where: str, problems: list[str]) -> int | None:
    """Return ``value`` as an integer, recording a non-integer bound."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        problems.append(f"{where}: expected an integer, found {value!r}")
        return None
    number = int(value)
    if number != value:
        problems.append(f"{where}: expected an integer, found {value!r}")
        return None
    return number


def _string_branch(field: Any, where: str, problems: list[str]) -> Any:
    """Return the string branch of a plain or nullable string property."""
    if not isinstance(field, dict):
        problems.append(f"{where}: property is not a schema object")
        return None
    branches = field.get("anyOf")
    if isinstance(branches, list):
        for branch in branches:
            if isinstance(branch, dict) and branch.get("type") == "string":
                return branch
        problems.append(f"{where}: has no string branch")
        return None
    if field.get("type") != "string":
        problems.append(f"{where}: is not a string field")
        return None
    return field


def projected_values(document: Any) -> tuple[dict[str, Any], list[str]]:
    """Return the client-visible projected values of an OpenAPI document.

    The mapping is shaped exactly like the exports of ``constraints.ts``, so the
    committed module can be compared without running the TypeScript generator.
    Every problem is a removed or malformed supported projection.
    """
    problems: list[str] = []
    values: dict[str, Any] = {}
    schemas = _schemas(document)
    if schemas is None:
        return {}, ["components.schemas: the document has no component schemas"]

    description_lengths: list[int] = []
    for name in DASHBOARD_DESCRIPTION_SCHEMAS:
        field = _schema_property(schemas, name, "description", problems)
        branch = _string_branch(field, f"{name}.description", problems)
        if branch is None:
            continue
        length = _as_int(
            branch.get("maxLength"), f"{name}.description.maxLength", problems
        )
        if length is not None:
            description_lengths.append(length)
    if description_lengths and len(set(description_lengths)) != 1:
        problems.append(
            "dashboard description maxLength diverged across DTOs: "
            + ", ".join(str(value) for value in description_lengths)
        )
    if description_lengths:
        values["DASHBOARD_DESCRIPTION_MAX_LENGTH"] = description_lengths[0]

    name_minima: list[int] = []
    name_maxima: list[int] = []
    for schema_name, field_name in DASHBOARD_NAME_FIELDS:
        field = _schema_property(schemas, schema_name, field_name, problems)
        branch = _string_branch(field, f"{schema_name}.{field_name}", problems)
        if branch is None:
            continue
        minimum = _as_int(
            branch.get("minLength"), f"{schema_name}.{field_name}.minLength", problems
        )
        maximum = _as_int(
            branch.get("maxLength"), f"{schema_name}.{field_name}.maxLength", problems
        )
        if minimum is not None:
            name_minima.append(minimum)
        if maximum is not None:
            name_maxima.append(maximum)
    if name_minima and len(set(name_minima)) != 1:
        problems.append(
            "dashboard name minLength diverged across DTOs: "
            + ", ".join(str(value) for value in name_minima)
        )
    if name_maxima and len(set(name_maxima)) != 1:
        problems.append(
            "dashboard name maxLength diverged across DTOs: "
            + ", ".join(str(value) for value in name_maxima)
        )
    if name_minima:
        values["DASHBOARD_NAME_MIN_LENGTH"] = name_minima[0]
    if name_maxima:
        values["DASHBOARD_NAME_MAX_LENGTH"] = name_maxima[0]

    policies: list[dict[str, Any]] = []
    for schema_name, field_name in PASSWORD_POLICY_FIELDS:
        field = _schema_property(schemas, schema_name, field_name, problems)
        if field is None:
            continue
        policy = field.get("x-password-policy")
        where = f"{schema_name}.{field_name}.x-password-policy"
        if not isinstance(policy, dict):
            problems.append(f"{where}: metadata is missing")
            continue
        missing = [key for key in PASSWORD_POLICY_KEYS if key not in policy]
        if missing:
            problems.append(f"{where}: missing {', '.join(missing)}")
            continue
        normalised: dict[str, Any] = {}
        for key in ("minLength", "maxBytes"):
            number = _as_int(policy.get(key), f"{where}.{key}", problems)
            if number is not None:
                normalised[key] = number
        for key in ("requiresAsciiLetter", "requiresDecimalDigit"):
            flag = policy.get(key)
            if not isinstance(flag, bool):
                problems.append(f"{where}.{key}: expected a boolean")
                continue
            normalised[key] = flag
        if set(normalised) == set(PASSWORD_POLICY_KEYS):
            policies.append(normalised)
    if policies and any(policy != policies[0] for policy in policies[1:]):
        problems.append("password policy metadata diverged across DTOs")
    if policies:
        values["PASSWORD_POLICY"] = policies[0]

    option = _schema_property(
        schemas, MANAGED_QUERY_OPTION_SCHEMA, "limit", problems
    )
    if option is not None:
        minimum = _as_int(
            option.get("minimum"),
            f"{MANAGED_QUERY_OPTION_SCHEMA}.limit.minimum",
            problems,
        )
        maximum = _as_int(
            option.get("maximum"),
            f"{MANAGED_QUERY_OPTION_SCHEMA}.limit.maximum",
            problems,
        )
        default = _as_int(
            option.get("default"),
            f"{MANAGED_QUERY_OPTION_SCHEMA}.limit.default",
            problems,
        )
        if minimum is not None:
            values["MANAGED_OPTION_PAGE_LIMIT_MIN"] = minimum
        if maximum is not None:
            values["MANAGED_OPTION_PAGE_LIMIT_MAX"] = maximum
        if default is not None:
            values["MANAGED_OPTION_PAGE_LIMIT_DEFAULT"] = default
        if None not in (minimum, maximum, default) and not (
            minimum <= default <= maximum  # type: ignore[operator]
        ):
            problems.append(
                f"{MANAGED_QUERY_OPTION_SCHEMA}.limit: default {default} falls "
                f"outside [{minimum}, {maximum}]"
            )

    selection_maxima: list[int] = []
    value_lengths: list[int] = []
    for field_name in MANAGED_SELECTION_ARRAY_FIELDS:
        field = _schema_property(
            schemas, MANAGED_QUERY_REQUEST_SCHEMA, field_name, problems
        )
        if field is None:
            continue
        max_items = _as_int(
            field.get("maxItems"),
            f"{MANAGED_QUERY_REQUEST_SCHEMA}.{field_name}.maxItems",
            problems,
        )
        if max_items is not None:
            selection_maxima.append(max_items)
        items = field.get("items")
        if not isinstance(items, dict):
            problems.append(
                f"{MANAGED_QUERY_REQUEST_SCHEMA}.{field_name}: items are missing"
            )
            continue
        max_length = _as_int(
            items.get("maxLength"),
            f"{MANAGED_QUERY_REQUEST_SCHEMA}.{field_name}.items.maxLength",
            problems,
        )
        if max_length is not None:
            value_lengths.append(max_length)
    if selection_maxima and len(set(selection_maxima)) != 1:
        problems.append(
            "managed selection maxItems diverged across request arrays: "
            + ", ".join(str(value) for value in selection_maxima)
        )
    if value_lengths and len(set(value_lengths)) != 1:
        problems.append(
            "managed selection maxLength diverged across request arrays: "
            + ", ".join(str(value) for value in value_lengths)
        )
    if selection_maxima:
        values["MANAGED_MAX_SELECTION_VALUES"] = selection_maxima[0]
    if value_lengths:
        values["MANAGED_MAX_VALUE_LENGTH"] = value_lengths[0]

    members = _schema_property(schemas, "BatchCreateRequest", "members", problems)
    if members is not None:
        if "maxItems" in members:
            problems.append(
                "BatchCreateRequest.members publishes a static maxItems; the "
                "member ceiling is deployment policy and must stay a live bound"
            )
        minimum_items = members.get("minItems")
        if minimum_items is None or _as_int(
            minimum_items, "BatchCreateRequest.members.minItems", problems
        ) != 1:
            problems.append(
                "BatchCreateRequest.members must keep minItems=1"
            )
    capabilities = _schema_property(
        schemas, "BatchCapabilities", "max_members", problems
    )
    if capabilities is not None and "maximum" in capabilities:
        problems.append(
            "BatchCapabilities.max_members publishes a static maximum; the "
            "capability must report the effective deployment policy"
        )

    return values, problems


_CONSTANT_EXPORT = re.compile(
    r"^export const ([A-Z][A-Z0-9_]*) = (-?\d+);$", re.MULTILINE
)
_PASSWORD_POLICY_BLOCK = re.compile(
    r"export const PASSWORD_POLICY: PasswordPolicy = \{(.*?)\};", re.DOTALL
)
_PASSWORD_POLICY_FIELD = re.compile(
    r"(\w+): (true|false|-?\d+),?", re.MULTILINE
)


def parse_constraints_module(text: str) -> tuple[dict[str, Any], list[str]]:
    """Return the exports of a generated ``constraints.ts`` module.

    Only the allow-listed numeric constants and the password policy are read;
    the module is generated, so a hand-written variant is a finding rather than
    an accepted input.
    """
    problems: list[str] = []
    text = _normalise_text(text)
    parsed: dict[str, Any] = {
        name: int(value) for name, value in _CONSTANT_EXPORT.findall(text)
    }
    block = _PASSWORD_POLICY_BLOCK.search(text)
    if block is None:
        problems.append("PASSWORD_POLICY export is missing")
    else:
        policy: dict[str, Any] = {}
        for name, raw in _PASSWORD_POLICY_FIELD.findall(block.group(1)):
            if raw in {"true", "false"}:
                policy[name] = raw == "true"
            else:
                policy[name] = int(raw)
        parsed["PASSWORD_POLICY"] = policy
    return parsed, problems


def compare_constraints(
    expected: dict[str, Any], parsed: dict[str, Any]
) -> list[str]:
    """Return the actionable differences between expected and committed exports."""
    problems: list[str] = []
    for name, wanted in expected.items():
        if name not in parsed:
            problems.append(
                f"{name} is missing from the generated projection; run "
                "'npm --prefix frontend run generate' and commit the result"
            )
            continue
        have = parsed[name]
        if have != wanted:
            problems.append(
                f"{name}: generated {have!r} != artifact {wanted!r}; run "
                "'npm --prefix frontend run generate' and commit the result"
            )
    return problems


# ---------------------------------------------------------------------------
# Offline checks
# ---------------------------------------------------------------------------


def _missing_directories(root: Path) -> list[str]:
    """Return the required offline directories absent from ``root``."""
    return [
        str(relative).replace("\\", "/")
        for relative in OFFLINE_REQUIRED_DIRECTORIES
        if not (root / relative).is_dir()
    ]


def _catalog_check(root: Path, runner: ProcessRunner) -> Check:
    """Run task 229's generator ``--check`` for catalog and ENV-reference drift.

    The generator is the only process the offline lane may start, so it is
    started through the injected :data:`ProcessRunner` like every other probe.
    A generator that cannot start (missing dependency, unresolvable settings
    module) is unavailable: an unperformed check is never reported as drift.
    """
    generator = _tool_path(CATALOG_GENERATOR.name)
    if not generator.is_file():
        return Check(
            "offline.catalog",
            STATUS_UNAVAILABLE,
            f"the catalog generator is missing at {CATALOG_GENERATOR.as_posix()}",
        )
    argv = [
        sys.executable,
        str(generator),
        "--check",
        "--catalog",
        str(root / CONFIG_CATALOG),
        "--docs-root",
        str(root),
    ]
    try:
        code, stdout, stderr = runner(argv, cwd=str(root))
    except OSError as exc:
        return Check(
            "offline.catalog",
            STATUS_UNAVAILABLE,
            f"cannot start the catalog generator: {exc}",
        )
    combined = f"{stdout}\n{stderr}"
    if code == EXIT_CLEAN:
        return Check(
            "offline.catalog",
            STATUS_PASS,
            "the configuration catalog and both generated document blocks are current",
        )
    if code == EXIT_UNAVAILABLE:
        return Check(
            "offline.catalog",
            STATUS_UNAVAILABLE,
            _detail(
                "the catalog generator could not check the artifacts; its inputs "
                "or its environment are unavailable",
                stderr,
            ),
        )
    if code == EXIT_FINDINGS:
        if _TRACEBACK_MARKER in combined:
            return Check(
                "offline.catalog",
                STATUS_UNAVAILABLE,
                _detail(
                    "the catalog generator failed to start; drift cannot be "
                    "distinguished from an environment failure",
                    combined,
                ),
            )
        return Check(
            "offline.catalog",
            STATUS_FAIL,
            _detail("configuration catalog drift", stderr),
        )
    return Check(
        "offline.catalog",
        STATUS_UNAVAILABLE,
        _detail(
            f"the catalog generator exited {code}",
            stderr,
        ),
    )


def _openapi_check(root: Path) -> tuple[Check, Any | None]:
    """Validate the committed OpenAPI artifact and its canonical serialisation."""
    path = root / OPENAPI_DOCUMENT
    if not path.is_file():
        return (
            Check(
                "offline.openapi-artifact",
                STATUS_FAIL,
                f"{OPENAPI_DOCUMENT.as_posix()} is missing; regenerate it in the "
                "pinned test-app image and commit the result",
            ),
            None,
        )
    text = _normalise_text(path.read_text(encoding="utf-8"))
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        return (
            Check(
                "offline.openapi-artifact",
                STATUS_FAIL,
                f"{OPENAPI_DOCUMENT.as_posix()} is not valid JSON: {exc}",
            ),
            None,
        )
    canonical = json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if canonical != text:
        return (
            Check(
                "offline.openapi-artifact",
                STATUS_FAIL,
                f"{OPENAPI_DOCUMENT.as_posix()} is not the exporter's canonical "
                "serialisation; regenerate it in the pinned test-app image instead "
                "of editing it",
            ),
            None,
        )
    _values, problems = projected_values(document)
    if problems:
        return (
            Check(
                "offline.openapi-artifact",
                STATUS_FAIL,
                _detail("OpenAPI contract projections are incomplete", " | ".join(problems)),
            ),
            None,
        )
    return (
        Check(
            "offline.openapi-artifact",
            STATUS_PASS,
            f"{OPENAPI_DOCUMENT.as_posix()} is canonical and publishes every "
            "projected contract bound",
        ),
        document,
    )


def _constraints_check(root: Path, document: Any | None) -> Check:
    """Compare the committed constraints module with the artifact projections."""
    path = root / CONSTRAINTS_MODULE
    if not path.is_file():
        return Check(
            "offline.constraints-projection",
            STATUS_FAIL,
            f"{CONSTRAINTS_MODULE.as_posix()} is missing; run "
            "'npm --prefix frontend run generate' and commit the result",
        )
    if document is None:
        return Check(
            "offline.constraints-projection",
            STATUS_FAIL,
            "the OpenAPI artifact is unusable, so the committed projection cannot "
            "be compared",
        )
    expected, problems = projected_values(document)
    if problems:
        return Check(
            "offline.constraints-projection",
            STATUS_FAIL,
            _detail("the artifact cannot supply the expected projections", " | ".join(problems)),
        )
    parsed, parse_problems = parse_constraints_module(path.read_text(encoding="utf-8"))
    differences = [*parse_problems, *compare_constraints(expected, parsed)]
    if differences:
        return Check(
            "offline.constraints-projection",
            STATUS_FAIL,
            _detail("generated projection drift", " | ".join(differences)),
        )
    return Check(
        "offline.constraints-projection",
        STATUS_PASS,
        "every committed projection matches the OpenAPI artifact",
    )


def _generated_modules_check(root: Path) -> Check:
    """Require the generated modules to keep their generated-file headers."""
    problems: list[str] = []
    for relative, expected in (
        (API_MODULE, "auto-generated by openapi-typescript"),
        (CONSTRAINTS_MODULE, "generated by frontend/scripts/generate-api-types.mjs"),
    ):
        path = root / relative
        if not path.is_file():
            problems.append(f"{relative.as_posix()} is missing")
            continue
        head = "\n".join(
            _normalise_text(path.read_text(encoding="utf-8")).splitlines()[:8]
        )
        if expected not in head or _GENERATED_MODULE_HEADER not in head:
            problems.append(
                f"{relative.as_posix()} lost its generated-file header; regenerate "
                "it instead of hand-editing"
            )
    if problems:
        return Check(
            "offline.generated-modules",
            STATUS_FAIL,
            _detail("a generated module was hand-edited", " | ".join(problems)),
        )
    return Check(
        "offline.generated-modules",
        STATUS_PASS,
        "both generated modules keep their generated-file headers",
    )


def _compose_environment(service: Any) -> dict[str, Any]:
    """Return a Compose service's environment as a mapping, shape-independent."""
    if not isinstance(service, dict):
        return {}
    environment = service.get("environment")
    if environment is None:
        return {}
    if isinstance(environment, dict):
        return {str(key): value for key, value in environment.items()}
    if isinstance(environment, list):
        values: dict[str, Any] = {}
        for entry in environment:
            key, _, value = str(entry).partition("=")
            values[key] = value
        return values
    return {}


def _compose_projection_check(root: Path) -> Check:
    """Require both consumers to forward every supported managed-batch key."""
    path = root / BASE_COMPOSE
    if not path.is_file():
        return Check(
            "offline.managed-batch-compose",
            STATUS_FAIL,
            f"{BASE_COMPOSE.as_posix()} is missing; the consumer projection cannot "
            "be verified",
        )
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        return Check(
            "offline.managed-batch-compose",
            STATUS_FAIL,
            f"{BASE_COMPOSE.as_posix()} is not valid YAML: {exc}",
        )
    services = document.get("services") if isinstance(document, dict) else None
    if not isinstance(services, dict):
        return Check(
            "offline.managed-batch-compose",
            STATUS_FAIL,
            f"{BASE_COMPOSE.as_posix()} declares no services",
        )
    problems: list[str] = []
    for consumer in MANAGED_BATCH_CONSUMERS:
        environment = _compose_environment(services.get(consumer))
        if not environment:
            problems.append(f"{consumer}: service is missing or declares no environment")
            continue
        for key in MANAGED_BATCH_KEYS:
            if key not in environment:
                problems.append(f"{consumer}: {key} is no longer forwarded")
                continue
            value = environment[key]
            if not isinstance(value, str) or f"${{{key}" not in value:
                problems.append(
                    f"{consumer}: {key} is a hardcoded literal ({value!r}); forward "
                    "the deployment ENV key instead"
                )
    if problems:
        return Check(
            "offline.managed-batch-compose",
            STATUS_FAIL,
            _detail("a supported managed-batch projection was removed", " | ".join(problems)),
        )
    return Check(
        "offline.managed-batch-compose",
        STATUS_PASS,
        f"app and rq-worker forward all {len(MANAGED_BATCH_KEYS)} managed-batch keys",
    )


_MEMBERS_FIELD = re.compile(r"^\s*members:\s+tuple\[.*\]\s*=\s*Field\((.*)\)\s*$")
_MAX_MEMBERS_FIELD = re.compile(r"^\s*max_members:\s*int\s*=\s*Field\((.*)\)\s*$")


def _batch_dto_check(root: Path) -> Check:
    """Reject a restored static ``maxItems`` or member ceiling in the batch DTOs."""
    path = root / BATCH_DTO
    if not path.is_file():
        return Check(
            "offline.batch-dto-bounds",
            STATUS_FAIL,
            f"{BATCH_DTO.as_posix()} is missing; the batch contract cannot be verified",
        )
    problems: list[str] = []
    members_fields = 0
    for number, line in enumerate(
        _normalise_text(path.read_text(encoding="utf-8")).splitlines(), start=1
    ):
        members = _MEMBERS_FIELD.match(line)
        if members is not None:
            members_fields += 1
            arguments = members.group(1)
            if "max_length" in arguments:
                problems.append(
                    f"{BATCH_DTO.as_posix()}:{number}: members declares a static "
                    "max_length (published as maxItems); the ceiling is deployment policy"
                )
            if "min_length=1" not in arguments:
                problems.append(
                    f"{BATCH_DTO.as_posix()}:{number}: members must keep min_length=1"
                )
        ceiling = _MAX_MEMBERS_FIELD.match(line)
        if ceiling is not None:
            arguments = ceiling.group(1)
            if "le=" in arguments or "lt=" in arguments:
                problems.append(
                    f"{BATCH_DTO.as_posix()}:{number}: max_members declares a static "
                    "ceiling; the advertised policy is the live bound"
                )
            if "ge=1" not in arguments:
                problems.append(
                    f"{BATCH_DTO.as_posix()}:{number}: max_members must keep ge=1"
                )
    if members_fields == 0:
        problems.append(
            f"{BATCH_DTO.as_posix()}: no members declaration with Field(...) was "
            "found; update this guard if the contract moved"
        )
    if problems:
        return Check(
            "offline.batch-dto-bounds",
            STATUS_FAIL,
            _detail("the batch DTOs publish a static deployment-derived bound", " | ".join(problems)),
        )
    return Check(
        "offline.batch-dto-bounds",
        STATUS_PASS,
        "the batch DTOs keep a live member bound and no static maxItems",
    )


def _upload_sources(root: Path) -> list[Path]:
    """Return the production source files of the upload feature."""
    directory = root / UPLOAD_DIR
    sources: list[Path] = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or path.suffix not in {".ts", ".tsx"}:
            continue
        relative = path.relative_to(root).as_posix()
        if any(marker in f"/{relative}" for marker in _TEST_FILE_MARKERS):
            continue
        sources.append(path)
    return sources


def _ui_limits_check(root: Path) -> Check:
    """Reject a reintroduced hardcoded upload policy copy."""
    directory = root / UPLOAD_DIR
    if not directory.is_dir():
        return Check(
            "offline.ui-limits",
            STATUS_FAIL,
            f"{UPLOAD_DIR.as_posix()} is missing; update this guard if the feature moved",
        )
    problems: list[str] = []
    for path in _upload_sources(root):
        relative = path.relative_to(root).as_posix()
        for number, line in enumerate(
            _normalise_text(path.read_text(encoding="utf-8")).splitlines(), start=1
        ):
            for name, pattern, remedy in UI_LIMIT_PATTERNS:
                match = pattern.search(line)
                if match:
                    problems.append(
                        f"{relative}:{number}: {name} ({match.group(0)!r}) returned a "
                        f"hardcoded limit; {remedy}"
                    )
    if problems:
        return Check(
            "offline.ui-limits",
            STATUS_FAIL,
            _detail("a known hardcoded UI limit returned", " | ".join(problems)),
        )
    return Check(
        "offline.ui-limits",
        STATUS_PASS,
        "the upload feature reads its policy from the advertised capability",
    )


_SPA_ROUTES_COMPONENT = re.compile(
    r"\bfunction\s+AppRoutes\b|\b(?:const|let|var)\s+AppRoutes\b"
)
_SPA_ROUTE_TAG = re.compile(r"<Route(?=[\s/>])")
_JS_ATTRIBUTE_NAME = re.compile(r"[A-Za-z_$][\w$]*")
_JS_QUOTES = frozenset({'"', "'", "`"})


def _skip_string(text: str, start: int) -> int | None:
    """Return the index just past the quoted string that starts at ``start``."""
    quote = text[start]
    index = start + 1
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == quote:
            return index + 1
        index += 1
    return None


def _matching_brace(text: str, start: int) -> int | None:
    """Return the index of the ``}`` that closes the ``{`` at ``start``."""
    if start >= len(text) or text[start] != "{":
        return None
    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if char in _JS_QUOTES:
            close = _skip_string(text, index)
            if close is None:
                return None
            index = close
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return None


def _opening_tag_end(text: str, start: int) -> int | None:
    """Return the index just past the ``>`` that closes the tag at ``start``."""
    depth = 0
    index = start + 1
    while index < len(text):
        char = text[index]
        if char in _JS_QUOTES:
            close = _skip_string(text, index)
            if close is None:
                return None
            index = close
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            if depth == 0:
                return None
            depth -= 1
        elif char == ">" and depth == 0:
            return index + 1
        index += 1
    return None


def _tag_attributes(fragment: str) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Return ``(name, kind, value)`` triples and problems for a tag body.

    ``kind`` is ``literal`` (a quoted string), ``expression`` (a braced value)
    or ``bare`` (a JSX boolean shorthand). A spread attribute is refused: it
    could carry a ``path`` the reader never sees.
    """
    attributes: list[tuple[str, str, str]] = []
    problems: list[str] = []
    index = 0
    length = len(fragment)
    while index < length:
        if fragment[index].isspace():
            index += 1
            continue
        if fragment[index] == "/":
            index += 1
            continue
        if fragment[index] == "{":
            end = _matching_brace(fragment, index)
            if end is None:
                problems.append("a spread attribute could not be read")
                return attributes, problems
            problems.append(
                f"the spread attribute {fragment[index:end + 1]!r} is not classifiable"
            )
            return attributes, problems
        name_match = _JS_ATTRIBUTE_NAME.match(fragment, index)
        if name_match is None:
            problems.append(f"cannot parse the attribute text {fragment[index:index + 24]!r}")
            return attributes, problems
        name = name_match.group(0)
        index = name_match.end()
        while index < length and fragment[index].isspace():
            index += 1
        if index >= length or fragment[index] != "=":
            attributes.append((name, "bare", ""))
            continue
        index += 1
        while index < length and fragment[index].isspace():
            index += 1
        if index >= length:
            problems.append(f"the {name} attribute has no value")
            return attributes, problems
        char = fragment[index]
        if char in {'"', "'"}:
            close = fragment.find(char, index + 1)
            if close < 0:
                problems.append(f"the {name} attribute has an unterminated string")
                return attributes, problems
            attributes.append((name, "literal", fragment[index + 1:close]))
            index = close + 1
        elif char == "{":
            end = _matching_brace(fragment, index)
            if end is None:
                problems.append(f"the {name} attribute has an unreadable expression")
                return attributes, problems
            attributes.append((name, "expression", fragment[index:end + 1]))
            index = end + 1
        else:
            problems.append(
                f"the {name} attribute value {fragment[index:index + 24]!r} is "
                "neither a literal nor an expression"
            )
            return attributes, problems
    return attributes, problems


def _string_set_literal(node: ast.expr) -> tuple[frozenset[str] | None, str]:
    """Return the string set a constant is bound to, or a refusal sentence."""
    target = node
    if isinstance(node, ast.Call):
        function = node.func
        if not (
            isinstance(function, ast.Name)
            and function.id in {"frozenset", "set"}
            and len(node.args) == 1
            and not node.keywords
        ):
            return None, "the value is not a frozenset(...) or set(...) call"
        target = node.args[0]
    try:
        value = ast.literal_eval(target)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None, "the value is not a literal"
    if not isinstance(value, (set, frozenset)):
        return None, f"the value is a {type(value).__name__}, not a set of strings"
    if not all(isinstance(item, str) for item in value):
        return None, "the set carries a member that is not a string"
    return frozenset(value), ""


def _module_string_set(tree: ast.Module) -> tuple[frozenset[str] | None, str]:
    """Return the module-level fallback vocabulary declared in ``app.py``."""
    bindings: list[ast.expr] = []
    for statement in tree.body:
        if isinstance(statement, ast.Assign):
            targets = list(statement.targets)
        elif isinstance(statement, ast.AnnAssign):
            targets = [statement.target]
        else:
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == SPA_SEGMENTS_SYMBOL
            for target in targets
        ):
            continue
        if statement.value is None:
            return None, f"{SPA_SEGMENTS_SYMBOL} is declared without a value"
        bindings.append(statement.value)
    if not bindings:
        return (
            None,
            f"{SPA_SEGMENTS_SYMBOL} is not declared at module scope; the fallback "
            "vocabulary must stay inspectable",
        )
    if len(bindings) > 1:
        return (
            None,
            f"{SPA_SEGMENTS_SYMBOL} is declared {len(bindings)} times at module "
            "scope, so its value is ambiguous",
        )
    return _string_set_literal(bindings[0])


def _app_routes_body(text: str, problems: list[str]) -> tuple[int, int] | None:
    """Return the span of the ``AppRoutes`` component body, recording refusals."""
    matches = list(_SPA_ROUTES_COMPONENT.finditer(text))
    if not matches:
        problems.append("the AppRoutes component is not declared")
        return None
    if len(matches) > 1:
        problems.append(f"AppRoutes is declared {len(matches)} times")
        return None
    brace = text.find("{", matches[0].end())
    if brace < 0:
        problems.append("the AppRoutes component has no body")
        return None
    end = _matching_brace(text, brace)
    if end is None:
        problems.append("the AppRoutes component body could not be read")
        return None
    return brace, end


def _route_first_segment(kind: str, value: str, problems: list[str]) -> str | None:
    """Return the first segment of a Route path, or ``None`` (skip or refusal)."""
    if kind == "expression":
        problems.append(f"a Route declares path={value}; a literal path is required")
        return None
    if kind == "bare":
        problems.append("a Route declares a path attribute without a value")
        return None
    path = value.strip()
    if path in {"/", "*"}:
        return None
    if not path:
        problems.append("a Route declares an empty path")
        return None
    segment = path.lstrip("/").split("/", 1)[0]
    if not segment:
        problems.append(f"the Route path {value!r} has no first segment")
        return None
    return segment


def parse_spa_route_segments(text: str) -> tuple[frozenset[str], list[str]]:
    """Return the first path segments ``AppRoutes`` declares and any refusal.

    Element-only container routes, the root ``/`` and the catch-all ``*`` are
    not segments. A ``path={expression}``, a path attribute outside
    ``AppRoutes``, a spread attribute or any other unclassifiable construct is
    reported rather than skipped, so the guard can never pass a route it failed
    to understand.
    """
    problems: list[str] = []
    body = _app_routes_body(text, problems)
    if body is None:
        return frozenset(), problems
    body_start, body_end = body
    segments: set[str] = set()
    declared_routes = 0
    for match in _SPA_ROUTE_TAG.finditer(text):
        inside = body_start < match.start() < body_end
        where = "AppRoutes" if inside else "outside AppRoutes"
        tag_end = _opening_tag_end(text, match.start())
        if tag_end is None:
            problems.append(f"the Route element {where} could not be read")
            continue
        attributes, tag_problems = _tag_attributes(text[match.end():tag_end - 1])
        if tag_problems:
            problems.extend(f"{where}: {problem}" for problem in tag_problems)
            continue
        path_attribute = next(
            (attribute for attribute in attributes if attribute[0] == "path"), None
        )
        if path_attribute is None:
            if inside:
                declared_routes += 1
            continue
        if not inside:
            problems.append("a Route declares a path attribute outside AppRoutes")
            continue
        declared_routes += 1
        segment = _route_first_segment(
            path_attribute[1], path_attribute[2], problems
        )
        if segment is not None:
            segments.add(segment)
    if declared_routes == 0:
        problems.append(
            "no Route element is declared inside AppRoutes; update this guard if "
            "the routes moved"
        )
    return frozenset(segments), problems


def _spa_route_parity_check(root: Path) -> Check:
    """Compare the server SPA fallback vocabulary with the declared routes."""
    app_path = root / SPA_APP_MODULE
    routes_path = root / SPA_ROUTES_MODULE
    missing = [
        relative.as_posix()
        for relative, path in ((SPA_APP_MODULE, app_path), (SPA_ROUTES_MODULE, routes_path))
        if not path.is_file()
    ]
    if missing:
        return Check(
            "offline.spa-route-segments",
            STATUS_UNAVAILABLE,
            "the route parity guard cannot read " + ", ".join(missing),
        )
    try:
        tree = ast.parse(
            app_path.read_text(encoding="utf-8"), filename=SPA_APP_MODULE.as_posix()
        )
    except SyntaxError as exc:
        return Check(
            "offline.spa-route-segments",
            STATUS_UNAVAILABLE,
            f"{SPA_APP_MODULE.as_posix()} cannot be parsed: {exc}",
        )
    fallback, refusal = _module_string_set(tree)
    if fallback is None:
        return Check(
            "offline.spa-route-segments",
            STATUS_FAIL,
            f"{SPA_APP_MODULE.as_posix()}: {refusal}",
        )
    segments, problems = parse_spa_route_segments(
        _normalise_text(routes_path.read_text(encoding="utf-8"))
    )
    if problems:
        return Check(
            "offline.spa-route-segments",
            STATUS_FAIL,
            _detail(
                f"the route declarations in {SPA_ROUTES_MODULE.as_posix()} could "
                "not be classified",
                " | ".join(problems),
            ),
        )
    frontend_only = sorted(segments - fallback)
    server_only = sorted(fallback - segments)
    if frontend_only or server_only:
        drift: list[str] = []
        if frontend_only:
            drift.append(
                "declared by AppRoutes but missing from the SPA fallback: "
                + ", ".join(frontend_only)
            )
        if server_only:
            drift.append(
                "in the SPA fallback but not declared by AppRoutes: "
                + ", ".join(server_only)
            )
        return Check(
            "offline.spa-route-segments",
            STATUS_FAIL,
            _detail("SPA fallback and route declarations disagree", " | ".join(drift)),
        )
    return Check(
        "offline.spa-route-segments",
        STATUS_PASS,
        f"AppRoutes and the SPA fallback agree on {len(segments)} segments: "
        + ", ".join(sorted(segments)),
    )


def run_offline(root: Path, runner: ProcessRunner) -> list[Check]:
    """Run the offline lane and return one :class:`Check` per probe.

    This lane never invokes Docker: it reads tracked files and starts task 229's
    host-runnable generator through ``runner``, which is its only process. A
    partial checkout (for example a tree without ``frontend/``) is unavailable,
    never clean.
    """
    missing = _missing_directories(root)
    if missing:
        return [
            Check(
                "offline.inputs",
                STATUS_UNAVAILABLE,
                "the offline lane needs a full checkout; missing directories: "
                + ", ".join(missing),
            )
        ]
    artifact_check, document = _openapi_check(root)
    return [
        _catalog_check(root, runner),
        artifact_check,
        _constraints_check(root, document),
        _generated_modules_check(root),
        _compose_projection_check(root),
        _batch_dto_check(root),
        _ui_limits_check(root),
        _spa_route_parity_check(root),
    ]


# ---------------------------------------------------------------------------
# Contracts checks
# ---------------------------------------------------------------------------


def _docker_engine_check(root: Path, runner: ProcessRunner) -> Check:
    """Return a pass only when the Docker engine answers, never on trust."""
    try:
        code, stdout, stderr = runner(
            ["docker", "info", "--format", "{{.ServerVersion}}"], cwd=str(root)
        )
    except OSError as exc:
        return Check(
            "contracts.docker-engine",
            STATUS_UNAVAILABLE,
            f"the Docker CLI cannot be started: {exc}",
        )
    if code != 0:
        return Check(
            "contracts.docker-engine",
            STATUS_UNAVAILABLE,
            _detail(
                "the Docker engine is unavailable; --contracts cannot run and is "
                "never reported clean",
                stderr,
            ),
        )
    version = stdout.strip() or "unknown"
    return Check(
        "contracts.docker-engine",
        STATUS_PASS,
        f"Docker engine {version} is available",
    )


def _export_check(root: Path, runner: ProcessRunner) -> Check:
    """Compare the committed OpenAPI document with the live app in ``test-app``."""
    if not (root / TEST_COMPOSE).is_file():
        return Check(
            "contracts.openapi-export",
            STATUS_FAIL,
            f"{TEST_COMPOSE.as_posix()} is missing; the pinned test image cannot be reached",
        )
    argv = [
        "docker",
        "compose",
        "-p",
        "mkobi-test",
        "-f",
        str(root / TEST_COMPOSE),
        "run",
        "--rm",
        "--no-deps",
        "test-app",
        "python",
        "/app/.ai/tools/export_openapi.py",
        "--check",
    ]
    try:
        code, stdout, stderr = runner(argv, cwd=str(root))
    except OSError as exc:
        return Check(
            "contracts.openapi-export",
            STATUS_UNAVAILABLE,
            f"the test image could not be started: {exc}",
        )
    combined = f"{stdout}\n{stderr}"
    if code == 0:
        return Check(
            "contracts.openapi-export",
            STATUS_PASS,
            f"{OPENAPI_DOCUMENT.as_posix()} matches the live application",
        )
    if code == 1 and (
        "out of date" in combined or "not found" in combined
    ):
        return Check(
            "contracts.openapi-export",
            STATUS_FAIL,
            _detail(
                f"{OPENAPI_DOCUMENT.as_posix()} is stale against the live app; "
                "regenerate it in the pinned test-app image and commit the result",
                combined,
            ),
        )
    return Check(
        "contracts.openapi-export",
        STATUS_UNAVAILABLE,
        _detail(
            "the OpenAPI export check could not complete in the test image",
            combined,
        ),
    )


def _typescript_check(root: Path, runner: ProcessRunner) -> Check:
    """Run 223's generated-contract check with the host Node toolchain."""
    script = root / NODE_CHECK_SCRIPT
    if not script.is_file():
        return Check(
            "contracts.typescript-projection",
            STATUS_FAIL,
            f"{NODE_CHECK_SCRIPT.as_posix()} is missing; the generated contract "
            "cannot be checked",
        )
    try:
        code, stdout, stderr = runner(
            ["node", str(script), "--check"], cwd=str(root)
        )
    except OSError as exc:
        return Check(
            "contracts.typescript-projection",
            STATUS_UNAVAILABLE,
            f"the host Node runtime is unavailable: {exc}",
        )
    combined = f"{stdout}\n{stderr}"
    if code == 0:
        return Check(
            "contracts.typescript-projection",
            STATUS_PASS,
            "the generated TypeScript modules match the committed OpenAPI document",
        )
    if code == 1 and ("out of date" in combined or "missing" in combined):
        return Check(
            "contracts.typescript-projection",
            STATUS_FAIL,
            _detail(
                "the generated TypeScript modules are stale; run "
                "'npm --prefix frontend run generate' and commit the result",
                combined,
            ),
        )
    return Check(
        "contracts.typescript-projection",
        STATUS_UNAVAILABLE,
        _detail(
            "the TypeScript projection check could not run (is 'fe-install' "
            "complete and is Node on PATH?)",
            combined,
        ),
    )


def run_contracts(root: Path, runner: ProcessRunner) -> list[Check]:
    """Run the contracts lane and return one :class:`Check` per probe.

    The Docker engine is probed first. A missing engine returns exactly one
    unavailable check: the lane never proceeds to a result it cannot support.
    """
    engine = _docker_engine_check(root, runner)
    if engine.status != STATUS_PASS:
        return [engine]
    return [
        engine,
        _export_check(root, runner),
        _typescript_check(root, runner),
    ]


# ---------------------------------------------------------------------------
# Verdict and command line
# ---------------------------------------------------------------------------


def verdict(checks: Sequence[Check]) -> tuple[str, int]:
    """Return ``(verdict, exit_code)`` with precedence ``2 -> 1 -> 0``."""
    if any(check.status == STATUS_UNAVAILABLE for check in checks):
        return STATUS_UNAVAILABLE, EXIT_UNAVAILABLE
    if any(check.status == STATUS_FAIL for check in checks):
        return "findings", EXIT_FINDINGS
    if not checks:
        return STATUS_UNAVAILABLE, EXIT_UNAVAILABLE
    return "clean", EXIT_CLEAN


def _emit(lane: str, checks: Sequence[Check]) -> int:
    """Print one line per check and return the lane's exit code."""
    name, exit_code = verdict(checks)
    sys.stdout.write(f"config-check --{lane}\n")
    for check in checks:
        sys.stdout.write(f"  [{check.status}] {check.id}: {check.detail}\n")
    sys.stdout.write(f"verdict: {name} (exit {exit_code})\n")
    return exit_code


def _build_parser() -> _UsageParser:
    """Return the CLI parser, accepting both PowerShell and POSIX spellings."""
    parser = _UsageParser(
        prog="config_check.py",
        description="Check configuration and contract drift in two explicit lanes.",
        allow_abbrev=False,
    )
    lane = parser.add_mutually_exclusive_group(required=True)
    lane.add_argument(
        "-Offline",
        "--offline",
        dest="offline",
        action="store_true",
        help="Host-only drift checks: catalog, OpenAPI artifact, policy guards.",
    )
    lane.add_argument(
        "-Contracts",
        "--contracts",
        dest="contracts",
        action="store_true",
        help="OpenAPI-to-TypeScript drift; requires the Docker engine and Node.",
    )
    parser.add_argument(
        "-Root",
        "--root",
        dest="root",
        type=Path,
        default=None,
        help="Repository root to check (default: the checkout holding this tool).",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    process_runner: ProcessRunner | None = None,
    repo_root: Path | None = None,
) -> int:
    """Run the configuration/contract check CLI and return its exit code."""
    try:
        options = _build_parser().parse_args(argv)
        root = Path(repo_root) if repo_root is not None else (
            options.root if options.root is not None else _repo_root()
        )
        root = root.resolve()
        if options.offline:
            return _emit(
                LANE_OFFLINE,
                run_offline(root, process_runner or _default_process_runner),
            )
        return _emit(
            LANE_CONTRACTS,
            run_contracts(root, process_runner or _default_process_runner),
        )
    except UsageError as exc:
        logger.error("usage error: %s", exc)
        return EXIT_USAGE
    except Exception:  # noqa: BLE001 - the CLI must never crash into "clean"
        logger.exception("configuration check failed unexpectedly")
        return EXIT_UNAVAILABLE


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(message)s",
        stream=sys.stderr,
    )
    raise SystemExit(main())
