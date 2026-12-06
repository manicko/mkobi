"""Tests for the request-boundary ``extra="forbid"`` policy (EB-5, EXT-007, EXT-015).

Route-facing request models must reject undeclared fields at the request
boundary with a ``422`` in the project's RFC 9457 problem envelope, instead of
letting Pydantic's default ``ignore`` silently drop them:

* ``models/graph.py::GraphCreate``   (``POST /graphs/``)
* ``models/graph.py::GraphUpdate``   (``PUT /graphs/{graph_id}``)
* ``models/dashboard.py::DashboardUpdate``  (``PUT /dashboards/{dashboard_id}``)
* ``models/processing_configs.py::ProcessingConfigUpdate``
  (``PUT /processing-configs/{dashboard_id}``)
* ``models/dashboard.py::DashboardCreate``  (``POST /dashboards/``)
* ``models/layout.py::LayoutCreate``        (``POST /layouts``)
* ``models/layout.py::LayoutUpdate``        (``PUT /layouts/{layout_id}``)
* ``models/user.py::UserCreateRequest``     (``POST /users/``)
* ``models/user.py::UserUpdateRequest``     (``PUT /users/{user_id}`` and
  ``PATCH /admin/users/{user_id}/role`` -- one model, both routes)
* ``models/user.py::UserUpdateActiveRequest``
  (``PATCH /admin/users/{user_id}/active``)

Strictness lives on the write model only. Nested extension maps
(``DashboardWriteConfig.filters``/``charts``/``aggregations``,
``LayoutCreate.definition``) and read shapes (``DashboardRead``,
``LayoutRead``) stay tolerant; the round-trip tests below pin that.

The five ``extra="allow"`` models in ``models/types.py`` are deliberately out of
scope (DP-6 is write-bodies-only): they are not request-shaped, and forbidding
them would silently drop keys rather than 422.

``GraphCreate`` is a subclass of ``GraphBase``, and Pydantic inherits
``model_config`` across subclassing, so declaring ``extra="forbid"`` on the base
would also reach ``GraphRead(GraphBase)`` -- a **response** model with
``from_attributes=True``. Two effects make that unsafe:

* ``from_attributes`` validation of an ORM object carrying an undeclared
  attribute still succeeds (``from_attributes`` reads only the model's declared
  fields off the source), and
* the ``extra`` policy **propagates into nested ``TypedDict`` fields**, so
  ``GraphRead.config`` (a ``GraphConfigDict``) would reject the ``metrics`` key
  the dev seeder stores. ``metrics`` is now declared (SECB-5 widened the
  vocabulary), so the seeder's key is carried rather than dropped; the guard is
  kept so a later shrink of the vocabulary cannot silently break the read path.

The policy is therefore declared on ``GraphCreate`` directly, and the regression
guards at the bottom pin that ``GraphRead`` still validates the seeder's stored
config. The T-numbers label the block's required tests.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from mkobi.models.dashboard import (
    DashboardCreate,
    DashboardRead,
    DashboardUpdate,
)
from mkobi.models.enums import DashboardPermission
from mkobi.models.graph import GraphCreate, GraphRead, GraphUpdate
from mkobi.models.layout import LayoutCreate, LayoutUpdate
from mkobi.models.processing_configs import ProcessingConfigUpdate
from mkobi.models.user import (
    UserCreateRequest,
    UserUpdateActiveRequest,
    UserUpdateRequest,
)
from mkobi.utils.exceptions import ErrorCode

# The declared field set of each route-facing request model. Listed explicitly
# so the positive guards fail loudly if a model gains or loses a field.
DECLARED_GRAPH_CREATE_KEYS: frozenset[str] = frozenset(
    {"name", "type", "dashboard_id", "config", "dimensions", "metrics"}
)
DECLARED_GRAPH_UPDATE_KEYS: frozenset[str] = frozenset(
    {"name", "type", "config", "dimensions", "metrics"}
)
DECLARED_DASHBOARD_CREATE_KEYS: frozenset[str] = frozenset(
    {"name", "description", "config", "layout_id"}
)
DECLARED_DASHBOARD_UPDATE_KEYS: frozenset[str] = frozenset(
    {"name", "description", "config", "layout_id"}
)
DECLARED_LAYOUT_CREATE_KEYS: frozenset[str] = frozenset({"name", "definition"})
DECLARED_LAYOUT_UPDATE_KEYS: frozenset[str] = frozenset({"name", "definition"})
DECLARED_USER_CREATE_KEYS: frozenset[str] = frozenset({"email", "password", "role"})
DECLARED_USER_UPDATE_KEYS: frozenset[str] = frozenset({"role"})
DECLARED_USER_UPDATE_ACTIVE_KEYS: frozenset[str] = frozenset({"is_active"})
DECLARED_PROCESSING_CONFIG_UPDATE_KEYS: frozenset[str] = frozenset(
    {"settings", "metric_agg"}
)

# Minimal valid bodies for the routes, one key short of a fully-populated
# payload so a single illegal key can be added without a schema error masking
# the extra-key rejection.
VALID_GRAPH_CREATE: dict[str, Any] = {
    "name": "Boundary Graph",
    "type": "bar",
    "dashboard_id": "550e8400-e29b-41d4-a716-446655440000",
    "config": {},
    "dimensions": ["category"],
    "metrics": ["revenue"],
}

VALID_DASHBOARD_CREATE: dict[str, Any] = {
    "name": "Boundary Dashboard",
    "description": "Boundary description",
    "config": {"graph_types": ["bar"]},
    "layout_id": "550e8400-e29b-41d4-a716-446655440000",
}

VALID_LAYOUT_CREATE: dict[str, Any] = {
    "name": "boundary_layout",
    "definition": {"grid": []},
}

VALID_LAYOUT_UPDATE: dict[str, Any] = {
    "name": "boundary_layout_updated",
    "definition": {"grid": []},
}

VALID_USER_CREATE: dict[str, Any] = {
    "email": "boundary@example.com",
    "password": "BoundaryPass123!",
    "role": "viewer",
}

# The routes that consume each model, used by the OpenAPI tripwire.
_ROUTE_BODY_PATHS: dict[str, tuple[str, str]] = {
    # selector -> (path suffix, method)
    "GraphCreate (POST /graphs/)": ("/graphs/", "post"),
    "GraphUpdate (PUT /graphs/{graph_id})": ("/graphs/{graph_id}", "put"),
    "DashboardCreate (POST /dashboards/)": ("/dashboards/", "post"),
    "DashboardUpdate (PUT /dashboards/{dashboard_id})": (
        "/dashboards/{dashboard_id}",
        "put",
    ),
    "ProcessingConfigUpdate (PUT /processing-configs/{dashboard_id})": (
        "/processing-configs/{dashboard_id}",
        "put",
    ),
    "LayoutCreate (POST /layouts)": ("/layouts", "post"),
    "LayoutUpdate (PUT /layouts/{layout_id})": ("/layouts/{layout_id}", "put"),
    "UserCreateRequest (POST /users/)": ("/users/", "post"),
    "UserUpdateRequest (PUT /users/{user_id})": ("/users/{user_id}", "put"),
    "UserUpdateRequest (PATCH /admin/users/{user_id}/role)": (
        "/admin/users/{user_id}/role",
        "patch",
    ),
    "UserUpdateActiveRequest (PATCH /admin/users/{user_id}/active)": (
        "/admin/users/{user_id}/active",
        "patch",
    ),
}


def _assert_undeclared_field_rejected(response: Any, field: str) -> None:
    """Assert an RFC 9457 ``422`` names ``field`` as an extra key.

    The project's ``RequestValidationError`` handler emits
    ``application/problem+json`` with an ``errors`` array rebuilt from an
    allow-list, so ``loc`` is the only place the rejected key can be named.
    """
    assert response.status_code == 422, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    problem = response.json()
    assert problem["code"] == ErrorCode.VALIDATION_ERROR.value
    extra_errors = [
        error for error in problem["errors"] if error["type"] == "extra_forbidden"
    ]
    assert extra_errors, problem["errors"]
    assert any(field in error["loc"] for error in extra_errors), extra_errors


def _resolve_ref(schema: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    """Resolve a ``$ref`` node, unwrapping an ``anyOf`` null-union."""
    if "anyOf" in node:
        for branch in node["anyOf"]:
            if branch.get("type") != "null":
                return _resolve_ref(schema, branch)
    if "$ref" in node:
        name = node["$ref"].rsplit("/", 1)[-1]
        return schema["components"]["schemas"][name]
    return node


# ==================== T1-T4: undeclared key is a 422 ====================


class TestUndeclaredKeyIs422:
    """Each route rejects an undeclared key with the standard error envelope."""

    async def test_t1_create_graph_rejects_undeclared_key(
        self, authenticated_client: AsyncClient
    ) -> None:
        """T1: ``POST /graphs/`` rejects an undeclared key with 422."""
        body = {**VALID_GRAPH_CREATE, "bogus_key": 1}
        response = await authenticated_client.post("/graphs/", json=body)
        assert response.status_code == 422
        assert response.json()["code"] == ErrorCode.VALIDATION_ERROR.value

    async def test_t2_update_graph_rejects_undeclared_key(
        self, authenticated_client: AsyncClient
    ) -> None:
        """T2: ``PUT /graphs/{graph_id}`` rejects an undeclared key with 422."""
        response = await authenticated_client.put(
            f"/graphs/{uuid4()}",
            json={"name": "Updated", "bogus_key": 1},
        )
        assert response.status_code == 422
        assert response.json()["code"] == ErrorCode.VALIDATION_ERROR.value

    async def test_t3_update_dashboard_rejects_undeclared_key(
        self, authenticated_client: AsyncClient
    ) -> None:
        """T3: ``PUT /dashboards/{dashboard_id}`` rejects an undeclared key with 422."""
        response = await authenticated_client.put(
            f"/dashboards/{uuid4()}",
            json={"name": "Updated", "bogus_key": 1},
        )
        assert response.status_code == 422
        assert response.json()["code"] == ErrorCode.VALIDATION_ERROR.value

    async def test_t4_update_processing_config_rejects_undeclared_key(
        self, authenticated_client: AsyncClient
    ) -> None:
        """T4: ``PUT /processing-configs/{dashboard_id}`` rejects an undeclared key.

        ``settings`` itself is already strict (DP-014); this pins the *top-level*
        request body, which previously ignored unknown keys.

        The processing-config PUT access check now runs on ``Depends``
        (TC-1b / TEST-101), which resolves before the body is parsed. This test's
        client can still reach the body-validation arm: the ``authenticated_client``
        fixture authenticates as an **admin**, and the admin bypass in
        ``check_dashboard_access`` grants dashboard access to any dashboard, so
        the dependency passes and the undeclared key is rejected with ``422``.
        (A non-admin client with no grant on the dashboard would instead receive
        ``403`` before validation; that ordering is covered by
        ``tests/test_processing_config_boundary.py``.)
        """
        response = await authenticated_client.put(
            f"/processing-configs/{uuid4()}",
            json={"metric_agg": "sum", "bogus_key": 1},
        )
        assert response.status_code == 422
        assert response.json()["code"] == ErrorCode.VALIDATION_ERROR.value

    async def test_t12_create_dashboard_rejects_undeclared_key(
        self, authenticated_client: AsyncClient
    ) -> None:
        """T12: ``POST /dashboards/`` names the undeclared key in a 422."""
        response = await authenticated_client.post(
            "/dashboards/",
            json={**VALID_DASHBOARD_CREATE, "bogus_envelope_key": 1},
        )
        _assert_undeclared_field_rejected(response, "bogus_envelope_key")

    async def test_t13_create_layout_rejects_undeclared_key(
        self, authenticated_client: AsyncClient
    ) -> None:
        """T13: ``POST /layouts`` names the undeclared key in a 422."""
        response = await authenticated_client.post(
            "/layouts",
            json={**VALID_LAYOUT_CREATE, "bogus_envelope_key": 1},
        )
        _assert_undeclared_field_rejected(response, "bogus_envelope_key")

    async def test_t14_update_layout_rejects_undeclared_key(
        self, authenticated_client: AsyncClient
    ) -> None:
        """T14: ``PUT /layouts/{layout_id}`` names the undeclared key in a 422."""
        response = await authenticated_client.put(
            f"/layouts/{uuid4()}",
            json={**VALID_LAYOUT_UPDATE, "bogus_envelope_key": 1},
        )
        _assert_undeclared_field_rejected(response, "bogus_envelope_key")

    async def test_t15_create_user_rejects_undeclared_key(
        self, authenticated_client: AsyncClient
    ) -> None:
        """T15: ``POST /users/`` names the undeclared key in a 422."""
        response = await authenticated_client.post(
            "/users/",
            json={**VALID_USER_CREATE, "bogus_envelope_key": 1},
        )
        _assert_undeclared_field_rejected(response, "bogus_envelope_key")

    async def test_t16_deprecated_update_user_rejects_undeclared_key(
        self, authenticated_client: AsyncClient
    ) -> None:
        """T16: ``PUT /users/{user_id}`` names the undeclared key in a 422."""
        response = await authenticated_client.put(
            f"/users/{uuid4()}",
            json={"role": "viewer", "bogus_envelope_key": 1},
        )
        _assert_undeclared_field_rejected(response, "bogus_envelope_key")

    async def test_t17_admin_update_user_role_rejects_undeclared_key(
        self, authenticated_client: AsyncClient
    ) -> None:
        """T17: ``PATCH /admin/users/{user_id}/role`` names the undeclared key."""
        response = await authenticated_client.patch(
            f"/admin/users/{uuid4()}/role",
            json={"role": "viewer", "bogus_envelope_key": 1},
        )
        _assert_undeclared_field_rejected(response, "bogus_envelope_key")

    async def test_t18_admin_update_user_active_rejects_undeclared_key(
        self, authenticated_client: AsyncClient
    ) -> None:
        """T18: ``PATCH /admin/users/{user_id}/active`` names the undeclared key."""
        response = await authenticated_client.patch(
            f"/admin/users/{uuid4()}/active",
            json={"is_active": False, "bogus_envelope_key": 1},
        )
        _assert_undeclared_field_rejected(response, "bogus_envelope_key")


# ==================== T5-T8: declared keys are still accepted ====================


class TestDeclaredKeysStillAccepted:
    """A positive guard per model: forbidding dropped nothing legitimate.

    Without these, a ``forbid`` that silently broke a real write would pass
    every negative test above. Validated at the model boundary -- deterministic
    and independent of route access control -- which is exactly the surface the
    policy changed.
    """

    def test_t5_graph_create_accepts_declared_keys(self) -> None:
        """T5: every declared ``GraphCreate`` key still validates."""
        model = GraphCreate.model_validate(VALID_GRAPH_CREATE)
        assert set(type(model).model_fields) == DECLARED_GRAPH_CREATE_KEYS

    def test_t6_graph_update_accepts_declared_keys(self) -> None:
        """T6: every declared ``GraphUpdate`` key still validates."""
        model = GraphUpdate.model_validate(
            {
                "name": "Updated",
                "type": "line",
                "config": {},
                "dimensions": ["category"],
                "metrics": ["revenue"],
            }
        )
        assert set(type(model).model_fields) == DECLARED_GRAPH_UPDATE_KEYS

    def test_t7_dashboard_update_accepts_declared_keys(self) -> None:
        """T7: every declared ``DashboardUpdate`` key still validates."""
        model = DashboardUpdate.model_validate(
            {
                "name": "Updated",
                "description": "Updated description",
                "config": {"graph_types": ["bar"]},
                "layout_id": "550e8400-e29b-41d4-a716-446655440001",
            }
        )
        assert set(type(model).model_fields) == DECLARED_DASHBOARD_UPDATE_KEYS

    def test_t8_processing_config_update_accepts_declared_keys(self) -> None:
        """T8: every declared ``ProcessingConfigUpdate`` key still validates."""
        model = ProcessingConfigUpdate.model_validate(
            {"settings": {"loader": "L"}, "metric_agg": "sum"}
        )
        assert set(type(model).model_fields) == DECLARED_PROCESSING_CONFIG_UPDATE_KEYS

    def test_t19_dashboard_create_accepts_declared_keys(self) -> None:
        """T19: every declared ``DashboardCreate`` key still validates."""
        model = DashboardCreate.model_validate(VALID_DASHBOARD_CREATE)
        assert set(type(model).model_fields) == DECLARED_DASHBOARD_CREATE_KEYS
        assert model.name == VALID_DASHBOARD_CREATE["name"]
        assert model.layout_id == UUID(str(VALID_DASHBOARD_CREATE["layout_id"]))

    def test_t20_layout_create_accepts_declared_keys(self) -> None:
        """T20: every declared ``LayoutCreate`` key still validates."""
        model = LayoutCreate.model_validate(VALID_LAYOUT_CREATE)
        assert set(type(model).model_fields) == DECLARED_LAYOUT_CREATE_KEYS
        assert model.definition == VALID_LAYOUT_CREATE["definition"]

    def test_t21_layout_update_accepts_declared_keys(self) -> None:
        """T21: every declared ``LayoutUpdate`` key still validates."""
        model = LayoutUpdate.model_validate(VALID_LAYOUT_UPDATE)
        assert set(type(model).model_fields) == DECLARED_LAYOUT_UPDATE_KEYS
        assert model.name == VALID_LAYOUT_UPDATE["name"]

    def test_t22_user_create_accepts_declared_keys(self) -> None:
        """T22: every declared ``UserCreateRequest`` key still validates."""
        model = UserCreateRequest.model_validate(VALID_USER_CREATE)
        assert set(type(model).model_fields) == DECLARED_USER_CREATE_KEYS
        assert model.email == VALID_USER_CREATE["email"]

    def test_t23_user_update_accepts_declared_keys(self) -> None:
        """T23: every declared ``UserUpdateRequest`` key still validates."""
        model = UserUpdateRequest.model_validate({"role": "viewer"})
        assert set(type(model).model_fields) == DECLARED_USER_UPDATE_KEYS

    def test_t24_user_update_active_accepts_declared_keys(self) -> None:
        """T24: every declared ``UserUpdateActiveRequest`` key still validates."""
        model = UserUpdateActiveRequest.model_validate({"is_active": False})
        assert set(type(model).model_fields) == DECLARED_USER_UPDATE_ACTIVE_KEYS


# ==================== T9: OpenAPI tripwire ====================


class TestRequestBoundaryOpenAPISchema:
    """The forbid policy is visible as ``additionalProperties: false``."""

    def test_t9_all_request_bodies_forbid_undeclared_keys(self) -> None:
        """T9: each published request body schema sets ``additionalProperties: false``.

        Follows ``TestSettingsOpenAPISchema::t4_openapi_settings_schema_has_no_additional_properties``.
        """
        from mkobi.main import app

        schema = app.openapi()
        for selector, (suffix, method) in _ROUTE_BODY_PATHS.items():
            path = next(
                path
                for path in schema["paths"]
                if path.endswith(suffix) and method in schema["paths"][path]
            )
            body_schema = schema["paths"][path][method]["requestBody"]["content"][
                "application/json"
            ]["schema"]
            resolved = _resolve_ref(schema, body_schema)
            assert resolved.get("additionalProperties") is False, (
                f"{selector} must publish additionalProperties: false"
            )


# ==================== T10: GraphRead response regression guard ====================


class _FakeGraphRow:
    """An ORM-like row carrying an attribute ``GraphRead`` does not declare.

    ``db.models.graphs.Graph`` has **no** ``updated_at`` column -- its mapped
    columns are ``id``, ``dashboard_id``, ``name``, ``type``, ``config``,
    ``dimensions``, ``metrics`` and ``created_at``. So ``updated_at`` here is a
    synthetic extra attribute, not a stand-in for a real ORM column: the guard it
    exercises is that ``from_attributes`` validation reads only the model's
    declared fields off its source and ignores everything else on it, whatever
    that source happens to carry.
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        from datetime import datetime

        self.id = uuid4()
        self.name = "Response Graph"
        self.type = "bar"
        self.dashboard_id = uuid4()
        self.config: dict[str, Any] = config if config is not None else {}
        self.dimensions = ["category"]
        self.metrics = ["revenue"]
        self.created_at = datetime.now()
        # Undeclared extra attribute, present on the real ORM row.
        self.updated_at = datetime.now()


class TestGraphReadResponseUnaffected:
    """``extra="forbid"`` is NOT on ``GraphRead``; the read path is unchanged.

    Declaring the policy on ``GraphBase`` would inherit it into ``GraphRead``,
    and Pydantic propagates a parent's ``extra`` policy into nested
    ``TypedDict`` fields. ``GraphRead.config`` is a ``GraphConfigDict``. SECB-5
    widened that dict to declare ``metrics`` (the dev seeder stores
    ``config={"x": ..., "color": ..., "metrics": [...]}``), so the read path
    carries the key instead of dropping it. A base-level forbid would still
    reject any *genuinely* unknown stored key, which is why the policy lives on
    ``GraphCreate``.
    """

    def test_t10_graph_read_accepts_stored_config_with_undeclared_key(
        self,
    ) -> None:
        """T10: ``GraphRead`` validates the seeder's stored ``config.metrics``.

        The real ``db.seeders.test_media_dash`` writes a ``metrics`` key inside
        the graph config. Since SECB-5 declared it, the read carries it; because
        ``GraphRead`` carries no forbid, any other undeclared key is ignored
        rather than rejected. A base-level forbid would have raised on such a
        key and broken the read path for seeded graphs, which is why the policy
        lives on ``GraphCreate``.
        """
        seeded_config = {"x": "month_label", "color": "brand", "metrics": ["tvr_sum"]}
        read = GraphRead.model_validate(_FakeGraphRow(config=seeded_config))
        # Validation did not raise. The declared keys are carried.
        assert read.config["x"] == "month_label"
        assert read.config["color"] == "brand"
        assert read.config["metrics"] == ["tvr_sum"]

    def test_t11_graph_read_does_not_declare_forbid(self) -> None:
        """T11: ``GraphRead`` carries no ``extra="forbid"`` policy."""
        assert GraphRead.model_config.get("extra") != "forbid"
        # The inherited forbid is absent, so the nested TypedDict keeps its own
        # permissive policy and the undeclared source attribute is ignored.
        read = GraphRead.model_validate(_FakeGraphRow())
        assert "updated_at" not in read.model_dump()


# ==================== SECB-5: nested config vocabulary ====================


class TestGraphConfigNestedVocabulary:
    """SECB-5: the declared ``config`` vocabulary matches the client, and a
    genuinely unknown key inside ``config`` is refused at create and update.

    The client (``ChartRenderer.tsx``) reads ``x``, ``color``, ``metrics``,
    ``orientation`` and ``barmode`` from ``graph.config``; ``showlegend`` lives
    on ``config.layout``. Before this block the ``GraphConfigDict`` declared
    neither ``metrics`` nor ``orientation`` nor ``barmode``, so a request
    carrying them was refused by the nested forbid.
    """

    def test_declared_config_keys_are_accepted_at_create(self) -> None:
        """Every client-read ``config`` key validates on ``GraphCreate``."""
        model = GraphCreate.model_validate(
            {
                **VALID_GRAPH_CREATE,
                "config": {
                    "x": "month",
                    "color": "brand",
                    "metrics": ["sales"],
                    "orientation": "h",
                    "barmode": "stack",
                    "showlegend": True,
                },
            }
        )
        assert model.config["metrics"] == ["sales"]
        assert model.config["orientation"] == "h"
        assert model.config["barmode"] == "stack"

    def test_declared_config_keys_are_accepted_at_update(self) -> None:
        """Every client-read ``config`` key validates on ``GraphUpdate``."""
        model = GraphUpdate.model_validate(
            {"config": {"x": "month", "metrics": ["sales"], "barmode": "group"}}
        )
        assert model.config is not None
        assert model.config["barmode"] == "group"

    def test_undeclared_config_key_is_refused_at_create(self) -> None:
        """A key inside ``config`` that is not declared fails on create."""
        with pytest.raises(ValidationError) as exc_info:
            GraphCreate.model_validate(
                {**VALID_GRAPH_CREATE, "config": {"x": "month", "bogus": 1}}
            )
        assert "bogus" in str(exc_info.value)

    def test_undeclared_config_key_is_refused_at_update(self) -> None:
        """A key inside ``config`` that is not declared fails on update."""
        with pytest.raises(ValidationError) as exc_info:
            GraphUpdate.model_validate({"config": {"bogus": 1}})
        assert "bogus" in str(exc_info.value)

    def test_top_level_undeclared_key_is_still_refused(self) -> None:
        """The model-level forbid still governs the top level of the body."""
        with pytest.raises(ValidationError) as exc_info:
            GraphCreate.model_validate({**VALID_GRAPH_CREATE, "bogus_top": 1})
        assert "bogus_top" in str(exc_info.value)

    async def test_unknown_nested_key_is_refused_through_the_route(
        self, authenticated_client: AsyncClient
    ) -> None:
        """The nested refusal reaches the HTTP boundary as a 422."""
        response = await authenticated_client.post(
            "/graphs/",
            json={**VALID_GRAPH_CREATE, "config": {"bogus": 1}},
        )
        assert response.status_code == 422
        assert response.json()["code"] == ErrorCode.VALIDATION_ERROR.value


# ==================== T25-T27: nested maps and read shapes stay tolerant ====================

# Nested extension data a stored dashboard may carry. ``filters`` elements are
# ``DashboardFilterConfig`` (``extra="allow"``), so operator keys survive a save
# round trip; ``aggregations``/``charts`` are plain maps on the write config.
_DASHBOARD_CREATE_NESTED_CONFIG: dict[str, Any] = {
    "graph_types": ["bar", "line"],
    "filters": [
        {
            "field": "year",
            "type": "select",
            "options": ["2025", "2026"],
            "default": "2026",
        },
        {"field": "category", "type": "multiselect", "options": ["a", "b"]},
    ],
    "aggregations": [{"type": "sum", "field": "revenue"}],
    "charts": [{"type": "bar", "x": "category", "y": "revenue"}],
    "title": "Sales",
    "description": "Nested extensions",
}

_STORED_LAYOUT_DEFINITION: dict[str, Any] = {
    "grid": [{"columns": [{"graph_id": "g1", "width": 12}]}],
    "graphs": [{"id": "g1", "type": "bar", "title": "Revenue"}],
    "filters": ["year"],
    "bindings": [{"filter": "year", "graphs": ["g1"]}],
}


class _FakeDashboardRow:
    """An ORM-like stored dashboard row, including keys no model declares.

    ``owner_id`` stands in for a mapped column ``DashboardRead`` does not expose,
    and ``config.presentation`` stands in for an operator extension stored in the
    dashboard config. Neither may be rejected by the read path.
    """

    def __init__(self) -> None:
        now = datetime.now()
        self.id = uuid4()
        self.name = "Stored Dashboard"
        self.description = None
        self.config: dict[str, Any] = {
            "graph_types": ["bar"],
            "filters": [
                {
                    "field": "year",
                    "type": "select",
                    "options": ["2025"],
                    "default": "2025",
                }
            ],
            "aggregations": [{"type": "sum", "field": "revenue"}],
            "charts": [{"type": "bar", "x": "category", "y": "revenue"}],
            "presentation": {"theme": "dark"},
        }
        self.permission = DashboardPermission.VIEW
        self.layout_id = None
        self.layout = None
        self.created_at = now
        self.updated_at = now
        # Undeclared extra attribute present on the stored row.
        self.owner_id = uuid4()


class TestNestedAndReadShapesStayTolerant:
    """``extra="forbid"`` ends at the write envelope, not at nested data or reads."""

    def test_t25_dashboard_create_round_trips_nested_config_extensions(self) -> None:
        """T25: nested filter/chart/aggregation data survives create validation."""
        payload = {
            **VALID_DASHBOARD_CREATE,
            "config": _DASHBOARD_CREATE_NESTED_CONFIG,
        }
        model = DashboardCreate.model_validate(payload)

        filters = model.config.filters
        assert filters is not None
        assert filters[0].field == "year"
        # ``DashboardFilterConfig`` keeps the operator keys on the element.
        assert filters[0].model_dump()["options"] == ["2025", "2026"]
        assert filters[0].model_dump()["default"] == "2026"
        assert model.config.aggregations == _DASHBOARD_CREATE_NESTED_CONFIG["aggregations"]
        assert model.config.charts == _DASHBOARD_CREATE_NESTED_CONFIG["charts"]

        # The serialised write body still validates on the way back in.
        revalidated = DashboardCreate.model_validate(model.model_dump(mode="json"))
        assert revalidated.config.title == "Sales"
        assert revalidated.config.description == "Nested extensions"

    def test_t26_layout_create_round_trips_definition(self) -> None:
        """T26: an arbitrary nested ``definition`` map validates and round-trips."""
        model = LayoutCreate.model_validate(
            {**VALID_LAYOUT_CREATE, "definition": _STORED_LAYOUT_DEFINITION}
        )
        assert model.definition == _STORED_LAYOUT_DEFINITION

        revalidated = LayoutCreate.model_validate(model.model_dump(mode="json"))
        assert revalidated.definition == _STORED_LAYOUT_DEFINITION

    def test_t27_dashboard_read_validates_a_stored_row(self) -> None:
        """T27: ``DashboardRead`` still validates a stored row with extra data."""
        read = DashboardRead.model_validate(_FakeDashboardRow())

        assert read.config.filters is not None
        assert read.config.filters[0]["options"] == ["2025"]
        assert read.config.filters[0]["default"] == "2025"
        assert "owner_id" not in read.model_dump()
        # An undeclared config key is ignored, not rejected.
        assert "presentation" not in read.config.model_dump()

