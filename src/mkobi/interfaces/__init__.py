"""Abstract interfaces for dependency injection.

Contains interfaces for repositories and services,
used to break circular dependencies
and improve code testability.
"""

from mkobi.interfaces.repository_interfaces import (
    IAccessRepository,
    IAggregatedDataRepository,
    IDashboardRepository,
    IFilterRepository,
    IGraphRepository,
    IProcessingConfigRepository,
    IProcessingLogRepository,
    IRepository,
    IUserRepository,
)
from mkobi.interfaces.service_interfaces import (
    IAuthService,
    IDashboardService,
    IDataService,
    IFilterService,
    IProcessingConfigService,
    IProcessingLogService,
    IUserService,
)

__all__ = [
    # Repository interfaces
    "IRepository",
    "IUserRepository",
    "IDashboardRepository",
    "IAccessRepository",
    "IAggregatedDataRepository",
    "IFilterRepository",
    "IProcessingConfigRepository",
    "IProcessingLogRepository",
    "IGraphRepository",
    # Service interfaces
    "IAuthService",
    "IUserService",
    "IDashboardService",
    "IFilterService",
    "IDataService",
    "IProcessingConfigService",
    "IProcessingLogService",
]
