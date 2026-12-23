"""Bounded, dependency-free operational metrics and headroom signals.

This is the single bounded metrics extension approved for task 517: a
route-template request-duration histogram with status-class counters, managed
batch stage-duration observations taken from the existing
``managed_batch_stage`` events, one build-info gauge for the deployed revision,
and typed container CPU/memory headroom gauges read from the cgroup interface
where it exists.

Design boundaries:

* standard library only; no observability stack or new dependency;
* labels are bounded: the router template (never a concrete path, query string,
  user/batch identifier or per-request UUID), an allowlisted HTTP method, the
  status class (``1xx``..``5xx``) and the bounded stage-event vocabulary;
* absent readings are never rendered as zero: a family with no series is
  absent, an unreadable cgroup file is absent, and a host without cgroup
  (for example Windows) renders no container headroom series at all;
* observation is exception-safe: observability must never break the request or
  the worker transition it observes.

The internal exposition listener is the same small stdlib asyncio server shape
the queue exporter uses. The API process starts it from its lifespan and the RQ
worker starts it from its process wrapper, both on the same container-network
port. No host port is published and nginx has no route to it.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import select
import struct
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from mkobi.core.metrics_http import serve_metrics_http_client

logger = logging.getLogger(__name__)

#: Fixed request-duration bucket boundaries in seconds. The ``+Inf`` bucket is
#: implicit in the exposition. A fixed set keeps the series count bounded.
DURATION_BUCKETS_SECONDS: Final[tuple[float, ...]] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
    30.0,
)

#: Stable bounded placeholder for a request that matched no application route.
UNMATCHED_ROUTE: Final = "unmatched"
#: Bounded fallback route label used when the request-series cap is reached.
OTHER_ROUTE: Final = "other"
#: Bounded fallback method label for non-allowlisted method tokens.
OTHER_METHOD: Final = "OTHER"
HTTP_METHODS: Final[frozenset[str]] = frozenset({
    "GET",
    "POST",
    "PUT",
    "PATCH",
    "DELETE",
    "HEAD",
    "OPTIONS",
})
STATUS_CLASSES: Final[tuple[str, ...]] = ("1xx", "2xx", "3xx", "4xx", "5xx")
OTHER_STATUS_CLASS: Final = "other"

MAX_LABEL_VALUE_LENGTH: Final = 128
#: Hard bound on distinct request series in one process. Beyond this cap new
#: route labels fold into the single bounded ``other`` label.
MAX_REQUEST_SERIES: Final = 512

#: The bounded vocabulary of ``managed_batch_stage`` event names. Only values
#: in this tuple become a ``stage`` label.
MANAGED_BATCH_STAGE_EVENTS: Final[tuple[str, ...]] = (
    "member_uploaded",
    "queued",
    "claimed",
    "member_prepared",
    "preparation_completed",
    "confirmation_required",
    "confirmed",
    "finalizing_started",
    "publication_committed",
    "settled",
)
_BOUNDED_STAGES: Final[frozenset[str]] = frozenset(MANAGED_BATCH_STAGE_EVENTS)

#: Fixed 9-byte child->parent stage observation record: one byte bounded stage
#: index plus an IEEE-754 double duration in milliseconds. The record is smaller
#: than ``PIPE_BUF`` so a non-blocking pipe write is atomic.
STAGE_RECORD_STRUCT: Final[struct.Struct] = struct.Struct("<Bd")
STAGE_RECORD_SIZE: Final[int] = STAGE_RECORD_STRUCT.size
STAGE_READ_CHUNK_BYTES: Final[int] = 4096
STAGE_RELAY_JOIN_TIMEOUT_SECONDS: Final[float] = 1.0
STAGE_RELAY_POLL_SECONDS: Final[float] = 0.05

# Internal container-network listener. No host port is published and nginx has
# no route to it; the queue exporter keeps its existing 9101 listener.
DEFAULT_METRICS_LISTEN_HOST: Final = "0.0.0.0"
DEFAULT_METRICS_LISTEN_PORT: Final = 9102
HTTP_REQUEST_TIMEOUT_SECONDS: Final = 5.0
MAX_REQUEST_HEADER_LINES: Final = 32

UNKNOWN_REVISION: Final = "unknown"

# cgroup v2 is the modern unified hierarchy; v1 layouts are read as a fallback.
_CGROUP_ROOT: Final = Path("/sys/fs/cgroup")
_CGROUP_MAX_READ_BYTES: Final = 4096
# cgroup v1 reports an effectively unlimited memory ceiling as a huge number.
_V1_UNLIMITED_MEMORY_THRESHOLD: Final = 1 << 60


def normalize_route_label(route: object) -> str:
    """Return a bounded route label: the router template or ``unmatched``.

    Only a template-shaped string is accepted: a leading ``/``, no query or
    fragment delimiter, no whitespace or control characters and no longer than
    :data:`MAX_LABEL_VALUE_LENGTH`. Anything else - including the stable
    ``unmatched`` placeholder, a concrete request path passed by mistake, a
    query string or an arbitrary identifier - is folded to ``unmatched``.
    """
    if not isinstance(route, str) or not route:
        return UNMATCHED_ROUTE
    if route == UNMATCHED_ROUTE:
        return UNMATCHED_ROUTE
    if not route.startswith("/") or len(route) > MAX_LABEL_VALUE_LENGTH:
        return UNMATCHED_ROUTE
    if any(character in "?#" for character in route):
        return UNMATCHED_ROUTE
    if any(character.isspace() or ord(character) < 32 for character in route):
        return UNMATCHED_ROUTE
    return route


def normalize_method_label(method: object) -> str:
    """Return an allowlisted HTTP method label, or ``OTHER``."""
    if isinstance(method, str):
        upper = method.upper()
        if upper in HTTP_METHODS:
            return upper
    return OTHER_METHOD


def normalize_status_class(status: object) -> str:
    """Return the bounded status-class label (``1xx``..``5xx`` or ``other``)."""
    if isinstance(status, int) and not isinstance(status, bool):
        if 100 <= status <= 599:
            return f"{status // 100}xx"
    return OTHER_STATUS_CLASS


def normalize_revision_label(revision: object) -> str:
    """Return a bounded revision label value, or ``unknown`` when unusable."""
    if not isinstance(revision, str) or not revision:
        return UNKNOWN_REVISION
    if len(revision) > MAX_LABEL_VALUE_LENGTH:
        return UNKNOWN_REVISION
    if any(ord(character) < 32 for character in revision):
        return UNKNOWN_REVISION
    return revision


def escape_label_value(value: str) -> str:
    """Escape one Prometheus label value (backslash, newline and quote)."""
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


class _Histogram:
    """Fixed-bucket histogram with a cumulative bucket count."""

    __slots__ = ("_buckets", "_count", "_sum_seconds")

    def __init__(self) -> None:
        self._buckets = [0] * len(DURATION_BUCKETS_SECONDS)
        self._count = 0
        self._sum_seconds = 0.0

    def observe(self, seconds: float) -> None:
        self._count += 1
        self._sum_seconds += seconds
        for index, bound in enumerate(DURATION_BUCKETS_SECONDS):
            if seconds <= bound:
                self._buckets[index] += 1

    def snapshot(self) -> tuple[int, float, tuple[int, ...]]:
        """Return ``(count, sum_seconds, cumulative_buckets)``."""
        return self._count, self._sum_seconds, tuple(self._buckets)


@dataclass(frozen=True)
class ContainerResourceSnapshot:
    """Container memory/CPU readings, with ``None`` meaning unavailable.

    ``None`` is a typed absent reading, never zero: a host without cgroup (for
    example Windows) reports every field ``None``. Ratios are derived only when
    both operands are present and the denominator is positive.
    """

    memory_usage_bytes: int | None = None
    memory_limit_bytes: int | None = None
    cpu_total_periods: int | None = None
    cpu_throttled_periods: int | None = None

    @property
    def memory_utilization_ratio(self) -> float | None:
        """Usage divided by limit, or ``None`` when either reading is absent."""
        if self.memory_usage_bytes is None or self.memory_limit_bytes is None:
            return None
        if self.memory_limit_bytes <= 0:
            return None
        return self.memory_usage_bytes / self.memory_limit_bytes

    @property
    def cpu_throttling_ratio(self) -> float | None:
        """Throttled periods divided by total periods, or ``None``."""
        if self.cpu_total_periods is None or self.cpu_throttled_periods is None:
            return None
        if self.cpu_total_periods <= 0:
            return None
        return self.cpu_throttled_periods / self.cpu_total_periods


def _read_bounded_text(path: Path) -> str | None:
    """Read a small cgroup file, or return ``None`` when it is not readable."""
    try:
        with path.open("rb") as handle:
            data = handle.read(_CGROUP_MAX_READ_BYTES)
    except OSError:
        return None
    try:
        return data.decode("ascii").strip()
    except UnicodeDecodeError:
        return None


def _parse_non_negative_int(text: str | None) -> int | None:
    """Parse a non-negative integer; ``max``, blanks and garbage are absent."""
    if text is None:
        return None
    candidate = text.strip()
    if not candidate or candidate == "max":
        return None
    if not candidate.isdigit():
        return None
    return int(candidate)


def _parse_cpu_stat(text: str | None) -> tuple[int | None, int | None]:
    """Return ``(nr_periods, nr_throttled)`` from a cgroup ``cpu.stat``."""
    if text is None:
        return None, None
    values: dict[str, int] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        key, raw_value = parts
        if key not in {"nr_periods", "nr_throttled"}:
            continue
        if raw_value.isdigit():
            values[key] = int(raw_value)
    return values.get("nr_periods"), values.get("nr_throttled")


def _first_readable_cpu_stat(root: Path) -> str | None:
    """Read the cgroup v2 or v1 ``cpu.stat`` file when present."""
    candidates = (
        root / "cpu.stat",
        root / "cpu,cpuacct" / "cpu.stat",
        root / "cpu" / "cpu.stat",
    )
    for candidate in candidates:
        text = _read_bounded_text(candidate)
        if text is not None:
            return text
    return None


def sample_container_resources(
    cgroup_root: Path | str | None = None,
) -> ContainerResourceSnapshot:
    """Read cgroup memory usage/limit and CPU throttling where available.

    Args:
        cgroup_root: Optional cgroup filesystem root; defaults to
            ``/sys/fs/cgroup``. Tests pass a temporary directory.

    Returns:
        ContainerResourceSnapshot: Every unreadable or unsupported reading is
            ``None``, never a fabricated zero.
    """
    root = Path(cgroup_root) if cgroup_root is not None else _CGROUP_ROOT

    memory_usage = _parse_non_negative_int(_read_bounded_text(root / "memory.current"))
    if memory_usage is None:
        memory_usage = _parse_non_negative_int(
            _read_bounded_text(root / "memory" / "memory.usage_in_bytes")
        )

    memory_limit = _parse_non_negative_int(_read_bounded_text(root / "memory.max"))
    if memory_limit is None:
        v1_limit = _parse_non_negative_int(
            _read_bounded_text(root / "memory" / "memory.limit_in_bytes")
        )
        if v1_limit is not None and v1_limit < _V1_UNLIMITED_MEMORY_THRESHOLD:
            memory_limit = v1_limit

    total_periods, throttled_periods = _parse_cpu_stat(_first_readable_cpu_stat(root))
    return ContainerResourceSnapshot(
        memory_usage_bytes=memory_usage,
        memory_limit_bytes=memory_limit,
        cpu_total_periods=total_periods,
        cpu_throttled_periods=throttled_periods,
    )


def render_build_info_lines(revision: str | None) -> list[str]:
    """Render the single constant ``mkobi_build_info`` gauge.

    ``revision`` is one bounded deployment identity, never a per-request label.
    ``None`` renders no family at all rather than inventing an identity.
    """
    if revision is None:
        return []
    label = escape_label_value(normalize_revision_label(revision))
    return [
        "# HELP mkobi_build_info Deployed revision identity (constant 1 per process).",
        "# TYPE mkobi_build_info gauge",
        f'mkobi_build_info{{revision="{label}"}} 1',
    ]


def render_container_resource_lines(
    snapshot: ContainerResourceSnapshot | None,
) -> list[str]:
    """Render typed container headroom gauges; unavailable readings are absent.

    No line is rendered for an unavailable value and no family is rendered when
    the whole snapshot is unavailable (for example on Windows/non-cgroup).
    """
    if snapshot is None:
        return []
    lines: list[str] = []

    def add_gauge(name: str, help_text: str, value: float | int | str) -> None:
        lines.append(f"# HELP {name} {help_text}")
        lines.append(f"# TYPE {name} gauge")
        lines.append(f"{name} {value}")

    def add_counter(name: str, help_text: str, value: float | int | str) -> None:
        lines.append(f"# HELP {name} {help_text}")
        lines.append(f"# TYPE {name} counter")
        lines.append(f"{name} {value}")

    if snapshot.memory_usage_bytes is not None:
        add_gauge(
            "mkobi_container_memory_usage_bytes",
            "Container cgroup memory usage in bytes.",
            snapshot.memory_usage_bytes,
        )
    if snapshot.memory_limit_bytes is not None:
        add_gauge(
            "mkobi_container_memory_limit_bytes",
            "Container cgroup memory limit in bytes.",
            snapshot.memory_limit_bytes,
        )
    memory_ratio = snapshot.memory_utilization_ratio
    if memory_ratio is not None:
        add_gauge(
            "mkobi_container_memory_utilization_ratio",
            "Container memory usage divided by its cgroup limit.",
            f"{memory_ratio:.6f}",
        )
    if snapshot.cpu_total_periods is not None:
        add_counter(
            "mkobi_container_cpu_total_periods_total",
            "Container cgroup CPU scheduling periods.",
            snapshot.cpu_total_periods,
        )
    if snapshot.cpu_throttled_periods is not None:
        add_counter(
            "mkobi_container_cpu_throttled_periods_total",
            "Container cgroup CPU throttled periods.",
            snapshot.cpu_throttled_periods,
        )
    cpu_ratio = snapshot.cpu_throttling_ratio
    if cpu_ratio is not None:
        add_gauge(
            "mkobi_container_cpu_throttling_ratio",
            "Container CPU throttled periods divided by total periods.",
            f"{cpu_ratio:.6f}",
        )
    return lines


class OperationalMetrics:
    """Thread-safe, bounded in-process registry for the operational families."""

    def __init__(self, revision: str | None = None) -> None:
        self._lock = threading.Lock()
        self._request_series: dict[tuple[str, str, str], _Histogram] = {}
        self._stage_series: dict[str, _Histogram] = {}
        self._revision = (
            normalize_revision_label(revision)
            if revision is not None
            else UNKNOWN_REVISION
        )

    def set_revision(self, revision: str) -> None:
        """Set the bounded deployment revision identity."""
        with self._lock:
            self._revision = normalize_revision_label(revision)

    def reset(self) -> None:
        """Clear observed series (used by tests and a fresh lifecycle)."""
        with self._lock:
            self._request_series.clear()
            self._stage_series.clear()

    def record_request(
        self,
        *,
        route: object,
        method: object,
        status: object,
        duration_ms: float,
    ) -> None:
        """Observe one request under bounded route/method/status-class labels."""
        try:
            if not isinstance(duration_ms, (int, float)) or isinstance(
                duration_ms, bool
            ):
                return
            if not math.isfinite(duration_ms) or duration_ms < 0:
                return
            route_label = normalize_route_label(route)
            method_label = normalize_method_label(method)
            status_label = normalize_status_class(status)
            key = (route_label, method_label, status_label)
            seconds = float(duration_ms) / 1000.0
            with self._lock:
                series = self._request_series.get(key)
                if series is None:
                    if len(self._request_series) >= MAX_REQUEST_SERIES:
                        key = (OTHER_ROUTE, method_label, status_label)
                        series = self._request_series.get(key)
                    if series is None:
                        series = _Histogram()
                        self._request_series[key] = series
                series.observe(seconds)
        except Exception:
            # Observability must never break the request it observes.
            pass

    def observe_stage(self, *, stage: object, duration_ms: object) -> None:
        """Observe one managed-batch stage duration under a bounded stage label."""
        try:
            if not isinstance(stage, str) or stage not in _BOUNDED_STAGES:
                return
            if not isinstance(duration_ms, (int, float)) or isinstance(
                duration_ms, bool
            ):
                return
            if not math.isfinite(duration_ms) or duration_ms < 0:
                return
            seconds = float(duration_ms) / 1000.0
            with self._lock:
                series = self._stage_series.get(stage)
                if series is None:
                    series = _Histogram()
                    self._stage_series[stage] = series
                series.observe(seconds)
        except Exception:
            pass

    def render(
        self,
        *,
        revision: str | None = None,
        resources: ContainerResourceSnapshot | None = None,
    ) -> str:
        """Render the registered series in Prometheus text exposition format.

        An empty registry renders only ``mkobi_build_info``. Request, stage and
        container families with no available observations are omitted - absent,
        never zero.
        """
        with self._lock:
            request_items = [
                (key, histogram.snapshot())
                for key, histogram in sorted(self._request_series.items())
            ]
            stage_items = [
                (stage, histogram.snapshot())
                for stage, histogram in sorted(self._stage_series.items())
            ]
            effective_revision = self._revision if revision is None else revision
        lines = render_build_info_lines(effective_revision)
        lines += render_container_resource_lines(resources)
        lines += _render_request_lines(request_items)
        lines += _render_stage_lines(stage_items)
        return ("\n".join(lines) + "\n") if lines else ""


def _render_request_lines(
    items: list[tuple[tuple[str, str, str], tuple[int, float, tuple[int, ...]]]],
) -> list[str]:
    """Render status-class counters and the route-template duration histogram."""
    if not items:
        return []
    lines = [
        "# HELP mkobi_http_requests_total HTTP requests by router template,"
        " method and status class.",
        "# TYPE mkobi_http_requests_total counter",
    ]
    for (route, method, status_class), (count, _total, _buckets) in items:
        labels = (
            f'route="{escape_label_value(route)}",'
            f'method="{escape_label_value(method)}",'
            f'status_class="{escape_label_value(status_class)}"'
        )
        lines.append(f"mkobi_http_requests_total{{{labels}}} {count}")

    lines += [
        "# HELP mkobi_http_request_duration_seconds Request handling duration"
        " by router template, method and status class.",
        "# TYPE mkobi_http_request_duration_seconds histogram",
    ]
    for (route, method, status_class), (count, total, buckets) in items:
        base_labels = (
            f'route="{escape_label_value(route)}",'
            f'method="{escape_label_value(method)}",'
            f'status_class="{escape_label_value(status_class)}"'
        )
        for bound, bucket_count in zip(DURATION_BUCKETS_SECONDS, buckets, strict=True):
            lines.append(
                f"mkobi_http_request_duration_seconds_bucket"
                f'{{{base_labels},le="{bound:g}"}} {bucket_count}'
            )
        lines.append(
            f"mkobi_http_request_duration_seconds_bucket"
            f'{{{base_labels},le="+Inf"}} {count}'
        )
        lines.append(
            f"mkobi_http_request_duration_seconds_sum{{{base_labels}}} {total:.6f}"
        )
        lines.append(
            f"mkobi_http_request_duration_seconds_count{{{base_labels}}} {count}"
        )
    return lines


def _render_stage_lines(
    items: list[tuple[str, tuple[int, float, tuple[int, ...]]]],
) -> list[str]:
    """Render the managed-batch stage-duration histogram."""
    if not items:
        return []
    lines = [
        "# HELP mkobi_batch_stage_duration_seconds Managed batch stage duration"
        " from managed_batch_stage events that carry duration_ms.",
        "# TYPE mkobi_batch_stage_duration_seconds histogram",
    ]
    for stage, (count, total, buckets) in items:
        stage_label = f'stage="{escape_label_value(stage)}"'
        for bound, bucket_count in zip(DURATION_BUCKETS_SECONDS, buckets, strict=True):
            lines.append(
                f"mkobi_batch_stage_duration_seconds_bucket"
                f'{{{stage_label},le="{bound:g}"}} {bucket_count}'
            )
        lines.append(
            f"mkobi_batch_stage_duration_seconds_bucket"
            f'{{{stage_label},le="+Inf"}} {count}'
        )
        lines.append(
            f"mkobi_batch_stage_duration_seconds_sum{{{stage_label}}} {total:.6f}"
        )
        lines.append(
            f"mkobi_batch_stage_duration_seconds_count{{{stage_label}}} {count}"
        )
    return lines


def _valid_stage_duration(
    stage: object, duration_ms: object
) -> tuple[str, float] | None:
    if not isinstance(stage, str) or stage not in _BOUNDED_STAGES:
        return None
    if not isinstance(duration_ms, (int, float)) or isinstance(duration_ms, bool):
        return None
    try:
        value = float(duration_ms)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return stage, value


def encode_stage_record(*, stage: object, duration_ms: object) -> bytes | None:
    """Encode one bounded stage observation into its fixed 9-byte record."""
    validated = _valid_stage_duration(stage, duration_ms)
    if validated is None:
        return None
    stage_name, value = validated
    index = MANAGED_BATCH_STAGE_EVENTS.index(stage_name)
    try:
        return STAGE_RECORD_STRUCT.pack(index, value)
    except (struct.error, ValueError, OverflowError):
        return None


def decode_stage_record(record: object) -> tuple[str, float] | None:
    """Decode and re-validate one fixed 9-byte stage observation record."""
    if not isinstance(record, (bytes, bytearray, memoryview)):
        return None
    if len(record) != STAGE_RECORD_SIZE:
        return None
    try:
        index, duration_ms = STAGE_RECORD_STRUCT.unpack(bytes(record))
    except struct.error:
        return None
    if index >= len(MANAGED_BATCH_STAGE_EVENTS):
        return None
    if not math.isfinite(duration_ms) or duration_ms < 0:
        return None
    return MANAGED_BATCH_STAGE_EVENTS[index], duration_ms


class StageObservationRelay:
    """Bounded 9-byte frame buffer merging child observations into a registry."""

    def __init__(self, registry: OperationalMetrics | None = None) -> None:
        self._registry = registry
        self._lock = threading.Lock()
        self._buffer = bytearray()

    def _target_registry(self) -> OperationalMetrics:
        return self._registry if self._registry is not None else PROCESS_METRICS

    def _apply_frame(self, frame: bytes) -> bool:
        decoded = decode_stage_record(frame)
        if decoded is None:
            return False
        stage, duration_ms = decoded
        self._target_registry().observe_stage(stage=stage, duration_ms=duration_ms)
        return True

    def _ingest_locked(self, data: bytes) -> int:
        applied = 0
        view = memoryview(data)
        for offset in range(0, len(view), STAGE_READ_CHUNK_BYTES):
            chunk = bytes(view[offset : offset + STAGE_READ_CHUNK_BYTES])
            self._buffer.extend(chunk)
            while len(self._buffer) >= STAGE_RECORD_SIZE:
                frame = bytes(self._buffer[:STAGE_RECORD_SIZE])
                del self._buffer[:STAGE_RECORD_SIZE]
                if self._apply_frame(frame):
                    applied += 1
        return applied

    def ingest(self, data: bytes) -> int:
        """Consume bytes, apply complete valid frames and retain a short tail."""
        if not isinstance(data, (bytes, bytearray, memoryview)):
            return 0
        with self._lock:
            return self._ingest_locked(data)

    def drain_fd(self, fd: int, *, read_size: int = STAGE_READ_CHUNK_BYTES) -> int:
        """Read all currently available non-blocking bytes and apply frames."""
        applied = 0
        with self._lock:
            while True:
                try:
                    chunk = os.read(fd, read_size)
                except BlockingIOError:
                    break
                except OSError:
                    break
                if not chunk:
                    break
                applied += self._ingest_locked(chunk)
        return applied

    def discard_pending(self) -> None:
        """Drop any trailing partial frame (used when the transport stops)."""
        with self._lock:
            self._buffer.clear()

    @property
    def pending_bytes(self) -> int:
        with self._lock:
            return len(self._buffer)


class StageObservationTransport:
    """Inherited non-blocking pipe relay from forked RQ children to the parent."""

    def __init__(
        self,
        *,
        reader_fd: int,
        writer_fd: int,
        registry: OperationalMetrics | None = None,
    ) -> None:
        self.reader_fd = reader_fd
        self.writer_fd = writer_fd
        self.relay = StageObservationRelay(registry)
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._closed = False

    def start(self) -> None:
        if self._closed or self._thread is not None:
            return
        thread = threading.Thread(
            target=self._run,
            name="mkobi-stage-relay",
            daemon=True,
        )
        self._thread = thread
        thread.start()

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                readable, _, _ = select.select(
                    [self.reader_fd], [], [], STAGE_RELAY_POLL_SECONDS
                )
            except (OSError, ValueError):
                break
            if readable:
                try:
                    self.relay.drain_fd(self.reader_fd)
                except Exception as exc:  # noqa: BLE001 - telemetry isolation
                    logger.warning(
                        "Stage observation relay failed: %s",
                        type(exc).__name__,
                    )

    def flush_pending(self) -> int:
        if self._closed:
            return 0
        try:
            return self.relay.drain_fd(self.reader_fd)
        except Exception as exc:  # noqa: BLE001 - telemetry isolation
            logger.warning(
                "Stage observation relay flush failed: %s",
                type(exc).__name__,
            )
            return 0

    def stop(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._stop_event.set()
        try:
            self.relay.drain_fd(self.reader_fd)
        except Exception:  # noqa: BLE001 - best effort drain on stop
            pass
        self.relay.discard_pending()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=STAGE_RELAY_JOIN_TIMEOUT_SECONDS)
        for descriptor in (self.reader_fd, self.writer_fd):
            try:
                os.close(descriptor)
            except OSError:
                pass
        if (
            thread is not None
            and thread is not threading.current_thread()
            and thread.is_alive()
        ):
            thread.join(timeout=0.2)

    @property
    def thread_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()


_ACTIVE_STAGE_TRANSPORT: StageObservationTransport | None = None
_STAGE_CHILD_MODE: bool = False
_STAGE_CHILD_WRITER_FD: int | None = None
_STAGE_FORK_HOOK_REGISTERED: bool = False


def _stage_after_fork_in_child() -> None:
    """Lock-free after-fork child hook: capture writer, close inherited reader."""
    global _STAGE_CHILD_MODE, _STAGE_CHILD_WRITER_FD
    if _STAGE_CHILD_MODE:
        writer_fd = _STAGE_CHILD_WRITER_FD
        _STAGE_CHILD_WRITER_FD = None
        if writer_fd is not None:
            try:
                os.close(writer_fd)
            except OSError:
                pass
        return
    transport = _ACTIVE_STAGE_TRANSPORT
    if transport is None:
        return
    _STAGE_CHILD_MODE = True
    _STAGE_CHILD_WRITER_FD = transport.writer_fd
    try:
        os.close(transport.reader_fd)
    except OSError:
        pass


def _ensure_stage_fork_hook() -> None:
    global _STAGE_FORK_HOOK_REGISTERED
    if _STAGE_FORK_HOOK_REGISTERED:
        return
    register = getattr(os, "register_at_fork", None)
    if register is None:
        raise RuntimeError("os.register_at_fork is unavailable")
    register(after_in_child=_stage_after_fork_in_child)
    _STAGE_FORK_HOOK_REGISTERED = True


def start_stage_transport(
    *, registry: OperationalMetrics | None = None
) -> StageObservationTransport | None:
    """Start the POSIX inherited-pipe child->parent stage observation transport.

    Returns ``None`` unchanged when the process cannot fork or register an
    after-fork hook (Windows or no ``os.register_at_fork``). A transport failure
    never breaks the worker.
    """
    global _ACTIVE_STAGE_TRANSPORT, _STAGE_CHILD_MODE, _STAGE_CHILD_WRITER_FD
    if (
        getattr(os, "fork", None) is None
        or getattr(os, "register_at_fork", None) is None
    ):
        return None
    if _ACTIVE_STAGE_TRANSPORT is not None:
        stop_stage_transport()
    try:
        reader_fd, writer_fd = os.pipe()
    except OSError:
        return None
    try:
        os.set_blocking(reader_fd, False)
        os.set_blocking(writer_fd, False)
    except OSError:
        for descriptor in (reader_fd, writer_fd):
            try:
                os.close(descriptor)
            except OSError:
                pass
        return None
    transport = StageObservationTransport(
        reader_fd=reader_fd,
        writer_fd=writer_fd,
        registry=registry,
    )
    try:
        _ensure_stage_fork_hook()
        _ACTIVE_STAGE_TRANSPORT = transport
        _STAGE_CHILD_MODE = False
        _STAGE_CHILD_WRITER_FD = None
        transport.start()
    except Exception as exc:  # noqa: BLE001 - worker startup must not break
        _ACTIVE_STAGE_TRANSPORT = None
        _STAGE_CHILD_MODE = False
        _STAGE_CHILD_WRITER_FD = None
        transport.stop()
        logger.warning(
            "Stage observation transport unavailable: %s",
            type(exc).__name__,
        )
        return None
    return transport


def stop_stage_transport(
    transport: StageObservationTransport | None = None,
) -> None:
    """Stop the relay, drain best-effort, close fds and clear global state."""
    global _ACTIVE_STAGE_TRANSPORT, _STAGE_CHILD_MODE, _STAGE_CHILD_WRITER_FD
    active = _ACTIVE_STAGE_TRANSPORT
    target = transport if transport is not None else active
    if target is not None:
        target.stop()
    if transport is None or active is target:
        _ACTIVE_STAGE_TRANSPORT = None
    _STAGE_CHILD_MODE = False
    _STAGE_CHILD_WRITER_FD = None


def flush_pending() -> int:
    """Drain all currently available child records through the active relay."""
    if _STAGE_CHILD_MODE:
        return 0
    transport = _ACTIVE_STAGE_TRANSPORT
    if transport is None:
        return 0
    return transport.flush_pending()


PROCESS_METRICS: Final[OperationalMetrics] = OperationalMetrics()


def get_process_metrics() -> OperationalMetrics:
    """Return the process-wide bounded metrics registry."""
    return PROCESS_METRICS


def configure_process_metrics(revision: str) -> None:
    """Bind the process registry to the configured deployment revision."""
    PROCESS_METRICS.set_revision(revision)


def record_request_duration(
    *, route: object, method: object, status: object, duration_ms: float
) -> None:
    """Record one request observation on the process registry."""
    PROCESS_METRICS.record_request(
        route=route, method=method, status=status, duration_ms=duration_ms
    )


def observe_stage_duration(*, stage: object, duration_ms: object) -> None:
    """Observe one managed-batch stage duration on the process registry.

    In a forked RQ work horse the observation is encoded as one bounded 9-byte
    record and written once to the inherited non-blocking pipe; the child never
    touches ``PROCESS_METRICS`` or its lock. A full/broken pipe drops silently.
    In the parent/API process the observation goes directly to the registry.
    """
    if _STAGE_CHILD_MODE:
        record = encode_stage_record(stage=stage, duration_ms=duration_ms)
        writer_fd = _STAGE_CHILD_WRITER_FD
        if record is not None and writer_fd is not None:
            try:
                os.write(writer_fd, record)
            except OSError:
                pass
        return
    PROCESS_METRICS.observe_stage(stage=stage, duration_ms=duration_ms)


def render_process_metrics(
    *,
    revision: str | None = None,
    resources: ContainerResourceSnapshot | None = None,
) -> str:
    """Render the process registry; a fresh cgroup sample is read per call.

    Pending forked-child stage records are synchronously drained and merged
    before rendering, so a scrape immediately after a work-horse exit includes
    every record already written to the pipe.
    """
    flush_pending()
    snapshot = resources if resources is not None else sample_container_resources()
    return PROCESS_METRICS.render(revision=revision, resources=snapshot)


async def handle_process_metrics_client(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    *,
    render: Callable[[], str] | None = None,
) -> None:
    """Serve one internal scrape or liveness request, then close."""
    renderer = render or render_process_metrics
    await serve_metrics_http_client(
        reader,
        writer,
        render_metrics=renderer,
        request_timeout_seconds=HTTP_REQUEST_TIMEOUT_SECONDS,
        max_header_lines=MAX_REQUEST_HEADER_LINES,
        logger=logger,
        failure_message="Process metrics request failed",
    )


async def start_process_metrics_server(
    host: str = DEFAULT_METRICS_LISTEN_HOST,
    port: int = DEFAULT_METRICS_LISTEN_PORT,
) -> asyncio.Server:
    """Bind the internal metrics listener and start accepting connections."""
    server = await asyncio.start_server(handle_process_metrics_client, host, port)
    logger.info("Process metrics listener bound on internal port %s", port)
    return server


async def serve_process_metrics(
    host: str = DEFAULT_METRICS_LISTEN_HOST,
    port: int = DEFAULT_METRICS_LISTEN_PORT,
) -> None:
    """Serve the internal process metrics listener until cancelled."""
    server = await start_process_metrics_server(host, port)
    async with server:
        await server.serve_forever()


def start_process_metrics_thread(
    host: str = DEFAULT_METRICS_LISTEN_HOST,
    port: int = DEFAULT_METRICS_LISTEN_PORT,
) -> threading.Thread:
    """Run the internal metrics listener in a daemon thread (RQ worker)."""

    def _run() -> None:
        try:
            asyncio.run(serve_process_metrics(host, port))
        except OSError as exc:
            logger.warning(
                "Process metrics listener unavailable: %s", type(exc).__name__
            )

    thread = threading.Thread(target=_run, name="mkobi-metrics", daemon=True)
    thread.start()
    return thread


def _parse_cli_port() -> int:
    """Read an optional internal listener port override for diagnostics."""
    import os

    raw = os.environ.get("MKOBI_METRICS_PORT")
    if raw is None:
        return DEFAULT_METRICS_LISTEN_PORT
    try:
        port = int(raw)
    except ValueError:
        return DEFAULT_METRICS_LISTEN_PORT
    return port if 0 < port < 65536 else DEFAULT_METRICS_LISTEN_PORT


def main() -> None:
    """Standalone entry point for manually serving process metrics."""
    from mkobi.config import get_config

    config = get_config()
    configure_process_metrics(config.app.revision)
    try:
        asyncio.run(serve_process_metrics(port=_parse_cli_port()))
    except KeyboardInterrupt:
        logger.info("Process metrics listener stopped")


if __name__ == "__main__":
    main()
