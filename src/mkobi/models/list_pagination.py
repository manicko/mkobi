"""Shared list-pagination contract for collection-returning GET routes.

Twelve admin/collection endpoints publish the same ``skip``/``limit`` query
pair: zero records skipped by default, one page of at most 1000 records, and 100
records per page by default. The numbers and the prose that advertises the
maximum live here, so no route can disagree with another by re-typing the bound.

The factories return a fresh :class:`fastapi.Query` on every call. FastAPI
records per-parameter state on the ``FieldInfo`` it is handed, so a single shared
instance would leak that state between routes.
"""

from typing import Any

from fastapi import Query

# The shared list contract: one authoritative default and upper bound.
DEFAULT_LIST_LIMIT = 100
MAX_LIST_LIMIT = 1000
DEFAULT_LIST_SKIP = 0

# The skip description is reused verbatim. The limit description derives its
# number from :data:`MAX_LIST_LIMIT`, so the prose "max. 1000" is never re-typed
# at a call site.
SKIP_DESCRIPTION = "Number of records to skip for pagination"
LIST_LIMIT_DESCRIPTION = f"Maximum number of records (max. {MAX_LIST_LIMIT})"


def list_skip_query() -> Any:
    """Return the shared ``skip`` query parameter: default 0, minimum 0."""
    return Query(DEFAULT_LIST_SKIP, ge=0, description=SKIP_DESCRIPTION)


def list_limit_query() -> Any:
    """Return the shared ``limit`` query parameter: default 100, range 1..1000."""
    return Query(
        DEFAULT_LIST_LIMIT,
        ge=1,
        le=MAX_LIST_LIMIT,
        description=LIST_LIMIT_DESCRIPTION,
    )
