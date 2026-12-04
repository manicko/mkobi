"""Named byte envelope for one managed batch admission request.

A create-batch request is a single JSON document that grows with the number of
declared members, because every member carries a display filename. The transport
guard refuses an oversized document before FastAPI decodes it, so the bound must
be derived from the descriptor contract a client actually sees: re-typing the
filename length here would let the envelope silently shrink below what that
contract still accepts.

Import direction is one-way. This module reads the public descriptor contract
from :mod:`mkobi.models.ingestion_batch`; that module never imports this one.
Nothing here reads environment variables or settings -- the configured member
count is an argument, so the same arithmetic also serves the deployment-policy
bound.
"""

from mkobi.models.ingestion_batch import BatchInput

# Absolute ceiling for one create-batch JSON document. Every budget below is
# clamped here, so no configured member count can lift the process bound past
# this many delivered bytes.
ADMISSION_JSON_CEILING_BYTES = 2 * 1024 * 1024

# Bytes of the enclosing JSON document itself, counted once per request. It is
# deliberately small: it covers the wrapper, while every member is accounted for
# by its own per-entry allowance below.
ADMISSION_JSON_ENVELOPE_BYTES = 64

# Worst-case JSON bytes a single filename character can occupy. A supplementary
# code point serialises as a surrogate pair of ``\uXXXX`` escapes: two escapes of
# six ASCII bytes each, twelve bytes in total, three times the four bytes the
# same code point costs as raw UTF-8.
ESCAPED_CHAR_FACTOR = 12

# Bytes one member entry needs beside its filename: both field names, the
# extension value, the quoting, the separating comma, and the serializer
# whitespace a client is free to insert.
PER_MEMBER_ALLOWANCE_BYTES = 128


def _filename_character_bound() -> int:
    """Return the published maximum filename length of one batch member.

    The bound is read from :class:`mkobi.models.ingestion_batch.BatchInput`'s
    published JSON schema instead of a literal, so a change to the descriptor
    contract moves the envelope with it rather than leaving the two disagreeing.

    Raises:
        RuntimeError: If the descriptor publishes no positive filename bound, in
            which case no defensible envelope exists.
    """
    properties = BatchInput.model_json_schema().get("properties", {})
    bound = properties.get("filename", {}).get("maxLength")
    if not isinstance(bound, int) or isinstance(bound, bool) or bound <= 0:
        raise RuntimeError(
            "BatchInput.filename publishes no positive maxLength, so the "
            "admission JSON envelope cannot be derived"
        )
    return bound


# Longest filename, in Unicode code points, the public descriptor accepts.
MAX_FILENAME_CHARS = _filename_character_bound()

# Worst-case JSON bytes one member entry can require.
PER_MEMBER_BYTES = ESCAPED_CHAR_FACTOR * MAX_FILENAME_CHARS + PER_MEMBER_ALLOWANCE_BYTES


def admission_json_requirement(max_members: int) -> int:
    """Return the bytes an admission declaring ``max_members`` may need.

    This is the unclamped arithmetic: the request wrapper plus one worst-case
    entry per declared member. :func:`admission_json_budget` is the same value
    clamped to the technical ceiling, so both are derived from one formula.
    """
    return ADMISSION_JSON_ENVELOPE_BYTES + max_members * PER_MEMBER_BYTES


def admission_json_budget(max_members: int) -> int:
    """Return the accepted delivered-byte budget for one admission request.

    The configured member count is the only input. The result never exceeds
    :data:`ADMISSION_JSON_CEILING_BYTES`, so a raised deployment policy cannot
    move the process bound.
    """
    return min(ADMISSION_JSON_CEILING_BYTES, admission_json_requirement(max_members))


def _derived_max_descriptor_count() -> int:
    """Return the largest member count whose requirement fits the ceiling.

    The budget itself is clamped, so a larger count still reports the ceiling;
    the difference is that its requirement no longer fits inside it, which is
    exactly where the envelope stops being an honest promise.
    """
    spare = ADMISSION_JSON_CEILING_BYTES - ADMISSION_JSON_ENVELOPE_BYTES
    return spare // PER_MEMBER_BYTES


# Largest descriptor count the 2 MiB envelope fully supports (657 at 255 chars).
DERIVED_MAX_DESCRIPTOR_COUNT = _derived_max_descriptor_count()
