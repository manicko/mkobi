"""cgroup v2 sampler for one container's cgroup (Task 2, capability CB-2 / S03).

Samples a cgroup v2 directory at a fixed interval and writes a time series plus
derived rates. Read-only against the cgroup filesystem and against ``/proc``: it
never writes to the sampled cgroup and never touches the pipeline.

What is sampled (every tick, each file independently)
-----------------------------------------------------
``cpu.stat``        all keys, with ``usage_usec``, ``nr_periods``,
                    ``nr_throttled``, ``throttled_usec`` named as the signal
``cpu.max``         quota and period; the quota turns ``usage_usec`` into a
                    quota-utilisation ratio
``cpu.pressure``    the ``some`` and ``full`` lines, kept for completeness only —
                    see "CPU pressure" below
``memory.stat``     ``anon``, ``file``, ``pgscan``, ``pgsteal`` and the
                    ``*_direct`` reclaim counters
``memory.current``  raw counter, explicitly cache-inclusive (see below)
``memory.events``   ``oom_kill`` and the other counters
``io.stat``         per-device ``rbytes``/``wbytes``/``rios``/``wios``
``/proc/<pid>/status`` for the worker and the postgres postmaster: ``VmHWM``
                    (high-water) and ``VmRSS`` (current)

Why ``memory.peak`` and ``memory.current`` are not footprint measures
--------------------------------------------------------------------
Both cover "page cache **and** anonymous memory" (cgroup-v2 §Memory Interface
Files), so neither answers "how much memory does this process need"; and
``memory.peak`` is resettable only by writing to it, which a read-only
``/sys/fs/cgroup`` (the default for containers) forbids, so it accumulates across
B1–B3 and cannot be scoped to one run. t2.3b §7.3 and pipeline_report_02 §6.2
both reject it. Therefore:

* ``memory.peak`` is **not read at all**;
* ``memory.current`` is kept only as ``current_raw_cache_inclusive`` — a raw
  counter, labelled, never a footprint;
* the footprint proxies are ``memory.stat.anon`` (anonymous memory, i.e. what the
  process actually holds) and ``VmHWM``/``VmRSS`` from ``/proc/<pid>/status``
  (per process, excludes unmapped page cache).

``memory.stat.file``, ``pgscan`` and ``pgsteal`` are recorded because they are the
cache-state fingerprint t2.3b FP-3 needs: two paired arms with different
reclaim/scan behaviour were not in the same cache state, so their difference is
not attributable to the independent variable.

CPU pressure
------------
``cpu.pressure`` ``full`` is **defined as zero for CPU** ("CPU full is undefined
at the system level, but has been reported since 5.13, so it is set to zero for
backward compatibility" — kernel PSI doc). A detector that cannot fire is worse
than no detector, so the field is kept for completeness and marked
``full_known_zero_for_cpu: true``; it must never be used as evidence either way.
``some`` is a stall signal that cannot attribute *cause* (own quota, VM run queue
or Windows preemption are indistinguishable in-guest). Throttling is therefore
carried by ``cpu.stat``: ``throttled_share = Δthrottled_usec / Δusage_usec`` and
``throttle_ratio = Δnr_throttled / Δnr_periods``. ``throttle_authority`` states
this in the output so no consumer can mistake the pressure file for the gate.

Derived rates (from consecutive samples, never from absolute counters):

``quota_utilisation``  ``d_usage_usec / (d_wall_us * quota)``; ``None`` when the
                        cgroup is unlimited
``throttled_share``    the plan's throttle severity (HYP-03, gate G1-f)
``throttle_ratio``
``io_read_bps`` / ``io_write_bps``
``memory_anon_delta_bytes``, ``memory_file_delta_bytes``,
``pgscan_delta``, ``pgsteal_delta``

Output
------
``<out>/cgroup-samples.jsonl``  one JSON object per tick, append-only
``<out>/cgroup-summary.json``   first/last counters, whole-window rates, the
                                footprint registers, and the sampler's own cost

Every sample carries ``t_mono`` (``time.monotonic()``, the rate denominator) and
``t_utc`` (for cross-correlation with container logs). A sample whose files are
partly unreadable records the missing names in ``missing`` and is still written;
availability is a property of the *path*, and it is stated once in the summary.

Path discovery
--------------
``--cgroup-path PATH``   an explicit cgroup v2 directory.
``--pid PID``            resolved through ``/proc/<pid>/cgroup`` and the cgroup2
                         mount point in ``/proc/self/mountinfo``.
``--container NAME``     ``docker inspect --format {{.State.Pid}}`` then ``--pid``.

**Docker Desktop on Windows / WSL2.** The daemon and its cgroups live inside the
``docker-desktop`` WSL2 VM, so ``/sys/fs/cgroup`` on the Windows filesystem is not
the daemon's tree and ``--container``/``--pid`` cannot work from PowerShell. Two
routes work, both requiring a container:

1. run the sampler **inside the container being measured** — with a private
   cgroup namespace ``/proc/self/cgroup`` is ``0::/`` and the files under
   ``/sys/fs/cgroup`` *are* that container's cgroup, so ``--cgroup-path
   /sys/fs/cgroup`` is exact. Cost: its CPU is charged to the measured cgroup, so
   its self-cost series must be quoted beside every utilisation number and S03's
   abort criterion (sampler CPU/wall > 1 % of the worker's) applies to it;
2. a helper container with ``--pid=host -v /sys/fs/cgroup:/host-cgroup:ro``
   sampling ``/host-cgroup/<resolved path>``. No cost on the target.

**Process register.** ``VmHWM``/``VmRSS`` need a visible PID. Inside the worker's
own PID namespace the worker is discoverable (scan for ``rq_worker_wrapper`` in
``/proc/*/cmdline``) but **postgres is not** — it is another container. The
postmaster therefore requires a second sampler inside the db container, or a
sampler with ``--pid=host`` plus ``--postgres-pid``. When it cannot be resolved
the register records ``available: false`` with that exact reason rather than a
zero.

**Fallback when the path is unavailable.** ``cgroup-summary.json`` with
``available: false``, the exact ``reason``, the ``tried`` list and a ``fallback``
note; exit **0** by default, **3** with ``--require``.

UNVERIFIED
----------
* Which of ``memory.stat``'s keys this kernel populates, and whether
  ``cpu.stat.local`` exists (it is the only file that includes *inherited*
  throttling; without it ``nr_throttled`` is this cgroup's own limit only).
* That the postmaster is resolvable in the topology the operator chooses. Only
  the failure path is implemented and documented; the success path was never run.
* The sampler's real CPU cost at 1 s, and therefore whether S03's 1 % abort
  criterion is met — measurable with ``--duration`` and
  ``sampler_cost.cpu_share``, not known here.
* That ``VmHWM`` exists for every process on this kernel (it is standard, but it
  was not observed in this topology).
"""

from __future__ import annotations

import argparse
import contextlib
import json
import shutil
import signal
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = "mkobi.t24.cgroup_sampler/2"

#: ``CLOCK_MONOTONIC_RAW`` for the in-VM timebase anchor (validator item 8).
_RAW_CLOCK: int | None = getattr(time, "CLOCK_MONOTONIC_RAW", None)

_CPU_STAT_KEYS = (
    "usage_usec",
    "nr_periods",
    "nr_throttled",
    "throttled_usec",
)

#: ``memory.stat`` keys kept. ``anon`` is the footprint proxy; ``file`` and the
#: reclaim counters are the cache-state fingerprint (t2.3b FP-3).
_MEMORY_STAT_KEYS = (
    "anon",
    "file",
    "pgscan",
    "pgsteal",
    "pgscan_direct",
    "pgsteal_direct",
)

_FILES = (
    "cpu.stat",
    "cpu.max",
    "cpu.pressure",
    "memory.stat",
    "memory.current",
    "memory.events",
    "io.stat",
)

#: Exit code used with ``--require`` when the cgroup path cannot be resolved.
EXIT_UNAVAILABLE = 3


def _utc_stamp(monotonic: float, reference: tuple[float, float]) -> str:
    """Map a monotonic reading onto UTC using one (mono, wall) anchor pair."""
    mono0, wall0 = reference
    return (
        datetime.fromtimestamp(wall0 + (monotonic - mono0), tz=UTC)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _parse_flat(text: str) -> dict[str, int]:
    values: dict[str, int] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        try:
            values[parts[0]] = int(parts[1])
        except ValueError:
            continue
    return values


def _parse_io(text: str) -> dict[str, dict[str, int]]:
    devices: dict[str, dict[str, int]] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        counters: dict[str, int] = {}
        for pair in parts[1:]:
            key, _, raw = pair.partition("=")
            try:
                counters[key] = int(raw)
            except ValueError:
                continue
        devices[parts[0]] = counters
    return devices


def _parse_pressure(text: str) -> dict[str, Any]:
    """Both PSI lines, with the CPU semantics stated in the payload."""
    lines: dict[str, Any] = {}
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        entry: dict[str, Any] = {}
        for pair in parts[1:]:
            key, _, raw = pair.partition("=")
            try:
                entry[key] = float(raw)
            except ValueError:
                continue
        lines[parts[0]] = entry
    return {
        "some": lines.get("some", {}),
        "full": lines.get("full", {}),
        # Verbatim from the kernel PSI documentation: CPU `full` is undefined at
        # the system level and is reported as zero for backward compatibility.
        # A zero here is not evidence of anything.
        "full_known_zero_for_cpu": True,
        "role": "diagnostic_only",
        "note": (
            "cpu.pressure cannot attribute cause (own quota, VM run queue and "
            "Windows vCPU preemption are indistinguishable in-guest). Throttling "
            "is read from cpu.stat: nr_throttled / throttled_usec."
        ),
    }


def _parse_cpu_max(text: str) -> dict[str, int | None]:
    parts = text.split()
    if len(parts) != 2:
        return {"quota": None, "period": None}
    quota = None if parts[0] == "max" else int(parts[0])
    try:
        period = int(parts[1])
    except ValueError:
        period = None
    return {"quota": quota, "period": period}


def _cgroup2_mount() -> Path | None:
    """The cgroup2 mount point from ``/proc/self/mountinfo``."""
    text = _read_text(Path("/proc/self/mountinfo"))
    if not text:
        return None
    for line in text.splitlines():
        if " - cgroup2 " not in line:
            continue
        fields = line.split()
        try:
            index = fields.index("-")
        except ValueError:
            continue
        if len(fields) > index + 1 and fields[index + 1] == "cgroup2":
            return Path(fields[4])
    return None


def _own_cgroup_path() -> str | None:
    return _cgroup_path_of(Path("/proc/self/cgroup"))


def _pid_cgroup_path(pid: int) -> str | None:
    return _cgroup_path_of(Path(f"/proc/{pid}/cgroup"))


def _cgroup_path_of(path: Path) -> str | None:
    text = _read_text(path)
    if not text:
        return None
    for line in text.splitlines():
        parts = line.split("::")
        if len(parts) == 2:
            return parts[1] or "/"
    return None


def resolve_cgroup(
    *,
    cgroup_path: str | None,
    pid: int | None,
    container: str | None,
) -> tuple[Path | None, list[str], str]:
    """Return ``(resolved directory, tried candidates, reason)``."""
    tried: list[str] = []
    if cgroup_path:
        candidate = Path(cgroup_path)
        tried.append(str(candidate))
        if (candidate / "cpu.stat").is_file():
            return candidate, tried, "explicit --cgroup-path"
        if candidate.is_dir():
            return None, tried, f"{candidate} has no cpu.stat (not a cgroup v2 leaf)"
        return None, tried, f"{candidate} does not exist"

    mount = _cgroup2_mount() or Path("/sys/fs/cgroup")
    source = ""
    if container:
        try:
            completed = subprocess.run(  # noqa: S603 - fixed argv, read-only
                [  # noqa: S607 - docker is expected on PATH
                    "docker",
                    "inspect",
                    "--format",
                    "{{.State.Pid}}",
                    container,
                ],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return None, tried, f"docker inspect failed: {exc!r}"
        if completed.returncode != 0:
            return None, tried, f"docker inspect {container!r}: {completed.stderr.strip()}"
        try:
            pid = int(completed.stdout.strip())
        except ValueError:
            return None, tried, f"docker inspect {container!r}: no pid"
        source = f"container:{container}"
    elif pid is not None:
        source = f"pid:{pid}"

    if pid is not None:
        relative = _pid_cgroup_path(pid)
        if relative is None:
            return None, tried, f"/proc/{pid}/cgroup unreadable"
        candidate = mount / relative.lstrip("/")
        tried.append(str(candidate))
        if (candidate / "cpu.stat").is_file():
            return candidate, tried, source
        return None, tried, f"{candidate} has no cpu.stat"

    relative = _own_cgroup_path()
    if relative is not None:
        candidate = mount / relative.lstrip("/")
        tried.append(str(candidate))
        if (candidate / "cpu.stat").is_file():
            return candidate, tried, "own cgroup (/proc/self/cgroup)"
    tried.append(str(mount))
    if (mount / "cpu.stat").is_file():
        return mount, tried, "cgroup2 mount root"
    return None, tried, "no candidate directory exposes cpu.stat"


# --- Process register (/proc/<pid>/status) -----------------------------------


def _proc_status(pid: int) -> dict[str, Any] | None:
    """``VmHWM`` and ``VmRSS`` in bytes for one process, or ``None``."""
    text = _read_text(Path(f"/proc/{pid}/status"))
    if text is None:
        return None
    wanted = {"VmHWM": "vmhwm_bytes", "VmRSS": "vmrss_bytes"}
    found: dict[str, Any] = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        name = wanted.get(key.strip())
        if name is None:
            continue
        parts = rest.split()
        if not parts:
            continue
        with contextlib.suppress(ValueError):
            found[name] = int(parts[0]) * 1024
    if not found:
        return None
    found["pid"] = pid
    found["available"] = True
    return found


def _find_pid_by_cmdline(marker: str) -> int | None:
    """First process whose ``/proc/<pid>/cmdline`` contains ``marker``."""
    try:
        entries = list(Path("/proc").iterdir())
    except OSError:
        return None
    for entry in entries:
        if not entry.name.isdigit():
            continue
        raw = _read_text(entry / "cmdline")
        if raw and marker in raw.replace("\x00", " "):
            return int(entry.name)
    return None


def _find_postmaster() -> int | None:
    """The postgres postmaster: a ``postgres`` process whose argv names a data dir."""
    try:
        entries = list(Path("/proc").iterdir())
    except OSError:
        return None
    for entry in entries:
        if not entry.name.isdigit():
            continue
        raw = _read_text(entry / "cmdline")
        if not raw:
            continue
        command = raw.replace("\x00", " ").strip()
        if "postgres" in command and " -D " in command:
            return int(entry.name)
    return None


def _process_register(
    worker_pid: int | None, postgres_pid: int | None
) -> dict[str, Any]:
    """The per-process footprint registers, with reasons when unavailable."""
    register: dict[str, Any] = {}
    if worker_pid is None:
        resolved = _find_pid_by_cmdline("rq_worker_wrapper")
        worker_pid = resolved
    status = _proc_status(worker_pid) if worker_pid else None
    register["worker"] = status or {
        "available": False,
        "reason": (
            "worker pid not found in this PID namespace; pass --worker-pid or run "
            "inside the worker container"
        ),
    }
    if postgres_pid is None:
        postgres_pid = _find_postmaster()
    pg_status = _proc_status(postgres_pid) if postgres_pid else None
    register["postgres"] = pg_status or {
        "available": False,
        "reason": (
            "postgres is not in this PID namespace: run a second sampler inside "
            "the db container, or use --pid=host with --postgres-pid"
        ),
    }
    return register


# --- Sampling ----------------------------------------------------------------


def sample(directory: Path, register: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Read one sample. Missing files are named, not fatal."""
    missing: list[str] = []
    raw: dict[str, str] = {}
    for name in _FILES:
        text = _read_text(directory / name)
        if text is None:
            missing.append(name)
            continue
        raw[name] = text

    cpu = _parse_flat(raw.get("cpu.stat", ""))
    memory_stat = _parse_flat(raw.get("memory.stat", ""))
    memory_events = _parse_flat(raw.get("memory.events", ""))
    current_raw = None
    current_text = raw.get("memory.current")
    if current_text is not None:
        try:
            current_raw = int(current_text.strip())
        except ValueError:
            current_raw = None

    document: dict[str, Any] = {
        "cpu": {key: cpu[key] for key in _CPU_STAT_KEYS if key in cpu},
        "cpu_max": _parse_cpu_max(raw.get("cpu.max", "")),
        "cpu_pressure": _parse_pressure(raw.get("cpu.pressure", "")),
        "throttle_authority": "cpu.stat",
        "memory": {
            "stat": {
                key: memory_stat[key]
                for key in _MEMORY_STAT_KEYS
                if key in memory_stat
            },
            "current_raw_cache_inclusive": current_raw,
            "events": memory_events,
            "processes": register,
            "footprint_note": (
                "memory.stat.anon and the VmHWM/VmRSS registers are the footprint "
                "proxies; memory.current includes page cache and is a raw counter"
            ),
        },
        "io": _parse_io(raw.get("io.stat", "")),
        "missing": missing,
    }
    return document, missing


def _delta(previous: Any, current: Any) -> float | None:
    if isinstance(previous, (int, float)) and isinstance(current, (int, float)):
        return float(current) - float(previous)
    return None


def _rates(previous: dict[str, Any] | None, current: dict[str, Any]) -> dict[str, Any]:
    if previous is None:
        return {}
    wall = current["t_mono"] - previous["t_mono"]
    if wall <= 0:
        return {}
    wall_us = wall * 1_000_000.0
    usage = _delta(previous["cpu"].get("usage_usec"), current["cpu"].get("usage_usec"))
    throttled = _delta(
        previous["cpu"].get("throttled_usec"), current["cpu"].get("throttled_usec")
    )
    periods = _delta(
        previous["cpu"].get("nr_periods"), current["cpu"].get("nr_periods")
    )
    throttled_periods = _delta(
        previous["cpu"].get("nr_throttled"), current["cpu"].get("nr_throttled")
    )
    quota = current["cpu_max"].get("quota")
    period = current["cpu_max"].get("period")
    quota_cpus = (quota / period) if quota and period else None
    rates: dict[str, Any] = {
        "window_s": round(wall, 6),
        "usage_usec": usage,
        "quota_utilisation": round(usage / (wall_us * quota_cpus), 6)
        if usage is not None and quota_cpus
        else None,
        # The throttle signal, from cpu.stat — never from cpu.pressure.
        "throttled_share": round(throttled / usage, 6)
        if throttled is not None and usage
        else None,
        "throttle_ratio": round(throttled_periods / periods, 6)
        if throttled_periods is not None and periods
        else None,
        "throttle_authority": "cpu.stat",
    }
    read_bytes = 0
    write_bytes = 0
    for device, counters in current["io"].items():
        before = previous["io"].get(device, {})
        read_bytes += int(_delta(before.get("rbytes"), counters.get("rbytes")) or 0)
        write_bytes += int(_delta(before.get("wbytes"), counters.get("wbytes")) or 0)
    rates["io_read_bps"] = round(read_bytes / wall, 3)
    rates["io_write_bps"] = round(write_bytes / wall, 3)
    if quota_cpus:
        rates["quota_cpus"] = round(quota_cpus, 6)

    for key in ("anon", "file"):
        rates[f"memory_{key}_delta_bytes"] = _delta(
            previous["memory"]["stat"].get(key), current["memory"]["stat"].get(key)
        )
    for key in ("pgscan", "pgsteal", "pgscan_direct", "pgsteal_direct"):
        delta = _delta(
            previous["memory"]["stat"].get(key), current["memory"]["stat"].get(key)
        )
        if delta is not None:
            rates[f"{key}_delta"] = delta
    rates["pressure_some_total_usec_delta"] = _delta(
        previous["cpu_pressure"]["some"].get("total"),
        current["cpu_pressure"]["some"].get("total"),
    )
    return rates


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Sample a cgroup v2 directory into a time series."
    )
    parser.add_argument("--cgroup-path", default=None)
    parser.add_argument("--pid", type=int, default=None)
    parser.add_argument("--container", default=None)
    parser.add_argument("--out", required=True)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--duration", type=float, default=0.0)
    parser.add_argument(
        "--worker-pid",
        type=int,
        default=None,
        help="worker pid for VmHWM/VmRSS (default: discovered by cmdline)",
    )
    parser.add_argument(
        "--postgres-pid",
        type=int,
        default=None,
        help="postmaster pid for VmHWM/VmRSS (needs a shared PID namespace)",
    )
    parser.add_argument(
        "--require",
        action="store_true",
        help="exit 3 instead of 0 when the cgroup path is unavailable",
    )
    args = parser.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    series = out / "cgroup-samples.jsonl"
    summary_path = out / "cgroup-summary.json"

    directory, tried, reason = resolve_cgroup(
        cgroup_path=args.cgroup_path, pid=args.pid, container=args.container
    )
    started_mono = time.monotonic()
    started_wall = time.time()
    sampler_cpu0 = time.process_time()

    if directory is None:
        document = {
            "schema": SCHEMA,
            "available": False,
            "reason": reason,
            "tried": tried,
            "started_utc": _utc_stamp(started_mono, (started_mono, started_wall)),
            "interval_s": args.interval,
            "samples": 0,
            "fallback": (
                "No cgroup series was produced. On Docker Desktop for Windows the "
                "daemon's cgroup tree is inside the docker-desktop WSL2 VM: run the "
                "sampler inside the measured container (--cgroup-path "
                "/sys/fs/cgroup) or in a helper container with the host cgroup2 "
                "filesystem mounted."
            ),
        }
        summary_path.write_text(
            json.dumps(document, indent=2, sort_keys=True), encoding="utf-8"
        )
        print(json.dumps(document, indent=2, sort_keys=True))
        return EXIT_UNAVAILABLE if args.require else 0

    stopping = {"stop": False}

    def _stop(signum: int, _frame: Any) -> None:
        stopping["stop"] = True

    for signum in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(ValueError, OSError):  # non-main thread
            signal.signal(signum, _stop)

    reference = (started_mono, started_wall)
    # Resolved once; re-resolved only if a register goes unreadable (a worker
    # restart inside one run), so the hot loop does no /proc scanning.
    register = _process_register(args.worker_pid, args.postgres_pid)
    previous: dict[str, Any] | None = None
    samples = 0
    missed: list[list[str]] = []
    first: dict[str, Any] | None = None
    last: dict[str, Any] | None = None
    deadline = started_mono + args.duration if args.duration > 0 else None
    next_tick = started_mono

    with series.open("a", encoding="utf-8") as stream:
        while not stopping["stop"]:
            tick = time.monotonic()
            if deadline is not None and tick >= deadline:
                break
            if (not register["worker"].get("available") and args.worker_pid is None) or (
                not register["postgres"].get("available")
                and args.postgres_pid is None
            ):
                refreshed = _process_register(args.worker_pid, args.postgres_pid)
                if any(
                    refreshed[key].get("available")
                    and not register[key].get("available")
                    for key in ("worker", "postgres")
                ):
                    register = refreshed
            payload, missing = sample(directory, register)
            payload["t_mono"] = tick
            # In-VM timebase anchor: CLOCK_MONOTONIC_RAW alongside the monotonic
            # tick, so the run's own ratio (validator item 8) is measured by the
            # sampler that is already sampling, not inferred afterwards.
            payload["t_raw"] = (
                time.clock_gettime(time.CLOCK_MONOTONIC_RAW) if _RAW_CLOCK else None
            )
            payload["t_utc"] = _utc_stamp(tick, reference)
            payload["elapsed_s"] = round(tick - started_mono, 6)
            payload["rates"] = _rates(previous, payload)
            stream.write(json.dumps(payload, sort_keys=True) + "\n")
            stream.flush()
            samples += 1
            if missing and missing not in missed:
                missed.append(missing)
            first = first or payload
            last = payload
            previous = payload
            next_tick += args.interval
            remaining = next_tick - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)
            else:
                # The sampler fell behind; resynchronise instead of accumulating
                # a shorter and shorter interval.
                next_tick = time.monotonic()

    elapsed = time.monotonic() - started_mono
    sampler_cpu = time.process_time() - sampler_cpu0
    summary: dict[str, Any] = {
        "schema": SCHEMA,
        "available": True,
        "cgroup": str(directory),
        "resolved_by": reason,
        "tried": tried,
        "interval_s": args.interval,
        "samples": samples,
        "first": first,
        "last": last,
        "missing_sets": missed,
        "window": {
            "started_utc": first["t_utc"] if first else None,
            "finished_utc": last["t_utc"] if last else None,
            "wall_s": round(elapsed, 6),
        },
        "whole_window_rates": _rates(first, last) if first and last else {},
        "footprint_registers": {
            "worker": register["worker"],
            "postgres": register["postgres"],
            "note": (
                "VmHWM is the process high-water mark and excludes unmapped page "
                "cache; VmRSS is current resident and keeps freed glibc arenas. "
                "memory.stat.anon is the cgroup-level anonymous footprint."
            ),
        },
        "excluded_as_footprint": {
            "memory.peak": (
                "not read: includes page cache and cannot be reset on a "
                "read-only cgroupfs"
            ),
            "memory.current": (
                "read as current_raw_cache_inclusive only: includes page cache"
            ),
            "cpu.pressure.full": "known zero for CPU by definition; never evidence",
        },
        "sampler_cost": {
            "cpu_s": round(sampler_cpu, 6),
            "wall_s": round(elapsed, 6),
            "cpu_share": round(sampler_cpu / elapsed, 6) if elapsed > 0 else None,
            "note": (
                "If the sampler runs inside the measured container this CPU is "
                "charged to the sampled cgroup; S03's abort criterion is "
                "cpu_share > 1 % of the worker's utilisation."
            ),
        },
        "disk_free_bytes": None,
    }
    raw_first = first.get("t_raw") if first else None
    raw_last = last.get("t_raw") if last else None
    if raw_first is not None and raw_last is not None and last and first:
        dmono = last["t_mono"] - first["t_mono"]
        draw = raw_last - raw_first
        ratio = (draw / dmono) if dmono > 0 else None
        summary["timebase"] = {
            "clock": "CLOCK_MONOTONIC_RAW",
            "count": int(samples) - 1,
            "monotonic_s": round(dmono, 6),
            "raw_s": round(draw, 6),
            "ratio": round(ratio, 6) if ratio is not None else None,
            "band": [0.998, 1.002],
            "suspect": bool(ratio is not None and not (0.998 <= ratio <= 1.002)),
            "source": "t_raw on every sampler tick",
        }
    else:
        summary["timebase"] = {
            "clock": "CLOCK_MONOTONIC_RAW",
            "available": False,
            "reason": "this kernel exposes no CLOCK_MONOTONIC_RAW",
        }
    with contextlib.suppress(OSError):
        summary["disk_free_bytes"] = shutil.disk_usage(out).free
    summary_path.write_text(
        json.dumps(summary, indent=2, sort_keys=True, default=str), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "available": True,
                "cgroup": summary["cgroup"],
                "samples": samples,
                "whole_window_rates": summary["whole_window_rates"],
                "footprint_registers": summary["footprint_registers"],
                "sampler_cost": summary["sampler_cost"],
            },
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
