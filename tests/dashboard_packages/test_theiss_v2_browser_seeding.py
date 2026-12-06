"""The in-process seeding boundary (task 082).

These tests state the two halves of the boundary that made task 082's first
attempt fail, without needing Docker:

1. **the environment binding** -- pointing the process at a staged project sets,
   and then fully restores, the settings and both Redis client caches, so an
   in-process app cannot leak a connection into the caller's own configuration;
2. **the shared sequence** -- seeding and socket verification run the *same*
   ``targets.populate`` code, differing only in the injected client, so a seeder
   cannot quietly diverge from what the socket then verifies.

The live proof that both halves meet on one project is the operator run; these
tests would fail for any change that lets the two transports diverge.
"""

from __future__ import annotations

import asyncio
import inspect
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.dashboard_packages import (
    theiss_v2_browser_seeding as seeding,
    theiss_v2_browser_targets as targets,
)

_ENVIRONMENT = seeding.staged_environment(
    host="127.0.0.1",
    port=18300,
    user="mkobi_app",
    password="synthetic",
)


def test_the_seed_environment_names_only_connection_facts() -> None:
    """The environment cannot smuggle in ENV or a reset flag."""
    assert _ENVIRONMENT == {
        "DATABASE__HOST": "127.0.0.1",
        "DATABASE__PORT": "18300",
        "DATABASE__DBNAME": "bidb",
        "DATABASE__USER": "mkobi_app",
        "DATABASE__PASSWORD": "synthetic",
    }
    assert "ENV" not in _ENVIRONMENT
    assert "RECREATE_TEST_DB" not in _ENVIRONMENT


def test_binding_a_staged_project_restores_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The caller's environment is restored exactly, set and unset alike.

    A variable left pointing at the staged project would make a later caller (or a
    later test) talk to a disposable database it does not own.
    """
    import os

    monkeypatch.setenv("DATABASE__HOST", "an-original-host")
    monkeypatch.delenv("DATABASE__USER", raising=False)

    with seeding.bound_to_staged_project(_ENVIRONMENT):
        assert os.environ["DATABASE__HOST"] == "127.0.0.1"
        assert os.environ["DATABASE__USER"] == "mkobi_app"

    assert os.environ["DATABASE__HOST"] == "an-original-host"
    assert "DATABASE__USER" not in os.environ


def test_binding_leaves_no_staged_settings_cached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The cached settings object never survives the block pointing at the stage."""
    from mkobi import config as config_module

    with seeding.bound_to_staged_project(_ENVIRONMENT):
        staged = config_module.get_config()
        assert staged.database.dbname == "bidb"
        assert staged.database.host == "127.0.0.1"

    # After the block the cache is cleared, so the next read is built from the
    # caller's own environment rather than the disposable project's.
    monkeypatch.setenv("DATABASE__HOST", "an-original-host")
    monkeypatch.setenv("DATABASE__DBNAME", "bidb_dev")
    monkeypatch.setenv("DATABASE__PASSWORD", "dev-password")
    restored = config_module.get_config()
    assert restored is not staged
    assert restored.database.dbname == "bidb_dev"


def test_binding_restores_the_environment_even_when_the_block_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed seed leaves the caller's configuration exactly as it found it."""
    import os

    monkeypatch.delenv("DATABASE__PORT", raising=False)
    with pytest.raises(RuntimeError, match="seeding failed"):
        with seeding.bound_to_staged_project(_ENVIRONMENT):
            assert os.environ["DATABASE__PORT"] == "18300"
            raise RuntimeError("seeding failed")
    assert "DATABASE__PORT" not in os.environ


def test_seeding_and_socket_verification_run_the_same_sequence() -> None:
    """Both transports call one ``targets.populate``; neither forks the sequence.

    The only difference the boundary permits is the injected client, so the frozen
    seeding helper carries no route logic of its own.
    """
    source = inspect.getsource(seeding.populate)
    assert "targets.populate(" in source
    assert "client=client" in source
    # No route path is issued by the seeding module itself.
    for path in ("/packages/", "/ingestion-batches", "/dashboards/"):
        assert path not in source
    signature = inspect.signature(targets.populate)
    assert signature.parameters["client"].default is None


def test_an_injected_client_is_used_verbatim() -> None:
    """``_transport`` yields the caller's client and never opens a socket."""

    async def _run() -> None:
        async with httpx.AsyncClient(base_url="http://seeded") as injected:
            async with targets._transport(
                "http://unreachable.invalid", 1.0, injected
            ) as used:
                assert used is injected

    asyncio.run(_run())


def test_without_an_injected_client_the_socket_client_is_used() -> None:
    """Verification gets a real client aimed at the API prefix."""

    async def _run() -> None:
        async with targets._transport("http://127.0.0.1:9/", 1.0, None) as used:
            assert (
                str(used.base_url).rstrip("/")
                == f"http://127.0.0.1:9{targets.API_PREFIX}"
            )

    asyncio.run(_run())


def test_the_handoff_carries_the_socket_proof_not_the_seeding_proof() -> None:
    """``Targets.with_shape`` replaces the seeding proof with the served one."""
    from tests.dashboard_packages import theiss_v2_package_rollback as rollback

    def _proof(rows: int) -> targets.V1ShapeProof:
        return targets.V1ShapeProof(
            chart_count=4,
            complete_rows={"G01": rows},
            generation={"fingerprint": rollback.FROZEN_V1_FINGERPRINT[0]},
            v2_shape_refusal={"status": 422},
            mirrored_refusal={"status": 422},
        )

    dashboard = targets.BoundDashboard(
        role="v1_retained",
        dashboard_id=_uuid(),
        name="v1",
        owner_verified=True,
        access_entries=1,
        origin="http://127.0.0.1:18100",
        bound_by="seeded",
        v1_shape=_proof(1),
    )
    unmanaged = targets.BoundDashboard(
        role="unmanaged",
        dashboard_id=_uuid(),
        name="u",
        owner_verified=True,
        access_entries=1,
        origin="http://127.0.0.1:18100",
        bound_by="none",
    )
    record = targets.Targets(
        owned=unmanaged,
        v1=dashboard,
        unmanaged=unmanaged,
        frozen_v1_revision="x",
        frozen_v1_source="y",
        fixture_csv_sha256="0" * 64,
        expected_centres={},
        fixture_root=Path("."),
    )
    served = record.with_shape(_proof(9))
    assert served.v1.v1_shape is not None
    assert served.v1.v1_shape.complete_rows == {"G01": 9}
    assert record.v1.v1_shape is not None
    assert record.v1.v1_shape.complete_rows == {"G01": 1}, "the original is untouched"


def _uuid() -> Any:
    from uuid import uuid4

    return uuid4()
