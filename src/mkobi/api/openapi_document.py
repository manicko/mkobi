"""Deterministic rendering of the backend OpenAPI contract.

This module is the single owner of the OpenAPI document that the TypeScript
contract pipeline consumes. It imports the FastAPI application under a synthetic
test environment (mirroring ``.ai/tools/generate_api_inventory.py``) and
serialises the result with a stable key order and no timestamp, so two renders
in the same pinned image are byte-identical.

Importing ``mkobi.main`` builds the application but never runs its lifespan and
never opens a database or Redis connection, so the functions here are safe to
call in-process from tests. The document is generated *from* the application
metadata, never from resolved settings, so no environment value or secret can
enter the artifact.

Generation must run inside the ``test-app`` image: the Windows host has no
``libmagic`` and cannot import ``mkobi.main``. The thin CLI in
``.ai/tools/export_openapi.py`` wraps :func:`render_openapi_text`; tests import
the functions here directly without a shell.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, cast

# Synthetic defaults for a standalone render. They mirror the inventory
# generator so both artifacts resolve configuration the same way. The JWT value
# is an obvious placeholder, never a real secret, and the rendered document
# never echoes any environment value.
_SYNTHETIC_ENV = "test"
_SYNTHETIC_JWT_SECRET = "test_secret_key_change_in_production"

# The committed document path, relative to the repository root.
DEFAULT_OUTPUT = Path(".ai/context/openapi.json")


def _repo_root() -> Path:
    """Return the repository root holding ``src`` above this module."""
    return Path(__file__).resolve().parents[3]


def _prepare_environment() -> None:
    """Install the synthetic defaults before the first application import."""
    os.environ.setdefault("ENV", _SYNTHETIC_ENV)
    os.environ.setdefault("JWT__SECRET_KEY", _SYNTHETIC_JWT_SECRET)
    source_root = _repo_root() / "src"
    if str(source_root) not in sys.path:
        sys.path.insert(0, str(source_root))


def _load_app() -> Any:
    """Import and return the application object without connecting to anything.

    Importing ``mkobi.main`` has no side effect beyond building the app; no
    lifespan runs and no database or Redis connection opens.
    """
    _prepare_environment()
    from mkobi.main import app

    return app


def _reproducible_epoch() -> int | None:
    """Return the pinned build epoch, or ``None`` when ``SOURCE_DATE_EPOCH`` is unset.

    ``SOURCE_DATE_EPOCH`` is the repository's reproducibility convention. The
    OpenAPI document carries no timestamp, so the value is deliberately not
    embedded; it is validated here so a malformed pin fails loudly instead of
    silently producing an unreproducible artifact.
    """
    raw = os.environ.get("SOURCE_DATE_EPOCH")
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(
            "SOURCE_DATE_EPOCH must be an integer number of seconds, "
            f"got {raw!r}"
        ) from exc


def render_openapi_document() -> dict[str, Any]:
    """Return the live FastAPI OpenAPI document as a mapping."""
    document = _load_app().openapi()
    return cast("dict[str, Any]", document)


def serialise_openapi_document(document: dict[str, Any]) -> str:
    """Return the canonical JSON text, with a trailing newline.

    Keys are sorted so the byte order is independent of construction order and
    Python version, inserts are indented consistently, and non-ASCII characters
    are preserved. The document carries no timestamp, so repeated renders in the
    same image are byte-identical; ``SOURCE_DATE_EPOCH`` therefore needs no
    substitution and none is performed (a future timestamp-bearing addition must
    be derived from it, never from the wall clock).
    """
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def render_openapi_text() -> str:
    """Return the canonical OpenAPI document text.

    ``SOURCE_DATE_EPOCH`` is validated (never embedded) so a pinned reproducible
    build fails loudly on a malformed value while the timestamp-free output stays
    identical across runs.
    """
    _reproducible_epoch()
    return serialise_openapi_document(render_openapi_document())


def write_openapi_document(output: Path) -> None:
    """Render the document and write it to ``output`` as UTF-8 with LF endings."""
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_openapi_text(), encoding="utf-8", newline="\n")


def check_openapi_document(output: Path) -> int:
    """Return 0 when ``output`` matches the live document, 1 on drift.

    Writes nothing: the comparison reads the committed text, renders the live
    document, and compares the two. Line endings are normalised so a CRLF
    checkout does not report a false drift.
    """
    if not output.is_file():
        sys.stderr.write(f"OpenAPI document not found: {output}\n")
        return 1
    committed_text = output.read_text(encoding="utf-8").replace("\r\n", "\n")
    if render_openapi_text() == committed_text:
        sys.stdout.write(f"OpenAPI document is current: {output}\n")
        return 0
    sys.stderr.write(
        f"OpenAPI document is out of date: {output}\n"
        "Regenerate it inside the pinned test-app image and commit the result.\n"
    )
    return 1
