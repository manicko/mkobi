"""Offline assertions for the disposable B06 rehearsal project (task 083).

Everything here is data in, data out: the rendered Compose document, the
start/teardown commands, the network-absence proof and the handoff document. No
database, no broker and no Docker daemon are touched, so this module runs with the
same guarantees as the 082 stage tests.

The single live concern -- that ``docker compose config`` accepts the rendered
document -- is asserted where a Docker CLI exists and skipped otherwise, because
the test image deliberately does not carry one.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.dashboard_packages import (
    theiss_v2_browser_stage as staged,
    theiss_v2_managed_batch_rehearsal as rehearsal,
    theiss_v2_managed_batch_rehearsal_stage as stage,
)

REPOSITORY = Path(__file__).resolve().parents[2]
INIT_SCRIPTS = REPOSITORY / "docker" / "init-scripts"


def _render(**overrides: Any) -> dict[str, Any]:
    arguments: dict[str, Any] = {
        "project": stage.DEFAULT_PROJECT,
        "port": 18300,
        "repository": REPOSITORY,
        "app_image": stage.DEFAULT_APP_IMAGE,
        "init_scripts": INIT_SCRIPTS,
    }
    arguments.update(overrides)
    return stage.render_compose(**arguments)


# --- The project is disposable and owns a real worker ------------------------


def test_the_project_is_task_scoped_and_carries_a_real_worker() -> None:
    """The project has its own database, broker, migrator, API and RQ worker."""
    rendered = _render()
    assert rendered["name"] == "mkobi-083-batch"
    assert rendered["name"] not in {"mkobi", "mkobi-test"}
    assert set(rendered["services"]) == {"db", "redis", "migrate", "app", "rq-worker"}

    worker = rendered["services"]["rq-worker"]
    assert worker["command"] == [
        "/app/.venv/bin/python",
        "-m",
        "mkobi.rq_worker_wrapper",
    ]
    assert worker["environment"]["REDIS__HOST"] == "redis"
    assert rendered["services"]["app"]["environment"]["REDIS__HOST"] == "redis"
    assert (
        worker["depends_on"]["migrate"]["condition"] == "service_completed_successfully"
    )


def test_only_the_api_publishes_a_port() -> None:
    """The database and the broker stay unreachable from the host."""
    rendered = _render(port=18311)
    services = rendered["services"]
    assert services["app"]["ports"] == ["127.0.0.1:18311:8000"]
    for name in ("db", "redis", "migrate", "rq-worker"):
        assert "ports" not in services[name], f"{name} must not publish a host port"


def test_the_worker_healthcheck_observes_the_registry_not_the_broker() -> None:
    """A Redis ping is green even when the worker is dead, so it is not used."""
    rendered = _render()
    healthcheck = rendered["services"]["rq-worker"]["healthcheck"]
    assert "redis-cli" not in " ".join(healthcheck["test"])
    assert stage.WORKER_MODULE in " ".join(healthcheck["test"])


def test_recovery_is_rehearsed_on_a_bounded_sweep() -> None:
    """The reconciler interval is shortened so a sweeper can be observed."""
    rendered = _render()
    assert (
        rendered["services"]["rq-worker"]["environment"][
            "STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS"
        ]
        == "10"
    )


def test_credentials_are_inline_and_compose_cannot_interpolate_them_away() -> None:
    """Every secret is a literal in the rendered document, never an env reference."""
    serialized = json.dumps(_render())
    assert "${" not in serialized, (
        "compose interpolation would leave the stack half-configured"
    )
    assert staged.SYNTHETIC_DB_PASSWORD in serialized


# --- Ownership of the project name -------------------------------------------


@pytest.mark.parametrize("project", ["mkobi", "mkobi-test", "other-083", "mkobi-083-"])
def test_a_project_the_task_does_not_own_is_refused(project: str) -> None:
    """A disposable project may never be one of the repository's long-lived stacks."""
    with pytest.raises(rehearsal.RehearsalRefused):
        _render(project=project)


# --- Commands ----------------------------------------------------------------


def test_start_and_teardown_are_reproducible_and_scoped(tmp_path: Path) -> None:
    """Teardown removes only this project's containers, volumes and network."""
    compose_path = tmp_path / stage.COMPOSE_FILE_NAME
    start = stage.start_command(stage.DEFAULT_PROJECT, compose_path)
    teardown = stage.teardown_command(stage.DEFAULT_PROJECT, compose_path)

    prefix = f"docker compose -p {stage.DEFAULT_PROJECT} -f {compose_path.as_posix()}"
    assert start == f"{prefix} up -d --wait"
    assert teardown == f"{prefix} down -v --remove-orphans"
    assert teardown.count("-p ") == 1
    for other in ("mkobi ", "mkobi-test "):
        assert f"-p {other}" not in teardown


# --- Absent-network proof ----------------------------------------------------


def test_the_project_filter_never_matches_a_repository_network() -> None:
    """``mkobi_default`` and ``mkobi-test_*`` are not this project's networks."""
    listing = "mkobi-083-batch_default\nmkobi_default\nmkobi-test_test_network\n"
    project = stage.DEFAULT_PROJECT
    names = [
        name
        for name in listing.split()
        if name == project or name.startswith(f"{project}_")
    ]
    assert names == ["mkobi-083-batch_default"]


def test_a_surviving_network_is_reported_as_incomplete_teardown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty listing passes; a surviving project network refuses."""
    project = stage.DEFAULT_PROJECT
    monkeypatch.setattr(stage, "project_networks", lambda *_a, **_k: [])
    stage.require_absent_network(project)

    monkeypatch.setattr(
        stage,
        "project_networks",
        lambda *_a, **_k: [f"{project}_default"],
    )
    with pytest.raises(rehearsal.RehearsalRefused, match="teardown is incomplete"):
        stage.require_absent_network(project)


# --- The handoff -------------------------------------------------------------


def test_the_handoff_document_is_self_describing(tmp_path: Path) -> None:
    """The artifact carries the evidence, the commands and no infrastructure secret."""
    compose_path = tmp_path / stage.COMPOSE_FILE_NAME
    document = stage.handoff_document(
        _evidence(),
        project=stage.DEFAULT_PROJECT,
        compose_path=compose_path,
        base_url="http://127.0.0.1:18300",
    )
    from uuid import UUID

    assert document["schema"] == stage.HANDOFF_SCHEMA
    assert document["project"] == "mkobi-083-batch"
    assert document["teardown_command"].endswith("down -v --remove-orphans")
    assert document["commands"]["login"].startswith("curl -sS -X POST ")
    assert "dashboard" in document["browser"]["owned_dashboard_route"]
    assert str(document["rehearsal"]["dashboard_id"]) == str(_EVIDENCE_DASHBOARD)
    assert document["rehearsal"]["clear"]["reset_epoch_after"] == 1
    serialized = json.dumps(document)
    for secret in (
        staged.SYNTHETIC_DB_PASSWORD,
        staged.SYNTHETIC_APP_PASSWORD,
        staged.SYNTHETIC_JWT_SECRET,
    ):
        assert secret not in serialized
    assert isinstance(UUID(str(_EVIDENCE_DASHBOARD)), UUID)


def _evidence() -> Any:
    """Minimal rehearsal evidence: the stage renders, it does not re-derive."""
    return rehearsal.Rehearsal(
        dashboard_id=_EVIDENCE_DASHBOARD,
        first=rehearsal.Publication(
            batch_id="b1",
            first_generation=1,
            final_generation=2,
            statuses=("queued", "completed"),
            member_statuses=("completed", "completed"),
            counts={"source_rows": 2, "eligible_rows": 2, "aggregate_rows": 4},
            published_revision=1,
        ),
        cancelled=rehearsal.CancelledOverlap(
            batch_id="b2",
            status="cancelled",
            observed_generation=3,
            observed_warning_revision=1,
            incoming_dates=rehearsal.OVERLAP_DATES,
            statuses=("awaiting_confirmation", "cancelled"),
            published_revision_before=1,
            published_revision_after=1,
        ),
        loaded=rehearsal.LoadedOverlap(
            batch_id="b3",
            status="completed",
            observed_generation=3,
            observed_warning_revision=1,
            incoming_dates=rehearsal.OVERLAP_DATES,
            statuses=("awaiting_confirmation", "queued", "completed"),
            published_revision_before=1,
            published_revision_after=2,
        ),
        cleared=rehearsal.ClearedData(
            status="empty",
            published_revision_before=2,
            reset_epoch_before=0,
            published_revision_after=3,
            reset_epoch_after=1,
            stale_request_status=409,
            stale_request_code="DASHBOARD_PACKAGE_GENERATION_CONFLICT",
        ),
        query_after_clear=rehearsal.QueryObservation(
            status=200,
            published_revision=3,
            reset_epoch=1,
            definition_revision=1,
            fingerprint="fingerprint",
        ),
        fingerprint="fingerprint",
        chart_ids=("chart-1",),
        audience="adults",
    )


_EVIDENCE_DASHBOARD = __import__("uuid").UUID("00000000-0000-4000-8000-000000000083")


# --- Where a Docker CLI exists ---------------------------------------------


def test_docker_compose_config_accepts_the_rendered_project(tmp_path: Path) -> None:
    """``docker compose -p <project> config`` resolves the rendered document."""
    executable = shutil.which("docker")
    if executable is None:  # pragma: no cover - the test image has no docker CLI
        pytest.skip("the docker CLI is unavailable; the live run is operator-driven")
    docker = str(executable)
    compose_path = tmp_path / stage.COMPOSE_FILE_NAME
    compose_path.write_text(json.dumps(_render(port=18321)), encoding="utf-8")
    completed = subprocess.run(
        [
            docker,
            "compose",
            "-p",
            stage.DEFAULT_PROJECT,
            "-f",
            str(compose_path),
            "config",
            "--format",
            "json",
        ],
        check=False,
        capture_output=True,
        timeout=120,
    )
    if completed.returncode != 0:
        pytest.fail(f"docker compose config failed: {completed.stderr.decode()[:800]}")
    resolved = json.loads(completed.stdout)
    assert resolved["name"] == stage.DEFAULT_PROJECT
    assert set(resolved["services"]) == {"db", "redis", "migrate", "app", "rq-worker"}
