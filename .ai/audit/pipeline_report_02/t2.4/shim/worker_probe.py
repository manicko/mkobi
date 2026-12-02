"""In-worker span probe with inclusive and exclusive (self) time.

Task 2, capability CB-1 (queue steps S02). This module is loaded by
``sitecustomize.py`` inside a worker container before
``python -m mkobi.rq_worker_wrapper`` starts, patches the production seams
listed in :data:`SEAMS` with call-through timers, and writes one JSON document
per process at exit.

Nothing here changes production behaviour. Every measured span wraps the
callable captured *before* patching and returns its untouched result. The only
work added inside a span is two ``perf_counter``/``thread_time`` reads, a stack
push or pop, and either one small accumulator update or one list append. Nothing
writes, logs, fsyncs or commits inside a span: the document is written once at
process exit.

Recorder, vendored
------------------
The inclusive store is the vendored ``probe_recorder.Recorder`` — a copy of the
recording surface of Task 1's ``tests/dashboard_packages/pipeline_evidence.py``.
It cannot be imported from there inside the measured image: the production stage
of ``docker/Dockerfile`` ships no ``tests/`` (``:231-254``), and T2.3 §5.1/§5.2
forbid both a bind mount of it (an unmeasured perturbation) and a ``COPY`` (it
would change the image id and collide with ``V-d``). ``test_recorder_parity.py``
replays one event sequence through both classes and requires field-identical
output, so a Task 1 report and a Task 2 report stay comparable.

This module adds the one thing Task 1's recorder does not have (T1.5-006): a
push/pop span stack that yields ``inclusive - sum(direct children)`` per span,
plus per-span thread/task provenance.

Two clocks, because one of them can be wrong
-------------------------------------------
Every span reads ``time.perf_counter()`` (``CLOCK_MONOTONIC``) **and**
``time.clock_gettime(CLOCK_MONOTONIC_RAW)``. WSL2 ``CLOCK_MONOTONIC`` has been
measured 4.7–8 % slow against ``CLOCK_MONOTONIC_RAW`` and QPC (t2.3b P10), and a
5 % rate error over a 2,096 s run is 105 s — the same size as the campaign's
confirm band. The document therefore carries
``timebase = {ratio: Σraw/Σmono, band: [0.998, 1.002], suspect: bool}`` and each
span carries its own ratio; a ratio outside the band sets ``timebase_suspect`` so
the analysis can void the run (t2.3b FP-2, T2.2 X-10/G1-d). Where the raw clock is
unavailable (Windows has no ``CLOCK_MONOTONIC_RAW``), ``available`` is false and
the ratio is not asserted.

Attribution completeness
------------------------
``_validate_aggregates`` (the plan's ``C_val``), ``_validate_graphs_exist``
(``C_gcheck``) and the module-level ``_canonicalize_dims`` are all measured.
T2.3 §4.2 blocks the baseline without ``C_val``: 7.1 M per-row Python validations
otherwise land in ``R2``, the one term with no attribution duty.

The self-time model
-------------------
Two stacks exist and they are never mixed:

* **sync stack**, one per OS thread (``threading.local``), pushed by the sync
  wrappers and by each advance of a generator seam;
* **task stack**, one per ``asyncio.Task`` (``WeakKeyDictionary``), pushed by the
  ``async def`` wrappers.

A frame records its parent *object* at push time, so the pop is O(1) and cannot
be confused by stack churn. On pop::

    inclusive = now - frame.wall0
    self      = inclusive - frame.child_wall        (clamped at 0)
    frame.parent.child_wall += inclusive

Parent resolution at push time is:

1. the top of the current thread's sync stack, if any;
2. otherwise, on the **process main thread only**, the top of the current task's
   stack.

Rule 2 is what accounts for ``asyncio.to_thread`` without sharing a stack
incorrectly. The event loop runs on the process main thread in this topology
(``process_ingestion_batch`` builds it with ``asyncio.run``), so:

* a span pushed on a non-main thread is a *threaded* span and is never linked to
  a task — ``asyncio.current_task()`` is not even consulted, which keeps the
  per-row seams off the exception path (that check costs microseconds and there
  are 7.1 M rows);
* a *blocking* call made from inside a coroutine on the loop thread does find
  its task parent and is charged to it.

Known limits of this model (stated, not hidden)
-----------------------------------------------
1. **A threaded span is not subtracted from the task that awaits it.** The
   awaiting coroutine's self-time therefore contains the wall of its
   ``to_thread`` child. That is correct for wall attribution (the task was
   blocked) and it is why the two trees are reported separately with an explicit
   ``stack`` discriminator: they must not be added together. The plan's identity
   (§C.1) is enforced *per tree*, never by summing a parent with a child.
2. **Concurrent child tasks are not children.** A span in a task created with
   ``asyncio.create_task`` starts with an empty task stack, so its wall is not
   subtracted from the creator and, when it overlaps, the sum of self-times can
   exceed wall. This is the same class of overlap §C.7 rule 1 forbids summing; it
   is reported, not hidden.
3. A span suspended across ``await`` keeps its frame on the task stack for the
   whole suspension. Its inclusive time is real wall; a sibling task running in
   the meantime is unaffected because it has its own stack.
4. Only calls that reach the patched *attribute lookup* are timed. A caller that
   captured the function earlier is not instrumented — the same limit
   ``pipeline_evidence`` states for its own wrappers.
5. ``time.thread_time()`` inside an async span is the loop thread's CPU, exactly
   as in Task 1; CPU is a resource series and is never added to wall (§C.7
   rule 3).

UNVERIFIED (cannot be established without running a container)
---------------------------------------------------------------
* That ``sitecustomize`` is imported before ``mkobi.rq_worker_wrapper`` imports
  the patched modules in the ``mkobi/codex-review:182`` image. The image's own
  ``sitecustomize``/``usercustomize`` state was not inspected, and a competing
  ``sitecustomize`` earlier on ``sys.path`` would shadow this one. ``PYTHONPATH``
  now carries only the shim directory, which removes one class of shadowing.
* That the vendored recorder (``probe_recorder``) never diverges from Task 1's.
  ``test_recorder_parity.py`` is the guard and it can only run where ``tests/``
  exists — never inside the measured image, where it prints ``SKIP``.
* That ``CLOCK_MONOTONIC_RAW`` is readable and sane in the target container. It
  exists on Linux; this host is Windows and exercised only the "unavailable"
  branch plus an injected divergence, so the in-container ratio is unmeasured.
* That RQ's work-horse fork path in this image reaches the ``os._exit`` guard
  installed by :func:`_after_fork_child` rather than exiting by a route that
  bypasses both ``atexit`` and ``os``. The guard is installed from
  ``os.register_at_fork``, which is known to run, but the horse's exit route was
  not observed.
* The real instrumentation overhead of this seam set at 7.1 M rows — now one
  per-row seam larger (``canonicalize_dims``) and one clock read heavier per span.
  The per-row seams are coalesced (no per-call list) and can be disabled with
  ``MKOBI_PROBE_ROW_SEAMS=0``, but the measured percentage is not known.
* That ``sqlalchemy.ext.asyncio.AsyncSession.commit`` is the only commit entry
  point reached by the worker at this revision. It is the class the worker's
  session factory produces, but a subclass override in the image would not be
  patched.
* That a named volume's mountinfo ``fstype`` is literally ``ext4`` in this daemon.
  The admissible set accepts ``overlay``/``overlayfs``/``ext4``/``tmpfs``, but the
  name Docker Desktop reports for a volume was not observed; anything else makes
  the entry ``unknown`` (and ``preflight --path-classes`` fail closed) rather than
  a pass.
* That ``staging_root`` is populated on a real run. It is read from the
  ``BatchStaging`` the worker was handed; a run that dies before ``prepare_batch``
  reports ``unknown`` for that label, which is correct but untested end to end.
"""

from __future__ import annotations

import asyncio
import atexit
import contextvars
import functools
import inspect
import json
import os
import signal
import statistics
import sys
import threading
import time
import weakref
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from probe_recorder import Recorder

SCHEMA = "mkobi.t24.worker_probe/1"

#: The raw clock, when the platform has one. ``CLOCK_MONOTONIC_RAW`` is not
#: subject to NTP/PTP slewing, which is exactly what a run-length measurement
#: needs; ``CLOCK_MONOTONIC`` (what ``perf_counter`` reads) is.
_RAW_CLOCK: int | None = getattr(time, "CLOCK_MONOTONIC_RAW", None)

#: Acceptance band for ``Σraw / Σmono``. Outside it the document is flagged
#: ``timebase_suspect`` and the run may be voided (t2.3b FP-2, ±0.2 %).
TIMEBASE_BAND: tuple[float, float] = (0.998, 1.002)

#: ``CLOCK_MONOTONIC_RAW`` is a **syscall** on Linux, not a vDSO call, so one read
#: per span would cost ~1 µs x 28 M row-level spans ≈ 28 s on a 2,096 s run —
#: itself enough to trip F14a's 1 % instrumentation trigger. RAW is therefore
#: sampled: every 256th span, plus any span longer than ``RAW_LONG_SPAN_S``, plus
#: one anchor at process start and one at exit. ``perf_counter`` stays on every
#: span because it is vDSO-cheap.
#:
#: Sampling does not weaken the detector. What FP-2 needs is a *rate* over a long
#: interval (a 4.7–8 % slow monotonic over 2,096 s), not per-span resolution, and
#: the rate is accumulated over every sampled interval with the gaps included:
#: consecutive anchors are differenced, so the intervals tile the run.
RAW_SAMPLE_EVERY = 256
RAW_LONG_SPAN_S = 0.25

#: How many ``(Δmono, Δraw)`` intervals are kept verbatim. The ratio uses their
#: sums; beyond this cap only the sums grow, so the verdict stays exact while the
#: document stays small. (Interval sums are kept separately from the list.)
RAW_INTERVAL_KEEP = 512

#: Filesystem classes the plan's path-class invariant admits on a measured path
#: (F19/V-d, t2.3b §8 FP-1 layer 1). ``v9fs``/``drvfs``/``cifs``/``fuse.virtiofs``
#: are refused: a Windows bind mount round-trips per operation and would dominate
#: exactly the many-small-file-open hypotheses this campaign exists to settle.
#: ``overlayfs`` is the same class as ``overlay`` under a different name.
ADMISSIBLE_FSTYPES: frozenset[str] = frozenset(
    {"overlay", "overlayfs", "ext4", "ext2/ext3", "tmpfs"}
)

#: Paths whose class is recorded at exit. ``probe_code`` is the one the harness
#: itself owns; the others are the measured data paths (staging, uploads, the
#: database data directory) that F19/V-d also covers.
PATH_CLASS_LABELS: tuple[str, ...] = (
    "probe_code",
    "probe_output",
    "staging_root",
    "upload_dir",
    "db_data_dir",
)

#: Seams measured as individual spans, in the order they are installed.
#:
#: ``(module, attribute, label, rows)``. ``module`` is an import path resolved
#: lazily so a missing module is a recorded install failure, not an import-time
#: crash. ``rows`` names the row-count hook: ``"args1"`` reads ``len(args[1])``
#: (a ``self, aggregates`` signature), ``"args2"`` reads ``len(args[2])`` (a
#: ``self, dashboard_id, aggregates`` signature), ``"graphs"`` reads the
#: ``graph_ids`` argument of ``_validate_graphs_exist``, ``"one"`` is one row per
#: call, ``""`` is none.
SEAMS: tuple[tuple[str, str, str, str], ...] = (
    # Task 1's publication seam set (t1.4 campaign PUBLICATION_PATCHES). The
    # worker module holds its own binding of ``prepare_batch`` and
    # ``iter_prepared_graph_chunks`` (imported at the top of
    # ingestion_batch_worker.py), so the worker's namespace is the one to patch;
    # ``store_prepared`` resolves both as module globals at call time.
    ("mkobi.workers.ingestion_batch_worker", "prepare_batch", "prepare_batch", ""),
    ("mkobi.workers.ingestion_batch_worker", "publish_prepared", "publish_prepared", ""),
    ("mkobi.workers.ingestion_batch_worker", "store_prepared", "store_prepared", ""),
    ("mkobi.workers.ingestion_batch_worker", "rebuild_options", "rebuild_options", ""),
    ("mkobi.workers.ingestion_batch_worker", "renew_publication", "renew_publication", ""),
    ("mkobi.workers.ingestion_batch_worker", "stop_heartbeat", "stop_heartbeat", ""),
    (
        "mkobi.workers.ingestion_batch_worker",
        "iter_prepared_graph_chunks",
        "r_decode",
        "",
    ),
    (
        "mkobi.data.storage.manager",
        "StorageManager.save_aggregates",
        "save_aggregates",
        "args2",
    ),
    # Seams the plan needs beyond Task 1's set (A_claim, level 3/4, HYP-04).
    (
        "mkobi.db.repositories.ingestion_batch_repo",
        "IngestionBatchRepository.claim_execution",
        "claim_execution",
        "",
    ),
    (
        "mkobi.data.storage.manager",
        "StorageManager._write_set_based",
        "write_set_based",
        "args2",
    ),
    # ``C_val`` and ``C_gcheck``: the level-3 leaves T2.3 §4.2 blocks the baseline
    # without. ``_validate_aggregates`` validates every row in Python
    # (manager.py:260 -> :671-691) *before* ``db.execute`` (:636), i.e. outside
    # ``C_exec``; without this span 7.1 M validations land in ``R2``.
    (
        "mkobi.data.storage.manager",
        "StorageManager._validate_aggregates",
        "validate_aggregates",
        "args1",
    ),
    (
        "mkobi.data.storage.manager",
        "StorageManager._validate_graphs_exist",
        "validate_graphs_exist",
        "graphs",
    ),
    # The write-surface canonicalisation: one call per published row, inside
    # ``_write_set_based`` (manager.py:582). Coalesced, like the other per-row
    # seams.
    (
        "mkobi.data.storage.manager",
        "_canonicalize_dims",
        "canonicalize_dims",
        "one",
    ),
    # --- D1: the reader subtree of T2.2 §C.4/§C.4.1, in the F14a counter form.
    # ``r_rows`` is the per-row record loop (``aggregate_record``), ``r_cov`` its
    # ``_stored_coverage`` child, ``r_pair`` the ``_pairing`` call inside it and
    # ``r_mdef`` the per-row ``metrics_definition`` open+parse at its bottom.
    # Nesting is preserved by the counter-form row stack, so each outer node's
    # self time is its inclusive wall minus its own children.
    ("mkobi.data.processing.package_batch", "aggregate_record", "r_rows", "one"),
    ("mkobi.data.processing.package_batch", "_stored_coverage", "r_cov", "one"),
    ("mkobi.data.processing.package_batch", "_pairing", "r_pair", "one"),
    # ``metrics_definition`` is bound into ``package_batch`` at import time and
    # resolved as a module global per row (package_batch.py:291).
    ("mkobi.data.processing.package_batch", "metrics_definition", "r_mdef", ""),
    # Every session commit in the process. ``db.commit()`` is the A_pub / B_tail
    # boundary; the publication commit is the one that happens inside an open
    # ``publish_prepared`` span.
    ("sqlalchemy.ext.asyncio", "AsyncSession.commit", "db.commit", ""),
)

#: Spans with one sample per row. They are counted and summed, never stored as a
#: list: 4 x 7.1 M tuples would be ~2 GB on a 5 GiB worker.
ROW_SEAMS: frozenset[str] = frozenset(
    {
        "r_rows",
        "r_cov",
        "r_pair",
        "r_mdef",
        "canonicalize_dims",
    }
)

#: The reader-hop seam the D1 partition hangs off. It is installed separately
#: (it needs an explicit parent across ``asyncio.to_thread``), so it is not in
#: :data:`SEAMS`; the label is published here so the document and the tests agree.
READER_HOP = (
    "mkobi.workers.ingestion_batch_worker",
    "next_chunk",
    "r_hop",
)

#: Attribute set on the patched ``next_chunk`` so the ``asyncio.to_thread``
#: wrapper can recognise *its own* hop call and nothing else in the process.
READER_HOP_MARKER = "t24_reader_hop"

#: Spans kept as a per-call series (the plan's level-3 vector). Bounded by
#: ``MKOBI_PROBE_SERIES_MAX``.
SERIES_SEAMS: frozenset[str] = frozenset(
    {
        "save_aggregates",
        "write_set_based",
        "r_decode",
        "rec",
        "renew_publication",
        "db.commit",
    }
)


#: Row seams that must only be accounted where the plan places them. ``_pairing``
#: also runs once per chart while the preparation builds its reduction plan, and
#: that call is *not* the reader-side family filter (T2.2 §C.4's ``r_pair``), so it
#: is booked under ``r_pair_other`` — otherwise the node would carry two parents
#: and the per-level residual could not be computed from the document.
ONLY_UNDER: dict[str, frozenset[str]] = {
    "r_pair": frozenset({"r_cov"}),
}


class ProbeError(RuntimeError):
    """A seam could not be resolved or installed."""


def _env_flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# --- Frames and the recorder -------------------------------------------------


def _current_task_quiet() -> asyncio.Task[Any] | None:
    """``asyncio.current_task()`` with the "no running event loop" case folded to ``None``.

    The raise path is only reached on the process main thread outside a loop
    (startup, exit, and the self-test). Every measured seam fires either inside
    the loop or on a non-main thread, where this is not called at all.
    """
    try:
        return asyncio.current_task()
    except RuntimeError:
        return None


@dataclass(slots=True)
class Frame:
    """One open span. ``parent`` is the frame object and ``stack_ref`` its stack.

    ``stack_ref`` makes the pop O(1) and unambiguous: the frame removes itself
    from the exact list it was pushed on, so a suspension or a thread hop can
    never pop the wrong stack.

    ``raw0`` is the same instant read from ``CLOCK_MONOTONIC_RAW`` (``None`` when
    the platform has no such clock), so each span can report how far the two
    clocks disagree over its own duration.
    """

    name: str
    wall0: float
    cpu0: float
    raw0: float | None
    stack: str  # "sync" | "task"
    stack_ref: list[Frame]
    parent: Frame | None = None
    depth: int = 0
    child_wall: float = 0.0
    child_cpu: float = 0.0
    child_raw: float = 0.0
    children: int = 0


@dataclass(slots=True)
class Totals:
    """Per-span aggregates. ``self`` is the exclusive figure."""

    calls: int = 0
    wall_total: float = 0.0
    cpu_total: float = 0.0
    wall_max: float = 0.0
    self_wall_total: float = 0.0
    self_cpu_total: float = 0.0
    self_wall_max: float = 0.0
    rows_total: int = 0
    depth_max: int = 0
    negative_self: int = 0
    raw_total: float = 0.0
    raw_wall_total: float = 0.0
    raw_calls: int = 0
    #: 1-in-64 sampled durations (µs) for the counter-form row seams. Bounded by
    #: the recorder's cap so a 7.1 M-row run cannot grow it.
    samples_us: list[float] = field(default_factory=list)
    stacks: set[str] = None  # type: ignore[assignment]
    parents: set[str] = None  # type: ignore[assignment]
    errors: int = 0

    def __post_init__(self) -> None:
        if self.stacks is None:
            self.stacks = set()
        if self.parents is None:
            self.parents = set()

    def timebase_ratio(self) -> float | None:
        """``Σraw / Σmono`` over this span's *sampled* instances.

        Each sampled span contributes one complete start/end pair, so a single
        sample is one measurement. Unsampled spans (the vast majority, and all
        per-row seams) have no ratio — deliberately: the document-level ratio from
        the anchor chain is the quantity the detector uses, and a ratio read over
        two 200 µs spans would be noise.
        """
        if self.raw_calls < 1 or self.raw_wall_total <= 0.0:
            return None
        return self.raw_total / self.raw_wall_total

    def as_dict(self) -> dict[str, Any]:
        mean = self.wall_total / self.calls if self.calls else 0.0
        mean_self = self.self_wall_total / self.calls if self.calls else 0.0
        ratio = self.timebase_ratio()
        return {
            "calls": self.calls,
            "wall_total_s": round(self.wall_total, 6),
            "wall_mean_s": round(mean, 6),
            "wall_max_s": round(self.wall_max, 6),
            "cpu_total_s": round(self.cpu_total, 6),
            "self_wall_total_s": round(self.self_wall_total, 6),
            "self_wall_mean_s": round(mean_self, 6),
            "self_wall_max_s": round(self.self_wall_max, 6),
            "self_cpu_total_s": round(self.self_cpu_total, 6),
            "self_share": round(self.self_wall_total / self.wall_total, 6)
            if self.wall_total
            else None,
            "rows_total": self.rows_total,
            "depth_max": self.depth_max,
            "negative_self": self.negative_self,
            "raw_wall_total_s": round(self.raw_total, 6),
            "sampled_wall_total_s": round(self.raw_wall_total, 6),
            "raw_sampled_calls": self.raw_calls,
            "samples_us": {
                "n": len(self.samples_us),
                "p50": round(statistics.median(self.samples_us), 3) if self.samples_us else None,
                "p95": round(sorted(self.samples_us)[int(len(self.samples_us) * 0.95) - 1], 3)
                if len(self.samples_us) >= 2
                else None,
            },
            "timebase_ratio": round(ratio, 6) if ratio is not None else None,
            "stacks": sorted(self.stacks),
            "parents": sorted(self.parents),
            "errors": self.errors,
        }


class SpanRecorder:
    """Span stack plus the shared ``pipeline_evidence.Recorder`` inclusive store."""

    def __init__(
        self,
        base: Any,
        *,
        series_max: int,
        series_enabled: bool,
        row_seams_enabled: bool,
    ) -> None:
        self.base = base
        self.series_max = series_max
        self.series_enabled = series_enabled
        self.row_seams_enabled = row_seams_enabled
        self.totals: dict[str, Totals] = {}
        self.series: dict[str, list[list[float]]] = {}
        self.series_truncated: dict[str, int] = {}
        self.notes: dict[str, Any] = {}
        self._local = threading.local()
        self._task_stacks: weakref.WeakKeyDictionary[Any, list[Frame]] = (
            weakref.WeakKeyDictionary()
        )
        self._lock = threading.Lock()
        # Raw-clock sampling state: a sequence over every span, an anchor chain,
        # and interval sums that survive the verbatim cap.
        self._span_seq = 0
        self._last_anchor: tuple[float, float] | None = None
        self._intervals: list[tuple[float, float]] = []
        self._interval_sum: tuple[float, float] = (0.0, 0.0)
        self._interval_count = 0
        self._interval_dropped = 0
        self._raw_reads = 0
        # Counter form for the row-level seams (F14a): no per-call Frame, no
        # stack of Frames, one 4-slot list and two clock reads per call.
        self.enabled = True
        self.row_seam_calls = 0
        self.row_sample_every = 64
        self.row_samples_cap = 16

    # -- stacks ---------------------------------------------------------------

    def _sync_stack(self) -> list[Frame]:
        local = self._local
        stack = getattr(local, "stack", None)
        if stack is None:
            stack = []
            local.stack = stack
            local.is_main = threading.current_thread() is threading.main_thread()
        return stack

    def _raw_now(self) -> float | None:
        """``CLOCK_MONOTONIC_RAW`` in seconds, or ``None`` where absent.

        A syscall on Linux. Every call is counted so the document can show what
        the clock cost, which is what justifies sampling it.
        """
        if _RAW_CLOCK is None:
            return None
        try:
            self._raw_reads += 1
            return time.clock_gettime(_RAW_CLOCK)
        except OSError:  # pragma: no cover - a kernel without the clock
            return None

    def _anchor(self, monotonic: float) -> None:
        """Take one ``(monotonic, raw)`` anchor and difference it with the last."""
        raw = self._raw_now()
        if raw is None:
            return
        previous = self._last_anchor
        self._last_anchor = (monotonic, raw)
        if previous is None:
            return
        dmono = monotonic - previous[0]
        draw = raw - previous[1]
        if dmono <= 0.0:
            return
        self._interval_count += 1
        self._interval_sum = (
            self._interval_sum[0] + dmono,
            self._interval_sum[1] + draw,
        )
        if len(self._intervals) < RAW_INTERVAL_KEEP:
            self._intervals.append((dmono, draw))
        else:
            self._interval_dropped += 1

    def _should_sample(self) -> bool:
        """Every ``RAW_SAMPLE_EVERY``th span, counted across all spans."""
        sample = self._span_seq % RAW_SAMPLE_EVERY == 0
        self._span_seq += 1
        return sample

    # -- counter form for the row-level seams (F14a) --------------------------
    #
    # A row seam fires once per published row: 4 x 7.1 M calls. Allocating a
    # Frame, appending to a stack and computing a tree node per call cost more
    # than the work being measured (F14a's 1 % trigger), so these seams keep a
    # counter and a scalar accumulator instead. The two clocks are still read per
    # call, because the elapsed time is the measurement; everything else is
    # amortised. Nesting is preserved through a per-thread list of 4-slot
    # accumulators, so a row seam called inside another row seam still has its
    # time subtracted from the inner one's self time, and the outermost row seam
    # still credits the enclosing Frame.

    def _row_stack(self) -> list[list[float]]:
        local = self._local
        stack = getattr(local, "row_stack", None)
        if stack is None:
            stack = []
            local.row_stack = stack
        return stack

    def _row_total(self, name: str) -> Totals:
        total = self.totals.get(name)
        if total is None:
            total = Totals()
            self.totals[name] = total
        return total

    def _enter_row(self, name: str) -> tuple[list[Any], str]:
        """Counter-form entry for a per-row seam: one vDSO clock read, nothing else.

        ``time.thread_time()`` is a **syscall** (measured 621 ns in this container
        against 53.8 ns for the vDSO ``perf_counter``), and a full run makes ~28.4 M
        row-seam calls, so reading it here would add ≈17.6 s of pure syscall. It is
        therefore not read on row seams at all: wall is the measurement, and CPU
        stays a resource series carried by the framed spans (~15 k calls).

        The frame is ``[wall0, child_wall, name]``: the name is what lets a nested
        row seam record its structural parent, so the document carries a
        single-parent tree rather than a set of possible parents. The node itself
        is resolved at exit, because a seam can have a second call site that the
        plan books separately (:data:`ONLY_UNDER`).
        """
        self.row_seam_calls += 1
        frame: list[Any] = [time.perf_counter(), 0.0, name]
        self._row_stack().append(frame)
        return frame, name

    def _exit_row(
        self,
        frame: list[Any],
        wall: float,
        rows: int,
        failed: bool,
    ) -> Totals:
        stack = self._row_stack()
        if stack and stack[-1] is frame:
            stack.pop()
        name = frame[2]
        parent_name = ""
        if stack:
            parent_name = stack[-1][2]
            stack[-1][1] += wall
        else:
            enclosing = self._local.stack if hasattr(self._local, "stack") else None
            if enclosing:
                parent_name = enclosing[-1].name
                enclosing[-1].child_wall += wall
        restrict = ONLY_UNDER.get(name)
        if restrict is not None and parent_name not in restrict:
            name = f"{name}_other"
        total = self._row_total(name)
        index = total.calls
        total.calls = index + 1
        total.wall_total += wall
        total.rows_total += rows
        if wall > total.wall_max:
            total.wall_max = wall
        self_wall = wall - frame[1]
        if self_wall < 0.0:
            total.negative_self += 1
            self_wall = 0.0
        total.self_wall_total += self_wall
        if self_wall > total.self_wall_max:
            total.self_wall_max = self_wall
        if failed:
            total.errors += 1
        total.stacks.add("row-counter")
        # One sample in every `row_sample_every` calls, capped: enough for a
        # distribution, bounded so the accumulator cannot grow with the run.
        if index % self.row_sample_every == 0 and len(total.samples_us) < self.row_samples_cap:
            total.samples_us.append(round(wall * 1_000_000.0, 3))
        # Bounded so a systematic mis-seat shows up as more than one parent and
        # the per-call cost stays a set lookup on a tiny set.
        if len(total.parents) < 4 and parent_name not in total.parents:
            total.parents.add(parent_name)
        return total

    def _push(self, name: str, stack_kind: str) -> Frame:
        stack = self._sync_stack()
        parent: Frame | None = None
        depth = 0
        if stack:
            parent = stack[-1]
            depth = len(stack)
        elif getattr(self._local, "is_main", False):
            # Only on the loop thread: a non-main thread must not pay the
            # ``asyncio.current_task()`` cost (and cannot have a task).
            task = _current_task_quiet()
            if task is not None:
                frames = self._task_stacks.get(task)
                if frames:
                    parent = frames[-1]
                    depth = len(frames)
        frame = Frame(
            name=name,
            wall0=time.perf_counter(),
            cpu0=time.thread_time(),
            raw0=self._raw_now() if self._should_sample() else None,
            stack=stack_kind,
            stack_ref=stack,
            parent=parent,
            depth=depth,
        )
        stack.append(frame)
        return frame

    def _push_attached(self, name: str, parent: Frame, stack_kind: str = "sync") -> Frame:
        """Push a span whose parent is passed explicitly, not inferred.

        The reader thread has no link to the event loop's task stack: it is not
        the main thread, so rule 2 of the parent resolution deliberately refuses
        to consult ``asyncio.current_task()``. The D1 partition needs the reader
        body to hang off the hop frame that lives on the *loop* thread, so the
        hop is passed across ``asyncio.to_thread`` through a context variable and
        attached here.
        """
        stack = self._sync_stack()
        frame = Frame(
            name=name,
            wall0=time.perf_counter(),
            cpu0=time.thread_time(),
            raw0=self._raw_now() if self._should_sample() else None,
            stack=stack_kind,
            stack_ref=stack,
            parent=parent,
            depth=parent.depth + 1,
        )
        stack.append(frame)
        return frame

    def _accumulate(self, name: str, wall: float, parent: Frame | None = None) -> None:
        """Add one interval to a leaf accumulator and credit its parent.

        Used for a span whose two boundaries are measured in different places
        (the ``r_hop`` handoff: dispatch→thread start, and thread end→resume) and
        that therefore cannot be one continuous ``Frame``.
        """
        total = self._row_total(name)
        total.calls += 1
        total.wall_total += wall
        total.self_wall_total += wall
        total.stacks.add("hop")
        if wall > total.wall_max:
            total.wall_max = wall
        if parent is not None:
            total.parents.add(parent.name)
            parent.child_wall += wall
            parent.children += 1

    def _push_async(self, name: str) -> Frame:
        """Push on the task stack.

        A coroutine can be suspended at any ``await``, so its frame must not
        live on the thread stack where another coroutine would see it as a
        parent. An async callable reached with no running task (an async
        generator advanced outside a task, for example) falls back to the thread
        stack.
        """
        task = _current_task_quiet()
        if task is None:
            return self._push(name, "sync")
        stack = self._task_stacks.get(task)
        if stack is None:
            stack = []
            self._task_stacks[task] = stack
        parent: Frame | None = None
        depth = 0
        if stack:
            parent = stack[-1]
            depth = len(stack)
        else:
            sync_stack = self._sync_stack()
            if sync_stack:
                parent = sync_stack[-1]
                depth = len(sync_stack)
        frame = Frame(
            name=name,
            wall0=time.perf_counter(),
            cpu0=time.thread_time(),
            raw0=self._raw_now() if self._should_sample() else None,
            stack="task",
            stack_ref=stack,
            parent=parent,
            depth=depth,
        )
        stack.append(frame)
        return frame

    def _pop(self, frame: Frame, rows: int, failed: bool) -> Totals:
        mono_now = time.perf_counter()
        wall = mono_now - frame.wall0
        cpu = time.thread_time() - frame.cpu0
        raw: float | None = None
        if frame.raw0 is not None:
            raw_now = self._raw_now()
            if raw_now is not None:
                raw = raw_now - frame.raw0
        # Anchor on sampled spans and on any span long enough for its own
        # interval to be informative; the chain then tiles the run.
        if frame.raw0 is not None or wall > RAW_LONG_SPAN_S:
            self._anchor(mono_now)
        ref = frame.stack_ref
        if ref and ref[-1] is frame:
            ref.pop()
        else:  # pragma: no cover - a mis-nested push, recorded not hidden
            try:
                ref.remove(frame)
            except ValueError:
                frame.parent = None
        return self._account(frame, wall, cpu, raw, rows, failed)

    def _account(
        self,
        frame: Frame,
        wall: float,
        cpu: float,
        raw: float | None,
        rows: int,
        failed: bool,
    ) -> Totals:
        total = self.totals.get(frame.name)
        if total is None:
            total = Totals()
            self.totals[frame.name] = total
        total.calls += 1
        total.wall_total += wall
        total.cpu_total += cpu
        total.rows_total += rows
        if raw is not None:
            total.raw_total += raw
            # The sampled span's own wall, so the per-span ratio is
            # raw_sampled_wall / sampled_wall and not raw_sampled_wall / every
            # wall. Mixing those denominators made six long spans look out of
            # band on a document whose anchor-chain ratio was 0.99994.
            total.raw_wall_total += wall
            total.raw_calls += 1
        if wall > total.wall_max:
            total.wall_max = wall
        if frame.depth > total.depth_max:
            total.depth_max = frame.depth
        total.stacks.add(frame.stack)
        total.parents.add(frame.parent.name if frame.parent is not None else "")
        if failed:
            total.errors += 1

        self_wall = wall - frame.child_wall
        self_cpu = cpu - frame.child_cpu
        if self_wall < 0.0:
            total.negative_self += 1
            self_wall = 0.0
        if self_cpu < 0.0:
            self_cpu = 0.0
        total.self_wall_total += self_wall
        total.self_cpu_total += self_cpu
        if self_wall > total.self_wall_max:
            total.self_wall_max = self_wall

        if frame.parent is not None:
            frame.parent.child_wall += wall
            frame.parent.child_cpu += cpu
            if raw is not None:
                frame.parent.child_raw += raw
            frame.parent.children += 1

        # The per-row seams never reach the shared recorder: 3 x 7.1 M sample
        # tuples would not fit in a 5 GiB worker, so they are counted and summed
        # in ``Totals`` instead. Every other span is also stored there.
        if frame.name not in ROW_SEAMS:
            self.base.record(frame.name, wall, cpu, rows)
        if self.series_enabled and frame.name in SERIES_SEAMS:
            bucket = self.series.setdefault(frame.name, [])
            if len(bucket) < self.series_max:
                bucket.append([round(wall, 6), round(cpu, 6), rows])
            else:
                self.series_truncated[frame.name] = (
                    self.series_truncated.get(frame.name, 0) + 1
                )
        return total

    # -- reporting ------------------------------------------------------------

    def summary(self) -> dict[str, dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {
            name: dict(values) for name, values in self.base.summary().items()
        }
        for name, total in sorted(self.totals.items()):
            merged[name] = total.as_dict()
        return merged

    def open_frames(self) -> list[dict[str, Any]]:
        """Frames still on a stack, i.e. spans interrupted by the exit path."""
        stuck: list[dict[str, Any]] = []
        for frames in list(self._task_stacks.values()):
            stuck.extend(
                {"name": frame.name, "stack": "task", "stack_depth": index}
                for index, frame in enumerate(frames)
            )
        stack = getattr(self._local, "stack", None) or []
        stuck.extend(
            {"name": frame.name, "stack": "sync", "stack_depth": index}
            for index, frame in enumerate(stack)
        )
        return stuck

    def timebase(self) -> dict[str, Any]:
        """The raw-vs-monotonic verdict for this process (t2.3b FP-2).

        The ratio comes from the **anchor chain**: consecutive anchors are
        differenced, so the intervals tile the run and the accumulated sums give
        ``ΣΔraw / ΣΔmono`` over the whole process. Anchors are taken at process
        start, at every :data:`RAW_SAMPLE_EVERY`th span, on any span longer than
        :data:`RAW_LONG_SPAN_S`, and at exit.

        Sampling does not weaken this. The quantity FP-2 needs is a *rate* over a
        long interval — a 4.7–8 % slow monotonic over 2,096 s — not per-span
        resolution, so reading the clock once per 256 spans loses nothing while
        removing ~28 M syscalls from a full run.

        A span whose own ratio leaves the band is named, but only when it was
        sampled at entry and is at least 50 ms long: a clock ratio read over 3 ms
        is noise, not evidence.
        """
        low, high = TIMEBASE_BAND
        dmono, draw = self._interval_sum
        available = _RAW_CLOCK is not None and self._interval_count > 0 and dmono > 0
        ratio = (draw / dmono) if available else None
        out_of_band = sorted(
            name
            for name, total in self.totals.items()
            if (span_ratio := total.timebase_ratio()) is not None
            # Compare the *sampled* span's own duration, not the span's total:
            # a per-row seam with 44,413 samples and 4.7 s total is 106 us per
            # sample, and a clock ratio read over 106 us is noise. Using the
            # total here flagged four per-row seams as drift on a document whose
            # overall ratio was 0.99994 — a false positive that would have voided
            # a clean run.
            and (total.raw_wall_total / total.raw_calls) >= 0.05
            and not (low <= span_ratio <= high)
        )
        suspect = bool(
            (ratio is not None and not (low <= ratio <= high)) or out_of_band
        )
        return {
            "clock": "CLOCK_MONOTONIC_RAW",
            "available": available,
            "monotonic_s": round(dmono, 6),
            "raw_s": round(draw, 6),
            "ratio": round(ratio, 6) if ratio is not None else None,
            "count": self._interval_count,
            "band": [low, high],
            "suspect": suspect,
            "spans_out_of_band": out_of_band,
            "sampling": {
                "every": RAW_SAMPLE_EVERY,
                "long_span_s": RAW_LONG_SPAN_S,
                "spans": self._span_seq,
                "row_seam_calls": self.row_seam_calls,
                "row_seam_form": "counter + scalar (F14a); 1-in-64 sampled distribution",
                "raw_reads": self._raw_reads,
                "intervals": self._interval_count,
                "intervals_kept": len(self._intervals),
                "intervals_dropped_from_list": self._interval_dropped,
                "note": (
                    "RAW is a syscall, not vDSO; sampling keeps its cost off the "
                    "row-level seams while the interval sums keep the rate exact"
                ),
            },
            "intervals": [
                [round(window, 6), round(draw_i, 6)] for window, draw_i in self._intervals
            ],
            "method": (
                "anchor chain: sum(Δraw)/sum(Δmono) over consecutive anchors "
                "(start, every Nth span, spans > 250 ms, exit)"
            ),
            "reason": (
                "CLOCK_MONOTONIC_RAW is not subject to NTP slewing; perf_counter "
                "reads CLOCK_MONOTONIC, measured 4.7-8% slow on some WSL builds "
                "(t2.3b P10). Outside the band the wall is suspect, not the code."
            )
            if available
            else (
                "this platform exposes no CLOCK_MONOTONIC_RAW (Windows) or no "
                "anchor pair was taken; the timebase could not be cross-checked"
            ),
        }


# --- Call-through wrappers ---------------------------------------------------


def _rows_of(hook: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> int:
    if hook == "one":
        return 1
    if hook == "args1":
        if len(args) > 1 and isinstance(args[1], (list, tuple, set, frozenset)):
            return len(args[1])
        return 0
    if hook == "args2":
        if len(args) > 2 and isinstance(args[2], (list, tuple)):
            return len(args[2])
        value = kwargs.get("aggregates")
        if isinstance(value, (list, tuple)):
            return len(value)
        return 0
    if hook == "graphs":
        value = kwargs.get("graph_ids")
        if value is None and len(args) > 1:
            value = args[1]
        if isinstance(value, (list, tuple, set, frozenset)):
            return len(value)
        return 0
    return 0


#: Seams whose first argument carries the batch identity. Reading it is what
#: lets the exit document be named by the real batch UUID without the harness
#: having to guess it: the API creates the batch inside the client process.
OBSERVE_SEAMS: frozenset[str] = frozenset(
    {"prepare_batch", "publish_prepared", "store_prepared", "claim_execution"}
)

#: Seams that carry a ``BatchStaging``; its ``root`` is the measured staging path.
STAGING_SEAMS: frozenset[str] = frozenset({"prepare_batch", "store_prepared"})


def _observe_batch_id(args: tuple[Any, ...]) -> None:
    """Record the batch UUID the worker is processing. Called outside every span."""
    if not args:
        return
    for attribute in ("id", "batch_id"):
        value = getattr(args[0], attribute, None)
        if value is not None:
            _STATE["observed_batch_id"] = str(value)
            return


def _observe_staging(args: tuple[Any, ...]) -> None:
    """Record the staging root the worker prepared into. Outside every span."""
    for argument in args:
        root = getattr(argument, "root", None)
        if root is not None and not isinstance(root, (str, bytes)):
            _STATE["staging_root"] = str(root)
            base = getattr(argument, "base", None)
            if base is not None:
                _STATE["staging_base"] = str(base)
            return


def _wrap_row_sync(
    original: Any, name: str, hook: str, recorder: SpanRecorder
) -> Any:
    """Counter-form wrapper for a per-row seam (F14a).

    Two clock reads, one 3-slot list, two integer increments. No Frame, no tree
    node, no RAW read. The call count is exact; a 1-in-64 sample feeds the
    percentile distribution.
    """

    @functools.wraps(original)
    def timed(*args: Any, **kwargs: Any) -> Any:
        if not recorder.enabled:
            return original(*args, **kwargs)
        frame, _name = recorder._enter_row(name)
        failed = True
        try:
            value = original(*args, **kwargs)
            failed = False
            return value
        finally:
            wall = time.perf_counter() - frame[0]
            rows = _rows_of(hook, args, kwargs) if not failed else 0
            recorder._exit_row(frame, wall, rows, failed)
    return timed


def _wrap_sync(
    original: Any, name: str, hook: str, recorder: SpanRecorder
) -> Any:
    observe = name in OBSERVE_SEAMS
    observe_staging = name in STAGING_SEAMS

    @functools.wraps(original)
    def timed(*args: Any, **kwargs: Any) -> Any:
        if not recorder.enabled:
            return original(*args, **kwargs)
        frame = recorder._push(name, "sync")
        failed = True
        try:
            result = original(*args, **kwargs)
            failed = False
            return result
        finally:
            recorder._pop(frame, _rows_of(hook, args, kwargs) if not failed else 0, failed)
            if observe:
                _observe_batch_id(args)
            if observe_staging:
                _observe_staging(args)

    return timed


def _wrap_async(original: Any, name: str, hook: str, recorder: SpanRecorder) -> Any:
    observe = name in OBSERVE_SEAMS
    observe_staging = name in STAGING_SEAMS

    @functools.wraps(original)
    async def timed(*args: Any, **kwargs: Any) -> Any:
        if not recorder.enabled:
            return await original(*args, **kwargs)
        frame = recorder._push_async(name)
        failed = True
        try:
            result = await original(*args, **kwargs)
            failed = False
            return result
        finally:
            recorder._pop(frame, _rows_of(hook, args, kwargs) if not failed else 0, failed)
            if observe:
                _observe_batch_id(args)
            if observe_staging:
                _observe_staging(args)

    return timed


def _wrap_generator(original: Any, name: str, recorder: SpanRecorder) -> Any:
    """Time each advance of a generator seam; one invocation per call.

    A frame is never held across a ``yield``: holding it would leave a span open
    while the consumer runs, which is precisely the "nesting across a suspension"
    error the model forbids.

    D1: when the advance happens inside a reader hop — the generator is advanced
    by ``next_chunk`` in ``asyncio.to_thread`` — an ``r_body`` frame is attached
    to that hop's ``rec`` frame around the advance. ``r_body`` is therefore a
    child of ``rec`` and the per-row accumulators credit its subtree, even though
    the reader runs on a non-main thread that has no link to the task stack.
    """
    sentinel = object()

    @functools.wraps(original)
    def timed(*args: Any, **kwargs: Any) -> Iterator[Any]:
        if not recorder.enabled:
            yield from original(*args, **kwargs)
            return
        inner = original(*args, **kwargs)
        recorder.base.record_invocation(name)
        primed = False
        sent: Any = sentinel
        thrown: BaseException | None = None
        try:
            while True:
                hop = _HOP.get()
                body = (
                    recorder._push_attached("r_body", hop.rec)
                    if hop is not None and hop.rec is not None
                    else None
                )
                frame = recorder._push(f"{name}.items", "sync")
                failed = True
                item: Any = None
                try:
                    try:
                        if not primed:
                            item = next(inner)
                            primed = True
                        elif thrown is not None:
                            item = inner.throw(thrown)
                        elif sent is sentinel:
                            item = next(inner)
                        else:
                            item = inner.send(sent)
                    except StopIteration as stop:
                        failed = False
                        return stop.value
                    failed = False
                finally:
                    total = recorder._pop(frame, 0, failed)
                    if body is not None:
                        recorder._pop(body, 0, False)
                # The row count is read *after* the span closes: it is
                # bookkeeping, not part of the measured advance.
                records = getattr(item, "records", None)
                if records is not None and total is not None:
                    total.rows_total += len(records)
                thrown = None
                try:
                    sent = yield item
                except GeneratorExit:
                    close = getattr(inner, "close", None)
                    if close is not None:
                        close()
                    raise
                except BaseException as exc:
                    thrown = exc
                    sent = sentinel
        finally:
            close = getattr(inner, "close", None)
            if close is not None:
                close()

    return timed


# --- The reader hop across ``asyncio.to_thread`` (D1) -------------------------


class _Hop:
    """One reader hop: the awaited wall and its two handoff components.

    ``rec`` is the ``rec`` frame, pushed on the event-loop thread inside the
    ``store_prepared`` task. ``dispatch``/``body_start``/``body_end`` are read on
    the two threads and differenced into ``r_hop``, so the handoff is measured
    rather than modelled:

    * dispatch → thread start: ``create_task`` scheduling + executor wake-up;
    * thread end → resume: the future's completion callback back to the loop.
    """

    __slots__ = ("rec", "dispatch", "body_start", "body_end")


#: The hop a reader-thread call belongs to. ``asyncio.to_thread`` copies the
#: calling context into the worker thread, so the hop frame object crosses the
#: thread boundary without a global and without a shared stack.
_HOP: contextvars.ContextVar[Any] = contextvars.ContextVar("mkobi_t24_hop", default=None)

#: Originals captured at install time, so restore puts back the exact objects.
_HOP_STATE: dict[str, Any] = {"to_thread": None}


def _install_reader_hop(recorder: SpanRecorder) -> list[Installed]:
    """Install the ``rec``/``r_hop``/``r_body`` hop bridge.

    Two patches, both scoped so nothing else in the process is affected:

    * ``next_chunk`` (the function handed to ``asyncio.to_thread``) sets the
      thread-side boundaries; it carries :data:`READER_HOP_MARKER`.
    * ``asyncio.to_thread`` times the *awaited* wall as ``rec``, but only for
      callables carrying that marker — every other ``to_thread`` call in the
      process is forwarded to the captured original untouched.
    """
    module_path, attribute, label = READER_HOP
    owner, name = _resolve(module_path, attribute)
    try:
        stored = inspect.getattr_static(owner, name)
    except AttributeError as exc:
        raise ProbeError(f"{module_path}:{attribute} not found") from exc
    current = getattr(owner, name)

    @functools.wraps(current)
    def next_chunk_timed(iterator: Any) -> Any:
        hop = _HOP.get()
        if hop is None or not recorder.enabled:
            return current(iterator)
        hop.body_start = time.perf_counter()
        try:
            return current(iterator)
        finally:
            hop.body_end = time.perf_counter()

    setattr(next_chunk_timed, READER_HOP_MARKER, True)
    setattr(owner, name, next_chunk_timed)
    original_to_thread = asyncio.to_thread
    _HOP_STATE["to_thread"] = original_to_thread

    def to_thread(func: Any, /, *args: Any, **kwargs: Any) -> Any:
        if not (recorder.enabled and getattr(func, READER_HOP_MARKER, False)):
            return original_to_thread(func, *args, **kwargs)
        hop = _Hop()
        hop.dispatch = time.perf_counter()
        hop.body_start = None
        hop.body_end = None
        hop.rec = recorder._push_async("rec")

        async def hop_await() -> Any:
            token = _HOP.set(hop)
            try:
                return await original_to_thread(func, *args, **kwargs)
            finally:
                _HOP.reset(token)
                end = time.perf_counter()
                if hop.body_start is not None:
                    handoff = hop.body_start - hop.dispatch
                    if hop.body_end is not None:
                        handoff += max(0.0, end - hop.body_end)
                    if handoff > 0.0:
                        recorder._accumulate("r_hop", handoff, hop.rec)
                recorder._pop(hop.rec, 0, False)

        return hop_await()

    asyncio.to_thread = to_thread  # type: ignore[assignment]
    return [
        Installed(owner=owner, attribute=name, label=label, stored=stored, kind="plain"),
        Installed(
            owner=asyncio,
            attribute="to_thread",
            label="r_hop.dispatch",
            stored=original_to_thread,
            kind="module",
        ),
    ]


# --- Installation ------------------------------------------------------------


@dataclass(slots=True)
class Installed:
    owner: Any
    attribute: str
    label: str
    stored: Any
    kind: str


def _resolve(module_path: str, attribute: str) -> tuple[Any, str]:
    """Return ``(owner, attribute)`` for a ``module.Class.attr`` style path."""
    head, _, tail = attribute.partition(".")
    module = __import__(module_path, fromlist=[head or "_"])
    if tail:
        cls = getattr(module, head)
        return cls, tail
    return module, head


def _install_one(
    module_path: str, attribute: str, label: str, hook: str, recorder: SpanRecorder
) -> Installed:
    owner, name = _resolve(module_path, attribute)
    try:
        stored = inspect.getattr_static(owner, name)
    except AttributeError as exc:
        raise ProbeError(f"{module_path}:{attribute} not found") from exc
    if isinstance(stored, staticmethod):
        kind, current = "staticmethod", stored.__func__
    elif isinstance(stored, classmethod):
        kind, current = "classmethod", stored.__func__
    else:
        kind, current = "plain", getattr(owner, name)
    if inspect.iscoroutinefunction(current):
        wrapper: Any = _wrap_async(current, label, hook, recorder)
    elif inspect.isgeneratorfunction(current):
        wrapper = _wrap_generator(current, label, recorder)
    elif label in ROW_SEAMS:
        # F14a: a per-row seam gets the counter form, not a Frame per row.
        wrapper = _wrap_row_sync(current, label, hook, recorder)
    else:
        wrapper = _wrap_sync(current, label, hook, recorder)
    if kind == "staticmethod":
        wrapper = staticmethod(wrapper)
    elif kind == "classmethod":
        wrapper = classmethod(wrapper)
    setattr(owner, name, wrapper)
    return Installed(owner=owner, attribute=name, label=label, stored=stored, kind=kind)


def restore(ledger: Sequence[Installed]) -> None:
    """Put every patched attribute back to the exact object found."""
    for entry in reversed(list(ledger)):
        setattr(entry.owner, entry.attribute, entry.stored)


# --- Process lifecycle -------------------------------------------------------

_STATE: dict[str, Any] = {
    "recorder": None,
    "ledger": [],
    "install_error": None,
    "activated": False,
    "started": False,
    "dumped": False,
    "started_mono": time.monotonic(),
    "started_utc": _utc_now(),
    "role": "unknown",
}

_PROBE_DIR: Path | None = None


# --- Path classes (F19/V-d) --------------------------------------------------


def _mount_table() -> list[tuple[str, str]]:
    """``(mountpoint, fstype)`` pairs from ``/proc/self/mountinfo``, longest first.

    This is the in-process equivalent of ``stat -f -c %T`` on Linux: ``stat`` asks
    the kernel for ``f_type`` and reads the same mount's filesystem name, and the
    longest-prefix match is how a path is assigned to a mount.
    """
    pairs: list[tuple[str, str]] = []
    text = _read_text(Path("/proc/self/mountinfo"))
    if not text:
        return pairs
    for line in text.splitlines():
        fields = line.split()
        if "-" not in fields:
            continue
        index = fields.index("-")
        if len(fields) <= index + 1:
            continue
        pairs.append((fields[4], fields[index + 1]))
    pairs.sort(key=lambda item: len(item[0]), reverse=True)
    return pairs


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _path_class(label: str, path: str | None, mount_table: list[tuple[str, str]]) -> dict[str, Any]:
    """One path's filesystem class, ``st_dev`` and admissibility."""
    if not path:
        return {
            "label": label,
            "path": None,
            "exists": False,
            "fstype": None,
            "mountpoint": None,
            "st_dev": None,
            "admissible": None,
            "reason": "path not declared for this run",
        }
    target = Path(path)
    try:
        stat = target.stat()
        resolved = str(target.resolve())
    except OSError as exc:
        return {
            "label": label,
            "path": path,
            "exists": False,
            "fstype": None,
            "mountpoint": None,
            "st_dev": None,
            "admissible": None,
            "reason": f"stat failed: {exc!r}",
        }
    fstype = None
    mountpoint = None
    for point, kind in mount_table:
        if resolved == point or resolved.startswith(point.rstrip("/") + "/"):
            mountpoint = point
            fstype = kind
            break
    return {
        "label": label,
        "path": path,
        "resolved": resolved,
        "exists": True,
        "fstype": fstype,
        "mountpoint": mountpoint,
        "st_dev": stat.st_dev,
        "admissible": (fstype in ADMISSIBLE_FSTYPES) if fstype else None,
        "method": "mountinfo longest-prefix match (equiv. stat -f -c %T) + os.stat st_dev",
    }


def _path_classes() -> dict[str, Any]:
    """Record the class of every measured path this process can see.

    ``db_data_dir`` is very often invisible from the worker container (separate
    PID/mount namespace for that volume), and that is recorded as
    ``exists: false`` with the reason rather than as a pass. The database side is
    confirmed by the runner's ``docker compose exec db stat`` receipt, which lands
    in the run directory beside this document.
    """
    mount_table = _mount_table()
    code_root = os.environ.get("MKOBI_PROBE_CODE_ROOT") or str(
        Path(__file__).resolve().parents[1]
    )
    declared: dict[str, str | None] = {
        "probe_code": code_root,
        "probe_output": os.environ.get("MKOBI_PROBE_DIR"),
        "staging_root": _STATE.get("staging_root")
        or _STATE.get("staging_base")
        or None,
        "upload_dir": os.environ.get("MKOBI_PROBE_UPLOAD_DIR"),
        "db_data_dir": os.environ.get("MKOBI_PROBE_DB_DATA_DIR"),
    }
    entries = {
        label: _path_class(label, declared.get(label), mount_table)
        for label in PATH_CLASS_LABELS
    }
    inadmissible = sorted(
        label
        for label, entry in entries.items()
        if entry.get("admissible") is False
    )
    unknown = sorted(
        label for label, entry in entries.items() if entry.get("admissible") is None
    )
    verdict = "inadmissible" if inadmissible else ("unknown" if unknown else "clean")
    return {
        "admissible_fstypes": sorted(ADMISSIBLE_FSTYPES),
        "refused_fstypes": sorted(
            {"v9fs", "drvfs", "cifs", "fuse.virtiofs", "9p", "fuse.sshfs"}
        ),
        "method": (
            "mountinfo longest-prefix match (equiv. stat -f -c %T) + os.stat st_dev"
        ),
        "paths": entries,
        "inadmissible": inadmissible,
        "unknown": unknown,
        "verdict": verdict,
        "note": (
            "F19/V-d: a measured path must be overlay/ext4/tmpfs. A host bind "
            "(9p/drvfs/virtiofs/cifs) round-trips per open and would dominate "
            "HYP-04/HYP-05. 'unknown' means the path was not visible from inside "
            "this container, not that it passed."
        ),
    }


def _batch_identity() -> tuple[str, str]:
    """Resolve the batch id at exit time, outside every span.

    Order: the UUID the worker actually observed (the only exact source), then a
    ``current-batch.json`` written by an orchestrator, then a container-level run
    tag, then ``unbound``.
    """
    observed = _STATE.get("observed_batch_id")
    if isinstance(observed, str) and observed:
        return observed, "observed-in-worker"
    raw = os.environ.get("MKOBI_PROBE_BATCH_FILE")
    if raw:
        path = Path(raw)
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = None
        value = payload.get("batch_id") if isinstance(payload, dict) else None
        if isinstance(value, str) and value:
            return value, f"file:{path.name}"
    value = os.environ.get("MKOBI_PROBE_BATCH_ID")
    if value:
        return value, "env:MKOBI_PROBE_BATCH_ID"
    return "unbound", "none"


def _loss_modes() -> list[str]:
    return [
        "SIGKILL, the container OOM killer and `docker kill -s KILL` terminate "
        "without running any handler: that process's document is lost. Nothing "
        "is written during a span by design, so there is no partial file to "
        "recover.",
        "An exit that reaches neither `atexit` nor `os._exit` (a crash inside a "
        "C extension that calls `_exit(2)` directly) also loses the document.",
        "A forked RQ work-horse is guarded by `os.register_at_fork` reset plus an "
        "`os._exit` shim, but only for the exit routes that go through `os`.",
    ]


def _dump_path(probe_dir: Path, pid: int) -> Path:
    stamp = _STATE["started_utc"].replace(":", "").replace("-", "")
    batch, _ = _batch_identity()
    return probe_dir / f"probe-{batch}-{pid}-{stamp}.json"


def dump(reason: str) -> Path | None:
    """Write the document once. Never called from inside a span."""
    if _STATE["dumped"] or _PROBE_DIR is None:
        return None
    _STATE["dumped"] = True
    recorder: SpanRecorder | None = _STATE["recorder"]
    if recorder is not None:
        # The exit anchor closes the last interval, so the rate covers the whole
        # process rather than everything up to the last sampled span.
        recorder._anchor(time.perf_counter())
    batch, batch_source = _batch_identity()
    document: dict[str, Any] = {
        "schema": SCHEMA,
        "reason": reason,
        "process": {
            "pid": os.getpid(),
            "ppid": os.getppid(),
            "role": _STATE["role"],
            "argv": list(sys.argv),
            "started_utc": _STATE["started_utc"],
            "finished_utc": _utc_now(),
            "uptime_s": round(time.monotonic() - _STATE["started_mono"], 6),
            "python": sys.version.split()[0],
            "platform": sys.platform,
            "threads": [thread.name for thread in threading.enumerate()],
        },
        "batch": {"id": batch, "source": batch_source},
        "install": {
            "activated": _STATE["activated"],
            "error": _STATE["install_error"],
            "seams": [
                {
                    "label": entry.label,
                    "owner": type(entry.owner).__name__
                    if not inspect.ismodule(entry.owner)
                    else entry.owner.__name__,
                    "attribute": entry.attribute,
                    "descriptor": entry.kind,
                }
                for entry in _STATE["ledger"]
            ],
        },
        "spans": recorder.summary() if recorder is not None else {},
        "timebase": recorder.timebase()
        if recorder is not None
        else {"available": False, "suspect": None},
        "path_classes": _path_classes(),
        "series": {
            name: values
            for name, values in (recorder.series.items() if recorder else ())
        },
        "series_truncated": dict(recorder.series_truncated) if recorder else {},
        "open_frames": recorder.open_frames() if recorder else [],
        "notes": {
            "row_seams": sorted(ROW_SEAMS),
            "row_seam_form": "counter + scalar (F14a)",
            "recorded": recorder.enabled if recorder else None,
            "row_seams_enabled": recorder.row_seams_enabled if recorder else None,
            "self_time_model": "inclusive - sum(direct children); per-tree only",
            "series_max": recorder.series_max if recorder else None,
            "series_enabled": recorder.series_enabled if recorder else None,
            "recorder": "vendored probe_recorder.Recorder (parity-tested)",
            **(recorder.notes if recorder else {}),
        },
        "loss_modes": _loss_modes(),
    }
    path = _dump_path(_PROBE_DIR, os.getpid())
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(
            json.dumps(document, indent=2, sort_keys=True, default=str),
            encoding="utf-8",
        )
        os.replace(temporary, path)
    except OSError as exc:  # never break the worker on a bookkeeping failure
        sys.stderr.write(f"worker_probe: dump failed: {exc!r}\n")
        return None
    return path


def _after_fork_child() -> None:
    """Reset the recorder in the RQ work-horse and guard its ``os._exit``."""
    recorder: SpanRecorder | None = _STATE["recorder"]
    if recorder is not None:
        recorder._local = threading.local()
        recorder._task_stacks = weakref.WeakKeyDictionary()
        recorder.totals.clear()
        recorder.series.clear()
        recorder.series_truncated.clear()
        recorder.base.reset()
        recorder._span_seq = 0
        recorder._last_anchor = None
        recorder._intervals.clear()
        recorder._interval_sum = (0.0, 0.0)
        recorder._interval_count = 0
        recorder._interval_dropped = 0
        recorder._raw_reads = 0
        recorder.row_seam_calls = 0
        recorder._anchor(time.perf_counter())
    _STATE["dumped"] = False
    _STATE["started_mono"] = time.monotonic()
    _STATE["started_utc"] = _utc_now()
    _STATE["role"] = "work-horse"
    # A hop frame belongs to the parent process; the child must not inherit one.
    _HOP.set(None)
    real_exit = _STATE.get("real_exit")
    if real_exit is None:
        # Captured once, so a nested fork cannot wrap a wrapper.
        real_exit = os._exit
        _STATE["real_exit"] = real_exit

    def guarded_exit(status: int) -> None:  # pragma: no cover - process exit
        dump(f"os._exit({status})")
        real_exit(status)

    os._exit = guarded_exit  # type: ignore[assignment]


def _signal_handler(signum: int, _frame: Any) -> None:  # pragma: no cover
    dump(f"signal:{signum}")
    previous = (_STATE.get("previous_handlers") or {}).get(signum)
    if callable(
        previous
    ) and previous not in (signal.SIG_DFL, signal.SIG_IGN, signal.default_int_handler):
        previous(signum, _frame)
        return
    if signum == signal.SIGINT:
        raise KeyboardInterrupt
    raise SystemExit(128 + signum)


def activate() -> bool:
    """Install the seams and the exit paths. Returns whether the probe is live.

    Guarded by ``started``, not by ``activated``: a process whose seams could not
    be installed (a missing module) must not install them *again* on a second
    call — doing so stacks a second set of signal handlers whose "previous"
    handler is this module's own, which recurses on the first signal.
    """
    global _PROBE_DIR
    if _STATE["started"]:
        return _STATE["activated"]
    raw = os.environ.get("MKOBI_PROBE_DIR")
    if not raw:
        return False
    _STATE["started"] = True
    _PROBE_DIR = Path(raw)
    try:
        _PROBE_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        _PROBE_DIR = None
        return False

    # The recorder is vendored (probe_recorder), so activation needs nothing from
    # tests/ — the measured image ships none (Dockerfile:231-254, T2.3 §5.1).
    recorder = SpanRecorder(
        Recorder(enabled=True),
        series_max=int(os.environ.get("MKOBI_PROBE_SERIES_MAX", "200000")),
        series_enabled=_env_flag("MKOBI_PROBE_SERIES", True),
        row_seams_enabled=_env_flag("MKOBI_PROBE_ROW_SEAMS", True),
    )
    recorder.enabled = not _env_flag("MKOBI_PROBE_INERT", False)
    _STATE["recorder"] = recorder
    # Process-start anchor: the first interval runs from here to the first
    # sampled span, so the chain covers the whole process, not just its spans.
    recorder._anchor(time.perf_counter())

    errors: list[str] = []
    ledger: list[Installed] = []
    for module_path, attribute, label, hook in SEAMS:
        # ``canonicalize_dims`` is the only per-row seam flagged by the hook and
        # it must disappear together with the other per-row spans.
        if hook == "one" and not recorder.row_seams_enabled:
            recorder.notes.setdefault("skipped_seams", []).append(label)
            continue
        try:
            ledger.append(_install_one(module_path, attribute, label, hook, recorder))
        except Exception as exc:  # noqa: BLE001 - a seam is optional, the run is not
            errors.append(f"{module_path}:{attribute}: {exc!r}")
    # D1: the hop bridge is not a plain seam (it needs the awaited wall on the
    # loop thread and an explicit parent on the reader thread), so it is
    # installed on its own after the table.
    try:
        ledger.extend(_install_reader_hop(recorder))
        recorder.notes["reader_hop"] = {
            "rec": "awaited wall of one store_prepared reader hop (loop thread)",
            "r_body": "next(iterator) in asyncio.to_thread (reader thread)",
            "r_hop": "measured handoff: dispatch->thread start + thread end->resume",
            "nesting": "ContextVar carried across asyncio.to_thread; attached explicitly",
        }
    except Exception as exc:  # noqa: BLE001 - recorded, never fatal
        errors.append(f"reader hop: {exc!r}")
    _STATE["ledger"] = ledger
    _STATE["install_error"] = "; ".join(errors) if errors else None
    _STATE["activated"] = bool(ledger)
    atexit.register(lambda: dump("atexit"))
    try:
        os.register_at_fork(after_in_child=_after_fork_child)
    except AttributeError:  # pragma: no cover - non-POSIX
        recorder.notes["fork_guard"] = "unavailable: no os.register_at_fork"
    handlers: dict[int, Any] = {}
    for signum in (signal.SIGTERM, signal.SIGINT):
        try:
            previous = signal.getsignal(signum)
            # Defensive: a handler this module installed earlier in the same
            # process must never become our "previous", or the first signal
            # recurses into itself.
            handlers[signum] = (
                signal.SIG_DFL if previous is _signal_handler else previous
            )
            signal.signal(signum, _signal_handler)
        except (ValueError, OSError):  # pragma: no cover - non-main thread
            recorder.notes[f"signal_{signum}"] = "unavailable"
    _STATE["previous_handlers"] = handlers
    return _STATE["activated"]


def deactivate() -> None:
    """Restore every seam and dump; used by the identity-restore test."""
    restore(_STATE["ledger"])
    _STATE["ledger"] = []
    _STATE["activated"] = False
    recorder: SpanRecorder | None = _STATE["recorder"]
    if recorder is not None:
        recorder.base.enabled = False
