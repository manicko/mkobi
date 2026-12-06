"""Behaviour tests for the read-only bounded source-capacity probe.

Every test builds its own **deterministic synthetic corpus** under ``tmp_path``:
the plan-23 shape scaled down (35 members — one representative file, one small
file, one gzip that expands heavily, 32 fillers). Nothing here measures a real
export, and the probe never claims otherwise: its report says
``inventory: "synthetic"``.

The probe's capacity limits are the production ``ManagedBatchSettings`` fields
(scaled down so the corpus stays small); only its own stop manifest (deadline,
disk, RSS) is probe-local. Each test names the behaviour it protects: truncated
gzip refusal, expansion-cap refusal, deadline stop, partial output never
published, counts and per-grain cardinality, cleanup, and source preservation.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
from pathlib import Path

import polars as pl
import pytest

from mkobi.config import ManagedBatchSettings
from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import AppException
from tests.dashboard_packages import (
    query_fixtures as fx,
    theiss_measure_sources as probe,
)

BASE_GRAIN = "date/audience/category/advertiser/brand/source_channel"

MEMBER_LIMIT = 16 * 1024 * 1024
TOTAL_LIMIT = 64 * 1024 * 1024
ROW_LIMIT = 200_000

DIRECTORY_HEADER = (
    "Competitor;researchDate;targetAudience;articleLevel4Name_clean;"
    "advertiserName_clean;brandName_clean;RtgPerSum;StandRtgPerSum;"
    "SalesRtgPerSum;StandSalesRtgPerSum;adStandardDuration;adTypeName;"
    "adDistributionTypeName;adPrimeTimeStatusName;adPositionTypeName;"
    "tvCompanyName\n"
)
HEADER_BYTES = len(DIRECTORY_HEADER.encode("utf-8"))
REPRESENTATIVE_RECORDS = 9_493
SMALL_RECORDS = 2
FILLER_RECORDS = 200
FILLER_MEMBERS = 32
HEAVY_RECORDS = 160_000
# 12 aggregate rows per member: 11 charts x 1 row, plus the duration grain's
# second row for a member that carries two distinct durations.
ROWS_PER_MEMBER = 12


def line(day: str = "2026-01-05", duration: str = "20") -> bytes:
    """One eligible record in the packaged delimiter and decimal-comma format."""
    return (
        f"yes;{day};A1;Cat;Adv;Brand;1,5;2,5;3,5;4,5;{duration};T1;D1;Prime;20;"
        "Channel (HD)\n"
    ).encode()


LINE_BYTES = len(line())
REPRESENTATIVE_BYTES = HEADER_BYTES + REPRESENTATIVE_RECORDS * LINE_BYTES
SMALL_BYTES = HEADER_BYTES + SMALL_RECORDS * len(line(duration="10"))
FILLER_BYTES = HEADER_BYTES + FILLER_RECORDS * LINE_BYTES
HEAVY_BYTES = HEADER_BYTES + HEAVY_RECORDS * LINE_BYTES


def gz(payload: bytes) -> bytes:
    return gzip.compress(payload, 6, mtime=0)


def settings(**overrides: int) -> ManagedBatchSettings:
    """Production limits, scaled down so the corpus stays small."""
    values: dict[str, int] = {
        "max_member_expanded_bytes": MEMBER_LIMIT,
        "max_total_expanded_bytes": TOTAL_LIMIT,
        "max_aggregate_rows": ROW_LIMIT,
    }
    values.update(overrides)
    return ManagedBatchSettings(**values)


def tolerances(**overrides: int | float) -> probe.MeasurementTolerances:
    """The probe's own stop manifest, far above anything the corpus reaches."""
    values: dict[str, int | float] = {
        "max_seconds": 300.0,
        "max_disk_bytes": 64 * 1024 * 1024,
        "max_rss_bytes": 4 * 1024 * 1024 * 1024,
        "rss_baseline_bytes": probe.read_rss_bytes(),
    }
    values.update(overrides)
    return probe.MeasurementTolerances(**values)  # type: ignore[arg-type]


def corpus_path(corpus: probe.Corpus) -> Path:
    return corpus.members[0].path


def owned_output(directory: Path) -> Path:
    return directory / "owned"


def workspace_for(directory: Path) -> Path:
    """A caller-owned scratch parent *outside* the member directory.

    ``plan23_shape`` writes members directly into ``directory``; a scratch parent
    inside a member's own directory is now refused (a recursive removal there
    could cross the source tree), so the caller's scratch parent is a sibling.
    """
    return directory.parent / f"{directory.name}-scratch"


# --- Synthetic corpus --------------------------------------------------------


def test_synthetic_corpus_has_the_plan_23_shape(tmp_path: Path) -> None:
    """35 members: one representative, one small, one heavy gzip and 32 fillers."""
    corpus = plan23_shape(tmp_path)
    members = corpus.members
    assert len(members) == 35
    representative, small, heavy = (member.path for member in members[:3])
    assert representative.name == "data_table_representative.csv.gz"
    assert representative.stat().st_size < REPRESENTATIVE_BYTES // 3
    assert gzip_size(small) == SMALL_BYTES
    assert small.stat().st_size > 0
    assert gzip_size(heavy) == HEAVY_BYTES
    assert heavy.stat().st_size * 50 < HEAVY_BYTES
    assert all(member.path.name.startswith("filler_") for member in members[3:])
    total_compressed = sum(member.path.stat().st_size for member in members)
    assert total_compressed < REPRESENTATIVE_BYTES


def gzip_size(path: Path) -> int:
    with gzip.open(path, "rb") as stream:
        return len(stream.read())


# --- Counts and per-grain cardinality ----------------------------------------


def test_counts_and_per_grain_cardinality(tmp_path: Path) -> None:
    """Row counts, aggregate rows and per-grain cardinality are exact literals."""
    corpus = plan23_shape(tmp_path)
    report = probe.measure_sources(
        corpus,
        settings=settings(),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path),
    )
    assert report.state is probe.MeasurementState.COMPLETE
    assert report.stopped_reason is None
    assert report.counts.member_count == 35
    assert report.counts.source_rows == (
        REPRESENTATIVE_RECORDS
        + SMALL_RECORDS
        + HEAVY_RECORDS
        + FILLER_MEMBERS * FILLER_RECORDS
    )
    assert report.counts.eligible_rows == report.counts.source_rows
    assert report.counts.excluded_rows == 0
    assert report.counts.expanded_bytes == (
        REPRESENTATIVE_BYTES + SMALL_BYTES + HEAVY_BYTES + FILLER_MEMBERS * FILLER_BYTES
    )
    # Per member each chart grain costs its own group count: ten members that all
    # carry one duration have 11 rows, the small member's extra duration adds one.
    assert report.counts.aggregate_rows == 35 * 11
    assert [grain.code for grain in report.grains] == [
        f"G{index:02d}" for index in range(1, 12)
    ]
    assert report.cardinality == {
        BASE_GRAIN: 1,
        "duration_seconds": 2,
        "ad_type": 1,
        "distribution": 1,
        "prime_status": 1,
        "position": 1,
        "channel": 1,
    }
    # One part per contributing member: every grain is reduced once per member.
    assert all(grain.parts == 35 for grain in report.grains)
    assert all(grain.frame_bytes > 0 and grain.rows == 35 for grain in report.grains)
    assert report.rss_peak_bytes >= tolerances().rss_baseline_bytes
    assert report.cpu_seconds > 0.0
    assert report.temporary_high_water_bytes > 0


def test_cardinality_matches_an_independent_polars_grouping(tmp_path: Path) -> None:
    """The same files, reduced by plain Polars, give the probe's cardinality."""
    corpus = plan23_shape(tmp_path)
    report = probe.measure_sources(
        corpus,
        settings=settings(),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path),
    )
    definition = probe.load_dashboard_package("theiss")
    loader = probe.build_loader(definition, bytes_limit=MEMBER_LIMIT)
    frames = [
        probe.prepare_member(loader, definition, member.path)[1].collect(
            engine="streaming"
        )
        for member in corpus.members
    ]
    source, representative = probe.prepare_member(
        loader, definition, tmp_path / "data_table_representative.csv.gz"
    )
    assert representative.collect(engine="streaming").height == REPRESENTATIVE_RECORDS
    # The measured cardinality is the union across the inventory, so the
    # independent expectation is the same union computed by plain Polars.
    union = pl.concat(frames)
    for label, columns in probe.chart_keys(definition).items():
        assert (
            report.cardinality[label] == union.select(list(columns)).unique().height
        ), label


# --- Truncated and malformed archives ---------------------------------------


def test_truncated_gzip_is_refused_without_partial_metrics(tmp_path: Path) -> None:
    """The managed boundary maps a truncated archive to INVALID_FILE_TYPE."""
    good = gz(DIRECTORY_HEADER.encode() + line() * 4_000)
    path = tmp_path / "data_table_truncated.csv.gz"
    path.write_bytes(good[: int(len(good) * 0.8)])
    report = probe.measure_sources(
        probe.Corpus(members=(probe.gzip_member(path),)),
        settings=settings(),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path),
    )
    assert report.state is probe.MeasurementState.BLOCKED
    assert report.stopped_reason is probe.StopReason.INVALID_ARCHIVE
    assert report.error_code == ErrorCode.INVALID_FILE_TYPE.value
    member = report.members[0]
    assert member.state is probe.MemberState.REFUSED
    assert (member.source_rows, member.eligible_rows, member.expanded_bytes) == (
        0,
        0,
        0,
    )
    assert report.counts.source_rows == 0
    assert report.counts.eligible_rows == 0
    assert report.outputs == ()


def test_mislabelled_non_gzip_bytes_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "data_table_mislabelled.csv.gz"
    path.write_bytes(b"not gzip at all")
    report = probe.measure_sources(
        probe.Corpus(members=(probe.gzip_member(path),)),
        settings=settings(),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path),
    )
    assert report.state is probe.MeasurementState.BLOCKED
    assert report.stopped_reason is probe.StopReason.INVALID_ARCHIVE
    assert report.error_code == ErrorCode.INVALID_FILE_TYPE.value


def test_a_readable_archive_without_required_columns_is_a_source_refusal(
    tmp_path: Path,
) -> None:
    path = tmp_path / "data_table_wrong_shape.csv.gz"
    path.write_bytes(gz(b"a;b\n1;2\n"))
    report = probe.measure_sources(
        probe.Corpus(members=(probe.gzip_member(path),)),
        settings=settings(),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path),
    )
    assert report.state is probe.MeasurementState.BLOCKED
    assert report.stopped_reason is probe.StopReason.INVALID_SOURCE
    assert report.error_code == ErrorCode.VALIDATION_ERROR.value


# --- Expansion cap -----------------------------------------------------------


def test_expansion_cap_is_refused_by_the_existing_member_budget(tmp_path: Path) -> None:
    """A member above the production ceiling is FILE_TOO_LARGE; earlier members stand."""
    over_cap = HEAVY_BYTES - 1
    corpus = plan23_shape(tmp_path)
    report = probe.measure_sources(
        corpus,
        settings=settings(
            max_member_expanded_bytes=over_cap,
            max_total_expanded_bytes=TOTAL_LIMIT,
        ),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path),
    )
    assert report.state is probe.MeasurementState.BLOCKED
    assert report.stopped_reason is probe.StopReason.EXPANSION_CAP
    assert report.error_code == ErrorCode.FILE_TOO_LARGE.value
    assert [member.state for member in report.members[:3]] == [
        probe.MemberState.MEASURED,
        probe.MemberState.MEASURED,
        probe.MemberState.REFUSED,
    ]
    assert all(
        member.state is probe.MemberState.PENDING for member in report.members[3:]
    )
    refused = report.members[2]
    assert refused.allowed_expanded_bytes == over_cap
    assert refused.streamed_high_water_bytes > over_cap
    assert refused.streamed_high_water_bytes <= over_cap + probe.SCAN_CHUNK_BYTES
    assert report.outputs == ()
    assert report.counts.aggregate_rows == 2 * 11

    # The total budget is a separate bound: it wins when it is the tighter one.
    total_cap = REPRESENTATIVE_BYTES + SMALL_BYTES + 4096
    capped = probe.measure_sources(
        corpus,
        settings=settings(
            max_member_expanded_bytes=total_cap,
            max_total_expanded_bytes=total_cap,
        ),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path) / "total",
    )
    assert capped.stopped_reason is probe.StopReason.EXPANSION_CAP
    assert capped.members[2].allowed_expanded_bytes == 4096
    assert capped.members[2].error_code == ErrorCode.FILE_TOO_LARGE.value


def test_streaming_cap_stops_within_one_chunk_of_the_limit(tmp_path: Path) -> None:
    """The byte probe stops the moment the running total passes the cap."""
    path = tmp_path / "data_table_bomb.csv.gz"
    path.write_bytes(gz(b"x" * (8 * 1024 * 1024)))
    cap = 512 * 1024
    measurement = probe.measure_member(
        path,
        member_bytes_limit=cap,
        total_remaining_bytes=TOTAL_LIMIT,
        remaining_seconds=lambda: 60.0,
    )
    assert measurement.state is probe.MemberState.REFUSED
    assert measurement.error_code == ErrorCode.FILE_TOO_LARGE.value
    assert cap < measurement.expanded_bytes <= cap + probe.SCAN_CHUNK_BYTES


# --- Stop manifest -----------------------------------------------------------


def test_deadline_stops_measurement_and_reports_partial_state(tmp_path: Path) -> None:
    corpus = plan23_shape(tmp_path)
    report = probe.measure_sources(
        corpus,
        settings=settings(),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path),
        elapsed=blocking_clock(ticks=1),
        deadline_s=0.5,
    )
    assert report.state is probe.MeasurementState.PARTIAL
    assert report.stopped_reason is probe.StopReason.DEADLINE
    assert [member.state for member in report.members] == [
        probe.MemberState.STOPPED,
        probe.MemberState.PENDING,
    ] + [probe.MemberState.PENDING] * 33
    assert report.counts.member_count == 0
    assert report.counts.source_rows == 0
    assert report.outputs == ()
    assert report.cleanup is probe.CleanupState.COMPLETE


def test_disk_budget_stops_before_the_copy_exceeds_it(tmp_path: Path) -> None:
    corpus = plan23_shape(tmp_path)
    workspace = workspace_for(tmp_path)
    sentinel = populate_caller_workspace(workspace)
    report = probe.measure_sources(
        corpus,
        settings=settings(),
        tolerances=tolerances(max_disk_bytes=1),
        output_dir=owned_output(tmp_path),
        workspace=workspace,
    )
    assert report.state is probe.MeasurementState.BLOCKED
    assert report.stopped_reason is probe.StopReason.DISK_BUDGET
    assert report.outputs == ()
    assert_only_caller_workspace_survived(workspace, sentinel)


def test_rss_budget_stops_where_it_is_sampled(tmp_path: Path) -> None:
    """The RSS bound is checked at member boundaries against a fresh high-water read."""
    corpus = plan23_shape(tmp_path)
    report = probe.measure_sources(
        corpus,
        settings=settings(),
        # Growth is measured against the supplied baseline: a zero baseline turns
        # any resident footprint into an immediate overrun of a one-byte bound.
        tolerances=tolerances(max_rss_bytes=1, rss_baseline_bytes=0),
        output_dir=owned_output(tmp_path),
    )
    assert report.state is probe.MeasurementState.BLOCKED
    assert report.stopped_reason is probe.StopReason.RSS_BUDGET
    assert report.members[0].state is probe.MemberState.STOPPED
    assert report.outputs == ()


def test_member_count_budget_is_a_partial_measurement(tmp_path: Path) -> None:
    corpus = plan23_shape(tmp_path)
    report = probe.measure_sources(
        corpus,
        settings=settings(max_members=34),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path),
    )
    assert report.state is probe.MeasurementState.PARTIAL
    assert report.stopped_reason is probe.StopReason.MEMBER_COUNT
    assert report.counts.member_count == 34
    assert report.members[34].state is probe.MemberState.PENDING
    assert report.outputs == ()


def test_aggregate_row_budget_is_charged_across_grains(tmp_path: Path) -> None:
    """The row budget is charged per grain frame, so a later grain on the same
    member can exceed it even when every earlier grain fit."""
    corpus = plan23_shape(tmp_path)
    report = probe.measure_sources(
        corpus,
        settings=settings(max_aggregate_rows=10, chunk_rows=5),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path),
    )
    assert report.state is probe.MeasurementState.BLOCKED
    assert report.stopped_reason is probe.StopReason.AGGREGATE_ROWS
    assert report.error_code == ErrorCode.FILE_TOO_LARGE.value
    # The representative needs more than ten group rows across its eleven grains,
    # so it is refused mid-grain and contributes no aggregate total.
    assert report.members[0].state is probe.MemberState.REFUSED
    assert report.counts.aggregate_rows == 0
    assert report.outputs == ()


class BlockingClock:
    """A clock that reports one second until ``ticks`` calls, then zero.

    The corpus is built lazily *around* the clock: the first call sees the
    deadline, so the stop is deterministic whatever the machine speed.
    """

    def __init__(self, ticks: int) -> None:
        self.ticks = ticks
        self.calls = 0

    def __call__(self) -> float:
        self.calls += 1
        return 1.0 if self.calls > self.ticks else 0.0


def blocking_clock(*, ticks: int) -> BlockingClock:
    return BlockingClock(ticks)


# --- Publication, cleanup and preservation ----------------------------------


def test_complete_run_publishes_exactly_one_numeric_report(tmp_path: Path) -> None:
    corpus = plan23_shape(tmp_path)
    output = owned_output(tmp_path)
    report = probe.measure_sources(
        corpus,
        settings=settings(),
        tolerances=tolerances(),
        output_dir=output,
    )
    assert report.cleanup is probe.CleanupState.COMPLETE
    assert report.outputs == (probe.REPORT_FILENAME,)
    assert sorted(path.name for path in output.iterdir()) == [probe.REPORT_FILENAME]
    text = output.joinpath(probe.REPORT_FILENAME).read_text(encoding="utf-8")
    assert json.loads(text) == report.as_report()
    assert probe.serialize_report(report.as_report()) == text


def test_report_has_an_allow_listed_shape_without_rows_or_credentials(
    tmp_path: Path,
) -> None:
    corpus = plan23_shape(tmp_path)
    report = probe.measure_sources(
        corpus,
        settings=settings(),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path),
    )
    payload = report.as_report()
    assert set(payload) == set(probe.REPORT_KEYS)
    counts = payload["counts"]
    assert isinstance(counts, dict)
    assert set(counts) == set(probe.COUNTS_KEYS)
    grains = payload["grains"]
    assert isinstance(grains, list)
    for grain in grains:
        assert set(grain) == set(probe.GRAIN_KEYS)
        assert set(grain["dimensions"]) <= {
            "date",
            "audience",
            "category",
            "advertiser",
            "brand",
            "source_channel",
            "duration_seconds",
            "ad_type",
            "distribution",
            "prime_status",
            "position",
            "channel",
        }
    members = payload["members"]
    assert isinstance(members, list)
    assert all(
        set(member)
        <= set(
            probe.MemberMeasurement(Path(), "", probe.MemberState.PENDING).as_report()
        )
        for member in members
    )
    limits = payload["limits"]
    assert isinstance(limits, dict)
    assert set(limits) == {"production", "stop_manifest"}
    assert limits["production"] == {
        name: getattr(settings(), name) for name in probe.PRODUCTION_LIMIT_FIELDS
    }
    assert limits["stop_manifest"] == {
        "max_seconds": 300.0,
        "max_disk_bytes": 64 * 1024 * 1024,
        "max_rss_bytes": 4 * 1024 * 1024 * 1024,
    }
    text = probe.serialize_report(payload)
    # The report names a member only by its position in the inventory: a file
    # name can encode a real export's identity, and the report carries no
    # provenance beyond structure.
    for forbidden in (
        "2026-01",
        "Brand",
        "yes;",
        "Channel",
        str(tmp_path),
        "data_table_",
    ):
        assert forbidden not in text
    members = payload["members"]
    assert isinstance(members, list)
    assert [member["name"] for member in members if isinstance(member, dict)] == [
        f"member_{index:02d}" for index in range(35)
    ]


def test_rss_high_water_is_read_from_the_process_only() -> None:
    assert probe.rss_source() in {"proc_status", "getrusage"}
    assert probe.read_rss_bytes() > 0


def test_temp_workspace_is_removed_and_sources_are_preserved(tmp_path: Path) -> None:
    """Only the private scratch child is removed; the caller's directory survives."""
    corpus = plan23_shape(tmp_path)
    workspace = workspace_for(tmp_path)
    sentinel = populate_caller_workspace(workspace)
    before = {
        member.path: probe.member_digest(member.path) for member in corpus.members
    }
    report = probe.measure_sources(
        corpus,
        settings=settings(),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path),
        workspace=workspace,
    )
    assert report.cleanup is probe.CleanupState.COMPLETE
    assert_only_caller_workspace_survived(workspace, sentinel)
    after = {member.path: probe.member_digest(member.path) for member in corpus.members}
    assert after == before


def test_stopped_runs_leave_no_workspace_behind(tmp_path: Path) -> None:
    corpus = plan23_shape(tmp_path)
    workspace = workspace_for(tmp_path)
    sentinel = populate_caller_workspace(workspace)
    report = probe.measure_sources(
        corpus,
        settings=settings(),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path),
        workspace=workspace,
        elapsed=blocking_clock(ticks=1),
        deadline_s=0.5,
    )
    assert report.state is probe.MeasurementState.PARTIAL
    assert_only_caller_workspace_survived(workspace, sentinel)
    assert not owned_output(tmp_path).exists()


# --- Caller scratch ownership ------------------------------------------------


CALLER_SENTINEL = "caller-owned.txt"
CALLER_SENTINEL_BYTES = b"preexisting caller payload\n"


def populate_caller_workspace(workspace: Path) -> Path:
    """Build a caller-owned scratch parent that already holds a caller file.

    The caller's directory must pre-exist *with content*: an assertion against a
    fresh empty directory would stay green even if the probe still deleted the
    caller's own files.
    """
    workspace.mkdir(parents=True, exist_ok=True)
    previous = workspace / "previous-run"
    previous.mkdir()
    (previous / "artefact.bin").write_bytes(b"older run artefact")
    sentinel = workspace / CALLER_SENTINEL
    sentinel.write_bytes(CALLER_SENTINEL_BYTES)
    return sentinel


def private_children(workspace: Path) -> list[Path]:
    return sorted(path for path in workspace.glob("mkobi-measure-*"))


def assert_only_caller_workspace_survived(workspace: Path, sentinel: Path) -> None:
    """The caller's directory and every caller file survive; no scratch child does."""
    assert workspace.is_dir()
    assert sentinel.read_bytes() == CALLER_SENTINEL_BYTES
    assert (
        workspace / "previous-run" / "artefact.bin"
    ).read_bytes() == b"older run artefact"
    assert private_children(workspace) == []
    assert sorted(path.name for path in workspace.iterdir()) == [
        CALLER_SENTINEL,
        "previous-run",
    ]


def test_caller_workspace_survives_success_refusal_and_a_setup_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pre-populated caller scratch parent survives every outcome of a run.

    Success, a production refusal and a setup exception after the scratch child
    was allocated must all leave the caller's files intact and no private child
    behind. The proof is the filesystem itself, never a call spy.
    """
    corpus = plan23_shape(tmp_path)
    workspace = workspace_for(tmp_path)
    sentinel = populate_caller_workspace(workspace)
    hashes = {
        member.path: probe.member_digest(member.path) for member in corpus.members
    }

    succeeded = probe.measure_sources(
        corpus,
        settings=settings(),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path) / "success",
        workspace=workspace,
    )
    assert succeeded.state is probe.MeasurementState.COMPLETE
    assert_only_caller_workspace_survived(workspace, sentinel)

    truncated = tmp_path / "data_table_truncated.csv.gz"
    good = gz(DIRECTORY_HEADER.encode() + line() * 4_000)
    truncated.write_bytes(good[: int(len(good) * 0.8)])
    refused = probe.measure_sources(
        probe.Corpus(members=(probe.gzip_member(truncated),)),
        settings=settings(),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path) / "refused",
        workspace=workspace,
    )
    assert refused.state is probe.MeasurementState.BLOCKED
    assert_only_caller_workspace_survived(workspace, sentinel)

    def explode(run: object, members: object) -> None:
        raise RuntimeError("synthetic setup failure")

    monkeypatch.setattr(probe, "_run_inventory", explode)
    with pytest.raises(RuntimeError, match="synthetic setup failure"):
        probe.measure_sources(
            corpus,
            settings=settings(),
            tolerances=tolerances(),
            output_dir=owned_output(tmp_path) / "failed",
            workspace=workspace,
        )
    monkeypatch.undo()
    assert_only_caller_workspace_survived(workspace, sentinel)

    after = {member.path: probe.member_digest(member.path) for member in corpus.members}
    assert after == hashes
    assert (
        probe.member_digest(truncated)
        == hashlib.sha256(truncated.read_bytes()).hexdigest()
    )


def test_a_definition_load_failure_leaves_no_scratch_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed package definition load must not orphan an allocated scratch child.

    The definition loader is the *first* thing a run does with the world beyond
    its preflight checks, so this patches the loader itself — not
    ``_run_inventory`` — and proves on the filesystem that the run raised and
    left neither a private child nor a report behind.
    """
    corpus = plan23_shape(tmp_path)
    workspace = workspace_for(tmp_path)
    sentinel = populate_caller_workspace(workspace)
    output = owned_output(tmp_path)
    hashes = {
        member.path: probe.member_digest(member.path) for member in corpus.members
    }

    def fail_to_load(_key: str) -> object:
        raise RuntimeError("definition load failed")

    monkeypatch.setattr(probe, "load_dashboard_package", fail_to_load)
    with pytest.raises(RuntimeError, match="definition load failed"):
        probe.measure_sources(
            corpus,
            settings=settings(),
            tolerances=tolerances(),
            output_dir=output,
            workspace=workspace,
        )
    monkeypatch.undo()

    assert_only_caller_workspace_survived(workspace, sentinel)
    assert not output.exists()
    after = {member.path: probe.member_digest(member.path) for member in corpus.members}
    assert after == hashes


def test_caller_files_survive_when_the_workspace_helper_is_used_directly(
    tmp_path: Path,
) -> None:
    """The allocator is reusable by another adapter: child only, never the parent."""
    parent = tmp_path / "staging-parent"
    sentinel = populate_caller_workspace(parent)

    child = probe.allocate_scratch(parent)

    assert child.parent.resolve() == parent.resolve()
    assert child.name.startswith("mkobi-measure-")
    assert child.is_dir()
    assert sentinel.read_bytes() == CALLER_SENTINEL_BYTES
    assert probe._remove_workspace(child) is probe.CleanupState.COMPLETE
    assert not child.exists()
    assert_only_caller_workspace_survived(parent, sentinel)

    # Defence in depth: the remover refuses to recurse into a caller-owned parent.
    with pytest.raises(probe.MeasurementError, match="caller-owned"):
        probe._remove_workspace(parent)
    assert_only_caller_workspace_survived(parent, sentinel)


# --- Refusals that must fire before anything is created ----------------------


def assert_nothing_created(scratch_parent: Path, output: Path) -> None:
    """A refused run allocated no scratch child and created no report."""
    assert [path for path in scratch_parent.glob("mkobi-measure-*")] == []
    assert not output.exists()


def test_scratch_inside_the_source_tree_is_refused_before_work(tmp_path: Path) -> None:
    corpus = plan23_shape(tmp_path)
    output = tmp_path.parent / f"{tmp_path.name}-report"
    cases = (tmp_path / "scratch", tmp_path / "nested" / "scratch")
    for scratch in cases:
        with pytest.raises(probe.MeasurementError, match="scratch"):
            probe.measure_sources(
                corpus,
                settings=settings(),
                tolerances=tolerances(),
                output_dir=output,
                workspace=scratch,
                scope=str(tmp_path),
            )
        assert_nothing_created(scratch_parent=tmp_path, output=output)

    # Without a scope the members' own parents are the whole source tree. An
    # isolated directory holding only two members makes "inside the tree" and
    # "above the members" unambiguous: neither is a mere sibling of a member.
    source_tree = tmp_path / "isolated"
    members_only = source_tree / "members"
    members_only.mkdir(parents=True)
    for member in corpus.members[:2]:
        shutil.copyfile(member.path, members_only / member.path.name)
    relocated = tuple(
        probe.gzip_member(members_only / member.path.name)
        for member in corpus.members[:2]
    )
    for candidate in (members_only / "scratch", source_tree):
        with pytest.raises(probe.MeasurementError, match="scratch"):
            probe.measure_sources(
                probe.Corpus(members=relocated),
                settings=settings(),
                tolerances=tolerances(),
                output_dir=output,
                workspace=candidate,
            )
        assert_nothing_created(scratch_parent=source_tree, output=output)
    # The member directory itself is a source tree, so it is refused as scratch.
    with pytest.raises(probe.MeasurementError, match="scratch"):
        probe.measure_sources(
            probe.Corpus(members=relocated),
            settings=settings(),
            tolerances=tolerances(),
            output_dir=output,
            workspace=members_only,
        )
    assert_nothing_created(scratch_parent=members_only, output=output)


def test_scratch_reaching_the_source_tree_through_a_symlink_alias_is_refused(
    tmp_path: Path,
) -> None:
    corpus = plan23_shape(tmp_path)
    output = tmp_path.parent / f"{tmp_path.name}-report"
    alias = tmp_path / "alias"
    alias.symlink_to(tmp_path, target_is_directory=True)

    with pytest.raises(probe.MeasurementError, match="scratch"):
        probe.measure_sources(
            corpus,
            settings=settings(),
            tolerances=tolerances(),
            output_dir=output,
            workspace=alias / "scratch",
            scope=str(tmp_path),
        )
    assert_nothing_created(scratch_parent=tmp_path, output=output)
    assert not (tmp_path / "scratch").exists()


def test_overlapping_scratch_and_report_roots_are_refused(tmp_path: Path) -> None:
    corpus = plan23_shape(tmp_path)
    scratch_parent = workspace_for(tmp_path)
    cases = (
        (scratch_parent, scratch_parent),
        (scratch_parent, scratch_parent / "report"),
        (scratch_parent / "report", scratch_parent),
    )
    for workspace, output in cases:
        with pytest.raises(probe.MeasurementError, match="scratch"):
            probe.measure_sources(
                corpus,
                settings=settings(),
                tolerances=tolerances(),
                output_dir=output,
                workspace=workspace,
            )
        assert [path for path in scratch_parent.glob("mkobi-measure-*")] == []
        assert not output.exists() or output == scratch_parent

    real_report = tmp_path.parent / f"{tmp_path.name}-reports"
    real_report.mkdir()
    alias = tmp_path.parent / f"{tmp_path.name}-report-alias"
    alias.symlink_to(real_report, target_is_directory=True)
    with pytest.raises(probe.MeasurementError, match="scratch"):
        probe.measure_sources(
            corpus,
            settings=settings(),
            tolerances=tolerances(),
            output_dir=alias,
            workspace=real_report / "scratch",
        )
    # ``real_report`` exists because the test made it; the refusal must leave it
    # untouched and must not create the overlapping scratch child through the alias.
    assert [path for path in real_report.iterdir()] == []


@pytest.mark.parametrize(
    "override",
    [
        {"max_seconds": float("nan")},
        {"max_seconds": float("inf")},
        {"max_disk_bytes": float("inf")},
        {"max_rss_bytes": float("nan")},
        {"rss_baseline_bytes": float("nan")},
    ],
)
def test_nonfinite_stop_manifest_is_rejected(override: dict[str, float]) -> None:
    values: dict[str, float] = {
        "max_seconds": 1.0,
        "max_disk_bytes": 1,
        "max_rss_bytes": 1,
        "rss_baseline_bytes": 0,
    }
    values.update(override)
    with pytest.raises(ValueError, match="finite"):
        probe.MeasurementTolerances(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize("deadline", [float("nan"), float("inf")])
def test_nonfinite_deadline_is_refused_before_work(
    tmp_path: Path, deadline: float
) -> None:
    corpus = plan23_shape(tmp_path)
    scratch = workspace_for(tmp_path)
    with pytest.raises(probe.MeasurementError, match="finite"):
        probe.measure_sources(
            corpus,
            settings=settings(),
            tolerances=tolerances(),
            output_dir=owned_output(tmp_path),
            workspace=scratch,
            deadline_s=deadline,
        )
    assert_nothing_created(scratch_parent=scratch, output=owned_output(tmp_path))


def test_a_duplicate_member_is_refused_before_work(tmp_path: Path) -> None:
    corpus = plan23_shape(tmp_path)
    first = corpus.members[0]
    scratch = workspace_for(tmp_path)
    for duplicate in (first, probe.gzip_member(first.path)):
        with pytest.raises(probe.MeasurementError, match="duplicate"):
            probe.measure_sources(
                probe.Corpus(members=(first, corpus.members[1], duplicate)),
                settings=settings(),
                tolerances=tolerances(),
                output_dir=owned_output(tmp_path),
                workspace=scratch,
            )
        assert_nothing_created(scratch_parent=scratch, output=owned_output(tmp_path))


def test_a_symlink_alias_of_a_member_is_a_duplicate(tmp_path: Path) -> None:
    corpus = plan23_shape(tmp_path)
    first = corpus.members[0]
    alias = tmp_path / "member_alias.csv.gz"
    alias.symlink_to(first.path)
    scratch = workspace_for(tmp_path)
    with pytest.raises(probe.MeasurementError, match="duplicate"):
        probe.measure_sources(
            probe.Corpus(members=(first, probe.gzip_member(alias))),
            settings=settings(),
            tolerances=tolerances(),
            output_dir=owned_output(tmp_path),
            workspace=scratch,
        )
    assert_nothing_created(scratch_parent=scratch, output=owned_output(tmp_path))


# --- Ownership and input contract -------------------------------------------


def test_probe_refuses_an_unowned_output_directory(tmp_path: Path) -> None:
    occupied = tmp_path / "occupied"
    occupied.mkdir()
    (occupied / "leftover.txt").write_text("another run", encoding="utf-8")
    corpus = plan23_shape(tmp_path)
    with pytest.raises(probe.MeasurementError, match="not empty"):
        probe.measure_sources(
            corpus,
            settings=settings(),
            tolerances=tolerances(),
            output_dir=occupied,
        )
    assert (occupied / "leftover.txt").read_text(encoding="utf-8") == "another run"


def test_probe_refuses_an_output_directory_beneath_the_source_tree(
    tmp_path: Path,
) -> None:
    corpus = plan23_shape(tmp_path)
    with pytest.raises(probe.MeasurementError, match="source"):
        probe.measure_sources(
            corpus,
            settings=settings(),
            tolerances=tolerances(),
            output_dir=tmp_path / "inside",
            scope=str(tmp_path),
        )


def test_probe_refuses_an_output_directory_containing_a_source(tmp_path: Path) -> None:
    corpus = plan23_shape(tmp_path)
    with pytest.raises(probe.MeasurementError, match="source"):
        probe.measure_sources(
            corpus,
            settings=settings(),
            tolerances=tolerances(),
            output_dir=tmp_path,
        )


def test_a_missing_member_is_refused_as_a_changed_source(tmp_path: Path) -> None:
    corpus = plan23_shape(tmp_path)
    corpus.members[1].path.unlink()
    report = probe.measure_sources(
        corpus,
        settings=settings(),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path),
    )
    assert report.state is probe.MeasurementState.BLOCKED
    assert report.stopped_reason is probe.StopReason.SOURCE_CHANGED
    assert report.members[1].state is probe.MemberState.REFUSED
    assert report.outputs == ()


def test_names_are_read_verbatim_not_matched_to_a_pattern(tmp_path: Path) -> None:
    path = tmp_path / "arbitrary-export.csv.gz"
    path.write_bytes(gz(DIRECTORY_HEADER.encode() + line()))
    report = probe.measure_sources(
        probe.Corpus(members=(probe.gzip_member(path),)),
        settings=settings(),
        tolerances=tolerances(),
        output_dir=owned_output(tmp_path),
    )
    assert report.state is probe.MeasurementState.COMPLETE
    assert report.counts.member_count == 1
    assert report.members[0].name == "arbitrary-export.csv.gz"


@pytest.mark.parametrize(
    "override",
    [
        {"max_seconds": 0.0},
        {"max_seconds": -1.0},
        {"max_disk_bytes": 0},
        {"max_rss_bytes": 0},
        {"rss_baseline_bytes": -1},
    ],
)
def test_non_positive_stop_manifest_is_rejected(override: dict[str, float]) -> None:
    values: dict[str, float] = {
        "max_seconds": 1.0,
        "max_disk_bytes": 1,
        "max_rss_bytes": 1,
        "rss_baseline_bytes": 0,
    }
    values.update(override)
    with pytest.raises(ValueError):
        probe.MeasurementTolerances(**values)  # type: ignore[arg-type]


def test_app_exception_is_reported_by_code_only() -> None:
    error = AppException(code=ErrorCode.FILE_TOO_LARGE, detail="/secret/export.csv.gz")
    assert probe.error_code_of(error) == ErrorCode.FILE_TOO_LARGE.value
    assert "/secret" not in probe.error_code_of(error)
    assert probe.error_code_of(ValueError("/secret/path")) == "ValueError"


def test_chart_codes_come_from_the_packaged_definition() -> None:
    definition = probe.load_dashboard_package("theiss")
    assert sorted(fx.charts_by_code(definition)) == [
        f"G{index:02d}" for index in range(1, 12)
    ]


# --- Corpus builders ---------------------------------------------------------


def plan23_shape(directory: Path) -> probe.Corpus:
    """35 members: representative, small, heavy-expanding and 32 fillers."""
    paths: list[Path] = []
    representative = directory / "data_table_representative.csv.gz"
    representative.write_bytes(
        gz(DIRECTORY_HEADER.encode() + line() * REPRESENTATIVE_RECORDS)
    )
    paths.append(representative)
    small = directory / "data_table_small.csv.gz"
    small.write_bytes(
        gz(DIRECTORY_HEADER.encode() + line(duration="10") * SMALL_RECORDS)
    )
    paths.append(small)
    heavy = directory / "data_table_heavy.csv.gz"
    heavy.write_bytes(gz(DIRECTORY_HEADER.encode() + line() * HEAVY_RECORDS))
    paths.append(heavy)
    filler_payload = gz(DIRECTORY_HEADER.encode() + line() * FILLER_RECORDS)
    for index in range(FILLER_MEMBERS):
        filler = directory / f"filler_{index:02d}.csv.gz"
        filler.write_bytes(filler_payload)
        paths.append(filler)
    return probe.Corpus(members=tuple(probe.gzip_member(path) for path in paths))
