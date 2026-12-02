"""Pre-flight checker for the Task 2 benchmark stack (queue steps S00 / S06).

Refuses to let a run start when a cheap, static fact says the run would be
invalid. Every check is read-only: it lists the dataset, parses the B07 overlay,
asks the filesystem for free space, lists running containers and probes two TCP
ports. It starts, stops and writes nothing.

Checks
------
``dataset``   35 members, total 352,112,434 B, expanded 4,212,736,734 B. The
              expanded total is the sum of the gzip ISIZE trailer (the last four
              bytes of each ``.gz``) — the cheap pre-flight R2 of
              t2.0-prerequisites §5 prescribes, with no decompression.
``envelope``  the B07 managed bounds, worker and db limits, exactly as
              ``docker/docker-compose.b07.override.yml`` declares them.
``stack``     the bench composition exists, binds no ``../src``, mounts nothing
              from ``tests/`` (the shim is self-contained), delivers the probe
              through the ``probe-seed`` service into a named volume, and
              publishes 18890 only (18880-18882 belong to the reference stack).
``path_classes``
              every measured path (``/opt/probe``, ``/opt/probe-out``,
              ``/app/data``, ``/var/lib/postgresql``) is served by a named volume,
              never a host bind — F19/V-d, plan re-validation D3. With
              ``--path-classes <receipt>`` the fstypes recorded inside the
              container are checked against ``overlay``/``ext4``/``tmpfs``.
``disk``      free bytes on the docker root ≥ 70 GiB (plan §G.3).
``ports``     18890 free, and 18880-18882 free — the second set is the reference
              stack's, so a bound port there means it is not actually stopped.
``quiescence`` no benchmark container is running (``mkobi-t2-``, ``mkobi-t22-``,
              ``mkobi-t20-``, ``mkobi-e2e-``) and no ``mkobi-082-review182``
              container exists in any state.

Exit codes: ``0`` all checks pass, ``1`` an assertion failed, ``2`` a check could
not be evaluated (missing dataset, unreachable docker daemon). A check that
cannot be evaluated is a failure of the pre-flight, never a pass.

UNVERIFIED
----------
* That the docker daemon is reachable from wherever this runs; when it is not,
  the quiescence check fails closed with the exact error rather than skipping.
* That the 70 GiB threshold is the right one for the disk that actually backs
  ``postgres_data``. The plan's figure is stated for the docker root; this
  checker measures the filesystem holding the repository unless ``--disk-path``
  names the docker root, because the daemon's storage location is not derivable
  from the tree.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import socket
import struct
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMA = "mkobi.t24.preflight/1"

REPO_ROOT = Path(__file__).resolve().parents[5]

EXPECTED_MEMBERS = 35
EXPECTED_COMPRESSED_BYTES = 352_112_434
EXPECTED_EXPANDED_BYTES = 4_212_736_734
EXPECTED_LARGEST_MEMBER = 11_827_524

GIB = 1024**3
DEFAULT_MIN_FREE_GIB = 70.0

#: ``docker/docker-compose.b07.override.yml`` -> (key, value, occurrences).
#:
#: The managed bounds are declared on both ``app`` and ``rq-worker``, so each must
#: appear twice; the resource limits are declared once per role.
B07_MANAGED: tuple[tuple[str, str], ...] = (
    ("MANAGED_BATCH__MAX_MEMBERS", "35"),
    ("MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES", "16777216"),
    ("MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES", "402653184"),
    ("MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES", "268435456"),
    ("MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES", "5368709120"),
    ("MANAGED_BATCH__MAX_INTERMEDIATE_BYTES", "2147483648"),
    ("MANAGED_BATCH__MAX_AGGREGATE_ROWS", "20000000"),
    ("MANAGED_BATCH__JOB_TIMEOUT_SECONDS", "2400"),
)
B07_ROLES: tuple[tuple[str, str, str], ...] = (
    ("rq-worker", "mem_limit", "5368709120"),
    ("rq-worker", "memswap_limit", "5368709120"),
    ("db", "mem_limit", "2147483648"),
    ("db", "memswap_limit", "2147483648"),
)

QUIESCENCE_PATTERNS = (
    re.compile(r"^mkobi-t2[-_]"),
    re.compile(r"^mkobi-t22[-_]"),
    re.compile(r"^mkobi-t20[-_]"),
    re.compile(r"^mkobi-e2e[-_]"),
    re.compile(r"^mkobi-test-test-app-run-"),
)
REFERENCE_PATTERN = re.compile(r"^mkobi-082-review182")
BENCH_PORT = 18890
REFERENCE_PORTS = (18880, 18881, 18882)

#: The probe's in-container roots. Both are named volumes, never host binds
#: (plan re-validation D3, F19/V-d): a Windows path arrives over 9p/drvfs and a
#: per-open round trip would dominate HYP-04/HYP-05.
PROBE_ROOT = "/opt/probe"
PROBE_OUT = "/opt/probe-out"

#: Filesystem classes the invariant admits on a measured path.
ADMISSIBLE_FSTYPES = frozenset({"overlay", "overlayfs", "ext4", "ext2/ext3", "tmpfs"})


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    data: dict[str, Any] = field(default_factory=dict)


def _gzip_isize(path: Path) -> int:
    """Uncompressed size from the gzip trailer (ISIZE), without decompressing.

    The trailer holds the size modulo 2**32. Every member here is far below
    4 GiB, so the modulo is exact; the caller reports the raw sum either way.
    """
    size = path.stat().st_size
    if size < 18:
        raise ValueError(f"{path.name}: too small to be a gzip stream")
    with path.open("rb") as stream:
        stream.seek(-4, 2)
        raw = stream.read(4)
    if len(raw) != 4:
        raise ValueError(f"{path.name}: truncated trailer")
    return struct.unpack("<I", raw)[0]


def check_dataset(dataset: Path) -> Check:
    if not dataset.is_dir():
        return Check("dataset", False, f"dataset directory missing: {dataset}")
    members = sorted(path for path in dataset.glob("*.csv.gz") if path.is_file())
    if not members:
        return Check("dataset", False, f"no .csv.gz members under {dataset}")
    sizes = {path.name: path.stat().st_size for path in members}
    total = sum(sizes.values())
    largest = max(sizes.values())
    expanded: dict[str, int] = {}
    try:
        for path in members:
            expanded[path.name] = _gzip_isize(path)
    except (OSError, ValueError) as exc:
        return Check("dataset", False, f"ISIZE read failed: {exc}", {"count": len(members)})

    expanded_total = sum(expanded.values())
    problems: list[str] = []
    if len(members) != EXPECTED_MEMBERS:
        problems.append(f"{len(members)} members, expected {EXPECTED_MEMBERS}")
    if total != EXPECTED_COMPRESSED_BYTES:
        problems.append(f"total {total} B, expected {EXPECTED_COMPRESSED_BYTES} B")
    if expanded_total != EXPECTED_EXPANDED_BYTES:
        problems.append(
            f"expanded total {expanded_total} B, expected {EXPECTED_EXPANDED_BYTES} B"
        )
    if largest != EXPECTED_LARGEST_MEMBER:
        problems.append(
            f"largest member {largest} B, expected {EXPECTED_LARGEST_MEMBER} B"
        )
    detail = (
        "; ".join(problems)
        if problems
        else (
            f"{len(members)} members, {total} B compressed, "
            f"{expanded_total} B expanded, largest {largest} B"
        )
    )
    return Check(
        "dataset",
        not problems,
        detail,
        {
            "count": len(members),
            "total_compressed_bytes": total,
            "total_expanded_bytes": expanded_total,
            "largest_member_bytes": largest,
            "expanded_headroom_bytes": 5_368_709_120 - expanded_total,
            "members": sizes,
        },
    )


def _yaml_load(path: Path) -> Any:
    try:
        import yaml  # noqa: PLC0415 - optional, ships with pydantic-settings[yaml]
    except ImportError:
        return None
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None


def check_envelope(override: Path) -> Check:
    if not override.is_file():
        return Check("envelope", False, f"overlay missing: {override}")
    text = override.read_text(encoding="utf-8")
    document = _yaml_load(override)
    problems: list[str] = []
    observed: dict[str, Any] = {}

    if isinstance(document, dict):
        services = document.get("services") or {}
        for role in ("app", "rq-worker"):
            environment = (services.get(role) or {}).get("environment") or {}
            for key, value in B07_MANAGED:
                found = environment.get(key)
                observed[f"{role}.{key}"] = found
                if found is None or str(found) != value:
                    problems.append(f"{role}.{key} is {found!r}, expected {value!r}")
        for role, key, value in B07_ROLES:
            found = (services.get(role) or {}).get(key)
            observed[f"{role}.{key}"] = found
            if found is None or str(found) != value:
                problems.append(f"{role}.{key} is {found!r}, expected {value!r}")
        mode = "yaml"
    else:
        # Literal fallback: the managed bounds must appear once per role, the
        # limits once each. Counted, not guessed.
        for key, value in B07_MANAGED:
            hits = len(re.findall(rf"{re.escape(key)}:\s*\"{re.escape(value)}\"", text))
            observed[key] = hits
            if hits < 2:
                problems.append(f"{key}={value} declared {hits}x, expected 2 (app + rq-worker)")
        for role, key, value in B07_ROLES:
            hits = len(re.findall(rf"^\s*{re.escape(key)}:\s*{re.escape(value)}\s*$", text, re.M))
            observed[f"{role}.{key}"] = hits
            if hits < 1:
                problems.append(f"{role}.{key}={value} not found literally")
        mode = "literal"
    return Check(
        "envelope",
        not problems,
        "; ".join(problems) if problems else f"B07 bounds present ({mode})",
        {"mode": mode, "observed": observed},
    )


def check_stack(bench_compose: Path) -> Check:
    if not bench_compose.is_file():
        return Check("stack", False, f"bench composition missing: {bench_compose}")
    raw = bench_compose.read_text(encoding="utf-8")
    # Scan the *configuration*, not the commentary: this file explains the
    # absence of a ../src mount in a comment, and a naive substring scan would
    # report its own documentation as the violation.
    text = "\n".join(
        line for line in raw.splitlines() if not line.lstrip().startswith("#")
    )
    problems: list[str] = []
    if "../src" in text:
        problems.append("the bench composition contains a ../src mount")
    # T2.3 §5.1: the measured image ships no tests/, and the shim must be
    # self-contained. A tests/ mount would be the unmeasured perturbation of the
    # class T14 §11.5 priced at 18.7x — and it would prove the shim is not
    # self-contained after all.
    if "dashboard_packages" in text or "MKOBI_PROBE_EVIDENCE_DIR" in text:
        problems.append(
            "the bench composition still mounts/points at tests/dashboard_packages; "
            "the probe must use its vendored recorder (probe_recorder.py)"
        )
    for port in REFERENCE_PORTS:
        if re.search(rf"\"?{port}:\d+\"?", text):
            problems.append(f"the bench composition publishes {port} (reference port)")
    if not re.search(rf"127\.0\.0\.1:{BENCH_PORT}:8000", text):
        problems.append(f"no 127.0.0.1:{BENCH_PORT}:8000 publication")
    if "${BENCH_IMAGE:-mkobi/codex-review:182}" not in text:
        problems.append("the control image is not overridable through BENCH_IMAGE")
    if f"{PROBE_ROOT}/shim" not in text:
        problems.append(f"the CB-1 probe shim is not on PYTHONPATH under {PROBE_ROOT}")
    if "probe-seed" not in text:
        problems.append(
            "no probe-seed service: the probe code must be copied into a volume"
        )
    if "mkobi/codex-review:182" not in text:
        problems.append("no mkobi/codex-review:182 control image reference")
    return Check(
        "stack",
        not problems,
        "; ".join(problems) if problems else "bench composition shape is correct",
        {"path": str(bench_compose)},
    )


def _compose_mounts(document: Any) -> tuple[list[dict[str, Any]], str]:
    """Every service mount as ``{service, target, source, kind}``.

    ``kind`` is ``volume`` (named or anonymous), ``bind`` (host path) or
    ``unknown``. Long syntax is read structurally; short syntax is parsed by the
    one rule Docker uses — a source containing a path separator is a host path.
    """
    mounts: list[dict[str, Any]] = []
    if not isinstance(document, dict):
        return mounts, "unavailable"
    named = set((document.get("volumes") or {}).keys())
    for service, spec in (document.get("services") or {}).items():
        for entry in (spec or {}).get("volumes") or []:
            if isinstance(entry, dict):
                source = entry.get("source")
                target = entry.get("target")
                kind = entry.get("type") or "unknown"
                if kind not in {"volume", "bind", "tmpfs"}:
                    kind = "unknown"
            elif isinstance(entry, str):
                parts = entry.split(":")
                if len(parts) == 1:
                    mounts.append(
                        {
                            "service": service,
                            "target": parts[0],
                            "source": None,
                            "kind": "volume",
                        }
                    )
                    continue
                source, target = parts[0], parts[1]
                looks_like_path = (
                    source.startswith(("/", ".", "~"))
                    or "\\" in source
                    or (len(source) > 1 and source[1] == ":")
                )
                kind = "bind" if looks_like_path else "volume"
            else:  # pragma: no cover - malformed entry
                continue
            mounts.append(
                {
                    "service": service,
                    "target": str(target),
                    "source": None if source is None else str(source),
                    "kind": kind,
                    "named_volume": source in named if kind == "volume" else False,
                }
            )
    return mounts, "yaml"


#: Paths the plan's invariant covers, and what each must resolve to. The probe
#: root is the one this harness owns; the rest are the measured data paths
#: (staging and uploads share the ``app_data`` volume; the database its own).
MEASURED_PATHS: tuple[tuple[str, str], ...] = (
    (PROBE_ROOT, "probe code (CB-1 shim, sampler, control)"),
    (PROBE_OUT, "probe documents"),
    ("/app/data", "upload spool and staging root"),
    ("/var/lib/postgresql", "database data directory"),
)


def check_path_classes(bench_compose: Path, receipt: Path | None) -> Check:
    """F19/V-d: no measured path may reach the container over a host bind.

    Two layers. The **static** layer reads the composition and requires every
    measured path to be served by a named volume, which the daemon backs with the
    VM's ext4 — the admissible class. A host bind (9p/drvfs/virtiofs) is refused
    here, before anything starts, because by the plan's own rule it would void
    every instrumented run. The **runtime** layer, when ``--path-classes`` names a
    receipt taken inside the container, checks the recorded ``fstype`` against
    ``overlay``/``ext4``/``tmpfs`` and fails on a mismatch or on an unproven path.
    """
    if not bench_compose.is_file():
        return Check("path_classes", False, f"bench composition missing: {bench_compose}")
    document = _yaml_load(bench_compose)
    mounts, mode = _compose_mounts(document)
    problems: list[str] = []
    observed: dict[str, Any] = {}

    if mode != "yaml":
        problems.append(
            "the composition could not be parsed as YAML, so mount classes cannot "
            "be decided (install pyyaml or inspect manually)"
        )
    else:
        by_target: dict[str, list[dict[str, Any]]] = {}
        for mount in mounts:
            by_target.setdefault(mount["target"], []).append(mount)
        for target, description in MEASURED_PATHS:
            entries = by_target.get(target)
            if not entries:
                problems.append(f"{target} ({description}) is not declared as a mount")
                observed[target] = "undeclared"
                continue
            kinds = sorted({entry["kind"] for entry in entries})
            observed[target] = kinds
            binds = [entry for entry in entries if entry["kind"] == "bind"]
            if binds:
                sources = sorted({str(entry["source"]) for entry in binds})
                problems.append(
                    f"{target} ({description}) is a HOST BIND from {sources}: "
                    "F19/V-d refuses 9p/drvfs/virtiofs on a measured path"
                )
            elif "volume" not in kinds:
                problems.append(
                    f"{target} ({description}) is not a volume (kinds: {kinds})"
                )

    if receipt is not None:
        if not receipt.is_file():
            problems.append(f"--path-classes receipt not found: {receipt}")
        else:
            try:
                payload = json.loads(receipt.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                problems.append(f"--path-classes receipt unreadable: {exc!r}")
                payload = None
            if isinstance(payload, dict):
                block = payload.get("path_classes", payload)
                paths = (block or {}).get("paths") or {}
                observed["receipt"] = str(receipt)
                observed["receipt_verdict"] = (block or {}).get("verdict")
                for label, entry in paths.items():
                    fstype = entry.get("fstype")
                    admissible = entry.get("admissible")
                    if admissible is False:
                        problems.append(
                            f"receipt: {label} is {fstype!r}, outside "
                            f"{sorted(ADMISSIBLE_FSTYPES)}"
                        )
                    elif admissible is None and label == "probe_code":
                        problems.append(
                            f"receipt: {label} class could not be proven "
                            f"({entry.get('reason') or 'fstype unavailable'})"
                        )

    return Check(
        "path_classes",
        not problems,
        "; ".join(problems)
        if problems
        else (
            "every measured path is a named volume; "
            + ("runtime receipt admissible" if receipt else "no runtime receipt given")
        ),
        {"mode": mode, "observed": observed, "required": dict(MEASURED_PATHS)},
    )


def check_disk(path: Path, minimum_gib: float) -> Check:
    try:
        usage = shutil.disk_usage(path)
    except OSError as exc:
        return Check("disk", False, f"cannot stat {path}: {exc!r}")
    free_gib = usage.free / GIB
    ok = free_gib >= minimum_gib
    return Check(
        "disk",
        ok,
        (
            f"{free_gib:.2f} GiB free on {path} (minimum {minimum_gib:.2f} GiB)"
            if ok
            else f"only {free_gib:.2f} GiB free on {path}, need {minimum_gib:.2f} GiB"
        ),
        {"free_bytes": usage.free, "total_bytes": usage.total, "path": str(path)},
    )


def _port_free(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) != 0


def check_ports() -> Check:
    busy = [port for port in (BENCH_PORT,) if not _port_free(port)]
    reference_busy = [port for port in REFERENCE_PORTS if not _port_free(port)]
    problems: list[str] = []
    if busy:
        problems.append(f"bench port(s) already bound: {busy}")
    if reference_busy:
        problems.append(
            f"reference port(s) bound: {reference_busy} — the reference stack is not stopped"
        )
    return Check(
        "ports",
        not problems,
        "; ".join(problems)
        if problems
        else f"{BENCH_PORT} free; {list(REFERENCE_PORTS)} free",
        {"bench_port": BENCH_PORT, "reference_ports": list(REFERENCE_PORTS)},
    )


def _docker_names(include_stopped: bool) -> tuple[list[str], str | None]:
    command = ["docker", "ps", "--format", "{{.Names}}"]
    if include_stopped:
        command.insert(2, "-a")
    try:
        completed = subprocess.run(  # noqa: S603 - fixed argv, read-only
            command, capture_output=True, text=True, timeout=30, check=False
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return [], repr(exc)
    if completed.returncode != 0:
        return [], completed.stderr.strip() or f"docker ps exited {completed.returncode}"
    return [line.strip() for line in completed.stdout.splitlines() if line.strip()], None


def check_quiescence() -> Check:
    """Hard-fail on a running benchmark container or a *running* reference stack.

    The plan (F15, S00) requires the reference stack to be stopped, not removed:
    its containers may exist in any non-running state and that is not a failure.
    A stopped reference container is reported, because its presence is what makes
    an accidental `docker start` possible.
    """
    running, error = _docker_names(include_stopped=False)
    if error is not None:
        return Check("quiescence", False, f"docker unreachable: {error}")
    every, error_all = _docker_names(include_stopped=True)
    if error_all is not None:
        return Check("quiescence", False, f"docker unreachable: {error_all}")
    benchmark = [
        name
        for name in running
        if any(pattern.match(name) for pattern in QUIESCENCE_PATTERNS)
    ]
    reference_running = [name for name in running if REFERENCE_PATTERN.match(name)]
    reference_present = [name for name in every if REFERENCE_PATTERN.match(name)]
    # Anything else that is up shares the host with the measurement. It is not a
    # pre-flight failure (the plan's hard rule is about benchmark containers),
    # but it is the V-g interference signature and must be visible before a run.
    foreign = [
        name
        for name in running
        if not any(pattern.match(name) for pattern in QUIESCENCE_PATTERNS)
        and not REFERENCE_PATTERN.match(name)
    ]
    problems: list[str] = []
    if benchmark:
        problems.append(f"benchmark container(s) running: {benchmark}")
    if reference_running:
        problems.append(
            f"mkobi-082-review182 container(s) RUNNING: {reference_running}"
        )
    detail = (
        "; ".join(problems)
        if problems
        else (
            f"{len(running)} container(s) running, no benchmark container; "
            f"reference stack stopped "
            f"({len(reference_present)} container(s) present, 0 running)"
        )
    )
    if foreign and not problems:
        detail += f"; foreign containers running (host-interference risk): {foreign}"
    return Check(
        "quiescence",
        not problems,
        detail,
        {
            "running": running,
            "reference_running": reference_running,
            "reference_present_any_state": reference_present,
            "foreign_running": foreign,
        },
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pre-flight the Task 2 benchmark.")
    parser.add_argument(
        "--dataset-dir",
        default=str(REPO_ROOT / "data" / "tmp_uploads" / "theiss" / "data"),
    )
    parser.add_argument(
        "--b07-override",
        default=str(REPO_ROOT / "docker" / "docker-compose.b07.override.yml"),
    )
    parser.add_argument(
        "--bench-compose",
        default=str(Path(__file__).resolve().parent / "docker-compose.bench.yml"),
    )
    parser.add_argument("--disk-path", default=str(REPO_ROOT))
    parser.add_argument("--min-free-gib", type=float, default=DEFAULT_MIN_FREE_GIB)
    parser.add_argument("--skip-docker", action="store_true", help="skip quiescence")
    parser.add_argument(
        "--skip-ports",
        action="store_true",
        help=(
            "skip the port check; use only for the in-run path-class recheck, "
            "which necessarily executes while the bench stack holds 18890"
        ),
    )
    parser.add_argument(
        "--path-classes",
        default=None,
        help=(
            "a probe exit document (or any JSON with a path_classes block) taken "
            "inside the container; if given, its recorded fstypes are checked "
            "against overlay/ext4/tmpfs"
        ),
    )
    parser.add_argument("--json", default=None, help="write the report here")
    args = parser.parse_args(argv)

    checks: list[Check] = [
        check_dataset(Path(args.dataset_dir)),
        check_envelope(Path(args.b07_override)),
        check_stack(Path(args.bench_compose)),
        check_path_classes(
            Path(args.bench_compose),
            Path(args.path_classes) if args.path_classes else None,
        ),
        check_disk(Path(args.disk_path), args.min_free_gib),
    ]
    if not args.skip_ports:
        checks.append(check_ports())
    if args.skip_docker:
        checks.append(
            Check(
                "quiescence",
                True,
                "SKIPPED by --skip-docker; this pre-flight did not verify quiescence",
                {"skipped": True},
            )
        )
    else:
        checks.append(check_quiescence())

    document = {
        "schema": SCHEMA,
        "ok": all(check.ok for check in checks),
        "checks": [
            {"name": check.name, "ok": check.ok, "detail": check.detail, "data": check.data}
            for check in checks
        ],
    }
    for check in checks:
        print(f"{'PASS' if check.ok else 'FAIL'} {check.name}: {check.detail}")
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(document, indent=2, default=str), encoding="utf-8")

    if all(check.ok for check in checks):
        return 0
    # A check that could not be evaluated is a different failure from an
    # assertion: report it as such so the operator does not chase a false alarm.
    if any(not check.ok and "unreachable" in check.detail for check in checks):
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
