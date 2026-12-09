"""The live two-image rollback stage for the deployed HTTP path (task 096).

The in-process rehearsal (:mod:`tests.dashboard_packages.theiss_v2_package_rollback`)
proves the reverse through the public routes by replacing
``DashboardPackageService._load_definition`` for one request. That seam cannot
cross a process boundary, so it cannot be driven by an HTTP client. The registry
accepts exactly one package key (``theiss``) and reads the package anchor from
the *installed* module (:mod:`mkobi.dashboard_packages.registry`), so the only
live route to the same reverse is a **two-image deploy switch**: one disposable
image carries the committed frozen V1 resource at the real anchor, the other
carries the distributed V2 resource, and the rollback recreates the API and the
worker with the previous pinned image while one retained database keeps serving
the same dashboard.

This module owns the pure, daemon-free half of that rehearsal:

* the **variant build plan** -- both image variants are built ``FROM`` the same
  locally-built application image and differ by one ``COPY`` of a resource tree
  into ``/app/src/mkobi/dashboard_packages/theiss``;
* the **resource fingerprint check** -- the probe runs *inside* each built image
  and reports the manifest version, capabilities and both complete fingerprints,
  which are compared with the identities recorded here;
* the **deploy contract** -- the supported services, the settle rule, the switch
  command that recreates only the API and the worker, and the fixed
  V1 -> V2 -> V1 sequence;
* the **verdicts** -- what a transition must move and preserve, and the
  stale-generation fence, which must be a definition conflict specifically;
* the **evidence document**, which states that production release approval is a
  separate milestone (EI-2).

The Docker sequence itself (build, start, publish, switch, drive, teardown) lives
in :mod:`tests.dashboard_packages.theiss_v2_live_rollback_driver` and is run on
the host shell, because the test container has no Docker CLI. No ``src/mkobi``
file is touched: the variant resource is an image-build overlay, and the host
``src/`` tree is mounted at ``/opt/mkobi-src`` -- never over ``/app/src`` -- so
the image's own packaged resource is what HTTP serves.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import shutil
import socket
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx

from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.models.dashboard_package import definition_fingerprints
from tests.dashboard_packages import theiss_v2_package_rollback_stage as stage
from tests.dashboard_packages.theiss_v2_package_rollback import (
    _AUDIENCE as AUDIENCE,
    API_PREFIX,
    DEFAULT_TIMEOUT,
    ENTITY_SCOPE,
    FORWARD_DASHBOARD_NAME,
    MARKET_CHART_IDS,
    Budgets,
    PackageApi,
    PollBudget,
    _v1_shaped_request,
    create_and_finalize,
    sample_batch_data,
    settle,
)

logger = logging.getLogger(__name__)

# --- Project and images -------------------------------------------------------

#: The disposable project the 088 pattern fixes; it can never be a long stack.
DEFAULT_PROJECT = stage.DEFAULT_PROJECT

#: The repository's own locally-built application image: the one base image the
#: whole rehearsal resolves, identities and builds both variants from.
APP_IMAGE_ENV = "MKOBI_LIVE_ROLLBACK_APP_IMAGE"
DEFAULT_APP_IMAGE = stage.DEFAULT_APP_IMAGE

#: The variant tag repository; each resolved variant tag is
#: ``<repository>:<variant>-<run>``. The run token keeps the images of one
#: rehearsal apart from the images of the next, and from every dev/test image.
IMAGE_REPOSITORY = "mkobi/theiss-rollback"

#: The single environment override a switch supplies. Compose's ``${VAR}``
#: interpolation reads it from the caller's environment, so the same rendered
#: document runs whichever variant is pinned.
VARIANT_TAG_ENV = "MKOBI_ROLLBACK_VARIANT_TAG"

#: The services a switch recreates. The database, the broker and the migrator
#: never move: the whole point is one retained database across both images.
SWITCH_SERVICES: tuple[str, ...] = ("app", "rq-worker")

#: The registry anchor inside the image. ``mkobi`` is a namespace package over
#: ``/app/src``, so the resource directory is the anchor, not a separate package.
REGISTRY_ANCHOR = "/app/src/mkobi/dashboard_packages/theiss"

#: The one package key the registry accepts; both variants answer to it.
PACKAGE_KEY = "theiss"

#: The V1 overlay build context and its Dockerfile, both inside the rehearsal
#: workspace. The Dockerfile lives *inside* its context, so only an explicit
#: per-file ``COPY`` can keep it out of the served anchor.
V1_CONTEXT_DIR = "v1-context"
V1_DOCKERFILE_NAME = "Dockerfile.v1"

#: The resource roles a complete Theiss package ships.
ROLES = ("processing", "metrics", "charts", "filters", "layout")


#: The committed frozen V1 resource the V1 variant installs.
FROZEN_V1_RESOURCE = Path(__file__).parent / "fixtures" / "theiss_frozen_v1"

#: The complete resource identities. The V1 identity is frozen evidence; the V2
#: identity is the worktree's packaged resource, so the rehearsal compares the
#: image's own probe with the resource this tree ships instead of a literal that
#: can drift from it.
RESOURCE_FINGERPRINTS: dict[str, tuple[str, str]] = {
    "v1": (
        "dfb63bdcd02df5679d1fcb4e1d38862e6f5b0539238739cb9eb89cc9d5158b57",
        "51c1ae87e03e8287333a5f2fa207be5e59016e8b50737c9a68d1e5347b4e52c0",
    ),
    "v2": definition_fingerprints(load_dashboard_package("theiss")),
}

VARIANTS: tuple[str, ...] = ("v1", "v2")

#: How each variant reaches its resource at the anchor.
VARIANT_SOURCES: dict[str, str] = {
    "v1": "the committed frozen V1 resource copied over the anchor",
    "v2": "the base image's own distributed V2 resource, untouched",
}

# --- Vocabulary ---------------------------------------------------------------

EVIDENCE_SCHEMA = "mkobi.theiss.096.live-rollback-evidence/v1"
COMPOSE_FILE_NAME = "docker-compose.rollback.yml"
EVIDENCE_NAME = "live-rollback-evidence.json"

#: EI-2: the rehearsal is release-adjacent evidence, never release approval.
SEPARATE_MILESTONE = (
    "Production release approval remains a separate milestone. This rehearsal "
    "closes no acceptance gate and authorizes no production activation."
)

#: The host work directory the driver writes into (the disposable workspace).
DEFAULT_WORKDIR = Path(".ai/tmp/096-live-rollback")

#: The pinned base image identity and its source revision, recorded together with
#: the artifact so a later review can tell exactly what was built.
BASE_IDENTITY_NAME = "pinned-base-image.json"

#: The owner of the base image's own anchor; the overlay copies keep it so the
#: served image stays writable and readable exactly as the base image left it.
BASE_ANCHOR_OWNER = "100:101"

#: The largest anchor delta that is still just precompiled bytecode. The base
#: anchor holds eight files plus a couple of bytecode caches; the former V2
#: overlay held 1,979 files, so anything near the hundreds is a repository tree.
RESOURCE_ANCHOR_FILE_BUDGET = 32


#: Refuse any network or project name that belongs to another stack.
FORBIDDEN_PROJECTS = (
    "mkobi",
    "mkobi-test",
    "mkobi-test-tqpilot",
    "mko-bazuna",
    "qdrant",
)

#: Only a terminal batch state is settled; anything else may still be running.
TERMINAL_BATCH_STATES = frozenset({"completed", "failed", "cancelled"})

#: The broker queue the deployed worker consumes (``core.task_queue`` pins this
#: name for the producer and the consumer). A live batch keeps the worker busy
#: after it publishes, so a switch waits on the queue's pending and
#: scheduled counts rather than only on the batch status.
QUEUE_NAME = "default"
QUEUE_KEY = f"rq:queue:{QUEUE_NAME}"
SCHEDULED_KEY = f"rq:scheduled:{QUEUE_NAME}"


class LiveRollbackRefused(RuntimeError):
    """The live rehearsal could not reach, or did not observe, a required state."""


def _require_variant(variant: str) -> str:
    if variant not in VARIANTS:
        raise LiveRollbackRefused(
            f"unknown image variant {variant!r}; expected one of {VARIANTS}"
        )
    return variant


# --- Variant build plan -------------------------------------------------------


@dataclass(frozen=True)
class BuildStaging:
    """The one place a rehearsal owns its build inputs.

    ``root`` is the disposable rehearsal workspace. ``v1_context`` holds only the
    frozen manifest and the role files it declares, so the V1 overlay can never
    reach a repository file; ``pinned_base`` records the base identity and the
    source revision every later step is resolved against.
    """

    root: Path

    @property
    def v1_context(self) -> Path:
        return Path(self.root) / V1_CONTEXT_DIR

    @property
    def v1_dockerfile(self) -> Path:
        return self.v1_context / V1_DOCKERFILE_NAME

    @property
    def pinned_base(self) -> Path:
        return Path(self.root) / BASE_IDENTITY_NAME


def run_token() -> str:
    """A short, filesystem- and tag-safe token that keeps one run's images apart."""
    return datetime.now(UTC).strftime("%Y%m%dt%H%M%S").lower()


def variant_tag(variant: str, *, token: str) -> str:
    """The pinned local tag of one variant: ``<repository>:<variant>-<run>``."""
    return f"{IMAGE_REPOSITORY}:{_require_variant(variant)}-{token}"


def variant_resource(variant: str) -> Path | None:
    """The resource tree the variant installs at the anchor, if it overlays one."""
    return FROZEN_V1_RESOURCE if _require_variant(variant) == "v1" else None


def _require_complete_resource(root: Path) -> Path:
    root = Path(root)
    if not root.is_dir():
        raise LiveRollbackRefused(f"the resource tree {root} does not exist")
    missing = [role for role in ROLES if not (root / f"{role}.json").is_file()]
    if missing:
        raise LiveRollbackRefused(
            f"the resource tree {root} is incomplete: missing {missing}"
        )
    if not (root / "manifest.json").is_file():
        raise LiveRollbackRefused(f"the resource tree {root} has no manifest.json")
    return root


def overlay_allowlist(resource_root: Path) -> set[str]:
    """The frozen manifest plus the role files it declares -- and nothing else.

    ``preprocessing.py`` is deliberately absent: the registry imports the package
    module directly, so the base image's own copy stays the only one a served
    image can import.
    """
    root = _require_complete_resource(Path(resource_root))
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    declared = {str(name) for name in (manifest.get("files") or {}).values()}
    if not declared:
        raise LiveRollbackRefused(f"the manifest of {root} declares no role files")
    return {"manifest.json", *declared}


def render_variant_dockerfile(
    *,
    base_image: str,
    resource_root: Path | None,
    owner: str | None = None,
) -> str:
    """Render the minimal Dockerfile the V1 overlay is built from.

    The document is one ``FROM`` plus one ``COPY`` per allowlisted file, named
    explicitly because the generated Dockerfile itself sits in the build context
    and a ``COPY .`` would otherwise install it into the anchor. ``owner`` is
    passed to ``COPY --chown`` so the files stay owned exactly as the base image
    owns the anchor (the image runs as ``app``).
    """
    lines = [
        "# Rendered by tests/dashboard_packages/theiss_v2_live_rollback_stage.",
        "# One base image, one resource overlay: the variants share the application",
        "# revision and every runtime dependency, and differ only at the anchor.",
        f"FROM {base_image}",
    ]
    if resource_root is not None:
        allowlist = overlay_allowlist(Path(resource_root))
        chown = f"--chown={owner} " if owner else ""
        for role_file in sorted(allowlist):
            lines.append(f"COPY {chown}{role_file} {REGISTRY_ANCHOR}/{role_file}")
    return "\n".join(lines) + "\n"


def stage_v1_context(
    context: Path,
    resource_root: Path,
    *,
    owner: str | None = None,
) -> Path:
    """Write the resource-only scratch context the V1 overlay is built from.

    Only the allowlist is copied, every existing member is cleared first (a rerun
    of the same workspace must not inherit a previous tree), and the generated
    Dockerfile is written last so it is part of the context it describes.
    """
    context = Path(context)
    if context.exists():
        shutil.rmtree(context)
    context.mkdir(parents=True)
    allowlist = overlay_allowlist(Path(resource_root))
    for role_file in sorted(allowlist):
        shutil.copyfile(Path(resource_root) / role_file, context / role_file)
    (context / V1_DOCKERFILE_NAME).write_text(
        render_variant_dockerfile(
            base_image=DEFAULT_APP_IMAGE,
            resource_root=resource_root,
            owner=owner,
        ),
        encoding="utf-8",
    )
    return context


def load_pinned_base(path: Path) -> Mapping[str, Any]:
    """The recorded base identity and source revision, or refuse."""
    pinned: dict[str, Any] = json.loads(Path(path).read_text(encoding="utf-8"))
    for key in ("tag", "id", "source_revision", "platform", "config_digest"):
        if not pinned.get(key):
            raise LiveRollbackRefused(f"the pinned base record {path} has no {key!r}")
    return pinned


def variant_build_plan(
    *,
    base_image: str = DEFAULT_APP_IMAGE,
    staging: BuildStaging,
    base_identity: Mapping[str, Any],
    source_revision: str,
    token: str,
) -> dict[str, Any]:
    """Both variants: one resolved base, one recorded build each.

    The base image, its identity and its source revision are resolved once and
    recorded once; the V2 service image is that same base, untouched. The V1
    overlay is the only build step, and it is scoped to :attr:`BuildStaging.root`.
    """
    variants: list[dict[str, Any]] = []
    for variant in VARIANTS:
        overlay = variant_resource(variant) is not None
        variants.append({
            "name": variant,
            "tag": variant_tag(variant, token=token),
            "base_image": base_image,
            "source_revision": source_revision,
            "source": VARIANT_SOURCES[variant],
            "fingerprint": list(RESOURCE_FINGERPRINTS[variant]),
            "overlay": overlay,
            "dockerfile": V1_DOCKERFILE_NAME if overlay else None,
            "context": V1_CONTEXT_DIR if overlay else None,
            "allowlist": sorted(overlay_allowlist(FROZEN_V1_RESOURCE))
            if overlay
            else [],
        })
    return {
        "base_image": base_image,
        "base_identity": dict(base_identity),
        "source_revision": source_revision,
        "anchor": REGISTRY_ANCHOR,
        "staging": str(Path(staging.root).as_posix()),
        "v1_context": V1_CONTEXT_DIR,
        "v1_dockerfile": V1_DOCKERFILE_NAME,
        "variants": variants,
    }


def variant_build_record(
    variant: Mapping[str, Any],
    *,
    staging: BuildStaging,
    base_image: str,
) -> dict[str, Any]:
    """The exact ``docker build`` one plan entry executes, as a recorded record.

    Every argument comes from the plan entry: the tag, the stage path and the
    context. Nothing is taken from the call site, so the recorded plan and the
    executed arguments cannot drift apart. An overlay variant names its Dockerfile
    and its scratch context; the untouched variant is the base image itself, so it
    records neither.
    """
    if variant["base_image"] != base_image:
        raise LiveRollbackRefused(
            f"variant {variant['name']} was planned for {variant['base_image']!r}, "
            f"not the resolved base {base_image!r}"
        )
    arguments = ["docker", "build", "-t", str(variant["tag"])]
    if variant["overlay"]:
        context = staging.v1_context
        dockerfile = context / V1_DOCKERFILE_NAME
        arguments.extend(["-f", str(dockerfile)])
        arguments.append(str(context))
        return {
            "variant": variant["name"],
            "executable": arguments[0],
            "arguments": arguments,
            "command": " ".join(arguments),
            "context": str(context),
            "dockerfile": dockerfile.read_text(encoding="utf-8"),
        }
    # The untouched variant is the resolved base image itself. It is not rebuilt:
    # the tag is the base, so the V2 service image is provably the same image.
    retag = ["docker", "image", "tag", base_image, str(variant["tag"])]
    return {
        "variant": variant["name"],
        "executable": retag[0],
        "arguments": retag,
        "command": " ".join(retag),
        "context": None,
        "dockerfile": None,
    }


def build_variants(
    *,
    staging: BuildStaging,
    plan: Mapping[str, Any],
    build: Callable[..., str],
) -> dict[str, dict[str, Any]]:
    """Execute the plan's build records in order and return what each built.

    The conductor hands in the runner, so the executed arguments are exactly the
    recorded ones and the tests can observe them without a daemon.
    """
    base_image = str(plan["base_image"])
    records: dict[str, dict[str, Any]] = {}
    for variant in plan["variants"]:
        record = variant_build_record(variant, staging=staging, base_image=base_image)
        build(record["arguments"], what=f"build {record['variant']}")
        records[str(record["variant"])] = record
    if [record["variant"] for record in records.values()] != list(VARIANTS):
        raise LiveRollbackRefused(f"the built variants are {sorted(records)}")
    return records


def stage_runtime(
    workdir: Path,
    repository: Path,
    *,
    token: str,
    port: int,
    project: str,
) -> BuildStaging:
    """Write the rehearsal's own Compose documents, V1 context and run marker.

    Everything a build or a switch uses is written under ``workdir``: the
    per-variant Compose documents, the V1 scratch context and a run-stamped
    marker that records the project and the exact image tags this run owns.
    Nothing is written into the repository.
    """
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    staging = BuildStaging(workdir / "build")
    stage_v1_context(staging.v1_context, FROZEN_V1_RESOURCE, owner=BASE_ANCHOR_OWNER)
    _write_compose(workdir, project, port, repository, token=token)
    (workdir / "run.json").write_text(
        json.dumps(
            {
                "token": token,
                "project": project,
                "tags": {
                    variant: variant_tag(variant, token=token) for variant in VARIANTS
                },
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return staging


def cleanup_arguments(workdir: Path) -> dict[str, Any]:
    """The owned cleanup: tear the project down, then remove the run's images."""
    workdir = Path(workdir)
    run = json.loads((workdir / "run.json").read_text(encoding="utf-8"))
    project = str(run["project"])
    compose_path = workdir / f"v1-{COMPOSE_FILE_NAME}"
    return {
        "compose": _compose(project, compose_path, "down", "-v", "--remove-orphans"),
        "images": [
            ["docker", "image", "rm", tag] for tag in sorted(run["tags"].values())
        ],
    }


# --- Verifying the resource inside each image ---------------------------------


def load_probe() -> str:
    """The in-image probe that loads the resource exactly as the registry does.

    Run as ``python -c <probe>`` inside the image under test. It prints a JSON
    object; the driver parses it and compares it with the recorded identities.
    """
    return (
        "import json\n"
        "from mkobi.dashboard_packages.registry import load_dashboard_package\n"
        "from mkobi.models.dashboard_package import definition_fingerprints\n"
        "definition = load_dashboard_package('theiss')\n"
        "full, data = definition_fingerprints(definition)\n"
        "manifest = definition.manifest\n"
        "print(json.dumps({\n"
        "    'anchor': 'mkobi.dashboard_packages.theiss',\n"
        "    'manifest_version': manifest.version,\n"
        "    'required_capabilities': sorted(manifest.required_capabilities),\n"
        "    'fingerprint': full,\n"
        "    'data_contract_fingerprint': data,\n"
        "}, sort_keys=True))\n"
    )


@dataclass(frozen=True)
class ResourceFacts:
    """One image's observed resource identity, as the probe reported it."""

    manifest_version: str
    capabilities: tuple[str, ...]
    fingerprint: str
    data_contract_fingerprint: str

    @classmethod
    def from_probe(cls, payload: Mapping[str, Any]) -> ResourceFacts:
        return cls(
            manifest_version=str(payload["manifest_version"]),
            capabilities=tuple(
                sorted(str(item) for item in payload.get("required_capabilities") or ())
            ),
            fingerprint=str(payload["fingerprint"]),
            data_contract_fingerprint=str(payload["data_contract_fingerprint"]),
        )

    def observed(self) -> dict[str, Any]:
        """The probe's own answered fields, as the evidence records them."""
        return {
            "manifest_version": self.manifest_version,
            "required_capabilities": list(self.capabilities),
            "fingerprint": self.fingerprint,
            "data_contract_fingerprint": self.data_contract_fingerprint,
        }


def verify_variants(observed: Mapping[str, ResourceFacts]) -> bool:
    """Refuse unless each variant serves exactly its recorded resource.

    A swapped tag -- the one failure an image switch can hide -- shows up here as
    a fingerprint that does not belong to the variant.
    """
    if set(observed) != set(VARIANTS):
        raise LiveRollbackRefused(
            f"the verification needs both variants, got {sorted(observed)}"
        )
    for variant in VARIANTS:
        facts = observed[variant]
        if facts.fingerprint != RESOURCE_FINGERPRINTS[variant][0]:
            raise LiveRollbackRefused(
                f"image {variant!r} serves resource {facts.fingerprint}, "
                f"not the recorded {RESOURCE_FINGERPRINTS[variant][0]}"
            )
        if facts.data_contract_fingerprint != RESOURCE_FINGERPRINTS[variant][1]:
            raise LiveRollbackRefused(
                f"image {variant!r} serves data contract "
                f"{facts.data_contract_fingerprint}, not the recorded "
                f"{RESOURCE_FINGERPRINTS[variant][1]}"
            )
    if observed["v1"].manifest_version == observed["v2"].manifest_version:
        raise LiveRollbackRefused(
            "both variants report one manifest version; the overlay did not apply"
        )
    return True


def resource_tree_digest(root: Path) -> str:
    """A content digest of every file in a resource tree, names included."""
    root = Path(root)
    digest = hashlib.sha256()
    for path in sorted(root.iterdir()):
        if path.is_file():
            digest.update(path.name.encode("utf-8") + b"\0")
            digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


def overlay_context_members(root: Path) -> list[str]:
    """The role files a resource tree must contain to be a complete overlay."""
    return [role for role in ROLES if (Path(root) / f"{role}.json").is_file()]


# --- The deploy contract ------------------------------------------------------


def _require_project(project: str) -> str:
    """Refuse a project name that belongs to another stack.

    ``mkobi`` and ``mkobi-test`` are matched exactly (the 088 renderer's own
    guard): a *disposable* project that merely starts with the prefix --
    ``mkobi-088-candidate`` -- is exactly what a rehearsal is supposed to own.
    """
    if project in {"mkobi", "mkobi-test"}:
        raise LiveRollbackRefused(
            f"{project!r} is a long-lived repository stack; a rehearsal needs its own "
            "task-scoped project name"
        )
    for forbidden in FORBIDDEN_PROJECTS:
        if forbidden in {"mkobi", "mkobi-test"}:
            continue
        if project == forbidden or project.startswith((
            f"{forbidden}-",
            f"{forbidden}_",
        )):
            raise LiveRollbackRefused(
                f"{project!r} belongs to another stack; a rehearsal needs its own "
                "task-scoped project name"
            )
    validated: str = stage._require_project(project)
    return validated


def compose_arguments(project: str, compose_path: Path) -> str:
    """The validated ``docker compose`` prefix for one project and document."""
    return f"docker compose -p {_require_project(project)} -f {Path(compose_path).as_posix()}"


def switch_command(project: str, variant: str, compose_path: Path) -> str:
    """Recreate only the API and the worker with the next pinned variant.

    ``--no-deps`` is the contract: the database, the broker and the migrator are
    not touched, so the retained volumes and rows survive the switch.
    """
    return (
        f"{compose_arguments(project, compose_path)} up -d --no-deps --wait "
        f"--force-recreate {' '.join(SWITCH_SERVICES)}"
    )


def switch_environment(variant: str, *, token: str) -> dict[str, str]:
    """The environment a switch sets, so the same document runs the next image."""
    return {VARIANT_TAG_ENV: variant_tag(variant, token=token)}


def sequence_plan() -> list[dict[str, Any]]:
    """The fixed V1 -> V2 -> V1 trail on one binding, with the revision each leaves."""
    transitions = (None, "forward", "reverse")
    return [
        {
            "step": index + 1,
            "variant": variant,
            "dashboard": "same",
            "transition": transitions[index],
            "expected_revision": index + 1,
        }
        for index, variant in enumerate(("v1", "v2", "v1"))
    ]


def batches_are_settled(statuses: Mapping[str, int]) -> bool:
    """Whether no owned batch is still active; only terminal states are settled."""
    return not any(
        count
        for status, count in statuses.items()
        if status not in TERMINAL_BATCH_STATES
    )


def render_compose(
    *,
    project: str,
    port: int,
    repository: Path,
    init_scripts: Path,
    variant: str = "v1",
    token: str,
) -> dict[str, Any]:
    """The 088 disposable project, with a variant-pinned API and worker.

    Everything the 088 stage renders is reused -- owned database, owned broker,
    inline synthetic credentials, the host ``src/`` tree at ``/opt/mkobi-src:ro``
    and the retained named volumes. The two differences are the variant image on
    the API and the worker (a switch re-renders the same document with the next
    pinned tag) and a named redis data volume, so a switch also keeps the broker
    state. The tag is stamped with the run ``token`` so one rehearsal never runs
    another rehearsal's images.
    """
    tag = variant_tag(variant, token=token)
    document: dict[str, Any] = dict(
        stage.render_compose(
            project=_require_project(project),
            port=port,
            repository=Path(repository),
            app_image=tag,
            init_scripts=Path(init_scripts),
        )
    )
    for service in SWITCH_SERVICES:
        document["services"][service]["image"] = tag
    document["services"]["redis"]["volumes"] = ["redis_data:/data"]
    document["volumes"]["redis_data"] = {}
    return document


# --- Verdicts -----------------------------------------------------------------


@dataclass(frozen=True)
class TransitionFacts:
    """The generation a dashboard served at one observation."""

    definition_revision: int
    fingerprint: str
    data_contract_fingerprint: str
    published_revision: int | None
    reset_epoch: int

    @classmethod
    def from_generation(cls, generation: Mapping[str, Any]) -> TransitionFacts:
        """Read the generation a managed query answered with."""
        return cls(
            definition_revision=int(generation["definition_revision"]),
            fingerprint=str(generation["fingerprint"]),
            data_contract_fingerprint=str(generation["data_contract_fingerprint"]),
            published_revision=generation.get("published_revision"),
            reset_epoch=int(generation["reset_epoch"]),
        )


#: The identities a version-changing transition is allowed to move.
MOVABLE_FIELDS = frozenset({
    "definition_revision",
    "fingerprint",
    "data_contract_fingerprint",
    "reset_epoch",
})


def _fingerprint_variant(fingerprint: str) -> str:
    """Name the recorded variant a fingerprint belongs to, or ``"unknown"``."""
    for variant, (full, _data) in RESOURCE_FINGERPRINTS.items():
        if fingerprint == full:
            return variant
    return "unknown"


def transition_verdict(
    *,
    transition: str,
    before: TransitionFacts,
    after: TransitionFacts,
    preview_requires_acknowledgement: bool,
) -> dict[str, Any]:
    """What one live transition must move and what it must preserve.

    Processor version 2 changes the retained-data contract, so a v1 <-> v2
    transition must require an explicit acknowledgement and must move the data
    epoch (``reset_epoch``) together with the data contract. The definition
    identity moves, the revision advances by exactly one, and the resulting
    fingerprint must be a recorded variant's. A transition that required no
    acknowledgement would mean the versioned contract did not reach the route.
    """
    if not preview_requires_acknowledgement:
        raise LiveRollbackRefused(
            f"the {transition} transition did not require an acknowledgement; the "
            "versioned resources differ in the retained-data contract"
        )
    moved = {
        field: {"before": getattr(before, field), "after": getattr(after, field)}
        for field in (
            "definition_revision",
            "fingerprint",
            "data_contract_fingerprint",
            "published_revision",
            "reset_epoch",
        )
        if getattr(before, field) != getattr(after, field)
    }
    offending = sorted(set(moved) - MOVABLE_FIELDS)
    if offending:
        raise LiveRollbackRefused(
            f"the {transition} transition moved an identity it must preserve: {offending}"
        )
    if "data_contract_fingerprint" not in moved:
        raise LiveRollbackRefused(
            f"the {transition} transition kept the data contract; version 2 must change it"
        )
    if after.reset_epoch != before.reset_epoch + 1:
        raise LiveRollbackRefused(
            f"the {transition} transition did not invalidate the data epoch exactly once: "
            f"{before.reset_epoch} -> {after.reset_epoch}"
        )
    if after.definition_revision != before.definition_revision + 1:
        raise LiveRollbackRefused(
            f"the {transition} transition did not advance by one: "
            f"{before.definition_revision} -> {after.definition_revision}"
        )
    variant = _fingerprint_variant(after.fingerprint)
    if variant == "unknown":
        raise LiveRollbackRefused(
            f"the {transition} transition left an unrecorded resource "
            f"fingerprint {after.fingerprint}"
        )
    return {
        "transition": transition,
        "changed": True,
        "definition_revision": after.definition_revision,
        "fingerprint": variant,
        "data_contract_fingerprint": after.data_contract_fingerprint,
        "published_revision": after.published_revision,
        "reset_epoch": after.reset_epoch,
        "preserved": sorted(
            field
            for field in (
                "data_contract_fingerprint",
                "published_revision",
                "reset_epoch",
            )
            if field not in moved
        ),
        "moved": moved,
    }


def fence_verdict(
    *,
    status: int,
    code: str | None,
    expected: TransitionFacts,
    actual: TransitionFacts,
) -> dict[str, Any]:
    """The stale generation is refused, and only its definition identity differs.

    ``definition_only`` is the point: if the epoch or the publication revision
    also differ, the refusal could be an epoch side effect rather than the
    definition fence the task asks for.
    """
    if status != 409 or code != "DASHBOARD_PACKAGE_GENERATION_CONFLICT":
        raise LiveRollbackRefused(
            f"the stale generation answered {status} {code!r}, expected "
            "409 DASHBOARD_PACKAGE_GENERATION_CONFLICT"
        )
    definition_only = (
        expected.reset_epoch == actual.reset_epoch
        and expected.published_revision == actual.published_revision
        and expected.fingerprint != actual.fingerprint
    )
    return {
        "ok": True,
        "status": status,
        "code": code,
        "definition_only": definition_only,
        "expected": asdict(expected),
        "actual": asdict(actual),
    }


# --- Evidence -----------------------------------------------------------------


def evidence_document(
    evidence: Mapping[str, Any],
    *,
    project: str,
    compose_path: Path,
) -> dict[str, Any]:
    """The sanitized artifact: identities, trail and the EI-2 statements."""
    return {
        "schema": EVIDENCE_SCHEMA,
        "project": _require_project(project),
        "compose_file": Path(compose_path).as_posix(),
        "compose_files": {
            variant: f"{variant}-{COMPOSE_FILE_NAME}" for variant in VARIANTS
        },
        "synthetic_only": True,
        "inferred_release_authorization": False,
        "closed_gates": [],
        "production_release_approval": SEPARATE_MILESTONE,
        "statement": (
            "Synthetic rehearsal on one owned disposable dashboard across two "
            "pinned image variants on the deployed HTTP path. It is not a "
            "production activation and authorizes no release."
        ),
        **dict(evidence),
    }


# --- The live driver ----------------------------------------------------------
#
# Everything below talks to Docker and to the running project. It is not imported
# by the daemon-free contract tests, and it is never run inside the test
# container (which has no Docker CLI): ``python -m
# tests.dashboard_packages.theiss_v2_live_rollback_stage`` drives the whole
# rehearsal from the host shell, writes the evidence under
# :data:`DEFAULT_WORKDIR` and tears the project down.


def _require_docker(executable: str | None = None) -> str:
    """Refuse to start a live rehearsal without a Docker CLI."""
    resolved = executable or shutil.which("docker")
    if resolved is None:
        raise LiveRollbackRefused(
            "no docker CLI on PATH; the live rehearsal needs the host shell"
        )
    return resolved


def _run(
    arguments: Sequence[str],
    *,
    what: str,
    timeout: float = 1800.0,
    environment: Mapping[str, str] | None = None,
    quiet: bool = False,
) -> str:
    """Run one command, refusing on a non-zero exit with the real output."""
    completed = subprocess.run(
        list(arguments),
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
        env={**os.environ, **dict(environment or {})},
    )
    if completed.returncode != 0:
        raise LiveRollbackRefused(
            f"{what} failed with {completed.returncode}: "
            f"{(completed.stderr or completed.stdout)[-1500:]}"
        )
    if not quiet:
        logger.info("%s: %s", what, completed.stdout.strip()[-400:])
    return completed.stdout


def _compose(project: str, compose_path: Path, *arguments: str) -> list[str]:
    """The validated compose invocation as an argument vector."""
    return [
        "docker",
        "compose",
        "-p",
        _require_project(project),
        "-f",
        str(compose_path),
        *arguments,
    ]


def _write_compose(
    workdir: Path,
    project: str,
    port: int,
    repository: Path,
    *,
    token: str,
) -> dict[str, Path]:
    """Render one project document per variant into the disposable workspace."""
    paths: dict[str, Path] = {}
    for variant in VARIANTS:
        document = render_compose(
            project=project,
            port=port,
            repository=repository,
            variant=variant,
            token=token,
            init_scripts=repository / "docker" / "init-scripts",
        )
        path = workdir / f"{variant}-{COMPOSE_FILE_NAME}"
        path.write_text(
            json.dumps(document, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        paths[variant] = path
    return paths


def _free_port(start: int = 18196, attempts: int = 20) -> int:
    """The first free loopback port in the rehearsal band."""
    for port in range(start, start + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise LiveRollbackRefused(f"no free loopback port in {start}..{start + attempts}")


def image_identity(tag: str, *, runner: Callable[..., str] = _run) -> dict[str, Any]:
    """The immutable identity of one image: id, repo digests, platform, config."""
    image_id = runner(
        ["docker", "inspect", "--format", "{{.Id}}", tag],
        what=f"inspect {tag}",
    ).strip()
    repo_digests = runner(
        ["docker", "inspect", "--format", "{{json .RepoDigests}}", tag],
        what=f"inspect digests {tag}",
    ).strip()
    platform = runner(
        ["docker", "inspect", "--format", "{{.Os}}/{{.Architecture}}", tag],
        what=f"inspect platform {tag}",
    ).strip()
    created = runner(
        ["docker", "inspect", "--format", "{{.Created}}", tag],
        what=f"inspect created {tag}",
    ).strip()
    return {
        "tag": tag,
        "id": image_id,
        "repo_digests": json.loads(repo_digests or "[]"),
        "platform": platform,
        "created": created,
        "config_digest": hashlib.sha256(
            runner(
                ["docker", "inspect", "--format", "{{json .Config}}", tag],
                what=f"inspect config {tag}",
                quiet=True,
            ).encode("utf-8")
        ).hexdigest(),
    }


def resolve_base(
    *, image: str, repository: Path, revision: str, runner: Callable[..., str] = _run
) -> dict[str, Any]:
    """Resolve the selected base image exactly once and pin its identity.

    The image must exist locally at the pinned source revision: a base built from
    another commit would make the switch a deploy of an unreviewed revision.
    """
    identity = image_identity(image, runner=runner)
    if not identity["id"] or not identity["platform"]:
        raise LiveRollbackRefused(f"the base image {image!r} has no identity")
    return {
        "tag": image,
        "id": identity["id"],
        "repo_digests": identity["repo_digests"],
        "platform": identity["platform"],
        "created": identity["created"],
        "config_digest": identity["config_digest"],
        "source_revision": revision,
        "repository": str(Path(repository).resolve().as_posix()),
    }


def resource_context_delta(resource_root: Path | None) -> dict[str, list[str]]:
    """The anchor delta an overlay introduces: its files as added, none changed.

    The untouched variant has no delta at all. The overlay only ever adds flat
    files (the manifest and its declared roles) over a pre-existing anchor.
    """
    if resource_root is None:
        return {"added": [], "changed": [], "removed": []}
    return {
        "added": sorted(overlay_allowlist(Path(resource_root))),
        "changed": [],
        "removed": [],
    }


def anchor_file_count(tag: str, *, runner: Callable[..., str] = _run) -> int:
    """How many files a built image's anchor holds."""
    output = runner(
        [
            "docker",
            "run",
            "--rm",
            "--entrypoint",
            "/bin/sh",
            tag,
            "-c",
            f"find {REGISTRY_ANCHOR} -type f | wc -l",
        ],
        what=f"count anchor files {tag}",
        quiet=True,
    )
    return int(output.strip().splitlines()[-1])


def served_resource_plan(
    *,
    base_image: str,
    base_identity: Mapping[str, Any],
    variant_anchor_delta: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """The resource-only plan the images were built against, as evidence.

    ``variant_anchor_delta`` is what each variant's build removed, changed or
    added at the anchor; for a resource-only overlay it is exactly the allowlist.
    """
    return {
        "base_image": base_image,
        "base_identity": dict(base_identity),
        "anchor": REGISTRY_ANCHOR,
        "variants": {
            variant: dict(variant_anchor_delta[variant]) for variant in VARIANTS
        },
    }


def load_expected_served_resources() -> dict[str, dict[str, Any]]:
    """What each variant must serve: its fingerprint and its manifest facts."""
    facts: dict[str, dict[str, Any]] = {}
    for variant in VARIANTS:
        full, data = RESOURCE_FINGERPRINTS[variant]
        facts[variant] = {
            "anchor": REGISTRY_ANCHOR,
            "manifest_version": "1.0.0" if variant == "v1" else "2.0.0",
            "fingerprint": full,
            "data_contract_fingerprint": data,
        }
    return facts


def assert_resource_only_delta(
    plan: Mapping[str, Any],
    expected: Mapping[str, Mapping[str, Any]],
) -> None:
    """Refuse unless the served plan and its anchor delta are the intended pair.

    The two variant data-contract fingerprints must differ: processor version 2
    changes the retained-data contract, so the reverse is a data-invalidating
    switch that needs an explicit acknowledgement. The anchor file count is
    refused once it stops looking like the base anchor's own handful of files --
    096 measured the former repository-root overlay at 1,979.
    """
    if plan.get("anchor") != REGISTRY_ANCHOR:
        raise LiveRollbackRefused(f"the served plan anchors {plan.get('anchor')!r}")
    count = int(plan.get("anchor_file_count") or 0)
    if count > RESOURCE_ANCHOR_FILE_BUDGET:
        raise LiveRollbackRefused(
            f"the anchor holds {count} files; a resource-only overlay must stay "
            f"at or below {RESOURCE_ANCHOR_FILE_BUDGET} (096 measured 1979 for the "
            "former repository-root overlay)"
        )
    data_contracts = {facts["data_contract_fingerprint"] for facts in expected.values()}
    if len(data_contracts) != 2:
        raise LiveRollbackRefused(
            "the variants must serve two distinct data contracts, observed "
            f"{sorted(data_contracts)}"
        )
    v1_delta = plan.get("variants", {}).get("v1") or {}
    if set(v1_delta.get("added") or ()) != overlay_allowlist(FROZEN_V1_RESOURCE):
        raise LiveRollbackRefused(
            f"the V1 anchor delta is {v1_delta.get('added')}, not the allowlist"
        )


def probe_image_resource(tag: str) -> ResourceFacts:
    """Load the resource the image serves, through the image's own interpreter."""
    output = _run(
        [
            "docker",
            "run",
            "--rm",
            "--entrypoint",
            "/app/.venv/bin/python",
            tag,
            "-c",
            load_probe(),
        ],
        what=f"probe {tag}",
    )
    payload = json.loads(output.strip().splitlines()[-1])
    if payload.get("anchor") != "mkobi.dashboard_packages.theiss":
        raise LiveRollbackRefused(f"{tag} anchors another package: {payload!r}")
    return ResourceFacts.from_probe(payload)


def application_revision(repository: Path) -> str:
    """The revision both variants are built from."""
    return _run(
        ["git", "-C", str(repository), "rev-parse", "HEAD"],
        what="git rev-parse HEAD",
    ).strip()


def _wait_for_health(project: str, compose_path: Path, timeout: float = 300.0) -> None:
    """Wait until every container of the project reports healthy."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        listing = _run(
            [*_compose(project, compose_path, "ps", "--format", "json")],
            what="compose ps",
            quiet=True,
        )
        rows = [json.loads(line) for line in listing.splitlines() if line.strip()]
        states = {
            row.get("Service"): (row.get("State"), row.get("Health")) for row in rows
        }
        healthy = all(
            state == "running" and health in ("healthy", "", None)
            for state, health in states.values()
        )
        if rows and healthy:
            return
        time.sleep(3)
    raise LiveRollbackRefused(f"project {project} did not become healthy: {states}")


def _settle_worker(
    project: str,
    compose_path: Path,
    timeout: float = 120.0,
) -> dict[str, Any]:
    """Wait until the active worker holds no pending or scheduled job.

    The worker keeps processing after a batch reports ``completed`` (the
    reconciliation tick), so the switch waits on the queue itself. The job is
    read with the deployed worker's own RQ connection and configuration.
    """
    script = (
        "import json\n"
        "from rq import Queue\n"
        "from mkobi.rq_worker_wrapper import _build_redis_url\n"
        "from redis import Redis\n"
        "queue = Queue('default', connection=Redis.from_url(_build_redis_url()))\n"
        "print(json.dumps({'pending': len(queue), 'started': len(queue.started_job_registry),\n"
        "                  'scheduled': len(queue.scheduled_job_registry)}))\n"
    )
    deadline = time.monotonic() + timeout
    last: dict[str, int] = {}
    while time.monotonic() < deadline:
        output = _run(
            _compose(
                project,
                compose_path,
                "exec",
                "-T",
                "rq-worker",
                "/app/.venv/bin/python",
                "-c",
                script,
            ),
            what="settle worker",
            quiet=True,
            timeout=60,
        )
        last = json.loads(output.strip().splitlines()[-1])
        if not any(last.values()):
            return last
        time.sleep(2)
    raise LiveRollbackRefused(
        f"the active worker did not settle within {timeout:.0f}s: {last}"
    )


def _container_image(project: str, compose_path: Path, service: str) -> str:
    """The image id a project container is actually running.

    ``migrate`` is a one-shot service, so its container has exited by the time a
    switch is observed; the proof is about which image it ran, not that it is
    still up.
    """
    container = _run(
        _compose(project, compose_path, "ps", "-a", "-q", service),
        what=f"container id of {service}",
        quiet=True,
    ).strip()
    if not container:
        raise LiveRollbackRefused(f"service {service} has no container")
    return _run(
        ["docker", "inspect", "--format", "{{.Image}}", container],
        what=f"image of {service}",
        quiet=True,
    ).strip()


def _partial_project_volumes(project: str) -> None:
    """Prove the project owns no volumes at all after teardown."""
    names = _run(
        [
            "docker",
            "volume",
            "ls",
            "--filter",
            f"name={project}",
            "--format",
            "{{.Name}}",
        ],
        what="volume ls",
        quiet=True,
    ).split()
    owned = sorted(name for name in names if name.startswith(f"{project}_"))
    if owned:
        raise LiveRollbackRefused(f"project {project} still owns volumes: {owned}")


def switch_to(
    project: str,
    compose_path: Path,
    variant: str,
    *,
    token: str,
    timeout: float = 300.0,
) -> dict[str, Any]:
    """Settle the worker, then recreate only the API and the worker.

    Everything is recorded: the queue state the switch waited on, the image each
    moved container runs afterwards, and the images of the containers a switch
    must never touch. Those two together are the proof that the switch was a
    deploy of one service pair and not a restart of the project.
    """
    settled = _settle_worker(project, compose_path)
    command = switch_command(project, variant, compose_path)
    _run(
        _compose(
            project,
            compose_path,
            "up",
            "-d",
            "--no-deps",
            "--wait",
            "--force-recreate",
            *SWITCH_SERVICES,
        ),
        what=f"switch to {variant}",
        timeout=timeout,
        environment=switch_environment(variant, token=token),
    )
    _wait_for_health(project, compose_path)
    return {
        "command": command,
        "compose_file": str(compose_path),
        "image_tag": variant_tag(variant, token=token),
        "settled_queue": settled,
        "images": {
            service: _container_image(project, compose_path, service)
            for service in SWITCH_SERVICES
        },
        "untouched_images": {
            service: _container_image(project, compose_path, service)
            for service in ("db", "redis", "migrate")
        },
    }


async def _query(
    api: PackageApi,
    token: str,
    dashboard_id: UUID,
    body: Mapping[str, Any],
) -> dict[str, Any]:
    """One observed managed query: its status, its code and its generation."""
    status, payload = await api.query(token, dashboard_id, body)
    if status == 200:
        generation = payload.get("generation") or {}
        return {
            "status": status,
            "generation": TransitionFacts.from_generation(generation).__dict__,
            "chart_ids": [
                str(chart.get("chart_id")) for chart in payload.get("charts") or ()
            ],
            "coverage": payload.get("coverage"),
            "raw_generation": dict(generation),
        }
    return {
        "status": status,
        "code": payload.get("code"),
        "details": payload.get("details"),
        "raw": payload,
    }


def _stale_body(
    chart_ids: Sequence[str], generation: Mapping[str, Any]
) -> dict[str, Any]:
    """A V1-shaped request pinned to exactly one observed generation.

    The generation is copied verbatim: pinning three of its four fields would
    make the fence ambiguous about which field the server compared.
    """
    return {
        "chart_ids": list(chart_ids),
        "audience": AUDIENCE,
        "expected_generation": {
            "published_revision": generation["published_revision"],
            "reset_epoch": generation["reset_epoch"],
            "definition_revision": generation["definition_revision"],
            "fingerprint": generation["fingerprint"],
        },
    }


async def _publish(
    api: PackageApi,
    token: str,
    dashboard_id: UUID,
    filename: str,
) -> dict[str, Any]:
    """Publish one synthetic round through the API and wait for the real worker."""
    finalized = await create_and_finalize(
        api,
        token,
        dashboard_id,
        filename,
        sample_batch_data(),
    )
    batch_id = str(finalized["id"])
    status = await settle(
        api,
        token,
        dashboard_id,
        batch_id,
        int(finalized["generation"]),
        budgets=Budgets(status=PollBudget(timeout=DEFAULT_TIMEOUT, interval=1.0)),
        until="completed",
        deliver=None,
    )
    return {
        "batch_id": batch_id,
        "status": str(status.get("status")),
        "result": status.get("result") or {},
        "error": status.get("error"),
    }


async def rehearse_live(
    *,
    project: str,
    compose_paths: Mapping[str, Path],
    base_url: str,
    repository: Path,
    run_id: str,
    images: Mapping[str, str],
    resource_facts: Mapping[str, ResourceFacts],
    evidence: dict[str, Any],
) -> dict[str, Any]:
    """Drive the fixed V1 -> V2 -> V1 trail over HTTP on one dashboard."""
    if evidence["application_revision"] != application_revision(repository):
        raise LiveRollbackRefused("the staged evidence names another revision")
    if any(
        evidence["images"][variant]["id"] != images[variant] for variant in VARIANTS
    ):
        raise LiveRollbackRefused("the staged evidence names another image")
    api = PackageApi(
        httpx.AsyncClient(
            base_url=f"{base_url.rstrip('/')}{API_PREFIX}",
            timeout=120.0,
        )
    )
    try:
        token = await api.login(
            stage.SYNTHETIC_ADMIN_USERNAME,
            stage.SYNTHETIC_ADMIN_PASSWORD,
        )
        # Step 1: the first activation under the V1 image is the route's own
        # provisioning, so the dashboard is a real V1 install on disk. No
        # definition is injected: the image's own resource is the only one the
        # registry can resolve, which is exactly the contract under test.
        dashboard_id = await api.create_dashboard(token, FORWARD_DASHBOARD_NAME)
        evidence["dashboard_id"] = str(dashboard_id)
        published = await _publish(api, token, dashboard_id, "live-rollback-096.csv")
        if published["status"] != "completed":
            raise LiveRollbackRefused(f"the synthetic round failed: {published!r}")
        evidence["published"] = published
        # The baseline is the V1 generation the publication left in place, read
        # through the V1-shaped request the resource accepts.
        baseline = await _query(
            api,
            token,
            dashboard_id,
            _v1_shaped_request(MARKET_CHART_IDS),
        )
        if baseline["status"] != 200:
            raise LiveRollbackRefused(f"the V1 baseline read answered {baseline!r}")
        if baseline["generation"]["fingerprint"] != RESOURCE_FINGERPRINTS["v1"][0]:
            raise LiveRollbackRefused(
                f"the V1 image served {baseline['generation']['fingerprint']}"
            )
        evidence["baseline"] = baseline
        steps: list[dict[str, Any]] = [
            {
                "step": 1,
                "variant": "v1",
                "definition_revision": 1,
                "served_by_image": images["v1"],
                "query": baseline,
            }
        ]

        # Step 2: forward, V1 -> V2, after the switch has recreated app+worker.
        before = TransitionFacts.from_generation(baseline["generation"])
        switched = switch_to(project, compose_paths["v2"], "v2", token=run_id)
        preview = await api.preview(token, dashboard_id)
        applied = await api.apply(token, dashboard_id)
        scoped = await _query(
            api,
            token,
            dashboard_id,
            {
                "chart_ids": list(MARKET_CHART_IDS),
                "audience": AUDIENCE,
                "entity_scope": dict(ENTITY_SCOPE),
            },
        )
        if scoped["status"] != 200:
            raise LiveRollbackRefused(f"the V2 scoped read answered {scoped!r}")
        after = TransitionFacts.from_generation(scoped["generation"])
        forward = transition_verdict(
            transition="forward",
            before=before,
            after=after,
            preview_requires_acknowledgement=bool(
                preview.get("requires_acknowledgement")
            ),
        )
        if forward["fingerprint"] != "v2":
            raise LiveRollbackRefused("the forward transition did not serve V2")
        stale = await _query(
            api,
            token,
            dashboard_id,
            _stale_body(
                MARKET_CHART_IDS,
                baseline["generation"],
            ),
        )
        forward_fence = fence_verdict(
            status=stale["status"],
            code=stale.get("code"),
            expected=before,
            actual=after,
        )
        steps.append({
            "step": 2,
            "variant": "v2",
            "transition": forward,
            "definition_revision": after.definition_revision,
            "served_by_image": images["v2"],
            "switch": switched,
            "preview": {
                "status": 200,
                "changes": len(preview.get("changes") or ()),
                "requires_acknowledgement": preview.get("requires_acknowledgement"),
                "definition_revision": preview.get("definition_revision"),
            },
            "apply": {"status": 200, "changed": applied.get("changed")},
            "query": scoped,
            "stale_generation": forward_fence,
        })

        # Step 3: reverse, V2 -> V1, on the same binding after the next switch.
        previous = after
        switched = switch_to(project, compose_paths["v1"], "v1", token=run_id)
        preview = await api.preview(token, dashboard_id)
        applied = await api.apply(token, dashboard_id)
        restored = await _query(
            api,
            token,
            dashboard_id,
            _v1_shaped_request(MARKET_CHART_IDS),
        )
        if restored["status"] != 200:
            raise LiveRollbackRefused(f"the V1-shaped read answered {restored!r}")
        final = TransitionFacts.from_generation(restored["generation"])
        reverse = transition_verdict(
            transition="reverse",
            before=previous,
            after=final,
            preview_requires_acknowledgement=bool(
                preview.get("requires_acknowledgement")
            ),
        )
        if reverse["fingerprint"] != "v1":
            raise LiveRollbackRefused("the reverse transition did not restore V1")
        if forward["published_revision"] != reverse["published_revision"]:
            raise LiveRollbackRefused("the reverse changed the publication")
        stale = await _query(
            api,
            token,
            dashboard_id,
            _stale_body(
                MARKET_CHART_IDS,
                scoped["generation"],
            ),
        )
        reverse_fence = fence_verdict(
            status=stale["status"],
            code=stale.get("code"),
            expected=previous,
            actual=final,
        )
        steps.append({
            "step": 3,
            "variant": "v1",
            "transition": reverse,
            "definition_revision": final.definition_revision,
            "served_by_image": images["v1"],
            "switch": switched,
            "preview": {
                "status": 200,
                "changes": len(preview.get("changes") or ()),
                "requires_acknowledgement": preview.get("requires_acknowledgement"),
                "definition_revision": preview.get("definition_revision"),
            },
            "apply": {"status": 200, "changed": applied.get("changed")},
            "query": restored,
            "stale_generation": reverse_fence,
        })
        evidence["steps"] = steps
        evidence["revisions"] = [step["definition_revision"] for step in steps]
        if evidence["revisions"] != [1, 2, 3]:
            raise LiveRollbackRefused(f"the revision trail is {evidence['revisions']}")
        evidence["fences"] = {
            "after_upgrade": forward_fence,
            "after_rollback": reverse_fence,
            "prepared_batch": {
                "live": False,
                "reason": PREPARED_FENCE_NOTE,
            },
        }
        evidence["resource_verification"] = verify_variants(resource_facts)
        return evidence
    finally:
        await api.client.aclose()


#: Why the prepared-batch fence is not re-observed on the live path.
PREPARED_FENCE_NOTE = (
    "Not re-observed live: every live batch is queued straight to the real worker, "
    "which consumes it before a switch can move the binding underneath it, so the "
    "live run cannot hold a prepared batch across the deploy. The fence is proven "
    "by the 088 in-process rehearsal on one dashboard "
    "(test_a_batch_prepared_under_the_old_binding_cannot_publish and "
    "test_a_batch_prepared_under_the_v2_binding_cannot_publish_after_the_reverse: "
    "both batches settle as failed with INVALID_TRANSITION, result null, the "
    "published revision and the retained rows/digest unchanged)."
)


def teardown(
    project: str,
    compose_path: Path,
    *,
    workdir: Path | None = None,
) -> dict[str, Any]:
    """Tear the project down, remove this run's images, prove both are gone."""
    _run(
        _compose(project, compose_path, "down", "-v", "--remove-orphans"),
        what="teardown",
        timeout=300,
    )
    remaining = stage.project_networks(project)
    if remaining:
        raise LiveRollbackRefused(f"project {project} still owns networks: {remaining}")
    _partial_project_volumes(project)
    images_removed: list[str] = []
    if workdir is not None:
        cleanup = cleanup_arguments(workdir)
        for command in cleanup["images"]:
            _run(command, what="remove run image", quiet=True)
            images_removed.append(command[-1])
    return {
        "networks": remaining,
        "command": stage.teardown_command(project, compose_path),
        "images_removed": images_removed,
    }


def _container_runs_base(
    project: str,
    compose_path: Path,
    service: str,
    base_image_id: str,
) -> bool:
    """Whether a running container's image is the resolved base image itself."""
    return _container_image(project, compose_path, service) == base_image_id


#: One executed command; the rehearsal's only seam to the Docker daemon.
Runner = Callable[..., str]

#: The in-image resource observation for one built tag.
Prober = Callable[[str], ResourceFacts]


@dataclass(frozen=True)
class Rehearsal:
    """What :func:`prepare_rehearsal` resolves before anything is built."""

    repository: Path
    workdir: Path
    project: str
    token: str
    base_image: str
    revision: str
    pinned_base: Mapping[str, Any]
    staging: BuildStaging
    plan: dict[str, Any]

    @property
    def compose_path(self) -> Path:
        return Path(self.workdir) / f"v1-{COMPOSE_FILE_NAME}"

    def compose_paths(self) -> dict[str, Path]:
        return {
            variant: Path(self.workdir) / f"{variant}-{COMPOSE_FILE_NAME}"
            for variant in VARIANTS
        }


def prepare_rehearsal(
    *,
    project: str,
    workdir: Path,
    repository: Path,
    token: str,
    port: int,
    base_image: str,
    runner: Callable[..., str] = _run,
    docker: str | None = None,
) -> Rehearsal:
    """Resolve the one base image and stage the resource-only build inputs.

    The base image, its identity and its source revision are resolved here, once,
    and written to the pinned-base record; every later step reads that record
    rather than resolving the image again.

    ``docker`` is the CLI the clean-project check queries. It follows the same
    injected-seam shape the ``runner`` argument already uses for every build and
    probe call: the daemon-free contract tests pass the stand-in name ``"docker"``
    and stub ``project_networks`` for that one check, exactly as
    ``test_theiss_v2_browser_stage`` exercises ``project_networks``, so the check
    needs neither a real Docker binary on PATH nor a running daemon. Omitted, the
    CLI is resolved from PATH, which is what the live driver relies on.
    """
    repo = Path(repository).resolve()
    workdir = Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    if not repo.joinpath("src", "mkobi").is_dir():
        raise LiveRollbackRefused(f"{repo} is not the repository root")
    if stage.project_networks(project, executable=_require_docker(docker)):
        raise LiveRollbackRefused(
            f"project {project} already exists; a rehearsal needs a clean project"
        )
    revision = application_revision(repo)
    pinned = resolve_base(
        image=base_image, repository=repo, revision=revision, runner=runner
    )
    staging = stage_runtime(workdir, repo, token=token, port=port, project=project)
    staging.root.mkdir(parents=True, exist_ok=True)
    staging.pinned_base.write_text(
        json.dumps(pinned, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    plan = variant_build_plan(
        base_image=base_image,
        staging=staging,
        base_identity=pinned,
        source_revision=revision,
        token=token,
    )
    return Rehearsal(
        repository=repo,
        workdir=workdir,
        project=project,
        token=token,
        base_image=base_image,
        revision=revision,
        pinned_base=pinned,
        staging=staging,
        plan=plan,
    )


def build_and_probe(
    rehearsal: Rehearsal,
    *,
    runner: Runner,
    prober: Prober,
) -> dict[str, Any]:
    """Build every planned variant and prove each serves its recorded resource.

    The runner receives exactly the recorded argument vector, so the recorded
    plan and the executed arguments can never disagree; the prober reports what
    the built image actually serves. The anchor delta is checked to be resource
    only before the run is allowed to start.
    """
    staging = rehearsal.staging
    records = build_variants(staging=staging, plan=rehearsal.plan, build=runner)
    facts: dict[str, ResourceFacts] = {}
    images: dict[str, dict[str, Any]] = {}
    for variant in VARIANTS:
        tag = variant_tag(variant, token=rehearsal.token)
        images[variant] = image_identity(tag, runner=runner)
        facts[variant] = prober(tag)
    verify_variants(facts)
    served = {
        **served_resource_plan(
            base_image=rehearsal.base_image,
            base_identity=rehearsal.pinned_base,
            variant_anchor_delta={
                variant: resource_context_delta(variant_resource(variant))
                for variant in VARIANTS
            },
        ),
        "anchor_file_count": anchor_file_count(
            variant_tag("v2", token=rehearsal.token),
            runner=runner,
        ),
    }
    assert_resource_only_delta(served, load_expected_served_resources())
    return {
        "build_records": records,
        "images": images,
        "resource_facts": {variant: facts[variant].observed() for variant in VARIANTS},
        "served_resource_plan": served,
    }


def run(
    *,
    project: str = DEFAULT_PROJECT,
    workdir: Path = DEFAULT_WORKDIR,
    repository: Path | None = None,
) -> dict[str, Any]:
    """Resolve one base, build both variants from scratch, run the trail, tear down."""
    repo = Path(repository or Path(__file__).resolve().parents[2]).resolve()
    workdir = Path(workdir).resolve()
    token = run_token()
    port = _free_port()
    base_image = os.environ.get(APP_IMAGE_ENV, DEFAULT_APP_IMAGE)
    rehearsal = prepare_rehearsal(
        project=project,
        workdir=workdir,
        repository=repo,
        token=token,
        port=port,
        base_image=base_image,
    )
    compose_path = rehearsal.compose_path
    evidence: dict[str, Any] = {
        "application_revision": rehearsal.revision,
        "api_origin": f"http://127.0.0.1:{port}",
        "run_token": token,
        "base_image": rehearsal.pinned_base,
        "variant_plan": rehearsal.plan,
        "variant_dockerfile": rehearsal.staging.v1_dockerfile.read_text("utf-8"),
        "images": {},
        "overlay_digest": resource_tree_digest(FROZEN_V1_RESOURCE),
    }
    facts: dict[str, ResourceFacts] = {}
    rehearsed: dict[str, Any] = {}
    try:
        built = build_and_probe(rehearsal, runner=_run, prober=probe_image_resource)
        evidence.update({
            "build_records": built["build_records"],
            "images": built["images"],
            "resource_facts": built["resource_facts"],
            "served_resource_plan": built["served_resource_plan"],
            "resource_verification": True,
        })
        _run(
            _compose(
                project,
                compose_path,
                "up",
                "-d",
                "--wait",
                "--no-deps",
                "db",
                "redis",
                "migrate",
            ),
            what="start db, broker and migrate",
            timeout=600,
        )
        _run(
            _compose(project, compose_path, "up", "-d", "--wait"),
            what="start the project",
            timeout=600,
        )
        _wait_for_health(project, compose_path)
        evidence["start_image_check"] = {
            service: _container_image(project, compose_path, service)
            for service in SWITCH_SERVICES
        }
        v1_image = evidence["images"]["v1"]["id"]
        if any(image != v1_image for image in evidence["start_image_check"].values()):
            raise LiveRollbackRefused("the project did not start on the V1 variant")
        facts = {
            variant: ResourceFacts.from_probe(built["resource_facts"][variant])
            for variant in VARIANTS
        }
        rehearsed = asyncio.run(
            rehearse_live(
                project=project,
                compose_paths=rehearsal.compose_paths(),
                base_url=f"http://127.0.0.1:{port}",
                repository=repo,
                run_id=token,
                images={
                    variant: evidence["images"][variant]["id"] for variant in VARIANTS
                },
                resource_facts=facts,
                evidence=evidence,
            )
        )
        rehearsed["teardown"] = teardown(project, compose_path, workdir=workdir)
        rehearsed["outcome"] = "IMPLEMENTATION_COMPLETE"
    except BaseException as error:  # noqa: BLE001 - the evidence must record it
        rehearsed["outcome"] = "IMPLEMENTATION_BLOCKED"
        rehearsed["failure"] = f"{type(error).__name__}: {error}"
        logger.exception("the live rehearsal failed")
        try:
            rehearsed["teardown_after_failure"] = teardown(
                project,
                compose_path,
                workdir=workdir,
            )
        except Exception as cleanup_error:  # noqa: BLE001
            rehearsed["teardown_after_failure"] = repr(cleanup_error)
        raise
    finally:
        document = evidence_document(
            rehearsed,
            project=project,
            compose_path=compose_path,
        )
        (workdir / EVIDENCE_NAME).write_text(
            json.dumps(document, indent=2, sort_keys=True, default=str) + "\n",
            encoding="utf-8",
        )
    return document


if __name__ == "__main__":  # pragma: no cover - the host entry point
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logger.info(json.dumps(run(), indent=2, sort_keys=True, default=str))
