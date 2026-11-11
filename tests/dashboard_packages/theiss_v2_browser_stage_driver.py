"""Host-only operator driver: stage, populate and retain the 082 browser target.

The ``test-app`` image has no Docker CLI, so the live run cannot be driven from
the test runner; this module is the operator entry point. It shells out only to
Docker and to the public HTTP API, and it composes the three library modules:

* :mod:`tests.dashboard_packages.theiss_v2_browser_stage` -- the Compose project,
  the bundle, the routes and the handoff artifact;
* :mod:`tests.dashboard_packages.theiss_v2_browser_targets` -- the three bound
  dashboards, their publication and the V1 shape proof;
* :mod:`tests.dashboard_packages.theiss_v2_browser_lifetime` -- the bounded
  lifetime, the consumption sidecar and the re-entrant start guard.

Run it from the repository root (PowerShell 7+):

    uv run python -m tests.dashboard_packages.theiss_v2_browser_stage_driver \
        --workspace C:/py_dev/mkobi/.ai/tmp/082-live

Defaults, deliberately:

* the project is **left running** -- the target is handed to the next reader, who
  consumes it by writing the sidecar (:func:`consume`). ``--teardown`` is the
  explicit opt-in that retires it immediately.
* a second stage is refused while an expired, unconsumed project still owns
  resources, so a forgotten target is caught instead of silently duplicated.
* credentials are the stage's own synthetic inline admin; nothing is read from
  the environment that could point the run at a real stack.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import socket
import subprocess
import sys
import time
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import httpx

from tests.dashboard_packages import theiss_v2_browser_lifetime as lifetime
from tests.dashboard_packages import theiss_v2_browser_stage as stage
from tests.dashboard_packages import theiss_v2_browser_targets as targets
from tests.dashboard_packages import theiss_v2_live_fixture as fixture

logger = logging.getLogger(__name__)

REPOSITORY = Path(__file__).resolve().parents[2]
DEFAULT_WORKSPACE = REPOSITORY / ".ai" / "tmp" / "082-live"
READY_TIMEOUT_SECONDS = 300.0


# --- Docker ------------------------------------------------------------------


def _docker(arguments: Sequence[str], *, timeout: float = 1800.0) -> tuple[int, str]:
    import shutil

    executable = shutil.which("docker")
    if executable is None:
        raise stage.StageRefused("no docker CLI on PATH; the target cannot be staged")
    completed = subprocess.run(
        [executable, *arguments], check=False, capture_output=True, text=True,
        timeout=timeout,
    )
    return completed.returncode, (completed.stdout or "") + (completed.stderr or "")


def _compose(compose_path: Path, project: str, *arguments: str) -> tuple[int, str]:
    return _docker(["compose", "-p", project, "-f", compose_path.as_posix(), *arguments])


def _wait_for_health(origin: str, *, deadline: float = READY_TIMEOUT_SECONDS) -> None:
    """Wait for the staged API's own health route; a dead target never hands off."""
    ends = time.monotonic() + deadline
    last = "no attempt"
    while time.monotonic() < ends:
        try:
            response = httpx.get(f"{origin}/health", timeout=3.0)
            if response.status_code == 200:
                return
            last = f"{response.status_code}"
        except httpx.HTTPError as exc:
            last = type(exc).__name__
        time.sleep(2.0)
    raise stage.StageRefused(f"the staged API at {origin} never became healthy ({last})")


def _port_is_taken(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        return probe.connect_ex(("127.0.0.1", port)) == 0


def _free_port(preferred: int | None) -> int:
    if preferred is not None and not _port_is_taken(preferred):
        return preferred
    port: int = stage.choose_port()
    return port


# --- Staging steps -----------------------------------------------------------


def guard(workspace: Path, project: str, *, now: datetime | None = None) -> None:
    """Refuse a second stage while an expired, unconsumed project still exists."""
    previous = lifetime.read_previous(workspace)
    teardown = stage.teardown_command(project, workspace / stage.COMPOSE_FILE_NAME)
    lifetime.require_no_stale_project(
        project=project, previous=previous, listed=stage.project_networks(project),
        now=now or lifetime.utc_now(), teardown=teardown,
    )


def start(workspace: Path, *, project: str, port: int, app_image: str) -> str:
    """Render and start the project; answers ``up -d --wait`` for the worker too."""
    bundle = stage.resolve_bundle(workspace, {})
    compose_path, _document = stage.write_compose(
        workspace, project=project, port=port, bundle_dir=bundle,
        app_image=app_image, repository=REPOSITORY,
    )
    code, output = _compose(compose_path, project, "up", "-d", "--wait")
    if code != 0:
        raise stage.StageRefused(f"docker compose up failed ({code}): {output[-3000:]}")
    origin = f"http://127.0.0.1:{port}"
    _wait_for_health(origin)
    return origin


async def populate(
    origin: str, token: str, workspace: Path, *, frozen_v1: Path | None,
) -> targets.Targets:
    return await targets.populate(
        base_url=origin, token=token, workspace=workspace,
        v1_name=stage.V1_DASHBOARD_NAME, owned_name=stage.OWNED_DASHBOARD_NAME,
        unmanaged_name=stage.UNMANAGED_DASHBOARD_NAME, frozen_v1=frozen_v1,
    )


def stage_handoff(
    origin: str, token: str, workspace: Path, populated: targets.Targets, *,
    project: str, app_image: str, lifetime_minutes: int,
) -> stage.BrowserStage:
    """Check every route, record liveness, then write the retained handoff."""
    ids = {
        "owned": populated.owned.dashboard_id,
        "retained_v1": populated.v1.dashboard_id,
        "unmanaged": populated.unmanaged.dashboard_id,
    }
    bundle = populated.fixture_root.parent / stage.BUNDLE_NAME
    checked = asyncio.run(stage.require_browser_routes(
        base_url=origin, token=token, dashboard_ids=ids, bundle_dir=bundle,
    ))
    observed = asyncio.run(stage.observe_liveness(
        project=project, base_url=origin, dashboard_ids=ids,
    ))
    if not observed.live:
        raise stage.StageRefused(f"the staged project is not live: {observed.as_payload()}")
    staged: stage.BrowserStage = stage.prepare_browser_stage(
        workspace, base_url=origin, token=token, targets=populated,
        app_image=app_image, project=project,
        lifetime_minutes=lifetime_minutes, routes_checked=checked,
        liveness=observed,
        bundle_source=stage.bundle_source_identity(
            bundle, {}, repository=REPOSITORY, app_image=app_image,
            mounts=stage._candidate_mounts(REPOSITORY),
        ),
    )
    return staged


def record_failure(
    workspace: Path, *, project: str, origin: str, reason: str, lifetime_minutes: int,
) -> Path:
    """Write a failed attempt's handoff, so the running project is recorded and bounded.

    The document deliberately has the same schema and the same ``browser.lifetime``
    block a good handoff has, so ``read_previous`` can prove what expiry governs
    the project, and the start guard refuses a second stage while this one
    lingers unconsumed past that expiry.
    """
    record = lifetime.RetentionRecord.begin(
        project=project, lifetime_minutes=lifetime_minutes, started_at=lifetime.utc_now(),
    )
    path = Path(workspace) / stage.BROWSER_HANDOFF_NAME
    path.write_text(json.dumps({
        "schema": fixture.HANDOFF_SCHEMA,
        "browser": {
            "project": project,
            "origin": origin,
            "failed": True,
            "reason": reason,
            "compose_file": str(Path(workspace) / stage.COMPOSE_FILE_NAME),
            "teardown_command": stage.teardown_command(
                project, Path(workspace) / stage.COMPOSE_FILE_NAME,
            ),
            "lifetime": record.as_payload(),
        },
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    logger.error("The stage failed (%s); recorded in %s", reason, path)
    return path


def consume(workspace: Path, *, by: str, evidence: str) -> Path:
    """Mark the handed-off target consumed, which retires the start guard."""
    sidecar = lifetime.write_sidecar(
        workspace,
        lifetime.Consumption(at=lifetime.iso(lifetime.utc_now()), by=by, evidence=evidence),
    )
    logger.info("Recorded the handoff as consumed by %s at %s", by, sidecar)
    return Path(sidecar)


def teardown(workspace: Path, *, project: str) -> None:
    """Retire the project and prove its network is gone; nothing else is touched."""
    compose_path = workspace / stage.COMPOSE_FILE_NAME
    code, output = _compose(compose_path, project, "down", "-v", "--remove-orphans")
    if code != 0:
        raise stage.StageRefused(f"docker compose down failed ({code}): {output[-1500:]}")
    stage.require_absent_network(project)


# --- CLI ---------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Stage, populate and retain the 082 DV2 browser target.",
    )
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--project", default=stage.DEFAULT_PROJECT)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--app-image", default=stage.DEFAULT_APP_IMAGE)
    parser.add_argument("--lifetime-minutes", type=int,
                        default=stage.DEFAULT_LIFETIME_MINUTES)
    parser.add_argument("--frozen-v1", type=Path, default=None)
    parser.add_argument("--teardown", action="store_true",
                        help="retire the project at the end instead of retaining it")
    parser.add_argument("--consume", metavar="BY", default=None,
                        help="record the handoff as consumed by this reader and exit")
    parser.add_argument("--evidence", default="browser acceptance captures",
                        help="the evidence a --consume record names")
    parser.add_argument("--verify-only", action="store_true",
                        help="only probe the retained target and print its handoff")
    return parser


def _verify(workspace: Path) -> int:
    path = workspace / stage.BROWSER_HANDOFF_NAME
    document = json.loads(path.read_text(encoding="utf-8"))
    browser = document["browser"]
    origin = browser["bundle"]["origin"]
    for key, url in sorted(browser["routes"].items()):
        status = httpx.get(url, timeout=5.0, headers={"Accept": "text/html"}).status_code
        sys.stdout.write(f"{key}: {status} {url}\n")
    for service, state in sorted(stage.project_services(browser["project"]).items()):
        sys.stdout.write(f"service {service}: {state}\n")
    sys.stdout.write(f"health: {httpx.get(origin + '/health', timeout=5.0).status_code}\n")
    sys.stdout.write(f"lifetime: {json.dumps(browser['lifetime'], sort_keys=True)}\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(message)s")
    arguments = _parser().parse_args(list(argv) if argv is not None else None)
    workspace: Path = arguments.workspace.resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    project = stage._require_project(str(arguments.project))

    if arguments.consume:
        sys.stdout.write(f"consumed sidecar: {consume(workspace, by=arguments.consume, evidence=arguments.evidence)}\n")
        return 0
    if arguments.verify_only:
        return _verify(workspace)

    guard(workspace, project)
    port = _free_port(arguments.port)
    origin = start(workspace, project=project, port=port, app_image=arguments.app_image)
    token = asyncio.run(stage.login(
        base_url=origin, username=stage.SYNTHETIC_ADMIN_USERNAME,
        password=stage.SYNTHETIC_ADMIN_PASSWORD,
    ))
    try:
        populated = asyncio.run(populate(
            origin, token, workspace, frozen_v1=arguments.frozen_v1,
        ))
        handed = stage_handoff(
            origin, token, workspace, populated, project=project,
            app_image=arguments.app_image, lifetime_minutes=arguments.lifetime_minutes,
        )
    except Exception as exc:
        # A failed attempt is still a running project. Record it, with a lifetime
        # and the remedy, so the guard can prove it retired rather than leaving a
        # project whose fate depends on someone remembering it.
        record_failure(
            workspace, project=project, origin=origin, reason=f"{type(exc).__name__}: {exc}",
            lifetime_minutes=arguments.lifetime_minutes,
        )
        raise
    sys.stdout.write(json.dumps({
        "handoff": str(handed.handoff_path),
        "project": handed.project,
        "origin": handed.base_url,
        "owned": handed.owned_route,
        "retained_v1": handed.v1_route,
        "unmanaged": handed.unmanaged_route,
        "bundle_sha256": handed.bundle_sha256,
        "lifetime": handed.retention.as_payload(),
        "teardown": stage.teardown_command(project, handed.compose_path),
    }, indent=2) + "\n")
    if arguments.teardown:
        teardown(workspace, project=project)
        sys.stdout.write(f"torn down; networks for {project}: {stage.project_networks(project)}\n")
    return 0


if __name__ == "__main__":  # pragma: no cover - operator entry point
    raise SystemExit(main())




