"""Tests for application configuration.

Tests:
- Loading from environment variables
- Loading from .env file
- Loading from Docker secrets (_FILE suffix)
- Loading from YAML file
- Source priority
"""

import hashlib
import importlib.util
import ipaddress
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import types
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

import mkobi.config as config_module
from mkobi.config import Settings
from mkobi.models.enums import EnvironmentEnum, FileExtensionEnum

# Repository root, resolved from this file's location (tests/test_config.py).
_REPO_ROOT = Path(__file__).resolve().parents[1]
_DOCKER_DIR = _REPO_ROOT / "docker"
_PACKAGED_APP_YAML = _REPO_ROOT / "src" / "mkobi" / "settings" / "app.yaml"

# Environment-variable prefixes and exact names that pydantic-settings maps to
# settings leaves. Clearing them lets a test compare resolved defaults without
# depending on ambient machine state.
_SETTINGS_ENV_PREFIXES = (
    "DATABASE__",
    "JWT__",
    "UPLOAD__",
    "REDIS__",
    "LOGGING__",
    "CORS_",
    "APP_",
    "EMAIL__",
    "CHARTS__",
    "MANAGED_BATCH__",
    "QUEUE__",
)
_SETTINGS_ENV_NAMES = ("ENV", "DEBUG", "HOST", "PORT")

# Every compose file whose services these tests pin. Parsed as YAML so the
# assertions read the EFFECTIVE value the stack resolves (what actually ships)
# instead of a whitespace-sensitive text slice.
_COMPOSE_FILES = {
    "base": _DOCKER_DIR / "docker-compose.yml",
    "override": _DOCKER_DIR / "docker-compose.override.yml",
    "test": _DOCKER_DIR / "docker-compose.test.yml",
}


class _ComposeLoader(yaml.SafeLoader):
    """SafeLoader that understands Compose's explicit merge tags.

    ``docker-compose.override.yml`` uses ``!override`` on the dev database's
    ``volumes`` so the PG 19 volume replaces the base list outright instead of
    relying on ambiguous sequence merging. PyYAML has no constructor for that
    Compose tag, so a plain ``yaml.safe_load`` of the override raises
    ``ConstructorError``. These constructors make the tag behave as Compose
    documents it: ``!override`` carries its own value; ``!reset`` clears it.
    """


def _construct_override(loader: yaml.SafeLoader, node: yaml.Node):
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    return loader.construct_scalar(node)


_ComposeLoader.add_constructor("!override", _construct_override)
_ComposeLoader.add_constructor("!reset", lambda loader, node: None)


def _compose_document(path: Path) -> dict:
    """Parse a Compose file with the repo's Compose-aware safe loader."""
    return yaml.load(path.read_text(encoding="utf-8"), Loader=_ComposeLoader)


def _load_compose(name: str) -> dict:
    """Return the parsed compose document for a key of ``_COMPOSE_FILES``.

    The loader treats ``${VAR}`` interpolations and YAML anchors as plain data,
    so the traversal sees the written configuration, and comment lines are
    stripped by the parser rather than by a hand-written filter. It also carries
    the Compose ``!override``/``!reset`` constructors the dev override uses.
    """
    return _compose_document(_COMPOSE_FILES[name])


def _service(name: str, service_name: str) -> dict:
    """Return the parsed ``services.<service_name>`` mapping of a compose file."""
    return _load_compose(name)["services"][service_name]


def _service_env_keys(service: dict) -> set:
    """Return the environment keys a parsed service declares.

    Compose accepts both a mapping (``KEY: value``) and a list of ``KEY=value``
    strings; both shapes are handled so a key cannot hide by shape.
    """
    environment = service.get("environment")
    if environment is None:
        return set()
    if isinstance(environment, dict):
        return set(environment.keys())
    return {entry.split("=", 1)[0] for entry in environment}


def _interpolation_default(raw: str) -> str:
    """Return the default half of a Compose ``${VAR:-default}`` value.

    The compose parser keeps interpolations as plain strings (it does not run
    Compose's own substitution), so a test that wants the value the stack
    resolves by default reads it from the ``:-`` fallback here. A bare literal
    (no interpolation) is returned unchanged, which lets the same helper read
    either shape.
    """
    match = re.fullmatch(r"\$\{[A-Za-z0-9_]+:-(?P<default>.*)\}", str(raw))
    if match is None:
        return str(raw)
    return match.group("default")


def _validation_msg(exc_info: pytest.ExceptionInfo) -> str:
    """Return the first pydantic validation message without echoing inputs.

    Reading the ``msg`` field avoids pydantic's ``input_value=`` rendering,
    which can embed the rejected secret in ``str(exc_info.value)``.
    """
    return str(exc_info.value.errors()[0]["msg"])


def _clear_ambient_settings_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove ambient settings variables so a default comparison is deterministic.

    ``Settings(_env_file=None)`` skips the ``.env`` and secret files but still
    reads the process environment. Deleting the recognised prefixes (restored
    by ``monkeypatch`` afterwards) makes the resolved values depend only on the
    code defaults and the YAML document under test.
    """
    for key in list(os.environ):
        if key.startswith(_SETTINGS_ENV_PREFIXES) or key in _SETTINGS_ENV_NAMES:
            monkeypatch.delenv(key, raising=False)


@pytest.fixture()
def guarded_positive_reserve(monkeypatch: pytest.MonkeyPatch) -> int:
    """Supply a positive upload reserve for a guarded-tier acceptance case.

    ``tests/conftest.py`` pins ``UPLOAD__DATA_VOLUME_RESERVE_BYTES=0`` so the
    suite never depends on host free space. That value is accepted only in a
    non-guarded tier, so a production or staging construction must override it
    or the guarded validator refuses it before the behaviour under test runs.
    """
    reserve = 4294967296
    monkeypatch.setenv("UPLOAD__DATA_VOLUME_RESERVE_BYTES", str(reserve))
    return reserve


def _point_yaml_at(monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
    """Route the packaged YAML source at ``path`` for the current test."""
    monkeypatch.setattr(config_module, "_packaged_settings_yaml_path", lambda: path)


def _synthetic_yaml(tmp_path: Path, text: str) -> Path:
    """Write a synthetic YAML document and return its path."""
    path = tmp_path / "synthetic-app.yaml"
    path.write_text(text, encoding="utf-8")
    return path


class TestSettingsBase:
    """Base class for settings tests."""

    @pytest.fixture(autouse=True)
    def clean_env(self, monkeypatch: pytest.MonkeyPatch):
        """Clean up environment variables after each test.

        ``MANAGED_BATCH__`` is included deliberately: the managed-batch limits
        are otherwise leaked into a later test from a developer shell or a
        capacity ``.env``, and a test that forgets to delete one of the
        seventeen names becomes machine-dependent.

        The volume budget override goes through ``monkeypatch`` rather than a
        raw ``os.environ`` write. A raw write here outlived the fixture in a
        mixed session: the fixture's setup raised the budget to the guarded-tier
        value while the harness pins it to ``0``, and the undo order left the
        raised value in the environment for every later module - which turned
        the reconciler's budgeted sweep call into a ``TypeError`` per tick
        against the older stubs. ``monkeypatch`` is undone in the same ordered
        teardown as every other key, so the harness value is what a later module
        observes.
        """
        # Save current variables
        env_backup: dict[str, str] = {
            key: os.environ[key]
            for key in os.environ
            if key.startswith((
                "DATABASE__",
                "JWT__",
                "UPLOAD__",
                "REDIS__",
                "LOGGING__",
                "CORS_",
                "APP_",
                "MANAGED_BATCH__",
                "QUEUE__",
                "ENV",
                "DEBUG",
                "HOST",
                "PORT",
            ))
        }
        # The hermetic harness disables the aggregate budget for every suite
        # (tests/conftest.py sets it to 0). This module constructs guarded-tier
        # settings that must satisfy the deployed-tier rule, so a test that does
        # not explicitly pin the budget gets the 50 GiB default; a case that
        # exercises the disabled/zero path sets it explicitly.
        monkeypatch.setenv(
            "UPLOAD__DATA_VOLUME_BUDGET_BYTES",
            str(53_687_091_200),
        )
        yield
        # Clean up test variables
        for key in list(os.environ.keys()):
            if key.startswith((
                "DATABASE__",
                "JWT__",
                "UPLOAD__",
                "REDIS__",
                "LOGGING__",
                "CORS_",
                "APP_",
                "MANAGED_BATCH__",
                "QUEUE__",
                "ENV",
                "DEBUG",
                "HOST",
                "PORT",
            )):
                if key in env_backup:
                    os.environ[key] = env_backup[key]
                else:
                    os.environ.pop(key, None)


class TestSettingsFromEnv(TestSettingsBase):
    """Tests for loading from environment variables."""

    def test_load_database_host_from_env(self, monkeypatch):
        """Test loading DATABASE__HOST from environment variable."""
        monkeypatch.setenv("DATABASE__HOST", "env-host")
        settings = Settings()
        assert settings.database.host == "env-host"

    def test_load_jwt_secret_from_env(self, monkeypatch):
        """Test loading JWT__SECRET_KEY from environment variable."""
        monkeypatch.setenv("JWT__SECRET_KEY", "test-secret-from-env-32-characters-long")
        settings = Settings()
        assert settings.jwt.secret_key == "test-secret-from-env-32-characters-long"

    def test_load_upload_max_file_size_mb_from_env(self, monkeypatch):
        """Test loading UPLOAD__MAX_FILE_SIZE_MB from environment variable."""
        monkeypatch.setenv("UPLOAD__MAX_FILE_SIZE_MB", "200")
        settings = Settings()
        assert settings.upload.max_file_size_mb == 200

    def test_load_environment_enum_from_env(
        self, monkeypatch, guarded_positive_reserve
    ):
        """Test loading ENV from environment variable."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("ADMIN_USERNAME", "testadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "testpassword123")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        settings = Settings()
        assert settings.environment == EnvironmentEnum.PRODUCTION

    def test_legacy_charts_key_still_parses(self, monkeypatch):
        """CFG-205: the reserved charts group still accepts a legacy CHARTS__* key.

        The group is marked reserved/unused in the catalog, but removal is
        deferred: an existing deployment that supplies one of these keys must
        keep parsing rather than fail at Settings construction.
        """
        _clear_ambient_settings_env(monkeypatch)
        monkeypatch.setenv("CHARTS__LAYOUT__TEMPLATE", "plotly_dark")

        settings = Settings(_env_file=None)

        assert settings.charts.layout.template == "plotly_dark"


class TestSettingsFromYaml(TestSettingsBase):
    """Tests for the packaged YAML source and its synthetic seam."""

    def test_email_blocked_domains_default_is_owned_by_code(self, monkeypatch):
        """The packaged YAML supplies no email override; the code owns the default.

        The previous version asserted membership in values that are also the
        code defaults, so it passed whether or not the YAML carried them. This
        version proves the packaged document declares no ``email`` key and the
        resolved list equals ``EmailSettings``' own default.
        """
        _clear_ambient_settings_env(monkeypatch)
        parsed = yaml.safe_load(_PACKAGED_APP_YAML.read_text(encoding="utf-8")) or {}
        assert "email" not in parsed
        settings = Settings(_env_file=None)
        assert (
            settings.email.blocked_domains
            == config_module.EmailSettings().blocked_domains
        )

    def test_packaged_yaml_adds_no_effective_override(self, monkeypatch, tmp_path):
        """The packaged document resolves identically to an empty YAML document.

        With ambient overrides removed, the only difference between the two
        constructions is the YAML document: the real packaged file versus an
        explicitly comment-only one. Equality proves every removed entry was a
        duplicate of its owning code default and that removal changed no
        effective default for the shipped preset.
        """
        _clear_ambient_settings_env(monkeypatch)
        packaged = Settings(_env_file=None)
        empty = _synthetic_yaml(tmp_path, "# intentional overrides only\n")
        _point_yaml_at(monkeypatch, empty)
        no_overrides = Settings(_env_file=None)
        assert packaged.model_dump() == no_overrides.model_dump()

    def test_explicit_synthetic_yaml_beats_the_code_default(
        self, monkeypatch, tmp_path
    ):
        """A synthetic YAML value outranks the owning code default."""
        _clear_ambient_settings_env(monkeypatch)
        yaml_path = _synthetic_yaml(tmp_path, "app:\n  name: synthetic-yaml-name\n")
        _point_yaml_at(monkeypatch, yaml_path)
        settings = Settings(_env_file=None)
        assert settings.app.name == "synthetic-yaml-name"
        assert settings.app.name != config_module.AppSettings().name

    def test_environment_overrides_yaml(self, monkeypatch, tmp_path):
        """``APP__NAME`` outranks the same value supplied by the YAML source."""
        _clear_ambient_settings_env(monkeypatch)
        yaml_path = _synthetic_yaml(tmp_path, "app:\n  name: synthetic-yaml-name\n")
        _point_yaml_at(monkeypatch, yaml_path)
        monkeypatch.setenv("APP__NAME", "environment-name")
        settings = Settings(_env_file=None)
        assert settings.app.name == "environment-name"

    def test_conflicting_synthetic_yaml_projection_is_distinguishable(
        self, monkeypatch, tmp_path
    ):
        """The negative control: a conflicting projection cannot be a no-op.

        If monkeypatching the YAML path silently did nothing, the packaged and
        synthetic resolutions would agree. The conflicting value must instead
        appear in the synthetic projection and differ from the packaged one.
        The value stays inside the derived upload bound (1..1024 MiB, task 226),
        so this test proves precedence rather than re-testing the bound.
        """
        _clear_ambient_settings_env(monkeypatch)
        packaged = Settings(_env_file=None)
        conflicting = _synthetic_yaml(tmp_path, "upload:\n  max_file_size_mb: 321\n")
        _point_yaml_at(monkeypatch, conflicting)
        projected = Settings(_env_file=None)
        assert projected.upload.max_file_size_mb == 321
        assert projected.upload.max_file_size_mb != packaged.upload.max_file_size_mb
        assert (
            packaged.upload.max_file_size_mb
            == config_module.UploadSettings().max_file_size_mb
        )

    def test_database_user_defaults_to_least_privileged_role(self, monkeypatch):
        """database.user falls back to the least-privileged role when unset (CFG-103)."""
        monkeypatch.delenv("DATABASE__USER", raising=False)
        settings = Settings()
        assert settings.database.user == "mkobi_app"


class TestSettingsDockerSecrets(TestSettingsBase):
    """Tests for Docker secrets support."""

    @staticmethod
    def _collect_config_warnings() -> tuple[list[str], Callable[[], None]]:
        """Attach a collector to ``mkobi.config`` for a session-safe capture.

        Once any earlier module has imported ``mkobi.app``, its ``dictConfig``
        installs ``propagate=False`` on the ``mkobi`` parents, so ``caplog``
        (a root handler) no longer sees these records in a full-suite run.
        Collecting on the emitting logger keeps the assertions exact.
        """
        config_logger = logging.getLogger("mkobi.config")
        captured: list[str] = []

        class _Collector(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                captured.append(record.getMessage())

        collector = _Collector(level=logging.WARNING)
        original_level = config_logger.level
        was_disabled = config_logger.disabled
        config_logger.addHandler(collector)
        config_logger.setLevel(logging.WARNING)
        config_logger.disabled = False

        def restore() -> None:
            config_logger.removeHandler(collector)
            config_logger.setLevel(original_level)
            config_logger.disabled = was_disabled

        return captured, restore

    def test_derived_secret_field_env_names(self):
        """The *_FILE allow-list is exactly the five secret-bearing fields.

        This is the guard against two silent defects: the absent
        DatabaseSettings.redis_password (which would KeyError at construction)
        and a Redis test that asserts "not None" on a dropped field.
        """
        from mkobi.config import _secret_field_env_names

        assert _secret_field_env_names(Settings) == frozenset({
            "database__password",
            "database__admin_user",
            "database__admin_password",
            "jwt__secret_key",
            "redis__password",
        })

    def test_docker_secret_file_loading(self, tmp_path, monkeypatch):
        """Test loading secrets from files (_FILE suffix)."""
        # Create temporary file with secret
        secret_file = tmp_path / "db_password"
        secret_file.write_text("secret-from-file")

        # Set environment variable with _FILE suffix
        monkeypatch.setenv("DATABASE__PASSWORD_FILE", str(secret_file))
        # Remove regular environment variable so secret_file takes priority
        monkeypatch.delenv("DATABASE__PASSWORD", raising=False)

        settings = Settings()
        assert settings.database.password == "secret-from-file"

    def test_docker_secret_admin_credentials_file_loading(self, tmp_path, monkeypatch):
        """DATABASE__ADMIN_USER_FILE and DATABASE__ADMIN_PASSWORD_FILE still load."""
        admin_user_file = tmp_path / "admin_user"
        admin_user_file.write_text("db-admin")
        admin_password_file = tmp_path / "admin_password"
        admin_password_file.write_text("db-admin-password")

        monkeypatch.setenv("DATABASE__ADMIN_USER_FILE", str(admin_user_file))
        monkeypatch.setenv("DATABASE__ADMIN_PASSWORD_FILE", str(admin_password_file))
        monkeypatch.delenv("DATABASE__ADMIN_USER", raising=False)
        monkeypatch.delenv("DATABASE__ADMIN_PASSWORD", raising=False)

        settings = Settings()
        assert settings.database.admin_user == "db-admin"
        assert settings.database.admin_password == "db-admin-password"

    def test_docker_secret_redis_password_file_loading(self, tmp_path, monkeypatch):
        """REDIS__PASSWORD_FILE loads the real file contents into redis.password.

        The base is a nested field, so the working env name is REDIS__PASSWORD,
        not REDIS_PASSWORD. Asserting equality (not merely "not None") is what
        proves the value was actually injected.
        """
        secret_file = tmp_path / "redis_password"
        secret_file.write_text("redis-secret-from-file")
        monkeypatch.setenv("REDIS__PASSWORD_FILE", str(secret_file))
        monkeypatch.delenv("REDIS__PASSWORD", raising=False)

        settings = Settings()
        assert settings.redis.password == "redis-secret-from-file"

    def test_docker_secret_non_secret_base_cannot_inject_into_list_field(
        self, tmp_path, monkeypatch
    ):
        """A non-secret *_FILE base must not abort startup on an unrelated field.

        This is the discriminating regression test for the *_FILE allow-list.
        Pre-fix, UPLOAD__ALLOWED_EXTENSIONS_FILE injected the file's string
        contents into the list-valued ``upload.allowed_extensions`` field and
        raised ValidationError, aborting startup on a configuration point that
        has nothing to do with secrets. Post-fix the variable is skipped and
        Settings() constructs with the field at its normal value.
        """
        payload_file = tmp_path / "extensions"
        payload_file.write_text("csv")

        monkeypatch.setenv("UPLOAD__ALLOWED_EXTENSIONS_FILE", str(payload_file))
        monkeypatch.delenv("UPLOAD__ALLOWED_EXTENSIONS", raising=False)

        settings = Settings()
        assert settings.upload.allowed_extensions == [
            FileExtensionEnum.CSV_GZ,
            FileExtensionEnum.CSV,
        ]

    def test_docker_source_skips_non_secret_base(self, tmp_path, monkeypatch):
        """The source returns {} for a *_FILE whose base is not a secret field."""
        from mkobi.config import SecretsFileSource

        payload_file = tmp_path / "extensions"
        payload_file.write_text("csv")
        monkeypatch.setenv("UPLOAD__ALLOWED_EXTENSIONS_FILE", str(payload_file))
        monkeypatch.setenv("LOGGING__LOG_FILE", str(tmp_path / "logs.txt"))
        # The stack may export REDIS__PASSWORD_FILE for its own consumers; this
        # test asserts the source ignores every non-secret base, so it must be
        # absent rather than contributing redis.password.
        monkeypatch.delenv("REDIS__PASSWORD_FILE", raising=False)

        assert SecretsFileSource(Settings)() == {}

    def test_docker_secret_lowercase_variable_name_still_loads(
        self, tmp_path, monkeypatch
    ):
        """A lower/mixed-case *_FILE name loads, per case_sensitive=False."""
        secret_file = tmp_path / "jwt_secret"
        secret_file.write_text("secret-from-file-32-characters-long")
        monkeypatch.setenv("jwt__secret_key_FILE", str(secret_file))
        monkeypatch.delenv("JWT__SECRET_KEY", raising=False)

        settings = Settings()
        assert settings.jwt.secret_key == "secret-from-file-32-characters-long"

    def test_docker_secret_overrides_yaml(self, tmp_path, monkeypatch):
        """Test that Docker secrets override YAML."""
        # Create temporary file with secret
        secret_file = tmp_path / "jwt_secret"
        secret_file.write_text("secret-from-file-32-characters-long")

        # Set environment variable with _FILE suffix
        monkeypatch.setenv("JWT__SECRET_KEY_FILE", str(secret_file))
        # Remove regular environment variable so secret_file takes priority
        monkeypatch.delenv("JWT__SECRET_KEY", raising=False)

        settings = Settings()
        assert settings.jwt.secret_key == "secret-from-file-32-characters-long"

    def test_configured_secret_file_missing_is_reported(self, tmp_path, monkeypatch):
        """A configured *_FILE naming a missing file warns by variable and condition.

        CFG-204: the source used to skip a non-existent path silently, so an
        operation that repointed a secret to an unmounted file kept the stale
        lower-priority value with no signal. The warning must name the configured
        variable and the "missing" condition, and carry neither the raw path nor
        any secret value.
        """
        missing_file = tmp_path / "not-mounted" / "db_password"
        monkeypatch.setenv("DATABASE__PASSWORD_FILE", str(missing_file))
        monkeypatch.delenv("DATABASE__PASSWORD", raising=False)
        # The test stack exports REDIS__PASSWORD_FILE for its own consumers. This
        # case is about the DATABASE__PASSWORD_FILE diagnosis alone, so an
        # ambient Redis secret must not contribute a second source and turn the
        # empty-result assertion red for the wrong reason.
        monkeypatch.delenv("REDIS__PASSWORD_FILE", raising=False)

        from mkobi.config import SecretsFileSource

        messages, restore = self._collect_config_warnings()
        try:
            assert SecretsFileSource(Settings)() == {}
        finally:
            restore()
        assert any(
            "DATABASE__PASSWORD_FILE" in message and "missing" in message.lower()
            for message in messages
        ), messages
        joined = "\n".join(messages)
        assert str(missing_file) not in joined
        assert "not-mounted" not in joined

    def test_env_value_wins_over_missing_secret_file(self, tmp_path, monkeypatch):
        """CFG-204: a missing *_FILE must not shadow a higher-priority env value.

        Environment variables outrank the secret-file source. A configured but
        missing ``DATABASE__PASSWORD_FILE`` must therefore leave the
        env-supplied password intact rather than blanking it, while still
        warning that the configured file was not loaded. The warning names the
        variable and the condition only: neither the raw path nor the secret
        may leak.
        """
        env_password = "env-priority-password"
        missing_file = tmp_path / "not-mounted" / "db_password"
        monkeypatch.setenv("DATABASE__PASSWORD", env_password)
        monkeypatch.setenv("DATABASE__PASSWORD_FILE", str(missing_file))

        messages, restore = self._collect_config_warnings()
        try:
            settings = Settings()
        finally:
            restore()
        assert settings.database.password == env_password

        assert any(
            "DATABASE__PASSWORD_FILE" in message and "missing" in message.lower()
            for message in messages
        ), messages
        joined = "\n".join(messages)
        assert str(missing_file) not in joined
        assert "not-mounted" not in joined
        assert env_password not in joined

    def test_configured_secret_file_directory_is_unreadable(
        self, tmp_path, monkeypatch
    ):
        """A configured *_FILE that is a directory is treated as unreadable.

        CFG-204: ``Path.read_text`` on a directory would raise, but the pre-fix
        existence check accepted the path. A directory is a configured-but-
        unreadable secret source, so it must warn as unreadable rather than be
        silently ignored.
        """
        directory = tmp_path / "db_password_dir"
        directory.mkdir()
        monkeypatch.setenv("DATABASE__PASSWORD_FILE", str(directory))
        monkeypatch.delenv("DATABASE__PASSWORD", raising=False)
        # The test stack exports REDIS__PASSWORD_FILE for its own consumers. This
        # case is about the DATABASE__PASSWORD_FILE diagnosis alone, so an
        # ambient Redis secret must not contribute a second source and turn the
        # empty-result assertion red for the wrong reason.
        monkeypatch.delenv("REDIS__PASSWORD_FILE", raising=False)

        from mkobi.config import SecretsFileSource

        messages, restore = self._collect_config_warnings()
        try:
            assert SecretsFileSource(Settings)() == {}
        finally:
            restore()
        assert any(
            "DATABASE__PASSWORD_FILE" in message and "unreadable" in message.lower()
            for message in messages
        ), messages
        assert str(directory) not in "\n".join(messages)

    def test_configured_secret_file_read_error_is_unreadable(
        self, tmp_path, monkeypatch
    ):
        """A read failure warns by variable and condition, never contents or path.

        CFG-204: the old warning interpolated the raw path and the OSError text.
        The replacement names the configured variable and the "unreadable"
        condition only, so a secret read failure cannot disclose either.
        """
        secret_file = tmp_path / "db_password"
        secret_file.write_text("super-secret-value")
        monkeypatch.setenv("DATABASE__PASSWORD_FILE", str(secret_file))
        monkeypatch.delenv("DATABASE__PASSWORD", raising=False)

        def _deny_read(self, *args, **kwargs):
            raise PermissionError("permission denied")

        monkeypatch.setattr(Path, "read_text", _deny_read)

        from mkobi.config import SecretsFileSource

        messages, restore = self._collect_config_warnings()
        try:
            assert SecretsFileSource(Settings)() == {}
        finally:
            restore()
        assert any(
            "DATABASE__PASSWORD_FILE" in message and "unreadable" in message.lower()
            for message in messages
        ), messages
        joined = "\n".join(messages)
        assert str(secret_file) not in joined
        assert "super-secret-value" not in joined


class TestSettingsPriority(TestSettingsBase):
    """Tests for settings source priority."""

    def test_env_overrides_yaml(self, monkeypatch):
        """Test that environment variables override YAML."""
        monkeypatch.setenv("DATABASE__HOST", "env-host")
        settings = Settings()
        # YAML has localhost, but env should override
        assert settings.database.host == "env-host"

    def test_env_overrides_dotenv(self, monkeypatch):
        """Test that environment variables override .env file."""
        # Create temporary .env file
        monkeypatch.setenv("DATABASE__HOST", "env-host")
        settings = Settings()
        assert settings.database.host == "env-host"

    def test_priority_order(self, tmp_path, monkeypatch):
        """Test correct priority order.

        Priority: env vars > Docker secrets > .env > YAML > defaults
        """
        # Create file with secret
        secret_file = tmp_path / "secret"
        secret_file.write_text("secret-value-32-characters-for-testing")

        # Set variables - remove JWT__SECRET_KEY env var so Docker secret takes effect
        monkeypatch.setenv("JWT__SECRET_KEY_FILE", str(secret_file))
        monkeypatch.delenv("JWT__SECRET_KEY", raising=False)

        settings = Settings()
        # Docker secret should be loaded
        assert settings.jwt.secret_key == "secret-value-32-characters-for-testing"


class TestSettingsProperties(TestSettingsBase):
    """Tests for Settings properties and methods."""

    def test_database_url_property(self):
        """Test DATABASE_URL property."""
        settings = Settings()
        url = settings.DATABASE_URL
        # In development without password, DATABASE_URL returns None
        # (password is required in production)
        if url is not None:
            assert "postgresql" in url or "postgresql+asyncpg" in url

    def test_allowed_file_types_property(self):
        """Test allowed_file_types property."""
        settings = Settings()
        extensions = settings.allowed_file_types
        assert "csv" in extensions
        assert "csv.gz" in extensions

    def test_max_file_size_property(self):
        """Test max_file_size property (in bytes)."""
        settings = Settings()
        # 100 MB = 100 * 1024 * 1024 bytes
        assert settings.max_file_size == 100 * 1024 * 1024

    def test_log_level_property(self, monkeypatch):
        """Test log_level property."""
        monkeypatch.setenv("LOGGING__LEVEL", "INFO")
        settings = Settings()
        assert settings.log_level == "INFO"

    def test_dead_compatibility_properties_are_removed(self):
        """CFG-107: the five unread Settings properties must not be reintroduced.

        They were deleted as dead aliases (zero readers in ``src/``); the
        ``Key Properties`` doc row for ``jwt_secret_key`` was removed in the same
        change. The assertion catches both a re-added property and a re-added
        field of the same name.
        """
        from mkobi.config import Settings

        for name in (
            "jwt_secret_key",
            "jwt_algorithm",
            "frontend_dist_dir",
            "admin_user",
            "admin_pass",
        ):
            assert not hasattr(Settings, name), (
                f"Settings.{name} was removed (CFG-107) as it had zero readers; "
                f"do not reintroduce it."
            )

    def test_constructor_kwargs_are_lowest_priority(self, monkeypatch, tmp_path):
        """CFG-102: init_settings is last, so a constructor kwarg is discarded.

        The ``settings_customise_sources`` tuple ends with ``init_settings``, so
        a value supplied as a constructor keyword argument is overridden by any
        higher source, here a synthetic YAML document. The YAML path is the
        synthetic seam (``_packaged_settings_yaml_path``) rather than the
        packaged file, so the assertion proves precedence instead of relying on
        a value the packaged document happens to carry.
        """
        _clear_ambient_settings_env(monkeypatch)
        yaml_path = _synthetic_yaml(tmp_path, "debug: true\n")
        _point_yaml_at(monkeypatch, yaml_path)
        settings = Settings(_env_file=None, debug=False)
        # The YAML source outranks the constructor kwarg; init is last.
        assert settings.debug is True


class TestAppSettings(TestSettingsBase):
    """Tests for AppSettings."""

    def test_app_settings_defaults(self):
        """Test default values for AppSettings.

        ``app.version`` no longer has a hand-written default: it is the
        installed distribution's declared version (see
        ``distribution_version()``), so the assertion compares against that
        resolver rather than a literal. Comparing against a literal would
        re-create the very staleness this default removes — the distribution
        bumps independently of the test.
        """
        from mkobi.config import distribution_version

        settings = Settings()
        assert settings.app.name == "mkobi"
        assert settings.app.version == distribution_version()

    def test_app_version_default_has_one_source(self):
        """The advertised version equals the installed distribution's version.

        This is the EXT-010 guarantee: the value is derived, not written down,
        so there is exactly one place to read it. The assertion reads the
        distribution's metadata independently — through ``importlib.metadata``
        directly, not through the production ``distribution_version`` helper —
        so it fails if the default reverts to a hard-written string that no
        longer matches the installed package.
        """
        import importlib.metadata

        resolved = Settings(_env_file=None).app.version
        assert resolved == importlib.metadata.version("mkobi")

    def test_app_version_env_override_wins_over_distribution(self, monkeypatch):
        """``APP__VERSION`` still overrides the distribution-derived default.

        Belt-and-braces alongside the unmodified end-to-end
        ``TestCreateAppMetadata``: this pins the override at the settings layer.
        """
        monkeypatch.setenv("APP__VERSION", "9.9.9")
        settings = Settings(_env_file=None)
        assert settings.app.version == "9.9.9"

    def test_packaged_yaml_declares_no_app_version_literal(self):
        """The packaged YAML document cannot pin ``app.version``.

        Parsed rather than string-split: the document is intentionally
        comment-only, so ``yaml.safe_load`` yields ``None`` and the old
        ``split("app:")`` would raise ``IndexError``. The resolved-version
        behaviour is asserted separately in this class; this method only
        guarantees no competing literal is (re)introduced into the document.
        """
        parsed = yaml.safe_load(_PACKAGED_APP_YAML.read_text(encoding="utf-8")) or {}
        app_block = parsed.get("app") or {}
        assert "version" not in app_block
        assert "version" not in parsed


class TestDatabaseSettings(TestSettingsBase):
    """Tests for DatabaseSettings."""

    def test_lock_timeout_defaults_to_three_minutes(self, monkeypatch):
        """The aggregate-rebuild lock bound defaults to 180 000 ms.

        The default must stay below ``STALE_PROCESSING_TIMEOUT_MINUTES``; that
        relationship is asserted here rather than stated in a comment.
        """
        monkeypatch.delenv("DATABASE__LOCK_TIMEOUT_MS", raising=False)
        settings = Settings(_env_file=None)
        assert settings.database.lock_timeout_ms == 180_000
        assert settings.database.lock_timeout_ms < 30 * 60 * 1000

    def test_lock_timeout_from_env(self, monkeypatch):
        """``DATABASE__LOCK_TIMEOUT_MS`` overrides the default."""
        monkeypatch.setenv("DATABASE__LOCK_TIMEOUT_MS", "4000")
        settings = Settings(_env_file=None)
        assert settings.database.lock_timeout_ms == 4000


class TestUploadSettings(TestSettingsBase):
    """Tests for UploadSettings."""

    def test_upload_settings_defaults(self):
        """Test default values for UploadSettings."""
        settings = Settings()
        assert settings.upload.max_file_size_mb == 100
        assert FileExtensionEnum.CSV in settings.upload.allowed_extensions

    def test_upload_temp_dir_is_absolute_without_env(self, monkeypatch):
        """The resolved upload temp dir is absolute when no env value is supplied.

        Guards the VAL-002 remedy: app.yaml no longer pins a relative
        ``data/tmp_uploads``, so UploadSettings falls back to its own
        platformdirs default, which is absolute on every platform.

        The assertion goes through the real ``Settings`` source chain so that it
        observes app.yaml; constructing ``UploadSettings`` directly would bypass
        the YAML source and could never fail if a relative key were restored.
        ``_env_file=None`` neutralises any untracked local ``.env``, whose dotenv
        source outranks the YAML source and cannot be suppressed by
        ``monkeypatch.delenv``.

        ``UPLOAD__TEMP_DIR`` is deleted for this test because the harness itself
        sets it (TC-5) to a per-run staging path. Left in place, the env source
        would supply the value and the platformdirs fallback would never be
        computed -- the test would pass even if the fallback regressed to a
        relative path. Deleting it makes the fallback genuinely exercised;
        ``monkeypatch`` restores the harness value on teardown, and the class's
        ``clean_env`` fixture still restores any other ``UPLOAD__`` variable.
        """
        from pathlib import Path

        monkeypatch.delenv("UPLOAD__TEMP_DIR", raising=False)

        resolved = Settings(_env_file=None).upload.temp_dir

        # The value came from the platformdirs fallback, not from the harness's
        # per-run staging root -- that is what makes this a fallback guard.
        from tests.conftest import TEST_RUN_ROOT

        assert not resolved.startswith(str(TEST_RUN_ROOT))
        assert Path(resolved).is_absolute()
        assert not resolved.endswith("data/tmp_uploads")

    def test_multipart_spool_is_optional(self, monkeypatch):
        """An unset spool stays valid: only the API parses multipart bodies.

        The migrator, the worker and the test harness construct ``Settings``
        without declaring one, so a required field would break them.
        """
        monkeypatch.delenv("UPLOAD__SPOOL_DIR", raising=False)
        monkeypatch.delenv("UPLOAD__SPOOL_CAPACITY_BYTES", raising=False)
        monkeypatch.delenv("UPLOAD__SPOOL_PARSER_SLOTS", raising=False)

        upload = Settings(_env_file=None).upload

        assert upload.spool_dir is None
        assert upload.spool_parser_slots == 2
        assert upload.spool_capacity_bytes == 256 * 1024 * 1024

    def test_declared_spool_covering_the_parser_envelope_is_accepted(self, monkeypatch):
        """The minimum accepted capacity is slots x (file ceiling + overhead)."""
        # Isolate from a host TMPDIR: this case pins the capacity rule only.
        monkeypatch.delenv("TMPDIR", raising=False)
        monkeypatch.setenv("UPLOAD__SPOOL_DIR", "/run/mkobi-upload-spool")
        monkeypatch.setenv("UPLOAD__SPOOL_CAPACITY_BYTES", str(211812352))

        upload = Settings(_env_file=None).upload

        assert upload.spool_dir == "/run/mkobi-upload-spool"
        assert upload.spool_capacity_bytes == 211812352

    def test_spool_smaller_than_the_parser_envelope_is_refused(self, monkeypatch):
        """A spool that cannot hold every slot at the ceiling fails at startup.

        The default 100 MiB per-file ceiling with two slots needs 202 MiB; a
        100 MiB spool would turn a legal upload into ``ENOSPC`` mid-request, so
        the refusal names the setting and the required byte count.
        """
        from pydantic import ValidationError

        monkeypatch.delenv("TMPDIR", raising=False)
        monkeypatch.setenv("UPLOAD__SPOOL_DIR", "/run/mkobi-upload-spool")
        monkeypatch.setenv("UPLOAD__SPOOL_CAPACITY_BYTES", str(100 * 1024 * 1024))

        with pytest.raises(ValidationError) as raised:
            Settings(_env_file=None)
        message = _validation_msg(raised)

        assert "UPLOAD__SPOOL_CAPACITY_BYTES" in message
        assert "211812352" in message

    def test_raising_the_file_ceiling_requires_a_larger_spool(self, monkeypatch):
        """The 256 MiB mount no longer covers a 200 MiB per-file ceiling."""
        from pydantic import ValidationError

        monkeypatch.delenv("TMPDIR", raising=False)
        monkeypatch.setenv("UPLOAD__SPOOL_DIR", "/run/mkobi-upload-spool")
        monkeypatch.setenv("UPLOAD__MAX_FILE_SIZE_MB", "200")

        with pytest.raises(ValidationError):
            Settings(_env_file=None)


class TestUploadReserveIsPositiveInGuardedTiers(TestSettingsBase):
    """Plan 06: a deployed tier must supply a positive upload reserve.

    ``UploadSettings`` keeps ``ge=0`` so the hermetic ``ENV=test`` harness can
    switch the reserve off; the tier rule lives on ``Settings`` and refuses a
    zero reserve in production and staging only.
    """

    _GUARDED_ENVIRONMENT = {
        "DEBUG": "false",
        "DATABASE__PASSWORD": "StrongDbP@ssw0rd123!",
        "DATABASE__ADMIN_PASSWORD": "StrongAdminP@ss123!",
        "JWT__SECRET_KEY": "strong-jwt-secret-key-32-characters-long!",
        "ADMIN_USERNAME": "prodadmin@example.com",
        "ADMIN_PASSWORD": "StrongP@ss1",
        "CORS_ORIGINS": '["https://service.example.com"]',
    }

    def _guard(self, monkeypatch: pytest.MonkeyPatch, tier: str) -> None:
        """Pin a guarded tier with credentials strong enough for every validator."""
        monkeypatch.setenv("ENV", tier)
        for name, value in self._GUARDED_ENVIRONMENT.items():
            monkeypatch.setenv(name, value)

    @pytest.mark.parametrize("tier", ["production", "staging"])
    def test_zero_reserve_refused_with_the_named_rule(self, monkeypatch, tier):
        """A guarded tier refuses zero and names the variable, rule and escape."""
        from pydantic import ValidationError

        self._guard(monkeypatch, tier)
        monkeypatch.setenv("UPLOAD__DATA_VOLUME_RESERVE_BYTES", "0")

        with pytest.raises(ValidationError) as raised:
            Settings(_env_file=None)

        message = _validation_msg(raised)
        assert "UPLOAD__DATA_VOLUME_RESERVE_BYTES" in message
        assert "greater than 0" in message
        assert "plan 06" in message
        assert "positive lower reserve" in message
        assert tier in message
        assert "ENV=test" in message
        assert "non-guarded tier" in message

    def test_test_tier_still_accepts_a_zero_reserve(self, monkeypatch):
        """The hermetic harness escape is a non-guarded tier, so zero constructs."""
        monkeypatch.setenv("ENV", "test")
        monkeypatch.setenv("UPLOAD__DATA_VOLUME_RESERVE_BYTES", "0")

        settings = Settings(_env_file=None)

        assert settings.upload.data_volume_reserve_bytes == 0
        assert settings.requires_production_guards is False

    @pytest.mark.parametrize("tier", ["production", "staging", "development", "test"])
    def test_a_positive_reserve_is_accepted_in_every_tier(self, monkeypatch, tier):
        """The rule refuses only zero; a positive reserve passes in every tier."""
        if tier in {"production", "staging"}:
            self._guard(monkeypatch, tier)
        else:
            monkeypatch.setenv("ENV", tier)
        monkeypatch.setenv("UPLOAD__DATA_VOLUME_RESERVE_BYTES", "536870912")

        settings = Settings(_env_file=None)

        assert settings.upload.data_volume_reserve_bytes == 536870912


class TestSpoolDirMatchesTmpdir(TestSettingsBase):
    """The declared spool must be the directory Starlette actually writes to.

    ``spool_dir`` is the mount the startup capacity check grades; ``TMPDIR`` is
    where Starlette spills an oversized multipart part. When a deployment sets
    both, they must name the same directory, so a declared capacity cannot
    validate one mount while requests spool onto another.
    """

    def test_matching_paths_are_accepted(self, monkeypatch):
        """The production shape (TMPDIR == spool_dir) is accepted."""
        monkeypatch.setenv("UPLOAD__SPOOL_DIR", "/run/mkobi-upload-spool")
        monkeypatch.setenv("TMPDIR", "/run/mkobi-upload-spool")

        upload = Settings(_env_file=None).upload

        assert upload.spool_dir == "/run/mkobi-upload-spool"

    def test_trailing_slash_spelling_is_normalized(self, monkeypatch):
        """A trailing slash names the same directory and must not be refused."""
        monkeypatch.setenv("UPLOAD__SPOOL_DIR", "/run/mkobi-upload-spool/")
        monkeypatch.setenv("TMPDIR", "/run/mkobi-upload-spool")

        upload = Settings(_env_file=None).upload

        assert upload.spool_dir == "/run/mkobi-upload-spool/"

    def test_differing_paths_fail_when_both_are_set(self, monkeypatch):
        """A declared spool that is not TMPDIR is refused at startup."""
        from pydantic import ValidationError

        monkeypatch.setenv("UPLOAD__SPOOL_DIR", "/run/mkobi-upload-spool")
        monkeypatch.setenv("TMPDIR", "/app/data/tmp_uploads")

        with pytest.raises(ValidationError) as raised:
            Settings(_env_file=None)
        assert "UPLOAD__SPOOL_DIR" in _validation_msg(raised)

    def test_unset_spool_skips_the_check(self, monkeypatch):
        """No spool declared means nothing to compare; a host TMPDIR is ignored."""
        monkeypatch.delenv("UPLOAD__SPOOL_DIR", raising=False)
        monkeypatch.setenv("TMPDIR", "/app/data/tmp_uploads")

        assert Settings(_env_file=None).upload.spool_dir is None

    def test_unset_tmpdir_skips_the_check(self, monkeypatch):
        """Without a process TMPDIR there is no spill target to compare."""
        monkeypatch.setenv("UPLOAD__SPOOL_DIR", "/run/mkobi-upload-spool")
        monkeypatch.delenv("TMPDIR", raising=False)

        assert Settings(_env_file=None).upload.spool_dir == "/run/mkobi-upload-spool"

    def test_legacy_delivery_cohort_defaults_to_disabled(self, monkeypatch):
        """An unset cohort is the shipped default and disables settlement.

        ``None`` is the inert value: the sweep evaluates it before it opens any
        broker client, so a deployment that has not cut over pays nothing.
        """
        monkeypatch.delenv("UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT", raising=False)

        assert Settings(_env_file=None).upload.legacy_delivery_cohort_started_at is None

    def test_legacy_delivery_cohort_is_parsed_from_its_env_key(self, monkeypatch):
        """The setting round-trips the documented env key as an aware instant."""
        from datetime import UTC, datetime

        monkeypatch.setenv(
            "UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT", "2026-12-01T09:30:00+00:00"
        )

        cohort = Settings(_env_file=None).upload.legacy_delivery_cohort_started_at

        assert cohort == datetime(2026, 12, 1, 9, 30, tzinfo=UTC)

    def test_legacy_delivery_cohort_accepts_the_zulu_suffix(self, monkeypatch):
        """``Z`` is the offset form the .env.example and Compose comment show."""
        from datetime import UTC, datetime

        monkeypatch.setenv(
            "UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT", "2026-12-01T00:00:00Z"
        )

        cohort = Settings(_env_file=None).upload.legacy_delivery_cohort_started_at

        assert cohort == datetime(2026, 12, 1, tzinfo=UTC)

    def test_legacy_delivery_cohort_empty_string_disables_settlement(self, monkeypatch):
        """Compose expands an unset key to "", so empty must mean disabled."""
        monkeypatch.setenv("UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT", "")

        assert Settings(_env_file=None).upload.legacy_delivery_cohort_started_at is None

    def test_legacy_delivery_cohort_requires_a_timezone_offset(self, monkeypatch):
        """A naive instant is refused: the cutoff it forms would be ambiguous."""
        from pydantic import ValidationError

        monkeypatch.setenv(
            "UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT", "2026-12-01T00:00:00"
        )

        with pytest.raises(ValidationError) as raised:
            Settings(_env_file=None)

        message = str(raised.value)
        assert "timezone offset" in message
        assert "2026-12-01T00:00:00Z" in message

    def test_legacy_delivery_cohort_rejects_an_unparseable_value(self, monkeypatch):
        """A value that is not ISO-8601 is refused, naming the key."""
        from pydantic import ValidationError

        monkeypatch.setenv("UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT", "last tuesday")

        with pytest.raises(ValidationError) as raised:
            Settings(_env_file=None)

        message = str(raised.value)
        assert "UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT" in message
        assert "cannot be parsed" in message


class TestHarnessRunToken:
    """The harness rejects ambiguous resource identities before setup."""

    @pytest.mark.parametrize("token", ["", "../outside", "a/b", "a\\b", "a_b", "é1"])
    def test_explicit_token_requires_ascii_alphanumeric(self, token: str) -> None:
        from tests import conftest as harness

        with pytest.raises(ValueError, match="only ASCII letters and digits"):
            harness._resolve_run_token(token)

    def test_worker_database_cannot_be_named_by_a_serial_token(self) -> None:
        from tests import conftest as harness

        token = harness._resolve_run_token("Case")
        assert harness._compute_test_db_name(token, "_gw0") == "bidb_test_Casegw0"
        assert harness._compute_test_db_name(token, "") == "bidb_test_Case"
        for collision in ("Casegw0", "CaseGW0", "Casegw42"):
            with pytest.raises(ValueError, match="cannot end with an xdist worker"):
                harness._resolve_run_token(collision)

    def test_generated_token_keeps_its_eight_hex_digit_form(self) -> None:
        from tests import conftest as harness

        assert re.fullmatch("[0-9a-f]{8}", harness._resolve_run_token(None))

    @pytest.mark.parametrize("worker_suffix", ["", "_gw0"])
    def test_staging_names_distinguish_case_insensitive_tokens(
        self, worker_suffix: str
    ) -> None:
        from tests import conftest as harness

        assert harness._staging_directory_name("case", worker_suffix) == (
            f"mkobi_test_uploads_case{worker_suffix}"
        )
        tokens = ("case", "Case", "CASE", "43617365")
        names = {
            harness._staging_directory_name(token, worker_suffix).casefold()
            for token in tokens
        }
        assert len(names) == len(tokens)

    @pytest.mark.parametrize("worker_suffix", ["", "_gw0", "_gw10"])
    def test_database_length_counts_the_worker_suffix(self, worker_suffix: str) -> None:
        from tests import conftest as harness

        token = "a" * (63 - len("bidb_test_") - len(worker_suffix.removeprefix("_")))
        assert len(harness._compute_test_db_name(token, worker_suffix)) == 63
        with pytest.raises(ValueError, match="63-byte limit"):
            harness._compute_test_db_name(token + "a", worker_suffix)

    @pytest.mark.parametrize(
        ("token", "worker_id", "error"),
        [
            ("../outside", "", "only ASCII letters and digits"),
            ("casegw0", "", "cannot end with an xdist worker"),
            ("a" * 51, "gw0", "63-byte limit"),
            ("case", "named", "must use the local xdist form"),
        ],
    )
    def test_harness_rejects_invalid_identity_before_creating_staging(
        self, tmp_path: Path, token: str, worker_id: str, error: str
    ) -> None:
        env = {
            **os.environ,
            "MKOBI_TEST_RUN_ID": token,
            "PYTEST_XDIST_WORKER": worker_id,
            "TMPDIR": str(tmp_path),
            "TEMP": str(tmp_path),
            "TMP": str(tmp_path),
        }
        result = subprocess.run(
            [sys.executable, "-c", "import runpy; runpy.run_path('tests/conftest.py')"],
            cwd=_REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )

        assert result.returncode != 0
        assert error in result.stderr
        assert not list(tmp_path.iterdir())


class TestUploadSweepContainment:
    """The session-end sweep can use only the current process's staging paths."""

    @pytest.mark.parametrize("base_index", [0, 1], ids=["legacy", "per-user"])
    def test_rejects_sibling_with_matching_prefix(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, base_index: int
    ) -> None:
        from tests import conftest as harness

        owned = tmp_path / "mkobi_test_uploads_run"
        sibling = tmp_path / "mkobi_test_uploads_run_gw0"
        bases = [owned / "legacy", owned / "cache" / "uploads"]
        monkeypatch.setattr(harness, "TEST_RUN_ROOT", owned)
        monkeypatch.setattr(harness, "_resolve_sweep_bases", lambda: tuple(bases))
        assert harness._sweep_is_confined() == (True, "")

        bases[base_index] = sibling

        assert harness._sweep_is_confined() == (False, str(sibling))

    def test_rejects_symlink_to_unowned_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from tests import conftest as harness

        owned = tmp_path / "owned"
        owned.mkdir()
        outside = tmp_path / "outside"
        outside.mkdir()
        link = owned / "legacy"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError as error:
            pytest.skip(f"Directory symlinks are unavailable: {error}")
        monkeypatch.setattr(harness, "TEST_RUN_ROOT", owned)
        monkeypatch.setattr(
            harness, "_resolve_sweep_bases", lambda: (link, owned / "cache" / "uploads")
        )

        assert harness._sweep_is_confined() == (False, str(link))


class TestOwnedStagingRootRemoval:
    """The harness removes exactly the staging tree this process owns."""

    @staticmethod
    def _create_root(base: Path, name: str) -> Path:
        root = base / name
        (root / "legacy").mkdir(parents=True)
        (root / "cache" / "uploads").mkdir(parents=True)
        (root / "legacy" / "staged.csv").write_text("staged", encoding="utf-8")
        return root

    @staticmethod
    def _bind_staging(monkeypatch: pytest.MonkeyPatch, base: Path, root: Path) -> None:
        from mkobi.services import file_cleanup
        from tests import conftest as harness

        monkeypatch.setattr(harness, "HARNESS_STAGING_BASE", base)
        monkeypatch.setattr(harness, "TEST_RUN_ROOT", root)
        monkeypatch.setattr(harness, "_sweep_is_confined", lambda: (True, ""))
        monkeypatch.setattr(harness, "_owned_database_drop", None)
        monkeypatch.setattr(
            file_cleanup,
            "cleanup_stale_temp_files",
            lambda max_age_hours=None: types.SimpleNamespace(deleted=0),
        )

    def test_graceful_session_removes_its_own_root(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from tests import conftest as harness

        base = tmp_path / "staging"
        base.mkdir()
        name = harness._staging_directory_name(harness.RUN_TOKEN, harness.WORKER_SUFFIX)
        root = self._create_root(base, name)
        self._bind_staging(monkeypatch, base, root)

        harness.pytest_sessionfinish(None, 0)

        assert not root.exists()
        assert base.is_dir()

    def test_failing_session_removes_root_and_drops_database(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from tests import conftest as harness

        dropped: list[bool] = []

        async def _drop() -> None:
            dropped.append(True)

        base = tmp_path / "staging"
        base.mkdir()
        name = harness._staging_directory_name(harness.RUN_TOKEN, harness.WORKER_SUFFIX)
        root = self._create_root(base, name)
        self._bind_staging(monkeypatch, base, root)
        monkeypatch.setattr(harness, "_owned_database_drop", _drop)

        harness.pytest_sessionfinish(None, 1)

        assert not root.exists()
        assert dropped == [True]

    def test_sibling_with_matching_prefix_survives(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from tests import conftest as harness

        base = tmp_path / "staging"
        base.mkdir()
        name = harness._staging_directory_name(harness.RUN_TOKEN, harness.WORKER_SUFFIX)
        root = self._create_root(base, name)
        sibling = self._create_root(base, f"{name}_gw0")
        self._bind_staging(monkeypatch, base, root)

        harness.pytest_sessionfinish(None, 0)

        assert not root.exists()
        assert (sibling / "legacy" / "staged.csv").exists()

    def test_redirected_root_is_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from tests import conftest as harness

        base = tmp_path / "staging"
        base.mkdir()
        name = harness._staging_directory_name(harness.RUN_TOKEN, harness.WORKER_SUFFIX)
        target = self._create_root(base, name)
        # A lexically different path that resolves onto the owned tree.
        redirected = base / ".." / base.name / name
        self._bind_staging(monkeypatch, base, redirected)

        refusal = harness._staging_root_removal_refusal()
        harness._remove_owned_staging_root()

        assert "redirected" in refusal
        assert target.exists()

    def test_concurrent_roots_are_independent(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from tests import conftest as harness

        base = tmp_path / "staging"
        base.mkdir()
        first = self._create_root(
            base, harness._staging_directory_name("shared", "_gw0")
        )
        second = self._create_root(
            base, harness._staging_directory_name("shared", "_gw1")
        )
        monkeypatch.setattr(harness, "RUN_TOKEN", "shared")
        self._bind_staging(monkeypatch, base, first)
        monkeypatch.setattr(harness, "WORKER_SUFFIX", "_gw0")

        harness._remove_owned_staging_root()

        assert not first.exists()
        assert second.exists()

        monkeypatch.setattr(harness, "WORKER_SUFFIX", "_gw1")
        monkeypatch.setattr(harness, "TEST_RUN_ROOT", second)

        harness._remove_owned_staging_root()

        assert not second.exists()

    def test_removal_error_is_logged_and_keeps_database_drop(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        from tests import conftest as harness

        dropped: list[bool] = []

        async def _drop() -> None:
            dropped.append(True)

        def _fail_removal(*args: object, **kwargs: object) -> None:
            raise OSError("locked by another process")

        base = tmp_path / "staging"
        base.mkdir()
        name = harness._staging_directory_name(harness.RUN_TOKEN, harness.WORKER_SUFFIX)
        root = self._create_root(base, name)
        self._bind_staging(monkeypatch, base, root)
        monkeypatch.setattr(harness, "_owned_database_drop", _drop)
        monkeypatch.setattr(shutil, "rmtree", _fail_removal)

        with caplog.at_level(logging.WARNING, logger="tests.conftest"):
            harness.pytest_sessionfinish(None, 0)

        assert root.exists()
        assert "Failed to remove upload staging root" in caplog.text
        assert str(root) in caplog.text
        assert dropped == [True]

    def test_session_start_announces_the_owned_root(
        self,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        from tests import conftest as harness

        lines: list[str] = []

        class _Terminal:
            def write_line(self, message: str) -> None:
                lines.append(message)

        class _PluginManager:
            def getplugin(self, name: str) -> _Terminal | None:
                return _Terminal() if name == "terminalreporter" else None

        session = types.SimpleNamespace(
            config=types.SimpleNamespace(pluginmanager=_PluginManager())
        )
        monkeypatch.setattr(config_module, "clear_config_cache", lambda: None)
        monkeypatch.setattr(config_module, "get_config", lambda: harness._config)

        with caplog.at_level(logging.INFO, logger="tests.conftest"):
            harness.pytest_sessionstart(session)

        root = str(harness.TEST_RUN_ROOT)
        assert any(root in line for line in lines)
        assert root in caplog.text


class TestHarnessSettingsEnvironmentIsolation(TestSettingsBase):
    """The guarded-tier volume budget cannot outlive the test that raises it.

    ``TestSettingsBase.clean_env`` raises ``UPLOAD__DATA_VOLUME_BUDGET_BYTES`` to
    the guarded-tier value for its own cases. The ordered pair pins the contract
    that made a mixed session fail: a test that deletes the budget through
    ``monkeypatch`` must still leave the harness value for the next test. With a
    raw ``os.environ`` write in the fixture, ``monkeypatch``'s undo reinstalls
    the raised value after the fixture's own teardown, so the second test reads
    ``53687091200`` instead of ``0``; with the override on ``monkeypatch`` every
    undo runs in the fixture's ordered teardown, and the next test observes the
    harness value.
    """

    def test_a_settings_test_that_deletes_the_budget_through_monkeypatch(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        assert os.environ["UPLOAD__DATA_VOLUME_BUDGET_BYTES"] == str(53_687_091_200)
        monkeypatch.delenv("UPLOAD__DATA_VOLUME_BUDGET_BYTES", raising=False)


class TestHarnessSettingsEnvironmentIsolationAfter:
    """Post-condition of the ordered pair; runs next in definition order.

    Deliberately not a ``TestSettingsBase`` subclass: ``clean_env`` raises the
    budget for every one of its own cases, so this observer stays outside that
    fixture and reads what the preceding settings test left behind.
    """

    def test_the_next_test_observes_the_harness_budget(self) -> None:
        from mkobi.config import get_config

        assert os.environ.get("UPLOAD__DATA_VOLUME_BUDGET_BYTES") == "0"
        assert get_config().upload.data_volume_budget_bytes == 0


class TestEmailSettings(TestSettingsBase):
    """Tests for EmailSettings."""

    def test_email_blocked_domains(self):
        """Test blocked domains."""
        settings = Settings()
        assert "tempmail.com" in settings.email.blocked_domains
        assert "throwaway.email" in settings.email.blocked_domains


class TestCORSOrigins(TestSettingsBase):
    """Tests for CORS origins configuration."""

    def test_cors_origins_default_is_empty_without_env(self, monkeypatch):
        """Without an env value the field default is [] — the YAML layer is silent.

        CFG-109: ``app.yaml`` no longer contributes ``cors_origins``, so a
        non-Compose run with no ``CORS_ORIGINS`` resolves to the empty list.
        """
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
        settings = Settings(_env_file=None)
        assert settings.cors_origins == []

    def test_cors_origins_from_env_json(self, monkeypatch):
        """Test CORS origins parsing from JSON string in env var."""
        monkeypatch.setenv("CORS_ORIGINS", '["http://localhost:3000"]')
        settings = Settings()
        assert settings.cors_origins == ["http://localhost:3000"]

    def test_cors_origins_from_env_multiple(self, monkeypatch):
        """Test CORS origins parsing from JSON array in env var."""
        monkeypatch.setenv(
            "CORS_ORIGINS", '["http://localhost:3000", "https://app.example.com"]'
        )
        settings = Settings()
        assert "http://localhost:3000" in settings.cors_origins
        assert "https://app.example.com" in settings.cors_origins

    def test_cors_origins_from_env_comma_separated(self, monkeypatch):
        """Test CORS origins parsing from comma-separated string."""
        # CORS_ORIGINS expects JSON format, not comma-separated
        monkeypatch.setenv(
            "CORS_ORIGINS", '["http://localhost:3000", "http://example.com"]'
        )
        settings = Settings()
        assert "http://localhost:3000" in settings.cors_origins
        assert "http://example.com" in settings.cors_origins

    def test_cors_origins_from_env_single(self, monkeypatch):
        """Test CORS origins parsing from single string."""
        # CORS_ORIGINS expects JSON format
        monkeypatch.setenv("CORS_ORIGINS", '["http://localhost:3000"]')
        settings = Settings()
        assert settings.cors_origins == ["http://localhost:3000"]

    def test_cors_origins_env_overrides_yaml(self, monkeypatch):
        """Test that env var overrides YAML config."""
        monkeypatch.setenv("CORS_ORIGINS", '["http://from-env:3000"]')
        settings = Settings()
        assert settings.cors_origins == ["http://from-env:3000"]
        assert "https://example.com" not in settings.cors_origins


class TestWeakCredentialDetection(TestSettingsBase):
    """Tests for weak admin credential detection."""

    @pytest.mark.parametrize(
        "weak_username",
        ["admin", "administrator", "root", "test", "user", "admin@example.com"],
    )
    def test_weak_username_rejected(self, monkeypatch, weak_username):
        """Verify known-weak usernames are rejected in production."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("ADMIN_USERNAME", weak_username)
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        with pytest.raises(ValueError, match="too common"):
            Settings()

    @pytest.mark.parametrize(
        "weak_password",
        [
            "password",
            "123456",
            "admin",
            "secret",
            "test",
            "admin@example.com",
            "CHANGE_ME_ADMIN_PASSWORD",
        ],
    )
    def test_weak_password_rejected(self, monkeypatch, weak_password):
        """Verify known-weak passwords are rejected in production."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("ADMIN_USERNAME", "secure-admin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", weak_password)
        with pytest.raises(ValueError, match="too common"):
            Settings()

    def test_strong_credentials_accepted(self, monkeypatch, guarded_positive_reserve):
        """Verify strong credentials pass validation in production."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("ADMIN_USERNAME", "secure-admin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        # Should not raise
        settings = Settings()
        assert settings.admin_username == "secure-admin@example.com"
        assert settings.admin_password == "StrongP@ss1"

    @pytest.mark.parametrize(
        "placeholder_password",
        [
            "CHANGE_ME_GENERATE_STRONG_PASSWORD",
            "change_me_generate_strong_password",
            "CHANGE_ME_ADMIN_USERNAME",
        ],
    )
    def test_change_me_placeholder_password_rejected_in_production(
        self, monkeypatch, placeholder_password
    ):
        """Verify a placeholder-family password is rejected in production."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("ADMIN_USERNAME", "secure-admin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", placeholder_password)
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        with pytest.raises(ValueError, match="known placeholder value"):
            Settings()

    def test_shipped_placeholder_username_refused_in_production(self, monkeypatch):
        """Verify the shipped placeholder username alone is refused in production.

        docker/.env.example ships ADMIN_USERNAME=CHANGE_ME_ADMIN_USERNAME. Even
        with a strong password, the username must be refused, and the diagnosis
        must name 'unset or still a shipped placeholder' rather than 'too common'.
        """
        submitted_username = "CHANGE_ME_ADMIN_USERNAME"
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("ADMIN_USERNAME", submitted_username)
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        with pytest.raises(ValueError) as exc_info:
            Settings()
        message = _validation_msg(exc_info)
        assert "unset or still a shipped placeholder" in message
        assert "too common" not in message
        assert submitted_username not in message
        assert submitted_username[:8] not in message

    def test_exact_weak_username_still_diagnosed_as_too_common(self, monkeypatch):
        """Verify an exact weak username keeps its unchanged 'too common' message."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("ADMIN_USERNAME", "root")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        with pytest.raises(ValueError) as exc_info:
            Settings()
        assert "too common" in _validation_msg(exc_info)

    def test_shipped_placeholder_username_accepted_in_development(self, monkeypatch):
        """Verify the shipped placeholder username is accepted outside production."""
        monkeypatch.setenv("ENV", "development")
        monkeypatch.setenv("ADMIN_USERNAME", "CHANGE_ME_ADMIN_USERNAME")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        assert settings.admin_username == "CHANGE_ME_ADMIN_USERNAME"

    def test_empty_admin_password_rejected_in_production(self, monkeypatch):
        """Verify an empty admin password is rejected in production."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("ADMIN_USERNAME", "secure-admin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        with pytest.raises(ValueError, match="Admin password"):
            Settings()

    def test_whitespace_admin_password_rejected_in_production(self, monkeypatch):
        """Verify a whitespace-only admin password is rejected in production."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("ADMIN_USERNAME", "secure-admin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "        ")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        with pytest.raises(ValueError, match="Admin password"):
            Settings()

    def test_shipped_admin_email_default_accepted_in_development(self, monkeypatch):
        """The shipped bootstrap default is a valid address accepted in development."""
        monkeypatch.setenv("ENV", "development")
        monkeypatch.delenv("ADMIN_USERNAME", raising=False)
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings(_env_file=None)
        assert settings.admin_username == "admin@example.com"

    def test_admin_username_must_be_an_email_address_in_production(self, monkeypatch):
        """A non-address admin identity is refused before provisioning."""
        monkeypatch.setenv("ENV", "production")
        submitted_username = "prod-admin"
        monkeypatch.setenv("ADMIN_USERNAME", submitted_username)
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        with pytest.raises(ValueError) as exc_info:
            Settings(_env_file=None)
        message = _validation_msg(exc_info)
        assert "Admin username must be a valid email address" in message
        assert "ADMIN_USERNAME" in message
        assert submitted_username not in message

    def test_special_use_admin_address_domain_rejected_in_production(self, monkeypatch):
        """A special-use domain the login predicate refuses is refused too."""
        monkeypatch.setenv("ENV", "production")
        submitted_username = "admin@mkobi.local"
        monkeypatch.setenv("ADMIN_USERNAME", submitted_username)
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        with pytest.raises(ValueError) as exc_info:
            Settings(_env_file=None)
        message = _validation_msg(exc_info)
        assert "Admin username must be a valid email address" in message
        assert submitted_username not in message

    def test_empty_admin_username_rejected_in_production(self, monkeypatch):
        """Verify an empty admin username is rejected in production."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("ADMIN_USERNAME", "")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        with pytest.raises(ValueError) as exc_info:
            Settings()
        message = _validation_msg(exc_info)
        assert "unset or still a shipped placeholder" in message
        assert "too common" not in message

    def test_rejection_message_does_not_leak_submitted_value(self, monkeypatch):
        """Verify the username rejection message never echoes the secret value."""
        monkeypatch.setenv("ENV", "production")
        submitted_username = "root"
        monkeypatch.setenv("ADMIN_USERNAME", submitted_username)
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        with pytest.raises(ValueError) as exc_info:
            Settings()
        message = _validation_msg(exc_info)
        assert "too common" in message
        assert submitted_username not in message
        assert submitted_username[:3] not in message

    def test_password_containing_weak_word_accepted_in_production(
        self, monkeypatch, guarded_positive_reserve
    ):
        """Verify a legitimate password that merely contains a weak word is accepted.

        Regression guard for R2: the predicate must never fall back to substring
        matching, otherwise this value (which contains 'test' and 'password')
        would be rejected.
        """
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("ADMIN_USERNAME", "secure-admin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "testpassword123")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        settings = Settings()
        assert settings.admin_password == "testpassword123"


class TestJWTSecretValidation(TestSettingsBase):
    """Tests for JWT secret key validation and loading."""

    @pytest.mark.parametrize(
        "weak_long_secret",
        [
            "dev-secret-key-for-local-development",
            "change_me_use_openssl_rand_hex_32",
        ],
    )
    def test_reachable_weak_jwt_secret_refused_by_membership(
        self, monkeypatch, weak_long_secret
    ):
        """The two reachable WEAK_SECRETS entries are refused by the membership test.

        Both are at least 32 characters, so they pass the length guard and reach
        the membership test — which is why they are the only entries kept in
        JWTSettings.WEAK_SECRETS (CFG-105).
        """
        monkeypatch.setenv("JWT__SECRET_KEY", weak_long_secret)
        with pytest.raises(ValueError, match="too common"):
            Settings()

    def test_short_weak_jwt_secret_refused_by_length_guard(self, monkeypatch):
        """A short weak JWT secret is refused by the length guard, not membership.

        ``password`` is eight characters; the length guard owns short values, so
        it fires first and the membership test is never reached.
        """
        monkeypatch.setenv("JWT__SECRET_KEY", "password")
        with pytest.raises(ValueError, match="must be at least 32 characters"):
            Settings()

    def test_short_jwt_secret_rejected(self, monkeypatch):
        """Verify JWT secret shorter than 32 characters is rejected."""
        monkeypatch.setenv("JWT__SECRET_KEY", "tooshort")
        with pytest.raises(ValueError, match="at least 32 characters"):
            Settings()

    def test_weak_jwt_secret_rejected(self, monkeypatch):
        """Verify weak JWT secrets are rejected."""
        monkeypatch.setenv("JWT__SECRET_KEY", "dev-secret-key-for-local-development")
        with pytest.raises(ValueError, match="too common"):
            Settings()

    def test_placeholder_jwt_secret_rejected(self, monkeypatch):
        """Verify placeholder JWT secret is rejected (it's in WEAK_SECRETS)."""
        monkeypatch.setenv("JWT__SECRET_KEY", "dev-secret-key-for-local-development")
        with pytest.raises(ValueError, match="too common"):
            Settings()

    def test_env_jwt_secret_accepted(self, monkeypatch):
        """Verify JWT__SECRET_KEY from env var is loaded into settings."""
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "test-jwt-secret-key-for-unit-tests-32-chars!"
        )
        settings = Settings()
        assert settings.jwt.secret_key == "test-jwt-secret-key-for-unit-tests-32-chars!"

    def test_strong_jwt_secret_accepted(self, monkeypatch):
        """Verify strong JWT secret passes validation."""
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        settings = Settings()
        assert settings.jwt.secret_key == "strong-jwt-secret-key-32-characters-long!"


class TestGetConfigReload:
    """Tests for get_config() reload mechanism."""

    def test_get_config_returns_singleton(self, monkeypatch):
        """Test that get_config returns the same instance by default."""
        from mkobi.config import clear_config_cache, get_config

        # Clear cache first to start fresh
        clear_config_cache()

        config1 = get_config()
        config2 = get_config()
        assert config1 is config2

    def test_get_config_reload_returns_new_instance(self, monkeypatch):
        """Test that get_config(reload=True) returns a new instance."""
        from mkobi.config import clear_config_cache, get_config

        # Clear cache first to start fresh
        clear_config_cache()

        config1 = get_config()
        config2 = get_config(reload=True)
        assert config1 is not config2

    def test_clear_config_cache_allows_new_instance(self, monkeypatch):
        """Test that clear_config_cache allows creating a new config instance."""
        from mkobi.config import clear_config_cache, get_config

        # Clear cache first to start fresh
        clear_config_cache()

        config1 = get_config()
        clear_config_cache()
        config2 = get_config()
        assert config1 is not config2

    def test_get_config_reload_with_different_env(self, monkeypatch):
        """Test reload picks up new environment variables."""
        from mkobi.config import clear_config_cache, get_config

        # Clear cache first
        clear_config_cache()

        # Set initial env
        monkeypatch.setenv("DATABASE__HOST", "initial-host")
        config1 = get_config()
        assert config1.database.host == "initial-host"

        # Change env and reload
        monkeypatch.setenv("DATABASE__HOST", "new-host")
        config2 = get_config(reload=True)
        assert config2.database.host == "new-host"

        # Verify singleton still works (returns same instance as last call)
        config3 = get_config()
        assert config3 is config2


class TestDatabaseUrlPasswordValidation(TestSettingsBase):
    """Tests for DATABASE_URL password validation."""

    def test_database_url_returns_none_without_password_in_development(
        self, monkeypatch
    ):
        """Test DATABASE_URL returns None when password is missing in development."""
        # Override password to empty string to simulate missing password
        monkeypatch.setenv("DATABASE__PASSWORD", "")
        monkeypatch.setenv("ENV", "development")
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        # Password is empty string (which is falsy), so DATABASE_URL should return None
        assert settings.database.password == ""
        assert settings.DATABASE_URL is None

    def test_database_url_raises_error_without_password_in_production(
        self, monkeypatch, guarded_positive_reserve
    ):
        """Test DATABASE_URL raises ValueError when password is missing in production."""
        # Override password to empty string to simulate missing password
        monkeypatch.setenv("DATABASE__PASSWORD", "")
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        # Should raise ValueError in production without password
        with pytest.raises(
            ValueError, match="DATABASE__PASSWORD is required in production"
        ):
            _ = settings.DATABASE_URL

    def test_database_url_returns_url_with_password(self, monkeypatch):
        """Test DATABASE_URL returns URL when password is set."""
        monkeypatch.setenv("DATABASE__PASSWORD", "test-password")
        settings = Settings()
        url = settings.DATABASE_URL
        assert url is not None
        assert "postgresql" in url or "postgresql+asyncpg" in url


class TestSettingsInputRedaction(TestSettingsBase):
    """CFG-201: rejected settings values never reach a fresh process's stderr.

    Settings are constructed during ``app`` import (through ``get_config``)
    before logging is configured, so a rejected value would otherwise reach
    stderr as pydantic's ``input_value=...`` representation. The
    ``hide_input_in_errors`` model option keeps the field locator and the
    exception class while suppressing that value.

    A fresh interpreter is the only honest observer here: it reflects exactly
    what an operator sees at startup, with no test-level monkeypatching and no
    captured logger. Both a nested field validator (a secret leaf) and a
    whole-settings after-validator are exercised, because they render through
    different pydantic code paths.
    """

    # A minimal bootstrap that mirrors ``mkobi.app``'s import-time construction
    # without pulling in the web application. It deliberately does not catch the
    # error, so the process prints the same traceback startup would.
    _BOOTSTRAP = "from mkobi.config import Settings\nSettings(_env_file=None)\n"

    # Top-level settings names that are not covered by a nested prefix. Ambient
    # values here (a developer shell, a per-run harness) would otherwise decide
    # which validator fires, so they are stripped before the synthetic case is
    # applied.
    _TOP_LEVEL_NAMES = (
        "ENV",
        "DEBUG",
        "HOST",
        "PORT",
        "ADMIN_USERNAME",
        "ADMIN_PASSWORD",
        "LOGS_RETENTION_DAYS",
        "STALE_FILE_THRESHOLD_HOURS",
        "STALE_PROCESSING_TIMEOUT_MINUTES",
        "STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS",
        "RATE_LIMITER_FAIL_CLOSED",
        "TEMP_PASSWORD_TTL_SECONDS",
        "AUTO_MIGRATE",
        "ALEMBIC_INI_PATH",
        "RECREATE_TEST_DB",
    )

    @classmethod
    def _isolated_env(cls, overrides: dict[str, str]) -> dict[str, str]:
        """Return an environment carrying only the synthetic settings values."""
        blocked_prefixes = (*_SETTINGS_ENV_PREFIXES, "DATA__", "FRONTEND__", "ADMIN_")
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(blocked_prefixes) and key not in cls._TOP_LEVEL_NAMES
        }
        env.update(overrides)
        return env

    @classmethod
    def _construct_settings(
        cls, overrides: dict[str, str]
    ) -> subprocess.CompletedProcess[str]:
        """Run the real settings construction in a fresh interpreter."""
        return subprocess.run(
            [sys.executable, "-c", cls._BOOTSTRAP],
            cwd=_REPO_ROOT,
            env=cls._isolated_env(overrides),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def test_nested_credential_failure_hides_value_and_keeps_locator(self) -> None:
        """A rejected nested secret leaf shows its locator, never its value."""
        submitted_secret = "synthetic-nested-secret-value"
        result = self._construct_settings({"JWT__SECRET_KEY": submitted_secret})

        assert result.returncode != 0
        assert "ValidationError" in result.stderr
        # The nested field path is the useful locator an operator needs.
        assert "jwt.secret_key" in result.stderr
        assert submitted_secret not in result.stderr
        assert submitted_secret not in result.stdout

    def test_after_model_validator_failure_hides_value(self) -> None:
        """A whole-settings after-validator failure names the rule, not the value.

        The credential guard runs after the model is built, so pydantic renders
        it at the model root; the message names the offending setting
        (``DATABASE__PASSWORD``) which is the locator available at that stage.
        """
        submitted_password = "change_me_synthetic_after_validator_secret"
        result = self._construct_settings({
            "ENV": "production",
            "ADMIN_USERNAME": "secureoperator@example.com",
            "ADMIN_PASSWORD": "StrongAdm1nPass!",
            "DATABASE__PASSWORD": submitted_password,
            "JWT__SECRET_KEY": "strong-jwt-secret-key-32-characters-long!",
            "CORS_ORIGINS": '["https://deploy.example.org"]',
        })

        assert result.returncode != 0
        assert "ValidationError" in result.stderr
        assert "DATABASE__PASSWORD" in result.stderr
        assert "known placeholder value" in result.stderr
        assert submitted_password not in result.stderr
        assert submitted_password not in result.stdout

    def test_valid_configuration_is_accepted(self, tmp_path: Path) -> None:
        """A fully valid production configuration still constructs successfully."""
        result = self._construct_settings({
            "ENV": "production",
            "ADMIN_USERNAME": "secureoperator@example.com",
            "ADMIN_PASSWORD": "StrongAdm1nPass!",
            "DATABASE__PASSWORD": "StrongDbP@ssw0rd123!",
            "DATABASE__ADMIN_PASSWORD": "Str0ngDbAdm1n!",
            "JWT__SECRET_KEY": "strong-jwt-secret-key-32-characters-long!",
            "CORS_ORIGINS": '["https://deploy.example.org"]',
            "UPLOAD__TEMP_DIR": str(tmp_path / "uploads"),
        })

        assert result.returncode == 0, result.stderr
        assert "Traceback" not in result.stderr


class TestDebugModeValidation(TestSettingsBase):
    """Tests for debug mode validation in production."""

    def test_debug_true_rejected_in_production(self, monkeypatch):
        """Verify debug=True is rejected in production environment."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("DEBUG", "true")
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        from mkobi.config import clear_config_cache

        clear_config_cache()
        with pytest.raises(ValueError, match="debug=True is not allowed in production"):
            Settings()

    def test_debug_false_accepted_in_production(
        self, monkeypatch, guarded_positive_reserve
    ):
        """Verify debug=False is accepted in production environment."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("DEBUG", "false")
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        # Should not raise
        settings = Settings()
        assert settings.debug is False

    def test_debug_true_accepted_in_development(self, monkeypatch):
        """Verify debug=True is allowed in development environment."""
        monkeypatch.setenv("ENV", "development")
        monkeypatch.setenv("DEBUG", "true")
        from mkobi.config import clear_config_cache

        clear_config_cache()
        # Should not raise
        settings = Settings()
        assert settings.debug is True

    def test_debug_true_refused_in_staging(self, monkeypatch):
        """CFG-112: debug=True is refused in staging, exactly as in production.

        The refusal names the resolved tier, so a staging operator is not told
        the rule is production-only.
        """
        monkeypatch.setenv("ENV", "staging")
        monkeypatch.setenv("DEBUG", "true")
        from mkobi.config import clear_config_cache

        clear_config_cache()
        with pytest.raises(ValueError, match="debug=True is not allowed in staging"):
            Settings()

    def test_debug_default_false_in_development(self, monkeypatch):
        """Verify debug defaults to False in development environment."""
        monkeypatch.setenv("ENV", "development")
        # DEBUG not set, should use default
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        assert settings.debug is False


class TestStagingParityWithProduction(TestSettingsBase):
    """CFG-112: staging is refused exactly as production by every posture guard.

    ``staging`` is a declared, reachable tier and now inherits the production
    guard set through the single ``requires_production_guards`` predicate. Each
    test mirrors its production counterpart, setting the SAME required variables
    so the only difference is the ``ENV`` tier.
    """

    def test_wildcard_refused_in_staging(self, monkeypatch):
        """Under ENV=staging a wildcard is refused, not dropped, naming staging."""
        monkeypatch.setenv("ENV", "staging")
        monkeypatch.setenv("ADMIN_USERNAME", "stageadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("DATABASE__PASSWORD", "StrongDbP@ss123")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("CORS_ORIGINS", '["*", "https://real.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        with pytest.raises(
            ValueError, match=r"wildcard '\*' is not allowed in staging"
        ):
            Settings()

    def test_weak_credentials_refused_in_staging(self, monkeypatch):
        """ENV=staging with weak admin credentials is refused, as production does."""
        monkeypatch.setenv("ENV", "staging")
        monkeypatch.setenv("ADMIN_USERNAME", "admin")
        monkeypatch.setenv("ADMIN_PASSWORD", "admin")
        monkeypatch.setenv("DATABASE__PASSWORD", "postgres")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("CORS_ORIGINS", '["https://staging.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        with pytest.raises(ValueError, match="too common"):
            Settings()

    def test_placeholder_cors_refused_in_staging(self, monkeypatch):
        """ENV=staging refuses a known placeholder CORS origin, naming staging."""
        monkeypatch.setenv("ENV", "staging")
        monkeypatch.setenv("ADMIN_USERNAME", "stageadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("DATABASE__PASSWORD", "StrongDbP@ss123")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv(
            "CORS_ORIGINS", '["https://example.com", "https://real-domain.com"]'
        )
        from mkobi.config import clear_config_cache

        clear_config_cache()
        with pytest.raises(
            ValueError, match="Placeholder CORS origins not allowed in staging"
        ):
            Settings()

    def test_database_url_requires_password_in_staging(
        self, monkeypatch, guarded_positive_reserve
    ):
        """DATABASE_URL names staging when the guarded password is missing.

        CFG-112 parity: the predicate covers staging, so the refusal must not
        claim the rule is production-only.
        """
        monkeypatch.setenv("ENV", "staging")
        monkeypatch.setenv("ADMIN_USERNAME", "stageadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("DATABASE__PASSWORD", "")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("CORS_ORIGINS", '["https://staging.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        with pytest.raises(
            ValueError, match="DATABASE__PASSWORD is required in staging"
        ):
            _ = settings.DATABASE_URL


class TestCreateAppCorsGuard(TestSettingsBase):
    """CFG-202: the app factory refuses an empty origin list in guarded tiers.

    The emptiness refusal is an application-factory concern, not a Settings one:
    ``TestProductionServiceSettingsSurface.test_production_settings_without_cors_origins_fail_closed``
    pins that model-only construction with ``cors_origins == []`` still succeeds
    for a guarded tier. Only ``create_app`` upgrades that deny-all default to a
    startup refusal, and it does so for staging exactly as for production via the
    same public predicate the Settings validators use.
    """

    # Values strong enough for every guarded-tier validator, so a CORS refusal
    # is never shadowed by a credential refusal when the rest of the process
    # environment (including an ignored ``.env``) is not under test control.
    _GUARDED_TIER_ENVIRONMENT = {
        "DEBUG": "false",
        "DATABASE__PASSWORD": "StrongDbP@ssw0rd123!",
        "DATABASE__ADMIN_PASSWORD": "StrongAdminP@ss123!",
        "JWT__SECRET_KEY": "strong-jwt-secret-key-32-characters-long!",
        "ADMIN_USERNAME": "prodadmin@example.com",
        "ADMIN_PASSWORD": "StrongP@ss1",
        # A guarded tier refuses a zero reserve; the harness pins zero, so the
        # factory cases must supply the shipped positive default explicitly.
        "UPLOAD__DATA_VOLUME_RESERVE_BYTES": "4294967296",
    }

    def _build_app(self, monkeypatch, environment: str, cors_origins: str):
        """Build the app through the real factory at the requested tier."""
        from mkobi.app import create_app
        from mkobi.config import clear_config_cache

        monkeypatch.setenv("ENV", environment)
        for name, value in self._GUARDED_TIER_ENVIRONMENT.items():
            monkeypatch.setenv(name, value)
        # The empty-list case is passed explicitly rather than by deleting the
        # variable: an ambient CORS_ORIGINS must not be able to turn a refusal
        # test green.
        monkeypatch.setenv("CORS_ORIGINS", cors_origins)
        clear_config_cache()
        return create_app()

    @pytest.mark.parametrize("environment", ["staging", "production"])
    def test_empty_origins_refused(self, monkeypatch, environment):
        """Empty origins are refused at every guarded tier, not only production."""
        with pytest.raises(
            ValueError,
            match=f"CORS origins must be configured for {environment}",
        ):
            self._build_app(monkeypatch, environment, "[]")

    @pytest.mark.parametrize("environment", ["staging", "production"])
    def test_explicit_origin_accepted(self, monkeypatch, environment):
        """An explicitly configured origin satisfies the guarded-tier gate."""
        application = self._build_app(
            monkeypatch, environment, '["https://service.example.com"]'
        )
        assert application is not None

    @pytest.mark.parametrize("environment", ["development", "test"])
    def test_unguarded_tiers_accept_empty_origins(self, monkeypatch, environment):
        """Development and test keep their deny-all default and still start."""
        application = self._build_app(monkeypatch, environment, "[]")
        assert application is not None


class TestCORsOriginUrlValidation(TestSettingsBase):
    """Tests for CORS origin URL format validation."""

    def test_valid_http_origin_accepted(self, monkeypatch):
        """Test that valid http:// origins are accepted."""
        monkeypatch.setenv(
            "CORS_ORIGINS", '["http://localhost:3000", "http://example.com"]'
        )
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        assert "http://localhost:3000" in settings.cors_origins
        assert "http://example.com" in settings.cors_origins

    def test_valid_https_origin_accepted(self, monkeypatch):
        """Test that valid https:// origins are accepted."""
        monkeypatch.setenv(
            "CORS_ORIGINS", '["https://app.example.com", "https://secure.app.com"]'
        )
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        assert "https://app.example.com" in settings.cors_origins
        assert "https://secure.app.com" in settings.cors_origins

    def test_invalid_origin_rejected(self, monkeypatch):
        """Test that invalid origins (not http/https URLs) are rejected."""
        monkeypatch.setenv("CORS_ORIGINS", '["not-a-url", "http://localhost:3000"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        # Valid origin should be accepted
        assert "http://localhost:3000" in settings.cors_origins
        # Invalid origin should be rejected
        assert "not-a-url" not in settings.cors_origins

    def test_wildcard_origin_rejected(self, monkeypatch):
        """Test that wildcard '*' origin is rejected."""
        monkeypatch.setenv("CORS_ORIGINS", '["*", "http://localhost:3000"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        # Valid origin should be accepted
        assert "http://localhost:3000" in settings.cors_origins
        # Wildcard should be rejected
        assert "*" not in settings.cors_origins

    def test_origin_without_scheme_rejected(self, monkeypatch):
        """Test that origins without scheme are rejected."""
        monkeypatch.setenv(
            "CORS_ORIGINS", '["localhost:3000", "http://localhost:3000"]'
        )
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        # Valid origin should be accepted
        assert "http://localhost:3000" in settings.cors_origins
        # Invalid origin (no scheme) should be rejected
        assert "localhost:3000" not in settings.cors_origins

    def test_all_invalid_origins_returns_empty(self, monkeypatch):
        """Test that all invalid origins result in empty list."""
        monkeypatch.setenv(
            "CORS_ORIGINS", '["*", "not-a-url", "ftp://files.example.com"]'
        )
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        assert settings.cors_origins == []

    def test_wildcard_refused_in_production(self, monkeypatch):
        """Under ENV=production a wildcard raises a message naming the wildcard."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("DATABASE__PASSWORD", "StrongDbP@ss123")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("CORS_ORIGINS", '["*", "https://real.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        with pytest.raises(
            ValueError, match=r"wildcard '\*' is not allowed in production"
        ):
            Settings()

    def test_wildcard_filtered_in_non_production_tier(self, monkeypatch):
        """The default tier still filters the wildcard out and keeps valid origins."""
        monkeypatch.setenv("CORS_ORIGINS", '["*", "https://real.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        assert "*" not in settings.cors_origins
        assert "https://real.example.com" in settings.cors_origins

    def test_empty_cors_origins_accepted(self, monkeypatch):
        """Test that empty CORS origins list is valid."""
        monkeypatch.setenv("CORS_ORIGINS", "[]")
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        assert settings.cors_origins == []

    def test_non_http_scheme_rejected(self, monkeypatch):
        """Test that non-http schemes like ftp, file, ws are rejected."""
        monkeypatch.setenv(
            "CORS_ORIGINS",
            '["ftp://files.example.com", "ws://socket.example.com", "http://valid.com"]',
        )
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        # Only http:// should be accepted
        assert "http://valid.com" in settings.cors_origins
        assert "ftp://files.example.com" not in settings.cors_origins
        assert "ws://socket.example.com" not in settings.cors_origins


class TestCORsOriginsPlaceholderValidation(TestSettingsBase):
    """Tests for CORS origins placeholder validation in production."""

    @pytest.mark.parametrize(
        "placeholder_origin",
        [
            "http://localhost:3000",
            "http://localhost:5173",
            "https://example.com",
            "https://your-domain.com",
        ],
    )
    def test_placeholder_origin_rejected_in_production(
        self, monkeypatch, placeholder_origin
    ):
        """Verify placeholder CORS origins are rejected in production."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv(
            "CORS_ORIGINS", f'["{placeholder_origin}", "https://real-domain.com"]'
        )
        from mkobi.config import clear_config_cache

        clear_config_cache()
        with pytest.raises(
            ValueError, match="Placeholder CORS origins not allowed in production"
        ):
            Settings()


class TestCorsOriginsPlaceholdersCoverTemplates(TestSettingsBase):
    """CFG-114: every placeholder origin a shipped template uses is in the vocabulary.

    The four-placeholder vocabulary lives once, in
    ``mkobi.models.enums.CorsOriginsPlaceholder``, and the production guard
    refuses members of it. This test discovers origins from the shipped operator
    templates instead of restating a list, so a NEW placeholder added to a
    template fails here until it is added to the enum — a template origin cannot
    slip past the guard without the vocabulary knowing about it.

    The two discovery tests are intentionally file-text: discovering the origin
    tokens from the templates IS the coverage check, and there is no runtime value
    that enumerates a template's text. They are backed behaviourally by
    ``test_discovered_placeholders_are_rejected_in_production`` below, which runs
    the production guard against each discovered origin, so the vocabulary check
    is not merely a string comparison — every shipped placeholder is proven to be
    refused at settings construction.
    """

    # The template files an operator copies from; each is a source of truth for
    # the placeholder origins the stack ships.
    _TEMPLATES = (
        "docker/.env.development",
        "docker/.env.production.example",
        "docker/.env.example",
        ".env.example",
    )

    # An origin-shaped token that looks like a shipped placeholder: a localhost
    # host, the reserved example.com host, or the your-domain.com scaffold. A
    # real-looking doc example (for example https://app.example.org) is not a
    # placeholder and is deliberately not matched.
    _ORIGIN_RE = re.compile(
        r"https?://(?:localhost(?::\d+)?|example\.com|your-domain\.com)"
    )

    @classmethod
    def _repo_relative_templates(cls) -> list:
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        return [root / name for name in cls._TEMPLATES]

    def _discovered_origins(self) -> set:
        """Return every placeholder-shaped origin found in the shipped templates.

        Mechanical by design: a template that uses a placeholder origin the enum
        does not cover makes this test fail. Only placeholder-shaped hosts are
        candidates — a ``localhost:port``, ``example.com`` or ``your-domain.com``
        origin — so a documented real-value example (``https://app.example.org``)
        is not mistaken for one. A template absent from the running image (for
        example the repository-root ``.env.example``, which is not copied into the
        test image) is skipped rather than treated as missing.
        """
        discovered = set()
        for path in self._repo_relative_templates():
            if not path.exists():
                continue
            text = path.read_text(encoding="utf-8")
            discovered.update(self._ORIGIN_RE.findall(text))
        return discovered

    def test_every_template_placeholder_origin_is_in_the_vocabulary(self) -> None:
        """Each origin token in the templates is a member of the enum vocabulary."""
        from mkobi.models.enums import CorsOriginsPlaceholder

        vocabulary = CorsOriginsPlaceholder.values()
        unknown = sorted(self._discovered_origins() - vocabulary)
        assert not unknown, (
            "Placeholder origins in shipped templates are not in "
            f"CorsOriginsPlaceholder: {unknown}. Add them to the enum."
        )

    def test_vocabulary_is_used_by_discovery_not_hard_coded(self) -> None:
        """The discovery finds at least one shipped placeholder origin.

        Guards against a discovery regex that silently matches nothing, which
        would let the coverage assertion pass without observing any template.
        """
        from mkobi.models.enums import CorsOriginsPlaceholder

        assert self._discovered_origins() & CorsOriginsPlaceholder.values()

    def test_discovered_placeholders_are_rejected_in_production(
        self, monkeypatch
    ) -> None:
        """Every placeholder origin a template ships is refused in production.

        Behavioural half of the coverage check: the vocabulary being complete is
        only useful if the production guard actually refuses its members. For each
        origin discovered in the templates, constructing ``Settings`` with that
        origin as the only CORS origin at the production tier must raise, so no
        shipped template can carry a placeholder origin that the runtime accepts.
        """
        from mkobi.config import clear_config_cache

        discovered = self._discovered_origins()
        assert discovered, "discovery found no placeholder origins to exercise"

        for origin in sorted(discovered):
            monkeypatch.setenv("ENV", "production")
            monkeypatch.setenv("DATABASE__PASSWORD", "StrongDbP@ssw0rd123!")
            monkeypatch.setenv(
                "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
            )
            monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
            monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
            monkeypatch.setenv("CORS_ORIGINS", f'["{origin}"]')
            clear_config_cache()
            with pytest.raises(
                ValueError, match="Placeholder CORS origins not allowed"
            ):
                Settings(_env_file=None)

    """Tests for production credential validation (database password and JWT secret)."""

    @pytest.mark.parametrize(
        "weak_db_password",
        [
            "password",
            "123456",
            "admin",
            "secret",
            "test",
            "postgres",
            "CHANGE_ME",
        ],
    )
    def test_weak_database_password_rejected_in_production(
        self, monkeypatch, weak_db_password
    ):
        """Verify weak database passwords are rejected in production."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("DATABASE__PASSWORD", weak_db_password)
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        with pytest.raises(
            ValueError, match="DATABASE__PASSWORD is a known weak/placeholder value"
        ):
            Settings()

    def test_strong_database_password_accepted_in_production(
        self, monkeypatch, guarded_positive_reserve
    ):
        """Verify strong database passwords pass validation in production."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("DATABASE__PASSWORD", "StrongDbP@ssw0rd123!")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        # Should not raise
        settings = Settings()
        assert settings.database.password == "StrongDbP@ssw0rd123!"

    @pytest.mark.parametrize(
        "weak_jwt_secret",
        [
            "dev-secret-key-for-local-development",
            "change_me_in_production",
            "change_me_use_openssl_rand_hex_32",
            "change_me",
            "default",
        ],
    )
    def test_weak_jwt_secret_rejected_in_production(self, monkeypatch, weak_jwt_secret):
        """Verify weak JWT secrets are rejected in production."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("DATABASE__PASSWORD", "StrongDbP@ssw0rd123!")
        monkeypatch.setenv("JWT__SECRET_KEY", weak_jwt_secret)
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        # Either too short (< 32 chars) or too common - both are rejected
        with pytest.raises(
            ValueError,
            match="JWT secret key (must be at least 32 characters|is too common)",
        ):
            Settings()

    def test_strong_jwt_secret_accepted_in_production(
        self, monkeypatch, guarded_positive_reserve
    ):
        """Verify strong JWT secrets pass validation in production."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("DATABASE__PASSWORD", "StrongDbP@ssw0rd123!")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        # Should not raise
        settings = Settings()
        assert settings.jwt.secret_key == "strong-jwt-secret-key-32-characters-long!"

    def test_weak_db_password_accepted_in_development(self, monkeypatch):
        """Verify weak db password passes validation in development (warning only)."""
        monkeypatch.setenv("ENV", "development")
        monkeypatch.setenv("DATABASE__PASSWORD", "CHANGE_ME_GENERATE_STRONG_SECRET")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        from mkobi.config import clear_config_cache

        clear_config_cache()
        # Should not raise - development allows weak db credentials
        settings = Settings()
        assert settings.database.password == "CHANGE_ME_GENERATE_STRONG_SECRET"

    def test_placeholder_database_password_rejected_in_production(self, monkeypatch):
        """Verify a CHANGE_ME_-prefixed db password that is not an exact weak member is rejected."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("DATABASE__PASSWORD", "CHANGE_ME_GENERATE_STRONG_SECRET")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        with pytest.raises(
            ValueError, match="DATABASE__PASSWORD is a known placeholder value"
        ):
            Settings()

    def test_db_password_placeholder_rejection_message_does_not_leak_submitted_value(
        self, monkeypatch
    ):
        """The construction-time placeholder rejection never echoes the secret.

        The weak/placeholder database password is refused during Settings
        construction by validate_production_credentials, so this test targets
        that guard's message (it is the only reachable one; DATABASE_URL's own
        weak-password branch cannot be reached once construction has refused).
        """
        submitted_password = "CHANGE_ME_GENERATE_STRONG_SECRET"
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("DATABASE__PASSWORD", submitted_password)
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        with pytest.raises(ValueError) as exc_info:
            Settings()
        message = _validation_msg(exc_info)
        assert "known placeholder value" in message
        assert submitted_password not in message
        assert submitted_password[:8] not in message

    @pytest.mark.parametrize(
        "placeholder_admin_password",
        [
            "CHANGE_ME_GENERATE_STRONG_SECRET",
            "change_me_generate_strong_secret",
        ],
    )
    def test_placeholder_db_admin_password_rejected_in_production(
        self, monkeypatch, placeholder_admin_password
    ):
        """Verify a CHANGE_ME_-prefixed database admin password is rejected.

        DATABASE__ADMIN_PASSWORD reaches the production tier through the compose
        files for db and migrate; before this guard, only its length was checked,
        so a shipped placeholder passed unexamined.
        """
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("DATABASE__PASSWORD", "StrongDbP@ssw0rd123!")
        monkeypatch.setenv("DATABASE__ADMIN_PASSWORD", placeholder_admin_password)
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        with pytest.raises(
            ValueError, match="DATABASE__ADMIN_PASSWORD is a known placeholder value"
        ):
            Settings()

    def test_empty_db_admin_password_rejected_in_production(self, monkeypatch):
        """Verify an empty database admin password is rejected in production."""
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("DATABASE__PASSWORD", "StrongDbP@ssw0rd123!")
        monkeypatch.setenv("DATABASE__ADMIN_PASSWORD", "        ")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        with pytest.raises(
            ValueError, match="DATABASE__ADMIN_PASSWORD must not be empty"
        ):
            Settings()

    def test_placeholder_db_admin_password_accepted_outside_production(
        self, monkeypatch
    ):
        """Verify the placeholder guard on the db admin password is production-gated."""
        monkeypatch.setenv("ENV", "development")
        monkeypatch.setenv(
            "DATABASE__ADMIN_PASSWORD", "CHANGE_ME_GENERATE_STRONG_SECRET"
        )
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        assert settings.database.admin_password == "CHANGE_ME_GENERATE_STRONG_SECRET"

    def test_placeholder_jwt_secret_still_accepted_in_development(self, monkeypatch):
        """Verify CHANGE_ME_GENERATE_WITH_OPENSSL_RAND_HEX_32 is accepted as a JWT secret.

        R3 decision made executable: JWTSettings.validate_secret_key stays
        unconditional and gains no placeholder clause, so the shipped dev template
        value remains usable outside production.
        """
        monkeypatch.setenv("ENV", "development")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "CHANGE_ME_GENERATE_WITH_OPENSSL_RAND_HEX_32"
        )
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        assert settings.jwt.secret_key == "CHANGE_ME_GENERATE_WITH_OPENSSL_RAND_HEX_32"

    def test_weak_db_password_refused_in_staging(self, monkeypatch):
        """CFG-112: a weak db password is refused in staging, exactly as in production.

        ``postgres`` is an exact weak member, so the refusal comes
        unambiguously from ``validate_production_credentials`` — the guard now
        fires at staging because staging carries the production guard set.
        """
        monkeypatch.setenv("ENV", "staging")
        monkeypatch.setenv("ADMIN_USERNAME", "stageadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("DATABASE__PASSWORD", "postgres")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("CORS_ORIGINS", '["https://staging.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        with pytest.raises(
            ValueError,
            match="DATABASE__PASSWORD is a known weak/placeholder value",
        ):
            Settings()

    def test_weak_db_admin_password_rejected_in_production(self, monkeypatch):
        """Verify an exact weak db admin password member (postgres) is refused.

        DATABASE__ADMIN_PASSWORD previously carried only a placeholder-prefix and
        emptiness clause, so the exact weak member `postgres` was accepted at the
        production tier. It is now refused by is_weak_credential, matching the
        sibling db_password field.
        """
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("DATABASE__PASSWORD", "StrongDbP@ssw0rd123!")
        monkeypatch.setenv("DATABASE__ADMIN_PASSWORD", "postgres")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        with pytest.raises(
            ValueError,
            match="DATABASE__ADMIN_PASSWORD is a known weak/placeholder value",
        ):
            Settings()

    def test_short_db_admin_password_rejected_in_production(self, monkeypatch):
        """Verify a too-short, non-weak db admin password is refused.

        ``Ab1!x`` is five characters, is not a weak member and carries no
        placeholder prefix, so only a length floor can refuse it. The field-level
        guard ``DatabaseSettings.validate_admin_password_strength`` enforces the
        same ``ADMIN_PASSWORD_MIN_LENGTH`` boundary and runs before the
        model-level validator, so it is the one that fires here.
        """
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("DATABASE__PASSWORD", "StrongDbP@ssw0rd123!")
        monkeypatch.setenv("DATABASE__ADMIN_PASSWORD", "Ab1!x")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        with pytest.raises(ValueError, match="at least 8 characters"):
            Settings()

    def test_strong_db_admin_password_accepted_in_production(
        self, monkeypatch, guarded_positive_reserve
    ):
        """Negative control: a strong db admin password is still accepted.

        CFG-106 is the only change in the roadmap that can make a currently
        accepted configuration refuse at boot, so this pins the no-over-refusal
        direction: a value that is neither weak, placeholder, empty nor short
        must construct successfully.
        """
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("DATABASE__PASSWORD", "StrongDbP@ssw0rd123!")
        monkeypatch.setenv("DATABASE__ADMIN_PASSWORD", "Str0ngDbAdm1n!")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.setenv("CORS_ORIGINS", '["https://production.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings()
        assert settings.database.admin_password == "Str0ngDbAdm1n!"


class TestRepositoryEnvBoundary:
    """CFG-203/CFG-207/VAL-001: the live production env file and rotated logs stay untracked.

    The branch commits only the placeholder ``docker/.env.production.example``;
    the live path ``docker/.env.production`` and generated runtime logs
    (``*.log.*``, the ``data/logs/`` tree) must be ignored so an operator never
    commits real secrets or rotated logs. These assert the resolved
    ``.gitignore`` behaviour with ``git check-ignore`` instead of restating the
    patterns, so a future ignore edit that exposes either path fails here.
    """

    pytestmark = pytest.mark.skipif(
        shutil.which("git") is None or not (_REPO_ROOT / ".git").exists(),
        reason="git and a repository checkout are required to read .gitignore semantics",
    )

    @staticmethod
    def _check_ignore(path: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603 - fixed argv built by this test
            ["git", "-C", str(_REPO_ROOT), "check-ignore", "-v", path],
            capture_output=True,
            text=True,
        )

    def test_live_production_env_file_is_ignored(self) -> None:
        """The operator-filled live path resolves to an ignore rule."""
        completed = self._check_ignore("docker/.env.production")
        assert completed.returncode == 0, completed.stderr
        assert "docker/.env.production" in completed.stdout

    def test_production_env_example_remains_trackable(self) -> None:
        """The tracked placeholder example is not captured by the anchored ignore."""
        completed = self._check_ignore("docker/.env.production.example")
        # Not ignored: check-ignore exits 1 and prints no matching rule.
        assert completed.returncode == 1, completed.stdout
        assert completed.stdout.strip() == ""

    def test_rotated_log_suffix_is_ignored(self) -> None:
        """A rotated ``*.log.*`` suffix resolves to an ignore rule."""
        completed = self._check_ignore("rotated/app.json.log.2")
        assert completed.returncode == 0, completed.stderr
        assert "*.log.*" in completed.stdout

    def test_generated_log_directory_is_ignored(self) -> None:
        """The generated ``data/logs/`` runtime tree resolves to an ignore rule."""
        completed = self._check_ignore("data/logs/app.json.log.2")
        assert completed.returncode == 0, completed.stderr
        assert completed.stdout.strip()


class TestSecurityWarningSingleSourcing(TestSettingsBase):
    """Development-tier warnings call the shared credential helpers.

    These pin the CFG-108 change: ``_log_security_warnings`` no longer rebuilds
    a lowercased membership set inline, so the shipped CHANGE_ME_* values the
    templates carry are now visible to the development tier's only signal.
    """

    @staticmethod
    def _collect_config_warnings() -> tuple[list[str], Callable[[], None]]:
        """Attach a collector handler to the ``mkobi.config`` logger.

        The application's logging setup runs ``dictConfig`` with
        ``disable_existing_loggers`` and ``propagate=False`` on every
        ``mkobi.*`` logger, so ``caplog`` is not reliable in a full session.
        Returns the collected messages and a restore callable.
        """
        config_logger = logging.getLogger("mkobi.config")
        captured: list[str] = []

        class _Collector(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                captured.append(record.getMessage())

        collector = _Collector(level=logging.WARNING)
        original_level = config_logger.level
        was_disabled = config_logger.disabled
        config_logger.addHandler(collector)
        config_logger.setLevel(logging.WARNING)
        config_logger.disabled = False

        def restore() -> None:
            config_logger.removeHandler(collector)
            config_logger.setLevel(original_level)
            config_logger.disabled = was_disabled

        return captured, restore

    def test_change_me_database_password_emits_warning(self, monkeypatch):
        """A CHANGE_ME_* db password warns in development via the placeholder clause."""
        monkeypatch.setenv("ENV", "development")
        monkeypatch.setenv("DATABASE__PASSWORD", "CHANGE_ME_GENERATE_STRONG_SECRET")
        from mkobi.config import clear_config_cache

        clear_config_cache()
        captured, restore = self._collect_config_warnings()
        try:
            Settings()
        finally:
            restore()
        assert any(
            "DATABASE__PASSWORD uses a known weak/placeholder value" in message
            for message in captured
        ), captured

    def test_change_me_admin_password_emits_warning(self, monkeypatch):
        """A CHANGE_ME_* admin password warns in development via the placeholder clause."""
        monkeypatch.setenv("ENV", "development")
        monkeypatch.setenv("ADMIN_PASSWORD", "CHANGE_ME_GENERATE_STRONG_PASSWORD")
        from mkobi.config import clear_config_cache

        clear_config_cache()
        captured, restore = self._collect_config_warnings()
        try:
            Settings()
        finally:
            restore()
        assert any(
            "ADMIN_PASSWORD uses a known weak/placeholder value" in message
            for message in captured
        ), captured

    def test_exact_weak_database_password_still_warns(self, monkeypatch):
        """The exact-weak membership branch of the shared helper still warns."""
        monkeypatch.setenv("ENV", "development")
        monkeypatch.setenv("DATABASE__PASSWORD", "postgres")
        from mkobi.config import clear_config_cache

        clear_config_cache()
        captured, restore = self._collect_config_warnings()
        try:
            Settings()
        finally:
            restore()
        assert any(
            "DATABASE__PASSWORD uses a known weak/placeholder value" in message
            for message in captured
        ), captured


class TestProductionServiceSettingsSurface(TestSettingsBase):
    """Every production service that constructs Settings must satisfy one surface.

    migrate (via alembic/env.py) and rq-worker build Settings() at the pinned
    production tier, exactly as app does, so each must carry the same required
    variables. These tests pin that surface at the Settings level: with the
    production tier pinned, a service that lacks CORS_ORIGINS falls back to the
    shipped app.yaml placeholders and construction fails closed. That
    fail-closed precondition is the mechanism behind the whole-stack boot
    failure the pre-fix migrate and rq-worker containers produced when
    CORS_ORIGINS was supplied to app only.

    Scope limitation: both tests monkeypatch the environment and assert a
    property of Settings; neither reads docker/docker-compose.yml. They
    therefore verify the precondition, not the compose wiring that satisfies
    it, so reverting the compose-level fix would leave this suite green. The
    compose wiring is verified separately by inspecting the resolved Compose
    configuration (docker compose config), not by pytest.
    """

    def test_production_settings_construct_with_service_shaped_environment(
        self, monkeypatch, guarded_positive_reserve
    ):
        """A production Settings with the migrate service's full surface constructs.

        The compose files resolve CORS_ORIGINS for migrate, app and rq-worker
        alike; an operator's env file is not required to set it. Without that
        resolution, cors_origins falls back to app.yaml's two localhost
        placeholders and construction raises, so migrate exits non-zero and app
        and rq-worker, which depend on migrate completing, never start.
        """
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("DATABASE__PASSWORD", "StrongDbP@ssw0rd123!")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        # The value docker/docker-compose.yml resolves for every
        # Settings-constructing production service.
        monkeypatch.setenv("CORS_ORIGINS", '["https://service.example.com"]')
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings(_env_file=None)
        assert settings.environment == EnvironmentEnum.PRODUCTION
        assert settings.cors_origins == ["https://service.example.com"]

    def test_production_settings_without_cors_origins_fail_closed(
        self, monkeypatch, guarded_positive_reserve
    ):
        """With no CORS_ORIGINS, production constructs with an empty origin list.

        CFG-109: the YAML layer contributes no CORS origins, so an absent
        ``CORS_ORIGINS`` no longer surfaces app.yaml placeholders for the guard
        to refuse. Construction succeeds with ``cors_origins == []``: no
        cross-origin request is allowed, which is still fail-closed in the
        deny-all sense. The refused-origin default an unconfigured Compose run
        encounters now comes from the Compose ``environment:`` default
        (``${CORS_ORIGINS:-["http://localhost:5173"]}``), not ``app.yaml``.
        """
        monkeypatch.setenv("ENV", "production")
        monkeypatch.setenv("DATABASE__PASSWORD", "StrongDbP@ssw0rd123!")
        monkeypatch.setenv(
            "JWT__SECRET_KEY", "strong-jwt-secret-key-32-characters-long!"
        )
        monkeypatch.setenv("ADMIN_USERNAME", "prodadmin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", "StrongP@ss1")
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
        from mkobi.config import clear_config_cache

        clear_config_cache()
        settings = Settings(_env_file=None)
        assert settings.cors_origins == []


class TestSecretsFileFieldNameWarning(TestSettingsBase):
    """A *_FILE name that resolves to a real non-secret field warns; a name that
    resolves to no field stays at debug."""

    def _collect(self, logger_name: str, level: int):
        import logging

        captured: list[logging.LogRecord] = []

        class _Collector(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                captured.append(record)

        target_logger = logging.getLogger(logger_name)
        collector = _Collector(level=level)
        original_level = target_logger.level
        was_disabled = target_logger.disabled
        target_logger.addHandler(collector)
        target_logger.setLevel(level)
        target_logger.disabled = False
        return target_logger, collector, captured, original_level, was_disabled

    def test_file_variable_naming_ordinary_field_warns(self, tmp_path, monkeypatch):
        """DATABASE__USER_FILE names the ordinary field database.user, so it warns.

        Silently ignoring it would let database.user fall back to app.yaml's
        postgres superuser rather than the intended least-privilege role.
        """
        import logging

        payload_file = tmp_path / "db_user"
        payload_file.write_text("some_role")
        monkeypatch.setenv("DATABASE__USER_FILE", str(payload_file))
        monkeypatch.setenv("LOGGING__LOG_FILE", str(tmp_path / "logs.txt"))
        # Isolate from the stack's ambient secret pointer so the assertion below
        # measures only the non-secret *_FILE names under test.
        monkeypatch.delenv("REDIS__PASSWORD_FILE", raising=False)

        target_logger, collector, captured, original_level, was_disabled = (
            self._collect("mkobi.config", logging.WARNING)
        )
        try:
            from mkobi.config import SecretsFileSource

            assert SecretsFileSource(Settings)() == {}
        finally:
            target_logger.removeHandler(collector)
            target_logger.setLevel(original_level)
            target_logger.disabled = was_disabled

        warnings = [r.getMessage() for r in captured if r.levelno == logging.WARNING]
        assert any(
            "DATABASE__USER_FILE" in m and "DATABASE__USER" in m for m in warnings
        )
        # The field that resolves to nothing stays quiet at warning level.
        assert not any("LOGGING__LOG_FILE" in m for m in warnings)

    def test_file_variable_naming_no_field_does_not_warn(self, tmp_path, monkeypatch):
        """A *_FILE name that resolves to no field is skipped at debug, not warned.

        LOGGING__LOG_FILE strips to logging__log, which is not a field, so the
        running dev stack stays quiet.
        """
        import logging

        monkeypatch.setenv("LOGGING__LOG_FILE", str(tmp_path / "logs.txt"))
        # The stack's own REDIS__PASSWORD_FILE is a valid secret pointer; remove
        # it so the only *_FILE name this test measures is the quiet one.
        monkeypatch.delenv("REDIS__PASSWORD_FILE", raising=False)

        target_logger, collector, captured, original_level, was_disabled = (
            self._collect("mkobi.config", logging.DEBUG)
        )
        try:
            from mkobi.config import SecretsFileSource

            assert SecretsFileSource(Settings)() == {}
        finally:
            target_logger.removeHandler(collector)
            target_logger.setLevel(original_level)
            target_logger.disabled = was_disabled

        assert not any(r.levelno >= logging.WARNING for r in captured)

    def test_all_field_env_names_derivation_covers_secret_fields(self):
        """The all-field derivation is a superset of the secret-field derivation."""
        from mkobi.config import _all_field_env_names, _secret_field_env_names

        all_names = _all_field_env_names(Settings)
        assert _secret_field_env_names(Settings) <= all_names
        # Nested, aliased and top-level names all resolve.
        assert "database__user" in all_names
        assert "admin_username" in all_names
        assert "upload__allowed_extensions" in all_names
        # A non-field name is absent.
        assert "logging__log" not in all_names


class TestRqWorkerComposeWiring:
    """The rq-worker service must run the wrapper module with a live signal.

    The compose files are parsed and the assertions read the resolved
    ``services.rq-worker.command`` and ``services.rq-worker.healthcheck`` values,
    so what is checked is the configuration the stack runs. They pin that both
    tiers run the wrapper module as the worker command (so the deployed entry
    point is the retrying wrapper, not a dead one) and that neither tier's
    healthcheck is a Redis ping or disabled: the healthcheck observes the worker,
    not the broker.
    """

    def test_worker_command_is_wrapper_module_in_both_tiers(self):
        """The resolved worker command is the wrapper module, never rqworker."""
        for name in ("base", "override"):
            command = _service(name, "rq-worker").get("command")
            rendered = " ".join(command) if isinstance(command, list) else str(command)
            assert "mkobi.rq_worker_wrapper" in rendered, name
            assert "rqworker" not in rendered, name

    def test_worker_healthcheck_is_not_ping_or_disabled_in_both_tiers(self):
        """The healthcheck is the wrapper check, not a ping and not disabled."""
        for name in ("base", "override"):
            healthcheck = _service(name, "rq-worker").get("healthcheck", {})
            assert healthcheck.get("disable") is not True, name
            rendered = str(healthcheck)
            assert "Redis(" not in rendered, name
            assert "redis-cli" not in rendered, name
            assert "mkobi.rq_worker_wrapper" in rendered, name


class TestRedisAuthenticationWiring:
    """B15: one mounted Redis secret per stack, never in argv or Compose output.

    Redis, the app and the worker all consume the same secret: the server reads
    ``requirepass`` from a generated config mounted at a fixed path, and the
    Python processes read the raw password through ``REDIS__PASSWORD_FILE``. The
    committed compose files carry only paths, so no generated value can appear in
    ``docker compose config``. The healthcheck authenticates with
    ``REDISCLI_AUTH`` (read from the mounted file inside the container), never
    with ``-a`` in argv and never by echoing the secret.
    """

    _RAW_SECRET_PATH = "/run/secrets/redis_password"

    @staticmethod
    def _command(service: dict) -> list:
        command = service.get("command")
        if command is None:
            return []
        return command if isinstance(command, list) else [str(command)]

    @staticmethod
    def _volumes(service: dict) -> list:
        return [str(entry) for entry in service.get("volumes", [])]

    @staticmethod
    def _healthcheck_text(service: dict) -> str:
        return " ".join(
            str(part) for part in service.get("healthcheck", {}).get("test", [])
        )

    def test_server_requires_auth_from_a_mounted_config(self) -> None:
        """Both stacks start redis-server on the generated config, never --requirepass."""
        for name, service_name in (("base", "redis"), ("test", "test-redis")):
            service = _service(name, service_name)
            command = self._command(service)
            assert command[:2] == ["redis-server", "/usr/local/etc/redis/redis.conf"], (
                name,
                command,
            )
            assert "--requirepass" not in " ".join(command), name
            volumes = self._volumes(service)
            assert any(
                entry.endswith(":/usr/local/etc/redis/redis.conf:ro")
                for entry in volumes
            ), f"{name}: server config mount missing: {volumes}"
            assert any(
                entry.endswith(f":{self._RAW_SECRET_PATH}:ro") for entry in volumes
            ), f"{name}: raw secret mount missing: {volumes}"

    def test_healthcheck_authenticates_without_argv_secret(self) -> None:
        """The healthcheck uses REDISCLI_AUTH from the mounted file, not ``-a``."""
        for name, service_name in (("base", "redis"), ("test", "test-redis")):
            rendered = self._healthcheck_text(_service(name, service_name))
            assert "REDISCLI_AUTH" in rendered, name
            assert self._RAW_SECRET_PATH in rendered, name
            assert " -a " not in rendered, name

    def test_app_and_worker_consume_the_same_secret(self) -> None:
        """Every Python consumer reads the mounted raw password by file path."""
        base_services = _load_compose("base")["services"]
        for service_name in ("app", "rq-worker"):
            environment = base_services[service_name].get("environment", {})
            assert environment.get("REDIS__PASSWORD_FILE") == self._RAW_SECRET_PATH, (
                service_name,
            )
            assert any(
                entry.endswith(f":{self._RAW_SECRET_PATH}:ro")
                for entry in self._volumes(base_services[service_name])
            ), service_name

        test_services = _load_compose("test")["services"]
        for service_name in ("test-app", "test-migrate"):
            environment = test_services[service_name].get("environment", {})
            assert environment.get("REDIS__PASSWORD_FILE") == self._RAW_SECRET_PATH, (
                service_name,
            )
            assert any(
                entry.endswith(f":{self._RAW_SECRET_PATH}:ro")
                for entry in self._volumes(test_services[service_name])
            ), service_name

    def test_override_preserves_the_auth_mounts(self) -> None:
        """The dev override's ``!override`` volume list repeats the secret mounts."""
        volumes = self._volumes(_service("override", "redis"))
        assert any(
            entry.endswith(":/usr/local/etc/redis/redis.conf:ro") for entry in volumes
        ), volumes
        assert any(
            entry.endswith(f":{self._RAW_SECRET_PATH}:ro") for entry in volumes
        ), volumes

    def test_committed_compose_carries_no_plaintext_secret_directive(self) -> None:
        """No compose file embeds a password or an argv credential."""
        for path in _COMPOSE_FILES.values():
            text = path.read_text(encoding="utf-8")
            assert re.search(r"(?m)^\s*requirepass\s+\S", text) is None, path.name
            assert "redis-cli -a" not in text, path.name

    def test_rendered_compose_contains_no_generated_secret(self) -> None:
        """``docker compose config`` never prints the provisioned secret value.

        Runs only where the Docker CLI and a generated stack secret are present
        (the implementing host); the container lane skips because it has no
        Docker socket. The value is read from the git-ignored files the Makefile
        provisions, so the assertion fails if any of it leaks into the rendered
        configuration or into stderr.
        """
        docker = shutil.which("docker")
        if not docker:
            pytest.skip("docker CLI not available in this lane")
        secrets = []
        for leaf in ("redis_password", "test_redis_password"):
            candidate = _DOCKER_DIR / "secrets" / leaf
            if candidate.exists():
                value = candidate.read_text(encoding="utf-8").strip()
                if value:
                    secrets.append(value)
        if not secrets:
            pytest.skip("no generated stack secret present in docker/secrets/")

        root_env = _REPO_ROOT / ".env"
        extra_args = ["--env-file", str(root_env)] if root_env.exists() else []
        for compose_file in ("docker-compose.yml", "docker-compose.test.yml"):
            completed = subprocess.run(
                [
                    docker,
                    "compose",
                    *extra_args,
                    "-f",
                    str(_DOCKER_DIR / compose_file),
                    "config",
                ],
                cwd=_REPO_ROOT,
                capture_output=True,
                text=True,
            )
            if completed.returncode != 0:
                pytest.skip(
                    f"compose config unavailable for {compose_file}: "
                    f"{completed.stderr.strip()[:200]}"
                )
            for secret in secrets:
                assert secret not in completed.stdout, compose_file
                assert secret not in completed.stderr, compose_file


class TestLocallyBuiltImageIdentity:
    """OPS-016/OPS-015(b): every locally-built service carries a real image tag.

    The compose files are parsed with ``yaml.safe_load`` and the assertions read
    the resolved ``services.<name>.image`` value, so what is checked is the
    coordinate the stack resolves rather than a text slice near it. Without an
    ``image:`` coordinate the built services run as bare ``:latest`` and there is
    no artefact a rollback can select. The tag must not be ``latest`` (not
    selectable), and the base file and the dev override must agree exactly,
    otherwise the artefact identity silently changes between tiers. This is the
    tripwire that fails if someone removes the key.
    """

    # The services that build locally (the db/redis services pull a public
    # image and are therefore out of scope for the locally-built identity).
    # nginx now also builds locally (B6: the client bundle ships inside the
    # image), but its identity is asserted by the nginx build wiring below
    # rather than by the ``mkobi/``-prefix rule here.
    _LOCALLY_BUILT = ("migrate", "app", "rq-worker")

    def test_every_locally_built_service_declares_an_image(self) -> None:
        """Both tiers declare an image coordinate for each locally-built service."""
        for name in ("base", "override"):
            services = _load_compose(name)["services"]
            for service in self._LOCALLY_BUILT:
                image = services[service].get("image")
                assert image is not None, f"{name}:{service} has no image coordinate"
                assert image.strip(), f"{name}:{service} declares an empty image"

    def test_image_tag_is_not_latest(self) -> None:
        """The tag is never a bare 'latest': latest is not a selectable rollback.

        The resolved value must carry a ``:``-separated tag that is not
        ``latest``, and the repository is the local store, so an honest local
        ``mkobi/``-namespaced name.
        """
        for name in ("base", "override"):
            services = _load_compose(name)["services"]
            for service in self._LOCALLY_BUILT:
                image = services[service].get("image")
                assert image is not None, f"{name}:{service}"
                assert not image.endswith(":latest"), f"{name}:{service} -> {image}"
                assert image.startswith("mkobi/"), f"{name}:{service} -> {image}"

    def test_base_and_override_image_coordinates_agree(self) -> None:
        """The dev override declares the identical image value as the base file.

        An override that declared a different value for the same service is a
        latent bug: the tag in the base file and the tag produced by a build
        would diverge, and a rollback would select an artefact that no longer
        matches the service definition.
        """
        base_images = _load_compose("base")["services"]
        override_images = _load_compose("override")["services"]

        for service in self._LOCALLY_BUILT:
            base_image = base_images[service].get("image")
            override_image = override_images[service].get("image")
            assert base_image is not None, f"base:{service}"
            assert override_image is not None, f"override:{service}"
            assert base_image == override_image, (
                f"{service}: {base_image} != {override_image}"
            )


class TestLogFileNotSetByCompose:
    """OPS-008/VAL-10-003: no compose service sets LOGGING__LOG_FILE by default.

    Four processes (app, rq-worker, the migrate service and the dev worker) each
    opened one RotatingFileHandler against the same file when the key was set for
    everyone, so the rotation ceiling was 4 x 6 files x 10 MB ~= 240 MB instead
    of ~150 MB. The setting is not deprecated: ``logging.log_file`` still accepts
    an explicit operator value in .env and adds the handler. The compose half
    parses both files and pins that neither tier gives app or rq-worker a live
    (non-empty) ``LOGGING__LOG_FILE`` value. This is the tripwire that fails if
    someone re-adds it.
    """

    @staticmethod
    def _env_values(service: dict) -> dict:
        """Return a service's environment as ``{key: value}`` regardless of shape.

        Compose accepts a mapping (``KEY: value``) or a list of ``KEY=value``
        strings; both are normalised so a live assignment cannot hide by shape.
        YAML parsing strips comment lines, so a comment mentioning the key cannot
        be mistaken for an assignment.
        """
        environment = service.get("environment")
        if environment is None:
            return {}
        if isinstance(environment, dict):
            return {str(k): v for k, v in environment.items()}
        values: dict = {}
        for entry in environment:
            key, _, value = str(entry).partition("=")
            values[key] = value
        return values

    def test_neither_tier_sets_log_file_for_app_or_worker(self) -> None:
        """No tier gives app or rq-worker a live LOGGING__LOG_FILE value.

        Scope note: the dev override blanks the key for ``app`` with an empty
        value (``LOGGING__LOG_FILE: ""``), which is falsy and therefore adds no
        handler — that is the correct dev posture, not a live writer. The
        rejectable case is a non-empty assignment, which is what the base file
        set for both services and what the override set for ``rq-worker``. The
        parsed effective value is what is checked.
        """
        for name in ("base", "override"):
            services = _load_compose(name)["services"]
            for service in ("app", "rq-worker"):
                values = self._env_values(services[service])
                if "LOGGING__LOG_FILE" in values:
                    value = values["LOGGING__LOG_FILE"]
                    # A blank assignment creates no handler (falsy) and is allowed.
                    assert isinstance(value, str), value
                    assert value.strip() == "", (
                        f"{name}:{service} sets a live LOGGING__LOG_FILE -> {value!r}"
                    )

    def test_log_file_setting_still_works_when_supplied_explicitly(
        self, monkeypatch, tmp_path
    ) -> None:
        """The setting is not deprecated: an explicit value still resolves.

        This pins that removing the compose default did not remove the setting
        surface; an operator who wants file logging in their own .env can still
        set ``LOGGING__LOG_FILE``.
        """
        from mkobi.config import clear_config_cache

        explicit = tmp_path / "app.log"
        monkeypatch.setenv("LOGGING__LOG_FILE", str(explicit))
        clear_config_cache()
        settings = Settings(_env_file=None)
        assert settings.log_file == str(explicit)


class TestRateLimiterOverrideWiring:
    """SECB-9: the dev override must declare the limiter posture for both services.

    The base compose passes ``RATE_LIMITER_FAIL_CLOSED`` to ``app`` and
    ``rq-worker``, but the dev override declared no such key, so a developer
    setting it in ``.env`` had no way to reach the dev tier through the override
    file. The assertions read the parsed ``environment`` value in each service,
    so the effective posture is what is checked: the key is present and its value
    carries the ``${RATE_LIMITER_FAIL_CLOSED:-true}`` default form.
    """

    def test_override_declares_rate_limiter_key_for_app_and_worker(self) -> None:
        """Both dev services declare RATE_LIMITER_FAIL_CLOSED with the base default."""
        services = _load_compose("override")["services"]
        for service in ("app", "rq-worker"):
            environment = services[service].get("environment", {})
            assert "RATE_LIMITER_FAIL_CLOSED" in environment, service
            assert (
                environment["RATE_LIMITER_FAIL_CLOSED"]
                == "${RATE_LIMITER_FAIL_CLOSED:-true}"
            ), service

    def test_base_still_declares_the_key_for_both_services(self) -> None:
        """The base tier keeps the key, so the override matches rather than diverges."""
        services = _load_compose("base")["services"]
        for service in ("app", "rq-worker"):
            environment = services[service].get("environment", {})
            assert "RATE_LIMITER_FAIL_CLOSED" in environment, service


class TestQualityGateToolsService:
    """OPS-009: the quality gates run without application credentials.

    ``lint``, ``format`` and ``typecheck`` used to execute inside the ``app``
    service, which holds the full credential set (database password, JWT secret,
    admin credentials, Redis password). A gate is the code most likely to run
    against untrusted input, so it must not be able to read those values from its
    own environment. The tests pin two properties: the ``tools`` service declares
    **no** application credential key, and the Makefile runs the three
    static-analysis gates against ``tools`` rather than ``app``.

    The compose half (``tools`` existing, being profiled, declaring no
    credentials, keeping its caches off the working tree) reads the parsed
    ``services.tools`` mapping, so comments are stripped by the parser and the
    credential-absence check sees the effective environment only. The Makefile
    half — ``test_static_analysis_gates_run_on_tools_not_app`` and
    ``test_database_dependent_gates_stay_on_app`` — is intentionally source-text:
    the behavioural equivalent is a live Docker run of a Makefile target
    (``Invoke-Lint`` etc. shell out to ``docker compose run --no-deps tools``),
    which is out of scope for a unit test. These two are the ONLY guard that the
    credential-free ``tools`` service actually runs the static-analysis gates, so
    they read the ``Makefile.ps1`` function bodies verbatim.

    The database-dependent migration targets are pinned to ``app`` in the same
    test class as a regression guard: a later cleanup must not quietly move a
    gate that needs a live connection onto the credential-free runner, which has
    none.
    """

    # The application credential keys the tools service must not declare. These
    # are the actual secret names the compose files use, not a generic pattern.
    _APPLICATION_CREDENTIALS = (
        "DATABASE__PASSWORD",
        "MKOBI_APP_PASSWORD",
        "JWT__SECRET_KEY",
        "ADMIN_USERNAME",
        "ADMIN_PASSWORD",
        "REDIS__PASSWORD",
    )

    @staticmethod
    def _makefile_path():
        return _REPO_ROOT / "Makefile.ps1"

    def test_tools_service_exists_in_dev_override(self) -> None:
        """The dev override declares a ``tools`` service."""
        assert "tools" in _load_compose("override")["services"], (
            "tools service not found"
        )

    def test_tools_service_is_profiled_so_up_wait_does_not_block_on_it(self) -> None:
        """The ``tools`` service carries a profile so ``up --wait`` never waits on it.

        ``tools`` is a one-shot container (runs ruff/mypy and exits) with no
        healthcheck, so ``docker compose up --wait`` polls for a "running" state
        that never arrives and hits the timeout. Assigning it a ``ci`` profile
        keeps it out of ``up`` while ``docker compose run`` — which the lint /
        format / typecheck Makefile targets use — still starts it explicitly.
        Asserted against the parsed ``services.tools.profiles`` value.
        """
        profiles = _service("override", "tools").get("profiles")
        assert profiles is not None, "tools service must declare a profiles block"
        assert "ci" in profiles, "tools service must be in the ci profile"

    def test_tools_service_declares_no_application_credentials(self) -> None:
        """Every application credential key is absent from the tools service.

        Asserted against the parsed ``services.tools.environment`` mapping, which
        the YAML parser strips of comments, so no comment line can mask or
        reintroduce a credential key.
        """
        declared = set(self._APPLICATION_CREDENTIALS) & _service_env_keys(
            _service("override", "tools")
        )
        assert not declared, (
            f"tools declares application credentials: {sorted(declared)}"
        )

    def test_tools_service_keeps_caches_off_the_working_tree(self) -> None:
        """RUFF_CACHE_DIR / MYPY_CACHE_DIR point inside the container, not /app.

        The source tree is bind-mounted from the host, so a cache written to the
        working directory would land in the developer's tree. The caches must be
        redirected to a path outside the mounted tree. Asserted against the parsed
        ``services.tools.environment`` values.
        """
        environment = _service("override", "tools").get("environment", {})
        assert environment.get("RUFF_CACHE_DIR") == "/tmp/ruff_cache"
        assert environment.get("MYPY_CACHE_DIR") == "/tmp/mypy_cache"

    def test_static_analysis_gates_run_on_tools_not_app(self) -> None:
        """lint / format / typecheck resolve against ``tools`` in the Makefile.

        Intentionally source-text: the behavioural equivalent is running the
        Makefile target (a live ``docker compose run --no-deps tools``), which a
        unit test does not have.
        """
        makefile = self._makefile_path().read_text(encoding="utf-8")
        for function in ("Invoke-Lint", "Invoke-Format", "Invoke-Typecheck"):
            body = _function_body(makefile, function)
            assert "--no-deps tools " in body, function
            assert "--no-deps app " not in body, function

    def test_database_dependent_gates_stay_on_app(self) -> None:
        """migration-new / migration-status keep the credentialed ``app`` service.

        Intentionally source-text: the behavioural equivalent is running the
        Makefile target against a live database, which a unit test does not have.
        Autogenerate and ``alembic current`` open a real database connection, so
        they are not static analysis and must not move to the credential-free
        runner. This is the regression guard against a later cleanup.
        """
        makefile = self._makefile_path().read_text(encoding="utf-8")
        for function in ("Invoke-MigrationNew", "Invoke-MigrationStatus"):
            body = _function_body(makefile, function)
            assert "--no-deps app " in body or " app " in body, function
            assert "--no-deps tools " not in body, function


def _function_body(makefile_text: str, function_name: str) -> str:
    """Return the body of a ``function <name> { ... }`` PowerShell definition.

    The body starts at the ``function`` line and ends at the first line that is
    exactly ``}`` at column zero.
    """
    lines = makefile_text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.startswith(f"function {function_name} "):
            start = index
            break
    assert start is not None, f"function {function_name} not found"
    body = [lines[start]]
    for line in lines[start + 1 :]:
        body.append(line)
        if line.rstrip() == "}":
            break
    return "\n".join(body)


class TestRuntimeBoundaryAndSupervision:
    """OPS-014 / DP-10-12: the hardened boundary spans app, worker and migrator.

    ``app`` alone carried ``cap_drop``, ``security_opt`` and ``read_only``.
    The assertions read the parsed service mappings — ``read_only`` as a bool,
    ``cap_drop`` and ``security_opt`` as lists, ``tmpfs`` as a list — so the
    effective boundary is what is checked. They pin that ``rq-worker`` and
    ``migrate`` carry the same capability and privilege-escalation boundary, that
    ``read_only`` is enabled on the worker (its writes land on the app_data volume
    and tmpfs /tmp) but *not* on the migrator (whose write surface is the
    database), that ``app``'s four keys are unchanged, and that the worker
    healthcheck remains the proof-based registry probe with the retuned DP-10-12
    window.
    """

    def test_rq_worker_and_migrate_carry_the_boundary(self) -> None:
        """The base file gives both services no-new-privileges and cap_drop ALL.

        The boundary is defined once, in the base file; the dev override inherits
        it rather than repeating it. The override is checked separately below to
        ensure it does not relax the inherited posture.
        """
        services = _load_compose("base")["services"]
        for service in ("rq-worker", "migrate"):
            svc = services[service]
            assert "no-new-privileges:true" in svc.get("security_opt", []), (
                f"base:{service}"
            )
            assert svc.get("cap_drop") == ["ALL"], f"base:{service}"

    def test_dev_override_does_not_relax_the_boundary(self) -> None:
        """The dev override never re-enables privileges or drops the cap_drop.

        A later edit that added ``read_only: false`` to the worker, or replaced
        ``cap_drop`` with an empty list, would silently widen the boundary in the
        tier developers actually run. Pinning the absence of those relaxations is
        the guard.
        """
        worker = _service("override", "rq-worker")
        # read_only must not be flipped off in dev.
        assert worker.get("read_only") is not False
        # cap_drop, if present at all, must still contain ALL.
        cap_drop = worker.get("cap_drop")
        if cap_drop is not None:
            assert "ALL" in cap_drop

    def test_app_boundary_is_unchanged(self) -> None:
        """app keeps read_only true, cap_drop ALL and no-new-privileges in base."""
        svc = _service("base", "app")
        assert svc.get("read_only") is True
        assert svc.get("cap_drop") == ["ALL"]
        assert "no-new-privileges:true" in svc.get("security_opt", [])

    def test_rq_worker_is_read_only_with_tmpfs_in_both_tiers(self) -> None:
        """The worker is read-only and covers /tmp with a tmpfs in both tiers.

        /tmp is required under read_only because Python's tempfile.gettempdir()
        finds no usable directory in a read-only rootfs. The app_data volume
        covers /app/data, so no tmpfs may be placed over tmp_uploads: a tmpfs
        there would mask the volume and hide the file the app admitted.
        """
        for name in ("base", "override"):
            svc = _service(name, "rq-worker")
            assert svc.get("read_only") is True, name
            assert "/tmp:rw,size=128m" in svc.get("tmpfs", []), name

    def test_migrate_does_not_declare_read_only(self) -> None:
        """The migrator writes only SQL, so read_only buys nothing and is absent."""
        for name in ("base", "override"):
            assert _service(name, "migrate").get("read_only") is None, name

    def test_worker_healthcheck_is_registry_probe_with_new_window(self) -> None:
        """The probe stays proof-based; the DP-10-12 window is the retuned one."""
        for name in ("base", "override"):
            healthcheck = _service(name, "rq-worker").get("healthcheck", {})
            assert healthcheck.get("disable") is not True, name
            rendered = str(healthcheck)
            assert "mkobi.rq_worker_wrapper" in rendered, name
            assert "Redis(" not in rendered, name
            assert "redis-cli" not in rendered, name
            assert healthcheck.get("interval") == "10s", name
            assert healthcheck.get("timeout") == "10s", name
            assert healthcheck.get("retries") == 3, name
            assert healthcheck.get("start_period") == "60s", name


class TestMultipartSpoolMount:
    """OPS-017: the read-only app has a bounded, non-root-writable spool.

    Starlette spills a multipart part that outgrows its in-memory threshold to a
    temp file, which resolves against ``TMPDIR``. Under ``read_only: true`` that
    target has to be a writable mount, and it must not be the shared
    ``app_data`` volume, where a request body would compete with the artefacts
    and logs the same volume retains. The assertions read the parsed base
    service, so a comment or a differently shaped list cannot satisfy them.
    """

    _SPOOL_PATH = "/run/mkobi-upload-spool"

    def test_app_mounts_a_capped_non_root_spool_tmpfs(self) -> None:
        """The mount is bounded, non-executable and owned by the app uid/gid."""
        entries = [
            entry
            for entry in _service("base", "app").get("tmpfs", [])
            if entry.startswith(f"{self._SPOOL_PATH}:")
        ]

        assert len(entries) == 1, entries
        options = entries[0].split(":", 1)[1].split(",")
        assert "rw" in options
        # The spool only holds request-body bytes, never an executable.
        assert "noexec" in options
        assert "nosuid" in options
        # The Dockerfile creates the app user with uid 100 / gid 101; a
        # root-owned tmpfs is unwritable for the process the app drops to.
        assert "uid=100" in options
        assert "gid=101" in options
        assert "size=${SPOOL_TMPFS_SIZE_BYTES:-268435456}" in options

    def test_app_points_tmpdir_and_the_spool_settings_at_the_mount(self) -> None:
        """The runtime spool target and the declared spool are the same path."""
        environment = _service("base", "app")["environment"]

        assert environment["TMPDIR"] == self._SPOOL_PATH
        assert environment["UPLOAD__SPOOL_DIR"] == self._SPOOL_PATH
        assert environment["UPLOAD__SPOOL_PARSER_SLOTS"] == (
            "${UPLOAD__SPOOL_PARSER_SLOTS:-2}"
        )
        assert environment["UPLOAD__SPOOL_CAPACITY_BYTES"] == (
            "${UPLOAD__SPOOL_CAPACITY_BYTES:-268435456}"
        )

    def test_tmpfs_size_is_decoupled_from_the_declared_capacity(self) -> None:
        """A larger declared capacity must not resize the base tmpfs.

        ``UPLOAD__SPOOL_CAPACITY_BYTES`` is the application's declared ceiling;
        the base tmpfs is a physical mount sized by ``SPOOL_TMPFS_SIZE_BYTES``
        (256 MiB by default). The B07 overlay raises the declared capacity to
        50 GiB for its disk-backed spool yet declares no tmpfs of its own, so
        the inherited base mount keeps its default size.
        """
        entries = [
            entry
            for entry in _service("base", "app").get("tmpfs", [])
            if entry.startswith(f"{self._SPOOL_PATH}:")
        ]
        assert len(entries) == 1, entries
        options = entries[0].split(":", 1)[1].split(",")
        assert "size=${SPOOL_TMPFS_SIZE_BYTES:-268435456}" in options

        overlay_app = _compose_document(
            _DOCKER_DIR / "docker-compose.b07.override.yml"
        )["services"]["app"]
        assert int(overlay_app["environment"]["UPLOAD__SPOOL_CAPACITY_BYTES"]) == (
            53687091200
        )
        assert "SPOOL_TMPFS_SIZE_BYTES" not in overlay_app.get("environment", {})
        assert "tmpfs" not in overlay_app

    def test_no_tmpfs_masks_the_shared_upload_volume(self) -> None:
        """No tier may mount a tmpfs over the volume the worker reads from."""
        for name in ("base", "override"):
            for entry in _service(name, "app").get("tmpfs", []):
                target = entry.split(":", 1)[0]
                assert target != "/app/data/tmp_uploads", name
                assert not target.startswith("/app/data/"), name

    def test_only_the_api_declares_the_spool(self) -> None:
        """Only the API parses multipart bodies, so only it carries the spool."""
        for name in ("base", "override"):
            worker_environment = _service(name, "rq-worker")["environment"]
            migrate_environment = _service(name, "migrate")["environment"]
            assert "TMPDIR" not in worker_environment, name
            assert "UPLOAD__SPOOL_DIR" not in worker_environment, name
            assert "UPLOAD__SPOOL_DIR" not in migrate_environment, name


class TestDevMigrateAlembicMount:
    """OPS-007: the dev migrate service must bind-mount live migration files.

    The ``migrate`` service is a one-shot container that runs
    ``alembic upgrade head``. ``docker compose up`` does not rebuild images, so
    if the dev override does not bind-mount the host's ``alembic/`` and ``src/``
    directories the service runs the migrations baked into the image at its last
    build. A new revision file committed to the source tree is then invisible to
    ``alembic upgrade head``: the call is a silent no-op while the ``app`` service
    (which *does* mount the live tree) imports the updated ORM model. The result is
    a schema/model drift that surfaces as an ``UndefinedColumnError`` on the first
    query that loads the new column (e.g. ``/dashboards/my`` pulling
    ``processing_logs.detail``).

    The production ``migrate`` service intentionally has no ``volumes:`` section:
    its image is built fresh from the current source tree at deploy time, so
    migrations are never stale. The guard below therefore targets the dev
    override only, reading the parsed ``services.<name>.volumes`` list so a
    comment mentioning a mount cannot be mistaken for the mount itself.
    """

    def test_dev_migrate_mounts_live_alembic_and_src(self) -> None:
        """The dev override migrate service bind-mounts ../alembic and ../src."""
        entries = _service("override", "migrate").get("volumes", [])
        assert any("../alembic:/app/alembic" in e for e in entries), entries
        assert any("../src:/app/src" in e for e in entries), entries

    def test_dev_app_and_migrate_share_the_same_live_mounts(self) -> None:
        """Both dev services that need live migrations mount the same host paths."""
        for service in ("migrate", "app"):
            entries = _service("override", service).get("volumes", [])
            assert any("../alembic:/app/alembic" in e for e in entries), (
                f"{service}: {entries}"
            )


class TestBuildInputPinning:
    """OPS-016 (integrity half): every build input resolves to a pinned digest.

    A build that is not reproducible is not a build that can be rolled back to.
    The class pins three properties: every external base image is digest-pinned
    (an internal stage reference is allowed, since it resolves within the same
    Dockerfile); the ``uv`` installer is downloaded and checksum-verified rather
    than piped straight to a shell; and all three locally-built services
    (``migrate``, ``app``, ``rq-worker``) receive the same ``UV_VERSION`` value,
    so no service builds from a different input than its peers.

    Intentionally source-text (no behavioural equivalent): the Dockerfile half —
    ``test_every_external_from_is_digest_pinned`` and
    ``test_uv_installer_is_checksum_verified``. A behavioural equivalent would
    have to build the image (``docker build``) and inspect the resolved base
    layers; the Dockerfile's ``FROM`` digests and the ``UV_INSTALLER_SHA256``
    ordering are not observable at runtime without that build, so they stay
    assertions against the Dockerfile text. The compose half —
    ``test_compose_images_are_digest_pinned`` and
    ``test_all_built_services_receive_the_same_uv_version`` — reads the parsed
    YAML instead, asserting the resolved ``image`` and ``build.args`` values.
    """

    # The digest form accepted: ``name[:tag]@sha256:<64 hex>``.
    _DIGEST_RE = re.compile(r"@sha256:[0-9a-f]{64}$")

    @staticmethod
    def _docker_dir():
        return _DOCKER_DIR

    def _dockerfile_text(self) -> str:
        return (self._docker_dir() / "Dockerfile").read_text(encoding="utf-8")

    def _base_images(self, text: str) -> list:
        """Return the image reference of every ``FROM`` line in the Dockerfile."""
        images = []
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.upper().startswith("FROM "):
                # FROM <image> [AS <stage>]
                images.append(stripped.split()[1])
        return images

    def _stage_names(self, text: str) -> set:
        """Return every ``AS <name>`` stage name declared in the Dockerfile."""
        names = set()
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.upper().startswith("FROM ") and " AS " in stripped.upper():
                names.add(stripped.split()[-1].lower())
        return names

    def test_every_external_from_is_digest_pinned(self) -> None:
        """No external base image is left on a floating tag.

        Intentionally source-text: resolving a ``FROM`` digest requires building
        the image, so this asserts the Dockerfile text. An internal stage
        reference (a name declared by another ``FROM ... AS``) is not an external
        input and is allowed. Anything else must carry a resolved ``@sha256:``
        digest or the build is not reproducible.
        """
        text = self._dockerfile_text()
        stages = self._stage_names(text)
        froms = self._base_images(text)
        assert froms, "no FROM instructions found"
        external = [img for img in froms if img.lower() not in stages]
        assert external, "expected at least one external base image"
        for image in external:
            assert self._DIGEST_RE.search(image), f"unpinned base image: {image}"

    def test_compose_images_are_digest_pinned(self) -> None:
        """Every external ``image:`` in the three compose files is digest-pinned.

        Asserted against the parsed ``services.<name>.image`` value, so what is
        checked is the reference the stack resolves, not a text slice. A
        locally-built service carries a repository-local tag (``mkobi/...``) that
        is built, never pulled, so the digest rule does not apply to it. Every
        other image is pulled from a registry and must be pinned.
        """
        for name in _COMPOSE_FILES:
            services = _load_compose(name)["services"]
            for service_name, service in services.items():
                value = service.get("image")
                if value is None:
                    continue
                # Locally-built artefact: tag is overridable and never pulled.
                if value.startswith("mkobi/"):
                    continue
                assert self._DIGEST_RE.search(value), (
                    f"{name}:{service_name}: unpinned image: {value}"
                )

    def test_uv_installer_is_checksum_verified(self) -> None:
        """The uv installer is fetched to a file and verified, never piped to sh.

        Intentionally source-text: the checksum-ordering guarantee is a property
        of the Dockerfile's build instructions, observable only by reading them
        (a build would consume the pin, not report it). An unverified
        ``curl | sh`` executes whatever the URL returns; pinning ``UV_VERSION``
        pins only the path, not the bytes. The build must download, check a
        pinned SHA-256 and run the installer only on a match, and it must fail
        closed on a mismatch.
        """
        text = self._dockerfile_text()
        # The old pipe-to-shell form must be gone entirely.
        assert (
            "curl -LsSf https://astral.sh/uv/${UV_VERSION}/install.sh | sh" not in text
        )
        # The download-then-verify mechanism must be present for the pinned version.
        assert "UV_INSTALLER_SHA256" in text
        assert "sha256sum -c -" in text
        # A mismatch must abort: the check runs before the installer is invoked.
        check_index = text.index("sha256sum -c -")
        run_index = text.index("sh /tmp/uv-install.sh")
        assert check_index < run_index, "checksum check must precede installer run"

    @staticmethod
    def _uv_version_arg(service: dict) -> str | None:
        """Return the service's ``UV_VERSION`` build-arg value, parsed from YAML.

        Compose accepts ``args`` as a list of ``KEY=value`` strings or as a
        mapping; both shapes are read so the value cannot hide by shape.
        """
        build = service.get("build")
        if not isinstance(build, dict):
            return None
        args = build.get("args")
        if args is None:
            return None
        if isinstance(args, dict):
            return args.get("UV_VERSION")
        for entry in args:
            key, _, value = str(entry).partition("=")
            if key.strip() == "UV_VERSION":
                return value.strip()
        return None

    def test_all_built_services_receive_the_same_uv_version(self) -> None:
        """migrate, app and rq-worker pass an identical UV_VERSION build arg.

        Asserted against the parsed ``build.args.UV_VERSION`` value, so the
        effective build input is compared rather than a text slice. The defect
        was divergence: ``app`` passed an explicit ``UV_VERSION`` while
        ``migrate`` and ``rq-worker`` passed none and silently fell back to the
        Dockerfile default. One mechanism must govern all three.
        """
        for name in ("base", "override"):
            services = _load_compose(name)["services"]
            values = set()
            for service in ("migrate", "app", "rq-worker"):
                value = self._uv_version_arg(services[service])
                assert value is not None, f"{name}:{service} declares no UV_VERSION arg"
                values.add(value)
            assert len(values) == 1, (
                f"{name}: UV_VERSION diverges across services: {values}"
            )


class TestDeploymentProcessContract:
    """Block 1.1: one production Uvicorn process with an explicit restart policy.

    The Dockerfile half is source-text (the ``prod`` ``CMD`` is only observable by
    reading the build instructions); the compose half reads the parsed
    ``restart``/``command`` values the stack resolves. Together they pin the
    contract: the production image runs a single process, the default Compose app
    service does not respawn a failed deployment, and the dev override keeps its
    reload + auto-restart workflow.
    """

    @staticmethod
    def _prod_cmd_line() -> str:
        """Return the ``CMD`` line of the final ``prod`` Dockerfile stage."""
        text = (_DOCKER_DIR / "Dockerfile").read_text(encoding="utf-8")
        # ``prod`` is the last stage and is the default build target, so
        # everything after its ``FROM`` belongs to the production image.
        _, marker, prod_stage = text.partition("FROM prod-base AS prod")
        assert marker, "the production Dockerfile stage 'prod' is missing"
        cmd_lines = [
            line.strip()
            for line in prod_stage.splitlines()
            if line.strip().upper().startswith("CMD ")
        ]
        assert cmd_lines, "the production stage declares no CMD"
        return cmd_lines[-1]

    def test_prod_cmd_has_no_workers_flag(self) -> None:
        """The production image starts a single Uvicorn process (no ``--workers``)."""
        cmd = self._prod_cmd_line()
        assert "--workers" not in cmd, cmd

    def test_base_app_restart_is_no(self) -> None:
        """The default Compose app service does not respawn a failed deployment."""
        assert _service("base", "app")["restart"] == "no"

    def test_dev_override_keeps_restart_and_reload(self) -> None:
        """The dev override preserves auto-restart and hot reload."""
        service = _service("override", "app")
        assert service["restart"] == "unless-stopped"
        command = service.get("command")
        joined = (
            command
            if isinstance(command, str)
            else " ".join(str(part) for part in command or [])
        )
        assert "--reload" in joined, joined


# --- store connection ceiling and budget (PERF-206) -------------------------

_DEPLOYMENT_VERIFIER = _REPO_ROOT / ".ai" / "tools" / "verify_deployment_config.py"


def _load_deployment_verifier() -> types.ModuleType:
    """Load the tracked deployment verifier from ``.ai/tools`` in-process."""
    spec = importlib.util.spec_from_file_location(
        "deployment_verifier", _DEPLOYMENT_VERIFIER
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(
            f"cannot load the deployment verifier at {_DEPLOYMENT_VERIFIER}"
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _postgres_command_settings(service: dict) -> dict:
    """Return the ``-c name=value`` settings a parsed command passes to postgres."""
    command = service.get("command")
    if isinstance(command, str):
        tokens = command.split()
    else:
        tokens = [str(part) for part in command or []]
    settings = {}
    for index, token in enumerate(tokens):
        if token != "-c" or index + 1 >= len(tokens):
            continue
        name, separator, value = tokens[index + 1].partition("=")
        if separator:
            settings[name] = value
    return settings


class TestDatabaseConnectionCeiling:
    """PERF-206: the store ceiling is declared and the budget check enforces it.

    The compose half reads the parsed ``services.db.command`` value the stack
    resolves, so the assertion covers the effective start-up arguments rather
    than a text slice. The verifier half drives runtime mode against a synthetic
    owned project: the shipped one-app/one-worker topology must fit, and a
    doubled topology must be rejected as a finding (exit 1), never clamped.
    """

    def test_db_service_declares_max_connections_and_superuser_reserve(self) -> None:
        """The base db service declares the ceiling and the superuser slice."""
        settings = _postgres_command_settings(_service("base", "db"))
        assert settings.get("max_connections") == "100"
        assert settings.get("superuser_reserved_connections") == "3"

    def test_dev_override_inherits_the_declared_ceiling(self) -> None:
        """The dev override does not redeclare or weaken the db command."""
        assert "command" not in _service("override", "db")

    @staticmethod
    def _runtime_runner(
        *, max_connections: str = "100", reserved: str = "3"
    ) -> Callable:
        """Answer the read-only Docker commands runtime capacity mode issues."""
        records = [
            {
                "Id": "probe-db",
                "Name": "/mkobi-config-verify-probe-db-1",
                "State": {"Status": "running"},
                "Config": {
                    "Image": "postgres:18-bookworm",
                    "Env": [],
                    "Labels": {
                        "com.docker.compose.project": "mkobi-config-verify-probe",
                        "com.docker.compose.service": "db",
                    },
                },
                "HostConfig": {"Memory": 0, "MemorySwap": 0, "NanoCpus": 0},
            }
        ]

        def run(argv, **_kwargs):
            arguments = list(argv)
            if arguments[0] == "git":
                return 0, "test-revision\n", ""
            if arguments[:2] == ["docker", "version"]:
                return 0, "29.9.2\n", ""
            if arguments[:2] == ["docker", "ps"]:
                return 0, json.dumps({"ID": "probe-db"}) + "\n", ""
            if arguments[:2] == ["docker", "inspect"]:
                return 0, json.dumps(records), ""
            if arguments[:2] == ["docker", "exec"]:
                value = (
                    reserved
                    if any(
                        "superuser_reserved_connections" in str(part)
                        for part in arguments
                    )
                    else max_connections
                )
                return 0, value + "\n", ""
            return 1, "", f"unexpected command: {arguments}"

        return run

    def _capacity_report(self, verifier, runner, app_replicas: str) -> int:
        """Run runtime capacity mode for one topology and return its exit code."""
        return verifier.main(
            [
                "runtime",
                "-Project",
                "mkobi-config-verify-probe",
                "-AppReplicas",
                app_replicas,
                "-WorkerReplicas",
                app_replicas,
                "-PoolSize",
                "10",
                "-MaxOverflow",
                "20",
            ],
            process_runner=runner,
            repo_root=_REPO_ROOT,
        )

    def test_default_topology_fits_and_a_doubled_topology_is_rejected(
        self, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """1 app + 1 worker fits; 2 + 2 exceeds the store and is a finding."""
        verifier = _load_deployment_verifier()
        monkeypatch.setattr(verifier, "_host_runtime_guard", lambda: None)
        runner = self._runtime_runner()

        assert self._capacity_report(verifier, runner, "1") == 0
        fitting = json.loads(capsys.readouterr().out)
        assert fitting["verdict"] == "clean"
        capacity = next(
            check
            for check in fitting["checks"]
            if check["id"] == "runtime.postgres_capacity"
        )
        assert capacity["status"] == "pass"
        assert "72 required" in capacity["detail"]
        assert "97 available" in capacity["detail"]

        assert self._capacity_report(verifier, runner, "2") == 1
        oversubscribed = json.loads(capsys.readouterr().out)
        assert oversubscribed["verdict"] == "findings"
        capacity = next(
            check
            for check in oversubscribed["checks"]
            if check["id"] == "runtime.postgres_capacity"
        )
        assert capacity["status"] == "fail"
        assert "exceeds the store ceiling" in capacity["detail"]


class TestEdgeLogStreamAndSizeBound:
    """OPS-006/OPS-013: the edge streams its logs and its size bound resolves.

    Measured state before the fix: nginx wrote access.log and error.log onto the
    tmpfs mounted at /var/log/nginx, so ``docker compose logs nginx`` never saw a
    line and the files vanished with the container; and ``client_max_body_size``
    was a bare ``100m`` literal tied to the backend only by a comment, so changing
    the application ceiling silently diverged from the edge. The tests pin the
    wiring: both log destinations target the standard streams, the ceiling is a
    template placeholder fed by an environment key, and the access log uses a
    query-redacting ``log_format`` that the render script's explicit substitution
    list leaves intact.

    The compose half — ``test_nginx_service_feeds_the_size_bound_key`` — reads the
    parsed ``services.nginx.environment`` value, so it asserts the effective key
    the service feeds the template. The template half
    (``test_both_log_destinations_are_the_standard_streams``,
    ``test_client_max_body_size_is_a_placeholder_not_a_literal``,
    ``test_access_log_format_redacts_the_query_string``) and the render-script half
    (``test_render_script_substitution_list_is_explicit``) are intentionally
    source-text: their behavioural equivalent requires a running nginx (or a full
    ``envsubst`` render under the stock entrypoint), which a unit test does not
    have. ``nginx.conf`` is not a YAML document, so ``yaml.safe_load`` does not
    apply; the template text is the effective configuration.
    """

    @staticmethod
    def _docker_dir():
        return _DOCKER_DIR

    def _template_text(self) -> str:
        return (self._docker_dir() / "nginx" / "nginx.conf.template").read_text(
            encoding="utf-8"
        )

    def test_both_log_destinations_are_the_standard_streams(self) -> None:
        """The edge streams to stdout/stderr, not to files under /var/log/nginx.

        Intentionally source-text (nginx.conf is not YAML; the effective config is
        this text). OPS-006: a log file on the tmpfs never reaches ``docker logs``
        and is destroyed with the container, so the operator loses the only record
        of what the edge served.
        """
        text = self._template_text()
        assert "access_log /dev/stdout mkobi_redacted;" in text
        assert "error_log /dev/stderr;" in text
        # The tmpfs files are gone from every log directive.
        assert "/var/log/nginx/access.log" not in text
        assert "/var/log/nginx/error.log" not in text

    def test_client_max_body_size_is_a_placeholder_not_a_literal(self) -> None:
        """OPS-013: the ceiling resolves from the environment, not a bare literal.

        Intentionally source-text: the placeholder is what the render script
        substitutes at container start, so the rendered value only exists in a
        running nginx. A bare ``100m`` cannot follow the application ceiling; the
        template must carry the placeholder so the rendered value comes from the
        environment.
        """
        text = self._template_text()
        assert "client_max_body_size ${NGINX_CLIENT_MAX_BODY_SIZE};" in text
        for line in text.splitlines():
            if "client_max_body_size" not in line or line.strip().startswith("#"):
                continue
            assert "${NGINX_CLIENT_MAX_BODY_SIZE}" in line, line

    def test_nginx_service_feeds_the_size_bound_key(self) -> None:
        """The nginx service declares the environment key that fills the template.

        Asserted against the parsed ``services.nginx.environment`` mapping, so the
        effective key the service feeds the template is what is checked. The value
        carries the ``${NGINX_CLIENT_MAX_BODY_SIZE:-<default>}`` interpolation
        with a non-empty default, so the key always resolves at container start.
        """
        service = _service("base", "nginx")
        environment = service.get("environment", {})
        assert "NGINX_CLIENT_MAX_BODY_SIZE" in environment
        value = environment["NGINX_CLIENT_MAX_BODY_SIZE"]
        assert value.startswith("${NGINX_CLIENT_MAX_BODY_SIZE:-"), value
        assert value.endswith("}"), value
        # The default is non-empty, so the rendered ceiling is never blank.
        assert value[len("${NGINX_CLIENT_MAX_BODY_SIZE:-") : -1], value

    def test_render_script_substitution_list_is_explicit(self) -> None:
        """AZ-14: the render script must not run a bare ``envsubst``.

        Intentionally source-text: the substitution list is a property of the
        entrypoint script that only takes effect inside a running container. A
        bare ``envsubst`` with no variable list substitutes *every* ``$VAR``, which
        would blank nginx's own runtime variables (``$uri``, ``$status``,
        ``$remote_addr``, ...) in the ``log_format`` and every other directive that
        uses them -- a log format that renders blank fields and looks fine. The
        substitution list must name exactly the template placeholder, so nginx
        variables survive rendering verbatim.
        """
        script = (self._docker_dir() / "nginx" / "entrypoint-render.sh").read_text(
            encoding="utf-8"
        )
        placeholders = (
            "${NGINX_CLIENT_MAX_BODY_SIZE}",
            "${NGINX_TLS_CERTIFICATE}",
            "${NGINX_TLS_CERTIFICATE_KEY}",
            "${NGINX_PUBLIC_HOST}",
        )
        # The only envsubst invocation is the explicit-list form and it must name
        # every declared placeholder (OPS-019 adds the TLS and public-host ones).
        assert "envsubst '" in script
        for line in script.splitlines():
            if "envsubst" not in line or line.strip().startswith("#"):
                continue
            assert "envsubst '" in line, line
            for placeholder in placeholders:
                assert placeholder in line, (line, placeholder)

    def test_access_log_format_redacts_the_query_string(self) -> None:
        """AZ-14: a ``log_format`` exists, is attached, and logs ``$uri`` only.

        Intentionally source-text: the log format's effect is only observable in a
        running nginx. ``$request_uri`` carries the query string, where a
        ``filters=`` payload can hold user-supplied filter values. The format must
        use ``$uri`` (path only) and must not use ``$request_uri``. The
        ``$request_uri`` prohibition is scoped to the ``log_format`` body:
        ``$request_uri`` is legitimate in the plaintext HTTP->HTTPS redirect
        (OPS-019) because it preserves the original path and query for the
        client, and a redirect target never enters the access log.
        """
        text = self._template_text()
        assert "log_format" in text
        # Attached to the access log by name.
        assert "access_log /dev/stdout mkobi_redacted;" in text
        # The format logs the path only, and its body names no query-bearing
        # variable. ``$uri`` (via the redaction map) is present; ``$request_uri``
        # is not.
        assert "$uri" in text
        format_body = re.search(
            r"log_format\s+mkobi_redacted\s+(?P<body>.*?);", text, re.DOTALL
        )
        assert format_body is not None
        body = format_body.group("body")
        assert "$loggable_uri" in body
        assert "$request_uri" not in body, body
        for line in text.splitlines():
            if "access_log" not in line or line.strip().startswith("#"):
                continue
            # Every active access_log line names the redacting format.
            assert "mkobi_redacted" in line, line


class TestEdgeNoNewPrivileges:
    """OPS-027: the edge carries the guard its siblings do.

    ``app``, ``rq-worker`` and ``migrate`` each declare
    ``security_opt: [no-new-privileges:true]``; ``nginx`` was excluded on the
    false claim that the option crashes the official image. ``no_new_privs``
    denies privilege *gained* through ``execve`` of a setuid binary; it does not
    deny nginx's root master calling ``setuid()`` to drop to the ``nginx`` user,
    so the option is safe under the shipped posture.

    The capability posture is deliberately *not* widened here: the edge binds
    port 80, so ``cap_drop: ALL`` would need ``CAP_NET_BIND_SERVICE`` and is a
    separate decision.
    """

    def test_edge_runs_with_no_new_privileges(self) -> None:
        """The base nginx service declares the privilege-escalation guard.

        Asserted against the parsed ``services.nginx`` mapping so the effective
        posture is what is checked, not a whitespace-sensitive text slice.
        """
        service = _service("base", "nginx")
        assert "no-new-privileges:true" in service.get("security_opt", [])


class TestEdgeNetworkForwardedTrust:
    """OPS-020: forwarded-header trust is tied to nginx on a dedicated bridge.

    The risk this pins: ``FORWARDED_ALLOW_IPS`` used to trust the whole
    ``default`` subnet (``172.21.0.0/16``), so any container on that network
    could present a forged ``X-Forwarded-For`` and uvicorn would believe it. The
    fix gives nginx a fixed address on a separate ``edge`` bridge and has the app
    trust exactly that one address, so the trusted peer is named rather than
    inferred from a broad subnet. The compose files are parsed so the assertions
    read the values the stack resolves, and the two sides are asserted to be the
    same expression so they cannot drift.
    """

    @staticmethod
    def _edge_network() -> dict:
        """Return the parsed top-level ``networks.edge`` mapping."""
        return _load_compose("base")["networks"]["edge"]

    def test_edge_network_declares_bridge_and_explicit_subnet(self) -> None:
        """``edge`` is a bridge with one ipam subnet derived from ``EDGE_SUBNET``."""
        edge = self._edge_network()
        assert edge.get("driver") == "bridge"
        ipam = edge.get("ipam", {})
        config = ipam.get("config", [])
        assert len(config) == 1, config
        subnet = _interpolation_default(config[0]["subnet"])
        assert subnet == "172.30.0.0/24"

    def test_default_network_is_unchanged(self) -> None:
        """``default`` keeps its bridge driver and gains no fixed subnet here."""
        default = _load_compose("base")["networks"]["default"]
        assert default.get("driver") == "bridge"
        assert "ipam" not in default

    def test_nginx_has_static_edge_address_inside_the_subnet(self) -> None:
        """nginx's fixed address is declared and falls inside the edge subnet."""
        networks = _service("base", "nginx").get("networks") or {}
        edge = networks.get("edge") or {}
        address = _interpolation_default(edge.get("ipv4_address", ""))
        assert address == "172.30.0.10"
        subnet = _interpolation_default(
            self._edge_network()["ipam"]["config"][0]["subnet"]
        )
        assert ipaddress.ip_address(address) in ipaddress.ip_network(subnet)

    def test_app_forwarded_allow_ips_is_the_nginx_edge_address(self) -> None:
        """The app trusts exactly nginx's edge address, from the same expression."""
        app_environment = _service("base", "app")["environment"]
        nginx_edge = _service("base", "nginx")["networks"]["edge"]
        assert app_environment["FORWARDED_ALLOW_IPS"] == nginx_edge["ipv4_address"]
        # The broad subnet default is gone; trust names one peer, not a /16.
        assert "*" not in app_environment["FORWARDED_ALLOW_IPS"]

    def test_only_app_and_nginx_join_edge(self) -> None:
        """No unrelated service joins the trust bridge."""
        services = _load_compose("base")["services"]
        on_edge = {
            name
            for name, service in services.items()
            if "edge" in (service.get("networks") or {})
        }
        assert on_edge == {"app", "nginx"}, on_edge
        for utility in ("db", "redis", "rq-worker", "migrate"):
            networks = services[utility].get("networks") or {}
            assert "edge" not in networks, utility

    def test_nginx_is_edge_only_and_app_keeps_default(self) -> None:
        """nginx egresses only over ``edge``; app keeps ``default`` and joins ``edge``.

        OPS-020: nginx used to be attached to both ``default`` and ``edge``.
        Docker DNS then returned the app's address on both networks and nginx
        round-robined its upstream connections, so about half of the proxied
        requests reached the app over ``default`` with nginx's ``default`` source
        address -- which is not in ``FORWARDED_ALLOW_IPS`` -- and client
        attribution became intermittent. nginx must therefore have exactly one
        network, so its egress source is deterministic.
        """
        nginx_networks = _service("base", "nginx").get("networks") or {}
        app_networks = _service("base", "app").get("networks") or {}

        assert set(nginx_networks) == {"edge"}, nginx_networks
        assert set(app_networks) == {"default", "edge"}, app_networks

    def test_nginx_single_network_makes_the_egress_source_deterministic(self) -> None:
        """One network means one source address the app can trust consistently.

        With a single network attached there is exactly one route to ``app``, so
        every proxied request reaches the app from nginx's fixed ``edge``
        address. A second network would reintroduce the round-robin egress that
        made trust intermittent.
        """
        networks = _service("base", "nginx").get("networks") or {}
        assert len(networks) == 1, networks
        assert "edge" in networks, networks

    def test_dev_override_keeps_loopback_and_stays_off_edge(self) -> None:
        """Development trusts only loopback and joins no edge network."""
        environment = _service("override", "app")["environment"]
        assert environment["FORWARDED_ALLOW_IPS"] == "127.0.0.1"
        networks = _service("override", "app").get("networks") or {}
        assert "edge" not in networks
        assert "default" in networks


class TestDevPublishedPortsBindLoopback:
    """Every dev-published host port is bound to the IPv4 loopback.

    On Windows ``localhost`` resolves to ``::1`` first, and an any-address
    publish spec makes Docker Desktop create a ``wslrelay.exe`` listener on
    ``[::1]`` that wins over the IPv4 loopback listener; that relay
    intermittently stalls reused HTTP keep-alive connections, so Chrome aborts
    Vite module fetches. A loopback bind leaves only the IPv4 listener and
    ``localhost`` falls back to ``127.0.0.1`` reliably.
    """

    def test_every_override_published_port_is_loopback_bound(self) -> None:
        services = _load_compose("override")["services"]
        published = {
            name: service["ports"]
            for name, service in services.items()
            if service.get("ports")
        }
        assert published == {
            "frontend": ["127.0.0.1:${FRONTEND_HOST_PORT:-5173}:5173"],
            "app": ["127.0.0.1:${APP_HOST_PORT:-8010}:8000"],
            "db": ["127.0.0.1:${DEV_DB_HOST_PORT:-15432}:5432"],
        }, published
        for name, specs in published.items():
            for spec in specs:
                assert str(spec).startswith("127.0.0.1:"), (name, spec)


class TestLogsRetentionDefaultHasOneSource:
    """The processing-log retention default is declared exactly once.

    ``Settings.logs_retention_days`` and ``DatabaseStarterConfig``'s constructor
    default describe the same setting. They historically carried two literals
    (90 and 30) that could drift apart the moment anyone constructed the starter
    directly. This pins agreement between the two *live* defaults rather than any
    literal, so it fails on drift even if both were edited to the same wrong
    number independently.
    """

    def test_starter_and_settings_defaults_agree(self) -> None:
        import inspect

        from mkobi.db.starter import DatabaseStarterConfig

        settings_default = Settings.model_fields["logs_retention_days"].default
        starter_default = (
            inspect
            .signature(DatabaseStarterConfig)
            .parameters["logs_retention_days"]
            .default
        )
        assert starter_default == settings_default

    def test_both_defaults_resolve_to_the_single_shared_constant(self) -> None:
        import inspect

        from mkobi.config import LOGS_RETENTION_DAYS_DEFAULT
        from mkobi.db.starter import DatabaseStarterConfig

        assert Settings.model_fields["logs_retention_days"].default == (
            LOGS_RETENTION_DAYS_DEFAULT
        )
        assert (
            inspect
            .signature(DatabaseStarterConfig)
            .parameters["logs_retention_days"]
            .default
            == LOGS_RETENTION_DAYS_DEFAULT
        )


class TestManagedBatchSettings(TestSettingsBase):
    """Managed limits are finite refusal guards independent of legacy uploads."""

    @pytest.mark.parametrize(
        "field",
        [
            "max_members",
            "max_member_compressed_bytes",
            "max_total_compressed_bytes",
            "max_member_expanded_bytes",
            "max_total_expanded_bytes",
            "max_intermediate_bytes",
            "max_aggregate_rows",
            "chunk_rows",
            "job_timeout_seconds",
            "admission_timeout_seconds",
            "execution_lease_seconds",
            "heartbeat_seconds",
            "lifetime_seconds",
            "max_attempts",
        ],
    )
    @pytest.mark.parametrize("value", [0, -1, float("inf"), float("nan")])
    def test_rejects_unbounded_or_nonpositive(self, field, value):
        from mkobi.config import ManagedBatchSettings

        with pytest.raises(ValueError):
            ManagedBatchSettings(**{field: value})

    def test_max_members_bounds_follow_the_derived_descriptor_envelope(
        self, monkeypatch
    ):
        """64 stays the default; the ceiling is the derived 657, not a literal."""
        from pydantic import ValidationError

        from mkobi.config import ManagedBatchSettings
        from mkobi.models.ingestion_admission_limits import (
            DERIVED_MAX_DESCRIPTOR_COUNT,
        )

        # The base fixture's clean_env does not cover MANAGED_BATCH__, so an
        # ambient or developer .env value would otherwise leak into this case.
        for name in [key for key in os.environ if key.startswith("MANAGED_BATCH__")]:
            monkeypatch.delenv(name, raising=False)

        assert DERIVED_MAX_DESCRIPTOR_COUNT == 657
        assert ManagedBatchSettings().max_members == 64
        assert ManagedBatchSettings(max_members=500).max_members == 500
        assert ManagedBatchSettings(max_members=657).max_members == 657

        with pytest.raises(ValidationError) as raised:
            ManagedBatchSettings(max_members=658)
        assert "657" in raised.value.errors()[0]["msg"]

        assert Settings(_env_file=None).managed_batch.max_members == 64
        monkeypatch.setenv("MANAGED_BATCH__MAX_MEMBERS", "500")
        assert Settings(_env_file=None).managed_batch.max_members == 500
        monkeypatch.setenv("MANAGED_BATCH__MAX_MEMBERS", "658")
        with pytest.raises(ValidationError):
            Settings(_env_file=None)

    @pytest.mark.parametrize(
        "values",
        [
            {"heartbeat_seconds": 120},
            {"execution_lease_seconds": 86400},
            {"admission_timeout_seconds": 86401},
            {"chunk_rows": 250001},
            {"max_member_compressed_bytes": 1024**3},
            {"max_member_expanded_bytes": 101 * 1024**2},
        ],
    )
    def test_rejects_incoherent_limits(self, values):
        from mkobi.config import ManagedBatchSettings

        with pytest.raises(ValueError):
            ManagedBatchSettings(**values)

    def test_nested_environment_override_preserves_legacy_settings(self, monkeypatch):
        from mkobi.config import Settings

        # The capacity workflow documents these names in a developer .env, so
        # isolate the case from ambient capacity: only the deadline is pinned.
        # Without this, a configured shell or a padded .env makes the legacy
        # default assertions below fail on the developer's machine.
        for key in (
            "MANAGED_BATCH__MAX_MEMBERS",
            "MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES",
            "MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES",
            "MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES",
            "MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES",
            "MANAGED_BATCH__MAX_INTERMEDIATE_BYTES",
            "MANAGED_BATCH__MAX_AGGREGATE_ROWS",
            "MANAGED_BATCH__CHUNK_ROWS",
        ):
            monkeypatch.delenv(key, raising=False)
        monkeypatch.setenv("MANAGED_BATCH__JOB_TIMEOUT_SECONDS", "600")
        # _env_file=None keeps a repository .env out of the test as well.
        settings = Settings(_env_file=None)
        assert settings.managed_batch.job_timeout_seconds == 600
        assert settings.upload.max_file_size_mb == 100
        assert settings.managed_batch.max_members == 64
        assert settings.managed_batch.max_total_expanded_bytes == 100 * 1024**2

    def test_expanded_boundary_matches_the_shared_loader_ceiling(self):
        """The managed member bound is the loader's inclusive 1 GiB value."""
        from mkobi.config import ManagedBatchSettings
        from mkobi.models.data import LoaderConfig
        from mkobi.models.enums import CsvLoaderLimit

        ceiling = CsvLoaderLimit.MAX_FILE_BYTES
        assert ceiling == 1073741824
        batch = ManagedBatchSettings(
            max_member_expanded_bytes=ceiling,
            max_total_expanded_bytes=5 * 1024**3,
        )
        loader = LoaderConfig(max_file_size=ceiling)
        effective = LoaderConfig(
            max_file_size=min(
                batch.max_member_expanded_bytes, batch.max_total_expanded_bytes
            )
        )
        assert batch.max_member_expanded_bytes == loader.max_file_size
        assert effective.max_file_size == ceiling

    def test_one_byte_over_the_shared_ceiling_is_refused_by_both_models(self):
        from pydantic import ValidationError

        from mkobi.config import ManagedBatchSettings
        from mkobi.models.data import LoaderConfig
        from mkobi.models.enums import CsvLoaderLimit

        over = CsvLoaderLimit.MAX_FILE_BYTES + 1
        with pytest.raises(ValidationError) as loader_error:
            LoaderConfig(max_file_size=over)
        assert loader_error.value.errors()[0]["type"] == "less_than_equal"

        with pytest.raises(ValidationError) as managed_error:
            ManagedBatchSettings(
                max_member_expanded_bytes=over,
                max_total_expanded_bytes=5 * 1024**3,
            )
        error = managed_error.value.errors()[0]
        assert error["type"] == "less_than_equal"
        # Directly constructing the nested model has no parent path prefix;
        # the Settings-level test below pins ("managed_batch", ...).
        assert error["loc"] == ("max_member_expanded_bytes",)

    def test_settings_refuses_env_member_expanded_above_the_loader_ceiling(
        self, monkeypatch
    ):
        """A coherent total is mandatory: the upper bound, not coherence, refuses."""
        from pydantic import ValidationError

        from mkobi.config import Settings
        from mkobi.models.enums import CsvLoaderLimit

        for key in (
            "MANAGED_BATCH__MAX_MEMBERS",
            "MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES",
            "MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES",
            "MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES",
            "MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES",
            "MANAGED_BATCH__MAX_INTERMEDIATE_BYTES",
            "MANAGED_BATCH__MAX_AGGREGATE_ROWS",
            "MANAGED_BATCH__CHUNK_ROWS",
            "MANAGED_BATCH__JOB_TIMEOUT_SECONDS",
        ):
            monkeypatch.delenv(key, raising=False)
        monkeypatch.setenv(
            "MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES",
            str(CsvLoaderLimit.MAX_FILE_BYTES + 1),
        )
        monkeypatch.setenv("MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES", str(5 * 1024**3))

        with pytest.raises(ValidationError) as raised:
            Settings(_env_file=None)
        error = raised.value.errors()[0]
        assert error["type"] == "less_than_equal"
        assert error["loc"] == ("managed_batch", "max_member_expanded_bytes")

    def test_approved_and_default_envelopes_fit_the_loader_ceiling(self):
        from mkobi.config import ManagedBatchSettings
        from mkobi.models.enums import CsvLoaderLimit

        approved = ManagedBatchSettings(
            max_member_expanded_bytes=256 * 1024**2,
            max_total_expanded_bytes=5 * 1024**3,
        )
        defaults = ManagedBatchSettings()
        assert approved.max_member_expanded_bytes == 268435456
        assert defaults.max_member_expanded_bytes == 100 * 1024**2
        # Only the per-member field is bounded; the approved total is larger.
        assert approved.max_total_expanded_bytes > CsvLoaderLimit.MAX_FILE_BYTES

    def test_resolved_defaults_are_positive_and_cross_field_coherent(self):
        """The shipped refusal limits are the table production actually runs.

        ``test_rejects_incoherent_limits`` proves that *invalid* overrides are
        refused, but nothing asserts that the resolved defaults still satisfy the
        same relations. If a default drifted into incoherence the validator would
        reject it at construction, so this test pins the resolved table that
        ``Settings().managed_batch`` yields today.
        """
        from mkobi.config import Settings

        batch = Settings().managed_batch
        numeric = {
            name: value
            for name, value in batch.model_dump().items()
            if isinstance(value, int) and not isinstance(value, bool)
        }

        assert set(numeric) == set(type(batch).model_fields)
        assert all(value > 0 for value in numeric.values())

        assert batch.max_member_compressed_bytes <= batch.max_total_compressed_bytes
        assert batch.max_member_expanded_bytes <= batch.max_total_expanded_bytes
        assert batch.chunk_rows < batch.max_aggregate_rows
        assert batch.db_lock_timeout_seconds <= batch.db_statement_timeout_seconds
        assert batch.heartbeat_seconds < batch.execution_lease_seconds
        assert batch.execution_lease_seconds < batch.lifetime_seconds
        assert (
            max(batch.db_statement_timeout_seconds, batch.heartbeat_seconds)
            + batch.lease_safety_margin_seconds
            < batch.execution_lease_seconds
        )
        assert batch.admission_timeout_seconds <= batch.lifetime_seconds


@pytest.mark.parametrize(
    "field",
    [
        "db_statement_timeout_seconds",
        "db_lock_timeout_seconds",
        "lease_safety_margin_seconds",
        "reconciliation_page_size",
        "recovery_candidates_per_tick",
        "cleanup_candidates_per_tick",
        "cleanup_entries_per_pass",
        "cleanup_pass_seconds",
    ],
)
@pytest.mark.parametrize("value", [0, -1, float("inf"), float("nan")])
def test_managed_batch_lifecycle_bounds_are_positive_and_finite(field, value):
    from mkobi.config import ManagedBatchSettings

    with pytest.raises(ValueError):
        ManagedBatchSettings(**{field: value})


@pytest.mark.parametrize(
    "values",
    [
        {"db_lock_timeout_seconds": 31},
        {"db_statement_timeout_seconds": 110},
        {"heartbeat_seconds": 110},
    ],
)
def test_managed_batch_timeouts_leave_live_lease_safety_margin(values):
    from mkobi.config import ManagedBatchSettings

    with pytest.raises(ValueError):
        ManagedBatchSettings(**values)


class TestQueueSettings(TestSettingsBase):
    """Admission-pressure controls for the single shared queue."""

    def test_shipped_defaults_and_the_derived_relation(self, monkeypatch):
        _clear_ambient_settings_env(monkeypatch)
        settings = Settings(_env_file=None)

        assert settings.queue.waiting_budget_seconds == 3600
        assert settings.queue.permit_ttl_seconds == 60
        assert settings.queue.retry_after_seconds == 30
        # The derived depth the shipped defaults produce.
        assert settings.managed_batch.job_timeout_seconds == 900
        assert (
            settings.queue.waiting_budget_seconds
            // (settings.managed_batch.job_timeout_seconds)
            == 4
        )
        # The published retry interval leaves at least three retries inside the
        # managed admission window (120 >= 3 * 30).
        assert (
            settings.managed_batch.admission_timeout_seconds
            >= 3 * settings.queue.retry_after_seconds
        )

    def test_retry_after_beyond_the_admission_window_is_refused(self, monkeypatch):
        _clear_ambient_settings_env(monkeypatch)
        monkeypatch.setenv("QUEUE__RETRY_AFTER_SECONDS", "41")
        with pytest.raises(ValueError):
            Settings(_env_file=None)

    @pytest.mark.parametrize(
        "field", ["waiting_budget_seconds", "permit_ttl_seconds", "retry_after_seconds"]
    )
    @pytest.mark.parametrize("value", [0, -1, float("inf"), float("nan")])
    def test_rejects_unbounded_or_nonpositive(self, field, value):
        from mkobi.config import QueueSettings

        with pytest.raises(ValueError):
            QueueSettings(**{field: value})

    def test_catalog_records_the_new_fields_with_truthful_consumers(self):
        generator = _load_catalog_generator()
        catalog = generator.build_catalog()
        records = {item["concept"]: item for item in catalog["settings"]}

        budget = records["queue.waiting_budget_seconds"]
        assert budget["consumers"] == ["core/task_queue.py", "queue_exporter.py"]
        assert budget["dependencies"] == ["managed_batch.job_timeout_seconds"]
        assert set(budget["compose"]["services"]) == {
            "app",
            "rq-worker",
            "queue-metrics",
        }

        permit = records["queue.permit_ttl_seconds"]
        assert permit["consumers"] == ["core/task_queue.py"]
        assert set(permit["compose"]["services"]) == {"app", "rq-worker"}

        retry = records["queue.retry_after_seconds"]
        assert retry["consumers"] == ["core/task_queue.py"]
        assert retry["dependencies"] == ["managed_batch.admission_timeout_seconds"]
        assert set(retry["compose"]["services"]) == {"app", "rq-worker"}


class TestOperationalSettingValidation(TestSettingsBase):
    """Startup refusals for operational settings (plan 81, task 226).

    Every case constructs the real ``Settings`` with isolated ENV values:
    ``_env_file=None`` skips the ``.env``/secret files and
    ``_clear_ambient_settings_env`` removes the recognised prefixes, which now
    include ``MANAGED_BATCH__`` (the base fixture's ``clean_env`` restores that
    prefix after every test as well).
    """

    @staticmethod
    def _settings_with(
        monkeypatch: pytest.MonkeyPatch, values: dict[str, str]
    ) -> Settings:
        """Construct ``Settings`` from exactly ``values`` plus code defaults."""
        _clear_ambient_settings_env(monkeypatch)
        for name, value in values.items():
            monkeypatch.setenv(name, value)
        return Settings(_env_file=None)

    # --- legacy upload size within the shared loader limit -----------------

    @pytest.mark.parametrize("value", ["0", "-1", "1025", "4096"])
    def test_upload_size_outside_the_loader_bound_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, value: str
    ):
        """The derived bytes may never exceed ``CsvLoaderLimit.MAX_FILE_BYTES``."""
        from pydantic import ValidationError

        from mkobi.models.enums import CsvLoaderLimit

        with pytest.raises(ValidationError) as raised:
            self._settings_with(monkeypatch, {"UPLOAD__MAX_FILE_SIZE_MB": value})
        message = _validation_msg(raised)
        assert "UPLOAD__MAX_FILE_SIZE_MB" in message
        assert str(CsvLoaderLimit.MAX_FILE_BYTES) in message

    def test_upload_size_exact_bound_is_the_loader_limit(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        """The inclusive boundary is exactly the loader ceiling, in bytes."""
        from mkobi.config import MAX_UPLOAD_SIZE_MB
        from mkobi.models.data import LoaderConfig
        from mkobi.models.enums import CsvLoaderLimit

        settings = self._settings_with(
            monkeypatch, {"UPLOAD__MAX_FILE_SIZE_MB": str(MAX_UPLOAD_SIZE_MB)}
        )

        assert MAX_UPLOAD_SIZE_MB == CsvLoaderLimit.MAX_FILE_BYTES // (1024 * 1024)
        assert settings.max_file_size == CsvLoaderLimit.MAX_FILE_BYTES
        loader = LoaderConfig(max_file_size=settings.max_file_size)
        assert loader.max_file_size == CsvLoaderLimit.MAX_FILE_BYTES

    def test_upload_size_valid_custom_value_is_accepted(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        settings = self._settings_with(monkeypatch, {"UPLOAD__MAX_FILE_SIZE_MB": "200"})
        assert settings.upload.max_file_size_mb == 200
        assert settings.max_file_size == 200 * 1024 * 1024

    def test_upload_size_default_is_unchanged(self, monkeypatch: pytest.MonkeyPatch):
        assert self._settings_with(monkeypatch, {}).upload.max_file_size_mb == 100

    # --- database lock timeout --------------------------------------------

    @pytest.mark.parametrize("value", ["-1", "-180000"])
    def test_negative_database_lock_timeout_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, value: str
    ):
        from pydantic import ValidationError

        with pytest.raises(ValidationError) as raised:
            self._settings_with(monkeypatch, {"DATABASE__LOCK_TIMEOUT_MS": value})
        error = raised.value.errors()[0]
        assert error["loc"] == ("database", "lock_timeout_ms")

    def test_zero_database_lock_timeout_stays_legal_and_reads_as_unbounded(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        """``0`` is documented behaviour globally; only the rebuild refuses it."""
        settings = self._settings_with(monkeypatch, {"DATABASE__LOCK_TIMEOUT_MS": "0"})

        assert settings.database.lock_timeout_ms == 0
        assert settings.database.has_finite_lock_wait is False

    def test_positive_database_lock_timeout_is_finite(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        one_millisecond = self._settings_with(
            monkeypatch, {"DATABASE__LOCK_TIMEOUT_MS": "1"}
        )
        assert one_millisecond.database.lock_timeout_ms == 1
        assert one_millisecond.database.has_finite_lock_wait is True

        default = self._settings_with(monkeypatch, {})
        assert default.database.lock_timeout_ms == 180_000
        assert default.database.has_finite_lock_wait is True

    # --- execution window vs. batch lifetime ------------------------------

    @pytest.mark.parametrize(
        "values",
        [
            {"MANAGED_BATCH__JOB_TIMEOUT_SECONDS": "86400"},
            {"MANAGED_BATCH__JOB_TIMEOUT_SECONDS": "90000"},
            {
                "MANAGED_BATCH__JOB_TIMEOUT_SECONDS": "600",
                "MANAGED_BATCH__LIFETIME_SECONDS": "600",
            },
        ],
    )
    def test_execution_window_meeting_the_lifetime_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, values: dict[str, str]
    ):
        from pydantic import ValidationError

        with pytest.raises(ValidationError) as raised:
            self._settings_with(monkeypatch, values)
        assert "Job timeout must be shorter than lifetime" in _validation_msg(raised)

    def test_execution_window_below_the_lifetime_is_accepted(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        settings = self._settings_with(
            monkeypatch,
            {
                "MANAGED_BATCH__JOB_TIMEOUT_SECONDS": "599",
                "MANAGED_BATCH__LIFETIME_SECONDS": "600",
            },
        )
        assert settings.managed_batch.job_timeout_seconds == 599
        assert settings.managed_batch.lifetime_seconds == 600

    # --- the presets that must keep passing -------------------------------

    def test_shipped_default_preset_satisfies_every_new_relation(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        settings = self._settings_with(monkeypatch, {})

        assert settings.managed_batch.job_timeout_seconds == 900
        assert (
            settings.managed_batch.job_timeout_seconds
            < settings.managed_batch.lifetime_seconds
        )
        assert settings.upload.max_file_size_mb == 100
        assert settings.database.has_finite_lock_wait is True

    def test_b07_approved_preset_satisfies_every_new_relation(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        """The frozen approved B07 envelope constructs unchanged.

        The approved values come from the render suite's single definition of
        them, so this cannot drift from the values the B07 overlay ships.
        """
        from tests.test_managed_import_env import _APPROVED, _settings_from_values

        _clear_ambient_settings_env(monkeypatch)
        settings = _settings_from_values(monkeypatch, _APPROVED)
        batch = settings.managed_batch

        assert batch.max_members == 35
        assert batch.job_timeout_seconds == 2400
        assert batch.job_timeout_seconds < batch.lifetime_seconds
        assert settings.upload.max_file_size_mb == 100
        assert settings.database.has_finite_lock_wait is True


# --- configuration catalog (task 229) ---------------------------------------

_CATALOG_GENERATOR = _REPO_ROOT / ".ai" / "tools" / "generate_config_catalog.py"
_CATALOG_JSON = _REPO_ROOT / ".ai" / "context" / "config-catalog.json"
_REFERENCE_DOC = _REPO_ROOT / "docs" / "99-reference" / "configuration-reference.md"
_CONFIGURATION_DOC = _REPO_ROOT / "docs" / "06-backend" / "configuration.md"
_DEPLOYMENT_COMPOSE_FILES = (
    _DOCKER_DIR / "docker-compose.yml",
    _DOCKER_DIR / "docker-compose.override.yml",
    _DOCKER_DIR / "docker-compose.b07.override.yml",
)


def _load_catalog_generator() -> types.ModuleType:
    """Load the tracked catalog generator from ``.ai/tools`` in-process."""
    spec = importlib.util.spec_from_file_location(
        "generate_config_catalog", _CATALOG_GENERATOR
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load the catalog generator at {_CATALOG_GENERATOR}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _generated_block(text: str, name: str) -> str:
    """Return the body between one pair of generated-block markers."""
    match = re.search(
        rf"<!-- BEGIN GENERATED: {name} -->\n(.*?)<!-- END GENERATED: {name} -->",
        text,
        re.S,
    )
    assert match is not None, f"generated block {name} is missing"
    return match.group(1)


def _deployment_forwarded_keys() -> set[str]:
    """Return the ENV keys the deployment Compose files project into a service."""
    keys: set[str] = set()
    for path in _DEPLOYMENT_COMPOSE_FILES:
        document = _compose_document(path) or {}
        for service in (document.get("services") or {}).values():
            environment = service.get("environment") or {}
            if isinstance(environment, list):
                keys.update(entry.split("=", 1)[0] for entry in environment)
            else:
                keys.update(environment)
    return keys


class TestConfigurationCatalogArtifacts:
    """The generated catalog and its maintained blocks agree with the owners."""

    def test_committed_artifacts_are_current(self) -> None:
        """``--check`` succeeds against the committed catalog and documents."""
        generator = _load_catalog_generator()

        assert generator.main(["--check"]) == 0, (
            "the committed configuration catalog is out of date; regenerate with "
            "'uv run --no-sync python .ai/tools/generate_config_catalog.py'"
        )

    def test_dashboard_chart_ceiling_is_catalogued_and_projected(self) -> None:
        """The chart ceiling is catalogued with its consumers and projection."""
        generator = _load_catalog_generator()
        catalog = generator.build_catalog()
        record = next(
            item
            for item in catalog["settings"]
            if item["concept"] == "data.max_graphs_per_dashboard"
        )

        assert record["env"] == "DATA__MAX_GRAPHS_PER_DASHBOARD"
        assert record["default"] == 50
        assert record["constraints"] == {"ge": 1}
        assert record["restart"] == "service"
        assert record["compose"]["services"] == ["app"]
        assert set(record["dependencies"]) == {
            "data.max_rows_per_graph",
            "data.max_rows_total",
        }
        assert record["consumers"] == [
            "api/routes/data.py",
            "services/graph_service.py",
            "services/dashboard_package_service.py",
        ]

        # The row-cap consumer lists gain the route additively; the managed-query
        # service stays a real consumer.
        for concept in ("data.max_rows_per_graph", "data.max_rows_total"):
            consumers = next(
                item["consumers"]
                for item in catalog["settings"]
                if item["concept"] == concept
            )
            assert "api/routes/data.py" in consumers
            assert "services/dashboard_query_service.py" in consumers

        from mkobi.config import DataSettings

        assert DataSettings().max_graphs_per_dashboard == 50

    def test_check_mode_fails_on_drift_and_writes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A mutated generated row is reported and left exactly as it was.

        The mutation happens in a disposable copy of the artifacts, so the
        repository tree is never touched by this test.
        """
        generator = _load_catalog_generator()
        docs_root = tmp_path / "docs"
        catalog_path = tmp_path / "context" / "config-catalog.json"
        for relative in (
            "06-backend/configuration.md",
            "99-reference/configuration-reference.md",
        ):
            target = docs_root / "docs" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                (_REPO_ROOT / "docs" / relative).read_text(encoding="utf-8"),
                encoding="utf-8",
            )
        catalog_path.parent.mkdir(parents=True, exist_ok=True)
        catalog_path.write_text(
            _CATALOG_JSON.read_text(encoding="utf-8"), encoding="utf-8"
        )

        reference = docs_root / "docs" / "99-reference" / "configuration-reference.md"
        mutated = reference.read_text(encoding="utf-8").replace(
            "| `managed_batch.max_members` | `MANAGED_BATCH__MAX_MEMBERS` | operational "
            "| integer | count | `64` |",
            "| `managed_batch.max_members` | `MANAGED_BATCH__MAX_MEMBERS` | operational "
            "| integer | count | `65` |",
        )
        reference.write_text(mutated, encoding="utf-8")
        before = hashlib.sha256(reference.read_bytes()).hexdigest()

        exit_code = generator.main([
            "--check",
            "--catalog",
            str(catalog_path),
            "--docs-root",
            str(docs_root),
        ])

        assert exit_code == 1, "drift in a generated block must fail the check"
        assert hashlib.sha256(reference.read_bytes()).hexdigest() == before, (
            "--check must not rewrite a drifting document"
        )

    def test_two_generations_under_different_ambient_env_are_identical(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Ambient configuration cannot leak into the catalog.

        ``Settings()`` is never constructed by the generator, so variables that
        would change every resolved value leave the artifact byte-identical.
        Both write-mode generations target a disposable copy of the maintained
        documents, and the real repository documents are asserted unchanged.
        """
        generator = _load_catalog_generator()
        docs_root = tmp_path / "docs"
        for relative in (
            "06-backend/configuration.md",
            "99-reference/configuration-reference.md",
        ):
            target = docs_root / "docs" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                (_REPO_ROOT / "docs" / relative).read_text(encoding="utf-8"),
                encoding="utf-8",
            )
        reference_before = hashlib.sha256(_REFERENCE_DOC.read_bytes()).hexdigest()
        configuration_before = hashlib.sha256(
            _CONFIGURATION_DOC.read_bytes()
        ).hexdigest()

        monkeypatch.setenv("SOURCE_DATE_EPOCH", "1780000000")
        first = tmp_path / "first.json"
        second = tmp_path / "second.json"

        monkeypatch.setenv("APP__NAME", "another-name")
        monkeypatch.setenv("MANAGED_BATCH__MAX_MEMBERS", "500")
        monkeypatch.setenv("DATABASE__PASSWORD", "ambient-secret-one")
        assert (
            generator.main([
                "--catalog",
                str(first),
                "--docs-root",
                str(docs_root),
            ])
            == 0
        )

        monkeypatch.delenv("APP__NAME")
        monkeypatch.delenv("MANAGED_BATCH__MAX_MEMBERS")
        monkeypatch.delenv("DATABASE__PASSWORD")
        monkeypatch.setenv("JWT__SECRET_KEY", "x" * 40)
        monkeypatch.setenv("DATA__MAX_ROWS_TOTAL", "123")
        assert (
            generator.main([
                "--catalog",
                str(second),
                "--docs-root",
                str(docs_root),
            ])
            == 0
        )

        assert first.read_bytes() == second.read_bytes()
        ambient = first.read_text(encoding="utf-8")
        assert "ambient-secret-one" not in ambient
        assert "another-name" not in ambient
        assert hashlib.sha256(_REFERENCE_DOC.read_bytes()).hexdigest() == (
            reference_before
        ), "write-mode generation must not touch the repository reference document"
        assert hashlib.sha256(_CONFIGURATION_DOC.read_bytes()).hexdigest() == (
            configuration_before
        ), "write-mode generation must not touch the repository configuration document"

    def test_known_defaults_and_derived_formulas_are_recorded(self) -> None:
        """Defaults come from the field; derived values carry a formula only."""
        catalog = json.loads(_CATALOG_JSON.read_text(encoding="utf-8"))
        records = {record["concept"]: record for record in catalog["settings"]}

        assert records["managed_batch.max_members"]["default"] == 64
        assert records["managed_batch.max_members"]["valid_range"] == "1..657"
        assert records["database.lock_timeout_ms"]["default"] == 180000
        assert records["upload.max_file_size_mb"]["default"] == 100
        assert records["app.version"]["default_kind"] == "derived"
        assert records["app.version"]["default"] is None
        assert records["app.version"]["default_expression"] == "distribution_version()"
        assert records["upload.temp_dir"]["default_kind"] == "derived"

        derived = {entry["concept"]: entry for entry in catalog["derived"]}
        assert derived["Settings.max_file_size"]["formula"] == (
            "upload.max_file_size_mb * 1024 * 1024"
        )
        assert "104857600" not in json.dumps(derived)
        for entry in catalog["derived"]:
            assert isinstance(getattr(Settings, entry["source_property"]), property)

    def test_override_provenance_is_recorded(self) -> None:
        """The loader channels, the YAML document and Compose are attributed."""
        catalog = json.loads(_CATALOG_JSON.read_text(encoding="utf-8"))
        records = {record["concept"]: record for record in catalog["settings"]}

        assert records["database.password"]["sources"] == [
            "environment",
            "docker_secret_file",
            ".env",
            "constructor",
            "code_default",
        ]
        assert records["managed_batch.max_members"]["sources"] == [
            "environment",
            ".env",
            "constructor",
            "code_default",
        ]
        assert records["managed_batch.max_members"]["compose"]["services"] == [
            "app",
            "rq-worker",
        ]
        # The packaged document is comment-only after task 227: no YAML channel.
        assert all("yaml" not in record["sources"] for record in catalog["settings"])

    def test_secret_defaults_are_redacted(self) -> None:
        """No credential default reaches the catalog or a generated block."""
        catalog = json.loads(_CATALOG_JSON.read_text(encoding="utf-8"))
        records = {record["concept"]: record for record in catalog["settings"]}

        for concept in (
            "database.password",
            "database.admin_password",
            "jwt.secret_key",
            "redis.password",
            "admin_password",
            "admin_username",
        ):
            assert records[concept]["default"] == "[redacted]", concept
            assert records[concept]["default_kind"] == "redacted", concept

        rendered = (
            json.dumps(catalog)
            + _generated_block(
                _REFERENCE_DOC.read_text(encoding="utf-8"), "configuration-catalog"
            )
            + _generated_block(
                _CONFIGURATION_DOC.read_text(encoding="utf-8"),
                "configuration-deployment-matrix",
            )
        )
        for leaked in (
            "CHANGE_ME_ADMIN_PASSWORD",
            "dev-secret-key-for-local-development",
            "change_me_use_openssl_rand_hex_32",
        ):
            assert leaked not in rendered, leaked

    def test_every_settings_field_is_represented(self) -> None:
        """Every leaf setting is in the catalog; every group is recorded."""
        generator = _load_catalog_generator()
        catalog = generator.build_catalog()
        represented = {record["concept"] for record in catalog["settings"]}
        groups = {record["group"] for record in catalog["groups"]}

        missing: list[str] = []

        def walk(model: type, prefix: tuple[str, ...]) -> None:
            for name, field in model.model_fields.items():
                concept = ".".join((*prefix, name))
                annotation = field.annotation
                if isinstance(annotation, type) and hasattr(annotation, "model_fields"):
                    if concept not in groups:
                        missing.append(concept)
                    walk(annotation, (*prefix, name))
                elif concept not in represented:
                    missing.append(concept)

        walk(Settings, ())

        assert missing == [], f"settings absent from the catalog: {missing}"

    def test_documented_exclusions_still_resolve(self) -> None:
        """Every exclusion names a tracked source that still carries the concept."""
        catalog = json.loads(_CATALOG_JSON.read_text(encoding="utf-8"))
        assert catalog["exclusions"], "the reviewed exclusions must not be empty"

        classes = {entry["classification"] for entry in catalog["exclusions"]}
        assert {
            "internal",
            "derived",
            "contract",
            "design",
            "infrastructure",
        } <= classes

        for entry in catalog["exclusions"]:
            source = _REPO_ROOT / entry["source"]
            if not source.is_file():
                # The test-app container does not mount frontend/ (no
                # node_modules), so a design-token source is only checked where
                # the checkout carries it. The host lane enforces the file and
                # symbol; the container lane still enforces the entry's class.
                assert not (_REPO_ROOT / "frontend").is_dir(), (
                    f"{entry['concept']}: source {source} is missing from a full "
                    "checkout"
                )
                assert entry["classification"] == "design"
                continue
            assert entry["symbol"] in source.read_text(encoding="utf-8"), (
                f"{entry['concept']}: symbol {entry['symbol']!r} no longer appears "
                f"in {entry['source']}"
            )

    def test_metadata_is_declared_at_the_owners(self) -> None:
        """The owning models carry the metadata the catalog reads."""
        metadata_key = config_module.SETTING_METADATA_KEY

        for model in (
            config_module.Settings,
            config_module.ManagedBatchSettings,
            config_module.DatabaseSettings,
            config_module.DataSettings,
            config_module.UploadSettings,
        ):
            group = model.model_config.get("json_schema_extra", {}).get(metadata_key)
            assert group, f"{model.__name__} declares no group metadata"

        max_members = config_module.ManagedBatchSettings.model_fields["max_members"]
        field_metadata = max_members.json_schema_extra[metadata_key]
        assert field_metadata["visibility"] == "public"
        assert field_metadata["dependencies"] == (
            "models.ingestion_admission_limits.DERIVED_MAX_DESCRIPTOR_COUNT",
        )

        password = config_module.DatabaseSettings.model_fields["password"]
        assert password.json_schema_extra[metadata_key]["classification"] == "secret"

        assert len(config_module.DERIVED_SETTINGS) == 8
        assert all(entry["formula"] for entry in config_module.DERIVED_SETTINGS)

    def test_charts_group_is_reserved_and_unused(self) -> None:
        """CFG-205: the charts group is reserved/unused compatibility data.

        Every ``charts`` group and setting is flagged reserved and has no
        runtime consumer, so the generated catalog no longer presents the
        ``CHARTS__*`` names as live operator controls.
        """
        catalog = json.loads(_CATALOG_JSON.read_text(encoding="utf-8"))

        groups = {record["group"]: record for record in catalog["groups"]}
        charts_groups = [
            name for name in groups if name == "charts" or name.startswith("charts.")
        ]
        assert charts_groups, "the charts group must remain in the catalog"
        for name in charts_groups:
            assert groups[name].get("reserved") is True, name

        records = {record["concept"]: record for record in catalog["settings"]}
        charts_records = [
            concept for concept in records if concept.startswith("charts.")
        ]
        assert charts_records, "the legacy charts settings must remain addressable"
        for concept in charts_records:
            assert records[concept].get("reserved") is True, concept
            assert records[concept]["consumers"] == [], concept

        reference = _REFERENCE_DOC.read_text(encoding="utf-8")
        assert "design (reserved, unused)" in reference

    def test_restart_metadata_agrees_with_the_compose_projection(self) -> None:
        """A projected key needs a service recreation; an unprojected one does not."""
        generator = _load_catalog_generator()
        catalog = generator.build_catalog()
        forwarded = _deployment_forwarded_keys()

        for record in catalog["settings"]:
            if record["env"] in forwarded:
                assert record["restart"] == "service", record["concept"]
            else:
                assert record["restart"] == "process", record["concept"]

    def test_the_legacy_delivery_cohort_reaches_the_app_service(self) -> None:
        """The cohort key is delivered to the process that runs the reconciler.

        ``docker/docker-compose.yml`` declares no ``env_file``; its explicit
        passthroughs are the only path from an operator's ``.env`` into a
        container. The reconciler that reads this setting runs inside ``app``, so
        an unforwarded key would leave automatic settlement permanently disabled
        however carefully it was configured. The generated deployment matrix and
        catalog must show the same delivery.
        """
        compose = _compose_document(_DOCKER_DIR / "docker-compose.yml") or {}
        services = compose.get("services") or {}

        app_environment = services["app"]["environment"]
        assert app_environment["UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT"] == (
            "${UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT:-}"
        ), "the empty default is what keeps an unset key disabled"

        # rq-worker never sweeps, so a claim that it receives the key would be
        # false; the matrix below must agree.
        assert (
            "UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT"
            not in services["rq-worker"]["environment"]
        )

        matrix = _CONFIGURATION_DOC.read_text(encoding="utf-8")
        assert (
            "| `UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT` | "
            "`upload.legacy_delivery_cohort_started_at` | `null` | timestamp | "
            "service | app |"
        ) in matrix

        catalog = json.loads(_CATALOG_JSON.read_text(encoding="utf-8"))
        record = {entry["concept"]: entry for entry in catalog["settings"]}[
            "upload.legacy_delivery_cohort_started_at"
        ]
        assert record["compose"]["services"] == ["app"]
        assert record["restart"] == "service"


# --- standalone configuration and contract checks (task 231) ----------------

_CONFIG_CHECK = _REPO_ROOT / ".ai" / "tools" / "config_check.py"

_CONFIG_CHECK_FIXTURE_FILES = (
    ".ai/context/config-catalog.json",
    ".ai/context/openapi.json",
    "docs/06-backend/configuration.md",
    "docs/99-reference/configuration-reference.md",
    "docker/docker-compose.yml",
    "src/mkobi/app.py",
    "src/mkobi/models/ingestion_batch.py",
    "frontend/src/app/routes.tsx",
)

_CONFIG_CHECK_FIXTURE_DIRECTORIES = (
    "src/mkobi",
    "src/mkobi/models",
    "docs/06-backend",
    "docs/99-reference",
    "docker",
    ".ai/context",
    "frontend/src/app",
    "frontend/src/shared/api/generated",
    "frontend/src/features/upload/model",
)

_CONFIG_CHECK_EXPECTED_EXPORTS = frozenset({
    "DASHBOARD_DESCRIPTION_MAX_LENGTH",
    "DASHBOARD_NAME_MIN_LENGTH",
    "DASHBOARD_NAME_MAX_LENGTH",
    "MANAGED_OPTION_PAGE_LIMIT_MIN",
    "MANAGED_OPTION_PAGE_LIMIT_MAX",
    "MANAGED_OPTION_PAGE_LIMIT_DEFAULT",
    "MANAGED_MAX_SELECTION_VALUES",
    "MANAGED_MAX_VALUE_LENGTH",
    "PASSWORD_POLICY",
})

# The formatter may wrap the module-level SPA fallback literal across several
# lines, so the fixture rewrites match the whole assignment rather than one
# line's exact spelling.
_SPA_SEGMENTS_ASSIGNMENT = re.compile(
    r"^SPA_TOP_LEVEL_SEGMENTS(?::[^=\n]+)?\s*=\s*frozenset\(\{.*?\}\)",
    re.DOTALL | re.MULTILINE,
)


def _load_config_check() -> types.ModuleType:
    """Load the tracked configuration/contract checker from ``.ai/tools``."""
    spec = importlib.util.spec_from_file_location("config_check", _CONFIG_CHECK)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load the config checker at {_CONFIG_CHECK}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_generated_modules(directory: Path, expected: dict) -> None:
    """Write the two generated modules a complete fixture needs.

    A checkout without ``frontend/`` cannot copy the committed modules. The
    fixture is then written from the current OpenAPI artifact through the
    checker's own projection parser, and the expected export set is asserted so
    an empty projection cannot make the fixture vacuous. A tree that carries
    ``frontend/`` always copies the real committed modules.
    """
    assert set(expected) == _CONFIG_CHECK_EXPECTED_EXPORTS, expected
    password = expected["PASSWORD_POLICY"]
    constraints = "\n".join([
        "/**",
        " * This file was generated by frontend/scripts/generate-api-types.mjs from",
        " * .ai/context/openapi.json.",
        " * Do not make direct changes to the file.",
        " */",
        "",
        "export interface PasswordPolicy {",
        "  readonly minLength: number;",
        "  readonly maxBytes: number;",
        "  readonly requiresAsciiLetter: boolean;",
        "  readonly requiresDecimalDigit: boolean;",
        "}",
        "",
        f"export const DASHBOARD_DESCRIPTION_MAX_LENGTH = "
        f"{expected['DASHBOARD_DESCRIPTION_MAX_LENGTH']};",
        "",
        f"export const DASHBOARD_NAME_MIN_LENGTH = "
        f"{expected['DASHBOARD_NAME_MIN_LENGTH']};",
        f"export const DASHBOARD_NAME_MAX_LENGTH = "
        f"{expected['DASHBOARD_NAME_MAX_LENGTH']};",
        "",
        "export const PASSWORD_POLICY: PasswordPolicy = {",
        f"  minLength: {password['minLength']},",
        f"  maxBytes: {password['maxBytes']},",
        f"  requiresAsciiLetter: {str(password['requiresAsciiLetter']).lower()},",
        f"  requiresDecimalDigit: {str(password['requiresDecimalDigit']).lower()},",
        "};",
        "",
        f"export const MANAGED_OPTION_PAGE_LIMIT_MIN = "
        f"{expected['MANAGED_OPTION_PAGE_LIMIT_MIN']};",
        f"export const MANAGED_OPTION_PAGE_LIMIT_MAX = "
        f"{expected['MANAGED_OPTION_PAGE_LIMIT_MAX']};",
        f"export const MANAGED_OPTION_PAGE_LIMIT_DEFAULT = "
        f"{expected['MANAGED_OPTION_PAGE_LIMIT_DEFAULT']};",
        f"export const MANAGED_MAX_SELECTION_VALUES = "
        f"{expected['MANAGED_MAX_SELECTION_VALUES']};",
        f"export const MANAGED_MAX_VALUE_LENGTH = "
        f"{expected['MANAGED_MAX_VALUE_LENGTH']};",
        "",
    ])
    (directory / "constraints.ts").write_text(constraints, encoding="utf-8")
    (directory / "api.ts").write_text(
        "\n".join([
            "/**",
            " * This file was auto-generated by openapi-typescript.",
            " * Do not make direct changes to the file.",
            " */",
            "",
            "export interface paths {}",
            "",
        ]),
        encoding="utf-8",
    )


def _build_offline_fixture(tmp_path: Path) -> Path:
    """Create a complete checkout-like tree for the offline lane.

    Tracked artifacts are copied from this checkout. Only the two generated
    TypeScript modules and the upload sources are synthesised when the running
    tree does not carry ``frontend/`` (the ``test-app`` image).
    """
    root = tmp_path / "checkout"
    for relative in _CONFIG_CHECK_FIXTURE_DIRECTORIES:
        (root / relative).mkdir(parents=True, exist_ok=True)
    for relative in _CONFIG_CHECK_FIXTURE_FILES:
        shutil.copy2(_REPO_ROOT / relative, root / relative)

    generated = root / "frontend" / "src" / "shared" / "api" / "generated"
    committed_generated = (
        _REPO_ROOT / "frontend" / "src" / "shared" / "api" / "generated"
    )
    if committed_generated.is_dir():
        for name in ("api.ts", "constraints.ts"):
            shutil.copy2(committed_generated / name, generated / name)
    else:
        module = _load_config_check()
        document = json.loads(
            (root / ".ai/context/openapi.json").read_text(encoding="utf-8")
        )
        expected, problems = module.projected_values(document)
        assert problems == [], problems
        _write_generated_modules(generated, expected)

    upload = root / "frontend" / "src" / "features" / "upload"
    committed_upload = _REPO_ROOT / "frontend" / "src" / "features" / "upload"
    if committed_upload.is_dir():
        shutil.copytree(committed_upload, upload, dirs_exist_ok=True)
    else:
        (upload / "model").mkdir(parents=True, exist_ok=True)
        (upload / "model" / "cleanPolicy.ts").write_text(
            "export const MAX_BATCH_FILENAME_LENGTH = 255\n", encoding="utf-8"
        )
    return root


def _tree_digests(root: Path) -> dict:
    """Return a SHA-256 per file under ``root``."""
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _rejecting_runner(calls: list) -> Callable[..., tuple]:
    """Return a process runner that records calls and refuses to execute one."""

    def runner(argv, **_kwargs):
        calls.append(list(argv))
        raise AssertionError(f"the offline lane must not run a process: {argv}")

    return runner


def _catalog_runner(
    calls: list, *, result: tuple[int, str, str] = (0, "current\n", "")
) -> Callable[..., tuple]:
    """Return a runner that records calls and reports the catalog generator's result."""

    def runner(argv, **_kwargs):
        calls.append(list(argv))
        return result

    return runner


def _recording_runner(module: types.ModuleType, calls: list) -> Callable[..., tuple]:
    """Return a runner that records every process and then really starts it."""

    def runner(argv, **kwargs):
        calls.append(list(argv))
        return module._default_process_runner(argv, **kwargs)

    return runner


def _catalog_generator_invocation(calls: list) -> list:
    """Assert the lane started exactly the host catalog generator, then return it."""
    expected = [
        sys.executable,
        str(_CONFIG_CHECK.parent / "generate_config_catalog.py"),
    ]
    assert len(calls) == 1, f"the offline lane started {len(calls)} processes: {calls}"
    assert calls[0][:2] == expected, calls[0]
    return calls[0]


def _build_contracts_fixture(tmp_path: Path) -> Path:
    """Create the two stub inputs the contracts lane checks for existence."""
    root = tmp_path / "contracts"
    (root / "docker").mkdir(parents=True)
    (root / "docker" / "docker-compose.test.yml").write_text(
        "services: {}\n", encoding="utf-8"
    )
    (root / "frontend" / "scripts").mkdir(parents=True)
    (root / "frontend" / "scripts" / "generate-api-types.mjs").write_text(
        "// fixture stub; the fake runner inspects the argv only\n", encoding="utf-8"
    )
    return root


class TestConfigCheckLanes:
    """Lane behaviour: drift is non-zero, unavailable never reports clean."""

    def test_offline_passes_with_only_the_catalog_generator_process(
        self, tmp_path: Path
    ) -> None:
        """The offline lane starts exactly one process: the catalog generator.

        The whole process inventory is observed through the injected runner, so
        a reintroduced Docker, Node or second Python invocation would show up.
        """
        module = _load_config_check()
        root = _build_offline_fixture(tmp_path)
        calls: list = []

        exit_code = module.main(
            ["--offline"],
            process_runner=_catalog_runner(calls),
            repo_root=root,
        )

        assert exit_code == 0
        invocation = _catalog_generator_invocation(calls)
        assert invocation[2] == "--check"
        assert Path(invocation[invocation.index("--docs-root") + 1]) == root.resolve()

    def test_offline_reports_catalog_drift_as_a_finding(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        """A generator that completed and found drift stays a finding."""
        module = _load_config_check()
        root = _build_offline_fixture(tmp_path)
        drift = (
            "Configuration catalog is out of date:\n  config-catalog.json: concept x"
        )

        exit_code = module.main(
            ["--offline"],
            process_runner=_catalog_runner([], result=(1, "", drift)),
            repo_root=root,
        )

        assert exit_code == 1
        assert "[fail] offline.catalog" in capsys.readouterr().out

    def test_offline_reports_a_crashed_catalog_generator_as_unavailable(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        """A generator that never reached its diagnostics is ``2``, not drift."""
        module = _load_config_check()
        root = _build_offline_fixture(tmp_path)
        traceback = (
            "Traceback (most recent call last):\n"
            '  File "generate_config_catalog.py", line 1, in <module>\n'
            "ModuleNotFoundError: No module named 'pydantic_settings'\n"
        )

        exit_code = module.main(
            ["--offline"],
            process_runner=_catalog_runner([], result=(1, "", traceback)),
            repo_root=root,
        )

        assert exit_code == 2
        out = capsys.readouterr().out
        assert "[unavailable] offline.catalog" in out
        assert "ModuleNotFoundError" in out

    def test_offline_fails_on_projection_drift_and_writes_nothing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        """A removed projected export is a finding and the tree stays unchanged."""
        module = _load_config_check()
        root = _build_offline_fixture(tmp_path)
        target = (
            root
            / "frontend"
            / "src"
            / "shared"
            / "api"
            / "generated"
            / "constraints.ts"
        )
        target.write_text(
            target.read_text(encoding="utf-8").replace(
                "export const MANAGED_MAX_VALUE_LENGTH = 256;\n", ""
            ),
            encoding="utf-8",
        )
        before = _tree_digests(root)

        exit_code = module.main(
            ["--offline"],
            process_runner=_catalog_runner([]),
            repo_root=root,
        )

        assert exit_code == 1
        assert "MANAGED_MAX_VALUE_LENGTH" in capsys.readouterr().out
        assert _tree_digests(root) == before, "the offline lane must write nothing"

    def test_offline_reports_a_removed_managed_batch_projection(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        """A consumer that stops forwarding one key is a finding naming it."""
        module = _load_config_check()
        root = _build_offline_fixture(tmp_path)
        compose = root / "docker" / "docker-compose.yml"
        text = compose.read_text(encoding="utf-8")
        dropped = (
            "      MANAGED_BATCH__LEASE_SAFETY_MARGIN_SECONDS: "
            '"${MANAGED_BATCH__LEASE_SAFETY_MARGIN_SECONDS:-10}"\n'
        )
        assert dropped in text
        compose.write_text(text.replace(dropped, "", 1), encoding="utf-8")

        exit_code = module.main(
            ["--offline"],
            process_runner=_catalog_runner([]),
            repo_root=root,
        )

        output = capsys.readouterr().out
        assert exit_code == 1
        assert "app: MANAGED_BATCH__LEASE_SAFETY_MARGIN_SECONDS" in output

    @pytest.mark.parametrize(
        ("snippet", "marker"),
        [
            ("export const MAX_BATCH_MEMBERS = 64\n", "MAX_BATCH_MEMBERS"),
            ("const ADMISSION_BUDGET_MS = 110_000\n", "admission-budget"),
            ('const copy = "maximum 100 MB"\n', "size-copy"),
        ],
    )
    def test_offline_reports_a_restored_hardcoded_ui_limit(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture,
        snippet: str,
        marker: str,
    ) -> None:
        """Each known hardcoded UI policy copy fails with an actionable message."""
        module = _load_config_check()
        root = _build_offline_fixture(tmp_path)
        (
            root / "frontend" / "src" / "features" / "upload" / "model" / "hardcoded.ts"
        ).write_text(snippet, encoding="utf-8")

        exit_code = module.main(
            ["--offline"],
            process_runner=_catalog_runner([]),
            repo_root=root,
        )

        output = capsys.readouterr().out
        assert exit_code == 1
        assert marker in output
        assert "hardcoded.ts:1" in output

    def test_offline_reports_a_static_batch_max_items(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        """A static ``maxItems`` on the batch DTOs is a finding."""
        module = _load_config_check()
        root = _build_offline_fixture(tmp_path)
        dto = root / "src" / "mkobi" / "models" / "ingestion_batch.py"
        text = dto.read_text(encoding="utf-8")
        static = "members: tuple[BatchInput, ...] = Field(min_length=1)"
        assert static in text
        dto.write_text(
            text.replace(static, f"{static[:-1]}, max_length=64)", 1),
            encoding="utf-8",
        )

        exit_code = module.main(
            ["--offline"],
            process_runner=_catalog_runner([]),
            repo_root=root,
        )

        output = capsys.readouterr().out
        assert exit_code == 1
        assert "max_length" in output

    def test_offline_route_parity_agrees_and_starts_one_process(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        """The fixture copy of the route source agrees with the fallback vocabulary.

        The check is pure Python: the recorded process inventory is still
        exactly the host catalog generator.
        """
        module = _load_config_check()
        root = _build_offline_fixture(tmp_path)
        calls: list = []

        exit_code = module.main(
            ["--offline"],
            process_runner=_catalog_runner(calls),
            repo_root=root,
        )

        assert exit_code == 0
        _catalog_generator_invocation(calls)
        assert "[pass] offline.spa-route-segments" in capsys.readouterr().out

    def test_offline_route_parity_reports_a_frontend_only_route(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        """A declared route the server fallback omits is a finding naming it."""
        module = _load_config_check()
        root = _build_offline_fixture(tmp_path)
        routes = root / "frontend" / "src" / "app" / "routes.tsx"
        text = routes.read_text(encoding="utf-8")
        anchor = '<Route path="/" element={<RootRedirect />} />'
        assert anchor in text
        routes.write_text(
            text.replace(
                anchor,
                '<Route path="/billing" element={<NotFound />} />\n          ' + anchor,
                1,
            ),
            encoding="utf-8",
        )

        exit_code = module.main(
            ["--offline"],
            process_runner=_catalog_runner([]),
            repo_root=root,
        )

        output = capsys.readouterr().out
        assert exit_code == 1
        assert "[fail] offline.spa-route-segments" in output
        assert "missing from the SPA fallback: billing" in output

    def test_offline_route_parity_reports_a_server_only_segment(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        """A fallback segment no route declares is a finding naming it."""
        module = _load_config_check()
        root = _build_offline_fixture(tmp_path)
        app_module = root / "src" / "mkobi" / "app.py"
        text = app_module.read_text(encoding="utf-8")
        # Match the whole assignment: the formatter may wrap the literal.
        matches = list(_SPA_SEGMENTS_ASSIGNMENT.finditer(text))
        assert len(matches) == 1, "the fallback vocabulary is not one assignment"
        match = matches[0]
        body = match.group(0)[: -len("})")].rstrip()
        extension = body if body.endswith(",") else f"{body},"
        rewritten = f'{extension}\n    "reports",\n}})'
        assert '"reports"' in rewritten
        app_module.write_text(
            text[: match.start()] + rewritten + text[match.end() :],
            encoding="utf-8",
        )
        assert "reports" in app_module.read_text(encoding="utf-8")

        exit_code = module.main(
            ["--offline"],
            process_runner=_catalog_runner([]),
            repo_root=root,
        )

        output = capsys.readouterr().out
        assert exit_code == 1
        assert "[fail] offline.spa-route-segments" in output
        assert "in the SPA fallback but not declared by AppRoutes: reports" in output

    def test_offline_route_parity_refuses_a_path_expression(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        """A computed route path cannot be classified, so it fails closed."""
        module = _load_config_check()
        root = _build_offline_fixture(tmp_path)
        routes = root / "frontend" / "src" / "app" / "routes.tsx"
        text = routes.read_text(encoding="utf-8")
        assert 'path="/dashboards"' in text
        routes.write_text(
            text.replace('path="/dashboards"', "path={dashboardPath}", 1),
            encoding="utf-8",
        )

        exit_code = module.main(
            ["--offline"],
            process_runner=_catalog_runner([]),
            repo_root=root,
        )

        output = capsys.readouterr().out
        assert exit_code == 1
        assert "[fail] offline.spa-route-segments" in output
        assert "path={dashboardPath}" in output

    def test_offline_route_parity_reads_a_plain_assignment(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        """A plain ``NAME = frozenset({...})`` binding is read like the annotation."""
        module = _load_config_check()
        root = _build_offline_fixture(tmp_path)
        app_module = root / "src" / "mkobi" / "app.py"
        annotated = "SPA_TOP_LEVEL_SEGMENTS: Final[frozenset[str]] = frozenset("
        text = app_module.read_text(encoding="utf-8")
        assert annotated in text
        app_module.write_text(
            text.replace(annotated, "SPA_TOP_LEVEL_SEGMENTS = frozenset(", 1),
            encoding="utf-8",
        )

        exit_code = module.main(
            ["--offline"],
            process_runner=_catalog_runner([]),
            repo_root=root,
        )

        assert exit_code == 0
        assert "[pass] offline.spa-route-segments" in capsys.readouterr().out

    def test_offline_route_parity_refuses_a_non_literal_constant(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        """A constant bound to a name instead of a literal is a finding."""
        module = _load_config_check()
        root = _build_offline_fixture(tmp_path)
        app_module = root / "src" / "mkobi" / "app.py"
        text = app_module.read_text(encoding="utf-8")
        # Replace the whole assignment: the formatter may wrap the literal.
        matches = list(_SPA_SEGMENTS_ASSIGNMENT.finditer(text))
        assert len(matches) == 1, "the fallback vocabulary is not one assignment"
        match = matches[0]
        rewritten = "SPA_TOP_LEVEL_SEGMENTS = ROUTE_SEGMENTS"
        app_module.write_text(
            text[: match.start()] + rewritten + text[match.end() :],
            encoding="utf-8",
        )
        assert rewritten in app_module.read_text(encoding="utf-8")

        exit_code = module.main(
            ["--offline"],
            process_runner=_catalog_runner([]),
            repo_root=root,
        )

        output = capsys.readouterr().out
        assert exit_code == 1
        assert "[fail] offline.spa-route-segments" in output
        assert "the value is not a literal" in output

    def test_offline_route_parity_without_the_route_module_is_unavailable(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        """A missing route source is ``2``: an unperformed check is never clean."""
        module = _load_config_check()
        root = _build_offline_fixture(tmp_path)
        (root / "frontend" / "src" / "app" / "routes.tsx").unlink()

        exit_code = module.main(
            ["--offline"],
            process_runner=_catalog_runner([]),
            repo_root=root,
        )

        output = capsys.readouterr().out
        assert exit_code == 2
        assert "[unavailable] offline.spa-route-segments" in output
        assert "frontend/src/app/routes.tsx" in output

    def test_offline_without_a_full_checkout_is_unavailable(
        self, tmp_path: Path
    ) -> None:
        """A partial checkout is ``2``: the lane never reports clean after skipping."""
        module = _load_config_check()
        root = _build_offline_fixture(tmp_path)
        shutil.rmtree(root / "frontend")
        calls: list = []

        exit_code = module.main(
            ["--offline"],
            process_runner=_rejecting_runner(calls),
            repo_root=root,
        )

        assert exit_code == 2
        assert calls == [], "a partial checkout must not start the catalog generator"

    def test_offline_on_the_real_checkout_succeeds(self) -> None:
        """The host lane passes against the committed tree with no Docker call.

        The runner executes for real but records every process, so the asserted
        inventory is the lane's actual behaviour, not a stub's.
        """
        if not (_REPO_ROOT / "frontend").is_dir():
            pytest.skip(
                "this checkout carries no frontend/ tree, so the committed route "
                "source cannot be read; the offline lane is proven on the host"
            )
        module = _load_config_check()
        calls: list = []

        exit_code = module.main(
            ["--offline"],
            process_runner=_recording_runner(module, calls),
            repo_root=_REPO_ROOT,
        )

        assert exit_code == 0
        invocation = _catalog_generator_invocation(calls)
        assert invocation[2] == "--check"

    def test_contracts_without_docker_is_unavailable(self, tmp_path: Path) -> None:
        """A missing engine is ``2`` and no further step is attempted."""
        module = _load_config_check()
        root = _build_contracts_fixture(tmp_path)
        calls: list = []

        def runner(argv, **_kwargs):
            calls.append(list(argv))
            return 1, "", "Cannot connect to the Docker daemon"

        exit_code = module.main(["--contracts"], process_runner=runner, repo_root=root)

        assert exit_code == 2
        assert len(calls) == 1
        assert calls[0][:2] == ["docker", "info"]

    def test_contracts_aggregates_a_stale_artifact_as_a_finding(
        self, tmp_path: Path
    ) -> None:
        """Drift in either step is ``1``; a skipped step is never a pass."""
        module = _load_config_check()
        root = _build_contracts_fixture(tmp_path)

        def runner(argv, **_kwargs):
            if argv[:2] == ["docker", "info"]:
                return 0, "29.9.2", ""
            if "compose" in argv:
                return (
                    1,
                    "",
                    "OpenAPI document is out of date: .ai/context/openapi.json",
                )
            return 0, "Generated API contract is current: constraints.ts", ""

        assert module.main(["--contracts"], process_runner=runner, repo_root=root) == 1

    def test_contracts_reports_an_unavailable_node_toolchain(
        self, tmp_path: Path
    ) -> None:
        """An unreachable Node toolchain is ``2``, not a silent clean result."""
        module = _load_config_check()
        root = _build_contracts_fixture(tmp_path)

        def runner(argv, **_kwargs):
            if argv[:2] == ["docker", "info"]:
                return 0, "29.9.2", ""
            if "compose" in argv:
                return 0, "OpenAPI document is current", ""
            return 1, "", "Cannot find package 'openapi-typescript'"

        assert module.main(["--contracts"], process_runner=runner, repo_root=root) == 2

    def test_contracts_passes_only_when_both_steps_are_current(
        self, tmp_path: Path
    ) -> None:
        """Both required steps reporting current is the only clean path."""
        module = _load_config_check()
        root = _build_contracts_fixture(tmp_path)

        def runner(argv, **_kwargs):
            if argv[:2] == ["docker", "info"]:
                return 0, "29.9.2", ""
            if "compose" in argv:
                return 0, "OpenAPI document is current: .ai/context/openapi.json", ""
            return 0, "Generated API contract is current: constraints.ts", ""

        assert module.main(["--contracts"], process_runner=runner, repo_root=root) == 0

    def test_conflicting_or_missing_lanes_are_a_usage_error(self) -> None:
        """Neither lane, or both, is ``3``."""
        module = _load_config_check()

        assert module.main([]) == 3
        assert module.main(["--offline", "--contracts"]) == 3


class TestConfigCheckMakefileEntry:
    """The entry point is standalone; the aggregate composition is untouched."""

    @staticmethod
    def _makefile_text() -> str:
        return (_REPO_ROOT / "Makefile.ps1").read_text(encoding="utf-8")

    def test_config_check_is_a_standalone_target(self) -> None:
        """``config-check`` dispatches to its own wrapper and never needs .env."""
        makefile = self._makefile_text()
        assert "'config-check'     { Invoke-ConfigCheck -Argv $Rest }" in makefile
        body = _function_body(makefile, "Invoke-ConfigCheck")
        assert "config_check.py" in body
        assert "verify_deployment_config.py" in body
        assert "--guarded" in body
        assert "uv run --no-sync python" in body
        assert "docker" not in body.lower()

    def test_aggregate_check_composition_is_unchanged(self) -> None:
        """``Invoke-Check`` keeps exactly its six deliberate gates.

        ``Invoke-FeBuild`` belongs here: it is the production frontend build
        (TypeScript and Vite), so a break only that build sees fails the local
        aggregate exactly as it fails CI.
        """
        body = _function_body(self._makefile_text(), "Invoke-Check")
        invocations = [
            line.strip()
            for line in body.splitlines()
            if line.strip().startswith("Invoke-")
        ]
        assert invocations == [
            "Invoke-Lint",
            "Invoke-Typecheck",
            "Invoke-FeLint",
            "Invoke-FeTest",
            "Invoke-FeBuild",
            "Invoke-MigrationCheck -PrepareWorktree:$Stack.Isolated",
        ]
        assert "config-check" not in body


class TestQueueMetricsExporterService:
    """OPS-025: the queue exporter is internal-only and reuses the app image.

    The assertions read the parsed base service, so a comment cannot satisfy
    them. The service must publish no host port, must not join the ``edge``
    trust bridge, and must run the exporter module with the broker settings the
    producer and worker use.
    """

    def _service(self) -> dict:
        return _service("base", "queue-metrics")

    def test_no_published_port_and_internal_network_only(self) -> None:
        service = self._service()
        assert "ports" not in service
        assert service.get("expose") == ["9101"]
        networks = service.get("networks") or {}
        assert "edge" not in networks
        assert "default" in networks

    def test_reuses_the_app_image_and_runs_the_exporter_module(self) -> None:
        service = self._service()
        assert service.get("image") == "mkobi/app:${IMAGE_TAG:-local}"
        command = " ".join(service.get("command", []))
        assert "mkobi.queue_exporter" in command

    def test_uses_the_producer_broker_settings(self) -> None:
        environment = self._service().get("environment", {})
        assert environment["REDIS__HOST"] == "redis"
        assert environment["REDIS__PORT"] == "6379"
        assert environment["REDIS__DB"] == "0"

    def test_carries_the_hardened_boundary_and_production_profile(self) -> None:
        service = self._service()
        assert service.get("profiles") == ["production"]
        assert service.get("read_only") is True
        assert service.get("cap_drop") == ["ALL"]
        assert "no-new-privileges:true" in service.get("security_opt", [])

    def test_healthcheck_targets_listener_liveness_only(self) -> None:
        rendered = str(self._service().get("healthcheck", {}))
        assert "/healthz" in rendered


class TestUploadBudgetAndRotationSettings(TestSettingsBase):
    """D1/D5: the combined budget setting, derived ceilings and rotation knobs.

    The budget is one operator setting and two derived values; the per-batch
    ceiling must read the sibling ``managed_batch`` group, so the derived values
    are ``Settings`` properties, not ``UploadSettings`` fields. Rotation exposes
    the two literals that used to be hardcoded in ``build_logging_config`` and
    derives the family ceiling from them.
    """

    _GUARDED_ENVIRONMENT = {
        "DATABASE__PASSWORD": "StrongDbP@ssw0rd123!",
        "DATABASE__ADMIN_PASSWORD": "StrongAdminP@ss123!",
        "JWT__SECRET_KEY": "strong-jwt-secret-key-32-characters-long!",
        "ADMIN_USERNAME": "prodadmin@example.com",
        "ADMIN_PASSWORD": "StrongP@ss1",
        "CORS_ORIGINS": '["https://service.example.com"]',
        "UPLOAD__DATA_VOLUME_RESERVE_BYTES": "4294967296",
    }

    def test_budget_defaults_and_derived_ceiling(self, monkeypatch):
        """The 50 GiB default and the additive per-batch ceiling are recorded."""
        monkeypatch.setenv("ENV", "test")
        monkeypatch.delenv("UPLOAD__DATA_VOLUME_BUDGET_BYTES", raising=False)
        for name in (
            "MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES",
            "MANAGED_BATCH__MAX_INTERMEDIATE_BYTES",
            "MANAGED_BATCH__MAX_ATTEMPTS",
        ):
            monkeypatch.delenv(name, raising=False)

        settings = Settings(_env_file=None)

        assert settings.upload.data_volume_budget_bytes == 53_687_091_200
        assert settings.per_batch_ceiling_bytes == 939_524_096
        assert settings.budget_enabled is True
        assert settings.logging.file_max_bytes == 10_485_760
        assert settings.logging.file_backup_count == 5
        assert settings.logging.file_retention_bytes == 62_914_560

    def test_b07_projection_of_the_ceiling(self, monkeypatch):
        """The ceiling is derived, so the B07 limits project without a literal."""
        monkeypatch.setenv("ENV", "test")
        monkeypatch.setenv("MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES", "402653184")
        monkeypatch.setenv("MANAGED_BATCH__MAX_INTERMEDIATE_BYTES", "2147483648")
        monkeypatch.setenv("MANAGED_BATCH__MAX_ATTEMPTS", "3")

        settings = Settings(_env_file=None)

        assert settings.per_batch_ceiling_bytes == 6_845_104_128

    def test_budget_below_one_batch_is_refused_naming_the_inputs(self, monkeypatch):
        """A budget that cannot fit one batch would deadlock its protection."""
        from pydantic import ValidationError

        monkeypatch.setenv("ENV", "test")
        monkeypatch.setenv("UPLOAD__DATA_VOLUME_BUDGET_BYTES", "939524095")

        with pytest.raises(ValidationError) as raised:
            Settings(_env_file=None)

        message = _validation_msg(raised)
        assert "UPLOAD__DATA_VOLUME_BUDGET_BYTES" in message
        assert "939524095" in message
        assert "536870912" in message
        assert "134217728" in message
        assert "3 attempts" in message
        assert "intermediate generations" in message

    def test_zero_budget_is_accepted_only_outside_a_guarded_tier(self, monkeypatch):
        """``0`` disables the budget, exactly like the reserve escape."""
        monkeypatch.setenv("ENV", "test")
        monkeypatch.setenv("UPLOAD__DATA_VOLUME_BUDGET_BYTES", "0")

        settings = Settings(_env_file=None)

        assert settings.upload.data_volume_budget_bytes == 0
        assert settings.budget_enabled is False

    @pytest.mark.parametrize("tier", ["production", "staging"])
    def test_zero_budget_is_refused_in_a_guarded_tier(self, monkeypatch, tier):
        """A deployed tier must not start with the aggregate guard switched off."""
        from pydantic import ValidationError

        monkeypatch.setenv("ENV", tier)
        for name, value in self._GUARDED_ENVIRONMENT.items():
            monkeypatch.setenv(name, value)
        monkeypatch.setenv("UPLOAD__DATA_VOLUME_BUDGET_BYTES", "0")

        with pytest.raises(ValidationError) as raised:
            Settings(_env_file=None)

        message = _validation_msg(raised)
        assert "UPLOAD__DATA_VOLUME_BUDGET_BYTES" in message
        assert "greater than 0" in message
        assert tier in message

    def test_derived_properties_are_registered_with_settings_sources(self):
        """Every new derived value names a real ``Settings`` property."""
        concepts = {entry["concept"]: entry for entry in config_module.DERIVED_SETTINGS}

        for concept in (
            "Settings.per_batch_ceiling_bytes",
            "Settings.budget_enabled",
            "Settings.logging.file_retention_bytes",
        ):
            assert concept in concepts
            assert isinstance(
                getattr(Settings, concepts[concept]["source_property"]), property
            )

    @pytest.mark.parametrize("service_name", ["app", "rq-worker"])
    def test_budget_key_reaches_both_deciders_with_one_default(self, service_name):
        """R14: both the API and the worker compare against one budget default."""
        environment = _service("base", service_name).get("environment") or {}

        assert environment["UPLOAD__DATA_VOLUME_BUDGET_BYTES"] == (
            "${UPLOAD__DATA_VOLUME_BUDGET_BYTES:-53687091200}"
        )

    @pytest.mark.parametrize("service_name", ["app", "rq-worker", "queue-metrics"])
    def test_rotation_keys_reach_every_logging_service(self, service_name):
        """A configured rotation shape reaches each process that logs."""
        environment = _service("base", service_name).get("environment") or {}

        assert environment["LOGGING__FILE_MAX_BYTES"] == (
            "${LOGGING__FILE_MAX_BYTES:-10485760}"
        )
        assert environment["LOGGING__FILE_BACKUP_COUNT"] == (
            "${LOGGING__FILE_BACKUP_COUNT:-5}"
        )


class TestFrontendDevWatchAndPollingPolicy:
    """The frontend dev file-synchronisation lane is pinned after the cutover.

    Native Docker Compose Watch (``develop.watch``) is the single
    file-synchronisation source: the source bind mounts are removed and narrow
    sync/rebuild rules carry the frontend tree into the container filesystem.
    The Vite polling path is removed: no polling declaration exists in the dev
    Compose environment or the dev image, ``frontend/vite.config.ts``
    ``server.watch`` declares no polling timers, and no dependency, custom sync
    mechanism or second development process is introduced.
    """

    def test_polling_path_is_removed(self) -> None:
        frontend = _service("override", "frontend")
        environment = frontend.get("environment") or {}
        assert "CHOKIDAR_USEPOLLING" not in environment
        assert "WATCHPACK_POLLING" not in environment

        dockerfile = (_DOCKER_DIR / "Dockerfile.frontend.dev").read_text(
            encoding="utf-8"
        )
        override_text = (_DOCKER_DIR / "docker-compose.override.yml").read_text(
            encoding="utf-8"
        )
        for polling_token in (
            "CHOKIDAR_USEPOLLING",
            "WATCHPACK_POLLING",
            "MKOBI_FRONTEND_CHOKIDAR_USEPOLLING",
        ):
            assert polling_token not in dockerfile
            assert polling_token not in override_text

    def test_compose_watch_rules_sync_narrow_paths_and_exclusions(self) -> None:
        frontend = _service("override", "frontend")
        watch = (frontend.get("develop") or {}).get("watch")
        assert isinstance(watch, list), "services.frontend.develop.watch is required"
        assert watch == [
            {
                "action": "sync",
                "path": "../frontend/src",
                "target": "/app/src",
                "initial_sync": True,
                "ignore": ["**/coverage/**", "**/dist/**", "**/.ai/**"],
            },
            {
                "action": "sync",
                "path": "../frontend/public",
                "target": "/app/public",
                "initial_sync": True,
                "ignore": ["**/coverage/**", "**/dist/**", "**/.ai/**"],
            },
            {
                "action": "sync",
                "path": "../frontend/index.html",
                "target": "/app/index.html",
                "initial_sync": True,
            },
            {
                "action": "sync",
                "path": "../frontend/tsconfig.app.json",
                "target": "/app/tsconfig.app.json",
                "initial_sync": True,
            },
            {
                "action": "sync",
                "path": "../frontend/tsconfig.json",
                "target": "/app/tsconfig.json",
                "initial_sync": True,
            },
            {
                "action": "sync",
                "path": "../frontend/tsconfig.node.json",
                "target": "/app/tsconfig.node.json",
                "initial_sync": True,
            },
            {
                "action": "sync+restart",
                "path": "../frontend/vite.config.ts",
                "target": "/app/vite.config.ts",
                "initial_sync": True,
            },
            {
                "action": "sync",
                "path": "../frontend/eslint.config.js",
                "target": "/app/eslint.config.js",
                "initial_sync": True,
            },
            {
                "action": "rebuild",
                "path": "../frontend/package.json",
            },
            {
                "action": "rebuild",
                "path": "../frontend/package-lock.json",
            },
        ]
        for rule in watch:
            assert rule["path"].startswith("../frontend/"), rule
            assert rule["path"] != "../frontend", rule
            for artifact in ("coverage", "dist", ".ai"):
                assert artifact not in rule["path"], rule

    def test_frontend_volumes_drop_source_mounts_and_keep_cache(self) -> None:
        frontend = _service("override", "frontend")
        assert not frontend.get("environment")
        volumes = frontend.get("volumes") or []
        assert volumes == ["frontend_vite_cache:/app/node_modules/.vite"]
        assert frontend["ports"] == ["127.0.0.1:${FRONTEND_HOST_PORT:-5173}:5173"]
        assert frontend["healthcheck"]["test"] == [
            "CMD",
            "wget",
            "-q",
            "-O",
            "/dev/null",
            "http://127.0.0.1:5173/",
        ]
        assert frontend["logging"]["options"]["max-size"] == "10m"
        assert frontend["logging"]["options"]["max-file"] == "3"

    def test_vite_watch_removes_polling_timers_and_keeps_exclusions(self) -> None:
        vite_config = _REPO_ROOT / "frontend" / "vite.config.ts"
        if not vite_config.is_file():
            pytest.skip(
                "the test-app image carries no frontend/ tree; "
                "the watch contract is asserted on the host"
            )
        text = vite_config.read_text(encoding="utf-8")
        watch = re.search(r"\bwatch\s*:\s*\{(?P<body>.*?)\}", text, re.DOTALL)
        assert watch is not None, "server.watch must be declared in vite.config.ts"
        body = watch.group("body")
        assert not re.search(r"\binterval\s*:", body), body
        assert not re.search(r"\bbinaryInterval\s*:", body), body
        assert not re.search(r"\busePolling\s*:", body), body
        ignored = re.search(r"\bignored\s*:\s*\[(?P<entries>.*?)\]", body, re.DOTALL)
        assert ignored is not None, "server.watch.ignored must be declared"
        entries = ignored.group("entries")
        for artifact in ("coverage", "dist", ".ai"):
            pattern = f"**/{artifact}/**"
            assert f"'{pattern}'" in entries or f'"{pattern}"' in entries, entries
        for required_fragment in (
            "index.html",
            "src",
            "public",
            "tsconfig",
            "vite.config.ts",
            "eslint.config.js",
            ".env",
            "package.json",
        ):
            assert required_fragment not in entries, (
                f"server.watch.ignored must not exclude {required_fragment}"
            )
        # The rest of the dev server and build/test configuration is unchanged.
        assert "host: '0.0.0.0'" in text
        assert "port: 5173" in text
        assert "target: 'http://app:8000'" in text
        assert "optimizeDeps:" in text
        assert re.search(r"\bbuild\s*:\s*\{", text) is not None
        assert re.search(r"\btest\s*:\s*\{", text) is not None

    def test_no_dependency_custom_sync_or_second_dev_process(self) -> None:
        makefile_path = _REPO_ROOT / "Makefile.ps1"
        package_path = _REPO_ROOT / "frontend" / "package.json"
        if not makefile_path.is_file() or not package_path.is_file():
            pytest.skip(
                "the test-app image carries neither Makefile.ps1 nor frontend/; "
                "the no-dependency/no-second-process contract is asserted on the host"
            )
        package = json.loads(package_path.read_text(encoding="utf-8"))
        declared = set(package.get("dependencies", {})) | set(
            package.get("devDependencies", {})
        )
        assert not declared & {
            "chokidar",
            "watchpack",
            "watchman",
            "nodemon",
            "concurrently",
        }
        assert package["scripts"]["dev"] == "vite"
        scripts_dir = _REPO_ROOT / "frontend" / "scripts"
        if scripts_dir.is_dir():
            for script in scripts_dir.iterdir():
                assert "sync" not in script.name.lower(), script.name
        makefile = makefile_path.read_text(encoding="utf-8")
        assert makefile.count("'watch', '--no-up', 'frontend'") == 1
        assert "up --remove-orphans --watch" in makefile
        lowered = makefile.lower()
        for custom_sync in ("robocopy", "rsync", "watchman", "nodemon"):
            assert custom_sync not in lowered
        wt_config = _REPO_ROOT / ".config" / "wt.toml"
        if wt_config.is_file():
            wt_text = wt_config.read_text(encoding="utf-8")
            tables = [
                line.strip()
                for line in wt_text.splitlines()
                if line.strip().startswith("[")
            ]
            assert tables == ["[pre-merge]"], wt_text
