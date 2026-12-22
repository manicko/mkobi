"""Deterministic tests for the first-stage scenario harness.

Everything is driven through injected seams: a fake process runner for Docker
Compose/Postgres/Redis, a fake in-process HTTP client for the Managed routes, a
fake filesystem probe and a fake clock. No real Docker stack, database or hosted
Actions run is touched here.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
import yaml

from tests.dashboard_packages import (
    qualification_first_stage_fixture as qf,
    qualification_first_stage_scenario as scenario,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_MANIFEST_REL = (
    "tests/dashboard_packages/fixtures/qualification-first-stage.manifest.yml"
)
_REFERENCE_REL = (
    "tests/dashboard_packages/fixtures/qualification-first-stage.reference.json"
)
_GIB = 1024**3
_MIB = 1024**2
_RESERVE = 6 * _GIB
_SCRATCH_BUDGET = 3 * _GIB
_REVISION = "a" * 40
_USERNAME = "qualification-admin-test@example.org"
_PASSWORD = "synthetic-admin-password-123"
_SECRET_VALUES = (
    "synthetic-db-password-456",
    "synthetic-app-password-789",
    "synthetic-jwt-secret-012",
    _PASSWORD,
)
_SECRETS = {
    "DATABASE__PASSWORD": "synthetic-db-password-456",
    "MKOBI_APP_PASSWORD": "synthetic-app-password-789",
    "JWT__SECRET_KEY": "synthetic-jwt-secret-012",
    "ADMIN_USERNAME": _USERNAME,
    "ADMIN_PASSWORD": _PASSWORD,
    "CORS_ORIGINS": '["https://qualification.example.org"]',
    "IMAGE_TAG": "qualification-testrun",
}
_IMAGE_PINS = {
    "db": scenario.PRODUCTION_DB_IMAGE,
    "redis": scenario.PRODUCTION_REDIS_IMAGE,
    "app": "mkobi/app:qualification-testrun",
    "rq-worker": "mkobi/rq-worker:qualification-testrun",
}


@dataclass
class Usage:
    total: int
    used: int
    free: int


class FakeDisk:
    def __init__(self, *, free: int = 10 * _GIB, total: int = 32 * _GIB) -> None:
        self.free = free
        self.total = total
        self.calls: list[Path] = []

    def __call__(self, path: Path) -> Usage:
        self.calls.append(Path(path))
        return Usage(self.total, self.total - self.free, self.free)


class FakeClock:
    def __init__(self) -> None:
        self.value = 0.0

    def monotonic(self) -> float:
        self.value += 0.001
        return self.value

    def perf_counter(self) -> float:
        self.value += 0.001
        return self.value


class FakeHost:
    """Stateful fake for docker/compose/psql/redis probes."""

    def __init__(
        self,
        *,
        stored_plan: list[int],
        leftover: bool = False,
        bad_image_service: str | None = None,
        bad_limit_service: str | None = None,
        fail_stats: bool = False,
        fail_queue: bool = False,
        fail_pg_counters: bool = False,
        fail_build: bool = False,
        fail_down: bool = False,
        fail_up_app: bool = False,
        up_app_ps_output: str | None = None,
        up_app_logs: dict[str, str] | None = None,
        stats_sequence: list[tuple[float, float]] | None = None,
    ) -> None:
        self.stored_plan = list(stored_plan)
        self.stored_index = 0
        self.leftover = leftover
        self.bad_image_service = bad_image_service
        self.bad_limit_service = bad_limit_service
        self.fail_stats = fail_stats
        self.fail_queue = fail_queue
        self.fail_pg_counters = fail_pg_counters
        self.fail_build = fail_build
        self.fail_down = fail_down
        self.fail_up_app = fail_up_app
        self.up_app_ps_output = up_app_ps_output
        self.up_app_logs = dict(up_app_logs or {})
        self.stats_sequence = list(stats_sequence or [(0.5, 64.5)])
        self.stats_call_count = 0
        self.calls: list[list[str]] = []
        self.timeouts: list[float | None] = []
        self.pg_counter = 0
        self.queue_depth = 0

    def __call__(
        self,
        argv: Any,
        cwd: Path | None,
        env: Any,
        timeout: float | None,
    ) -> tuple[int, str, str]:
        del cwd, env
        args = [str(item) for item in argv]
        self.calls.append(args)
        self.timeouts.append(timeout)
        if args[:2] == ["docker", "info"]:
            return 0, "/var/lib/docker\n", ""
        if args[:2] == ["docker", "stats"]:
            if self.fail_stats:
                self.stats_call_count += 1
                return 1, "", "stats unavailable"
            index = self.stats_call_count
            self.stats_call_count += 1
            cpu, memory_mib = self.stats_sequence[
                min(index, len(self.stats_sequence) - 1)
            ]
            identifiers = [
                item for item in args[5:] if item and not item.startswith("{{")
            ]
            lines = [
                f"{identifier[:12]}|{cpu:.2f}%|{memory_mib:.1f}MiB / 1GiB"
                for identifier in identifiers
            ]
            return 0, "\n".join(lines) + "\n", ""
        if args[:2] == ["docker", "inspect"]:
            return self._inspect(args[-1])
        if args[:2] == ["docker", "ps"] or args[:3] in (
            ["docker", "volume", "ls"],
            ["docker", "network", "ls"],
        ):
            if self.leftover and any(
                "label=com.docker.compose.project" in item for item in args
            ):
                return 0, "leftover-resource\n", ""
            return 0, "", ""
        if args[:2] == ["docker", "compose"]:
            return self._compose(args)
        return 0, "", ""

    def _inspect(self, identifier: str) -> tuple[int, str, str]:
        service = identifier.removesuffix("-id")
        limits = scenario.PRODUCTION_LIMITS[service]
        nano_cpus = int(float(limits["cpus"]) * 1_000_000_000)
        memory = int(limits["memory_bytes"])
        if self.bad_limit_service == service:
            memory += 1
        image = _IMAGE_PINS[service]
        if self.bad_image_service == service:
            image = "wrong/image:latest"
        payload = {
            "image": image,
            "nano_cpus": nano_cpus,
            "memory": memory,
            "cpu_quota": 0,
            "cpu_period": 0,
            "status": "running",
            "health": "healthy",
        }
        return 0, json.dumps(payload), ""

    def _compose(self, args: list[str]) -> tuple[int, str, str]:
        if "config" in args:
            return 0, "", ""
        if "build" in args:
            return (1, "", "build failed") if self.fail_build else (0, "", "")
        if "logs" in args:
            service = args[-1]
            return 0, self.up_app_logs.get(service, ""), ""
        if "ps" in args and "--format" in args:
            if self.up_app_ps_output is None:
                return (
                    0,
                    json.dumps([
                        {
                            "Service": "app",
                            "State": "exited",
                            "ExitCode": 1,
                        },
                        {
                            "Service": "rq-worker",
                            "State": "running",
                            "Health": "starting",
                            "ExitCode": 0,
                        },
                    ]),
                    "",
                )
            return 0, self.up_app_ps_output, ""
        if "up" in args and self.fail_up_app and "app" in args and "rq-worker" in args:
            return 1, "", "service app failed to become healthy"
        if "pull" in args or "up" in args or "run" in args:
            return 0, "", ""
        if "ps" in args and "-q" in args:
            return 0, f"{args[-1]}-id\n", ""
        if "port" in args:
            return 0, "127.0.0.1:32768\n", ""
        if "down" in args:
            return (1, "", "down failed") if self.fail_down else (0, "", "")
        if "exec" in args:
            if "psql" in args:
                return self._psql(args[-1])
            if "redis" in args:
                if self.fail_queue:
                    return 1, "", "redis unavailable"
                return 0, f"{self.queue_depth}\n", ""
        return 0, "", ""

    def _psql(self, sql: str) -> tuple[int, str, str]:
        if "server_version_num" in sql:
            return 0, "180002|100|3\n", ""
        if "pg_stat_database" in sql:
            if self.fail_pg_counters:
                return 1, "", "counters unavailable"
            self.pg_counter += 10
            base = self.pg_counter
            return 0, f"{base}|{base * 2}|{base}|{base * 3}|{base}|1|0|0\n", ""
        if "pg_database_size" in sql:
            return 0, "123456\n", ""
        if "FROM aggregated_data" in sql:
            if self.stored_index < len(self.stored_plan):
                count = self.stored_plan[self.stored_index]
                self.stored_index += 1
            else:
                count = self.stored_plan[-1]
            lines = [f"graph-{index}|{count}" for index in range(8)]
            return 0, "\n".join(lines) + "\n", ""
        return 0, "0\n", ""


class FakeResponse:
    def __init__(self, status_code: int, body: Any = None) -> None:
        self.status_code = status_code
        self._body = body
        if body is None:
            encoded = b""
        else:
            encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.content = encoded
        self.text = encoded.decode("utf-8")

    def json(self) -> Any:
        if self._body is None:
            raise ValueError("response has no JSON body")
        return copy.deepcopy(self._body)


class FakeHttpClient:
    """In-process fake for the live Managed routes and authenticated health."""

    def __init__(
        self,
        *,
        plan: list[dict[str, Any]],
        corrupt_query_number: int | None = None,
    ) -> None:
        self.plan = list(plan)
        self.dashboard_id = uuid4()
        self.current_state = qf.OracleState.FRESH_1X
        self.current_revision = 1
        self.batch_index = -1
        self.batches: dict[str, dict[str, Any]] = {}
        self.query_count = 0
        self.corrupt_query_number = corrupt_query_number
        self.requests: list[tuple[str, str]] = []
        self.uploaded_payloads: list[tuple[str, bytes]] = []
        self.created_batch_filenames: list[list[str]] = []
        self.closed = False

    async def aclose(self) -> None:
        self.closed = True

    async def get(self, path: str, **kwargs: Any) -> FakeResponse:
        del kwargs
        self.requests.append(("GET", str(path)))
        if str(path).endswith("/health"):
            return FakeResponse(200, {"status": "healthy", "database": "connected"})
        if str(path).endswith("/capabilities"):
            return FakeResponse(200, dict(scenario.EXPECTED_CAPABILITIES))
        if "/ingestion-batches/" in str(path):
            return self._batch_status(str(path).rsplit("/", 1)[-1])
        return FakeResponse(404, {"code": "NOT_FOUND"})

    async def post(self, path: str, **kwargs: Any) -> FakeResponse:
        self.requests.append(("POST", str(path)))
        body = kwargs.get("json")
        if str(path).endswith("/auth/login"):
            if (
                isinstance(body, dict)
                and body.get("email") == _USERNAME
                and body.get("password") == _PASSWORD
            ):
                return FakeResponse(200, {"access_token": "fake-token"})
            return FakeResponse(401, {"code": "INVALID_CREDENTIALS"})
        if str(path).endswith("/preview"):
            return FakeResponse(200, {"requires_acknowledgement": False})
        if str(path).endswith("/apply"):
            return FakeResponse(
                200,
                {
                    "dashboard_id": str(self.dashboard_id),
                    "changed": True,
                    "preview": {},
                    "binding": {},
                    "data_state": {},
                },
            )
        if str(path).endswith("/ingestion-batches"):
            return self._create_batch(body)
        if str(path).endswith("/finalize"):
            batch_id = str(path).split("/")[-3]
            return FakeResponse(
                202,
                {
                    "id": batch_id,
                    "dashboard_id": str(self.dashboard_id),
                    "generation": 2,
                    "status": "queued",
                    "progress": 0,
                },
            )
        if str(path).endswith("/package-query"):
            return self._query(body)
        return FakeResponse(404, {"code": "NOT_FOUND"})

    async def put(self, path: str, **kwargs: Any) -> FakeResponse:
        self.requests.append(("PUT", str(path)))
        files = kwargs.get("files")
        if isinstance(files, dict) and "file" in files:
            filename, payload, _media = files["file"]
            self.uploaded_payloads.append((str(filename), bytes(payload)))
        return FakeResponse(200, {"id": "member", "status": "uploaded"})

    def _create_batch(self, body: Any) -> FakeResponse:
        members_in = body.get("members") if isinstance(body, dict) else None
        filenames = [
            str(item.get("filename"))
            for item in members_in or []
            if isinstance(item, dict)
        ]
        self.created_batch_filenames.append(filenames)
        self.batch_index += 1
        batch_id = f"00000000-0000-4000-8000-{self.batch_index + 1:012d}"
        plan = self.plan[self.batch_index]
        self.batches[batch_id] = {
            "plan": plan,
            "filenames": filenames,
            "polls": 0,
        }
        members = [
            {
                "id": f"member-{index}",
                "ordinal": index,
                "filename": filename,
                "extension": "csv",
                "status": "declared",
            }
            for index, filename in enumerate(filenames)
        ]
        return FakeResponse(
            201,
            {
                "id": batch_id,
                "dashboard_id": str(self.dashboard_id),
                "generation": 1,
                "status": "admitting",
                "members": members,
                "uploaded_members": 0,
                "prepared_members": 0,
                "progress": 0,
                "warning_revision": None,
                "incoming_dates": [],
                "overlap": None,
                "cleanup_status": "not_required",
                "cleanup_error": None,
                "error": None,
                "result": None,
                "delivery_uncertain": False,
                "server_time": "2026-12-20T00:00:00Z",
            },
        )

    def _batch_status(self, batch_id: str) -> FakeResponse:
        batch = self.batches.get(batch_id)
        if batch is None:
            return FakeResponse(404, {"code": "NOT_FOUND"})
        batch["polls"] += 1
        plan = batch["plan"]
        members = [
            {
                "id": f"member-{index}",
                "ordinal": index,
                "filename": filename,
                "extension": "csv",
                "status": "completed",
                "counts": None,
                "error": None,
                "blank_numeric_cells": None,
                "preparing_started_at": None,
                "prepared_at": None,
                "compressed_bytes": None,
            }
            for index, filename in enumerate(batch["filenames"])
        ]
        if batch["polls"] <= int(plan.get("pending_polls", 0)):
            return FakeResponse(
                200,
                {
                    "id": batch_id,
                    "dashboard_id": str(self.dashboard_id),
                    "generation": 1,
                    "status": "queued",
                    "members": members,
                    "uploaded_members": 2,
                    "prepared_members": 0,
                    "progress": 0,
                    "warning_revision": None,
                    "incoming_dates": [],
                    "overlap": None,
                    "cleanup_status": "not_required",
                    "cleanup_error": None,
                    "error": None,
                    "result": None,
                    "delivery_uncertain": False,
                    "server_time": "2026-12-20T00:00:01Z",
                },
            )
        self.current_state = plan["state"]
        self.current_revision = int(plan["revision"])
        overlap = {
            "level": "none",
            "incoming_dates": [],
            "overlapping_dates": [],
            "aggregate_rows": {
                "incoming": 0,
                "matching": 0,
                "new": 0,
                "identical": 0,
                "per_graph": [],
            },
            "excluded_chart_ids": [],
            "confirmation_required": False,
            "digest": "digest",
        }
        return FakeResponse(
            200,
            {
                "id": batch_id,
                "dashboard_id": str(self.dashboard_id),
                "generation": 2,
                "status": "completed",
                "members": members,
                "uploaded_members": 2,
                "prepared_members": 2,
                "progress": 100,
                "warning_revision": None,
                "incoming_dates": [],
                "overlap": overlap,
                "cleanup_status": "not_required",
                "cleanup_error": None,
                "error": None,
                "result": {
                    "counts": qf.expected_batch_counts(plan["variant"]),
                    "published_revision": int(plan["revision"]),
                    "incoming_dates": [],
                },
                "delivery_uncertain": False,
                "server_time": "2026-12-20T00:00:02Z",
                "stages": [
                    {
                        "stage": "queued",
                        "started_at": "2026-12-20T00:00:00Z",
                        "ended_at": "2026-12-20T00:00:01Z",
                    },
                    {
                        "stage": "preparing",
                        "started_at": "2026-12-20T00:00:01Z",
                        "ended_at": "2026-12-20T00:00:02Z",
                    },
                ],
            },
        )

    def _query(self, body: Any) -> FakeResponse:
        self.query_count += 1
        payload = body if isinstance(body, dict) else {}
        if payload.get("chart_ids") == []:
            response = qf.expected_options_response(
                self.current_state,
                dashboard_id=self.dashboard_id,
                published_revision=self.current_revision,
            )
        else:
            response = qf.expected_full_dashboard_response(
                self.current_state,
                dashboard_id=self.dashboard_id,
                published_revision=self.current_revision,
            )
        response["context"]["reference_date"] = "2026-12-20"
        if (
            self.corrupt_query_number is not None
            and self.query_count == self.corrupt_query_number
        ):
            response["generation"]["published_revision"] = 999
        return FakeResponse(200, response)


class FakeProcStat:
    def __init__(self, values: list[tuple[int, int, int]] | None = None) -> None:
        self.values = list(values or [])
        self.index = 0

    def __call__(self) -> tuple[int, int, int] | None:
        if not self.values:
            return None
        value = self.values[min(self.index, len(self.values) - 1)]
        self.index += 1
        return value


def _default_plan(cell: str) -> list[dict[str, Any]]:
    if cell == "read_3x":
        return [
            {
                "variant": qf.FixtureVariant.TRIPLE,
                "revision": 1,
                "state": qf.OracleState.READ_3X,
            }
        ]
    if cell in ("append", "concurrent_load"):
        return [
            {
                "variant": qf.FixtureVariant.BASE,
                "revision": 1,
                "state": qf.OracleState.FRESH_1X,
            },
            {
                "variant": qf.FixtureVariant.APPEND,
                "revision": 2,
                "state": qf.OracleState.POST_APPEND,
            },
        ]
    return [
        {
            "variant": qf.FixtureVariant.BASE,
            "revision": 1,
            "state": qf.OracleState.FRESH_1X,
        }
    ]


def _default_stored_plan(cell: str) -> list[int]:
    if cell == "read_3x":
        return [8640]
    if cell in ("append", "concurrent_load"):
        return [2880, 4320]
    return [2880]


def build_scene(
    tmp_path: Path,
    cell: str,
    *,
    plan: list[dict[str, Any]] | None = None,
    stored_plan: list[int] | None = None,
    corrupt_query_number: int | None = None,
    disk_free: int = 10 * _GIB,
    proc_stat: FakeProcStat | None = None,
    **host_kwargs: Any,
) -> SimpleNamespace:
    origin = tmp_path / "origin"
    for relative in (_MANIFEST_REL, _REFERENCE_REL):
        target = origin / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_REPO_ROOT / relative, target)
    docker_dir = origin / "docker"
    docker_dir.mkdir(parents=True, exist_ok=True)
    for name in ("docker-compose.yml", "docker-compose.qualification.yml"):
        (docker_dir / name).write_text("services: {}\n", encoding="utf-8")

    run_root = tmp_path / "run"
    staging = run_root / "staging"
    cell_dir = run_root / cell
    staging.mkdir(parents=True)
    cell_dir.mkdir(parents=True)
    secret_dir = tmp_path / "secrets"
    secret_dir.mkdir()
    env_file = run_root / "qualification.env"
    env_file.write_text(
        "\n".join([
            "QUALIFICATION_RUN_KEY=testrun",
            f"QUALIFICATION_REVISION_SHA={_REVISION}",
            "QUALIFICATION_SECRET_DIR=qualification-testrun",
            *(f"{key}={value}" for key, value in _SECRETS.items()),
        ])
        + "\n",
        encoding="utf-8",
    )
    manifest_bytes = (origin / _MANIFEST_REL).read_bytes()
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    context_path = cell_dir / "context.json"
    output_path = cell_dir / "result.json"
    context = {
        "schema_version": "mkobi.qualification-cell-context/v1",
        "run_key": "testrun",
        "revision_sha": _REVISION,
        "workflow_sha": None,
        "origin_revision": _REVISION,
        "cell": cell,
        "cell_kind": scenario.CELL_KINDS[cell],
        "manifest_path": _MANIFEST_REL,
        "manifest_sha256": manifest_sha,
        "budget_seconds": 5400,
        "disk_allowance": {
            "reserve_bytes": _RESERVE,
            "min_scratch_bytes": 1 * _GIB,
            "max_scratch_bytes": _SCRATCH_BUDGET,
            "measured_free_floor_bytes": 20 * _GIB,
            "scratch_budget_bytes": _SCRATCH_BUDGET,
        },
        "resources": {
            "project": "mkobi-qual-testrun",
            "database_name": "qual_testrun",
            "queue_name": "qual_testrun",
            "secret_dir": "docker/secrets/qualification-testrun",
            "staging_dir": "<scratch>",
        },
        "production_parity": {},
        "approved_cells": list(scenario.CELL_KINDS),
        "capacity_claim": "none",
    }
    context_path.write_text(json.dumps(context), encoding="utf-8")
    env = {
        "MKOBI_QUALIFICATION_RUN_KEY": "testrun",
        "MKOBI_QUALIFICATION_REVISION_SHA": _REVISION,
        "MKOBI_QUALIFICATION_CELL": cell,
        "MKOBI_QUALIFICATION_PROJECT": "mkobi-qual-testrun",
        "MKOBI_QUALIFICATION_DATABASE": "qual_testrun",
        "MKOBI_QUALIFICATION_QUEUE": "qual_testrun",
        "MKOBI_QUALIFICATION_MANIFEST_PATH": _MANIFEST_REL,
        "MKOBI_QUALIFICATION_MANIFEST_SHA256": manifest_sha,
        "MKOBI_QUALIFICATION_DISK_RESERVE_BYTES": str(_RESERVE),
        "MKOBI_QUALIFICATION_SCRATCH_BUDGET_BYTES": str(_SCRATCH_BUDGET),
        "MKOBI_QUALIFICATION_DISK_FREE_FLOOR_BYTES": str(20 * _GIB),
        "MKOBI_QUALIFICATION_ORIGIN": str(origin),
        "MKOBI_QUALIFICATION_STAGING_DIR": str(staging),
        "MKOBI_QUALIFICATION_ENV_FILE": str(env_file),
        "MKOBI_QUALIFICATION_SECRET_DIR": str(secret_dir),
        "MKOBI_QUALIFICATION_OUTPUT": str(output_path),
        "MKOBI_QUALIFICATION_CONTEXT": str(context_path),
        "MKOBI_QUALIFICATION_REPO_ROOT": str(tmp_path / "repo"),
    }
    (tmp_path / "repo").mkdir()
    http = FakeHttpClient(
        plan=plan if plan is not None else _default_plan(cell),
        corrupt_query_number=corrupt_query_number,
    )
    host = FakeHost(
        stored_plan=stored_plan
        if stored_plan is not None
        else _default_stored_plan(cell),
        **host_kwargs,
    )
    disk = FakeDisk(free=disk_free)
    clock = FakeClock()

    async def no_sleep(_seconds: float) -> None:
        return None

    async def immediate_background(func: Any, /, *args: Any, **kwargs: Any) -> Any:
        return func(*args, **kwargs)

    deps = scenario.ScenarioDeps(
        process_runner=host,
        disk_usage=disk,
        http_client_factory=lambda _base_url: http,
        monotonic=clock.monotonic,
        perf_counter=clock.perf_counter,
        sleep=lambda _seconds: None,
        proc_stat_reader=proc_stat or FakeProcStat(),
        async_sleep=no_sleep,
        background_call=immediate_background,
        env=env,
    )
    return SimpleNamespace(
        tmp_path=tmp_path,
        origin=origin,
        env=env,
        deps=deps,
        host=host,
        http=http,
        disk=disk,
        output_path=output_path,
        context_path=context_path,
        manifest_path=origin / _MANIFEST_REL,
        reference_path=origin / _REFERENCE_REL,
        staging=staging,
        cell_dir=cell_dir,
        env_file=env_file,
        context=context,
    )


@pytest.fixture
def fast_read_protocol(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(qf, "READ_WARMUPS", 1)
    monkeypatch.setattr(qf, "READ_MEASURED_SAMPLES", 3)
    monkeypatch.setattr(qf, "CONCURRENCY_MAX_REQUESTS_PER_CLIENT", 3)


# --- Static compose/override contract ---------------------------------------


def test_scratch_override_is_port_only_and_argv_uses_production_files(
    tmp_path: Path,
) -> None:
    rendered = yaml.safe_load(scenario.render_scratch_override())
    assert rendered == {"services": {"app": {"ports": ["127.0.0.1::8000"]}}}
    assert "nginx" not in rendered["services"]
    assert "queue-metrics" not in rendered["services"]
    argv = scenario.build_compose_argv(
        project="mkobi-qual-testrun",
        env_file=tmp_path / "qualification.env",
        origin=tmp_path / "origin",
        project_directory=tmp_path / "repo" / "docker",
        scratch_override=tmp_path / "override.yml",
        extra=["up", "-d", "db", "redis", "migrate", "app", "rq-worker"],
    )
    assert argv[:3] == ["docker", "compose", "-p"]
    assert "mkobi-qual-testrun" in argv
    assert "--env-file" in argv
    assert "--project-directory" in argv
    assert argv[argv.index("--project-directory") + 1] == str(
        tmp_path / "repo" / "docker"
    )
    files = [argv[index + 1] for index, token in enumerate(argv) if token == "-f"]
    assert [Path(item).name for item in files] == [
        "docker-compose.yml",
        "docker-compose.qualification.yml",
        "override.yml",
    ]
    assert "rq-worker" in argv and "nginx" not in argv
    assert scenario._parse_port_output("127.0.0.1:32768\n") == "32768"
    with pytest.raises(scenario.ScenarioFailure):
        scenario._parse_port_output("0.0.0.0:32768\n")


# --- Structural blocked paths -----------------------------------------------


@pytest.mark.asyncio
async def test_missing_context_writes_blocked_result_with_exit_zero(
    tmp_path: Path,
) -> None:
    scene = build_scene(tmp_path, "fresh")
    scene.env.pop("MKOBI_QUALIFICATION_CONTEXT")
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0
    assert result is not None
    assert result["status"] == "blocked"
    assert result["blockers"][0]["code"] == "context_missing"
    assert result["blockers"][0]["owner"] == "510"
    assert result["metrics"]["capacity_claim"] == "none"
    assert qf.validate_cell_result(result) is None
    assert json.loads(scene.output_path.read_text(encoding="utf-8")) == result


@pytest.mark.asyncio
async def test_manifest_digest_mismatch_and_reference_recipe_mismatch_block(
    tmp_path: Path,
) -> None:
    scene = build_scene(tmp_path, "fresh")
    scene.manifest_path.write_text(
        scene.manifest_path.read_text(encoding="utf-8") + "\n# drift\n",
        encoding="utf-8",
    )
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["status"] == "blocked"
    assert result["blockers"][0]["code"] == "manifest_digest_mismatch"

    scene2 = build_scene(tmp_path / "second", "fresh")
    reference = json.loads(scene2.reference_path.read_text(encoding="utf-8"))
    reference["recipe"]["sha256"] = "0" * 64
    scene2.reference_path.write_text(json.dumps(reference), encoding="utf-8")
    exit_code2, result2 = await scenario.run_cell_async(
        "fresh", env=scene2.env, deps=scene2.deps
    )
    assert exit_code2 == 0 and result2 is not None
    assert result2["status"] == "blocked"
    assert result2["blockers"][0]["code"] == "recipe_digest_mismatch"


@pytest.mark.asyncio
async def test_missing_output_path_exits_nonzero_without_result(
    tmp_path: Path,
) -> None:
    scene = build_scene(tmp_path, "fresh")
    scene.env.pop("MKOBI_QUALIFICATION_OUTPUT")
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code != 0
    assert result is None
    assert not scene.output_path.exists()
    assert await scenario.run_cell_async(
        "not-a-cell", env=scene.env, deps=scene.deps
    ) == (
        2,
        None,
    )


# --- Happy paths through the injected seams ---------------------------------


@pytest.mark.asyncio
async def test_baseline_1x_happy_path_sanitized_and_no_secret_leak(
    tmp_path: Path, fast_read_protocol: None
) -> None:
    scene = build_scene(tmp_path, "baseline_1x")
    exit_code, result = await scenario.run_cell_async(
        "baseline_1x", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0
    assert result is not None
    assert result["schema_version"] == "mkobi.qualification-cell/v1"
    assert result["status"] == "passed"
    assert set(result) <= set(qf.ALLOWED_CELL_RESULT_KEYS)
    assert result["metrics"]["capacity_claim"] == "none"
    assert result["metrics"]["batch"]["published_revision"] == 1
    assert result["metrics"]["batch"]["counts"] == qf.expected_batch_counts(
        qf.FixtureVariant.BASE
    )
    assert result["metrics"]["batch"]["overlap_level"] == "none"
    assert result["metrics"]["fixture"]["variant"] == "1x"
    assert result["metrics"]["fixture"]["stored_rows_per_graph"] == 2880
    assert result["metrics"]["fixture"]["stored_rows_total"] == 23040
    assert result["metrics"]["query"]["full_dashboard"]["charts_complete"] == 11
    assert result["metrics"]["query"]["full_dashboard"]["total_returned_rows"] > 0
    assert result["metrics"]["query"]["options_only"]["options_pages"] == 7
    assert result["metrics"]["sql"]["statement_counts"] == {
        "unavailable": "live HTTP path exposes no per-statement counter"
    }
    assert "pg_delta" in result["metrics"]["sql"]
    assert result["metrics"]["storage"]["reserve_bytes"] == _RESERVE
    assert result["metrics"]["storage"]["scratch_budget_bytes"] == _SCRATCH_BUDGET
    assert result["metrics"]["storage"]["samples"]
    assert result["metrics"]["environment"]["parity"]["postgres_version_num"] == 180002
    assert (
        result["metrics"]["environment"]["parity"]["stock_names"]["database"] == "bidb"
    )
    assert (
        result["metrics"]["environment"]["parity"]["stock_names"]["queue"] == "default"
    )
    assert result["metrics"]["targets"]["obj_011_10x_30s"]["status"] == "unmeasured"
    assert result["metrics"]["targets"]["obj_011_c2_refusal"]["status"] == "unmeasured"
    assert result["metrics"]["targets"]["task_362"] == "blocked"
    shapes = result["timings"]["shapes"]
    assert shapes["full_dashboard"]["n"] == 3
    assert shapes["full_dashboard"]["warmups"] == 1
    assert shapes["full_dashboard"]["p95_ms"] is None
    assert shapes["options_only"]["p95_ms"] is None
    assert result["oracles"]["correctness"]["passed"] is True
    assert result["oracles"]["refusal"]["status"] == "unmeasured"
    assert result["oracles"]["cleanup"]["passed"] is True
    assert result["oracles"]["cleanup"]["containers_absent"] is True
    assert result["oracles"]["cleanup"]["volumes_absent"] is True
    assert result["oracles"]["cleanup"]["networks_absent"] is True
    assert result["oracles"]["cleanup"]["scratch_removed"] is True
    assert result["noise"]["capacity_claim"] == "none"
    assert result["noise"]["comparison_permitted"] is False
    assert (
        result["resource"]["services"]["app"]["limits"]
        == scenario.PRODUCTION_LIMITS["app"]
    )
    app_resource = result["resource"]["services"]["app"]
    assert app_resource["peak_cpu_percent"] == 0.5
    assert app_resource["peak_memory_mib"] == 64.5
    assert app_resource["peak_cpu_stage"] in {
        "stack_ready",
        "publication:fresh_1x:upload_finalize",
        "publication:fresh_1x:worker_poll",
        "read:full_dashboard",
        "read:options_only",
    }
    assert app_resource["samples_by_stage"]["read:full_dashboard"] >= 2
    assert app_resource["samples_by_stage"]["read:options_only"] >= 2
    assert app_resource["samples_by_stage"]["publication:fresh_1x:upload_finalize"] >= 2
    assert app_resource["samples_by_stage"]["publication:fresh_1x:worker_poll"] >= 2
    sampling = result["resource"]["sampling"]
    assert sampling["method"] == "docker_stats_no_stream_periodic_background_thread"
    assert sampling["total_calls"] >= 6
    assert {"read:full_dashboard", "read:options_only"} <= set(
        sampling["stage_call_counts"]
    )
    assert {
        "publication:fresh_1x:upload_finalize",
        "publication:fresh_1x:worker_poll",
    } <= set(sampling["stage_call_counts"])
    assert result["resource"]["database_bytes"] == 123456
    assert result["resource"]["queue"]["depth_samples"]
    assert (
        result["resource"]["queue"]["oldest_wait_ms"]["unavailable"]
        == "oldest_job_read_unavailable"
    )
    assert result["metrics"]["authentication"]["login_attempts"] == 1
    login_calls = [
        path for method, path in scene.http.requests if path.endswith("/auth/login")
    ]
    assert len(login_calls) == 1
    assert not (scene.cell_dir / scenario.SCRATCH_OVERRIDE_NAME).exists()
    assert not any(scene.staging.iterdir())

    serialized = json.dumps(result, sort_keys=True)
    for secret in _SECRET_VALUES:
        assert secret not in serialized
    assert str(tmp_path) not in serialized
    assert '"rows":' not in serialized
    assert "Traceback" not in serialized

    paths = [path for method, path in scene.http.requests]
    assert any(path == "/auth/login" for path in paths)
    assert any("package-query" in path for path in paths)
    for legacy in ("/layouts", "/upload/status", "/data/aggregated", "/upload"):
        assert not any(legacy in path for path in paths)
    compose_calls = [
        call for call in scene.host.calls if call[:2] == ["docker", "compose"]
    ]
    assert any("build" in call for call in compose_calls)
    assert any("run" in call and "migrate" in call for call in compose_calls)
    assert any("up" in call and "app" in call for call in compose_calls)
    assert any("down" in call for call in compose_calls)
    for call in compose_calls:
        assert "nginx" not in call
        assert "queue-metrics" not in call
    assert scene.http.closed is True
    # Uploaded payload bytes are the deterministic fixture members.
    expected_payloads = dict(qf.generate_members(qf.FixtureVariant.BASE))
    assert scene.http.uploaded_payloads == [
        (name, expected_payloads[name]) for name, _audience in qf.MEMBER_FILES
    ]


@pytest.mark.asyncio
async def test_fresh_append_and_concurrent_cells_pass_with_exact_oracles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fast_read_protocol: None
) -> None:
    monkeypatch.setattr(qf, "READ_WARMUPS", 1)
    monkeypatch.setattr(qf, "READ_MEASURED_SAMPLES", 1)

    fresh_scene = build_scene(tmp_path / "fresh", "fresh")
    exit_code, fresh_result = await scenario.run_cell_async(
        "fresh", env=fresh_scene.env, deps=fresh_scene.deps
    )
    assert exit_code == 0 and fresh_result is not None
    assert fresh_result["status"] == "passed"
    assert fresh_result["metrics"]["batch"]["counts"] == qf.expected_batch_counts(
        qf.FixtureVariant.BASE
    )
    assert fresh_result["timings"]["shapes"]["full_dashboard"]["n"] == 1
    assert fresh_result["timings"]["shapes"]["full_dashboard"]["p95_ms"] is None
    assert fresh_result["timings"]["shapes"]["full_dashboard"]["note"] == (
        "single observation; no percentile reported"
    )
    assert (
        fresh_result["metrics"]["targets"]["dia_200ms_p95"]["status"]
        == "not_applicable"
    )

    append_scene = build_scene(tmp_path / "append", "append")
    exit_code, append_result = await scenario.run_cell_async(
        "append", env=append_scene.env, deps=append_scene.deps
    )
    assert exit_code == 0 and append_result is not None
    assert append_result["status"] == "passed"
    assert append_result["metrics"]["fresh_batch"]["published_revision"] == 1
    assert append_result["metrics"]["batch"]["published_revision"] == 2
    assert append_result["metrics"]["batch"]["counts"] == qf.expected_batch_counts(
        qf.FixtureVariant.APPEND
    )
    assert append_result["metrics"]["batch"]["overlap_level"] == "none"
    assert append_result["metrics"]["batch"]["confirmation_required"] is False
    assert append_result["metrics"]["fixture"]["stored_rows_per_graph"] == 4320
    assert append_result["metrics"]["fixture"]["stored_rows_total"] == 34560
    assert set(append_result["timings"]["publication"]) == {"fresh_1x", "append"}
    assert append_result["metrics"]["sql"]["stored_rows_per_graph_expected"] == 4320
    assert "oracle:full_dashboard_revision_1" in {
        check["name"] for check in append_result["oracles"]["correctness"]["checks"]
    }

    concurrent_scene = build_scene(tmp_path / "concurrent", "concurrent_load")
    exit_code, concurrent_result = await scenario.run_cell_async(
        "concurrent_load", env=concurrent_scene.env, deps=concurrent_scene.deps
    )
    assert exit_code == 0 and concurrent_result is not None
    assert concurrent_result["status"] == "passed"
    concurrency = concurrent_result["metrics"]["concurrency"]
    assert len(concurrency["clients"]) == qf.CONCURRENCY_CLIENT_COUNT
    assert concurrency["error_count"] == 0
    assert concurrency["total_requests"] > 0
    assert concurrency["mixed_generation_detected"] is False
    assert sum(concurrency["revision_counts"].values()) == concurrency["total_requests"]
    assert concurrent_result["metrics"]["batch"]["published_revision"] == 2
    assert concurrent_result["metrics"]["fixture"]["stored_rows_per_graph"] == 4320
    assert concurrent_result["oracles"]["correctness"]["passed"] is True
    assert concurrent_result["timings"]["concurrency"]["n"] == len(
        concurrent_result["timings"]["concurrency"]["raw_ms"]
    )
    concurrent_stages = set(
        concurrent_result["resource"]["sampling"]["stage_call_counts"]
    )
    assert {
        "concurrent_load",
        "concurrent_load:append_upload_finalize",
    } <= concurrent_stages
    assert (
        concurrent_result["resource"]["services"]["app"]["samples_by_stage"][
            "concurrent_load"
        ]
        >= 2
    )


@pytest.mark.asyncio
async def test_workload_resource_sampling_peaks_and_preserves_timed_spans(
    tmp_path: Path, fast_read_protocol: None
) -> None:
    scene = build_scene(
        tmp_path,
        "fresh",
        stats_sequence=[(0.1, 10.0), (80.0, 800.0), (95.0, 950.0)],
    )
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["status"] == "passed"
    app_service = result["resource"]["services"]["app"]
    assert app_service["peak_cpu_percent"] == 95.0
    assert app_service["peak_memory_mib"] == 950.0
    assert app_service["peak_cpu_stage"] != "stack_ready"
    assert app_service["peak_cpu_stage"] in app_service["samples_by_stage"]
    assert app_service["samples_by_stage"]["read:full_dashboard"] >= 2
    assert app_service["samples_by_stage"]["read:options_only"] >= 2
    assert set(app_service["samples_by_stage"]) >= {
        "stack_ready",
        "publication:fresh_1x:upload_finalize",
        "publication:fresh_1x:worker_poll",
        "read:full_dashboard",
        "read:options_only",
        "after_workload",
    }
    assert app_service["samples"] >= 8
    sampling = result["resource"]["sampling"]
    assert sampling["stage_call_counts"]["read:full_dashboard"] >= 2
    assert sampling["stage_call_counts"]["publication:fresh_1x:worker_poll"] >= 2
    # Timed requests only measure client perf_counter around HTTP; the fake
    # clock advances a constant 1 ms per request pair regardless of sampling.
    full_raw = result["timings"]["shapes"]["full_dashboard"]["raw_ms"]
    options_raw = result["timings"]["shapes"]["options_only"]["raw_ms"]
    assert full_raw == [1.0]
    assert options_raw == [1.0]


@pytest.mark.asyncio
async def test_background_resource_monitor_samples_repeatedly_off_loop() -> None:
    class RecordingSampler:
        def __init__(self) -> None:
            self.calls: list[str] = []
            self.unavailable: list[str] = []

        def sample(self, stage: str) -> None:
            self.calls.append(stage)

        def record_unavailable(self, reason: str) -> None:
            self.unavailable.append(reason)

    async def immediate_background(func: Any, /, *args: Any, **kwargs: Any) -> Any:
        return func(*args, **kwargs)

    sampler = RecordingSampler()
    deps = scenario.ScenarioDeps(
        background_call=immediate_background,
        resource_sample_interval=0.0,
    )
    monitor = scenario._BackgroundResourceMonitor(
        sampler, deps, stage="unit_workload", max_samples=4
    )
    async with monitor:
        for _ in range(20):
            await asyncio.sleep(0)
    assert len(sampler.calls) >= 4
    assert set(sampler.calls) == {"unit_workload"}
    assert sampler.unavailable == []


@pytest.mark.asyncio
async def test_queue_probe_runs_off_event_loop_during_poll() -> None:
    class BlockingQueueSampler:
        def __init__(self) -> None:
            self.calls = 0

        def __call__(self) -> int:
            self.calls += 1
            time.sleep(0.05)
            return 2

    class PendingThenCompletedApi:
        def __init__(self) -> None:
            self.calls = 0

        async def status(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            self.calls += 1
            if self.calls == 1:
                return {"status": "queued"}
            return {"status": "completed"}

    sampler = BlockingQueueSampler()
    api = PendingThenCompletedApi()
    ticks = 0
    stop_ticker = False

    async def no_op_sleep(_seconds: float) -> None:
        return None

    async def ticker() -> None:
        nonlocal ticks
        while not stop_ticker:
            await asyncio.sleep(0.005)
            ticks += 1

    deps = scenario.ScenarioDeps(
        monotonic=time.monotonic,
        async_sleep=no_op_sleep,
        background_call=scenario._default_background_call,
    )
    ticker_task = asyncio.create_task(ticker())
    try:
        status, timing = await scenario._poll_batch(
            api,  # type: ignore[arg-type]
            "token",
            uuid4(),
            "batch-id",
            deps,
            timeout=5.0,
            queue_sampler=sampler,
        )
    finally:
        stop_ticker = True
        await ticker_task
    assert status["status"] == "completed"
    assert sampler.calls >= 1
    assert timing["queue_depth_samples"][0]["depth"] == 2
    assert ticks >= 2


@pytest.mark.asyncio
async def test_login_is_attempted_once_and_not_retried(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fast_read_protocol: None,
) -> None:
    monkeypatch.setattr(
        sys.modules[__name__], "_PASSWORD", "different-password-for-failure"
    )
    scene = build_scene(tmp_path, "fresh")
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["status"] == "failed"
    assert any(
        check["name"] == "failure:login_refused"
        for check in result["oracles"]["correctness"]["checks"]
    )
    login_calls = [
        path for method, path in scene.http.requests if path.endswith("/auth/login")
    ]
    assert len(login_calls) == 1


@pytest.mark.asyncio
async def test_pending_batch_polls_are_bounded_and_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fast_read_protocol: None
) -> None:
    monkeypatch.setattr(qf, "READ_WARMUPS", 0)
    monkeypatch.setattr(qf, "READ_MEASURED_SAMPLES", 1)
    plan = [
        {
            "variant": qf.FixtureVariant.BASE,
            "revision": 1,
            "state": qf.OracleState.FRESH_1X,
            "pending_polls": 2,
        }
    ]
    scene = build_scene(tmp_path, "fresh", plan=plan)
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["status"] == "passed"
    assert result["timings"]["publication"]["statuses"] == ["queued", "completed"]


# --- Failure paths -----------------------------------------------------------


@pytest.mark.asyncio
async def test_oracle_mismatch_fails_cell_with_cleanup_proof(
    tmp_path: Path, fast_read_protocol: None
) -> None:
    scene = build_scene(tmp_path, "fresh", corrupt_query_number=1)
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["status"] == "failed"
    assert result["oracles"]["correctness"]["passed"] is False
    failed = [
        check
        for check in result["oracles"]["correctness"]["checks"]
        if not check["passed"]
    ]
    assert failed and any(
        check["name"] == "failure:oracle_mismatch" for check in failed
    )
    assert result["oracles"]["cleanup"]["passed"] is True
    assert not any(secret in json.dumps(result) for secret in _SECRET_VALUES)


@pytest.mark.asyncio
async def test_parity_image_mismatch_fails_cell(
    tmp_path: Path, fast_read_protocol: None
) -> None:
    scene = build_scene(tmp_path, "fresh", bad_image_service="app")
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["status"] == "failed"
    names = {
        check["name"]: check["passed"]
        for check in result["oracles"]["correctness"]["checks"]
    }
    assert names["stack:image:app"] is False
    assert result["oracles"]["cleanup"]["passed"] is True


@pytest.mark.asyncio
async def test_parity_limit_mismatch_fails_cell(
    tmp_path: Path, fast_read_protocol: None
) -> None:
    scene = build_scene(tmp_path, "fresh", bad_limit_service="rq-worker")
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["status"] == "failed"
    names = {
        check["name"]: check["passed"]
        for check in result["oracles"]["correctness"]["checks"]
    }
    assert names["stack:limits:rq-worker"] is False


@pytest.mark.asyncio
async def test_stack_up_app_failure_captures_bounded_sanitized_diagnostics(
    tmp_path: Path, fast_read_protocol: None
) -> None:
    db_secret = _SECRETS["DATABASE__PASSWORD"]
    bearer_secret = "bearer-secret-" + "b" * 20
    jwt_token = "eyJ" + "A" * 12 + "." + "B" * 12 + "." + "C" * 12
    ps_output = json.dumps([
        {
            "Service": "app",
            "State": "exited",
            "Health": f"unhealthy token={db_secret}",
            "ExitCode": 1,
            "Name": r"C:\Users\qual\work\app",
        },
        {
            "Service": "rq-worker",
            "State": "running",
            "Health": "starting",
            "ExitCode": 0,
        },
    ])
    app_log = "\n".join([
        *[f"noise-{index}" for index in range(20)],
        f"error at C:\\Users\\qual\\app.py password={db_secret}",
        f"Authorization: Bearer {bearer_secret}",
        f"token {jwt_token} /home/runner/work/app.py",
        "exited with code 1",
    ])
    worker_log = " ".join(["worker-log-" + "w" * 80] * 20)
    scene = build_scene(
        tmp_path,
        "fresh",
        fail_up_app=True,
        up_app_ps_output=ps_output,
        up_app_logs={"app": app_log, "rq-worker": worker_log},
    )
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["status"] == "failed"
    checks = result["oracles"]["correctness"]["checks"]
    stack_check = next(check for check in checks if check["name"] == "stack:up_app")
    failure_check = next(
        check for check in checks if check["name"] == "failure:stack:up_app"
    )
    assert stack_check["passed"] is False
    detail = stack_check["detail"]
    assert detail.startswith(
        "app/rq-worker failed to become healthy | ps[app=exited/unhealthy"
    )
    assert "rq-worker=running/starting/exit=0" in detail
    assert "logs:app[" in detail
    assert "logs:rq-worker[" in detail
    assert "exited with code 1" in detail
    assert len(detail) <= scenario.STACK_UP_DIAGNOSTIC_DETAIL_MAX_CHARS
    assert len(detail) <= 1000
    assert failure_check["detail"] == detail
    serialized = json.dumps(result, sort_keys=True)
    for forbidden in (
        db_secret,
        bearer_secret,
        jwt_token,
        "C:\\\\Users",
        "C:/Users",
        "/home/runner",
    ):
        assert forbidden not in serialized
    assert "[redacted]" in detail
    assert "<path>" in detail
    diagnostic_calls = [
        call
        for call in scene.host.calls
        if "logs" in call or ("ps" in call and "--format" in call)
    ]
    assert len(diagnostic_calls) == 3
    assert sum(1 for call in diagnostic_calls if "ps" in call) == 1
    assert sum(1 for call in diagnostic_calls if "logs" in call) == 2
    ps_call = next(call for call in diagnostic_calls if "ps" in call)
    assert "--all" in ps_call and "json" in ps_call
    logs_calls = [call for call in diagnostic_calls if "logs" in call]
    for call in logs_calls:
        assert call[-1] in ("app", "rq-worker")
        assert str(scenario.STACK_UP_DIAGNOSTIC_LOG_TAIL_LINES) in call
    for call in diagnostic_calls:
        timeout = scene.host.timeouts[scene.host.calls.index(call)]
        assert timeout is not None
        assert timeout <= scenario.STACK_UP_DIAGNOSTIC_TIMEOUT_SECONDS
    assert result["oracles"]["cleanup"]["passed"] is True
    assert qf.validate_cell_result(result) is None


def test_stack_up_diagnostic_text_truncates_and_swallows_command_failures() -> None:
    many_lines = "\n".join(f"line-{index}" for index in range(20))
    bounded = scenario._sanitize_stack_diagnostic_text(
        many_lines,
        max_lines=scenario.STACK_UP_DIAGNOSTIC_LOG_MAX_LINES,
        max_chars=1000,
    )
    assert bounded.count(" / ") == scenario.STACK_UP_DIAGNOSTIC_LOG_MAX_LINES - 1
    assert bounded.startswith("line-14") and bounded.endswith("line-19")
    long_text = "x" * 5000
    capped = scenario._sanitize_stack_diagnostic_text(
        long_text,
        max_lines=6,
        max_chars=scenario.STACK_UP_DIAGNOSTIC_LOG_MAX_CHARS,
    )
    assert len(capped) == scenario.STACK_UP_DIAGNOSTIC_LOG_MAX_CHARS
    assert capped.endswith("...")

    def raising_runner(
        argv: Any, cwd: Path | None, env: Any, timeout: float | None
    ) -> tuple[int, str, str]:
        raise RuntimeError("diagnostic command exploded")

    deps = scenario.ScenarioDeps(process_runner=raising_runner)
    detail = scenario._stack_up_failure_detail(
        deps,
        ["docker", "compose", "-p", "project"],
        base_detail=scenario.STACK_UP_FAILURE_BASE_DETAIL,
        secrets=_SECRET_VALUES,
    )
    assert detail.startswith(
        scenario.STACK_UP_FAILURE_BASE_DETAIL + " | ps[unavailable]"
    )
    assert "logs:app[unavailable]" in detail
    assert "logs:rq-worker[unavailable]" in detail
    assert len(detail) <= scenario.STACK_UP_DIAGNOSTIC_DETAIL_MAX_CHARS


@pytest.mark.asyncio
async def test_stack_up_app_success_path_runs_no_diagnostic_commands(
    tmp_path: Path, fast_read_protocol: None
) -> None:
    scene = build_scene(tmp_path, "fresh")
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["status"] == "passed"
    diagnostic_calls = [
        call
        for call in scene.host.calls
        if "logs" in call or ("ps" in call and "--format" in call)
    ]
    assert diagnostic_calls == []
    checks = result["oracles"]["correctness"]["checks"]
    stack_check = next(check for check in checks if check["name"] == "stack:up_app")
    assert stack_check["detail"] == "app/rq-worker failed to become healthy"
    assert qf.validate_cell_result(result) is None


@pytest.mark.asyncio
async def test_disk_allowance_breach_fails_before_compose_starts(
    tmp_path: Path,
) -> None:
    scene = build_scene(tmp_path, "fresh", disk_free=_RESERVE - 1)
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["status"] == "failed"
    assert any(
        check.get("detail", "").startswith("scratch free bytes below the reserve")
        for check in result["oracles"]["correctness"]["checks"]
    )
    assert not any(call[:2] == ["docker", "compose"] for call in scene.host.calls)
    assert result["oracles"]["cleanup"]["passed"] is True
    assert result["oracles"]["cleanup"]["note"] == "no stack started"
    assert result["metrics"]["storage"]["samples"]


@pytest.mark.asyncio
async def test_cleanup_leftover_resource_fails_cell(
    tmp_path: Path, fast_read_protocol: None
) -> None:
    scene = build_scene(tmp_path, "fresh", leftover=True)
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["status"] == "failed"
    assert result["oracles"]["cleanup"]["passed"] is False
    assert result["oracles"]["cleanup"]["containers_absent"] is False


@pytest.mark.asyncio
async def test_concurrent_mixed_generation_response_fails_cell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fast_read_protocol: None
) -> None:
    monkeypatch.setattr(qf, "CONCURRENCY_MAX_REQUESTS_PER_CLIENT", 2)
    # Snapshot-before queries are #1 and #2; corrupt the first reader query.
    scene = build_scene(tmp_path, "concurrent_load", corrupt_query_number=3)
    exit_code, result = await scenario.run_cell_async(
        "concurrent_load", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["status"] == "failed"
    concurrency = result["metrics"]["concurrency"]
    assert concurrency["error_count"] > 0
    assert concurrency["mixed_generation_detected"] is True
    names = {
        check["name"]: check["passed"]
        for check in result["oracles"]["correctness"]["checks"]
    }
    assert names["concurrency:responses_exact"] is False


@pytest.mark.asyncio
async def test_unavailable_resources_are_typed_not_invented(
    tmp_path: Path, fast_read_protocol: None
) -> None:
    scene = build_scene(
        tmp_path,
        "fresh",
        fail_stats=True,
        fail_queue=True,
        fail_pg_counters=True,
    )
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["status"] == "passed"
    assert result["resource"]["services"]["app"]["peak_memory_mib"] is None
    assert result["resource"]["services"]["app"]["unavailable"]
    assert result["metrics"]["sql"]["pg_delta"] == {
        "unavailable": "pg_counter_delta_unavailable"
    }
    assert all(
        isinstance(sample["depth"], dict) and "unavailable" in sample["depth"]
        for sample in result["resource"]["queue"]["depth_samples"]
    )
    assert result["noise"]["host_duty_cycle"]["available"] is False


@pytest.mark.asyncio
async def test_noise_rule_rejection_records_uncertainty_without_failing_cell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fast_read_protocol: None
) -> None:
    monkeypatch.setattr(qf, "READ_WARMUPS", 0)
    monkeypatch.setattr(qf, "READ_MEASURED_SAMPLES", 3)
    # Three readings per bracket (two windows each) with busy fraction ~0.5.
    stable = FakeProcStat([
        (1000, 500, 0),
        (1100, 550, 0),
        (1200, 600, 0),
        (2000, 1000, 0),
        (2100, 1050, 0),
        (2200, 1100, 0),
    ])
    scene = build_scene(tmp_path / "stable", "fresh", proc_stat=stable)
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["noise"]["host_duty_cycle"]["available"] is True
    assert result["noise"]["host_duty_cycle"]["drift_fraction"] == 0.0
    assert result["noise"]["status"] == "stable"
    assert result["noise"]["rejected"] is False

    # Reject when the host duty cycle drifts well beyond 5%.
    rejected = FakeProcStat([
        (1000, 900, 0),
        (1100, 990, 0),
        (1200, 1080, 0),
        (2000, 200, 0),
        (2100, 220, 0),
        (2200, 240, 0),
    ])
    scene2 = build_scene(tmp_path / "rejected", "fresh", proc_stat=rejected)
    exit_code2, result2 = await scenario.run_cell_async(
        "fresh", env=scene2.env, deps=scene2.deps
    )
    assert exit_code2 == 0 and result2 is not None
    assert result2["noise"]["status"] == "rejected"
    assert result2["noise"]["stable"] is False
    assert result2["noise"]["rejected"] is True
    assert result2["noise"]["comparison_permitted"] is False
    assert result2["noise"]["cell_status_affected"] is False
    assert result2["status"] == "passed"
    assert result2["oracles"]["correctness"]["passed"] is True
    names = {
        check["name"]: check["passed"]
        for check in result2["oracles"]["correctness"]["checks"]
    }
    assert names["noise:evaluated"] is True
    assert any("noise status rejected" in note for note in result2["notes"])


@pytest.mark.asyncio
async def test_dia_target_status_is_computed_only_from_15_plus_samples(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(qf, "READ_WARMUPS", 0)
    monkeypatch.setattr(qf, "READ_MEASURED_SAMPLES", 15)
    scene = build_scene(tmp_path, "baseline_1x")
    exit_code, result = await scenario.run_cell_async(
        "baseline_1x", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["status"] == "passed"
    target = result["metrics"]["targets"]["dia_200ms_p95"]
    assert target["status"] in ("met", "miss")
    assert target["observed_p95_ms"] is not None
    assert result["timings"]["shapes"]["options_only"]["p95_ms"] is not None


@pytest.mark.asyncio
async def test_credentials_missing_fails_wellformed_not_with_secret(
    tmp_path: Path, fast_read_protocol: None
) -> None:
    scene = build_scene(tmp_path, "fresh")
    scene.env_file.write_text("IMAGE_TAG=qualification-testrun\n", encoding="utf-8")
    exit_code, result = await scenario.run_cell_async(
        "fresh", env=scene.env, deps=scene.deps
    )
    assert exit_code == 0 and result is not None
    assert result["status"] == "failed"
    assert any(
        check["name"] == "failure:qualification_credentials_missing"
        for check in result["oracles"]["correctness"]["checks"]
    )
    assert result["oracles"]["cleanup"]["passed"] is True


def test_write_failure_returns_nonzero_and_main_reports_static(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fast_read_protocol: None,
) -> None:
    scene = build_scene(tmp_path, "fresh")

    def fail_write(*_args: Any, **_kwargs: Any) -> bytes:
        raise qf.CellResultError("simulated write failure")

    monkeypatch.setattr(qf, "write_cell_result", fail_write)
    assert scenario.main(["--cell", "fresh"], deps=scene.deps) == 1
    assert not scene.output_path.exists()
