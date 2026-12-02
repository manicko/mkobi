"""Service-free self-test for the T2.4 span model (S02's definition of done).

Covers the five things S02 must prove before any measured run: the self-time
identity (nesting), the thread/task separation (concurrent tasks and the
``asyncio.to_thread`` crossing), descriptor-identity restore for every patch kind,
the two-clock verdict, and the per-row coalescing that keeps a 7.1 M-row run inside
the worker's 5 GiB limit. It also pins the row-count hooks and the presence of the
seams T2.3 §4.2 requires.

No container, no database, no pipeline import: it imports ``worker_probe`` and
``probe_recorder`` only (plus the standard library), so it runs anywhere Python
does — including a developer's Windows host, which has no ``/proc`` and no
``CLOCK_MONOTONIC_RAW``.

    python .ai/audit/pipeline_report_02/t2.4/shim/test_span_model.py

Exit codes: 0 pass, 1 an assertion failed (traceback on stderr).

UNVERIFIED: that this exercises the same code path the container takes. The
descriptor-install path is exercised against a synthetic module, not against
``mkobi`` (which is not importable on a host without the project's venv), so a
seam whose real attribute name differs from the table would pass here and fail
only at activation in the image.
"""

from __future__ import annotations

import asyncio
import inspect
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import worker_probe  # noqa: E402
from probe_recorder import Recorder  # noqa: E402


def new_recorder() -> worker_probe.SpanRecorder:
    return worker_probe.SpanRecorder(
        Recorder(enabled=True),
        series_max=1000,
        series_enabled=True,
        row_seams_enabled=True,
    )


def nesting() -> str:
    rec = new_recorder()
    outer = rec._push("outer", "sync")
    time.sleep(0.02)
    inner = rec._push("inner", "sync")
    time.sleep(0.03)
    rec._pop(inner, 3, False)
    time.sleep(0.01)
    rec._pop(outer, 0, False)
    tot = rec.totals
    assert tot["inner"].self_wall_total > 0.02, tot["inner"].self_wall_total
    assert tot["outer"].self_wall_total > 0.02, tot["outer"].self_wall_total
    assert tot["outer"].self_wall_total < tot["outer"].wall_total
    assert (
        abs(
            tot["outer"].self_wall_total
            - (tot["outer"].wall_total - tot["inner"].wall_total)
        )
        < 1e-6
    )
    assert tot["outer"].negative_self == 0
    assert tot["inner"].parents == {"outer"}
    assert tot["inner"].rows_total == 3
    # The recorder is the vendored one and its summary keeps Task 1's shape.
    assert set(rec.base.summary()["inner"]) == {
        "calls",
        "wall_total_s",
        "wall_mean_s",
        "wall_max_s",
        "cpu_total_s",
        "cpu_max_s",
        "rows_total",
    }
    return "nesting ok"


async def concurrent_tasks() -> str:
    rec = new_recorder()

    async def worker(label: str) -> None:
        frame = rec._push_async(label)
        await asyncio.sleep(0.03)
        rec._pop(frame, 0, False)

    await asyncio.gather(worker("a"), worker("b"))
    for name in ("a", "b"):
        self_wall = rec.totals[name].self_wall_total
        assert 0.02 < self_wall < 0.05, (name, self_wall)
        assert rec.totals[name].stacks == {"task"}
        assert rec.totals[name].negative_self == 0
    return "concurrent tasks ok"


async def to_thread_crossing() -> str:
    rec = new_recorder()

    def threaded() -> None:
        frame = rec._push("threaded", "sync")
        time.sleep(0.03)
        rec._pop(frame, 0, False)

    frame = rec._push_async("awaiting")
    await asyncio.to_thread(threaded)
    rec._pop(frame, 0, False)

    thread_total = rec.totals["threaded"]
    task_total = rec.totals["awaiting"]
    assert thread_total.parents == {""}, thread_total.parents
    assert thread_total.stacks == {"sync"}
    assert task_total.parents == {""}
    assert task_total.self_wall_total >= 0.02, task_total.self_wall_total
    return "to_thread crossing ok"


def descriptor_restore() -> str:
    module = types.ModuleType("selftest_target")

    class Owner:
        def method(self) -> str:
            return "m"

        @staticmethod
        def sm() -> str:
            return "s"

        @classmethod
        def cm(cls) -> str:
            return "c"

        def _validate_aggregates(self, aggregates) -> None:
            return None

        async def _validate_graphs_exist(self, graph_ids=None, dashboard_id=None) -> None:
            return None

    module.Owner = Owner
    module._canonicalize_dims = lambda data: data
    sys.modules["selftest_target"] = module

    names = ("method", "sm", "cm", "_validate_aggregates", "_validate_graphs_exist")
    before = {name: inspect.getattr_static(Owner, name) for name in names}
    before_fn = inspect.getattr_static(module, "_canonicalize_dims")
    rec = new_recorder()
    ledger = [
        worker_probe._install_one("selftest_target", f"Owner.{name}", name, "", rec)
        for name in names
    ] + [
        worker_probe._install_one(
            "selftest_target", "_canonicalize_dims", "canonicalize_dims", "one", rec
        )
    ]
    for name in names:
        assert inspect.getattr_static(Owner, name) is not before[name]
    assert Owner.sm() == "s"
    assert Owner.cm() == "c"
    assert Owner().method() == "m"
    assert Owner()._validate_aggregates([1, 2, 3]) is None
    assert asyncio.run(Owner()._validate_graphs_exist({"a", "b"})) is None
    assert module._canonicalize_dims({"a": 1}) == {"a": 1}
    worker_probe.restore(ledger)
    for name, stored in before.items():
        assert inspect.getattr_static(Owner, name) is stored, name
    assert inspect.getattr_static(module, "_canonicalize_dims") is before_fn
    assert rec.totals["_validate_aggregates"].calls == 1
    assert rec.totals["_validate_graphs_exist"].stacks == {"task"}
    assert rec.totals["canonicalize_dims"].calls == 1
    return "descriptor restore ok"


def hooks() -> str:
    """The row-count hooks and the seam table T2.3 §4.2 depends on."""
    assert worker_probe._rows_of("args1", (object(), [1, 2, 3]), {}) == 3
    assert worker_probe._rows_of("args2", (object(), "uuid", [1] * 8000), {}) == 8000
    assert worker_probe._rows_of("graphs", (object(),), {"graph_ids": {1, 2, 3}}) == 3
    assert worker_probe._rows_of("graphs", (object(), frozenset({1})), {}) == 1
    assert worker_probe._rows_of("one", (), {}) == 1
    assert worker_probe._rows_of("", ("x",), {}) == 0
    labels = {row[2] for row in worker_probe.SEAMS}
    for required in (
        "validate_aggregates",
        "validate_graphs_exist",
        "canonicalize_dims",
        "r_decode",
        "db.commit",
    ):
        assert required in labels, required
    # D1: the reader partition must be present, or no F18 verdict exists.
    for required in ("r_rows", "r_cov", "r_pair", "r_mdef"):
        assert required in labels, required
        assert required in worker_probe.ROW_SEAMS, required
    assert "canonicalize_dims" in worker_probe.ROW_SEAMS
    assert worker_probe.READER_HOP[2] == "r_hop"
    return "hooks and seam table ok"


def timebase() -> str:
    rec = new_recorder()
    frame = rec._push("spanned", "sync")
    time.sleep(0.01)
    rec._pop(frame, 0, False)
    real = rec.timebase()
    if worker_probe._RAW_CLOCK is None:
        # No CLOCK_MONOTONIC_RAW: the ratio must not be asserted, and the run is
        # not flagged on a clock we cannot read.
        assert real["available"] is False and real["ratio"] is None, real
        assert real["suspect"] is False, real
        detail = "unavailable on this platform"
    else:
        assert real["available"] is True, real
        assert 0.99 <= real["ratio"] <= 1.01, real
        assert real["suspect"] is False, real
        detail = f"real ratio={real['ratio']}"

    # A 4.7 % slow monotonic clock is exactly the WSL failure mode (t2.3b P10).
    # Windows has no CLOCK_MONOTONIC_RAW, so the platform capability and the
    # clock reading are both injected for this branch only.
    saved_clock = worker_probe._RAW_CLOCK
    worker_probe._RAW_CLOCK = 1
    try:

        def measured(recorder: worker_probe.SpanRecorder, factor: float) -> dict:
            state = {"t": 1000.0}
            recorder._raw_now = lambda: state["t"]  # type: ignore[method-assign]
            # The chain needs a start anchor, exactly as activate() takes one.
            recorder._anchor(time.perf_counter())
            frame = recorder._push("publication", "sync")
            time.sleep(0.06)
            wall = time.perf_counter() - frame.wall0
            state["t"] = 1000.0 + wall * factor
            recorder._pop(frame, 0, False)
            return recorder.timebase()

        slow = measured(new_recorder(), 1.047)
        assert slow["available"] is True, slow
        assert slow["count"] >= 1, slow
        assert slow["ratio"] is not None and slow["ratio"] > 1.04, slow
        assert slow["suspect"] is True, slow
        assert "publication" in slow["spans_out_of_band"], slow

        fine = measured(new_recorder(), 1.001)
        assert fine["suspect"] is False, fine
        assert fine["spans_out_of_band"] == [], fine
    finally:
        worker_probe._RAW_CLOCK = saved_clock
    return f"timebase ok ({detail}; 1.047 flagged, 1.001 clear)"


def raw_sampling() -> str:
    """RAW is a syscall: the policy must keep it off the row-level seams."""
    assert worker_probe.RAW_SAMPLE_EVERY == 256
    assert worker_probe.RAW_LONG_SPAN_S == 0.25
    rec = new_recorder()
    sampled = sum(1 for _ in range(1000) if rec._should_sample())
    # 0, 256, 512, 768 — four RAW reads per 1,000 spans, not 1,000.
    assert sampled == 4, sampled
    assert rec._span_seq == 1000, rec._span_seq

    # A long span anchors even when it was not sampled: 12 spans around a
    # 300 ms sleep must leave the chain with at least one interval.
    saved = worker_probe._RAW_CLOCK
    worker_probe._RAW_CLOCK = 1
    try:
        state = {"t": 5000.0}

        def fake() -> float:
            state["t"] += 0.0001
            return state["t"]

        long = new_recorder()
        long._raw_now = fake  # type: ignore[method-assign]
        long._raw_reads = 0
        long._anchor(time.perf_counter())
        frame = long._push("long_span", "sync")
        time.sleep(0.3)
        long._pop(frame, 0, False)
        assert long._interval_count >= 1, long._interval_count
    finally:
        worker_probe._RAW_CLOCK = saved
    return "raw sampling policy ok (4 reads per 1000 spans; long span anchors)"


def memory_bound() -> str:
    """Per-row seams are coalesced, so a 7.1 M-row run cannot grow the recorder."""
    rec = worker_probe.SpanRecorder(
        Recorder(enabled=True), series_max=10, series_enabled=True, row_seams_enabled=True
    )
    for _ in range(50):
        frame = rec._push("r_rows", "sync")
        rec._pop(frame, 1, False)
    assert "r_rows" not in rec.base.samples, "per-row seam leaked into REC"
    assert rec.totals["r_rows"].calls == 50
    assert rec.totals["r_rows"].rows_total == 50
    assert rec.totals["r_rows"].wall_total >= 0.0
    return "per-row coalescing ok"


def path_classes() -> str:
    """The F19/V-d class detector: admissible, inadmissible and invisible paths."""
    import tempfile

    root = Path(tempfile.mkdtemp(prefix="t24-pathclass-"))
    local_dir = root / "probe_code"
    host_dir = root / "hostbind"
    local_dir.mkdir()
    host_dir.mkdir()
    (local_dir / "worker_probe.py").write_text("x", encoding="utf-8")

    table = [
        (str(host_dir), "9p"),
        (str(local_dir), "overlay"),
        (str(root), "ext4"),
    ]
    clean = worker_probe._path_class("probe_code", str(local_dir), table)
    assert clean["fstype"] == "overlay", clean
    assert clean["admissible"] is True, clean
    assert isinstance(clean["st_dev"], int), clean

    bad = worker_probe._path_class("probe_code", str(host_dir), table)
    assert bad["fstype"] == "9p", bad
    assert bad["admissible"] is False, bad

    unknown = worker_probe._path_class("probe_code", None, table)
    assert unknown["exists"] is False and unknown["admissible"] is None, unknown

    missing = worker_probe._path_class(
        "probe_code", str(root / "nope"), table
    )
    assert missing["exists"] is False, missing

    # Every class the invariant refuses must be refused, and every admitted class
    # admitted: the sets are the assertion, not a spot check. ``ext2/ext3`` is the
    # name libc's ``stat -f -c %T`` gives the whole ext family, so an ext4 volume
    # reports it and must be admissible.
    assert set(worker_probe.ADMISSIBLE_FSTYPES) == {
        "overlay",
        "overlayfs",
        "ext4",
        "ext2/ext3",
        "tmpfs",
    }, worker_probe.ADMISSIBLE_FSTYPES
    for refused in ("9p", "drvfs", "v9fs", "cifs", "fuse.virtiofs"):
        assert refused not in worker_probe.ADMISSIBLE_FSTYPES, refused

    # The document block names the probe's own code root even when the platform
    # has no mountinfo: it must report `unknown`, never a pass.
    block = worker_probe._path_classes()
    assert block["verdict"] in {"clean", "unknown", "inadmissible"}, block
    assert set(block["paths"]) == set(worker_probe.PATH_CLASS_LABELS), block["paths"]
    assert "probe_code" in block["paths"], block["paths"]
    return f"path classes ok (verdict here: {block['verdict']})"


def row_counter() -> str:
    """F14a: 1,000 row-seam calls must count exactly and sample at most 16."""
    if "row_counter_target" not in sys.modules:
        module = types.ModuleType("row_counter_target")
        module.calls = 0
        module.inner_calls = 0

        def inner() -> None:
            module.inner_calls += 1

        def seam() -> None:
            module.calls += 1
            # Attribute lookup, so the installed wrapper is what runs.
            module.inner()

        module.inner = inner
        module.seam = seam
        sys.modules["row_counter_target"] = module
    module = sys.modules["row_counter_target"]
    module.calls = 0
    module.inner_calls = 0
    rec = new_recorder()
    ledger = [
        worker_probe._install_one(
            "row_counter_target", "seam", "r_rows", "one", rec
        ),
        worker_probe._install_one(
            "row_counter_target", "inner", "r_mdef", "one", rec
        ),
    ]
    try:
        for _ in range(1000):
            module.seam()
    finally:
        worker_probe.restore(ledger)
    total = rec.totals["r_rows"]
    inner = rec.totals["r_mdef"]
    assert module.calls == 1000, module.calls
    assert module.inner_calls == 1000, module.inner_calls
    assert total.calls == 1000, total.calls
    assert total.rows_total == 1000, total.rows_total
    assert inner.calls == 1000, inner.calls
    assert len(total.samples_us) <= 16, len(total.samples_us)
    assert len(total.samples_us) >= 15, len(total.samples_us)
    assert total.stacks == {"row-counter"}, total.stacks
    assert "r_rows" not in rec.base.samples, "row seam leaked into REC"
    assert rec.row_seam_calls == 2000, rec.row_seam_calls
    # Nested row seams still credit the outer one: the outer's self time is its
    # wall minus the inner's wall, and nothing goes negative.
    assert total.negative_self == 0
    assert inner.negative_self == 0
    assert total.self_wall_total <= total.wall_total + 1e-9
    attributed = total.wall_total - total.self_wall_total
    assert attributed > 0.5 * inner.wall_total, (attributed, inner.wall_total)
    # Inert mode returns the original's value and records nothing.
    inert = new_recorder()
    inert.enabled = False
    ledger = [
        worker_probe._install_one("row_counter_target", "seam", "r_cov", "one", inert)
    ]
    try:
        module.calls = 0
        module.seam()
        module.seam()
    finally:
        worker_probe.restore(ledger)
    assert module.calls == 2, module.calls
    assert "r_cov" not in inert.totals, inert.totals
    assert inert.row_seam_calls == 0, inert.row_seam_calls
    return (
        f"row counter ok (1000 outer + 1000 inner, {len(total.samples_us)} samples, "
        f"outer self {total.self_wall_total * 1e6:.1f} us, inner {inner.wall_total * 1e6:.1f} us)"
    )


async def reader_tree() -> str:
    """D1: the reader subtree closes across ``asyncio.to_thread``.

    The chain is the plan's: ``rec`` → {``r_hop``, ``r_body`` → ``r_decode`` →
    ``r_rows`` → ``r_cov`` → ``r_pair`` → ``r_mdef``}. The reader runs on a
    non-main thread, so this asserts the one thing the old 17-seam build could
    not do: the reader's nodes attach to the *loop* frame that awaited them.
    """
    module = types.ModuleType("hop_target")
    module.calls = 0
    module.rows = 0

    def metrics_definition() -> dict:
        time.sleep(0.0005)
        return {}

    def _pairing(measures: tuple) -> tuple:
        time.sleep(0.0005)
        module.metrics_definition()
        return ()

    def _stored_coverage(row: dict, measures: tuple) -> dict:
        time.sleep(0.0005)
        module._pairing(measures)
        return {}

    def aggregate_record(row: dict, dimensions: tuple, measures: tuple) -> dict:
        time.sleep(0.0005)
        module._stored_coverage(row, measures)
        return row

    def next_chunk(iterator) -> bool:
        module.calls += 1
        return next(iterator)

    def read_chunks() -> object:
        while True:
            for _ in range(3):
                module.aggregate_record({}, (), ())
                module.rows += 1
            yield True

    module.next_chunk = next_chunk
    module.read_chunks = read_chunks
    module.metrics_definition = metrics_definition
    module._pairing = _pairing
    module._stored_coverage = _stored_coverage
    module.aggregate_record = aggregate_record
    sys.modules["hop_target"] = module

    rec = new_recorder()
    ledger = [
        worker_probe._install_one("hop_target", "aggregate_record", "r_rows", "one", rec),
        worker_probe._install_one("hop_target", "_stored_coverage", "r_cov", "one", rec),
        worker_probe._install_one("hop_target", "_pairing", "r_pair", "one", rec),
        worker_probe._install_one("hop_target", "metrics_definition", "r_mdef", "one", rec),
        worker_probe._install_one("hop_target", "read_chunks", "r_decode", "", rec),
    ]
    saved_hop = worker_probe.READER_HOP
    worker_probe.READER_HOP = ("hop_target", "next_chunk", "r_hop")
    try:
        ledger.extend(worker_probe._install_reader_hop(rec))
        iterator = module.read_chunks()
        outer = rec._push_async("store_prepared")
        assert await asyncio.to_thread(module.next_chunk, iterator) is True
        # A non-reader to_thread call must be forwarded untouched.
        assert await asyncio.to_thread(lambda: 42) == 42
        # The preparation-side ``_pairing`` call is a different unit of work: it
        # must not join the reader node, or r_pair would have two parents.
        stray_frame, _stray = rec._enter_row("r_pair")
        rec._exit_row(stray_frame, 0.001, 1, False)
        rec._pop(outer, 0, False)
        close = getattr(iterator, "close", None)
        if close is not None:
            close()
    finally:
        worker_probe.READER_HOP = saved_hop
        worker_probe.restore(ledger)

    totals = rec.totals
    assert totals["rec"].calls == 1, totals["rec"].calls
    assert totals["r_hop"].calls == 1, totals["r_hop"].calls
    assert totals["r_body"].calls == 1, totals["r_body"].calls
    assert totals["r_rows"].calls == 3, totals["r_rows"].calls
    assert totals["r_rows"].rows_total == 3, totals["r_rows"].rows_total
    # The chain of parents is explicit and single-valued: a single-parent tree.
    assert totals["rec"].parents == {"store_prepared"}, totals["rec"].parents
    assert totals["r_hop"].parents == {"rec"}, totals["r_hop"].parents
    assert totals["r_body"].parents == {"rec"}, totals["r_body"].parents
    assert totals["r_decode.items"].parents == {"r_body"}, totals[
        "r_decode.items"
    ].parents
    assert totals["r_rows"].parents == {"r_decode.items"}, totals["r_rows"].parents
    assert totals["r_cov"].parents == {"r_rows"}, totals["r_cov"].parents
    assert totals["r_pair"].parents == {"r_cov"}, totals["r_pair"].parents
    assert totals["r_pair_other"].calls == 1, totals["r_pair_other"].calls
    assert totals["r_pair_other"].parents == {""}, totals["r_pair_other"].parents
    assert totals["r_mdef"].parents == {"r_pair"}, totals["r_mdef"].parents
    # Every level closes: children never exceed their parent, and the residual
    # left at each level is the parent's self time.
    for parent, children in (
        ("rec", ("r_hop", "r_body")),
        ("r_body", ("r_decode.items",)),
        ("r_decode.items", ("r_rows",)),
        ("r_rows", ("r_cov",)),
        ("r_cov", ("r_pair",)),
        ("r_pair", ("r_mdef",)),
    ):
        child_sum = sum(totals[name].wall_total for name in children)
        parent_wall = totals[parent].wall_total
        residual = parent_wall - child_sum
        assert residual >= -1e-9, (parent, residual)
        assert abs(totals[parent].self_wall_total - max(0.0, residual)) < 1e-6, parent
    for name in totals:
        assert totals[name].negative_self == 0, name
    return (
        f"reader tree ok (rec {totals['rec'].wall_total * 1e3:.2f} ms, "
        f"hop {totals['r_hop'].wall_total * 1e3:.3f} ms, "
        f"body {totals['r_body'].wall_total * 1e3:.2f} ms, "
        f"rows {totals['r_rows'].wall_total * 1e3:.2f} ms)"
    )


def main() -> None:
    print(nesting())
    asyncio.run(concurrent_tasks())
    print("concurrent tasks ok")
    asyncio.run(to_thread_crossing())
    print("to_thread crossing ok")
    print(descriptor_restore())
    print(hooks())
    print(timebase())
    print(raw_sampling())
    print(memory_bound())
    print(row_counter())
    asyncio.run(reader_tree())
    print("reader tree ok")
    print(path_classes())


if __name__ == "__main__":
    main()
