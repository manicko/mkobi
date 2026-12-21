import functools
import importlib.metadata
import logging
import os
from collections.abc import Collection, Hashable, Mapping
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Any, ClassVar, Final, TypedDict, cast
from urllib.parse import urlparse

from platformdirs import user_data_dir
from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    PostgresDsn,
    TypeAdapter,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic.fields import FieldInfo
from pydantic_settings import BaseSettings, YamlConfigSettingsSource
from pydantic_settings.sources import PydanticBaseSettingsSource

from mkobi.models.enums import (
    CorsOriginsPlaceholder,
    CsvLoaderLimit,
    EnvironmentEnum,
    FileExtensionEnum,
)
from mkobi.models.ingestion_admission_limits import DERIVED_MAX_DESCRIPTOR_COUNT

# Installed distribution whose metadata declares the advertised application
# version. Named once so the resolver and its error message cannot disagree.
DISTRIBUTION_NAME: Final[str] = "mkobi"


@functools.cache
def distribution_version() -> str:
    """Return the version declared by the installed distribution.

    The advertised application version has exactly one source: the installed
    distribution's metadata, so the published schema document's ``info.version``
    tracks the package rather than a hand-written literal. It is resolved from
    the installed distribution named by ``DISTRIBUTION_NAME`` and memoised, so
    repeated settings construction performs one lookup.

    Returns:
        str: The distribution's declared version.

    Raises:
        RuntimeError: If the distribution is not installed, so no metadata
            exists. Raising is deliberate: a fallback literal would re-create
            the hand-written value this function exists to remove.
    """
    try:
        return importlib.metadata.version(DISTRIBUTION_NAME)
    except importlib.metadata.PackageNotFoundError as exc:
        raise RuntimeError(
            f"Distribution {DISTRIBUTION_NAME!r} is not installed, so its version "
            "cannot be resolved. Install the project (for example 'uv sync') so "
            "the advertised version has exactly one source."
        ) from exc


logger = logging.getLogger(__name__)

WEAK_USERNAMES = {"admin", "administrator", "root", "test", "user", "admin@example.com"}
WEAK_PASSWORDS = {
    "password",
    "123456",
    "admin",
    "secret",
    "test",
    "admin@example.com",
    "change_me_admin_password",
    "CHANGE_ME",
    "change_me",
    "placeholder",
    "postgres",
}

# Minimum admin password length, shared by DatabaseSettings.validate_admin_password_strength
# and Settings.validate_admin_credentials so the two guards cannot drift apart.
ADMIN_PASSWORD_MIN_LENGTH = 8

# Case-insensitive prefix that marks a shipped placeholder credential.
PLACEHOLDER_CREDENTIAL_PREFIX = "change_me"

# The account-identity predicate the login request model applies. The bootstrap
# identity is validated with this same adapter so the administrator it
# provisions is expressible at the login boundary.
_EMAIL_ADDRESS_ADAPTER: Final[TypeAdapter[EmailStr]] = TypeAdapter(EmailStr)

# Processing-log retention window in days, fixed at 90 by the Product Owner
# ruling (DP-10-7). Declared once here and imported by DatabaseStarterConfig so
# the settings field and the starter's constructor default cannot disagree.
LOGS_RETENTION_DAYS_DEFAULT: Final[int] = 90


def is_weak_credential(value: str | None, weak_values: Collection[str]) -> bool:
    """Return True when a credential is a known weak or placeholder value.

    A missing value (None) is not weak; callers guard optional fields with a
    truthiness check. Comparison is case-insensitive and exact, never substring
    based, so a legitimate value that merely contains a weak word is accepted.

    Args:
        value: The credential value to inspect, possibly None.
        weak_values: The set of known weak values to compare against.

    Returns:
        bool: True if the value is an exact, case-insensitive member of
            weak_values; False otherwise.
    """
    if value is None:
        return False
    return value.lower() in {weak.lower() for weak in weak_values}


def is_placeholder_credential(value: str | None) -> bool:
    """Return True when a credential carries the shipped placeholder prefix.

    A missing value (None) is not a placeholder. Matching is case-insensitive
    and prefix based, which is the rule that catches the CHANGE_ME_ family the
    shipped templates use but which is only an exact member for some values.

    Args:
        value: The credential value to inspect, possibly None.

    Returns:
        bool: True if the value starts with the placeholder prefix, ignoring
            case; False otherwise.
    """
    if value is None:
        return False
    return value.lower().startswith(PLACEHOLDER_CREDENTIAL_PREFIX)


def is_weak_admin_password(value: str | None) -> bool:
    """Return True when an admin password is unusable for production.

    Composite of the four production clauses: exact known-weak member,
    shipped placeholder prefix, empty or whitespace-only, and below the
    minimum length. Defined once here so the configuration validator and the
    startup-time guard in DatabaseStarter cannot drift apart. A missing value
    (None) is treated as weak, matching an empty credential.

    Args:
        value: The admin password to inspect, possibly None.

    Returns:
        bool: True if the password must be refused in production.
    """
    if value is None:
        return True
    return (
        is_weak_credential(value, WEAK_PASSWORDS)
        or is_placeholder_credential(value)
        or not value.strip()
        or len(value) < ADMIN_PASSWORD_MIN_LENGTH
    )


def is_weak_admin_username(value: str | None) -> bool:
    """Return True when an admin username is unusable for production.

    Composite of the two production clauses: exact known-weak member and
    shipped placeholder prefix or empty/whitespace. Defined once here so the
    configuration validator and the startup-time guard in DatabaseStarter
    cannot drift apart. A missing value (None) is treated as weak.

    Args:
        value: The admin username to inspect, possibly None.

    Returns:
        bool: True if the username must be refused in production.
    """
    if value is None:
        return True
    return (
        is_weak_credential(value, WEAK_USERNAMES)
        or is_placeholder_credential(value)
        or not value.strip()
    )


def is_valid_email_address(value: str | None) -> bool:
    """Return True when the value is an address the login predicate accepts.

    ``Settings.admin_username`` supplies the bootstrap account's sign-in
    identity, so it must be expressible by the same ``EmailStr`` predicate the
    JSON login request model applies. A bare username or a special-use domain
    (for example ``.local``) is refused here exactly as it would be refused by
    the login endpoint.

    Args:
        value: The candidate address, possibly None.

    Returns:
        bool: True when ``EmailStr`` accepts the value.
    """
    if not isinstance(value, str):
        return False
    try:
        _EMAIL_ADDRESS_ADAPTER.validate_python(value)
    except ValidationError:
        return False
    return True


def _set_nested_value(data: dict[str, Any], key: str, value: Any) -> None:
    """Set a nested value in a dict using __ as separator.

    Example: _set_nested_value({}, "DATABASE__PASSWORD", "secret")
             -> {"database": {"password": "secret"}}
    """
    parts = key.lower().split("__")
    current = data
    for part in parts[:-1]:
        if part not in current:
            current[part] = {}
        current = current[part]
    current[parts[-1]] = value


class SecretsFileSource(PydanticBaseSettingsSource):
    """Custom settings source for reading Docker secrets from files.

    Supports environment variables like DATABASE__PASSWORD_FILE that point to
    files containing the actual secret values (Docker secrets pattern).
    """

    def get_field_value(self, field_info: FieldInfo, field_name: str) -> Any:
        """Read secret from file for a specific field."""
        return None  # Not used - we override __call__ instead

    def __call__(self) -> dict[str, Any]:
        """Read secrets from file-based environment variables.

        Only variables whose base name is a secret-bearing field are honoured.
        A *_FILE name that resolves to an ordinary settings field is skipped
        with a warning naming the variable and the field (never the value),
        because silently ignoring it would let the field fall back to another
        source. A *_FILE name that resolves to no field at all is skipped at
        debug level.

        A recognised secret pointer that is configured but cannot supply a
        value - the file is missing, is a directory, or is otherwise
        unreadable - is reported with a warning that names the configured
        variable and the condition. The warning never carries the file
        contents or the raw path, so a provenance mistake is visible without
        exposing a secret.
        """
        result: dict[str, Any] = {}
        allowed_names = _secret_field_env_names(self.settings_cls)
        known_names = _all_field_env_names(self.settings_cls)

        # Look for environment variables ending with _FILE
        for env_var_name in list(os.environ.keys()):
            if not env_var_name.endswith("_FILE"):
                continue
            # Get the base env var name (without _FILE suffix)
            base_env_var = env_var_name[:-5]  # Remove "_FILE"
            if base_env_var.lower() not in allowed_names:
                if base_env_var.lower() in known_names:
                    # A real, addressable field that simply is not secret-bearing.
                    # Ignoring it silently would let a mis-set *_FILE fall back to
                    # another source's value, so surface the mistake by name.
                    logger.warning(
                        "Ignoring *_FILE variable %s: %s is not a secret-bearing field",
                        env_var_name,
                        base_env_var,
                    )
                else:
                    # Names nothing on Settings (for example LOGGING__LOG_FILE,
                    # which strips to logging__log: only the "_FILE" suffix is
                    # removed, so the "__" nesting separator survives and the
                    # base is not a field path). Silent at debug level.
                    logger.debug(
                        "Skipping *_FILE variable that names no settings field: %s",
                        env_var_name,
                    )
                continue

            file_path = Path(os.environ[env_var_name])
            try:
                if not file_path.exists():
                    logger.warning(
                        "Configured *_FILE variable %s names a missing file; "
                        "the secret was not loaded",
                        env_var_name,
                    )
                    continue
                if file_path.is_dir():
                    logger.warning(
                        "Configured *_FILE variable %s names a directory, so its "
                        "file is unreadable; the secret was not loaded",
                        env_var_name,
                    )
                    continue
                secret_value = file_path.read_text().strip()
            except OSError:
                logger.warning(
                    "Configured *_FILE variable %s names an unreadable file; "
                    "the secret was not loaded",
                    env_var_name,
                )
                continue

            # Convert DATABASE__PASSWORD to nested dict structure
            _set_nested_value(result, base_env_var, secret_value)
            logger.debug("Loaded secret for %s from %s", base_env_var, file_path)

        return result

    def __repr__(self) -> str:
        return "SecretsFileSource()"


# --- Settings metadata -------------------------------------------------------
#
# The configuration management standard
# (docs/06-backend/configuration-management-standard.md) requires every
# meaningful setting to carry classification, unit, disclosure, owner, restart
# and dependency metadata, and a generated inventory to read it from the owning
# definition rather than from a second registry. The carrier is
# ``json_schema_extra``: a settings-model group default plus per-field
# exceptions. It holds metadata only - never a value, a default or a secret - so
# reading it cannot disclose configuration. The catalog generator
# (``.ai/tools/generate_config_catalog.py``) merges three layers, weakest first,
# and derives everything else (owner, ENV name, default, range, sources and the
# Compose projection) from the field itself:
#
# 1. ``SETTING_METADATA_DEFAULTS`` - this module,
# 2. the settings model's group metadata (``SETTING_METADATA_KEY`` in
#    ``model_config["json_schema_extra"]``),
# 3. the individual ``Field(json_schema_extra=...)``.

SETTING_METADATA_KEY: Final[str] = "mkobi_settings"


class SettingClassification(StrEnum):
    """Classification vocabulary of the configuration management standard."""

    OPERATIONAL = "operational"
    INFRASTRUCTURE = "infrastructure"
    INTERNAL = "internal"
    DERIVED = "derived"
    CONTRACT = "contract"
    DESIGN = "design"
    SECRET = "secret"


class SettingVisibility(StrEnum):
    """Disclosure vocabulary: who may read the effective value."""

    PUBLIC = "public"
    OPERATOR = "operator"
    INTERNAL = "internal"
    SECRET = "secret"


class SettingRestart(StrEnum):
    """How a changed value takes effect.

    ``PROCESS`` means the value is read once at settings construction, so a new
    process picks it up. ``SERVICE`` means the key is projected into a Compose
    service environment, so changing it needs the service recreated - a restart
    does not re-read the environment.
    """

    PROCESS = "process"
    SERVICE = "service"


class SettingMetadata(TypedDict, total=False):
    """Typed metadata override declared by one group or one field.

    Every key is optional because each layer states only its exceptions and the
    generator merges the layers over ``SETTING_METADATA_DEFAULTS``. The mapping
    never carries a value, a default or a secret.
    """

    classification: SettingClassification
    unit: str
    visibility: SettingVisibility
    restart: SettingRestart
    consumers: tuple[str, ...]
    dependencies: tuple[str, ...]
    valid_range: str
    default_expression: str
    reserved: bool


# The weakest metadata layer. ``owner`` is absent on purpose: the generator
# derives it from the declaring model so the two can never disagree.
SETTING_METADATA_DEFAULTS: Final[Mapping[str, Any]] = MappingProxyType({
    "classification": SettingClassification.OPERATIONAL,
    "unit": "text",
    "visibility": SettingVisibility.OPERATOR,
    "restart": SettingRestart.PROCESS,
    "consumers": (),
    "dependencies": (),
})


def setting_field_metadata(metadata: SettingMetadata) -> dict[str, Any]:
    """Return a ``Field(json_schema_extra=...)`` payload for one field.

    Args:
        metadata: The field's exception layer.

    Returns:
        dict[str, Any]: The ``json_schema_extra`` mapping.
    """
    return {SETTING_METADATA_KEY: dict(metadata)}


def setting_group_metadata(metadata: SettingMetadata) -> dict[str, Any]:
    """Return a ``model_config`` fragment declaring a settings group default.

    Args:
        metadata: The group's default layer.

    Returns:
        dict[str, Any]: A ``{"json_schema_extra": ...}`` fragment to unpack into
            the model config.
    """
    return {"json_schema_extra": {SETTING_METADATA_KEY: dict(metadata)}}


class DatabaseSettings(BaseModel):
    """Database connection settings."""

    host: str = Field(
        default="localhost",
        json_schema_extra=setting_field_metadata({"unit": "host"}),
    )
    port: int = Field(
        default=5432,
        json_schema_extra=setting_field_metadata({"unit": "port"}),
    )
    dbname: str = Field(
        default="bidb",
        json_schema_extra=setting_field_metadata({"unit": "identifier"}),
    )
    user: str = Field(
        default="mkobi_app",
        json_schema_extra=setting_field_metadata({"unit": "role"}),
    )
    password: str | None = Field(
        default=None,
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.SECRET,
            "visibility": SettingVisibility.SECRET,
            "unit": "secret",
        }),
    )
    test_dbname: str = Field(
        default="bidb_test",
        json_schema_extra=setting_field_metadata({
            "visibility": SettingVisibility.INTERNAL,
            "unit": "identifier",
            "consumers": ("db/starter.py",),
        }),
    )
    # Admin credentials for database administration operations (test DB creation)
    admin_user: str = Field(
        default="postgres",
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.SECRET,
            "visibility": SettingVisibility.SECRET,
            "unit": "role",
            "consumers": ("db/starter.py",),
        }),
    )
    admin_password: str | None = Field(
        default=None,
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.SECRET,
            "visibility": SettingVisibility.SECRET,
            "unit": "secret",
            "consumers": ("db/starter.py",),
        }),
    )
    # Transaction-scoped bound on the aggregate-rebuild advisory-lock wait
    # (DATABASE__LOCK_TIMEOUT_MS). 180 000 ms is comfortably above a 100 MB upload
    # plus aggregation, and - the binding reason - below the 30-minute
    # stale_processing_timeout_minutes backstop: a lock wait that outlives the
    # mechanism meant to clean up after it is not a bound at all.
    #
    # 0 is PostgreSQL's own unbounded sentinel ("wait forever") and stays legal
    # globally: other consumers may deliberately choose it, so it is not refused
    # here. Only the aggregate rebuild, whose sole bound is this transaction-wide
    # value, refuses it - see
    # ``mkobi.workers.data_worker.require_finite_rebuild_lock_wait``. A negative
    # value, which previously reached PostgreSQL and failed there, is now refused
    # at construction.
    lock_timeout_ms: int = Field(
        default=180_000,
        ge=0,
        json_schema_extra=setting_field_metadata({
            "unit": "milliseconds",
            "dependencies": ("stale_processing_timeout_minutes",),
            "consumers": ("db/advisory_lock.py", "workers/data_worker.py"),
        }),
    )  # DATABASE__LOCK_TIMEOUT_MS

    # Application connection-pool settings. Field names are the unprefixed
    # SQLAlchemy keywords so the settings-to-engine mapping is 1:1 and greppable
    # in both directions. Defaults are the values that were previously hard-coded
    # in db/session.py, so rollout changes nothing.
    #
    # 0 is SQLAlchemy's unbounded sentinel: it disables the pool-size cap *and
    # silently discards max_overflow*, so an operator writing 0 meaning "no
    # pooling" gets the opposite. The validator below refuses it and points at
    # NullPool, which is the supported way to express "no pooling".
    pool_size: int = Field(
        default=10,
        le=500,
        json_schema_extra=setting_field_metadata({
            "unit": "connections",
            "valid_range": "1..500; 0 is refused by validate_pool_size_not_unbounded",
            "dependencies": ("database.max_overflow",),
            "consumers": ("db/session.py",),
        }),
    )  # DATABASE__POOL_SIZE
    # max_overflow=0 is legitimate - a strict cap that permits no overflow - so
    # unlike pool_size it is not refused. That asymmetry is why the two fields
    # carry different validation shapes.
    max_overflow: int = Field(
        default=20,
        ge=0,
        le=500,
        json_schema_extra=setting_field_metadata({
            "unit": "connections",
            "consumers": ("db/session.py",),
        }),
    )  # DATABASE__MAX_OVERFLOW
    # ge=1 is not arbitrary: the async pool's get() is asyncio.wait_for(q.get(),
    # timeout), and wait_for(coro, 0) on an unready future raises in ~0.2 ms. So
    # pool_timeout=0 means "fail immediately, never queue" - every burst becomes
    # an instant 500 - and not the intuitive "wait forever".
    pool_timeout: int = Field(
        default=30,
        ge=1,
        le=300,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "consumers": ("db/session.py",),
        }),
    )  # DATABASE__POOL_TIMEOUT
    # -1 is SQLAlchemy's own sentinel and the value effective today (the setting
    # was absent, so no recycled connection ever expired). Allowing -1 keeps
    # rollout a no-op; the recommended production value (300 s) is documentation
    # only. le=86_400 is a managed-proxy 24-hour hard cap on client connection
    # lifetime, not an invented bound.
    pool_recycle: int = Field(
        default=-1,
        ge=-1,
        le=86_400,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "consumers": ("db/session.py",),
        }),
    )  # DATABASE__POOL_RECYCLE
    # Pure observability label attached to every backend as the PostgreSQL
    # application_name. It was unset project-wide, so the standard per-application
    # breakdown query collapsed every connection into one (blank) row.
    application_name: str = Field(
        default="mkobi-app",
        json_schema_extra=setting_field_metadata({
            "unit": "label",
            "consumers": ("db/session.py",),
        }),
    )  # DATABASE__APPLICATION_NAME

    model_config = {
        "extra": "ignore",
        **setting_group_metadata({
            "classification": SettingClassification.INFRASTRUCTURE,
            "unit": "text",
            "restart": SettingRestart.SERVICE,
            "consumers": ("db/session.py",),
        }),
    }

    @property
    def database_url(self) -> PostgresDsn:
        """Build PostgreSQL connection URL using asyncpg."""
        return PostgresDsn.build(
            scheme="postgresql+asyncpg",
            username=self.user,
            password=self.password,
            host=self.host,
            port=self.port,
            path=self.dbname,
        )

    @property
    def has_finite_lock_wait(self) -> bool:
        """Whether ``lock_timeout_ms`` installs a finite bound.

        ``0`` is PostgreSQL's own ``"wait forever"`` sentinel, not a zero-length
        wait, so it reads as unbounded here. A consumer that needs a bound - the
        aggregate rebuild does, because this transaction-wide value is its only
        one - must refuse the unbounded case rather than wait indefinitely.
        """
        return self.lock_timeout_ms > 0

    @field_validator("admin_password")
    @classmethod
    def validate_admin_password_strength(cls, v: str | None) -> str | None:
        """Validate admin password is not weak in production.

        Ensures admin password is at least 8 characters for security.

        Args:
            v: The admin password value to validate.

        Returns:
            str | None: The validated admin password value.

        Raises:
            ValueError: If admin password is less than 8 characters.
        """
        if v is not None and len(v) < ADMIN_PASSWORD_MIN_LENGTH:
            raise ValueError(
                "Admin password must be at least 8 characters for security"
            )
        return v

    @field_validator("pool_size")
    @classmethod
    def validate_pool_size_not_unbounded(cls, value: int) -> int:
        """Refuse pool_size=0, which is SQLAlchemy's unbounded sentinel.

        A pool_size of 0 does not mean "no pooling": it removes the cap and
        silently discards the configured max_overflow, so an operator writing 0
        for "no pooling" gets the opposite of what they intend. Use NullPool to
        express "no pooling".

        Args:
            value: The configured pool size.

        Returns:
            int: The validated pool size.

        Raises:
            ValueError: If pool size is the unbounded sentinel 0.
        """
        if value == 0:
            raise ValueError(
                "pool_size=0 is SQLAlchemy's unbounded sentinel, which also "
                "discards max_overflow. Use NullPool for no pooling."
            )
        return value


class JWTSettings(BaseModel):
    """JWT authentication settings."""

    secret_key: str | None = Field(
        default=None,
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.SECRET,
            "visibility": SettingVisibility.SECRET,
            "restart": SettingRestart.SERVICE,
            "unit": "secret",
        }),
    )
    algorithm: str = Field(
        default="HS256",
        json_schema_extra=setting_field_metadata({
            "unit": "algorithm",
            "restart": SettingRestart.SERVICE,
            "consumers": ("core/security.py",),
        }),
    )
    access_token_expire_minutes: int = Field(
        default=15,
        json_schema_extra=setting_field_metadata({
            "unit": "minutes",
            "consumers": ("core/security.py",),
        }),
    )
    refresh_token_expire_minutes: int = Field(
        default=10080,
        json_schema_extra=setting_field_metadata({
            "unit": "minutes",
            "consumers": ("core/security.py",),
        }),
    )

    # Weak secrets that should be rejected. Values shorter than 32 characters are
    # refused by the length guard in validate_secret_key before this membership
    # test runs, so only secrets long enough to reach the test are listed here.
    WEAK_SECRETS: ClassVar[set[str]] = {
        "dev-secret-key-for-local-development",
        "change_me_use_openssl_rand_hex_32",
    }

    model_config = {
        **setting_group_metadata({
            "restart": SettingRestart.PROCESS,
            "consumers": ("core/security.py",),
        }),
    }

    @field_validator("secret_key")
    @classmethod
    def validate_secret_key(cls, v: str | None) -> str | None:
        """Validate JWT secret key strength.

        In production, ensures the secret is at least 32 characters
        and not a common weak value.
        """
        if v is None:
            return v
        if len(v) < 32:
            raise ValueError(
                "JWT secret key must be at least 32 characters for security"
            )
        if v.lower() in cls.WEAK_SECRETS:
            raise ValueError(
                "JWT secret key is too common. Please generate a strong secret."
            )
        return v


class RedisSettings(BaseModel):
    """Redis settings."""

    host: str = Field(
        default="localhost",
        json_schema_extra=setting_field_metadata({
            "unit": "host",
            "restart": SettingRestart.SERVICE,
        }),
    )
    port: int = Field(
        default=6379,
        json_schema_extra=setting_field_metadata({
            "unit": "port",
            "restart": SettingRestart.SERVICE,
        }),
    )
    db: int = Field(
        default=0,
        json_schema_extra=setting_field_metadata({
            "unit": "index",
            "restart": SettingRestart.SERVICE,
        }),
    )
    password: str | None = Field(
        default=None,
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.SECRET,
            "visibility": SettingVisibility.SECRET,
            "unit": "secret",
        }),
    )
    # Bounds on a single socket operation. Without these the transport inherits
    # an undeclared library default: socket_timeout=5 with
    # Retry(ExponentialWithJitterBackoff(base=0.01, cap=1), retries=10), so a
    # Redis outage costs eleven 5-second attempts, about 59 s, per request. The
    # bound is declared here so the number is the project's, not the lockfile's.
    #
    # 1.0 s sits strictly below the reconciler lease's existing 2.0 s
    # asyncio.wait_for ceiling, so the inner socket bound is the one that fires
    # and the lease's outer guard can never be the ratchet. It is far above
    # normal in-subnet latency, so ordinary load is not reported as an outage.
    # The two fields are independent and both are set explicitly: a
    # socket_connect_timeout of None silently inherits socket_timeout, which
    # would couple the connect and read bounds into one number.
    socket_timeout_seconds: float = Field(
        default=1.0,
        gt=0,
        le=60,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "dependencies": ("redis.socket_connect_timeout_seconds",),
            "consumers": ("core/redis_client.py",),
        }),
    )
    socket_connect_timeout_seconds: float = Field(
        default=1.0,
        gt=0,
        le=60,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "consumers": ("core/redis_client.py",),
        }),
    )

    model_config = {
        **setting_group_metadata({
            "classification": SettingClassification.INFRASTRUCTURE,
            "restart": SettingRestart.PROCESS,
            "consumers": ("core/redis_client.py", "core/task_queue.py"),
        }),
    }


# Secret-bearing fields, declared as (outer Settings field, model class, inner
# field names). SecretsFileSource derives their environment names from this
# registry so the allow-list cannot become a second, drifting copy of the field
# list. Extend a tuple to admit a field; add a triple to admit a model.
SECRET_FIELD_REGISTRY: Final[
    tuple[tuple[str, type[BaseModel], tuple[str, ...]], ...]
] = (
    ("database", DatabaseSettings, ("password", "admin_user", "admin_password")),
    ("jwt", JWTSettings, ("secret_key",)),
    ("redis", RedisSettings, ("password",)),
)


@functools.cache
def _secret_field_env_names(settings_cls: type[BaseSettings]) -> frozenset[str]:
    """Derive the environment names the *_FILE source is allowed to honour.

    Names are derived from SECRET_FIELD_REGISTRY by reading the nesting rule
    from the settings model config, so the filter and _set_nested_value share
    one definition of the rule. Lazy and memoised because SecretsFileSource is
    declared before the models in this module: evaluating it at import time
    would raise NameError. Results are lower-cased because the settings model
    is case-insensitive (case_sensitive=False).

    Args:
        settings_cls: The settings class whose model config supplies the
            nested delimiter.

    Returns:
        frozenset[str]: Lower-cased environment names of secret-bearing fields.

    Raises:
        TypeError: If a registry entry names an outer Settings field that does
            not exist, or that no longer points at the expected model class, so
            drift is loud.
    """
    delimiter = settings_cls.model_config.get("env_nested_delimiter", "__")
    names: set[str] = set()
    for outer, model, inner_fields in SECRET_FIELD_REGISTRY:
        if outer not in settings_cls.model_fields:
            raise TypeError(
                f"Secret field registry names Settings.{outer}, which does not exist. "
                "Update SECRET_FIELD_REGISTRY."
            )
        outer_annotation = settings_cls.model_fields[outer].annotation
        if outer_annotation is not model:
            raise TypeError(
                f"Secret field registry expects Settings.{outer} to be {model.__name__}, "
                f"but it is {outer_annotation!r}. Update SECRET_FIELD_REGISTRY."
            )
        for inner in inner_fields:
            if inner not in model.model_fields:
                raise TypeError(
                    f"Secret field registry names {model.__name__}.{inner}, which does not exist."
                )
            names.add(f"{outer}{delimiter}{inner}".lower())
    return frozenset(names)


@functools.cache
def _all_field_env_names(settings_cls: type[BaseSettings]) -> frozenset[str]:
    """Derive every addressable environment name on the settings model.

    Symmetric with _secret_field_env_names but not limited to secrets: it walks
    each top-level field, using its alias when it declares one, and recurses
    into nested BaseModel fields. SecretsFileSource consults this set to tell a
    mis-set *_FILE name that resolves to an ordinary field (warning) from one
    that resolves to nothing at all (debug). Derived, never hand-written, so it
    cannot drift from the model. Lazy and memoised because SecretsFileSource is
    declared before the models in this module.

    Args:
        settings_cls: The settings class to walk.

    Returns:
        frozenset[str]: Lower-cased environment names of every addressable
            field path on the model.

    Raises:
        TypeError: If a secret-bearing name derived from SECRET_FIELD_REGISTRY
            is not present in the derived all-field set, so the two derivations
            cannot silently disagree.
    """
    delimiter = settings_cls.model_config.get("env_nested_delimiter", "__")

    def env_name(field_name: str, field_info: FieldInfo) -> str:
        # pydantic-settings resolves a field from its alias when one is set,
        # otherwise from its field name, and matching is case-insensitive here.
        return str(field_info.alias or field_name).lower()

    def walk(model: type[BaseModel], prefix: str) -> None:
        for field_name, field_info in model.model_fields.items():
            path = f"{prefix}{delimiter}{env_name(field_name, field_info)}"
            names.add(path)
            annotation = field_info.annotation
            if isinstance(annotation, type) and issubclass(annotation, BaseModel):
                walk(annotation, path)

    names: set[str] = set()
    for field_name, field_info in settings_cls.model_fields.items():
        top = env_name(field_name, field_info)
        names.add(top)
        annotation = field_info.annotation
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            walk(annotation, top)

    # functools.cache keys its memo on Hashable arguments; a class object is
    # hashable at runtime but the cached callable's signature demands Hashable,
    # and this module's settings class resolves to type[Any] under the project's
    # mypy import policy. Cast the argument to the demanded type.
    missing = _secret_field_env_names(cast(Hashable, settings_cls)) - names
    if missing:
        raise TypeError(
            "Secret field registry names settings fields absent from the derived "
            f"all-field set: {sorted(missing)}. Update SECRET_FIELD_REGISTRY."
        )
    return frozenset(names)


class AppSettings(BaseModel):
    """Application settings."""

    name: str = "mkobi"
    # The advertised version has exactly one source: the installed
    # distribution's declared version, resolved through distribution_version().
    # This is a plain field name, not alias=, because AppSettings has no
    # populate_by_name and the environment name would otherwise be unreachable.
    version: str = Field(
        default_factory=distribution_version,
        json_schema_extra=setting_field_metadata({
            "unit": "semver",
            "visibility": SettingVisibility.PUBLIC,
            "default_expression": "distribution_version()",
        }),
    )
    # One bounded deployment identity, exposed on admin /health/detailed, in
    # the structured JSON log context as ``deployed_revision`` and on the
    # ``mkobi_build_info`` gauge. Compose projects it from ``IMAGE_TAG`` so the
    # image coordinate and the telemetry revision cannot disagree. It is not a
    # secret and never a per-request label.
    revision: str = Field(
        default="local",
        description=(
            "Deployed revision identifier (for example the image tag or git"
            " commit). Compose defaults it to IMAGE_TAG."
        ),
        json_schema_extra=setting_field_metadata({
            "unit": "identifier",
            "visibility": SettingVisibility.OPERATOR,
            "restart": SettingRestart.SERVICE,
            "consumers": (
                "app.py",
                "queue_exporter.py",
                "core/logging_config.py",
                "core/operational_metrics.py",
                "rq_worker_wrapper.py",
            ),
            "valid_range": (
                "1..128 characters from [A-Za-z0-9._:+-] (bounded deployment identity)"
            ),
        }),
    )
    # In production, always keep True. In development, set APP__COOKIE_SECURE=false
    # to allow HTTP cookies without TLS.
    cookie_secure: bool = Field(
        True,
        description="Secure flag for cookies. Set APP__COOKIE_SECURE=false for development.",
        json_schema_extra=setting_field_metadata({
            "unit": "boolean",
            "restart": SettingRestart.SERVICE,
            "consumers": ("core/security.py",),
        }),
    )

    model_config = {
        **setting_group_metadata({
            "visibility": SettingVisibility.PUBLIC,
            "restart": SettingRestart.PROCESS,
            "consumers": ("app.py",),
        }),
    }

    @field_validator("revision")
    @classmethod
    def validate_revision(cls, value: str) -> str:
        """Bound the deployment identity to a label-safe identifier.

        The value becomes a log field, a health field and a metric label, so it
        must stay short and must not carry whitespace, control characters,
        quotes or path separators. It is never a credential.
        """
        allowed = frozenset(
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._:+-"
        )
        if not value or len(value) > 128:
            raise ValueError(
                "app.revision must contain 1..128 characters from [A-Za-z0-9._:+-]"
            )
        if any(character not in allowed for character in value):
            raise ValueError(
                "app.revision must contain only [A-Za-z0-9._:+-] characters"
            )
        return value


# Whole-MiB ceiling for the legacy upload size, derived from the single shared
# loader bound: ``Settings.max_file_size`` multiplies this setting into bytes and
# hands them to ``LoaderConfig.max_file_size``, which refuses anything above
# ``CsvLoaderLimit.MAX_FILE_BYTES``. Deriving the multiple keeps both sides in
# step if the loader bound ever changes. 1024 MiB (1 GiB) today.
MAX_UPLOAD_SIZE_MB: Final[int] = CsvLoaderLimit.MAX_FILE_BYTES // (1024 * 1024)

# --- Multipart spool ---------------------------------------------------------
#
# Starlette spills a multipart part that outgrows its in-memory threshold to a
# temporary file, which resolves against ``TMPDIR``. The production app runs
# with ``read_only: true``, so that spill target has to be a writable, bounded
# mount: ``docker/docker-compose.yml`` mounts a 256 MiB tmpfs at
# ``/run/mkobi-upload-spool`` and points ``TMPDIR`` at it. These settings are
# the application side of the same envelope - the declared spool path, how many
# multipart parsers may hold a spooled part at once, and the capacity the mount
# provides. The spool is deliberately not the shared ``app_data`` volume: an
# artefact volume that also absorbs request bodies couples upload admission to
# artefact retention, and a full artefact disk would then fail uploads earlier.
#
# The validator below is deployment arithmetic, not a second mount definition:
# it refuses a configuration whose declared spool cannot hold one part at the
# per-file ceiling for every parser slot, plus the framing bytes that are not
# file content.

BYTES_PER_MIB: Final[int] = 1024 * 1024

# Non-payload bytes reserved per in-flight part: MIME part headers, boundary
# delimiters and the CRLF framing Starlette writes around each part. The
# allowance is per slot, so it grows with the admitted concurrency.
MULTIPART_PART_OVERHEAD_BYTES: Final[int] = BYTES_PER_MIB

# Multipart parsers the production app admits concurrently. The declared bound is
# enforced at admission by ``api/multipart_spool_slots.py``: one process-wide
# limiter is acquired before the multipart body is read, so at most this many
# admissions can hold a spooled part at once. ``spool_capacity_bytes`` remains
# the startup sufficiency check that sizes the mount for exactly this count.
DEFAULT_MULTIPART_PARSER_SLOTS: Final[int] = 2

# Size of the production spool mount (256 MiB). It is the tmpfs size declared
# for the app service, so both sides of the capacity check stay visible.
DEFAULT_MULTIPART_SPOOL_CAPACITY_BYTES: Final[int] = 256 * BYTES_PER_MIB

# Free-space reserve kept on the data volume before an upload is admitted. The
# staging capacity guard (``utils/staging_capacity.py``) measures the configured
# upload directory and refuses admission with the retryable 503
# ``UPLOAD_STORAGE_UNAVAILABLE`` problem (plus ``Retry-After``) when free space is
# below this floor. The 4 GiB default is the documented B07 approved value
# (``minimum_free_bytes_before_live_run`` = 4294967296); the final production
# number is gated on plans 06 (artifact ceiling) and 11 (measured amplification).
DEFAULT_DATA_VOLUME_RESERVE_BYTES: Final[int] = 4 * 1024**3

# Aggregate retained-byte budget over the shared staging volume (``app_data`` in
# the shipped topology). It bounds the artefact bytes the application itself
# writes (``batches/`` and the legacy ``*.csv*`` residence) plus the reserved
# file-log family, and is enforced at upload admission by
# ``utils/staging_capacity.py``. The 50 GiB default is the ruled DP-10-7 /
# DP-11-H figure; ``0`` disables the budget and is allowed only in a
# non-guarded tier, exactly like ``data_volume_reserve_bytes``.
DEFAULT_DATA_VOLUME_BUDGET_BYTES: Final[int] = 50 * 1024**3


def _normalized_spool_path(value: str) -> str:
    """Return an absolute, normalized form of a spool or temp directory path.

    Normalization lets the declared spool and the runtime ``TMPDIR`` compare
    equal when they name the same directory through a trailing slash or a
    relative spelling. No filesystem access is performed, so the comparison
    works before the mount exists.
    """
    return os.path.normpath(os.path.abspath(value))


class UploadSettings(BaseModel):
    """File upload settings."""

    temp_dir: str = Field(
        default="",
        alias="temp_dir",
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.INFRASTRUCTURE,
            "unit": "path",
            "consumers": (
                "api/routes/upload.py",
                "services/file_cleanup.py",
                "services/file_processing.py",
                "services/ingestion_batch_reconciliation.py",
                "services/ingestion_batch_service.py",
                "utils/file_utils.py",
                "workers/ingestion_batch_worker.py",
            ),
            # The effective default is computed in __init__ when the value is
            # empty, so it is recorded as a derived expression rather than a
            # literal: the catalog must never resolve the platform-dependent path.
            "default_expression": "platformdirs.user_data_dir('mkobi', 'ZOO')/tmp_uploads",
        }),
    )
    # The range is enforced by ``validate_max_file_size_mb`` rather than a
    # ``le=`` constraint so the refusal can name both the setting and the derived
    # loader byte bound. Pydantic's built-in constraint message names neither.
    max_file_size_mb: int = Field(
        default=100,
        alias="max_file_size_mb",
        json_schema_extra=setting_field_metadata({
            "unit": "MiB",
            "valid_range": (
                "1..MAX_UPLOAD_SIZE_MB MiB (derived from "
                "CsvLoaderLimit.MAX_FILE_BYTES); enforced by "
                "validate_max_file_size_mb"
            ),
            "dependencies": ("Settings.max_file_size",),
            "consumers": (
                "services/data_service.py",
                "workers/data_worker.py",
                "workers/ingestion_batch_worker.py",
            ),
        }),
    )
    allowed_extensions: list[FileExtensionEnum] = Field(
        default=[FileExtensionEnum.CSV_GZ, FileExtensionEnum.CSV],
        json_schema_extra=setting_field_metadata({
            "unit": "extension",
            "visibility": SettingVisibility.PUBLIC,
            "dependencies": ("Settings.allowed_file_types",),
            "consumers": (
                "services/file_processing.py",
                "utils/file_utils.py",
            ),
        }),
    )
    lazy_threshold_mb: float = Field(
        default=10.0,
        json_schema_extra=setting_field_metadata({
            "unit": "MiB",
            "consumers": ("data/loaders/loader.py",),
        }),
    )
    # The tmpfs an oversized multipart part is spooled into. Optional because
    # only the API parses multipart bodies: the migrator, the worker and every
    # test construct ``Settings`` without it, and an absent value must stay
    # valid. It declares the mounted path; the app never creates the directory,
    # because the mount belongs to the Compose service and the root filesystem
    # is read-only. When a spool is declared and the process ``TMPDIR`` is set,
    # ``validate_spool_dir_matches_tmpdir`` requires them to name the same
    # directory, so the declared capacity target cannot drift from the directory
    # Starlette actually writes to.
    spool_dir: str | None = Field(
        default=None,
        alias="spool_dir",
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.INFRASTRUCTURE,
            "unit": "path",
            "dependencies": ("upload.spool_capacity_bytes",),
        }),
    )
    # The concurrency bound the API enforces: ``api/multipart_spool_slots.py``
    # takes one slot per multipart admission before the body is parsed and
    # refuses the one that finds none with the retryable
    # ``UPLOAD_STORAGE_UNAVAILABLE`` problem. The capacity check below sizes the
    # declared spool from this same count, so the declared and the enforced
    # number are one number. It bounds concurrent parsers only: the pre-parse
    # byte ceiling for a single body belongs to plan 10.
    spool_parser_slots: int = Field(
        default=DEFAULT_MULTIPART_PARSER_SLOTS,
        ge=1,
        alias="spool_parser_slots",
        json_schema_extra=setting_field_metadata({
            "unit": "slots",
            "dependencies": (
                "upload.max_file_size_mb",
                "upload.spool_capacity_bytes",
            ),
            "consumers": (
                "app.py",
                "api/multipart_spool_slots.py",
            ),
            "valid_range": ">= 1",
        }),
    )
    spool_capacity_bytes: int = Field(
        default=DEFAULT_MULTIPART_SPOOL_CAPACITY_BYTES,
        gt=0,
        alias="spool_capacity_bytes",
        json_schema_extra=setting_field_metadata({
            "unit": "bytes",
            "dependencies": (
                "upload.spool_parser_slots",
                "upload.max_file_size_mb",
            ),
            "valid_range": (
                ">= spool_parser_slots x (max_file_size_mb MiB + "
                "MULTIPART_PART_OVERHEAD_BYTES); checked by "
                "validate_spool_capacity when a spool is declared"
            ),
        }),
    )
    # Free-space reserve the upload admission preflight keeps on the data
    # volume. ``utils/staging_capacity.py`` measures the filesystem that holds
    # ``temp_dir`` (the shared ``app_data`` volume in the shipped topology) and
    # refuses an upload with the retryable 503 ``UPLOAD_STORAGE_UNAVAILABLE``
    # problem (plus ``Retry-After``) when free space falls below this floor. The
    # 4 GiB default is the documented B07 approved
    # ``minimum_free_bytes_before_live_run``; the final production number is
    # gated on plans 06 and 11. ``0`` keeps the reserve switched off for the
    # hermetic test harness, which must not depend on host free space; a guarded
    # tier (production or staging) refuses that value at startup.
    data_volume_reserve_bytes: int = Field(
        default=DEFAULT_DATA_VOLUME_RESERVE_BYTES,
        ge=0,
        alias="data_volume_reserve_bytes",
        json_schema_extra=setting_field_metadata({
            "unit": "bytes",
            "dependencies": ("upload.temp_dir",),
            "consumers": (
                "utils/staging_capacity.py",
                "api/routes/upload.py",
                "services/ingestion_batch_service.py",
            ),
            # The positive lower bound is a deployed-tier policy: this field's
            # own constraint stays ``ge=0`` so the hermetic ``ENV=test`` harness
            # can switch the reserve off, and a Settings-level validator refuses
            # zero in the guarded tiers.
            "valid_range": (
                "> 0 in the guarded tiers (production and staging); >= 0 "
                "otherwise -- plan 06 requires a positive lower reserve in a "
                "deployed tier, and 0 is allowed only in a non-guarded tier "
                "such as ENV=test"
            ),
        }),
    )
    # Aggregate retained-byte budget over the shared staging volume. This is the
    # additive counterpart to ``data_volume_reserve_bytes``: the reserve bounds
    # remaining free space, this bounds the bytes the application itself retains
    # (artefacts plus the reserved file-log family). It is enforced inside the
    # existing cross-process volume lock by ``utils/staging_capacity.py``. ``0``
    # disables the budget and is accepted only in a non-guarded tier; production
    # and staging refuse it at startup, exactly as they refuse a zero reserve.
    # The derived ``Settings.per_batch_ceiling_bytes`` must fit, or a single
    # managed batch would deadlock against its own protection.
    data_volume_budget_bytes: int = Field(
        default=DEFAULT_DATA_VOLUME_BUDGET_BYTES,
        ge=0,
        alias="data_volume_budget_bytes",
        json_schema_extra=setting_field_metadata({
            "unit": "bytes",
            "dependencies": (
                "upload.temp_dir",
                "Settings.per_batch_ceiling_bytes",
            ),
            "consumers": (
                "utils/staging_capacity.py",
                "services/file_cleanup.py",
                "services/ingestion_batch_reconciliation.py",
                "api/routes/upload.py",
                "services/ingestion_batch_service.py",
                "workers/ingestion_batch_worker.py",
            ),
            "valid_range": (
                ">= 0 in a non-guarded tier; > 0 in the guarded tiers "
                "(production and staging) and, when positive, >= "
                "Settings.per_batch_ceiling_bytes (derived); 0 disables the "
                "budget"
            ),
        }),
    )
    # Automatic settlement of abandoned legacy deliveries is gated on this
    # instant. A legacy job identity is derived from the processing-log id, so
    # only rows created after the deterministic identity shipped can be judged
    # "absent" from the broker. Pre-cutover rows were submitted under random RQ
    # ids: fetching the derived id would find nothing and settle live work. The
    # default is unset, which disables the sweep entirely -- including its
    # broker client -- so a deployment opts in by naming its own cutover time.
    # Compose forwards the key to the app service (that is where the reconciler
    # runs), and expands a missing value to the empty string, so empty and unset
    # both mean "disabled" (see the validator below).
    legacy_delivery_cohort_started_at: datetime | None = Field(
        default=None,
        alias="legacy_delivery_cohort_started_at",
        json_schema_extra=setting_field_metadata({
            "unit": "timestamp",
            "valid_range": (
                "ISO-8601 timestamp with an explicit timezone offset (for example "
                "2026-12-01T00:00:00Z); unset or empty disables automatic "
                "settlement of abandoned legacy deliveries"
            ),
            # Projected into the app service's environment, so a changed value
            # needs the service recreated, exactly like every other forwarded key.
            "restart": SettingRestart.SERVICE,
            "consumers": ("workers/data_worker.py",),
        }),
    )

    model_config = {
        "populate_by_name": True,
        **setting_group_metadata({
            "restart": SettingRestart.SERVICE,
        }),
    }

    def __init__(self, **data: Any) -> None:
        """Initialize with platformdirs temp directory if not provided."""
        if "temp_dir" not in data or not data.get("temp_dir"):
            data["temp_dir"] = str(Path(user_data_dir("mkobi", "ZOO")) / "tmp_uploads")
        super().__init__(**data)

    @field_validator("max_file_size_mb")
    @classmethod
    def validate_max_file_size_mb(cls, value: int) -> int:
        """Refuse an upload size the shared loader bound would reject later.

        ``Settings.max_file_size`` multiplies this setting into bytes and passes
        them to ``LoaderConfig.max_file_size``, whose own bound is
        ``CsvLoaderLimit.MAX_FILE_BYTES``. An unbounded value therefore used to be
        accepted here and fail only when the worker or the data service built the
        loader. Validating the multiple at construction moves that failure to
        startup, where it can be fixed.

        Args:
            value: The configured legacy upload size in whole MiB.

        Returns:
            int: The validated upload size.

        Raises:
            ValueError: If the size is below 1 MiB or derives more bytes than the
                shared loader limit.
        """
        if value < 1 or value > MAX_UPLOAD_SIZE_MB:
            raise ValueError(
                f"UPLOAD__MAX_FILE_SIZE_MB must be between 1 and "
                f"{MAX_UPLOAD_SIZE_MB} MiB: {value} MiB derives "
                f"{value * 1024 * 1024} bytes, beyond the loader limit of "
                f"{CsvLoaderLimit.MAX_FILE_BYTES} bytes"
            )
        return value

    @model_validator(mode="after")
    def validate_spool_capacity(self) -> "UploadSettings":
        """Refuse a declared spool that cannot hold the parts it admits.

        Every admitted part may spill one file at the per-file ceiling plus the
        multipart framing around it, and ``spool_parser_slots`` parts may exist
        at once. A spool smaller than that turns a large but legal upload into
        an ``ENOSPC`` in the middle of a request, so the refusal happens at
        startup where the mount size can be corrected. An unset spool is valid:
        the migrator, the worker and the test harness never parse a multipart
        body, and none of them mounts the production tmpfs.

        Returns:
            UploadSettings: The validated settings.

        Raises:
            ValueError: If a declared spool is smaller than the required bytes.
        """
        if self.spool_dir is None:
            return self
        required_bytes = self.spool_parser_slots * (
            self.max_file_size_mb * BYTES_PER_MIB + MULTIPART_PART_OVERHEAD_BYTES
        )
        if self.spool_capacity_bytes < required_bytes:
            raise ValueError(
                f"UPLOAD__SPOOL_CAPACITY_BYTES must provide at least "
                f"{required_bytes} bytes for {self.spool_parser_slots} parser "
                f"slot(s) at the {self.max_file_size_mb} MiB per-file ceiling "
                f"plus {MULTIPART_PART_OVERHEAD_BYTES} bytes of multipart "
                f"overhead per slot: {self.spool_capacity_bytes} bytes is too "
                f"small"
            )
        return self

    @model_validator(mode="after")
    def validate_spool_dir_matches_tmpdir(self) -> "UploadSettings":
        """Refuse a declared spool that diverges from the process ``TMPDIR``.

        Starlette spills an oversized multipart part into ``TMPDIR``;
        ``spool_dir`` declares the mount the capacity check above grades. When
        both are set they must name the same directory, or the check would
        validate a mount the parser never writes to. The comparison is skipped
        when either side is unset: the migrator, the worker and the test
        harness declare no spool, and a host without ``TMPDIR`` has no spill
        target to compare.

        Returns:
            UploadSettings: The validated settings.

        Raises:
            ValueError: If both are set and name different directories.
        """
        if self.spool_dir is None:
            return self
        tmpdir = os.environ.get("TMPDIR")
        if not tmpdir:
            return self
        if _normalized_spool_path(self.spool_dir) != _normalized_spool_path(tmpdir):
            raise ValueError(
                "UPLOAD__SPOOL_DIR must name the same directory as the process "
                "TMPDIR that Starlette spools into: "
                f"spool_dir={self.spool_dir!r}, TMPDIR={tmpdir!r}"
            )
        return self

    @field_validator("legacy_delivery_cohort_started_at", mode="before")
    @classmethod
    def validate_legacy_delivery_cohort_started_at(cls, value: Any) -> datetime | None:
        """Normalise the cutover instant and require an explicit timezone.

        The value arrives from three places with three shapes: absent (the code
        default), the empty string (Compose's ``${VAR:-}`` expansion when an
        operator leaves the key unset), and an operator-supplied ISO-8601 string.
        An absent value and an empty one both mean "automatic settlement is
        disabled", so both normalise to ``None`` rather than failing startup.

        A timestamp without an offset is refused. ``processing_logs.started_at``
        is stored timezone-aware and the query compares it against
        ``now(UTC) - grace``, so a naive cutoff would silently be interpreted in
        the process's local zone and shift the candidate window -- settling work
        too early or never. Requiring the operator to state the offset makes the
        comparison unambiguous on every host.

        Args:
            value: The raw field value before Pydantic's own parsing.

        Returns:
            datetime | None: The aware instant, or ``None`` when settlement is
                disabled.

        Raises:
            ValueError: If the value is not an ISO-8601 timestamp, or carries no
                timezone offset.
        """
        if value is None:
            return None
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return None
            try:
                value = datetime.fromisoformat(text)
            except ValueError as exc:
                raise ValueError(
                    "UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT must be an "
                    "ISO-8601 timestamp with a timezone offset (for example "
                    f"'2026-12-01T00:00:00Z'): {text!r} cannot be parsed"
                ) from exc
        if not isinstance(value, datetime):
            raise ValueError(
                "UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT must be an ISO-8601 "
                "timestamp with a timezone offset (for example "
                "'2026-12-01T00:00:00Z'), or unset"
            )
        if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
            raise ValueError(
                "UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT requires an explicit "
                "timezone offset (for example '2026-12-01T00:00:00Z'): "
                "processing_logs.started_at is timezone-aware, so a naive cutoff "
                "would be ambiguous"
            )
        return value


class ManagedBatchSettings(BaseModel):
    """Finite development refusal limits; full-export capacity is measured separately."""

    # The default stays at the conservative 64. The upper bound is the largest
    # member count whose worst-case admission document still fits the 2 MiB
    # request envelope (``models.ingestion_admission_limits``); it is derived,
    # never a second hand-typed ceiling. 500 is the qualified operator value.
    max_members: int = Field(
        default=64,
        ge=1,
        le=DERIVED_MAX_DESCRIPTOR_COUNT,
        json_schema_extra=setting_field_metadata({
            "visibility": SettingVisibility.PUBLIC,
            "dependencies": (
                "models.ingestion_admission_limits.DERIVED_MAX_DESCRIPTOR_COUNT",
            ),
        }),
    )
    max_member_compressed_bytes: int = Field(
        default=100 * 1024**2,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "unit": "bytes",
            "visibility": SettingVisibility.PUBLIC,
            "dependencies": (
                "managed_batch.max_total_compressed_bytes",
                "upload.max_file_size_mb",
            ),
            "consumers": (
                "data/processing/package_batch.py",
                "services/ingestion_batch_service.py",
                "workers/ingestion_batch_worker.py",
            ),
        }),
    )
    max_total_compressed_bytes: int = Field(
        default=512 * 1024**2,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "unit": "bytes",
            "visibility": SettingVisibility.PUBLIC,
            "consumers": (
                "data/processing/package_batch.py",
                "services/ingestion_batch_service.py",
                "workers/ingestion_batch_worker.py",
            ),
        }),
    )
    max_member_expanded_bytes: int = Field(
        default=100 * 1024**2,
        gt=0,
        le=CsvLoaderLimit.MAX_FILE_BYTES,
        json_schema_extra=setting_field_metadata({
            "unit": "bytes",
            "dependencies": (
                "managed_batch.max_total_expanded_bytes",
                "models.enums.CsvLoaderLimit.MAX_FILE_BYTES",
            ),
            "consumers": (
                "data/processing/package_batch.py",
                "services/ingestion_batch_service.py",
                "workers/ingestion_batch_worker.py",
            ),
        }),
    )
    max_total_expanded_bytes: int = Field(
        default=100 * 1024**2,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "unit": "bytes",
            "consumers": (
                "data/processing/package_batch.py",
                "services/ingestion_batch_service.py",
                "workers/ingestion_batch_worker.py",
            ),
        }),
    )
    max_intermediate_bytes: int = Field(
        default=128 * 1024**2,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "unit": "bytes",
            "consumers": (
                "data/processing/package_batch.py",
                "services/ingestion_batch_service.py",
                "workers/ingestion_batch_worker.py",
            ),
        }),
    )
    max_aggregate_rows: int = Field(
        default=250_000,
        gt=0,
        json_schema_extra=setting_field_metadata({
            # The ceiling compares only the merged rows the batch publishes; the
            # same admitted value also caps the live read/publication chunk size.
            "unit": "rows the batch publishes",
            "dependencies": ("managed_batch.chunk_rows",),
            "consumers": (
                "data/processing/package_batch.py",
                "services/ingestion_batch_service.py",
                "workers/ingestion_batch_worker.py",
            ),
        }),
    )
    chunk_rows: int = Field(
        default=2_000,
        gt=0,
        json_schema_extra=setting_field_metadata({"unit": "rows"}),
    )
    job_timeout_seconds: int = Field(
        default=900,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "dependencies": ("managed_batch.lifetime_seconds",),
            "consumers": (
                "core/task_queue.py",
                "services/ingestion_batch_service.py",
                "workers/ingestion_batch_worker.py",
            ),
        }),
    )
    admission_timeout_seconds: int = Field(
        default=120,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "visibility": SettingVisibility.PUBLIC,
            "dependencies": ("managed_batch.lifetime_seconds",),
        }),
    )
    execution_lease_seconds: int = Field(
        default=120,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "dependencies": (
                "managed_batch.heartbeat_seconds",
                "managed_batch.lifetime_seconds",
            ),
        }),
    )
    heartbeat_seconds: int = Field(
        default=20,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "dependencies": (
                "managed_batch.execution_lease_seconds",
                "managed_batch.lifetime_seconds",
            ),
        }),
    )
    lifetime_seconds: int = Field(
        default=86_400,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "consumers": (
                "db/repositories/ingestion_batch_repo.py",
                "services/ingestion_batch_service.py",
                "workers/ingestion_batch_worker.py",
            ),
        }),
    )
    max_attempts: int = Field(
        default=3,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "unit": "attempts",
            "consumers": (
                "db/repositories/ingestion_batch_repo.py",
                "services/ingestion_batch_service.py",
                "workers/ingestion_batch_worker.py",
            ),
        }),
    )
    db_statement_timeout_seconds: int = Field(
        default=30,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "dependencies": ("managed_batch.execution_lease_seconds",),
            "consumers": (
                "services/ingestion_batch_reconciliation.py",
                "services/ingestion_batch_service.py",
                "workers/ingestion_batch_worker.py",
            ),
        }),
    )
    db_lock_timeout_seconds: int = Field(
        default=5,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "dependencies": ("managed_batch.db_statement_timeout_seconds",),
            "consumers": (
                "services/ingestion_batch_service.py",
                "workers/data_worker.py",
                "workers/ingestion_batch_worker.py",
            ),
        }),
    )
    lease_safety_margin_seconds: int = Field(
        default=10,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "dependencies": ("managed_batch.execution_lease_seconds",),
        }),
    )
    # The five reconciliation and cleanup knobs are loop-tuning bounds of the
    # built-in cleaner, not operator capacity controls: internal, never forwarded.
    reconciliation_page_size: int = Field(
        default=50,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.INTERNAL,
            "visibility": SettingVisibility.INTERNAL,
            "restart": SettingRestart.PROCESS,
            "consumers": ("services/ingestion_batch_reconciliation.py",),
        }),
    )
    recovery_candidates_per_tick: int = Field(
        default=100,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.INTERNAL,
            "visibility": SettingVisibility.INTERNAL,
            "restart": SettingRestart.PROCESS,
            "consumers": ("services/ingestion_batch_reconciliation.py",),
        }),
    )
    cleanup_candidates_per_tick: int = Field(
        default=100,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.INTERNAL,
            "visibility": SettingVisibility.INTERNAL,
            "restart": SettingRestart.PROCESS,
            "consumers": ("services/ingestion_batch_reconciliation.py",),
        }),
    )
    cleanup_entries_per_pass: int = Field(
        default=200,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.INTERNAL,
            "visibility": SettingVisibility.INTERNAL,
            "restart": SettingRestart.PROCESS,
            "consumers": ("services/ingestion_batch_reconciliation.py",),
        }),
    )
    cleanup_pass_seconds: int = Field(
        default=5,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.INTERNAL,
            "visibility": SettingVisibility.INTERNAL,
            "restart": SettingRestart.PROCESS,
            "unit": "seconds",
            "consumers": ("services/ingestion_batch_reconciliation.py",),
        }),
    )

    model_config = {
        **setting_group_metadata({
            "unit": "count",
            "restart": SettingRestart.SERVICE,
            "consumers": (
                "services/ingestion_batch_service.py",
                "workers/ingestion_batch_worker.py",
            ),
        }),
    }

    @model_validator(mode="after")
    def coherent_limits(self) -> "ManagedBatchSettings":
        """Reject bounds that cannot leave a safe live publication lease."""
        if (
            not self.heartbeat_seconds
            < self.execution_lease_seconds
            < self.lifetime_seconds
        ):
            raise ValueError(
                "Heartbeat must be shorter than lease and lease shorter than lifetime"
            )
        # The execution window must end before the batch's own lifetime does: the
        # worker self-cancels at ``job_timeout_seconds`` while the expiry the
        # reconciler settles is created from ``lifetime_seconds``. When the two
        # meet, a run can still be executing at the instant its own batch is
        # expired.
        if self.job_timeout_seconds >= self.lifetime_seconds:
            raise ValueError("Job timeout must be shorter than lifetime")
        if self.db_lock_timeout_seconds > self.db_statement_timeout_seconds:
            raise ValueError("Lock timeout cannot exceed statement timeout")
        if (
            max(self.db_statement_timeout_seconds, self.heartbeat_seconds)
            + self.lease_safety_margin_seconds
            >= self.execution_lease_seconds
        ):
            raise ValueError(
                "Statement and heartbeat bounds must leave a lease safety margin"
            )
        if self.admission_timeout_seconds > self.lifetime_seconds:
            raise ValueError("Admission timeout cannot exceed lifetime")
        if self.chunk_rows > self.max_aggregate_rows:
            raise ValueError("Chunk rows cannot exceed aggregate row budget")
        if self.max_member_compressed_bytes > self.max_total_compressed_bytes:
            raise ValueError("Member compressed limit cannot exceed total")
        if self.max_member_expanded_bytes > self.max_total_expanded_bytes:
            raise ValueError("Member expanded limit cannot exceed total")
        return self


class QueueSettings(BaseModel):
    """Admission-pressure controls for the single shared RQ queue.

    The depth is derived, never enumerated: ``admission_depth`` in
    ``core/task_queue.py`` divides the tolerated waiting budget by the managed
    delivery deadline. These keys set the budget and the two permit intervals
    that bound a gate attempt. They are projected into Compose for the API and
    the exporter, so a changed value needs the service recreated.
    """

    waiting_budget_seconds: int = Field(
        default=3600,
        ge=1,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "restart": SettingRestart.SERVICE,
            "dependencies": ("managed_batch.job_timeout_seconds",),
            "consumers": ("core/task_queue.py", "queue_exporter.py"),
        }),
    )
    # A leaked permit (a process death between minting and release) is the only
    # admission recovery that has no release call, so this interval must exceed
    # the bounded acceptance window -- one statement timeout, one lock timeout
    # and the pinned socket bounds -- yet stay far below the per-unit service
    # time.
    permit_ttl_seconds: int = Field(
        default=60,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "restart": SettingRestart.SERVICE,
            "dependencies": (
                "managed_batch.db_statement_timeout_seconds",
                "managed_batch.db_lock_timeout_seconds",
                "redis.socket_timeout_seconds",
                "redis.socket_connect_timeout_seconds",
            ),
            "consumers": ("core/task_queue.py",),
        }),
    )
    retry_after_seconds: int = Field(
        default=30,
        ge=1,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "restart": SettingRestart.SERVICE,
            "dependencies": ("managed_batch.admission_timeout_seconds",),
            "consumers": ("core/task_queue.py",),
        }),
    )

    model_config = {
        **setting_group_metadata({
            "unit": "seconds",
            "restart": SettingRestart.SERVICE,
            "consumers": ("core/task_queue.py", "queue_exporter.py"),
        }),
    }


class DataSettings(BaseModel):
    """Aggregate-read bounds for the dashboard response.

    The bounded all-graphs read returns at most ``max_rows_per_graph`` rows per
    chart and ``max_rows_total`` rows per response, served from one set-based
    page statement. No aggregate ORM entity is materialised, so the delivered
    cost is the served JSON plus one flat row tuple per returned row, not the
    pre-PERF-202 per-row entity graph.

    Derivation of the defaults (measurement recorded in
    ``docs/02-dashboards/dashboards-api.md``): measured 2026-12-07 at revision
    ``f0259b43`` on a production-shaped 10-chart dashboard holding 2,000
    aggregate rows per chart -- exactly both caps -- a full 20,000-row response
    is roughly **1.0 MiB** of served JSON (53 B/row for that synthetic shape).
    Twenty concurrent reads plus an 8-request upload burst held the application
    container at 430.7 MiB resident with a PostgreSQL connection high-water of
    6. The earlier 3,402 B/row / 68 MB arithmetic priced the eager ORM cascade
    that PERF-202 removed and is retired. The per-graph cap (``2,000``) keeps
    one chart's payload small; the total cap (``20,000``) bounds the whole
    response, and the true counts travel alongside the bounded rows, so
    truncation is never silent. Re-measure before changing either value.
    """

    # Maximum rows returned for a single graph in one dashboard response.
    max_rows_per_graph: int = Field(
        default=2_000,
        ge=0,
        json_schema_extra=setting_field_metadata({
            "unit": "rows",
            "consumers": (
                "api/routes/data.py",
                "services/data_service.py",
                "services/dashboard_query_service.py",
            ),
        }),
    )
    # Maximum rows returned across the whole dashboard response.
    max_rows_total: int = Field(
        default=20_000,
        ge=0,
        json_schema_extra=setting_field_metadata({
            "unit": "rows",
            "dependencies": ("data.max_rows_per_graph",),
            "consumers": (
                "api/routes/data.py",
                "services/data_service.py",
                "services/dashboard_query_service.py",
            ),
        }),
    )
    # Maximum number of charts one dashboard may hold. The all-graphs read runs
    # one bounded row subplan per chart inside one statement, so this cap bounds
    # the plan and subplan count **and** the per-request latency together, not
    # only the payload (the row caps above bound the payload). A dashboard that
    # already holds more charts than this - externally drifted data - is refused
    # on the all-graphs read and can still be read one chart at a time. The
    # default leaves headroom above the largest packaged inventory while keeping
    # 1, 25 and 50 as distinct acceptance measurements; a deployment may raise or
    # lower it after censusing the stored chart counts, but the value must stay at
    # or above the census maximum or existing dashboards become unreadable.
    max_graphs_per_dashboard: int = Field(
        default=50,
        ge=1,
        json_schema_extra=setting_field_metadata({
            "unit": "charts",
            "dependencies": (
                "data.max_rows_per_graph",
                "data.max_rows_total",
            ),
            "consumers": (
                "api/routes/data.py",
                "services/graph_service.py",
                "services/dashboard_package_service.py",
            ),
        }),
    )
    # Per-dimension ceiling on the bounded APPEND filter-value read (DP-109).
    # The APPEND branch rebuilds the dashboard's filter values from the whole
    # accumulated ``dims`` history. The rebuild only needs each dimension's
    # distinct values, so it reads ``SELECT DISTINCT dims ->> key`` per filter
    # key instead of every aggregate row. This bound keeps one pathological
    # dimension (an unbounded free-text column) from reading an unbounded list;
    # it is intentionally far above any real filter cardinality, so it caps a
    # runaway without truncating a genuine value set.
    max_filter_dim_values: int = Field(
        default=10_000,
        ge=1,
        json_schema_extra=setting_field_metadata({
            "unit": "values",
            "consumers": (
                "workers/data_worker.py",
                "workers/ingestion_batch_worker.py",
            ),
        }),
    )
    # Total managed-query work budget, including acquisition and assembly.
    # A transaction-local statement_timeout additionally bounds each SQL read.
    managed_query_timeout_seconds: int = Field(
        default=30,
        gt=0,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "consumers": ("services/dashboard_query_service.py",),
        }),
    )
    # One shared rollback/close/drain allowance. The default exceeds asyncpg's
    # native two-second cancellation cleanup during connection acquisition.
    managed_query_teardown_grace_seconds: float = Field(
        default=3.0,
        gt=2,
        le=30,
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "dependencies": ("data.managed_query_timeout_seconds",),
            "consumers": ("services/dashboard_query_service.py",),
        }),
    )

    model_config = {
        **setting_group_metadata({
            "unit": "rows",
            "restart": SettingRestart.SERVICE,
            "consumers": (
                "api/routes/data.py",
                "services/data_service.py",
                "services/dashboard_query_service.py",
            ),
        }),
    }


class FrontendSettings(BaseModel):
    """Frontend build settings.

    The built SPA bundle is served by app.py only when the configured directory
    exists and carries an ``index.html``. The location is configuration rather
    than a literal in two places, so the mount and the /health/detailed
    component can never disagree about which directory is served.
    """

    # Defaults to the CWD-relative value that was hard-coded before, so the
    # container's working directory and the served bundle are unchanged.
    dist_dir: str = Field(
        default="frontend/dist",
        alias="dist_dir",
        json_schema_extra=setting_field_metadata({
            "unit": "path",
            "consumers": ("app.py",),
        }),
    )

    model_config = {
        "populate_by_name": True,
        **setting_group_metadata({
            "classification": SettingClassification.INFRASTRUCTURE,
            "unit": "path",
            "restart": SettingRestart.PROCESS,
        }),
    }


class EmailSettings(BaseModel):
    """Email settings."""

    blocked_domains: list[str] = Field(
        default=["tempmail.com", "throwaway.email"],
        json_schema_extra=setting_field_metadata({
            "unit": "domain",
            "visibility": SettingVisibility.INTERNAL,
            "consumers": ("services/auth_service.py",),
        }),
    )

    model_config = {
        **setting_group_metadata({
            "visibility": SettingVisibility.INTERNAL,
            "unit": "domain",
            "restart": SettingRestart.PROCESS,
        }),
    }


class LoggingSettings(BaseModel):
    """Logging settings."""

    level: str = Field(
        default="INFO",
        json_schema_extra=setting_field_metadata({
            "unit": "level",
            "consumers": ("core/logging_config.py",),
        }),
    )
    log_file: str | None = Field(
        default=None,
        json_schema_extra=setting_field_metadata({
            "unit": "path",
            "consumers": ("core/logging_config.py",),
        }),
    )
    json_logging: bool = Field(
        default=True,
        json_schema_extra=setting_field_metadata({
            "unit": "boolean",
            "consumers": ("core/logging_config.py",),
        }),
    )
    # Rotation shape of the optional file log. These are the two literals that
    # used to be hardcoded in ``build_logging_config`` (10 MiB per file, five
    # backups). The file handler is read once when the process configures
    # logging. Compose projects both keys to app, rq-worker and queue-metrics, so
    # a ``.env`` change needs the service recreated (the group's SERVICE restart).
    file_max_bytes: int = Field(
        default=10 * 1024 * 1024,
        ge=1024 * 1024,
        json_schema_extra=setting_field_metadata({
            "unit": "bytes",
            "valid_range": ">= 1048576",
            "consumers": (
                "app.py",
                "core/logging_config.py",
                "queue_exporter.py",
                "rq_worker_wrapper.py",
            ),
        }),
    )
    file_backup_count: int = Field(
        default=5,
        ge=1,
        le=50,
        json_schema_extra=setting_field_metadata({
            "unit": "files",
            "valid_range": "1..50",
            "consumers": (
                "app.py",
                "core/logging_config.py",
                "queue_exporter.py",
                "rq_worker_wrapper.py",
            ),
        }),
    )

    model_config = {
        **setting_group_metadata({
            "restart": SettingRestart.SERVICE,
            "consumers": (
                "app.py",
                "core/logging_config.py",
                "queue_exporter.py",
                "rq_worker_wrapper.py",
            ),
        }),
    }

    @property
    def file_retention_bytes(self) -> int:
        """Upper bound of one file-log family: active file plus backups.

        A ``RotatingFileHandler`` keeps ``backup_count`` rolled files beside the
        active one, so the family ceiling is ``file_max_bytes *
        (file_backup_count + 1)``. It is reserved as ``L`` in the budget and is
        never measured into the artefact counter, so a rotation mid-admission
        cannot change a decision. It is defined for exactly one writer per path.
        """
        return self.file_max_bytes * (self.file_backup_count + 1)


class ChartsSettings(BaseModel):
    """Chart settings reserved for compatibility; no runtime consumer reads them.

    These fields remain accepted so a legacy ``CHARTS__*`` key still parses, but
    chart rendering moved to the SPA and nothing in ``src/`` reads the group.
    The owning metadata marks the group reserved/unused so the generated catalog
    does not present it as a live operator control. Deletion is deferred until
    the configuration owner can confirm the compatibility contract.
    """

    default_colors: list[str] = Field(
        default=[
            "#1f77b4",
            "#ff7f0e",
            "#2ca02c",
            "#d62728",
            "#9467bd",
            "#8c564b",
            "#e377c2",
            "#7f7f7f",
        ],
        json_schema_extra=setting_field_metadata({"unit": "hex color"}),
    )

    class YOYSettings(BaseModel):
        """Year-over-year comparison settings."""

        class CurrentYearStyle(BaseModel):
            line: dict[str, Any] = {"dash": "solid", "width": 3}

        class PreviousYearStyle(BaseModel):
            line: dict[str, Any] = {"dash": "dash", "width": 2}

        current_year_style: CurrentYearStyle = CurrentYearStyle()
        previous_year_style: PreviousYearStyle = PreviousYearStyle()

    yoy: YOYSettings = YOYSettings()

    class LayoutSettings(BaseModel):
        template: str = "plotly_white"
        margin: dict[str, int] = {"l": 50, "r": 50, "t": 50, "b": 50}

    layout: LayoutSettings = LayoutSettings()

    model_config = {
        **setting_group_metadata({
            "classification": SettingClassification.DESIGN,
            "visibility": SettingVisibility.INTERNAL,
            "restart": SettingRestart.PROCESS,
            "reserved": True,
        }),
    }


def _packaged_settings_yaml_path() -> Path:
    """Return the path of the packaged YAML settings document.

    A private module-level helper rather than an inline expression inside
    ``Settings.settings_customise_sources`` so a test can point the YAML source
    at a synthetic document. It adds no supported setting, no ENV switch and no
    ``Settings`` field, and does not change source priority. The packaged file
    always exists (it may be comment-only), so resolving this path never
    changes missing-file behaviour.
    """
    return Path(__file__).parent / "settings" / "app.yaml"


class DerivedSettingMetadata(TypedDict):
    """Documentation record for a value derived from settings fields.

    A derived value has no field, no ENV key and no default of its own: the
    record states the formula and the property that owns it so the inventory can
    name the derivation without ever resolving a value. ``source_property`` is
    the ``Settings`` property name, and the catalog test asserts it still exists.
    """

    concept: str
    formula: str
    unit: str
    classification: SettingClassification
    visibility: SettingVisibility
    source_property: str


# Derived configuration values, declared beside the properties that own them.
# Formulas only - never a value, and never a resolved URL: two of them embed a
# credential, so the record is classification=secret and carries no output.
DERIVED_SETTINGS: Final[tuple[DerivedSettingMetadata, ...]] = (
    {
        "concept": "Settings.max_file_size",
        "formula": "upload.max_file_size_mb * 1024 * 1024",
        "unit": "bytes",
        "classification": SettingClassification.DERIVED,
        "visibility": SettingVisibility.OPERATOR,
        "source_property": "max_file_size",
    },
    {
        "concept": "Settings.allowed_file_types",
        "formula": "[extension.value for extension in upload.allowed_extensions]",
        "unit": "extension",
        "classification": SettingClassification.DERIVED,
        "visibility": SettingVisibility.PUBLIC,
        "source_property": "allowed_file_types",
    },
    {
        "concept": "Settings.DATABASE_URL",
        "formula": (
            "postgresql+asyncpg://database.user:database.password@"
            "database.host:database.port/database.dbname; refused without a "
            "password in production and staging"
        ),
        "unit": "dsn",
        "classification": SettingClassification.SECRET,
        "visibility": SettingVisibility.SECRET,
        "source_property": "DATABASE_URL",
    },
    {
        "concept": "Settings.TEST_DATABASE_URL",
        "formula": (
            "postgresql+asyncpg://database.user:database.password@"
            "database.host:database.port/database.test_dbname"
        ),
        "unit": "dsn",
        "classification": SettingClassification.SECRET,
        "visibility": SettingVisibility.SECRET,
        "source_property": "TEST_DATABASE_URL",
    },
    {
        "concept": "Settings.TEST_ADMIN_DATABASE_URL",
        "formula": (
            "postgresql+asyncpg://database.admin_user:database.admin_password@"
            "database.host:database.port/postgres"
        ),
        "unit": "dsn",
        "classification": SettingClassification.SECRET,
        "visibility": SettingVisibility.SECRET,
        "source_property": "TEST_ADMIN_DATABASE_URL",
    },
    {
        "concept": "Settings.per_batch_ceiling_bytes",
        "formula": (
            "managed_batch.max_total_compressed_bytes "
            "+ managed_batch.max_attempts * managed_batch.max_intermediate_bytes"
        ),
        "unit": "bytes",
        "classification": SettingClassification.DERIVED,
        "visibility": SettingVisibility.OPERATOR,
        "source_property": "per_batch_ceiling_bytes",
    },
    {
        "concept": "Settings.budget_enabled",
        "formula": "upload.data_volume_budget_bytes > 0",
        "unit": "boolean",
        "classification": SettingClassification.DERIVED,
        "visibility": SettingVisibility.OPERATOR,
        "source_property": "budget_enabled",
    },
    {
        "concept": "Settings.logging.file_retention_bytes",
        "formula": "logging.file_max_bytes * (logging.file_backup_count + 1)",
        "unit": "bytes",
        "classification": SettingClassification.DERIVED,
        "visibility": SettingVisibility.OPERATOR,
        "source_property": "file_retention_bytes",
    },
)


class Settings(BaseSettings):
    """Application configuration using pydantic-settings.

    All settings are loaded from environment variables, .env file,
    Docker secrets and YAML file with proper priority.
    """

    # --- App ---
    environment: EnvironmentEnum = Field(
        default=EnvironmentEnum.DEVELOPMENT,
        alias="ENV",
        json_schema_extra=setting_field_metadata({
            "unit": "tier",
            "restart": SettingRestart.SERVICE,
        }),
    )
    debug: bool = Field(
        default=False,
        json_schema_extra=setting_field_metadata({
            "unit": "boolean",
            "consumers": ("app.py",),
        }),
    )
    app: AppSettings = AppSettings()
    email: EmailSettings = EmailSettings()

    # --- Database ---
    database: DatabaseSettings = DatabaseSettings()

    # --- JWT ---
    jwt: JWTSettings = JWTSettings()

    # --- Upload ---
    upload: UploadSettings = UploadSettings()
    managed_batch: ManagedBatchSettings = Field(default_factory=ManagedBatchSettings)
    queue: QueueSettings = QueueSettings()

    # --- Data ---
    data: DataSettings = DataSettings()

    # --- Frontend ---
    frontend: FrontendSettings = FrontendSettings()

    # --- Redis ---
    redis: RedisSettings = RedisSettings()

    # --- Logging ---
    logging: LoggingSettings = LoggingSettings()

    # --- Charts ---
    charts: ChartsSettings = ChartsSettings()

    # --- CORS ---
    cors_origins: list[str] = Field(
        default=[],
        json_schema_extra=setting_field_metadata({
            "unit": "origin",
            "visibility": SettingVisibility.PUBLIC,
            "restart": SettingRestart.SERVICE,
            "consumers": ("app.py",),
        }),
    )

    # --- Admin ---
    admin_username: str = Field(
        default="admin@example.com",
        alias="ADMIN_USERNAME",
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.SECRET,
            "visibility": SettingVisibility.SECRET,
            "restart": SettingRestart.SERVICE,
            "unit": "identity",
        }),
    )
    admin_password: str = Field(
        default="CHANGE_ME_ADMIN_PASSWORD",
        alias="ADMIN_PASSWORD",
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.SECRET,
            "visibility": SettingVisibility.SECRET,
            "restart": SettingRestart.SERVICE,
            "unit": "secret",
        }),
    )

    # --- Cleanup Settings ---
    logs_retention_days: int = Field(
        default=LOGS_RETENTION_DAYS_DEFAULT,
        alias="LOGS_RETENTION_DAYS",
        json_schema_extra=setting_field_metadata({
            "unit": "days",
            "consumers": ("app.py", "db/starter.py"),
        }),
    )
    stale_file_threshold_hours: int = Field(
        default=24,
        alias="STALE_FILE_THRESHOLD_HOURS",
        json_schema_extra=setting_field_metadata({
            "unit": "hours",
            "consumers": ("services/file_cleanup.py",),
        }),
    )
    stale_processing_timeout_minutes: int = Field(
        default=30,
        alias="STALE_PROCESSING_TIMEOUT_MINUTES",
        json_schema_extra=setting_field_metadata({
            "unit": "minutes",
            "consumers": ("app.py", "workers/data_worker.py"),
        }),
    )
    stale_processing_cleanup_interval_seconds: int = Field(
        default=300,
        alias="STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS",
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "consumers": ("app.py",),
        }),
    )

    # --- Rate Limiter ---
    rate_limiter_fail_closed: bool = Field(
        default=True,
        alias="RATE_LIMITER_FAIL_CLOSED",
        json_schema_extra=setting_field_metadata({
            "unit": "boolean",
            "restart": SettingRestart.SERVICE,
            "consumers": (
                "api/routes/auth.py",
                "api/routes/client_errors.py",
                "api/routes/upload.py",
                "services/ingestion_batch_service.py",
            ),
        }),
    )

    # --- Temp Password ---
    temp_password_ttl_seconds: int = Field(
        default=86400,
        alias="TEMP_PASSWORD_TTL_SECONDS",
        json_schema_extra=setting_field_metadata({
            "unit": "seconds",
            "valid_range": (
                "60..unbounded; the lower bound is enforced by "
                "validate_temp_password_ttl"
            ),
            "consumers": ("api/deps.py",),
        }),
    )

    @property
    def requires_production_guards(self) -> bool:
        """Return True when the resolved tier must carry the production guard set.

        `staging` is a declared, reachable tier that must be guarded exactly as
        production: it is a deployment step below production and inherits the same
        posture requirements. Defined once so the gate sites cannot drift apart.

        Public because the application factory has to apply the same tier decision
        the validators use; a private spelling would force it to re-implement the
        membership test or reach across the underscore.
        """
        return self.environment in (
            EnvironmentEnum.PRODUCTION,
            EnvironmentEnum.STAGING,
        )

    @field_validator("temp_password_ttl_seconds")
    @classmethod
    def validate_temp_password_ttl(cls, value: int) -> int:
        """Validate temp password TTL is at least 60 seconds.

        Args:
            value: TTL value in seconds.

        Returns:
            int: Validated TTL value.

        Raises:
            ValueError: If TTL is less than 60 seconds.
        """
        if value < 60:
            raise ValueError("TEMP_PASSWORD_TTL_SECONDS must be at least 60 seconds")
        return value

    @model_validator(mode="after")
    def validate_admin_credentials(self) -> "Settings":
        """Validate admin credentials are explicitly set in production.

        In production, default credentials are a security risk.
        This validator ensures they are explicitly set via environment variables.
        """
        if self.requires_production_guards:
            # Reject an unusable username without echoing the value. The
            # exact-weak-member case keeps its established diagnosis; the
            # unset/placeholder case gets a distinct one that names the real
            # problem instead of calling it 'too common'.
            if is_weak_admin_username(self.admin_username):
                if is_weak_credential(self.admin_username, WEAK_USERNAMES):
                    raise ValueError(
                        "Admin username is too common. "
                        "Please choose a more secure username."
                    )
                raise ValueError(
                    "Admin username is unset or still a shipped placeholder "
                    "value. Set ADMIN_USERNAME to the administrator's email "
                    "address."
                )
            # The bootstrap identity must be the address the administrator signs
            # in with, so it has to pass the same predicate as the login model.
            # Refused before any provisioning runs, with guidance that names the
            # variable rather than echoing the submitted value.
            if not is_valid_email_address(self.admin_username):
                raise ValueError(
                    "Admin username must be a valid email address so the "
                    "administrator can sign in. Set ADMIN_USERNAME to the "
                    "administrator's email address (for example "
                    "admin@your-domain.example)."
                )
            # Ordered most-specific first so an exact weak member keeps its message.
            if is_weak_admin_password(self.admin_password):
                if is_weak_credential(self.admin_password, WEAK_PASSWORDS):
                    raise ValueError(
                        "Admin password is too common. Please choose a more secure password."
                    )
                if is_placeholder_credential(self.admin_password):
                    raise ValueError(
                        "Admin password is a known placeholder value. "
                        "Set ADMIN_PASSWORD to a strong, unique password."
                    )
                if not self.admin_password.strip():
                    raise ValueError(
                        "Admin password must not be empty. "
                        "Set ADMIN_PASSWORD to a strong, unique password."
                    )
                raise ValueError(
                    "Admin password is too short. Please choose a stronger password."
                )
        else:
            # Log warning in development if defaults are used
            if is_weak_credential(self.admin_username, WEAK_USERNAMES):
                logger.warning(
                    "Using default admin username in %s environment - "
                    "set ADMIN_USERNAME for production use",
                    self.environment.value,
                )
            if is_weak_credential(self.admin_password, WEAK_PASSWORDS):
                logger.warning(
                    "Using default admin password in %s environment - "
                    "set ADMIN_PASSWORD for production use",
                    self.environment.value,
                )
        return self

    @model_validator(mode="after")
    def validate_queue_admission_relation(self) -> "Settings":
        """Keep several queue retries inside one managed admission window.

        A refused ``finalize`` is only retryable inside
        ``managed_batch.admission_timeout_seconds``; if the published
        ``queue.retry_after_seconds`` were a large fraction of that window the
        client would be told to retry into an expired batch. The shipped
        defaults satisfy this relation (``120 >= 3 * 30``).
        """
        if (
            self.queue.retry_after_seconds * 3
            > self.managed_batch.admission_timeout_seconds
        ):
            raise ValueError(
                "Queue retry interval must leave at least three retries inside "
                "the managed admission window "
                "(queue.retry_after_seconds * 3 <= "
                "managed_batch.admission_timeout_seconds)"
            )
        return self

    @model_validator(mode="after")
    def validate_debug_mode(self) -> "Settings":
        """Validate debug mode is disabled in every guarded tier.

        Debug mode exposes sensitive information and should never be enabled
        in a tier that carries the production guard set (production or staging)
        for security reasons. The refusal names the resolved tier so an
        operator in staging is not told the rule is production-only.
        """
        if self.debug and self.requires_production_guards:
            raise ValueError(
                f"debug=True is not allowed in {self.environment.value} environment"
            )
        return self

    @model_validator(mode="after")
    def validate_cors_origins_not_placeholder(self) -> "Settings":
        """Validate CORS origins do not contain placeholder values in guarded tiers.

        In production and staging, known placeholder values like '*' or example
        URLs would lead to misconfigured CORS and should be rejected with an
        error naming the resolved tier. Development and test environments allow
        these for local workflows.
        """
        if self.requires_production_guards:
            invalid_origins = [
                origin
                for origin in self.cors_origins
                if origin in CorsOriginsPlaceholder.values()
            ]
            if invalid_origins:
                raise ValueError(
                    f"Placeholder CORS origins not allowed in {self.environment.value}: "
                    f"{invalid_origins}. Please set CORS_ORIGINS to your actual "
                    f"{self.environment.value} domains."
                )
        return self

    @model_validator(mode="after")
    def validate_production_credentials(self) -> "Settings":
        """Reject known-weak credentials when running in a guarded tier.

        Extends the existing validate_admin_credentials pattern to cover
        database passwords and JWT secrets for every tier that carries the
        production guard set (production and staging). Fails fast on startup
        rather than allowing a guarded deployment with compromised credentials.
        Messages name the resolved tier so staging is not told the rule is
        production-only.
        """
        if self.requires_production_guards:
            tier = self.environment.value
            # Check database password against known-weak values.
            # The exact-set membership test stays first so an exact weak member
            # keeps its established message.
            db_password = self.database.password
            if db_password and is_weak_credential(db_password, WEAK_PASSWORDS):
                raise ValueError(
                    "DATABASE__PASSWORD is a known weak/placeholder value. "
                    f"Set a strong password for {tier}."
                )
            if db_password and is_placeholder_credential(db_password):
                raise ValueError(
                    "DATABASE__PASSWORD is a known placeholder value. "
                    f"Set a strong password for {tier}."
                )
            # Check the database admin password against the same clauses the
            # sibling db_password field carries. The exact-set membership test
            # stays first for the same reason: an exact weak member keeps its
            # established message. Without these two clauses the shipped
            # CHANGE_ME_* value and the bare weak member `postgres` would pass
            # production unexamined.
            db_admin_password = self.database.admin_password
            if db_admin_password is not None:
                if is_weak_credential(db_admin_password, WEAK_PASSWORDS):
                    raise ValueError(
                        "DATABASE__ADMIN_PASSWORD is a known weak/placeholder value. "
                        f"Set a strong password for {tier}."
                    )
                if is_placeholder_credential(db_admin_password):
                    raise ValueError(
                        "DATABASE__ADMIN_PASSWORD is a known placeholder value. "
                        f"Set a strong password for {tier}."
                    )
                if not db_admin_password.strip():
                    raise ValueError(
                        "DATABASE__ADMIN_PASSWORD must not be empty. "
                        f"Set a strong password for {tier}."
                    )
                if len(db_admin_password) < ADMIN_PASSWORD_MIN_LENGTH:
                    raise ValueError(
                        "DATABASE__ADMIN_PASSWORD is too short. "
                        f"Set a strong password for {tier}."
                    )
            # Check JWT secret against known-weak values. The exact-set test
            # stays first for the same reason.
            jwt_secret = self.jwt.secret_key
            if jwt_secret and is_weak_credential(jwt_secret, JWTSettings.WEAK_SECRETS):
                raise ValueError(
                    "JWT__SECRET_KEY is a known weak/placeholder value. "
                    f"Generate a strong secret for {tier}."
                )
            if jwt_secret and is_placeholder_credential(jwt_secret):
                raise ValueError(
                    "JWT__SECRET_KEY is a known placeholder value. "
                    f"Generate a strong secret for {tier}."
                )
        return self

    @model_validator(mode="after")
    def validate_guarded_data_volume_reserve(self) -> "Settings":
        """Refuse a zero upload reserve or budget in a guarded tier.

        Plan 06 requires a positive lower reserve before the staging writers
        admit work, and the aggregate budget is the additive guard beside it.
        Both fields keep ``ge=0`` because ``0`` is the documented escape for the
        non-guarded hermetic tier (``ENV=test``); a guarded deployment that
        exported an explicit zero would otherwise start with a capacity guard
        switched off and look validated. Each refusal names its variable, the
        deployed-tier rule and the escape, and the resolved tier, so a staging
        operator is not told the rule is production-only.
        """
        if self.requires_production_guards:
            if self.upload.data_volume_reserve_bytes <= 0:
                raise ValueError(
                    "UPLOAD__DATA_VOLUME_RESERVE_BYTES must be greater than 0 in "
                    f"{self.environment.value}: plan 06 requires a positive lower "
                    "reserve in a deployed tier. A zero reserve is allowed only in "
                    "a non-guarded tier (for example ENV=test, the hermetic harness "
                    "escape)."
                )
            if self.upload.data_volume_budget_bytes <= 0:
                raise ValueError(
                    "UPLOAD__DATA_VOLUME_BUDGET_BYTES must be greater than 0 in "
                    f"{self.environment.value}: a deployed tier requires the "
                    "aggregate artefact-and-log budget, and zero is allowed only "
                    "in a non-guarded tier (for example ENV=test, the hermetic "
                    "harness escape)."
                )
        return self

    @model_validator(mode="after")
    def validate_upload_budget_covers_one_batch(self) -> "Settings":
        """Refuse a budget that cannot fit one managed batch.

        A positive budget below ``per_batch_ceiling_bytes`` would refuse every
        managed batch's preparation reservation before it could ever fit, so the
        bound would deadlock against the workload it is meant to protect. The
        refusal names the three configured inputs and the derived ceiling so the
        operator can correct the budget or the per-batch limits. A zero budget is
        disabled and returns before the arithmetic; the guarded-tier rule for
        zero is owned by ``validate_guarded_data_volume_reserve``.
        """
        budget = self.upload.data_volume_budget_bytes
        if budget == 0:
            return self
        ceiling = self.per_batch_ceiling_bytes
        if budget < ceiling:
            raise ValueError(
                "UPLOAD__DATA_VOLUME_BUDGET_BYTES must be at least "
                f"{ceiling} bytes or 0 to disable the budget: a single "
                "managed batch can retain "
                f"{self.managed_batch.max_total_compressed_bytes} bytes of "
                "originals plus "
                f"{self.managed_batch.max_attempts} attempts x "
                f"{self.managed_batch.max_intermediate_bytes} bytes of "
                "intermediate generations, but the configured budget is "
                f"{budget} bytes"
            )
        return self

    @field_validator("cors_origins")
    @classmethod
    def validate_cors_origins(cls, value: list[str], info: ValidationInfo) -> list[str]:
        """Validate CORS origins are proper http(s) URLs.

        In production and staging a wildcard is refused outright, naming the
        resolved tier, the wildcard and how to remove it. Every other tier
        drops the wildcard and non-http(s) entries with a warning, as before.

        Args:
            value: List of CORS origins (already parsed by pydantic-settings).
            info: Validation context; carries the already-validated environment.

        Returns:
            list[str]: Validated list of CORS origins. Invalid origins are filtered out
                and a warning is logged.

        Raises:
            ValueError: If a guarded tier (production or staging) configures a
                wildcard origin.
        """
        if not isinstance(value, list):
            return []
        environment = info.data.get("environment")
        if environment in (
            EnvironmentEnum.PRODUCTION,
            EnvironmentEnum.STAGING,
        ):
            if any(str(origin) == "*" for origin in value):
                raise ValueError(
                    f"CORS wildcard '*' is not allowed in {environment.value}. "
                    "Remove '*' from CORS_ORIGINS and list your "
                    f"{environment.value} domains explicitly."
                )
        validated: list[str] = []
        for origin in value:
            parsed = urlparse(str(origin))
            if parsed.scheme in ("http", "https") and parsed.netloc:
                validated.append(str(origin))
            else:
                logger.warning(
                    "Invalid CORS origin rejected: %r (must be http:// or https:// URL)",
                    origin,
                )
        return validated

    # --- Database Migrations ---
    auto_migrate: bool = Field(
        default=False,
        json_schema_extra=setting_field_metadata({
            "unit": "boolean",
            "restart": SettingRestart.SERVICE,
            "consumers": ("app.py", "db/starter.py"),
        }),
    )
    alembic_ini_path: str = Field(
        default="alembic.ini",
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.INTERNAL,
            "unit": "path",
            "visibility": SettingVisibility.INTERNAL,
            "consumers": ("app.py",),
        }),
    )
    recreate_test_db: bool = Field(
        default=False,
        json_schema_extra=setting_field_metadata({
            "classification": SettingClassification.INTERNAL,
            "unit": "boolean",
            "visibility": SettingVisibility.INTERNAL,
            "consumers": ("db/starter.py",),
        }),
    )

    model_config = {
        "env_prefix": "",
        "env_nested_delimiter": "__",
        "case_sensitive": False,
        "extra": "ignore",
        "env_file": ".env",
        # Keep rejected values out of ValidationError rendering. Settings are
        # constructed at import (``get_config`` in ``app.py``) before logging is
        # configured, so an invalid credential would otherwise reach stderr as
        # pydantic's ``input_value=...`` repr. Field locators and the exception
        # class are preserved; only the input representation is suppressed.
        "hide_input_in_errors": True,
        **setting_group_metadata({
            "unit": "text",
            # Most top-level controls never cross the Compose boundary; the six
            # that do carry ``restart=SERVICE`` as field exceptions.
            "restart": SettingRestart.PROCESS,
        }),
    }

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Customize settings sources with correct priority order.

        Priority (highest to lowest):
        1. Environment variables (DATABASE__PASSWORD, JWT__SECRET_KEY, etc.)
        2. Docker secrets files (DATABASE__PASSWORD_FILE -> /run/secrets/db_password)
        3. .env file (for development convenience)
        4. YAML config file (app.yaml)
        5. Default values from code

        Additionally, constructor keyword arguments (`Settings(**data)`, the
        `init_settings` source) rank below all of the above — `init_settings` is
        the LAST element of the returned tuple, so pydantic-settings consults it
        last and any value supplied by a higher source (including app.yaml)
        overrides a constructor kwarg. Do not rely on `Settings(**data)` to
        override configuration; set the corresponding environment variable, or
        change the source order deliberately.

        Note: In pydantic-settings 2.x, the FIRST source in tuple has HIGHEST priority.
        """
        yaml_source = YamlConfigSettingsSource(
            settings_cls,
            yaml_file=_packaged_settings_yaml_path(),
        )
        secrets_source = SecretsFileSource(settings_cls)
        # First source has highest priority
        return (
            env_settings,
            secrets_source,
            dotenv_settings,
            yaml_source,
            init_settings,
        )

    def __init__(self, **data: Any) -> None:
        """Initialize configuration and log settings (without secrets)."""
        super().__init__(**data)
        self._log_initialization()
        self._ensure_upload_dir()
        self._log_security_warnings()

    def _log_initialization(self) -> None:
        """Log configuration initialization without exposing secrets."""
        logger.info(
            "Configuration loaded: env=%s, database_host=%s, redis_host=%s",
            self.environment,
            self.database.host,
            self.redis.host,
        )
        if self.debug:
            logger.debug("Debug mode is enabled")

    def _ensure_upload_dir(self) -> None:
        """Create directory for temporary upload files if it doesn't exist."""
        upload_path = Path(self.upload.temp_dir)
        upload_path.mkdir(parents=True, exist_ok=True)

    def _log_security_warnings(self) -> None:
        """Log security warnings for weak/default credentials in non-production.

        Checks database password, admin credentials, and JWT secret against known
        weak values and logs warnings. Does not block startup - only alerts developers.
        Every check routes through the shared helpers so this tier's signal cannot
        drift from the production guards; the placeholder prefix clause is applied
        too, which is what makes the shipped CHANGE_ME_* values visible here.
        """
        if self.requires_production_guards:
            return

        # Check database password against known-weak and placeholder values.
        if self.database.password and (
            is_weak_credential(self.database.password, WEAK_PASSWORDS)
            or is_placeholder_credential(self.database.password)
        ):
            logger.warning(
                "Weak database password detected: DATABASE__PASSWORD uses a known "
                "weak/placeholder value. Generate a strong password for production."
            )

        # Check admin credentials against known-weak values.
        if is_weak_credential(self.admin_username, WEAK_USERNAMES):
            logger.warning(
                "Weak admin username detected: ADMIN_USERNAME uses a known weak value. "
                "Set a secure username for production use."
            )

        if is_weak_credential(
            self.admin_password, WEAK_PASSWORDS
        ) or is_placeholder_credential(self.admin_password):
            logger.warning(
                "Weak admin password detected: ADMIN_PASSWORD uses a known "
                "weak/placeholder value. Set a secure password for production use."
            )

        # Check JWT secret against known-weak values.
        if self.jwt.secret_key and is_weak_credential(
            self.jwt.secret_key, JWTSettings.WEAK_SECRETS
        ):
            logger.warning(
                "Weak JWT secret detected: JWT__SECRET_KEY uses a known "
                "weak/placeholder value. Generate a strong secret for production."
            )

    @property
    def DATABASE_URL(self) -> str | None:
        """Build PostgreSQL connection URL.

        Returns None outside the guarded tiers if password is missing.
        Raises ValueError in a guarded tier (production or staging) if password
        is missing or is a placeholder, naming the resolved tier.
        """
        if not self.database.password:
            if self.requires_production_guards:
                raise ValueError(
                    f"DATABASE__PASSWORD is required in {self.environment.value}. "
                    "Set DATABASE__PASSWORD environment variable."
                )
            return None
        if self.requires_production_guards:
            if is_weak_credential(self.database.password, WEAK_PASSWORDS):
                raise ValueError(
                    "DATABASE__PASSWORD is a known placeholder value. "
                    f"Set a strong password for {self.environment.value}."
                )
        return str(self.database.database_url)

    @property
    def TEST_DATABASE_URL(self) -> str | None:
        """Construct test database URL from database settings with test dbname."""
        if not self.database.password:
            return None
        return str(
            PostgresDsn.build(
                scheme="postgresql+asyncpg",
                username=self.database.user,
                password=self.database.password,
                host=self.database.host,
                port=self.database.port,
                path=self.database.test_dbname,
            )
        )

    @property
    def TEST_ADMIN_DATABASE_URL(self) -> str | None:
        """Construct admin connection URL for test database (re)creation.

        Uses postgres superuser credentials for CREATE DATABASE operations
        which require CREATEDB privilege that the application user lacks.
        """
        if not self.database.admin_password:
            return None
        return str(
            PostgresDsn.build(
                scheme="postgresql+asyncpg",
                username=self.database.admin_user,
                password=self.database.admin_password,
                host=self.database.host,
                port=self.database.port,
                path="postgres",  # Connect to default postgres db for admin ops
            )
        )

    @property
    def test_database_url(self) -> str | None:
        """Alias for TEST_DATABASE_URL."""
        return self.TEST_DATABASE_URL

    @property
    def test_admin_database_url(self) -> str | None:
        """Alias for TEST_ADMIN_DATABASE_URL."""
        return self.TEST_ADMIN_DATABASE_URL

    @property
    def upload_temp_dir(self) -> str:
        """Read-only compatibility projection of ``UPLOAD__TEMP_DIR``.

        The value is owned by ``upload.temp_dir`` (ENV key ``UPLOAD__TEMP_DIR``,
        with the nested delimiter). This property only projects that field and
        has no setter, so no code path writes through it.
        """
        return self.upload.temp_dir

    @property
    def allowed_file_types(self) -> list[str]:
        """Return list of allowed file extensions."""
        return [ext.value for ext in self.upload.allowed_extensions]

    @property
    def lazy_threshold_mb(self) -> float:
        """Threshold in MB above which the loader builds the frame via scan_csv."""
        return self.upload.lazy_threshold_mb

    @property
    def max_file_size(self) -> int:
        """Return maximum file size in bytes."""
        return self.upload.max_file_size_mb * 1024 * 1024

    @property
    def log_level(self) -> str:
        """Alias for logging level."""
        return self.logging.level

    @property
    def log_file(self) -> str | None:
        """Alias for logging file."""
        return self.logging.log_file

    @property
    def per_batch_ceiling_bytes(self) -> int:
        """Worst-case retained bytes of one managed batch, over every attempt.

        Generation directories accumulate across attempts (nothing deletes one
        when an execution is superseded), so the ceiling adds the original
        bytes to ``max_attempts`` full intermediate footprints. It lives on
        ``Settings`` because the formula reads the sibling ``managed_batch``
        group, which ``UploadSettings`` cannot see.
        """
        return (
            self.managed_batch.max_total_compressed_bytes
            + self.managed_batch.max_attempts
            * self.managed_batch.max_intermediate_bytes
        )

    @property
    def budget_enabled(self) -> bool:
        """Whether the aggregate retained-byte budget is enforced."""
        return self.upload.data_volume_budget_bytes > 0

    @property
    def file_retention_bytes(self) -> int:
        """Projection of the file-log family ceiling for the derived register."""
        return self.logging.file_retention_bytes


# Cached configuration instance
_settings: Settings | None = None


def get_config(*, reload: bool = False) -> Settings:
    """Return configuration instance.

    Uses singleton pattern with caching to ensure
    a single configuration source in the application.

    Args:
        reload: If True, force reload of configuration from environment.
            Primarily useful for testing with different configs.

    Returns:
        Settings: Configuration instance.
    """
    global _settings
    if _settings is None or reload:
        _settings = Settings()
    return _settings


def clear_config_cache() -> None:
    """Clear the cached configuration instance.

    Primarily useful for testing scenarios where different
    configuration instances need to be tested.
    """
    global _settings
    _settings = None
