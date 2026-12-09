"""OpenAPI schema verification tests.

Verifies that error response schemas are properly documented in the OpenAPI spec.
"""

import os
from typing import Any

from mkobi.models.error_response import ErrorResponse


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


class TestOpenAPIErrorSchemas:
    """Verify OpenAPI schema contains proper error response documentation."""

    def test_error_response_model_exists(self) -> None:
        """ErrorResponse model should be properly defined."""
        assert ErrorResponse is not None

        # Verify required fields per RFC 7807
        fields = ErrorResponse.model_fields
        required_fields = ["type", "title", "status", "detail", "code"]
        for field in required_fields:
            assert field in fields, f"ErrorResponse should have '{field}' field"

    def test_error_response_optional_details(self) -> None:
        """ErrorResponse should have optional details field for additional context."""
        fields = ErrorResponse.model_fields
        assert "details" in fields, "ErrorResponse should have 'details' field"
        assert not fields["details"].is_required(), "'details' should be optional"

    def test_error_response_model_schema_generation(self) -> None:
        """ErrorResponse model should generate valid OpenAPI schema."""
        schema = ErrorResponse.model_json_schema()

        # Verify schema has all required properties
        properties = schema.get("properties", {})
        required_fields = ["type", "title", "status", "detail", "code"]
        for field in required_fields:
            assert field in properties, (
                f"ErrorResponse schema should have '{field}' property"
            )


class TestProcessingSettingsBoundaryOpenAPI:
    """The settings boundary is visible in the generated OpenAPI document.

    DP-014: ``ProcessingConfigUpdate.settings`` is ``ProcessingSettingsModel``
    with ``extra="forbid"``. Only a ``BaseModel`` emits
    ``additionalProperties: false``; the retired ``TypedDict`` emitted none, so
    this tripwire is satisfiable only after the boundary type change.
    """

    def test_put_request_body_forbids_unknown_settings_keys(self) -> None:
        """The PUT settings object forbids extra keys over the twenty-two declared."""
        from mkobi.main import app
        from tests.test_processing_config_boundary import DECLARED_SETTINGS_KEYS

        schema = app.openapi()
        put_path = next(
            path
            for path in schema["paths"]
            if path.endswith("/processing-configs/{dashboard_id}")
        )
        put = schema["paths"][put_path]["put"]
        request_schema = put["requestBody"]["content"]["application/json"]["schema"]
        resolved = _resolve_ref(schema, request_schema)
        settings_schema = _resolve_ref(schema, resolved["properties"]["settings"])

        assert settings_schema.get("additionalProperties") is False
        assert set(settings_schema["properties"]) == DECLARED_SETTINGS_KEYS


class TestProcessingStatusResponseWireShape:
    """``ProcessingStatusResponse.filename`` stays wire-compatible.

    FAB-3 / ART-002 removed the false claim that the record names an artefact,
    but it must not change the published shape. The field's **name and type are
    unchanged**: it is still a required JSON ``string``. This asserts that
    against the generated OpenAPI document rather than assuming it, because a
    rename, a type change, or an emitted ``null`` would be a breaking change for
    the frontend that consumes the payload.
    """

    def test_filename_is_a_required_string_in_the_published_schema(self) -> None:
        """The field is still named ``filename`` and still requires a ``str``."""
        from mkobi.main import app
        from mkobi.models.data import ProcessingStatusResponse

        # Model-level contract: required, and typed `str` (not `str | None`).
        field = ProcessingStatusResponse.model_fields["filename"]
        assert field.is_required(), "filename must stay a required field"
        assert field.annotation is str, (
            f"filename annotation changed from str to {field.annotation!r}"
        )

        # Document-level contract: the schema property is a plain string.
        schema = app.openapi()
        component = schema["components"]["schemas"]["ProcessingStatusResponse"]
        filename_schema = component["properties"]["filename"]
        assert filename_schema.get("type") == "string"
        assert "filename" in component["required"]


class TestAccessGrantPermissionIsAnEnumReference:
    """``AccessGrant.permission`` publishes the native enum in the OpenAPI document.

    Before this block the field was a bare ``str`` and the published schema was
    ``{"default": "view", "title": "Permission", "type": "string"}``. Now it is a
    ``$ref`` to the ``DashboardPermission`` component, whose ``enum`` lists the
    three admissible values, so a generated client sees the vocabulary.
    """

    def test_permission_property_is_a_reference_to_dashboard_permission(self) -> None:
        """The field resolves to the ``DashboardPermission`` enum schema."""
        from mkobi.main import app

        schema = app.openapi()
        component = schema["components"]["schemas"]["AccessGrant"]
        permission_schema = component["properties"]["permission"]

        assert (
            permission_schema.get("$ref") == "#/components/schemas/DashboardPermission"
        )

        resolved = _resolve_ref(schema, permission_schema)
        assert resolved.get("enum") == ["view", "edit", "admin"]


class TestAggregatedDataResponseCarriesTruncationContract:
    """The bounded aggregate response publishes its count/truncation contract.

    ``DP-11-B`` makes the count field **mandatory**: a bounded response that
    does not report the true totals is a silent truncation, which is rejected.
    This pins the contract in the generated OpenAPI document, so removing or
    renaming ``GraphDataResponse.total_rows``, or dropping the response's
    ``total_rows``/``truncated`` declaration, fails here rather than only at a
    client that no longer sees the counts. It asserts the published shape, not
    an implementation detail.
    """

    def test_graph_response_requires_a_true_row_count(self) -> None:
        """``GraphDataResponse.total_rows`` is a required integer property."""
        from mkobi.main import app
        from mkobi.models.data import GraphDataResponse

        field = GraphDataResponse.model_fields["total_rows"]
        assert field.is_required(), "total_rows must stay a required field"
        assert field.annotation is int, (
            f"total_rows annotation changed from int to {field.annotation!r}"
        )

        schema = app.openapi()
        component = schema["components"]["schemas"]["GraphDataResponse"]
        total_rows_schema = component["properties"]["total_rows"]
        assert total_rows_schema.get("type") == "integer"
        assert "total_rows" in component["required"]
        assert "rows_truncated" in component["properties"]

    def test_graph_response_declares_a_server_supplied_returned_count(self) -> None:
        """``GraphDataResponse.returned_rows`` is a required integer property.

        ``DP-13-C``: the displayed lower bound of "Showing N of M" must come
        from the server, not from a client-side count of ``data``. This pins
        the field in the published schema so the server signal cannot be
        removed without failing here.
        """
        from mkobi.main import app
        from mkobi.models.data import GraphDataResponse

        field = GraphDataResponse.model_fields["returned_rows"]
        assert field.is_required(), "returned_rows must stay a required field"
        assert field.annotation is int, (
            f"returned_rows annotation changed from int to {field.annotation!r}"
        )

        schema = app.openapi()
        component = schema["components"]["schemas"]["GraphDataResponse"]
        returned_schema = component["properties"]["returned_rows"]
        assert returned_schema.get("type") == "integer"
        assert "returned_rows" in component["required"]

    def test_aggregated_response_declares_a_total_and_truncation_flag(self) -> None:
        """``AggregatedDataResponse`` declares ``total_rows`` and ``truncated``."""
        from mkobi.main import app
        from mkobi.models.data import AggregatedDataResponse

        total_field = AggregatedDataResponse.model_fields["total_rows"]
        assert total_field.is_required(), "total_rows must stay a required field"
        assert total_field.annotation is int
        assert "truncated" in AggregatedDataResponse.model_fields

        schema = app.openapi()
        component = schema["components"]["schemas"]["AggregatedDataResponse"]
        assert component["properties"]["total_rows"].get("type") == "integer"
        assert "total_rows" in component["required"]
        assert component["properties"]["truncated"].get("type") == "boolean"


class TestGraphDataResponseDeclaresServedRowKeys:
    """R3 / ``CHTB-2``: the served row-key lists are published as optional arrays.

    ``GraphDataResponse.metrics`` / ``.dimensions`` name the measure and
    dimension keys actually present on the served rows. They are additive and
    optional -- a graph with no served rows carries ``[]`` -- so this pins both
    the Python declaration and the published OpenAPI shape, and that the two
    names stay out of the ``required`` list.
    """

    def test_served_row_keys_are_published_as_optional_string_arrays(self) -> None:
        """``metrics`` / ``dimensions`` are optional ``list[str]`` on the wire."""
        from mkobi.main import app
        from mkobi.models.data import GraphDataResponse

        for name in ("metrics", "dimensions"):
            field = GraphDataResponse.model_fields[name]
            assert field.annotation == list[str], (
                f"{name} annotation changed from list[str] to {field.annotation!r}"
            )
            assert not field.is_required(), f"{name} must stay an optional field"

        schema = app.openapi()
        component = schema["components"]["schemas"]["GraphDataResponse"]
        for name in ("metrics", "dimensions"):
            prop = component["properties"][name]
            assert prop["type"] == "array"
            assert prop["items"] == {"type": "string"}
            assert name not in component["required"], (
                f"{name} must not be published as required"
            )


class TestAggregatedFiltersRequestValidatesListValues:
    """The widened ``filters`` payload schema validates a string-array branch.

    The union admits ``list[str]`` so a multiselect value can be evaluated as a
    membership test. This pins the schema as **additive**: the array branch is
    present and every previously-accepted scalar branch survives, so no existing
    client is invalidated.

    ``AggregatedFiltersRequest`` is built at runtime inside the route handler
    (``filters`` is a plain ``str`` query parameter), so it is **not** a
    component of the published OpenAPI document -- this asserts the model's own
    JSON Schema, which is what validates the payload, not a publication.
    """

    def test_filters_payload_schema_validates_a_string_array_branch(self) -> None:
        """``additionalProperties.anyOf`` carries the array and all scalar branches."""
        from mkobi.models.data import AggregatedFiltersRequest

        schema = AggregatedFiltersRequest.model_json_schema()
        any_of = schema["properties"]["filters"]["additionalProperties"]["anyOf"]

        # Order-independent: the scalar branches are compared as a set.
        scalar_types = {branch["type"] for branch in any_of if "items" not in branch}
        assert {"string", "integer", "number", "boolean"} <= scalar_types

        array_branches = [branch for branch in any_of if branch.get("type") == "array"]
        assert len(array_branches) == 1
        assert array_branches[0]["items"] == {"type": "string"}


class TestDocumentUrlsAreGatedTogether:
    """The three FastAPI document URLs share one production gate.

    ``create_app`` used to set ``docs_url`` and ``redoc_url`` to ``None`` in
    the production tier but left ``openapi_url`` unset, so FastAPI's default
    ``/openapi.json`` was served everywhere. This class asserts all three
    attributes together in both tiers: a test that checked only the two
    human-facing URLs would let the machine-readable one regress silently.

    In the shipped topology this gate has no effect — nginx proxies ``/api``
    and the health paths and serves the SPA for everything else, so the
    application is never asked for these paths (hand-over HO-4). It is defence
    in depth, not the production control.
    """

    def test_production_disables_all_three_document_urls(self, monkeypatch) -> None:
        """Production tier sets docs, redoc and openapi URLs to None.

        The production tier is selected by handing ``create_app`` a config whose
        environment is ``PRODUCTION``, rather than by building a full production
        settings object: the unrelated production credential/CORS guards would
        otherwise dominate this test's failure surface, which is the document
        URLs and nothing else. ``CORS_ORIGINS`` is supplied explicitly because no
        YAML layer supplies origins (CFG-109), so the production CORS guard would
        otherwise abort ``create_app`` before the document URLs are read.
        """
        monkeypatch.setenv("ENV", "development")
        monkeypatch.setenv("JWT__SECRET_KEY", "test_secret_key_change_in_production")
        monkeypatch.setenv("CORS_ORIGINS", '["https://docs.example.org"]')

        import mkobi.app as app_module
        from mkobi.config import clear_config_cache, get_config
        from mkobi.models.enums import EnvironmentEnum

        clear_config_cache()
        production_config = get_config().model_copy(
            update={"environment": EnvironmentEnum.PRODUCTION}
        )
        monkeypatch.setattr(app_module, "get_config", lambda: production_config)

        application = app_module.create_app()

        assert application.docs_url is None
        assert application.redoc_url is None
        assert application.openapi_url is None

    def test_development_serves_all_three_document_urls(self, monkeypatch) -> None:
        """Development tier keeps the default /docs, /redoc and /openapi.json."""
        monkeypatch.setenv("ENV", "development")
        monkeypatch.setenv("JWT__SECRET_KEY", "test_secret_key_change_in_production")

        from mkobi.app import create_app
        from mkobi.config import clear_config_cache

        clear_config_cache()
        application = create_app()

        assert application.docs_url == "/docs"
        assert application.redoc_url == "/redoc"
        assert application.openapi_url == "/openapi.json"


# FD-1 serves every error response as ``application/problem+json``. The handlers
# in ``src/mkobi/utils/exceptions.py`` set the wire media type directly, and the
# application factory installs ``install_problem_json_openapi`` so the generated
# document declares the same type. These tests pin that document contract: the
# media type is generated by a hook that renames the content key, so a regression
# would leave the document advertising ``application/json`` for errors while the
# wire serves ``application/problem+json``.
_PROBLEM_JSON = "application/problem+json"
_PLAIN_JSON = "application/json"

# Anti-vacuity floor: the shipped document declares 363 error responses across
# the eleven 4xx/5xx statuses it uses. A floor of 20 is far below that but still
# catches a walk that silently found nothing (for example a renamed ``responses``
# key or a traversal that returned before descending).
_MIN_ERROR_RESPONSES = 20

# Every status family the FD-1 acceptance criterion names must appear in the
# walk, so a quiet loss of one of them fails here rather than passing vacuously.
_REQUIRED_ERROR_STATUSES = ("403", "404", "422")


def _iter_document_error_responses(
    schema: dict[str, Any],
) -> list[tuple[str, str, str, dict[str, Any]]]:
    """Yield ``(path, method, status, response)`` for every 4xx/5xx response.

    The traversal skips the non-operation keys a path item may carry (for
    example ``parameters``) by checking for a ``responses`` mapping, so it visits
    operations only and never raises on a path-item-level key.
    """
    found: list[tuple[str, str, str, dict[str, Any]]] = []
    for path, path_item in schema.get("paths", {}).items():
        if not isinstance(path_item, dict):
            continue
        for method, operation in path_item.items():
            if not isinstance(operation, dict):
                continue
            responses = operation.get("responses")
            if not isinstance(responses, dict):
                continue
            for status, response in responses.items():
                if not str(status).startswith(("4", "5")):
                    continue
                if not isinstance(response, dict):
                    continue
                found.append((path, method, str(status), response))
    return found


class TestGeneratedErrorResponsesDeclareProblemJson:
    """The published document declares ``application/problem+json`` for errors.

    FD-1's ``install_problem_json_openapi`` renames the content key for every
    4xx/5xx response at document-generation time. This sweep asserts the whole
    document rather than one sample operation, so a path the hook missed fails
    here rather than reaching a generated client.
    """

    def test_every_error_response_declares_problem_json_and_not_plain_json(
        self,
    ) -> None:
        """Every 4xx/5xx response serves ``application/problem+json``, not JSON."""
        from mkobi.main import app

        schema = app.openapi()
        error_responses = _iter_document_error_responses(schema)

        assert len(error_responses) >= _MIN_ERROR_RESPONSES, (
            f"document walk found only {len(error_responses)} error responses; "
            "the traversal or the document is not what this test assumes"
        )

        found_statuses = {
            status for _path, _method, status, _response in error_responses
        }
        for status in _REQUIRED_ERROR_STATUSES:
            assert status in found_statuses, (
                f"no {status} response in the document walk; "
                f"found statuses {sorted(found_statuses)}"
            )

        for path, method, status, response in error_responses:
            content = response.get("content", {})
            where = f"{method.upper()} {path} -> {status}"
            assert _PROBLEM_JSON in content, (
                f"{where} does not declare {_PROBLEM_JSON}; got {sorted(content)}"
            )
            assert _PLAIN_JSON not in content, (
                f"{where} still declares {_PLAIN_JSON} for an error response"
            )

    def test_error_responses_reference_the_shared_error_response_component(
        self,
    ) -> None:
        """The hook preserves the shared schema: error responses ``$ref`` it."""
        import json

        from mkobi.main import app

        schema = app.openapi()
        assert "ErrorResponse" in schema["components"]["schemas"], (
            "the shared ErrorResponse component must survive the media-type hook"
        )

        error_responses = _iter_document_error_responses(schema)
        referenced = [
            (path, method, status)
            for path, method, status, response in error_responses
            if "ErrorResponse"
            in json.dumps(response.get("content", {}).get(_PROBLEM_JSON, {}))
        ]
        assert referenced, (
            "no error response references #/components/schemas/ErrorResponse; "
            "the hook renamed the content key but dropped the shared schema"
        )

    def test_success_responses_still_declare_plain_json(self) -> None:
        """The hook touches 4xx/5xx only; a 2xx response keeps ``application/json``."""
        from mkobi.main import app

        schema = app.openapi()
        success = schema["paths"]["/health"]["get"]["responses"]["200"]
        assert _PLAIN_JSON in success.get("content", {}), (
            "a success response must still declare application/json; "
            "the media-type hook must not touch 2xx responses"
        )


class TestUploadStorageCapacityProblemContract:
    """Both upload admission routes publish the retryable storage-capacity 503.

    B09 publishes the contract before any capacity guard raises it. The two
    routes that will refuse an upload for lack of space must declare the same
    problem response, including the finite ``Retry-After`` header, so a
    generated client sees the retry surface rather than an undocumented 503.
    """

    _UPLOAD_PATH = "/api/v1/upload/{dashboard_id}"
    _MEMBER_PATH = (
        "/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}"
        "/members/{member_id}"
    )
    _FINALIZE_PATH = (
        "/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/finalize"
    )
    _LOAD_PATH = "/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/load"

    def _declared_503(self, path: str, method: str) -> dict[str, Any]:
        from mkobi.main import app

        schema = app.openapi()
        return schema["paths"][path][method]["responses"]["503"]

    def test_legacy_upload_declares_the_retryable_503(self) -> None:
        response = self._declared_503(self._UPLOAD_PATH, "post")
        content = response.get("content", {})
        assert _PROBLEM_JSON in content
        assert _PLAIN_JSON not in content
        assert content[_PROBLEM_JSON]["schema"] == {
            "$ref": "#/components/schemas/ErrorResponse"
        }
        assert "Retry-After" in response.get("headers", {})

    def test_managed_member_declares_the_retryable_503(self) -> None:
        response = self._declared_503(self._MEMBER_PATH, "put")
        content = response.get("content", {})
        assert _PROBLEM_JSON in content
        assert _PLAIN_JSON not in content
        assert content[_PROBLEM_JSON]["schema"] == {
            "$ref": "#/components/schemas/ErrorResponse"
        }
        assert "Retry-After" in response.get("headers", {})

    def test_finalize_and_load_declare_one_shared_retryable_503(self) -> None:
        for path in (self._FINALIZE_PATH, self._LOAD_PATH):
            response = self._declared_503(path, "post")
            content = response.get("content", {})
            assert _PROBLEM_JSON in content
            assert _PLAIN_JSON not in content
            assert content[_PROBLEM_JSON]["schema"] == {
                "$ref": "#/components/schemas/ErrorResponse"
            }
            assert "Retry-After" in response.get("headers", {})
            # FastAPI keys ``responses`` by status, so a route must not carry a
            # second 503 declaration; the shared entry names the queue code.
            description = response.get("description", "")
            assert "UPLOAD_QUEUE_UNAVAILABLE" in description

    def test_generated_error_code_union_contains_the_queue_refusal(self) -> None:
        from mkobi.main import app

        enum = app.openapi()["components"]["schemas"]["ErrorCode"]["enum"]
        assert "UPLOAD_QUEUE_UNAVAILABLE" in enum

    def test_committed_openapi_document_is_current(self) -> None:
        """The committed artifact must match the live application."""
        from mkobi.api.openapi_document import (
            DEFAULT_OUTPUT,
            check_openapi_document,
        )

        assert check_openapi_document(DEFAULT_OUTPUT) == 0, (
            ".ai/context/openapi.json is stale against the live app; regenerate "
            "it in the pinned test-app image and commit the result"
        )


class TestOpenAPIContractGeneration:
    """The client contract renderer is deterministic and its check is read-only.

    The TypeScript contract pipeline (task 223) consumes one canonical OpenAPI
    document. This pins the behaviour it depends on: two clean renders are
    byte-identical, no environment value or secret enters the artifact, and the
    ``--check`` comparison reports drift without writing to the tree.
    """

    def test_render_is_deterministic_and_check_never_writes(
        self, tmp_path, monkeypatch
    ) -> None:
        """Two renders match; the read-only check leaves files untouched."""
        from mkobi.api.openapi_document import (
            check_openapi_document,
            render_openapi_text,
        )
        from mkobi.main import app

        # Force a genuine re-render between calls instead of reusing the
        # FastAPI document cache, so this compares two independent renders.
        app.openapi_schema = None
        first = render_openapi_text()
        app.openapi_schema = None
        second = render_openapi_text()
        assert first == second, "two renders of the same image must be byte-identical"

        # A pinned reproducible-build epoch is accepted and does not alter the
        # timestamp-free output.
        monkeypatch.setenv("SOURCE_DATE_EPOCH", "0")
        assert render_openapi_text() == first
        monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)

        # No environment value or secret may leak into the artifact.
        for name in ("JWT__SECRET_KEY", "ADMIN_PASSWORD", "DATABASE__PASSWORD"):
            value = os.environ.get(name)
            assert not value or value not in first, (
                f"{name} must not appear in the generated OpenAPI artifact"
            )

        # A current document passes the check and is left untouched.
        current = tmp_path / "openapi.json"
        current.write_text(first, encoding="utf-8", newline="\n")
        current_before = current.read_bytes()
        assert check_openapi_document(current) == 0
        assert current.read_bytes() == current_before

        # A stale document fails the check and is still left untouched.
        stale = tmp_path / "stale.json"
        stale.write_text(
            '{"openapi": "3.1.0", "stale": true}\n', encoding="utf-8", newline="\n"
        )
        stale_before = stale.read_bytes()
        assert check_openapi_document(stale) == 1
        assert stale.read_bytes() == stale_before


class TestSharedListPaginationContractOpenAPI:
    """The published document carries the one shared list-pagination contract.

    ``DEFAULT_LIST_LIMIT``/``MAX_LIST_LIMIT``/``DEFAULT_LIST_SKIP`` are the single
    authority for the twelve list endpoints. Two representative operations must
    publish exactly those values, and the deliberately distinct package catalog
    must not be folded into the shared contract.
    """

    def _parameters(self, path: str) -> dict[str, dict[str, Any]]:
        from mkobi.main import app

        schema = app.openapi()
        return {
            parameter["name"]: parameter
            for parameter in schema["paths"][path]["get"]["parameters"]
        }

    def test_representative_routes_publish_the_shared_defaults_and_range(self) -> None:
        """Both representative routes publish 0/100 defaults and the 1000 maximum."""
        from mkobi.app import API_PREFIX
        from mkobi.models.list_pagination import (
            DEFAULT_LIST_LIMIT,
            DEFAULT_LIST_SKIP,
            LIST_LIMIT_DESCRIPTION,
            MAX_LIST_LIMIT,
        )

        for path in (
            f"{API_PREFIX}/admin/users",
            f"{API_PREFIX}/admin/logs/",
        ):
            parameters = self._parameters(path)
            skip = parameters["skip"]["schema"]
            limit = parameters["limit"]["schema"]

            assert skip["default"] == DEFAULT_LIST_SKIP
            assert skip["minimum"] == 0
            assert limit["default"] == DEFAULT_LIST_LIMIT
            assert limit["minimum"] == 1
            assert limit["maximum"] == MAX_LIST_LIMIT
            assert limit["description"] == LIST_LIMIT_DESCRIPTION

    def test_distinct_catalogue_contract_is_not_folded_into_the_shared_defaults(
        self,
    ) -> None:
        """The package catalog publishes its own offset/20/100 contract."""
        from mkobi.app import API_PREFIX
        from mkobi.models.list_pagination import DEFAULT_LIST_LIMIT, MAX_LIST_LIMIT

        parameters = self._parameters(f"{API_PREFIX}/dashboards/packages")
        assert "skip" not in parameters

        offset = parameters["offset"]["schema"]
        limit = parameters["limit"]["schema"]
        assert offset["default"] == 0
        assert limit["default"] == 20
        assert limit["maximum"] == 100
        assert limit["default"] != DEFAULT_LIST_LIMIT
        assert limit["maximum"] != MAX_LIST_LIMIT


class TestFormContractConstraintProjectionOpenAPI:
    """Task 225: the form-contract projection is published and server-owned.

    The dashboard description bound is one named constant shared by the create
    and update DTOs, and the password policy is published as explicit field
    metadata because JSON Schema keywords cannot express it. Both are the exact
    source the TypeScript contract generator projects, so this pins them in the
    published document rather than trusting the Python declaration alone.
    """

    def test_dashboard_description_maximum_is_shared_and_published(self) -> None:
        """Both DTOs publish one description ``maxLength``, 200."""
        from mkobi.main import app
        from mkobi.models.dashboard import DASHBOARD_DESCRIPTION_MAX_LENGTH

        assert DASHBOARD_DESCRIPTION_MAX_LENGTH == 200

        schema = app.openapi()
        schemas = schema["components"]["schemas"]
        for name in ("DashboardCreate", "DashboardUpdate"):
            description = schemas[name]["properties"]["description"]
            string_branch = next(
                branch
                for branch in description["anyOf"]
                if branch.get("type") == "string"
            )
            assert string_branch["maxLength"] == DASHBOARD_DESCRIPTION_MAX_LENGTH

    def test_password_policy_metadata_is_published_by_the_server_validator(
        self,
    ) -> None:
        """Every password field publishes the validator-owned policy metadata."""
        from mkobi.core.security import MAX_PASSWORD_LENGTH
        from mkobi.main import app
        from mkobi.utils.validators import (
            PASSWORD_MIN_LENGTH,
            PASSWORD_REQUIRES_ASCII_LETTER,
            PASSWORD_REQUIRES_DECIMAL_DIGIT,
        )

        expected = {
            "minLength": PASSWORD_MIN_LENGTH,
            "maxBytes": MAX_PASSWORD_LENGTH,
            "requiresAsciiLetter": PASSWORD_REQUIRES_ASCII_LETTER,
            "requiresDecimalDigit": PASSWORD_REQUIRES_DECIMAL_DIGIT,
        }
        # Pin the literal published values as well, so a silent change to the
        # constants behind the metadata still fails here.
        assert expected == {
            "minLength": 8,
            "maxBytes": 72,
            "requiresAsciiLetter": True,
            "requiresDecimalDigit": True,
        }

        schema = app.openapi()
        schemas = schema["components"]["schemas"]
        for name, field in (
            ("RegisterRequest", "password"),
            ("ChangePasswordRequest", "new_password"),
            ("UserCreateRequest", "password"),
        ):
            policy = schemas[name]["properties"][field]["x-password-policy"]
            assert policy == expected


class TestDashboardEffectiveFilterProjectionOpenAPI:
    """The effective-filter projection is published additively on DashboardRead.

    The seven new components must be reachable from the ordinary dashboard
    detail read, keep every array required, reference the one evaluable enum and
    never collide with the unrelated processing ``FilterConfig`` component.
    """

    def test_dashboard_read_publishes_an_optional_effective_filters_reference(
        self,
    ) -> None:
        """The field is a nullable reference and is not required."""
        from mkobi.main import app

        schema = app.openapi()
        read = schema["components"]["schemas"]["DashboardRead"]
        prop = read["properties"]["effective_filters"]

        assert prop["anyOf"] == [
            {"$ref": "#/components/schemas/EffectiveFilters"},
            {"type": "null"},
        ]
        assert "effective_filters" not in read["required"]

    def test_effective_filters_requires_definitions_and_conflicts_arrays(self) -> None:
        """Both lists are required arrays: an empty list is a fact, null is not."""
        from mkobi.main import app

        component = app.openapi()["components"]["schemas"]["EffectiveFilters"]

        assert set(component["required"]) == {"definitions", "conflicts"}
        assert component["properties"]["definitions"]["type"] == "array"
        assert component["properties"]["conflicts"]["type"] == "array"
        assert component["properties"]["definitions"]["items"] == {
            "$ref": "#/components/schemas/EffectiveFilterDefinition"
        }
        assert component["properties"]["conflicts"]["items"] == {
            "$ref": "#/components/schemas/EffectiveFilterConflict"
        }

    def test_definition_type_references_the_evaluable_enum(self) -> None:
        """``type`` reuses the closed evaluable vocabulary instead of a new enum."""
        from mkobi.main import app

        schema = app.openapi()
        definition = schema["components"]["schemas"]["EffectiveFilterDefinition"]

        assert definition["properties"]["type"] == {
            "$ref": "#/components/schemas/EvaluableFilterType"
        }
        assert set(schema["components"]["schemas"]["EvaluableFilterType"]["enum"]) == {
            "select",
            "multiselect",
            "date",
        }
        # The inner fields are required-and-nullable so the generated client sees
        # ``string | null`` rather than an optional property.
        assert "name" in definition["required"]
        assert "options" in definition["required"]
        assert "origins" in definition["required"]

    def test_conflict_reason_and_origin_are_closed_enums(self) -> None:
        """Both vocabularies are closed and carry exactly their declared members."""
        from mkobi.main import app

        schemas = app.openapi()["components"]["schemas"]

        assert set(schemas["EffectiveFilterConflictReason"]["enum"]) == {
            "filter_type_not_evaluable",
            "conflicting_declarations",
            "conflicting_bindings",
            "duplicate_bindings",
        }
        assert set(schemas["EffectiveFilterOrigin"]["enum"]) == {"config", "binding"}

    def test_the_effective_filter_schema_is_additive(self) -> None:
        """Pre-existing components are untouched and the new names are distinct."""
        from mkobi.main import app

        schemas = app.openapi()["components"]["schemas"]
        for name in (
            "EffectiveFilters",
            "EffectiveFilterDefinition",
            "EffectiveFilterOption",
            "EffectiveFilterConflict",
            "EffectiveFilterConflictSource",
        ):
            assert name in schemas, f"{name} is not published"

        # The unrelated processing filter component keeps its own shape ...
        assert set(schemas["FilterConfig"]["properties"]) == {
            "column",
            "operator",
            "value",
        }
        # ... and the tolerant stored filter list is still published unchanged.
        assert schemas["DashboardConfig"]["properties"]["filters"]["anyOf"] == [
            {
                "items": {"additionalProperties": True, "type": "object"},
                "type": "array",
            },
            {"type": "null"},
        ]
        # Removed global filter CRUD components must not come back through this
        # feature: the projection is the only published filter DTO family.
        for name in ("FilterConfigDict", "FilterRead", "FilterCreate", "FilterUpdate"):
            assert name not in schemas


class TestStableRefusalCodesInOpenAPI:
    """Each touched operation advertises its stable refusal code as an example.

    The wire keeps the shared RFC 9457 ``ErrorResponse`` shape; the stable code
    is the machine-readable part a client branches on. These assertions read the
    operation's ``responses`` map (the media type and the ``example.code``), not
    the prose description, so a code that drifts from the handler fails here.
    """

    @staticmethod
    def _example_code(path: str, method: str, status: str) -> str:
        from mkobi.app import API_PREFIX
        from mkobi.main import app

        schema = app.openapi()
        full_path = f"{API_PREFIX}{path}"
        responses = schema["paths"][full_path][method]["responses"]
        assert status in responses, (
            f"{method.upper()} {full_path} does not declare a {status} response"
        )
        content = responses[status]["content"]
        assert "application/problem+json" in content, (
            f"{method.upper()} {full_path} {status} is not problem+json"
        )
        example = content["application/problem+json"].get("example")
        assert example is not None, (
            f"{method.upper()} {full_path} {status} carries no code example"
        )
        return example["code"]

    def test_layout_writes_advertise_permission_denied(self) -> None:
        """POST/PUT/DELETE /layouts carry the policy 403 PERMISSION_DENIED.

        Register row ``DP-12-C`` scopes the normalisation to the layout surface,
        so the three writes declare the same code the policy denials use; the
        other role-prerequisite routes keep ``INSUFFICIENT_PERMISSIONS``.
        """
        assert self._example_code("/layouts", "post", "403") == "PERMISSION_DENIED"
        assert (
            self._example_code("/layouts/{layout_id}", "put", "403")
            == "PERMISSION_DENIED"
        )
        assert (
            self._example_code("/layouts/{layout_id}", "delete", "403")
            == "PERMISSION_DENIED"
        )

    def test_layout_detail_advertises_policy_403_and_unbound_404(self) -> None:
        """GET /layouts/{id} separates policy 403 from unbound 404."""
        assert (
            self._example_code("/layouts/{layout_id}", "get", "403")
            == "PERMISSION_DENIED"
        )
        assert (
            self._example_code("/layouts/{layout_id}", "get", "404")
            == "LAYOUT_NOT_FOUND"
        )

    def test_admin_role_advertises_policy_denial_and_invalid_role(self) -> None:
        """PATCH role advertises 403 PERMISSION_DENIED, 422 VALIDATION_ERROR, 503."""
        from mkobi.app import API_PREFIX
        from mkobi.main import app

        responses = app.openapi()["paths"][
            f"{API_PREFIX}/admin/users/{{user_id}}/role"
        ]["patch"]["responses"]
        assert "503" in responses
        assert (
            self._example_code("/admin/users/{user_id}/role", "patch", "403")
            == "PERMISSION_DENIED"
        )
        assert (
            self._example_code("/admin/users/{user_id}/role", "patch", "422")
            == "VALIDATION_ERROR"
        )

    def test_admin_active_and_delete_advertise_policy_denial(self) -> None:
        """Active and delete refusals are the PERMISSION_DENIED policy class."""
        assert (
            self._example_code("/admin/users/{user_id}/active", "patch", "403")
            == "PERMISSION_DENIED"
        )
        assert (
            self._example_code("/admin/users/{user_id}", "delete", "403")
            == "PERMISSION_DENIED"
        )

    def test_deprecated_user_routes_share_the_same_codes(self) -> None:
        """The deprecated PUT/DELETE advertise the same refusal classes."""
        assert (
            self._example_code("/users/{user_id}", "put", "403") == "PERMISSION_DENIED"
        )
        assert (
            self._example_code("/users/{user_id}", "delete", "403")
            == "PERMISSION_DENIED"
        )

    def test_access_grant_advertises_user_reference_404(self) -> None:
        """The grant operation documents the USER_NOT_FOUND reference."""
        assert (
            self._example_code("/dashboards/{dashboard_id}/access", "post", "404")
            == "USER_NOT_FOUND"
        )

    def test_dashboard_responses_publish_an_effective_permission_example(self) -> None:
        """Read and summary examples show the global-admin effective grant."""
        from mkobi.main import app

        schemas = app.openapi()["components"]["schemas"]
        assert schemas["DashboardRead"]["example"]["permission"] == "admin"
        assert schemas["DashboardSummary"]["example"]["permission"] == "admin"
