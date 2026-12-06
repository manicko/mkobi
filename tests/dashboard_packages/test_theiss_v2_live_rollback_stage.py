"""Contract tests for the live two-image rollback stage (task 096).

Task 096 rehearses the same-dashboard rollback through the *deployed* HTTP path:
the registry accepts exactly one package key (``theiss``), so V1 and V2 differ
only by the resource installed at the image's own registry anchor. The live
route is therefore a two-image deploy switch -- an image carrying the frozen V1
resource behind the fixed key, and an image carrying the distributed V2
resource -- recreated over one retained database.

These tests pin the pure-data contract of the stage module: how the two image
variants are planned and rendered, how the resource inside each image is
fingerprinted and verified, that a switch recreates *only* the API and the
worker, and the V1 -> V2 -> V1 transition sequence including the fence. Every
one of them runs without a Docker daemon; the live rehearsal itself is driven
separately on the host shell.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import re
import subprocess
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

from tests.dashboard_packages import (
    theiss_v2_live_rollback_stage as live,
    theiss_v2_package_rollback_stage as stage,
)

#: The repository root: the variant images are built from this working tree.
REPOSITORY = Path(__file__).resolve().parents[2]

#: The frozen V1 resource the variant images install at the registry anchor.
FROZEN_V1_RESOURCE = Path(__file__).parent / "fixtures" / "theiss_frozen_v1"

#: The resource roles a complete Theiss package ships.
ROLES = ("processing", "metrics", "charts", "filters", "layout")

#: Task 096's measured regression baseline: the V2 anchor counted 1,979 files
#: when its overlay used the repository root as the build context.
V2_ANCHOR_FILES_096 = 1979

#: Daemon-free stand-ins for the conductor's Docker seams. The tests drive the
#: exact ``docker build`` argument vector and the exact teardown vector that the
#: live conductor executes, so agreeing with the recorded plan is observed on the
#: executed arguments rather than on a paraphrase of them.
_REAL_RUN = live._run
_REAL_PROBE = live.probe_image_resource

#: The executable the tests inject for the clean-project probe. It is never
#: spawned: the probe itself is stubbed, so any value proves the seam is wired.
DOCKER_CLI_SEAM = "docker"


def _git(repo: Path, *arguments: str) -> str:
    """Run one git command in a scratch repository and return its stdout."""
    completed = subprocess.run(
        ["git", "-C", str(repo), *arguments],
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


@contextlib.contextmanager
def _pretend_project_is_clean(project: str) -> Iterator[list[str]]:
    """Answer the clean-project probe without a Docker CLI or a daemon.

    ``prepare_rehearsal`` proves the disposable project owns no network before
    anything is staged. That proof is one ``stage.project_networks`` call whose
    CLI can be injected; the daemon-free contract tests drive that call through
    the seam -- ``docker="docker"`` for the executable, and the network listing
    stubbed to empty -- instead of spawning a real binary, the same way
    ``test_theiss_v2_browser_stage`` exercises ``project_networks``. Every other
    Docker-touching call in a rehearsal is already injected through ``runner``,
    so the whole preparation stays as daemon-free as the rest of this module.

    Yields a one-element list recording the executable the probe received, so a
    caller can assert the check ran against its own project.
    """
    calls: list[str] = []

    def _project_networks(name: str, *, executable: str | None = None) -> list[str]:
        assert name == project, f"the clean-project probe names another project: {name}"
        assert executable is DOCKER_CLI_SEAM, (
            "the probe must receive the injected CLI seam"
        )
        calls.append(executable)
        return []

    with mock.patch.object(stage, "project_networks", _project_networks):
        yield calls
    assert calls == [DOCKER_CLI_SEAM], (
        f"the clean-project check never ran for {project}"
    )


def resource_fingerprints(root: Path) -> tuple[str, str]:
    """Fingerprint one resource tree as the registry would load it.

    Runs in the same interpreter as the rest of the suite and reads the tree
    through :func:`tests.dashboard_packages.theiss_v2_live_rollback_stage.compile_probe`
    for the live run; here the test builds the same document itself so the
    expected value does not depend on the code under test.
    """
    from mkobi.dashboard_packages.models import DashboardPackageDefinition
    from mkobi.dashboard_packages.registry import get_preprocessor
    from mkobi.models.dashboard_package import definition_fingerprints

    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    get_preprocessor(manifest["processor"], manifest["processor_version"])
    documents: dict[str, Any] = {"manifest": manifest}
    for role in ROLES:
        documents[role] = json.loads(
            (root / manifest["files"][role]).read_text(encoding="utf-8")
        )
    definition = DashboardPackageDefinition.model_validate_json(json.dumps(documents))
    full, data = definition_fingerprints(definition)
    return str(full), str(data)


# --- The variant build plan ---------------------------------------------------


def test_the_two_variants_share_one_base_and_differ_only_in_the_resource() -> None:
    """Both variants resolve to one base and differ only in the resource.

    A variant that rebuilt the application would not be a deploy switch: the
    application revision and its runtime dependencies must be identical, and the
    only difference is the bytes installed at the registry anchor.
    """
    plan = live.variant_build_plan(
        base_image="mkobi/app:local",
        staging=live.BuildStaging(Path(".ai/tmp/096-live-rollback")),
        base_identity={"id": "sha256:" + "b" * 64},
        source_revision="0" * 40,
        token="run1",
    )
    assert plan["base_image"] == "mkobi/app:local"
    assert plan["anchor"] == live.REGISTRY_ANCHOR
    assert live.REGISTRY_ANCHOR == "/app/src/mkobi/dashboard_packages/theiss"
    variants = plan["variants"]
    assert [variant["name"] for variant in variants] == ["v1", "v2"]
    assert [variant["fingerprint"] for variant in variants] == [
        list(live.RESOURCE_FINGERPRINTS["v1"]),
        list(live.RESOURCE_FINGERPRINTS["v2"]),
    ]
    for variant in variants:
        assert variant["base_image"] == plan["base_image"]
        assert variant["source_revision"] == plan["source_revision"]
        assert variant["tag"].startswith(live.IMAGE_REPOSITORY + ":")
        assert variant["tag"].endswith(f"{variant['name']}-run1")
    assert variants[1]["overlay"] is False and variants[1]["context"] is None


def test_the_variant_dockerfile_copies_only_the_resource_tree(
    tmp_path: Path,
) -> None:
    """The rendered V1 Dockerfile copies each allowlisted file explicitly.

    Anything else -- a rebuild step, a second install, a different anchor, or a
    ``COPY .`` that would swallow the Dockerfile itself -- would mean the overlay
    is not resource-only.
    """
    dockerfile = live.render_variant_dockerfile(
        base_image="mkobi/app:local",
        resource_root=FROZEN_V1_RESOURCE,
    )
    lines = [line.strip() for line in dockerfile.splitlines() if line.strip()]
    instructions = [line for line in lines if not line.startswith("#")]
    assert instructions[0] == "FROM mkobi/app:local"
    copied = {line.split()[1] for line in instructions[1:]}
    assert copied == live.overlay_allowlist(FROZEN_V1_RESOURCE)
    assert f"COPY . {live.REGISTRY_ANCHOR}" not in dockerfile
    for line in instructions[1:]:
        assert line.endswith(f"{live.REGISTRY_ANCHOR}/{line.split()[1]}")


def test_both_variants_are_built_with_the_same_tag_shape(tmp_path: Path) -> None:
    """The build record names the variant's own tag and its own context."""
    staging = live.BuildStaging((tmp_path / "rehearsal").resolve())
    live.stage_v1_context(staging.v1_context, FROZEN_V1_RESOURCE)
    plan = live.variant_build_plan(
        base_image="mkobi/app:local",
        staging=staging,
        base_identity={"id": "sha256:" + "b" * 64},
        source_revision="0" * 40,
        token="run1",
    )
    v1 = {variant["name"]: variant for variant in plan["variants"]}["v1"]
    record = live.variant_build_record(
        v1, staging=staging, base_image="mkobi/app:local"
    )
    arguments = record["arguments"]
    assert record["command"] == " ".join(arguments)
    assert arguments[:3] == ["docker", "build", "-t"]
    assert arguments[3] == f"{live.IMAGE_REPOSITORY}:v1-run1"
    assert Path(arguments[arguments.index("-f") + 1]) == staging.v1_dockerfile
    assert record["context"] == str(staging.v1_context)


# --- Verifying the resource inside each image ---------------------------------


def test_the_probe_reports_the_complete_fingerprints_and_manifest_shape() -> None:
    """The in-image probe validates the resource exactly as the registry loads it.

    The probe is the only trustworthy statement of what an image serves, so it
    loads the resource through the real registry, reads the manifest it finds
    there and prints both complete fingerprints. This test executes the probe
    text in a fresh namespace against this tree's packaged resource, so a probe
    that drifted from the registry would fail here rather than in the live run.
    """
    namespace: dict[str, Any] = {}
    compiled = compile(live.load_probe(), "<probe>", "exec")
    with contextlib.redirect_stdout(io.StringIO()) as captured:
        exec(compiled, namespace)
    facts = json.loads(captured.getvalue())
    assert facts["anchor"] == "mkobi.dashboard_packages.theiss"
    assert facts["manifest_version"]
    assert facts["required_capabilities"] == sorted(facts["required_capabilities"])
    assert len(facts["fingerprint"]) == 64
    assert len(facts["data_contract_fingerprint"]) == 64
    assert facts["fingerprint"] == live.RESOURCE_FINGERPRINTS["v2"][0]


def test_the_variants_are_pinned_to_the_recorded_fingerprints() -> None:
    """The two recorded identities are the frozen V1 and the distributed V2 pair."""
    assert live.RESOURCE_FINGERPRINTS["v1"] == (
        "dfb63bdcd02df5679d1fcb4e1d38862e6f5b0539238739cb9eb89cc9d5158b57",
        "51c1ae87e03e8287333a5f2fa207be5e59016e8b50737c9a68d1e5347b4e52c0",
    )
    # Processor version 2 moves the retained-data contract as well as the definition.
    assert live.RESOURCE_FINGERPRINTS["v2"][1] != live.RESOURCE_FINGERPRINTS["v1"][1]
    assert live.RESOURCE_FINGERPRINTS["v2"][0] != live.RESOURCE_FINGERPRINTS["v1"][0]


def test_verification_refuses_a_variant_serving_another_resource() -> None:
    """A swap of the tags is the failure the verification exists to catch."""
    observed = {
        "v1": live.ResourceFacts(
            manifest_version="1.0.0",
            capabilities=(),
            fingerprint=live.RESOURCE_FINGERPRINTS["v1"][0],
            data_contract_fingerprint=live.RESOURCE_FINGERPRINTS["v1"][1],
        ),
        "v2": live.ResourceFacts(
            manifest_version="1.0.0",
            capabilities=(),
            fingerprint=live.RESOURCE_FINGERPRINTS["v1"][0],
            data_contract_fingerprint=live.RESOURCE_FINGERPRINTS["v1"][1],
        ),
    }
    with pytest.raises(live.LiveRollbackRefused):
        live.verify_variants(observed)


def test_verification_accepts_the_two_expected_variants() -> None:
    """The expected pair passes and is reported as verified."""
    observed = {
        "v1": live.ResourceFacts(
            manifest_version="1.0.0",
            capabilities=(),
            fingerprint=live.RESOURCE_FINGERPRINTS["v1"][0],
            data_contract_fingerprint=live.RESOURCE_FINGERPRINTS["v1"][1],
        ),
        "v2": live.ResourceFacts(
            manifest_version="2.0.0",
            capabilities=("entity_scope_v2",),
            fingerprint=live.RESOURCE_FINGERPRINTS["v2"][0],
            data_contract_fingerprint=live.RESOURCE_FINGERPRINTS["v2"][1],
        ),
    }
    assert live.verify_variants(observed) is True


def test_the_committed_frozen_resource_is_the_v1_variant() -> None:
    """The V1 variant installs the committed fixture, not a copy of it."""
    assert resource_fingerprints(FROZEN_V1_RESOURCE) == live.RESOURCE_FINGERPRINTS["v1"]
    manifest = json.loads((FROZEN_V1_RESOURCE / "manifest.json").read_text("utf-8"))
    assert manifest["version"] == "1.0.0"
    assert "entity_scope_v2" not in manifest["required_capabilities"]


def test_the_resource_tree_digest_notices_a_changed_role(tmp_path: Path) -> None:
    """The overlay context digest covers every role, not only the manifest."""
    copied = tmp_path / "resource"
    copied.mkdir()
    for path in FROZEN_V1_RESOURCE.glob("*.json"):
        (copied / path.name).write_bytes(path.read_bytes())
    before = live.resource_tree_digest(copied)
    (copied / "layout.json").write_bytes((copied / "layout.json").read_bytes() + b"\n")
    assert live.resource_tree_digest(copied) != before


def test_the_frozen_fixture_holds_every_declared_role_file() -> None:
    """The frozen V1 resource ships every role file the overlay requires."""
    assert set(live.overlay_context_members(FROZEN_V1_RESOURCE)) >= set(ROLES)


# --- The deployed-sequence contract -------------------------------------------


def test_a_switch_recreates_only_the_api_and_the_worker() -> None:
    """The database, the broker and the migrator are never recreated by a switch."""
    assert live.SWITCH_SERVICES == ("app", "rq-worker")
    command = live.switch_command(
        live.DEFAULT_PROJECT,
        "v2",
        Path("docker-compose.rollback.yml"),
    )
    assert command.startswith(
        f"docker compose -p {live.DEFAULT_PROJECT} -f docker-compose.rollback.yml up "
    )
    assert "--no-deps" in command
    assert command.endswith(" ".join(live.SWITCH_SERVICES))
    for untouched in ("db", "redis", "migrate"):
        assert re.search(rf"\s{untouched}\s", command) is None
    for untouched in ("db", "redis", "migrate"):
        assert re.search(rf"(^|\s)-{untouched}(\s|$)", command) is None


def test_the_switch_injects_the_variant_image_without_a_runtime_registry_switch() -> (
    None
):
    """The pinned image is chosen by an environment override, not a new key."""
    environment = live.switch_environment("v1", token="run1")
    assert environment == {live.VARIANT_TAG_ENV: f"{live.IMAGE_REPOSITORY}:v1-run1"}
    document = live.render_compose(
        project=live.DEFAULT_PROJECT,
        port=18196,
        repository=REPOSITORY,
        init_scripts=REPOSITORY / "docker" / "init-scripts",
        token="run1",
    )
    for service in live.SWITCH_SERVICES:
        assert document["services"][service]["image"] == live.variant_tag(
            "v1", token="run1"
        )
    assert live.PACKAGE_KEY == "theiss", (
        "the registry key never changes: only the installed resource does"
    )


def test_the_sequence_is_v1_then_v2_then_v1_on_one_binding() -> None:
    """The rehearsal visits three states and two transitions of one binding."""
    plan = live.sequence_plan()
    assert [step["variant"] for step in plan] == ["v1", "v2", "v1"]
    assert [step["expected_revision"] for step in plan] == [1, 2, 3]
    assert [step["transition"] for step in plan] == [None, "forward", "reverse"]
    assert {row["dashboard"] for row in plan} == {"same"}


def test_settle_reads_every_owned_batch_before_a_switch() -> None:
    """A switch may only run once the worker has settled every owned batch."""
    statuses = {"completed": 2, "failed": 1}
    assert live.batches_are_settled(statuses) is True
    assert live.batches_are_settled({"completed": 1, "queued": 1}) is False
    assert live.batches_are_settled({}) is True


def test_the_transition_verdict_accepts_the_expected_trail() -> None:
    """The verdict names what moved and what must have been preserved."""
    verdict = live.transition_verdict(
        transition="reverse",
        before=live.TransitionFacts(
            definition_revision=2,
            fingerprint=live.RESOURCE_FINGERPRINTS["v2"][0],
            data_contract_fingerprint=live.RESOURCE_FINGERPRINTS["v2"][1],
            published_revision=1,
            reset_epoch=0,
        ),
        after=live.TransitionFacts(
            definition_revision=3,
            fingerprint=live.RESOURCE_FINGERPRINTS["v1"][0],
            data_contract_fingerprint=live.RESOURCE_FINGERPRINTS["v1"][1],
            published_revision=1,
            reset_epoch=1,
        ),
        preview_requires_acknowledgement=True,
    )
    assert verdict["changed"] is True
    assert verdict["definition_revision"] == 3
    assert verdict["fingerprint"] == "v1"
    assert "data_contract_fingerprint" in verdict["moved"]
    assert "reset_epoch" in verdict["moved"]
    assert "published_revision" in verdict["preserved"]


def test_the_fence_is_a_generation_conflict_not_an_epoch_side_effect() -> None:
    """The stale generation is checked for the exact status, code and cause."""
    fence = live.fence_verdict(
        status=409,
        code="DASHBOARD_PACKAGE_GENERATION_CONFLICT",
        expected=live.TransitionFacts(
            definition_revision=1,
            fingerprint=live.RESOURCE_FINGERPRINTS["v1"][0],
            data_contract_fingerprint=live.RESOURCE_FINGERPRINTS["v1"][1],
            published_revision=1,
            reset_epoch=0,
        ),
        actual=live.TransitionFacts(
            definition_revision=2,
            fingerprint=live.RESOURCE_FINGERPRINTS["v2"][0],
            data_contract_fingerprint=live.RESOURCE_FINGERPRINTS["v2"][1],
            published_revision=1,
            reset_epoch=0,
        ),
    )
    assert fence["ok"] is True
    assert fence["definition_only"] is True
    with pytest.raises(live.LiveRollbackRefused):
        live.fence_verdict(
            status=409,
            code="DASHBOARD_PACKAGE_DATA_INCOMPATIBLE",
            expected=fence["expected"],
            actual=fence["actual"],
        )


def test_the_evidence_states_production_approval_is_a_separate_milestone() -> None:
    """EI-2: the artifact closes no gate and infers no release authorization."""
    document = live.evidence_document(
        {
            "application_revision": "0" * 40,
            "images": {"v1": "sha256:" + "1" * 64, "v2": "sha256:" + "2" * 64},
            "api_origin": "http://127.0.0.1:18196",
        },
        project=live.DEFAULT_PROJECT,
        compose_path=Path("docker-compose.rollback.yml"),
    )
    assert document["schema"] == live.EVIDENCE_SCHEMA
    assert document["inferred_release_authorization"] is False
    assert document["closed_gates"] == []
    assert document["production_release_approval"] == live.SEPARATE_MILESTONE
    assert document["synthetic_only"] is True
    assert live.DEFAULT_PROJECT == "mkobi-088-candidate"


def test_the_compose_document_pins_the_variant_tag_and_shape() -> None:
    """The rendered project keeps the volumes and makes the tag overridable."""
    document = live.render_compose(
        project=live.DEFAULT_PROJECT,
        port=18196,
        repository=REPOSITORY,
        init_scripts=REPOSITORY / "docker" / "init-scripts",
        variant="v2",
        token="run1",
    )
    assert document["name"] == live.DEFAULT_PROJECT
    for service in live.SWITCH_SERVICES:
        assert document["services"][service]["image"] == live.variant_tag(
            "v2", token="run1"
        )
    assert document["volumes"] == {
        "postgres_data": {},
        "app_data": {},
        "redis_data": {},
    }
    assert document["services"]["redis"]["volumes"] == ["redis_data:/data"]
    for service in ("app", "rq-worker"):
        mount = document["services"][service]["volumes"][0]
        assert mount.endswith(":/opt/mkobi-src:ro"), (
            "the host tree must stay off /app/src so the image resource is served"
        )


def test_the_compose_document_refuses_a_long_lived_project() -> None:
    """A rehearsal project is never the dev or the test stack."""
    for forbidden in (
        "mkobi",
        "mkobi-test",
        "mkobi-test-tqpilot",
        "mko-bazuna",
        "qdrant",
    ):
        with pytest.raises(live.LiveRollbackRefused):
            live.render_compose(
                project=forbidden,
                port=18196,
                repository=REPOSITORY,
                init_scripts=REPOSITORY / "docker" / "init-scripts",
                token="run1",
            )


def test_the_tree_digest_is_stable_for_the_same_inputs() -> None:
    """The overlay digest is content-addressed so a rebuild is reproducible."""
    digest = live.resource_tree_digest(FROZEN_V1_RESOURCE)
    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert (
        digest
        == hashlib.sha256(
            b"".join(
                path.name.encode() + b"\0" + path.read_bytes() + b"\0"
                for path in sorted(FROZEN_V1_RESOURCE.iterdir())
                if path.is_file()
            )
        ).hexdigest()
    )


# --- The driver's own surface -------------------------------------------------


def test_the_driver_is_importable_without_touching_docker() -> None:
    """Importing the stage must not start, stop or inspect any container.

    The module is imported by the suite on every run, so a module-level Docker
    call would make the contract tests depend on the host daemon and on whatever
    the developer happens to have running.
    """
    for name in (
        "run",
        "teardown",
        "switch_to",
        "rehearse_live",
        "probe_image_resource",
    ):
        assert callable(getattr(live, name)), name
    assert live.DEFAULT_WORKDIR.as_posix().startswith(".ai/tmp/")


def test_the_driver_reproves_absence_after_every_teardown() -> None:
    """Teardown is one command plus the network and volume absence proof.

    The rehearsal must never leave a project behind, and a failure path must run
    the same teardown as a success path -- so the proof lives in one function that
    both callers use.
    """
    source = Path(live.__file__).read_text(encoding="utf-8")
    assert 'down", "-v", "--remove-orphans"' in source
    assert "project_networks(project)" in source
    assert "teardown_after_failure" in source
    assert "keep=" not in source, "a live run must not be able to skip its own teardown"


# --- Task 109: the build is scoped to the frozen resource ---------------------


class _RecordingRunner:
    """A daemon-free stand-in for ``_run`` that records every executed vector.

    ``image_identity`` and ``anchor_file_count`` go through the runner too, so the
    fake answers the ``docker inspect``/``docker run`` probes from a scripted map
    and records every other vector verbatim. The base image answers with its
    scripted id; the V2 tag (the base retagged) keeps that id, and the built V1
    tag answers with a different one, so a swapped image would be observable.
    """

    def __init__(self, *, base_id: str, anchor_counts: dict[str, int]) -> None:
        self.base_id = base_id
        self.anchor_counts = anchor_counts
        self.executed: list[list[str]] = []

    def _id_for(self, tag: str) -> str:
        if tag == live.variant_tag("v2", token="run1"):
            return self.base_id
        if tag == live.variant_tag("v1", token="run1"):
            return "sha256:" + "1" * 64
        return self.base_id

    def __call__(self, arguments: Sequence[str], *, what: str, **_: Any) -> str:
        self.executed.append(list(arguments))
        joined = " ".join(arguments)
        if joined.startswith("docker inspect"):
            fmt = arguments[arguments.index("--format") + 1]
            tag = arguments[-1]
            if fmt == "{{.Id}}":
                return self._id_for(tag) + "\n"
            if fmt == "{{json .RepoDigests}}":
                return "[]\n"
            if fmt == "{{.Os}}/{{.Architecture}}":
                return "linux/amd64\n"
            if fmt == "{{.Created}}":
                return "2026-01-01T00:00:00Z\n"
            return "{}\n"
        if joined.startswith("docker run") and "wc -l" in joined:
            for tag, count in self.anchor_counts.items():
                if tag in arguments:
                    return f"{count}\n"
            return "0\n"
        return ""

    @property
    def builds(self) -> list[list[str]]:
        return [vector for vector in self.executed if vector[:2] == ["docker", "build"]]

    @property
    def retags(self) -> list[list[str]]:
        return [
            vector
            for vector in self.executed
            if vector[:3] == ["docker", "image", "tag"]
        ]


def _probe_from_sources(
    sources: dict[str, live.ResourceFacts],
) -> Callable[[str], live.ResourceFacts]:
    def probe(tag: str) -> live.ResourceFacts:
        for variant in live.VARIANTS:
            if tag == live.variant_tag(variant, token="run1"):
                return sources[variant]
        raise AssertionError(f"unexpected probe of {tag}")

    return probe


def _facts_for(variant: str) -> live.ResourceFacts:
    full, data = live.RESOURCE_FINGERPRINTS[variant]
    return live.ResourceFacts(
        manifest_version="1.0.0" if variant == "v1" else "2.0.0",
        capabilities=() if variant == "v1" else ("entity_scope_v2",),
        fingerprint=full,
        data_contract_fingerprint=data,
    )


def test_the_executed_build_arguments_are_rehearsal_scoped(tmp_path: Path) -> None:
    """The live conductor builds V1 from a scratch context and V2 by retag.

    This is the AC 3 regression against the former wiring: the V2 variant was
    built from the repository root, so the repository tree landed in the anchor.
    Every executed vector must stay inside the rehearsal workspace, V2 must not
    be built at all (it is the resolved base image), and nothing at the
    repository root may be written.
    """
    workdir = (tmp_path / "rehearsal").resolve()
    repo = tmp_path / "repo"
    (repo / "src" / "mkobi").mkdir(parents=True)
    _git(repo, "init")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "src" / "mkobi" / "marker.txt").write_text("x", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "init")

    runner = _RecordingRunner(
        base_id="sha256:" + "b" * 64,
        anchor_counts={live.variant_tag("v2", token="run1"): 15},
    )
    with _pretend_project_is_clean(live.DEFAULT_PROJECT):
        rehearsal = live.prepare_rehearsal(
            project=live.DEFAULT_PROJECT,
            workdir=workdir,
            repository=repo,
            token="run1",
            port=18196,
            base_image="mkobi/app:local",
            runner=runner,
            docker=DOCKER_CLI_SEAM,
        )
    live.build_and_probe(
        rehearsal,
        runner=runner,
        prober=_probe_from_sources({
            variant: _facts_for(variant) for variant in live.VARIANTS
        }),
    )

    builds = runner.builds
    assert [vector[vector.index("-t") + 1] for vector in builds] == [
        live.variant_tag("v1", token="run1"),
    ], "only V1 is built; V2 is the resolved base image"
    v1_build = builds[0]
    assert "-f" in v1_build
    assert (
        Path(v1_build[v1_build.index("-f") + 1])
        .parent.resolve()
        .is_relative_to(workdir)
    )
    assert Path(v1_build[-1]).resolve().is_relative_to(workdir)
    assert not Path(v1_build[-1]).resolve().is_relative_to(repo)
    assert runner.retags == [
        [
            "docker",
            "image",
            "tag",
            "mkobi/app:local",
            live.variant_tag("v2", token="run1"),
        ]
    ], "docker image tag SOURCE TARGET: the base is retagged, not vice versa"
    for vector in runner.executed:
        for token in vector:
            if token.startswith(str(repo)):
                raise AssertionError(
                    f"a rehearsal vector names the repository: {vector}"
                )
    assert not (repo / live.V1_CONTEXT_DIR).exists()
    assert not (repo / "Dockerfile.theiss-rollback").exists()


def test_the_v1_context_copies_only_the_allowlist(tmp_path: Path) -> None:
    """The scratch context holds the manifest, its roles and its own Dockerfile.

    ``preprocessing.py`` and ``__init__.py`` stay the base image's own modules;
    the generated Dockerfile is inside the context, so a ``COPY .`` would land it
    in the anchor. The Dockerfile must therefore copy each file by name.
    """
    context = live.stage_v1_context(tmp_path / "v1-context", FROZEN_V1_RESOURCE)
    allowlist = live.overlay_allowlist(FROZEN_V1_RESOURCE)
    manifest = json.loads((FROZEN_V1_RESOURCE / "manifest.json").read_text("utf-8"))
    assert allowlist == {"manifest.json", *manifest["files"].values()}
    assert {path.name for path in context.iterdir() if path.is_file()} == {
        *allowlist,
        live.V1_DOCKERFILE_NAME,
    }
    dockerfile = (context / live.V1_DOCKERFILE_NAME).read_text("utf-8")
    assert f"COPY . {live.REGISTRY_ANCHOR}" not in dockerfile
    assert f"COPY {live.V1_DOCKERFILE_NAME} " not in dockerfile
    for role_file in allowlist:
        assert f" {role_file} {live.REGISTRY_ANCHOR}/{role_file}" in dockerfile


def test_the_base_image_is_resolved_once_and_recorded(tmp_path: Path) -> None:
    """One resolution feeds the build plan, the records and the evidence."""
    workdir = (tmp_path / "rehearsal").resolve()
    repo = tmp_path / "repo"
    (repo / "src" / "mkobi").mkdir(parents=True)
    _git(repo, "init")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "src" / "mkobi" / "marker.txt").write_text("x", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "init")
    revision = _git(repo, "rev-parse", "HEAD")

    runner = _RecordingRunner(base_id="sha256:" + "b" * 64, anchor_counts={})
    with _pretend_project_is_clean(live.DEFAULT_PROJECT):
        rehearsal = live.prepare_rehearsal(
            project=live.DEFAULT_PROJECT,
            workdir=workdir,
            repository=repo,
            token="run1",
            port=18196,
            base_image="mkobi/app:local",
            runner=runner,
            docker=DOCKER_CLI_SEAM,
        )
    pinned = live.load_pinned_base(rehearsal.staging.pinned_base)
    assert pinned["source_revision"] == revision
    assert pinned["id"] == "sha256:" + "b" * 64
    assert pinned["platform"] == "linux/amd64"
    base_inspects = [
        vector
        for vector in runner.executed
        if vector[:3] == ["docker", "inspect", "--format"]
        and vector[-1] == "mkobi/app:local"
    ]
    assert base_inspects, "the base image must be inspected through the runner"
    assert rehearsal.plan["base_identity"] == pinned
    assert rehearsal.plan["source_revision"] == revision
    for variant in rehearsal.plan["variants"]:
        assert variant["base_image"] == "mkobi/app:local"
        assert variant["source_revision"] == revision
    assert rehearsal.plan["variants"][1]["source"] == live.VARIANT_SOURCES["v2"]


def test_a_repository_tree_in_the_anchor_is_refused(tmp_path: Path) -> None:
    """Task 096 measured 1,979 anchor files; the check must still refuse that.

    The base anchor holds a handful of files plus inactive bytecode, so a
    resource-only run passes; the former repository-root overlay does not.
    """
    expected = live.load_expected_served_resources()
    plan = live.served_resource_plan(
        base_image="mkobi/app:local",
        base_identity={"id": "b"},
        variant_anchor_delta={
            "v1": live.resource_context_delta(FROZEN_V1_RESOURCE),
            "v2": live.resource_context_delta(None),
        },
    )
    live.assert_resource_only_delta({**plan, "anchor_file_count": 15}, expected)
    with pytest.raises(live.LiveRollbackRefused):
        live.assert_resource_only_delta(
            {**plan, "anchor_file_count": V2_ANCHOR_FILES_096},
            expected,
        )
    with pytest.raises(live.LiveRollbackRefused):
        live.assert_resource_only_delta(
            {
                **plan,
                "variants": {"v1": {"added": ["src"]}, "v2": {"added": []}},
                "anchor_file_count": 15,
            },
            expected,
        )


def test_the_cleanup_is_the_owned_project_and_the_run_images(tmp_path: Path) -> None:
    """Cleanup names one disposable project and only this run's image tags."""
    workdir = (tmp_path / "rehearsal").resolve()
    workdir.mkdir(parents=True)
    (workdir / "run.json").write_text(
        json.dumps({
            "token": "run1",
            "project": live.DEFAULT_PROJECT,
            "tags": {
                variant: live.variant_tag(variant, token="run1")
                for variant in live.VARIANTS
            },
        }),
        encoding="utf-8",
    )
    cleanup = live.cleanup_arguments(workdir)
    assert cleanup["compose"][:6] == [
        "docker",
        "compose",
        "-p",
        live.DEFAULT_PROJECT,
        "-f",
        str(workdir / f"v1-{live.COMPOSE_FILE_NAME}"),
    ]
    assert cleanup["compose"][-3:] == ["down", "-v", "--remove-orphans"]
    assert cleanup["images"] == [
        ["docker", "image", "rm", live.variant_tag("v1", token="run1")],
        ["docker", "image", "rm", live.variant_tag("v2", token="run1")],
    ]
    assert not any("mkobi/app:local" in vector for vector in cleanup["images"])


def test_the_former_wiring_is_reproduced_and_refused(tmp_path: Path) -> None:
    """The exact former plan -- V2 from the repository root -- is refused.

    Task 096's wiring built each variant with ``docker build ... <repo>`` through
    a repository-root Dockerfile. Its V2 context is the repository itself, so the
    protection is structural, not a callable guard: the conductor builds V2 by
    retagging the base (no repository context) and keeps the V1 context inside the
    rehearsal workspace.

    Every executed build's context and Dockerfile path are checked against **both**
    the scratch repository the conductor was handed *and* the real repository root
    (``REPOSITORY``), so a build that reaches either tree fails here -- 096's actual
    wiring (``-f <real repo>/Dockerfile.theiss-rollback <real repo>``) included.

    The clean-project probe is answered by the stubbed ``stage.project_networks``
    through the injected CLI seam, so the negative control keeps running on a
    runner without a Docker binary or a daemon.
    """
    workdir = (tmp_path / "rehearsal").resolve()
    repo = tmp_path / "repo"
    (repo / "src" / "mkobi").mkdir(parents=True)
    _git(repo, "init")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "src" / "mkobi" / "marker.txt").write_text("x", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "init")

    runner = _RecordingRunner(
        base_id="sha256:" + "b" * 64,
        anchor_counts={live.variant_tag("v2", token="run1"): 15},
    )
    with _pretend_project_is_clean(live.DEFAULT_PROJECT):
        rehearsal = live.prepare_rehearsal(
            project=live.DEFAULT_PROJECT,
            workdir=workdir,
            repository=repo,
            token="run1",
            port=18196,
            base_image="mkobi/app:local",
            runner=runner,
            docker=DOCKER_CLI_SEAM,
        )
    built = live.build_and_probe(
        rehearsal,
        runner=runner,
        prober=_probe_from_sources({
            variant: _facts_for(variant) for variant in live.VARIANTS
        }),
    )

    assert "COPY . " not in built["build_records"]["v1"]["dockerfile"]
    assert runner.builds, "the V1 overlay is still built from its scratch context"
    # The context the conductor was given, and the real repository root, are both
    # forbidden as build inputs. Checking only the scratch repo would make the
    # predicate blind to 096's former repository-root build.
    forbidden_roots = (rehearsal.repository, REPOSITORY.resolve())
    for vector in runner.builds:
        assert vector[:2] == ["docker", "build"], (
            f"unexpected non-build vector {vector}"
        )
        paths = [vector[-1]]
        if "-f" in vector:
            paths.append(vector[vector.index("-f") + 1])
        for candidate in paths:
            resolved = Path(candidate).resolve()
            for root in forbidden_roots:
                assert not resolved.is_relative_to(root), (
                    f"build input {resolved} is inside the repository {root}"
                )
    plan = live.variant_build_plan(
        base_image="mkobi/app:local",
        staging=rehearsal.staging,
        base_identity={"id": "b"},
        source_revision="0" * 40,
        token="run1",
    )
    v2 = {variant["name"]: variant for variant in plan["variants"]}["v2"]
    assert v2["overlay"] is False
    assert v2["context"] is None
    assert v2["dockerfile"] is None
