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
import textwrap
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import BinaryIO, cast

import pytest
from pydantic import ValidationError

from mkobi.config import ManagedBatchSettings
from tests.dashboard_packages import (
    theiss_prepare_capacity as adapter,
    theiss_sizing_cli as cli,
)
from tests.dashboard_packages.test_theiss_preprocessing import source_row

EXIT_COMPLETE = 0
EXIT_STOPPED = 1
EXIT_REFUSED = 2

EVIDENCE_FILENAME = "sizing-evidence.json"


def member_payload(rtg: str) -> bytes:
    header = ";".join(source_row().keys()) + "\n"
    body = ";".join(source_row(RtgPerSum=rtg).values()) + "\n"
    return gzip.compress((header + body).encode("utf-8"), 6, mtime=0)


def build_sources(
    root: Path, names: tuple[str, ...] = ("a.csv.gz", "b.csv.gz")
) -> list[Path]:
    root.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for index, name in enumerate(names):
        path = root / name
        path.write_bytes(member_payload(str(100 + index)))
        paths.append(path)
    return paths


def manifest_for(
    paths: list[Path],
    *,
    settings: ManagedBatchSettings | None = None,
    **overrides: object,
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


def _run_arguments(
    tmp_path: Path, manifest: dict[str, object], parent: Path
) -> list[str]:
    """The argv one CLI run needs; the report parent is the caller's choice."""
    return [
        "--manifest",
        str(_write_manifest(tmp_path, manifest)),
        "--source-root",
        str(tmp_path / "sources"),
        "--scratch-root",
        str(tmp_path / "scratch"),
        "--output-dir",
        str(parent),
    ]


def run(
    tmp_path: Path,
    manifest: dict[str, object],
    *,
    source_root: Path | None = None,
    invoke: object | None = None,
    output_parent: Path | None = None,
    check_cancelled: Callable[[], None] | None = None,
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
        check_cancelled=check_cancelled,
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
        listing = (
            [path.name for path in parent.iterdir()] if parent.exists() else "absent"
        )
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
    payload = json.loads(
        (output / cli.STARTED_EVIDENCE_FILENAME).read_text(encoding="utf-8")
    )
    assert isinstance(payload, dict)
    return payload


def read_started_run(parent: Path) -> dict[str, object]:
    """Read the started document from the run directory the CLI reserved under ``parent``."""
    return read_started(reserved_run(parent))


# --- Success path ------------------------------------------------------------


def test_a_complete_run_exits_zero_with_one_atomic_sanitized_evidence(
    tmp_path: Path,
) -> None:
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


def test_a_tag_only_or_mismatched_worker_image_is_refused(tmp_path: Path) -> None:
    """An envelope must name a pinned reference at the approved digest."""
    tagged = dict(APPROVED_ENVELOPE) | {
        "worker_image": "registry.internal:5000/mkobi/worker:latest"
    }
    with pytest.raises(ValidationError):
        cli.ContainerEnvelope.model_validate(tagged)

    other = dict(APPROVED_ENVELOPE) | {
        "worker_image": "registry.internal:5000/mkobi/worker@sha256:" + "b" * 64
    }
    with pytest.raises(ValidationError):
        cli.ContainerEnvelope.model_validate(other)

    # And a real run refuses a manifest whose envelope omits the reference,
    # before a single source byte is hashed.
    paths = build_sources(tmp_path / "sources")
    recorder = Recorder()
    parent = tmp_path / "evidence"
    without_reference = {
        key: value for key, value in APPROVED_ENVELOPE.items() if key != "worker_image"
    }
    hashed: list[Path] = []

    def watching_digest(path: Path, limit: int, check: object = None) -> str:
        hashed.append(path)
        return "0" * 64

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(cli, "_digest", watching_digest)
        code = cli.main(
            _run_arguments(
                tmp_path, manifest_with_envelope(paths, without_reference), parent
            )
            + ["--envelope-bound"],
            invoke=recorder,
            observe=lambda scratch: observed(),
        )

    assert code == EXIT_REFUSED
    assert recorder.calls == []
    assert hashed == []
    evidence = read_evidence(reserved_run(parent))
    assert evidence["refusal"] == cli.Refusal.ENVELOPE_INCOMPLETE.value
    assert "worker_image_reference" in str(evidence["error"])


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
    tmp_path: Path, mutate: Callable[[dict[str, object]], None]
) -> None:
    """A manifest that parses owns a private directory, and only it is written to."""
    paths = build_sources(tmp_path / "sources")
    manifest = manifest_for(paths)
    mutate(manifest)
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
        pytest.param(
            lambda m: m["inputs"].append(dict(m["inputs"][0])), id="duplicate"
        ),
        pytest.param(
            lambda m: m.update(max_elapsed_seconds=float("inf")), id="nonfinite"
        ),
        pytest.param(lambda m: m.update(schema_version=999), id="schema"),
        pytest.param(lambda m: m.update(artifact_id=""), id="empty-artifact"),
    ],
)
def test_an_unparseable_manifest_is_refused_before_any_run_directory(
    tmp_path: Path, mutate: Callable[[dict[str, object]], None]
) -> None:
    """A manifest that fails validation never reserves a run directory.

    Roots are checked first, then the manifest is parsed; a manifest that cannot
    be parsed owns nothing, so the run has no directory to write into and must
    not invent one. Only the exit status and log line record the refusal.
    """
    paths = build_sources(tmp_path / "sources")
    manifest = manifest_for(paths)
    mutate(manifest)
    recorder = Recorder()
    parent = tmp_path / "evidence"

    code = cli.main(
        [
            "--manifest",
            str(_write_manifest(tmp_path, manifest)),
            "--source-root",
            str(tmp_path / "sources"),
            "--scratch-root",
            str(tmp_path / "scratch"),
            "--output-dir",
            str(parent),
        ],
        invoke=recorder,
    )

    assert code == EXIT_REFUSED
    assert recorder.calls == [], "a refused preflight must never reach preparation"
    assert runs_under(parent) == (), (
        "a refused run must not reserve or write a directory"
    )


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
            "--manifest",
            str(_write_manifest(tmp_path, manifest)),
            "--source-root",
            str(sources),
            "--scratch-root",
            str(tmp_path / "scratch"),
            "--output-dir",
            str(parent),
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


def test_a_hard_runner_stop_exits_one_with_safe_partial_evidence(
    tmp_path: Path,
) -> None:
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


def test_a_hard_kill_before_completion_leaves_only_the_started_document(
    tmp_path: Path,
) -> None:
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
        [
            sys.executable,
            "-c",
            script,
            str(ready),
            "--manifest",
            str(manifest_path),
            "--source-root",
            str(tmp_path / "sources"),
            "--scratch-root",
            str(scratch),
            "--output-dir",
            str(output),
        ],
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
    assert sorted(path.name for path in run_directory.iterdir()) == [
        cli.STARTED_EVIDENCE_FILENAME
    ]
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
    assert (
        read_evidence(reserved_run(output))["stop_reason"]
        == adapter.CapacityStop.CANCELLED.value
    )
    assert (
        not scratch.exists() or [path for path in scratch.glob("mkobi-measure-*")] == []
    )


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
        cli.SizingRunManifest.model_validate(
            valid | {"max_elapsed_seconds": float("nan")}
        )
    with pytest.raises(ValidationError):
        cli.SizingRunManifest.model_validate(
            valid | {"inputs": [valid["inputs"][0], valid["inputs"][0]]}
        )
    with pytest.raises(ValidationError):
        cli.SizingRunManifest.model_validate(
            valid | {"inputs": [{"path": "/abs.csv.gz"}]}
        )
    with pytest.raises(ValidationError):
        cli.SizingRunManifest.model_validate(valid | {"schema_version": 0})


# --- The ordered-contents digest binds the CLI to the staged bytes ----------


def test_the_authorization_and_contents_digests_are_separate_values(
    tmp_path: Path,
) -> None:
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
        "".join(
            f"{entry.compressed_bytes}:{entry.sha256}\n" for entry in manifest.inputs
        ).encode()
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
            "--manifest",
            str(tmp_path / "absent" / "manifest.json"),
            "--source-root",
            str(sources),
            "--scratch-root",
            str(tmp_path / "scratch"),
            "--output-dir",
            str(sources / "evidence"),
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
            "--manifest",
            str(_write_manifest(tmp_path, malformed)),
            "--source-root",
            str(tmp_path / "sources"),
            "--scratch-root",
            str(tmp_path / "scratch"),
            "--output-dir",
            str(parent),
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


def test_a_symlink_alias_of_the_report_parent_cannot_escape_ownership(
    tmp_path: Path,
) -> None:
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
            "--manifest",
            str(_write_manifest(tmp_path, manifest_for(paths))),
            "--source-root",
            str(sources),
            "--scratch-root",
            str(tmp_path / "scratch"),
            "--output-dir",
            str(alias / "evidence"),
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
    monkeypatch.setattr(
        adapter, "_remove_scratch", lambda scratch: adapter.CleanupState.FAILED
    )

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
    monkeypatch.setattr(
        adapter, "_remove_scratch", lambda scratch: adapter.CleanupState.FAILED
    )

    code = cli.main(_run_arguments(tmp_path, manifest_for(paths), parent))

    assert code == EXIT_STOPPED
    assert kept.read_text(encoding="utf-8") == '{"verdict": "accepted"}'
    assert sorted(path.name for path in parent.iterdir() if path.is_file()) == [
        kept.name
    ]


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

    # The entry stamps its start with the first observation of the clock. The
    # deadline is consulted next: once during input verification and once by the
    # preflight hook, so the second observation already reports an expiry and the
    # run must stop before the adapter is entered.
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
    long_run = cli.SizingRunManifest.model_validate(
        manifest_for(paths, max_elapsed_seconds=120.0)
    )
    assert cli.outer_hard_timeout(long_run) == "180s"
    short_run = cli.SizingRunManifest.model_validate(
        manifest_for(paths, max_elapsed_seconds=0.2)
    )
    assert cli.outer_hard_timeout(short_run) == "61s"


def test_the_envelope_preflight_refuses_without_a_wall_bound(tmp_path: Path) -> None:
    """A real run that states no usable wall bound is refused before any work."""
    paths = build_sources(tmp_path / "sources")
    manifest = manifest_for(paths)
    # A non-positive wall bound is refused at parse; an absent one at the model.
    manifest["max_elapsed_seconds"] = 0.0
    recorder = Recorder()
    parent = tmp_path / "evidence"
    code = cli.main(
        _run_arguments(tmp_path, manifest, parent) + ["--envelope-bound"],
        invoke=recorder,
    )

    assert recorder.calls == []
    assert code == EXIT_REFUSED
    assert runs_under(parent) == ()


def test_the_envelope_problems_name_each_missing_bound(tmp_path: Path) -> None:
    """The fail-closed check names the wall deadline, the only bound it owns.

    The compressed ceiling is declared ``gt=0`` by the closed settings model, so
    it cannot reach this check and no branch claims to validate it; the test pins
    that the wall deadline is the single reachable bound.
    """
    paths = build_sources(tmp_path / "sources")
    valid = cli.SizingRunManifest.model_validate(
        manifest_with_envelope(paths, dict(APPROVED_ENVELOPE))
    )
    assert cli._envelope_problems(valid) == []
    # A constructed model that violates the field bounds still names the bound.
    unbounded = valid.model_copy(update={"max_elapsed_seconds": 0.0})
    assert cli._envelope_problems(unbounded) == ["wall_deadline"]


def test_a_complete_envelope_lets_a_real_run_proceed(tmp_path: Path) -> None:
    """A manifest with every bound present passes the envelope preflight."""
    paths = build_sources(tmp_path / "sources")
    manifest = manifest_with_envelope(paths, dict(APPROVED_ENVELOPE))
    assert cli._envelope_problems(cli.SizingRunManifest.model_validate(manifest)) == []
    parent = tmp_path / "evidence"
    code = cli.main(
        _run_arguments(tmp_path, manifest, parent) + ["--envelope-bound"],
        observe=lambda scratch: observed(),
    )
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
    clock = Clock(cli.time.perf_counter())

    class EnteringAdapter:
        def __call__(self, paths: object, **kwargs: object) -> object:
            entered.append(kwargs.get("check_cancelled"))
            hook = kwargs.get("check_cancelled")
            assert callable(hook)
            # The run is healthy until preparation is entered; only now does the
            # clock cross the approved bound, so the stop must come from the hook
            # the adapter itself consults during staging.
            clock.advance(60.0)
            hook()
            raise AssertionError("the adapter must have been stopped by the hook")

    monkeypatch.setattr(cli.time, "perf_counter", clock)
    code = cli.main(
        _run_arguments(tmp_path, manifest, parent), invoke=EnteringAdapter()
    )

    assert entered, "the adapter must be entered before the callback stop"
    assert code == EXIT_STOPPED
    assert (
        read_evidence(reserved_run(parent))["stop_reason"]
        == cli.StopReason.CANCELLED.value
    )


# --- The deadline bounds input verification (072) ---------------------------


class GrowingSource:
    """Serves ``stream.read`` for one input and appends to the file after each block.

    It is a real file on disk, opened through the normal ``Path.open`` path, so
    the preflight hashes genuine bytes. Growth happens **after** the block is
    handed back, which is exactly the race the preflight bound exists to survive:
    an unbounded reader would never reach the end of a file that keeps growing.
    """

    def __init__(
        self, path: Path, growth_bytes: int, original: Callable[..., object]
    ) -> None:
        self.path = path
        self.growth_bytes = growth_bytes
        self.original = original
        self.bytes_delivered = 0
        self.blocks_read = 0

    def open(self, target: Path, *args: object, **kwargs: object) -> object:
        """Wrap one binary read of the input under test through the real opener."""
        return _GrowingStream(self, self.original(target, *args, **kwargs))


class _GrowingStream:
    """Context manager around one handle: count delivered bytes, then grow the file."""

    def __init__(self, owner: GrowingSource, stream: object) -> None:
        self._owner = owner
        self._stream: BinaryIO = cast(BinaryIO, stream)

    def read(self, size: int = -1) -> bytes:
        block = self._stream.read(size)
        self._owner.blocks_read += 1
        self._owner.bytes_delivered += len(block)
        with self._owner.path.open("ab") as grown:
            grown.write(b"\0" * self._owner.growth_bytes)
        return block

    def __enter__(self) -> _GrowingStream:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._stream.close()


class Clock:
    """A controllable monotonic clock: only ``advance`` moves it forward."""

    def __init__(self, start: float) -> None:
        self.start = start
        self.now = start
        self.observations = 0

    def __call__(self) -> float:
        self.observations += 1
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_a_clock_expiring_during_an_input_hash_stops_before_preparation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A hash that outlives the approved bound stops the run before preparation.

    The clock is frozen for the whole run, so the only way it can expire is if
    the hash itself advances it -- which is what a large source does on a real
    clock. The deadline must therefore already exist and be consulted *inside*
    input verification: a deadline constructed after verification would read a
    healthy clock and prepare anyway. The caller supplies no hook at all, so the
    stop can only come from the manifest's own wall bound.
    """
    paths = build_sources(tmp_path / "sources", names=("a.csv.gz",))
    manifest = manifest_for(paths, max_elapsed_seconds=0.05)
    clock = Clock(cli.time.perf_counter())
    parent = tmp_path / "evidence"
    blocks: list[int] = []

    def hash_for_an_hour(target: Path, *args: object, **kwargs: object) -> object:
        # The hash is where a real run spends its wall time. Blocks are capped at
        # a few bytes so a small fixture still spans several hash chunks: an
        # unbounded digest would read every one, while a deadline-aware digest
        # stops handing out blocks as soon as the approved bound has passed.
        mode = str(args[0] if args else kwargs.get("mode", "r"))
        stream = cast(BinaryIO, open(target, mode))  # noqa: SIM115 - the caller owns the handle
        if target.name != "a.csv.gz":
            return stream

        class Expiring:
            def read(self, size: int = -1) -> bytes:
                block = stream.read(min(size, 8) if size > 0 else 8)
                blocks.append(len(block))
                if block:
                    clock.advance(1.0)
                return block

            def __enter__(self) -> Expiring:
                return self

            def __exit__(self, *exc_info: object) -> None:
                stream.close()

        return Expiring()

    recorder = Recorder()
    monkeypatch.setattr(cli.time, "perf_counter", clock)
    monkeypatch.setattr(Path, "open", hash_for_an_hour)
    try:
        code = cli.main(_run_arguments(tmp_path, manifest, parent), invoke=recorder)
    finally:
        monkeypatch.undo()

    approved_blocks = -(-paths[0].stat().st_size // 8)
    assert blocks and blocks[0] > 0, "the run must have hashed real input bytes"
    assert len(blocks) < approved_blocks, (
        f"the hash read {len(blocks)} of {approved_blocks} blocks: "
        "an expired deadline must stop it mid-file, not after the whole digest"
    )
    assert recorder.calls == [], (
        "an expired deadline must stop before the adapter is entered"
    )
    assert code == EXIT_STOPPED
    run_directory = reserved_run(parent)
    evidence = read_evidence(run_directory)
    assert evidence["state"] == "stopped"
    assert evidence["exit_code"] == EXIT_STOPPED
    assert evidence["stop_reason"] == cli.StopReason.CANCELLED.value
    assert evidence["approved"] is False
    assert evidence["adapter"] is None
    # The started document is superseded: an early cancellation still reports.
    assert sorted(path.name for path in run_directory.iterdir()) == [EVIDENCE_FILENAME]


def test_a_source_that_grows_during_the_collect_never_reads_past_its_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The collect phase stops at the approved size even while the file grows.

    Each block read appends more bytes to the file, so an unbounded hash would
    keep reading a file that never ends. The preflight must charge the approved
    per-member size before it hands a block back, name the size disagreement, and
    never enter the adapter.
    """
    paths = build_sources(tmp_path / "sources", names=("a.csv.gz",))
    approved = paths[0].stat().st_size

    def real_open(target: Path, *args: object, **kwargs: object) -> object:
        """The unpatched binary/text opener for a path."""
        mode = str(args[0] if args else kwargs.get("mode", "r"))
        return open(target, mode)  # noqa: SIM115 - the caller owns the handle

    grown = GrowingSource(paths[0], growth_bytes=8 * 1024 * 1024, original=real_open)
    manifest = manifest_for(paths)
    recorder = Recorder()
    parent = tmp_path / "evidence"
    # The manifest is written by the real opener; only the input under test is
    # replaced, and only for its binary read.
    arguments = _run_arguments(tmp_path, manifest, parent)

    def growing_open(target: Path, *args: object, **kwargs: object) -> object:
        mode = str(args[0] if args else kwargs.get("mode", "r"))
        if target.name == paths[0].name and mode == "rb":
            return grown.open(target, *args, **kwargs)
        return open(target, mode)  # noqa: SIM115 - the caller owns the handle

    monkeypatch.setattr(Path, "open", growing_open)
    try:
        code = cli.main(arguments, invoke=recorder)
    finally:
        monkeypatch.undo()

    assert code == EXIT_REFUSED
    assert recorder.calls == [], "a grown source must be refused before preparation"
    # Every delivered block makes the file deeper than one hash chunk, so an
    # unbounded reader would keep pulling blocks forever. A bounded reader stops
    # as soon as the cumulative total would cross the approved size: the block
    # that crosses it is refused and nothing after it is ever read.
    assert grown.blocks_read == 2, (
        f"the preflight read {grown.blocks_read} blocks ({grown.bytes_delivered} bytes) "
        f"for an approved {approved}: it must refuse at the first block that crosses the bound"
    )
    evidence = read_evidence(reserved_run(parent))
    assert evidence["state"] == "refused"
    assert evidence["exit_code"] == EXIT_REFUSED
    assert evidence["refusal"] == cli.Refusal.SIZE_MISMATCH.value


def test_an_early_cancellation_records_typed_evidence_when_a_report_exists(
    tmp_path: Path,
) -> None:
    """A caller stop during verification is a cooperative stop with typed evidence.

    The caller's own hook expires during the input collect, before the manifest
    establishes any preparation. The run owns its private directory by then, so a
    stopped document -- not a refusal -- is written there, and the adapter that
    follows preparation is never entered.
    """
    paths = build_sources(tmp_path / "sources")
    readings = {"n": 0}

    def cancel_after_one_block() -> None:
        readings["n"] += 1
        if readings["n"] >= 2:
            raise adapter.CapacityCancelled("caller requested stop")

    parent = tmp_path / "evidence"
    code, output = run(
        tmp_path,
        manifest_for(paths),
        output_parent=parent,
        check_cancelled=cancel_after_one_block,
    )

    assert code == EXIT_STOPPED
    assert readings["n"] >= 2, (
        "the hook must be consulted per chunk of input verification"
    )
    evidence = read_evidence(output)
    assert evidence["state"] == "stopped"
    assert evidence["exit_code"] == EXIT_STOPPED
    assert evidence["stop_reason"] == cli.StopReason.CANCELLED.value
    assert evidence["approved"] is False
    assert evidence["adapter"] is None
    assert sorted(path.name for path in output.iterdir()) == [EVIDENCE_FILENAME]


def test_the_normal_run_keeps_its_complete_evidence(tmp_path: Path) -> None:
    """The preflight deadline is inert on a run that finishes inside its bound."""
    paths = build_sources(tmp_path / "sources")
    parent = tmp_path / "evidence"
    code = cli.main(_run_arguments(tmp_path, manifest_for(paths), parent))

    assert code == EXIT_COMPLETE
    evidence = read_evidence(reserved_run(parent))
    assert evidence["state"] == "complete"
    assert evidence["stop_reason"] is None
    report = evidence["adapter"]
    assert isinstance(report, dict)
    assert report["cleanup"] == adapter.CleanupState.COMPLETE.value
    assert evidence["report_sha256"] == cli.evidence_digest(evidence)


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


# --- The real-run container envelope (073) ----------------------------------

APPROVED_IMAGE_DIGEST = "sha256:" + "a" * 64
APPROVED_IMAGE = "registry.internal:5000/mkobi/worker@" + APPROVED_IMAGE_DIGEST

APPROVED_ENVELOPE: dict[str, object] = {
    "worker_image_digest": APPROVED_IMAGE_DIGEST,
    "worker_image": APPROVED_IMAGE,
    "cpu_quota": 2.0,
    "memory_bytes": 2 * 1024 * 1024 * 1024,
    # The swap *allowance*: --memory-swap equal to --memory disables swap.
    "swap_bytes": 0,
    "scratch_bytes": 1024 * 1024 * 1024,
}


def manifest_with_envelope(
    paths: list[Path], envelope: object = None, **overrides: object
) -> dict[str, object]:
    """A manifest that also binds the approved container envelope."""
    values = manifest_for(paths, **overrides)
    if envelope is not None:
        values["envelope"] = envelope
    return values


def observed(**overrides: object) -> object:
    """The limits a container that matches ``APPROVED_ENVELOPE`` would report."""
    values: dict[str, object] = {
        "cpu_quota": 2.0,
        "memory_bytes": 2 * 1024 * 1024 * 1024,
        "swap_bytes": 0,
        "scratch_bytes": 1024 * 1024 * 1024,
        "scratch_backing": cli.ScratchBacking.TMPFS,
    }
    values.update(overrides)
    return cli.ObservedEnvelope(**values)


def test_the_envelope_is_a_closed_typed_manifest_section() -> None:
    """Every real-run bound has a home in the manifest, and none is optional."""
    valid = dict(APPROVED_ENVELOPE)
    parsed = cli.ContainerEnvelope.model_validate(valid)
    assert parsed.cpu_quota == 2.0
    assert parsed.worker_image == APPROVED_IMAGE
    assert parsed.image_digest == APPROVED_IMAGE_DIGEST
    # The section is closed: an unknown bound is a manifest refusal, not a shrug.
    with pytest.raises(ValidationError):
        cli.ContainerEnvelope.model_validate(valid | {"gpu_count": 1})
    # Every bound is mandatory; all but the swap allowance must be positive.
    for key in ("cpu_quota", "memory_bytes", "swap_bytes", "scratch_bytes"):
        partial = dict(valid)
        del partial[key]
        with pytest.raises(ValidationError):
            cli.ContainerEnvelope.model_validate(partial)
    # The reference is optional in the model (an already approved digest-only
    # manifest still parses) but a real run requires it at preflight.
    assert (
        cli.ContainerEnvelope.model_validate({
            key: value for key, value in valid.items() if key != "worker_image"
        }).worker_image
        is None
    )
    for key in ("cpu_quota", "memory_bytes", "scratch_bytes"):
        with pytest.raises(ValidationError):
            cli.ContainerEnvelope.model_validate(valid | {key: 0})
    # A zero swap allowance is the documented "swap off" state, not an error.
    assert (
        cli.ContainerEnvelope.model_validate(valid | {"swap_bytes": 0}).swap_bytes == 0
    )
    # --memory-swap is the memory-plus-swap total the allowance implies.
    assert (
        cli.ContainerEnvelope.model_validate(valid).memory_swap_total
        == 2 * 1024 * 1024 * 1024
    )


@pytest.mark.parametrize(
    "missing", ["cpu_quota", "memory_bytes", "swap_bytes", "scratch_bytes"]
)
def test_omitting_an_envelope_bound_refuses_before_any_hash(
    tmp_path: Path, missing: str
) -> None:
    """A real run that states no CPU, memory/sway or scratch bound fails closed."""
    paths = build_sources(tmp_path / "sources")
    incomplete = dict(APPROVED_ENVELOPE)
    del incomplete[missing]
    recorder = Recorder()
    parent = tmp_path / "evidence"
    hashed: list[Path] = []
    original_digest = cli._digest

    def watching_digest(path: Path, limit: int, check: object = None) -> str:
        hashed.append(path)
        return original_digest(path, limit, check)  # type: ignore[arg-type]

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(cli, "_digest", watching_digest)
        code = cli.main(
            _run_arguments(tmp_path, manifest_with_envelope(paths, incomplete), parent)
            + ["--envelope-bound"],
            invoke=recorder,
        )

    assert code == EXIT_REFUSED
    assert recorder.calls == []
    assert hashed == [], "the envelope must be checked before any source byte is hashed"
    assert runs_under(parent) == (), (
        "a manifest that fails validation owns no run directory"
    )


@pytest.mark.parametrize(
    ("bound", "value"),
    [
        pytest.param("cpu_quota", 4.0, id="cpu"),
        pytest.param("memory_bytes", 4 * 1024 * 1024 * 1024, id="memory"),
        pytest.param("swap_bytes", 1024 * 1024 * 1024, id="swap"),
        pytest.param("scratch_bytes", 2 * 1024 * 1024 * 1024, id="scratch"),
    ],
)
def test_an_observed_bound_larger_than_approved_is_refused(
    tmp_path: Path, bound: str, value: object
) -> None:
    """The observed container must not exceed any approved bound."""
    paths = build_sources(tmp_path / "sources")
    recorder = Recorder()
    parent = tmp_path / "evidence"

    code = cli.main(
        _run_arguments(
            tmp_path, manifest_with_envelope(paths, dict(APPROVED_ENVELOPE)), parent
        )
        + ["--envelope-bound"],
        invoke=recorder,
        observe=lambda scratch: observed(**{bound: value}),
    )

    assert code == EXIT_REFUSED
    assert recorder.calls == []
    evidence = read_evidence(reserved_run(parent))
    assert evidence["refusal"] == cli.Refusal.ENVELOPE_BOUND_EXCEEDED.value
    assert bound in str(evidence["error"])


def test_an_unknown_bound_is_refused_rather_than_trusted(tmp_path: Path) -> None:
    """An unobservable bound cannot be proven, so a real run refuses it."""
    paths = build_sources(tmp_path / "sources")
    recorder = Recorder()
    parent = tmp_path / "evidence"

    code = cli.main(
        _run_arguments(
            tmp_path, manifest_with_envelope(paths, dict(APPROVED_ENVELOPE)), parent
        )
        + ["--envelope-bound"],
        invoke=recorder,
        observe=lambda scratch: observed(cpu_quota=None),
    )

    assert code == EXIT_REFUSED
    assert recorder.calls == []
    evidence = read_evidence(reserved_run(parent))
    assert evidence["refusal"] == cli.Refusal.ENVELOPE_UNKNOWN.value


def test_observed_bounds_are_empty_when_the_run_is_synthetic(tmp_path: Path) -> None:
    """A synthetic proof run states no bounds and must not pretend to observe any."""
    paths = build_sources(tmp_path / "sources")
    recorder = Recorder()
    parent = tmp_path / "evidence"
    code = cli.main(
        _run_arguments(tmp_path, manifest_with_envelope(paths), parent), invoke=recorder
    )

    assert code == EXIT_COMPLETE
    evidence = read_evidence(reserved_run(parent))
    assert evidence["envelope"] is None


def test_a_passing_envelope_is_bound_into_the_evidence(tmp_path: Path) -> None:
    """The approved bounds and the observed bounds both reach the evidence."""
    paths = build_sources(tmp_path / "sources")
    parent = tmp_path / "evidence"
    code = cli.main(
        _run_arguments(
            tmp_path, manifest_with_envelope(paths, dict(APPROVED_ENVELOPE)), parent
        )
        + ["--envelope-bound"],
        observe=lambda scratch: observed(),
    )

    assert code == EXIT_COMPLETE
    evidence = read_evidence(reserved_run(parent))
    envelope = evidence["envelope"]
    assert isinstance(envelope, dict)
    assert envelope["approved"]["cpu_quota"] == 2.0
    assert envelope["approved"]["memory_bytes"] == 2 * 1024 * 1024 * 1024
    assert envelope["approved"]["swap_bytes"] == 0
    assert envelope["approved"]["scratch_bytes"] == 1024 * 1024 * 1024
    assert envelope["approved"]["worker_image_digest"] == "sha256:" + "a" * 64
    assert envelope["observed"]["cpu_quota"] == 2.0
    assert envelope["observed"]["scratch_backing"] == cli.ScratchBacking.TMPFS.value
    assert evidence["report_sha256"] == cli.evidence_digest(evidence)


def test_the_worker_image_must_match_the_manifest(tmp_path: Path) -> None:
    """An envelope naming a different image than the candidate is refused."""
    paths = build_sources(tmp_path / "sources")
    recorder = Recorder()
    parent = tmp_path / "evidence"
    mismatched = dict(APPROVED_ENVELOPE) | {"worker_image_digest": "sha256:" + "c" * 64}

    code = cli.main(
        _run_arguments(tmp_path, manifest_with_envelope(paths, mismatched), parent)
        + ["--envelope-bound"],
        invoke=recorder,
        observe=lambda scratch: observed(),
    )

    assert code == EXIT_REFUSED
    assert recorder.calls == []


def test_the_envelope_problems_name_every_missing_bound(tmp_path: Path) -> None:
    """The fail-closed check covers CPU, memory, swap and scratch, not only wall."""
    paths = build_sources(tmp_path / "sources", names=("a.csv.gz",))
    complete = cli.SizingRunManifest.model_validate(
        manifest_with_envelope(paths, dict(APPROVED_ENVELOPE))
    )
    assert cli._envelope_problems(complete) == []
    bare = complete.model_copy(update={"envelope": None, "max_elapsed_seconds": 0.0})
    problems = cli._envelope_problems(bare)
    assert "wall_deadline" in problems
    assert "cpu_quota" in problems
    assert "memory_bytes" in problems
    assert "swap_bytes" in problems
    assert "scratch_bytes" in problems
    assert "worker_image" in problems


def test_the_operator_command_mounts_only_authorized_paths(tmp_path: Path) -> None:
    """One runnable entry point: no network, read-only root, derived hard timeout."""
    manifest = cli.SizingRunManifest.model_validate(
        manifest_with_envelope(
            build_sources(tmp_path / "sources", names=("a.csv.gz",)),
            dict(APPROVED_ENVELOPE),
        )
    )
    command = cli.operator_command(
        manifest,
        manifest_path=Path("/approved/manifest.json"),
        work=Path("/work"),
    )
    text = " ".join(command)
    assert "--network none" in text
    assert "--read-only" in text
    assert f"--cpus {cli.format_cpu_quota(manifest.envelope.cpu_quota)}" in text
    assert f"--memory {manifest.envelope.memory_bytes}" in text
    assert f"--memory-swap {manifest.envelope.memory_swap_total}" in text
    assert f"size={manifest.envelope.scratch_bytes}" in text
    assert cli.outer_hard_timeout(manifest) in text
    assert "--envelope-bound" in text
    # The image token is the pullable pinned reference, never the bare digest.
    image_token = command[command.index("bash") - 1]
    assert image_token == APPROVED_IMAGE
    assert command.count(APPROVED_IMAGE) == 1
    assert APPROVED_IMAGE_DIGEST not in command
    # Only the authorized inputs, probe, evidence and manifest are mounted.
    mounts = sorted(
        command[index + 1] for index, part in enumerate(command[:-1]) if part == "-v"
    )
    assert mounts == [
        "/approved/manifest.json:/manifest.json:ro",
        "/work/evidence:/report",
        "/work/inputs:/inputs:ro",
        "/work/probe:/probe:ro",
    ]
    assert str(tmp_path) not in text


# --- Container high-water (task 080) -------------------------------------------

GIB = 1024 * 1024 * 1024


class HighWater:
    """A stand-in for the post-run read, counting how many times it was reached."""

    def __init__(self, value: object = None) -> None:
        self.calls = 0
        self.value = value or cli.CgroupHighWater(
            memory_peak=cli.CgroupPeak.measured(
                cli.CgroupCounter.MEMORY_PEAK, 512 * 1024 * 1024
            ),
            swap_peak=cli.CgroupPeak.absent(
                cli.CgroupCounter.SWAP_PEAK, cli.UnavailableReason.CGROUP_V1
            ),
        )

    def __call__(self) -> object:
        self.calls += 1
        return self.value


def _fake_cgroup(monkeypatch: pytest.MonkeyPatch, hierarchy: dict[str, str]) -> None:
    """Address a fake cgroup v2 tree instead of the host's ``/sys/fs/cgroup``."""

    # ``_read_text`` strips what it reads, so the double must too, or every value
    # would arrive with its trailing newline and read as unparseable.
    def read(path: object) -> str | None:
        value = hierarchy.get(str(path))
        return None if value is None else value.strip()

    monkeypatch.setattr(cli, "_read_text", read)


def test_the_container_high_water_is_distinct_from_rss_and_scratch(
    tmp_path: Path,
) -> None:
    """The cgroup peak is its own field, never a copy of the process or scratch charge."""
    paths = build_sources(tmp_path / "sources")
    parent = tmp_path / "evidence"
    peak = cli.CgroupHighWater(
        memory_peak=cli.CgroupPeak.measured(
            cli.CgroupCounter.MEMORY_PEAK, 700 * 1024 * 1024
        ),
        swap_peak=cli.CgroupPeak.measured(cli.CgroupCounter.SWAP_PEAK, 3 * 1024 * 1024),
    )
    recorder = HighWater(peak)
    code = cli.main(
        _run_arguments(
            tmp_path, manifest_with_envelope(paths, dict(APPROVED_ENVELOPE)), parent
        )
        + ["--envelope-bound"],
        observe=lambda scratch: observed(),
        observe_after=recorder,
    )

    assert code == EXIT_COMPLETE
    assert recorder.calls == 1, "the post-run read happens exactly once, at completion"
    evidence = read_evidence(reserved_run(parent))
    cgroup = evidence["cgroup"]
    assert isinstance(cgroup, dict)
    assert cgroup["memory_peak"] == {
        "counter": "memory.peak",
        "value_bytes": 700 * 1024 * 1024,
        "unavailable": None,
    }
    assert cgroup["swap_peak"] == {
        "counter": "memory.swap.peak",
        "value_bytes": 3 * 1024 * 1024,
        "unavailable": None,
    }
    # The process RSS peak and the scratch tree high-water stay where they were:
    # inside the adapter report, at their own values. The cgroup peak is a third,
    # independent number and must not overwrite either of them.
    report = evidence["adapter"]
    assert isinstance(report, dict)
    resource = report["resource"]
    assert isinstance(resource, dict)
    assert set(resource) == {
        "scratch_high_water_bytes",
        "rss_peak_bytes",
        "cpu_seconds",
        "elapsed_seconds",
    }
    # The observed caps are a fourth, distinct set: the peak is not a cap.
    envelope = evidence["envelope"]
    assert isinstance(envelope, dict)
    envelope_memory_cap = envelope["observed"]["memory_bytes"]
    assert cgroup["memory_peak"]["value_bytes"] < envelope_memory_cap
    # Each charge is its own recorded number, never one value copied into another
    # field: the RSS peak, the scratch high-water and the cgroup peak are three
    # different quantities, and a conflation makes at least two of them equal.
    charges = {
        "rss": resource["rss_peak_bytes"],
        "scratch": resource["scratch_high_water_bytes"],
        "cgroup": cgroup["memory_peak"]["value_bytes"],
    }
    assert len(set(charges.values())) == len(charges), charges
    assert evidence["approved"] is False
    assert evidence["report_sha256"] == cli.evidence_digest(evidence)


def test_an_unavailable_peak_is_typed_and_never_becomes_a_value(tmp_path: Path) -> None:
    """A counter the kernel does not publish is recorded absent, and the run still decides on bounds."""
    paths = build_sources(tmp_path / "sources")
    parent = tmp_path / "evidence"
    peak = cli.CgroupHighWater(
        memory_peak=cli.CgroupPeak.absent(
            cli.CgroupCounter.MEMORY_PEAK, cli.UnavailableReason.CGROUP_V1
        ),
        swap_peak=cli.CgroupPeak.absent(
            cli.CgroupCounter.SWAP_PEAK, cli.UnavailableReason.FILE_MISSING
        ),
    )

    code = cli.main(
        _run_arguments(
            tmp_path, manifest_with_envelope(paths, dict(APPROVED_ENVELOPE)), parent
        )
        + ["--envelope-bound"],
        observe=lambda scratch: observed(),
        observe_after=lambda: peak,
    )

    # An absent peak is evidence, not a bound: it never refuses and never approves.
    assert code == EXIT_COMPLETE
    evidence = read_evidence(reserved_run(parent))
    cgroup = evidence["cgroup"]
    assert isinstance(cgroup, dict)
    assert cgroup["memory_peak"] == {
        "counter": "memory.peak",
        "value_bytes": None,
        "unavailable": "cgroup_v1",
    }
    assert cgroup["swap_peak"] == {
        "counter": "memory.swap.peak",
        "value_bytes": None,
        "unavailable": "file_missing",
    }
    assert evidence["approved"] is False


def test_a_peak_cannot_mask_a_failed_envelope_or_a_stop(tmp_path: Path) -> None:
    """Recording a generous peak must not rescue an exit the bounds already decided."""
    paths = build_sources(tmp_path / "sources")
    parent = tmp_path / "evidence"
    generous = cli.CgroupHighWater(
        memory_peak=cli.CgroupPeak.measured(cli.CgroupCounter.MEMORY_PEAK, 1024),
        swap_peak=cli.CgroupPeak.measured(cli.CgroupCounter.SWAP_PEAK, 0),
    )
    recorder = Recorder()

    refused = cli.main(
        _run_arguments(
            tmp_path, manifest_with_envelope(paths, dict(APPROVED_ENVELOPE)), parent
        )
        + ["--envelope-bound"],
        invoke=recorder,
        observe=lambda scratch: observed(memory_bytes=4 * GIB),
        observe_after=lambda: generous,
    )
    assert refused == EXIT_REFUSED
    assert recorder.calls == []
    evidence = read_evidence(reserved_run(parent))
    assert evidence["refusal"] == cli.Refusal.ENVELOPE_BOUND_EXCEEDED.value
    # A preflight refusal never reached preparation, so it has no post-run peak.
    assert evidence["cgroup"] is None
    assert evidence["approved"] is False

    def refusing_invoke(paths: object, **kwargs: object) -> object:
        raise RuntimeError("worker tripped")

    stopped_parent = tmp_path / "stopped"
    stopped = cli.main(
        _run_arguments(
            tmp_path,
            manifest_with_envelope(paths, dict(APPROVED_ENVELOPE)),
            stopped_parent,
        )
        + ["--envelope-bound"],
        invoke=refusing_invoke,
        observe=lambda scratch: observed(),
        observe_after=lambda: generous,
    )
    assert stopped == EXIT_STOPPED
    stopped_evidence = read_evidence(reserved_run(stopped_parent))
    assert stopped_evidence["stop_reason"] == cli.StopReason.RUNNER_STOP.value
    assert stopped_evidence["approved"] is False
    assert isinstance(stopped_evidence["cgroup"], dict)


def test_a_cgroup_v1_host_reports_typed_absence_not_a_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With no ``0::`` hierarchy there is no peak: both counters are ``cgroup_v1``."""
    _fake_cgroup(
        monkeypatch,
        {"/proc/self/cgroup": "12:memory:/docker/abc\n11:cpu:/docker/abc\n"},
    )

    high_water = cli.observe_cgroup_high_water()

    for peak in (high_water.memory_peak, high_water.swap_peak):
        assert peak.value_bytes is None
        assert peak.unavailable is cli.UnavailableReason.CGROUP_V1


def test_a_missing_counter_file_is_distinguished_from_cgroup_v1(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The hierarchy exists but the counter does not: ``file_missing``, never ``0``."""
    _fake_cgroup(
        monkeypatch,
        {
            "/proc/self/cgroup": "0::/system.slice/docker-abc.scope\n",
            # Only the swap peak is published on this kernel.
            "/sys/fs/cgroup/system.slice/docker-abc.scope/memory.swap.peak": "4096\n",
        },
    )

    high_water = cli.observe_cgroup_high_water()

    assert high_water.memory_peak.unavailable is cli.UnavailableReason.FILE_MISSING
    assert high_water.memory_peak.value_bytes is None
    assert high_water.swap_peak.value_bytes == 4096


def test_a_published_peak_is_read_from_the_owned_cgroup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both counters, read from the process's own ``0::`` directory after the run."""
    _fake_cgroup(
        monkeypatch,
        {
            "/proc/self/cgroup": "0::/system.slice/docker-abc.scope\n",
            "/sys/fs/cgroup/system.slice/docker-abc.scope/memory.peak": "734003200\n",
            "/sys/fs/cgroup/system.slice/docker-abc.scope/memory.swap.peak": "0\n",
            # A cap sitting in the same directory must not be mistaken for a peak.
            "/sys/fs/cgroup/system.slice/docker-abc.scope/memory.max": "2147483648\n",
        },
    )

    high_water = cli.observe_cgroup_high_water()

    assert high_water.memory_peak.value_bytes == 734003200
    assert high_water.memory_peak.value_bytes != 2147483648
    assert high_water.swap_peak.value_bytes == 0


def test_a_non_numeric_peak_is_unparseable_not_a_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``max`` is the cap sentinel; a peak file carrying it is absence, not ``0``."""
    _fake_cgroup(
        monkeypatch,
        {
            "/proc/self/cgroup": "0::/\n",
            "/sys/fs/cgroup/memory.peak": "max\n",
            "/sys/fs/cgroup/memory.swap.peak": "-1\n",
        },
    )

    high_water = cli.observe_cgroup_high_water()

    assert high_water.memory_peak.unavailable is cli.UnavailableReason.UNPARSEABLE
    assert high_water.swap_peak.unavailable is cli.UnavailableReason.UNPARSEABLE


def test_a_counter_states_exactly_one_of_a_value_or_an_absence() -> None:
    """The model cannot represent a peak that is simultaneously measured and absent."""
    with pytest.raises(ValidationError):
        cli.CgroupPeak(counter=cli.CgroupCounter.MEMORY_PEAK)
    with pytest.raises(ValidationError):
        cli.CgroupPeak(
            counter=cli.CgroupCounter.MEMORY_PEAK,
            value_bytes=1,
            unavailable=cli.UnavailableReason.FILE_MISSING,
        )
    with pytest.raises(ValidationError):
        cli.CgroupPeak(counter=cli.CgroupCounter.MEMORY_PEAK, value_bytes=-1)
    with pytest.raises(ValidationError):
        cli.CgroupPeak.model_validate({
            "counter": "memory.peak",
            "value_bytes": 1,
            "unavailable": None,
            "extra": "no",
        })


def test_a_started_document_never_carries_a_high_water(tmp_path: Path) -> None:
    """A started artefact is pre-run: it has no peak and no result to read."""
    paths = build_sources(tmp_path / "sources")
    manifest = cli.SizingRunManifest.model_validate(manifest_for(paths))
    started = cli._started_evidence(manifest)
    assert started["cgroup"] is None
    assert started["approved"] is False


@pytest.mark.skipif(
    not Path("/proc/self/cgroup").exists(),
    reason="this host has no /proc/self/cgroup",
)
def test_the_real_host_reads_its_own_cgroup_peak() -> None:
    """On a cgroup v2 host with the counter, the read returns a number, not absence.

    The demonstrated synthetic container run in ``docs/06-backend/testing.md`` is
    what records a *container's* peak; this proves the reader itself against the
    running interpreter's own hierarchy, so a reader that only ever returned
    ``None`` cannot pass unnoticed.
    """
    high_water = cli.observe_cgroup_high_water()
    assert high_water.memory_peak.unavailable is None
    assert isinstance(high_water.memory_peak.value_bytes, int)
    assert high_water.memory_peak.value_bytes > 0
    # A swap peak may legitimately be absent even when the memory peak is published.
    assert (high_water.swap_peak.value_bytes is not None) != (
        high_water.swap_peak.unavailable is not None
    )
