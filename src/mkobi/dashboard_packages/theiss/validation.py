"""Reviewed Theiss-specific declaration rules invoked at trusted admission.

The shared resource models admit any package contract that is structurally and
capability-valid. Theiss additionally declares and requires its own processing
semantics, duration bases, duration annotation and entity-scope controls. Those
rules live here, owned by the Theiss registration, never in shared preparation
or route code.
"""

from mkobi.dashboard_packages.models import (
    DashboardPackageDefinition,
    PackageChartDefinition,
)
from mkobi.models.enums import (
    DashboardPackageCapability,
    DashboardQueryDimensionMode,
    PackageBindingKind,
    PackageControlKind,
    PackageScope,
)


def validate_definition(definition: DashboardPackageDefinition) -> None:
    """Enforce the Theiss declarations the shared model deliberately does not."""
    processing = definition.processing
    if processing.eligibility_field is None or processing.eligibility_value is None:
        raise ValueError("Theiss processing requires eligibility declarations")
    if processing.channel_suffix is None:
        raise ValueError("Theiss processing requires channel_suffix")
    if (
        processing.unknown_prime_values is None
        or processing.unknown_prime_label is None
    ):
        raise ValueError("Theiss processing requires unknown-prime declarations")
    if processing.ratings_are_supplied_sums is not True:
        raise ValueError("Theiss processing requires supplied rating sums")
    if processing.multiply_ratings_by_quantity is not False:
        raise ValueError("Theiss processing must not multiply ratings by quantity")
    if processing.preserve_zero_duration is not True:
        raise ValueError("Theiss processing requires preserved zero duration")

    metrics = definition.metrics
    if metrics.duration_scale_seconds is None:
        raise ValueError("Theiss metrics requires a duration scale")
    if {item.family for item in metrics.measures} != {
        item.family for item in metrics.duration_families
    }:
        raise ValueError("Every measure family requires duration bases")

    for chart in definition.charts:
        if chart.show_duration_average and chart.segment_field != "duration_seconds":
            raise ValueError("Duration annotation requires duration_seconds segments")

    if (
        DashboardPackageCapability.ENTITY_SCOPE_V2
        in definition.manifest.required_capabilities
    ):
        for chart in definition.charts:
            if chart.is_duration_profile:
                _validate_v2_duration_profile(definition, chart)
        _validate_entity_scope_controls(definition)


def _validate_v2_duration_profile(
    definition: DashboardPackageDefinition, chart: PackageChartDefinition
) -> None:
    if not chart.show_duration_average:
        raise ValueError(
            "Entity scope duration profile requires the average duration annotation"
        )
    bound_measures = set(chart.measure_ids)
    families = {
        measure.family
        for measure in definition.metrics.measures
        if measure.id in bound_measures
    }
    for pair in definition.metrics.duration_families:
        if (
            pair.family in families
            and not {pair.raw_measure, pair.standard_measure} <= bound_measures
        ):
            raise ValueError(
                "Entity scope duration profile must bind both measures in each rating family"
            )


def _validate_entity_scope_controls(definition: DashboardPackageDefinition) -> None:
    chart_ids = {chart.id for chart in definition.charts}
    if not {"category", "brand", "advertiser"}.issubset(
        definition.processing.base_grain
    ):
        raise ValueError(
            "Entity scope requires category, brand and advertiser in the base grain"
        )
    categories = [
        control
        for control in definition.filters
        if control.binding == PackageBindingKind.ROW and control.field == "category"
    ]
    modes = [
        control
        for control in definition.filters
        if control.binding == PackageBindingKind.PARAMETER
        and control.parameter == "dimension_mode"
    ]
    entities = [
        control
        for control in definition.filters
        if control.binding == PackageBindingKind.PARAMETER
        and control.parameter == "entity_ids"
    ]
    if any(len(controls) != 1 for controls in (categories, modes, entities)):
        raise ValueError("Entity scope requires one category, mode and entity control")
    category, mode, entity = categories[0], modes[0], entities[0]
    if any(
        control.scope != PackageScope.GLOBAL or set(control.chart_ids) != chart_ids
        for control in (category, mode, entity)
    ):
        raise ValueError(
            "Entity scope controls must be global and apply to every chart"
        )
    if (
        mode.kind != PackageControlKind.SELECT
        or mode.multiple
        or mode.options_from_data
        or mode.default
        not in tuple(member.value for member in DashboardQueryDimensionMode)
    ):
        raise ValueError("Entity mode control requires a supported static default")
    if any(
        control.kind != PackageControlKind.MULTISELECT
        or not control.multiple
        or not control.empty_means_all
        or not control.options_from_data
        for control in (category, entity)
    ):
        raise ValueError(
            "Category and entity controls must be data-driven multi-selects with empty meaning all"
        )
