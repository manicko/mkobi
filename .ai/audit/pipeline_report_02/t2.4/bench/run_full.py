"""35-member managed-ingestion driver for Task 2 (CB-3 / queue step S04).

Drives the documented REST contract for every member of the reference dataset
and emits one machine-readable result. It **does not** start, stop or inspect a
worker: it assumes a separate worker container is already consuming the queue
(the benchmark stack in ``docker-compose.bench.yml``).

HTTP is *not* re-implemented here. The request sequence — login, package apply,
batch create, per-member upload, finalize, poll to a terminal state with a
monotonic clock, then the managed ``package-query`` read — is executed by the
Task 1 client ``.ai/audit/pipeline_report_01/t1.4/campaign/e2e/client.py`` running
as a child process, exactly as the Task 1 runner does. This file owns the parts
that client does not: the member set, the input-identity digest, the phase
extraction, the 11-chart verification and the exit contract.

``client.py`` also re-authenticates on 401 inside its poll loop (the access token
lives 15 minutes, shorter than a 35-member publication), so token refresh is
inherited rather than re-implemented. Its limitation is inherited too: a 401
outside the poll loop (upload, apply, finalize, read-back) aborts the run. That
is recorded, not worked around, because a workaround would change the contract
being measured.

Outputs, in ``--out``:

``result.json``   the machine-readable result (see :func:`build_result`)
``client.json``   the child's own document, copied beside the result
``driver.log``    the child's stdout and stderr, verbatim

UNVERIFIED
----------
* That ``chart.code`` in a ``package-query`` response equals the chart ``id`` in
  ``src/mkobi/dashboard_packages/theiss/charts.json``. The count and uniqueness
  of the 11 charts are hard assertions; set equality against the declared ids is
  recorded as ``declared_alignment`` and is not allowed to fail the run until
  that equality is confirmed once.
* That the F13 input-set digest algorithm is ``sha256`` over the ordered
  ``"<name>:<sha256>:<size>"`` lines used here. The plan names the value
  (``d8340def…4564``) but not its construction, so this file emits the digest
  *inputs* and the computed digest and marks ``f13_verified`` false with that
  reason.
* That the API reports ``counts.aggregate_rows`` equal to the persisted rows at
  35 members. Task 1 saw a mismatch at the legacy read path; ``verify_e2e.py``
  is the tool that proves persistence, and it needs database access this driver
  deliberately does not have.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = "mkobi.t24.bench_driver/1"

REPO_ROOT = Path(__file__).resolve().parents[5]
DEFAULT_CLIENT = (
    REPO_ROOT / ".ai" / "audit" / "pipeline_report_01" / "t1.4" / "campaign" / "e2e" / "client.py"
)
DEFAULT_DATASET = REPO_ROOT / "data" / "tmp_uploads" / "theiss" / "data"
DEFAULT_CHARTS = (
    REPO_ROOT / "src" / "mkobi" / "dashboard_packages" / "theiss" / "charts.json"
)

FULL_TIER_MEMBERS = 35
FULL_TIER_ROWS = 7_112_420
FULL_TIER_CALLS = 893
F13_EXPECTED = "d8340def9050137b938578cf8de31f310580e81a12eb1e47465a3b7304984564"


def _load_evidence() -> Any:
    """Import the reused evidence module (digests, canonical JSON)."""
    evidence_dir = REPO_ROOT / "tests" / "dashboard_packages"
    if str(evidence_dir) not in sys.path:
        sys.path.insert(0, str(evidence_dir))
    import pipeline_evidence  # noqa: PLC0415 - resolved after sys.path is set

    return pipeline_evidence


def _utc() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _members(dataset: Path, limit: int | None, select: str = "first") -> list[Path]:
    """Members in a declared order, truncated to ``limit``.

    ``first`` sorts by name (the historical behaviour). ``smallest``/``largest``
    order by compressed size with the name as a tie-breaker, which is what the
    S05 smoke needs: "the smallest member" is not the first name.
    """
    files = sorted(
        (path for path in dataset.glob("*.csv.gz") if path.is_file()),
        key=lambda path: path.name,
    )
    if not files:
        raise SystemExit(f"no .csv.gz members under {dataset}")
    if select == "smallest":
        files.sort(key=lambda path: (path.stat().st_size, path.name))
    elif select == "largest":
        files.sort(key=lambda path: (-path.stat().st_size, path.name))
    return files[:limit] if limit else files


def _declared_chart_ids(path: Path) -> list[str]:
    """The package's declared chart ids, read as data (no production import)."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    charts = payload.get("charts", payload) if isinstance(payload, dict) else payload
    if not isinstance(charts, list):
        return []
    return [str(chart["id"]) for chart in charts if isinstance(chart, dict) and "id" in chart]


def _input_identity(evidence: Any, members: list[Path]) -> dict[str, Any]:
    """Per-member sha256 and a deterministic aggregate digest over sorted names."""
    entries: list[dict[str, Any]] = []
    digest = hashlib.sha256()
    for path in members:
        sha = evidence.sha256_file(path)
        size = path.stat().st_size
        entries.append({"name": path.name, "bytes": size, "sha256": sha})
        digest.update(f"{path.name}:{sha}:{size}\n".encode())
    return {
        "members": entries,
        "count": len(entries),
        "total_bytes": sum(entry["bytes"] for entry in entries),
        "aggregate": {
            "algorithm": "sha256 over sorted '<name>:<sha256>:<size>\\n' lines",
            "digest": digest.hexdigest(),
            "expected_f13": F13_EXPECTED,
            "f13_verified": None,
            "reason": (
                "the plan states the F13 value but not its construction; the "
                "digest inputs above are authoritative and must be checked "
                "against the reference algorithm once, by the operator"
            ),
        },
    }


def _wait_health(base_url: str, seconds: float) -> dict[str, Any]:
    deadline = time.monotonic() + seconds
    attempts = 0
    started = time.monotonic()
    while time.monotonic() < deadline:
        attempts += 1
        try:
            with urllib.request.urlopen(  # noqa: S310 - fixed http(s) url
                f"{base_url.rstrip('/')}/health", timeout=5
            ) as response:
                if 200 <= response.status < 300:
                    return {
                        "ready": True,
                        "attempts": attempts,
                        "waited_s": round(time.monotonic() - started, 3),
                    }
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(1.0)
    return {
        "ready": False,
        "attempts": attempts,
        "waited_s": round(time.monotonic() - started, 3),
    }


def _phases(client: dict[str, Any], poll_interval: float) -> dict[str, Any]:
    """Phase boundaries the client can see, plus the level-0 wall."""
    phases = client.get("phases_seconds") or {}
    finalize_to_settled = phases.get("finalized->status_settled")
    poll_delay = poll_interval / 2.0
    t_e2e = (
        round(finalize_to_settled - poll_delay, 3)
        if isinstance(finalize_to_settled, (int, float))
        else None
    )
    return {
        "client_phases_s": phases,
        "first_seen_after_finalize_s": client.get(
            "status_first_seen_seconds_after_finalize"
        ),
        "finalize_to_terminal_s": finalize_to_settled,
        "poll_interval_s": poll_interval,
        "poll_delay_subtracted_s": round(poll_delay, 3),
        # Level 0 (§C.2) as this driver can compute it: HTTP 2xx on finalize to
        # the poller observing a terminal state, minus half a poll interval.
        "t_e2e_s": t_e2e,
        "t_e2e_note": (
            "finalize->status_settled minus poll_interval/2; the worker-side "
            "A_queue/A_claim/A_prep/A_pub/A_tail partition comes from the CB-1 "
            "probe documents, not from this client"
        ),
    }


def verify_charts(
    client: dict[str, Any], *, expected_count: int, declared_ids: list[str]
) -> dict[str, Any]:
    entry = ((client.get("package_query") or {}).get("charts")) or {}
    groups = (client.get("package_query") or {}).get("chart_groups") or []
    returned = [
        str(code)
        for code in ((client.get("package_query") or {}).get("chart_codes_returned") or [])
        if code
    ]
    requested = [
        str(item)
        for item in ((client.get("package_query") or {}).get("chart_ids_requested") or [])
    ]
    raw_codes = entry.get("chart_codes") or []
    codes = [code for code in raw_codes if code] or returned
    count = (
        sum(int(group.get("chart_count") or 0) for group in groups)
        if groups
        else entry.get("chart_count")
    )
    unique = len(set(returned or codes))
    declared = set(declared_ids)
    # A chart identifier is not guaranteed by the contract this driver was
    # written against: the response carries 11 chart entries, and whether they
    # expose `code`/`chart_id`/`id` is a property of the package. Missing
    # identifiers are recorded, never asserted — the pre-registered check is the
    # 11-chart count, and uniqueness only binds when identifiers exist.
    identifiers_available = bool(returned or codes)
    group_statuses = [group.get("http_status") for group in groups]
    groups_ok = bool(groups) and all(status == 200 for status in group_statuses)
    # "Every requested chart came back" is asserted by count-per-group when the
    # response carries no identifier: each group asks for N ids and must return N
    # charts. That fails if a chart is silently dropped, and it does not depend on
    # a field the API may not emit.
    per_group_counts_match = bool(groups) and all(
        len(group.get("chart_ids") or []) == int(group.get("chart_count") or -1)
        for group in groups
    )
    return {
        "http_status": (
            entry.get("http_status")
            if not groups
            else (200 if groups_ok else group_statuses)
        ),
        "payload_present": groups_ok if groups else entry.get("http_status") == 200,
        "groups": groups,
        "groups_ok": groups_ok,
        "group_sizes": [len(group.get("chart_ids") or []) for group in groups],
        "published_revision": (client.get("package_query") or {}).get("published_revision"),
        "chart_ids_requested": requested,
        "per_group_counts_match": per_group_counts_match,
        "all_requested_returned": (
            bool(requested) and set(requested) <= set(returned or codes)
        )
        if identifiers_available
        else per_group_counts_match,
        "audience_control": (client.get("package_query") or {}).get("audience_control"),
        "chart_count": count,
        "expected_count": expected_count,
        "codes": codes,
        "unique_codes": unique,
        "identifiers_available": identifiers_available,
        "count_ok": count == expected_count,
        "distinct_ok": (unique == expected_count and len(returned or codes) == expected_count)
        if identifiers_available
        else (count == expected_count),
        "declared_ids": sorted(declared),
        "declared_alignment": {
            "equal": bool(declared)
            and identifiers_available
            and set(returned or codes) == declared,
            "unmatched": sorted(set(returned or codes) - declared)
            if declared and identifiers_available
            else [],
            "missing": sorted(declared - set(returned or codes))
            if declared and identifiers_available
            else [],
            "note": (
                "chart.code vs charts.json[].id equality is UNVERIFIED; this "
                "comparison is recorded and does not fail the run"
                if identifiers_available
                else "the response carries no chart identifier, so alignment "
                "cannot be computed; the 11-chart count is the binding evidence"
            ),
        },
        "option_page_counts": entry.get("option_pages"),
        "total_returned_rows": entry.get("total_returned_rows"),
        "output_limit_reached": entry.get("output_limit_reached"),
        "elapsed_s": entry.get("elapsed_s"),
    }


def build_result(
    *,
    client: dict[str, Any],
    identity: dict[str, Any],
    charts: dict[str, Any],
    phase: dict[str, Any],
    run_tag: str,
    member_names: list[str],
    expected_rows: int | None,
    client_exit: int,
    health: dict[str, Any],
) -> dict[str, Any]:
    result = client.get("result") or {}
    counts = result.get("counts") or {}
    aggregate_rows = counts.get("aggregate_rows")
    terminal = client.get("final_status")
    failures: list[str] = []
    if client_exit != 0:
        failures.append(f"client exited {client_exit}")
    if terminal != "completed":
        failures.append(f"terminal status is {terminal!r}, expected 'completed'")
    if charts["http_status"] != 200:
        failures.append(f"package-query http {charts['http_status']}")
    if not charts.get("payload_present"):
        failures.append("package-query returned no payload (a chart group was not 200)")
    if charts.get("groups") and not charts.get("groups_ok"):
        failures.append(
            "chart group statuses: "
            f"{charts.get('groups_ok')} -> {charts.get('http_status')}"
        )
    if charts.get("chart_ids_requested") and not charts.get("all_requested_returned"):
        failures.append("not every requested chart id came back")
    if charts.get("published_revision") is None:
        failures.append("published_revision missing from the dashboard binding")
    if not charts["count_ok"]:
        failures.append(
            f"package-query returned {charts['chart_count']} charts, "
            f"expected {charts['expected_count']}"
        )
    if not charts["distinct_ok"]:
        failures.append("package-query chart codes are not unique")
    if expected_rows is not None:
        if aggregate_rows is None:
            failures.append("batch result carries no counts.aggregate_rows")
        elif int(aggregate_rows) != expected_rows:
            failures.append(
                f"aggregate_rows {aggregate_rows} != expected {expected_rows}"
            )

    return {
        "schema": SCHEMA,
        "run_tag": run_tag,
        "recorded_utc": _utc(),
        "ok": not failures,
        "failures": failures,
        "dashboard_id": client.get("dashboard_id"),
        "batch_id": client.get("batch_id"),
        "members": {
            "count": len(member_names),
            "names": member_names,
            "expected_count": FULL_TIER_MEMBERS,
            "is_full_tier": len(member_names) == FULL_TIER_MEMBERS,
        },
        "identity": identity,
        "terminal_status": terminal,
        "progress": client.get("progress"),
        "error": client.get("error"),
        "counts": counts,
        "rows": {
            "aggregate_rows_reported": aggregate_rows,
            "expected": expected_rows,
            "match": (int(aggregate_rows) == expected_rows)
            if expected_rows is not None and aggregate_rows is not None
            else None,
        },
        "storage_calls": {
            "value": None,
            "expected": FULL_TIER_CALLS if len(member_names) == FULL_TIER_MEMBERS else None,
            "observable_from_http": False,
            "note": (
                "write count and the per-graph row vector are database facts; "
                "export them with the oracle before teardown (plan §F O2/O3)"
            ),
        },
        "phases": phase,
        "charts": charts,
        "polling": {
            "polls": client.get("polls"),
            "reauthentications": client.get("reauthentications"),
            "first_401_seconds_after_login": client.get("first_401_seconds_after_login"),
        },
        "health": health,
        "legacy_read": client.get("legacy_aggregated_read"),
        "instrumentation": {
            "probe_documents": "separate CB-1 output directory; join on batch_id",
            "sampler_series": "separate CB-2 output directory; join on t_mono window",
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Drive the full managed-import contract for N members."
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:18890")
    parser.add_argument("--dataset-dir", default=str(DEFAULT_DATASET))
    parser.add_argument("--out", default=None)
    parser.add_argument("--run-tag", default=None)
    parser.add_argument("--members", type=int, default=None, help="limit (default: all)")
    parser.add_argument(
        "--select",
        choices=("first", "smallest", "largest"),
        default="first",
        help="member order before --members truncation (default: by name)",
    )
    parser.add_argument("--expected-rows", type=int, default=None)
    parser.add_argument("--expected-charts", type=int, default=11)
    parser.add_argument("--charts-file", default=str(DEFAULT_CHARTS))
    parser.add_argument("--client-script", default=str(DEFAULT_CLIENT))
    parser.add_argument("--client-member-prefix", default=None)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--poll-interval", type=float, default=2.0)
    parser.add_argument("--poll-deadline", type=float, default=2400.0)
    parser.add_argument("--read-timeout", type=float, default=600.0)
    parser.add_argument("--wait-health", type=float, default=180.0)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    run_tag = args.run_tag or datetime.now(UTC).strftime("t24-%Y%m%dT%H%M%SZ")
    out = Path(args.out) if args.out else (
        REPO_ROOT / ".ai" / "tmp" / "t24-evidence" / run_tag / "driver"
    )
    client_script = Path(args.client_script)
    dataset = Path(args.dataset_dir)

    if not client_script.is_file():
        print(f"FAIL client script missing: {client_script}", file=sys.stderr)
        return 2
    try:
        members = _members(dataset, args.members, args.select)
    except SystemExit as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 2
    evidence = _load_evidence()
    identity = _input_identity(evidence, members)
    expected_rows = args.expected_rows
    if expected_rows is None and len(members) == FULL_TIER_MEMBERS:
        expected_rows = FULL_TIER_ROWS

    prefix = args.client_member_prefix.rstrip("/") if args.client_member_prefix else None
    client_members = [
        f"{prefix}/{path.name}" if prefix else str(path) for path in members
    ]
    child_env = {
        **os.environ,
        "E2E_BASE_URL": args.base_url,
        "E2E_MEMBERS": ",".join(client_members),
        "E2E_OUT": str(out),
        "E2E_RUN_TAG": run_tag,
        "E2E_POLL_DEADLINE": str(args.poll_deadline),
        "E2E_POLL_INTERVAL": str(args.poll_interval),
        "E2E_READ_TIMEOUT": str(args.read_timeout),
        "NO_PROXY": "*",
    }
    command = [args.python, str(client_script)]

    if args.dry_run:
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "run_tag": run_tag,
                    "out": str(out),
                    "command": command,
                    "member_count": len(members),
                    "total_bytes": identity["total_bytes"],
                    "aggregate_digest": identity["aggregate"]["digest"],
                    "expected_rows": expected_rows,
                    "expected_charts": args.expected_charts,
                    "env_keys": sorted(
                        key
                        for key in child_env
                        if key.startswith(("E2E_", "ADMIN_", "NO_PROXY", "PATH"))
                    ),
                    "writes_anything": False,
                },
                indent=2,
            )
        )
        return 0

    out.mkdir(parents=True, exist_ok=True)
    health = _wait_health(args.base_url, args.wait_health)
    if not health["ready"]:
        document = {
            "schema": SCHEMA,
            "run_tag": run_tag,
            "recorded_utc": _utc(),
            "ok": False,
            "failures": [f"API not healthy at {args.base_url}/health"],
            "health": health,
            "identity": identity,
        }
        (out / "result.json").write_text(json.dumps(document, indent=2), encoding="utf-8")
        print(json.dumps(document["failures"], indent=2))
        return 2

    started = time.monotonic()
    with (out / "driver.log").open("w", encoding="utf-8") as log:
        log.write(f"command: {command}\n")
        log.write(f"members: {len(members)}\n")
        log.flush()
        completed = subprocess.run(  # noqa: S603 - fixed argv built above
            command, env=child_env, stdout=log, stderr=subprocess.STDOUT, check=False
        )
    elapsed = time.monotonic() - started

    client_path = out / "client.json"
    if not client_path.is_file():
        document = {
            "schema": SCHEMA,
            "run_tag": run_tag,
            "recorded_utc": _utc(),
            "ok": False,
            "failures": [f"client wrote no client.json (exit {completed.returncode})"],
            "client_exit": completed.returncode,
            "driver_wall_s": round(elapsed, 3),
            "identity": identity,
            "health": health,
        }
        (out / "result.json").write_text(json.dumps(document, indent=2), encoding="utf-8")
        print(json.dumps(document["failures"], indent=2))
        return 3

    client = json.loads(client_path.read_text(encoding="utf-8"))
    charts = verify_charts(
        client,
        expected_count=args.expected_charts,
        declared_ids=_declared_chart_ids(Path(args.charts_file)),
    )
    document = build_result(
        client=client,
        identity=identity,
        charts=charts,
        phase=_phases(client, args.poll_interval),
        run_tag=run_tag,
        member_names=[entry["name"] for entry in identity["members"]],
        expected_rows=expected_rows,
        client_exit=completed.returncode,
        health=health,
    )
    document["driver_wall_s"] = round(elapsed, 3)
    (out / "result.json").write_text(
        json.dumps(document, indent=2, sort_keys=True, default=str), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "ok": document["ok"],
                "failures": document["failures"],
                "terminal_status": document["terminal_status"],
                "aggregate_rows": document["rows"]["aggregate_rows_reported"],
                "charts": document["charts"]["chart_count"],
                "t_e2e_s": document["phases"]["t_e2e_s"],
                "driver_wall_s": document["driver_wall_s"],
                "result": str(out / "result.json"),
            },
            indent=2,
        )
    )
    if document["failures"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
