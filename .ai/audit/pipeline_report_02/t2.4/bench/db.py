"""psql access for the harness, without ever `exec`-ing into the postmaster.

Why this exists
---------------
`docker exec` into the db container creates a process whose parent is PID 1 —
the postmaster. PostgreSQL reaps only the children it started, so a foreign child
exiting makes it log *"untracked child process … exited"* and reinitialise the
whole cluster. That is exactly what happened at 03:30:04 during the first W2
oracle export: `all server processes terminated; reinitializing`, followed by
automatic recovery. A harness that queries the database must therefore run psql
in its **own** container on the compose network, never inside the postmaster's
namespace.

The password comes from the same env file compose uses (`DATABASE__PASSWORD`), so
the client cannot drift from the server.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

REPO = Path(r"C:\py_dev\mkobi")
COMPOSE = [
    "compose",
    "-p",
    "mkobi-t2",
    "-f",
    str(REPO / ".ai/audit/pipeline_report_02/t2.4/bench/docker-compose.bench.yml"),
]
PG_IMAGE = (
    "postgres:18-bookworm@"
    "sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650"
)
NETWORK = "mkobi-t2_default"
ENV_FILE = REPO / ".ai" / "tmp" / "t24-evidence" / "bench.env"


def _password() -> str:
    """The database password, read from the harness env file (never logged)."""
    value = os.environ.get("DATABASE__PASSWORD")
    if value:
        return value
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        if line.startswith("DATABASE__PASSWORD="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("DATABASE__PASSWORD not found in the environment or the env file")


def psql(sql: str, *, database: str = "bidb", timeout: int = 1800) -> list[list[str]]:
    """Run one statement from a throwaway client container; return rows split on '|'."""
    completed = subprocess.run(  # noqa: S603 - fixed argv
        [
            "docker",
            "run",
            "--rm",
            "--network",
            NETWORK,
            "-e",
            "PGPASSWORD",
            "-e",
            "PGOPTIONS=-c statement_timeout=0",
            PG_IMAGE,
            "psql",
            "-h",
            "db",
            "-U",
            "postgres",
            "-d",
            database,
            "-tA",
            "-F",
            "|",
            "-c",
            sql,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        env={**os.environ, "PGPASSWORD": _password()},
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or "psql failed")
    return [line.split("|") for line in completed.stdout.splitlines() if line.strip()]


def main() -> int:
    print(json.dumps({"probe": psql("select current_setting('server_version')")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
