"""Tests for the shared accessible-dashboard filter dependency.

``api/deps.py::get_accessible_dashboard_ids`` is the single implementation of
the set-shaped rule, including the admin bypass. The Generic graphs and layouts
collection routes that consumed it were retired; the shared dependency stays
for collection surfaces that resolve dashboard scope.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from mkobi.api.deps import get_accessible_dashboard_ids
from mkobi.models.dashboard import DashboardSummary
from mkobi.models.enums import DashboardPermission, UserRole
from mkobi.models.user import UserRead


def _user_read(user_id: UUID, role: UserRole) -> UserRead:
    """Build a ``UserRead`` from the fields the dependency reads."""
    now = datetime.now(UTC)
    return UserRead(
        id=user_id,
        email=f"{user_id.hex[:8]}@example.com",
        role=role,
        is_active=True,
        created_at=now,
    )


class _StubDashboardService:
    """Minimal stand-in whose ``get_user_dashboards`` is observable."""

    def __init__(self, dashboards: list[DashboardSummary]) -> None:
        self._dashboards = dashboards
        self.call_count = 0
        self.last_user_role: Any = None

    async def get_user_dashboards(
        self, user_id: UUID, user_role: Any, db: Any
    ) -> list[DashboardSummary]:
        self.call_count += 1
        self.last_user_role = user_role
        return self._dashboards


class _ExplodingDashboardService:
    """A service that fails if the dependency reaches it at all."""

    async def get_user_dashboards(
        self, user_id: UUID, user_role: Any, db: Any
    ) -> list[DashboardSummary]:
        raise AssertionError("admin bypass must not query the dashboard service")


class TestAccessibleDashboardIdsDependency:
    """Unit tests for the shared set-shaped dependency."""

    async def test_admin_role_caller_yields_no_dashboard_filter(self) -> None:
        """An admin short-circuits to ``None`` before any query runs."""
        admin = _user_read(uuid4(), UserRole.ADMIN)

        result = await get_accessible_dashboard_ids(
            user=admin,
            db=None,  # type: ignore[arg-type]
            dashboard_service=_ExplodingDashboardService(),
        )

        assert result is None

    async def test_non_admin_caller_yields_the_dashboards_the_service_reports(
        self,
    ) -> None:
        """A non-admin caller receives exactly the ids the service reports."""
        now = datetime.now(UTC)
        first_id = uuid4()
        second_id = uuid4()
        dashboards = [
            DashboardSummary(
                id=first_id,
                name="first",
                description=None,
                permission=DashboardPermission.VIEW,
                created_at=now,
            ),
            DashboardSummary(
                id=second_id,
                name="second",
                description=None,
                permission=DashboardPermission.VIEW,
                created_at=now,
            ),
        ]
        service = _StubDashboardService(dashboards)
        editor = _user_read(uuid4(), UserRole.EDITOR)

        result = await get_accessible_dashboard_ids(
            user=editor,
            db=None,  # type: ignore[arg-type]
            dashboard_service=service,
        )

        assert result == [first_id, second_id]
        assert service.call_count == 1
        assert service.last_user_role == UserRole.EDITOR
