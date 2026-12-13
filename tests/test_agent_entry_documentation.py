"""Agent entry documentation and API inventory drift guards.

A fresh coding agent lands on this repository through two self-describing
artifacts: ``AGENTS.md`` (its key-link list) and ``.ai/context/commands.md``
(the command reference). A third artifact, ``.ai/context/api-inventory.json``,
is the machine-readable answer to "what can I call, and how is it gated?".
Nothing connected these artifacts to the code they describe, so they could rot
silently: the repository had already paid for exactly this failure class when
the orphaned ``/filters`` CRUD was removed by hand and when the ingestion-batch
routes went missing from the dashboard-scope-access sweep.

This module pins two contracts, both cheap and both observing structure rather
than text:

* **Referenced-path existence.** Every local filesystem path referenced by
  ``AGENTS.md`` and ``.ai/context/commands.md`` must exist in the checkout.
  Only existence is asserted -- never line content -- so the guards survive
  ordinary prose edits. A dead link (the class of defect GAP-2 recorded) fails
  the suite.
* **Inventory coverage.** Every mounted ``APIRoute`` in the live application
  (``mkobi.main.app``) must appear in the committed
  ``.ai/context/api-inventory.json``, and every committed inventory entry must
  correspond to a live route. Adding or renaming a route without regenerating
  the inventory therefore fails this module; that is the point.

**How to regenerate the inventory.** The JSON is generated, never hand-edited.
The tracked generator is ``.ai/tools/generate_api_inventory.py``; it must run
inside the ``test-app`` container image (the Windows host has no ``libmagic``,
so importing ``mkobi.main`` fails on the host). From the repository root run
``.\\Makefile.ps1 api-inventory`` to regenerate and
``.\\Makefile.ps1 api-inventory -Check`` to verify without writing. The
generator walks ``app.routes`` for ``APIRoute`` objects and emits the operation
list sorted by ``(path, method)``. Regenerate and commit the result whenever a
route is added, renamed, or removed.

**Extraction rules.** The guards read the two Markdown artifacts as text and
apply deterministic, documented rules (each helper below states its rule):

* ``AGENTS.md``: markdown link targets ``[label](target)`` whose target names a
  local filesystem location. Targets may be absolute Windows paths
  (``C:/py_dev/mkobi/...``), repo-relative POSIX paths, or a directory inside
  the repository (e.g. ``.ai/context``). URLs (``http://``, ``https://``,
  ``mailto:``) and pure-fragment anchors (``#...``) are not local paths.
* ``.ai/context/commands.md``: backtick-quoted tokens that name a repository
  location. A token qualifies when it contains a path separator (``/`` or
  ``\\``) and begins with one of the known repo-root prefixes. Shell commands,
  absolute host paths outside the repository, placeholder files (such as
  ``.env`` files or ``<path>``) and URLs are excluded. Backslashes are
  normalised to ``/`` before resolution.

Collecting this module imports ``mkobi.main`` at module scope (the same app
recipe its neighbours use), whose import graph reaches ``file_processing.py``
and therefore ``libmagic``: the module collects in the test container only,
never on the Windows host. That container is where the guarded artifacts are
read: ``docker/docker-compose.test.yml`` bind-mounts ``AGENTS.md`` and the
``.ai/`` tree into ``/app`` for exactly this guard, alongside the existing
``tests/``, ``src/``, ``docs/``, ``docker/``, ``alembic/`` and ``Makefile.ps1``
mounts.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import types
from pathlib import Path

from fastapi.routing import APIRoute

# The application import recipe shared with ``tests/test_router_declarations.py``.
# Set before importing the app so config resolution succeeds at collection time.
os.environ.setdefault("ENV", "test")
os.environ.setdefault("JWT__SECRET_KEY", "test_secret_key_change_in_production")

from mkobi.config import clear_config_cache  # noqa: E402  (must follow env bootstrap)

clear_config_cache()

from mkobi.main import app  # noqa: E402  (must follow env bootstrap and cache reset)

# The repository root: inside the test container this is the mounted ``/app``
# (``tests/`` sits one level below it); on the Windows host it is the checkout.
_REPO_ROOT = Path(__file__).resolve().parents[1]

# The guarded artifacts, relative to the repository root.
_AGENTS_MD = Path("AGENTS.md")
_COMMANDS_MD = Path(".ai/context/commands.md")
_INVENTORY_JSON = Path(".ai/context/api-inventory.json")
_GENERATOR_PY = Path(".ai/tools/generate_api_inventory.py")

# Markdown link syntax: ``[label](target)``. The target group captures up to the
# closing parenthesis; an optional title after the target is ignored.
_MARKDOWN_LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")

# Backtick-quoted inline-code spans: `` `token` ``.
_BACKTICK_SPAN = re.compile(r"`([^`\n]+)`")

# Link/token prefixes that are a URL scheme or a fragment, not a filesystem path.
_URL_PREFIXES = ("http://", "https://", "mailto:", "ftp://", "#")

# The known repository-root prefixes a backtick token may begin with. A token
# containing a separator but starting with none of these is not a repo path:
# that excludes shell commands (``.\Makefile.ps1 test``) and absolute host paths
# outside the repository.
_REPO_PATH_PREFIXES = (
    "docs/",
    ".ai/",
    ".kilo/",
    "docker/",
    "tests/",
    "frontend/",
    "src/",
    "alembic/",
    "backups/",
)

# Exact repo-root-relative names that are repository locations in their own
# right (no separator after the name).
_REPO_PATH_EXACT = frozenset({"Makefile.ps1", "AGENTS.md"})

# Absolute Windows paths already inside the repository are reduced to a
# repo-relative path by stripping one of these checkout-root spellings. Both the
# host spelling and the in-container spelling are accepted so the same link
# resolves wherever the suite runs.
_ABSOLUTE_REPO_ROOT_PREFIXES = (
    "C:/py_dev/mkobi",
    "/app",
)


def _repo_root() -> Path:
    """Return the repository root directory of the running process.

    Inside the test container this is the mounted ``/app``; on the Windows host
    it is the checkout root.
    """
    return _REPO_ROOT


def _repo_path_roots() -> tuple[Path, ...]:
    """Return the checkout roots a repo-relative path may exist under.

    The mount layout is identical in both tiers (``tests/``, ``docs/``, ``.ai/``
    and the root files sit under a single repository root), so one root -- the
    running process's repository root -- is sufficient. The helper exists as a
    single seam should a future mount layout need a second candidate.
    """
    return (_repo_root(),)


def _path_exists(relative_path: str) -> bool:
    """Return whether a resolved repo-relative path exists in any checkout root."""
    if not relative_path:
        return True
    return any((root / relative_path).exists() for root in _repo_path_roots())


def _normalise_root_relative(token: str) -> str | None:
    """Return a repo-root-relative path for ``token``, or ``None``.

    ``None`` means the token is not a local repository path: it is a shell
    command, an absolute host path outside the repository, a placeholder, or a
    URL. Absolute Windows paths already inside the repository are reduced to a
    repo-relative path; any other ``C:`` path is an unrelated host location.
    """
    candidate = token.strip().strip('"').strip("'").replace("\\", "/")
    if not candidate or candidate.startswith(_URL_PREFIXES):
        return None

    # A markdown link target may carry a ``#fragment`` that names a heading, not
    # a filesystem location; drop it so the link resolves to its file. A pure
    # ``#fragment`` never reaches here - it matches ``_URL_PREFIXES`` above - so
    # the extractor still skips it entirely.
    candidate = candidate.split("#", 1)[0]
    if not candidate:
        return None

    # Absolute Windows path (``C:/...``). Reduce it by stripping a recognised
    # checkout-root prefix; without one it is an unrelated host location.
    if re.match(r"^[A-Za-z]:/", candidate):
        for prefix in _ABSOLUTE_REPO_ROOT_PREFIXES:
            if candidate == prefix:
                return ""
            if candidate.startswith(prefix + "/"):
                return candidate[len(prefix) + 1 :]
        return None

    # POSIX-absolute path outside the repository (e.g. ``/dev/null``).
    if candidate.startswith("/"):
        return None

    return candidate


def _extract_agents_md_links() -> list[str]:
    """Return repo-root-relative paths linked from ``AGENTS.md``.

    Extraction rule: every markdown link target whose resolved value names a
    local filesystem location. URLs and pure-fragment anchors are skipped;
    absolute Windows paths inside the repository become repo-relative paths.
    Duplicates are collapsed, order preserved.
    """
    text = (_repo_root() / _AGENTS_MD).read_text(encoding="utf-8")
    paths: list[str] = []
    for match in _MARKDOWN_LINK.finditer(text):
        target = _normalise_root_relative(match.group(1))
        if target and target not in paths:
            paths.append(target)
    return paths


def _is_repo_path_token(token: str) -> bool:
    """Return whether a backtick token names a repository location.

    A token qualifies when, after normalising ``\\`` to ``/``, it contains a
    separator and begins with one of the known repo-root prefixes, or is one of
    the exact repo-root-relative names (``Makefile.ps1``, ``AGENTS.md``). Shell
    commands, absolute host paths, URLs and placeholder tokens fail the prefix
    test and are excluded.
    """
    if not token or token.startswith(_URL_PREFIXES):
        return False
    candidate = token.strip().replace("\\", "/")
    if re.match(r"^[A-Za-z]:/", candidate) or candidate.startswith("/"):
        return False
    if candidate in _REPO_PATH_EXACT:
        return True
    if "/" not in candidate:
        return False
    return candidate.startswith(_REPO_PATH_PREFIXES)


def _extract_commands_md_token_paths() -> list[str]:
    """Return repo-root-relative paths referenced from ``.ai/context/commands.md``.

    Extraction rule: backtick-quoted tokens that name a repository location per
    :func:`_is_repo_path_token`. Duplicates are collapsed, order preserved.
    """
    text = (_repo_root() / _COMMANDS_MD).read_text(encoding="utf-8")
    paths: list[str] = []
    for match in _BACKTICK_SPAN.finditer(text):
        token = match.group(1).strip()
        if not _is_repo_path_token(token):
            continue
        path = _normalise_root_relative(token)
        if path and path not in paths:
            paths.append(path)
    return paths


def _load_committed_operations() -> set[tuple[str, str]]:
    """Return the committed inventory as a set of ``(path, UPPERCASE method)``."""
    payload = json.loads((_repo_root() / _INVENTORY_JSON).read_text(encoding="utf-8"))
    return {
        (operation["path"], str(operation["method"]).upper())
        for operation in payload["operations"]
    }


def _live_operations() -> set[tuple[str, str]]:
    """Return every live operation as a set of ``(path, UPPERCASE method)``.

    Only ``APIRoute`` objects are walked. The post-routing SPA fallback lives on
    ``application.router.default`` rather than as a route, so it is naturally
    excluded, as are any non-API routes that are not operations.
    """
    operations: set[tuple[str, str]] = set()
    for route in app.routes:
        if isinstance(route, APIRoute):
            for method in route.methods or set():
                operations.add((route.path, method.upper()))
    return operations


def _load_inventory_generator() -> types.ModuleType:
    """Load the tracked inventory generator from ``.ai/tools`` in-process."""
    source = _repo_root() / _GENERATOR_PY
    spec = importlib.util.spec_from_file_location("generate_api_inventory", source)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load the API inventory generator at {source}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestAgentEntryDocumentationPathsExist:
    """Every local path referenced by the agent entry docs exists on disk."""

    def test_agent_entry_document_paths_exist(self) -> None:
        """AGENTS.md and commands.md reference no dead local paths."""
        missing: list[str] = []
        for path in sorted(
            set(_extract_agents_md_links()) | set(_extract_commands_md_token_paths())
        ):
            if not _path_exists(path):
                missing.append(path)

        assert missing == [], (
            "AGENTS.md / .ai/context/commands.md reference local paths that do "
            f"not exist in the checkout: {missing}"
        )


class TestPathResolverStripsDocumentFragments:
    """An anchored Markdown target normalises to the file it names.

    The anchored link ``docs/.../development-process.md#objective-lifecycle``
    names a document and an anchor within it; ``_normalise_root_relative`` strips
    the fragment so the file probe resolves the document, a missing document
    still fails, and a pure fragment is never a filesystem path.
    """

    def test_a_repo_relative_target_with_an_anchor_normalises_to_its_file(self) -> None:
        normalised = _normalise_root_relative(
            "docs/00-overview/development-process.md#objective-lifecycle"
        )
        assert normalised == "docs/00-overview/development-process.md"
        assert _path_exists(normalised)

    def test_a_missing_path_still_fails_even_with_an_anchor(self) -> None:
        normalised = _normalise_root_relative(
            "docs/00-overview/does-not-exist.md#objective-lifecycle"
        )
        assert normalised == "docs/00-overview/does-not-exist.md"
        assert not _path_exists(normalised)

    def test_a_pure_fragment_is_not_a_filesystem_path(self) -> None:
        assert _normalise_root_relative("#objective-lifecycle") is None


class TestAgentEntryInventoryCoversAllRoutes:
    """The committed inventory and the live application agree exactly."""

    def test_agent_entry_inventory_covers_all_routes(self) -> None:
        """Live routes and committed inventory entries are the same set."""
        live = _live_operations()
        committed = _load_committed_operations()

        missing_from_inventory = sorted(live - committed)
        assert missing_from_inventory == [], (
            f"operations missing from inventory: {missing_from_inventory}"
        )

        no_live_route = sorted(committed - live)
        assert no_live_route == [], (
            f"inventory entries with no live route: {no_live_route}"
        )


class TestApiInventoryGeneratorReproducesCommittedInventory:
    """The tracked generator and the committed document agree."""

    def test_generator_reproduces_the_committed_inventory(self) -> None:
        """Regenerating in-process yields the committed document (bar its timestamp)."""
        generator = _load_inventory_generator()
        generated = generator.build_inventory()
        committed = json.loads(
            (_repo_root() / _INVENTORY_JSON).read_text(encoding="utf-8")
        )

        generated.pop("generated_at", None)
        committed.pop("generated_at", None)

        assert generated == committed, (
            "the tracked generator and .ai/context/api-inventory.json disagree; "
            "regenerate with '.\\Makefile.ps1 api-inventory' and commit the result"
        )


class TestApiInventoryClassifiesTheScopedLayoutAdminGate:
    """A scoped guard of equal strength still classifies as the admin gate.

    Task 290's ``require_layout_admin_role`` (register row DP-12-C) is a
    different callable from ``require_admin_role`` but the same prerequisite, so
    the generator must resolve both to ``admin``. A misclassification here
    understates the published gate and ``api-inventory -Check`` cannot see it:
    that check only compares the regenerated output with the committed output.
    """

    def test_layout_writes_and_a_non_admin_sibling_keep_their_classes(self) -> None:
        generator = _load_inventory_generator()
        auth_by_operation = {
            (operation["path"], operation["method"]): operation["auth"]
            for operation in generator.build_inventory()["operations"]
        }

        for path, method in (
            ("/api/v1/layouts", "POST"),
            ("/api/v1/layouts/{layout_id}", "PUT"),
            ("/api/v1/layouts/{layout_id}", "DELETE"),
        ):
            assert auth_by_operation[(path, method)] == "admin", (
                f"{method} {path} resolves a guard that requires the admin role"
            )

        # Neighbouring classes are unchanged: the layout read is authenticated
        # only, and an unrelated role-prerequisite route keeps the shared gate.
        assert auth_by_operation[("/api/v1/layouts", "GET")] == "authenticated"
        assert auth_by_operation[("/api/v1/layouts/{layout_id}", "GET")] == (
            "authenticated"
        )
        assert auth_by_operation[("/api/v1/admin/users", "GET")] == "admin"
