"""Generate the machine-readable API capability inventory.

The inventory at ``.ai/context/api-inventory.json`` is the machine-readable
companion of ``docs/99-reference/api-capability-inventory.md``. It is generated
from the live FastAPI application, never hand-edited: every mounted
``APIRoute`` becomes one record with its raw path template, method, tags, auth
classification and response-model name.

Generation must run inside the ``test-app`` image (the Windows host has no
``libmagic``, so importing ``mkobi.main`` fails on the host). The development
Makefile wraps that requirement as ``.\\Makefile.ps1 api-inventory`` and
``.\\Makefile.ps1 api-inventory -Check``.

Determinism: records are emitted sorted by ``(path, method)`` and record keys
are written in a fixed alphabetical order, so a regeneration produces a stable,
reviewable diff. ``generated_at`` is read from ``SOURCE_DATE_EPOCH`` when that
environment variable is set, otherwise it is the current UTC time; repeated
runs with the same ``SOURCE_DATE_EPOCH`` are byte-identical.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute

logger = logging.getLogger(__name__)

# The committed inventory path, relative to the repository root.
_DEFAULT_OUTPUT = Path(".ai/context/api-inventory.json")

# Metadata written verbatim into the document.
_SCHEMA_VERSION = 1
_GENERATOR_NOTE = "See docs/99-reference/api-capability-inventory.md > Maintenance"

# Dependency callables that classify a route's authorization gate, in the order
# the document's convention resolves them: the strongest gate wins.
_ADMIN_DEPENDENCY = "require_admin_role"

# The layout surface resolves a scoped guard of equal strength (register row
# DP-12-C: same admin prerequisite, refused with the policy code). It classifies
# as the shared admin gate so the inventory never understates that prerequisite.
_LAYOUT_ADMIN_DEPENDENCY = "require_layout_admin_role"

_DASHBOARD_ADMIN_DEPENDENCY = "require_dashboard_admin_access"
_DASHBOARD_EDIT_DEPENDENCY = "require_dashboard_write_access"
_DASHBOARD_VIEW_DEPENDENCY = "require_dashboard_read_access"
_INGESTION_BATCH_SERVICE_DEPENDENCY = "get_ingestion_batch_service"
_EDITOR_DEPENDENCY = "require_editor_role"
_CURRENT_USER_DEPENDENCY = "get_current_user_dependency"


def _repo_root() -> Path:
    """Return the repository root that holds this script under ``.ai/tools``."""
    return Path(__file__).resolve().parents[2]


def _load_app() -> Any:
    """Import and return the application object without connecting to anything.

    The environment defaults are set before the first application import so a
    standalone CLI run resolves configuration exactly like the test suite does.
    Importing ``mkobi.main`` has no side effect beyond building the app; no
    database or Redis connection is opened.
    """
    os.environ.setdefault("ENV", "test")
    os.environ.setdefault("JWT__SECRET_KEY", "test_secret_key_change_in_production")
    source_root = _repo_root() / "src"
    if str(source_root) not in sys.path:
        sys.path.insert(0, str(source_root))
    from mkobi.main import app

    return app


def _dependency_names(dependant: Dependant) -> set[str]:
    """Return every callable name reachable from ``dependant``'s graph."""
    names: set[str] = set()
    stack: list[Dependant] = list(dependant.dependencies)
    while stack:
        dependency = stack.pop()
        name = getattr(dependency.call, "__name__", "")
        if name:
            names.add(name)
        stack.extend(dependency.dependencies)
    return names


def _classify_auth(method: str, path: str, dependency_names: set[str]) -> str:
    """Return the gate label for one operation.

    The labels follow the existing records' convention (see the Authorization
    Gates table in the reference document). Service-level gates are inferred
    from the route plus its resolved dependencies because the ingestion-batch
    service enforces dashboard scope inside the service, not on the route.
    """
    if (
        _ADMIN_DEPENDENCY in dependency_names
        or _LAYOUT_ADMIN_DEPENDENCY in dependency_names
    ):
        return "admin"
    if _DASHBOARD_ADMIN_DEPENDENCY in dependency_names:
        return "dashboard:admin"
    if _DASHBOARD_EDIT_DEPENDENCY in dependency_names:
        return "dashboard:edit"
    if _DASHBOARD_VIEW_DEPENDENCY in dependency_names:
        return "dashboard:view"
    if _INGESTION_BATCH_SERVICE_DEPENDENCY in dependency_names:
        if method == "GET" and path.endswith("/{batch_id}"):
            return "service:ingestion-batch(view)"
        return "service:ingestion-batch(edit)"
    if (
        _EDITOR_DEPENDENCY in dependency_names
        or _CURRENT_USER_DEPENDENCY in dependency_names
    ):
        return "authenticated"
    return "anonymous"


def _clean_type_name(text: str) -> str:
    """Strip the ``typing.`` module prefix from a type rendering."""
    return text.replace("typing.", "")


def _response_model_name(model: Any) -> str | None:
    """Render a route's response model the way the committed inventory does.

    Classes are named by their bare class name. A ``list[...]`` wrapper keeps
    the item's bare name (so ``list[dict[str, Any]]`` becomes ``list[dict]``),
    matching the records generated before this script existed. Other generic
    renderings drop the ``typing.`` prefix (``dict[str, Any]``).
    """
    if model is None:
        return None
    origin = getattr(model, "__origin__", None)
    args = getattr(model, "__args__", ())
    if origin is list and args:
        inner = args[0]
        return f"list[{getattr(inner, '__name__', _clean_type_name(str(inner)))}]"
    if isinstance(model, type):
        return model.__name__
    return _clean_type_name(str(model))


def _operations(app: Any) -> list[dict[str, Any]]:
    """Return one record per mounted operation, sorted by ``(path, method)``."""
    records: list[dict[str, Any]] = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        names = _dependency_names(route.dependant)
        for method in sorted(route.methods or set()):
            method_upper = method.upper()
            records.append({
                "auth": _classify_auth(method_upper, route.path, names),
                "method": method_upper,
                "path": route.path,
                "response_model": _response_model_name(route.response_model),
                "tags": list(route.tags),
            })
    records.sort(key=lambda record: (record["path"], record["method"]))
    return records


def _generated_at() -> str:
    """Return the document timestamp in ``...Z`` form.

    ``SOURCE_DATE_EPOCH`` pins the value for reproducible runs; otherwise the
    current UTC time is used.
    """
    source_epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if source_epoch:
        moment = datetime.fromtimestamp(int(source_epoch), tz=UTC)
    else:
        moment = datetime.now(UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def build_inventory() -> dict[str, Any]:
    """Build and return the full inventory document.

    The returned mapping follows the committed file's top-level key order:
    ``schema_version``, ``generated_at``, ``generator``, ``operations``.
    """
    app = _load_app()
    return {
        "schema_version": _SCHEMA_VERSION,
        "generated_at": _generated_at(),
        "generator": _GENERATOR_NOTE,
        "operations": _operations(app),
    }


def _serialise(document: dict[str, Any]) -> str:
    """Return the canonical JSON text, with a trailing newline."""
    return json.dumps(document, indent=2) + "\n"


def _write_inventory(output: Path) -> None:
    """Write the inventory document to ``output``."""
    document = build_inventory()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(_serialise(document), encoding="utf-8", newline="\n")
    sys.stdout.write(f"Wrote API inventory to {output}\n")
    logger.info("Wrote API inventory to %s", output)


def _check_inventory(output: Path) -> int:
    """Return 0 when the committed inventory matches, 1 on drift.

    ``generated_at`` is metadata, not route drift, so the committed value is
    reused before comparing. Line endings are normalised so a CRLF checkout does
    not report a false drift.
    """
    if not output.is_file():
        sys.stderr.write(f"Inventory not found: {output}\n")
        return 1
    committed_text = output.read_text(encoding="utf-8").replace("\r\n", "\n")
    committed = json.loads(committed_text)
    document = build_inventory()
    document["generated_at"] = committed.get("generated_at")
    if _serialise(document) == committed_text:
        sys.stdout.write(f"API inventory is current: {output}\n")
        return 0
    sys.stderr.write(
        f"API inventory is out of date: {output}\n"
        "Run '.\\.Makefile.ps1 api-inventory' and commit the result.\n"
    )
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    """Run the generator CLI and return its process exit code."""
    parser = argparse.ArgumentParser(
        description="Generate or check the machine-readable API inventory."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=_DEFAULT_OUTPUT,
        help="Inventory path to write or check (default: .ai/context/api-inventory.json).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Compare the committed inventory with the live app; write nothing.",
    )
    args = parser.parse_args(argv)
    if args.check:
        return _check_inventory(args.output)
    _write_inventory(args.output)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    raise SystemExit(main())
