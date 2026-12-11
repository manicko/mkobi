"""The one recoverable multi-file write protocol for planning state.

Every planning mutation that touches more than one fact - the objective ledger,
the task queue, the archive receipts - goes through this module, so "exactly one
authorized writer per operation" is mechanical rather than promised. It has no
database, no service and no dependency beyond the standard library.

Why an OS-held lock
-------------------
:func:`acquire_writer_lock` takes an exclusive lock on
``.ai/tmp/planning-writes/writer.lock`` through an OS file handle:
``msvcrt.locking`` on Windows, ``fcntl.flock`` elsewhere. The alternative - a
lock file created with ``O_CREAT|O_EXCL`` - survives the death of the process
that made it and therefore needs a stale-owner probe, and a reliable "is this
pid alive" probe on Windows needs a process API this repository does not have.
An OS handle is released by the kernel when the process exits for any reason,
so there is no stale-lock inference at all. Contention is a bounded wait that
fails with the holder's recorded pid and the lock path.

Why a write-ahead journal
-------------------------
``write_bytes`` truncates the target before it writes, so a crash in the middle
leaves a half file. Instead each operation stages its new bytes in a temp file
*beside* the target, records the ordered operations with their expected and
resulting SHA-256 digests in ``.ai/tmp/planning-journal/<transaction>.json``,
and only then replaces each target with ``os.replace``. A replace is atomic per
file and, on this host, retried while a reader holds the target.

Replay is deterministic: it rolls forward
-----------------------------------------
A journal is written only after the caller's declared digests matched and every
new byte is already staged, so its recorded intent is authoritative. Replay
therefore *completes* the recorded result: a file already at its new digest is
skipped, a file still at its old digest is replaced from its staged copy, and
the transaction is then marked ``committed`` and deleted. Rolling back instead
would discard a validated transition and could delete an append that a reader
has already observed. A file in a third state is a genuine conflict: replay
aborts naming the recorded old and new digests and the digest it found, and
leaves the journal in place for an operator. Nothing partial is ever reported
as applied.

Journal state machine
---------------------
``(no journal) -> prepared -> committed -> (deleted)``

* ``prepared`` - staged bytes exist, the result is recorded, not every target
  necessarily holds it yet. Only :func:`recover_pending` moves past this state.
* ``committed`` - every target was verified at its recorded new digest. The
  journal is deleted in the same step, so a ``committed`` file seen by replay is
  a cleanup, never a rewrite.
* a replay that meets a third state stops in ``prepared`` and refuses.

The module is read-only apart from :func:`apply_transaction` and
:func:`recover_pending`, and ``roadmap.py check`` calls neither: a check never
locks, never recovers and never writes.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
import uuid
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Paths, states and limits
# ---------------------------------------------------------------------------

#: The writer lock. One file, one OS handle, held for a whole transaction.
LOCK_PATH = Path(".ai/tmp/planning-writes/writer.lock")
#: The pid the holder recorded. A separate file because a contender cannot read
#: the bytes an ``msvcrt`` range lock covers; it is written under the lock, so it
#: names the holder for as long as the lock is held.
HOLDER_PATH = Path(".ai/tmp/planning-writes/writer.owner")
#: The write-ahead journal. One JSON document per transaction, deleted on commit.
JOURNAL_DIR = Path(".ai/tmp/planning-journal")

JOURNAL_VERSION = 1
STATE_PREPARED = "prepared"
STATE_COMMITTED = "committed"

#: How long a contender waits for the writer lock before refusing.
DEFAULT_LOCK_TIMEOUT = 5.0
_LOCK_POLL_SECONDS = 0.05
#: A replace is retried while a reader holds the target on this host.
_REPLACE_ATTEMPTS = 5
_REPLACE_PAUSE_SECONDS = 0.05

#: The default optimistic-revision scope: the two files a planning decision
#: reads before it writes.
DEFAULT_REVISION_PATHS = (".ai/roadmap.yaml", ".ai/objectives.yaml")


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class WriteConflict(Exception):
    """A write was refused; ``code`` is stable and ``detail`` is actionable."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"[{code}] {detail}")
        self.code = code
        self.detail = detail


class WriterLockTimeout(WriteConflict):
    """Another writer held the lock for the whole bounded wait."""


# ---------------------------------------------------------------------------
# Digests and revisions
# ---------------------------------------------------------------------------


def digest_bytes(content: bytes) -> str:
    """Return the SHA-256 hex digest of ``content``."""
    return hashlib.sha256(content).hexdigest()


def digest_file(path: Path) -> str | None:
    """Return the SHA-256 hex digest of ``path``, or ``None`` when it is absent."""
    try:
        return digest_bytes(path.read_bytes())
    except FileNotFoundError:
        return None


def state_revision(root: Path, paths: Sequence[str] | None = None) -> str:
    """Return the optimistic revision of the planning files under ``root``.

    The revision is one SHA-256 over the sorted ``path<TAB>digest`` lines of the
    files it names, with ``-`` for an absent file, so a caller can record what
    it read and have a write refused when any of it moved. It is deliberately
    *not* the digest of one file: the default scope is the registry and the
    objective ledger together, because a planning decision reads both.
    """
    targets = DEFAULT_REVISION_PATHS if paths is None else tuple(paths)
    lines: list[str] = []
    for relative in sorted({Path(item).as_posix() for item in targets}):
        digest = digest_file(root / relative)
        lines.append(f"{relative}\t{digest or '-'}")
    return digest_bytes("\n".join(lines).encode("utf-8"))


# ---------------------------------------------------------------------------
# The writer lock
# ---------------------------------------------------------------------------


@dataclass
class WriterLock:
    """One held writer lock, released by :meth:`release` or by process exit."""

    path: Path
    handle: IO[bytes]

    def release(self) -> None:
        """Release the OS lock and close the handle; a second call is harmless."""
        if self.handle.closed:
            return
        try:
            _unlock(self.handle)
        finally:
            self.handle.close()

    def __enter__(self) -> WriterLock:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.release()


def acquire_writer_lock(
    root: Path,
    *,
    timeout: float = DEFAULT_LOCK_TIMEOUT,
) -> WriterLock:
    """Return a held writer lock, waiting a bounded time for a competitor.

    The lock is an OS handle on :data:`LOCK_PATH`, so a dead process releases it
    without a stale-owner probe. Contention raises :class:`WriterLockTimeout`
    naming the pid recorded by the holder and the lock path, because "someone
    else is writing" is only actionable when it names who.
    """
    path = root / LOCK_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    deadline = time.monotonic() + max(timeout, 0.0)
    while not _try_lock(handle):
        if time.monotonic() >= deadline:
            holder = _holder_pid(root)
            handle.close()
            who = f"pid {holder}" if holder else "an unnamed process"
            raise WriterLockTimeout(
                "writer-lock-busy",
                f"{_display(path)} is held by {who}; wait for that writer to "
                "finish or stop the process that owns it",
            )
        time.sleep(_LOCK_POLL_SECONDS)
    _record_holder(root)
    return WriterLock(path=path, handle=handle)


def _try_lock(handle: IO[bytes]) -> bool:
    """Return whether this handle acquired the exclusive lock without waiting."""
    handle.seek(0)
    if os.name == "nt":
        import msvcrt

        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _unlock(handle: IO[bytes]) -> None:
    """Release the exclusive lock held by ``handle``."""
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        return
    import fcntl

    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _record_holder(root: Path) -> None:
    """Record this process's pid beside the lock for a contender to name.

    The record is a separate file because an ``msvcrt`` range lock makes the
    locked bytes unreadable to another handle. It is written while the lock is
    held, so it always names the current holder.
    """
    try:
        (root / HOLDER_PATH).write_text(f"{os.getpid()}\n", encoding="ascii")
    except OSError as exc:  # a missing name never blocks the write itself
        logger.warning("cannot record the writer pid: %s", exc)


def _holder_pid(root: Path) -> str | None:
    """Return the pid the holder recorded, or ``None`` when unreadable."""
    try:
        text = (root / HOLDER_PATH).read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return text or None


# ---------------------------------------------------------------------------
# Transactions
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FileOperation:
    """One file a transaction writes, and the digest the caller read."""

    path: str
    content: bytes
    #: ``None`` means the caller read an absent file; any other value is the
    #: SHA-256 hex digest of the bytes it based its decision on.
    old_digest: str | None = None

    @property
    def new_digest(self) -> str:
        """Return the digest of the bytes this operation writes."""
        return digest_bytes(self.content)


@dataclass(frozen=True)
class TransactionResult:
    """What one :func:`apply_transaction` did."""

    transaction: str
    revision: str
    applied: tuple[str, ...]
    noop: bool


@dataclass(frozen=True)
class JournalEntry:
    """One staged file operation as the journal records it."""

    path: str
    old_digest: str | None
    new_digest: str
    staged: str


@dataclass(frozen=True)
class Journal:
    """One transaction's write-ahead record and its state marker."""

    transaction: str
    state: str
    entries: tuple[JournalEntry, ...]

    def document(self) -> dict[str, Any]:
        """Return the JSON-serialisable document this journal holds."""
        return {
            "version": JOURNAL_VERSION,
            "transaction": self.transaction,
            "state": self.state,
            "operations": [
                {
                    "path": entry.path,
                    "old_digest": entry.old_digest,
                    "new_digest": entry.new_digest,
                    "staged": entry.staged,
                }
                for entry in self.entries
            ],
        }

    @classmethod
    def load(cls, path: Path) -> Journal:
        """Read and validate one journal, refusing a corrupted document."""
        source = _display(path)
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise WriteConflict(
                "journal-corrupt", f"{source} cannot be read: {exc}"
            ) from exc
        try:
            document = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise WriteConflict(
                "journal-corrupt", f"{source} is not JSON: {exc}"
            ) from exc
        if not isinstance(document, Mapping):
            raise WriteConflict("journal-corrupt", f"{source} is not a mapping")
        if document.get("version") != JOURNAL_VERSION:
            raise WriteConflict(
                "journal-corrupt",
                f"{source} declares version {document.get('version')!r}; "
                f"this writer knows version {JOURNAL_VERSION}",
            )
        transaction = document.get("transaction")
        state = document.get("state")
        operations = document.get("operations")
        if (
            not isinstance(transaction, str)
            or not transaction
            or state not in (STATE_PREPARED, STATE_COMMITTED)
            or not isinstance(operations, list)
        ):
            raise WriteConflict(
                "journal-corrupt",
                f"{source} must carry a transaction, a prepared|committed state "
                "and a list of operations",
            )
        entries = tuple(
            _journal_entry(entry, index, source)
            for index, entry in enumerate(operations)
        )
        return cls(transaction=transaction, state=state, entries=entries)


def _journal_entry(entry: object, index: int, source: str) -> JournalEntry:
    """Return one validated journal operation, or refuse the document."""
    if not isinstance(entry, Mapping):
        raise WriteConflict(
            "journal-corrupt", f"{source}: operations[{index}] is not a mapping"
        )
    path = entry.get("path")
    old_digest = entry.get("old_digest")
    new_digest = entry.get("new_digest")
    staged = entry.get("staged")
    if (
        not isinstance(path, str)
        or not path
        or not isinstance(new_digest, str)
        or not isinstance(staged, str)
        or not staged
        or (old_digest is not None and not isinstance(old_digest, str))
    ):
        raise WriteConflict(
            "journal-corrupt",
            f"{source}: operations[{index}] must carry path, staged and "
            "new_digest, with old_digest either a digest or null",
        )
    return JournalEntry(
        path=path,
        old_digest=old_digest,
        new_digest=new_digest,
        staged=staged,
    )


def apply_transaction(
    root: Path,
    operations: Sequence[FileOperation],
    *,
    expected_revision: str | None = None,
    timeout: float = DEFAULT_LOCK_TIMEOUT,
    lock: WriterLock | None = None,
) -> TransactionResult:
    """Apply ``operations`` as one recoverable transaction.

    Every operation declares the digest it read in ``old_digest``; a mismatch is
    a ``stale-revision`` refusal, never a lost update. ``expected_revision``
    additionally pins the revision of the touched files as a whole. A rerun of
    the same transaction finds every file already at its new digest and returns
    ``noop=True`` without writing. Pass ``lock`` to run inside a critical
    section the caller already holds.

    Any failure after the journal exists leaves it ``prepared`` and raises
    :class:`WriteConflict`; the next mutating command calls
    :func:`recover_pending` and completes the recorded result.
    """
    updates = tuple(operations)
    if not updates:
        return TransactionResult(
            transaction="",
            revision=state_revision(root),
            applied=(),
            noop=True,
        )
    seen: set[str] = set()
    for update in updates:
        if update.path in seen:
            raise WriteConflict(
                "duplicate-operation",
                f"{update.path} appears more than once in one transaction",
            )
        seen.add(update.path)
    with _writer_lock(root, timeout, lock):
        return _apply_locked(root, updates, expected_revision)


def _apply_locked(
    root: Path,
    updates: tuple[FileOperation, ...],
    expected_revision: str | None,
) -> TransactionResult:
    """Apply a transaction while the caller holds the writer lock."""
    for update in updates:
        current = digest_file(root / update.path)
        if current != update.old_digest:
            raise WriteConflict(
                "stale-revision",
                f"{update.path} was read at {update.old_digest or 'absent'} but "
                f"now holds {current or 'nothing'}; reload the record and "
                "reapply",
            )
    targets = [update.path for update in updates]
    if expected_revision is not None:
        current_revision = state_revision(root, targets)
        if current_revision != expected_revision:
            raise WriteConflict(
                "stale-revision",
                f"the planning state moved from revision {expected_revision} to "
                f"{current_revision}; reload the records and reapply",
            )
    if all(digest_file(root / update.path) == update.new_digest for update in updates):
        return TransactionResult(
            transaction="",
            revision=state_revision(root, targets),
            applied=(),
            noop=True,
        )
    transaction = _new_transaction_id()
    journal = _stage(root, transaction, updates)
    journal_path = _journal_path(root, transaction)
    try:
        for entry in journal.entries:
            _replace_with_retry(root / entry.staged, root / entry.path)
    except OSError as exc:
        raise WriteConflict(
            "apply-interrupted",
            f"{exc}; {_display(journal_path)} records the intended result and "
            "the next mutating command completes it",
        ) from exc
    _commit(root, journal_path, journal)
    return TransactionResult(
        transaction=transaction,
        revision=state_revision(root, targets),
        applied=tuple(targets),
        noop=False,
    )


def _stage(
    root: Path,
    transaction: str,
    updates: tuple[FileOperation, ...],
) -> Journal:
    """Stage every target's bytes beside it and write the prepared journal."""
    entries: list[JournalEntry] = []
    for update in updates:
        target = root / update.path
        target.parent.mkdir(parents=True, exist_ok=True)
        staged = target.with_name(f"{target.name}.{transaction}.planning.tmp")
        staged.write_bytes(update.content)
        with staged.open("ab") as handle:
            handle.flush()
            os.fsync(handle.fileno())
        if digest_file(staged) != update.new_digest:
            raise WriteConflict(
                "stage-mismatch",
                f"{_display(staged)} does not hold the bytes of {update.path}; "
                "the disk refused part of the write",
            )
        entries.append(
            JournalEntry(
                path=update.path,
                old_digest=update.old_digest,
                new_digest=update.new_digest,
                staged=_relative(root, staged),
            )
        )
    journal = Journal(
        transaction=transaction,
        state=STATE_PREPARED,
        entries=tuple(entries),
    )
    try:
        _write_journal(root, journal)
    except OSError:
        _discard_staged(root, journal.entries)
        raise
    return journal


def _commit(root: Path, journal_path: Path, journal: Journal) -> None:
    """Verify every target, mark the journal committed and delete it."""
    for entry in journal.entries:
        if digest_file(root / entry.path) != entry.new_digest:
            raise WriteConflict(
                "incomplete-apply",
                f"{entry.path} does not hold transaction {journal.transaction}'s "
                f"result; {_display(journal_path)} stays prepared",
            )
    committed = Journal(
        transaction=journal.transaction,
        state=STATE_COMMITTED,
        entries=journal.entries,
    )
    _write_journal(root, committed)
    journal_path.unlink(missing_ok=True)
    _discard_staged(root, journal.entries)


def recover_pending(
    root: Path,
    *,
    timeout: float = DEFAULT_LOCK_TIMEOUT,
    lock: WriterLock | None = None,
) -> tuple[str, ...]:
    """Complete every prepared transaction and return their ids.

    Only a mutating command calls this, and only while it holds the writer lock.
    A transaction whose files all already match their recorded result is marked
    committed without rewriting anything; a partly applied one is completed from
    its staged copies; a file in a third state refuses the replay with both
    recorded digests named and the journal left in place.
    """
    with _writer_lock(root, timeout, lock):
        return _recover_locked(root)


def _recover_locked(root: Path) -> tuple[str, ...]:
    """Replay every journal under the journal directory."""
    directory = root / JOURNAL_DIR
    if not directory.is_dir():
        return ()
    for partial in sorted(directory.glob("*.json.part")):
        partial.unlink(missing_ok=True)
    recovered: list[str] = []
    for path in sorted(directory.glob("*.json")):
        journal = Journal.load(path)
        if journal.state == STATE_COMMITTED:
            path.unlink(missing_ok=True)
            _discard_staged(root, journal.entries)
            continue
        _replay(root, path, journal)
        recovered.append(journal.transaction)
    return tuple(recovered)


def _replay(root: Path, path: Path, journal: Journal) -> None:
    """Complete one prepared transaction, or refuse naming the conflict."""
    pending: list[JournalEntry] = []
    for entry in journal.entries:
        current = digest_file(root / entry.path)
        if current == entry.new_digest:
            continue
        if current != entry.old_digest:
            raise WriteConflict(
                "journal-conflict",
                f"{entry.path} holds {current or 'nothing'}, but transaction "
                f"{journal.transaction} recorded {entry.old_digest or 'absent'} "
                f"-> {entry.new_digest}; resolve {_display(path)} by hand",
            )
        if digest_file(root / entry.staged) != entry.new_digest:
            raise WriteConflict(
                "journal-conflict",
                f"the staged copy {entry.staged} of {entry.path} is missing or "
                f"differs from the recorded result {entry.new_digest}; resolve "
                f"{_display(path)} by hand",
            )
        pending.append(entry)
    for entry in pending:
        _replace_with_retry(root / entry.staged, root / entry.path)
    for entry in journal.entries:
        if digest_file(root / entry.path) != entry.new_digest:
            raise WriteConflict(
                "journal-conflict",
                f"{entry.path} did not reach {entry.new_digest}; "
                f"{_display(path)} stays prepared",
            )
    committed = Journal(
        transaction=journal.transaction,
        state=STATE_COMMITTED,
        entries=journal.entries,
    )
    _write_journal(root, committed)
    path.unlink(missing_ok=True)
    _discard_staged(root, journal.entries)


def _discard_staged(root: Path, entries: Sequence[JournalEntry]) -> None:
    """Remove staged copies a finished transaction no longer needs."""
    for entry in entries:
        (root / entry.staged).unlink(missing_ok=True)


def _write_journal(root: Path, journal: Journal) -> None:
    """Write one journal atomically, so a torn write is never a journal."""
    directory = root / JOURNAL_DIR
    directory.mkdir(parents=True, exist_ok=True)
    path = _journal_path(root, journal.transaction)
    partial = directory / f"{journal.transaction}.json.part"
    data = json.dumps(journal.document(), indent=2) + "\n"
    partial.write_bytes(data.encode("utf-8"))
    with partial.open("ab") as handle:
        handle.flush()
        os.fsync(handle.fileno())
    _replace_with_retry(partial, path)


def _journal_path(root: Path, transaction: str) -> Path:
    """Return the journal path one transaction owns."""
    return root / JOURNAL_DIR / f"{transaction}.json"


def _replace_with_retry(source: Path, target: Path) -> None:
    """Replace ``target`` with ``source``, retrying while a reader holds it."""
    last: OSError | None = None
    for attempt in range(_REPLACE_ATTEMPTS):
        try:
            _replace(source, target)
            return
        except PermissionError as exc:
            last = exc
            if attempt + 1 < _REPLACE_ATTEMPTS:
                time.sleep(_REPLACE_PAUSE_SECONDS)
    if last is None:  # pragma: no cover - the loop returns or records a failure
        raise OSError(f"cannot replace {target}")
    raise last


def _replace(source: Path, target: Path) -> None:
    """Replace ``target`` with ``source``; the one seam a test interrupts."""
    os.replace(source, target)


def _new_transaction_id() -> str:
    """Return one sortable, unique transaction id."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{uuid.uuid4().hex[:8]}"


@contextmanager
def _writer_lock(
    root: Path,
    timeout: float,
    lock: WriterLock | None,
) -> Iterator[WriterLock]:
    """Yield the caller's lock, or acquire one for this critical section."""
    if lock is not None:
        yield lock
        return
    with acquire_writer_lock(root, timeout=timeout) as held:
        yield held


def _relative(root: Path, path: Path) -> str:
    """Return ``path`` relative to ``root`` when it lives inside it."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _display(path: Path) -> str:
    """Return a path as a repository-relative POSIX path when possible."""
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except (OSError, ValueError):
        return path.as_posix()
