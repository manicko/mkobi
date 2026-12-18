"""Validated developer-managed dashboard resources."""

from mkobi.dashboard_packages.registry import (
    get_preprocessor,
    load_dashboard_package,
    load_package_release,
)

__all__ = ["get_preprocessor", "load_dashboard_package", "load_package_release"]
