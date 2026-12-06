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
from typing import Any, cast
from uuid import UUID

import httpx

from tests.dashboard_packages import (
    theiss_v2_browser_lifetime as lifetime,
    theiss_v2_browser_seeding as seeding,
    theiss_v2_browser_stage as stage,
    theiss_v2_browser_targets as targets,
    theiss_v2_live_fixture as fixture,
)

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
        [executable, *arguments],
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return completed.returncode, (completed.stdout or "") + (completed.stderr or "")


def _compose(compose_path: Path, project: str, *arguments: str) -> tuple[int, str]:
    return _docker([
        "compose",
        "-p",
        project,
        "-f",
        compose_path.as_posix(),
        *arguments,
    ])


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
    raise stage.StageRefused(
        f"the staged API at {origin} never became healthy ({last})"
    )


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
        project=project,
        previous=previous,
        listed=stage.project_networks(project),
        now=now or lifetime.utc_now(),
        teardown=teardown,
    )


def start(
    workspace: Path,
    *,
    project: str,
    port: int,
    app_image: str,
    data: stage.DataPorts,
) -> str:
    """Render and start the project; answers ``up -d --wait`` for the worker too."""
    bundle = stage.resolve_bundle(workspace, {})
    compose_path, _document = stage.write_compose(
        workspace,
        project=project,
        port=port,
        bundle_dir=bundle,
        app_image=app_image,
        port_allocator=data,
        repository=REPOSITORY,
    )
    code, output = _compose(compose_path, project, "up", "-d", "--wait")
    if code != 0:
        raise stage.StageRefused(f"docker compose up failed ({code}): {output[-3000:]}")
    origin = f"http://127.0.0.1:{port}"
    _wait_for_health(origin)
    return origin


SEED_SCRIPT = """\
import asyncio, json, sys
sys.path.insert(0, "/app")
from pathlib import Path
from typing import Any, cast
from uuid import UUID
from tests.dashboard_packages import theiss_v2_browser_seeding as seeding
from tests.dashboard_packages import theiss_v2_browser_stage as stage

environment = {
    "DATABASE__HOST": "db", "DATABASE__PORT": "5432", "DATABASE__DBNAME": "bidb",
    "DATABASE__USER": "mkobi_app", "DATABASE__PASSWORD": stage.SYNTHETIC_APP_PASSWORD,
    "REDIS__HOST": "redis", "REDIS__PORT": "6379", "REDIS__DB": "0",
    "JWT__SECRET_KEY": stage.SYNTHETIC_JWT_SECRET,
    "ADMIN_USERNAME": stage.SYNTHETIC_ADMIN_USERNAME,
    "ADMIN_PASSWORD": stage.SYNTHETIC_ADMIN_PASSWORD,
    "UPLOAD__TEMP_DIR": "/app/data/tmp_uploads",
}
result = asyncio.run(seeding.populate(
    environment=environment, workspace=Path("/tmp/seed-work"),
    v1_name=stage.V1_DASHBOARD_NAME, owned_name=stage.OWNED_DASHBOARD_NAME,
    unmanaged_name=stage.UNMANAGED_DASHBOARD_NAME, frozen_v1=None,
    admin_username=stage.SYNTHETIC_ADMIN_USERNAME,
    admin_password=stage.SYNTHETIC_ADMIN_PASSWORD,
))
print("SEEDED " + json.dumps(result.as_payload(), sort_keys=True))
"""


def seed(workspace: Path, *, project: str) -> dict[str, Any]:
    """Seed and publish the dashboards **in-process**, against the staged data.

    The in-process app imports ``mkobi.main``, whose import gate requires the
    application's whole dependency set -- including ``magic``, whose native
    library the Windows host does not carry. The seeder therefore runs inside the
    staged project's own ``app`` image, which has the dependency and the db/redis
    network, and writes to the **same** database, broker and upload volume the
    staged API and ``rq-worker`` use. The code path is identical either way: the
    seeding module is the one in this tree, mounted read-only at ``/app/tests``.
    """
    script = Path(workspace) / "seed.py"
    script.write_text(SEED_SCRIPT, encoding="utf-8")
    container = f"{project}-app-1"
    code, output = _docker(["cp", script.as_posix(), f"{container}:/tmp/seed.py"])
    if code != 0:
        raise stage.StageRefused(f"cannot place the seeder: {output[-1500:]}")
    code, output = _docker(
        [
            "exec",
            "-w",
            "/app",
            container,
            "/app/.venv/bin/python",
            "/tmp/seed.py",
        ],
        timeout=1800,
    )
    if code != 0:
        raise stage.StageRefused(f"in-process seeding failed: {output[-3000:]}")
    for line in output.splitlines():
        if line.startswith("SEEDED "):
            return cast(dict[str, Any], json.loads(line[len("SEEDED ") :]))
    raise stage.StageRefused("the seeder produced no result")


def verify_served(
    origin: str,
    seeded: dict[str, Any],
    fixture_root: Path,
) -> targets.V1ShapeProof:
    """Prove the populated shapes from the socket the browser uses.

    This is the half that makes the handoff a claim about the *served* target: the
    token and the reads come from the staged API, so a seeder that wrote to a
    different database, broker or row set fails here instead of silently.
    """
    token = asyncio.run(
        stage.login(
            base_url=origin,
            username=stage.SYNTHETIC_ADMIN_USERNAME,
            password=stage.SYNTHETIC_ADMIN_PASSWORD,
        )
    )
    ids = {
        entry["role"]: UUID(str(entry["dashboard_id"]))
        for entry in seeded["dashboards"].values()
    }
    return asyncio.run(
        targets.require_v1_shape(
            base_url=origin,
            token=token,
            v1=ids[fixture.ROLE_V1],
            owned=ids[fixture.ROLE_PRIMARY],
            manifest=seeding.fixture_expectations(fixture_root),
        )
    )


def stage_handoff(
    origin: str,
    token: str,
    workspace: Path,
    populated: targets.Targets,
    *,
    project: str,
    app_image: str,
    lifetime_minutes: int,
    data: stage.DataPorts,
    proof: targets.V1ShapeProof,
) -> stage.BrowserStage:
    """Check every route, record liveness, write the handoff, then prove it opens.

    The routes are fetched **before** the artifact is written and again from the
    artifact's own recorded URLs afterwards, so a handoff can never name a target
    that was not open at hand-off time.
    """
    ids = {
        "owned": populated.owned.dashboard_id,
        "retained_v1": populated.v1.dashboard_id,
        "unmanaged": populated.unmanaged.dashboard_id,
    }
    bundle = populated.fixture_root.parent / stage.BUNDLE_NAME
    checked = asyncio.run(
        stage.require_browser_routes(
            base_url=origin,
            token=token,
            dashboard_ids=ids,
            bundle_dir=bundle,
        )
    )
    observed = asyncio.run(
        stage.observe_liveness(
            project=project,
            base_url=origin,
            dashboard_ids=ids,
        )
    )
    if not observed.live:
        raise stage.StageRefused(
            f"the staged project is not live: {observed.as_payload()}"
        )
    staged: stage.BrowserStage = stage.prepare_browser_stage(
        workspace,
        base_url=origin,
        token=token,
        targets=populated.with_shape(proof),
        app_image=app_image,
        project=project,
        port_allocator=data,
        repository=REPOSITORY,
        lifetime_minutes=lifetime_minutes,
        routes_checked=checked,
        liveness=observed,
        bundle_source=stage.bundle_source_identity(
            bundle,
            {},
            repository=REPOSITORY,
            app_image=app_image,
            mounts=stage._candidate_mounts(REPOSITORY),
        ),
    )
    _verify_written(origin=origin, path=staged.handoff_path)
    return staged


def _verify_written(*, origin: str, path: Path) -> None:
    """Re-read every id the **written** artifact records from the live origin.

    The artifact is published only after the ids it names are answered by the
    origin, and this is the same check read back from the file a consumer will
    open: a consumer's URL and its dashboard record are proven to agree.
    """
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    problems: list[str] = []
    for entry in document["dashboards"]:
        url = f"{origin}{stage.DASHBOARD_ROUTE_PREFIX}/{entry['dashboard_id']}"
        response = httpx.get(url, timeout=20.0, headers={"Accept": "text/html"})
        if response.status_code != 200:
            problems.append(
                f"{entry['role']}={entry['dashboard_id']} ({response.status_code})"
            )
    recorded = {
        entry["role"]: entry["dashboard_id"] for entry in document["dashboards"]
    }
    for key, role in (
        ("owned", fixture.ROLE_PRIMARY),
        ("retained_v1", fixture.ROLE_V1),
        ("unmanaged", targets.UNMANAGED),
    ):
        if not document["browser"]["routes"][key].endswith(recorded[role]):
            problems.append(f"route {key} does not name {recorded[role]}")
    if problems:
        Path(path).unlink(missing_ok=True)
        raise stage.StageRefused(
            f"the written handoff {path} does not match the live origin: "
            + "; ".join(problems)
        )


def _copy_seeded_fixture(project: str, fixture_root: Path) -> None:
    """Bring the fixture the seeder wrote back out of the container.

    The manifest is the seeder's own record of the filter values it published
    under; the socket shape proof reads those values from it, so the proof uses
    the fixture's description rather than a literal copied into the driver.
    """
    fixture_root.mkdir(parents=True, exist_ok=True)
    code, output = _docker([
        "cp",
        f"{project}-app-1:/tmp/seed-work/fixture/.",
        fixture_root.as_posix(),
    ])
    if code != 0:
        raise stage.StageRefused(f"cannot read the seeded fixture: {output[-1500:]}")


def targets_from_seeded(
    seeded: dict[str, Any],
    *,
    origin: str,
    workspace: Path,
) -> targets.Targets:
    """Rebuild the target record from the seeder's own output.

    The seeder already ran the full ``targets.populate`` sequence against the
    staged data, so its payload *is* the record: the stored bindings, the
    publication revisions and the derived centres are read from there, and only
    the socket's shape proof is added by :func:`verify_served`.
    """
    origin = origin.rstrip("/")
    entries: dict[str, dict[str, Any]] = dict(seeded["dashboards"])
    record = seeded
    expected_centres = record["expected_centres"]

    def _bound(role: str) -> targets.BoundDashboard:
        entry = entries[role]
        dashboard_id = UUID(str(entry["dashboard_id"]))
        return targets.BoundDashboard(
            role=role,
            dashboard_id=dashboard_id,
            name=str(entry["name"]),
            owner_verified=bool(entry["owner_verified"]),
            access_entries=int(entry["access_entries"]),
            origin=origin,
            bound_by=str(entry["bound_by"]),
            fingerprint=entry.get("fingerprint"),
            data_contract_fingerprint=entry.get("data_contract_fingerprint"),
            version=entry.get("version"),
            definition_revision=entry.get("definition_revision"),
            required_capabilities=tuple(entry.get("required_capabilities") or ()),
            published_revision=entry.get("published_revision"),
            publication_counts=dict(entry.get("publication_counts") or {}),
        )

    return targets.Targets(
        owned=_bound(fixture.ROLE_PRIMARY),
        v1=_bound(fixture.ROLE_V1),
        unmanaged=_bound(targets.UNMANAGED),
        frozen_v1_revision=str(record["frozen_v1"]["revision"]),
        frozen_v1_source=str(record["frozen_v1"]["source"]),
        fixture_csv_sha256=str(record["fixture_csv_sha256"]),
        expected_centres={key: float(value) for key, value in expected_centres.items()},
        fixture_root=Path(workspace) / "fixture",
    )


def record_failure(
    workspace: Path,
    *,
    project: str,
    origin: str,
    reason: str,
    lifetime_minutes: int,
) -> Path:
    """Write a failed attempt's handoff, so the running project is recorded and bounded.

    The document deliberately has the same schema and the same ``browser.lifetime``
    block a good handoff has, so ``read_previous`` can prove what expiry governs
    the project, and the start guard refuses a second stage while this one
    lingers unconsumed past that expiry.
    """
    record = lifetime.RetentionRecord.begin(
        project=project,
        lifetime_minutes=lifetime_minutes,
        started_at=lifetime.utc_now(),
    )
    path: Path = Path(workspace) / stage.BROWSER_HANDOFF_NAME
    path.write_text(
        json.dumps(
            {
                "schema": fixture.HANDOFF_SCHEMA,
                "browser": {
                    "project": project,
                    "origin": origin,
                    "failed": True,
                    "reason": reason,
                    "compose_file": str(Path(workspace) / stage.COMPOSE_FILE_NAME),
                    "teardown_command": stage.teardown_command(
                        project,
                        Path(workspace) / stage.COMPOSE_FILE_NAME,
                    ),
                    "lifetime": record.as_payload(),
                },
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    logger.error("The stage failed (%s); recorded in %s", reason, path)
    return path


def consume(workspace: Path, *, by: str, evidence: str) -> Path:
    """Mark the handed-off target consumed, which retires the start guard."""
    sidecar = lifetime.write_sidecar(
        workspace,
        lifetime.Consumption(
            at=lifetime.iso(lifetime.utc_now()), by=by, evidence=evidence
        ),
    )
    logger.info("Recorded the handoff as consumed by %s at %s", by, sidecar)
    return Path(sidecar)


def teardown(workspace: Path, *, project: str) -> None:
    """Retire the project and prove its network is gone; nothing else is touched."""
    compose_path = workspace / stage.COMPOSE_FILE_NAME
    code, output = _compose(compose_path, project, "down", "-v", "--remove-orphans")
    if code != 0:
        raise stage.StageRefused(
            f"docker compose down failed ({code}): {output[-1500:]}"
        )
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
    parser.add_argument(
        "--lifetime-minutes", type=int, default=stage.DEFAULT_LIFETIME_MINUTES
    )
    parser.add_argument("--frozen-v1", type=Path, default=None)
    parser.add_argument(
        "--teardown",
        action="store_true",
        help="retire the project at the end instead of retaining it",
    )
    parser.add_argument(
        "--consume",
        metavar="BY",
        default=None,
        help="record the handoff as consumed by this reader and exit",
    )
    parser.add_argument(
        "--evidence",
        default="browser acceptance captures",
        help="the evidence a --consume record names",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="only probe the retained target and print its handoff",
    )
    return parser


def _verify(workspace: Path) -> int:
    path = workspace / stage.BROWSER_HANDOFF_NAME
    document = json.loads(path.read_text(encoding="utf-8"))
    browser = document["browser"]
    origin = browser["bundle"]["origin"]
    for key, url in sorted(browser["routes"].items()):
        if key == "api":
            continue  # the API prefix serves no document of its own
        status = httpx.get(
            url, timeout=5.0, headers={"Accept": "text/html"}
        ).status_code
        sys.stdout.write(f"{key}: {status} {url}\n")
    for service, state in sorted(stage.project_services(browser["project"]).items()):
        sys.stdout.write(f"service {service}: {state}\n")
    sys.stdout.write(
        f"health: {httpx.get(origin + '/health', timeout=5.0).status_code}\n"
    )
    sys.stdout.write(f"lifetime: {json.dumps(browser['lifetime'], sort_keys=True)}\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(message)s")
    arguments = _parser().parse_args(list(argv) if argv is not None else None)
    workspace: Path = arguments.workspace.resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    project = stage._require_project(str(arguments.project))

    if arguments.consume:
        sys.stdout.write(
            f"consumed sidecar: {consume(workspace, by=arguments.consume, evidence=arguments.evidence)}\n"
        )
        return 0
    if arguments.verify_only:
        return _verify(workspace)

    guard(workspace, project)
    port = _free_port(arguments.port)
    data = stage.DataPorts(
        db=_free_port(port + 1),
        redis=_free_port(port + 2),
    )
    origin = start(
        workspace,
        project=project,
        port=port,
        app_image=arguments.app_image,
        data=data,
    )
    try:
        seeded = seed(workspace, project=project)
        fixture_root = workspace / "fixture"
        _copy_seeded_fixture(project, fixture_root)
        populated = targets_from_seeded(seeded, origin=origin, workspace=workspace)
        proof = verify_served(origin, seeded, fixture_root)
        token = asyncio.run(
            stage.login(
                base_url=origin,
                username=stage.SYNTHETIC_ADMIN_USERNAME,
                password=stage.SYNTHETIC_ADMIN_PASSWORD,
            )
        )
        handed = stage_handoff(
            origin,
            token,
            workspace,
            populated,
            project=project,
            app_image=arguments.app_image,
            lifetime_minutes=arguments.lifetime_minutes,
            data=data,
            proof=proof,
        )
    except Exception as exc:
        # A failed attempt is still a running project. Record it, with a lifetime
        # and the remedy, so the guard can prove it retired rather than leaving a
        # project whose fate depends on someone remembering it.
        record_failure(
            workspace,
            project=project,
            origin=origin,
            reason=f"{type(exc).__name__}: {exc}",
            lifetime_minutes=arguments.lifetime_minutes,
        )
        raise
    sys.stdout.write(
        json.dumps(
            {
                "handoff": str(handed.handoff_path),
                "project": handed.project,
                "origin": handed.base_url,
                "owned": handed.owned_route,
                "retained_v1": handed.v1_route,
                "unmanaged": handed.unmanaged_route,
                "bundle_sha256": handed.bundle_sha256,
                "lifetime": handed.retention.as_payload(),
                "teardown": stage.teardown_command(project, handed.compose_path),
            },
            indent=2,
        )
        + "\n"
    )
    if arguments.teardown:
        teardown(workspace, project=project)
        sys.stdout.write(
            f"torn down; networks for {project}: {stage.project_networks(project)}\n"
        )
    return 0


if __name__ == "__main__":  # pragma: no cover - operator entry point
    raise SystemExit(main())
