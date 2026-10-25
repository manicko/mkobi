"""Model-boundary tests for the graph non-empty-name rule (CQ-101a).

The graph ``name`` must carry at least one non-whitespace character on every
route-facing graph request model. Pydantic's ``min_length=1`` rejects ``""`` but
admits ``"   "``, so the whitespace case is an explicit validator, not a length
constraint.

These tests import only ``mkobi.models.graph`` -- they do not reach the
application, ``magic``/libmagic, or the database -- so they run on the Windows
host. Route-level coverage of the same rule lives in ``tests/test_graphs.py``.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from mkobi.models.graph import GraphCreate, GraphRead, GraphUpdate

VALID_GRAPH_CREATE: dict[str, object] = {
    "name": "Valid Name",
    "type": "bar",
    "dashboard_id": str(uuid4()),
    "config": {},
    "dimensions": ["category"],
    "metrics": ["revenue"],
}


class TestGraphCreateNameBoundary:
    """``GraphCreate`` refuses a blank or whitespace-only name."""

    def test_blank_name_is_refused(self) -> None:
        """An empty string is refused (via ``min_length=1``)."""
        with pytest.raises(ValidationError):
            GraphCreate.model_validate({**VALID_GRAPH_CREATE, "name": ""})

    def test_whitespace_only_name_is_refused(self) -> None:
        """A whitespace-only name is refused by the explicit validator."""
        with pytest.raises(ValidationError) as exc_info:
            GraphCreate.model_validate({**VALID_GRAPH_CREATE, "name": "   "})
        assert "blank" in str(exc_info.value)

    def test_valid_name_is_accepted(self) -> None:
        """A name with at least one non-whitespace character validates."""
        model = GraphCreate.model_validate({**VALID_GRAPH_CREATE, "name": " Sales "})
        # Surrounding whitespace is preserved, not trimmed.
        assert model.name == " Sales "


class TestGraphUpdateNameBoundary:
    """``GraphUpdate`` refuses a blank or whitespace-only name."""

    def test_blank_name_is_refused(self) -> None:
        """An empty string is refused on update."""
        with pytest.raises(ValidationError):
            GraphUpdate.model_validate({"name": ""})

    def test_whitespace_only_name_is_refused(self) -> None:
        """A whitespace-only name is refused on update."""
        with pytest.raises(ValidationError) as exc_info:
            GraphUpdate.model_validate({"name": "   "})
        assert "blank" in str(exc_info.value)

    def test_omitted_name_is_accepted(self) -> None:
        """An omitted name stays ``None`` (a partial update touching other fields)."""
        model = GraphUpdate.model_validate({"type": "line"})
        assert model.name is None

    def test_explicit_null_name_is_refused(self) -> None:
        """An explicit ``name: null`` is refused, unlike an omitted name.

        The field is ``str | None`` and defaults to ``None``, yet the blank-name
        validator runs whenever ``name`` is *present* in the body. An explicit
        ``null`` therefore reaches the validator and is refused, while an omitted
        ``name`` never runs it and keeps the partial-update default. Pinning this
        asymmetry stops a later change from silently widening or narrowing the
        update contract.
        """
        with pytest.raises(ValidationError) as exc_info:
            GraphUpdate.model_validate({"name": None})
        assert "blank" in str(exc_info.value)

    def test_valid_name_is_accepted(self) -> None:
        """A non-blank name validates on update."""
        model = GraphUpdate.model_validate({"name": "Updated"})
        assert model.name == "Updated"


class TestGraphReadNameBoundary:
    """``GraphRead`` still serializes a stored graph with a valid name."""

    def test_stored_valid_name_is_readable(self) -> None:
        """A stored graph with a non-blank name validates on the read path."""
        read = GraphRead.model_validate(
            {
                "id": str(uuid4()),
                "name": "Stored Graph",
                "type": "bar",
                "dashboard_id": str(uuid4()),
                "config": {"xaxis": {"title": "X"}},
                "dimensions": ["category"],
                "metrics": ["revenue"],
            }
        )
        assert read.name == "Stored Graph"
