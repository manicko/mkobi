from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from mkobi.models.dashboard_name import DashboardName
from mkobi.models.dashboard_package import (
    DashboardPackageBinding,
    DashboardPackageDataState,
)
from mkobi.models.enums import AggregationFunctionEnum, DashboardPermission, GraphType
from mkobi.models.layout import LayoutRead

# The single published bound for a dashboard description. ``DashboardCreate`` and
# ``DashboardUpdate`` both point at it so the write contract cannot diverge
# between create and update. The contract generator projects this bound into the
# client form schema (task 225), so it is the one authority for the number.
DASHBOARD_DESCRIPTION_MAX_LENGTH: int = 200


class EvaluableFilterType(StrEnum):
    """The closed vocabulary of filter controls the aggregate read can evaluate.

    This is deliberately **not** ``mkobi.models.enums.FilterType``. That enum is
    the *storage* vocabulary (a live PostgreSQL enum whose labels are inert and
    whose retirement is ``C14-17``); this one is the set of declared types a
    submitted filter value can actually be evaluated against. Aliasing the two
    would make the storage enum authoritative over evaluability and recreate the
    defect this boundary closes.

    ``range`` is absent on purpose: ``D-16-2`` removed it until a range
    definition exists, and this model is where a stored ``range`` is refused
    **by name** -- on a dashboard save, naming one field, which cannot blank an
    already-rendered dashboard.
    """

    SELECT = "select"
    MULTISELECT = "multiselect"
    DATE = "date"


class EffectiveFilterOrigin(StrEnum):
    """Which input produced an effective filter definition.

    ``config`` is a stored ``DashboardConfig.filters`` declaration, ``binding``
    is a ``Filter`` row bound to the dashboard. A definition produced by both
    publishes both members in this order, so ``origins`` alone distinguishes a
    config-only definition, a binding-only definition and a matching one.
    """

    CONFIG = "config"
    BINDING = "binding"


class FilterAvailability(StrEnum):
    """Whether a published filter control can be evaluated against stored rows.

    This is the readiness verdict, derived per request from published evidence
    (see ``services.effective_filters.filter_readiness``) and never stored:

    * ``ready`` -- the canonical field is addressable in the stored rows;
    * ``unavailable`` -- the rows exist but the field cannot be addressed yet,
      so a filtered read would silently serve an empty chart;
    * ``no_data`` -- the dashboard has no stored rows at all, which is the
      ordinary zero-row answer, not an unavailability.
    """

    READY = "ready"
    UNAVAILABLE = "unavailable"
    NO_DATA = "no_data"


class FilterUnavailableReason(StrEnum):
    """Why a published control is ``unavailable``, discriminated for the client.

    ``dimension_absent`` -- the stored rows do not carry the canonical key:
    data published before the field became canonical. ``generation_mixed`` --
    the rows carry both the canonical key and the pre-cutover bound-name key,
    so a filtered read would serve only the post-cutover subset. Both have the
    same remedy (re-run processing) and the same client behaviour, so they are
    two values of one reason rather than two error codes.
    """

    DIMENSION_ABSENT = "dimension_absent"
    GENERATION_MIXED = "generation_mixed"


class EffectiveFilterConflictReason(StrEnum):
    """Why a resolved field cannot be rendered or needs operator attention.

    ``filter_type_not_evaluable``, ``conflicting_declarations`` and
    ``conflicting_bindings`` are blocking: the field is reported but no control
    is published for it. ``duplicate_bindings`` is advisory: the control is
    renderable and the operator only has a redundant binding to remove. There is
    no separate ``blocking`` flag on the wire -- the presence of a definition for
    the same field already says whether a control can be rendered.
    """

    FILTER_TYPE_NOT_EVALUABLE = "filter_type_not_evaluable"
    CONFLICTING_DECLARATIONS = "conflicting_declarations"
    CONFLICTING_BINDINGS = "conflicting_bindings"
    DUPLICATE_BINDINGS = "duplicate_bindings"


#: A stored option/default scalar. It is a plain aliased union (not a PEP 695
#: ``type`` alias) so Pydantic inlines it into an ``anyOf`` of
#: string/integer/number/boolean: the generated client sees
#: ``string | number | boolean`` and no extra component is published.
EffectiveFilterOptionValue = str | int | float | bool


class EffectiveFilterOption(BaseModel):
    """One normalized static selectable option.

    ``label`` is display text only and is never a selection key. ``value`` is
    the selection key: the declared JSON scalar for ``select``/``date`` controls
    and its text form for ``multiselect``, because the aggregate payload's array
    branch is ``list[str]``.
    """

    label: str
    value: EffectiveFilterOptionValue


class EffectiveFilterDefinition(BaseModel):
    """One typed, renderable filter control for a dashboard.

    ``field`` is the canonical key shared with the stored declaration, the bound
    filter row and the aggregate read predicate; it is the stored/declared
    string verbatim. ``name`` is display text only. ``type`` is always a member
    of :class:`EvaluableFilterType`, and ``multi`` is derived from it rather
    than copied from a stored ``multi`` so the two cannot disagree. ``options``
    is required and never null (empty means "no static options"); ``default`` is
    ``None`` when no default is declared and ``[]`` for an explicit clear.

    ``availability`` and ``unavailable_reason`` are the readiness verdict. The
    resolver itself is pure and cannot probe stored data, so it leaves the
    default (``ready``, no reason); the detail read overwrites both from the one
    readiness rule before publishing, and the aggregate boundary enforces the
    same rule. A consumer that publishes a definition straight from the resolver
    would claim readiness it never proved, which is why the two members are only
    ever populated by ``services.effective_filters.publish_filter_readiness``.
    """

    field: str
    name: str | None
    type: EvaluableFilterType
    multi: bool
    source: str | None
    filter_id: UUID | None
    origins: list[EffectiveFilterOrigin]
    options: list[EffectiveFilterOption]
    default: list[EffectiveFilterOptionValue] | None
    availability: FilterAvailability = FilterAvailability.READY
    unavailable_reason: FilterUnavailableReason | None = None


class EffectiveFilterConflictSource(BaseModel):
    """One input that took part in a conflict, with its raw type label.

    Raw labels (``"range"``, ``"select"``, ...) are published rather than
    :class:`EvaluableFilterType` members because a conflict may involve a type
    that has no evaluable member at all.
    """

    origin: EffectiveFilterOrigin
    filter_id: UUID | None
    name: str | None
    type: str | None


class EffectiveFilterConflict(BaseModel):
    """A field an operator must reconcile, reported by field.

    ``definitions`` and ``conflicts`` are complementary: every resolved field
    appears in at least one of them. A field appears only in ``conflicts`` when
    no control can be rendered; it appears in both when the control is
    renderable but the configuration is suspicious.
    """

    field: str
    reason: EffectiveFilterConflictReason
    sources: list[EffectiveFilterConflictSource]


class EffectiveFilters(BaseModel):
    """The effective-filter projection published on the dashboard detail read.

    ``definitions`` is ordered by declaration order first and then binding-only
    fields by ``(name, filter_id)``; ``conflicts`` is ordered by field. Both
    lists are required and never null: an empty list is a fact, while a ``null``
    projection means "not applicable" (a package-bound dashboard) or "not
    computed" (the admin list).
    """

    definitions: list[EffectiveFilterDefinition]
    conflicts: list[EffectiveFilterConflict]


class DashboardFilterConfig(BaseModel):
    """One declared dashboard filter, as submitted to a write boundary.

    This element validates a **submission**; it does not own the stored shape.
    ``DashboardConfig.filters`` stays ``list[dict[str, Any]] | None`` so the
    read path (``DashboardRead.config``) keeps passing every already-stored
    element through byte-for-byte. ``extra="allow"`` preserves and passes
    through any additional keys an operator stored (``options``, ``default``,
    ``min``, ``max`` ...) instead of silently deleting them on a save round
    trip. ``type`` is the closed ``EvaluableFilterType`` vocabulary, so a
    declared ``range`` is refused with a named field.

    Deliberately absent here are typed ``options``/``default``: declaring them
    on the write element would validate on save and could refuse a
    configuration the read path still must accept. The normalized, published
    form of those keys is :class:`EffectiveFilters` on the response DTO, and
    the stored form is never rewritten by that projection.
    """

    model_config = ConfigDict(extra="allow")

    field: str
    type: EvaluableFilterType
    source: str | None = None
    multi: bool | None = None


class _DashboardConfigBase[T](BaseModel):
    """Shared shape of the dashboard config, parameterised by its filter element.

    ``T`` is the element type of ``filters``: ``dict[str, Any]`` for the
    storage/read shape (``DashboardConfig``) and ``DashboardFilterConfig`` for
    the write-boundary shape (``DashboardWriteConfig``). Parameterising the
    shared shape -- rather than narrowing a mutable field in a subclass -- keeps
    both concrete models independently typed without a subclass override mypy
    would reject.
    """

    package_binding: DashboardPackageBinding | None = None
    package_data_state: DashboardPackageDataState | None = None
    graph_types: list[GraphType]
    filters: list[T] | None = None
    aggregations: list[dict[str, Any]] | None = None
    charts: list[dict[str, Any]] | None = None
    title: str | None = None
    description: str | None = None


class DashboardConfig(_DashboardConfigBase[dict[str, Any]]):
    """Dashboard configuration model -- the storage and read shape.

    ``filters`` is the tolerant ``list[dict[str, Any]] | None``: this is
    simultaneously what ``DashboardService`` stores (``model_dump``) and what
    ``DashboardRead.config`` serves, so it must keep today's passthrough
    behaviour byte-for-byte. A stored ``range`` element reads back unchanged.
    """

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "graph_types": ["bar", "line"],
                "filters": [
                    {"field": "year", "type": "select"},
                    {"field": "category", "type": "multiselect"},
                ],
                "aggregations": [
                    {"type": "sum", "field": "revenue"},
                    {"type": AggregationFunctionEnum.MEAN, "field": "sales"},
                ],
                "charts": [
                    {
                        "type": "bar",
                        "x": "category",
                        "y": "revenue",
                        "title": "Revenue by Category",
                    }
                ],
                "title": "Sales Dashboard",
                "description": "Overview of sales performance",
            }
        },
    )


class DashboardWriteConfig(_DashboardConfigBase[DashboardFilterConfig]):
    """The write-boundary shape of the dashboard config.

    Identical to ``DashboardConfig`` except that each ``filters`` element is a
    validated ``DashboardFilterConfig``. Used by ``DashboardCreate`` and
    ``DashboardUpdate`` only; ``DashboardRead.config`` keeps the tolerant
    ``DashboardConfig``, so this typing is **write-only** and never makes a read
    refuse an already-stored value.
    """

    model_config = ConfigDict(from_attributes=True)


class DashboardCreate(BaseModel):
    """Model for creating new dashboard.

    A closed write envelope: ``extra="forbid"`` refuses an undeclared top-level
    key with a field-level 422 rather than silently dropping it. The nested
    ``DashboardWriteConfig`` (filters, charts, aggregations) and the read shape
    ``DashboardRead`` stay tolerant -- plan 16 owns presentation extensions.
    """

    name: DashboardName
    description: str | None = Field(None, max_length=DASHBOARD_DESCRIPTION_MAX_LENGTH)
    config: DashboardWriteConfig = DashboardWriteConfig(graph_types=[GraphType.BAR])
    layout_id: UUID | None = None

    model_config = ConfigDict(
        extra="forbid",
        from_attributes=True,
        json_schema_extra={
            "example": {
                "name": "Sales Dashboard",
                "description": "Overview of sales performance",
                "config": {
                    "graph_types": ["bar", "line"],
                    "filters": [{"field": "year", "type": "select"}],
                    "charts": [
                        {
                            "type": "bar",
                            "x": "category",
                            "y": "revenue",
                        }
                    ],
                },
                "layout_id": "550e8400-e29b-41d4-a716-446655440000",
            }
        },
    )


class DashboardRead(BaseModel):
    """Model for reading dashboard data.

    Note: The `permission` field is NOT a database column. It is injected at runtime
    by the service layer based on the requesting user's access level. When constructing
    DashboardRead from ORM, the permission must be provided explicitly via the
    `_dashboard_to_read` method or by passing permission to the constructor.

    ``effective_filters`` is the additive effective-filter projection: it is
    ``None`` when it is not applicable (a package-bound dashboard) or not
    computed (the admin list), and an :class:`EffectiveFilters` value --
    possibly with empty lists -- otherwise. ``config`` keeps the stored shape
    unchanged; the projection is derived, never stored.
    """

    id: UUID
    name: str
    description: str | None
    config: DashboardConfig
    permission: DashboardPermission
    layout_id: UUID | None = None
    layout: LayoutRead | None = None
    effective_filters: EffectiveFilters | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "550e8400-e29b-41d4-a716-446655440000",
                "name": "Sales Dashboard",
                "description": "Overview of sales performance",
                "config": {
                    "graph_types": ["bar", "line"],
                    "filters": [{"field": "year", "type": "select"}],
                },
                "permission": "admin",
                "layout_id": "550e8400-e29b-41d4-a716-446655440001",
                "layout": {
                    "id": "550e8400-e29b-41d4-a716-446655440001",
                    "name": "sales_layout",
                    "definition": {"grid": []},
                    "created_at": "2026-05-04T18:00:00+03:00",
                },
                "created_at": "2026-04-24T16:02:46+03:00",
                "updated_at": "2026-04-24T16:02:46+03:00",
            }
        },
    )


class DashboardUpdate(BaseModel):
    """Model for updating dashboard."""

    name: DashboardName | None = None
    description: str | None = Field(None, max_length=DASHBOARD_DESCRIPTION_MAX_LENGTH)
    config: DashboardWriteConfig | None = None
    layout_id: UUID | None = None

    @field_validator("name", mode="before")
    @classmethod
    def reject_explicit_null_name(cls, v: object) -> object:
        """Refuse an explicit ``null`` while an omitted field keeps patch semantics.

        The field is optional so a caller can patch an unrelated attribute, but
        the ``name`` column is NOT NULL: a provided ``None`` would otherwise be
        written as null. Defaults are not validated, so this runs only when the
        caller supplied the key; ``exclude_unset`` then never emits the field.
        """
        if v is None:
            raise ValueError("Dashboard name cannot be null")
        return v

    model_config = ConfigDict(
        extra="forbid",
        from_attributes=True,
        json_schema_extra={
            "example": {
                "name": "Updated Sales Dashboard",
                "description": "Updated description",
                "config": {
                    "graph_types": ["bar", "line", "pie"],
                    "filters": [{"field": "year", "type": "select"}],
                },
                "layout_id": "550e8400-e29b-41d4-a716-446655440001",
            }
        },
    )


class DashboardSummary(BaseModel):
    """Model for dashboard list view with the caller's effective permission.

    ``permission`` is resolved once by the service layer: a global administrator
    reports the ``admin`` override without a stored access row, and every other
    principal reports exactly its stored dashboard grant.
    """

    id: UUID
    name: str
    description: str | None
    permission: DashboardPermission
    created_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "550e8400-e29b-41d4-a716-446655440000",
                "name": "Sales Dashboard",
                "description": "Overview of sales performance",
                "permission": "admin",
                "created_at": "2026-04-24T16:02:46+03:00",
            }
        },
    )


class DashboardAdmin(BaseModel):
    """Model for admin dashboard list without full config."""

    id: UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
    )
