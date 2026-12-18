"""Installed-release smoke check for the trusted Theiss dashboard package.

The check answers one question: *does the artefact this repository publishes
actually load its own resources outside the checkout?* It builds the wheel from
a synthetic copy of the candidate, installs that wheel into a fresh virtual
environment, and then asks the installed distribution — never the source tree —
to load the package, resolve its processor, digest every declared resource and
classify synthetic uploads by real MIME detection.

**Offline by construction.** The check is an explicit release invocation, not a
default test. It demands an operator-supplied wheelhouse that holds the
candidate's locked wheels, and it refuses to start — a bounded preflight error,
before anything is copied or built — when that wheelhouse is absent, incomplete
or holds a wheel whose digest does not match the lock. Every subprocess it runs
is index-free: ``pip`` gets ``--no-index --find-links <wheelhouse>`` and ``uv``
gets ``--offline`` with an empty, pre-populated ``UV_CACHE_DIR``. The report
names the approved wheelhouse as a fixed marker, so no local path leaks into it.
``python -m tests.dashboard_packages.theiss_installed_release_check`` runs the
check with networking disabled; ``--release`` on ``pytest`` runs the one release
test that calls it.

Why each step is shaped the way it is:

* The build roots at a **copy** of ``pyproject.toml``, ``README.md``,
  ``uv.lock`` and ``src/mkobi`` under a temporary directory, so the artefact is
  independent of the checkout and no build residue (``build/``, ``*.egg-info``)
  lands in it.
* The install is a second, isolated step that resolves the locked wheels from the
  wheelhouse only, so the venv holds exactly what a user would install — and
  nothing the index would have silently supplied.
* The probe runs with ``-I`` from a working directory outside the checkout and
  with ``PYTHONPATH`` cleared, so ``pyproject.toml``'s ``pythonpath = ["src"]``
  and any inherited editable ``.pth`` cannot resurrect the source tree. The
  probe asserts positively that no checkout path is on ``sys.path`` and that
  ``mkobi`` was imported from the venv's ``site-packages``.
* Every command runs under an explicit timeout with no inherited stdin, so an
  accidental ``getpass`` prompt fails the run instead of hanging it.

**API and worker role parity.** The isolated-wheel stages answer whether the
artefact carries its resources. They cannot answer whether the *deployed* API
and worker images run the same candidate, on the same queue, at the same
migration head, against the same owned staging root. That is a second, separate
invocation: :func:`collect_role_evidence` runs one sanitised probe inside each
candidate image, with **no checkout mount** — the process working directory is
the image's ``/app``, which the probe proves is unreachable. The probe reports
its role, the artefact identity the image carries, the package and processor
identity, the declared and observed queue, the Alembic head, and the result of a
disposable staging-root handshake; it reports no credential and no source path.
:func:`compare_role_reports` then judges each report against the explicit
candidate manifest and the two against each other, and rejects a
source-shadowed role, a disagreeing artefact, processor, queue, migration head
or staging handshake, and a report whose resource digests differ from the
isolated wheel's. A baked *editable* source tree inside a pinned image is
explicitly declared in the manifest and allowed; a host checkout never is.

The check reports; it never fixes. A packaging defect is returned as evidence in
the report and the caller asserts on it. Nothing here writes to the repository,
opens a database, imports a real export or emits a credential.
"""

from __future__ import annotations

import functools
import gzip
import hashlib
import json
import logging
import math
import os
import re
import secrets
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import Final, Protocol, TextIO

from packaging.tags import Tag, sys_tags
from packaging.utils import InvalidWheelFilename, parse_wheel_filename

from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

# --- Pinned vocabulary -------------------------------------------------------

PINNED_DISTRIBUTION_VERSION = "1.0.8"
PINNED_PACKAGE_KEY = "theiss"
PINNED_PROCESSOR = "prepare_source"
PINNED_CHARTS = 11
PINNED_CONTROLS = 7
PINNED_MEASURES = 4
PINNED_RESOURCES: tuple[str, ...] = (
    "charts.json",
    "filters.json",
    "layout.json",
    "manifest.json",
    "metrics.json",
    "processing.json",
)
PINNED_MIME_TYPES: tuple[str, ...] = ("text/csv", "application/gzip")
SYNTHETIC_MEMBERS: tuple[str, ...] = ("synthetic.csv", "synthetic.csv.gz")
PROBE_MARKER = "@@RELEASE_PROBE@@"
REDACTED = "<redacted>"
HOME_MARKER = "<home>"

# The image interpreter; the venv interpreter has no ``pip`` of its own.
BASE_INTERPRETER = "/usr/local/bin/python"

# The operator's offline wheelhouse. It must hold every wheel the candidate's
# ``uv.lock`` pins for this interpreter; nothing is ever fetched from an index.
RELEASE_WHEELHOUSE_ENV = "MKOBI_RELEASE_WHEELHOUSE"
RELEASE_ARTIFACT_ID_ENV = "MKOBI_RELEASE_ARTIFACT_ID"
# A lock the dry run reads instead of the checkout's own. The documented bootstrap
# command leaves it unset (the checkout's ``uv.lock`` is the contract); a rehearsal
# names a synthetic lock so a disposable wheelhouse can be proved complete,
# missing or tampered without any package being acquired.
RELEASE_LOCK_ENV = "MKOBI_RELEASE_LOCK"
LOCK_FILE_NAME = "uv.lock"
# The report names the approved wheelhouse by marker, never by local path.
RELEASE_WHEELHOUSE_MARKER = "<release-wheelhouse>"
# The machine-readable identity document's schema. Bump only for a breaking
# change to the document's shape, never to add an optional field.
RELEASE_EVIDENCE_SCHEMA_VERSION = "mkobi.installed-release-evidence/v1"
# Bounded preflight: at most this many gaps are named in one error.
MISSING_WHEELS_LIMIT = 10
# The digest preflight as a dry run: its machine-readable document, and the
# stage a consumer reads to tell "refused before any build" from a stage failure.
DRY_RUN_SCHEMA_VERSION = "mkobi.release-dry-run/v1"
DRY_RUN_STAGE = "wheelhouse"
# The published preparation list's document: the operator recipe consumes this
# callable path instead of hand-rolling a filename filter.
WHEELHOUSE_PLAN_SCHEMA_VERSION = "mkobi.wheelhouse-plan/v1"
# A dry run never builds, installs or copies: it waits for nothing but its own
# digest read. The bound still exists, so an unreadable wheelhouse cannot hang.
TIMEOUT_DRY_RUN_S = 300.0

# --- The runnable offline bootstrap (task 086) -------------------------------
#
# The release check imports its project dependencies at startup, so the
# documented invocation must run in the repository's own checked environment and
# from an import root. That environment is the dev/test/``tools`` image:
# ``docker/docker-compose.override.yml`` builds ``tools`` from the ``dev`` stage
# of ``docker/Dockerfile``, which starts at the ``base`` stage (``uv``,
# ``libmagic1``) and syncs the locked environment to ``/app/.venv``.
#
# The identity below is the **derived** image's, not its upstream ``FROM``: the
# ``python:3.12-slim-bookworm@sha256:54c85f3c…`` base carries no ``/app/.venv``,
# so it cannot execute the interpreter this command names. A Dockerfile ``FROM``
# digest identifies the base only. The tag ``mkobi-tools:latest`` is mutable and
# is therefore never the recorded identity; only a full ``name@sha256:<64 hex>``
# reference or the local content id ``sha256:<64 hex>`` is accepted.
#
# Build the stage and reprint the identity (the recipe is in
# ``docs/06-backend/testing.md``)::
#
#     docker compose -f docker/docker-compose.override.yml build tools
#     docker image inspect --format '{{index .RepoDigests 0}}' mkobi-tools:latest
#     # local-only builds carry no RepoDigest: record the content id instead
#     docker image inspect --format '{{.Id}}' mkobi-tools:latest
BOOTSTRAP_IMAGE = (
    "mkobi-tools@sha256:"
    "b73389d3cdaa2eccdbb0d088b924514f1c5c84b4468525a496648ec624c1be86"
)
# The mutable build tag, named only so an operator knows which image to build.
# It is never a recorded identity.
BOOTSTRAP_BUILD_TAG = "mkobi-tools:latest"
# The module's imports reach the locked environment the image installs at
# ``/app/.venv``; this is that environment's interpreter. The base interpreter
# cannot import the project dependencies at all, so it is not the entry.
BOOTSTRAP_ENTRY = "/app/.venv/bin/python"
# The entry runs this program directly: it names the module by its dotted path
# with the checkout root on ``PYTHONPATH``, so neither ``-m``'s ``sys.path[0]``
# nor an installed ``tests`` package is required, and the image's own entrypoint
# (uvicorn) never runs.
BOOTSTRAP_RUNNER = (
    "import runpy; runpy.run_module("
    "'tests.dashboard_packages.theiss_installed_release_check', run_name='__main__')"
)
# The checkout is mounted here, read-only, and the command runs from here.
BOOTSTRAP_WORKDIR = "/opt/mkobi"
BOOTSTRAP_WHEELHOUSE_TARGET = "/opt/wheelhouse"
BOOTSTRAP_EVIDENCE_TARGET = "/opt/evidence"
BOOTSTRAP_TMPFS_DIR = "/tmp"
# Docker mounts a ``--tmpfs`` ``noexec`` by default, so the isolated venv/pip cannot
# execute anything under it; ``exec`` is required. The read-only root, ``--network
# none``, the mounts, the non-root user, the deadline and the ownership settle are
# all unchanged.
BOOTSTRAP_TMPFS_OPTIONS = "rw,exec"
BOOTSTRAP_BIND_MOUNT = "bind"
BOOTSTRAP_SOURCE_MOUNT = BOOTSTRAP_BIND_MOUNT
BOOTSTRAP_EVIDENCE_MOUNT = BOOTSTRAP_BIND_MOUNT
# The run's wall bound, stated on the command line, not in an operator's memory.
BOOTSTRAP_TIMEOUT_S = 1800.0

# The outer runtime deadline. ``docker run --stop-timeout`` is the grace a
# *shutdown* may take; it never stops a running container, so it is not a
# deadline. GNU ``timeout`` around the ``docker run`` client is a real running
# bound: it signals the client at the deadline and, via ``--kill-after``, SIGKILLs
# a client that ignores TERM.
#
# Proved on this host: the bound stops the *client*, but the client's own
# ``--rm`` cannot remove the container once the client is signalled or killed, so
# the container **survives** the deadline (observed: the container was still
# present after a 5 s bound, and ``--rm`` had not fired). The bound is therefore
# two steps, and both are required:
#
#   1. ``timeout`` bounds the client's wall clock (exit 124 on TERM, 137 when
#      ``--kill-after`` had to SIGKILL an unresponsive client); and
#   2. an unconditional ``docker rm -f <owned name>`` settles the container the
#      run started, whichever way the client ended.
#
# Both codes mean "the deadline fired"; the container is removed either way.
BOOTSTRAP_TIMEOUT_EXIT = 124
# ``timeout`` exits 128 + SIGKILL (9) when ``--kill-after`` had to kill the client.
BOOTSTRAP_KILLED_EXIT = 137
BOOTSTRAP_DEADLINE_EXITS: Final[frozenset[int]] = frozenset({
    BOOTSTRAP_TIMEOUT_EXIT,
    BOOTSTRAP_KILLED_EXIT,
})
BOOTSTRAP_KILL_AFTER_S = 30
# ``--foreground`` keeps the client attached so the deadline reaches it; TERM is
# the graceful signal, ``--kill-after`` the forced one.
BOOTSTRAP_BOUND_PROGRAM = "timeout"
BOOTSTRAP_BOUND_ARGUMENTS: Final[tuple[str, ...]] = ("--foreground", "--signal=TERM")
# The prefix the bounded statement's container name carries: the name embeds the
# whole artifact id, so a container a killed client left behind can be found.
BOOTSTRAP_CONTAINER_PREFIX = "mkobi-release-bootstrap-"
# Each invocation appends its own ownership token, so two runs of the same
# artifact never share a name and neither can settle the other's container. The
# separator is not a character the artifact slug can carry, so the token is
# parsed back out of a leftover name unambiguously.
BOOTSTRAP_OWNER_SEPARATOR = ".inv-"
# The invocation token is a short, uniform hex field, so the name stays bounded
# whatever the artifact id is.
BOOTSTRAP_OWNER_TOKEN_CHARS = 8
# Docker's container-name limit. The artifact slug is truncated so the whole name
# — prefix, slug, separator and token — fits, and a leftover stays inspectable.
BOOTSTRAP_CONTAINER_NAME_MAX = 128
# The labels the bootstrap container carries, so its settle can prove it is this
# invocation's before it removes it. They are distinct from the role probes'.
BOOTSTRAP_OWNER_LABEL = "mkobi.bootstrap.ownership"
BOOTSTRAP_OWNER_VALUE = "mkobi-release-bootstrap"
BOOTSTRAP_INVOCATION_LABEL = "mkobi.bootstrap.invocation"
# The one marker line the settle prints; only ``cleanup=<verdict>`` follows it, so
# the statement's verdict is read from its own output, never re-dialled for.
BOOTSTRAP_SETTLE_MARKER = "@@BOOTSTRAP_SETTLE@@"
# Where the settle keeps the daemon's own error for one removal; the name it is
# derived from is this invocation's, so two runs never share the file.
BOOTSTRAP_SETTLE_OUTCOME_SUFFIX = ".rm.outcome"
# The bounded calls a settlement makes: one ``inspect`` and one ``rm``.
BOOTSTRAP_SETTLE_TIMEOUT_S = 120.0

# Bounded waits. Every command is local: the toolchain and the install resolve
# exclusively from the wheelhouse, so they share the ordinary command budget.
TIMEOUT_BUILD_S = 900.0
TIMEOUT_INSTALL_S = 900.0
TIMEOUT_PROBE_S = 300.0

# --- Role-evidence vocabulary ------------------------------------------------

# The roles a deployment runs. Both consume the same artefact, queue and
# staging root; a disagreement is the defect the parity check reports.
API_ROLE = "api"
WORKER_ROLE = "worker"
ROLES: tuple[str, ...] = (API_ROLE, WORKER_ROLE)

# Role evidence is a read-only probe, so its bound is short and hard.
ROLE_TIMEOUT_S = 120.0
# How long a stopped role container may take to reach a terminal state before
# the run reports that its cleanup could not be proved. It is deliberately far
# below ``ROLE_TIMEOUT_S``: the allowance covers one ``docker stop`` and a
# bounded ``docker inspect`` poll, not another probe.
CLEANUP_TIMEOUT_S = 15.0
# The grace period a stop gives the container's own process before it is killed.
STOP_GRACE_S = 5
ROLE_MARKER = "@@ROLE_EVIDENCE@@"

# Every role container this module starts proves which run owns it. The name is
# unique per run and role, so a container whose ``docker run`` client was killed
# can be found again; the labels carry the same run UUID, so a container that is
# not this run's is never stopped. Both are derived from the validated run UUID,
# never from a caller's free text.
CONTAINER_NAME_PREFIX = "mkobi-role-probe-"
CONTAINER_OWNER_LABEL = "mkobi.probe.ownership"
CONTAINER_OWNER_VALUE = "mkobi-role-probe"
CONTAINER_RUN_LABEL = "mkobi.probe.run"
CONTAINER_ROLE_LABEL = "mkobi.probe.role"
# The one cleanup container a named-volume run starts is owned and named like a
# role container, so a client killed before it exits can still be settled.
CLEANUP_ROLE = "cleanup"
# Every identity a role-probe container name may carry.
CONTAINER_ROLES: tuple[str, ...] = (*ROLES, CLEANUP_ROLE)

# The interpreter a role's entrypoint uses: the image venv. The probe runs under
# it with ``-I`` so the working directory is not an import root, while the
# installed distribution stays importable. The base interpreter is the control.
ROLE_INTERPRETER = "/app/.venv/bin/python"

# The staging root both roles must share. Compose supplies it to every service
# (``UPLOAD__TEMP_DIR``); a probe that bypasses the service entrypoint must carry
# it explicitly, or it would grade a settings default the deployment never uses.
UPLOAD_TEMP_DIR_ENV = "UPLOAD__TEMP_DIR"
PINNED_STAGING_ROOT = "/app/data/tmp_uploads"

# The pinned RQ queue: the producer enqueues into it and the worker consumes it.
PINNED_QUEUE = "default"
PINNED_QUEUE_JOB = "mkobi.workers.ingestion_batch_worker.process_ingestion_batch"

# The Alembic head the release expects. It is the harness's declaration, never
# inferred from the report it judges: a role reports the head it observed and the
# comparison holds that observation to this value.
PINNED_MIGRATION_HEAD = "000000000014"

# How a candidate image holds its source. ``editable`` is the documented image
# behaviour (``uv sync --frozen`` installs the project editable from ``/app/src``),
# so baked source is allowed when the manifest declares it. ``wheel`` is an
# installed release. Either way a *host* checkout imported by the role is refused.
EDITABLE_IMAGE_MODE = "editable"
WHEEL_IMAGE_MODE = "wheel"
IMAGE_MODES: tuple[str, ...] = (EDITABLE_IMAGE_MODE, WHEEL_IMAGE_MODE)

# The import root's parent directory, as the in-image probe reports it: a baked
# editable source tree (``src``) or an installed distribution (``site-packages``).
WHEEL_IMPORT_ROOT = "site-packages"

# The path components a baked editable source may be declared under; any other
# declared path is a configuration error rather than a silent allowance.
BAKED_SOURCE_PINS: Final[tuple[str, ...]] = ("src",)

# The manifest keys a role report is judged against. Every one is required:
# a manifest that omits an identity cannot be used to judge a candidate.
ROLE_PARITY_FIELDS: Final[tuple[str, ...]] = (
    "artifact_id",
    "sha256",
    "version",
    "processor",
    "processor_key",
    "processor_version",
    "queue",
    "migration_head",
    "editor_mode",
    "wheel_sha256s",
    "manifest_sha256",
    "role_timeout_s",
)

# A Docker image reference: name components, an optional tag and digest. It is
# validated before it becomes an argv token, and it can never be a host path.
_IMAGE_REFERENCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]*$")
# A processor registration key, matching the package model's ``LocalId`` shape.
_PROCESSOR_KEY = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
# A Docker named volume: no path separator, no whitespace, no leading dash.
_OWNED_VOLUME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,254}$")


class RoleParityFailure(StrEnum):
    """Stable reasons a role report is refused; the code is the whole message."""

    MISSING = "missing_report"
    SOURCE_SHADOWED = "source_shadowed"
    ARTIFACT_MISMATCH = "artifact_mismatch"
    PROCESSOR_MISMATCH = "processor_mismatch"
    QUEUE_MISMATCH = "queue_mismatch"
    MIGRATION_MISMATCH = "migration_mismatch"
    STAGING_MISMATCH = "staging_mismatch"
    # A role reported no evidence that it took part in the cross-role exchange.
    STAGING_HANDOFF_MISSING = "staging_handoff_missing"
    MANIFEST_MISMATCH = "manifest_mismatch"
    # A role probe returned no verdict: it refused, or it outlived the run bound.
    PROBE_REFUSED = "probe_refused"
    PROBE_TIMEOUT = "probe_timeout"
    # An owned role container could not be proved stopped or absent.
    CONTAINER_CLEANUP_UNPROVED = "container_cleanup_unproved"
    # This run's own handshake pair could not be proved removed from staging.
    HANDSHAKE_CLEANUP_FAILED = "handshake_cleanup_failed"


# The exact verdict each role reports only after taking part in the shared
# challenge exchange. An identical local-success message cannot produce either.
STAGING_HANDOFF_VERDICTS: Final[dict[str, str]] = {
    API_ROLE: "cross-role handshake verified and removed",
    WORKER_ROLE: "challenge read and answered under the staging lock",
}

# Cap on captured error text kept in the report.
ERROR_TAIL_CHARS = 2_000

# The probe script. It takes every path as an argument, so the command line and
# the script text name no checkout location, and it only reports facts.
PROBE_SCRIPT = """
import hashlib, json, sys
from importlib import metadata, resources

checkout = sys.argv[1]
import mkobi
from mkobi.dashboard_packages.registry import get_preprocessor, load_dashboard_package

package = load_dashboard_package("theiss")
root = resources.files("mkobi.dashboard_packages.theiss")
evidence = {
    "checkout": checkout,
    "sys_path_entries": [entry for entry in sys.path if entry and checkout in entry],
    "imported_from": str(getattr(mkobi, "__path__", [""])[0]),
    "distribution_version": metadata.version("mkobi"),
    "package_key": package.manifest.key,
    "package_version": package.manifest.version,
    "charts": len(package.charts),
    "controls": len(package.filters),
    "measures": len(package.metrics.measures),
    "processor": get_preprocessor(
        package.manifest.processor, package.manifest.processor_version
    ).__name__,
    "processor_key": package.manifest.processor,
    "processor_version": package.manifest.processor_version,
    "resource_sha256": {
        name: hashlib.sha256(root.joinpath(name).read_bytes()).hexdigest()
        # The declared resources plus the manifest file itself, so the identity
        # names every pinned resource the role preflight requires.
        for name in [*package.manifest.files.model_dump().values(), "manifest.json"]
    },
}
sys.stdout.write("@@RELEASE_PROBE@@" + json.dumps(evidence) + "\\n")
"""


class ReleaseCheckError(RuntimeError):
    """A configuration error detected before or during the check.

    ``missing`` carries the bounded list of locked wheels the wheelhouse lacks,
    so a caller can report exactly what the operator must supply.
    """

    def __init__(self, message: str, *, missing: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.missing = missing


class ReleaseStage(StrEnum):
    """The ordered stages every report carries, even when one is skipped."""

    BUILD_WHEEL = "build_wheel"
    INSTALL_WHEEL = "install_wheel"
    SOURCE_GUARD = "source_guard"
    IMPORT_PROBE = "import_probe"


class DryRunPreflight(StrEnum):
    """Stable codes the dry run reports for the lock and digest preflight.

    The dry run reuses :func:`preflight_wheelhouse` and
    :func:`verify_wheelhouse_digests`; these codes name the refusal they produce
    so a consumer never parses a message.
    """

    # ``MKOBI_RELEASE_WHEELHOUSE`` is not set: nothing can be preflighted.
    WHEELHOUSE_UNSET = "wheelhouse_unset"
    # The configured wheelhouse is not a directory.
    WHEELHOUSE_ABSENT = "wheelhouse_absent"
    # The lock file is missing, unparseable, or pins no wheel for this interpreter.
    LOCK_UNUSABLE = "lock_unusable"
    # Locked wheels the wheelhouse does not hold, named in lock order.
    WHEELS_MISSING = "wheels_missing"
    # A file present under a locked name whose bytes disagree with the lock.
    WHEELS_MISMATCHED = "wheels_mismatched"


# The dry run's two verdicts, so a consumer reads a stable key rather than an
# empty list to decide "nothing to report".
DRY_RUN_OK = "ok"
DRY_RUN_REFUSED = "refused"
# The dry run never reaches the build stage; the key states that explicitly so a
# consumer cannot mistake an accepted preflight for a built artefact.
DRY_RUN_BUILD_NOT_ATTEMPTED = "not_attempted"


# --- Value objects -----------------------------------------------------------


@dataclass(frozen=True)
class WheelInspection:
    """Content facts about one built wheel."""

    path: Path
    wheel_bytes: int
    sha256: str
    version: str
    python_members: int
    json_members: int


@dataclass(frozen=True)
class ReleaseArtifactIdentity:
    """The artefact identity a release gate reports as G-INSTALLED evidence."""

    artifact_id: str
    sha256: str
    version: str
    distribution: str


@dataclass(frozen=True)
class LockedWheel:
    """One wheel entry a lock file pins for this interpreter."""

    filename: str
    hash: str


@dataclass(frozen=True)
class RoleCandidate:
    """One role's candidate image and the host directory the probe runs in.

    ``checkout`` is the host checkout this probe's orchestration mounts at the
    same path inside the image, so a source import is detectable. The manifest
    of a container run leaves it empty: nothing is mounted, and the probe proves
    the image's own working directory is unreachable.
    """

    role: str
    image: str
    checkout: str = ""
    # The shared staging root the deployment configures (``UPLOAD__TEMP_DIR``).
    staging_root: str = PINNED_STAGING_ROOT
    # The **owned** staging source (a named volume or an absolute host directory)
    # mounted at ``staging_root`` in every role container. Empty means no mount,
    # and the parity run then refuses: two roles can only prove a shared handoff
    # when they are handed the same storage.
    staging_source: str = ""
    # One run identifier and one bounded challenge in a private ``BatchStaging``
    # namespace. The API writes the challenge, the worker answers it under the
    # staging lock, and the API verifies and removes it, so a report can only be
    # produced by a real cross-role exchange on shared storage. Both are passed
    # into the containers, never into the evidence.
    staging_run_id: str = ""
    staging_challenge: str = ""
    # Deployment coordinates the probe needs to read the observed migration
    # head. They are passed into the container and never reported.
    database_environment: Mapping[str, str] = field(default_factory=dict)
    # The artifact identity the role probe reports: the candidate's own id and
    # digest, passed as environment rather than baked into the image.
    artifact_id: str = ""
    artifact_sha256: str = ""
    # The run-scoped identity of the container this role's probe runs in. It is
    # set by the operator command from the validated run UUID, so the command can
    # stop only the container it proved it owns; a probe run on its own carries
    # none and starts no ownership-tracked container.
    container: ContainerOwnership | None = None


@dataclass(frozen=True)
class RoleTransport:
    """The bounded, offline command surface a role probe runs through."""

    docker: str = "docker"
    network: str = "none"
    timeout_s: float = ROLE_TIMEOUT_S
    # The finite allowance for settling an owned container after the deadline.
    cleanup_timeout_s: float = CLEANUP_TIMEOUT_S
    # The image the named-volume cleanup container runs: it must carry the
    # installed distribution, so it is one of the role images, never a host path.
    cleanup_image: str = ""


@dataclass(frozen=True)
class SubprocessResult:
    """A bounded command result; output is kept for the failure tail only."""

    returncode: int
    stdout: str
    stderr: str
    timed_out: bool

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out

    def failure(self) -> str:
        if self.timed_out:
            return f"timed out: {sanitize_text(self.stderr)[-ERROR_TAIL_CHARS:]}"
        return sanitize_text(self.stderr)[-ERROR_TAIL_CHARS:] or "command failed"


class BootstrapTimeout(StrEnum):
    """Whether the bounded bootstrap statement reached its own deadline.

    ``--stop-timeout`` cannot report this: it is the container's shutdown grace,
    so a run that names it and overruns is indistinguishable from one that
    finished. The bounded statement's exit code is.
    """

    COMPLETED = "completed"
    TIMEOUT = "timeout"


class BootstrapCleanup(StrEnum):
    """What this invocation could prove about the container it created.

    The verdicts are distinct where the operator's next step is distinct, and the
    ones that carry doubt are refusals, never an assumed absence.
    """

    # The statement was run without ownership: no daemon was asked (a shell-only
    # unit test). It neither claims the container is gone nor fails the run.
    NOT_APPLICABLE = "not_applicable"
    # The invocation created a container and its settle removed it.
    REMOVED = "removed"
    # The invocation created no container: ``docker run`` refused the name, so
    # whatever holds it is not this invocation's and was never touched.
    NOT_OWNED = "not_owned"
    # The invocation created and ran its container, and the daemon then reported
    # it absent: it finished early or its own ``--rm`` removed it.
    ABSENT = "absent"
    # The daemon could not be asked, refused the removal, or still reports the
    # container. The run must refuse rather than report a pass.
    UNPROVED = "unproved"


# The verdicts that mean the invocation's own container is provably gone.
BOOTSTRAP_SETTLED_CLEANUPS: Final[frozenset[BootstrapCleanup]] = frozenset({
    BootstrapCleanup.REMOVED,
    BootstrapCleanup.NOT_OWNED,
    BootstrapCleanup.ABSENT,
    BootstrapCleanup.NOT_APPLICABLE,
})


@dataclass(frozen=True)
class BootstrapRun:
    """What one bounded bootstrap statement reported.

    ``cleanup`` is a separate fact from the exit code: the settle is what proves
    the container this invocation created is gone. A check that passed and a bound
    that fired both end here, and neither makes a run pass while a container it
    started may survive.
    """

    exit_code: int
    timeout: BootstrapTimeout
    stdout: str = ""
    cleanup: BootstrapCleanup = BootstrapCleanup.NOT_APPLICABLE

    @property
    def ok(self) -> bool:
        return (
            self.exit_code == 0
            and self.timeout is BootstrapTimeout.COMPLETED
            and self.cleanup in BOOTSTRAP_SETTLED_CLEANUPS
        )


class ContainerCleanup(StrEnum):
    """How one owned role container ended, as the run can prove it."""

    # The daemon reports no such container: its own probe removed it, or it was
    # never started.
    NOT_PRESENT = "not_present"
    # The container was already terminal when it was inspected: its own process
    # finished, so the run had nothing to stop.
    TERMINAL = "terminal"
    # The container was running and the daemon reports it terminal after the
    # run stopped it.
    STOPPED = "stopped"
    # The daemon could not be asked, or did not report a terminal state within
    # the cleanup allowance. The run must refuse rather than assume absence.
    UNPROVED = "unproved"


class HandshakeCleanup(StrEnum):
    """What the run could prove about this run's own handshake pair."""

    # The pair is absent: the probes removed it, or the cleanup removed it.
    CLEANED = "cleaned"
    # No staging source was named, so there was nothing to clean.
    NOT_REQUIRED = "not_required"
    # The pair could not be proved removed. The run must refuse, never assume
    # absence: a surviving challenge lets a later run answer it.
    FAILED = "failed"


@dataclass(frozen=True)
class ContainerOwnership:
    """The run-scoped identity of one role's container.

    The name embeds the run UUID so a container can be found after its client
    died, and the labels name the same UUID and role so a container found by
    name can still be proved to belong to this run before it is stopped.
    """

    name: str
    run_id: str
    role: str

    @classmethod
    def for_run(cls, run_id: str, role: str) -> ContainerOwnership:
        """The identity of one role container for a validated run UUID."""
        return cls(
            name=role_container_name(run_id, role),
            run_id=_canonical_run_id(run_id),
            role=role,
        )

    @classmethod
    def for_cleanup(cls, run_id: str) -> ContainerOwnership:
        """The identity of the one named-volume cleanup container of a run."""
        return cls.for_run(run_id, CLEANUP_ROLE)

    def labels(self) -> dict[str, str]:
        """The ownership labels every command for this container states."""
        return {
            CONTAINER_OWNER_LABEL: CONTAINER_OWNER_VALUE,
            CONTAINER_RUN_LABEL: self.run_id,
            CONTAINER_ROLE_LABEL: self.role,
        }


def _canonical_run_id(run_id: str) -> str:
    """The lower-case form of a run UUID, or a typed refusal.

    Only a real UUID names a per-run staging namespace, so only a real UUID can
    name and label a role container; anything else is refused before it could
    become an argv token.
    """
    try:
        parsed = uuid.UUID(run_id)
    except (ValueError, AttributeError, TypeError) as error:
        raise ReleaseCheckError("the run identifier must be a UUID") from error
    return str(parsed).lower()


def role_container_name(run_id: str, role: str) -> str:
    """The unique, run-scoped container name of one role.

    It starts with a fixed prefix, embeds the whole run UUID and ends with the
    role, so two roles of one run never collide and a container can be found
    from the run identity alone. The cleanup container names its identity from
    the same run UUID, so a killed cleanup client is settled the same way.
    """
    if role not in CONTAINER_ROLES:
        raise ReleaseCheckError(
            f"unknown role: {role!r}; expected one of {', '.join(CONTAINER_ROLES)}"
        )
    return f"{CONTAINER_NAME_PREFIX}{_canonical_run_id(run_id).replace('-', '')}-{role}"


# --- Pure helpers ------------------------------------------------------------


def sanitize_text(text: str, *roots: Path | None) -> str:
    """Replace the run's own local locations with a fixed marker.

    Redaction is a property of the **run**, not of a directory name:

    * Each owned root (the checkout the caller names, the run's work directory,
      the approved wheelhouse) is replaced whole-prefix, because it is known to
      belong to this run.
    * Any local path that **descends from** the run root — the first owned root —
      is collapsed to the marker in its entirety.
    * The home directory is a root only while it is not an ancestor of a path
      the run produced. A container may set ``HOME=/tmp`` (this repo's test
      image does), and a broad pass on such a home would redact the scratch mount
      the probe runs on. So a home that *contains* the run root, or equals the
      scratch directory, is skipped; the run's own paths are already covered by
      their own roots.

    A root only matches as a whole path prefix: the character before it cannot
    be a path character and the character after it must be a separator or a
    token boundary. So `/app/app.py` becomes `<redacted>/app.py`, `/app2` and
    `/application` are left alone, and the marker is never re-matched, which
    makes the function idempotent. Without any owned root nothing is redacted:
    a caller that owns no root has nothing to redact, and no fallback guesses a
    directory name.
    """
    owned = tuple(root for root in roots if root is not None and str(root))
    for root in owned:
        text = re.sub(_root_pattern(str(root)), REDACTED, text)
    if not owned:
        return text
    run_root = owned[0]
    home = Path.home()
    if not _home_covers_run(home, run_root):
        text = re.sub(_root_pattern(str(home)), REDACTED, text)
    return re.sub(_run_root_pattern(str(run_root)), REDACTED, text)


def _home_covers_run(home: Path, run_root: Path) -> bool:
    """True when the home directory is the run root's ancestor or its scratch.

    Such a home is not a location this run owns separately: redacting it whole
    would swallow the run's scratch mount (``HOME=/tmp`` in a container), and the
    run's own paths are redacted through their own roots anyway.
    """
    home_text = str(home).rstrip("/\\")
    root_text = str(run_root).rstrip("/\\")
    if not home_text or home_text == root_text:
        return True
    if home_text in {"/tmp", "/var/tmp", "/dev/shm"}:
        return True
    separator = r"[\\/]"
    return re.match(rf"^{re.escape(home_text)}{separator}", root_text) is not None


def _root_pattern(root: str) -> str:
    """A whole-prefix matcher for one owned root path."""
    return rf"(?<![\w<>-]){re.escape(root)}(?=[/\\\s'\"]|$)"


def _run_root_pattern(root: str) -> str:
    """A matcher for any local path that descends from the run's own root.

    Unlike :func:`_root_pattern`, this anchors on the run root and consumes the
    whole path that follows it, so the redaction is a property of the run — not
    of a directory name. A path that does not descend from ``root`` is never
    touched, however many ``tmp`` components it carries.
    """
    separator = r"[\\/]"
    return rf"(?<![\w<>-]){re.escape(root)}{separator}[^\s'\"<>]*"


def serialize_report(report: Mapping[str, object]) -> str:
    """Deterministic JSON, so two runs of the same candidate are comparable."""
    return json.dumps(report, indent=2, sort_keys=True)


def error_name(error: BaseException) -> str:
    """The error's stable vocabulary without host-specific detail."""
    if isinstance(error, AppException):
        return str(error.code)
    return type(error).__name__


def mime_verdict(detected: Sequence[tuple[str, str]]) -> str:
    """Compare detected MIME verdicts against the pinned csv/csv.gz pair."""
    if len(detected) != len(SYNTHETIC_MEMBERS):
        return f"REFUSED: expected {len(SYNTHETIC_MEMBERS)} detected uploads, observed {len(detected)}"
    for (name, mime_type), expected in zip(detected, PINNED_MIME_TYPES, strict=True):
        if mime_type != expected:
            return f"REFUSED: {name} declared {mime_type} instead of {expected}"
    return "ok"


def resource_digests(package_root: Path) -> dict[str, str]:
    """SHA-256 of every pinned resource file under ``package_root``."""
    return {
        name: hashlib.sha256((package_root / name).read_bytes()).hexdigest()
        for name in PINNED_RESOURCES
    }


# The package directory the pinned checkout ships; the declared registration is
# read from its validated manifest, never from a hard-coded callable name.
PINNED_PACKAGE_DIR = Path("src") / "mkobi" / "dashboard_packages" / "theiss"


def declared_registration(repository_root: Path) -> tuple[str, int]:
    """The processor registration the pinned checkout declares.

    ``processor`` (key) and ``processor_version`` come from the checkout's own
    manifest, validated by the package model and by
    :func:`mkobi.dashboard_packages.registry.load_dashboard_package`, which refuses
    a key or version the trusted registry does not serve. Reading it this way means
    the release check inherits the manifest's validation instead of restating it,
    and never resolves the expectation from one historical callable name.
    """
    from mkobi.dashboard_packages.models import (
        DashboardPackageManifest,  # noqa: PLC0415
    )

    manifest_path = repository_root / PINNED_PACKAGE_DIR / "manifest.json"
    manifest = DashboardPackageManifest.model_validate_json(
        manifest_path.read_text(encoding="utf-8")
    )
    if manifest.key != PINNED_PACKAGE_KEY:
        raise ReleaseCheckError(
            f"the pinned manifest declares package {manifest.key!r}, "
            f"expected {PINNED_PACKAGE_KEY!r}"
        )
    return manifest.processor, manifest.processor_version


def as_processor_version(value: object) -> int | None:
    """A declared processor version as an ``int``, or ``None`` when it is not one.

    Probe facts and evidence documents are ``Mapping[str, object]``, so the version
    arrives untyped. A bool is not a version (``True`` is an ``int`` in Python), and
    so is anything below one. Returning ``None`` lets every caller refuse it
    explicitly instead of coercing an arbitrary value with ``int()``.
    """
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    return value


def declared_callable(processor_key: str, processor_version: int) -> str:
    """The callable name the trusted registry resolves for a registration.

    This is the witness the installed probe must report: it is the callable the
    *checkout* resolves for the declared key and version, so a candidate whose
    installed wheel resolves anything else (or a version's default) is refused.
    An unregistered registration raises, which the caller reports as unsupported.
    """
    from mkobi.dashboard_packages.registry import get_preprocessor  # noqa: PLC0415

    return str(get_preprocessor(processor_key, processor_version).__name__)


def read_project_table(repository_root: Path) -> dict[str, str]:
    """Read ``[project]`` name and version without a third-party TOML parser."""
    document = tomllib_loads(
        (repository_root / "pyproject.toml").read_text(encoding="utf-8")
    )
    project = document.get("project")
    if not isinstance(project, dict):
        raise ReleaseCheckError("pyproject.toml has no [project] table")
    return {"name": str(project.get("name")), "version": str(project.get("version"))}


def tomllib_loads(text: str) -> dict[str, object]:
    """Parse TOML through the standard library."""
    import tomllib  # noqa: PLC0415 - stdlib parser; only one table is needed

    return tomllib.loads(text)


def inspect_wheel(wheel_path: Path) -> WheelInspection:
    """Count package members; pin the version when the wheel declares one."""
    if not wheel_path.is_file():
        raise ReleaseCheckError(f"wheel is missing: {wheel_path.name}")
    with zipfile.ZipFile(wheel_path) as archive:
        names = archive.namelist()
        metadata_name = next(
            (
                name
                for name in names
                if name.startswith("mkobi-") and name.endswith("dist-info/METADATA")
            ),
            None,
        )
        version = ""
        if metadata_name is not None:
            for line in archive.read(metadata_name).decode("utf-8").splitlines():
                if line.startswith("Version:"):
                    version = line.split(":", 1)[1].strip()
    if metadata_name is None:
        raise ReleaseCheckError(
            "wheel has no mkobi dist-info, so its version is not pinned"
        )
    return WheelInspection(
        path=wheel_path,
        wheel_bytes=wheel_path.stat().st_size,
        sha256=hashlib.sha256(wheel_path.read_bytes()).hexdigest(),
        version=version,
        python_members=sum(name.endswith(".py") for name in names),
        json_members=sum(name.endswith(".json") for name in names),
    )


# --- Offline wheelhouse preflight --------------------------------------------


def interpreter_python_tag() -> str:
    """The ``cpXY`` tag of the interpreter that runs the install."""
    major = sys.version_info.major
    minor = sys.version_info.minor
    return f"cp{major}{minor}"


@functools.lru_cache(maxsize=1)
def supported_tags() -> frozenset[Tag]:
    """The tags the verifier interpreter can install; computed once."""
    return frozenset(sys_tags())


def wheel_tags(filename: str) -> frozenset[Tag]:
    """The tags a wheel filename declares; empty for a malformed name."""
    try:
        _name, _version, _build, tags = parse_wheel_filename(filename)
    except (InvalidWheelFilename, ValueError):
        return frozenset()
    return frozenset(tags)


def wheel_applies_here(filename: str) -> bool:
    """True when the verifier interpreter's supported tags intersect the wheel's tags.

    Compatibility is decided by the pinned Linux verifier interpreter's own tag set
    (``packaging.tags.sys_tags``) intersected with the tags parsed from the file name
    (``packaging.utils.parse_wheel_filename``, which expands a compressed tag set).
    A ``cp38-abi3``/``cp39-abi3`` wheel therefore applies on CPython 3.12 while a
    future-ABI ``cp313-abi3`` wheel, an older interpreter-specific native wheel, a
    wheel for another platform/architecture, a compressed tag set with no shared tag,
    and a malformed file name do not. Universal (``py3-none-any``) and matching native
    wheels still apply. This is the one compatibility result the preparation list,
    the preflight and the digest check all consume.
    """
    return bool(wheel_tags(filename) & supported_tags())


# The two build tools the isolated build installs from the wheelhouse. They are the
# project's `build-system.requires` and are *not* candidate distributions in
# `uv.lock`, so they are pinned here. `setuptools>=77` is required to read the
# project's PEP 639 SPDX `license = "MIT"` string.
BUILD_TOOLCHAIN: Final[tuple[str, ...]] = ("setuptools==84.2.1", "wheel==0.48.0")


def wheelhouse_requirements(lock_file: Path) -> tuple[str, ...]:
    """The ordered wheel file names a complete wheelhouse must hold.

    The selected locked wheels in lock order — the same compatibility result
    :func:`preflight_wheelhouse` and :func:`verify_wheelhouse_digests` consume through
    :func:`parse_lock_wheels` — followed by the two pinned build tools. A wheelhouse
    prepared from this list is complete by construction, so preparation and
    verification can never disagree.
    """
    return (
        *(wheel.filename for wheel in parse_lock_wheels(lock_file)),
        *BUILD_TOOLCHAIN,
    )


def _requires_python_accepts(requires_python: str) -> bool:
    """Evaluate the leading clauses of a lock ``requires-python`` here.

    The lock writes PEP 440 ranges such as ``>=3.12`` or ``>=3.10, <4``; only the
    simple comparison clauses are needed to decide whether a member applies, and
    an unparseable specifier is treated as applying (a conservative default that
    never hides a missing wheel).
    """
    if not requires_python:
        return True
    current_tuple = (sys.version_info.major, sys.version_info.minor)
    for clause in requires_python.split(","):
        clause = clause.strip()
        if not clause:
            continue
        for operator in (">=", "<=", "==", "!=", ">", "<"):
            if clause.startswith(operator):
                boundary = clause[len(operator) :].strip()
                try:
                    boundary_tuple = tuple(
                        int(part) for part in boundary.split(".")[:2]
                    )
                except ValueError:
                    return True
                satisfied = {
                    ">=": current_tuple >= boundary_tuple,
                    "<=": current_tuple <= boundary_tuple,
                    "==": current_tuple == boundary_tuple,
                    "!=": current_tuple != boundary_tuple,
                    ">": current_tuple > boundary_tuple,
                    "<": current_tuple < boundary_tuple,
                }[operator]
                if not satisfied:
                    return False
                break
    return True


def parse_lock_wheels(lock_file: Path) -> tuple[LockedWheel, ...]:
    """The locked wheels that apply to this interpreter, in lock order.

    Each ``[[package]]`` member is read from ``wheels`` when it has one and its
    ``requires-python`` admits this interpreter. A member pinned to an sdist
    only cannot be installed offline, so the caller treats it as a gap.
    """
    if not lock_file.is_file():
        raise ReleaseCheckError(f"lock file is missing: {lock_file.name}")
    document = tomllib_loads(lock_file.read_text(encoding="utf-8"))
    members = document.get("package")
    if not isinstance(members, list) or not members:
        raise ReleaseCheckError("lock declares no packages")
    locked: list[LockedWheel] = []
    for member in members:
        if not isinstance(member, dict):
            continue
        requires_python = str(member.get("requires-python", ""))
        if not _requires_python_accepts(requires_python):
            continue
        wheels = member.get("wheels")
        if not isinstance(wheels, list):
            continue
        for wheel in wheels:
            if not isinstance(wheel, dict):
                continue
            url = str(wheel.get("url", ""))
            filename = url.rsplit("/", 1)[-1]
            digest = str(wheel.get("hash", ""))
            if filename and wheel_applies_here(filename):
                locked.append(LockedWheel(filename=filename, hash=digest))
    return tuple(locked)


def preflight_wheelhouse(lock_file: Path, wheelhouse: Path) -> tuple[str, ...]:
    """The locked wheels the wheelhouse lacks, or an empty tuple when complete.

    The gap list is bounded (``MISSING_WHEELS_LIMIT``) and ordered as the lock
    is, so two runs of the same candidate report the same first gaps. The error
    names files, never local paths.
    """
    if not wheelhouse.is_dir():
        raise ReleaseCheckError(
            "the approved wheelhouse directory does not exist; "
            f"set {RELEASE_WHEELHOUSE_ENV} to a populated wheelhouse"
        )
    locked = parse_lock_wheels(lock_file)
    if not locked:
        raise ReleaseCheckError("the lock pins no wheel usable by this interpreter")
    present = {entry.name for entry in wheelhouse.iterdir() if entry.is_file()}
    missing = tuple(wheel.filename for wheel in locked if wheel.filename not in present)
    if not missing:
        return ()
    named = missing[:MISSING_WHEELS_LIMIT]
    more = len(missing) - len(named)
    suffix = f" (+{more} more)" if more else ""
    raise ReleaseCheckError(
        f"{len(missing)} locked wheels are missing from the approved wheelhouse: "
        + ", ".join(named)
        + suffix,
        missing=named,
    )


def verify_wheelhouse_digests(lock_file: Path, wheelhouse: Path) -> None:
    """Refuse a wheelhouse whose files disagree with the lock's recorded hashes.

    ``sha256`` is the lock's algorithm; a file present under the locked name but
    with other bytes would install something the lock never described.
    """
    for wheel in parse_lock_wheels(lock_file):
        path = wheelhouse / wheel.filename
        if not path.is_file() or not wheel.hash.startswith("sha256:"):
            continue
        expected = wheel.hash.removeprefix("sha256:")
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            raise ReleaseCheckError(
                f"wheelhouse entry disagrees with the lock digest: {wheel.filename}"
            )


def wheelhouse_from_environment(environment: Mapping[str, str] | None = None) -> Path:
    """The operator's approved wheelhouse, or a configuration error."""
    source = os.environ if environment is None else environment
    configured = source.get(RELEASE_WHEELHOUSE_ENV, "").strip()
    if not configured:
        raise ReleaseCheckError(
            f"the release check needs an offline wheelhouse; set {RELEASE_WHEELHOUSE_ENV}"
        )
    return Path(configured)


# --- The dry run -------------------------------------------------------------


def mismatched_wheels(lock_file: Path, wheelhouse: Path) -> tuple[str, ...]:
    """The locked wheels whose wheelhouse bytes disagree with the lock digest.

    It is the dry run's *listing* counterpart of
    :func:`verify_wheelhouse_digests`: the same comparison, in lock order, naming
    files only. A consumer wants every disagreement, not just the first.
    """
    mismatched: list[str] = []
    for wheel in parse_lock_wheels(lock_file):
        path = wheelhouse / wheel.filename
        if not path.is_file() or not wheel.hash.startswith("sha256:"):
            continue
        expected = wheel.hash.removeprefix("sha256:")
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            mismatched.append(wheel.filename)
    return tuple(mismatched)


def _lock_wheel_count(lock_file: Path) -> int:
    """The number of locked wheels the preflight would demand here."""
    return len(parse_lock_wheels(lock_file))


def dry_run_document(
    lock_file: Path, wheelhouse: Path, artifact_id: str
) -> dict[str, object]:
    """The dry run's one document: the preflight verdict, in stable keys.

    The check is the release check's own — :func:`preflight_wheelhouse`,
    :func:`verify_wheelhouse_digests` and the digest listing behind it — so the
    dry run can never disagree with what the build would accept. Nothing is
    copied, built, installed or fetched: the document records ``build:
    not_attempted`` and the fixed ``none`` network. The wheelhouse is named by
    marker and every wheel by file name, so the document carries no local path
    and no credential.
    """
    codes: list[str] = []
    missing: tuple[str, ...] = ()
    mismatched: tuple[str, ...] = ()
    detail = ""
    locked_wheels = 0
    try:
        if not wheelhouse.is_dir():
            codes.append(DryRunPreflight.WHEELHOUSE_ABSENT.value)
            detail = "the approved wheelhouse directory does not exist"
        else:
            locked_wheels = _lock_wheel_count(lock_file)
            missing = preflight_wheelhouse(lock_file, wheelhouse)
            mismatched = mismatched_wheels(lock_file, wheelhouse)
            if missing:
                codes.append(DryRunPreflight.WHEELS_MISSING.value)
                detail = f"{len(missing)} locked wheels are missing: " + ", ".join(
                    missing
                )
            if mismatched:
                codes.append(DryRunPreflight.WHEELS_MISMATCHED.value)
                detail = (
                    f"{len(mismatched)} wheelhouse entries disagree with the lock "
                    "digest: " + ", ".join(mismatched)
                )
    except ReleaseCheckError as refusal:
        # A configuration error is a refusal, never a partial acceptance. The
        # preflight carries its bounded gap list on the exception, so it is kept:
        # a gap that is reported only in a message is not machine-readable.
        codes = [_refusal_code(refusal)]
        missing = refusal.missing
        detail = str(refusal)
    ok = not codes
    document: dict[str, object] = {
        "schema_version": DRY_RUN_SCHEMA_VERSION,
        "sanitized": True,
        "offline": True,
        "network": "none",
        "stage": DRY_RUN_STAGE,
        "build": DRY_RUN_BUILD_NOT_ATTEMPTED,
        "wheelhouse": RELEASE_WHEELHOUSE_MARKER,
        "verdict": DRY_RUN_OK if ok else DRY_RUN_REFUSED,
        "ok": ok,
        # A preflight is not an artefact identity: the release document's shape is
        # reused so a refused dry run and a refused release run parse identically.
        "passing": False,
        "identity": None,
        "codes": codes,
        "locked_wheels": locked_wheels,
        "missing_wheels": list(missing),
        "mismatched_wheels": list(mismatched),
        "detail": sanitize_text(detail, wheelhouse),
    }
    # The artifact id is caller input: it is carried, but never as a path or a
    # credential, so it is sanitised like every other string leaf.
    document["artifact_id"] = sanitize_text(artifact_id.strip(), wheelhouse)
    return document


def _refusal_code(refusal: ReleaseCheckError) -> str:
    """The stable :class:`DryRunPreflight` code for one typed refusal."""
    if refusal.missing:
        return DryRunPreflight.WHEELS_MISSING.value
    message = str(refusal)
    if "wheel disagrees with the lock digest" in message:
        return DryRunPreflight.WHEELS_MISMATCHED.value
    if "wheelhouse" in message and "does not exist" in message:
        return DryRunPreflight.WHEELHOUSE_ABSENT.value
    if RELEASE_WHEELHOUSE_ENV in message:
        return DryRunPreflight.WHEELHOUSE_UNSET.value
    return DryRunPreflight.LOCK_UNUSABLE.value


def lock_file_from_environment(
    source: Mapping[str, str], repository_root: Path
) -> Path:
    """The lock the preflight reads: the checkout's own, or an explicit one.

    The release run always reads the checkout's ``uv.lock``. A *bootstrap proof*
    may name another lock through ``MKOBI_RELEASE_LOCK`` — a synthetic lock built
    beside a disposable wheelhouse — so the documented command can be rehearsed
    without pretending the real wheelhouse was approved. The named file must
    exist; the preflight then refuses an unreadable lock exactly as it refuses
    any other unusable one.
    """
    configured = source.get(RELEASE_LOCK_ENV, "").strip()
    if not configured:
        return repository_root / LOCK_FILE_NAME
    return Path(configured)


def run_dry_run(
    *,
    repository_root: Path,
    stream: TextIO | None = None,
    environment: Mapping[str, str] | None = None,
    lock_file: Path | None = None,
    runner: Callable[..., SubprocessResult] | None = None,
) -> int:
    """Preflight the offline wheelhouse and print one machine-readable document.

    The return value is the release command's own preflight code: ``0`` means the
    wheelhouse is complete and every digest matches, so the build may proceed;
    ``2`` means it was refused, and the document names the reason. Nothing here
    acquires a package: ``runner`` exists only so a test can prove this path
    never starts a command.
    """
    source = os.environ if environment is None else environment
    destination = stream if stream is not None else sys.stdout
    # A dry run spawns nothing. The parameter exists so a test can prove that:
    # a runner that raised would fail this call before any document is printed.
    _ = runner
    artifact_id = source.get(RELEASE_ARTIFACT_ID_ENV, "").strip()
    try:
        wheelhouse = wheelhouse_from_environment(source)
        # An explicit lock supplied by the caller wins over the checkout's own;
        # either way it must exist before anything is read.
        lock = (
            lock_file
            if lock_file is not None
            else lock_file_from_environment(source, repository_root)
        )
        if not lock.is_file():
            raise ReleaseCheckError(f"lock file is missing: {lock.name}")
    except ReleaseCheckError as refusal:
        document = _refused_document(artifact_id, refusal)
        logger.error("the release dry run is refused: %s", refusal)
        _emit_json(destination, document)
        return 2
    document = dry_run_document(lock, wheelhouse, artifact_id)
    codes = document["codes"]
    logger.info(
        "installable release dry run artifact=%s verdict=%s codes=%s",
        artifact_id,
        document["verdict"],
        ",".join(str(code) for code in codes) if isinstance(codes, list) else "",
    )
    _emit_json(destination, document)
    return 0 if document["ok"] else 2


def _refused_document(
    artifact_id: str, refusal: ReleaseCheckError
) -> dict[str, object]:
    """The dry run's document for a refusal raised before the preflight ran."""
    return {
        "schema_version": DRY_RUN_SCHEMA_VERSION,
        "sanitized": True,
        "offline": True,
        "network": "none",
        "stage": DRY_RUN_STAGE,
        "build": DRY_RUN_BUILD_NOT_ATTEMPTED,
        "artifact_id": artifact_id,
        "wheelhouse": RELEASE_WHEELHOUSE_MARKER,
        "verdict": DRY_RUN_REFUSED,
        "ok": False,
        "passing": False,
        "identity": None,
        "codes": [_refusal_code(refusal)],
        "locked_wheels": 0,
        "missing_wheels": list(refusal.missing),
        "mismatched_wheels": [],
        "detail": sanitize_text(str(refusal)),
    }


def run_wheelhouse_plan(
    *,
    repository_root: Path,
    stream: TextIO | None = None,
    environment: Mapping[str, str] | None = None,
) -> int:
    """Publish the wheelhouse preparation list as one machine-readable document.

    The list is the module's own compatibility result —
    :func:`wheelhouse_requirements` — so the operator recipe consumes this callable
    path instead of hand-rolling a filename filter, and a wheelhouse prepared from
    the list is complete by construction. It spawns **no subprocess** and touches
    **no wheelhouse**: it reads the lock and reports the ordered file names. When
    the lock is missing or selects no wheel, it emits a refused document carrying
    :data:`DryRunPreflight.LOCK_UNUSABLE` and returns ``2``.
    """
    source = os.environ if environment is None else environment
    destination = stream if stream is not None else sys.stdout
    lock = lock_file_from_environment(source, repository_root)
    try:
        if not lock.is_file():
            raise ReleaseCheckError(f"lock file is missing: {lock.name}")
        requirements = wheelhouse_requirements(lock)
    except ReleaseCheckError as refusal:
        document = _wheelhouse_plan_document(
            locked_wheels=(),
            requirements=(),
            codes=[DryRunPreflight.LOCK_UNUSABLE.value],
        )
        logger.error("the wheelhouse plan is refused: %s", refusal)
        _emit_json(destination, document)
        return 2
    locked_wheels = requirements[: len(requirements) - len(BUILD_TOOLCHAIN)]
    document = _wheelhouse_plan_document(
        locked_wheels=locked_wheels,
        requirements=requirements,
        codes=[],
    )
    logger.info(
        "wheelhouse plan locked_wheels=%d requirements=%d",
        len(locked_wheels),
        len(requirements),
    )
    _emit_json(destination, document)
    return 0


def _wheelhouse_plan_document(
    *,
    locked_wheels: Sequence[str],
    requirements: Sequence[str],
    codes: Sequence[str],
) -> dict[str, object]:
    """The preparation list's one document, sanitised like every other document."""
    document: dict[str, object] = {
        "schema_version": WHEELHOUSE_PLAN_SCHEMA_VERSION,
        "sanitized": True,
        "offline": True,
        "network": "none",
        "wheelhouse": RELEASE_WHEELHOUSE_MARKER,
        "interpreter_tag": interpreter_python_tag(),
        "toolchain": list(BUILD_TOOLCHAIN),
        "locked_wheels": list(locked_wheels),
        "requirements": list(requirements),
    }
    if codes:
        document["codes"] = list(codes)
    return document


def release_artifact_identity(report: Mapping[str, object]) -> ReleaseArtifactIdentity:
    """The artefact identity a successful build stage recorded, in typed form."""
    stages = report.get("stages")
    build = (
        stages.get(ReleaseStage.BUILD_WHEEL.value) if isinstance(stages, dict) else None
    )
    if not isinstance(build, dict):
        raise ReleaseCheckError(
            "the report has no build stage to take an identity from"
        )
    return ReleaseArtifactIdentity(
        artifact_id=str(build.get("artifact_id", report.get("artifact_id", ""))),
        sha256=str(build.get("sha256", "")),
        version=str(build.get("version", "")),
        distribution=str(report.get("distribution", "")),
    )


# --- Command construction ----------------------------------------------------


def guard_environment(inherited: Mapping[str, str]) -> dict[str, str]:
    """Strip source shadowing and pin the isolation knobs explicitly."""
    environment = {
        key: value
        for key, value in inherited.items()
        if key not in {"PYTHONPATH", "PYTHONHOME"}
    }
    environment["PYTHONPATH"] = ""
    environment["PYTHONNOUSERSITE"] = "1"
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return environment


def environment_line(environment: Mapping[str, str]) -> str:
    """Render an environment as a bash prefix; every value is single-quoted."""
    return " ".join(
        f"{key}={shell_quote(value)}" for key, value in sorted(environment.items())
    )


def shell_quote(value: str) -> str:
    """Single-quote a value for bash, where this check's commands run."""
    return "'" + value.replace("'", "'\\''") + "'"


def guard_command(interpreter: Path, repository_root: Path) -> list[str]:
    """The isolated probe command; no argument embeds a source file path."""
    return [str(interpreter), "-I", "-c", PROBE_SCRIPT, str(repository_root)]


# --- Role evidence ------------------------------------------------------------
#
# The in-image probe. It runs with ``-I`` from the image's own working directory
# (``/app``), takes the role and the checkout value as arguments, and reports
# facts only. It never reads or prints a credential, and it never echoes a path:
# the checkout is compared with the import origin, not reported. The script
# imports ``mkobi`` modules lazily, after it has staged the import itself, so a
# report is still printed when an import fails.
ROLE_SCRIPT = """
import hashlib, json, os, subprocess, sys, time, uuid
from importlib import metadata
from importlib.resources import files


def under(path, root):
    return bool(root) and (path == root or path.startswith(root + os.sep))


def emit(**facts):
    sys.stdout.write("@@ROLE_EVIDENCE@@" + json.dumps(facts) + "\\n")
    raise SystemExit(0)


def imported_origin():
    import mkobi

    origin = next(iter(getattr(mkobi, "__path__", []) or [""]))
    return origin if origin and os.path.isabs(origin) else ""


def source_facts(origin, checkout):
    # Classify by the package root's parent, not by the intermediary directory:
    # an editable install imports .../src/mkobi either directly or through a
    # generated __editable__ package, and both are baked source. An installed
    # wheel imports from site-packages.
    root = origin.rstrip(os.sep)
    while os.path.basename(os.path.dirname(root)) not in ("src", "site-packages"):
        parent = os.path.dirname(root)
        if parent == root:
            break
        root = parent
    root = os.path.dirname(root.rstrip(os.sep))
    baked = [os.path.basename(root)] if os.path.basename(root) in ("src", "site-packages") else []
    shadowed = [entry for entry in sys.path if entry and under(entry, checkout)]
    problem = ""
    if checkout and (shadowed or under(origin, checkout)):
        problem = "source shadowed"
    elif not baked:
        problem = "undeclared source root"
    return baked, shadowed, problem


def staged_handshake(staging_type, temp_dir, role, run_id=None, challenge=None):
    # One run identifier and one bounded challenge, in the private BatchStaging
    # namespace both role containers share. The API writes the challenge; the
    # worker must read exactly that challenge back and write a response derived
    # from it; the API verifies the response and removes both files. Every file
    # operation is guarded by the existing staging lock, taken per operation so
    # the exclusive lock is never held while waiting for the other role.
    run_id = (run_id or os.environ.get("MKOBI_STAGING_RUN_ID", "")).strip()
    challenge = (challenge or os.environ.get("MKOBI_STAGING_CHALLENGE", "")).strip()
    if not run_id or not challenge:
        return {"ok": False, "detail": "no owned staging handshake was supplied"}
    namespace = "handshake"
    challenge_reference = namespace + "/challenge"
    response_reference = namespace + "/response"
    unit = 0.05
    bound = float(os.environ.get("MKOBI_STAGING_WAIT_S", "60"))
    expected = hashlib.sha256((run_id + ":" + challenge).encode()).hexdigest()
    staging = staging_type(temp_dir, uuid.UUID(run_id))
    challenge_path = staging.resolve(challenge_reference)
    response_path = staging.resolve(response_reference)

    def locked():
        return staging.namespace_lock()

    def under_lock(deadline, action):
        # The other role takes this same lock per operation, so a refusal is
        # contention with a holder that releases in microseconds, not a
        # verdict. Wait for the holder until the deadline instead of reporting
        # the namespace busy on the first refusal: a busy verdict that depends
        # on the scheduler is not evidence about the deployment.
        while True:
            with locked() as acquired:
                if acquired:
                    return action()
            if time.monotonic() >= deadline:
                return {"ok": False, "detail": "the staging namespace is busy"}
            time.sleep(unit)

    if role == "api":
        deadline = time.monotonic() + bound

        def write_challenge():
            staging.remove(challenge_reference)
            staging.remove(response_reference)
            staging.create_parent(challenge_reference).write_text(
                challenge, encoding="utf-8"
            )
            return None

        refused = under_lock(deadline, write_challenge)
        if refused is not None:
            return refused
        answered = ""
        while time.monotonic() < deadline:
            with locked() as acquired:
                if acquired and response_path.exists():
                    answered = response_path.read_text(encoding="utf-8")
                    break
            time.sleep(unit)

        def verify():
            if not challenge_path.exists():
                return {"ok": False, "detail": "the challenge vanished before verification"}
            if answered != expected:
                return {"ok": False, "detail": "the worker answered the wrong challenge"}
            staging.remove(response_reference)
            staging.remove(challenge_reference)
            return None

        refused = under_lock(deadline, verify)
        if refused is not None:
            return refused
        return {"ok": True, "detail": "cross-role handshake verified and removed"}

    # The worker may start before the API's write lands, so it waits for the
    # challenge within the same bounded window instead of failing instantly.
    deadline = time.monotonic() + bound
    while not challenge_path.exists() and time.monotonic() < deadline:
        time.sleep(unit)

    def answer():
        if not challenge_path.exists():
            return {"ok": False, "detail": "this run's challenge was never written"}
        if challenge_path.read_text(encoding="utf-8") != challenge:
            return {"ok": False, "detail": "the worker read a different run's challenge"}
        staging.create_parent(response_reference).write_text(expected, encoding="utf-8")
        return None

    # The answer gets its own bound: waiting for the challenge must not spend
    # the time allowed for a contended lock, which is a different wait.
    refused = under_lock(time.monotonic() + bound, answer)
    if refused is not None:
        return refused
    return {"ok": True, "detail": "challenge read and answered under the staging lock"}

def migration_head():
    # The observed head is the database's own alembic_version row, read with the
    # deployment's configured database, so both roles prove the same schema
    # revision the release expects. A database that cannot be reached reports no
    # head rather than a guessed one.
    import asyncio
    from sqlalchemy import text
    from mkobi.config import get_config
    from mkobi.db.session import dispose_engine, get_async_engine

    async def read():
        engine = await get_async_engine()
        try:
            async with engine.connect() as connection:
                row = await connection.execute(
                    text("SELECT version_num FROM alembic_version LIMIT 1")
                )
                reported = row.scalar_one()
                return reported.decode() if isinstance(reported, bytes) else str(reported)
        finally:
            await dispose_engine()

    try:
        head = asyncio.run(read())
    except Exception as failure:
        return {"head": "", "reachable": False, "detail": type(failure).__name__}
    return {"head": head, "reachable": True, "detail": get_config().environment.value}


def base_interpreter_contained(base):
    # The base interpreter of the image must not import mkobi at all.
    try:
        control = subprocess.run(
            [base, "-I", "-c", "import mkobi"],
            capture_output=True,
            text=True,
            timeout=60,
            stdin=subprocess.DEVNULL,
        )
    except Exception as failure:
        return type(failure).__name__
    if control.returncode == 0:
        return "base imported mkobi"
    return "" if "No module named 'mkobi'" in control.stderr else "unexpected base failure"


def main():
    role, checkout, base = sys.argv[1], sys.argv[2], sys.argv[3]
    origin = imported_origin()
    baked, shadowed, problem = source_facts(origin, checkout)
    if problem:
        emit(problem=problem, imported_origin=origin)
    try:
        from mkobi.config import distribution_version, get_config
        from mkobi.core.task_queue import (
            BATCH_WORKER_FUNCTION,
            DEFAULT_QUEUE_NAME,
            get_rq_queue,
        )
        from mkobi.dashboard_packages.registry import (
            get_preprocessor,
            load_dashboard_package,
        )
        from mkobi.utils.batch_staging import BatchStaging

        package = load_dashboard_package("theiss")
        root = files("mkobi.dashboard_packages.theiss")
        declared = package.manifest.files.model_dump()
        digests = {
            name: hashlib.sha256(root.joinpath(name).read_bytes()).hexdigest()
            for name in declared.values()
        }
        manifest_sha256 = hashlib.sha256(root.joinpath("manifest.json").read_bytes()).hexdigest()
        # The identity names the manifest file's own digest too, so it states the
        # whole pinned resource set the preflight requires.
        digests["manifest.json"] = manifest_sha256
        config = get_config()
        # The producer is what this process actually enqueues onto; the consumer
        # name is the helper's declaration. Reporting both proves they agree.
        config_producer = get_rq_queue().name
        try:
            staging = staged_handshake(BatchStaging, config.upload.temp_dir, role)
        except Exception as refusal:
            staging = {"ok": False, "detail": type(refusal).__name__}
        emit(
            problem="",
            imported_origin=origin,
            baked_source=sorted(set(baked)),
            sys_path_entries=shadowed,
            containment_problem=base_interpreter_contained(base),
            artifact_identity={
                "version": metadata.version("mkobi"),
                "sha256": os.environ.get("MKOBI_RELEASE_ARTIFACT_SHA256", "").strip(),
                "artifact_id": os.environ.get("MKOBI_RELEASE_ARTIFACT_ID", "").strip(),
            },
            distribution_version=distribution_version(),
            package_key=package.manifest.key,
            package_version=package.manifest.version,
            processor=get_preprocessor(
                package.manifest.processor, package.manifest.processor_version
            ).__name__,
            processor_key=package.manifest.processor,
            processor_version=package.manifest.processor_version,
            queue={
                "name": DEFAULT_QUEUE_NAME,
                "producer": config_producer,
                "job": BATCH_WORKER_FUNCTION,
            },
            migration=migration_head(),
            resource_sha256=digests,
            manifest_sha256=manifest_sha256,
            staging=staging,
        )
    except Exception as failure:
        emit(problem=type(failure).__name__, imported_origin=origin)


main()
"""


def role_run_command(
    role: str,
    *,
    candidate: RoleCandidate | None = None,
    transport: RoleTransport | None = None,
    env_file: Path | None = None,
) -> list[str]:
    """The argv that runs one role probe inside its candidate image.

    The command carries **no mount**: no checkout, no source tree and no test
    directory. The probe runs under the image's **role interpreter** (the venv its
    entrypoint uses) with ``-I``, so the image's working directory cannot become
    an import root while the installed distribution stays importable — the same
    reason the wheel probe names its interpreter explicitly. The last argument
    makes the probe re-exec the image's base interpreter as the containment
    control: it must not import ``mkobi`` at all. ``--entrypoint`` replaces the
    image entrypoint so the API and the worker are probed by the same code, and
    the role and the image reference are validated before either becomes an argv
    token.

    A candidate that carries a ``container`` identity gets ``--name`` and the
    ownership ``--label`` pairs, so the container this command starts can be
    found, proved owned and stopped after a client timeout.
    """
    surface = transport if transport is not None else RoleTransport()
    image = candidate.image if candidate is not None else f"mkobi-{role}"
    if role not in ROLES:
        raise ReleaseCheckError(
            f"unknown role: {role!r}; expected one of {', '.join(ROLES)}"
        )
    if not _IMAGE_REFERENCE.match(image):
        raise ReleaseCheckError(f"not a container image reference: {image!r}")
    if surface.timeout_s <= 0:
        raise ReleaseCheckError("the role probe needs a positive timeout")
    ownership = candidate.container if candidate is not None else None
    if ownership is not None and ownership.role != role:
        raise ReleaseCheckError("the container ownership names another role")
    identity: list[str] = []
    if ownership is not None:
        identity = ["--name", ownership.name]
        for key, value in ownership.labels().items():
            identity.extend(("--label", f"{key}={value}"))
    checkout = candidate.checkout if candidate is not None else ""
    staging_root = (
        candidate.staging_root if candidate is not None else PINNED_STAGING_ROOT
    )
    staging_source = candidate.staging_source if candidate is not None else ""
    mount: list[str] = []
    if staging_source:
        # Only the owned staging source is mounted, at the configured staging
        # root. No checkout and nothing else is ever added to a role container.
        if not os.path.isabs(staging_source) and not _OWNED_VOLUME.match(
            staging_source
        ):
            raise ReleaseCheckError(
                f"the staging source must be an absolute directory or a named volume: {staging_source!r}"
            )
        mount = [
            "--mount",
            f"type={'bind' if os.path.isabs(staging_source) else 'volume'},"
            f"source={staging_source},target={staging_root}",
        ]
    environment = role_environment(
        candidate or RoleCandidate(role=role, image=image), staging_root, env_file
    )
    return [
        surface.docker,
        "run",
        "--rm",
        *identity,
        "--network",
        surface.network,
        *mount,
        *environment,
        "--entrypoint",
        ROLE_INTERPRETER,
        image,
        "-I",
        "-c",
        ROLE_SCRIPT,
        role,
        checkout,
        BASE_INTERPRETER,
    ]


# The only variables a role probe may be handed. Everything else inherits from
# the caller and could silently replace the deployment's values. These are the
# **non-secret** coordinates: they travel as ``--env`` pairs, which are visible
# in ``ps`` and therefore must never carry a credential.
ROLE_ENVIRONMENT_KEYS: Final[tuple[str, ...]] = (
    UPLOAD_TEMP_DIR_ENV,
    RELEASE_ARTIFACT_ID_ENV,
    "MKOBI_RELEASE_ARTIFACT_SHA256",
    "MKOBI_STAGING_RUN_ID",
    "MKOBI_STAGING_CHALLENGE",
    "DATABASE__HOST",
    "DATABASE__PORT",
    "DATABASE__DBNAME",
    "DATABASE__USER",
)

# Secret variables. They are accepted by the same allow-list but are **never**
# placed in argv: an operator-owned ``--env-file`` carries them, and Docker reads
# that file itself, so no secret value ever appears on a command line, in the
# comparison document or in the logs.
ROLE_SECRET_KEYS: Final[tuple[str, ...]] = ("DATABASE__PASSWORD",)


def read_credential_environment(path: Path) -> dict[str, str]:
    """Parse a role credential file and keep only the approved keys.

    Docker's ``--env-file`` consumes **every** entry, so a file that named a
    database coordinate, a shell/runtime variable or an unrelated key would
    silently replace the probe's environment. The file is therefore parsed here
    rather than merely stat'd:

    * the only accepted keys are the approved :data:`ROLE_SECRET_KEYS` — a key
      outside that set is refused;
    * every line must be a plain ``KEY=VALUE`` with a non-empty value, so a bare
      inherited key, an empty value or a value carrying ``=`` is refused;
    * a key may appear once — a duplicate would let Docker keep the last value
      and make the operator's intent ambiguous.

    Values containing ``=`` are refused **by design**, including a "quoted" value
    such as ``DATABASE__PASSWORD="p=a"``: the credential is a single opaque
    deployment secret, and refusing every ``=`` keeps one unambiguous
    ``KEY=VALUE`` parse with no quoting or escaping rules an operator could get
    subtly wrong. An operator whose password genuinely contains ``=`` must
    restart the database with a different credential rather than rely on quoting.

    Only one shape remains, so the returned mapping is exactly what the probe
    will receive; the message names the offending shape, never a value.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise ReleaseCheckError("the environment file could not be read") from error
    entries: dict[str, str] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ReleaseCheckError(
                f"the environment file line {number} is not a KEY=VALUE entry"
            )
        key, value = line.split("=", 1)
        key = key.strip()
        if key not in ROLE_SECRET_KEYS:
            raise ReleaseCheckError(
                f"the environment file may not provide {key!r}; "
                f"only {' and '.join(ROLE_SECRET_KEYS)} may appear"
            )
        if not value:
            raise ReleaseCheckError(f"the environment file gives {key} no value")
        if "=" in value:
            raise ReleaseCheckError(
                f"the environment file value for {key} is not usable"
            )
        if key in entries:
            raise ReleaseCheckError(
                f"the environment file repeats {key} (duplicate credential)"
            )
        entries[key] = value
    if not entries:
        raise ReleaseCheckError(
            "the environment file must supply a value for one of the approved keys"
        )
    return entries


def validate_env_file(path: Path, *, report_root: Path | None = None) -> Path:
    """Require an operator-owned secret file that holds only approved keys.

    The file must exist, be a regular file, be readable only by its owner
    (``0o600``), and lie outside the evidence tree the run writes — a secret that
    landed next to the published report would be published with it. Its **bytes**
    are then parsed by :func:`read_credential_environment`, so a database
    override, a shell variable, a duplicate credential or a bare key is refused
    before Docker ever sees the file. Only the **path** is later handed to
    Docker, and a path is not a secret.
    """
    resolved = path.resolve()
    if not resolved.is_file():
        raise ReleaseCheckError("the environment file does not exist")
    mode = stat.S_IMODE(resolved.stat().st_mode)
    if mode != 0o600:
        raise ReleaseCheckError(
            f"the environment file must be mode 0600, found {mode:04o}"
        )
    if report_root is not None:
        root = report_root.resolve()
        if resolved == root or root in resolved.parents:
            raise ReleaseCheckError(
                "the environment file must not live in the evidence tree"
            )
    read_credential_environment(resolved)
    return resolved


def credential_snapshot(source: Path) -> Path:
    """Copy the validated credential into a private, immutable per-run snapshot.

    The preflight parses the operator's file to refuse it, but Docker must
    consume the *same* bytes that passed, so the run reads and validates the
    file **once more** here and writes the canonical ``KEY=VALUE`` bytes into a
    private directory (mode ``0700``, file mode ``0600``) outside the operator's
    tree. Both role commands are handed this snapshot's path, never the
    operator's path and never a value; the run removes the directory once both
    probes have settled.
    """
    entries = read_credential_environment(source)
    directory = Path(tempfile.mkdtemp(prefix="mkobi-credentials-"))
    try:
        directory.chmod(0o700)
        snapshot = directory / "role.env"
        snapshot.write_text(
            "".join(f"{key}={value}\n" for key, value in entries.items()),
            encoding="utf-8",
        )
        snapshot.chmod(0o600)
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return snapshot


def remove_credential_snapshot(snapshot: Path) -> None:
    """Remove a private snapshot and its directory; never the operator's file."""
    shutil.rmtree(snapshot.parent, ignore_errors=True)


def role_environment(
    candidate: RoleCandidate,
    staging_root: str,
    env_file: Path | None = None,
) -> list[str]:
    """The non-secret ``--env`` pairs and, when given, the secret ``--env-file``.

    The probe runs outside the service entrypoint, so it must be told what the
    deployment tells the service: the shared staging root, the candidate's
    artifact identity and the database coordinates that let it read the observed
    migration head. Coordinates are non-secret and travel as ``--env`` pairs.

    A **secret** never travels this way. Every ``DATABASE__PASSWORD`` in
    ``database_environment`` is routed through ``env_file``, whose validated path
    is passed as ``--env-file``; Docker reads the values itself, so argv, the
    comparison document and the logs carry the path only. A secret offered
    without an env file is refused rather than leaked onto a command line, and a
    key outside the allow-lists is refused outright.
    """
    pairs: list[tuple[str, str]] = [(UPLOAD_TEMP_DIR_ENV, staging_root)]
    if candidate.artifact_id:
        pairs.append((RELEASE_ARTIFACT_ID_ENV, candidate.artifact_id))
    if candidate.artifact_sha256:
        pairs.append(("MKOBI_RELEASE_ARTIFACT_SHA256", candidate.artifact_sha256))
    if candidate.staging_run_id:
        pairs.append(("MKOBI_STAGING_RUN_ID", candidate.staging_run_id))
    if candidate.staging_challenge:
        pairs.append(("MKOBI_STAGING_CHALLENGE", candidate.staging_challenge))
    secrets: list[str] = []
    for key, value in candidate.database_environment.items():
        if not value:
            continue
        if key in ROLE_SECRET_KEYS:
            secrets.append(key)
            continue
        if key not in ROLE_ENVIRONMENT_KEYS:
            raise ReleaseCheckError(f"the role probe may not receive {key!r}")
        pairs.append((key, value))
    if secrets and env_file is None:
        raise ReleaseCheckError(
            "a role probe credential requires an operator-owned environment file"
        )
    argv: list[str] = []
    for key, value in pairs:
        if key not in ROLE_ENVIRONMENT_KEYS:
            raise ReleaseCheckError(f"the role probe may not receive {key!r}")
        argv.extend(("--env", f"{key}={value}"))
    if env_file is not None:
        argv.extend(("--env-file", str(env_file)))
    return argv


def _role_facts(result: SubprocessResult) -> dict[str, object] | None:
    """The JSON object a role probe printed, or ``None`` when it printed none."""
    for line in result.stdout.splitlines():
        if line.startswith(ROLE_MARKER):
            parsed: object = json.loads(line[len(ROLE_MARKER) :])
            if isinstance(parsed, dict):
                return {str(key): value for key, value in parsed.items()}
    return None


def _sanitize_role_report(
    report: dict[str, object], *roots: Path | None
) -> dict[str, object]:
    """Apply the shared sanitiser to every string leaf of a role report.

    The same idempotent pass the release report uses, so a role report can never
    carry a local location — not even the checkout it compared itself with.
    """
    owned = tuple(root for root in roots if root is not None)
    cleaned = sanitize_text(serialize_report(report), *owned)
    parsed: dict[str, object] = json.loads(cleaned)
    return parsed


@dataclass(frozen=True)
class RoleProbe:
    """The facts one role's probe reported, plus its containment verdict."""

    role: str
    report: Mapping[str, object]
    containment_ok: bool


def probe_role(
    candidate: RoleCandidate | None = None,
    *,
    transport: RoleTransport | None = None,
    runner: Callable[..., SubprocessResult] | None = None,
    env_file: Path | None = None,
) -> RoleProbe:
    """Run one role probe, bounded, offline and with no checkout mount.

    The probe reports every parity fact and, in the same bounded run, whether the
    image's base interpreter can import ``mkobi``; the latter is the containment
    control. The whole run is one command, so one deadline covers the role
    evidence and the control. The report is sanitised before it leaves here.
    """
    surface = transport if transport is not None else RoleTransport()
    probe = (
        candidate
        if candidate is not None
        else RoleCandidate(role=API_ROLE, image="mkobi-api")
    )
    command = role_run_command(
        probe.role, candidate=probe, transport=surface, env_file=env_file
    )
    execute = runner if runner is not None else run_subprocess
    result = execute(
        command,
        timeout_s=surface.timeout_s,
        environment=guard_environment({}),
        # The probe environment is the one the role command states, never the
        # caller's: an inherited ``UPLOAD__TEMP_DIR`` would silently replace the
        # deployment staging root the command passes (Docker keeps the last).
        cwd=Path.cwd(),
    )
    facts = _role_facts(result)
    if facts is None:
        return RoleProbe(role=probe.role, report={}, containment_ok=False)
    facts["role"] = probe.role
    facts["checkout"] = probe.checkout
    return RoleProbe(
        role=probe.role,
        report=_sanitize_role_report(
            facts, Path(probe.checkout) if probe.checkout else None
        ),
        containment_ok=not str(facts.get("containment_problem", "")),
    )


def collect_role_evidence(
    candidate: RoleCandidate | None = None,
    *,
    transport: RoleTransport | None = None,
    runner: Callable[..., SubprocessResult] | None = None,
    env_file: Path | None = None,
) -> dict[str, object]:
    """Run one role probe and return its sanitised report.

    The probe runs bounded and offline, with no checkout mount. A probe that
    printed no evidence — a crash, a timeout, a container refusal — raises a
    typed :class:`ReleaseCheckError` naming the role, never the captured output,
    so no image path or credential reaches the caller.
    """
    surface = transport if transport is not None else RoleTransport()
    probe = (
        candidate
        if candidate is not None
        else RoleCandidate(role=API_ROLE, image="mkobi-api")
    )
    result = probe_role(probe, transport=surface, runner=runner, env_file=env_file)
    if not result.report:
        raise ReleaseCheckError(
            f"the {probe.role} role probe reported no evidence; "
            "the role interpreter did not load the package"
        )
    return {**result.report, "containment": result.containment_ok}


# --- Role parity --------------------------------------------------------------


def _mapping(value: object) -> dict[str, object]:
    """A typed copy of a report mapping, or an empty one."""
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _boolean(value: object) -> bool:
    return value is True


def role_source_is_unshadowed(report: Mapping[str, object]) -> bool:
    """True when the role imported its image's package, not a host checkout.

    Three facts must agree: the probe found no shadowing problem, it reported
    no ``sys.path`` entry under the checkout, and the import origin is not under
    it either. With no checkout (the container run) the checkout is empty, so
    only the problem and the baked-source declaration are judged; a *host*
    checkout is never acceptable, so the rule is still a refusal when one is
    declared.
    """
    checkout = str(report.get("checkout", ""))
    origin = str(report.get("imported_origin", ""))
    entries = report.get("sys_path_entries")
    if not isinstance(entries, list):
        return False
    if any(str(entry) for entry in entries):
        return False
    if report.get("problem"):
        return False
    if not origin:
        return False
    if checkout and (origin == checkout or origin.startswith(checkout + os.sep)):
        return False
    return True


def role_baked_source_ok(
    report: Mapping[str, object], manifest: Mapping[str, object]
) -> bool:
    """True when the source the image bakes is the declared, allowed pin.

    ``editable`` images bake the source tree and declare the component they bake
    (``src``); ``wheel`` images report ``site-packages`` because that is where an
    installed distribution lives, not a source tree. Any other combination is
    refused, so an undeclared source tree cannot pass as an installed release.
    """
    declared = report.get("baked_source")
    if not isinstance(declared, list) or not declared:
        return False
    allowed = str(manifest.get("baked_source", ""))
    mode = manifest.get("editor_mode")
    if mode == EDITABLE_IMAGE_MODE:
        return allowed in BAKED_SOURCE_PINS and all(
            str(entry) in BAKED_SOURCE_PINS for entry in declared
        )
    if mode == WHEEL_IMAGE_MODE:
        return allowed == "" and declared == [WHEEL_IMPORT_ROOT]
    return False


def _role_digests(report: Mapping[str, object]) -> dict[str, object]:
    """The resource digests a role reported, under either report shape."""
    return _mapping(report.get("resource_sha256")) or _mapping(report.get("sha256"))


def _check_identity(
    report: Mapping[str, object], manifest: Mapping[str, object]
) -> RoleParityFailure | None:
    """The artefact identity the role carries must be the candidate's."""
    identity = _mapping(report.get("artifact_identity"))
    if (
        str(identity.get("artifact_id", "")) != str(manifest["artifact_id"])
        or str(identity.get("sha256", "")) != str(manifest["sha256"])
        or str(identity.get("version", "")) != str(manifest["version"])
        or str(report.get("distribution_version", "")) != str(manifest["version"])
    ):
        return RoleParityFailure.ARTIFACT_MISMATCH
    return None


def _check_queue(
    report: Mapping[str, object], manifest: Mapping[str, object]
) -> RoleParityFailure | None:
    """The producer and the consumer must name the same pinned queue and job."""
    queue = _mapping(report.get("queue"))
    if (
        str(queue.get("name", "")) != str(manifest["queue"])
        or str(queue.get("producer", "")) != str(manifest["queue"])
        or str(queue.get("job", "")) != PINNED_QUEUE_JOB
    ):
        return RoleParityFailure.QUEUE_MISMATCH
    return None


def _check_migration(
    report: Mapping[str, object], manifest: Mapping[str, object]
) -> RoleParityFailure | None:
    """The Alembic head the role reports must be the pinned, reachable revision."""
    migration = _mapping(report.get("migration"))
    if not _boolean(migration.get("reachable")):
        return RoleParityFailure.MIGRATION_MISMATCH
    if str(migration.get("head", "")) != str(manifest["migration_head"]):
        return RoleParityFailure.MIGRATION_MISMATCH
    return None


def _check_artefact(
    report: Mapping[str, object], manifest: Mapping[str, object]
) -> RoleParityFailure | None:
    """Processor, staging handshake and resource digests of one role.

    The declared resource files are compared name by name with the isolated
    wheel report, and the manifest file itself with its own declared digest: the
    manifest does not list itself among its resources, so a single digest map
    would always disagree on that one entry.

    The processor is compared as the whole verified triple -- declared key,
    declared version and the callable the registration resolved -- so a role that
    reports a stale callable for the right registration, or the right callable
    under a different registration, is still a mismatch.
    """
    for name in ("processor", "processor_key", "processor_version"):
        if str(report.get(name, "")) != str(manifest.get(name, "")):
            return RoleParityFailure.PROCESSOR_MISMATCH
    staging = _mapping(report.get("staging"))
    if not _boolean(staging.get("ok")):
        return RoleParityFailure.STAGING_MISMATCH
    # A plain "ok" is not proof of a handoff: each role must report the verdict
    # only the shared challenge exchange produces.
    role = str(report.get("role", ""))
    if str(staging.get("detail", "")) != STAGING_HANDOFF_VERDICTS.get(role):
        return RoleParityFailure.STAGING_HANDOFF_MISSING
    digests = _role_digests(report)
    declared = _mapping(manifest.get("wheel_sha256s"))
    if any(
        str(digests.get(name, "")) != str(declared.get(name, "")) for name in declared
    ):
        return RoleParityFailure.MANIFEST_MISMATCH
    expected_manifest = str(manifest.get("manifest_sha256", ""))
    reported_manifest = str(report.get("manifest_sha256", ""))
    if expected_manifest and reported_manifest != expected_manifest:
        return RoleParityFailure.MANIFEST_MISMATCH
    return None


def _role_checks(
    report: Mapping[str, object], manifest: Mapping[str, object]
) -> list[RoleParityFailure]:
    """Every reason one role report disagrees with the candidate manifest."""
    checks = ()
    if not role_source_is_unshadowed(report) or not role_baked_source_ok(
        report, manifest
    ):
        checks = (RoleParityFailure.SOURCE_SHADOWED,)
    elif report.get("problem"):
        checks = (RoleParityFailure.SOURCE_SHADOWED,)
    failures = [
        failure
        for failure in (
            *checks,
            _check_identity(report, manifest),
            _check_queue(report, manifest),
            _check_migration(report, manifest),
            _check_artefact(report, manifest),
        )
        if failure is not None
    ]
    probe = _mapping(report.get("import_probe"))
    if probe and (probe.get("problems") or not _boolean(probe.get("version_visible"))):
        failures.append(RoleParityFailure.MANIFEST_MISMATCH)
    return failures


def _parity_view(report: Mapping[str, object]) -> dict[str, object]:
    """The publishable subset of a role report, with no source path in it.

    The queue is both the name the role reports and the pinned producer it must
    name, so the view carries the producer explicitly: a report that omits it is
    indistinguishable from one whose producer disagrees.
    """
    queue = _mapping(report.get("queue"))
    return {
        "artifact_identity": _mapping(report.get("artifact_identity")),
        "baked_source": [str(entry) for entry in report.get("baked_source") or ()],
        "distribution_version": str(report.get("distribution_version", "")),
        "imported_origin": "image" if role_source_is_unshadowed(report) else "source",
        "processor": str(report.get("processor", "")),
        "processor_key": str(report.get("processor_key", "")),
        "processor_version": report.get("processor_version"),
        "queue": {
            "name": str(queue.get("name", "")),
            "producer": str(queue.get("producer", queue.get("name", ""))),
            "job": str(queue.get("job", "")),
        },
        "migration": _mapping(report.get("migration")),
        "staging": _mapping(report.get("staging")),
        "sha256": _role_digests(report),
        "role": str(report.get("role", "")),
    }


def _manifest_identity(manifest: Mapping[str, object]) -> dict[str, object]:
    """The candidate identity both roles must agree with, as reported."""
    return {
        "artifact_id": str(manifest["artifact_id"]),
        "sha256": str(manifest["sha256"]),
        "version": str(manifest["version"]),
        "distribution": f"mkobi=={manifest['version']}",
    }


def compare_role_reports(
    api: Mapping[str, object] | None,
    worker: Mapping[str, object] | None,
    manifest: Mapping[str, object],
) -> dict[str, object]:
    """Judge two role reports against the manifest, the wheel and each other.

    The verdict is ``{"ok": bool, "reasons": [stable codes], "evidence": {...}}``.
    The evidence is a publishable subset: identities, statuses and failure
    codes, never a credential or a source path. The comparison is symmetric:
    the API and the worker must report the same fact wherever they both report
    one, and each must agree with the manifest.
    """
    for key in ROLE_PARITY_FIELDS:
        if key not in manifest:
            raise ReleaseCheckError(
                f"the candidate manifest omits the required field {key!r}"
            )
    identity = _manifest_identity(manifest)
    reasons: list[RoleParityFailure] = []
    if api is None or worker is None:
        reasons.append(RoleParityFailure.MISSING)
    checks = [report for report in (api, worker) if report is not None]
    for report in checks:
        for failure in _role_checks(report, manifest):
            if failure not in reasons:
                reasons.append(failure)
    if len(checks) == 2:
        left, right = _parity_view(checks[0]), _parity_view(checks[1])
        for key in (
            "artifact_identity",
            "baked_source",
            "distribution_version",
            "processor",
            "processor_key",
            "processor_version",
            "queue",
            "migration",
            "sha256",
        ):
            if left.get(key) != right.get(key):
                failure = {
                    "artifact_identity": RoleParityFailure.ARTIFACT_MISMATCH,
                    "distribution_version": RoleParityFailure.ARTIFACT_MISMATCH,
                    "processor": RoleParityFailure.PROCESSOR_MISMATCH,
                    "processor_key": RoleParityFailure.PROCESSOR_MISMATCH,
                    "processor_version": RoleParityFailure.PROCESSOR_MISMATCH,
                    "queue": RoleParityFailure.QUEUE_MISMATCH,
                    "migration": RoleParityFailure.MIGRATION_MISMATCH,
                    "baked_source": RoleParityFailure.SOURCE_SHADOWED,
                    "sha256": RoleParityFailure.MANIFEST_MISMATCH,
                }[key]
                if failure not in reasons:
                    reasons.append(failure)
        # Each role must have taken part in the shared challenge exchange; the two
        # verdicts are role-specific by design and are not compared to each other.
        for role, report in ((API_ROLE, left), (WORKER_ROLE, right)):
            staging = _mapping(report["staging"])
            if str(staging.get("detail", "")) != STAGING_HANDOFF_VERDICTS[role]:
                if RoleParityFailure.STAGING_HANDOFF_MISSING not in reasons:
                    reasons.append(RoleParityFailure.STAGING_HANDOFF_MISSING)
    evidence: dict[str, object] = {"identity": identity}
    for role, report in ((API_ROLE, api), (WORKER_ROLE, worker)):
        if report is not None:
            evidence[role] = _parity_view(report)
    return {
        "ok": not reasons,
        "reasons": [reason.value for reason in reasons],
        "evidence": evidence,
    }


def _validate_processor_registration(
    processor: str, processor_key: str, processor_version: int
) -> None:
    """Refuse a manifest that does not state a whole processor registration.

    The triple is what every role is judged against, so a manifest missing any part
    of it -- as every pre-registration fixture and 045/046-era document is -- must
    be refused here rather than silently compared as an empty string.
    """
    if not processor.strip():
        raise ReleaseCheckError(
            "the candidate manifest states no resolved processor callable"
        )
    if not _PROCESSOR_KEY.match(processor_key.strip()):
        raise ReleaseCheckError(
            f"the candidate manifest's processor key is not a registration name: {processor_key!r}"
        )
    if (
        isinstance(processor_version, bool)
        or not isinstance(processor_version, int)
        or processor_version < 1
    ):
        raise ReleaseCheckError(
            f"the candidate manifest's processor version must be a positive int: {processor_version!r}"
        )


def role_manifest(
    *,
    artifact_id: str,
    sha256: str,
    processor: str,
    editor_mode: str,
    api_image: str,
    worker_image: str,
    timeout_s: float,
    processor_key: str = "",
    processor_version: int = 0,
    wheel_sha256s: Mapping[str, str] | None = None,
    manifest_sha256: str = "",
) -> dict[str, object]:
    """The explicit candidate manifest the role reports are judged against.

    The queue and the migration head are the harness's pinned values, not
    arguments: a manifest that could state a different queue would be able to
    bless the very drift the parity check reports. A digest must be a full
    SHA-256 and the editor mode must be one of the two documented image shapes.

    ``processor`` is the callable the verified registration resolved, and
    ``processor_key``/``processor_version`` are that registration itself. The
    whole triple is compared against each role, so a role that resolves another
    callable -- or declares another registration -- for the same candidate fails.

    ``wheel_sha256s`` and ``manifest_sha256`` come from the accepted installed
    report, so the parity command never needs a hand-edited digest map.
    """
    if len(sha256) != 64 or any(
        character not in "0123456789abcdef" for character in sha256.lower()
    ):
        raise ReleaseCheckError(
            "the candidate sha256 must be 64 hexadecimal characters"
        )
    if editor_mode not in IMAGE_MODES:
        raise ReleaseCheckError(
            f"unknown editor mode: {editor_mode!r}; expected one of {', '.join(IMAGE_MODES)}"
        )
    if timeout_s <= 0:
        raise ReleaseCheckError("the role run needs a positive timeout")
    if not artifact_id.strip():
        raise ReleaseCheckError("a pinned artifact id is required")
    _validate_processor_registration(processor, processor_key, processor_version)
    for image in (api_image, worker_image):
        if not _IMAGE_REFERENCE.match(image):
            raise ReleaseCheckError(f"not a container image reference: {image!r}")
        _require_immutable_image(image)
    digests = {str(name): str(value) for name, value in (wheel_sha256s or {}).items()}
    for name, digest in digests.items():
        if len(digest) != 64 or any(
            character not in "0123456789abcdef" for character in digest.lower()
        ):
            raise ReleaseCheckError(
                f"the resource digest for {name!r} is not a SHA-256"
            )
    if manifest_sha256 and len(manifest_sha256) != 64:
        raise ReleaseCheckError("the manifest digest must be a full SHA-256")
    return {
        "artifact_id": artifact_id.strip(),
        "sha256": sha256.lower(),
        "version": PINNED_DISTRIBUTION_VERSION,
        "processor": processor,
        "processor_key": processor_key,
        "processor_version": processor_version,
        "queue": PINNED_QUEUE,
        "migration_head": PINNED_MIGRATION_HEAD,
        "editor_mode": editor_mode,
        "baked_source": BAKED_SOURCE_PINS[0]
        if editor_mode == EDITABLE_IMAGE_MODE
        else "",
        "wheel_sha256s": digests,
        "manifest_sha256": manifest_sha256.lower(),
        "api_image": api_image,
        "network": RoleTransport().network,
        "worker_image": worker_image,
        "role_timeout_s": timeout_s,
    }


# A digest-pinned image is a whole reference whose tail is ``@sha256:<64 hex>``:
# a registry path, an optional name and an optional ``:tag``, then the algorithm
# and digest. Docker accepts ``name:tag@sha256:...`` — the digest is what pulls —
# and refuses a ``:tag`` *after* the digest, so that shape is not immutable
# either. A bare tag cannot pin anything at all.
_DIGEST_IMAGE = re.compile(
    r"^(?:[A-Za-z0-9][A-Za-z0-9._-]*(?::[0-9]+)?/)*"
    r"[A-Za-z0-9][A-Za-z0-9._-]*(?::[A-Za-z0-9][A-Za-z0-9._-]{0,127})?"
    r"@sha256:[0-9a-f]{64}$"
)


def _is_immutable_image(image: str) -> bool:
    """True only for a whole, digest-pinned image reference.

    The reference must be well-formed for Docker and end with exactly one
    ``@sha256:<64 lowercase hex>``. Docker's own ``name:tag@sha256:<digest>`` form
    is immutable — the digest is what pulls — while a bare tag, a short or non-hex
    digest, a tag after the digest, or an empty reference is not.
    """
    return bool(image and _IMAGE_REFERENCE.match(image) and _DIGEST_IMAGE.match(image))


def _require_immutable_image(image: str) -> None:
    """Refuse a role image that is a tag rather than a digest."""
    if not _is_immutable_image(image):
        raise ReleaseCheckError(
            f"the role image must be pinned by digest, not a mutable tag: {image!r}"
        )


# A local image content id: exactly ``sha256:`` and 64 lowercase hex digits. It is
# what a local-only build has instead of a registry ``RepoDigest``, and it is as
# immutable as that digest: the id is the config content hash, not a tag.
_CONTENT_ID = re.compile(r"^sha256:[0-9a-f]{64}$")


def is_recorded_image_identity(image: str) -> bool:
    """True only for an identity that names the derived image's exact content.

    Two forms are accepted, and nothing else:

    * a full digest-pinned Docker reference — ``name@sha256:<64 hex>`` or
      ``name:tag@sha256:<64 hex>`` — the registry ``RepoDigest``; and
    * the local content id ``sha256:<64 hex>`` — what a local-only build reports
      when no digest was ever pushed.

    A bare tag (``mkobi-tools:latest``) is mutable and is refused, as is a short,
    upper-case or non-hex digest. The upstream ``python`` base digest is a valid
    *reference* but not a valid identity for this command: it carries no
    ``/app/.venv``. That is a documentation/build fact, checked by the bootstrap
    itself reaching the preflight under ``--network none``.
    """
    return bool(image) and (
        bool(_CONTENT_ID.match(image)) or _is_immutable_image(image)
    )


def role_commands(
    manifest: Mapping[str, object],
    candidates: Mapping[str, RoleCandidate] | None = None,
    env_file: Path | None = None,
) -> dict[str, list[str]]:
    """The two exact commands Codex runs, one per role, with no checkout mount.

    The probe joins the deployment's own network, which is how it reads the
    observed migration head from the database the service uses; it still mounts
    nothing and carries no credential value. When ``candidates`` supplies a bound
    candidate per role (the parity command's own, validated contract), both
    commands use exactly those candidates' database, staging and artifact values
    instead of the manifest's bare image names. A credential reaches the probe
    only through ``--env-file``, whose path — not a secret — is what appears here.
    """
    surface = RoleTransport(
        network=str(manifest.get("network", RoleTransport().network)),
        timeout_s=float(str(manifest["role_timeout_s"])),
    )
    bound = candidates or {}
    return {
        role: role_run_command(
            role,
            candidate=bound.get(role)
            or RoleCandidate(role=role, image=str(manifest[f"{role}_image"])),
            transport=surface,
            env_file=env_file,
        )
        for role in ROLES
    }


def guard_interpreters(installed: Path) -> list[Path]:
    """Interpreters that prove the source tree is unreachable, in order.

    The installed venv is probed first: it must import ``mkobi`` from its own
    ``site-packages``. The base interpreter is the containment control — it
    must *not* be able to import ``mkobi`` at all, so installing the wheel can
    never make the package visible outside its venv. The environment is also
    cleared of ``PYTHONPATH`` because a venv interpreter keeps an inherited
    value even under ``-I``.
    """
    return [installed / "bin" / "python", Path(BASE_INTERPRETER)]


def prepare_workspace(workspace: Path, repository_root: Path) -> Path:
    """Copy the candidate into a synthetic workspace outside the checkout."""
    if workspace.exists() and any(workspace.iterdir()):
        raise ReleaseCheckError("workspace is not empty")
    (workspace / "src").mkdir(parents=True, exist_ok=True)
    # ``uv.lock`` travels with the candidate: the build and install resolve
    # through the lock and the wheelhouse, never through an index.
    for name in ("pyproject.toml", "README.md", LOCK_FILE_NAME):
        source = repository_root / name
        if source.is_file():
            shutil.copy2(source, workspace / name)
    shutil.copytree(
        repository_root / "src" / "mkobi",
        workspace / "src" / "mkobi",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    return workspace


def synthetic_csv_bytes(rows: int = 3) -> bytes:
    """A tiny Theiss-shaped CSV; synthetic values, never a real export."""
    header = (
        "Competitor,researchDate,targetAudience,articleLevel4Name_clean,"
        "advertiserName_clean,brandName_clean,RtgPerSum,StandRtgPerSum,"
        "SalesRtgPerSum,StandSalesRtgPerSum,adStandardDuration,adTypeName,"
        "adDistributionTypeName,adPrimeTimeStatusName,adPositionTypeName,"
        "tvCompanyName\n"
    )
    lines = [
        f"yes,2026-01-{index + 1:02d},Adults 18+,Cat A,Adv {index},Brand {index},"
        "1,2,3,4,20,Spot,D,Prime,Mid,Channel (HD)\n"
        for index in range(rows)
    ]
    return (header + "".join(lines)).encode("utf-8")


def synthetic_member_bytes(name: str) -> bytes:
    """The synthetic member matching a pinned upload name."""
    if name.endswith(".gz"):
        return gzip.compress(synthetic_csv_bytes(), mtime=0)
    return synthetic_csv_bytes()


def stage_evidence(
    stage: ReleaseStage,
    *,
    ok: bool,
    started: float,
    detail: str = "",
    repository_root: Path | None = None,
    **facts: object,
) -> dict[str, object]:
    """One report stage: name, status, duration, sanitised detail and facts.

    The detail is sanitised here and the whole report once more at the end;
    both passes share one idempotent sanitiser, so neither can double-mark.
    """
    return {
        "name": stage.value,
        "status": "ok" if ok else "failed",
        "duration_s": round(time.monotonic() - started, 3),
        "detail": sanitize_text(detail, repository_root) if detail else "",
        **facts,
    }


def run_subprocess(
    parts: Sequence[str],
    *,
    timeout_s: float,
    environment: Mapping[str, str],
    cwd: Path,
) -> SubprocessResult:
    """Run one bounded command with no stdin, so a prompt cannot hang the run."""
    try:
        completed = subprocess.run(  # noqa: S603 - fixed argv built by this module
            parts,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            cwd=cwd,
            env=dict(environment),
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as expired:
        return SubprocessResult(
            returncode=124,
            stdout=_as_text(expired.stdout),
            stderr=_as_text(expired.stderr) or f"no output within {timeout_s}s",
            timed_out=True,
        )
    except FileNotFoundError as error:
        return SubprocessResult(
            returncode=127, stdout="", stderr=str(error), timed_out=False
        )
    return SubprocessResult(
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
        timed_out=False,
    )


# --- The offline bootstrap command -------------------------------------------


def _bootstrap_mount(kind: str, source: Path, target: str, *, read_only: bool) -> str:
    """One ``--mount`` specification; only the evidence root is writable."""
    parts = [f"type={kind}", f"source={source}", f"target={target}"]
    if read_only:
        parts.append("readonly=true")
    return ",".join(parts)


def _bootstrap_environment() -> dict[str, str]:
    """The non-secret variables the in-container entry needs.

    Only the checkout's **in-container** target travels: it is where the read-only
    bind mount puts the tree, so it makes ``tests.dashboard_packages`` importable
    without an installed package. The host path is never exported — inside the
    container it does not exist, and setting ``PYTHONPATH`` to it would silently
    rely on the workdir being the import root for the import to succeed. No
    credential is read from the caller and none is echoed.
    """
    return {
        "PYTHONPATH": BOOTSTRAP_WORKDIR,
        # The interpreter must not try to write bytecode next to read-only
        # source, and must not buffer the document past its own exit.
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
    }


def _bootstrap_invocation_token() -> str:
    """A fresh ownership token for one invocation of the bootstrap statement."""
    return secrets.token_hex(BOOTSTRAP_OWNER_TOKEN_CHARS // 2)


def _bootstrap_slug(artifact_id: str) -> str:
    """The artifact id as a container-name fragment, bounded to the name budget."""
    slug = re.sub(r"[^A-Za-z0-9_.-]", "-", artifact_id.strip()).strip("-.")
    if not slug:
        raise ReleaseCheckError("a pinned artifact id is required")
    budget = (
        BOOTSTRAP_CONTAINER_NAME_MAX
        - len(BOOTSTRAP_CONTAINER_PREFIX)
        - len(BOOTSTRAP_OWNER_SEPARATOR)
        - BOOTSTRAP_OWNER_TOKEN_CHARS
    )
    return slug[:budget].rstrip("-.")


def bootstrap_container_name(artifact_id: str, *, invocation: str = "") -> str:
    """The per-invocation container name, derived from the artifact id and a token.

    ``docker run --rm`` removes the container when the *daemon* sees it stop. A
    bounded client that is signalled at its deadline can leave the container
    running, so the container carries a name this invocation can compute; its
    settle then finds it after the client is gone.

    The name is ``<prefix><artifact slug>.inv-<token>``: the artifact part makes a
    leftover findable by the artifact an operator is running, the token makes it
    findable by **one invocation**. Two runs of the same artifact — in parallel, or
    one after another — therefore never share a name, so neither can settle the
    other's container, and a name conflict can only be with a foreign holder,
    which the settle then leaves alone.

    ``invocation`` pins the token, so the documented command and its producer agree
    on one name; a caller that omits it gets a fresh one.
    """
    token = invocation or _bootstrap_invocation_token()
    if not re.fullmatch(rf"[0-9a-f]{{{BOOTSTRAP_OWNER_TOKEN_CHARS}}}", token):
        raise ReleaseCheckError(
            f"the bootstrap invocation token must be {BOOTSTRAP_OWNER_TOKEN_CHARS} "
            f"lower-case hex characters, not {token!r}"
        )
    return (
        f"{BOOTSTRAP_CONTAINER_PREFIX}{_bootstrap_slug(artifact_id)}"
        f"{BOOTSTRAP_OWNER_SEPARATOR}{token}"
    )


def bootstrap_command(
    *,
    image: str,
    checkout: Path,
    wheelhouse: Path,
    evidence: Path,
    artifact_id: str,
    uid: int,
    gid: int,
    dry_run: bool = False,
    lock_target: str = "",
    name: str = "",
    timeout_s: float = BOOTSTRAP_TIMEOUT_S,
    workdir: str = BOOTSTRAP_WORKDIR,
) -> list[str]:
    """The ``docker run`` argv that reaches the typed preflight, offline.

    Every part of the defect is stated in the argv rather than left to an
    operator: the derived image pinned by its recorded immutable identity (never
    the mutable ``mkobi-tools:latest`` tag and never the upstream ``python``
    ``FROM`` digest, which carries no ``/app/.venv``), the working directory that
    makes the checkout an import root, a read-only source and wheelhouse mount,
    one writable evidence root owned by the caller, and ``--network none``.

    The three mounts are emitted in Docker's **long** form —
    ``--mount type=bind,source=<host path>,target=<container path>[,readonly=true]``
    — never the ``-v host:target:ro`` short form: a host path containing ``:``
    cannot be mis-split, and the source/target/read-only fields stay inspectable.
    The source and wheelhouse are read-only; only the evidence root is writable,
    and it is mounted at a fixed target while the in-container user is the
    caller's uid:gid, so a bind mount that Docker creates on the host stays owned
    by the operator, not by root.

    The container carries the ownership labels of **this invocation**: the marker
    plus the token its name ends with. ``docker run`` writes them only when it
    actually creates the container, so the settle proves a same-named container is
    this invocation's before it removes it, and a name conflict — where ``docker
    run`` created nothing — is visible as a name that carries neither label.

    The entry is the derived image's own interpreter running a small program, so
    the image's entrypoint (uvicorn, in this repository's image) never runs and
    the module is importable from the read-only checkout without being installed.
    ``PYTHONPATH`` is the **in-container** mount target (:data:`BOOTSTRAP_WORKDIR`),
    not the host path the caller passed: the host path does not exist inside the
    container, so exporting it would silently rely on the workdir being the import
    root. ``dry_run`` selects the preflight alone; without it the full offline
    release check runs, with the same mounts. ``lock_target`` names an in-container
    lock a rehearsal reads instead of the checkout's own.

    The argv itself carries no bound: ``--stop-timeout`` is shutdown grace, not a
    running deadline. The bound is :func:`bootstrap_shell_command`, which wraps
    this argv in GNU ``timeout`` under an owned container name; run the two
    together through :func:`run_bootstrap_shell`.
    """
    if not is_recorded_image_identity(image):
        raise ReleaseCheckError(
            "the bootstrap image must be a recorded immutable identity "
            f"(name@sha256:<64 hex> or sha256:<64 hex>), not a mutable tag: {image!r}"
        )
    if timeout_s <= 0:
        raise ReleaseCheckError("the bootstrap needs a positive timeout")
    if uid < 0 or gid < 0:
        raise ReleaseCheckError("the bootstrap needs a non-negative uid and gid")
    if not artifact_id.strip():
        raise ReleaseCheckError("a pinned artifact id is required")
    # The workdir is the container's import root and the source mount target, so
    # it must be the checkout target, never a host path or some other directory.
    if workdir != BOOTSTRAP_WORKDIR:
        raise ReleaseCheckError(
            f"the bootstrap workdir must be {BOOTSTRAP_WORKDIR}, not {workdir!r}"
        )
    for path, label in ((checkout, "checkout"), (wheelhouse, "wheelhouse")):
        if not path.is_absolute():
            raise ReleaseCheckError(
                f"the {label} must be an absolute directory: {path}"
            )

    owned_name = name or bootstrap_container_name(artifact_id)
    token = owned_name.rpartition(BOOTSTRAP_OWNER_SEPARATOR)[2]
    argv = [
        "docker",
        "run",
        "--rm",
        "--name",
        owned_name,
        "--label",
        f"{BOOTSTRAP_OWNER_LABEL}={BOOTSTRAP_OWNER_VALUE}",
        "--label",
        f"{BOOTSTRAP_INVOCATION_LABEL}={token}",
        "--network",
        "none",
        "--read-only",
        "--tmpfs",
        f"{BOOTSTRAP_TMPFS_DIR}:{BOOTSTRAP_TMPFS_OPTIONS}",
        "--user",
        f"{uid}:{gid}",
        "--workdir",
        workdir,
        "--entrypoint",
        BOOTSTRAP_ENTRY,
        "--mount",
        _bootstrap_mount(BOOTSTRAP_SOURCE_MOUNT, checkout, workdir, read_only=True),
        "--mount",
        _bootstrap_mount(
            BOOTSTRAP_SOURCE_MOUNT,
            wheelhouse,
            BOOTSTRAP_WHEELHOUSE_TARGET,
            read_only=True,
        ),
        "--mount",
        _bootstrap_mount(
            BOOTSTRAP_EVIDENCE_MOUNT,
            evidence,
            BOOTSTRAP_EVIDENCE_TARGET,
            read_only=False,
        ),
    ]
    for key, value in _bootstrap_environment().items():
        argv.extend(("--env", f"{key}={value}"))
    # The check reads the wheelhouse and the artifact id from the environment, so
    # the container is told them here and no operator relies on the host shell.
    argv.extend((
        "--env",
        f"{RELEASE_WHEELHOUSE_ENV}={BOOTSTRAP_WHEELHOUSE_TARGET}",
        "--env",
        f"{RELEASE_ARTIFACT_ID_ENV}={artifact_id.strip()}",
    ))
    if lock_target:
        # A rehearsal names the synthetic lock beside its wheelhouse; the
        # documented command names none, so the checkout's own lock is read.
        argv.extend(("--env", f"{RELEASE_LOCK_ENV}={lock_target}"))
    argv.extend((
        image,
        "-c",
        BOOTSTRAP_RUNNER,
        "--json",
        "--artifact-id",
        artifact_id.strip(),
    ))
    if dry_run:
        argv.append("--dry-run")
    return argv


def _container_name_of(argv: Sequence[str]) -> str:
    """The owned container name the ``docker run`` argv carries."""
    tokens = list(argv)
    if "--name" in tokens:
        index = tokens.index("--name")
        if index + 1 < len(tokens):
            return tokens[index + 1]
    raise ReleaseCheckError("the bootstrap argv names no owned container")


def _label_value_of(argv: Sequence[str], key: str) -> str:
    """The value of one ``--label key=value`` the ``docker run`` argv carries."""
    tokens = list(argv)
    for index, token in enumerate(tokens):
        if token == "--label" and index + 1 < len(tokens):
            name, separator, value = tokens[index + 1].partition("=")
            if separator and name == key:
                return value
    raise ReleaseCheckError(f"the bootstrap argv carries no {key} label")


def _bootstrap_ownership(argv: Sequence[str]) -> dict[str, str]:
    """The ownership labels this invocation's container was created with.

    Only a self-consistent argv can be settled: the name must carry this module's
    prefix and a token, the marker label must carry :data:`BOOTSTRAP_OWNER_VALUE`,
    and the invocation label must be the token the name ends with. Anything else is
    refused before a daemon is called, so a label filter can never match on an
    empty or partial claim.
    """
    name = _container_name_of(argv)
    slug, separator, token = name.rpartition(BOOTSTRAP_OWNER_SEPARATOR)
    if not separator or not slug.startswith(BOOTSTRAP_CONTAINER_PREFIX):
        raise ReleaseCheckError(
            f"the bootstrap container name {name!r} carries no invocation token"
        )
    if _label_value_of(argv, BOOTSTRAP_OWNER_LABEL) != BOOTSTRAP_OWNER_VALUE:
        raise ReleaseCheckError(
            f"the bootstrap argv states no {BOOTSTRAP_OWNER_LABEL}={BOOTSTRAP_OWNER_VALUE}"
        )
    if _label_value_of(argv, BOOTSTRAP_INVOCATION_LABEL) != token:
        raise ReleaseCheckError(
            f"the bootstrap invocation label does not name {name!r}"
        )
    return {
        BOOTSTRAP_OWNER_LABEL: BOOTSTRAP_OWNER_VALUE,
        BOOTSTRAP_INVOCATION_LABEL: token,
    }


def _bootstrap_label_template(owned: Mapping[str, str]) -> str:
    """The ``docker inspect`` format that prints this ownership's label values.

    ``docker inspect`` has no ``--filter``, so ownership is read from the
    container's own labels: ``index .Config.Labels "<key>"`` prints the value the
    container carries for each ownership key, and an empty value means it carries
    none. The template is built only from this module's constants.
    """
    keys = sorted(owned)
    fields = "|".join(f'{{{{index .Config.Labels "{key}"}}}}' for key in keys)
    return f"[{fields}]"


def _bootstrap_ownership_matches(printed: str, owned: Mapping[str, str]) -> bool:
    """Whether the label values ``docker inspect`` printed are exactly this ownership."""
    values = printed.strip().strip("[]").split("|")
    keys = sorted(owned)
    if len(values) != len(keys):
        return False
    return all(values[index] == owned[key] for index, key in enumerate(keys))


class BootstrapSettle(StrEnum):
    """The verdict the shell settle prints on its marker line."""

    NOT_OWNED = "not_owned"
    REMOVED = "removed"
    ABSENT = "absent"
    UNPROVED = "unproved"


def bootstrap_settle_script(owned: Mapping[str, str]) -> str:
    """The POSIX-shell settle: remove only this invocation's container, and prove it.

    It runs after the bound whatever the bound's code was, and it is the only step
    that addresses a container, so it is where ownership is enforced:

    * ``docker inspect`` reads the container's own labels — ``{{index
      .Config.Labels "<key>"}}`` for each ownership key, in one ``--format`` — and
      the values must equal this invocation's. ``docker inspect`` has no
      ``--filter``, so the labels are read back rather than filtered on.
      ``docker run`` writes them when it creates the container, and never on a
      refused name, so values that differ mean this invocation created no
      container (a name conflict) and the holder is left untouched.
    * The removal's outcome decides the statement's code. *removed* and *absent*
      (the daemon's own absence phrase — ``no such object`` or ``no such
      container`` — matched case-insensitively, because Docker clients capitalise
      the same message differently) mean the container is gone; anything else is
      *unproved* and exits non-zero, so a failed cleanup can never be mistaken for
      the check's own exit code.

    The container name and the ``docker`` program travel in ``$name`` and
    ``$docker``, assigned by the statement. ``$docker`` is deliberately unquoted so
    that a redirected program that also names arguments expands into them; it is
    assigned only by the statement, never by a caller's free text. On the operator
    path it is unset, and the default program is ``docker``.

    The outcome file is spelled ``${name}<suffix>``, braced: ``$name.rm.outcome``
    is one expansion of ``name`` (the ``.rm.outcome`` is literal), which is easy to
    misread as the ``name`` of a second variable and is not what a reader checks.
    Braces state the expansion explicitly.
    """
    marker = BOOTSTRAP_SETTLE_MARKER
    docker = "${docker:-docker}"
    outcome = "${name}" + BOOTSTRAP_SETTLE_OUTCOME_SUFFIX
    inspect = " ".join((
        docker,
        "inspect",
        "--format",
        shell_quote(_bootstrap_label_template(owned)),
        '"$name"',
    ))
    ownership = "|".join(owned[key] for key in sorted(owned))
    lines = [
        f"owned=$({inspect} 2>/dev/null)",
        # Ownership is proved from the labels the create wrote, never assumed:
        # a name alone may be a name conflict's holder, which is not ours.
        f'if [ "$owned" != {shell_quote("[" + ownership + "]")} ]; then',
        f"\tprintf '%s\\n' {shell_quote(f'{marker} cleanup={BootstrapSettle.NOT_OWNED}')}",
        '\texit "$rc"',
        "fi",
        f'{docker} rm -f "$name" >/dev/null 2>{outcome}',
        "settle=$?",
        'if [ "$settle" -eq 0 ]; then',
        f"\tprintf '%s\\n' {shell_quote(f'{marker} cleanup={BootstrapSettle.REMOVED}')}",
        '\texit "$rc"',
        "fi",
        f"if grep -qi -e {shell_quote('no such object')} -e {shell_quote('no such container')} "
        f"{outcome} 2>/dev/null; then",
        f"\tprintf '%s\\n' {shell_quote(f'{marker} cleanup={BootstrapSettle.ABSENT}')}",
        '\texit "$rc"',
        "fi",
        f"printf '%s\\n' {shell_quote(f'{marker} cleanup={BootstrapSettle.UNPROVED}')}",
        'exit "$settle"',
    ]
    return "\n".join(lines)


def settle_verdict(stdout: str) -> BootstrapCleanup:
    """The cleanup verdict the settle's last marker line reports."""
    reported = [
        line[len(BOOTSTRAP_SETTLE_MARKER) :].strip()
        for line in stdout.splitlines()
        if line.startswith(BOOTSTRAP_SETTLE_MARKER)
    ]
    if not reported:
        return BootstrapCleanup.UNPROVED
    verdict = reported[-1].removeprefix("cleanup=")
    if verdict == BootstrapSettle.NOT_OWNED:
        return BootstrapCleanup.NOT_OWNED
    if verdict == BootstrapSettle.REMOVED:
        return BootstrapCleanup.REMOVED
    if verdict == BootstrapSettle.ABSENT:
        return BootstrapCleanup.ABSENT
    return BootstrapCleanup.UNPROVED


def bootstrap_shell_command(
    argv: Sequence[str],
    *,
    timeout_s: float = BOOTSTRAP_TIMEOUT_S,
    docker: str = "",
) -> str:
    """The bounded statement an operator runs: a wall deadline plus an owned settle.

    Two steps, because either alone is insufficient (proved on this host):

    1. GNU ``timeout`` bounds the ``docker run`` client's wall clock. ``--foreground``
       keeps the client attached so the deadline reaches it, ``--kill-after``
       SIGKILLs a client that ignores TERM.
    2. A settle runs afterwards, whatever the bound reported. The client's ``--rm``
       cannot remove the container once the client is signalled, so the settle is
       what guarantees no container outlives the deadline; it is a no-op on a
       normal early exit. It removes **only** the container this invocation
       created, proved by its ownership labels, and reports what it proved on
       :data:`BOOTSTRAP_SETTLE_MARKER` (see :func:`bootstrap_settle_script`).

    The statement's exit code is the bound's (``124``/``137`` mean the deadline
    fired) **unless the settle could not prove the container gone**: then the
    settle's own non-zero code is returned, because a surviving container is a
    failed run even when the check itself passed. Every argv token is
    single-quoted; only the name and, for a redirected run, the program are
    expanded.

    ``docker`` names the program both the settle and a redirected argv call. It is
    empty for the operator's statement, which therefore spells ``docker`` exactly
    as documented.
    """
    if timeout_s <= 0:
        raise ReleaseCheckError("the bootstrap needs a positive timeout")
    if not argv:
        raise ReleaseCheckError("the bootstrap statement needs a command")
    name = _container_name_of(argv)
    bound = " ".join((
        *BOOTSTRAP_BOUND_ARGUMENTS,
        f"--kill-after={BOOTSTRAP_KILL_AFTER_S}s",
        str(math.ceil(timeout_s)),
    ))
    run = " ".join([
        BOOTSTRAP_BOUND_PROGRAM,
        bound,
        *(shell_quote(value) for value in argv),
    ])
    settle = bootstrap_settle_script(_bootstrap_ownership(argv))
    preamble = [f"name={shell_quote(name)}"]
    if docker:
        preamble.append(f"docker={shell_quote(docker)}")
    return "\n".join((*preamble, run, "rc=$?", settle))


def run_bootstrap_shell(
    argv: Sequence[str],
    *,
    timeout_s: float = BOOTSTRAP_TIMEOUT_S,
    stream: TextIO | None = None,
    docker: str = "",
) -> BootstrapRun:
    """Run the bounded statement and report whether its deadline fired.

    The statement's stdout is captured rather than attached to ``stream``: its
    last line is the settle's marker, which the verdict is read from, and it is then
    forwarded to the caller, so a ``> evidence.json`` redirect still writes the
    document. A shell absence is reported as an incomplete run, never as success:
    the caller must refuse to report evidence it did not observe.

    ``docker`` redirects both the statement's argv and its settle to another
    program (one that names arguments too is split into tokens); the operator path
    leaves it empty.
    """
    statement_argv = list(argv)
    if docker:
        ensure_redirected(statement_argv, docker)
    shell = bootstrap_shell_command(statement_argv, timeout_s=timeout_s, docker=docker)
    destination = stream if stream is not None else sys.stdout
    try:
        completed = subprocess.run(  # noqa: S602 - fixed statement, no interpolation of input
            shell,
            shell=True,
            check=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )
    except OSError as error:
        return BootstrapRun(
            exit_code=BOOTSTRAP_TIMEOUT_EXIT,
            timeout=BootstrapTimeout.TIMEOUT,
            stdout=str(error),
        )
    stdout = completed.stdout or ""
    destination.write(stdout)
    timed_out = completed.returncode in BOOTSTRAP_DEADLINE_EXITS
    return BootstrapRun(
        exit_code=completed.returncode,
        timeout=BootstrapTimeout.TIMEOUT if timed_out else BootstrapTimeout.COMPLETED,
        stdout=stdout,
        cleanup=settle_verdict(stdout) if docker else BootstrapCleanup.NOT_APPLICABLE,
    )


def ensure_redirected(argv: list[str], docker: str) -> None:
    """Point a bootstrap argv's program at ``docker``, for a redirected statement.

    The statement quotes every token, so a redirect that names a program *and*
    its arguments is split here and spliced in as separate tokens; ``shlex`` is
    the same splitter the statement's own comparison uses.
    """
    if argv and argv[0] == "docker":
        argv[0:1] = shlex.split(docker)


class DockerClientLike(Protocol):
    """What :func:`run_bootstrap` needs from a Docker client.

    The default implementation runs real, bounded ``docker`` calls; a test supplies
    its own and records what the settlement asked the daemon to do.
    """

    def execute(
        self, parts: str | Sequence[str], **kwargs: object
    ) -> SubprocessResult: ...


class DockerClient:
    """The bootstrap's own bounded Docker surface: one argv per call, never a shell.

    ``redirect`` is the program a statement run through this client calls where the
    documented one calls ``docker``. A real run leaves it empty, so the documented
    statement is byte-for-byte the operator's; a redirected run drives the same
    daemon from the bound's argv and from the settlement.
    """

    def __init__(
        self,
        execute: Callable[..., SubprocessResult] | None = None,
        *,
        docker: str = "docker",
        redirect: str = "",
        timeout_s: float = BOOTSTRAP_SETTLE_TIMEOUT_S,
    ) -> None:
        self._execute = execute if execute is not None else run_subprocess
        self.docker = docker
        self.redirect = redirect
        self.timeout_s = timeout_s

    def execute(
        self, parts: str | Sequence[str], **_kwargs: object
    ) -> SubprocessResult:
        argv = [parts] if isinstance(parts, str) else list(parts)
        argv[0] = self.docker
        return self._execute(
            argv,
            timeout_s=self.timeout_s,
            environment=guard_environment({}),
            cwd=Path.cwd(),
        )


def settle_bootstrap(argv: Sequence[str], docker: DockerClientLike) -> BootstrapCleanup:
    """Prove the invocation's own container gone; never address one it cannot prove.

    The daemon is asked one question first — does a container carry **both** this
    invocation's ownership labels? — so a name conflict (nothing created) is
    :data:`BootstrapCleanup.NOT_OWNED` and the holder is never touched. Only a
    proved-owned container is removed, and the outcome is reported exactly:
    removed, absent (the daemon's own "no such object", in either capitalisation),
    or unproved. A removal is classified as successful only through the
    completed-success predicate (:attr:`SubprocessResult.ok`), so a timed-out
    client is never mistaken for a removal.
    """
    name = _container_name_of(argv)
    owned = _bootstrap_ownership(argv)
    proved = docker.execute([
        "inspect",
        "--format",
        _bootstrap_label_template(owned),
        name,
    ])
    if proved.returncode != 0:
        return BootstrapCleanup.UNPROVED
    if not _bootstrap_ownership_matches(proved.stdout, owned):
        return BootstrapCleanup.NOT_OWNED
    removed = docker.execute(["rm", "-f", name])
    if removed.ok:
        return BootstrapCleanup.REMOVED
    if _container_absent(removed):
        return BootstrapCleanup.ABSENT
    return BootstrapCleanup.UNPROVED


def run_bootstrap(
    argv: Sequence[str],
    *,
    timeout_s: float = BOOTSTRAP_TIMEOUT_S,
    docker: DockerClientLike | None = None,
    stream: TextIO | None = None,
) -> BootstrapRun:
    """Run the bounded statement and settle the container this invocation created.

    This is the entry the builder's output is run through. It runs the bounded
    statement (the 086 deadline is unchanged), then proves the container this
    invocation created is gone and carries that verdict in the result. A conflict
    (nothing created), a failed removal and an unreadable daemon are each a
    distinct verdict, and only :data:`BOOTSTRAP_SETTLED_CLEANUPS` can pass.

    The statement's shell half settles and records its verdict; a decision is never
    re-derived from a second probe, so what the run reports is what its own settle
    proved. When the statement did not settle (a shell-only run without the
    ownership preamble), the client is asked the same question instead.
    """
    client = docker if docker is not None else DockerClient()
    redirect = getattr(client, "redirect", "")
    observed = run_bootstrap_shell(
        argv, timeout_s=timeout_s, stream=stream, docker=redirect
    )
    if observed.cleanup is not BootstrapCleanup.NOT_APPLICABLE:
        return observed
    return replace(observed, cleanup=settle_bootstrap(argv, client))


def _as_text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else value


# --- Owned container lifecycle -----------------------------------------------
#
# ``subprocess.run(timeout=...)`` bounds the ``docker run`` *client*, not the
# container it created: killing the client leaves the container running, and
# ``--rm`` removes a container only when the daemon itself sees it stop. The only
# reliable way back is to address the container by the identity this run gave it.
# Every lifecycle call is bounded, every container is proved owned before it is
# touched, and "cannot be proved" is an explicit verdict — never an assumed
# absence.

# The exact ``docker inspect`` formats this module relies on. The state line is
# ``" <id>|<name>|<status>|<running>|<exit code>"``; the leading space keeps a
# missing value visible instead of shifting the fields.
LABELS_FORMAT = "{{json .Config.Labels}}"
STATE_FORMAT = (
    " {{.Id}}|{{.Name}}|{{.State.Status}}|{{.State.Running}}|{{.State.ExitCode}}"
)
# A container poll interval while waiting for a terminal state.
CLEANUP_POLL_S = 0.1
# The statuses Docker reports for a container that is not doing work any more.
TERMINAL_CONTAINER_STATUSES: Final[frozenset[str]] = frozenset({"exited", "dead"})
# The one marker line the cleanup container prints; only booleans follow it.
CLEANUP_MARKER = "@@HANDSHAKE_CLEANUP@@"


class HandshakeCleanerLike(Protocol):
    """What the run needs to clear its handshake pair on an owned named volume."""

    def remove_handshake(self, volume: str, run_id: str, staging_root: str) -> bool: ...


class ContainerLifecycleLike(Protocol):
    """What the operator command needs from a container lifecycle.

    The default implementation talks to Docker; a test supplies its own and
    records the containers the command asked it to settle.
    """

    def settle(
        self, containers: Sequence[ContainerOwnership]
    ) -> Mapping[str, ContainerCleanup]: ...


class ContainerLifecycle:
    """Settles the running containers a role pair proved it owns.

    ``settle`` stops only containers whose ownership labels name this run and
    role, and then polls ``docker inspect`` until each is terminal (an absent
    container is terminal) or the allowance runs out. A container it cannot
    inspect, or one that stays running, is reported :data:`ContainerCleanup.UNPROVED`
    — the caller must refuse rather than report a pass. It never touches a
    container it did not prove owned, and it never removes a volume.

    Every call it makes is a bounded ``docker`` invocation; ``execute`` is the
    same ``runner`` seam the probes use, so the lifecycle can be exercised
    without a daemon.
    """

    def __init__(
        self,
        transport: RoleTransport | None = None,
        execute: Callable[..., SubprocessResult] | None = None,
    ) -> None:
        self.transport = transport if transport is not None else RoleTransport()
        self.execute = execute if execute is not None else run_subprocess

    def settle(
        self, containers: Sequence[ContainerOwnership]
    ) -> dict[str, ContainerCleanup]:
        """Stop and verify each owned container under one finite allowance."""
        results: dict[str, ContainerCleanup] = {}
        deadline = time.monotonic() + self.transport.cleanup_timeout_s
        to_stop: list[ContainerOwnership] = []
        for container in containers:
            state = self._state(container)
            if state is None:
                # The daemon could not answer: absence cannot be proved.
                results[container.role] = ContainerCleanup.UNPROVED
            elif state == "absent":
                results[container.role] = ContainerCleanup.NOT_PRESENT
            elif state == "foreign":
                # A container with this name but without this run's labels is not
                # ours: it is never stopped. Its presence cannot prove this run's
                # container gone either, so the verdict is a refusal.
                results[container.role] = ContainerCleanup.UNPROVED
            elif state == "terminal":
                results[container.role] = ContainerCleanup.TERMINAL
            else:
                to_stop.append(container)
        if to_stop:
            self._stop([container.name for container in to_stop])
            for container in to_stop:
                results[container.role] = self._await_terminal(container, deadline)
        return results

    def _call(self, parts: Sequence[str]) -> SubprocessResult:
        return self.execute(
            list(parts),
            timeout_s=self.transport.cleanup_timeout_s,
            environment=guard_environment({}),
            cwd=Path.cwd(),
        )

    def _state(self, container: ContainerOwnership) -> str | None:
        """``absent``/``terminal``/``running``/``foreign``, or ``None`` if unknown."""
        labels_result = self._call([
            self.transport.docker,
            "inspect",
            "--format",
            LABELS_FORMAT,
            container.name,
        ])
        if not labels_result.ok:
            return "absent" if _container_absent(labels_result) else None
        try:
            parsed: object = json.loads(labels_result.stdout)
        except json.JSONDecodeError:
            return None
        if not isinstance(parsed, dict):
            return None
        labels = {str(key): str(value) for key, value in parsed.items()}
        if labels != container.labels():
            return "foreign"
        state_result = self._call([
            self.transport.docker,
            "inspect",
            "--format",
            STATE_FORMAT,
            container.name,
        ])
        if not state_result.ok:
            return "absent" if _container_absent(state_result) else None
        status = _container_status(state_result.stdout)
        if status is None:
            return None
        return "terminal" if status in TERMINAL_CONTAINER_STATUSES else "running"

    def _stop(self, names: Sequence[str]) -> None:
        # Only the run's own, already-proved names reach this call. The grace
        # period gives a container's own handler a chance before it is killed.
        result = self._call([
            self.transport.docker,
            "stop",
            "-t",
            str(STOP_GRACE_S),
            *names,
        ])
        if not result.ok and not _container_absent(result):
            logger.warning(
                "the docker stop of the owned role containers did not succeed"
            )

    def _await_terminal(
        self, container: ContainerOwnership, deadline: float
    ) -> ContainerCleanup:
        """Poll until the stopped container is terminal, within the allowance."""
        while True:
            state = self._state(container)
            if state == "absent":
                return ContainerCleanup.NOT_PRESENT
            if state == "terminal":
                return ContainerCleanup.STOPPED
            if time.monotonic() >= deadline:
                logger.warning(
                    "the %s role container did not reach a terminal state",
                    container.role,
                )
                return ContainerCleanup.UNPROVED
            time.sleep(CLEANUP_POLL_S)


def _container_absent(result: SubprocessResult) -> bool:
    """True only when a completed, failing daemon call says the container is absent.

    Absence is proved by the daemon's own error, never by a bare exit code, so
    three things must hold together:

    * the call **failed** — a zero exit is a successful call and is never read as
      an absence;
    * it **finished** — a timed-out client's stderr is partial and cannot prove
      anything;
    * its stderr carries the daemon's absence phrase, matched **case-insensitively**
      because Docker clients capitalise the same message differently (``No such
      object``/``no such object``, ``No such container``/``no such container``).

    A connectivity or permission failure carries neither phrase, so it stays an
    unproved outcome, never an assumed absence.
    """
    if result.timed_out or result.returncode == 0:
        return False
    error = result.stderr.lower()
    return "no such object" in error or "no such container" in error


def _container_status(stdout: str) -> str | None:
    """The ``<status>`` field of one :data:`STATE_FORMAT` line, or ``None``."""
    line = stdout.strip()
    if not line:
        return None
    fields = line.split("|")
    if len(fields) != 5:
        return None
    return fields[2].strip()


# --- MIME fixtures -----------------------------------------------------------


class FileAdmission:
    """Injected admission fixture: a name-only predicate from the upload path."""

    def __call__(self, name: str) -> str:  # pragma: no cover - structural shape
        raise NotImplementedError


class AdmittedFileType(FileAdmission):
    """Fake admission that admits the pinned pair; proves the probe is honest."""

    def __call__(self, name: str) -> str:
        return PINNED_MIME_TYPES[SYNTHETIC_MEMBERS.index(name)]


class RefusedFileType(FileAdmission):
    """Fake admission that refuses with the production error vocabulary."""

    def __call__(self, name: str) -> str:
        raise AppException(code=ErrorCode.INVALID_FILE_TYPE, detail=f"refused {name}")


def probe_mime_verdicts(
    admission: Callable[[str], str], detected: Mapping[str, str]
) -> dict[str, object]:
    """Run the MIME verdict contract through an injected admission fixture."""
    evidence: dict[str, object] = {"detected": dict(detected)}
    try:
        admitted = [admission(name) for name in SYNTHETIC_MEMBERS]
    except AppException as error:
        return {
            **evidence,
            "status": "refused",
            "error": error_name(error),
            "refusal_is_typed": True,
        }
    if admitted != list(PINNED_MIME_TYPES):
        return {**evidence, "status": "refused", "error": "MIME_MISMATCH"}
    return {**evidence, "status": "admitted"}


# --- The check ---------------------------------------------------------------


def check_installed_release(
    *,
    repository_root: Path,
    artifact_id: str,
    timeout_s: float,
    work_directory: Path | None = None,
    wheelhouse: Path | None = None,
    lock_file: Path | None = None,
    release: bool = True,
) -> dict[str, object]:
    """Build, install and probe the release artefact offline; return evidence.

    The configuration refusals raise :class:`ReleaseCheckError`. A wheelhouse
    that cannot satisfy the lock is a **preflight** failure of the build stage:
    the report is returned as ``failed`` with the bounded gap list, so a caller
    still receives a structured answer. That preflight runs before anything is
    copied or built, so a missing wheel can never trigger a network attempt.

    ``release=False`` is the deterministic test mode. It requires the same
    wheelhouse and lock, but it substitutes no behaviour: the commands are the
    same. It exists so the report-contract test can state that it is not a
    release run.

    The report always carries all four stages. A stage an earlier failure made
    unreachable is reported as ``skipped``, so a caller can assert on the whole
    structure and name the first broken link.
    """
    if not artifact_id.strip():
        raise ReleaseCheckError("a pinned artifact id is required")
    if timeout_s <= 0:
        raise ReleaseCheckError("timeout_s must be positive")
    if not (repository_root / "pyproject.toml").is_file():
        raise ReleaseCheckError("repository root has no pyproject.toml")
    if wheelhouse is None:
        raise ReleaseCheckError(
            f"the release check needs an offline wheelhouse; set {RELEASE_WHEELHOUSE_ENV}"
        )
    lock = lock_file if lock_file is not None else repository_root / LOCK_FILE_NAME

    workspace_root = (
        work_directory
        if work_directory is not None
        else Path(tempfile.mkdtemp(prefix="mkobi-release-"))
    )
    _ensure_empty(workspace_root)
    project = read_project_table(repository_root)
    stages: dict[str, dict[str, object]] = {}
    wheel: WheelInspection | None = None

    # 0. Offline preflight. It runs before any copy, so a gap costs nothing and
    #    nothing can reach an index: the build and install are index-free.
    started = time.monotonic()
    try:
        preflight_wheelhouse(lock, wheelhouse)
        verify_wheelhouse_digests(lock, wheelhouse)
    except ReleaseCheckError as gap:
        # Only a *gap list* is a bounded preflight answer. A missing wheelhouse
        # or an unusable lock is a configuration error that must be fixed, so it
        # propagates to the caller instead of being reported as evidence.
        if not gap.missing:
            raise
        stages[ReleaseStage.BUILD_WHEEL.value] = stage_evidence(
            ReleaseStage.BUILD_WHEEL,
            ok=False,
            started=started,
            detail=str(gap),
            repository_root=repository_root,
            artifact_id=artifact_id,
            preflight=True,
            missing_wheels=list(gap.missing),
            wheel_bytes=0,
            sha256="",
            version="",
            python_members=0,
            json_members=0,
        )
        return _finish(
            repository_root, artifact_id, stages, project, wheelhouse, workspace_root
        )

    # 1. Build the wheel from a synthetic copy of the candidate.
    started = time.monotonic()
    workspace = prepare_workspace(workspace_root / "candidate", repository_root)
    wheels = workspace_root / "wheels"
    wheels.mkdir()
    cache = workspace_root / "uv-cache"
    built = _build_wheel(workspace, wheels, wheelhouse, cache, timeout_s)
    if built.ok:
        wheel = _inspect_sole_wheel(wheels)
    stages[ReleaseStage.BUILD_WHEEL.value] = stage_evidence(
        ReleaseStage.BUILD_WHEEL,
        ok=wheel is not None,
        started=started,
        detail="" if wheel is not None else built.failure(),
        repository_root=repository_root,
        artifact_id=artifact_id,
        preflight=False,
        missing_wheels=[],
        wheel_bytes=wheel.wheel_bytes if wheel is not None else 0,
        sha256=wheel.sha256 if wheel is not None else "",
        version=wheel.version if wheel is not None else "",
        python_members=wheel.python_members if wheel is not None else 0,
        json_members=wheel.json_members if wheel is not None else 0,
    )
    if wheel is None:
        return _finish(
            repository_root, artifact_id, stages, project, wheelhouse, workspace_root
        )

    # 2. Install the wheel into a fresh venv from the wheelhouse only.
    started = time.monotonic()
    install_result = _install_wheel(
        workspace_root / "installed", wheel, wheelhouse, cache, timeout_s
    )
    stages[ReleaseStage.INSTALL_WHEEL.value] = stage_evidence(
        ReleaseStage.INSTALL_WHEEL,
        ok=install_result.ok,
        started=started,
        detail="" if install_result.ok else install_result.failure(),
        repository_root=repository_root,
        installed_version=wheel.version,
    )
    if not install_result.ok:
        return _finish(
            repository_root, artifact_id, stages, project, wheelhouse, workspace_root
        )

    # 3. Prove the source tree is unreachable from the installed interpreter.
    #    This stage judges isolation only. Whether ``mkobi`` itself imports is
    #    the artefact question, answered by the next stage, so an empty wheel is
    #    reported there with its own evidence rather than as a guard failure.
    started = time.monotonic()
    venv = workspace_root / "installed"
    facts, probes = _probe(workspace_root, repository_root, venv, timeout_s)
    imported_from = str(facts.get("imported_from", ""))
    guard_ok = source_isolation_ok(probes, repository_root, venv)
    stages[ReleaseStage.SOURCE_GUARD.value] = stage_evidence(
        ReleaseStage.SOURCE_GUARD,
        ok=guard_ok,
        started=started,
        detail="" if guard_ok else _guard_detail(probes, facts),
        repository_root=repository_root,
        sys_path_entries=_checkout_entries(probes, repository_root),
        imported_from=imported_from,
        installed_site_packages=imported_from,
        base_interpreter_imports_mkobi=not probe_ok_by_base_import(
            probes, repository_root
        ),
    )
    if not guard_ok:
        return _finish(
            repository_root, artifact_id, stages, project, wheelhouse, workspace_root
        )

    # 4. Ask the installed distribution to load its own resources.
    started = time.monotonic()
    detected = _detect_mime_types(workspace / "uploads") if facts else []
    verdict = mime_verdict(detected)
    version_ok = facts.get("distribution_version") == PINNED_DISTRIBUTION_VERSION
    counts = (facts.get("charts"), facts.get("controls"), facts.get("measures"))
    registration = _registration_verdict(repository_root, facts)
    probe_ok = (
        verdict == "ok"
        and version_ok
        and facts.get("package_key") == PINNED_PACKAGE_KEY
        and counts == (PINNED_CHARTS, PINNED_CONTROLS, PINNED_MEASURES)
        and not registration.problem
    )
    stages[ReleaseStage.IMPORT_PROBE.value] = stage_evidence(
        ReleaseStage.IMPORT_PROBE,
        ok=probe_ok,
        started=started,
        detail="" if probe_ok else _probe_detail(verdict, facts, registration),
        repository_root=repository_root,
        package_key=facts.get("package_key"),
        package_version=facts.get("package_version"),
        charts=facts.get("charts"),
        controls=facts.get("controls"),
        measures=facts.get("measures"),
        # The verified declared registration and the callable it resolved, so the
        # identity document and the parity expectation are both attributable.
        processor=facts.get("processor"),
        processor_key=registration.key,
        processor_version=registration.version,
        mime_types=[mime_type for _, mime_type in detected],
        mime_verdict=verdict,
        resource_sha256=facts.get("resource_sha256", {}),
    )
    return _finish(
        repository_root, artifact_id, stages, project, wheelhouse, workspace_root
    )


def _ensure_empty(directory: Path) -> Path:
    """Refuse a non-empty directory another run may own; create it otherwise."""
    if directory.exists() and any(directory.iterdir()):
        raise ReleaseCheckError(f"work directory is not empty: {directory.name}")
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _finish(
    repository_root: Path,
    artifact_id: str,
    stages: dict[str, dict[str, object]],
    project: Mapping[str, str],
    wheelhouse: Path,
    workspace_root: Path,
) -> dict[str, object]:
    """Fill unreachable stages as ``skipped`` and return the sanitised report."""
    for stage in ReleaseStage:
        stages.setdefault(
            stage.value,
            {
                "name": stage.value,
                "status": "skipped",
                "duration_s": 0.0,
                "detail": "an earlier stage did not succeed",
            },
        )
    ordered = {stage.value: stages[stage.value] for stage in ReleaseStage}
    report: dict[str, object] = {
        "artifact_id": artifact_id,
        "sanitized": True,
        "offline": True,
        "wheelhouse": RELEASE_WHEELHOUSE_MARKER,
        "distribution": f"{project['name']}=={project['version']}",
        "pinned_version": PINNED_DISTRIBUTION_VERSION,
        "stages": ordered,
        "verdict": "ok"
        if all(stage["status"] == "ok" for stage in ordered.values())
        else "failed",
    }
    sanitized = _sanitize_report(report, repository_root, workspace_root, wheelhouse)
    logger.info(
        "installed release check artifact=%s verdict=%s stages=%s",
        artifact_id,
        sanitized["verdict"],
        {name: stage["status"] for name, stage in ordered.items()},
    )
    return sanitized


def _sanitize_report(
    report: Mapping[str, object],
    repository_root: Path,
    workspace_root: Path,
    wheelhouse: Path,
) -> dict[str, object]:
    """Apply the sanitiser to every string leaf exactly once.

    Three roots are owned by this run: the checkout the caller names, the run's
    own work directory (where the venv and the probe live) and the approved
    wheelhouse. Every host location the report could name is therefore a
    descendant of one of them, and the report names the wheelhouse by marker, so
    no operator path survives into the evidence. Nothing else is redacted by
    name: a ``/tmp`` component inside a path the run produced is not a host
    location, so the scratch mount the probe runs on survives intact.
    """
    cleaned = sanitize_text(
        serialize_report(report), repository_root, workspace_root, wheelhouse
    )
    cleaned = cleaned.replace(str(wheelhouse), RELEASE_WHEELHOUSE_MARKER)
    parsed: dict[str, object] = json.loads(cleaned)
    return parsed


# --- Stage implementations ---------------------------------------------------


def build_wheel_script(
    workspace: Path, wheels: Path, wheelhouse: Path, cache: Path
) -> str:
    """The offline build command: an empty uv cache seeded from the wheelhouse.

    ``UV_OFFLINE=1`` forbids every network access, and ``UV_NO_CACHE=1`` keeps
    the build cache empty until the wheelhouse is copied into ``UV_CACHE_DIR``;
    only then is it enabled. The wheel build itself runs with ``--no-index
    --find-links``, so a wheel the preflight missed fails here instead of being
    fetched. ``pip`` installs the build toolchain through the same wheelhouse.
    """
    toolchain = workspace.parent / "toolchain"
    toolchain_python = shell_quote(str(toolchain / "bin" / "python"))
    environment = {
        **guard_environment({}),
        "UV_CACHE_DIR": str(cache / "uv"),
        "UV_NO_CACHE": "1",
        "UV_OFFLINE": "1",
        "UV_LINK_MODE": "copy",
    }
    return (
        "\n".join((
            "set -eu",
            f"export {environment_line(environment)}",
            f"{BASE_INTERPRETER} -m venv {shell_quote(str(toolchain))}",
            f"{toolchain_python} -m pip install -q --disable-pip-version-check"
            " --no-index --find-links"
            f" {shell_quote(str(wheelhouse))}"
            f" {' '.join(shell_quote(spec) for spec in BUILD_TOOLCHAIN)}",
            f"mkdir -p {shell_quote(str(cache))}",
            f"cp -R {shell_quote(str(wheelhouse))}/. {shell_quote(str(cache))}/",
            "export UV_NO_CACHE=0",
            f"{toolchain_python} -m pip wheel --no-build-isolation --no-deps -q"
            f" --no-index --find-links {shell_quote(str(wheelhouse))}"
            f" -w {shell_quote(str(wheels))} {shell_quote(str(workspace))}",
        ))
        + "\n"
    )


def install_wheel_script(
    installed: Path, wheel: WheelInspection, wheelhouse: Path, cache: Path
) -> str:
    """The offline install command: this project's wheel plus locked wheels only.

    The cache is seeded from the wheelhouse exactly as for the build, so the
    ``UV_*`` knobs matter and no dependency is ever resolved from an index.
    """
    environment = {
        **guard_environment({}),
        "UV_CACHE_DIR": str(cache / "uv"),
        "UV_NO_CACHE": "1",
        "UV_OFFLINE": "1",
    }
    interpreter = shell_quote(str(installed / "bin" / "python"))
    return (
        "\n".join((
            "set -eu",
            f"export {environment_line(environment)}",
            f"{BASE_INTERPRETER} -m venv {shell_quote(str(installed))}",
            f"mkdir -p {shell_quote(str(cache))}",
            f"cp -R {shell_quote(str(wheelhouse))}/. {shell_quote(str(cache))}/",
            "export UV_NO_CACHE=0",
            f"{interpreter} -m pip install -q --disable-pip-version-check"
            " --no-index --find-links"
            f" {shell_quote(str(wheelhouse))} {shell_quote(str(wheel.path))}",
        ))
        + "\n"
    )


def _build_wheel(
    workspace: Path,
    wheels: Path,
    wheelhouse: Path,
    cache: Path,
    timeout_s: float,
) -> SubprocessResult:
    """Create the toolchain venv and build the wheel from the wheelhouse only."""
    return run_subprocess(
        ["/bin/bash", "-c", build_wheel_script(workspace, wheels, wheelhouse, cache)],
        timeout_s=timeout_s,
        environment=guard_environment({}),
        cwd=workspace,
    )


def _install_wheel(
    installed: Path,
    wheel: WheelInspection,
    wheelhouse: Path,
    cache: Path,
    timeout_s: float,
) -> SubprocessResult:
    """Create the runtime venv and install the wheel from the wheelhouse only."""
    return run_subprocess(
        ["/bin/bash", "-c", install_wheel_script(installed, wheel, wheelhouse, cache)],
        timeout_s=timeout_s,
        environment=guard_environment({}),
        cwd=installed.parent,
    )


def _probe(
    workspace_root: Path, repository_root: Path, installed: Path, timeout_s: float
) -> tuple[dict[str, object], dict[Path, SubprocessResult]]:
    """Probe each guard interpreter from a directory outside the checkout.

    Every probe runs ``<interpreter> -I -c PROBE_SCRIPT <checkout>`` with an
    empty ``PYTHONPATH``, so the only ``mkobi`` it can import is installed.
    """
    outside = workspace_root / "cwd"
    outside.mkdir(exist_ok=True)
    interpreters = guard_interpreters(installed)
    results = {
        interpreter: run_subprocess(
            guard_command(interpreter, repository_root),
            timeout_s=timeout_s,
            environment=guard_environment({}),
            cwd=outside,
        )
        for interpreter in interpreters
    }
    return _probe_facts(results[interpreters[0]]), results


def _probe_facts(result: SubprocessResult) -> dict[str, object]:
    """The JSON object a probe printed, or an empty mapping if it printed none."""
    for line in result.stdout.splitlines():
        if line.startswith(PROBE_MARKER):
            parsed: object = json.loads(line[len(PROBE_MARKER) :])
            if isinstance(parsed, dict):
                return {str(key): value for key, value in parsed.items()}
    return {}


def _probe_entries(facts: Mapping[str, object]) -> list[str]:
    """The probe's reported ``sys.path`` entries, as strings."""
    reported = facts.get("sys_path_entries")
    if not isinstance(reported, list):
        return []
    return [str(entry) for entry in reported if entry]


def source_isolation_ok(
    results: Mapping[Path, SubprocessResult], repository_root: Path, installed: Path
) -> bool:
    """True when no probe can reach the checkout, whatever it managed to import.

    Isolation is judged from what the probes *report*, never from whether the
    import succeeded: the venv probe must not list a checkout entry and, if it
    did import ``mkobi``, it must have come from this run's venv; the base
    interpreter must not be able to import it at all.
    """
    venues = results.get(installed / "bin" / "python")
    if venues is None:
        raise ReleaseCheckError("the installed interpreter was not probed")
    facts = _probe_facts(venues)
    if _probe_entries(facts):
        return False
    origin = str(facts.get("imported_from", ""))
    if origin and (
        str(repository_root) in origin or str(installed / "lib") not in origin
    ):
        return False
    return probe_ok_by_base_import(results, repository_root)


def _checkout_entries(
    results: Mapping[Path, SubprocessResult], repository_root: Path
) -> list[str]:
    """Every reported ``sys.path`` entry that points into the checkout."""
    found: list[str] = []
    for result in results.values():
        for entry in _probe_entries(_probe_facts(result)):
            if str(repository_root) in entry and entry not in found:
                found.append(entry)
    return found


def probe_ok_by_base_import(
    results: Mapping[Path, SubprocessResult], repository_root: Path
) -> bool:
    """True when the base interpreter (no venv) cannot reach the package.

    Containment means the base interpreter's probe failed *and* left no
    checkout path behind. A probe that prints facts means the interpreter
    imported ``mkobi`` and reported its own ``sys.path``; then every entry it
    reported must be free of the checkout. The exact failure text differs
    between interpreters, so only the exit status and the path list count.
    """
    base = Path(BASE_INTERPRETER)
    result = results.get(base)
    if result is None:
        raise ReleaseCheckError("the base interpreter was not probed")
    facts = _probe_facts(result)
    entries = _probe_entries(facts)
    if str(repository_root) in str(facts.get("imported_from", "")):
        return False
    return (
        not result.ok and entries == [] and "No module named 'mkobi'" in result.stderr
    )


def _guard_detail(
    results: Mapping[Path, SubprocessResult], facts: Mapping[str, object]
) -> str:
    if _probe_entries(facts):
        return "the checkout is on the installed interpreter's sys.path"
    base = results.get(Path(BASE_INTERPRETER))
    if base is None or base.ok:
        return "the base interpreter imported mkobi; the wheel leaked outside its venv"
    failures = [result.failure() for result in results.values() if not result.ok]
    return failures[0] if failures else "the installed import did not report its origin"


def _inspect_sole_wheel(wheels: Path) -> WheelInspection:
    candidates = sorted(wheels.glob("*.whl"))
    if len(candidates) != 1:
        raise ReleaseCheckError(f"expected exactly one wheel, found {len(candidates)}")
    return inspect_wheel(candidates[0])


def _detect_mime_types(upload_root: Path) -> list[tuple[str, str]]:
    """Content-derived MIME types for the synthetic pair, via the real detector."""
    from mkobi.services.file_processing import (
        detect_mime_type_from_content,  # noqa: PLC0415
    )

    upload_root.mkdir(parents=True, exist_ok=True)
    detected: list[tuple[str, str]] = []
    for name in SYNTHETIC_MEMBERS:
        path = upload_root / name
        path.write_bytes(synthetic_member_bytes(name))
        detected.append((name, detect_mime_type_from_content(path)))
    return detected


@dataclass(frozen=True)
class RegistrationVerdict:
    """Whether an installed probe proves the candidate's declared processor.

    ``key``/``version`` are the *verified* registration recorded as evidence: the
    declared pair when the probe reported it, otherwise ``None`` so a refusal can
    never masquerade as a verified identity. ``problem`` names the first
    disagreement, or is empty when every check passed.
    """

    key: str | None
    version: int | None
    problem: str


def _registration_verdict(
    repository_root: Path, facts: Mapping[str, object]
) -> RegistrationVerdict:
    """Bind one installed probe to the checkout's declared registration.

    Every refusal is distinct and names what disagreed, so a failing candidate is
    attributable: an **absent** field, an **unsupported** declaration the registry
    cannot serve, a **mismatched** key, version or resolved callable, and
    **manifest bytes** that differ from the pinned checkout.
    """
    try:
        expected_key, expected_version = declared_registration(repository_root)
    except (ReleaseCheckError, ValueError) as refusal:
        return RegistrationVerdict(
            None, None, f"unsupported declared registration: {refusal}"
        )
    if not facts:
        return RegistrationVerdict(
            None, None, "the installed probe reported no registration"
        )
    key = facts.get("processor_key")
    version = facts.get("processor_version")
    callable_name = facts.get("processor")
    absent = [
        name
        for name, value in (
            ("processor_key", key),
            ("processor_version", version),
            ("processor", callable_name),
        )
        if value in (None, "")
    ]
    if absent:
        return RegistrationVerdict(
            None,
            None,
            "the installed probe reported no processor registration: absent "
            + ", ".join(absent),
        )
    reported_version = as_processor_version(version)
    if reported_version is None:
        return RegistrationVerdict(
            None,
            None,
            f"unsupported installed processor registration: {key!r} version {version!r} "
            "is not a positive integer version",
        )
    try:
        expected_callable = declared_callable(expected_key, expected_version)
        reported_callable = declared_callable(str(key), reported_version)
    except (ValueError, KeyError, TypeError) as refusal:
        return RegistrationVerdict(
            None,
            None,
            "unsupported installed processor registration: "
            f"{key!r} version {version!r} is not served by the trusted registry "
            f"(declared {expected_key!r} version {expected_version}; {refusal})",
        )
    try:
        expected_manifest = resource_digests(repository_root / PINNED_PACKAGE_DIR)[
            "manifest.json"
        ]
    except OSError as refusal:
        return RegistrationVerdict(
            None, None, f"the pinned manifest is unreadable: {refusal}"
        )
    resources = _mapping(facts.get("resource_sha256"))
    installed_manifest = str(resources.get("manifest.json", ""))
    problems: list[str] = []
    if str(key) != expected_key:
        problems.append(f"processor key {key!r} != declared {expected_key!r}")
    if reported_version != expected_version:
        problems.append(
            f"processor version {version!r} != declared expected {expected_version!r}"
        )
    if str(callable_name) != expected_callable:
        problems.append(
            f"processor callable {callable_name!r} != resolved {expected_callable!r} "
            f"for {expected_key!r} version {expected_version}"
        )
    if str(callable_name) != reported_callable:
        problems.append(
            f"processor callable {callable_name!r} is not what {key!r} version {version} "
            f"resolves ({reported_callable!r})"
        )
    if installed_manifest != expected_manifest:
        problems.append(
            "installed manifest.json differs from the pinned manifest "
            f"({installed_manifest[:12] or 'absent'} != {expected_manifest[:12]})"
        )
    if problems:
        return RegistrationVerdict(
            None, None, "processor mismatch: " + "; ".join(problems)
        )
    return RegistrationVerdict(expected_key, expected_version, "")


def _probe_detail(
    verdict: str, facts: Mapping[str, object], registration: RegistrationVerdict
) -> str:
    if facts.get("distribution_version") != PINNED_DISTRIBUTION_VERSION:
        return (
            f"installed distribution version is {facts.get('distribution_version')!r}, "
            f"expected {PINNED_DISTRIBUTION_VERSION!r}"
        )
    if registration.problem:
        return registration.problem
    return f"MIME verdict: {verdict}"


def release_identity_document(report: Mapping[str, object]) -> dict[str, object]:
    """The versioned, machine-readable identity document for a finished report.

    It carries the existing sanitized report unchanged under ``report`` and adds
    a top-level ``identity`` block so a consumer captures the pass/fail facts and
    the artefact facts from one parseable document. ``identity`` is populated only
    when the build stage actually succeeded: a refused or failed run therefore has
    ``identity: null`` and no passing artefact identity can be emitted from it.
    """
    verdict = report.get("verdict")
    passing = verdict == "ok"
    identity: dict[str, object] | None = None
    if passing:
        try:
            artefact = release_artifact_identity(report)
        except ReleaseCheckError:
            artefact = None
        if artefact is not None:
            stages = report.get("stages")
            probe = (
                stages.get(ReleaseStage.IMPORT_PROBE.value)
                if isinstance(stages, Mapping)
                else None
            )
            hashes = (
                probe.get("resource_sha256") if isinstance(probe, Mapping) else None
            )
            processor_key = (
                probe.get("processor_key") if isinstance(probe, Mapping) else None
            )
            processor_version = (
                probe.get("processor_version") if isinstance(probe, Mapping) else None
            )
            processor = probe.get("processor") if isinstance(probe, Mapping) else None
            identity = {
                "artifact_id": artefact.artifact_id,
                "wheel_sha256": artefact.sha256,
                "version": artefact.version,
                "distribution": artefact.distribution,
                # The trusted resource hashes recorded by the completed import
                # probe over the installed distribution.
                "resource_sha256": dict(hashes) if isinstance(hashes, Mapping) else {},
                # The verified processor identity: the declared key and version the
                # candidate registered, and the callable that registration resolved.
                "processor": processor,
                "processor_key": processor_key,
                "processor_version": processor_version,
            }
    return {
        "schema_version": RELEASE_EVIDENCE_SCHEMA_VERSION,
        "sanitized": True,
        "verdict": verdict,
        # A passing identity requires the completed installed stage's trusted
        # resource hashes as well as the artefact facts; anything less is not a
        # passing identity and must never be captured as one. The processor triple
        # is part of that: an identity that cannot name the verified registration
        # may not pass, or parity would judge the roles against an unpinned callable.
        "passing": passing
        and identity is not None
        and bool(identity["resource_sha256"])
        and _verified_processor(identity),
        "identity": identity,
        "report": dict(report),
    }


def _verified_processor(identity: Mapping[str, object]) -> bool:
    """Whether an identity block states a verified processor registration."""
    return (
        bool(identity.get("processor"))
        and bool(identity.get("processor_key"))
        and as_processor_version(identity.get("processor_version")) is not None
    )


def run_release_check(
    repository_root: Path,
    json_output: bool = False,
    stream: TextIO | None = None,
) -> int:
    """Run the explicit offline release check and print its identity.

    This is the command-line contract used by the release gate: it takes the
    candidate, the approved wheelhouse and the pinned artifact id from the
    environment, runs the check, and returns a process code. ``2`` means the
    configuration was refused, ``1`` means the artefact failed a stage.

    With ``json_output`` one versioned JSON document is written to ``stream``
    (stdout by default) and every operator line stays on the logger, so a caller
    can parse the document without filtering log noise. The exit codes are
    unchanged, and a refused or failed run never emits a passing identity.
    """
    if json_output:
        _configure_logging(json_output=True)
    else:
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    destination = stream if stream is not None else sys.stdout
    try:
        wheelhouse = wheelhouse_from_environment()
        artifact_id = os.environ.get(RELEASE_ARTIFACT_ID_ENV, "").strip()
        report = check_installed_release(
            repository_root=repository_root,
            artifact_id=artifact_id,
            timeout_s=TIMEOUT_BUILD_S,
            wheelhouse=wheelhouse,
        )
    except ReleaseCheckError as error:
        logger.error("the release check cannot start: %s", error)
        if json_output:
            _emit_json(
                destination,
                {
                    "schema_version": RELEASE_EVIDENCE_SCHEMA_VERSION,
                    "sanitized": True,
                    "verdict": "refused",
                    "passing": False,
                    "identity": None,
                    "report": None,
                },
            )
        return 2
    identity = release_artifact_identity(report)
    logger.info(
        "artifact %s digest sha256:%s version %s verdict %s",
        identity.artifact_id,
        identity.sha256 or "<none>",
        identity.version or "<none>",
        report["verdict"],
    )
    if json_output:
        _emit_json(destination, release_identity_document(report))
    return 0 if report["verdict"] == "ok" else 1


def _emit_json(stream: TextIO, document: Mapping[str, object]) -> None:
    """Write exactly one JSON document and nothing else to ``stream``."""
    json.dump(document, stream, indent=2, sort_keys=True)
    stream.write("\n")
    stream.flush()


def _configure_logging(json_output: bool) -> None:
    """Install one console handler, on stderr, so stdout stays JSON-only in JSON mode."""
    log = logging.getLogger()
    if log.handlers:
        return
    handler = logging.StreamHandler(sys.stderr if json_output else sys.stdout)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)


class ReleaseCommand(StrEnum):
    """Which command the module's process entry runs."""

    # The explicit release gate: build, install and probe the artefact.
    FULL_CHECK = "full_check"
    # The digest preflight alone: report the wheelhouse verdict, acquire nothing.
    DRY_RUN = "dry_run"
    # The published preparation list: the wheelhouse a complete install needs.
    WHEELHOUSE_PLAN = "wheelhouse_plan"


@dataclass(frozen=True)
class DispatcherOptions:
    """The command line the module's entry was given, in typed form."""

    command: ReleaseCommand
    json_output: bool
    artifact_id: str

    @property
    def dry_run(self) -> bool:
        return self.command == ReleaseCommand.DRY_RUN


def dispatcher_options(arguments: Sequence[str]) -> DispatcherOptions:
    """Parse the entry's flags without a third-party parser.

    ``--dry-run`` selects the preflight; ``--wheelhouse-plan`` selects the
    preparation list; the two acquire nothing and are mutually exclusive.
    ``--json`` selects the one-document output; ``--artifact-id`` supplies the
    release identity the document echoes, so the documented command never depends
    on an exported variable.
    """
    tokens = list(arguments)
    if "--dry-run" in tokens and "--wheelhouse-plan" in tokens:
        raise ReleaseCheckError(
            "--dry-run and --wheelhouse-plan are mutually exclusive"
        )
    artifact_id = ""
    for index, token in enumerate(tokens):
        if token == "--artifact-id":
            following = tokens[index + 1] if index + 1 < len(tokens) else ""
            if not following or following.startswith("--"):
                raise ReleaseCheckError("--artifact-id needs a value")
            artifact_id = following
        elif token.startswith("--artifact-id="):
            artifact_id = token.split("=", 1)[1]
    if "--wheelhouse-plan" in tokens:
        command = ReleaseCommand.WHEELHOUSE_PLAN
    elif "--dry-run" in tokens:
        command = ReleaseCommand.DRY_RUN
    else:
        command = ReleaseCommand.FULL_CHECK
    return DispatcherOptions(
        command=command,
        json_output="--json" in tokens,
        artifact_id=artifact_id,
    )


def run_entry(arguments: Sequence[str]) -> int:
    """Run the command the process entry was asked for.

    The artifact id, when the command line supplies one, is put into the
    environment the check reads, so the full check and the dry run agree on where
    it comes from and neither needs an exported variable.
    """
    options = dispatcher_options(arguments)
    if options.artifact_id:
        os.environ[RELEASE_ARTIFACT_ID_ENV] = options.artifact_id
    root = Path(__file__).resolve().parents[2]
    if options.command is ReleaseCommand.WHEELHOUSE_PLAN:
        # The plan only ever writes its one JSON document, so logging stays on
        # stderr and stdout remains parseable.
        _configure_logging(json_output=True)
        return run_wheelhouse_plan(repository_root=root, stream=sys.stdout)
    if options.dry_run:
        # A dry run only ever writes its one JSON document, so logging stays on
        # stderr and stdout remains parseable.
        _configure_logging(json_output=True)
        return run_dry_run(repository_root=root, stream=sys.stdout)
    return run_release_check(root, json_output=options.json_output)


if __name__ == "__main__":  # pragma: no cover - process entry point
    raise SystemExit(run_entry(sys.argv[1:]))


__all__ = [
    "AdmittedFileType",
    "API_ROLE",
    "BAKED_SOURCE_PINS",
    "build_wheel_script",
    "BUILD_TOOLCHAIN",
    "check_installed_release",
    "collect_role_evidence",
    "compare_role_reports",
    "CONTAINER_NAME_PREFIX",
    "CONTAINER_OWNER_LABEL",
    "CONTAINER_OWNER_VALUE",
    "CONTAINER_ROLE_LABEL",
    "CONTAINER_ROLES",
    "CONTAINER_RUN_LABEL",
    "declared_callable",
    "declared_registration",
    "RegistrationVerdict",
    "CLEANUP_ROLE",
    "CLEANUP_SCRIPT",
    "handshake_cleanup_command",
    "HandshakeCleanerLike",
    "HandshakeCleanup",
    "NamedVolumeHandshakeCleaner",
    "ContainerCleanup",
    "ContainerLifecycle",
    "ContainerLifecycleLike",
    "ContainerOwnership",
    "credential_snapshot",
    "CLEANUP_TIMEOUT_S",
    "EDITABLE_IMAGE_MODE",
    "environment_line",
    "error_name",
    "guard_command",
    "guard_environment",
    "inspect_wheel",
    "install_wheel_script",
    "interpreter_python_tag",
    "LOCK_FILE_NAME",
    "LockedWheel",
    "mime_verdict",
    "MISSING_WHEELS_LIMIT",
    "parse_lock_wheels",
    "PINNED_CHARTS",
    "PINNED_CONTROLS",
    "PINNED_DISTRIBUTION_VERSION",
    "PINNED_MEASURES",
    "PINNED_MIGRATION_HEAD",
    "PINNED_MIME_TYPES",
    "PINNED_PACKAGE_KEY",
    # Historical: the v1 callable name. Kept for the legacy-declaration test and
    # for readers of older evidence; no gate or expectation derives from it any
    # more -- the declared registration and its resolved callable do.
    "PINNED_PROCESSOR",
    "PINNED_QUEUE",
    "PINNED_QUEUE_JOB",
    "PINNED_RESOURCES",
    "PINNED_STAGING_ROOT",
    "preflight_wheelhouse",
    "prepare_workspace",
    "PROBE_MARKER",
    "probe_mime_verdicts",
    "probe_role",
    "read_project_table",
    "read_credential_environment",
    "REDACTED",
    "RefusedFileType",
    "remove_credential_snapshot",
    "RELEASE_ARTIFACT_ID_ENV",
    "release_artifact_identity",
    "RELEASE_WHEELHOUSE_ENV",
    "RELEASE_WHEELHOUSE_MARKER",
    "ReleaseArtifactIdentity",
    "ReleaseCheckError",
    "ReleaseStage",
    "resource_digests",
    "role_baked_source_ok",
    "role_commands",
    "role_environment",
    "ROLE_ENVIRONMENT_KEYS",
    "ROLE_INTERPRETER",
    "role_manifest",
    "ParityOutcome",
    "ParityPreflight",
    "ParityRequest",
    "ParityRun",
    "parity_preflight",
    "parity_role_candidates",
    "parity_transport",
    "role_container_name",
    "run_role_parity",
    "ROLE_MARKER",
    "ROLE_PARITY_FIELDS",
    "role_run_command",
    "ROLE_SCRIPT",
    "role_source_is_unshadowed",
    "ROLE_TIMEOUT_S",
    "RoleCandidate",
    "RoleParityFailure",
    "RoleProbe",
    "ROLES",
    "RoleTransport",
    "run_release_check",
    "run_subprocess",
    "run_wheelhouse_plan",
    "sanitize_text",
    "serialize_report",
    "stage_evidence",
    "SubprocessResult",
    "supported_tags",
    "synthetic_csv_bytes",
    "synthetic_member_bytes",
    "verify_wheelhouse_digests",
    "wheel_applies_here",
    "wheel_tags",
    "wheelhouse_from_environment",
    "wheelhouse_requirements",
    "WHEELHOUSE_PLAN_SCHEMA_VERSION",
    "WheelInspection",
    "WORKER_ROLE",
]


# --- The operator parity command ---------------------------------------------


# The stable codes the parity command reports before it ever starts Docker.
class ParityPreflight(StrEnum):
    """Why the parity command refused to start, with no probe attempted."""

    EVIDENCE_UNREADABLE = "evidence_unreadable"
    EVIDENCE_NOT_PASSING = "evidence_not_passing"
    CANDIDATE_MISMATCH = "candidate_mismatch"
    RESOURCE_DIGESTS_MISSING = "resource_digests_missing"
    STAGING_RUN_ID_INVALID = "staging_run_id_invalid"
    DATABASE_COORDINATES_INCOMPLETE = "database_coordinates_incomplete"
    IMAGE_NOT_IMMUTABLE = "image_not_immutable"
    PROCESSOR_MISMATCH = "processor_mismatch"
    PROCESSOR_EVIDENCE_MISSING = "processor_evidence_missing"
    NETWORK_MISSING = "network_missing"
    DATABASE_MISSING = "database_missing"
    STAGING_MISSING = "staging_missing"
    # A credential was supplied as a value instead of through the env file.
    CREDENTIAL_MUST_BE_FILE = "credential_must_be_file"
    # The operator's env file is missing, too permissive, or inside the evidence.
    CREDENTIAL_FILE_INVALID = "credential_file_invalid"
    TIMEOUT_INVALID = "timeout_invalid"


class ParityRun(StrEnum):
    """The distinct outcome of one paired run, before or after the probes.

    ``PARITY_TIMEOUT`` is separate from ``PARITY_FAILED`` so an operator can
    tell a pair that disagreed from a pair that never settled under its bound.
    """

    PREFLIGHT_REFUSED = "preflight_refused"
    PARITY_OK = "parity_ok"
    PARITY_FAILED = "parity_failed"
    PARITY_TIMEOUT = "parity_timeout"


@dataclass(frozen=True)
class ParityRequest:
    """Everything the operator states explicitly, with no hidden default.

    ``network`` and ``staging_source`` name the deployment's own network and the
    staging volume both role containers share. ``database_environment`` carries
    the ``DATABASE__*`` **coordinates** (host, port, name, user), which are not
    secret and travel as ``--env`` pairs.

    A credential is stated by path, never by value: ``env_file`` is an
    operator-owned file that Docker reads through ``--env-file``. It must exist,
    be mode ``0600`` and lie outside the evidence tree; its **path** is the only
    thing in argv, and no secret value ever reaches argv, the comparison
    document or the logs.
    """

    evidence: Mapping[str, object]
    artifact_id: str
    api_image: str
    worker_image: str
    network: str
    staging_source: str
    staging_root: str
    staging_run_id: str
    staging_challenge: str
    timeout_s: float
    database_environment: Mapping[str, str]
    env_file: Path | None = None
    # The evidence tree the run publishes into; the env file must not live there.
    evidence_root: Path | None = None
    editor_mode: str = EDITABLE_IMAGE_MODE


@dataclass(frozen=True)
class ParityOutcome:
    """The distinct result of the command: refusal before Docker, or a verdict."""

    outcome: str
    preflight: ParityPreflight | None = None
    comparison: Mapping[str, object] | None = None

    def as_document(self) -> dict[str, object]:
        """A sanitized, publishable document; never a credential or a host path."""
        return {
            "outcome": self.outcome,
            "preflight": None if self.preflight is None else self.preflight.value,
            "comparison": None if self.comparison is None else dict(self.comparison),
        }


_DATABASE_COORDINATE_KEYS: Final[tuple[str, ...]] = (
    "DATABASE__HOST",
    "DATABASE__PORT",
    "DATABASE__DBNAME",
    "DATABASE__USER",
)
# A staging run identifier is the UUID the staging guard namespaces by, so
# anything else cannot name one per-run staging namespace.
_STAGING_RUN_ID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_PORT = re.compile(r"^[0-9]{1,5}$")


def _database_coordinates_problem(coordinates: Mapping[str, str]) -> str | None:
    """Why the explicit ``DATABASE__*`` coordinates cannot be used, if they cannot.

    A probe reads the observed migration head through exactly these coordinates,
    so a missing host or user, or a port that is not a TCP port, would make the
    probe fail after it started instead of refusing before Docker. Only the
    non-secret keys are inspected; a credential never travels this way.
    """
    for key in _DATABASE_COORDINATE_KEYS:
        if not str(coordinates.get(key, "")).strip():
            return f"the database coordinates must include {key}"
    port = str(coordinates["DATABASE__PORT"]).strip()
    if not _PORT.match(port) or not 1 <= int(port) <= 65535:
        return "the database port is not a TCP port"
    return None


def _evidence_refusal(
    evidence: Mapping[str, object], request: ParityRequest
) -> tuple[ParityPreflight, str] | None:
    """Why the accepted evidence document cannot state the candidate, if it cannot.

    The document must pass, and its verdict must agree with its identity: a
    "failed" verdict beside a populated identity is contradictory and neither
    side may be trusted. The identity must name the artifact the operator states,
    carry a real wheel SHA-256, and list **exactly** the package's pinned
    resource roles — the manifest file included — each with a real SHA-256. A
    merely non-empty or partial map is refused, and the manifest digest is
    therefore always present rather than left optional.
    """
    if evidence.get("schema_version") != RELEASE_EVIDENCE_SCHEMA_VERSION:
        return (
            ParityPreflight.EVIDENCE_UNREADABLE,
            "the evidence document has an unknown schema",
        )
    identity = _mapping(evidence.get("identity"))
    if evidence.get("passing") is not True or identity == {}:
        return ParityPreflight.EVIDENCE_NOT_PASSING, "the installed report did not pass"
    if evidence.get("verdict") != "ok":
        return (
            ParityPreflight.EVIDENCE_NOT_PASSING,
            "the report's verdict contradicts its passing identity",
        )
    if str(identity.get("artifact_id", "")) != request.artifact_id.strip():
        return (
            ParityPreflight.CANDIDATE_MISMATCH,
            "the evidence names a different artifact",
        )
    if not _is_sha256(str(identity.get("wheel_sha256", ""))):
        return (
            ParityPreflight.CANDIDATE_MISMATCH,
            "the evidence carries no wheel digest",
        )
    digests = _mapping(identity.get("resource_sha256"))
    if set(digests) != set(PINNED_RESOURCES):
        return (
            ParityPreflight.RESOURCE_DIGESTS_MISSING,
            "the evidence must name exactly the package's pinned resources",
        )
    if any(not _is_sha256(str(value)) for value in digests.values()):
        return (
            ParityPreflight.RESOURCE_DIGESTS_MISSING,
            "a resource digest is not a SHA-256",
        )
    if not _verified_processor(identity):
        # An identity from before the processor registration was recorded (the
        # 045/046 shape) stays readable history but cannot qualify a new verdict:
        # judging the roles would need a callable expectation nobody verified.
        return (
            ParityPreflight.PROCESSOR_EVIDENCE_MISSING,
            "the evidence names no verified processor registration",
        )
    if not _processor_evidence_resolves(identity):
        # The evidence states a registration whose resolved callable is not the one
        # it names, so the installed run fell back to a callable the declaration
        # does not serve. Judging the roles against that echo would bless the very
        # fallback this gate exists to refuse.
        return (
            ParityPreflight.PROCESSOR_MISMATCH,
            "the evidence's processor is not the callable its registration resolves",
        )
    return None


def _processor_evidence_resolves(identity: Mapping[str, object]) -> bool:
    """Whether the evidence's callable is what its declared registration resolves."""
    version = as_processor_version(identity.get("processor_version"))
    key = str(identity.get("processor_key", ""))
    callable_name = str(identity.get("processor", ""))
    if version is None or not key:
        return False
    try:
        return declared_callable(key, version) == callable_name
    except (ValueError, KeyError, TypeError):
        return False


def parity_preflight(
    request: ParityRequest,
) -> tuple[ParityPreflight, str] | None:
    """Every refusal the command must make before Docker is ever invoked.

    Each check reads only the accepted evidence document and the request, so a
    refusal can be proven without a container, a network or a database.
    """
    evidence = _mapping(request.evidence)
    refusal = _evidence_refusal(evidence, request)
    if refusal is not None:
        return refusal
    for image in (request.api_image, request.worker_image):
        if not _is_immutable_image(image):
            return (
                ParityPreflight.IMAGE_NOT_IMMUTABLE,
                "a role image is not a digest-pinned reference",
            )
    if request.editor_mode not in IMAGE_MODES:
        return (
            ParityPreflight.CANDIDATE_MISMATCH,
            "the editor mode is not a documented one",
        )
    if not request.timeout_s > 0 or not math.isfinite(request.timeout_s):
        return (
            ParityPreflight.TIMEOUT_INVALID,
            "the role timeout must be finite and positive",
        )
    if not request.network or request.network == "none":
        return ParityPreflight.NETWORK_MISSING, "an owned network is required"
    if not request.database_environment:
        return (
            ParityPreflight.DATABASE_MISSING,
            "the owned database coordinates are required",
        )
    if any(key in ROLE_SECRET_KEYS for key in request.database_environment):
        return (
            ParityPreflight.CREDENTIAL_MUST_BE_FILE,
            "a database credential must be supplied through the environment file",
        )
    coordinates_problem = _database_coordinates_problem(request.database_environment)
    if coordinates_problem is not None:
        return ParityPreflight.DATABASE_COORDINATES_INCOMPLETE, coordinates_problem
    if (
        not request.staging_source
        or not request.staging_run_id
        or not request.staging_challenge
    ):
        return ParityPreflight.STAGING_MISSING, "the owned staging identity is required"
    if not _STAGING_RUN_ID.match(request.staging_run_id):
        return (
            ParityPreflight.STAGING_RUN_ID_INVALID,
            "the staging run id must be a UUID",
        )
    if request.env_file is not None:
        try:
            validate_env_file(request.env_file, report_root=request.evidence_root)
        except ReleaseCheckError:
            return (
                ParityPreflight.CREDENTIAL_FILE_INVALID,
                "the environment file must exist, be mode 0600 and sit outside the evidence tree",
            )
    return None


def _is_sha256(value: str) -> bool:
    return len(value) == 64 and all(
        character in "0123456789abcdef" for character in value.lower()
    )


def parity_manifest(request: ParityRequest) -> dict[str, object]:
    """The validated candidate manifest both roles are judged against.

    The processor expectation is the **verified triple** the accepted installed
    evidence carries -- the declared key and version plus the callable that
    registration resolved -- so the roles are judged against what the candidate's
    own installed run proved, never against a historical callable name. The
    preflight refuses evidence without that triple before this is reached.
    """
    identity = _mapping(request.evidence.get("identity"))
    resources = _mapping(identity.get("resource_sha256"))
    digests = {str(name): str(value) for name, value in resources.items()}
    version = as_processor_version(identity.get("processor_version"))
    if version is None:
        # The preflight refuses an identity without the triple, so this cannot be
        # reached from ``run_role_parity``; a direct caller gets a typed refusal.
        raise ReleaseCheckError("the evidence names no verified processor version")
    return role_manifest(
        artifact_id=request.artifact_id.strip(),
        sha256=str(identity.get("wheel_sha256", "")),
        processor=str(identity.get("processor", "")),
        processor_key=str(identity.get("processor_key", "")),
        processor_version=version,
        editor_mode=request.editor_mode,
        api_image=request.api_image,
        worker_image=request.worker_image,
        timeout_s=request.timeout_s,
        wheel_sha256s=digests,
        manifest_sha256=_manifest_digest(resources),
    )


def _manifest_digest(resources: Mapping[str, object]) -> str:
    """The candidate manifest's own digest from the accepted evidence.

    The preflight requires the evidence to name **exactly** the package's pinned
    resources, the manifest file included, so this value is always present and a
    real SHA-256. It is still validated here so the comparator can never receive
    an empty or malformed digest and silently skip the check.
    """
    declared = resources.get("manifest.json")
    if isinstance(declared, str) and _is_sha256(declared):
        return declared
    raise ReleaseCheckError("the accepted evidence carries no manifest digest")


def parity_role_candidates(
    request: ParityRequest, manifest: Mapping[str, object]
) -> dict[str, RoleCandidate]:
    """One candidate per role: the same validated evidence contract for both.

    Each candidate also carries the run-scoped container identity derived from
    the validated staging run UUID, so both role commands name and label the
    container they start and the run can settle exactly those containers.
    """
    return {
        role: RoleCandidate(
            role=role,
            image=str(manifest[f"{role}_image"]),
            staging_root=request.staging_root,
            staging_source=request.staging_source,
            staging_run_id=request.staging_run_id,
            staging_challenge=request.staging_challenge,
            database_environment=dict(request.database_environment),
            artifact_id=str(manifest["artifact_id"]),
            artifact_sha256=str(manifest["sha256"]),
            container=ContainerOwnership.for_run(request.staging_run_id, role),
        )
        for role in ROLES
    }


def parity_transport(request: ParityRequest) -> RoleTransport:
    """The bounded surface both role probes run through, from the request only."""
    return RoleTransport(network=request.network, timeout_s=request.timeout_s)


def _handshake_references() -> tuple[str, str]:
    """The current handshake's own challenge and response references.

    They are relative to one run's ``BatchStaging`` namespace, so removing them
    can never reach another run's files or any unrelated staging data.
    """
    namespace = "handshake"
    return namespace + "/challenge", namespace + "/response"


# The cleanup container runs the installed distribution's own staging guard, so
# it removes the pair through exactly the boundary the probes used. It prints one
# marker line carrying only a boolean per reference: no path, no content.
CLEANUP_SCRIPT = (
    "import json, sys, uuid\n"
    "from mkobi.utils.batch_staging import BatchStaging\n"
    "root, run_id, challenge, response = sys.argv[1:]\n"
    "staging = BatchStaging(root, uuid.UUID(run_id))\n"
    "removed = {}\n"
    "for name, reference in (('challenge', challenge), ('response', response)):\n"
    "    staging.remove(reference)\n"
    "    removed[name] = not staging.resolve(reference).exists()\n"
    f"print({CLEANUP_MARKER!r} + json.dumps(removed, sort_keys=True))\n"
)


def handshake_cleanup_command(
    *,
    image: str,
    volume: str,
    staging_root: str,
    run_id: str,
    transport: RoleTransport | None = None,
    container: ContainerOwnership | None = None,
) -> list[str]:
    """The one bounded, offline container that cleans this run's handshake pair.

    It mounts **exactly** the owned named volume at the staging root, joins no
    network, runs the role interpreter against the installed distribution, and
    passes only the run UUID and the two fixed references. It is owned and named
    like a role container, so a killed client is settled by the same lifecycle;
    it never removes the volume itself.
    """
    surface = transport if transport is not None else RoleTransport()
    if not _IMAGE_REFERENCE.match(image):
        raise ReleaseCheckError(f"not a container image reference: {image!r}")
    if not _OWNED_VOLUME.match(volume):
        raise ReleaseCheckError(f"not an owned named volume: {volume!r}")
    if not staging_root.startswith("/") or ".." in staging_root.split("/"):
        raise ReleaseCheckError(f"not an absolute staging root: {staging_root!r}")
    canonical = _canonical_run_id(run_id)
    ownership = (
        container
        if container is not None
        else ContainerOwnership.for_cleanup(canonical)
    )
    if ownership.role != CLEANUP_ROLE:
        raise ReleaseCheckError("the cleanup container ownership names another role")
    identity = ["--name", ownership.name]
    for key, value in ownership.labels().items():
        identity.extend(("--label", f"{key}={value}"))
    challenge, response = _handshake_references()
    return [
        surface.docker,
        "run",
        "--rm",
        *identity,
        # No network: the cleanup reads and writes only the owned volume.
        "--network",
        "none",
        "--mount",
        f"type=volume,source={volume},target={staging_root},readonly=false",
        "--entrypoint",
        ROLE_INTERPRETER,
        image,
        "-I",
        "-c",
        CLEANUP_SCRIPT,
        staging_root,
        canonical,
        challenge,
        response,
    ]


class NamedVolumeHandshakeCleaner:
    """Cleans a run's handshake pair on an owned named volume, from outside it.

    The host cannot reach a named volume, so this starts one bounded container
    that mounts it and applies the same ``BatchStaging`` removal the probes used.
    It reports success only when the container runs cleanly **and** reports both
    references absent; anything else is ``False``, which the run turns into a
    typed refusal. It never removes the volume, and it never mounts a host path.

    The cleanup container is owned and named like a role container, so a killed
    ``docker run`` client could otherwise leave it running. It is therefore
    settled through the same ``lifecycle`` as the role containers: a container
    left running is stopped and verified terminal, and a container that cannot be
    proved gone makes the cleanup ``False``.
    """

    def __init__(
        self,
        transport: RoleTransport | None = None,
        execute: Callable[..., SubprocessResult] | None = None,
        lifecycle: ContainerLifecycleLike | None = None,
    ) -> None:
        self.transport = transport if transport is not None else RoleTransport()
        self.execute = execute if execute is not None else run_subprocess
        self.lifecycle = lifecycle

    def remove_handshake(self, volume: str, run_id: str, staging_root: str) -> bool:
        """Remove this run's pair on ``volume``; ``True`` only when both are absent."""
        image = self.transport.cleanup_image
        if not image:
            logger.warning("no cleanup image was named for the named staging volume")
            return False
        ownership = ContainerOwnership.for_cleanup(run_id)
        try:
            argv = handshake_cleanup_command(
                image=image,
                volume=volume,
                staging_root=staging_root,
                run_id=run_id,
                transport=self.transport,
                container=ownership,
            )
        except ReleaseCheckError:
            logger.warning(
                "the named-volume handshake cleanup was refused before Docker"
            )
            return False
        try:
            result = self.execute(
                argv,
                timeout_s=self.transport.cleanup_timeout_s,
                environment=guard_environment({}),
                cwd=Path.cwd(),
            )
        finally:
            # The client may have timed out while its container kept running.
            settled = self._settle(ownership)
        if not settled:
            logger.warning("the cleanup container could not be proved gone")
            return False
        if not result.ok:
            logger.warning(
                "the named-volume handshake cleanup container did not succeed"
            )
            return False
        return _cleanup_reported_absent(result.stdout)

    def _settle(self, ownership: ContainerOwnership) -> bool:
        """Stop and verify the cleanup container, or report it could not be proved."""
        if self.lifecycle is None:
            return True
        try:
            verdicts = dict(self.lifecycle.settle([ownership]))
        except Exception as error:  # noqa: BLE001 - every lifecycle failure is a refusal
            logger.warning(
                "the cleanup container could not be settled: %s", type(error).__name__
            )
            return False
        verdict = verdicts.get(CLEANUP_ROLE)
        if verdict is ContainerCleanup.UNPROVED:
            return False
        return True


def _cleanup_reported_absent(stdout: str) -> bool:
    """True only when the cleanup container states both references are absent."""
    for line in stdout.splitlines():
        if not line.startswith(CLEANUP_MARKER):
            continue
        try:
            reported: object = json.loads(line[len(CLEANUP_MARKER) :])
        except json.JSONDecodeError:
            return False
        if not isinstance(reported, dict):
            return False
        return reported.get("challenge") is True and reported.get("response") is True
    return False


def _remove_current_handshake(
    staging_source: str,
    run_id: str,
    cleaner: HandshakeCleanerLike | None = None,
    *,
    staging_root: str = PINNED_STAGING_ROOT,
) -> HandshakeCleanup:
    """Remove only this run's challenge and response after both probes settle.

    A role container removes its own pair on the happy path, and on failure the
    API half may not have reached that point. An absolute host directory is
    reachable here, so it is cleared through the same ``BatchStaging`` guard the
    probe uses. A named volume is reachable only inside a container, so it is
    cleared through ``cleaner`` (one bounded, offline cleanup container). In both
    cases a removal that cannot be proved is :data:`HandshakeCleanup.FAILED`,
    never an assumed absence.
    """
    if not staging_source:
        return HandshakeCleanup.NOT_REQUIRED
    if not os.path.isabs(staging_source):
        return _named_volume_handshake(staging_source, run_id, cleaner, staging_root)
    from mkobi.utils.batch_staging import BatchStaging

    try:
        staging = BatchStaging(staging_source, uuid.UUID(run_id))
    except (ValueError, OSError):
        logger.warning("the bind staging source could not be addressed")
        return HandshakeCleanup.FAILED
    cleaned = True
    for reference in _handshake_references():
        try:
            staging.remove(reference)
            cleaned = cleaned and not staging.resolve(reference).exists()
        except (OSError, AppException):
            logger.warning("could not remove this run's staging handshake file")
            cleaned = False
    return HandshakeCleanup.CLEANED if cleaned else HandshakeCleanup.FAILED


def _named_volume_handshake(
    volume: str,
    run_id: str,
    cleaner: HandshakeCleanerLike | None,
    staging_root: str,
) -> HandshakeCleanup:
    """Clean a run's pair on a named volume, or refuse if it cannot be proved.

    ``cleaner`` is the run's own bounded cleanup container. Without one (an
    injected collector owns its staging), a named volume cannot be addressed from
    here, so the run reports no cleanup rather than claiming an absence.
    """
    if not _OWNED_VOLUME.match(volume):
        return HandshakeCleanup.FAILED
    if cleaner is None:
        return HandshakeCleanup.NOT_REQUIRED
    try:
        removed = cleaner.remove_handshake(volume, run_id, staging_root)
    except Exception as error:  # noqa: BLE001 - every cleanup failure is a refusal
        logger.warning("the named-volume cleanup failed: %s", type(error).__name__)
        return HandshakeCleanup.FAILED
    return HandshakeCleanup.CLEANED if removed else HandshakeCleanup.FAILED


def _probe_pair(
    candidates: Mapping[str, RoleCandidate],
    transport: RoleTransport,
    env_file: Path | None,
    collector: Callable[[RoleCandidate, RoleTransport, Path | None], dict[str, object]],
    deadline: float,
    *,
    staging_source: str = "",
    staging_run_id: str = "",
) -> tuple[dict[str, dict[str, object]], dict[str, str], list[str]]:
    """Start every role probe, then settle the whole pair under one deadline.

    Both probes are started **before** either is awaited, because the API's
    staging handshake waits for the worker to answer it. Each probe is joined
    only until the one shared ``deadline``; a probe still running then is
    reported as timed out rather than allowed to hold the command open.

    A probe that settles only *after* the command gave up on it must not rewrite
    the verdict it already recorded: it was timed out at the deadline, and a late
    client error is not a refusal. Only a role that was still awaited may record
    a refusal.

    Returns the settled reports by role, the role-labelled failure of each probe
    that did not produce a report (``refused`` or ``timeout``), and the roles
    whose probe could not be settled in time.
    """
    reports: dict[str, dict[str, object]] = {}
    failures: dict[str, str] = {}
    late = threading.Event()
    timed_out: set[str] = set()
    guard = threading.Lock()

    def record(role: str, failure: str) -> None:
        """Record a probe's failure unless the deadline already settled it."""
        with guard:
            if role not in timed_out:
                failures[role] = failure

    def run_role(role: str, candidate: RoleCandidate) -> None:
        try:
            report = collector(candidate, transport, env_file)
        except ReleaseCheckError:
            failure = RoleParityFailure.PROBE_REFUSED.value
            logger.warning("the %s role probe refused to report evidence", role)
        except Exception as error:  # noqa: BLE001 - every probe failure is typed below
            failure = RoleParityFailure.PROBE_REFUSED.value
            logger.warning("the %s role probe failed: %s", role, type(error).__name__)
        else:
            with guard:
                reports[role] = report
            _settle_handshake_after_late_probe(late, staging_source, staging_run_id)
            return
        record(role, failure)
        _settle_handshake_after_late_probe(late, staging_source, staging_run_id)

    threads: dict[str, threading.Thread] = {}
    for role, candidate in candidates.items():
        thread = threading.Thread(
            target=run_role,
            args=(role, candidate),
            name=f"role-probe-{role}",
            daemon=True,
        )
        threads[role] = thread
        thread.start()

    unsettled: list[str] = []
    for role, thread in threads.items():
        remaining = deadline - time.monotonic()
        thread.join(max(0.0, remaining))
        if thread.is_alive():
            unsettled.append(role)
            with guard:
                timed_out.add(role)
                failures[role] = RoleParityFailure.PROBE_TIMEOUT.value
    # From here on, a probe that is still running may write its half of the
    # handshake after the command has already cleaned up. Mark the run late so
    # that such a probe, when it finally returns, clears this run's pair once
    # more — bounded, and never blocking the command.
    if unsettled:
        late.set()
        _remove_current_handshake(staging_source, staging_run_id)
    return reports, failures, unsettled


def _settle_handshake_after_late_probe(
    late: threading.Event, staging_source: str, staging_run_id: str
) -> None:
    """Clear this run's pair once more if the command already gave up on it.

    A probe that outlived the shared deadline may write its challenge or response
    after ``run_role_parity`` has returned. When it finally finishes it removes
    only this run's own pair, so the last write is always followed by a cleanup
    and the staging root never keeps a stale handshake. It never waits on another
    probe and never touches unrelated staging data.

    Only an absolute bind path is settled here: it is the one the finishing probe
    thread can address without starting a container. A named volume is settled by
    the command's own bounded cleanup container before it returns.
    """
    if (
        late.is_set()
        and staging_source
        and staging_run_id
        and os.path.isabs(staging_source)
    ):
        _remove_current_handshake(staging_source, staging_run_id)


def _pair_failure_comparison(
    failures: Mapping[str, str],
    unsettled: Sequence[str],
    manifest: Mapping[str, object],
) -> dict[str, object]:
    """The sanitized verdict of a pair whose probes did not both report.

    It carries stable reason codes, the roles that could not report, and the
    candidate identity the pair was judged against — never a host path, a
    credential or a staging challenge.
    """
    reasons = sorted({failure for failure in failures.values()})
    comparison: dict[str, object] = {
        "ok": False,
        "reasons": reasons,
        "failed_roles": sorted(failures),
        "evidence": {"identity": _manifest_identity(manifest)},
    }
    if RoleParityFailure.PROBE_REFUSED.value in reasons:
        comparison["refused_roles"] = sorted(
            role
            for role, failure in failures.items()
            if failure == RoleParityFailure.PROBE_REFUSED.value
        )
    if RoleParityFailure.PROBE_TIMEOUT.value in reasons:
        comparison["timed_out_roles"] = sorted(
            role
            for role, failure in failures.items()
            if failure == RoleParityFailure.PROBE_TIMEOUT.value
        )
    if unsettled:
        logger.warning(
            "the role probes for %s did not settle within the run bound",
            ", ".join(unsettled),
        )
    return comparison


def _reason_codes(comparison: Mapping[str, object]) -> list[str]:
    """The stable reason codes a comparison document carries."""
    reasons = comparison.get("reasons")
    if not isinstance(reasons, list):
        return []
    return [str(reason) for reason in reasons]


def _cleanup_comparison(
    comparison: Mapping[str, object], cleanup: Mapping[str, ContainerCleanup]
) -> dict[str, object]:
    """Attach the per-role container verdict and refuse an unproved cleanup."""
    document = dict(comparison)
    document["container_cleanup"] = {
        role: verdict.value for role, verdict in sorted(cleanup.items())
    }
    unproved = sorted(
        role
        for role, verdict in cleanup.items()
        if verdict is ContainerCleanup.UNPROVED
    )
    if unproved:
        document["cleanup_unproved_roles"] = unproved
        existing = document.get("reasons")
        reasons = (
            [str(reason) for reason in existing] if isinstance(existing, list) else []
        )
        if RoleParityFailure.CONTAINER_CLEANUP_UNPROVED.value not in reasons:
            reasons.append(RoleParityFailure.CONTAINER_CLEANUP_UNPROVED.value)
        document["reasons"] = reasons
        document["ok"] = False
    return document


def _handshake_comparison(
    comparison: Mapping[str, object], handshake: HandshakeCleanup
) -> dict[str, object]:
    """Attach this run's handshake verdict; a cleanup that failed is a refusal."""
    document = dict(comparison)
    document["handshake_cleanup"] = handshake.value
    if handshake is not HandshakeCleanup.FAILED:
        return document
    reasons = _reason_codes(document)
    if RoleParityFailure.HANDSHAKE_CLEANUP_FAILED.value not in reasons:
        reasons.append(RoleParityFailure.HANDSHAKE_CLEANUP_FAILED.value)
    document["reasons"] = reasons
    document["ok"] = False
    return document


def _container_verdicts(
    lifecycle: ContainerLifecycleLike,
    candidates: Mapping[str, RoleCandidate],
) -> dict[str, ContainerCleanup] | None:
    """Settle every owned role container, or report that it could not be proved."""
    owned = [
        candidate.container for candidate in candidates.values() if candidate.container
    ]
    if not owned:
        return None
    try:
        return dict(lifecycle.settle(owned))
    except Exception as error:  # noqa: BLE001 - every lifecycle failure is a refusal
        logger.warning(
            "the owned role containers could not be settled: %s", type(error).__name__
        )
        return {container.role: ContainerCleanup.UNPROVED for container in owned}


def run_role_parity(
    request: ParityRequest,
    *,
    collect: Callable[[RoleCandidate, RoleTransport, Path | None], dict[str, object]]
    | None = None,
    lifecycle: ContainerLifecycleLike | None = None,
    cleaner: HandshakeCleanerLike | None = None,
) -> ParityOutcome:
    """The one operator command: preflight, then two concurrent probes, then the verdict.

    ``collect`` is the existing role collector, injected for the command tests.
    It is called only after every preflight check passes, so a refusal provably
    starts nothing; it receives the validated environment-file path, never a
    secret value.

    Both role probes are started before either is awaited: the API's staging
    handshake cannot complete until the worker answers, so collecting the API to
    completion first would wait out the handshake bound and refuse a pair that
    would otherwise pass. One finite deadline — the request's own bound — covers
    both probes, and the run always settles them, removes only this run's own
    handshake pair once both have settled, and reports a role-labelled,
    sanitized verdict.

    Once the deadline has passed, every role container this run named is settled
    by ``lifecycle`` under its own finite allowance. An injected collector owns
    its own containers, so the default lifecycle runs only for the real collector;
    a caller that injects one opts into the container lifecycle explicitly. A
    cleanup that cannot be proved turns the verdict into a refusal.

    This run's own handshake pair is then cleared: directly for an absolute bind
    path, or through ``cleaner`` — one bounded, offline cleanup container that
    mounts the owned named volume — for a named volume. A pair that cannot be
    proved removed is a typed ``handshake_cleanup_failed`` refusal.
    """
    refusal = parity_preflight(request)
    if refusal is not None:
        return ParityOutcome(outcome=ParityRun.PREFLIGHT_REFUSED, preflight=refusal[0])
    manifest = parity_manifest(request)
    candidates = parity_role_candidates(request, manifest)
    transport = parity_transport(request)
    # Whether the caller owns the containers and staging decides whether the run
    # performs the real cleanup; capture it before the defaults are applied.
    injected = collect is not None or lifecycle is not None or cleaner is not None
    collector = collect or (
        lambda candidate, surface, secret_file: collect_role_evidence(
            candidate, transport=surface, env_file=secret_file
        )
    )
    if lifecycle is None and collect is None:
        lifecycle = ContainerLifecycle(transport)
    snapshot: Path | None = None
    if request.env_file is not None:
        try:
            snapshot = credential_snapshot(request.env_file)
        except ReleaseCheckError:
            # The file passed the preflight moments ago, so a refusal here is a
            # race with the operator's own edit; the run still refuses before
            # Docker and never reports a value.
            return ParityOutcome(
                outcome=ParityRun.PREFLIGHT_REFUSED,
                preflight=ParityPreflight.CREDENTIAL_FILE_INVALID,
            )
    # Every probe is handed the private snapshot, never the operator's path, so
    # the validated bytes and the bytes Docker consumes are one and the same.
    env_file = snapshot
    # The cleanup container runs the installed distribution, so it uses the same
    # digest-pinned API image the probes run; only a named volume needs it.
    cleanup_transport = replace(transport, cleanup_image=request.api_image)
    deadline = time.monotonic() + request.timeout_s
    reports: dict[str, dict[str, object]] = {}
    failures: dict[str, str] = {}
    unsettled: list[str] = []
    handshake = HandshakeCleanup.NOT_REQUIRED
    try:
        reports, failures, unsettled = _probe_pair(
            candidates,
            transport,
            env_file,
            collector,
            deadline,
            staging_source=request.staging_source,
            staging_run_id=request.staging_run_id,
        )
    finally:
        # An owned container is stopped before anything else is cleaned: until
        # it is terminal, a killed client may still be writing this run's half of
        # the handshake, so the credential snapshot must outlive it too.
        cleanup = (
            _container_verdicts(lifecycle, candidates)
            if lifecycle is not None
            else None
        )
        # Success or failure, the private credential snapshot is removed once
        # both probes (and any container they own) have settled, and only this
        # run's own handshake pair is cleared; its per-run namespace and
        # unrelated staging data survive.
        if snapshot is not None:
            remove_credential_snapshot(snapshot)
        surface = cleaner
        if surface is None and not injected:
            # A real run starts one bounded cleanup container; an injected
            # collector, lifecycle or cleaner owns its own staging and containers,
            # so a caller that injects one opts into the container cleanup
            # explicitly. The cleanup container is settled through the same
            # lifecycle as the role containers.
            surface = NamedVolumeHandshakeCleaner(
                cleanup_transport, lifecycle=lifecycle
            )
        handshake = _remove_current_handshake(
            request.staging_source,
            request.staging_run_id,
            surface,
            staging_root=request.staging_root,
        )
    if failures:
        timed_out_only = all(
            failure == RoleParityFailure.PROBE_TIMEOUT.value
            for failure in failures.values()
        )
        comparison = _pair_failure_comparison(failures, unsettled, manifest)
        if cleanup is not None:
            comparison = _cleanup_comparison(comparison, cleanup)
            if RoleParityFailure.CONTAINER_CLEANUP_UNPROVED.value in _reason_codes(
                comparison
            ):
                timed_out_only = False
        comparison = _handshake_comparison(comparison, handshake)
        if handshake is HandshakeCleanup.FAILED:
            timed_out_only = False
        return ParityOutcome(
            outcome=ParityRun.PARITY_TIMEOUT
            if timed_out_only
            else ParityRun.PARITY_FAILED,
            comparison=comparison,
        )
    comparison = compare_role_reports(
        reports.get(API_ROLE), reports.get(WORKER_ROLE), manifest
    )
    if cleanup is not None:
        comparison = _cleanup_comparison(comparison, cleanup)
    comparison = _handshake_comparison(comparison, handshake)
    return ParityOutcome(
        outcome=ParityRun.PARITY_OK if comparison["ok"] else ParityRun.PARITY_FAILED,
        comparison=comparison,
    )
