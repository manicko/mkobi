"""Contract tests for the recoverable planning write protocol.

The module under test is ``.ai/tools/planning_write.py``. ``.ai/tools`` is put
on ``sys.path`` so the sibling import resolves, and the module is registered in
``sys.modules`` before ``exec_module``. Every fixture is a miniature repository
under ``tmp_path``; no application module is imported, so the suite runs on a
host without ``libmagic``.

The negative cases are the deliverable. A write protocol that has only seen a
clean run is unproven, so the fixtures reproduce every invalid edge it must
refuse: a second writer while the first holds the lock, two writers from one
base revision, an interrupted multi-file transaction, a journal whose target was
edited by hand, and a rerun of a transaction that already landed. The journal
state machine is asserted directly - ``prepared`` while the result is owed,
``committed`` and then deleted once every target matches.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import types
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_TOOLS = _REPO_ROOT / ".ai" / "tools"
WRITE_PATH = _TOOLS / "planning_write.py"


def _load(name: str, path: Path) -> types.ModuleType:
    """Load one tracked module, registering it before ``exec_module``."""
    if name in sys.modules:
        return sys.modules[name]
    if str(_TOOLS) not in sys.path:
        sys.path.insert(0, str(_TOOLS))
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def planning_write() -> types.ModuleType:
    """Return the write protocol under test."""
    return _load("planning_write", WRITE_PATH)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _repository(tmp_path: Path) -> Path:
    """Build a miniature repository with the two planning files."""
    root = tmp_path / "repo"
    (root / ".ai").mkdir(parents=True)
    (root / ".ai" / "objectives.yaml").write_text(
        "version: 1\nobjectives: []\n",
        encoding="utf-8",
    )
    (root / ".ai" / "roadmap.yaml").write_text(
        "version: 1\nmilestones: []\n",
        encoding="utf-8",
    )
    return root


def _journals(planning_write: types.ModuleType, root: Path) -> list[Path]:
    """Return every journal document a repository holds."""
    directory = root / planning_write.JOURNAL_DIR
    return sorted(directory.glob("*.json")) if directory.is_dir() else []


def _operation(
    planning_write: types.ModuleType,
    path: str,
    content: str,
    old_digest: str | None = None,
) -> object:
    """Return one file operation for ``path`` with ``content``."""
    return planning_write.FileOperation(
        path=path,
        content=content.encode("utf-8"),
        old_digest=old_digest,
    )


# ---------------------------------------------------------------------------
# The lock
# ---------------------------------------------------------------------------


def test_a_second_writer_is_refused_naming_the_holder(
    planning_write: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The lock names the holding pid and the lock path, and it is released."""
    root = _repository(tmp_path)
    held = planning_write.acquire_writer_lock(root, timeout=0)
    try:
        with pytest.raises(planning_write.WriterLockTimeout) as caught:
            planning_write.acquire_writer_lock(root, timeout=0)
    finally:
        held.release()
    error = caught.value
    assert error.code == "writer-lock-busy"
    assert str(os.getpid()) in error.detail
    assert planning_write.LOCK_PATH.as_posix() in error.detail
    released = planning_write.acquire_writer_lock(root, timeout=0)
    released.release()


# ---------------------------------------------------------------------------
# Applying and replaying
# ---------------------------------------------------------------------------


def test_apply_writes_every_file_and_leaves_no_journal(
    planning_write: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A two-file transaction applies both files and deletes its journal."""
    root = _repository(tmp_path)
    result = planning_write.apply_transaction(
        root,
        [
            _operation(planning_write, "a.txt", "one\n"),
            _operation(planning_write, "b.txt", "two\n"),
        ],
    )
    assert not result.noop
    assert result.applied == ("a.txt", "b.txt")
    assert (root / "a.txt").read_text(encoding="utf-8") == "one\n"
    assert (root / "b.txt").read_text(encoding="utf-8") == "two\n"
    assert _journals(planning_write, root) == []


def test_a_repeated_identical_transaction_is_a_noop(
    planning_write: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The same digests write nothing on a second run."""
    root = _repository(tmp_path)
    planning_write.apply_transaction(
        root,
        [_operation(planning_write, "a.txt", "one\n")],
    )
    digest = planning_write.digest_file(root / "a.txt")
    repeated = planning_write.apply_transaction(
        root,
        [_operation(planning_write, "a.txt", "one\n", old_digest=digest)],
    )
    assert repeated.noop
    assert repeated.applied == ()
    assert (root / "a.txt").read_text(encoding="utf-8") == "one\n"
    assert _journals(planning_write, root) == []


def test_a_stale_per_file_digest_is_refused_and_the_first_write_survives(
    planning_write: types.ModuleType,
    tmp_path: Path,
) -> None:
    """A writer that read a different base is refused, never overwritten."""
    root = _repository(tmp_path)
    original = planning_write.digest_file(root / "a.txt")
    planning_write.apply_transaction(
        root,
        [_operation(planning_write, "a.txt", "first\n", old_digest=original)],
    )
    with pytest.raises(planning_write.WriteConflict) as caught:
        planning_write.apply_transaction(
            root,
            [_operation(planning_write, "a.txt", "second\n", old_digest=original)],
        )
    assert caught.value.code == "stale-revision"
    assert (root / "a.txt").read_text(encoding="utf-8") == "first\n"


def test_a_stale_revision_is_refused_beyond_the_touched_file(
    planning_write: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The optimistic revision refuses a write whose read scope moved."""
    root = _repository(tmp_path)
    (root / "a.txt").write_text("original\n", encoding="utf-8")
    (root / "b.txt").write_text("original\n", encoding="utf-8")
    base = planning_write.state_revision(root, ["a.txt", "b.txt"])
    planning_write.apply_transaction(
        root,
        [
            _operation(
                planning_write,
                "a.txt",
                "first\n",
                old_digest=planning_write.digest_file(root / "a.txt"),
            )
        ],
    )
    with pytest.raises(planning_write.WriteConflict) as caught:
        planning_write.apply_transaction(
            root,
            [
                _operation(
                    planning_write,
                    "b.txt",
                    "second\n",
                    old_digest=planning_write.digest_file(root / "b.txt"),
                )
            ],
            expected_revision=base,
        )
    assert caught.value.code == "stale-revision"
    assert (root / "b.txt").read_text(encoding="utf-8") == "original\n"


def test_an_interrupted_multi_file_transaction_recovers_to_one_state(
    planning_write: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """After the first file lands the journal replays the second, once."""
    root = _repository(tmp_path)
    (root / "a.txt").write_text("old a\n", encoding="utf-8")
    (root / "b.txt").write_text("old b\n", encoding="utf-8")
    real = planning_write._replace

    def interrupt(source: Path, target: Path) -> None:
        if target.name == "b.txt" and source.name.endswith(".planning.tmp"):
            raise PermissionError("destination held by a reader")
        real(source, target)

    monkeypatch.setattr(planning_write, "_replace", interrupt)
    with pytest.raises(planning_write.WriteConflict) as caught:
        planning_write.apply_transaction(
            root,
            [
                _operation(
                    planning_write,
                    "a.txt",
                    "new a\n",
                    old_digest=planning_write.digest_file(root / "a.txt"),
                ),
                _operation(
                    planning_write,
                    "b.txt",
                    "new b\n",
                    old_digest=planning_write.digest_file(root / "b.txt"),
                ),
            ],
        )
    assert caught.value.code == "apply-interrupted"
    assert (root / "a.txt").read_text(encoding="utf-8") == "new a\n"
    assert (root / "b.txt").read_text(encoding="utf-8") == "old b\n"
    journal = _journals(planning_write, root)
    assert len(journal) == 1
    document = json.loads(journal[0].read_text(encoding="utf-8"))
    assert document["state"] == "prepared"
    assert [entry["path"] for entry in document["operations"]] == ["a.txt", "b.txt"]

    monkeypatch.setattr(planning_write, "_replace", real)
    recovered = planning_write.recover_pending(root)
    assert len(recovered) == 1
    assert (root / "a.txt").read_text(encoding="utf-8") == "new a\n"
    assert (root / "b.txt").read_text(encoding="utf-8") == "new b\n"
    assert _journals(planning_write, root) == []
    assert list(root.glob("*.planning.tmp")) == []


def test_a_published_but_uncommitted_transaction_is_only_marked(
    planning_write: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A crash before commit replays to committed without rewriting a byte."""
    root = _repository(tmp_path)
    (root / "a.txt").write_text("old a\n", encoding="utf-8")
    real_commit = planning_write._commit

    def crash(*args: object, **kwargs: object) -> None:
        raise RuntimeError("process died before commit")

    monkeypatch.setattr(planning_write, "_commit", crash)
    with pytest.raises(RuntimeError):
        planning_write.apply_transaction(
            root,
            [
                _operation(
                    planning_write,
                    "a.txt",
                    "new a\n",
                    old_digest=planning_write.digest_file(root / "a.txt"),
                )
            ],
        )
    monkeypatch.setattr(planning_write, "_commit", real_commit)
    stamp = (root / "a.txt").stat().st_mtime_ns
    recovered = planning_write.recover_pending(root)
    assert len(recovered) == 1
    assert (root / "a.txt").read_text(encoding="utf-8") == "new a\n"
    assert (root / "a.txt").stat().st_mtime_ns == stamp
    assert _journals(planning_write, root) == []


def test_a_hand_edited_target_is_refused_with_both_digests(
    planning_write: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A third state is a conflict: replay stops and keeps the journal."""
    root = _repository(tmp_path)
    (root / "a.txt").write_text("old a\n", encoding="utf-8")
    (root / "b.txt").write_text("old b\n", encoding="utf-8")
    old_digest = planning_write.digest_file(root / "b.txt")
    new_digest = planning_write.digest_bytes(b"new b\n")
    real = planning_write._replace

    def interrupt(source: Path, target: Path) -> None:
        if target.name == "b.txt" and source.name.endswith(".planning.tmp"):
            raise PermissionError("destination held by a reader")
        real(source, target)

    monkeypatch.setattr(planning_write, "_replace", interrupt)
    with pytest.raises(planning_write.WriteConflict):
        planning_write.apply_transaction(
            root,
            [
                _operation(
                    planning_write,
                    "a.txt",
                    "new a\n",
                    old_digest=planning_write.digest_file(root / "a.txt"),
                ),
                _operation(planning_write, "b.txt", "new b\n", old_digest=old_digest),
            ],
        )
    monkeypatch.setattr(planning_write, "_replace", real)
    (root / "b.txt").write_text("edited by hand\n", encoding="utf-8")
    with pytest.raises(planning_write.WriteConflict) as caught:
        planning_write.recover_pending(root)
    error = caught.value
    assert error.code == "journal-conflict"
    assert old_digest is not None and old_digest in error.detail
    assert new_digest in error.detail
    assert planning_write.digest_file(root / "b.txt") != new_digest
    assert len(_journals(planning_write, root)) == 1


def test_state_revision_tracks_the_files_it_names(
    planning_write: types.ModuleType,
    tmp_path: Path,
) -> None:
    """The revision changes when a named file changes and ignores the others."""
    root = _repository(tmp_path)
    (root / "a.txt").write_text("one\n", encoding="utf-8")
    (root / "untouched.txt").write_text("one\n", encoding="utf-8")
    before = planning_write.state_revision(root, ["a.txt"])
    (root / "untouched.txt").write_text("two\n", encoding="utf-8")
    assert planning_write.state_revision(root, ["a.txt"]) == before
    (root / "a.txt").write_text("two\n", encoding="utf-8")
    assert planning_write.state_revision(root, ["a.txt"]) != before
    assert planning_write.state_revision(root, ["absent.txt"])


def test_a_duplicate_operation_is_refused(
    planning_write: types.ModuleType,
    tmp_path: Path,
) -> None:
    """One transaction never writes the same path twice."""
    root = _repository(tmp_path)
    with pytest.raises(planning_write.WriteConflict) as caught:
        planning_write.apply_transaction(
            root,
            [
                _operation(planning_write, "a.txt", "one\n"),
                _operation(planning_write, "a.txt", "two\n"),
            ],
        )
    assert caught.value.code == "duplicate-operation"
    assert not (root / "a.txt").exists()
