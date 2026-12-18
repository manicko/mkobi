"""Development seeders runner.

This module provides utilities to run database seeders during application startup
in development environment. The Demo package provisions the managed dashboard
and queues its deterministic fixture through the shared package lifecycle.

Usage in DatabaseStarter.startup():
    if self._config.env == EnvironmentEnum.DEVELOPMENT:
        await run_dev_seeders()
"""

import logging
from typing import Any

from mkobi.db.seeders.demo_dashboard import ensure_demo_dashboard

logger = logging.getLogger(__name__)


async def run_dev_seeders() -> dict[str, Any]:
    """Run all development seeders.

    This function should be called during application startup in development
    environment to ensure the managed Demo instance exists in the database.

    Returns:
        dict with results from all seeders.
    """
    logger.info("Running development seeders...")

    results: dict[str, Any] = {}

    try:
        results["demo"] = await ensure_demo_dashboard()
        logger.info("Development seeders completed successfully")
    except Exception as e:
        logger.error("Development seeders failed: %s", e, exc_info=True)
        # Log but don't raise - seeding failure shouldn't crash the app
        results["error"] = str(e)

    return results
