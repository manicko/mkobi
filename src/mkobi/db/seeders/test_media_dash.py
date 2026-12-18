"""Legacy development seed entry point delegating to the managed Demo seeder.

The historical ``test_media_dash`` dashboard and its raw Generic upserts are
retired. The entry point remains only so existing callers reach the managed
Demo package apply and publication path; no compatibility dashboard is created.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.db.seeders.demo_dashboard import ensure_demo_dashboard


async def ensure_test_media_dash(
    db: AsyncSession | None = None,
    actor_user_id: UUID | None = None,
) -> dict[str, Any]:
    """Delegate to the managed Demo provisioner."""
    return await ensure_demo_dashboard(db=db, actor_user_id=actor_user_id)
