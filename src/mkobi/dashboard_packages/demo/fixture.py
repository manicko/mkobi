"""Deterministic synthetic Demo fixture generated from a fixed seed.

The layout is fixed and values are drawn in row order from a seeded random
generator, so two runs always produce identical bytes on supported Python
versions. The comma-delimited CSV feeds the shared declaration-driven
preparation and managed publication path.
"""

from __future__ import annotations

import csv
import io
import random

DEMO_SEED = 20261218
AUDIENCES = ("Adults", "Kids")
BRANDS = ("Alpha", "Beta")
LAYOUT = (
    ("2025-01-06", "Adults", "Alpha"),
    ("2025-01-13", "Adults", "Beta"),
    ("2025-01-20", "Adults", "Alpha"),
    ("2025-02-03", "Kids", "Alpha"),
    ("2024-12-09", "Adults", "Alpha"),
    ("2024-12-16", "Kids", "Beta"),
)
_HEADER = ("Date", "Audience", "Brand", "Views", "Reactions")


def fixture_rows() -> tuple[dict[str, str], ...]:
    """Return the fixed six synthetic Demo rows in deterministic order."""
    rng = random.Random(DEMO_SEED)
    rows: list[dict[str, str]] = []
    for day, audience, brand in LAYOUT:
        views = rng.randint(10, 100)
        reactions = rng.randint(1, 20)
        rows.append({
            "Date": day,
            "Audience": audience,
            "Brand": brand,
            "Views": str(views),
            "Reactions": str(reactions),
        })
    return tuple(rows)


def fixture_csv() -> bytes:
    """Render the fixture as comma-delimited UTF-8 CSV with LF lines."""
    text = io.StringIO(newline="")
    writer = csv.DictWriter(
        text, fieldnames=list(_HEADER), delimiter=",", lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(fixture_rows())
    return text.getvalue().encode("utf-8")
