"""The one role matrix for an amendment, and the two facts it keeps apart.

A criterion replacement records two different facts and never one in place of
the other: ``authority`` is the **instrument** the change rests on - a
decision-register row such as ``AM-1`` or ``EB-1``, an architecture decision
record, or an explicit owner authorisation - and ``approved_by`` is the **role**
that approved it. :func:`may_approve` decides on the role alone, so a role
written in ``authority`` authorises nothing: a citation is never an approval.

The matrix is the ruling ``AM-1``: a planner proposes; a validator may approve a
clarification or a stronger verification inside the approved scope; only a
maintainer may approve a weakening, a change of product intent, an expansion of
mandatory scope or the removal of an obligation; and a scope authorisation names
the criterion it covers.

This module is a leaf. It imports no planning module, so every layer can ask it
without an import cycle: the loader (:mod:`planning_state`) calls
:func:`may_approve` while it validates a record, the acceptance gate
(:mod:`planning_acceptance`, which re-exports these names as its documented
seam) and the ``amend`` CLI (:mod:`planning_lifecycle`) ask the same functions.
One matrix, one home: a second copy anywhere else is the defect this leaf
forbids.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

#: The four change classes ``AM-1`` names: what an amendment does to the approved
#: scope, as distinct from :data:`CLARIFIES`, :data:`STRENGTHENS` and
#: :data:`WEAKENS`, which say how strong the change is. An amendment records the
#: class it belongs to and the matrix below decides who may approve it.
INSIDE_SCOPE = "inside-approved-scope"
PRODUCT_INTENT = "product-intent"
MANDATORY_SCOPE = "mandatory-scope-expansion"
OBLIGATION_REMOVAL = "obligation-removal"
#: The closed vocabulary of change classes. A record that carries none was
#: written before the field existed and keeps :data:`INSIDE_SCOPE`; a value
#: outside this set is refused rather than mapped, because an unclassified change
#: is exactly the one nobody has decided who may make.
CHANGE_CLASSES: frozenset[str] = frozenset(
    {INSIDE_SCOPE, PRODUCT_INTENT, MANDATORY_SCOPE, OBLIGATION_REMOVAL}
)
#: The row that applies to a change class the classification does not narrow.
ANY_CLASSIFICATION = "*"
CLARIFIES = "clarifies"
STRENGTHENS = "strengthens"
WEAKENS = "weakens"

#: The role that writes a proposal. Approval is a different act, checked by
#: :func:`may_approve`; a proposal is never an acceptance.
PROPOSER_ROLES = frozenset({"planner"})

#: The product authority above the validator and the maintainer. A ruling it
#: issues is the approval (``EB-1`` is one), so it may approve a clarification or
#: a strengthening inside the approved scope. Every class ``AM-1`` reserves to
#: the maintainer - a weakening, a change of product intent, an expansion of
#: mandatory scope and the removal of an obligation - stays reserved to the
#: maintainer, so listing the role cannot lower the bar for those.
PRODUCT_OWNER = "product-owner"

_AUTHORITY_POLICY: Mapping[tuple[str, str], frozenset[str]] = MappingProxyType(
    {
        (CLARIFIES, INSIDE_SCOPE): frozenset(
            {"validator", "maintainer", PRODUCT_OWNER}
        ),
        (STRENGTHENS, INSIDE_SCOPE): frozenset(
            {"validator", "maintainer", PRODUCT_OWNER}
        ),
        (WEAKENS, INSIDE_SCOPE): frozenset({"maintainer"}),
        (ANY_CLASSIFICATION, PRODUCT_INTENT): frozenset({"maintainer"}),
        (ANY_CLASSIFICATION, MANDATORY_SCOPE): frozenset({"maintainer"}),
        (ANY_CLASSIFICATION, OBLIGATION_REMOVAL): frozenset({"maintainer"}),
    }
)


def _normalised(value: object) -> str:
    """Return one recorded value as stripped lowercase text."""
    return str(value or "").strip().lower()


def authority_policy() -> Mapping[tuple[str, str], frozenset[str]]:
    """Return the one authority matrix: what each role may approve.

    The key is ``(classification, change_class)``; :data:`ANY_CLASSIFICATION`
    stands for every classification a change class does not distinguish. The
    value is the set of roles that may approve that pair, and
    :data:`PROPOSER_ROLES` names the role that writes the proposal. A caller asks
    :func:`may_approve` rather than reading the mapping, so an unrecorded
    combination is a refusal rather than a silent pass.
    """
    return _AUTHORITY_POLICY


def may_approve(classification: str, change_class: str, role: str) -> str | None:
    """Return why ``role`` may not approve the change, or ``None`` when it may.

    ``role`` is the approving role - the replacement's ``approved_by``, never the
    instrument its ``authority`` cites - and ``change_class`` is the class the
    amendment records, never one the caller supplies. The exact
    ``(classification, change_class)`` row wins; otherwise the ``any``
    classification row applies. A change class outside :data:`CHANGE_CLASSES` is
    refused rather than assumed approvable, because an unclassified change is
    exactly the one nobody has decided who may make.
    """
    named = _normalised(classification)
    change = _normalised(change_class)
    approver = _normalised(role)
    allowed = _AUTHORITY_POLICY.get((named, change))
    if allowed is None:
        allowed = _AUTHORITY_POLICY.get((ANY_CLASSIFICATION, change))
    if allowed is None:
        return (
            f"{change_class!r} is not a change class the authority policy names; "
            "only a classification and change class the policy records may be "
            "approved"
        )
    if approver in allowed:
        return None
    return (
        f"a {classification!r} {change_class} change is approved by "
        f"{' or '.join(sorted(allowed))}, not {role!r}"
    )
