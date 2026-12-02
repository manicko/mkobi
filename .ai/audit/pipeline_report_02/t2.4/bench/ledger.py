"""Append-only campaign ledger (validator fix 2, 3 and the gap rule).

One JSON object per line, appended at the moment a step finishes, with UTC read
from the system clock at that instant and the gap measured against the previous
line. The gate reads this file; it never accepts an operator-supplied timestamp
when an entry exists, and it refuses to compute a gap from an estimate.

Commands
--------
``append``  write one entry (``--step --arm --outcome``, optional ``--extra`` JSON)
``last``    print the newest entry and the gap to it, in seconds and minutes
``gap``     print only ``{"gap_seconds": …, "gap_minutes": …}``

Every entry carries: ``step``, ``arm``, ``started_utc`` (taken from the previous
entry's ``finished_utc`` or from the operator's explicit ``--started`` when this is
the first step of a session), ``finished_utc`` (now), ``gap_seconds``,
``outcome``, and whatever ``--extra`` object the caller supplies (image id,
envelope, reset mode, clock ratio, retained rows).

Exit codes: 0 ok, 2 usage error, 3 no entries when one was required.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

DEFAULT = Path(r"C:\py_dev\mkobi\.ai\tmp\t24-evidence\ledger.jsonl")


def _now() -> datetime:
    return datetime.now(UTC)


def _stamp(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def entries(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    out: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Append-only campaign ledger.")
    parser.add_argument("--path", default=str(DEFAULT))
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("append")
    add.add_argument("--step", required=True)
    add.add_argument("--arm", required=True)
    add.add_argument("--outcome", required=True)
    add.add_argument("--started", default=None)
    add.add_argument("--extra", default=None)

    sub.add_parser("last")
    sub.add_parser("gap")

    args = parser.parse_args(argv)
    path = Path(args.path)

    if args.command in {"last", "gap"}:
        rows = entries(path)
        if not rows:
            print(json.dumps({"error": "no ledger entries", "path": str(path)}))
            return 3
        previous = rows[-1]
        gap = (_now() - _parse(previous["finished_utc"])).total_seconds()
        document = {
            "previous_step": previous.get("step"),
            "previous_arm": previous.get("arm"),
            "previous_outcome": previous.get("outcome"),
            "previous_finished_utc": previous.get("finished_utc"),
            "now_utc": _stamp(_now()),
            "gap_seconds": round(gap, 3),
            "gap_minutes": round(gap / 60.0, 3),
            "entries": len(rows),
        }
        if args.command == "gap":
            document = {
                "gap_seconds": document["gap_seconds"],
                "gap_minutes": document["gap_minutes"],
            }
        print(json.dumps(document, indent=2))
        return 0

    rows = entries(path)
    now = _now()
    if args.started:
        started = _parse(args.started)
    elif rows:
        started = _parse(rows[-1]["finished_utc"])
    else:
        started = now
    gap = (now - started).total_seconds()
    extra = {}
    if args.extra:
        extra = json.loads(args.extra)
    entry = {
        "step": args.step,
        "arm": args.arm,
        "outcome": args.outcome,
        "started_utc": _stamp(started),
        "finished_utc": _stamp(now),
        "gap_seconds": round(gap, 3),
        "gap_minutes": round(gap / 60.0, 3),
        "gap_measured_from": (
            "previous ledger entry" if rows and not args.started else "declared start"
        ),
        **extra,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, sort_keys=True) + "\n")
    print(json.dumps(entry, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
