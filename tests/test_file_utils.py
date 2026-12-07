"""Direct residence tests for the legacy upload staging helper.

These assert the contract of ``mkobi.utils.file_utils`` itself: residence under
the single configured staging root, UUID validation, containment, and the
creating versus non-creating resolver split. The cleanup sweep and the test
harness that consume this helper are covered elsewhere.
"""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from mkobi.utils.file_utils import (
    USERS_SEGMENT,
    get_user_temp_dir,
    resolve_user_temp_dir,
)


@pytest.fixture
def configured_root(tmp_path, monkeypatch):
    """Point the lazily resolved staging root at a per-test directory.

    The helper imports ``mkobi.config.get_config`` lazily, so replacing the
    attribute on the configuration module is what the call site observes.
    """
    root = tmp_path / "staging"
    settings = SimpleNamespace(upload=SimpleNamespace(temp_dir=str(root)))
    monkeypatch.setattr("mkobi.config.get_config", lambda: settings)
    return root


class TestResidenceUnderTheConfiguredRoot:
    """The per-user directory resolves under the one configured staging root."""

    def test_creating_resolver_places_the_user_under_the_owned_segment(
        self, configured_root
    ):
        """The directory is ``<temp_dir>/users/<uuid>`` and is created."""
        uid = uuid4()

        path = get_user_temp_dir(uid)

        assert path == configured_root / USERS_SEGMENT / str(uid)
        assert path.is_absolute()
        assert path.is_dir()

    def test_creating_resolver_accepts_a_canonical_uuid_string(
        self, configured_root
    ):
        """A UUID string and the ``UUID`` object resolve to the same directory."""
        uid = uuid4()

        assert get_user_temp_dir(str(uid)) == resolve_user_temp_dir(uid)

    def test_creating_resolver_is_idempotent(self, configured_root):
        """A second call reuses the existing directory instead of failing."""
        uid = uuid4()

        first = get_user_temp_dir(uid)
        second = get_user_temp_dir(uid)

        assert first == second
        assert second.is_dir()

    def test_resolved_directory_is_contained_within_the_owned_segment(
        self, configured_root
    ):
        """A valid UUID yields a path strictly inside ``<temp_dir>/users``."""
        uid = uuid4()

        users_root = (configured_root / USERS_SEGMENT).resolve()
        resolved = resolve_user_temp_dir(uid).resolve()

        assert resolved.is_relative_to(users_root)
        assert resolved != users_root

    def test_already_admitted_absolute_input_path_still_resolves(
        self, configured_root
    ):
        """An admitted job's stored absolute path stays readable.

        The worker reads the absolute ``file_path`` persisted at admission; the
        residence change must not relocate or rewrite those stored paths. The
        staging file and the final move target share one directory (and so one
        filesystem), which is what keeps the move atomic.
        """
        uid = uuid4()
        user_dir = get_user_temp_dir(uid)
        staged = user_dir / f"{uuid4()}.csv"
        staged.write_bytes(b"a,b\n1,2\n")

        stored_absolute_path = str(staged)

        assert Path(stored_absolute_path).is_absolute()
        assert Path(stored_absolute_path).read_bytes() == b"a,b\n1,2\n"
        assert Path(stored_absolute_path).parent == resolve_user_temp_dir(uid)


class TestNonCreatingResolver:
    """The sweep-facing resolver never creates a directory."""

    def test_non_creating_resolver_returns_the_path_without_creating_it(
        self, configured_root
    ):
        """The path is returned; neither the user directory nor its base exists."""
        uid = uuid4()

        path = resolve_user_temp_dir(uid)

        assert path == configured_root / USERS_SEGMENT / str(uid)
        assert not path.exists()
        assert not (configured_root / USERS_SEGMENT).exists()
        assert not configured_root.exists()

    def test_non_creating_resolver_matches_the_creating_one(self, configured_root):
        """Both resolvers agree on the path."""
        uid = uuid4()

        assert resolve_user_temp_dir(uid) == get_user_temp_dir(uid)


class TestIdentifierValidation:
    """The user id must be a UUID; arbitrary text and traversal are refused."""

    @pytest.mark.parametrize(
        "bad_user_id",
        [
            "",
            "not-a-uuid",
            "1234",
            "../escape",
            "..\\..\\escape",
            "users/../../escape",
            "11111111-1111-1111-1111-11111111111z",
        ],
    )
    def test_invalid_identifiers_are_refused(self, configured_root, bad_user_id):
        """A non-UUID identifier raises and creates no directory."""
        with pytest.raises(ValueError):
            get_user_temp_dir(bad_user_id)

        with pytest.raises(ValueError):
            resolve_user_temp_dir(bad_user_id)

        assert not configured_root.exists()

    def test_symlinked_user_directory_escaping_the_owned_root_is_refused(
        self, configured_root
    ):
        """A ``users/<uuid>`` symlink pointing outside the root is refused."""
        users_root = configured_root / USERS_SEGMENT
        users_root.mkdir(parents=True)
        outside = configured_root / "outside"
        outside.mkdir()
        escape = users_root / str(uuid4())

        try:
            os.symlink(outside, escape, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"symlink creation is unavailable here: {exc}")

        with pytest.raises(ValueError):
            resolve_user_temp_dir(escape.name)


class TestImportCycle:
    """Importing configuration and this module must not re-enter each other."""

    @pytest.mark.parametrize(
        "statements",
        [
            "import mkobi.config; import mkobi.utils.file_utils",
            "import mkobi.utils.file_utils; import mkobi.config",
        ],
    )
    def test_config_and_file_utils_import_in_either_order(self, statements):
        """A fresh interpreter imports both modules without a circular import."""
        result = subprocess.run(
            [sys.executable, "-c", statements],
            capture_output=True,
            text=True,
        )

        assert result.returncode == 0, result.stderr
