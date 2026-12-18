"""Dev seeders package."""

from mkobi.db.seeders.demo_dashboard import ensure_demo_dashboard
from mkobi.db.seeders.test_media_dash import ensure_test_media_dash

__all__ = ["ensure_demo_dashboard", "ensure_test_media_dash"]
