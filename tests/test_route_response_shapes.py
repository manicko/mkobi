"""CQ-111: every edited route operation publishes a NAMED response shape.

The census for CQ-111 found seventeen operations declared without a
``response_model=``. Two groups among them published a shape that names
nothing:

* eight operations returned a mapping and published FastAPI's auto-generated
  anonymous object (``title`` beginning with ``"Response "``, with either
  ``additionalProperties: true`` or an untyped value schema), so a generated
  client learned only "some object"; and
* two of those were the temporary-password credential reads, which published an
  anonymous ``additionalProperties: {type: string}`` object rather than naming
  the ``temp_password`` field the caller has to read.

The remaining operations in the census are correct and untouched: the eight
``204 No Content`` handlers legitimately publish no body (FastAPI rejects a
``response_model`` on a 204), and ``filter_values.py`` already carries a real
model.

These tests observe the generated document; the handler bodies and their wire
payloads are unchanged. The negative control proves the flag is not vacuously
satisfied -- an operation that still publishes an anonymous object would be
caught rather than passing because the walk found nothing.
"""

from typing import Any

from mkobi.app import API_PREFIX

# Every operation edited by CQ-111, keyed by (method, path). Each published a
# named component after the fix; each published an anonymous object before it.
_EDITED_OPERATIONS: tuple[tuple[str, str], ...] = (
    ("post", f"{API_PREFIX}/admin/users/{{user_id}}/reset-password"),
    ("post", f"{API_PREFIX}/admin/registration-requests/{{request_id}}/approve"),
    ("get", f"{API_PREFIX}/admin/temp-passwords/{{retrieval_token}}"),
    ("post", f"{API_PREFIX}/admin/temp-passwords"),
    ("post", f"{API_PREFIX}/dashboards/{{dashboard_id}}/access"),
    ("delete", f"{API_PREFIX}/dashboards/{{dashboard_id}}/access/{{user_id}}"),
    ("post", f"{API_PREFIX}/dashboards/{{dashboard_id}}/filters"),
    ("delete", f"{API_PREFIX}/dashboards/{{dashboard_id}}/filters/{{filter_id}}"),
)

# The credential responses that must now name the field the caller reads.
_CREDENTIAL_OPERATIONS: tuple[tuple[str, str, str], ...] = (
    ("get", f"{API_PREFIX}/admin/temp-passwords/{{retrieval_token}}", "temp_password"),
    ("post", f"{API_PREFIX}/admin/temp-passwords", "temp_password"),
    (
        "post",
        f"{API_PREFIX}/admin/users/{{user_id}}/reset-password",
        "retrieval_token",
    ),
    (
        "post",
        f"{API_PREFIX}/admin/registration-requests/{{request_id}}/approve",
        "retrieval_token",
    ),
)


def _app_openapi() -> dict[str, Any]:
    """Return the generated OpenAPI document for the application under test."""
    from mkobi.main import app

    return app.openapi()


def _success_schema(operation: dict[str, Any]) -> dict[str, Any] | None:
    """Return the JSON schema of the operation's first 2xx response, if any."""
    for status, response in operation.get("responses", {}).items():
        if not str(status).startswith("2"):
            continue
        content = response.get("content", {})
        media = content.get("application/json")
        if media is not None:
            return media.get("schema")
    return None


def _is_anonymous_generated_object(schema: dict[str, Any] | None) -> bool:
    """Whether ``schema`` is FastAPI's unnamed auto-generated object.

    Such a schema carries a ``title`` beginning with ``"Response "`` and either
    opens its properties (``additionalProperties: true``) or types them
    loosely (``additionalProperties: {...}``) rather than referencing a named
    component.
    """
    if not schema:
        return False
    title = schema.get("title")
    if not isinstance(title, str) or not title.startswith("Response "):
        return False
    return "additionalProperties" in schema and "$ref" not in schema


class TestEditedOperationsPublishNamedShapes:
    """Every CQ-111-edited operation publishes a named component schema."""

    def test_edited_operations_reference_a_named_component(self) -> None:
        schema = _app_openapi()
        paths = schema["paths"]

        for method, path in _EDITED_OPERATIONS:
            operation = paths[path][method]
            success = _success_schema(operation)
            assert success is not None, f"{method.upper()} {path} has no 2xx schema"
            ref = success.get("$ref")
            assert ref is not None, (
                f"{method.upper()} {path} publishes an inline schema "
                f"({success!r}) instead of a named component"
            )
            component_name = ref.rsplit("/", 1)[-1]
            assert component_name in schema["components"]["schemas"], (
                f"{method.upper()} {path} references {component_name}, which is "
                "not a declared component"
            )

    def test_edited_operations_no_longer_publish_an_anonymous_object(self) -> None:
        schema = _app_openapi()
        paths = schema["paths"]

        for method, path in _EDITED_OPERATIONS:
            success = _success_schema(paths[path][method])
            assert not _is_anonymous_generated_object(success), (
                f"{method.upper()} {path} still publishes an anonymous object: "
                f"{success!r}"
            )


class TestAnonymousObjectDetectorIsNotVacuous:
    """Negative control: the detector distinguishes a real pass from a blind one."""

    def test_detector_flags_fastapis_anonymous_object(self) -> None:
        anonymous = {
            "type": "object",
            "additionalProperties": True,
            "title": "Response Example Endpoint",
        }
        assert _is_anonymous_generated_object(anonymous)

    def test_detector_accepts_a_named_reference(self) -> None:
        assert not _is_anonymous_generated_object(
            {"$ref": "#/components/schemas/SuccessResponse"}
        )
        assert not _is_anonymous_generated_object(None)


class TestCredentialResponsesNameTheReadField:
    """The credential responses publish a NAMED field the caller must read."""

    def test_credential_component_declares_the_named_field(self) -> None:
        schema = _app_openapi()
        paths = schema["paths"]
        components = schema["components"]["schemas"]

        for method, path, field_name in _CREDENTIAL_OPERATIONS:
            success = _success_schema(paths[path][method])
            assert success is not None
            ref = success.get("$ref")
            assert ref is not None, (
                f"{method.upper()} {path} does not reference a named component"
            )
            component_name = ref.rsplit("/", 1)[-1]
            properties = components[component_name].get("properties", {})
            assert field_name in properties, (
                f"{method.upper()} {path} -> {component_name} does not declare "
                f"the {field_name!r} field; got {sorted(properties)}"
            )

    def test_temp_password_component_names_exactly_the_credential(self) -> None:
        schema = _app_openapi()
        component = schema["components"]["schemas"]["TempPasswordResponse"]

        assert list(component["properties"]) == ["temp_password"]
        assert component["properties"]["temp_password"].get("type") == "string"
