"""Shared numeric renderer for a dimension value's stored identity (DP-205).

One logical dimension value can reach the store with different native types --
``{"region": "1"}`` when the source column was text and ``{"region": 1}`` when
it was an integer -- and a reader must be able to look either one up. Row
identity on ``aggregated_data`` is the unique index over the serialised
``dims`` document, so the write path needs one canonical spelling and the read
path needs the identical spelling for a filter.

This module owns that spelling. It is deliberately **neutral**: it depends on
nothing but the standard library, so both the write path
(``data/storage/manager.py::_canonicalize_dim_scalar``) and the read path
(``db/repositories/aggregated_data_repo.py::_graph_filter_conditions``) can use
it without either layer importing the other.

The rule
--------
- ``None`` -> ``None``: the "dimension is missing" identity, which is a real
  JSON ``null`` and stays distinct from the empty string ``""``.
- ``bool`` -> ``"True"`` / ``"False"``, checked **before** ``int`` because
  ``bool`` is an ``int`` subclass. A boolean dimension never collides with a
  ``0``/``1`` dimension.
- ``int`` -> the exact decimal spelling (``"1"``, ``"-2"``,
  ``"9007199254740993"``). Python integers are arbitrary precision, so this is
  lossless at every magnitude.
- ``float`` -> ``None`` when non-finite (``nan``/``inf``/``-inf``): not a
  meaningful category, and the string ``"nan"`` belongs to the literal-text
  dimension of that name.
- ``float`` -> ``"0"`` for **signed zero**. ``-0.0 == 0.0`` is one numeric
  value, and ``repr`` would otherwise hand a filter the spelling ``"-0.0"``.
- ``float`` -> the integer spelling when ``value.is_integer()`` and
  ``abs(value) <= INTEGER_EXACT_LIMIT``: this is what makes a ``Float64``
  holding ``1.0`` land on the same identity as an ``Int64`` holding ``1``.
  The bound is inclusive and is ``2**53`` -- the largest magnitude at which
  every integer in range is exactly representable as a float.
- ``float`` -> ``repr(value)`` otherwise, which is the shortest round-tripping
  spelling (``"1e-07"``, ``"1e+22"``, ``"2.5"``). Native storage would render
  ``1e-07`` through ``numeric`` as ``0.0000001``; the stored text must be the
  spelling a reader can reproduce, and ``repr`` is it.
- anything else -> returned **unchanged**. The caller keeps its own rule for
  non-numeric objects (dates go through ``isoformat()`` on the write path, and
  the read path falls back to ``str()``), because this module knows nothing
  about them.

Above ``INTEGER_EXACT_LIMIT`` an equal ``int`` and ``float`` value deliberately
diverge: the integer keeps every digit, while the float cannot (``2**53 + 1``
is not representable and rounds to ``2**53``), so it renders as its ``repr``.
Rendering the float as an integer would silently invent a category the source
never held.
"""

from __future__ import annotations

import math
from typing import Any

# 2**53: the inclusive bound below which every integer magnitude is exactly
# representable as an IEEE-754 double, so an integral float and an int of the
# same value can share one identity without loss.
INTEGER_EXACT_LIMIT: int = 2**53


def render_dimension_scalar(value: Any) -> Any:
    """Render one dimension value to its canonical stored spelling.

    See the module docstring for the rule and the ``2**53`` boundary. The
    return value is ``None`` for a missing or non-finite value, a ``str`` for a
    ``bool``/``int``/``float``, and the input unchanged for anything else (a
    non-numeric scalar), so callers can apply their own rule to those.

    Args:
        value: A dimension value as it reached the write or the read path.

    Returns:
        ``None`` for the null identity, the canonical text spelling for a
        numeric value, or the value unchanged when it is not numeric.
    """
    if value is None:
        return None
    # ``bool`` is an ``int`` subclass, so it must be handled first or ``True``
    # would render as ``"1"`` and collide with the integer one.
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        # ``-0.0 == 0.0``: one numeric value, one spelling.
        if value == 0:
            return "0"
        if value.is_integer() and abs(value) <= INTEGER_EXACT_LIMIT:
            return str(int(value))
        return repr(value)
    return value
