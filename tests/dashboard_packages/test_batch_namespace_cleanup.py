"""Native independent-process namespace exclusion on Windows and Linux."""

import asyncio
import subprocess
import sys
import sysconfig
import threading
import time
from pathlib import Path
from uuid import uuid4

import pytest

from mkobi.models.enums import ErrorCode
from mkobi.utils.batch_staging import BatchStaging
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
