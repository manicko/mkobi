"""Add the immutable template release projection and required dashboard reference.

The revision projects a revision-pinned literal snapshot of the releases
admitted at this revision into ``dashboard_template_releases`` (deterministic
UUIDv5 identity, complete release digest and validated definition snapshot). It
never consults the live repository registry or current package resource bytes;
future registry changes require an explicit forward revision. The revision
installs the trigger guards that admit rows only from the relation owner (the
migration authority) and refuse updates/deletes/truncate, and adds
``dashboards.template_release_id`` as a required foreign key with
``ON DELETE RESTRICT``.

The online upgrade runs the fail-closed cutover preflight before any DDL or DML:
an empty database is allowed, exactly one retained dashboard is allowed only
when its exact UUID is supplied out of band through the Alembic ``-x`` argument
``attested_dashboard_id``, and pending/unverifiable Generic work refuses. Only
the exactly attested row is deleted; no globals are touched and no backfill or
compatibility route exists. Offline ``--sql`` is a review rendering only and
skips the preflight.

The downgrade refuses while any dashboard row exists; the previous schema can
represent rows, but dropping the authoritative release reference is lossy.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import text

from alembic import context, op
from mkobi.db import (
    template_cutover_preflight as preflight,
    template_release_projection as projection,
)

revision: str = "000000000014"
down_revision: str | None = "000000000013"
branch_labels: str | None = None
depends_on: str | None = None

_EXISTING_RELEASES = text(
    "SELECT id, package_key, schema_version, version, processor_key, "
    "processor_version, release_digest, definition "
    "FROM dashboard_template_releases "
    "WHERE id = :id OR release_digest = :release_digest "
    "OR (package_key = :package_key AND version = :version)"
)

#: Frozen revision-000014 snapshot of the admitted release projection.
#: This JSON is copied once at authoring time; later registry changes
#: require an explicit forward revision instead of editing this value.
_FROZEN_RELEASE_ROWS_JSON = (
    '[{"definition":{"charts":[{"code":"G01","denominator":"none","dimensions":["date","audience","ca'
    'tegory","advertiser","brand"],"id":"annual-brand-volume","kind":"stacked_bar","measure_ids":["Rt'
    'gPerSum","StandRtgPerSum","SalesRtgPerSum","StandSalesRtgPerSum"],"missing_comparison":"unavaila'
    'ble","orientation":"v","period":"calendar_year","previous_year_total_line":false,"prior_to_curre'
    'nt_arrows":false,"scatter":null,"segment_field":null,"segment_labels":"absolute","show_duration_'
    'average":false,"show_totals":true,"stored_graph":null,"title":"Динамика объемов"},{"code":"G02",'
    '"denominator":"eligible_year","dimensions":["date","audience","category","advertiser","brand"],"'
    'id":"annual-brand-share","kind":"share_bar","measure_ids":["RtgPerSum","StandRtgPerSum","SalesRt'
    'gPerSum","StandSalesRtgPerSum"],"missing_comparison":"unavailable","orientation":"v","period":"c'
    'alendar_year","previous_year_total_line":false,"prior_to_current_arrows":false,"scatter":null,"s'
    'egment_field":null,"segment_labels":"percent","show_duration_average":false,"show_totals":false,'
    '"stored_graph":"annual-brand-volume","title":"Динамика доли"},{"code":"G03","denominator":"none"'
    ',"dimensions":["date","audience","category","advertiser","brand"],"id":"brand-year-comparison","'
    'kind":"grouped_bar","measure_ids":["RtgPerSum","StandRtgPerSum","SalesRtgPerSum","StandSalesRtgP'
    'erSum"],"missing_comparison":"unavailable","orientation":"v","period":"comparable_ytd","previous'
    '_year_total_line":false,"prior_to_current_arrows":false,"scatter":null,"segment_field":null,"seg'
    'ment_labels":"absolute","show_duration_average":false,"show_totals":false,"stored_graph":"annual'
    '-brand-volume","title":"YTD объемы"},{"code":"G04","denominator":"none","dimensions":["date","au'
    'dience","category","advertiser","brand"],"id":"weekly-brand-comparison","kind":"bar_line","measu'
    're_ids":["RtgPerSum","StandRtgPerSum","SalesRtgPerSum","StandSalesRtgPerSum"],"missing_compariso'
    'n":"unavailable","orientation":"v","period":"iso_week_previous_year","previous_year_total_line":'
    'true,"prior_to_current_arrows":false,"scatter":null,"segment_field":null,"segment_labels":"absol'
    'ute","show_duration_average":false,"show_totals":true,"stored_graph":"annual-brand-volume","titl'
    'e":"Недельная динамика"},{"code":"G05","denominator":"display_group","dimensions":["date","audie'
    'nce","category","advertiser","brand","duration_seconds"],"id":"duration-mix","kind":"stacked_bar'
    '","measure_ids":["RtgPerSum","StandRtgPerSum","SalesRtgPerSum","StandSalesRtgPerSum"],"missing_c'
    'omparison":"unavailable","orientation":"h","period":"profile_year","previous_year_total_line":fa'
    'lse,"prior_to_current_arrows":false,"scatter":null,"segment_field":"duration_seconds","segment_l'
    'abels":"percent","show_duration_average":true,"show_totals":false,"stored_graph":null,"title":"Х'
    'ронометражи"},{"code":"G06","denominator":"display_group","dimensions":["date","audience","categ'
    'ory","advertiser","brand","ad_type"],"id":"ad-type-mix","kind":"share_bar","measure_ids":["RtgPe'
    'rSum","StandRtgPerSum","SalesRtgPerSum","StandSalesRtgPerSum"],"missing_comparison":"unavailable'
    '","orientation":"h","period":"profile_year","previous_year_total_line":false,"prior_to_current_a'
    'rrows":false,"scatter":null,"segment_field":"ad_type","segment_labels":"percent","show_duration_'
    'average":false,"show_totals":false,"stored_graph":null,"title":"Тип ролика"},{"code":"G07","deno'
    'minator":"display_group","dimensions":["date","audience","category","advertiser","brand","distri'
    'bution"],"id":"distribution-mix","kind":"share_bar","measure_ids":["RtgPerSum","StandRtgPerSum",'
    '"SalesRtgPerSum","StandSalesRtgPerSum"],"missing_comparison":"unavailable","orientation":"h","pe'
    'riod":"profile_year","previous_year_total_line":false,"prior_to_current_arrows":false,"scatter":'
    'null,"segment_field":"distribution","segment_labels":"percent","show_duration_average":false,"sh'
    'ow_totals":false,"stored_graph":null,"title":"Распространение"},{"code":"G08","denominator":"dis'
    'play_group","dimensions":["date","audience","category","advertiser","brand","prime_status"],"id"'
    ':"prime-mix","kind":"share_bar","measure_ids":["RtgPerSum","StandRtgPerSum","SalesRtgPerSum","St'
    'andSalesRtgPerSum"],"missing_comparison":"unavailable","orientation":"h","period":"profile_year"'
    ',"previous_year_total_line":false,"prior_to_current_arrows":false,"scatter":null,"segment_field"'
    ':"prime_status","segment_labels":"percent","show_duration_average":false,"show_totals":false,"st'
    'ored_graph":null,"title":"Прайм-тайм"},{"code":"G09","denominator":"display_group","dimensions":'
    '["date","audience","category","advertiser","brand","position"],"id":"position-mix","kind":"share'
    '_bar","measure_ids":["RtgPerSum","StandRtgPerSum","SalesRtgPerSum","StandSalesRtgPerSum"],"missi'
    'ng_comparison":"unavailable","orientation":"h","period":"profile_year","previous_year_total_line'
    '":false,"prior_to_current_arrows":false,"scatter":null,"segment_field":"position","segment_label'
    's":"percent","show_duration_average":false,"show_totals":false,"stored_graph":null,"title":"Пози'
    'ция в рекламном блоке"},{"code":"G10","denominator":"display_group","dimensions":["date","audien'
    'ce","category","advertiser","brand","channel"],"id":"channel-mix","kind":"share_bar","measure_id'
    's":["RtgPerSum","StandRtgPerSum","SalesRtgPerSum","StandSalesRtgPerSum"],"missing_comparison":"u'
    'navailable","orientation":"v","period":"profile_year","previous_year_total_line":false,"prior_to'
    '_current_arrows":false,"scatter":null,"segment_field":"channel","segment_labels":"percent","show'
    '_duration_average":false,"show_totals":false,"stored_graph":null,"title":"Распределение по телек'
    'аналам"},{"code":"G11","denominator":"observed_weeks","dimensions":["date","audience","category"'
    ',"advertiser","brand"],"id":"weekly-weight-scatter","kind":"scatter","measure_ids":["RtgPerSum",'
    '"StandRtgPerSum","SalesRtgPerSum","StandSalesRtgPerSum"],"missing_comparison":"unavailable","ori'
    'entation":"v","period":"profile_year","previous_year_total_line":false,"prior_to_current_arrows"'
    ':false,"scatter":null,"segment_field":null,"segment_labels":"absolute","show_duration_average":f'
    'alse,"show_totals":false,"stored_graph":null,"title":"Недельные веса YTD vs YA"}],"filters":[{"b'
    'inding":"row","chart_ids":["annual-brand-volume","annual-brand-share","brand-year-comparison","w'
    'eekly-brand-comparison","duration-mix","ad-type-mix","distribution-mix","prime-mix","position-mi'
    'x","channel-mix","weekly-weight-scatter"],"default":null,"default_policy":"all","empty_means_all'
    '":true,"exclude_own_selection_from_options":true,"field":"category","id":"category","kind":"mult'
    'iselect","label":"Категория","minimum":null,"multiple":true,"options_from_data":true,"parameter"'
    ':null,"required":false,"scope":"global","select_all_and_clear":false,"synchronized_slider":false'
    ',"unselected_label":null},{"binding":"row","chart_ids":["annual-brand-volume","annual-brand-shar'
    'e","brand-year-comparison","weekly-brand-comparison","duration-mix","ad-type-mix","distribution-'
    'mix","prime-mix","position-mix","channel-mix","weekly-weight-scatter"],"default":null,"default_p'
    'olicy":"loaded_range","empty_means_all":false,"exclude_own_selection_from_options":true,"field":'
    '"date","id":"period","kind":"date_interval","label":"Период","minimum":null,"multiple":false,"op'
    'tions_from_data":true,"parameter":null,"required":false,"scope":"global","select_all_and_clear":'
    'false,"synchronized_slider":true,"unselected_label":null},{"binding":"measure","chart_ids":["ann'
    'ual-brand-volume","annual-brand-share","brand-year-comparison","weekly-brand-comparison","durati'
    'on-mix","ad-type-mix","distribution-mix","prime-mix","position-mix","channel-mix","weekly-weight'
    '-scatter"],"default":"RtgPerSum","default_policy":null,"empty_means_all":false,"exclude_own_sele'
    'ction_from_options":true,"field":null,"id":"rating","kind":"select","label":"Тип рейтингов","min'
    'imum":null,"multiple":false,"options_from_data":false,"parameter":"measure","required":true,"sco'
    'pe":"global","select_all_and_clear":false,"synchronized_slider":false,"unselected_label":null},{'
    '"binding":"row","chart_ids":["annual-brand-volume","annual-brand-share","brand-year-comparison",'
    '"weekly-brand-comparison","duration-mix","ad-type-mix","distribution-mix","prime-mix","position-'
    'mix","channel-mix","weekly-weight-scatter"],"default":null,"default_policy":"require_choice","em'
    'pty_means_all":false,"exclude_own_selection_from_options":true,"field":"audience","id":"audience'
    '","kind":"select","label":"Аудитория","minimum":null,"multiple":false,"options_from_data":true,"'
    'parameter":null,"required":true,"scope":"global","select_all_and_clear":false,"synchronized_slid'
    'er":false,"unselected_label":null},{"binding":"parameter","chart_ids":["annual-brand-volume","an'
    'nual-brand-share","brand-year-comparison","weekly-brand-comparison","duration-mix","ad-type-mix"'
    ',"distribution-mix","prime-mix","position-mix","channel-mix","weekly-weight-scatter"],"default":'
    '"brand","default_policy":null,"empty_means_all":false,"exclude_own_selection_from_options":true,'
    '"field":null,"id":"dimension_mode","kind":"select","label":"Режим","minimum":null,"multiple":fal'
    'se,"options_from_data":false,"parameter":"dimension_mode","required":false,"scope":"global","sel'
    'ect_all_and_clear":false,"synchronized_slider":false,"unselected_label":null},{"binding":"parame'
    'ter","chart_ids":["annual-brand-volume","annual-brand-share","brand-year-comparison","weekly-bra'
    'nd-comparison","duration-mix","ad-type-mix","distribution-mix","prime-mix","position-mix","chann'
    'el-mix","weekly-weight-scatter"],"default":[],"default_policy":null,"empty_means_all":true,"excl'
    'ude_own_selection_from_options":true,"field":null,"id":"entity_ids","kind":"multiselect","label"'
    ':"Бренд","minimum":null,"multiple":true,"options_from_data":true,"parameter":"entity_ids","requi'
    'red":false,"scope":"global","select_all_and_clear":false,"synchronized_slider":false,"unselected'
    '_label":null},{"binding":"row","chart_ids":["duration-mix","ad-type-mix","distribution-mix","pri'
    'me-mix","position-mix","channel-mix","weekly-weight-scatter"],"default":null,"default_policy":"l'
    'atest_year","empty_means_all":false,"exclude_own_selection_from_options":true,"field":"year","id'
    '":"profile-year","kind":"segmented","label":"Год","minimum":null,"multiple":false,"options_from_'
    'data":true,"parameter":null,"required":true,"scope":"profile","select_all_and_clear":false,"sync'
    'hronized_slider":false,"unselected_label":null}],"layout":{"sections":[{"chart_ids":["annual-bra'
    'nd-volume","annual-brand-share"],"filter_ids":[],"heading":"01 · Рынок и динамика","id":"overvie'
    'w"},{"chart_ids":["brand-year-comparison"],"filter_ids":[],"id":"annual-comparison"},{"chart_ids'
    '":["weekly-brand-comparison"],"filter_ids":[],"id":"weekly-comparison"},{"chart_ids":["duration-'
    'mix","ad-type-mix"],"filter_ids":["profile-year"],"heading":"02 · Структура размещения","id":"du'
    'ration-and-ad-type"},{"chart_ids":["distribution-mix","prime-mix"],"filter_ids":[],"id":"distrib'
    'ution-and-prime"},{"chart_ids":["position-mix"],"filter_ids":[],"id":"position"},{"chart_ids":["'
    'channel-mix"],"filter_ids":[],"id":"channel"},{"chart_ids":["weekly-weight-scatter"],"filter_ids'
    '":[],"id":"weekly-weight"}],"stack_on_narrow_screens":true,"top_filter_ids":["dimension_mode","c'
    'ategory","period","audience","rating","entity_ids"]},"manifest":{"append_policy":"date_only","fi'
    'les":{"charts":"charts.json","filters":"filters.json","layout":"layout.json","metrics":"metrics.'
    'json","processing":"processing.json"},"key":"theiss","processor":"theiss_v1","processor_version"'
    ':2,"required_capabilities":["measure_selection","display_brand_folding","scoped_filters","daily_'
    'base_reduction","mixed_bar_line","horizontal_stacks","absolute_stacks_percent_labels","duration_'
    'annotations","iso_ytd_scatter","display_group_summaries","paired_layout","entity_scope_v2"],"sch'
    'ema_version":1,"title":"Theiss","version":"2.0.0"},"metrics":{"default":"RtgPerSum","duration_fa'
    'milies":[{"family":"ordinary","raw_measure":"RtgPerSum","standard_measure":"StandRtgPerSum"},{"f'
    'amily":"sales","raw_measure":"SalesRtgPerSum","standard_measure":"StandSalesRtgPerSum"}],"durati'
    'on_scale_seconds":20.0,"measures":[{"family":"ordinary","field":"RtgPerSum","id":"RtgPerSum","la'
    'bel":"TVR","reduction":"sum","standardized":false},{"family":"ordinary","field":"StandRtgPerSum"'
    ',"id":"StandRtgPerSum","label":"TVR 20 seconds","reduction":"sum","standardized":true},{"family"'
    ':"sales","field":"SalesRtgPerSum","id":"SalesRtgPerSum","label":"Sales TVR","reduction":"sum","s'
    'tandardized":false},{"family":"sales","field":"StandSalesRtgPerSum","id":"StandSalesRtgPerSum","'
    'label":"Sales TVR 20 seconds","reduction":"sum","standardized":true}]},"processing":{"base_grain'
    '":["date","audience","category","advertiser","brand"],"channel_suffix":" (","date_format":"%Y-%m'
    '-%d","decimal_separator":",","delimiter":";","derived_fields":["year","iso_year","iso_week","wee'
    'k_start","channel"],"eligibility_field":"competitor","eligibility_value":"yes","encoding":"utf-8'
    '","fields":[{"field":"competitor","parser":"eligibility","required":true,"source":"Competitor"},'
    '{"field":"date","parser":"date","required":true,"source":"researchDate"},{"field":"audience","pa'
    'rser":"text","required":true,"source":"targetAudience"},{"field":"category","parser":"text","req'
    'uired":true,"source":"articleLevel4Name_clean"},{"field":"advertiser","parser":"text","required"'
    ':true,"source":"advertiserName_clean"},{"field":"brand","parser":"text","required":true,"source"'
    ':"brandName_clean"},{"field":"RtgPerSum","parser":"decimal","required":true,"source":"RtgPerSum"'
    '},{"field":"StandRtgPerSum","parser":"decimal","required":true,"source":"StandRtgPerSum"},{"fiel'
    'd":"SalesRtgPerSum","parser":"decimal","required":true,"source":"SalesRtgPerSum"},{"field":"Stan'
    'dSalesRtgPerSum","parser":"decimal","required":true,"source":"StandSalesRtgPerSum"},{"field":"du'
    'ration_seconds","parser":"decimal","required":true,"source":"adStandardDuration"},{"field":"ad_t'
    'ype","parser":"text","required":true,"source":"adTypeName"},{"field":"distribution","parser":"te'
    'xt","required":true,"source":"adDistributionTypeName"},{"field":"prime_status","parser":"text","'
    'required":true,"source":"adPrimeTimeStatusName"},{"field":"position","parser":"text","required":'
    'true,"source":"adPositionTypeName"},{"field":"source_channel","parser":"text","required":true,"s'
    'ource":"tvCompanyName"},{"field":"placements","parser":"decimal","required":false,"source":"Quan'
    'titySum"}],"multiply_ratings_by_quantity":false,"preserve_zero_duration":true,"ratings_are_suppl'
    'ied_sums":true,"unknown_prime_label":"Unknown","unknown_prime_values":["N/A"]}},"id":"bc78222f-9'
    '419-5dc5-8c59-d3d7c535fbfa","package_key":"theiss","processor_key":"theiss_v1","processor_versio'
    'n":2,"release_digest":"e327c7ed1e18e873bdb3d90a8d1c07324feef71ae475ba72ed42131df4690494","schema'
    '_version":1,"version":"2.0.0"},{"definition":{"charts":[{"code":"G01","denominator":"none","dime'
    'nsions":["date","audience","brand"],"id":"views-by-brand","kind":"grouped_bar","measure_ids":["v'
    'iews","reactions"],"missing_comparison":"unavailable","orientation":"v","period":"calendar_year"'
    ',"previous_year_total_line":false,"prior_to_current_arrows":false,"scatter":null,"segment_field"'
    ':null,"segment_labels":"absolute","show_duration_average":false,"show_totals":false,"stored_grap'
    'h":null,"title":"Views by brand"},{"code":"G02","denominator":"eligible_year","dimensions":["dat'
    'e","audience","brand"],"id":"views-share","kind":"share_bar","measure_ids":["views","reactions"]'
    ',"missing_comparison":"unavailable","orientation":"v","period":"calendar_year","previous_year_to'
    'tal_line":false,"prior_to_current_arrows":false,"scatter":null,"segment_field":null,"segment_lab'
    'els":"percent","show_duration_average":false,"show_totals":false,"stored_graph":null,"title":"Vi'
    'ews share"}],"filters":[{"binding":"row","chart_ids":["views-by-brand","views-share"],"default":'
    'null,"default_policy":"require_choice","empty_means_all":false,"exclude_own_selection_from_optio'
    'ns":true,"field":"audience","id":"audience","kind":"select","label":"Audience","minimum":null,"m'
    'ultiple":false,"options_from_data":true,"parameter":null,"required":true,"scope":"global","selec'
    't_all_and_clear":false,"synchronized_slider":false,"unselected_label":null}],"layout":{"sections'
    '":[{"chart_ids":["views-by-brand","views-share"],"filter_ids":[],"id":"main"}],"stack_on_narrow_'
    'screens":true,"top_filter_ids":["audience"]},"manifest":{"append_policy":"date_only","files":{"c'
    'harts":"charts.json","filters":"filters.json","layout":"layout.json","metrics":"metrics.json","p'
    'rocessing":"processing.json"},"key":"demo","processor":"demo_v1","processor_version":2,"required'
    '_capabilities":["measure_selection"],"schema_version":1,"title":"Demo","version":"1.0.0"},"metri'
    'cs":{"default":"views","duration_families":[],"duration_scale_seconds":null,"measures":[{"family'
    '":"ordinary","field":"views","id":"views","label":"Views","reduction":"sum","standardized":false'
    '},{"family":"ordinary","field":"reactions","id":"reactions","label":"Reactions","reduction":"sum'
    '","standardized":false}]},"processing":{"base_grain":["date","audience","brand"],"channel_suffix'
    '":null,"date_format":"%Y-%m-%d","decimal_separator":".","delimiter":",","derived_fields":[],"eli'
    'gibility_field":null,"eligibility_value":null,"encoding":"utf-8","fields":[{"field":"date","pars'
    'er":"date","required":true,"source":"Date"},{"field":"audience","parser":"text","required":true,'
    '"source":"Audience"},{"field":"brand","parser":"text","required":true,"source":"Brand"},{"field"'
    ':"views","parser":"decimal","required":true,"source":"Views"},{"field":"reactions","parser":"dec'
    'imal","required":true,"source":"Reactions"}],"multiply_ratings_by_quantity":null,"preserve_zero_'
    'duration":null,"ratings_are_supplied_sums":null,"unknown_prime_label":null,"unknown_prime_values'
    '":null}},"id":"91ca35c2-cff1-5c51-a4eb-860fd50dc479","package_key":"demo","processor_key":"demo_'
    'v1","processor_version":2,"release_digest":"e7493f4179ffeabd87f4ddaf5feeef429d0fb4b242659ba13aad'
    'ef24a14eee60","schema_version":1,"version":"1.0.0"}]'
)

FROZEN_RELEASE_ROWS: tuple[dict[str, Any], ...] = tuple(
    {**row, "id": UUID(row["id"])} for row in json.loads(_FROZEN_RELEASE_ROWS_JSON)
)


def upgrade() -> None:
    """Install the release projection and the required dashboard reference."""
    if context.is_offline_mode():
        _render_offline_upgrade()
        return
    bind: Any = op.get_bind()
    attestation = preflight.parse_attestation(context.get_x_argument())
    dashboard_to_delete = preflight.run_cutover_preflight(
        bind,
        attestation.identifier,
        supplied_value=attestation.supplied_value,
        malformed_reason=attestation.malformed_reason,
    )

    for statement in projection.RELEASE_TABLE_DDL:
        op.execute(statement)

    rows = FROZEN_RELEASE_ROWS
    _install_releases(bind, rows)

    if dashboard_to_delete is not None:
        deleted = bind.execute(
            text("DELETE FROM dashboards WHERE id = :id"),
            {"id": dashboard_to_delete},
        )
        if deleted.rowcount != 1:
            raise preflight.TemplateCutoverRefused(
                "Refusing template cutover: the attested dashboard "
                f"{dashboard_to_delete} was not the single deleted row "
                f"(rowcount={deleted.rowcount}); the transaction rolls back"
            )

    for statement in projection.DASHBOARD_RELEASE_DDL:
        op.execute(statement)


def downgrade() -> None:
    """Drop the projection only when no dashboard row would lose its release."""
    if context.is_offline_mode():
        for statement in projection.RELEASE_TABLE_DROP_DDL:
            op.execute(statement)
        return
    bind: Any = op.get_bind()
    bind.execute(
        text(
            "LOCK TABLE dashboards, dashboard_template_releases "
            "IN ACCESS EXCLUSIVE MODE"
        )
    )
    dashboard_count = int(
        bind.execute(text("SELECT count(*) FROM dashboards")).scalar_one()
    )
    if dashboard_count:
        raise preflight.IncompatibleDowngradeRefused(
            "Refusing to downgrade 000000000014 to 000000000013: "
            f"dashboards holds {dashboard_count} row(s) whose authoritative "
            "template release would be dropped; restore from a verified backup "
            "for a cutover rollback, or downgrade an empty schema rehearsal"
        )
    for statement in projection.RELEASE_TABLE_DROP_DDL:
        op.execute(statement)


def _render_offline_upgrade() -> None:
    """Render the DDL and release literals; offline output is not a deploy path."""
    for statement in projection.RELEASE_TABLE_DDL:
        op.execute(statement)
    for row in FROZEN_RELEASE_ROWS:
        op.execute(projection.release_insert_sql(dict(row)))
    for statement in projection.DASHBOARD_RELEASE_DDL:
        op.execute(statement)


def _install_releases(bind: Any, rows: Sequence[Mapping[str, Any]]) -> None:
    """Insert each registered release or prove an identical row already exists."""
    for row in rows:
        existing_rows = bind.execute(
            _EXISTING_RELEASES,
            {
                "id": row["id"],
                "release_digest": row["release_digest"],
                "package_key": row["package_key"],
                "version": row["version"],
            },
        ).all()
        if not existing_rows:
            op.execute(projection.release_insert_sql(dict(row)))
            continue
        if len(existing_rows) > 1:
            raise preflight.IncompatibleReleaseProjection(
                "Refusing release projection: multiple rows match "
                f"({row['package_key']!r}, {row['version']!r}, "
                f"digest={row['release_digest']!r})"
            )
        existing = existing_rows[0]
        conflicts = [
            field
            for index, field in enumerate(projection.RELEASE_ROW_FIELDS)
            if _normalise(existing[index]) != _normalise(row[field])
        ]
        if conflicts:
            raise preflight.IncompatibleReleaseProjection(
                "Refusing release projection: installed row for "
                f"({row['package_key']!r}, {row['version']!r}) conflicts with "
                f"the registered release on {', '.join(conflicts)}"
            )


def _normalise(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    return value
