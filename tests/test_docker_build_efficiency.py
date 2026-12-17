"""Pin the Docker build efficiency and layer-reuse contract (task 483).

Research 480 measured that ``COPY src/`` before ``RUN uv sync --frozen`` made
every source change re-create the 241-347 MB dependency layer in the dev, test
and prod images, while unpinned apt/uv base layers and the frontend ``npm ci``
layer were rebuilt without a native package cache. The optimisation relies on
Dockerfile instruction ordering and native BuildKit cache mounts, not a custom
cache manager, so the contract is observable by parsing the build inputs:

- dependency installs run before source copies and use ``--no-install-project``
  with a BuildKit cache mount, then the project is installed after ``COPY src/``;
- the apt installs use BuildKit cache mounts for archives and package lists;
- ``base`` and ``prod-base`` share one internal Python/uv/user stage;
- the frontend stages keep the dependency layer before source and use an npm
  cache mount;
- every named stage, pinned external base, non-root user, healthcheck, command
  and compose-copied input stays intact.

The live before/after layer-byte and cache-reuse measurements are recorded in
the task closure at the tested revision; this module pins the structural
contract that produces them without requiring a Docker daemon.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parents[1]
_DOCKER_DIR = _REPO_ROOT / "docker"
_DOCKERFILE = _DOCKER_DIR / "Dockerfile"
_FRONTEND_DEV_DOCKERFILE = _DOCKER_DIR / "Dockerfile.frontend.dev"
_COMPOSE_OVERRIDE = _DOCKER_DIR / "docker-compose.override.yml"
_DOCKERIGNORE = _REPO_ROOT / ".dockerignore"

_DIGEST_RE = re.compile(r"@sha256:[0-9a-f]{64}$")
_UV_CACHE_MOUNT = "--mount=type=cache,target=/root/.cache/uv"
_NPM_CACHE_MOUNT = "--mount=type=cache,target=/root/.npm"
_APT_CACHE_MOUNTS = (
    "--mount=type=cache,target=/var/cache/apt,sharing=locked",
    "--mount=type=cache,target=/var/lib/apt/lists,sharing=locked",
)

_REQUIRED_STAGES = (
    "frontend-builder",
    "python-common",
    "base",
    "prod-base",
    "dev",
    "test",
    "frontend-nginx",
    "prod",
)


@dataclass(frozen=True)
class _Stage:
    """One Dockerfile stage with its parent reference and logical instructions."""

    name: str
    parent: str
    instructions: tuple[str, ...]

    def index_of(self, needle: str) -> int:
        for index, instruction in enumerate(self.instructions):
            if needle in instruction:
                return index
        raise AssertionError(f"{needle!r} not found in stage {self.name!r}")

    def indices_of(self, pattern: str) -> list[int]:
        compiled = re.compile(pattern)
        return [
            index
            for index, instruction in enumerate(self.instructions)
            if compiled.search(instruction)
        ]


def _logical_instructions(text: str) -> list[str]:
    """Return Dockerfile instructions with line continuations joined."""
    instructions: list[str] = []
    buffer = ""
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.endswith("\\"):
            buffer += stripped[:-1].rstrip() + " "
            continue
        buffer += stripped
        instructions.append(buffer.strip())
        buffer = ""
    if buffer.strip():
        instructions.append(buffer.strip())
    return instructions


def _parse_stages(text: str) -> dict[str, _Stage]:
    """Parse ``FROM ... AS <name>`` stages keyed by stage name."""
    parsed: dict[str, _Stage] = {}
    current_name: str | None = None
    current_parent = ""
    current_instructions: list[str] = []
    for instruction in _logical_instructions(text):
        if instruction.upper().startswith("FROM "):
            if current_name is not None:
                parsed[current_name] = _Stage(
                    current_name,
                    current_parent,
                    tuple(current_instructions),
                )
            tokens = instruction.split()
            current_parent = tokens[1]
            has_alias = len(tokens) >= 4 and tokens[-2].upper() == "AS"
            current_name = tokens[-1] if has_alias else None
            current_instructions = []
            continue
        if current_name is not None:
            current_instructions.append(instruction)
    if current_name is not None:
        parsed[current_name] = _Stage(
            current_name,
            current_parent,
            tuple(current_instructions),
        )
    return parsed


def _dockerfile_stages() -> dict[str, _Stage]:
    return _parse_stages(_DOCKERFILE.read_text(encoding="utf-8"))


def _external_from_refs(text: str) -> list[str]:
    """Return base references that are not stages declared in the same file."""
    stages = _parse_stages(text)
    refs: list[str] = []
    for instruction in _logical_instructions(text):
        if instruction.upper().startswith("FROM "):
            ref = instruction.split()[1]
            if ref not in stages:
                refs.append(ref)
    return refs


def _frontend_dev_instructions() -> list[str]:
    return _logical_instructions(_FRONTEND_DEV_DOCKERFILE.read_text(encoding="utf-8"))


class _ComposeLoader(yaml.SafeLoader):
    """SafeLoader that keeps Compose's explicit merge tags as plain data."""


def _construct_override(loader: yaml.SafeLoader, node: yaml.Node) -> object:
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    return loader.construct_scalar(node)


_ComposeLoader.add_constructor("!override", _construct_override)
_ComposeLoader.add_constructor("!reset", lambda loader, node: None)


def _override_frontend_environment() -> dict[str, object]:
    """Return the parsed ``services.frontend.environment`` of the dev override."""
    document = yaml.load(
        _COMPOSE_OVERRIDE.read_text(encoding="utf-8"), Loader=_ComposeLoader
    )
    return document["services"]["frontend"]["environment"]


def _frontend_dev_stage() -> _Stage:
    """Wrap the single unnamed frontend-dev stage with a synthetic name."""
    instructions = _frontend_dev_instructions()
    from_lines = [line for line in instructions if line.upper().startswith("FROM ")]
    assert len(from_lines) == 1, f"expected one unnamed FROM, got {from_lines}"
    body = [line for line in instructions if not line.upper().startswith("FROM ")]
    synthetic = "\n".join([from_lines[0] + " AS frontend-dev", *body])
    return _parse_stages(synthetic)["frontend-dev"]


class TestSharedBaseAndPinnedInputs:
    """Shared base reuse, pinned digests and stage contracts remain intact."""

    def test_required_named_stages_exist(self) -> None:
        stages = _dockerfile_stages()
        missing = [name for name in _REQUIRED_STAGES if name not in stages]
        assert missing == [], f"missing Dockerfile stages: {missing}"

    def test_every_external_base_is_digest_pinned(self) -> None:
        refs = _external_from_refs(_DOCKERFILE.read_text(encoding="utf-8"))
        assert refs, "expected external base images"
        for ref in refs:
            assert _DIGEST_RE.search(ref), f"unpinned external base: {ref}"

    def test_base_and_prod_base_share_one_internal_stage(self) -> None:
        stages = _dockerfile_stages()
        assert stages["base"].parent == "python-common"
        assert stages["prod-base"].parent == "python-common"
        assert stages["python-common"].parent.endswith(
            "python:3.12-slim-bookworm@"
            "sha256:54c85f3c47607a77f32adec749d3c81d1348bf25833671f512b26a9b6d778cb3"
        )
        assert stages["dev"].parent == "base"
        assert stages["test"].parent == "base"
        assert stages["prod"].parent == "prod-base"

    def test_uv_installer_integrity_check_is_preserved(self) -> None:
        text = _DOCKERFILE.read_text(encoding="utf-8")
        assert "UV_INSTALLER_SHA256" in text
        assert "sha256sum -c -" in text
        assert text.index("sha256sum -c -") < text.index("sh /tmp/uv-install.sh")
        instructions = _logical_instructions(text)
        assert not any(
            re.search(r"\|\s*sh\b", instruction) for instruction in instructions
        )

    def test_no_stage_copies_the_whole_context(self) -> None:
        for stage in _dockerfile_stages().values():
            for instruction in stage.instructions:
                assert not re.match(r"COPY\s+\.\s", instruction), (
                    f"whole-context COPY in stage {stage.name}: {instruction}"
                )


class TestPythonDependencyLayerOrdering:
    """Source changes must not invalidate the locked dependency layer."""

    @pytest.mark.parametrize(
        ("stage_name", "base_command"),
        [
            ("dev", "uv sync --frozen"),
            ("test", "uv sync --frozen"),
            ("prod", "uv sync --frozen --no-dev"),
        ],
    )
    def test_dependency_sync_precedes_source_and_project_sync(
        self,
        stage_name: str,
        base_command: str,
    ) -> None:
        stage = _dockerfile_stages()[stage_name]
        pyproject_copy = stage.index_of("COPY pyproject.toml uv.lock README.md")
        dependency_index, project_index = stage.indices_of(r"\buv sync\b")
        src_copy = stage.index_of("COPY src/ ./src/")

        assert pyproject_copy < dependency_index < src_copy < project_index, (
            f"{stage_name}: dependency layer must be built from the lock files "
            "before COPY src/, and the project installed after it"
        )
        dependency = stage.instructions[dependency_index]
        project = stage.instructions[project_index]
        assert f"{base_command} --no-install-project" in dependency, dependency
        assert base_command in project, project
        assert "--no-install-project" not in project, project
        if stage_name != "prod":
            assert "--no-dev" not in dependency and "--no-dev" not in project
        assert _UV_CACHE_MOUNT in dependency, (
            f"{stage_name}: dependency sync must use the native uv cache mount"
        )
        assert _UV_CACHE_MOUNT in project, (
            f"{stage_name}: project sync must use the native uv cache mount"
        )

    @pytest.mark.parametrize("stage_name", ["dev", "test", "prod"])
    def test_uv_sync_instructions_are_frozen_and_order_bounded(
        self, stage_name: str
    ) -> None:
        stage = _dockerfile_stages()[stage_name]
        sync_indices = stage.indices_of(r"\buv sync\b")
        assert len(sync_indices) == 2, (
            f"{stage_name}: expected dependency and project syncs, got {sync_indices}"
        )
        src_copy = stage.index_of("COPY src/ ./src/")
        dependency_index, project_index = sync_indices
        assert dependency_index < src_copy < project_index
        for index in sync_indices:
            instruction = stage.instructions[index]
            assert "--frozen" in instruction, (
                f"{stage_name}: uv sync must stay frozen: {instruction}"
            )
        assert "--no-install-project" in stage.instructions[dependency_index]
        assert "--no-install-project" not in stage.instructions[project_index]

    def test_test_stage_copies_tests_after_project_install(self) -> None:
        stage = _dockerfile_stages()["test"]
        src_copy = stage.index_of("COPY src/ ./src/")
        final_sync = max(stage.indices_of(r"\buv sync\b"))
        tests_copy = stage.index_of("COPY tests/ ./tests/")
        assert src_copy < final_sync < tests_copy

    def test_test_stage_retains_git_with_cache_mounts(self) -> None:
        stage = _dockerfile_stages()["test"]
        git_install = stage.index_of("apt-get install")
        instruction = stage.instructions[git_install]
        assert "git" in instruction
        for mount in _APT_CACHE_MOUNTS:
            assert mount in instruction
        assert any(
            item.startswith(
                "COPY docker/docker-compose.yml docker/docker-compose.override.yml"
            )
            for item in stage.instructions
        ), "the test image must keep the compose files for tests/test_config.py"

    def test_base_apt_installs_use_native_cache_mounts(self) -> None:
        stages = _dockerfile_stages()
        for stage_name in ("python-common", "base", "prod-base"):
            install_index = stages[stage_name].index_of("apt-get install")
            instruction = stages[stage_name].instructions[install_index]
            for mount in _APT_CACHE_MOUNTS:
                assert mount in instruction, (
                    f"{stage_name}: apt install must use native BuildKit cache mounts"
                )
            assert "rm -rf /var/lib/apt/lists" not in instruction

    def test_prod_stage_installs_no_system_packages(self) -> None:
        prod = _dockerfile_stages()["prod"]
        assert not prod.indices_of(r"apt-get\s+install")
        assert not prod.indices_of(r"\bgit\b")


class TestFrontendDependencyCaching:
    """Frontend node_modules stay out of intermediate layers and npm is cached."""

    def test_frontend_builder_dependency_order_and_cache_mount(self) -> None:
        stage = _dockerfile_stages()["frontend-builder"]
        package_copy = stage.index_of("COPY frontend/package*.json ./")
        source_copy = stage.index_of("COPY frontend/ ./")
        build = stage.index_of("npm run build")
        assert package_copy < source_copy < build
        instruction = stage.instructions[build]
        assert "npm ci && npm run build" in instruction, instruction
        assert _NPM_CACHE_MOUNT in instruction
        assert (
            "--mount=type=cache,target=/app/frontend/node_modules,sharing=locked"
            in instruction
        ), "intermediate node_modules must not become an immutable image layer"
        assert not any(
            "npm ci" in item for item in stage.instructions if item != instruction
        ), "npm ci must run in the cache-mounted build instruction only"

    def test_prod_and_edge_stage_contracts_remain(self) -> None:
        stages = _dockerfile_stages()
        prod = stages["prod"]
        assert (
            "COPY --from=frontend-builder /app/frontend/dist ./frontend/dist"
            in prod.instructions
        )
        edge = stages["frontend-nginx"]
        assert edge.parent.startswith("nginx:1.30.8-alpine@")
        assert (
            "COPY --from=frontend-builder /app/frontend/dist "
            "/usr/share/nginx/html" in edge.instructions
        )
        assert any(
            "test -f /usr/share/nginx/html/index.html" in item
            for item in edge.instructions
        )

    def test_frontend_dev_image_contract_and_cache_mount(self) -> None:
        instructions = _frontend_dev_instructions()
        from_lines = [line for line in instructions if line.upper().startswith("FROM ")]
        assert len(from_lines) == 1, f"expected one unnamed FROM, got {from_lines}"
        assert from_lines[0].startswith("FROM node:24-alpine@sha256:")
        assert " AS " not in from_lines[0].upper(), "stage name must stay absent"
        stage = _frontend_dev_stage()
        package_copy = stage.index_of("COPY frontend/package*.json ./")
        npm_ci = stage.index_of("npm ci")
        source_copy = stage.index_of("COPY frontend/ ./")
        assert package_copy < npm_ci < source_copy
        assert _NPM_CACHE_MOUNT in stage.instructions[npm_ci]
        joined = "\n".join(stage.instructions)
        assert "EXPOSE 5173" in joined
        # Polling is a development runtime policy with one bounded declaration,
        # in the dev Compose service environment, never baked into the image;
        # the unused WATCHPACK_POLLING variable is gone from both files.
        assert "CHOKIDAR_USEPOLLING" not in joined
        assert "WATCHPACK_POLLING" not in joined
        environment = _override_frontend_environment()
        assert environment.get("CHOKIDAR_USEPOLLING") == (
            "${MKOBI_FRONTEND_CHOKIDAR_USEPOLLING:-false}"
        )
        assert "WATCHPACK_POLLING" not in environment
        assert 'CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]' in joined


class TestRuntimeStageContracts:
    """Non-root users, healthcheck and commands are preserved per stage."""

    def test_dev_stage_runtime_contract(self) -> None:
        stage = _dockerfile_stages()["dev"]
        joined = "\n".join(stage.instructions)
        assert "USER app" in stage.instructions
        assert "EXPOSE 8000" in stage.instructions
        assert (
            'CMD ["uvicorn", "src.mkobi.main:app", "--host", "0.0.0.0", '
            '"--port", "8000"]'
        ) in stage.instructions
        assert "chown -R app:app /app/data" in joined
        assert "chown -R app:app /app/src" in joined
        assert "COPY alembic/ ./alembic/" in stage.instructions
        assert "COPY alembic.ini ./" in stage.instructions

    def test_test_stage_carries_compose_and_dockerignore_inputs(self) -> None:
        stage = _dockerfile_stages()["test"]
        assert any(
            item.startswith(
                "COPY docker/docker-compose.yml docker/docker-compose.override.yml"
            )
            for item in stage.instructions
        ), "the test image must keep the compose files for tests/test_config.py"
        assert "COPY .dockerignore ./" in stage.instructions, (
            "the test image must carry .dockerignore for the build-efficiency test"
        )

    def test_test_stage_runtime_contract(self) -> None:
        stage = _dockerfile_stages()["test"]
        joined = "\n".join(stage.instructions)
        assert "USER app" in stage.instructions
        assert "ENV ENV=test" in joined
        assert "DATABASE__DBNAME=bidb_test" in joined
        assert 'CMD ["pytest", "tests/", "-v"]' in stage.instructions
        assert "COPY alembic/ ./alembic/" in stage.instructions
        assert "COPY tests/ ./tests/" in stage.instructions

    def test_prod_stage_runtime_contract(self) -> None:
        stage = _dockerfile_stages()["prod"]
        joined = "\n".join(stage.instructions)
        assert "USER app" in stage.instructions
        assert "EXPOSE 8000" in stage.instructions
        assert "HEALTHCHECK" in joined
        assert "curl -f http://localhost:8000/health" in joined
        assert (
            'CMD ["uvicorn", "src.mkobi.main:app", "--host", "0.0.0.0", '
            '"--port", "8000"]'
        ) in stage.instructions
        assert "--workers" not in joined
        assert "COPY alembic/ ./alembic/" in stage.instructions
        assert "COPY alembic.ini ./" in stage.instructions


class TestDockerignoreContextHygiene:
    """Build context excludes secrets, agent/CI metadata and local artefacts."""

    def test_dockerignore_excludes_secrets_and_non_image_trees(self) -> None:
        lines = {
            line.strip()
            for line in _DOCKERIGNORE.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        for required in (
            ".ai/",
            ".agents/",
            ".github/",
            ".opencode/",
            "docker/secrets/",
            ".worktrees",
            "frontend/node_modules/",
            "frontend/coverage/",
        ):
            assert required in lines, f".dockerignore must exclude {required}"

    def test_dockerignore_keeps_lockfiles_and_compose_inputs(self) -> None:
        lines = [
            line.strip()
            for line in _DOCKERIGNORE.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        assert not any(line in {".", "*.json", "uv.lock"} for line in lines)
        assert not any(
            line in {"docker/docker-compose.yml", "docker/docker-compose.override.yml"}
            for line in lines
        )
        assert "frontend/package-lock.json" not in lines
        assert "frontend/dist/" not in lines, (
            "frontend/dist stays in the build context for production builds"
        )
