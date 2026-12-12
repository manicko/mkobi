"""Behaviour tests for the worker-equivalent preparation capacity adapter.

Each test builds a small deterministic synthetic inventory of gzip members under
``tmp_path`` and runs :func:`theiss_prepare_capacity.prepare_capacity`, which calls
the production ``prepare_batch`` exactly once per complete inventory. The tests
prove the properties the sizing gate needs, on the real filesystem:

* per-member part rows, merged graph rows and the **cumulative** production
  charge are distinguishable;
* the cumulative Parquet charge reconciles with the files actually written,
  measured *before* the private scratch tree is removed;
* production refusals (aggregate rows, intermediate bytes) become ``stopped``
  evidence rather than propagating;
* source hashes are unchanged and the private scratch child is removed after a
  successful and after an interrupted run;
* nothing is written outside the owned scratch tree and no database, queue or
  publication is touched.
"""

from __future__ import annotations

import gzip
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

import pytest

from mkobi.config import ManagedBatchSettings
from mkobi.models.enums import ErrorCode
from tests.dashboard_packages import theiss_prepare_capacity as adapter
from tests.dashboard_packages.test_theiss_preprocessing import source_row

BASE_KEYS: tuple[str, ...] = (
    "date",
    "audience",
    "category",
    "advertiser",
    "brand",
)


def member_payload(*rows: dict[str, str | None]) -> bytes:
    """A gzip Theiss member in the production delimiter and encoding."""
    header = ";".join(rows[0].keys()) + "\n"
    body = "".join(
        ";".join("" if value is None else str(value) for value in row.values()) + "\n"
        for row in rows
    )
    return gzip.compress((header + body).encode("utf-8"), 6, mtime=0)


def shared_key_payload(rtg: str) -> bytes:
    """One row whose canonical key is identical to every other such row."""
    return member_payload(source_row(RtgPerSum=rtg))


def write_inventory(directory: Path, payloads: tuple[bytes, ...]) -> tuple[Path, ...]:
    directory.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for index, payload in enumerate(payloads):
        path = directory / f"member_{index:02d}.csv.gz"
        path.write_bytes(payload)
        paths.append(path)
    return tuple(paths)


def settings(**overrides: int) -> ManagedBatchSettings:
    values: dict[str, int] = {
        "max_member_expanded_bytes": 16 * 1024 * 1024,
        "max_total_expanded_bytes": 64 * 1024 * 1024,
        "max_aggregate_rows": 200_000,
        "chunk_rows": 8,
    }
    values.update(overrides)
    return ManagedBatchSettings(**values)


def digests(paths: tuple[Path, ...]) -> dict[str, str]:
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


@dataclass(frozen=True)
class StagingProbe:
    """What the adapter left on disk at the moment ``prepare_batch`` returned.

    Files are measured *inside* the callback, while the tree still exists; only
    the measurements and the existence flag survive, never a stale handle.
    """

    parquet_bytes: int
    parquet_files: int
    original_bytes: int
    originals: int
    root_existed: bool


# --- The adapter's evidence ------------------------------------------------


def test_two_members_sharing_one_key_distinguish_part_merged_and_cumulative(
    tmp_path: Path,
) -> None:
    """Exact-key members: member parts, merged graphs and the intermediate volume.

    The two members carry the *same* canonical row, so every stored graph's merged
    template holds a single group row while the per-member parts hold one each. The
    intermediate work volume covers both members' parts and the final merge
    (8 x 2 + 8 x 1 = 24) and is reported, never compared with a ceiling. The
    admitted aggregate row ceiling compares only the eight merged rows, so the same
    reduction also completes under a ceiling below the member-part total.
    """
    paths = write_inventory(
        tmp_path / "inventory",
        (shared_key_payload("100"), shared_key_payload("150")),
    )
    report = adapter.prepare_capacity(
        paths,
        settings=settings(),
        scratch_parent=tmp_path / "scratch",
    )

    assert report.state is adapter.CapacityState.COMPLETE
    assert report.stop is None
    assert report.error_code is None
    assert report.counts.member_count == 2

    # Two members, each producing one part per stored graph; eight stored graphs
    # after the G01-G04 collapse.
    assert [member.aggregate_rows for member in report.members] == [8, 8]
    # Every merged stored graph reduced the shared key to exactly one row.
    assert all(graph.rows == 1 for graph in report.graphs)
    assert len(report.graphs) == 8
    assert report.counts.aggregate_rows == 8

    member_part_bytes = sum(member.intermediate_bytes for member in report.members)
    assert member_part_bytes > 0
    # The intermediate work volume covers the merge as well as the parts.
    assert report.counts.intermediate_bytes > member_part_bytes
    # 8 stored graphs x 2 member parts, plus 8 merged graphs of one row each.
    assert report.counts.intermediate_rows == 8 * 2 + 8 * 1
    assert report.counts.source_rows == report.counts.eligible_rows == 2

    # The admitted ceiling sits between the merged count (8) and the member-part
    # total (16). The real reduction completes, proving the ceiling is charged for
    # the merged rows the batch publishes rather than for both passes.
    bounded = adapter.prepare_capacity(
        paths,
        settings=settings(max_aggregate_rows=12),
        scratch_parent=tmp_path / "scratch-bounded",
    )
    assert bounded.state is adapter.CapacityState.COMPLETE
    assert bounded.stop is None
    assert sum(member.aggregate_rows for member in bounded.members) == 16
    assert bounded.counts.aggregate_rows == 8
    assert bounded.counts.intermediate_rows == 8 * 2 + 8 * 1

    # The reported numbers are sanitized: no host path and no row content.
    payload = adapter.serialize_report(report.as_report())
    for forbidden in (
        str(tmp_path),
        "Clean brand",
        "2024-01-03",
        "Adults",
        "member_00.csv",
    ):
        assert forbidden not in payload
    # Members are identified by their position in the inventory, never by name.
    assert [member["name"] for member in report.as_report()["members"]] == [
        "member_00",
        "member_01",
    ]


def test_compressed_sizes_are_captured_while_staging(tmp_path: Path) -> None:
    paths = write_inventory(
        tmp_path / "inventory",
        (shared_key_payload("100"), shared_key_payload("150")),
    )
    expected = [path.stat().st_size for path in paths]
    report = adapter.prepare_capacity(
        paths,
        settings=settings(),
        scratch_parent=tmp_path / "scratch",
    )
    assert [member.compressed_bytes for member in report.members] == expected
    assert report.counts.compressed_bytes == sum(expected)
    # The staged copy is byte-identical to the input, and the size reported is the
    # compressed size actually on disk, not the expanded source length.
    assert report.counts.compressed_bytes < report.counts.expanded_bytes


def test_parquet_charge_reconciles_to_the_written_parts_before_cleanup(
    tmp_path: Path,
) -> None:
    """The cumulative charge equals the real Parquet bytes, observed before removal."""
    paths = write_inventory(
        tmp_path / "inventory",
        (shared_key_payload("100"), shared_key_payload("150")),
    )
    seen: list[StagingProbe] = []

    root_holder: list[Path] = []

    def observe(result: adapter.PreparedEvidence) -> None:
        parquet = tuple(result.staging_root.rglob("*.parquet"))
        originals = tuple(result.staging_root.rglob("originals/*"))
        seen.append(
            StagingProbe(
                parquet_bytes=sum(path.stat().st_size for path in parquet),
                parquet_files=len(parquet),
                original_bytes=sum(path.stat().st_size for path in originals),
                originals=len(originals),
                root_existed=result.staging_root.exists(),
            )
        )
        root_holder.append(result.staging_root)

    report = adapter.prepare_capacity(
        paths,
        settings=settings(),
        scratch_parent=tmp_path / "scratch",
        on_prepared=observe,
    )
    assert report.state is adapter.CapacityState.COMPLETE
    assert len(seen) == 1
    probe = seen[0]
    assert probe.root_existed, "the observation must happen before cleanup"
    assert probe.parquet_files > 0
    assert probe.parquet_bytes == report.counts.intermediate_bytes
    # Both staged originals were present when preparation finished, so the
    # scratch high-water covers originals *and* intermediates at their peak.
    assert probe.originals == 2
    assert (
        report.scratch_high_water_bytes
        == probe.original_bytes + report.counts.intermediate_bytes
    )
    # Cleanup happened only after the observation.
    assert not root_holder[0].exists()


@pytest.mark.parametrize(
    ("overrides", "detected"),
    [
        # The ceiling compares the merged rows only, so refusal needs a cap below
        # the eight merged rows (and at least the reader chunk size).
        (
            {"max_aggregate_rows": 7, "chunk_rows": 1},
            adapter.CapacityStop.AGGREGATE_ROWS,
        ),
        ({"max_intermediate_bytes": 10}, adapter.CapacityStop.INTERMEDIATE_BYTES),
        ({"max_member_expanded_bytes": 8}, adapter.CapacityStop.EXPANDED_BYTES),
    ],
)
def test_production_refusals_become_stopped_evidence(
    tmp_path: Path, overrides: dict[str, int], detected: adapter.CapacityStop
) -> None:
    """A production FILE_TOO_LARGE refusal is returned, never raised."""
    paths = write_inventory(
        tmp_path / "inventory",
        (shared_key_payload("100"), shared_key_payload("150")),
    )
    report = adapter.prepare_capacity(
        paths,
        settings=settings(**overrides),
        scratch_parent=tmp_path / "scratch",
    )
    assert report.state is adapter.CapacityState.STOPPED
    assert report.stop is detected
    assert report.error_code == ErrorCode.FILE_TOO_LARGE.value
    # A stopped run reports no production charge it did not complete.
    assert report.members == ()
    assert report.counts.intermediate_bytes == 0
    assert report.counts.intermediate_rows == 0


def test_sources_and_scratch_are_untouched_after_success(tmp_path: Path) -> None:
    paths = write_inventory(
        tmp_path / "inventory",
        (shared_key_payload("100"), shared_key_payload("150")),
    )
    before = digests(paths)
    scratch_parent = tmp_path / "scratch"
    sentinel = scratch_parent / "caller-note.txt"
    scratch_parent.mkdir()
    sentinel.write_text("belongs to the caller", encoding="utf-8")

    report = adapter.prepare_capacity(
        paths,
        settings=settings(),
        scratch_parent=scratch_parent,
    )
    assert report.state is adapter.CapacityState.COMPLETE
    assert digests(paths) == before
    assert [path for path in scratch_parent.glob("mkobi-measure-*")] == []
    assert sentinel.read_text(encoding="utf-8") == "belongs to the caller"


def test_cooperative_cancellation_stops_and_cleans_up(tmp_path: Path) -> None:
    paths = write_inventory(
        tmp_path / "inventory",
        tuple(shared_key_payload(str(100 + index)) for index in range(4)),
    )
    before = digests(paths)
    scratch_parent = tmp_path / "scratch"

    calls = {"count": 0}

    def cancel() -> None:
        calls["count"] += 1
        if calls["count"] >= 3:
            raise adapter.CapacityCancelled("the caller asked the run to stop")

    report = adapter.prepare_capacity(
        paths,
        settings=settings(),
        scratch_parent=scratch_parent,
        check_cancelled=cancel,
    )
    assert report.state is adapter.CapacityState.STOPPED
    assert report.stop is adapter.CapacityStop.CANCELLED
    assert digests(paths) == before
    assert [path for path in scratch_parent.glob("mkobi-measure-*")] == []


def test_nothing_is_written_outside_the_owned_scratch(tmp_path: Path) -> None:
    input_root = tmp_path / "inventory"
    paths = write_inventory(input_root, (shared_key_payload("100"),))
    quiet = tmp_path / "elsewhere"
    quiet.mkdir()
    report = adapter.prepare_capacity(
        paths,
        settings=settings(),
        scratch_parent=tmp_path / "scratch",
    )
    assert report.state is adapter.CapacityState.COMPLETE
    assert list(quiet.iterdir()) == []
    assert sorted(path.name for path in input_root.iterdir()) == ["member_00.csv.gz"]


# --- Misuse is refused before any work -------------------------------------


def test_a_duplicate_input_is_refused_before_staging(tmp_path: Path) -> None:
    paths = write_inventory(tmp_path / "inventory", (shared_key_payload("100"),))
    scratch_parent = tmp_path / "scratch"
    with pytest.raises(adapter.CapacityError, match="duplicate"):
        adapter.prepare_capacity(
            (paths[0], paths[0]),
            settings=settings(),
            scratch_parent=scratch_parent,
        )
    assert not scratch_parent.exists()


def test_a_missing_scratch_parent_or_input_is_refused(tmp_path: Path) -> None:
    write_inventory(tmp_path / "inventory", (shared_key_payload("100"),))
    with pytest.raises(adapter.CapacityError, match="absolute"):
        adapter.prepare_capacity(
            (Path("member_00.csv.gz"),),
            settings=settings(),
            scratch_parent=tmp_path / "scratch",
        )
    with pytest.raises(adapter.CapacityError, match="at least one"):
        adapter.prepare_capacity(
            (),
            settings=settings(),
            scratch_parent=tmp_path / "scratch",
        )
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    missing = tmp_path / "inventory" / "absent.csv.gz"
    with pytest.raises(adapter.CapacityError, match="not a file"):
        adapter.prepare_capacity(
            (missing,),
            settings=settings(),
            scratch_parent=scratch,
        )
    assert [path for path in scratch.glob("mkobi-measure-*")] == []


def test_the_report_has_an_allow_listed_shape(tmp_path: Path) -> None:
    paths = write_inventory(tmp_path / "inventory", (shared_key_payload("100"),))
    report = adapter.prepare_capacity(
        paths,
        settings=settings(),
        scratch_parent=tmp_path / "scratch",
    )
    payload = report.as_report()
    assert set(payload) == set(adapter.REPORT_KEYS)
    assert payload["sanitized"] is True
    assert set(payload["counts"]) == set(adapter.COUNTS_KEYS)
    assert all(set(graph) == set(adapter.GRAPH_KEYS) for graph in payload["graphs"])
    assert all(set(member) == set(adapter.MEMBER_KEYS) for member in payload["members"])


# --- The manifest binds the staged bytes -----------------------------------


def _expected(paths: tuple[Path, ...]) -> tuple[adapter.ExpectedMember, ...]:
    return tuple(
        adapter.ExpectedMember(
            compressed_bytes=path.stat().st_size,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for path in paths
    )


def _surviving_scratch_files(scratch_parent: Path) -> list[Path]:
    if not scratch_parent.exists():
        return []
    return [path for path in scratch_parent.rglob("*") if path.is_file()]


def _forbid_prepare(calls: list[object]) -> object:
    def forbidden(*args: object, **kwargs: object) -> None:
        calls.append(args)
        pytest.fail("prepare_batch ran on unapproved bytes")

    return forbidden


def test_a_same_size_replacement_stops_before_prepare_batch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Approved bytes replaced by equal-length bytes after preflight are refused.

    The replacement keeps the size the manifest approved, so only the digest can
    catch it. The run must stop before the production call, leave no partial
    staged file and leave the (replaced) original untouched.
    """
    paths = write_inventory(tmp_path / "inventory", (shared_key_payload("100"),))
    approved = _expected(paths)
    replaced = b"X" * len(paths[0].read_bytes())
    assert len(replaced) == len(paths[0].read_bytes())
    calls: list[object] = []
    monkeypatch.setattr(adapter, "prepare_batch", _forbid_prepare(calls))
    # The source changes after the caller's preflight, before the copy reads it.
    paths[0].write_bytes(replaced)
    scratch_parent = tmp_path / "scratch"
    report = adapter.prepare_capacity(
        paths,
        settings=settings(),
        scratch_parent=scratch_parent,
        expected=approved,
    )
    assert calls == []
    assert report.state is adapter.CapacityState.STOPPED
    assert report.stop is adapter.CapacityStop.SOURCE_CHANGED
    assert _surviving_scratch_files(scratch_parent) == []
    assert paths[0].read_bytes() == replaced


def test_a_source_that_grows_during_copy_stops_before_prepare_batch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A source growing past the approved size mid-copy is refused before production.

    The growth is real: ``check_cancelled`` runs before every chunk of the copy,
    so appending to the source from that hook grows the file while the copy that
    holds it open is still reading. The copy must see more bytes than the
    manifest approved and refuse before ``prepare_batch``.
    """
    payload = shared_key_payload("100")
    paths = write_inventory(tmp_path / "inventory", (payload,))
    approved = _expected(paths)
    target = paths[0]
    calls: list[object] = []
    monkeypatch.setattr(adapter, "prepare_batch", _forbid_prepare(calls))
    # Two blocks, so the hook fires at least once mid-copy.
    monkeypatch.setattr(adapter, "HASH_CHUNK_BYTES", max(len(payload) // 3, 1))
    grown = {"done": False}

    def grow_mid_copy() -> None:
        if not grown["done"]:
            grown["done"] = True
            with target.open("ab") as more:
                more.write(b"Y" * 4096)

    scratch_parent = tmp_path / "scratch"
    report = adapter.prepare_capacity(
        paths,
        settings=settings(),
        scratch_parent=scratch_parent,
        expected=approved,
        check_cancelled=grow_mid_copy,
    )
    assert grown["done"] is True
    assert calls == []
    assert report.state is adapter.CapacityState.STOPPED
    assert report.stop is adapter.CapacityStop.SOURCE_CHANGED
    assert _surviving_scratch_files(scratch_parent) == []
    # The original is never rewritten by the adapter.
    assert target.stat().st_size == len(payload) + 4096


def test_matching_expected_bytes_reach_prepare_batch(tmp_path: Path) -> None:
    """The approved expectation still lets a valid inventory reach production."""
    paths = write_inventory(tmp_path / "inventory", (shared_key_payload("100"),))
    expected = _expected(paths)
    report = adapter.prepare_capacity(
        paths,
        settings=settings(),
        scratch_parent=tmp_path / "scratch",
        expected=expected,
    )
    assert report.state is adapter.CapacityState.COMPLETE
    assert report.content_digest == adapter._expected_digest(expected)


# --- Cleanup is part of completion ------------------------------------------


def test_an_injected_setup_failure_removes_the_private_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failure after allocation still removes the scratch child.

    The disposable context is created inside the cleanup lifetime, so an exception
    from it must leave the caller's scratch parent with no private child behind.
    """
    paths = write_inventory(tmp_path / "inventory", (shared_key_payload("100"),))
    scratch_parent = tmp_path / "scratch"

    def explode(*args: object, **kwargs: object) -> object:
        raise RuntimeError("setup exploded")

    monkeypatch.setattr(adapter, "disposable_context", explode)
    with pytest.raises(RuntimeError, match="setup exploded"):
        adapter.prepare_capacity(
            paths, settings=settings(), scratch_parent=scratch_parent
        )

    survivors = (
        [path for path in scratch_parent.iterdir()] if scratch_parent.exists() else []
    )
    assert survivors == [], f"the private scratch child leaked: {survivors}"


def _obstruct_scratch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Materialise a real undeletable child inside every allocated scratch child.

    A directory whose parent mode is ``0500`` cannot be removed by a non-root
    process, so ``shutil.rmtree`` genuinely fails and ``_remove_scratch`` earns
    ``CleanupState.FAILED`` from the filesystem rather than from a mock. The
    obstruction is created as soon as the private child exists.
    """
    real_allocate = adapter.allocate_scratch

    def allocate(workspace: Path | None) -> Path:
        scratch = real_allocate(workspace)
        blocked = scratch / "blocked"
        blocked.mkdir()
        (blocked / "held").write_text("undeletable", encoding="utf-8")
        blocked.chmod(0o500)
        return scratch

    monkeypatch.setattr(adapter, "allocate_scratch", allocate)


def _release_obstructions(root: Path) -> None:
    """Undo the mode so the temporary directory can be cleaned up afterwards."""
    for blocked in list(root.rglob("blocked")):
        blocked.chmod(0o700)


def test_a_real_undeletable_child_earns_the_cleanup_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A genuinely undeletable child produces ``CleanupState.FAILED``.

    The obstruction is a directory the process may not remove (parent mode 0500,
    non-root runner), not a patched return value: ``shutil.rmtree`` really fails,
    the child really survives, and the report is stopped even though preparation
    succeeded.
    """
    if os.geteuid() == 0:  # pragma: no cover - root ignores the directory mode
        pytest.skip("running as root: a directory mode cannot block removal")
    paths = write_inventory(tmp_path / "inventory", (shared_key_payload("100"),))
    scratch_parent = tmp_path / "scratch"
    _obstruct_scratch(monkeypatch)
    real_prepare = adapter.prepare_batch
    prepared: list[object] = []

    def prepare(*args: object, **kwargs: object) -> object:
        batch = real_prepare(*args, **kwargs)
        prepared.append(batch)
        return batch

    monkeypatch.setattr(adapter, "prepare_batch", prepare)
    try:
        report = adapter.prepare_capacity(
            paths, settings=settings(), scratch_parent=scratch_parent
        )
    finally:
        _release_obstructions(scratch_parent)

    assert prepared, (
        "preparation must actually have succeeded before the cleanup failed"
    )
    assert report.cleanup is adapter.CleanupState.FAILED, "the failure must be earned"
    assert report.state is adapter.CapacityState.STOPPED
    assert report.stop is adapter.CapacityStop.CLEANUP_FAILED
    # The sanitized partial metrics survive: the run measured something.
    assert report.compressed_total > 0
    assert report.scratch_high_water_bytes > 0


def test_a_cleanup_failure_never_rewrites_caller_owned_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failing removal touches only the private child, never the caller's files."""
    paths = write_inventory(tmp_path / "inventory", (shared_key_payload("100"),))
    scratch_parent = tmp_path / "scratch"
    scratch_parent.mkdir()
    caller_file = scratch_parent / "caller-owned.txt"
    caller_file.write_text("keep me", encoding="utf-8")
    original = {path: path.read_bytes() for path in paths}

    monkeypatch.setattr(
        adapter, "_remove_scratch", lambda scratch: adapter.CleanupState.FAILED
    )
    report = adapter.prepare_capacity(
        paths, settings=settings(), scratch_parent=scratch_parent
    )

    assert report.state is adapter.CapacityState.STOPPED
    assert caller_file.read_text(encoding="utf-8") == "keep me"
    assert {path: path.read_bytes() for path in paths} == original


def test_a_partial_staged_file_is_unlinked_before_scratch_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``_stage`` unlinks the partial member itself, before cleanup runs.

    ``_remove_scratch`` is patched to snapshot the staging tree **at the moment it
    is entered** and then refuse deletion, so the snapshot is the state ``_stage``
    left behind. The first member is fully staged; the second is interrupted
    mid-copy and its partial target must already be gone. Without the per-target
    ``unlink``, the snapshot still holds the partial file and this test fails.
    """
    payloads = (shared_key_payload("100"), shared_key_payload("101"))
    paths = write_inventory(tmp_path / "inventory", payloads)
    scratch_parent = tmp_path / "scratch"
    snapshots: list[dict[str, str]] = []

    class Boom(RuntimeError):
        pass

    def snapshot_then_refuse(scratch: Path) -> adapter.CleanupState:
        snapshots.append({
            str(path.relative_to(scratch)): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in scratch.rglob("*")
            if path.is_file()
        })
        return adapter.CleanupState.FAILED

    def fail_during_second_member() -> None:
        staging_root = next(scratch_parent.glob("mkobi-measure-*"), None)
        if staging_root is None:
            return
        # ``_stage`` opens the next member's target *before* its first chunk, so
        # two existing files means the second copy has begun. Failing here leaves
        # the first member complete and the second partial, which is the state the
        # snapshot must show without the partial file.
        if sum(1 for path in staging_root.rglob("*") if path.is_file()) >= 2:
            raise Boom("injected mid-copy failure")

    monkeypatch.setattr(adapter, "_remove_scratch", snapshot_then_refuse)
    # An unexpected failure propagates after the cleanup lifetime has run.
    with pytest.raises(Boom):
        adapter.prepare_capacity(
            paths,
            settings=settings(),
            scratch_parent=scratch_parent,
            check_cancelled=fail_during_second_member,
        )

    assert snapshots, "cleanup must have been entered"
    before_cleanup = snapshots[0]
    # Exactly one staged file survives to cleanup time, and it is the **complete**
    # first member: the interrupted second member left no partial file behind.
    assert len(before_cleanup) == 1, before_cleanup
    (digest,) = before_cleanup.values()
    assert digest == hashlib.sha256(payloads[0]).hexdigest(), (
        "the surviving copy must be the first member's complete bytes"
    )
