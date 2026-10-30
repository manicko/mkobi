"""Access-control boundary sweep over every dashboard-scoped operation.

Every HTTP operation whose route path carries the ``{dashboard_id}`` path
parameter must resolve one of the three dashboard access dependencies declared
in :mod:`mkobi.api.deps`:

* ``require_dashboard_read_access`` (VIEW),
* ``require_dashboard_write_access`` (EDIT),
* ``require_dashboard_admin_access`` (ADMIN).

The sweep walks the live application (``mkobi.main.app``) and inspects each
``APIRoute``'s resolved ``dependant`` graph, so it sees the access gate that is
actually wired regardless of where the decorator is written. This is stronger
than reading source text: an inline ``check_dashboard_access(...)`` statement in
a handler body resolves no dependency and is therefore flagged.

Two validated findings motivate the module:

* **VAL-09-101** — ``GET /dashboards/{dashboard_id}/filter-values`` declares
  ``require_dashboard_read_access`` but was asserted only from its admitting
  side. This sweep pins that the declaration is present for every such
  operation, not only that one.
* **TEST-101** — the ``processing_configs`` handlers enforce dashboard access
  with an inline ``check_dashboard_access(...)`` + ``raise
  AppException(PERMISSION_DENIED)`` rather than ``Depends``, and no test drove
  them without a grant.

EXPECTED RED BEFORE TC-1b. The three ``processing_configs`` operations (GET,
PUT, DELETE of ``/processing-configs/{dashboard_id}``) are the intended
offenders until TC-1b moves their checks onto ``Depends``. They are deliberately
NOT registered below: the sweep must fail on them so the gap is visible. TC-1b
closes them and this module then goes green.

THE EXEMPTION REGISTER (TECH LEAD RULING, 2026-10-24 — CORRECTED BY MEASUREMENT).
Two further operations carry ``{dashboard_id}`` yet resolve no access dependency
because they enforce dashboard scope elsewhere — inside a service the handler
delegates to. They are recorded below as TRACKED DEBT, each entry naming its
enforcement site and its refusing-side tests. The register is matched by
``(path, method)`` pairs, never by module: a *new* inline check in any module
(including an already-exempted router) is a new operation pair and is still
flagged. ``graphs.py`` / ``layouts.py`` / ``data.py`` are NOT in the census at
all — their dashboard id is a query parameter or a ``{graph_id}`` path parameter,
not ``{dashboard_id}``.

TOUCH-BASED MIGRATION APPLIED (Block 8, 2026-10-25). ``dashboards_crud.py`` was
touched for CQ-112, so the touch-based policy fired: the PUT and DELETE
operations of ``/dashboards/{dashboard_id}`` moved their refusals onto the shared
``require_dashboard_write_access`` / ``require_dashboard_admin_access`` gates. Both
entries are therefore retired from this register; the shared dependency now
resolves the access gate. The GET entry stays: its view-level refusal still lives
in ``DashboardService.get_dashboard`` (the route no longer re-wraps it, but the
gate is not a ``Depends``), so it remains tracked debt.

FD-4 AUDIT VERDICT (2026-10-25, tracking ID FD-4). Every remaining exempted
operation was re-verified against its live handler + service path, not assumed
from the prior audit. Each refuses a caller without the required grant AND cannot
be bypassed by a non-owner who merely holds a role: the scope decision rests on
``check_dashboard_access`` / ``AccessRepository.check_access``, which is keyed
strictly on ``(user_id, dashboard_id)`` — an unshared dashboard yields no
permission row, so a non-owner editor/viewer is refused. The only bypass is the
deliberate, role-gated admin bypass (``user.role == UserRole.ADMIN``); it is not
reachable by granting a dashboard permission. NO AUTHORIZATION GAP FOUND.

Refusal coverage was re-checked by name: every ``refusing_side_tests`` entry in
this register still exists and still asserts the refusal (403 with
``PERMISSION_DENIED``, or the existence-first 404). The known unknown — whether a
404-for-a-nonexistent-dashboard refusal test exists for ``POST /upload`` — was
resolved empirically: it is PRESENT as
``tests/test_upload_api.py::TestUploadCSV::test_upload_nonexistent_dashboard``
(asserts the existence-first 404 arm of ``DataService._execute_upload`` before any
access check), so no test was added for it.

MIGRATION POLICY (touch-based). These operations keep their out-of-band
enforcement; an entry may move onto the ``Depends`` deps only when its router is
next touched for another reason (the agreed touch-based strategy). This module
does NOT force a migration, and ``data_worker.py`` is deliberately NOT given an
access check — the worker processes already-admitted files, and the upload path
is the admission gate.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi.routing import APIRoute

from mkobi.app import API_PREFIX

# The dashboard access dependencies a ``{dashboard_id}`` operation may resolve.
# ``require_dashboard_edit_access`` does NOT exist (D4) and is never referenced.
ACCESS_DEPENDENCY_NAMES = frozenset(
    {
        "require_dashboard_read_access",
        "require_dashboard_write_access",
        "require_dashboard_admin_access",
    }
)

# The path parameter that makes an operation dashboard-scoped.
DASHBOARD_PATH_PARAM = "{dashboard_id}"

# Floor for the anti-vacuity check. The census is 16 operations at the time of
# writing; the floor is set below that so ordinary churn does not trip it, while
# still failing loudly if the enumeration silently narrows to nothing.
MIN_DASHBOARD_SCOPED_OPERATIONS = 14


@dataclass(frozen=True)
class ExemptOperation:
    """A dashboard-scoped operation whose access gate lives outside ``Depends``.

    Tracked debt: each entry records WHERE dashboard scope is enforced and which
    tests drive the refusing side, so the exemption can be re-justified or
    retired. Entries are keyed by the concrete ``(path, method)`` pair.
    """

    path: str
    method: str
    enforcement_site: str
    refusing_side_tests: tuple[str, ...]

    @property
    def key(self) -> tuple[str, str]:
        return (self.path, self.method.upper())


# Operation-level exemption register. See the module docstring for the ruling.
# A stale entry (registered operation no longer in the census) fails the
# staleness guard; a newly added inline check is not covered and still fails the
# sweep, because matching is by (path, method).
EXEMPT_OPERATIONS: tuple[ExemptOperation, ...] = (
    ExemptOperation(
        path=f"{API_PREFIX}/dashboards/{DASHBOARD_PATH_PARAM}",
        method="GET",
        enforcement_site=(
            "service layer: DashboardService.get_dashboard(user_id, user_role) "
            "-> existence-first repo.get (None -> 404) then access_repo.check_access "
            "(None -> PermissionDeniedException -> 403); admin bypass is role-gated "
            "[FD-4 audited 2026-10-25: enforced via service layer; refusing-side "
            "covered; ownership cannot bypass; no gap]"
        ),
        refusing_side_tests=(
            "tests/test_dashboards_api.py::TestGetDashboardDetail"
            "::test_get_dashboard_no_access",
            "tests/test_dashboards_api.py::TestAccessControl"
            "::test_access_control_no_access",
            "tests/test_refusal_code_normalisation.py::TestDashboardsCrudRefusalCode"
            "::test_get_dashboard_without_access_is_permission_denied",
        ),
    ),
    ExemptOperation(
        path=f"{API_PREFIX}/upload/{DASHBOARD_PATH_PARAM}",
        method="POST",
        enforcement_site=(
            "role gate (EditorUser) plus service layer: DataService._execute_upload "
            "-> existence-first repo.get (None -> DASHBOARD_NOT_FOUND 404) then "
            "check_dashboard_access(..., EDIT) (False -> DashboardPermissionError "
            "-> 403); admin bypass is role-gated "
            "[FD-4 audited 2026-10-25: enforced via role gate + service layer; "
            "refusing-side covered; ownership cannot bypass; no gap]"
        ),
        refusing_side_tests=(
            "tests/test_upload_api.py::TestUploadCSV::test_upload_no_permission",
            "tests/test_upload_api.py::TestUploadCSV"
            "::test_upload_nonexistent_dashboard",
            "tests/test_data_service.py::test_process_upload_no_permission_raises",
        ),
    ),
    ExemptOperation(
        path=f"{API_PREFIX}/dashboards/{DASHBOARD_PATH_PARAM}/ingestion-batches",
        method="POST",
        enforcement_site=(
            "service layer: IngestionBatchService.create -> managed_target -> "
            "ManagedDashboardGuard.authorize(db, dashboard_id, "
            "DashboardPermission.EDIT, required=True) (actorless/inactive/"
            "force-password-change actor -> PERMISSION_DENIED 403; non-owner "
            "editor/viewer with no DashboardAccess row -> PERMISSION_DENIED 403) "
            "then existence-first DASHBOARD_NOT_FOUND 404; admin bypass is "
            "role-gated [P1-01 documented exemption, D-1: service-level EDIT gate; "
            "refusing-side covered; ownership cannot bypass; no gap]"
        ),
        refusing_side_tests=(
            "tests/dashboard_packages/test_batch_api.py"
            "::test_service_authorization_is_fresh_for_every_operation",
        ),
    ),
    ExemptOperation(
        path=(
            f"{API_PREFIX}/dashboards/{DASHBOARD_PATH_PARAM}"
            "/ingestion-batches/{batch_id}"
        ),
        method="GET",
        enforcement_site=(
            "service layer: IngestionBatchService.status -> shared _batch(..., "
            "DashboardPermission.VIEW) -> ManagedDashboardGuard.authorize(db, "
            "dashboard_id, DashboardPermission.VIEW, required=True) (VIEW is the "
            "weakest level: actorless/inactive/force-password-change actor -> "
            "PERMISSION_DENIED 403; a VIEW-or-stronger DashboardAccess row admits) "
            "then repo.get(batch_id) with batch.dashboard_id != dashboard_id -> "
            "NOT_FOUND 404; admin bypass is role-gated "
            "[P1-01 documented exemption, D-1 correction: status is VIEW via "
            "_batch(..., DashboardPermission.VIEW), NOT managed_target/EDIT; "
            "refusing-side covered; ownership cannot bypass; no gap]"
        ),
        refusing_side_tests=(
            "tests/dashboard_packages/test_batch_api.py"
            "::test_service_authorization_is_fresh_for_every_operation",
            "tests/dashboard_packages/test_batch_api.py"
            "::test_foreign_batch_member_and_closed_request_contracts",
        ),
    ),
    ExemptOperation(
        path=(
            f"{API_PREFIX}/dashboards/{DASHBOARD_PATH_PARAM}"
            "/ingestion-batches/{batch_id}/members/{member_id}"
        ),
        method="PUT",
        enforcement_site=(
            "service layer: IngestionBatchService.upload_member -> shared _batch "
            "default gate -> ManagedDashboardGuard.authorize(db, dashboard_id, "
            "DashboardPermission.EDIT, required=True) (called at entry and again "
            "under the staging namespace lock; actorless/inactive/"
            "force-password-change actor -> PERMISSION_DENIED 403) then "
            "repo.get(batch_id) with batch.dashboard_id != dashboard_id -> "
            "NOT_FOUND 404; admin bypass is role-gated "
            "[P1-01 documented exemption, D-1 correction: no by-name upload_member "
            "refusal test exists, so the shared _batch default-EDIT gate is cited "
            "honestly; refusing-side covered; ownership cannot bypass; no gap]"
        ),
        refusing_side_tests=(
            "tests/dashboard_packages/test_batch_api.py"
            "::test_service_authorization_is_fresh_for_every_operation",
            "tests/dashboard_packages/test_batch_api.py"
            "::test_foreign_batch_member_and_closed_request_contracts",
        ),
    ),
    ExemptOperation(
        path=(
            f"{API_PREFIX}/dashboards/{DASHBOARD_PATH_PARAM}"
            "/ingestion-batches/{batch_id}/finalize"
        ),
        method="POST",
        enforcement_site=(
            "service layer: IngestionBatchService.finalize -> managed_target("
            "lock=True) then shared _batch -> ManagedDashboardGuard.authorize(db, "
            "dashboard_id, DashboardPermission.EDIT, required=True) (actorless/"
            "inactive/force-password-change actor -> PERMISSION_DENIED 403; "
            "non-owner editor/viewer with no DashboardAccess row -> "
            "PERMISSION_DENIED 403) then existence-first DASHBOARD_NOT_FOUND 404; "
            "admin bypass is role-gated "
            "[P1-01 documented exemption, D-1: service-level EDIT gate; "
            "refusing-side covered; ownership cannot bypass; no gap]"
        ),
        refusing_side_tests=(
            "tests/dashboard_packages/test_batch_api.py"
            "::test_service_authorization_is_fresh_for_every_operation",
        ),
    ),
    ExemptOperation(
        path=(
            f"{API_PREFIX}/dashboards/{DASHBOARD_PATH_PARAM}"
            "/ingestion-batches/{batch_id}/load"
        ),
        method="POST",
        enforcement_site=(
            "service layer: IngestionBatchService.load -> managed_target(lock=True) "
            "then shared _batch -> ManagedDashboardGuard.authorize(db, "
            "dashboard_id, DashboardPermission.EDIT, required=True) (actorless/"
            "inactive/force-password-change actor -> PERMISSION_DENIED 403; "
            "non-owner editor/viewer with no DashboardAccess row -> "
            "PERMISSION_DENIED 403) then existence-first DASHBOARD_NOT_FOUND 404; "
            "admin bypass is role-gated "
            "[P1-01 documented exemption, D-1: no by-name load refusal test exists, "
            "so the shared _batch EDIT gate is cited honestly; generation fencing "
            "on load is separately covered by test_http_load_serializes_current_"
            "warning_generation (fencing, not auth) ]"
        ),
        refusing_side_tests=(
            "tests/dashboard_packages/test_batch_api.py"
            "::test_service_authorization_is_fresh_for_every_operation",
        ),
    ),
    ExemptOperation(
        path=(
            f"{API_PREFIX}/dashboards/{DASHBOARD_PATH_PARAM}"
            "/ingestion-batches/{batch_id}/cancel"
        ),
        method="POST",
        enforcement_site=(
            "service layer: IngestionBatchService.cancel -> shared _batch default "
            "gate -> ManagedDashboardGuard.authorize(db, dashboard_id, "
            "DashboardPermission.EDIT, required=True) (actorless/inactive/"
            "force-password-change actor -> PERMISSION_DENIED 403) then "
            "repo.get(batch_id) with batch.dashboard_id != dashboard_id -> "
            "NOT_FOUND 404; admin bypass is role-gated "
            "[P1-01 documented exemption, D-1: service-level EDIT gate; "
            "refusing-side covered; ownership cannot bypass; no gap]"
        ),
        refusing_side_tests=(
            "tests/dashboard_packages/test_batch_api.py"
            "::test_service_authorization_is_fresh_for_every_operation",
        ),
    ),
    ExemptOperation(
        path=f"{API_PREFIX}/dashboards/{DASHBOARD_PATH_PARAM}/data",
        method="DELETE",
        enforcement_site=(
            "service layer: IngestionBatchService.clear -> "
            "ManagedDashboardGuard.authorize(db, dashboard_id, "
            "DashboardPermission.EDIT, required=True) (direct call after the "
            "advisory-lock reload; actorless/inactive/force-password-change actor "
            "-> PERMISSION_DENIED 403; non-owner editor/viewer with no "
            "DashboardAccess row -> PERMISSION_DENIED 403) then existence-first "
            "DASHBOARD_NOT_FOUND 404; admin bypass is role-gated "
            "[P1-01 documented exemption, D-1: clear authorizes EDIT directly; "
            "refusing-side covered; ownership cannot bypass; no gap]"
        ),
        refusing_side_tests=(
            "tests/dashboard_packages/test_batch_api.py"
            "::test_service_authorization_is_fresh_for_every_operation",
        ),
    ),
    ExemptOperation(
        path=(
            f"{API_PREFIX}/dashboards/{DASHBOARD_PATH_PARAM}/package-query"
        ),
        method="POST",
        enforcement_site=(
            "service layer: DashboardQueryService.query -> _query_in_snapshot "
            "-> ManagedDashboardGuard.authorize(db, dashboard_id, "
            "DashboardPermission.VIEW, required=True) re-authorized inside the "
            "service-owned Repeatable Read snapshot (actorless/inactive/"
            "force-password-change actor -> PERMISSION_DENIED 403; a VIEW-or-"
            "stronger DashboardAccess row admits; non-owner viewer with no "
            "DashboardAccess row -> PERMISSION_DENIED 403) then existence-first "
            "DASHBOARD_NOT_FOUND 404; admin bypass is role-gated "
            "[D-1a documented exemption 2026-10-30: discovered by the empirical "
            "GAP-8 run as an eighth service-authorized route; status/view gate "
            "is VIEW, not EDIT; refusing-side covered; ownership cannot bypass; "
            "no gap]"
        ),
        refusing_side_tests=(
            "tests/dashboard_packages/test_dashboard_query_snapshot.py"
            "::test_unrelated_actor_is_denied",
            "tests/dashboard_packages/test_dashboard_query_snapshot.py"
            "::test_inactive_actor_is_denied",
            "tests/dashboard_packages/test_dashboard_query_snapshot.py"
            "::test_revoked_acl_next_request_is_denied",
        ),
    ),
)

_EXEMPT_KEYS = frozenset(entry.key for entry in EXEMPT_OPERATIONS)


def _app() -> object:
    """Return the application object under test."""
    from mkobi.main import app

    return app


def _dashboard_scoped_routes() -> list[APIRoute]:
    """Return every ``APIRoute`` whose path carries ``{dashboard_id}``."""
    return [
        route
        for route in _app().routes  # type: ignore[attr-defined]
        if isinstance(route, APIRoute) and DASHBOARD_PATH_PARAM in route.path
    ]


def _resolved_dependency_names(route: APIRoute) -> set[str]:
    """Return every callable name reachable in ``route``'s dependant graph."""
    names: set[str] = set()
    stack = list(route.dependant.dependencies)
    while stack:
        dependency = stack.pop()
        names.add(getattr(dependency.call, "__name__", ""))
        stack.extend(dependency.dependencies)
    return names


def _operations(route: APIRoute) -> list[tuple[str, str]]:
    """Return the ``(path, method)`` pairs a route serves (one per HTTP verb)."""
    return [(route.path, method.upper()) for method in sorted(route.methods or [])]


class TestEveryDashboardScopedOperationResolvesAccessDependency:
    """The strict sweep: no ``{dashboard_id}`` operation lacks an access gate."""

    def test_no_dashboard_scoped_operation_lacks_access_dependency(self) -> None:
        """Assert every dashboard-scoped operation resolves an access dependency.

        Operations in the exemption register are tracked debt (their gate lives
        elsewhere) and are excluded here — but keyed by ``(path, method)``, so a
        *new* inline check is never covered by an existing entry.
        """
        offenders: list[tuple[str, str]] = []
        for route in _dashboard_scoped_routes():
            has_access_dependency = bool(
                _resolved_dependency_names(route) & ACCESS_DEPENDENCY_NAMES
            )
            if has_access_dependency:
                continue
            for operation in _operations(route):
                if operation in _EXEMPT_KEYS:
                    continue
                offenders.append(operation)

        assert offenders == [], (
            "Every operation whose path carries {dashboard_id} must resolve "
            "require_dashboard_read_access, require_dashboard_write_access or "
            "require_dashboard_admin_access via Depends. "
            "Ungated operations: "
            f"{offenders}"
        )


class TestTheExemptionRegisterStaysHonest:
    """Guard rails so the register cannot silently rot or over-exempt."""

    def test_every_exempted_operation_still_exists(self) -> None:
        """Staleness guard: a registered operation that disappears is a failure.

        If an exempted operation is removed or renamed, its register entry is
        stale and must be deleted; otherwise the register would keep hiding a
        pair that no longer exists.
        """
        live = {
            operation
            for route in _dashboard_scoped_routes()
            for operation in _operations(route)
        }
        stale = sorted(_EXEMPT_KEYS - live)
        assert stale == [], (
            "Exemption register is stale: these operations are registered but "
            f"no longer exist in the dashboard-scoped census: {stale}"
        )

    def test_every_exempted_operation_is_still_ungated(self) -> None:
        """A register entry that gains an access dependency must be removed.

        This keeps the register from protecting an operation whose gate has
        since moved onto ``Depends`` — the exemption would be dead weight.
        """
        gated = [
            operation
            for route in _dashboard_scoped_routes()
            for operation in _operations(route)
            if operation in _EXEMPT_KEYS
            and (_resolved_dependency_names(route) & ACCESS_DEPENDENCY_NAMES)
        ]
        assert gated == [], (
            "These operations now resolve an access dependency but are still in "
            f"the exemption register; remove their entries: {gated}"
        )


class TestTheSweepCoversEveryDashboardScopedOperation:
    """Anti-vacuity floor: the census must be non-empty and plausibly sized."""

    def test_the_census_covers_the_dashboard_scoped_set(self) -> None:
        routes = _dashboard_scoped_routes()
        assert len(routes) >= MIN_DASHBOARD_SCOPED_OPERATIONS, (
            f"sweep census went empty or narrow: found {len(routes)} "
            f"dashboard-scoped routes"
        )

        paths = {route.path for route in routes}
        assert any("filter-values" in path for path in paths), (
            "known member missing: GET /dashboards/{dashboard_id}/filter-values"
        )
        assert any("processing-configs" in path for path in paths), (
            "known member missing: a processing-configs dashboard-scoped operation"
        )
