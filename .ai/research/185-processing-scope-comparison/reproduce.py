#!/usr/bin/env python3
"""Task 185 — compare per-member, grouped and whole-batch preparation scope.

Runs the production preparation path and two wider-scope prototypes over identical
deterministic synthetic inputs, and reports measured cost, memory and output parity.

Arms
----
``baseline``
    The unchanged production ``prepare_batch``: per member, the source is read once
    per numeric blank-evidence column and once per graph reduction, then every
    graph's member parts are globally merged.
``groups``
    Prototype: the required per-file admission (checked scan, blank evidence,
    counts, diagnostics) stays per member, but each bounded group of members is
    normalised once into a materialised canonical frame and each graph is reduced
    once per group; group parts are then merged with the production
    ``merge_parts`` exactly as the baseline merges member parts.
``batch``
    Prototype: the same per-file admission, then every member's canonical frame is
    materialised and all of them are concatenated into one logical scope; each
    graph is reduced once over the whole batch, with no cross-member merge.

Every arm calls the production processor, reducer, writer and merge functions
(``prepare_source_v2``, ``_blank_evidence``, ``_blank_diagnostics``, ``_count``,
``_group``, ``_write_parts``, ``merge_parts``, ``iter_prepared_graph_chunks``).
Only the loop that chooses the execution scope is prototype code; every such
adapter is marked ``PROTOTYPE`` below. The prototypes do not re-implement the
per-member byte/row admission checks: the synthetic input is inside them and the
same ``_Budget`` charges every parquet write.

Usage
-----
Parent (orchestrates, writes raw samples)::

    python reproduce.py --facts 120000 --reps 3 --group-size 5 \
        --out .ai/tmp/185-processing-scope/raw

Child (one arm, one repetition; the parent invokes it)::

    python reproduce.py --arm groups --files 35 --facts 120000 \
        --input-dir .../inputs/35-120000 --scratch ... --out-json .../run.json

No database, broker or network is used. Run it in the project application image
(Linux + the project's dependencies) so the measured modules are the deployed
ones; the report records the exact hashes and container limits.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import resource
import shutil
import statistics
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

_APP_ROOT_ENV = os.environ.get("PROBE_APP_ROOT")
_APP_ROOT = Path(_APP_ROOT_ENV) if _APP_ROOT_ENV else Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_APP_ROOT / "src"))

os.environ.setdefault("ENV", "test")
os.environ.setdefault("JWT__SECRET_KEY", "task-185-probe-secret-key-0123456789abcdef")
# One Polars thread keeps the reduction's float summation order repeatable and
# bounds reader CPU; it is recorded as part of the workload identity.
os.environ.setdefault("POLARS_MAX_THREADS", "1")

import polars as pl  # noqa: E402

from mkobi.config import ManagedBatchSettings  # noqa: E402
from mkobi.dashboard_packages.registry import (  # noqa: E402
    get_preprocessor,
    load_dashboard_package,
)
from mkobi.data.loaders.loader import CSVLoader  # noqa: E402
from mkobi.data.processing import package_batch  # noqa: E402
from mkobi.models.dashboard_package import (  # noqa: E402
    DashboardPackageBinding,
    DashboardPackageRuntimeIds,
    definition_fingerprints,
)
from mkobi.models.data import LoaderConfig  # noqa: E402
from mkobi.models.enums import FileExtensionEnum  # noqa: E402
from mkobi.models.ingestion_batch import (  # noqa: E402
    BatchAdmission,
    BatchCounts,
    BatchMemberDeclaration,
    BatchPreparation,
    ExecutionClaim,
    FrozenBatchContext,
    PreparedBatch,
    PreparedGraph,
    PreparedMember,
)
from mkobi.utils.batch_staging import BatchStaging  # noqa: E402

# ---------------------------------------------------------------------------
# Deterministic synthetic Theiss-shaped source
# ---------------------------------------------------------------------------

DATE_START = date(2023, 1, 1)
DATE_COUNT = 1094
AUDIENCES = ("Adults", "18-34", "18+", "Women", "Men", "Kids", "Other")
CATEGORIES = ("Cat Alpha", "Cat Beta", "Cat Gamma", "Cat Delta", "Cat Epsilon", "Cat Zeta")
AD_TYPES = ("Spot", "Sponsorship", "Promo", "Bumper", "Teaser", "Ident")
DISTRIBUTIONS = ("Network", "Regional")
POSITIONS = ("First", "Middle", "Last", "Isolated", "Pod", "Break")
DURATIONS = ("5", "10", "15", "20", "30", "60")
FACTS_PATTERN = (3, 4, 4, 4, 5, 4, 3, 4)
MEASURES = ("RtgPerSum", "StandRtgPerSum", "SalesRtgPerSum", "StandSalesRtgPerSum")
ALL_NULL_GROUP = 0  # group % 997 == 0 -> its SalesRtgPerSum is blank in every file
CONTROL_CHART = "annual-brand-volume"

_HEADER = (
    "Competitor", "researchDate", "targetAudience", "articleLevel4Name_clean",
    "advertiserName_clean", "brandName_clean", "RtgPerSum", "StandRtgPerSum",
    "SalesRtgPerSum", "StandSalesRtgPerSum", "adStandardDuration", "adTypeName",
    "adDistributionTypeName", "adPrimeTimeStatusName", "adPositionTypeName",
    "tvCompanyName", "QuantitySum",
)


def _num(value: int, scale: int = 1000, decimals: int = 3) -> str:
    whole, fraction = divmod(value % (scale * 10**decimals), 10**decimals)
    return f"{whole},{fraction:0{decimals}d}"


def _file_slots(files: int) -> list[int]:
    """Uneven deterministic member weights: 1,3,2,4,2,3 repeating."""
    weights = (1, 3, 2, 4, 2, 3)
    return [weights[index % len(weights)] for index in range(files)]


def assign_file(group: int, fact: int, files: int, slots: list[int]) -> int:
    """Uneven, deterministic assignment that still spreads one key across files."""
    if files == 1:
        return 0
    total = sum(slots)
    position = (group * 11 + fact * 7) % total
    cursor = 0
    for index, weight in enumerate(slots):
        cursor += weight
        if position < cursor:
            return index
    return files - 1


def iter_facts(files: int):
    """Yield ``(file_index, row_dict)`` for every fact, deterministically.

    The last member carries an all-blank ``SalesRtgPerSum`` column and group 0 is
    blank in every member, so a plan that replaces instead of summing, or turns
    null into zero, fails the parity and control checks.
    """
    slots = _file_slots(files)
    all_null_member = files - 1
    group = 0
    while True:
        day = DATE_START + timedelta(days=group % DATE_COUNT)
        channel = group % 33
        audience = AUDIENCES[group % len(AUDIENCES)]
        category = CATEGORIES[group % len(CATEGORIES)]
        advertiser = f"Advertiser {group % 1200:04d} Holdings"
        brand = f"Brand {group % 400:04d}"
        variant = (" (Network)", " (Internet)")[(group * 31) % 100 < 54]
        second_distribution = (group * 41) % 100 < 46
        second_ad_type = (group * 43) % 100 < 28
        second_duration = (group * 47) % 1000 < 85
        second_position = (group * 53) % 1000 < 14
        second_prime = (group * 59) % 100 < 91
        k = FACTS_PATTERN[group % len(FACTS_PATTERN)]
        for fact in range(k):
            last = fact == k - 1
            distribution = (
                DISTRIBUTIONS[1] if (last and second_distribution) else DISTRIBUTIONS[0]
            )
            ad_type = AD_TYPES[(group + (1 if last and second_ad_type else 0)) % len(AD_TYPES)]
            duration = DURATIONS[(group + (1 if last and second_duration else 0)) % len(DURATIONS)]
            position = POSITIONS[(group + (1 if last and second_position else 0)) % len(POSITIONS)]
            prime = "Prime Time" if (last and second_prime) else "N/A"
            seed = group * 11 + fact
            member = assign_file(group, fact, files, slots)
            blank_sales = member == all_null_member or group % 997 == 0
            yield member, {
                "Competitor": "yes",
                "researchDate": day.isoformat(),
                "targetAudience": audience,
                "articleLevel4Name_clean": category,
                "advertiserName_clean": advertiser,
                "brandName_clean": brand,
                "RtgPerSum": "0,000" if seed % 23 == 0 else _num(seed * 7919 + 101),
                "StandRtgPerSum": _num(seed * 3571 + 7),
                "SalesRtgPerSum": "" if blank_sales else _num(seed * 104729 + 311, scale=10000),
                "StandSalesRtgPerSum": _num(seed * 1543 + 13, scale=10000),
                "adStandardDuration": duration,
                "adTypeName": ad_type,
                "adDistributionTypeName": distribution,
                "adPrimeTimeStatusName": prime,
                "adPositionTypeName": position,
                "tvCompanyName": f"TV Channel {channel:02d}{variant}",
                "QuantitySum": _num(seed * 3 + 1, scale=10, decimals=1),
            }
        group += 1


def control_key() -> dict[str, str]:
    """The exact dims of group 0 in the base-grain chart (all-null control)."""
    group = ALL_NULL_GROUP
    variant = (" (Network)", " (Internet)")[(group * 31) % 100 < 54]
    return {
        "date": DATE_START.isoformat(),
        "audience": AUDIENCES[group % len(AUDIENCES)],
        "category": CATEGORIES[group % len(CATEGORIES)],
        "advertiser": f"Advertiser {group % 1200:04d} Holdings",
        "brand": f"Brand {group % 400:04d}",
        "source_channel": f"TV Channel {group % 33:02d}{variant}",
    }


def write_inputs(files: int, facts: int, root: Path) -> dict[str, Any]:
    """Write one gzip CSV per member plus an identity file (parent only)."""
    root.mkdir(parents=True, exist_ok=True)
    rows = [0] * files
    digests = [hashlib.sha256() for _ in range(files)]
    buffers = [io.StringIO(newline="") for _ in range(files)]
    writers = [
        csv.DictWriter(buffer, fieldnames=_HEADER, delimiter=";", lineterminator="\n")
        for buffer in buffers
    ]
    for writer in writers:
        writer.writeheader()
    written = 0
    for member, row in iter_facts(files):
        writers[member].writerow(row)
        rows[member] += 1
        written += 1
        if written >= facts:
            break
    sizes = []
    total = 0
    for index in range(files):
        payload = buffers[index].getvalue().encode("utf-8")
        digests[index].update(payload)
        compressed = gzip.compress(payload, compresslevel=6)
        (root / f"member-{index:02d}.csv.gz").write_bytes(compressed)
        sizes.append(len(compressed))
        total += len(compressed)
    identity = {
        "files": files,
        "facts": written,
        "rows_per_file": rows,
        "compressed_bytes_per_file": sizes,
        "compressed_bytes": total,
        "source_sha256_per_file": [digest.hexdigest() for digest in digests],
        "source_sha256": hashlib.sha256(
            "".join(digest.hexdigest() for digest in digests).encode()
        ).hexdigest(),
        "control_key": control_key(),
        "control_group_facts": FACTS_PATTERN[ALL_NULL_GROUP % len(FACTS_PATTERN)],
        "control_group_files": sorted(
            {
                assign_file(ALL_NULL_GROUP, fact, files, _file_slots(files))
                for fact in range(FACTS_PATTERN[ALL_NULL_GROUP % len(FACTS_PATTERN)])
            }
        ),
    }
    (root / "identity.json").write_text(json.dumps(identity, indent=2), encoding="utf-8")
    return identity


# ---------------------------------------------------------------------------
# Instrumentation
# ---------------------------------------------------------------------------


class Meter:
    def __init__(self) -> None:
        self.wall: dict[str, float] = {}
        self.calls: dict[str, int] = {}
        self.rows: dict[str, int] = {}
        self.active = False

    def mark(self, label: str, seconds: float, rows: int = 0) -> None:
        self.wall[label] = self.wall.get(label, 0.0) + seconds
        self.calls[label] = self.calls.get(label, 0) + 1
        self.rows[label] = self.rows.get(label, 0) + rows


METER = Meter()


def instrument() -> None:
    import functools

    def wrap_sync(label, original, rows_of=None):
        @functools.wraps(original)
        def wrapper(*args, **kwargs):
            if not METER.active:
                return original(*args, **kwargs)
            started = time.perf_counter()
            result = original(*args, **kwargs)
            METER.mark(label, time.perf_counter() - started)
            if rows_of is not None:
                try:
                    METER.rows[label] += rows_of(result)
                except Exception:
                    pass
            return result

        return wrapper

    def wrap_batches(original):
        """One generator creation is one full scan of the source or intermediate plan."""

        @functools.wraps(original)
        def wrapper(source, chunk_rows):
            if not METER.active:
                yield from original(source, chunk_rows)
                return
            started = time.perf_counter()
            total = 0
            try:
                for frame in original(source, chunk_rows):
                    total += frame.height
                    yield frame
            finally:
                METER.mark("batches", time.perf_counter() - started, total)

        return wrapper

    package_batch.CSVLoader.checked_batches = wrap_batches(
        package_batch.CSVLoader.checked_batches
    )
    package_batch.CSVLoader.checked_scan = wrap_sync(
        "checked_scan", package_batch.CSVLoader.checked_scan
    )
    package_batch._blank_evidence = wrap_sync(
        "blank_evidence", package_batch._blank_evidence, lambda frame: frame.height
    )
    package_batch._blank_diagnostics = wrap_sync(
        "blank_diagnostics", package_batch._blank_diagnostics
    )
    package_batch._count = wrap_sync("count", package_batch._count, lambda value: value)
    package_batch._group = wrap_sync("group", package_batch._group)
    package_batch._write_parts = wrap_sync(
        "write_parts",
        package_batch._write_parts,
        lambda graph: sum(part.rows for part in graph.parts),
    )
    package_batch.merge_parts = wrap_sync("merge_parts", package_batch.merge_parts)


# ---------------------------------------------------------------------------
# Admission
# ---------------------------------------------------------------------------


def build_admission(
    files: int,
    input_dir: Path,
    staging_root: Path,
    identity: dict[str, Any],
) -> tuple[BatchAdmission, ExecutionClaim, BatchStaging, ManagedBatchSettings]:
    definition = load_dashboard_package("theiss")
    full, data = definition_fingerprints(definition)
    manifest = definition.manifest
    binding = DashboardPackageBinding(
        package_key=manifest.key,
        schema_version=manifest.schema_version,
        version=manifest.version,
        processor_key=manifest.processor,
        processor_version=manifest.processor_version,
        snapshot=definition,
        fingerprint=full,
        data_contract_fingerprint=data,
        definition_revision=1,
        runtime_ids=DashboardPackageRuntimeIds(
            graphs={
                chart.id: uuid5(NAMESPACE_URL, f"mkobi-185/{chart.id}")
                for chart in definition.charts
            }
        ),
    )
    admission_id = uuid5(
        NAMESPACE_URL, f"mkobi-185-batch/{files}/{identity['facts']}"
    )
    admission = BatchAdmission(
        id=admission_id,
        context=FrozenBatchContext(
            dashboard_id=uuid5(NAMESPACE_URL, "mkobi-185-dashboard"),
            uploader_id=uuid5(NAMESPACE_URL, "mkobi-185-uploader"),
            binding=binding,
            reset_epoch=0,
        ),
        members=tuple(
            BatchMemberDeclaration(
                id=uuid5(NAMESPACE_URL, f"mkobi-185-member/{files}/{index}"),
                ordinal=index,
                filename=f"member-{index:02d}.csv.gz",
                extension=FileExtensionEnum.CSV_GZ,
            )
            for index in range(files)
        ),
    )
    claim = ExecutionClaim(
        batch_id=admission.id,
        generation=1,
        token=uuid5(NAMESPACE_URL, f"mkobi-185-token/{files}"),
    )
    staging = BatchStaging(staging_root, admission.id)
    for declaration in admission.members:
        target = staging.create_parent(declaration.original_reference)
        target.write_bytes((input_dir / f"member-{declaration.ordinal:02d}.csv.gz").read_bytes())
    settings = ManagedBatchSettings().model_copy(
        update={
            "max_members": 64,
            "max_member_compressed_bytes": 16 * 1024**2,
            "max_total_compressed_bytes": 512 * 1024**2,
            "max_member_expanded_bytes": 256 * 1024**2,
            "max_total_expanded_bytes": 5 * 1024**3,
            "max_intermediate_bytes": 2 * 1024**3,
            "max_aggregate_rows": 20_000_000,
            "chunk_rows": 2_000,
        }
    )
    return admission, claim, staging, settings


def _templates(admission: BatchAdmission) -> tuple[PreparedGraph, ...]:
    definition = admission.context.binding.snapshot
    return tuple(
        PreparedGraph(
            chart_id=chart.id,
            graph_id=admission.context.binding.runtime_ids.graphs[chart.id],
            dimensions=tuple(chart.dimensions),
            measure_ids=tuple(chart.measure_ids),
            parts=(),
        )
        for chart in definition.charts
    )


def _loader(definition, limit: int) -> CSVLoader:
    return CSVLoader(
        LoaderConfig(
            max_file_size=limit,
            required_columns=[
                field.source for field in definition.processing.fields if field.required
            ],
        )
    )


class BufferedMember:
    def __init__(self, declaration, expanded, source_rows, eligible_rows, diagnostics):
        self.declaration = declaration
        self.expanded = expanded
        self.source_rows = source_rows
        self.eligible_rows = eligible_rows
        self.diagnostics = diagnostics

    def to_member(self) -> PreparedMember:
        return PreparedMember(
            member_id=self.declaration.id,
            graphs=(),
            preparation=BatchPreparation(
                references=(),
                expanded_bytes=self.expanded,
                intermediate_bytes=0,
                counts=BatchCounts(
                    source_rows=self.source_rows,
                    eligible_rows=self.eligible_rows,
                    excluded_rows=self.source_rows - self.eligible_rows,
                    aggregate_rows=0,
                ),
                blank_numeric_cells=self.diagnostics,
            ),
        )


def _admit_member(declaration, staging, loader, processing, chunk_rows):
    """The required per-file admission: checked scan, evidence, counts, diagnostics."""
    path = staging.resolve(declaration.original_reference)
    source, expanded = loader.checked_scan(
        path,
        separator=processing.delimiter,
        encoding=processing.encoding,
        has_header=True,
    )
    evidence = package_batch._blank_evidence(source, processing)
    source_rows = package_batch._count(source, chunk_rows)
    diagnostics = package_batch._blank_diagnostics(evidence, processing)
    return source, expanded, source_rows, diagnostics


# ---------------------------------------------------------------------------
# Arms
# ---------------------------------------------------------------------------


def arm_baseline(admission, claim, staging, settings) -> PreparedBatch:
    return package_batch.prepare_batch(admission, claim, staging, settings)


def arm_groups(admission, claim, staging, settings, group_size: int) -> PreparedBatch:
    """PROTOTYPE: admission per member, one normalised scope per bounded group."""
    definition = admission.context.binding.snapshot
    processing = definition.processing
    processor = get_preprocessor(
        admission.context.binding.processor_key,
        admission.context.binding.processor_version,
    )
    templates = _templates(admission)
    budget = package_batch._Budget(settings, None)
    loader = _loader(definition, settings.max_member_expanded_bytes)
    members: list[PreparedMember] = []
    group_parts: dict[str, list] = {template.chart_id: [] for template in templates}
    pending: list[pl.LazyFrame] = []
    pending_members: list[BufferedMember] = []

    def flush() -> None:
        if not pending:
            return
        started = time.perf_counter()
        combined = pl.concat(pending).collect(engine="streaming")
        METER.mark("canonical_materialize", time.perf_counter() - started, combined.height)
        cold = combined.lazy()
        for template in templates:
            graph = package_batch._write_parts(
                package_batch._group(cold, template.dimensions, template.measure_ids),
                template,
                claim,
                staging,
                budget,
            )
            group_parts[template.chart_id].append(graph)
        for buffered in pending_members:
            members.append(buffered.to_member())
        pending.clear()
        pending_members.clear()

    for declaration in admission.members:
        source, expanded, source_rows, diagnostics = _admit_member(
            declaration, staging, loader, processing, settings.chunk_rows
        )
        eligible = package_batch._count(processor(source), settings.chunk_rows)
        pending.append(processor(source))
        pending_members.append(
            BufferedMember(declaration, expanded, source_rows, eligible, diagnostics)
        )
        if len(pending) >= group_size:
            flush()
    flush()

    merged: list[PreparedGraph] = []
    for template in templates:
        inputs = [part for graph in group_parts[template.chart_id] for part in graph.parts]
        if inputs:
            merged.append(
                package_batch._write_parts(
                    package_batch.merge_parts(
                        [staging.resolve(part.reference) for part in inputs],
                        template.dimensions,
                        template.measure_ids,
                    ),
                    template,
                    claim,
                    staging,
                    budget,
                )
            )
        else:
            merged.append(template)
    return _assemble(admission, claim, members, merged, budget)


def arm_batch(admission, claim, staging, settings) -> PreparedBatch:
    """PROTOTYPE: admission per member, one whole-batch scope, no merge."""
    definition = admission.context.binding.snapshot
    processing = definition.processing
    processor = get_preprocessor(
        admission.context.binding.processor_key,
        admission.context.binding.processor_version,
    )
    templates = _templates(admission)
    budget = package_batch._Budget(settings, None)
    loader = _loader(definition, settings.max_member_expanded_bytes)
    members: list[PreparedMember] = []
    frames = []
    for declaration in admission.members:
        source, expanded, source_rows, diagnostics = _admit_member(
            declaration, staging, loader, processing, settings.chunk_rows
        )
        eligible = package_batch._count(processor(source), settings.chunk_rows)
        started = time.perf_counter()
        frame = processor(source).collect(engine="streaming")
        METER.mark("canonical_materialize", time.perf_counter() - started, frame.height)
        frames.append(frame)
        members.append(
            BufferedMember(declaration, expanded, source_rows, eligible, diagnostics).to_member()
        )
    started = time.perf_counter()
    combined = pl.concat(frames).lazy()
    METER.mark("canonical_concat", time.perf_counter() - started)
    merged = []
    for template in templates:
        merged.append(
            package_batch._write_parts(
                package_batch._group(combined, template.dimensions, template.measure_ids),
                template,
                claim,
                staging,
                budget,
            )
        )
    return _assemble(admission, claim, members, merged, budget)


def _assemble(admission, claim, members, merged, budget) -> PreparedBatch:
    final_rows = sum(part.rows for graph in merged for part in graph.parts)
    return PreparedBatch(
        batch_id=admission.id,
        generation=claim.generation,
        token=claim.token,
        members=tuple(members),
        graphs=tuple(merged),
        counts=BatchCounts(
            source_rows=sum(m.preparation.counts.source_rows for m in members),
            eligible_rows=sum(m.preparation.counts.eligible_rows for m in members),
            excluded_rows=sum(m.preparation.counts.excluded_rows for m in members),
            aggregate_rows=final_rows,
        ),
        incoming_dates=(),
        intermediate_rows=budget.rows,
        intermediate_bytes=budget.bytes,
    )


# ---------------------------------------------------------------------------
# Parity and one-arm measurement
# ---------------------------------------------------------------------------


def _rounded(value):
    if isinstance(value, dict):
        return {key: _rounded(item) for key, item in value.items()}
    if isinstance(value, float):
        return round(value, 6)
    return value


def output_snapshot(prepared: PreparedBatch, staging: BatchStaging) -> dict[str, Any]:
    """Convert the final batch through the production record path and digest it.

    Per chart it stores the sorted list of per-row SHA-256 hashes of
    ``dims | rounded metrics`` — order-independent, value-sensitive, and bounded
    in memory (32 hex bytes per row instead of whole records).
    """
    started = time.perf_counter()
    chart_by_graph = {graph.graph_id: graph.chart_id for graph in prepared.graphs}
    per_chart: dict[str, list[str]] = {}
    rows = 0
    null_measures = 0
    zero_measures = 0
    coverage_rows = 0
    eligible_facts = 0
    dates: set[str] = set()
    control_row = None
    expected_control = json.dumps(control_key(), sort_keys=True, separators=(",", ":"))
    from mkobi.data.processing.package_batch import iter_prepared_graph_chunks

    for chunk in iter_prepared_graph_chunks(prepared, staging, 2_000):
        chart = chart_by_graph[chunk.graph_id]
        target = per_chart.setdefault(chart, [])
        for record in chunk.records:
            rows += 1
            dims = record.dims
            dates.add(str(dims.get("date")))
            dims_text = json.dumps(dims, sort_keys=True, separators=(",", ":"))
            metrics = record.metrics
            coverage = metrics.get("__mkobi_coverage")
            if coverage is not None:
                coverage_rows += 1
                eligible_facts += int(coverage.get("eligible_facts") or 0)
            for name in MEASURES:
                if metrics.get(name) is None:
                    null_measures += 1
                elif metrics.get(name) == 0:
                    zero_measures += 1
            target.append(
                hashlib.sha256(
                    f"{dims_text}|{json.dumps(_rounded(metrics), sort_keys=True, separators=(',', ':'))}".encode()
                ).hexdigest()
            )
            if chart == CONTROL_CHART and dims_text == expected_control:
                control_row = {
                    "eligible_facts": (
                        int(coverage.get("eligible_facts") or 0) if coverage else None
                    ),
                    "sales": metrics.get("SalesRtgPerSum"),
                    "tvr": metrics.get("RtgPerSum"),
                }
    conversion = time.perf_counter() - started
    digests = {}
    counts = {}
    for chart, hashes in per_chart.items():
        hashes.sort()
        counts[chart] = len(hashes)
        digests[chart] = hashlib.sha256("".join(hashes).encode()).hexdigest()
    return {
        "rows": rows,
        "per_chart_rows": counts,
        "per_chart_digest": digests,
        "corpus_digest": hashlib.sha256(
            json.dumps([digests[chart] for chart in sorted(digests)], sort_keys=True).encode()
        ).hexdigest(),
        "null_measures": null_measures,
        "zero_measures": zero_measures,
        "coverage_rows": coverage_rows,
        "eligible_facts_sum": eligible_facts,
        "distinct_dates": len(dates),
        "control_row": control_row,
        "conversion_s": round(conversion, 4),
    }


def _vm_hwm_bytes() -> int:
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) * 1024
    except OSError:
        pass
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024


def _io_bytes() -> dict[str, int]:
    try:
        values = {}
        for line in Path("/proc/self/io").read_text().splitlines():
            key, value = line.split(":")
            values[key.strip()] = int(value.strip())
        return values
    except OSError:
        return {}


def run_arm(args) -> dict[str, Any]:
    instrument()
    input_dir = Path(args.input_dir)
    identity = json.loads((input_dir / "identity.json").read_text(encoding="utf-8"))
    scratch = Path(args.scratch)
    scratch.mkdir(parents=True, exist_ok=True)
    admission, claim, staging, settings = build_admission(
        args.files, input_dir, scratch, identity
    )
    io_before = _io_bytes()
    METER.active = True
    started = time.perf_counter()
    cpu_started = time.process_time()
    if args.arm == "baseline":
        prepared = arm_baseline(admission, claim, staging, settings)
    elif args.arm == "groups":
        prepared = arm_groups(admission, claim, staging, settings, args.group_size)
    else:
        prepared = arm_batch(admission, claim, staging, settings)
    wall = time.perf_counter() - started
    cpu = time.process_time() - cpu_started
    peak = _vm_hwm_bytes()
    METER.active = False
    io_after = _io_bytes()
    if args.skip_conversion:
        snapshot = {"skipped": True, "rows": prepared.counts.aggregate_rows}
    else:
        snapshot = output_snapshot(prepared, staging)
    member_counts = [
        {
            "member": index,
            "source_rows": member.preparation.counts.source_rows,
            "eligible_rows": member.preparation.counts.eligible_rows,
            "excluded_rows": member.preparation.counts.excluded_rows,
            "expanded_bytes": member.preparation.expanded_bytes,
            "references": len(member.preparation.references),
            "blank_affected": (
                member.preparation.blank_numeric_cells.affected_rows
                if member.preparation.blank_numeric_cells
                else 0
            ),
            "blank_cells": (
                member.preparation.blank_numeric_cells.blank_cells
                if member.preparation.blank_numeric_cells
                else 0
            ),
            "blank_samples": (
                tuple(
                    (sample.record_ordinal, tuple(sample.columns))
                    for sample in member.preparation.blank_numeric_cells.samples
                )
                if member.preparation.blank_numeric_cells
                else ()
            ),
        }
        for index, member in enumerate(prepared.members)
    ]
    parquet = list(staging.root.rglob("*.parquet"))
    return {
        "arm": args.arm,
        "files": args.files,
        "facts": identity["facts"],
        "group_size": args.group_size if args.arm == "groups" else None,
        "wall_s": round(wall, 4),
        "cpu_s": round(cpu, 4),
        "peak_rss_bytes": peak,
        "io_rchar": io_after.get("rchar", 0) - io_before.get("rchar", 0),
        "io_read_bytes": io_after.get("read_bytes", 0) - io_before.get("read_bytes", 0),
        "meter": {
            label: {
                "calls": METER.calls[label],
                "wall_s": round(METER.wall[label], 4),
                "rows": METER.rows.get(label, 0),
            }
            for label in METER.wall
        },
        "structural": {
            "final_rows": prepared.counts.aggregate_rows,
            "intermediate_rows": prepared.intermediate_rows,
            "intermediate_bytes": prepared.intermediate_bytes,
            "parquet_parts": len(parquet),
            "parquet_bytes_on_disk": sum(path.stat().st_size for path in parquet),
        },
        "counts": prepared.counts.model_dump(),
        "members": member_counts,
        "output": snapshot,
        "input": identity,
        "python": sys.version.split()[0],
        "platform": sys.platform,
    }


# ---------------------------------------------------------------------------
# Parent campaign
# ---------------------------------------------------------------------------


def child(args_list: list[str]) -> dict[str, Any]:
    completed = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), *args_list],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"child failed: {args_list}\nstdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
        )
    return json.loads(completed.stdout.strip().splitlines()[-1])


def _key(run: dict[str, Any]) -> str:
    return f"{run['arm']}:{run['files']}:{run['facts']}"


def summarise(runs: list[dict[str, Any]]) -> dict[str, Any]:
    runs = [run for run in runs if not (run.get("output") or {}).get("skipped")]
    groups: dict[str, list[dict[str, Any]]] = {}
    for run in runs:
        groups.setdefault(_key(run), []).append(run)
    table = {}
    for key, samples in groups.items():
        wall = [run["wall_s"] for run in samples]
        cpu = [run["cpu_s"] for run in samples]
        rss = [run["peak_rss_bytes"] for run in samples]
        table[key] = {
            "samples": len(samples),
            "wall_s": [round(value, 3) for value in wall],
            "wall_median_s": round(statistics.median(wall), 3),
            "cpu_median_s": round(statistics.median(cpu), 3),
            "peak_rss_median_mib": round(statistics.median(rss) / 1024**2, 1),
            "peak_rss_max_mib": round(max(rss) / 1024**2, 1),
            "conversion_median_s": round(
                statistics.median([run["output"]["conversion_s"] for run in samples]), 3
            ),
            "intermediate_bytes_median": statistics.median(
                [run["structural"]["intermediate_bytes"] for run in samples]
            ),
            "parquet_parts_median": statistics.median(
                [run["structural"]["parquet_parts"] for run in samples]
            ),
            "corpus_digest": sorted({run["output"]["corpus_digest"] for run in samples}),
            "final_rows": sorted({run["output"]["rows"] for run in samples}),
            "source_rows_decoded_median": statistics.median(
                [run["meter"].get("batches", {}).get("rows", 0) for run in samples]
            ),
            "plan_executions_median": statistics.median(
                [run["meter"].get("batches", {}).get("calls", 0) for run in samples]
            ),
            "count_calls_median": statistics.median(
                [run["meter"].get("count", {}).get("calls", 0) for run in samples]
            ),
            "group_calls_median": statistics.median(
                [run["meter"].get("group", {}).get("calls", 0) for run in samples]
            ),
            "write_parts_calls_median": statistics.median(
                [run["meter"].get("write_parts", {}).get("calls", 0) for run in samples]
            ),
            "merge_calls_median": statistics.median(
                [run["meter"].get("merge_parts", {}).get("calls", 0) for run in samples]
            ),
            "blank_evidence_s_median": round(
                statistics.median(
                    [run["meter"].get("blank_evidence", {}).get("wall_s", 0) for run in samples]
                ),
                3,
            ),
            "canonical_materialize_s_median": round(
                statistics.median(
                    [run["meter"].get("canonical_materialize", {}).get("wall_s", 0) for run in samples]
                ),
                3,
            ),
        }
    return {"table": table, "parity": compare_parity(runs)}


def compare_parity(runs: list[dict[str, Any]]) -> dict[str, Any]:
    by_config: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for run in runs:
        config = f"{run['files']}-{run['facts']}"
        by_config.setdefault(config, {}).setdefault(run["arm"], []).append(run)
    result: dict[str, Any] = {}
    for config, arms in by_config.items():
        reference = arms["baseline"][0]
        checks = {}
        for arm, samples in arms.items():
            run = samples[0]
            reference_members = [
                {key: value for key, value in member.items() if key != "references"}
                for member in reference["members"]
            ]
            run_members = [
                {key: value for key, value in member.items() if key != "references"}
                for member in run["members"]
            ]
            checks[arm] = {
                "rows_equal": run["output"]["rows"] == reference["output"]["rows"],
                "per_chart_rows_equal": run["output"]["per_chart_rows"]
                == reference["output"]["per_chart_rows"],
                "per_chart_digest_equal": run["output"]["per_chart_digest"]
                == reference["output"]["per_chart_digest"],
                "null_measures_equal": run["output"]["null_measures"]
                == reference["output"]["null_measures"],
                "zero_measures_equal": run["output"]["zero_measures"]
                == reference["output"]["zero_measures"],
                "coverage_rows_equal": run["output"]["coverage_rows"]
                == reference["output"]["coverage_rows"],
                "eligible_facts_sum_equal": run["output"]["eligible_facts_sum"]
                == reference["output"]["eligible_facts_sum"],
                "distinct_dates_equal": run["output"]["distinct_dates"]
                == reference["output"]["distinct_dates"],
                "control_row_equal": run["output"]["control_row"]
                == reference["output"]["control_row"],
                "member_counts_equal": run_members == reference_members,
                "member_artifact_ownership": run["members"][0]["references"] > 0,
                "control_all_null_ok": (
                    run["output"]["control_row"] is not None
                    and run["output"]["control_row"]["sales"] is None
                ),
                "control_facts_sum_expected": (
                    run["output"]["control_row"] is not None
                    and run["output"]["control_row"]["eligible_facts"]
                    == run["input"]["control_group_facts"]
                ),
            }
        result[config] = checks
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", choices=("baseline", "groups", "batch"))
    parser.add_argument("--files", type=int, default=1)
    parser.add_argument("--group-size", type=int, default=5)
    parser.add_argument("--input-dir")
    parser.add_argument("--scratch")
    parser.add_argument("--out-json")
    parser.add_argument("--facts", type=int, default=120_000)
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--growth-reps", type=int, default=1)
    parser.add_argument("--keep-scratch", action="store_true")
    parser.add_argument(
        "--skip-conversion",
        action="store_true",
        help="skip the publication record conversion (memory/scale probes only)",
    )
    parser.add_argument(
        "--inputs-only",
        action="store_true",
        help="write the synthetic inputs for --facts and exit",
    )
    parser.add_argument(
        "--work",
        default="/tmp/185-processing-scope",
        help="container-local scratch for inputs and staging (never a bind mount)",
    )
    parser.add_argument("--out", default=".ai/tmp/185-processing-scope/raw")
    args = parser.parse_args()

    if args.arm:
        if not args.input_dir or not args.scratch:
            sys.exit("--input-dir and --scratch are required with --arm")
        payload = run_arm(args)
        text = json.dumps(payload)
        if args.out_json:
            Path(args.out_json).write_text(text, encoding="utf-8")
        print(text)
        return

    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    if args.inputs_only:
        identity = write_inputs(35, args.facts, work / "inputs" / f"35-{args.facts}")
        print(json.dumps(identity))
        return
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    campaign = [
        (1, args.facts, args.reps),
        (5, args.facts, args.reps),
        (35, args.facts, args.reps),
        (35, args.facts * 2, args.growth_reps),
    ]
    identities = {}
    for files, facts, _reps in campaign:
        input_dir = work / "inputs" / f"{files}-{facts}"
        identity = write_inputs(files, facts, input_dir)
        identities[f"{files}-{facts}"] = identity
        print(
            f"[inputs] files={files} facts={identity['facts']} "
            f"gz={identity['compressed_bytes']}",
            flush=True,
        )
    runs: list[dict[str, Any]] = []
    arms = ("baseline", "groups", "batch")
    for rep in range(1, args.reps + 1):
        for files, facts, reps in campaign:
            if rep > reps:
                continue
            order = arms[rep % len(arms):] + arms[: rep % len(arms)]
            for arm in order:
                label = f"{arm}-{files}-{facts}-r{rep}"
                scratch = work / "scratch" / label
                print(f"[run] {label}", flush=True)
                payload = child(
                    [
                        "--arm", arm,
                        "--files", str(files),
                        "--group-size", str(args.group_size),
                        "--input-dir", str(work / "inputs" / f"{files}-{facts}"),
                        "--scratch", str(scratch),
                    ]
                )
                payload["rep"] = rep
                runs.append(payload)
                if not args.keep_scratch:
                    shutil.rmtree(scratch, ignore_errors=True)
    payload = {
        "workload": {
            "facts": args.facts,
            "reps": args.reps,
            "group_size": args.group_size,
            "identities": identities,
        },
        "runs": runs,
        "summary": summarise(runs),
    }
    target = out / "latest.json"
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload["summary"], indent=2))


if __name__ == "__main__":
    main()
