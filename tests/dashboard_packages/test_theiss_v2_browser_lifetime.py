"""Retention contract tests: the lifetime, the consumption sidecar, the guard (082).

These are pure: no Docker, no HTTP, no database. Each test states a property the
retained handoff must satisfy for a reader to trust it and for the project not to
leak -- an expiry derived from the lifetime, a consumption record that can be read
back, and a start guard that refuses a second stage while an expired, unconsumed
project still owns resources.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tests.dashboard_packages import theiss_v2_browser_lifetime as lifetime

PROJECT = "mkobi-082-stage"
STARTED = datetime(2026, 11, 11, 12, 0, tzinfo=UTC)


def test_the_expiry_is_derived_from_the_recorded_lifetime() -> None:
    """``expires_at - started_at`` is exactly the recorded lifetime, in UTC."""
    record = lifetime.RetentionRecord.begin(
        project=PROJECT,
        lifetime_minutes=120,
        started_at=STARTED,
    )
    payload = record.as_payload()
    assert record.expires_at - record.started_at == timedelta(minutes=120)
    assert payload == {
        "started_at": "2026-11-11T12:00:00Z",
        "expires_at": "2026-11-11T14:00:00Z",
        "lifetime_minutes": 120,
        "clock": "UTC",
        "teardown_due": lifetime.TEARDOWN_DUE,
        "project": PROJECT,
    }
    # The block reads back into the same record, so a consumer can recompute it.
    assert lifetime.RetentionRecord.from_document(payload) == record


def test_an_inconsistent_or_naive_lifetime_is_refused() -> None:
    """A hand-typed expiry or a naive instant cannot become a recipe for a leak."""
    with pytest.raises(lifetime.LifetimeRefused):
        lifetime.RetentionRecord(
            project=PROJECT,
            started_at=STARTED,
            expires_at=STARTED + timedelta(minutes=60),
            lifetime_minutes=120,
        )
    with pytest.raises(lifetime.LifetimeRefused):
        lifetime.RetentionRecord.begin(
            project=PROJECT,
            lifetime_minutes=120,
            started_at=datetime(2026, 11, 11, 12, 0),
        )
    with pytest.raises(lifetime.LifetimeRefused):
        lifetime.RetentionRecord.begin(
            project=PROJECT,
            lifetime_minutes=0,
            started_at=STARTED,
        )


def _workspace(root: Path, record: lifetime.RetentionRecord) -> Path:
    (root / "browser-handoff.json").write_text(
        json.dumps({"browser": {"project": PROJECT, "lifetime": record.as_payload()}}),
        encoding="utf-8",
    )
    return root


def test_the_consumption_sidecar_reads_back_beside_a_stable_handoff(
    tmp_path: Path,
) -> None:
    """Writing the sidecar leaves the handoff byte-identical and records the reader."""
    record = lifetime.RetentionRecord.begin(
        project=PROJECT,
        lifetime_minutes=120,
        started_at=STARTED,
    )
    root = _workspace(tmp_path, record)
    before = (root / "browser-handoff.json").read_bytes()
    pending = lifetime.read_previous(root)
    assert pending is not None and pending.consumed.consumed is False

    sidecar = lifetime.write_sidecar(
        root,
        lifetime.Consumption(
            at="2026-11-11T12:30:00Z",
            by="codex",
            evidence="browser acceptance captures for the handed-off dashboards",
        ),
    )
    assert sidecar == root / lifetime.CONSUMED_SIDECAR_NAME
    assert (root / "browser-handoff.json").read_bytes() == before
    previous = lifetime.read_previous(root)
    assert previous is not None
    assert previous.consumed.as_payload() == {
        "at": "2026-11-11T12:30:00Z",
        "by": "codex",
        "evidence": "browser acceptance captures for the handed-off dashboards",
    }


def test_a_handoff_without_a_lifetime_is_refused_by_the_reader(tmp_path: Path) -> None:
    """A previous stage with no recorded deadline cannot be proven retired."""
    (tmp_path / "browser-handoff.json").write_text(
        json.dumps({"browser": {"project": PROJECT}}),
        encoding="utf-8",
    )
    with pytest.raises(lifetime.LifetimeRefused, match="records no browser.lifetime"):
        lifetime.read_previous(tmp_path)
    assert lifetime.read_previous(tmp_path / "absent") is None


def test_an_expired_unconsumed_project_blocks_a_second_stage(tmp_path: Path) -> None:
    """The re-entrant guard refuses to start while the previous project lingers."""
    record = lifetime.RetentionRecord.begin(
        project=PROJECT,
        lifetime_minutes=120,
        started_at=STARTED,
    )
    listing = [f"{PROJECT}_default"]
    teardown = "docker compose -p mkobi-082-stage -f x.yml down -v --remove-orphans"

    # Still inside the recorded lifetime, and not consumed: the guard allows it.
    lifetime.require_no_stale_project(
        project=PROJECT,
        previous=record,
        listed=listing,
        now=STARTED + timedelta(minutes=30),
        teardown=teardown,
    )
    # Torn down already: nothing to guard against.
    lifetime.require_no_stale_project(
        project=PROJECT,
        previous=record,
        listed=[],
        now=STARTED + timedelta(days=1),
        teardown=teardown,
    )
    # Expired and unconsumed while its network still exists: refuse, and say how.
    with pytest.raises(lifetime.LifetimeRefused) as refused:
        lifetime.require_no_stale_project(
            project=PROJECT,
            previous=record,
            listed=listing,
            now=STARTED + timedelta(minutes=121),
            teardown=teardown,
        )
    assert f"{PROJECT}_default" in str(refused.value)
    assert teardown in str(refused.value)


def test_a_consumed_project_does_not_block_but_is_still_the_same_record() -> None:
    """Consumption retires the guard; consumption never rewrites the primary record."""
    record = lifetime.RetentionRecord.begin(
        project=PROJECT,
        lifetime_minutes=120,
        started_at=STARTED,
    )
    consumed = record.with_consumption(
        lifetime.Consumption(
            at="2026-11-11T12:10:00Z", by="codex", evidence="captures"
        ),
    )
    assert consumed.as_payload() == record.as_payload()
    lifetime.require_no_stale_project(
        project=PROJECT,
        previous=consumed,
        listed=[f"{PROJECT}_default"],
        now=STARTED + timedelta(days=1),
        teardown="teardown",
    )


def test_an_unrecorded_live_project_is_always_stale() -> None:
    """A project with no lifetime at all is unbounded, so it can never be retained."""
    stale = lifetime.stale_project(
        project=PROJECT,
        previous=None,
        listed=[f"{PROJECT}_default"],
        now=STARTED,
    )
    assert stale is not None
    assert stale.remaining == (f"{PROJECT}_default",)


def test_liveness_requires_every_observation_to_be_healthy() -> None:
    """A retained target that is not answering is not a retained target."""
    healthy = lifetime.Liveness(
        origin="http://127.0.0.1:18100",
        health_status=200,
        routes={"login": 200, "dashboards": 200, "owned": 200},
        services={"app": "running", "rq-worker": "running", "db": "running"},
    )
    assert healthy.live is True
    degraded = lifetime.Liveness(
        origin="http://127.0.0.1:18100",
        health_status=200,
        routes={"login": 200, "owned": 500},
        services={"app": "running", "rq-worker": "running"},
    )
    assert degraded.live is False
    dead_worker = lifetime.Liveness(
        origin="http://127.0.0.1:18100",
        health_status=200,
        routes={"login": 200},
        services={"app": "running", "rq-worker": "exited"},
    )
    assert dead_worker.live is False
