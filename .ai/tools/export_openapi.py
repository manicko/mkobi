"""Export or check the deterministic OpenAPI document.

Thin CLI over :mod:`mkobi.api.openapi_document`, which owns the rendering and
the comparison. This file only resolves the repository root, ensures ``src`` is
importable, and parses arguments.

It must run inside the pinned ``test-app`` image: the Windows host has no
``libmagic`` and cannot import ``mkobi.main``. The development wiring:

    docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm \\
      --no-deps -v "<repo>/.ai/context:/app/.ai/context" test-app \\
      python /app/.ai/tools/export_openapi.py [--output <path>] [--check]

``--check`` compares the committed document with the live application and writes
nothing, so a stale artifact fails without dirtying the working tree.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

# The repository root holds ``src``; in the container the script sits at
# ``/app/.ai/tools/export_openapi.py`` so the root is two parents up.
_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC_ROOT = _REPO_ROOT / "src"
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from mkobi.api.openapi_document import (  # noqa: E402
    DEFAULT_OUTPUT,
    check_openapi_document,
    write_openapi_document,
)

logger = logging.getLogger(__name__)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the exporter CLI and return its process exit code."""
    parser = argparse.ArgumentParser(
        description="Export or check the deterministic backend OpenAPI document."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Document path to write or check (default: .ai/context/openapi.json).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Compare the committed document with the live app; write nothing.",
    )
    args = parser.parse_args(argv)
    if args.check:
        return check_openapi_document(args.output)
    write_openapi_document(args.output)
    sys.stdout.write(f"Wrote OpenAPI document to {args.output}\n")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    raise SystemExit(main())
