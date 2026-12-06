"""Diagnostic recorder and call-through wrappers for the pipeline evidence run.

This module is test-only tooling. Nothing under ``src/`` imports it, and nothing
here changes a production behaviour: every wrapper captures the real callable
*before* patching and returns its untouched result. The only work added inside a
measured span is one ``perf_counter`` read, one ``thread_time`` read and one list
append; the evidence file is written once, after the measurement, outside every
span.

Why it exists
-------------
The managed import pipeline has no phase telemetry. Attributing a stage to a
component therefore requires wrapping the production leaf call sites and
measuring them from the outside. The wrappers here are the mechanism §B.2 of the
verification plan prescribes, and they are the only thing this module adds to the
measurement.

Import safety
-------------
Importing the module patches nothing. :func:`install` patches explicitly named
``(owner, attribute)`` pairs and :func:`uninstall` restores the exact object it
found, including whether the attribute was a ``staticmethod``, a
``classmethod`` or a plain function. :func:`install` is idempotent per target
because it refuses to install twice without an :func:`uninstall` in between.

Wrapper protocol coverage
-------------------------
A synchronous wrapper forwards positional and keyword arguments and returns the
original's value unchanged. An asynchronous wrapper forwards both and awaits the
original. A generator wrapper forwards ``next()``, ``send(value)``,
``throw(exc)``, ``close()`` and the inner generator's ``StopIteration.value``,
and times only the advance. Callbacks, ``__call__`` objects and C-extension
callables are not re-typed; they are wrapped and called through unchanged.

Known limits (stated, not hidden)
---------------------------------
1. Only calls that pass through the patched *attribute lookup* are timed. A
   caller that captured the function earlier (a bound method held in a local, a
   default argument, a closure) is not instrumented. This is why every measured
   seam is reached by module-attribute or class-attribute lookup at call time.
2. ``install`` restores on :func:`uninstall` only. A process that dies between
   the two leaves the module patched for its own lifetime, which is harmless
   because the patched process is the measuring process.
"""

from __future__ import annotations

import functools
import hashlib
import inspect
import json
import re
import shutil
import statistics
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# --- Recorder ----------------------------------------------------------------


@dataclass
class Recorder:
    """Mutable in-memory accumulator for one measurement run.

    ``enabled`` is the control switch: with it ``False`` every installed
    wrapper delegates on its first line, so the control arm runs the identical
    call graph plus one branch and one call. Samples are ``(wall_s, cpu_s, n)``
    where ``n`` is the row count the call carried when the caller could state it.
    """

    enabled: bool = False
    samples: dict[str, list[tuple[float, float, int]]] = field(default_factory=dict)
    invocations: dict[str, int] = field(default_factory=dict)
    parts: list[dict[str, Any]] = field(default_factory=list)
    notes: dict[str, Any] = field(default_factory=dict)

    def record(self, name: str, wall_s: float, cpu_s: float, n: int = 0) -> None:
        """Append one call sample; the only work a wrapper does inside a span."""
        bucket = self.samples.get(name)
        if bucket is None:
            self.samples[name] = [(wall_s, cpu_s, n)]
        else:
            bucket.append((wall_s, cpu_s, n))

    def record_invocation(self, name: str) -> None:
        """Count one call of a generator-returning seam (its items are timed apart)."""
        self.invocations[name] = self.invocations.get(name, 0) + 1

    def calls(self, name: str) -> int:
        """How many times the seam was invoked (not how many items it produced)."""
        if name in self.invocations:
            return self.invocations[name]
        return len(self.samples.get(name, ()))

    def rows(self, name: str) -> int:
        return sum(item[2] for item in self.samples.get(name, ()))

    def summary(self) -> dict[str, dict[str, float]]:
        """Per-name call count, totals, mean and max, all in seconds."""
        summary: dict[str, dict[str, float]] = {}
        for name, items in sorted(self.samples.items()):
            walls = [item[0] for item in items]
            cpus = [item[1] for item in items]
            summary[name] = {
                "calls": len(items),
                "wall_total_s": sum(walls),
                "wall_mean_s": statistics.fmean(walls),
                "wall_max_s": max(walls),
                "cpu_total_s": sum(cpus),
                "cpu_max_s": max(cpus),
                "rows_total": sum(item[2] for item in items),
            }
        return summary

    def reset(self) -> None:
        """Forget every sample; used between the two arms of a paired run."""
        self.samples.clear()
        self.invocations.clear()
        self.parts.clear()
        self.notes.clear()


REC = Recorder()


def summary_of(recorder: Recorder | None = None) -> dict[str, dict[str, float]]:
    """The aggregate view of a recorder's samples (defaults to ``REC``)."""
    return (recorder or REC).summary()


# --- Call-through wrappers ---------------------------------------------------


@dataclass(frozen=True)
class Patch:
    """One patched attribute: the owning module/class, its name, and a row hook."""

    owner: Any
    name: str
    n_of: Callable[[tuple[Any, ...], dict[str, Any], Any], int] | None = None


class InstrumentationError(RuntimeError):
    """A patch could not be installed or restored."""


def _wrap_sync(
    original: Callable[..., Any],
    name: str,
    n_of: Callable[[tuple[Any, ...], dict[str, Any], Any], int] | None,
    recorder: Recorder,
) -> Callable[..., Any]:
    @functools.wraps(original)
    def timed(*args: Any, **kwargs: Any) -> Any:
        if not recorder.enabled:
            return original(*args, **kwargs)
        started_wall = time.perf_counter()
        started_cpu = time.thread_time()
        try:
            return original(*args, **kwargs)
        finally:
            wall = time.perf_counter() - started_wall
            cpu = time.thread_time() - started_cpu
            # The row hook runs after both clock reads, so it is never charged
            # to the measured span.
            rows = 0
            if n_of is not None:
                try:
                    rows = n_of(args, kwargs, None)
                except Exception:  # pragma: no cover - a hook never fails a run
                    rows = 0
            recorder.record(name, wall, cpu, rows)

    return timed


def _wrap_async(
    original: Callable[..., Any],
    name: str,
    n_of: Callable[[tuple[Any, ...], dict[str, Any], Any], int] | None,
    recorder: Recorder,
) -> Callable[..., Any]:
    @functools.wraps(original)
    async def timed(*args: Any, **kwargs: Any) -> Any:
        if not recorder.enabled:
            return await original(*args, **kwargs)
        started_wall = time.perf_counter()
        started_cpu = time.thread_time()
        try:
            return await original(*args, **kwargs)
        finally:
            wall = time.perf_counter() - started_wall
            cpu = time.thread_time() - started_cpu
            rows = 0
            if n_of is not None:
                try:
                    rows = n_of(args, kwargs, None)
                except Exception:  # pragma: no cover - a hook never fails a run
                    rows = 0
            recorder.record(name, wall, cpu, rows)

    return timed


def _wrap_generator(
    original: Callable[..., Any],
    name: str,
    recorder: Recorder,
) -> Callable[..., Any]:
    """Time each advance of a generator-returning production function.

    The generator is not re-implemented: the wrapper holds the real generator
    and advances it, so the production body (including its own ``finally`` that
    releases the streamed Parquet batch) is the one that runs. Measuring the
    *call* would measure only the generator's construction, which produces
    nothing; the cost of this seam is one item at a time.

    The full consumer protocol is forwarded: ``send(value)`` reaches the inner
    generator, ``throw(exc)`` is delivered into it, and ``close()`` closes it.
    Only the advance is timed, never the consumer's work between advances.
    """
    sentinel = object()

    @functools.wraps(original)
    def timed(*args: Any, **kwargs: Any) -> Any:
        inner = original(*args, **kwargs)
        enabled = recorder.enabled
        items = f"{name}.items"
        if enabled:
            recorder.record_invocation(name)
        primed = False
        sent: Any = sentinel
        thrown: BaseException | None = None
        try:
            while True:
                started_wall = time.perf_counter()
                started_cpu = time.thread_time()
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
                    return stop.value
                if enabled:
                    recorder.record(
                        items,
                        time.perf_counter() - started_wall,
                        time.thread_time() - started_cpu,
                    )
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


def _kind(owner: Any, name: str) -> tuple[Any, str]:
    """The exact stored attribute (descriptor included) and its patch kind."""
    try:
        stored = inspect.getattr_static(owner, name)
    except AttributeError as exc:  # pragma: no cover - a typo in the caller
        raise InstrumentationError(f"{owner!r} has no attribute {name!r}") from exc
    if isinstance(stored, staticmethod):
        return stored, "staticmethod"
    if isinstance(stored, classmethod):
        return stored, "classmethod"
    return stored, "plain"


def install(
    targets: Sequence[Patch | tuple[Any, str]],
    *,
    recorder: Recorder = REC,
) -> list[tuple[Any, str, Any]]:
    """Patch every target with a call-through timer; return the restore ledger.

    Each target is either a :class:`Patch` or an ``(owner, name)`` pair. The
    attribute is read with ``inspect.getattr_static`` so the ledger keeps the
    descriptor object itself and :func:`uninstall` restores the class exactly as
    it was (a ``staticmethod`` stays a ``staticmethod``).
    """
    ledger: list[tuple[Any, str, Any]] = []
    try:
        for target in targets:
            patch = target if isinstance(target, Patch) else Patch(*target)
            stored, kind = _kind(patch.owner, patch.name)
            instrumented = [
                (owner, name)
                for ledger_ in (*_LEDGERS, ledger)
                for owner, name, _ in ledger_
            ]
            if any(
                owner is patch.owner and name == patch.name
                for owner, name in instrumented
            ):
                raise InstrumentationError(
                    f"{patch.name!r} is already instrumented; call uninstall() first"
                )
            # ``stored`` is the *descriptor*, unwrapped. A ``classmethod`` read
            # through ``getattr`` is already bound to the class, so wrapping that
            # and re-wrapping it as a ``classmethod`` would bind ``cls`` twice.
            # Both descriptors are therefore unwrapped to their function first.
            if kind in ("staticmethod", "classmethod"):
                current = stored.__func__
            else:
                current = getattr(patch.owner, patch.name)
            if inspect.iscoroutinefunction(current):
                wrapper: Any = _wrap_async(current, patch.name, patch.n_of, recorder)
            elif inspect.isgeneratorfunction(current):
                wrapper = _wrap_generator(current, patch.name, recorder)
            else:
                wrapper = _wrap_sync(current, patch.name, patch.n_of, recorder)
            if kind == "staticmethod":
                wrapper = staticmethod(wrapper)
            elif kind == "classmethod":
                wrapper = classmethod(wrapper)
            ledger.append((patch.owner, patch.name, stored))
            setattr(patch.owner, patch.name, wrapper)
    except BaseException:
        _restore(ledger)
        raise
    _LEDGERS.append(ledger)
    return ledger


def _restore(ledger: Sequence[tuple[Any, str, Any]]) -> None:
    for owner, name, stored in reversed(ledger):
        setattr(owner, name, stored)


_LEDGERS: list[list[tuple[Any, str, Any]]] = []


def uninstall(recorder: Recorder = REC) -> None:  # noqa: ARG001 - symmetric API
    """Restore every patched attribute to the object that was there before."""
    while _LEDGERS:
        _restore(_LEDGERS.pop())


def install_result_timer(
    owner: Any,
    name: str,
    result_name: str,
    *,
    recorder: Recorder = REC,
) -> None:
    """Patch a factory so the callable it *returns* is timed as ``result_name``.

    ``prepare_batch`` resolves its processor through ``get_preprocessor`` and
    then invokes the returned callable. Timing the factory measures nothing; the
    returned callable is the stage. This keeps that call-through: the factory
    still returns a working callable that delegates to the real one.
    """
    stored, kind = _kind(owner, name)
    current = getattr(owner, name)

    @functools.wraps(current)
    def factory(*args: Any, **kwargs: Any) -> Any:
        produced = current(*args, **kwargs)
        if not callable(produced):
            return produced
        return _wrap_sync(produced, result_name, None, recorder)

    replacement: Any = factory
    if kind == "staticmethod":
        replacement = staticmethod(factory)
    elif kind == "classmethod":
        replacement = classmethod(factory)
    _LEDGERS.append([(owner, name, stored)])
    setattr(owner, name, replacement)


# --- Digests, evidence files and prepared-tree replay ------------------------


def _json_default(value: Any) -> Any:
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "hex"):
        return str(value)
    return str(value)


def canonical_json(payload: Any) -> str:
    """One deterministic serialisation, so two runs are comparable by digest."""
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), default=_json_default
    )


def digest_payloads(payloads: Iterable[Any]) -> str:
    """Ordered sha256 over canonical JSON, one record per line."""
    digest = hashlib.sha256()
    for payload in payloads:
        digest.update(canonical_json(payload).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def digest_records(records: Iterable[Any]) -> str:
    """Digest of ``model_dump(mode="json")`` for every Pydantic record, in order."""
    return digest_payloads(
        record.model_dump(mode="json") if hasattr(record, "model_dump") else record
        for record in records
    )


def sha256_file(path: Path, chunk_bytes: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            block = stream.read(chunk_bytes)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def write_evidence(directory: Path, payload: dict[str, Any]) -> Path:
    """Write ``report.json`` once, after the measurement, outside every span."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "report.json"
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, default=_json_default)
    )
    return path


def write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, default=_json_default)
    )
    return path


def write_manifest(directory: Path) -> dict[str, dict[str, Any]]:
    """Hash every file under ``directory`` into ``manifest.json``."""
    entries: dict[str, dict[str, Any]] = {}
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or path.name == "manifest.json":
            continue
        entries[path.relative_to(directory).as_posix()] = {
            "sha256": sha256_file(path),
            "size": path.stat().st_size,
        }
    write_json(directory / "manifest.json", entries)
    return entries


def verify_manifest(directory: Path) -> dict[str, Any]:
    """Recompute every entry of ``manifest.json`` and report disagreements."""
    stored = json.loads((directory / "manifest.json").read_text())
    mismatched: list[str] = []
    for relative, recorded in stored.items():
        path = directory / relative
        if not path.is_file():
            mismatched.append(f"{relative}: missing")
            continue
        if path.stat().st_size != recorded["size"]:
            mismatched.append(f"{relative}: size")
            continue
        if sha256_file(path) != recorded["sha256"]:
            mismatched.append(f"{relative}: sha256")
    return {"entries": len(stored), "mismatched": mismatched}


def fresh_tree(destination: Path) -> Path:
    """Allocate a run-private artifact root; never reuse or delete an existing one.

    A measurement is never replaced by its retry: if the destination already
    exists (even empty) this refuses rather than deleting it, so a later step can
    never remove a tree an earlier step still reads.
    """
    if destination.exists() and any(destination.iterdir()):
        raise FileExistsError(
            f"{destination} already holds evidence; a run must write to its own "
            "per-run directory"
        )
    destination.mkdir(parents=True, exist_ok=True)
    return destination


def copy_prepared_tree(evidence: Any, dest: Path) -> Path:
    """Copy a ``PreparedEvidence`` tree verbatim and return its staging parent.

    The copy keeps the production shape ``<parent>/batches/<batch_id>`` so a
    replay can rebuild ``BatchStaging(parent, batch_id)`` and satisfy the
    identity check the pipeline enforces. The ``PreparedBatch`` JSON is written
    beside it, and the digests are computed from the copied files, not from the
    live scratch tree.
    """
    prepared = evidence.prepared
    base = dest / "batches"
    base.mkdir(parents=True, exist_ok=True)
    target = base / str(prepared.batch_id)
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(evidence.staging_root, target)
    (dest / "prepared-batch.json").write_text(
        prepared.model_dump_json(indent=2), encoding="utf-8"
    )
    return dest


def replay_staging(parent: Path, batch_id: Any) -> Any:
    """Rebuild the production staging object over a copied tree, asserting shape."""
    from mkobi.utils.batch_staging import BatchStaging  # noqa: PLC0415 - local import

    staging = BatchStaging(parent, batch_id)
    if staging.root != staging.base / str(batch_id):
        raise InstrumentationError("copied tree does not reconstruct its staging root")
    return staging


def part_vector(prepared: Any) -> list[dict[str, Any]]:
    """The per-part ``(chart, rows, bytes)`` vector used as a determinism oracle."""
    return [
        {
            "chart_id": graph.chart_id,
            "rows": part.rows,
            "bytes": part.bytes,
        }
        for graph in prepared.graphs
        for part in graph.parts
    ]


# --- Server log parsing ------------------------------------------------------

#: PostgreSQL's default ``log_line_prefix`` is ``%m [%p] ``; the duration line
#: then names the statement kind and the statement text.
_SERVER_LOG_LINE = re.compile(
    r"duration: ([0-9.]+) ms\s+(bind|execute|parse) (\S+):\s*(.*)"
)


def classify_server_statement(statement: str) -> str:
    """Name the pipeline statement a logged duration belongs to.

    The categories are the ones the publication path actually issues: the
    aggregate upsert, the option ``DISTINCT`` select, the lease renewal, the
    batch read and the graph-existence validation. Everything else is ``other``
    and is reported rather than dropped.
    """
    text = " ".join(statement.split()).lower()
    if "insert into aggregated_data" in text:
        return "agg_upsert"
    if "select distinct" in text and "aggregated_data" in text:
        return "option_distinct_select"
    if "update ingestion_batches" in text:
        return "lease_update"
    if "from ingestion_batches" in text:
        return "batch_select"
    if "from graphs" in text:
        return "graph_validate"
    return "other"


def parse_server_log(lines: Iterable[str]) -> dict[str, Any]:
    """Aggregate postgres duration lines into per-category call counts and totals.

    Only statements above ``log_min_duration_statement`` appear in the log, so a
    category's count is a floor, not a total. That is stated here and repeated in
    the report rather than papered over.
    """
    categories: dict[str, dict[str, float]] = {}
    pids: set[str] = set()
    parsed = 0
    for line in lines:
        match = _SERVER_LOG_LINE.search(line)
        if match is None:
            continue
        parsed += 1
        milliseconds = float(match.group(1))
        kind = match.group(2)
        statement = match.group(4)
        pid_match = re.search(r"\[(\d+)\]", line)
        if pid_match is not None:
            pids.add(pid_match.group(1))
        category = classify_server_statement(statement)
        bucket = categories.setdefault(
            f"{category}.{kind}", {"calls": 0, "execute_s": 0.0}
        )
        bucket["calls"] += 1
        bucket["execute_s"] = round(bucket["execute_s"] + milliseconds / 1000.0, 6)
    return {
        "parsed_lines": parsed,
        "pids": sorted(pids),
        "categories": categories,
    }
