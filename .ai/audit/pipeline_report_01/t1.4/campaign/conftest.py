"""Reuse the repository test harness for the evidence campaign.

The campaign lives outside ``tests/`` so the default suite never collects it
(it drives real data, real PostgreSQL and real publication runs). It still needs
the harness those tests own — the per-run environment bootstrap, the session
database fixtures and their teardown — so this conftest re-exports them.

``from tests.conftest import *`` brings in the hooks (``pytest_configure``,
``pytest_sessionstart``, ``pytest_sessionfinish``) and every public fixture; the
import itself runs the module-level environment bootstrap that must happen
before any ``mkobi`` import.
"""

from tests.conftest import *  # noqa: F401,F403
from tests.conftest import (  # noqa: F401
    async_db_session,
    async_session_maker,
    async_test_engine,
    setup_test_database,
)
from tests.dashboard_packages.test_package_lifecycle import package_env  # noqa: F401
