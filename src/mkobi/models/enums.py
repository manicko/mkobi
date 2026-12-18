"""Enumerations for application components.

Uses StrEnum for the application vocabulary and its serialization. The single
explicit exception is :class:`CsvLoaderLimit`, an IntEnum for a shared numeric
loader bound that Pydantic field constraints compare directly.
"""

from enum import IntEnum, StrEnum


class UserRole(StrEnum):
    """System user roles."""

    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"


class DashboardPermission(StrEnum):
    """Dashboard access levels."""

    VIEW = "view"
    EDIT = "edit"
    ADMIN = "admin"


class GraphType(StrEnum):
    """Chart types."""

    BAR = "bar"
    LINE = "line"
    PIE = "pie"
    TABLE = "table"
    SCATTER = "scatter"


class FilterType(StrEnum):
    """Filter types."""

    SELECT = "select"
    MULTISELECT = "multiselect"
    RANGE = "range"
    DATE = "date"


class RegistrationStatus(StrEnum):
    """Registration request statuses."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class UploadMode(StrEnum):
    """Data upload modes."""

    OVERWRITE = "overwrite"
    APPEND = "append"


class PackageAppendPolicy(StrEnum):
    """How a trusted template checks APPEND overlap against published data.

    ``DATE_ONLY`` compares stored and incoming date bounds first and, only
    inside their intersection, the exact represented dates. ``full_key`` is
    reserved for a future full-key contract and is refused by manifest
    validation until it is supported; there is no replacement mode here because
    resetting data is a separate workflow.
    """

    DATE_ONLY = "date_only"


class OverlapLevel(StrEnum):
    """How an APPEND batch's incoming dates or keys meet published data.

    ``NONE`` publishes silently. ``DATE_OVERLAP`` with ``confirmation_required``
    false is an informational notice; with ``confirmation_required`` true it is
    the date-only possible-duplication warning that stops for an explicit
    ``Append anyway``. ``KEY_OVERLAP`` shares aggregate keys and stops for
    confirmation on a key-checking policy.
    """

    NONE = "none"
    DATE_OVERLAP = "date_overlap"
    KEY_OVERLAP = "key_overlap"


class AggregateMergePolicy(StrEnum):
    """How an APPEND write combines an incoming row with a stored one.

    ``REPLACE`` overwrites the stored ``metrics`` with the incoming document.
    ``ADDITIVE`` combines the managed package's additive components (measure
    sums, observation counts, pair sums, ``eligible_facts`` and coverage) and is
    selected only by the managed publication path; generic/legacy APPEND keeps
    ``REPLACE`` because it stores finished, non-additive metric values.
    """

    REPLACE = "replace"
    ADDITIVE = "additive"


class ProcessingStatus(StrEnum):
    """Data processing statuses."""

    STARTED = "started"
    UPLOADED = "uploaded"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"

    @classmethod
    def valid_transitions(cls) -> dict["ProcessingStatus", set["ProcessingStatus"]]:
        """Return valid state transitions for processing status.

        State machine: STARTED -> QUEUED -> PROCESSING -> COMPLETED/FAILED.
        STARTED -> UPLOADED is retained for backward compatibility with
        pre-deployment rows and the update_to_uploaded service method; UPLOADED
        is no longer written by the admission path.
        Terminal states (COMPLETED, FAILED) cannot transition to any other state.
        """
        return {
            cls.STARTED: {cls.QUEUED, cls.UPLOADED, cls.FAILED},
            cls.QUEUED: {cls.PROCESSING},
            cls.UPLOADED: {cls.PROCESSING, cls.FAILED},
            cls.PROCESSING: {cls.COMPLETED, cls.FAILED},
            cls.COMPLETED: set(),
            cls.FAILED: set(),
        }

    @classmethod
    def compare_and_set_transitions(
        cls,
    ) -> frozenset[tuple["ProcessingStatus", "ProcessingStatus"]]:
        """Return the deliberate compare-and-set edges applied outside the state machine.

        ``valid_transitions`` is the state machine the service validates against.
        Two writers settle a row with a conditional UPDATE that must not be a
        state-machine step:

        * the cohort-gated legacy-delivery settlement
          (``workers/data_worker.py::_settle_queued_legacy_row``), and
        * the acceptance-path compensation
          (``db/repositories/processing_log_repo.py::update_status_if_current``).

        Both move a still-``QUEUED`` row to ``FAILED`` only while it still
        carries ``QUEUED`` -- a compare-and-set that loses the race rather than
        overwriting a row another actor already moved on. That
        ``QUEUED -> FAILED`` edge is therefore deliberately absent from
        ``valid_transitions`` and declared here once, so the bypass is named
        rather than inferred from an inline comment. It adds no new state and is
        unreachable through the state machine.
        """
        return frozenset({(cls.QUEUED, cls.FAILED)})


class LeaseAcquisitionResult(StrEnum):
    """Outcome of attempting to acquire the reconciler lease.

    Three-valued on purpose: ``UNREACHABLE`` (Redis could not be contacted) must
    never collapse into ``NOT_ACQUIRED`` (Redis was reached and the lease is held
    by another worker). The first fails open (the caller must still sweep), the
    second is the one case where skipping the sweep is justified.
    """

    ACQUIRED = "acquired"
    NOT_ACQUIRED = "not_acquired"
    UNREACHABLE = "unreachable"


class ReconcilerLeaseState(StrEnum):
    """Reported state of the stale-processing reconciler lease holder.

    ``holder`` owns the lease, ``not_holder`` reached Redis but lost the race, and
    ``unprotected`` runs without a lease because Redis is unreachable. The last is
    the fail-open state and is reported as a critical condition.
    """

    UNKNOWN = "unknown"
    HOLDER = "holder"
    NOT_HOLDER = "not_holder"
    UNPROTECTED = "unprotected"


class ReconcilerOperation(StrEnum):
    """The independent operations one reconciler tick runs.

    Each operation has its own failure boundary in the periodic loop, so the
    per-operation outcome snapshot is keyed by this closed vocabulary. The values
    are stable identifiers, not display strings, so they can be serialized on the
    health surface without translation.
    """

    CLEANUP_STALE_PROCESSING_LOGS = "cleanup_stale_processing_logs"
    MARK_ORPHANED_UPLOADED_LOGS_FAILED = "mark_orphaned_uploaded_logs_failed"
    SETTLE_ABANDONED_LEGACY_DELIVERIES = "settle_abandoned_legacy_deliveries"
    CLEANUP_STALE_TEMP_FILES = "cleanup_stale_temp_files"
    RECONCILE_MANAGED_BATCHES = "reconcile_managed_batches"


class ReconcilerHeartbeatState(StrEnum):
    """State of the holder-bound aggregate reconciler heartbeat.

    The heartbeat is a short-TTL record written only by the current lease
    holder. ``live`` means the record is bound to the replica that currently
    owns the lease, so it may be read as the deployment-wide signal. ``stale``
    means a record exists but belongs to a previous holder (or cannot be
    trusted), so it must never be read as a live signal. ``unknown`` means no
    record has been published yet and ``unavailable`` means Redis could not be
    reached to read it.
    """

    LIVE = "live"
    STALE = "stale"
    UNKNOWN = "unknown"
    UNAVAILABLE = "unavailable"


class HealthStatus(StrEnum):
    """Health vocabulary for the /health and /health/detailed surface.

    One named home for every status and component-state value the two health
    handlers publish, so no handler carries a bare status literal.

    The overall-status and component-state values are disjoint facets in
    practice (an overall status is ``healthy``/``unhealthy``; a component state
    is one of the connectivity or reconciler values), but they are one closed
    vocabulary and share one type. The reconciler's ``OK``/``STARTING``/
    ``NOT_STARTED`` values mirror the ``ReconcilerLeaseState`` family in shape
    but are a distinct axis: ``ReconcilerLeaseState`` is the *lease election*
    outcome (whose enum keeps its own ``UNKNOWN``/``HOLDER``/``NOT_HOLDER``/
    ``UNPROTECTED`` members), while this status reports *liveness* of the sweep
    loop. They are not folded together because neither is derivable from the
    other and the endpoint publishes both side by side.
    """

    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    OK = "ok"
    STARTING = "starting"
    NOT_STARTED = "not_started"


class EnvironmentEnum(StrEnum):
    """Application environments."""

    PRODUCTION = "production"
    STAGING = "staging"
    DEVELOPMENT = "development"
    TEST = "test"


class MimeTypeEnum(StrEnum):
    """Allowed MIME types for uploaded files.

    Carries the single admissible MIME-to-extension mapping. This is the one
    place a detected MIME type becomes the extension of a stored artefact, so
    the mapping lives on the enum (project rule: all fixed values are enums,
    not module-level dicts) and ``FileExtensionEnum`` stays consistent with it.
    """

    TEXT_CSV = "text/csv"
    APPLICATION_GZIP = "application/gzip"
    APPLICATION_X_GZIP = "application/x-gzip"

    @classmethod
    def allowed_values(cls) -> list[str]:
        """Returns list of allowed MIME types."""
        return [member.value for member in cls]

    @property
    def extension(self) -> "FileExtensionEnum":
        """Return the stored-file extension a detected MIME type maps to.

        Both gzip verdicts map to ``.csv.gz``; ``text/csv`` maps to ``.csv``.
        The stored extension is derived from the detector's verdict at
        admission, so a stored name can never claim a compression the bytes do
        not have.
        """
        if self in (MimeTypeEnum.APPLICATION_GZIP, MimeTypeEnum.APPLICATION_X_GZIP):
            return FileExtensionEnum.CSV_GZ
        return FileExtensionEnum.CSV


class FileExtensionEnum(StrEnum):
    """Allowed file extensions."""

    CSV = "csv"
    CSV_GZ = "csv.gz"

    @classmethod
    def allowed_values(cls) -> list[str]:
        """Returns list of allowed file extensions."""
        return [member.value for member in cls]


class CsvLoaderLimit(IntEnum):
    """Numeric bounds shared by the CSV loader and configuration validation.

    ``IntEnum`` is a deliberate exception to the module's StrEnum vocabulary:
    Pydantic ``Field(le=...)`` compares the member numerically, so the loader
    ceiling stays one executable value instead of a duplicated literal.
    """

    MAX_FILE_BYTES = 1073741824


# Additional enums used in dashboards


class ButtonVariant(StrEnum):
    """Button style variants."""

    PRIMARY = "primary"
    SECONDARY = "secondary"
    SUCCESS = "success"
    DANGER = "danger"
    WARNING = "warning"
    INFO = "info"
    LIGHT = "light"
    DARK = "dark"


class ComponentSize(StrEnum):
    """Component sizes."""

    SMALL = "sm"
    MEDIUM = "md"
    LARGE = "lg"


class OrientationEnum(StrEnum):
    """Chart orientation."""

    VERTICAL = "v"
    HORIZONTAL = "h"


class BarmodeEnum(StrEnum):
    """Bar chart display mode."""

    GROUP = "group"
    STACK = "stack"


class YoyModeEnum(StrEnum):
    """Year-over-year comparison display mode."""

    ABSOLUTE = "absolute"
    PERCENT = "percent"


class AggregationFunctionEnum(StrEnum):
    """Data aggregation functions."""

    SUM = "sum"
    MEAN = "mean"
    COUNT = "count"
    MIN = "min"
    MAX = "max"
    MEDIAN = "median"
    STD = "std"
    VAR = "var"
    FIRST = "first"
    LAST = "last"


class FilterOperatorEnum(StrEnum):
    """Data filtering operators."""

    EQ = "=="
    NE = "!="
    GT = ">"
    LT = "<"
    GTE = ">="
    LTE = "<="


class PackageDataStatus(StrEnum):
    """Compatibility of the last published package dataset."""

    EMPTY = "empty"
    COMPATIBLE = "compatible"
    REUPLOAD_REQUIRED = "reupload_required"


class PackageDiffAction(StrEnum):
    """Semantic reconciliation operations."""

    CREATE = "create"
    UPDATE = "update"
    REMOVE = "remove"


class PackageEntityKind(StrEnum):
    """Kinds addressed by package reconciliation."""

    DASHBOARD = "dashboard"
    GRAPH = "graph"
    FILTER = "filter"
    LAYOUT = "layout"
    PROCESSING = "processing"


class ErrorCode(StrEnum):
    """Centralized error codes for all API errors.

    Categories organized by functional area. All codes use UPPER_SNAKE_CASE
    convention for type safety and easy serialization.
    """

    # General errors
    INTERNAL_ERROR = "INTERNAL_ERROR"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    RATE_LIMIT_EXCEEDED = "RATE_LIMIT_EXCEEDED"
    # HTTP method errors: the route exists but the request used a method it does
    # not support. Served with the framework's ``Allow`` header preserved.
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"

    # Authentication errors
    AUTHENTICATION_FAILED = "AUTHENTICATION_FAILED"
    TOKEN_REVOKED = "TOKEN_REVOKED"
    INVALID_TOKEN = "INVALID_TOKEN"

    # Authorization errors
    PERMISSION_DENIED = "PERMISSION_DENIED"
    INSUFFICIENT_PERMISSIONS = "INSUFFICIENT_PERMISSIONS"
    ACCESS_DENIED = "ACCESS_DENIED"

    # Resource errors
    NOT_FOUND = "NOT_FOUND"
    DASHBOARD_NOT_FOUND = "DASHBOARD_NOT_FOUND"
    DASHBOARD_PACKAGE_DATA_INCOMPATIBLE = "DASHBOARD_PACKAGE_DATA_INCOMPATIBLE"
    # The all-graphs aggregate read found more charts than the configured
    # ceiling allows. This is a server-side, externally drifted state: the
    # request is refused as a whole, and single-graph or graph-management access
    # is the recovery path. Distinct from the creation refusal below because the
    # disposition differs (500 read refusal versus 409 creation refusal).
    DASHBOARD_CHART_LIMIT_DRIFT = "DASHBOARD_CHART_LIMIT_DRIFT"
    USER_NOT_FOUND = "USER_NOT_FOUND"
    GRAPH_NOT_FOUND = "GRAPH_NOT_FOUND"
    FILTER_NOT_FOUND = "FILTER_NOT_FOUND"
    LAYOUT_NOT_FOUND = "LAYOUT_NOT_FOUND"
    PROCESSING_CONFIG_NOT_FOUND = "PROCESSING_CONFIG_NOT_FOUND"

    # Validation errors
    VALIDATION_ERROR = "VALIDATION_ERROR"
    INVALID_EMAIL = "INVALID_EMAIL"
    INVALID_PASSWORD = "INVALID_PASSWORD"
    MISSING_REQUIRED_FIELD = "MISSING_REQUIRED_FIELD"
    INVALID_FIELD_VALUE = "INVALID_FIELD_VALUE"

    # File errors
    FILE_UPLOAD_ERROR = "FILE_UPLOAD_ERROR"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    INVALID_FILE_TYPE = "INVALID_FILE_TYPE"
    FILE_PROCESSING_ERROR = "FILE_PROCESSING_ERROR"
    # Storage capacity is a temporary, retryable condition: the staging volume
    # cannot currently accept the declared bytes above the configured reserve.
    # Distinct from FILE_TOO_LARGE, which is a permanent refusal of the input.
    UPLOAD_STORAGE_UNAVAILABLE = "UPLOAD_STORAGE_UNAVAILABLE"
    # Queue work pressure is a temporary, retryable condition: the shared RQ
    # queue (waiting jobs plus outstanding admission permits) is at its derived
    # depth, so new intake is refused before anything durable exists. Distinct
    # from SERVICE_UNAVAILABLE, which carries no finite retry promise.
    UPLOAD_QUEUE_UNAVAILABLE = "UPLOAD_QUEUE_UNAVAILABLE"

    # Conflict errors
    EMAIL_ALREADY_EXISTS = "EMAIL_ALREADY_EXISTS"
    FILTER_ALREADY_BOUND = "FILTER_ALREADY_BOUND"
    DUPLICATE_RESOURCE = "DUPLICATE_RESOURCE"
    # A recoverable cache-generation conflict: the caller requested a published
    # generation that no longer matches the current one. Distinct from
    # DASHBOARD_PACKAGE_DATA_INCOMPATIBLE (real retained-semantics drift): a
    # stale client simply refetches the whole dashboard under the new generation.
    DASHBOARD_PACKAGE_GENERATION_CONFLICT = "DASHBOARD_PACKAGE_GENERATION_CONFLICT"
    # The target's state makes this read inapplicable: the dashboard is
    # package-bound, and the legacy flat projection has no field for a managed
    # chart result or its coverage. The remedy is the package-query operation.
    DASHBOARD_PACKAGE_QUERY_REQUIRED = "DASHBOARD_PACKAGE_QUERY_REQUIRED"
    # Creating or importing a chart would take the dashboard above its
    # configured chart ceiling. A client error: the caller must remove charts or
    # raise the deployment ceiling.
    DASHBOARD_CHART_LIMIT_EXCEEDED = "DASHBOARD_CHART_LIMIT_EXCEEDED"
    # A declared filter field cannot be evaluated against the dashboard's stored
    # rows yet: the dimension is absent from the stored generation, or the rows
    # mix the pre-cutover bound-name key with the canonical field. One code for
    # both states, discriminated by ``details.state``, because both have the
    # same remedy (re-run processing) and the same client behaviour (mark the
    # control unavailable while the unfiltered chart stays readable).
    DASHBOARD_FILTER_DIMENSION_UNAVAILABLE = "DASHBOARD_FILTER_DIMENSION_UNAVAILABLE"

    # Processing errors
    PROCESSING_FAILED = "PROCESSING_FAILED"
    # An upload matched no data for one or more charts, or the target dashboard
    # has no charts at all. Distinct from PROCESSING_FAILED so the durable
    # message can name the class rather than the generic failure sentence.
    PROCESSING_EMPTY_SELECTION = "PROCESSING_EMPTY_SELECTION"
    PROCESSING_IN_PROGRESS = "PROCESSING_IN_PROGRESS"
    INVALID_TRANSITION = "INVALID_TRANSITION"


class CorsOriginsPlaceholder(StrEnum):
    """Placeholder CORS origins refused by the production tier.

    The single declared vocabulary of origins that are configuration scaffolds,
    never real deployments. ``config.Settings.validate_cors_origins_not_placeholder``
    refuses them in production so an unconfigured start cannot ship
    localhost/example origins to a live deployment. A test asserts every
    placeholder origin a shipped template uses is a member, so a new template
    origin cannot slip past the guard without being declared here.
    """

    LOCALHOST_3000 = "http://localhost:3000"
    LOCALHOST_5173 = "http://localhost:5173"
    EXAMPLE_COM = "https://example.com"
    YOUR_DOMAIN_COM = "https://your-domain.com"

    @classmethod
    def values(cls) -> frozenset[str]:
        """Return the placeholder origins as a set for membership tests."""
        return frozenset(member.value for member in cls)


class PackageChartKind(StrEnum):
    """Declarative capabilities; independent of runtime GraphType support."""

    STACKED_BAR = "stacked_bar"
    SHARE_BAR = "share_bar"
    GROUPED_BAR = "grouped_bar"
    BAR_LINE = "bar_line"
    SCATTER = "scatter"


class PackageControlKind(StrEnum):
    """Controls described by packaged definitions."""

    SELECT = "select"
    MULTISELECT = "multiselect"
    DATE_INTERVAL = "date_interval"
    SEGMENTED = "segmented"
    NUMBER = "number"


class PackageScope(StrEnum):
    """Semantic scope of a resource control."""

    GLOBAL = "global"
    PROFILE = "profile"
    CHART = "chart"


class PackageBindingKind(StrEnum):
    """Distinguish row predicates from query and display state."""

    ROW = "row"
    MEASURE = "measure"
    DISPLAY_GROUP = "display_group"
    PARAMETER = "parameter"


class PackageParser(StrEnum):
    """Allowed canonical source conversions."""

    TEXT = "text"
    DATE = "date"
    DECIMAL = "decimal"
    ELIGIBILITY = "eligibility"


class PackageProcessorVersion(StrEnum):
    """Supported versions of a trusted source processor.

    A version selects one preparation contract. Version 1 refuses a blank
    declared numeric cell; version 2 records it as null, a real missing
    observation, and keeps a supplied zero as an observation.
    """

    BLANK_NUMERIC_REJECTED = "1"
    BLANK_NUMERIC_IS_NULL = "2"

    @property
    def number(self) -> int:
        """The manifest ``processor_version`` integer this member names."""
        return int(self.value)


class PackageSemanticTag(StrEnum):
    """Retained-data semantics a processor version guarantees."""

    BLANK_NUMERIC_REJECTED = "blank_numeric_rejected"
    BLANK_NUMERIC_IS_NULL = "blank_numeric_is_null"


class PackageMeasureFamily(StrEnum):
    """Rating families with invariant raw/standard duration bases."""

    ORDINARY = "ordinary"
    SALES = "sales"


class PackagePeriodPolicy(StrEnum):
    """Effective chart period and comparison semantics."""

    CALENDAR_YEAR = "calendar_year"
    COMPARABLE_YTD = "comparable_ytd"
    ISO_WEEK_PREVIOUS_YEAR = "iso_week_previous_year"
    PROFILE_YEAR = "profile_year"
    CURRENT_ISO_YTD = "current_iso_ytd"


class PackageDenominator(StrEnum):
    """Calculation population after applicable row filters and display folding."""

    NONE = "none"
    ELIGIBLE_YEAR = "eligible_year"
    DISPLAY_GROUP = "display_group"
    QUALIFYING_WEEKS = "qualifying_weeks"
    OBSERVED_WEEKS = "observed_weeks"


class PackageDefaultPolicy(StrEnum):
    """Data-dependent defaults without fixed historical values."""

    ALL = "all"
    LOADED_RANGE = "loaded_range"
    REQUIRE_CHOICE = "require_choice"
    LATEST_YEAR = "latest_year"


class PackageLabelMode(StrEnum):
    """Visible segment label calculation."""

    ABSOLUTE = "absolute"
    PERCENT = "percent"


class PackageSummaryKind(StrEnum):
    """Required per-period scatter summaries over displayed groups."""

    MEAN_AWW = "mean_aww"
    MEAN_ACTIVE_WEEKS = "mean_active_weeks"


class IngestionBatchStatus(StrEnum):
    """Durable managed ingestion lifecycle."""

    ADMITTING = "admitting"
    QUEUED = "queued"
    PREPARING = "preparing"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    PUBLISHING = "publishing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class IngestionMemberStatus(StrEnum):
    """Preparation is separate from committed publication."""

    DECLARED = "declared"
    UPLOADED = "uploaded"
    PREPARING = "preparing"
    PREPARED = "prepared"
    COMPLETED = "completed"
    FAILED = "failed"


class IngestionCleanupStatus(StrEnum):
    """Independently retryable owned artifact cleanup."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class IngestionDeliveryStatus(StrEnum):
    """Verified broker observations; outages never mean missing."""

    MISSING = "missing"
    PENDING = "pending"
    RUNNING = "running"
    TERMINAL = "terminal"


class DashboardQueryAnnotationKind(StrEnum):
    """Server-calculated presentation annotations for managed charts."""

    DURATION_AVERAGE = "duration_average"
    STACK_TOTAL = "stack_total"


class DashboardPackageCapability(StrEnum):
    """Recognized capabilities of a frozen dashboard package."""

    MEASURE_SELECTION = "measure_selection"
    DISPLAY_BRAND_FOLDING = "display_brand_folding"
    SCOPED_FILTERS = "scoped_filters"
    DAILY_BASE_REDUCTION = "daily_base_reduction"
    MIXED_BAR_LINE = "mixed_bar_line"
    HORIZONTAL_STACKS = "horizontal_stacks"
    ABSOLUTE_STACKS_PERCENT_LABELS = "absolute_stacks_percent_labels"
    DURATION_ANNOTATIONS = "duration_annotations"
    ISO_YTD_SCATTER = "iso_ytd_scatter"
    DISPLAY_GROUP_SUMMARIES = "display_group_summaries"
    PAIRED_LAYOUT = "paired_layout"
    ENTITY_SCOPE_V2 = "entity_scope_v2"


class DashboardQueryDimensionMode(StrEnum):
    """Allowed real entity dimensions for managed queries."""

    BRAND = "brand"
    ADVERTISER = "advertiser"


class DashboardQueryGroupKind(StrEnum):
    """Collision-free display group identity for managed chart results.

    A real entity named ``OTHERS`` retains its dimension and exact value. The
    pooled group has ``kind=OTHERS`` and a null value.
    """

    BRAND = "brand"
    ADVERTISER = "advertiser"
    OTHERS = "others"


class DashboardQueryRowStatus(StrEnum):
    """Availability of one chart's calculated rows within a generation."""

    COMPLETE = "complete"
    EMPTY = "empty"
    OUTPUT_LIMIT = "output_limit"
    UNAVAILABLE = "unavailable"


class DashboardQueryCoverage(StrEnum):
    """How far observed stored rows can be trusted as evidence of data.

    ``OBSERVED_ONLY`` states counters that were computed for this response: the
    observed date range, its distinct-date count and its gap flag, evidence of
    rows observed and never a source-completeness claim.

    ``UNCOMPUTED`` states that no coverage calculation was performed for this
    response. An options-only read computes no chart and no full-relation
    aggregate, so its counters are meaningless: a consumer must read the
    discriminator first and must never read an ``UNCOMPUTED`` count as an
    observed zero.
    """

    OBSERVED_ONLY = "observed_only"
    UNCOMPUTED = "uncomputed"


class DashboardQueryValueReason(StrEnum):
    """Why a nullable numerical value is unavailable.

    A known numerical zero is never represented by one of these: it is a real
    ``0``. Each reason names a distinct condition so the client can distinguish
    "no data at all" from "a zero denominator" from "an undefined ratio".
    """

    NO_DATA = "no_data"
    NO_CURRENT_DATA = "no_current_data"
    NO_PRIOR_DATA = "no_prior_data"
    ZERO_DENOMINATOR = "zero_denominator"
    NO_QUALIFYING_WEEKS = "no_qualifying_weeks"
    NO_DEFINED_AWW = "no_defined_aww"
    MISSING_ISO_WEEK = "missing_iso_week"
    OUTPUT_LIMIT = "output_limit"
