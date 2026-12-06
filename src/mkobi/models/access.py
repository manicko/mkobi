from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mkobi.models.enums import DashboardPermission


class AccessCheck(BaseModel):
    """Model for checking dashboard access."""

    user_id: UUID
    dashboard_id: UUID
    required_permission: DashboardPermission = DashboardPermission.VIEW

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "user_id": "550e8400-e29b-41d4-a716-446655440000",
                "dashboard_id": "550e8400-e29b-41d4-a716-446655440001",
                "required_permission": "view",
            }
        },
    )


class AccessGrant(BaseModel):
    """Model for granting dashboard access."""

    user_id: UUID
    dashboard_id: UUID
    permission: DashboardPermission = DashboardPermission.VIEW

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "user_id": "550e8400-e29b-41d4-a716-446655440000",
                "dashboard_id": "550e8400-e29b-41d4-a716-446655440001",
                "permission": "edit",
            }
        },
    )


class AccessGrantResponse(BaseModel):
    """Response returned after granting dashboard access.

    Echoes the grant that was written: the dashboard and user it applies to and
    the permission level that was set. ``permission`` is published as the
    ``DashboardPermission`` enum so a generated client sees the vocabulary.
    """

    message: str
    dashboard_id: str
    user_id: str
    permission: DashboardPermission

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "message": "Access granted",
                "dashboard_id": "550e8400-e29b-41d4-a716-446655440001",
                "user_id": "550e8400-e29b-41d4-a716-446655440000",
                "permission": "edit",
            }
        },
    )
