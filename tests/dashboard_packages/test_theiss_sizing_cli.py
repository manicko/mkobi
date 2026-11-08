"""Behaviour tests for the bounded Theiss sizing CLI.

The CLI validates a closed versioned manifest against an approved read-only
source root, then delegates to the worker-equivalent adapter from
``theiss_prepare_capacity`` and writes one atomic sanitized evidence file.

Exit codes are the contract: ``0`` complete, ``1`` stopped, ``2`` refused
preflight. Every preflight refusal must reach **neither** preparation nor
publication, which is proven here by counting real adapter invocations, not by a
mock assertion.
"""

from __future__ import annotations

import dataclasses
import gzip
import hashlib
import json
import os
import signal
import subprocess
import sys
import threading
import textwrap
import time
from collections.abc import Sequence
from pathlib import Path

import pytest
from pydantic import ValidationError

from mkobi.config import ManagedBatchSettings
from tests.dashboard_packages import theiss_prepare_capacity as adapter
from tests.dashboard_packages import theiss_sizing_cli as cli
from tests.dashboard_packages.test_theiss_preprocessing import source_row

EXIT_COMPLETE = 0
EXIT_STOPPED = 1
EXIT_REFUSED = 2

EVIDENCE_FILENAME = "sizing-evidence.json"


def member_payload(rtg: str) -> bytes:
    header = ";".join(source_row().keys()) + "\n"
    body = ";".join(source_row(RtgPerSum=rtg).values()) + "\n"
    return gzip.compress((header + body).encode("utf-8"), 6, mtime=0)


def build_sources(root: Path, names: tuple[str, ...] = ("a.csv.gz", "b.csv.gz")) -> list[Path]:
    root.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for index, name in enumerate(names):
        path = root / name
        path.write_bytes(member_payload(str(100 + index)))
        paths.append(path)
    return paths


def manifest_for(
    paths: list[Path], *, settings: ManagedBatchSettings | None = None, **overrides: object
) -> dict[str, object]:
    values: dict[str, object] = {
        "schema_version": cli.SCHEMA_VERSION,
        "artifact_id": "mkobi-1.0.8-test",
        "worker_image_digest": "sha256:" + "a" * 64,
        "wheel_sha256": "b" * 64,
        "inputs": [
            {
                "path": path.name,
                "compressed_bytes": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
            for path in paths
        ],
        "settings": (settings or default_settings()).model_dump(),
        "max_elapsed_seconds": 600.0,
        "max_member_bytes": 64 * 1024 * 1024,
    }
    values.update(overrides)
    return values


def default_settings() -> ManagedBatchSettings:
    return ManagedBatchSettings(
        max_member_expanded_bytes=16 * 1024 * 1024,
        max_total_expanded_bytes=64 * 1024 * 1024,
        max_aggregate_rows=200_000,
        chunk_rows=8,
    )


def _write_manifest(tmp_path: Path, manifest: dict[str, object]) -> Path:
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


def _run_arguments(tmp_path: Path, manifest: dict[str, object], parent: Path) -> list[str]:
    """The argv one CLI run needs; the report parent is the caller's choice."""
    return [
        "--manifest", str(_write_manifest(tmp_path, manifest)),
        "--source-root", str(tmp_path / "sources"),
        "--scratch-root", str(tmp_path / "scratch"),
        "--output-dir", str(parent),
    ]


def run(
    tmp_path: Path,
    manifest: dict[str, object],
    *,
    source_root: Path | None = None,
    invoke: object | None = None,
    output_parent: Path | None = None,
) -> tuple[int, Path]:
    """Run the CLI once and return its exit code and **the run's own directory**.

    The report parent is the caller's; the CLI reserves a private run directory
    inside it. Returning that reserved directory keeps a caller's path venture
    comparable to the pre-062 evidence root, and `runs_under(parent)` lists every
    reservation so a test can prove exclusivity.
    """
    root = source_root or tmp_path / "sources"
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    parent = output_parent or tmp_path / "evidence"
    code = cli.main(
        [
            "--manifest",
            str(manifest_path),
            "--source-root",
            str(root),
            "--scratch-root",
            str(tmp_path / "scratch"),
            "--output-dir",
            str(parent),
        ],
        invoke=invoke or adapter.prepare_capacity,
    )
    return code, reserved_run(parent)


def runs_under(parent: Path) -> tuple[Path, ...]:
    """Every run directory the CLI reserved under ``parent``, newest name last."""
    if not parent.exists():
        return ()
    return tuple(sorted(path for path in parent.iterdir() if path.is_dir()))


def reserved_run(parent: Path, expected: int = 1) -> Path:
    """The newest reserved run directory, asserting exactly ``expected`` exist."""
    runs = runs_under(parent)
    if len(runs) != expected:
        listing = [path.name for path in parent.iterdir()] if parent.exists() else "absent"
        raise AssertionError(
            f"expected exactly {expected} reserved run directories, found {listing}"
        )
    return runs[-1]


def read_evidence(output: Path) -> dict[str, object]:
    payload = json.loads((output / EVIDENCE_FILENAME).read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def read_started(output: Path) -> dict[str, object]:
    """Read the pre-run document a hard kill leaves behind."""
    payload = json.loads((output / cli.STARTED_EVIDENCE_FILENAME).read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def read_started_run(parent: Path) -> dict[str, object]:
    """Read the started document from the run directory the CLI reserved under ``parent``."""
    return read_started(reserved_run(parent))


# --- Success path ------------------------------------------------------------


def test_a_complete_run_exits_zero_with_one_atomic_sanitized_evidence(tmp_path: Path) -> None:
    paths = build_sources(tmp_path / "sources")
    code, output = run(tmp_path, manifest_for(paths))

    assert code == EXIT_COMPLETE
    assert sorted(path.name for path in output.iterdir()) == [EVIDENCE_FILENAME]
    evidence = read_evidence(output)
    assert evidence["state"] == "complete"
    assert evidence["sanitized"] is True
    assert evidence["exit_code"] == EXIT_COMPLETE
    # Candidate identity and the ordered inventory digest are recorded.
    assert evidence["candidate"] == {
        "artifact_id": "mkobi-1.0.8-test",
        "worker_image_digest": "sha256:" + "a" * 64,
        "wheel_sha256": "b" * 64,
    }
    # The CLI records a digest of the ordered, verified manifest entries; the
    # adapter records the digest of the bytes it actually staged. Both exist.
    entries = manifest_for(paths)["inputs"]
    assert isinstance(entries, list)
    expected = hashlib.sha256(
        "".join(
            f"{entry['compressed_bytes']}:{entry['sha256']}:{entry['path']}\n"
            for entry in entries
        ).encode("utf-8")
    ).hexdigest()
    assert evidence["inventory_sha256"] == expected
    assert evidence["adapter"]["inventory"]["content_digest"] != ""
    # The evidence digest is recomputable from the file without the digest field.
    assert evidence["report_sha256"] == cli.evidence_digest(evidence)
    # Nothing host-specific leaks into the shared artefact.
    text = (output / EVIDENCE_FILENAME).read_text(encoding="utf-8")
    assert str(tmp_path) not in text
    assert "a.csv.gz" not in text


def test_status_is_deterministic_across_repeated_runs(tmp_path: Path) -> None:
    paths = build_sources(tmp_path / "sources")
    manifest = manifest_for(paths)
    first_code, first_output = run(tmp_path, manifest)
    first = read_evidence(first_output)
    replay = tmp_path / "replay"
    replay.mkdir()
    second_code, second_output = run(replay, manifest, source_root=tmp_path / "sources")
    second = read_evidence(second_output)
    assert first_code == second_code == EXIT_COMPLETE
    assert first["state"] == second["state"]
    assert first["inventory_sha256"] == second["inventory_sha256"]
    assert first["adapter"]["counts"] == second["adapter"]["counts"]


# --- Preflight refusals reach neither preparation nor publication ------------


class Recorder:
    """A real callable that records whether the adapter was ever entered."""

    def __init__(self) -> None:
        self.calls: list[tuple[object, object]] = []

    def __call__(self, paths: object, **kwargs: object) -> object:
        self.calls.append((paths, kwargs))
        return adapter.prepare_capacity(paths, **kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(lambda m: m["inputs"][0].update(sha256="0" * 64), id="sha256"),
        pytest.param(lambda m: m["inputs"][0].update(compressed_bytes=1), id="size"),
    ],
)
def test_a_content_mismatch_is_refused_inside_the_owned_run_directory(
    tmp_path: Path, mutate: object
) -> None:
    """A manifest that parses owns a private directory, and only it is written to."""
    paths = build_sources(tmp_path / "sources")
    manifest = manifest_for(paths)
    mutate(manifest)  # type: ignore[operator]
    recorder = Recorder()

    code, output = run(tmp_path, manifest, invoke=recorder)

    assert code == EXIT_REFUSED
    assert recorder.calls == [], "a refused preflight must never reach preparation"
    assert sorted(path.name for path in output.iterdir()) == [EVIDENCE_FILENAME]
    evidence = read_evidence(output)
    assert evidence["state"] == "refused"
    assert evidence["exit_code"] == EXIT_REFUSED


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(lambda m: m["inputs"].append(dict(m["inputs"][0])), id="duplicate"),
        pytest.param(lambda m: m.update(max_elapsed_seconds=float("inf")), id="nonfinite"),
        pytest.param(lambda m: m.update(schema_version=999), id="schema"),
        pytest.param(lambda m: m.update(artifact_id=""), id="empty-artifact"),
    ],
)
def test_an_unparseable_manifest_is_refused_before_any_run_directory(
    tmp_path: Path, mutate: object
) -> None:
    """A manifest that fails validation never reserves a run directory.

    Roots are checked first, then the manifest is parsed; a manifest that cannot
    be parsed owns nothing, so the run has no directory to write into and must
    not invent one. Only the exit status and log line record the refusal.
    """
    paths = build_sources(tmp_path / "sources")
    manifest = manifest_for(paths)
    mutate(manifest)  # type: ignore[operator]
    recorder = Recorder()
    parent = tmp_path / "evidence"

    code = cli.main(
        [
            "--manifest", str(_write_manifest(tmp_path, manifest)),
            "--source-root", str(tmp_path / "sources"),
            "--scratch-root", str(tmp_path / "scratch"),
            "--output-dir", str(parent),
        ],
        invoke=recorder,
    )

    assert code == EXIT_REFUSED
    assert recorder.calls == [], "a refused preflight must never reach preparation"
    assert runs_under(parent) == (), "a refused run must not reserve or write a directory"


def test_a_path_escaping_the_approved_root_is_refused(tmp_path: Path) -> None:
    sources = tmp_path / "sources"
    paths = build_sources(sources)
    outside = tmp_path / "outside.csv.gz"
    outside.write_bytes(paths[0].read_bytes())
    manifest = manifest_for(paths)
    manifest["inputs"][0]["path"] = "../outside.csv.gz"  # type: ignore[index]
    recorder = Recorder()
    parent = tmp_path / "evidence"
    code = cli.main(
        [
            "--manifest", str(_write_manifest(tmp_path, manifest)),
            "--source-root", str(sources),
            "--scratch-root", str(tmp_path / "scratch"),
            "--output-dir", str(parent),
        ],
        invoke=recorder,
    )
    assert code == EXIT_REFUSED
    assert recorder.calls == []
    # A traversal path is rejected by the manifest model, before any reservation.
    assert runs_under(parent) == ()


def test_a_symlink_escaping_the_approved_root_is_refused(tmp_path: Path) -> None:
    sources = tmp_path / "sources"
    paths = build_sources(sources)
    outside = tmp_path / "secret.csv.gz"
    outside.write_bytes(paths[0].read_bytes())
    escape = sources / "escape.csv.gz"
    escape.symlink_to(outside)
    manifest = manifest_for(paths)
    manifest["inputs"][0]["path"] = escape.name  # type: ignore[index]
    manifest["inputs"][0]["compressed_bytes"] = escape.stat().st_size  # type: ignore[index]
    manifest["inputs"][0]["sha256"] = hashlib.sha256(outside.read_bytes()).hexdigest()  # type: ignore[index]
    recorder = Recorder()
    code, _ = run(tmp_path, manifest, source_root=sources, invoke=recorder)
    assert code == EXIT_REFUSED
    assert recorder.calls == []


def test_a_report_root_inside_the_source_tree_is_refused(tmp_path: Path) -> None:
    sources = tmp_path / "sources"
    paths = build_sources(sources)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest_for(paths)), encoding="utf-8")
    recorder = Recorder()
    code = cli.main(
        [
            "--manifest",
            str(manifest_path),
            "--source-root",
            str(sources),
            "--scratch-root",
            str(tmp_path / "scratch"),
            "--output-dir",
            str(sources / "evidence"),
        ],
        invoke=recorder,  # type: ignore[arg-type]
    )
    assert code == EXIT_REFUSED
    assert recorder.calls == []
    assert not (sources / "evidence").exists()


# --- Stopped and hard-stop paths --------------------------------------------


def test_a_production_refusal_exits_one_with_partial_evidence(tmp_path: Path) -> None:
    paths = build_sources(tmp_path / "sources")
    tight = ManagedBatchSettings(
        max_member_expanded_bytes=8,
        max_total_expanded_bytes=64 * 1024 * 1024,
        max_aggregate_rows=200_000,
        chunk_rows=8,
    )
    code, output = run(tmp_path, manifest_for(paths, settings=tight))
    assert code == EXIT_STOPPED
    evidence = read_evidence(output)
    assert evidence["state"] == "stopped"
    assert evidence["exit_code"] == EXIT_STOPPED
    assert evidence["adapter"]["stop"] == adapter.CapacityStop.EXPANDED_BYTES.value
    assert evidence["approved"] is False


def test_a_hard_runner_stop_exits_one_with_safe_partial_evidence(tmp_path: Path) -> None:
    """An in-process stop after the started document truncates the run; not approval."""
    paths = build_sources(tmp_path / "sources")
    observed: dict[str, object] = {}

    class RunnerStop(BaseException):
        """Stands in for a stop raised inside the run's own call stack."""

    class StoppingRecorder:
        def __init__(self) -> None:
            self.started = False

        def __call__(self, paths: object, **kwargs: object) -> object:
            self.started = True
            # The started document must already exist before preparation begins.
            observed["started"] = read_started_run(tmp_path / "evidence")
            raise RunnerStop("in-process stop")

    recorder = StoppingRecorder()
    code, output = run(tmp_path, manifest_for(paths), invoke=recorder)
    assert recorder.started is True
    # The pre-run document is truthful: a run began, it is not a result, and it
    # can never be mistaken for approval.
    started = observed["started"]
    assert started["state"] == "started"
    assert started["approved"] is False
    assert "exit_code" not in started
    assert started["candidate"]["artifact_id"] == "mkobi-1.0.8-test"
    assert code == EXIT_STOPPED
    # The in-process stop is the cooperative exit-1 path; the final document
    # replaces the started one, so the directory holds exactly one file.
    assert sorted(path.name for path in output.iterdir()) == [EVIDENCE_FILENAME]
    evidence = read_evidence(output)
    assert evidence["state"] == "stopped"
    assert evidence["exit_code"] == EXIT_STOPPED
    assert evidence["approved"] is False
    assert evidence["stop_reason"] == cli.StopReason.RUNNER_STOP.value


def test_a_hard_kill_before_completion_leaves_only_the_started_document(tmp_path: Path) -> None:
    """A ``SIGKILL`` runs no Python code; only the pre-run document can survive it.

    The run is killed for real, from outside, in a child process. The tool cannot
    write anything after the started document, so the proof is: exit status
    ``-SIGKILL`` from the runner, a report directory holding exactly the started
    document, and no approval anywhere.
    """
    paths = build_sources(tmp_path / "sources")
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest_for(paths)), encoding="utf-8")
    output = tmp_path / "evidence"
    scratch = tmp_path / "scratch"
    ready = tmp_path / "preparing.marker"
    project_root = Path(__file__).resolve().parents[2]
    probe_path = str(project_root)
    script = textwrap.dedent(
        """
        import os, signal, sys, time
        from pathlib import Path
        from tests.dashboard_packages import theiss_sizing_cli as cli

        marker = Path(sys.argv[1])
        argv = sys.argv[2:]

        def hang(paths, **kwargs):
            marker.write_text("preparing", encoding="utf-8")
            time.sleep(60)
            raise AssertionError("the run should have been killed")

        cli.main(argv, invoke=hang)
        """
    )
    process = subprocess.Popen(
        [sys.executable, "-c", script, str(ready), "--manifest", str(manifest_path),
         "--source-root", str(tmp_path / "sources"), "--scratch-root", str(scratch),
         "--output-dir", str(output)],
        cwd=project_root,
        env={**os.environ, "PYTHONPATH": probe_path},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 60
        while not ready.exists():
            assert process.poll() is None, process.communicate()
            assert time.monotonic() < deadline, "the child never reached preparation"
            time.sleep(0.05)
        process.send_signal(signal.SIGKILL)
        process.wait(timeout=60)
    finally:
        if process.poll() is None:
            process.kill()

    # The runner's own status reports the kill; the tool never wrote exit 1.
    assert process.returncode == -signal.SIGKILL
    # The killed run owned exactly one directory, holding only the started artefact.
    run_directory = reserved_run(output)
    assert sorted(path.name for path in run_directory.iterdir()) == [cli.STARTED_EVIDENCE_FILENAME]
    started = read_started(run_directory)
    assert started["state"] == "started"
    assert started["approved"] is False
    assert "exit_code" not in started
    assert started["report_sha256"] == cli.evidence_digest(started)


def test_a_stop_during_staging_still_cleans_the_scratch(tmp_path: Path) -> None:
    paths = build_sources(tmp_path / "sources")
    scratch = tmp_path / "scratch"
    calls = {"count": 0}

    def cancel() -> None:
        calls["count"] += 1
        if calls["count"] >= 2:
            raise adapter.CapacityCancelled("caller requested stop")

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest_for(paths)), encoding="utf-8")
    output = tmp_path / "evidence"
    code = cli.main(
        [
            "--manifest",
            str(manifest_path),
            "--source-root",
            str(tmp_path / "sources"),
            "--scratch-root",
            str(scratch),
            "--output-dir",
            str(output),
        ],
        check_cancelled=cancel,
    )
    assert code == EXIT_STOPPED
    assert read_evidence(reserved_run(output))["stop_reason"] == adapter.CapacityStop.CANCELLED.value
    assert not scratch.exists() or [path for path in scratch.glob("mkobi-measure-*")] == []


# --- The closed manifest -----------------------------------------------------


def test_the_manifest_is_a_closed_versioned_model() -> None:
    valid = {
        "schema_version": cli.SCHEMA_VERSION,
        "artifact_id": "artifact",
        "worker_image_digest": "sha256:" + "a" * 64,
        "wheel_sha256": "b" * 64,
        "inputs": [
            {"path": "a.csv.gz", "compressed_bytes": 10, "sha256": "c" * 64},
        ],
        "settings": default_settings().model_dump(),
        "max_elapsed_seconds": 600.0,
        "max_member_bytes": 1024,
    }
    parsed = cli.SizingRunManifest.model_validate(valid)
    assert parsed.inputs[0].path == "a.csv.gz"
    # Extra fields are forbidden: the manifest is closed.
    with pytest.raises(ValidationError):
        cli.SizingRunManifest.model_validate(valid | {"unexpected": True})
    with pytest.raises(ValidationError):
        cli.SizingRunManifest.model_validate(valid | {"max_elapsed_seconds": float("nan")})
    with pytest.raises(ValidationError):
        cli.SizingRunManifest.model_validate(
            valid | {"inputs": [valid["inputs"][0], valid["inputs"][0]]}
        )
    with pytest.raises(ValidationError):
        cli.SizingRunManifest.model_validate(valid | {"inputs": [{"path": "/abs.csv.gz"}]})
    with pytest.raises(ValidationError):
        cli.SizingRunManifest.model_validate(valid | {"schema_version": 0})


# --- The ordered-contents digest binds the CLI to the staged bytes ----------


def test_the_authorization_and_contents_digests_are_separate_values(tmp_path: Path) -> None:
    """The path-aware approval digest and the ordered-contents digest differ.

    Approval names the approved locations; the staged contents do not. Keeping
    the two distinct is what lets the adapter be compared on contents alone.
    """
    paths = build_sources(tmp_path / "sources")
    manifest = cli.SizingRunManifest.model_validate(manifest_for(paths))
    authorization = cli._ordered_digest(manifest)
    contents = cli.ordered_contents_digest(manifest.inputs)
    assert authorization != contents
    # The contents digest is exactly the representation the adapter folds.
    expected = hashlib.sha256(
        "".join(f"{entry.compressed_bytes}:{entry.sha256}\n" for entry in manifest.inputs).encode()
    ).hexdigest()
    assert contents == expected


class TamperingRecorder:
    """Runs the real adapter, then reports different staged contents."""

    def __init__(self) -> None:
        self.report: adapter.CapacityReport | None = None

    def __call__(
        self,
        paths: Sequence[Path],
        *,
        settings: ManagedBatchSettings,
        scratch_parent: Path,
        expected: Sequence[adapter.ExpectedMember],
        check_cancelled: object = None,
    ) -> adapter.CapacityReport:
        report = adapter.prepare_capacity(
            paths,
            settings=settings,
            scratch_parent=scratch_parent,
            expected=expected,
        )
        self.report = dataclasses.replace(report, content_digest="0" * 64)
        return self.report


def test_a_contents_disagreement_is_not_a_complete_run(tmp_path: Path) -> None:
    """A report whose staged contents do not match the manifest cannot exit zero.

    The recorder claims completion over different bytes -- exactly what a stale or
    swapped source produces -- so the CLI must refuse it with the contents-mismatch
    stop reason rather than record a passing run.
    """
    paths = build_sources(tmp_path / "sources")
    recorder = TamperingRecorder()
    code, output = run(tmp_path, manifest_for(paths), invoke=recorder)
    assert code == EXIT_STOPPED
    evidence = read_evidence(output)
    assert evidence["stop_reason"] == cli.StopReason.CONTENTS_MISMATCH.value
    assert evidence["adapter"]["inventory"]["content_digest"] == "0" * 64


# --- Exclusive ownership of the evidence directory --------------------------


def test_roots_are_checked_before_the_manifest_is_parsed(tmp_path: Path) -> None:
    """An overlap is refused without the manifest ever being parsed.

    The manifest is unreadable (it does not exist), so a refusal that names the
    root overlap is only possible if the roots were resolved first. A run that
    reaches parsing instead would report an invalid manifest.
    """
    sources = tmp_path / "sources"
    build_sources(sources)
    recorder = Recorder()
    code = cli.main(
        [
            "--manifest", str(tmp_path / "absent" / "manifest.json"),
            "--source-root", str(sources),
            "--scratch-root", str(tmp_path / "scratch"),
            "--output-dir", str(sources / "evidence"),
        ],
        invoke=recorder,
    )
    assert code == EXIT_REFUSED
    assert recorder.calls == []
    assert not (sources / "evidence").exists()


def test_preexisting_evidence_survives_a_malformed_manifest(tmp_path: Path) -> None:
    """A refusal never touches a caller-owned directory or its earlier evidence."""
    paths = build_sources(tmp_path / "sources")
    parent = tmp_path / "evidence"
    parent.mkdir()
    kept = parent / "an-earlier-accepted-evidence.json"
    kept.write_text('{"verdict": "accepted"}', encoding="utf-8")
    malformed = manifest_for(paths)
    malformed["schema_version"] = 999

    code = cli.main(
        [
            "--manifest", str(_write_manifest(tmp_path, malformed)),
            "--source-root", str(tmp_path / "sources"),
            "--scratch-root", str(tmp_path / "scratch"),
            "--output-dir", str(parent),
        ],
        invoke=Recorder(),
    )

    assert code == EXIT_REFUSED
    assert kept.read_text(encoding="utf-8") == '{"verdict": "accepted"}'
    assert sorted(path.name for path in parent.iterdir()) == [kept.name]


def test_an_occupied_run_directory_is_refused_without_writing(tmp_path: Path) -> None:
    """A reservation that collides owns nothing and leaves the occupant intact."""
    parent = tmp_path / "evidence"
    parent.mkdir()
    occupied = parent / "already-taken"
    occupied.mkdir()
    marker = occupied / "someone-elses.json"
    marker.write_text("{}", encoding="utf-8")

    with pytest.raises(cli.SizingError) as raised:
        cli.reserve_run_directory(parent, "already-taken")

    assert raised.value.refusal is cli.Refusal.RUN_DIRECTORY_OCCUPIED
    assert sorted(path.name for path in occupied.iterdir()) == [marker.name]


def test_reservation_is_exclusive_under_real_concurrency(tmp_path: Path) -> None:
    """Two concurrent reservations of one name cannot both succeed.

    The threads race on the same private name; the filesystem decides, so exactly
    one wins and the other is refused rather than replacing the winner's files.
    """
    parent = tmp_path / "evidence"
    parent.mkdir()
    barrier = threading.Barrier(2)
    outcomes: list[str] = []
    lock = threading.Lock()

    def attempt() -> None:
        barrier.wait()
        try:
            run_directory = cli.reserve_run_directory(parent, "contended")
        except cli.SizingError as refusal:
            with lock:
                outcomes.append(refusal.refusal.value)
        else:
            # Prove the winner owns a directory no loser can see.
            (run_directory / "owned.txt").write_text("mine", encoding="utf-8")
            with lock:
                outcomes.append("reserved")

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert sorted(outcomes) == ["reserved", cli.Refusal.RUN_DIRECTORY_OCCUPIED.value]
    assert (parent / "contended" / "owned.txt").read_text(encoding="utf-8") == "mine"


def test_two_runs_of_one_candidate_get_distinct_directories(tmp_path: Path) -> None:
    """Successive runs never share or replace one directory's evidence."""
    paths = build_sources(tmp_path / "sources")
    parent = tmp_path / "evidence"
    first_code = cli.main(_run_arguments(tmp_path, manifest_for(paths), parent))
    first = reserved_run(parent)
    second_code = cli.main(_run_arguments(tmp_path, manifest_for(paths), parent))
    # Identify the second by exclusion, not by name order: the random suffix
    # ordering has nothing to do with which run created it.
    second = next(run for run in runs_under(parent) if run != first)

    assert (first_code, second_code) == (EXIT_COMPLETE, EXIT_COMPLETE)
    assert len(runs_under(parent)) == 2
    for run_directory in (first, second):
        assert read_evidence(run_directory)["state"] == "complete"


def test_a_symlink_alias_of_the_report_parent_cannot_escape_ownership(tmp_path: Path) -> None:
    """A report parent that is a symlink into the sources is resolved, not string-matched.

    The comparison uses resolved paths, so a link whose text is outside the source
    tree but whose target is inside it is refused like a literal overlap.
    """
    sources = tmp_path / "sources"
    paths = build_sources(sources)
    alias = tmp_path / "alias"
    alias.symlink_to(sources, target_is_directory=True)
    recorder = Recorder()
    code = cli.main(
        [
            "--manifest", str(_write_manifest(tmp_path, manifest_for(paths))),
            "--source-root", str(sources),
            "--scratch-root", str(tmp_path / "scratch"),
            "--output-dir", str(alias / "evidence"),
        ],
        invoke=recorder,
    )
    assert code == EXIT_REFUSED
    assert recorder.calls == []
    # The alias resolves into the source tree, so nothing may be created there.
    assert not (sources / "evidence").exists()


def test_a_cleanup_failure_after_preparation_is_not_a_complete_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The CLI refuses exit 0 when the scratch child survives a successful preparation.

    The adapter really prepares the batch and then reports a failed cleanup, which
    is exactly the hazard this task names, so the run must write stopped evidence
    with the cleanup reason and return the stopped exit code.
    """
    paths = build_sources(tmp_path / "sources")
    monkeypatch.setattr(adapter, "_remove_scratch", lambda scratch: adapter.CleanupState.FAILED)

    parent = tmp_path / "evidence"
    code = cli.main(_run_arguments(tmp_path, manifest_for(paths), parent))
    evidence = read_evidence(reserved_run(parent))

    assert code == EXIT_STOPPED
    assert evidence["state"] == "stopped"
    assert evidence["exit_code"] == EXIT_STOPPED
    assert evidence["stop_reason"] == cli.StopReason.CLEANUP_FAILED.value


def test_a_cleanup_failure_leaves_the_callers_evidence_parent_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refused run owns one directory and never rewrites a caller-owned file."""
    paths = build_sources(tmp_path / "sources")
    parent = tmp_path / "evidence"
    parent.mkdir()
    kept = parent / "earlier-accepted.json"
    kept.write_text('{"verdict": "accepted"}', encoding="utf-8")
    monkeypatch.setattr(adapter, "_remove_scratch", lambda scratch: adapter.CleanupState.FAILED)

    code = cli.main(_run_arguments(tmp_path, manifest_for(paths), parent))

    assert code == EXIT_STOPPED
    assert kept.read_text(encoding="utf-8") == '{"verdict": "accepted"}'
    assert sorted(path.name for path in parent.iterdir() if path.is_file()) == [kept.name]


# --- The approved isolation envelope (064) ----------------------------------


def test_the_public_entry_point_honours_the_manifest_wall_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run past ``max_elapsed_seconds`` stops before preparation starts.

    The approved bound is enforced through the same hook the adapter consults,
    so it applies in preflight too: ``invoke`` must never be entered and the run
    must return the cooperative-stop exit with cancellation evidence.
    """
    paths = build_sources(tmp_path / "sources")
    manifest = manifest_for(paths, max_elapsed_seconds=0.05)
    recorder = Recorder()
    parent = tmp_path / "evidence"

    # The entry stamps its start with the first observation of the clock; every
    # later observation is past the approved bound.
    original = cli.time.perf_counter
    observations = {"n": 0}

    def skewing_clock() -> float:
        observations["n"] += 1
        return original() + (0.0 if observations["n"] <= 1 else 1.0)

    monkeypatch.setattr(cli.time, "perf_counter", skewing_clock)
    code = cli.main(_run_arguments(tmp_path, manifest, parent), invoke=recorder)

    assert recorder.calls == [], "an expired deadline must stop before preparation"
    assert code == EXIT_STOPPED
    evidence = read_evidence(reserved_run(parent))
    assert evidence["state"] == "stopped"
    assert evidence["stop_reason"] == cli.StopReason.CANCELLED.value
    assert evidence["approved"] is False


def test_the_outer_hard_timeout_derives_from_the_approved_bound(tmp_path: Path) -> None:
    """The documented hard kill is computed from the manifest, never hand-written."""
    paths = build_sources(tmp_path / "sources")
    long_run = cli.SizingRunManifest.model_validate(manifest_for(paths, max_elapsed_seconds=120.0))
    assert cli.outer_hard_timeout(long_run) == "180s"
    short_run = cli.SizingRunManifest.model_validate(manifest_for(paths, max_elapsed_seconds=0.2))
    assert cli.outer_hard_timeout(short_run) == "61s"


def test_the_envelope_preflight_refuses_without_a_wall_bound(tmp_path: Path) -> None:
    """A real run that states no usable wall bound is refused before any work."""
    paths = build_sources(tmp_path / "sources")
    manifest = manifest_for(paths)
    # A non-positive wall bound is refused at parse; an absent one at the model.
    manifest["max_elapsed_seconds"] = 0.0
    recorder = Recorder()
    parent = tmp_path / "evidence"
    code = cli.main(_run_arguments(tmp_path, manifest, parent) + ["--envelope-bound"], invoke=recorder)

    assert recorder.calls == []
    assert code == EXIT_REFUSED
    assert runs_under(parent) == ()


def test_the_envelope_preflight_refuses_without_a_scratch_quota(tmp_path: Path) -> None:
    """A manifest whose settings state no positive compressed bound cannot parse.

    The closed settings model refuses a zero ceiling at parse time, which is the
    fail-closed outcome: the run is refused before it reserves a directory, so no
    evidence and no scratch child are produced.
    """
    paths = build_sources(tmp_path / "sources")
    manifest = manifest_for(paths)
    manifest["settings"]["max_total_compressed_bytes"] = 0
    recorder = Recorder()
    parent = tmp_path / "evidence"
    code = cli.main(_run_arguments(tmp_path, manifest, parent) + ["--envelope-bound"], invoke=recorder)

    assert recorder.calls == []
    assert code == EXIT_REFUSED
    assert runs_under(parent) == ()


def test_the_envelope_problems_name_each_missing_bound(tmp_path: Path) -> None:
    """The fail-closed check names the wall deadline and the scratch quota."""
    paths = build_sources(tmp_path / "sources")
    valid = cli.SizingRunManifest.model_validate(manifest_for(paths))
    assert cli._envelope_problems(valid) == []
    # A constructed model that violates the field bounds still names the bound.
    unbounded = valid.model_copy(update={"max_elapsed_seconds": 0.0})
    assert cli._envelope_problems(unbounded) == ["wall_deadline"]


def test_a_complete_envelope_lets_a_real_run_proceed(tmp_path: Path) -> None:
    """A manifest with every bound present passes the envelope preflight."""
    paths = build_sources(tmp_path / "sources")
    manifest = manifest_for(paths)
    assert cli._envelope_problems(cli.SizingRunManifest.model_validate(manifest)) == []
    parent = tmp_path / "evidence"
    code = cli.main(_run_arguments(tmp_path, manifest, parent) + ["--envelope-bound"])
    assert code == EXIT_COMPLETE
    assert read_evidence(reserved_run(parent))["state"] == "complete"


def test_the_deadline_also_reaches_the_production_callback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same bounded hook is what the adapter receives as ``check_cancelled``.

    The clock advances past the bound only *after* preparation has been entered,
    so the stop must come from the callback the adapter consults, not from the
    preflight that already passed.
    """
    paths = build_sources(tmp_path / "sources")
    manifest = manifest_for(paths, max_elapsed_seconds=0.05)
    parent = tmp_path / "evidence"
    entered: list[object] = []
    original = cli.time.perf_counter
    observations = {"n": 0}
    baseline: list[float] = []

    def skewing_clock() -> float:
        observations["n"] += 1
        now = original()
        if not baseline:
            baseline.append(now)
        # Past the bound from the third observation on: start, preflight, then in-run.
        return now + (0.0 if observations["n"] <= 2 else 1.0)

    class EnteringAdapter:
        def __call__(self, paths: object, **kwargs: object) -> object:
            entered.append(kwargs.get("check_cancelled"))
            hook = kwargs.get("check_cancelled")
            assert callable(hook)
            hook()
            raise AssertionError("the adapter must have been stopped by the hook")

    monkeypatch.setattr(cli.time, "perf_counter", skewing_clock)
    code = cli.main(_run_arguments(tmp_path, manifest, parent), invoke=EnteringAdapter())

    assert entered, "the adapter must be entered before the callback stop"
    assert code == EXIT_STOPPED
    assert read_evidence(reserved_run(parent))["stop_reason"] == cli.StopReason.CANCELLED.value


def test_a_disk_exhaustion_is_a_typed_resource_stop(tmp_path: Path) -> None:
    """A full scratch mount is reported as ``resource_exhausted``, not a generic stop."""
    paths = build_sources(tmp_path / "sources")
    manifest = manifest_for(paths)
    parent = tmp_path / "evidence"

    class FullDisk:
        def __call__(self, paths: object, **kwargs: object) -> object:
            raise OSError(28, "[Errno 28] No space left on device")

    code = cli.main(_run_arguments(tmp_path, manifest, parent), invoke=FullDisk())

    assert code == EXIT_STOPPED
    evidence = read_evidence(reserved_run(parent))
    assert evidence["state"] == "stopped"
    assert evidence["stop_reason"] == cli.StopReason.RESOURCE_EXHAUSTED.value


def test_a_wrapped_parquet_disk_error_is_also_a_resource_stop() -> None:
    """The parquet writer's wrapped ENOSPC message is recognised without a cause chain."""
    class ComputeError(Exception):
        pass

    wrapped = ComputeError(
        "parquet: File out of specification: underlying IO error: "
        "[Errno 28] No space left on device"
    )
    assert cli._is_disk_exhaustion(wrapped) is True
    assert cli._is_disk_exhaustion(ValueError("something else")) is False
