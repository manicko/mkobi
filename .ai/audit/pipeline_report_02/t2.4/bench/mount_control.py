"""S00b — positive control for the mount-class detector (plan re-validation D3).

The plan's path-class invariant (F19/V-d, t2.3b §8 FP-1) refuses ``v9fs``,
``fuse.virtiofs``, ``cifs`` and ``drvfs`` on any measured path. That invariant is
only worth anything if the *detector* behind it can actually see the difference,
so this control measures the two classes side by side and fails loudly when the
difference does not appear.

What it does
------------
For each of two directories — one on a **container-local** volume and one on a
**host bind mount** — it creates ``--files`` small files (default 64 x 4 KiB) and
then times ``open + read + close`` ``--iterations`` times per file, reporting the
median per-operation wall. It then asserts

    median(host) / median(local) >= --min-ratio          (default 10)

Exit codes: ``0`` the detector discriminates, ``1`` the ratio is below the floor
(the detector is blind and every "no host mount" claim is worthless), ``2`` a
directory is unusable. ``--out`` receives the full measurement.

Why the ratio, not an absolute: the absolute per-open cost differs by Docker
Desktop version (attribute-cache timeouts changed in 4.31/4.33 — t2.3b §3.2), so
only the *ratio between the two classes on this host, today* is a property of the
container boundary rather than of a version.

UNVERIFIED
----------
* That this host's bind mount really shows >= 10x. The 270x figure came from a
  different measurement (t2.3b §3.2) and the 58x from a file-create loop; neither
  is this script. If the control fails, the correct conclusion is "the detector
  does not discriminate here", which is itself the finding, not a reason to lower
  the floor.
* That a 4 KiB file is the right size. HYP-04 opens ``metrics.json`` (885 B) and
  HYP-05 re-reads whole ``.csv.gz`` members; the control is deliberately the
  small-file case because that is where a per-operation round trip dominates.
* That the container's own writable layer would behave like the volume. It is not
  used: the volume is the class the probe code actually lives on.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import time
from pathlib import Path
from typing import Any

SCHEMA = "mkobi.t24.mount_control/1"


def _prepare(directory: Path, files: int, size: int) -> int:
    """Create ``files`` files of ``size`` bytes if absent; return the row count."""
    directory.mkdir(parents=True, exist_ok=True)
    payload = (b"m" * (size - 1) + b"\n") if size > 1 else b"\n"
    for index in range(files):
        path = directory / f"f{index:04d}.dat"
        if path.is_file() and path.stat().st_size == size:
            continue
        path.write_bytes(payload)
        # A flush so the write is not still queued when the measurement starts;
        # the write cost itself is setup, not the measured quantity.
        with path.open("ab") as stream:
            os.fsync(stream.fileno())
    return files


def _time_reads(directory: Path, iterations: int) -> dict[str, Any]:
    """Median and spread of one ``open+read+close`` per file, in microseconds."""
    paths = sorted(directory.glob("*.dat"))
    if not paths:
        raise SystemExit(f"no fixture files under {directory}")
    samples: list[float] = []
    for _ in range(iterations):
        for path in paths:
            started = time.perf_counter()
            with path.open("rb") as stream:
                stream.read()
            samples.append((time.perf_counter() - started) * 1_000_000.0)
    samples.sort()
    return {
        "directory": str(directory),
        "files": len(paths),
        "iterations": iterations,
        "operations": len(samples),
        "median_us": round(statistics.median(samples), 3),
        "mean_us": round(statistics.fmean(samples), 3),
        "p90_us": round(samples[int(len(samples) * 0.9) - 1], 3),
        "min_us": round(samples[0], 3),
        "max_us": round(samples[-1], 3),
    }


def _fs_class(path: Path) -> dict[str, Any]:
    """The path's filesystem class, by the same longest-prefix rule the probe uses.

    Kept local (not imported from worker_probe) so this control runs standalone in
    a container that was not given the probe's ``PYTHONPATH``.
    """
    try:
        device = os.stat(path).st_dev
    except OSError:
        device = None
    fstype: str | None = None
    mountpoint: str | None = None
    try:
        lines = Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    target = str(path.resolve())
    for line in lines:
        fields = line.split()
        if "-" not in fields:
            continue
        index = fields.index("-")
        if len(fields) <= index + 1:
            continue
        point = fields[4]
        if (target == point or target.startswith(point.rstrip("/") + "/")) and (
            mountpoint is None or len(point) > len(mountpoint)
        ):
            mountpoint = point
            fstype = fields[index + 1]
    return {"fstype": fstype, "mountpoint": mountpoint, "st_dev": device}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Positive control: container-local vs host bind, small-file reads."
    )
    parser.add_argument("--local", required=True)
    parser.add_argument("--host", required=True)
    parser.add_argument("--files", type=int, default=64)
    parser.add_argument("--bytes", type=int, default=4096)
    parser.add_argument("--iterations", type=int, default=20)
    parser.add_argument("--min-ratio", type=float, default=10.0)
    parser.add_argument(
        "--create",
        action="store_true",
        help="create the fixture in both directories (both must be writable)",
    )
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    local = Path(args.local)
    host = Path(args.host)
    if args.create:
        _prepare(local, args.files, args.bytes)
        _prepare(host, args.files, args.bytes)

    local_stats = _time_reads(local, args.iterations)
    host_stats = _time_reads(host, args.iterations)
    ratio = (
        host_stats["median_us"] / local_stats["median_us"]
        if local_stats["median_us"]
        else None
    )
    ok = ratio is not None and ratio >= args.min_ratio
    document = {
        "schema": SCHEMA,
        "ok": ok,
        "ratio_host_over_local": round(ratio, 3) if ratio is not None else None,
        "min_ratio": args.min_ratio,
        "local": {**local_stats, **_fs_class(local)},
        "host": {**host_stats, **_fs_class(host)},
        "reading": (
            "the container boundary is visible to this detector: a host mount is "
            "at least the floor slower per open"
            if ok
            else (
                "THE DETECTOR DOES NOT DISCRIMINATE on this host: a host mount is "
                "within the floor of a container-local path, so 'no host mount' "
                "cannot be concluded from per-open cost. Do not lower the floor; "
                "record this as a negative control result"
            )
        ),
        "method": (
            f"median of open+read+close per file, {args.iterations} iterations "
            f"x {args.files} files"
        ),
        "note": (
            "fixture writes and fsyncs are setup, not measurement; the two classes "
            "are measured in the same process, in the same order, minutes apart"
        ),
    }
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(document, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(document, indent=2, sort_keys=True))
    if ratio is None:
        return 2
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
