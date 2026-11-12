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
from pathlib import Path
from typing import Any

import pytest

from tests.dashboard_packages import theiss_v2_live_rollback_stage as live

#: The repository root: the variant images are built from this working tree.
REPOSITORY = Path(__file__).resolve().parents[2]

#: The frozen V1 resource the variant images install at the registry anchor.
FROZEN_V1_RESOURCE = Path(__file__).parent / "fixtures" / "theiss_frozen_v1"

#: The resource roles a complete Theiss package ships.
ROLES = ("processing", "metrics", "charts", "filters", "layout")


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
    """Both variants build FROM the same image and COPY only the resource tree.

    A variant that rebuilt the application would not be a deploy switch: the
    application revision and its runtime dependencies must be identical, and the
    only difference is the bytes installed at the registry anchor.
    """
    plan = live.variant_build_plan(base_image="mkobi/app:local")
    assert plan["base_image"] == "mkobi/app:local"
    assert plan["anchor"] == live.REGISTRY_ANCHOR
    assert live.REGISTRY_ANCHOR == "/app/src/mkobi/dashboard_packages/theiss"
    variants = plan["variants"]
    assert [variant["name"] for variant in variants] == ["v1", "v2"]
    assert [variant["fingerprint"] for variant in variants] == [
        list(live.RESOURCE_FINGERPRINTS["v1"]), list(live.RESOURCE_FINGERPRINTS["v2"]),
    ]
    for variant in variants:
        assert variant["base_image"] == plan["base_image"]
        assert variant["tag"].startswith(live.IMAGE_REPOSITORY + ":")
        assert variant["tag"].endswith(variant["name"])


def test_the_variant_dockerfile_copies_only_the_resource_tree(
    tmp_path: Path,
) -> None:
    """The rendered Dockerfile is one ``FROM`` and one ``COPY`` to the anchor.

    Anything else -- a rebuild step, a second install, a different anchor --
    would mean the variants are not the same application revision.
    """
    dockerfile = live.render_variant_dockerfile(
        base_image="mkobi/app:local", resource_root=FROZEN_V1_RESOURCE,
    )
    lines = [line.strip() for line in dockerfile.splitlines() if line.strip()]
    instructions = [line for line in lines if not line.startswith("#")]
    assert instructions == [
        "FROM mkobi/app:local",
        f"COPY . {live.REGISTRY_ANCHOR}",
    ]
    assert dockerfile.endswith("\n")


def test_both_variants_are_built_with_the_same_tag_shape(tmp_path: Path) -> None:
    """The build command names the variant's own tag and its own context."""
    command = live.variant_build_command(
        "v1", repository=REPOSITORY, resource_root=FROZEN_V1_RESOURCE,
    )
    assert command.startswith("docker build ")
    assert f"-t {live.IMAGE_REPOSITORY}:v1" in command
    assert f"-f {live.variant_dockerfile_path(REPOSITORY).as_posix()}" in command
    assert command.endswith(f"{FROZEN_V1_RESOURCE.as_posix()}")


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
    assert live.RESOURCE_FINGERPRINTS["v2"][1] == live.RESOURCE_FINGERPRINTS["v1"][1]
    assert live.RESOURCE_FINGERPRINTS["v2"][0] != live.RESOURCE_FINGERPRINTS["v1"][0]


def test_verification_refuses_a_variant_serving_another_resource() -> None:
    """A swap of the tags is the failure the verification exists to catch."""
    observed = {
        "v1": live.ResourceFacts(
            manifest_version="1.0.0", capabilities=(),
            fingerprint=live.RESOURCE_FINGERPRINTS["v1"][0],
            data_contract_fingerprint=live.RESOURCE_FINGERPRINTS["v1"][1],
        ),
        "v2": live.ResourceFacts(
            manifest_version="1.0.0", capabilities=(),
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
            manifest_version="1.0.0", capabilities=(),
            fingerprint=live.RESOURCE_FINGERPRINTS["v1"][0],
            data_contract_fingerprint=live.RESOURCE_FINGERPRINTS["v1"][1],
        ),
        "v2": live.ResourceFacts(
            manifest_version="2.0.0", capabilities=("entity_scope_v2",),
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
    (copied / "layout.json").write_bytes(
        (copied / "layout.json").read_bytes() + b"\n"
    )
    assert live.resource_tree_digest(copied) != before


def test_the_overlay_context_is_the_resource_tree_itself() -> None:
    """The build context is the resource directory, which holds all five roles."""
    assert set(live.overlay_context_members(FROZEN_V1_RESOURCE)) >= set(ROLES)


# --- The deployed-sequence contract -------------------------------------------


def test_a_switch_recreates_only_the_api_and_the_worker() -> None:
    """The database, the broker and the migrator are never recreated by a switch."""
    assert live.SWITCH_SERVICES == ("app", "rq-worker")
    command = live.switch_command(
        live.DEFAULT_PROJECT, "v2", Path("docker-compose.rollback.yml"),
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


def test_the_switch_injects_the_variant_image_without_a_runtime_registry_switch() -> None:
    """The pinned image is chosen by an environment override, not a new key."""
    environment = live.switch_environment("v1")
    assert environment == {live.VARIANT_TAG_ENV: f"{live.IMAGE_REPOSITORY}:v1"}
    document = live.render_compose(
        project=live.DEFAULT_PROJECT, port=18196, repository=REPOSITORY,
        init_scripts=REPOSITORY / "docker" / "init-scripts",
    )
    for service in live.SWITCH_SERVICES:
        assert document["services"][service]["image"] == live.variant_tag("v1")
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
            definition_revision=2, fingerprint=live.RESOURCE_FINGERPRINTS["v2"][0],
            data_contract_fingerprint=live.RESOURCE_FINGERPRINTS["v2"][1],
            published_revision=1, reset_epoch=0,
        ),
        after=live.TransitionFacts(
            definition_revision=3, fingerprint=live.RESOURCE_FINGERPRINTS["v1"][0],
            data_contract_fingerprint=live.RESOURCE_FINGERPRINTS["v1"][1],
            published_revision=1, reset_epoch=0,
        ),
        preview_requires_acknowledgement=False,
    )
    assert verdict["changed"] is True
    assert verdict["definition_revision"] == 3
    assert verdict["fingerprint"] == "v1"


def test_the_fence_is_a_generation_conflict_not_an_epoch_side_effect() -> None:
    """The stale generation is checked for the exact status, code and cause."""
    fence = live.fence_verdict(
        status=409,
        code="DASHBOARD_PACKAGE_GENERATION_CONFLICT",
        expected=live.TransitionFacts(
            definition_revision=1, fingerprint=live.RESOURCE_FINGERPRINTS["v1"][0],
            data_contract_fingerprint=live.RESOURCE_FINGERPRINTS["v1"][1],
            published_revision=1, reset_epoch=0,
        ),
        actual=live.TransitionFacts(
            definition_revision=2, fingerprint=live.RESOURCE_FINGERPRINTS["v2"][0],
            data_contract_fingerprint=live.RESOURCE_FINGERPRINTS["v2"][1],
            published_revision=1, reset_epoch=0,
        ),
    )
    assert fence["ok"] is True
    assert fence["definition_only"] is True
    with pytest.raises(live.LiveRollbackRefused):
        live.fence_verdict(
            status=409, code="DASHBOARD_PACKAGE_DATA_INCOMPATIBLE",
            expected=fence["expected"], actual=fence["actual"],
        )


def test_the_evidence_states_production_approval_is_a_separate_milestone() -> None:
    """EI-2: the artifact closes no gate and infers no release authorization."""
    document = live.evidence_document(
        {
            "application_revision": "0" * 40,
            "images": {"v1": "sha256:" + "1" * 64, "v2": "sha256:" + "2" * 64},
            "api_origin": "http://127.0.0.1:18196",
        },
        project=live.DEFAULT_PROJECT, compose_path=Path("docker-compose.rollback.yml"),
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
        project=live.DEFAULT_PROJECT, port=18196, repository=REPOSITORY,
        init_scripts=REPOSITORY / "docker" / "init-scripts", variant="v2",
    )
    assert document["name"] == live.DEFAULT_PROJECT
    for service in live.SWITCH_SERVICES:
        assert document["services"][service]["image"] == live.variant_tag("v2")
    assert document["volumes"] == {"postgres_data": {}, "app_data": {}, "redis_data": {}}
    assert document["services"]["redis"]["volumes"] == ["redis_data:/data"]
    for service in ("app", "rq-worker"):
        mount = document["services"][service]["volumes"][0]
        assert mount.endswith(":/opt/mkobi-src:ro"), (
            "the host tree must stay off /app/src so the image resource is served"
        )


def test_the_compose_document_refuses_a_long_lived_project() -> None:
    """A rehearsal project is never the dev or the test stack."""
    for forbidden in ("mkobi", "mkobi-test", "mkobi-test-tqpilot", "mko-bazuna", "qdrant"):
        with pytest.raises(live.LiveRollbackRefused):
            live.render_compose(
                project=forbidden, port=18196, repository=REPOSITORY,
                init_scripts=REPOSITORY / "docker" / "init-scripts",
            )


def test_the_tree_digest_is_stable_for_the_same_inputs() -> None:
    """The overlay digest is content-addressed so a rebuild is reproducible."""
    digest = live.resource_tree_digest(FROZEN_V1_RESOURCE)
    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert digest == hashlib.sha256(
        b"".join(
            path.name.encode() + b"\0" + path.read_bytes() + b"\0"
            for path in sorted(FROZEN_V1_RESOURCE.iterdir()) if path.is_file()
        )
    ).hexdigest()


# --- The driver's own surface -------------------------------------------------


def test_the_driver_is_importable_without_touching_docker() -> None:
    """Importing the stage must not start, stop or inspect any container.

    The module is imported by the suite on every run, so a module-level Docker
    call would make the contract tests depend on the host daemon and on whatever
    the developer happens to have running.
    """
    for name in ("run", "teardown", "switch_to", "rehearse_live", "probe_image_resource"):
        assert callable(getattr(live, name)), name
    assert live.DEFAULT_WORKDIR.as_posix().startswith(".ai/tmp/")


def test_the_driver_reproves_absence_after_every_teardown() -> None:
    """Teardown is one command plus the network and volume absence proof.

    The rehearsal must never leave a project behind, and a failure path must run
    the same teardown as a success path -- so the proof lives in one function that
    both callers use.
    """
    source = Path(live.__file__).read_text(encoding="utf-8")
    assert "down\", \"-v\", \"--remove-orphans\"" in source
    assert "project_networks(project)" in source
    assert "teardown_after_failure" in source
    assert "keep=" not in source, (
        "a live run must not be able to skip its own teardown"
    )
