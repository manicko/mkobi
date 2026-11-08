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


def run(
    tmp_path: Path,
    manifest: dict[str, object],
    *,
    source_root: Path | None = None,
    invoke: object | None = None,
) -> tuple[int, Path]:
    """Run the CLI once and return its exit code and evidence root."""
    root = source_root or tmp_path / "sources"
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    output = tmp_path / "evidence"
    code = cli.main(
        [
            "--manifest",
            str(manifest_path),
            "--source-root",
            str(root),
            "--scratch-root",
            str(tmp_path / "scratch"),
            "--output-dir",
            str(output),
        ],
        invoke=invoke or adapter.prepare_capacity,  # type: ignore[arg-type]
    )
    return code, output


def read_evidence(output: Path) -> dict[str, object]:
    payload = json.loads((output / EVIDENCE_FILENAME).read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def read_started(output: Path) -> dict[str, object]:
    """Read the pre-run document a hard kill leaves behind."""
    payload = json.loads((output / cli.STARTED_EVIDENCE_FILENAME).read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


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
        pytest.param(lambda m: m["inputs"].append(dict(m["inputs"][0])), id="duplicate"),
        pytest.param(lambda m: m.update(max_elapsed_seconds=float("inf")), id="nonfinite"),
        pytest.param(lambda m: m.update(schema_version=999), id="schema"),
        pytest.param(lambda m: m.update(artifact_id=""), id="empty-artifact"),
    ],
)
def test_a_manifest_mismatch_is_refused_before_any_work(
    tmp_path: Path, mutate: object
) -> None:
    paths = build_sources(tmp_path / "sources")
    manifest = manifest_for(paths)
    mutate(manifest)  # type: ignore[operator]
    recorder = Recorder()

    code, output = run(tmp_path, manifest, invoke=recorder)

    assert code == EXIT_REFUSED
    assert recorder.calls == [], "a refused preflight must never reach preparation"
    # No evidence artefacts, and no partial file left behind.
    assert sorted(path.name for path in output.iterdir()) == [EVIDENCE_FILENAME]
    evidence = read_evidence(output)
    assert evidence["state"] == "refused"
    assert evidence["exit_code"] == EXIT_REFUSED
    assert evidence["error"] is not None


def test_a_path_escaping_the_approved_root_is_refused(tmp_path: Path) -> None:
    sources = tmp_path / "sources"
    paths = build_sources(sources)
    outside = tmp_path / "outside.csv.gz"
    outside.write_bytes(paths[0].read_bytes())
    manifest = manifest_for(paths)
    manifest["inputs"][0]["path"] = "../outside.csv.gz"  # type: ignore[index]
    recorder = Recorder()
    code, _ = run(tmp_path, manifest, source_root=sources, invoke=recorder)
    assert code == EXIT_REFUSED
    assert recorder.calls == []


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
            observed["started"] = read_started(tmp_path / "evidence")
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
    assert sorted(path.name for path in output.iterdir()) == [cli.STARTED_EVIDENCE_FILENAME]
    started = read_started(output)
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
    assert read_evidence(output)["stop_reason"] == adapter.CapacityStop.CANCELLED.value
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
