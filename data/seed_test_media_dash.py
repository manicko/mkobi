"""Seed script for the managed Demo dashboard.

This script is a thin wrapper around the db.seeders module. The demo is
provisioned through package apply and managed fixture publication.
Use `uv run python -c "from mkobi.db.seeders import ensure_demo_dashboard; import asyncio; asyncio.run(ensure_demo_dashboard())"`
or let the application auto-seed in development mode.
"""

import asyncio

from mkobi.db.seeders.demo_dashboard import ensure_demo_dashboard


async def main() -> None:
    """Run the seed script and print summary."""
    print("Seeding Demo dashboard...")

    result = await ensure_demo_dashboard()

    print(f"Dashboard ID: {result['dashboard_id']}")
    print(f"Release ID: {result['release_id']}")
    print(f"Action: {result['action']}")
    print(f"Batch ID: {result['batch_id']}")
    print(f"Data: {result['data']}")
    print("Seeding complete.")


if __name__ == "__main__":
    asyncio.run(main())
