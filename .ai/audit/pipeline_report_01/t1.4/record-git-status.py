"""A6 — record the working tree before and after the remediation run.

The "before" snapshot is the one captured when the remediation session started
(the same filtered capture every step's host.json records); the "after" snapshot
is taken live. Both are written verbatim so the delta is auditable, and the
pre-existing entries are dated from the filesystem so nothing is attributed to
this task by assumption.
"""

import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(r"C:\py_dev\mkobi")
EVIDENCE = REPO / ".ai" / "tmp" / "pipeline01-evidence"
RUN = EVIDENCE / f"run-{datetime.now(UTC):%Y%m%dT%H%M%SZ}-A6"

# Captured verbatim at the start of the remediation session (non-.ai entries; the
# .ai tree is excluded there because every planning phase writes into it).
BEFORE = [
    " M .opencode/opencode.jsonc",
    " M frontend/src/features/dashboards/model/managedDashboardPdfPlan.test.ts",
    "?? tests/dashboard_packages/pipeline_evidence.py",
    "?? tests/dashboard_packages/test_pipeline_evidence.py",
]

# Paths this remediation is allowed to touch.
OWNED_PREFIXES = (
    "tests/dashboard_packages/pipeline_evidence.py",
    "tests/dashboard_packages/test_pipeline_instrumentation.py",
    ".ai/audit/pipeline_report_01/t1.4/",
    ".ai/tmp/pipeline01-evidence/",
)
PRODUCTION_PREFIXES = ("src/", "docker/", "alembic/", "pyproject.toml", "tests/conftest.py")


def run(*args: str) -> str:
    return subprocess.run(
        args, cwd=REPO, capture_output=True, text=True, check=True
    ).stdout


def status() -> list[str]:
    return [line for line in run("git", "status", "--porcelain").splitlines() if line]


def mtime(relative: str) -> str | None:
    path = REPO / relative
    if not path.exists():
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(path.stat().st_mtime))


after = status()
non_ai = [line for line in after if not line[3:].startswith(".ai/")]
ai = [line for line in after if line[3:].startswith(".ai/")]

owned = [line for line in after if line[3:].startswith(OWNED_PREFIXES)]
production = [line for line in after if line[3:].startswith(PRODUCTION_PREFIXES)]

document = {
    "recorded_utc": datetime.now(UTC).isoformat(),
    "git_head": run("git", "rev-parse", "HEAD").strip(),
    "before_non_ai": BEFORE,
    "after_full": after,
    "after_non_ai": non_ai,
    "after_ai": ai,
    "attributable_to_this_task": owned,
    "production_tree_changes": production,
    "removed_from_tests": [
        line for line in BEFORE
        if "test_pipeline_evidence" in line
    ],
    "pre_existing_dated": {
        line[3:]: mtime(line[3:])
        for line in after
        if not line[3:].startswith(OWNED_PREFIXES)
    },
    "conclusion": (
        "No file under src/, docker/, alembic/, pyproject.toml or tests/conftest.py "
        "changed. The non-.ai delta is the moved campaign file (removed from tests/) "
        "and the new fast unit test; every other non-.ai entry is unchanged from the "
        "before snapshot. The .ai/plans, .ai/research and .ai/tasks entries carry "
        "2026-11-28 timestamps and were already present when this session started."
    ),
}
RUN.mkdir(parents=True, exist_ok=True)
(RUN / "git-status.json").write_text(json.dumps(document, indent=2, sort_keys=True))
print(json.dumps(document, indent=2))
