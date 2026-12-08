"""One deterministic resolver for a dashboard's effective filter definitions.

This is a **pure service-layer module**. It reads models only: it never imports
``mkobi.db.*``, never takes a database session and never queries. The single
dashboard-scoped binding query belongs to
``DashboardFilterRepository.get_bound_filter_definitions``; ``DashboardService``
runs it once per detail read and hands the prepared ``FilterRead`` list here.

The same projection is the handoff type for the aggregate read, the worker and
the readiness predicate (later blocks), so the shape is defined once here rather
than re-derived per consumer.

Resolution contract (deterministic, total):

* The canonical field of a declaration is its stored ``field`` string verbatim:
  no trimming and no case folding, because merging two genuinely different
  dimensions (``Year`` and ``year``) is worse than showing two controls.
* The canonical field of a bound filter is its ``config.field`` when that is a
  non-empty string, else its ``name``. A bound name therefore collapses onto a
  declaration only when it is *exactly* equal to a declared ``field``.
* Equivalent declarations collapse on the field (first declaration wins);
  declarations that disagree on their raw type are a blocking conflict.
* A declared + bound field is one definition preferring the declaration's
  control metadata; a divergence between two evaluable types is the documented
  precedence, not a conflict.
* A field whose type cannot be mapped to :class:`EvaluableFilterType` is
  reported, never published. Malformed stored elements are skipped with a
  warning, never raised: the detail read must not become a 500 surface for
  legacy JSONB.
* Ordering is declaration order, then binding-only fields by ``(name, id)``;
  conflicts by field. No ``hash()`` and no set iteration.
* A submitted request key is resolved by the same canonical-field rule
  (:func:`canonical_filter_field`): an exact effective field first, then a
  bound name that maps to exactly one field, else the key unchanged. The key is
  never trimmed, case-folded or passed through the value renderer.

Readiness (CHT-015) is the second half of the same rule. :func:`filter_readiness`
is the pure verdict; :func:`filter_fields_readiness` applies it to the two
bounded probes declared as protocols below, and
:func:`publish_filter_readiness` stamps the verdict onto published definitions.
One grouped vocabulary statement answers the whole request, so the readiness
cost does not grow with the number of submitted or published fields; only a
field the vocabulary is silent about pays its own aggregate presence statement.
The module still issues no query of its own and imports no ``mkobi.db.*``
module: the probe implementations are passed in by the service that owns the
session, so the detail read and the aggregate boundary share one rule without
either of them owning a second copy of it.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, TypeGuard
from uuid import UUID

from mkobi.models.dashboard import (
    EffectiveFilterConflict,
    EffectiveFilterConflictReason,
    EffectiveFilterConflictSource,
    EffectiveFilterDefinition,
    EffectiveFilterOption,
    EffectiveFilterOptionValue,
    EffectiveFilterOrigin,
    EffectiveFilters,
    EvaluableFilterType,
    FilterAvailability,
    FilterUnavailableReason,
)
from mkobi.models.filters import FilterRead

logger = logging.getLogger(__name__)

#: Runtime scalar classes an option or default value may be published as.
_SCALAR_CLASSES: tuple[type, ...] = (str, int, float, bool)


def display_text(value: EffectiveFilterOptionValue) -> str:
    """Return the stable text identity of a stored scalar.

    This is both the label fallback and the selection identity: the read
    predicate compares ``dims ->> field`` as text, so ``0``, ``"0"`` and ``0.0``
    must describe one selection on the wire. ``bool`` is tested before ``int``
    because ``bool`` is an ``int`` subclass; JSON text is lowercase to match
    PostgreSQL's ``->>`` rendering. Numeric zero is never dropped.
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return value
    if isinstance(value, int):
        return str(value)
    return repr(value)


def resolve_effective_filters(
    declared_filters: Sequence[Mapping[str, Any]] | None,
    bound_filters: Sequence[FilterRead],
) -> EffectiveFilters:
    """Resolve the effective filter projection for one dashboard.

    Args:
        declared_filters: The stored ``DashboardConfig.filters`` verbatim
            (``None`` when absent). Elements are tolerated, not validated.
        bound_filters: The dashboard's bound filters as prepared ``FilterRead``
            DTOs, fetched by the caller in one dashboard-scoped query. The order
            of this sequence does not affect the result.

    Returns:
        The published projection. Empty inputs publish empty lists.
    """
    declarations = _index_declarations(declared_filters)
    bindings = _index_bindings(bound_filters)

    definitions: list[EffectiveFilterDefinition] = []
    conflicts: list[EffectiveFilterConflict] = []

    for field in _declaration_order(declarations):
        definition, field_conflicts = _resolve_field(
            field, declarations[field], bindings.get(field, ())
        )
        if definition is not None:
            definitions.append(definition)
        conflicts.extend(field_conflicts)

    for field in _binding_only_order(declarations, bindings):
        definition, field_conflicts = _resolve_field(field, (), bindings[field])
        if definition is not None:
            definitions.append(definition)
        conflicts.extend(field_conflicts)

    conflicts.sort(key=lambda conflict: (conflict.field, conflict.reason))
    return EffectiveFilters(definitions=definitions, conflicts=conflicts)


def canonical_filter_field(
    key: str,
    effective_fields: Sequence[str],
    bound_filters: Sequence[FilterRead],
) -> str:
    """Resolve one submitted filter key to its canonical field.

    This is the submitted-key alias (D4): the read-side counterpart of the
    canonical field :func:`resolve_effective_filters` publishes for storage,
    options and the repository predicate. The rule is deterministic and total:

    * an exact match against an effective field is returned unchanged;
    * otherwise a bound filter's ``name`` that maps to **exactly one** effective
      field resolves to that field, so an old bound-name request key keeps
      working;
    * every other key -- unknown, or a name two bindings map to two different
      fields -- passes through unchanged, preserving the permissive
      admissibility contract.

    The caller issues the bound-filter read only when a submitted key is
    unresolved after the exact match, so an unfiltered or fully declared
    request pays nothing. Keys are compared verbatim: no trimming, no case
    folding, and a key is never passed through the value renderer.

    Args:
        key: One submitted aggregate-request filter key.
        effective_fields: The ordered fields published by
            :func:`resolve_effective_filters` (or the declared fields when no
            bound read was needed).
        bound_filters: The dashboard's bound filters, or an empty sequence when
            the read was not issued.

    Returns:
        The canonical field to key the predicate on.
    """
    if key in effective_fields:
        return key
    candidates: list[str] = []
    for bound in bound_filters:
        if bound.name != key:
            continue
        field = _canonical_field(bound)
        if field and field not in candidates:
            candidates.append(field)
    if len(candidates) == 1:
        return candidates[0]
    return key


# ---------------------------------------------------------------------------
# Readiness: one verdict, two bounded probes, never cached
# ---------------------------------------------------------------------------


class FilterVocabularyProbe(Protocol):
    """The published-option probe the readiness rule's first arm needs.

    Implemented by ``db.repositories.dashboard_filter_values_repo`` and typed
    structurally here so this module keeps its "no ``mkobi.db.*`` import" rule.
    One call answers the whole request: the returned set names every field whose
    published option vocabulary is not empty, so a request with any number of
    fields costs the rule one statement. The set is consumed as membership only;
    ordering never reaches a verdict.
    """

    async def present_filter_names(
        self, dashboard_id: UUID, filter_names: Sequence[str], db: Any
    ) -> set[str]: ...


class DimensionPresenceProbe(Protocol):
    """The aggregate-presence probe the readiness rule's degraded arm needs."""

    async def dimension_presence(
        self,
        dashboard_id: UUID,
        field: str,
        db: Any,
        *,
        legacy_fields: Sequence[str] = (),
    ) -> tuple[bool, bool, bool]: ...


@dataclass(frozen=True, slots=True)
class FilterReadiness:
    """One field's readiness verdict: the availability plus its reason."""

    availability: FilterAvailability
    reason: FilterUnavailableReason | None = None


_READY = FilterReadiness(FilterAvailability.READY)
_NO_DATA = FilterReadiness(FilterAvailability.NO_DATA)
_DIMENSION_ABSENT = FilterReadiness(
    FilterAvailability.UNAVAILABLE, FilterUnavailableReason.DIMENSION_ABSENT
)
_GENERATION_MIXED = FilterReadiness(
    FilterAvailability.UNAVAILABLE, FilterUnavailableReason.GENERATION_MIXED
)


def filter_readiness(
    *,
    vocabulary_present: bool,
    has_rows: bool | None = None,
    key_present: bool | None = None,
    legacy_key_present: bool | None = None,
) -> FilterReadiness:
    """Derive one field's readiness from published evidence (D7).

    The order is the rule, and it is the mechanism that keeps four answers
    distinct:

    0. the option vocabulary is not empty -> **ready**. One grouped indexed seek
       was enough for the whole request; the aggregate probe is never issued on
       this arm, which is why a filtered read normally adds exactly one
       statement however many fields it submits.
    1. otherwise the degraded evidence decides:
       - no stored rows -> **no_data**: the chart's ordinary zero-row answer
         stands and nothing is refused;
       - rows but no canonical key -> **unavailable** / ``dimension_absent``:
         the stored generation predates the field becoming canonical;
       - rows, the canonical key, and a known pre-cutover key -> **unavailable**
         / ``generation_mixed``: the rows hold both generations, so a filtered
         read would silently serve only the newer subset;
       - rows and the canonical key -> **ready**: the vocabulary was empty
         because every stored value is JSON ``null``, and the null identity is
         a real stored answer.
    2. nothing is cached, so a rebuild needs no invalidation protocol here.

    The degraded evidence is required exactly when the vocabulary is silent;
    passing it anyway is harmless, omitting it there is a programming error.

    Args:
        vocabulary_present: Whether the option vocabulary has a row for the
            field (probe arm 1).
        has_rows: Whether the dashboard stores any aggregate row.
        key_present: Whether the canonical key exists on a stored row.
        legacy_key_present: Whether a known pre-cutover bound-name key exists.

    Returns:
        FilterReadiness: The availability and, when unavailable, its reason.

    Raises:
        ValueError: If the vocabulary is silent and the degraded evidence is
            missing, so a caller cannot publish a guessed verdict.
    """
    if vocabulary_present:
        return _READY
    if has_rows is None or key_present is None:
        raise ValueError(
            "the aggregate presence probe is required when the option "
            "vocabulary is silent"
        )
    if not has_rows:
        return _NO_DATA
    if not key_present:
        return _DIMENSION_ABSENT
    if legacy_key_present:
        return _GENERATION_MIXED
    return _READY


def legacy_storage_keys(
    field: str, bound_filters: Sequence[FilterRead]
) -> tuple[str, ...]:
    """The pre-cutover storage keys a bound filter can address ``field`` under.

    A bound filter whose ``name`` differs from its canonical field was stored
    under that name before the canonical cutover. Where the binding set was not
    read (a fully declared request) or the name equals the field, no old key is
    knowable and the mixed-generation test is skipped -- a documented bound, not
    a closed hole. Ordering follows the resolver's ``(name, id)`` rule so the
    probed key is deterministic.
    """
    keys: list[str] = []
    for bound in sorted(bound_filters, key=_binding_order_key):
        if _canonical_field(bound) != field:
            continue
        if not bound.name or bound.name == field:
            continue
        if bound.name not in keys:
            keys.append(bound.name)
    return tuple(keys)


async def filter_fields_readiness(
    fields: Sequence[str],
    *,
    dashboard_id: UUID,
    bound_filters: Sequence[FilterRead],
    vocabulary: FilterVocabularyProbe,
    presence: DimensionPresenceProbe,
    db: Any,
) -> dict[str, FilterReadiness]:
    """Apply the readiness rule to a whole request through its two bounded probes.

    The vocabulary arm is **one grouped statement for the request**, however many
    fields it carries: the probe answers which of them have a non-empty published
    option vocabulary, and only the fields it does not name pay the one aggregate
    presence statement. Batching changes the cost of a filtered read, never its
    answer -- every verdict comes from the same pure :func:`filter_readiness` the
    rule has always applied.

    Fields are deduplicated in first-seen order and the returned mapping keeps
    that order, so the caller's refusal (or publication) is deterministic. An
    empty request issues no statement at all.

    Args:
        fields: The canonical fields the request submits or publishes.
        dashboard_id: Dashboard identifier.
        bound_filters: The dashboard's bound filters, used to derive the known
            pre-cutover storage keys of a field whose vocabulary is silent.
        vocabulary: The grouped published-option probe.
        presence: The aggregate presence probe (degraded arm only).
        db: Async database session.

    Returns:
        dict[str, FilterReadiness]: One verdict per input field, in first-seen
        order.
    """
    ordered = list(dict.fromkeys(fields))
    if not ordered:
        return {}
    present = await vocabulary.present_filter_names(dashboard_id, ordered, db)
    verdicts: dict[str, FilterReadiness] = {}
    for field in ordered:
        if field in present:
            verdicts[field] = filter_readiness(vocabulary_present=True)
            continue
        has_rows, key_present, legacy_key_present = await presence.dimension_presence(
            dashboard_id,
            field,
            db,
            legacy_fields=legacy_storage_keys(field, bound_filters),
        )
        verdicts[field] = filter_readiness(
            vocabulary_present=False,
            has_rows=has_rows,
            key_present=key_present,
            legacy_key_present=legacy_key_present,
        )
    return verdicts


async def publish_filter_readiness(
    definitions: Sequence[EffectiveFilterDefinition],
    *,
    dashboard_id: UUID,
    bound_filters: Sequence[FilterRead],
    vocabulary: FilterVocabularyProbe,
    presence: DimensionPresenceProbe,
    db: Any,
) -> list[EffectiveFilterDefinition]:
    """Stamp every definition with its readiness verdict for this request.

    This is the detail read's publication seam (D7): the same
    :func:`filter_fields_readiness` call the aggregate boundary makes, applied to
    every published definition, so the control the UI renders and the answer a
    direct API client receives can never disagree. The vocabulary probe is issued
    once for the whole publication -- not once per definition, which would make
    the detail read's cost grow with the number of controls -- and a definition
    whose vocabulary is silent still pays its own aggregate presence statement.
    Nothing is cached.
    """
    verdicts = await filter_fields_readiness(
        [definition.field for definition in definitions],
        dashboard_id=dashboard_id,
        bound_filters=bound_filters,
        vocabulary=vocabulary,
        presence=presence,
        db=db,
    )
    return [
        definition.model_copy(
            update={
                "availability": verdicts[definition.field].availability,
                "unavailable_reason": verdicts[definition.field].reason,
            }
        )
        for definition in definitions
    ]


# ---------------------------------------------------------------------------
# Indexing
# ---------------------------------------------------------------------------


def _index_declarations(
    declared_filters: Sequence[Mapping[str, Any]] | None,
) -> dict[str, list[Mapping[str, Any]]]:
    """Group stored declarations by canonical field, preserving stored order."""
    declarations: dict[str, list[Mapping[str, Any]]] = {}
    for element in declared_filters or ():
        if not isinstance(element, Mapping):
            logger.warning(
                "Skipping non-mapping dashboard filter declaration: %r", element
            )
            continue
        field = element.get("field")
        if not isinstance(field, str) or not field:
            logger.warning(
                "Skipping dashboard filter declaration without a usable field: %r",
                element,
            )
            continue
        declarations.setdefault(field, []).append(element)
    return declarations


def _index_bindings(
    bound_filters: Sequence[FilterRead],
) -> dict[str, list[FilterRead]]:
    """Group bound filters by canonical field in a deterministic order.

    The bound list is sorted by ``(name, id)`` first, so a permuted input
    sequence yields the same surviving ``filter_id`` and the same ordering.
    """
    bindings: dict[str, list[FilterRead]] = {}
    for bound in sorted(bound_filters, key=_binding_order_key):
        field = _canonical_field(bound)
        if not field:
            logger.warning("Skipping bound filter without a usable field: %r", bound)
            continue
        bindings.setdefault(field, []).append(bound)
    return bindings


def _canonical_field(bound: FilterRead) -> str:
    """``config.field`` when non-empty, else the legacy bound name."""
    config = bound.config or {}
    if isinstance(config, Mapping):
        field = config.get("field")
        if isinstance(field, str) and field:
            return field
    return bound.name


def _binding_order_key(bound: FilterRead) -> tuple[str, str]:
    return (bound.name, str(bound.id))


def _declaration_order(declarations: dict[str, list[Mapping[str, Any]]]) -> list[str]:
    """Declared fields in stored order (``dict`` preserves insertion order)."""
    return list(declarations)


def _binding_only_order(
    declarations: dict[str, list[Mapping[str, Any]]],
    bindings: dict[str, list[FilterRead]],
) -> list[str]:
    """Binding-only fields sorted by ``(name, filter_id)``."""
    fields = [field for field in bindings if field not in declarations]
    return sorted(fields, key=lambda field: _binding_order_key(bindings[field][0]))


# ---------------------------------------------------------------------------
# Per-field resolution
# ---------------------------------------------------------------------------


def _resolve_field(
    field: str,
    declarations: Sequence[Mapping[str, Any]],
    bindings: Sequence[FilterRead],
) -> tuple[EffectiveFilterDefinition | None, list[EffectiveFilterConflict]]:
    """Resolve one canonical field into a definition and/or conflicts."""
    resolved_type, type_conflicts = _resolve_type(field, declarations, bindings)
    if resolved_type is None:
        return None, type_conflicts

    conflicts = list(type_conflicts)

    if len(bindings) >= 2:
        storage_types = _ordered_distinct([
            _raw_label(bound.type) for bound in bindings
        ])
        if not declarations and len(storage_types) > 1:
            conflicts.append(
                _conflict(
                    field,
                    EffectiveFilterConflictReason.CONFLICTING_BINDINGS,
                    declarations,
                    bindings,
                )
            )
            return None, conflicts
        conflicts.append(
            _conflict(
                field,
                EffectiveFilterConflictReason.DUPLICATE_BINDINGS,
                declarations,
                bindings,
            )
        )

    definition = EffectiveFilterDefinition(
        field=field,
        name=_display_name(declarations, bindings),
        type=resolved_type,
        multi=resolved_type is EvaluableFilterType.MULTISELECT,
        source=_display_source(declarations, bindings),
        filter_id=bindings[0].id if bindings else None,
        origins=_origins(declarations, bindings),
        options=_normalize_options(
            _pick_options(declarations, bindings), resolved_type
        ),
        default=_normalize_default(
            _pick_default(declarations, bindings), resolved_type
        ),
    )
    return definition, conflicts


def _resolve_type(
    field: str,
    declarations: Sequence[Mapping[str, Any]],
    bindings: Sequence[FilterRead],
) -> tuple[EvaluableFilterType | None, list[EffectiveFilterConflict]]:
    """Resolve the evaluable control type, or report why it cannot be mapped.

    Precedence: a declaration's explicitly declared type when evaluable; when a
    declaration declares *no* type at all, the bound filter's storage type; a
    declaration that declares an unusable type (a stored ``range`` or an unknown
    label) is authoritative and is reported rather than silently replaced.
    """
    if declarations:
        labels = [_raw_label(declaration.get("type")) for declaration in declarations]
        distinct = _ordered_distinct(labels)
        if len(distinct) > 1:
            return None, [
                _conflict(
                    field,
                    EffectiveFilterConflictReason.CONFLICTING_DECLARATIONS,
                    declarations,
                    bindings,
                )
            ]
        declared_label = distinct[0]
        declared_type = _evaluable_type(declared_label)
        if declared_label is not None and declared_type is None:
            return None, [
                _conflict(
                    field,
                    EffectiveFilterConflictReason.FILTER_TYPE_NOT_EVALUABLE,
                    declarations,
                    bindings,
                )
            ]
        if declared_type is not None:
            return declared_type, []

    bound_type = _evaluable_type(bindings[0].type) if bindings else None
    if bound_type is not None:
        return bound_type, []

    return None, [
        _conflict(
            field,
            EffectiveFilterConflictReason.FILTER_TYPE_NOT_EVALUABLE,
            declarations,
            bindings,
        )
    ]


def _conflict(
    field: str,
    reason: EffectiveFilterConflictReason,
    declarations: Sequence[Mapping[str, Any]],
    bindings: Sequence[FilterRead],
) -> EffectiveFilterConflict:
    """Build one conflict with every participating input, config first."""
    sources: list[EffectiveFilterConflictSource] = []
    if declarations:
        sources.append(
            EffectiveFilterConflictSource(
                origin=EffectiveFilterOrigin.CONFIG,
                filter_id=None,
                name=None,
                type=_raw_label(declarations[0].get("type")),
            )
        )
    for bound in bindings:
        sources.append(
            EffectiveFilterConflictSource(
                origin=EffectiveFilterOrigin.BINDING,
                filter_id=bound.id,
                name=bound.name,
                type=_raw_label(bound.type),
            )
        )
    return EffectiveFilterConflict(field=field, reason=reason, sources=sources)


def _origins(
    declarations: Sequence[Mapping[str, Any]],
    bindings: Sequence[FilterRead],
) -> list[EffectiveFilterOrigin]:
    origins: list[EffectiveFilterOrigin] = []
    if declarations:
        origins.append(EffectiveFilterOrigin.CONFIG)
    if bindings:
        origins.append(EffectiveFilterOrigin.BINDING)
    return origins


# ---------------------------------------------------------------------------
# Metadata precedence (declaration first, bound value as fallback)
# ---------------------------------------------------------------------------


def _display_name(
    declarations: Sequence[Mapping[str, Any]],
    bindings: Sequence[FilterRead],
) -> str | None:
    """Display name: the declaration's when it has one, else the filter's."""
    if declarations:
        declared_name = declarations[0].get("name")
        if isinstance(declared_name, str) and declared_name:
            return declared_name
    if bindings:
        return bindings[0].name or None
    return None


def _display_source(
    declarations: Sequence[Mapping[str, Any]],
    bindings: Sequence[FilterRead],
) -> str | None:
    """The stored value source, copied verbatim; the declaration wins."""
    for candidate in _sources(declarations, bindings):
        source = candidate.get("source")
        if isinstance(source, str) and source:
            return source
    return None


def _sources(
    declarations: Sequence[Mapping[str, Any]],
    bindings: Sequence[FilterRead],
) -> list[Mapping[str, Any]]:
    candidates: list[Mapping[str, Any]] = list(declarations[:1])
    if bindings:
        config = bindings[0].config or {}
        if isinstance(config, Mapping):
            candidates.append(config)
    return candidates


def _pick_options(
    declarations: Sequence[Mapping[str, Any]],
    bindings: Sequence[FilterRead],
) -> Any:
    """Declaration options when a list, else the bound options when a list."""
    if declarations:
        value = declarations[0].get("options")
        if isinstance(value, list):
            return value
    if bindings:
        config = bindings[0].config or {}
        if isinstance(config, Mapping):
            value = config.get("options")
            if isinstance(value, list):
                return value
    return []


def _pick_default(
    declarations: Sequence[Mapping[str, Any]],
    bindings: Sequence[FilterRead],
) -> Any:
    """Declaration default when non-null, else the bound default when non-null."""
    if declarations:
        value = declarations[0].get("default")
        if value is not None:
            return value
    if bindings:
        config = bindings[0].config or {}
        if isinstance(config, Mapping):
            value = config.get("default")
            if value is not None:
                return value
    return None


# ---------------------------------------------------------------------------
# Type labels
# ---------------------------------------------------------------------------


def _evaluable_type(raw: Any) -> EvaluableFilterType | None:
    """Map a raw declared or storage type label to an evaluable member."""
    if isinstance(raw, EvaluableFilterType):
        return raw
    if isinstance(raw, str):
        try:
            return EvaluableFilterType(raw)
        except ValueError:
            return None
    return None


def _raw_label(raw: Any) -> str | None:
    """Keep the raw declared/storage label, including a non-evaluable one."""
    if raw is None:
        return None
    if isinstance(raw, str):
        return raw
    return str(raw)


def _ordered_distinct(values: Sequence[Any]) -> list[Any]:
    """Distinct values in first-seen order (no set iteration, no hashing)."""
    distinct: list[Any] = []
    for value in values:
        if value not in distinct:
            distinct.append(value)
    return distinct


# ---------------------------------------------------------------------------
# Option and default normalization
# ---------------------------------------------------------------------------


def _normalize_options(
    raw_options: Any, filter_type: EvaluableFilterType
) -> list[EffectiveFilterOption]:
    """Normalize stored options into one labeled model, deduped by identity."""
    if not isinstance(raw_options, list):
        if raw_options:
            logger.warning(
                "Ignoring non-list dashboard filter options: %r", raw_options
            )
        return []
    options: list[EffectiveFilterOption] = []
    for entry in raw_options:
        option = _normalize_option(entry, filter_type)
        if option is not None:
            options.append(option)
    return _dedupe_options(options)


def _normalize_option(
    entry: Any, filter_type: EvaluableFilterType
) -> EffectiveFilterOption | None:
    """Normalize one stored option entry, or skip it with a warning."""
    if isinstance(entry, Mapping):
        if "value" not in entry:
            logger.warning("Skipping filter option without a value: %r", entry)
            return None
        value = entry.get("value")
        if not _is_scalar(value):
            logger.warning("Skipping filter option with a non-scalar value: %r", entry)
            return None
        raw_label = entry.get("label")
        label = (
            raw_label
            if isinstance(raw_label, str) and raw_label
            else display_text(value)
        )
    elif _is_scalar(entry):
        value = entry
        label = display_text(value)
    else:
        logger.warning("Skipping malformed filter option entry: %r", entry)
        return None
    return EffectiveFilterOption(
        label=label, value=_published_value(value, filter_type)
    )


def _dedupe_options(
    options: Sequence[EffectiveFilterOption],
) -> list[EffectiveFilterOption]:
    """Keep the first occurrence of each selection identity, preserving order."""
    seen: list[str] = []
    deduped: list[EffectiveFilterOption] = []
    for option in options:
        identity = display_text(option.value)
        if identity in seen:
            continue
        seen.append(identity)
        deduped.append(option)
    return deduped


def _normalize_default(
    raw_default: Any, filter_type: EvaluableFilterType
) -> list[EffectiveFilterOptionValue] | None:
    """Normalize a stored default into an always-list shape.

    ``None`` means no default is declared; ``[]`` is an explicit clear. A stored
    list is the aggregate API's array branch, so its elements are published as
    text; a stored scalar keeps its native scalar for ``select``/``date`` and is
    published as text for ``multiselect``.
    """
    if raw_default is None:
        return None
    if isinstance(raw_default, list):
        entries: Sequence[Any] = raw_default
        text_only = True
    else:
        entries = [raw_default]
        text_only = False

    normalized: list[EffectiveFilterOptionValue] = []
    seen: list[str] = []
    for entry in entries:
        if not _is_scalar(entry):
            logger.warning("Skipping non-scalar filter default entry: %r", entry)
            continue
        published: EffectiveFilterOptionValue
        if text_only or filter_type is EvaluableFilterType.MULTISELECT:
            published = display_text(entry)
        else:
            published = entry
        identity = display_text(published)
        if identity in seen:
            continue
        seen.append(identity)
        normalized.append(published)
    return normalized


def _published_value(
    value: EffectiveFilterOptionValue, filter_type: EvaluableFilterType
) -> EffectiveFilterOptionValue:
    """Selection key for an option: native scalar, or text for multiselect."""
    if filter_type is EvaluableFilterType.MULTISELECT:
        return display_text(value)
    return value


def _is_scalar(value: Any) -> TypeGuard[EffectiveFilterOptionValue]:
    """True for a published JSON scalar; ``bool`` is a scalar, ``None`` is not."""
    return isinstance(value, _SCALAR_CLASSES)
