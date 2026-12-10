"""Native process exclusion, mutex lifetime and lock retirement races."""

import asyncio
import subprocess
import sys
import sysconfig
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pytest

from mkobi.models.enums import ErrorCode
from mkobi.utils.batch_staging import BatchStaging, LockProof, LockRetirement
from mkobi.utils.exceptions import AppException


def test_independent_process_exclusion_death_release_and_stable_identity(tmp_path):
    staging = BatchStaging(tmp_path, uuid4())
    ready = tmp_path / "child-ready"
    script = "\n".join([
        "import sys",
        "sys.path[:0] = sys.argv[4:6]",
        "from pathlib import Path",
        "from uuid import UUID",
        "from mkobi.utils.batch_staging import BatchStaging",
        "s = BatchStaging(sys.argv[1], UUID(sys.argv[2]))",
        "with s.namespace_lock() as held:",
        "    Path(sys.argv[3]).write_text(str(held))",
        "    sys.stdin.buffer.read(1)",
    ])
    command = [
        getattr(sys, "_base_executable", sys.executable),
        "-c",
        script,
        str(tmp_path),
        str(staging.batch_id),
        str(ready),
        sysconfig.get_paths()["purelib"],
        str(Path(__file__).resolve().parents[2] / "src"),
    ]
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    try:
        deadline = time.monotonic() + 10
        while (
            not ready.exists()
            and process.poll() is None
            and time.monotonic() < deadline
        ):
            time.sleep(0.01)
        assert ready.exists(), (
            process.stderr.read().decode()
            if process.poll() is not None
            else "Child startup timed out"
        )
        assert ready.read_text() == "True"
        lock = tmp_path / "batch_locks" / f"{staging.batch_id}.lock"
        identity = lock.stat().st_ino
        # The child opened the same permanent locator stripe this process maps
        # the batch to, so identity is shared before the mutex attempt is made.
        stripe = staging.locator_path
        stripe_identity = stripe.stat().st_ino
        with staging.namespace_lock() as acquired:
            assert not acquired
        assert not staging.root.exists()
        process.terminate()
        process.wait(timeout=5)
        with staging.namespace_lock() as acquired:
            assert (
                acquired and lock.stat().st_ino == identity and lock.stat().st_size == 1
            )
        assert stripe.stat().st_ino == stripe_identity and stripe.stat().st_size == 1
    finally:
        if process.poll() is None:
            process.terminate()
        process.communicate(timeout=5)


def test_bounded_cleanup_finds_unregistered_partial_and_preserves_other_batch(tmp_path):
    staging, other = BatchStaging(tmp_path, uuid4()), BatchStaging(tmp_path, uuid4())
    sentinel = other.create_parent("originals/sentinel.csv")
    sentinel.write_text("keep")
    references = ["originals/a.csv", "originals/b.csv.partial"] + [
        staging.generation_reference(g, uuid4(), "unregistered.parquet.partial")
        for g in (1, 2)
    ]
    for reference in references:
        staging.create_parent(reference).write_text("owned")
    with staging.namespace_lock() as acquired:
        assert acquired
        stripe = staging.locator_path
        stripe_identity = stripe.stat().st_ino
        complete = False
        for _ in range(15):
            if staging.cleanup_pass(3, 1):
                complete = True
                break
    assert complete and not staging.root.exists()
    assert sentinel.read_text() == "keep"
    # Both lock files are permanent: the walk can only reach this batch's own
    # root, so neither the per-batch mutex nor the locator stripe is removed.
    assert (tmp_path / "batch_locks" / f"{staging.batch_id}.lock").exists()
    assert stripe.stat().st_ino == stripe_identity and stripe.stat().st_size == 1


def test_cleanup_checks_live_token_before_every_remove(tmp_path):
    staging = BatchStaging(tmp_path, uuid4())
    for name in ("one", "two"):
        staging.create_parent(f"originals/{name}.csv").write_text("owned")
    checks = 0

    def fence():
        nonlocal checks
        checks += 1
        if checks > 1:
            raise AppException(
                ErrorCode.INVALID_TRANSITION, detail="Cleanup ownership elapsed"
            )

    with staging.namespace_lock() as acquired:
        assert acquired
        with pytest.raises(AppException):
            staging.cleanup_pass(100, 1, fence)
    assert len(list((staging.root / "originals").iterdir())) == 1


async def test_outer_cancellation_does_not_release_actual_writer_mutex(tmp_path):
    staging = BatchStaging(tmp_path, uuid4())
    entered, release = threading.Event(), threading.Event()

    def actual_writer():
        with staging.namespace_lock() as acquired:
            assert acquired
            entered.set()
            release.wait(5)
            staging.create_parent("originals/late.csv").write_text("owned")

    task = asyncio.create_task(asyncio.to_thread(actual_writer))
    assert await asyncio.to_thread(entered.wait, 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    try:
        with staging.namespace_lock() as acquired:
            assert not acquired
    finally:
        release.set()
    for _ in range(100):
        if staging.resolve("originals/late.csv").exists():
            break
        await asyncio.sleep(0.01)
    with staging.namespace_lock() as acquired:
        assert acquired
        assert staging.cleanup_pass(100, 1)


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows symlink privilege is unavailable; Linux exercises actual symlinks",
)
def test_cleanup_refuses_symlink_and_preserves_target(tmp_path):
    staging = BatchStaging(tmp_path, uuid4())
    target = tmp_path / "outside.csv"
    target.write_text("keep")
    link = staging.create_parent("originals/escape.csv")
    link.symlink_to(target)
    with staging.namespace_lock() as acquired:
        assert acquired
        with pytest.raises(AppException):
            staging.cleanup_pass(100, 1)
    assert target.read_text() == "keep" and link.is_symlink()


# --- Per-batch mutex lifetime and the retirement-versus-opener race ---------


def lock_identity(path: Path) -> tuple[int, int] | None:
    """Identity and size of one lock file, or ``None`` while it does not exist."""
    return (path.stat().st_ino, path.stat().st_size) if path.exists() else None


def owned_state(staging: BatchStaging) -> dict[str, object]:
    """Every artefact one batch owns: its namespace bytes and both lock files."""
    files = {
        path.relative_to(staging.root).as_posix(): path.read_bytes()
        for path in staging.root.rglob("*")
        if path.is_file()
    }
    return {
        "files": files,
        "mutex": lock_identity(staging.lock_path),
        "stripe": lock_identity(staging.locator_path),
    }


@contextmanager
def held_by_a_writer(staging: BatchStaging) -> Iterator[None]:
    """Hold one batch mutex from a separate writer thread until the block ends."""
    entered, release = threading.Event(), threading.Event()
    outcomes: list[bool] = []

    def hold() -> None:
        with staging.namespace_lock() as acquired:
            outcomes.append(acquired)
            entered.set()
            release.wait(15)

    thread = threading.Thread(target=hold)
    thread.start()
    try:
        assert entered.wait(15), "the writer never acquired the batch mutex"
        assert outcomes == [True], "the writer must own a fresh batch mutex"
        yield
    finally:
        release.set()
        thread.join(15)
    assert outcomes == [True], "the writer's acquisition outcome must not change"


def test_writer_owns_the_mutex_lifetime_and_cleanup_never_unlinks_it(tmp_path):
    """The writer creates, holds and closes the mutex; cleanup leaves it while held."""
    staging = BatchStaging(tmp_path, uuid4())
    staging.create_parent("originals/held.csv").write_text("owned")
    # The mutex is a writer artefact: neither the helper nor cleanup pre-makes it.
    assert not staging.lock_path.exists() and not staging.locator_path.exists()
    with held_by_a_writer(staging):
        mutex = staging.lock_path
        assert mutex.stat().st_size == 1
        identity = lock_identity(mutex)
        stripe_identity = lock_identity(staging.locator_path)
        # A second writer cannot enter, and retirement loses to the holder.
        with staging.namespace_lock() as acquired:
            assert not acquired
        assert staging.retire_lock(lambda: LockProof.ELIGIBLE) is LockRetirement.BUSY
        assert lock_identity(mutex) == identity
        # Namespace cleanup only ever visits the batch root, so a complete pass
        # beside the mutex leaves the held mutex and the permanent stripe alone.
        assert staging.cleanup_pass(100, 5)
        assert not staging.root.exists()
        assert lock_identity(mutex) == identity
        assert lock_identity(staging.locator_path) == stripe_identity
    # The writer closed its descriptor on exit - Windows cannot unlink an open
    # file - so only now can the retirement path reclaim the mutex name.
    assert staging.retire_lock(lambda: LockProof.ELIGIBLE) is LockRetirement.RECLAIMED
    assert not staging.lock_path.exists()
    assert lock_identity(staging.locator_path) == stripe_identity


def test_a_retirement_that_loses_the_race_leaves_the_batch_state_untouched(
    tmp_path,
):
    """A retirement that loses changes no byte of the batch namespace or locks."""
    staging = BatchStaging(tmp_path, uuid4())
    staging.create_parent("originals/held.csv").write_text("owned")
    staging.create_parent(
        staging.generation_reference(1, uuid4(), "part.parquet")
    ).write_text("generation")
    with held_by_a_writer(staging):
        before = owned_state(staging)
        assert staging.retire_lock(lambda: LockProof.ELIGIBLE) is LockRetirement.BUSY
        assert owned_state(staging) == before
    # A proof that refuses retirement must leave a reclaimable mutex in place too.
    retained = owned_state(staging)
    assert staging.retire_lock(lambda: LockProof.RETAINED) is LockRetirement.RETAINED
    assert owned_state(staging) == retained
    # Retirement never creates the mutex it is asked to reclaim.
    absent = BatchStaging(tmp_path, uuid4())
    absent.create_parent("originals/kept.csv").write_text("owned")
    kept = owned_state(absent)
    assert absent.retire_lock(lambda: LockProof.ELIGIBLE) is LockRetirement.ABSENT
    assert owned_state(absent) == kept


def test_cleanup_reports_removed_bytes_without_changing_completion(tmp_path):
    """The removed-byte total matches the unlinked set; completion is unchanged."""
    staging = BatchStaging(tmp_path, uuid4())
    payload = b"0123456789"
    references = [
        "originals/a.csv",
        "originals/b.csv.partial",
        staging.generation_reference(1, uuid4(), "part.parquet"),
    ]
    for reference in references:
        staging.create_parent(reference).write_bytes(payload)

    with staging.namespace_lock() as acquired:
        assert acquired
        assert staging.cleanup_pass(100, 5)

    assert not staging.root.exists()
    assert staging.last_removed_bytes == len(payload) * len(references)


def test_usage_bytes_measures_without_deleting(tmp_path):
    """The measurement walk sums the namespace and removes nothing."""
    staging = BatchStaging(tmp_path, uuid4())
    staging.create_parent("originals/a.csv").write_bytes(b"12345")
    staging.create_parent(
        staging.generation_reference(1, uuid4(), "part.parquet")
    ).write_bytes(b"678")

    measured = staging.usage_bytes(100, 5)

    assert measured == 8
    assert staging.root.exists()
    assert staging.last_removed_bytes == 0
