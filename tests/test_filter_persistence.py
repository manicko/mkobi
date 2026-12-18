"""Tests for effective filter option normalization at the dashboard read boundary.

The legacy filter-values/aggregate endpoints and state-persistence flow are
retired; the projection itself stays pure and must not rewrite stored config.
"""

from copy import deepcopy
from uuid import uuid4

import pytest
from fastapi import status
from httpx import AsyncClient

from mkobi.models.dashboard import EffectiveFilterDefinition
from mkobi.services.effective_filters import resolve_effective_filters


def _projected_definition(declaration: dict) -> EffectiveFilterDefinition:
    """Resolve a single config-only declaration into its published definition."""
    result = resolve_effective_filters([declaration], [])
    assert len(result.definitions) == 1, result
    return result.definitions[0]


@pytest.mark.asyncio
class TestEffectiveFilterOptionNormalization:
    """Options and defaults are one normalized shape at the Pydantic boundary.

    The stored configuration is never rewritten: these cases assert the
    published projection and, where the stored shape is interesting, that the
    input is byte-identical afterwards.
    """

    def test_scalar_and_labeled_options_publish_the_same_value_semantics(
        self,
    ) -> None:
        """Historical scalars and ``{label, value}`` entries agree on the value."""
        scalar = _projected_definition({
            "field": "scalar_year",
            "type": "select",
            "options": [2023, "2024"],
        })
        labeled = _projected_definition({
            "field": "labeled_year",
            "type": "select",
            "options": [
                {"label": "2023", "value": 2023},
                {"label": "2024", "value": "2024"},
            ],
        })

        assert [option.value for option in scalar.options] == [2023, "2024"]
        assert [option.value for option in labeled.options] == [2023, "2024"]
        assert [option.label for option in scalar.options] == ["2023", "2024"]
        assert [option.label for option in labeled.options] == ["2023", "2024"]

    def test_a_numeric_zero_option_and_default_are_retained(self) -> None:
        """Zero is a value, not an absence: no truthiness test may drop it."""
        definition = _projected_definition({
            "field": "count",
            "type": "select",
            "options": [0, 1],
            "default": 0,
        })

        assert [option.value for option in definition.options] == [0, 1]
        assert [option.label for option in definition.options] == ["0", "1"]
        assert definition.default == [0]

    def test_multiselect_option_values_and_defaults_are_text(self) -> None:
        """The aggregate array branch is ``list[str]``, so multiselect keys are text."""
        definition = _projected_definition({
            "field": "count",
            "type": "multiselect",
            "options": [0, 1],
            "default": [0, 1],
        })

        assert [option.value for option in definition.options] == ["0", "1"]
        assert [option.label for option in definition.options] == ["0", "1"]
        assert definition.default == ["0", "1"]
        assert definition.multi is True

    def test_duplicate_options_collapse_on_the_operand_text(self) -> None:
        """One selection identity keeps the first occurrence and its label."""
        definition = _projected_definition({
            "field": "year",
            "type": "select",
            "options": [2023, "2023", {"label": "third", "value": 2023}],
        })

        assert len(definition.options) == 1
        assert definition.options[0].label == "2023"
        assert definition.options[0].value == 2023

    def test_an_explicitly_empty_default_differs_from_no_default(self) -> None:
        """``[]`` is an explicit clear; ``None`` is "no default declared"."""
        explicit_clear = _projected_definition({
            "field": "region",
            "type": "select",
            "default": [],
        })
        none_declared = _projected_definition({"field": "region", "type": "select"})

        assert explicit_clear.default == []
        assert none_declared.default is None

    def test_malformed_option_entries_are_skipped_without_touching_stored_config(
        self,
    ) -> None:
        """A null, a nested list and an entry without a value are skipped."""
        declared = [
            {
                "field": "region",
                "type": "select",
                "options": [None, [1, 2], {"label": "no value"}, {"value": {"a": 1}}],
            }
        ]
        before = deepcopy(declared)

        result = resolve_effective_filters(declared, [])

        assert result.definitions[0].options == []
        assert declared == before

    async def test_stored_config_is_byte_identical_after_the_projection(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """Reading the projection twice never rewrites the stored filter config."""
        stored_filters = [
            {
                "field": "region",
                "type": "select",
                "source": "dims",
                "multi": False,
                "options": [
                    {"label": "North", "value": "north"},
                    "south",
                    0,
                ],
                "default": "north",
                "min": 0,
                "max": 10,
                "unexpected_key": {"nested": True},
            }
        ]
        payload = {
            "name": f"projection-round-trip-{uuid4().hex[:8]}",
            "config": {"graph_types": ["bar"], "filters": stored_filters},
        }

        from tests.template_release_support import create_dashboard_row

        dashboard = await create_dashboard_row(
            async_db_session,
            name=payload["name"],
            config=payload["config"],
            created_by=test_user["id"],
            grant_user_id=test_user["id"],
        )
        dashboard_id = str(dashboard.id)

        first = await authenticated_client.get(f"/dashboards/{dashboard_id}")
        assert first.status_code == status.HTTP_200_OK
        first_body = first.json()
        assert first_body["config"]["filters"] == stored_filters
        # The projection published normalized options without touching ``config``.
        assert first_body["effective_filters"]["definitions"][0]["options"] == [
            {"label": "North", "value": "north"},
            {"label": "south", "value": "south"},
            {"label": "0", "value": 0},
        ]

        second = await authenticated_client.get(f"/dashboards/{dashboard_id}")
        assert second.status_code == status.HTTP_200_OK
        assert second.json()["config"]["filters"] == stored_filters

        # A metadata update leaves the stored filter declaration byte-identical.
        updated = await authenticated_client.put(
            f"/dashboards/{dashboard_id}",
            json={"description": "metadata only"},
        )
        assert updated.status_code == status.HTTP_200_OK
        third = await authenticated_client.get(f"/dashboards/{dashboard_id}")
        assert third.status_code == status.HTTP_200_OK
        assert third.json()["config"]["filters"] == stored_filters
