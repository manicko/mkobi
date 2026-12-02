"""Verify the persisted end-to-end result directly from PostgreSQL.

Runs after the client, against the same database the API and worker used, and
before the runner drops it. It records the facts the HTTP response cannot prove
on its own: how many rows are actually stored, a fingerprint of their canonical
ordering, and the terminal batch row.

Nothing is written to the database.
"""

import asyncio
import hashlib
import json
import os
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from mkobi.config import get_config
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.services.managed_dashboard_guard import package_data_state

OUT = Path(os.environ["E2E_OUT"])


def canonical(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


async def main() -> dict[str, object]:
    client = json.loads((OUT / "client.json").read_text())
    dashboard_id = client["dashboard_id"]
    batch_id = client["batch_id"]

    config = get_config()
    engine = create_async_engine(str(config.DATABASE_URL))
    maker = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with maker() as db:
            result = await db.stream(
                select(
                    AggregatedData.graph_id, AggregatedData.dims, AggregatedData.metrics
                ).where(AggregatedData.dashboard_id == dashboard_id)
            )
            digest = hashlib.sha256()
            count = 0
            by_graph: dict[str, int] = {}
            null_measure_cells = 0
            coverage_bearing = 0
            rows_for_digest: list[str] = []
            async for row in result:
                count += 1
                key = str(row.graph_id)
                by_graph[key] = by_graph.get(key, 0) + 1
                metrics = row.metrics or {}
                if "__mkobi_coverage" in metrics:
                    coverage_bearing += 1
                else:  # pragma: no cover - a managed row always carries coverage
                    null_measure_cells += 1
                rows_for_digest.append(
                    canonical(
                        {"graph_id": key, "dims": row.dims, "metrics": metrics}
                    )
                )
            rows_for_digest.sort()
            for payload in rows_for_digest:
                digest.update(payload.encode("utf-8"))
                digest.update(b"\n")

            batch = await db.get(IngestionBatch, batch_id)
            dashboard = await db.get(Dashboard, dashboard_id)
            binding = (
                None
                if dashboard is None
                else (dashboard.config or {}).get("package_binding")
            )
            chart_by_graph = {}
            if binding:
                for chart_id, graph_id in (binding.get("runtime_ids") or {}).get(
                    "graphs", {}
                ).items():
                    chart_by_graph[str(graph_id)] = chart_id
            state = None if dashboard is None else package_data_state(dashboard.config)
    finally:
        await engine.dispose()

    counted = sorted(by_graph.items())
    document = {
        "dashboard_id": dashboard_id,
        "batch_id": batch_id,
        "persisted_rows": count,
        "rows_by_graph": {key: value for key, value in counted},
        "rows_by_chart": {
            chart_by_graph.get(key, key): value for key, value in counted
        },
        "canonical_sha256": digest.hexdigest(),
        "canonical_order": "sorted(canonical_json({graph_id, dims, metrics}))",
        "rows_bearing_coverage": coverage_bearing,
        "rows_without_coverage": null_measure_cells,
        "batch": None
        if batch is None
        else {
            "status": batch.status.value,
            "generation": batch.generation,
            "attempts": batch.attempts,
            "result": batch.result,
            "error": batch.error,
        },
        "published_revision": None if state is None else state.published_revision,
    }
    document["result_counts_match_persisted"] = (
        batch is not None
        and batch.result is not None
        and batch.result.get("counts", {}).get("aggregate_rows") == count
    )
    (OUT / "verify.json").write_text(json.dumps(document, indent=2, sort_keys=True, default=str))
    print(json.dumps({k: document[k] for k in (
        "persisted_rows", "canonical_sha256", "result_counts_match_persisted",
        "published_revision", "batch")}, indent=2, default=str))
    return document


if __name__ == "__main__":
    asyncio.run(main())
