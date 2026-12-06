"""The single published constraint for a dashboard name.

The rule lives in a neutral module because ``models/dashboard.py`` already
imports ``models/dashboard_package.py``; a shared annotation declared there
would create an import cycle. Both the CRUD write DTOs and the package apply
DTO point at this one annotation, so the published contract cannot diverge.

``Field`` constraints are the only form that publishes JSON Schema, so the
length rule is expressed here and never re-implemented by a validator. The
unit is Unicode code points, matching Python's ``len``.
"""

from typing import Annotated

from pydantic import Field

DASHBOARD_NAME_MIN_LENGTH: int = 3
DASHBOARD_NAME_MAX_LENGTH: int = 100

DashboardName = Annotated[
    str,
    Field(
        min_length=DASHBOARD_NAME_MIN_LENGTH,
        max_length=DASHBOARD_NAME_MAX_LENGTH,
    ),
]
