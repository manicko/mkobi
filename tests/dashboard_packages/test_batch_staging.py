"""Batch filesystem identity rejects traversal and symlink ownership escapes."""

import os
import subprocess
import sys
import sysconfig
import threading
import time
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from mkobi.utils import batch_staging
from mkobi.utils.batch_staging import (
    LOCATOR_STRIPE_COUNT,
    BatchStaging,
    LockProof,
    LockRetirement,
    locator_stripe,
)
from mkobi.utils.exceptions import AppException


@pytest.mark.parametrize(
    "reference",
    [
        "",
        "/outside.csv",
        "../other.csv",
        "originals/../../other.csv",
        "C:/secret.csv",
        "originals\\other.csv",
        "./original.csv",
        "originals//file.csv",
    ],
)
def test_rejects_unowned_references(tmp_path, reference):
    staging = BatchStaging(tmp_path, uuid4())
    with pytest.raises(AppException):
        staging.resolve(reference)


def link_directory(link, target):
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Directory symlinks unavailable: {exc}")


@pytest.mark.parametrize("escape", ["batch-sibling", "base-outside", "child-outside"])
def test_symlink_escape_preserves_sentinel(tmp_path, escape):
    owned = tmp_path / "staging"
    sibling_id = uuid4()
    batch_id = uuid4()
    staging = BatchStaging(owned, batch_id)
    outside = tmp_path / "outside"
    outside.mkdir()
    if escape == "batch-sibling":
        staging.base.mkdir(parents=True)
        sibling = staging.base / str(sibling_id)
        sibling.mkdir()
        sentinel = sibling / "sentinel.csv"
        sentinel.write_text("protected")
        link_directory(staging.root, sibling)
        reference = "sentinel.csv"
    elif escape == "base-outside":
        owned.mkdir()
        (outside / str(batch_id)).mkdir()
        sentinel = outside / str(batch_id) / "sentinel.csv"
        sentinel.write_text("protected")
        link_directory(staging.base, outside)
        reference = "sentinel.csv"
    else:
        staging.root.mkdir(parents=True)
        sentinel = outside / "sentinel.csv"
        sentinel.write_text("protected")
        link_directory(staging.root / "originals", outside)
        reference = "originals/sentinel.csv"
    with pytest.raises(AppException):
        staging.remove(reference)
    with pytest.raises(AppException):
        staging.create_parent(reference)
    assert sentinel.read_text() == "protected"


def test_atomic_partial_publication_and_generation_isolation(tmp_path):
    staging = BatchStaging(tmp_path, uuid4())
    partial = staging.create_parent("originals/input.csv.partial")
    partial.write_text("source")
    staging.publish_partial("originals/input.csv.partial", "originals/input.csv")
    assert not partial.exists()
    assert staging.resolve("originals/input.csv").read_text() == "source"
    another_partial = staging.create_parent("originals/replacement.csv.partial")
    another_partial.write_text("replacement")
    with pytest.raises(AppException):
        staging.publish_partial(
            "originals/replacement.csv.partial", "originals/input.csv"
        )
    token = uuid4()
    first = staging.generation_reference(1, token, "part.parquet")
    second = staging.generation_reference(2, uuid4(), "part.parquet")
    staging.create_parent(first).write_text("first")
    staging.create_parent(second).write_text("second")
    staging.remove(first)
    assert staging.resolve(second).read_text() == "second"
    assert staging.resolve("originals/input.csv").read_text() == "source"


def paired_batches(root, stripe: int) -> tuple[BatchStaging, BatchStaging]:
    """Two distinct batches the fixed mapping places on one locator stripe."""
    first = BatchStaging(root, UUID(int=stripe))
    second = BatchStaging(root, UUID(int=stripe + LOCATOR_STRIPE_COUNT))
    assert first.locator_path == second.locator_path
    assert first.lock_path != second.lock_path
    return first, second


def same_stripe_sibling(staging: BatchStaging) -> BatchStaging:
    """A different batch whose locator file is the one ``staging`` maps to."""
    return BatchStaging(
        staging.temp_root,
        UUID(int=locator_stripe(staging.batch_id) + LOCATOR_STRIPE_COUNT),
    )


def test_locator_stripe_mapping_is_fixed_and_shared(tmp_path):
    assert LOCATOR_STRIPE_COUNT > 1
    for identity in (uuid4() for _ in range(200)):
        assert locator_stripe(identity) == identity.int % LOCATOR_STRIPE_COUNT
        assert 0 <= locator_stripe(identity) < LOCATOR_STRIPE_COUNT
    first, second = paired_batches(tmp_path, 5)
    assert locator_stripe(first.batch_id) == 5
    assert first.locator_root == first.temp_root / "batch_locks" / "stripes"
    assert first.locator_path == first.locator_root / "05.lock"
    assert first.lock_path == first.lock_root / f"{first.batch_id}.lock"
    assert second.locator_path == first.locator_path


def test_locator_stripe_mapping_is_identical_in_another_process():
    identity = UUID("6f1c5b31-8f1a-4c62-9d1a-2f4f4f6a7b81")
    script = "\n".join([
        "import sys",
        "sys.path[:0] = sys.argv[1:3]",
        "from uuid import UUID",
        "from mkobi.utils.batch_staging import locator_stripe",
        "print(locator_stripe(UUID(sys.argv[3])))",
    ])
    completed = subprocess.run(
        [
            getattr(sys, "_base_executable", sys.executable),
            "-c",
            script,
            sysconfig.get_paths()["purelib"],
            str(Path(__file__).resolve().parents[2] / "src"),
            str(identity),
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stderr
    assert int(completed.stdout.strip()) == locator_stripe(identity)


def test_batches_sharing_a_stripe_both_execute_concurrently(tmp_path):
    first, second = paired_batches(tmp_path, 5)
    held = [threading.Event(), threading.Event()]
    overlapped = [False, False]
    errors: list[BaseException] = []

    def hold(index: int, staging: BatchStaging) -> None:
        try:
            with staging.namespace_lock() as acquired:
                if not acquired:
                    return
                held[index].set()
                overlapped[index] = held[1 - index].wait(5)
        except BaseException as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [
        threading.Thread(target=hold, args=(0, first)),
        threading.Thread(target=hold, args=(1, second)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(15)
    assert not errors
    assert overlapped == [True, True], "one stripe must not serialise two batches"
    assert first.lock_path.exists() and second.lock_path.exists()


def test_busy_namespace_returns_immediately_without_waiting(tmp_path):
    holder = BatchStaging(tmp_path, uuid4())
    entered, release = threading.Event(), threading.Event()

    def hold() -> None:
        with holder.namespace_lock() as acquired:
            assert acquired
            entered.set()
            release.wait(5)

    thread = threading.Thread(target=hold)
    thread.start()
    try:
        assert entered.wait(5)
        started = time.monotonic()
        with holder.namespace_lock() as acquired:
            elapsed = time.monotonic() - started
            assert not acquired
        assert elapsed < 1.0, "the helper must not wait for the mutex"
        with same_stripe_sibling(holder).namespace_lock() as acquired:
            assert acquired, "an unrelated batch on the stripe must stay free"
    finally:
        release.set()
        thread.join(15)


def test_reentrant_acquisition_returns_false_instead_of_deadlocking(tmp_path):
    staging = BatchStaging(tmp_path, uuid4())
    with staging.namespace_lock() as acquired:
        assert acquired
        started = time.monotonic()
        with staging.namespace_lock() as again:
            elapsed = time.monotonic() - started
            assert not again
        assert elapsed < 1.0, "re-entry must fail fast, never wait for itself"


def test_locator_stripe_is_permanent_and_bounded_by_the_constant(tmp_path):
    staging = BatchStaging(tmp_path, uuid4())
    with staging.namespace_lock() as acquired:
        assert acquired
        stripe = staging.locator_path
        assert stripe.exists() and stripe.stat().st_size == 1
        identity = stripe.stat().st_ino
        staging.create_parent("originals/input.csv").write_text("owned")
        assert staging.cleanup_pass(100, 5)
    assert not staging.root.exists()
    assert stripe.stat().st_ino == identity
    with staging.namespace_lock() as acquired:
        assert acquired
    assert stripe.stat().st_ino == identity
    others = [BatchStaging(tmp_path, uuid4()) for _ in range(8)]
    for other in others:
        with other.namespace_lock() as acquired:
            assert acquired
    stripes = list(staging.locator_root.iterdir())
    assert 0 < len(stripes) <= LOCATOR_STRIPE_COUNT
    assert stripe in stripes
    assert all(other.lock_path.exists() for other in others)
    assert all(path.name.endswith(".lock") for path in stripes)


def test_busy_attempt_closes_the_mutex_before_releasing_the_locator(
    tmp_path, monkeypatch
):
    staging = BatchStaging(tmp_path, uuid4())
    entered, release = threading.Event(), threading.Event()

    def hold() -> None:
        with staging.namespace_lock() as acquired:
            assert acquired
            entered.set()
            release.wait(5)

    thread = threading.Thread(target=hold)
    thread.start()
    try:
        assert entered.wait(5)
        trace: list[tuple[str, int]] = []
        opened: dict[Path, int] = {}
        real_os = os

        class TracedOs:
            def __getattr__(self, name):
                return getattr(real_os, name)

            def open(self, path, *args, **kwargs):
                descriptor = real_os.open(path, *args, **kwargs)
                opened[Path(path)] = descriptor
                return descriptor

            def close(self, descriptor):
                trace.append(("close", descriptor))
                real_os.close(descriptor)

        real_unlock = batch_staging._unlock

        def traced_unlock(descriptor: int) -> None:
            trace.append(("unlock", descriptor))
            real_unlock(descriptor)

        with monkeypatch.context() as scoped:
            scoped.setattr(batch_staging, "os", TracedOs())
            scoped.setattr(batch_staging, "_unlock", traced_unlock)
            with staging.namespace_lock() as acquired:
                assert not acquired
        mutex, locator = opened[staging.lock_path], opened[staging.locator_path]
        assert ("unlock", mutex) not in trace, "a busy mutex is never unlocked"
        assert trace.index(("close", mutex)) < trace.index(("unlock", locator))
        assert trace.index(("close", mutex)) < trace.index(("close", locator))
    finally:
        release.set()
        thread.join(15)


def held_mutex(staging: BatchStaging) -> None:
    """Create the per-batch mutex the way an execution would, then release it."""
    with staging.namespace_lock() as acquired:
        assert acquired


def test_retire_lock_reclaims_an_eligible_mutex_and_keeps_the_stripe(tmp_path):
    staging = BatchStaging(tmp_path, uuid4())
    held_mutex(staging)
    stripe = staging.locator_path
    stripe_identity = stripe.stat().st_ino
    assert staging.retire_lock(lambda: LockProof.ELIGIBLE) is LockRetirement.RECLAIMED
    assert not staging.lock_path.exists()
    # The permanent locator stripe is never a retirement target.
    assert stripe.stat().st_ino == stripe_identity and stripe.stat().st_size == 1
    assert staging.retire_lock(lambda: LockProof.ELIGIBLE) is LockRetirement.ABSENT


def test_retire_lock_keeps_a_mutex_whose_proof_is_not_eligible(tmp_path):
    staging = BatchStaging(tmp_path, uuid4())
    held_mutex(staging)
    assert staging.retire_lock(lambda: LockProof.RETAINED) is LockRetirement.RETAINED
    assert staging.retire_lock(lambda: LockProof.UNSAFE) is LockRetirement.UNSAFE
    assert staging.lock_path.exists()
    assert staging.locator_path.exists()


def test_retire_lock_preserves_a_busy_holder(tmp_path):
    staging = BatchStaging(tmp_path, uuid4())
    entered, release = threading.Event(), threading.Event()

    def hold() -> None:
        with staging.namespace_lock() as acquired:
            assert acquired
            entered.set()
            release.wait(5)

    thread = threading.Thread(target=hold)
    thread.start()
    try:
        assert entered.wait(5)
        assert staging.retire_lock(lambda: LockProof.ELIGIBLE) is LockRetirement.BUSY
        assert staging.lock_path.exists()
    finally:
        release.set()
        thread.join(15)
    assert staging.retire_lock(lambda: LockProof.ELIGIBLE) is LockRetirement.RECLAIMED


def test_retire_lock_closes_the_mutex_before_unlinking_under_the_locator(
    tmp_path, monkeypatch
):
    staging = BatchStaging(tmp_path, uuid4())
    held_mutex(staging)
    trace: list[tuple[str, object]] = []
    opened: dict[Path, int] = {}
    real_os = os

    class TracedOs:
        def __getattr__(self, name):
            return getattr(real_os, name)

        def open(self, path, *args, **kwargs):
            descriptor = real_os.open(path, *args, **kwargs)
            opened[Path(path)] = descriptor
            return descriptor

        def close(self, descriptor):
            trace.append(("close", descriptor))
            real_os.close(descriptor)

    real_unlock = batch_staging._unlock
    real_unlink = Path.unlink

    def traced_unlock(descriptor: int) -> None:
        trace.append(("unlock", descriptor))
        real_unlock(descriptor)

    def traced_unlink(path: Path, *args, **kwargs):
        trace.append(("unlink", path))
        return real_unlink(path, *args, **kwargs)

    with monkeypatch.context() as scoped:
        scoped.setattr(batch_staging, "os", TracedOs())
        scoped.setattr(batch_staging, "_unlock", traced_unlock)
        scoped.setattr(Path, "unlink", traced_unlink)
        assert (
            staging.retire_lock(lambda: LockProof.ELIGIBLE)
            is LockRetirement.RECLAIMED
        )
    mutex, locator = opened[staging.lock_path], opened[staging.locator_path]
    unlinked = trace.index(("unlink", staging.lock_path))
    # Windows cannot unlink an open file, and the locator must still exclude
    # openers between closing the mutex and removing its name.
    assert trace.index(("close", mutex)) < unlinked
    assert unlinked < trace.index(("unlock", locator))
    assert unlinked < trace.index(("close", locator))


def test_iter_lock_files_accepts_only_canonical_uuid_mutexes(tmp_path):
    staging = BatchStaging(tmp_path, uuid4())
    held_mutex(staging)
    expected = {staging.lock_path.name}
    for _ in range(3):
        other = BatchStaging(tmp_path, uuid4())
        held_mutex(other)
        expected.add(other.lock_path.name)
    (staging.lock_root / "unexpected.lock").write_bytes(b"\0")
    (staging.lock_root / "not-a-uuid.lock").write_bytes(b"\0")
    (staging.lock_root / f"{uuid4()}.tmp").write_bytes(b"\0")
    (staging.lock_root / "stripes").mkdir(exist_ok=True)
    names = staging.iter_lock_files(None, 100)
    assert set(names) == expected
    assert names == sorted(names)
    ordered = sorted(expected)
    assert staging.iter_lock_files(ordered[0], 100) == ordered[1:]
    assert staging.iter_lock_files(ordered[-1], 100) == []
    assert staging.iter_lock_files(None, 2) == ordered[:2]


def test_iter_lock_files_skips_symlinks(tmp_path):
    staging = BatchStaging(tmp_path, uuid4())
    held_mutex(staging)
    target = tmp_path / "outside.lock"
    target.write_bytes(b"\0")
    link = staging.lock_root / f"{uuid4()}.lock"
    try:
        link.symlink_to(target)
    except OSError as exc:
        pytest.skip(f"Symlinks unavailable: {exc}")
    names = staging.iter_lock_files(None, 100)
    assert link.name not in names
    assert target.exists() and link.is_symlink()

