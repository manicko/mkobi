"""Behaviour tests for the private sizing input inventory generator.

The generator turns the caller's **explicit ordered** relative-path list under an
owned read-only source root into the ordered ``ManifestInput`` tuple plus its
ordered-contents digest, with finite byte ceilings and a deadline. It never
discovers a file, never writes or decompresses a source byte, and it keeps the
paths in a private draft while shared output carries counts and digests only.

Every test below is a real refusal path or an agreed contract:

* ordering -- the caller's explicit order survives, and another order is another digest;
* duplicates -- a repeated path and a symlink alias are both refused;
* escapes -- ``..``, absolute, drive, backslash and dotted paths, and a link out of the root;
* replacement -- a file changed between draft and verification is caught by digest;
* ceilings -- the private, total and production charges each refuse with their own type;
* deadline -- an expired deadline refuses the draft before any document exists.

The last group proves the draft **round-trips** through the existing
``SizingRunManifest`` validation and the existing bounded ``verify_inputs``.

No test names a case that only proves an internal detail: every assertion is
reachable from the command or the callable the operator actually uses.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import cast

import pytest

from mkobi.config import ManagedBatchSettings
from tests.dashboard_packages import theiss_sizing_cli as cli
from tests.dashboard_packages.test_theiss_preprocessing import source_row
from tests.dashboard_packages.theiss_prepare_capacity import (
    CapacityCancelled,
    ExpectedMember,
)

EXIT_COMPLETE = 0
EXIT_REFUSED = 2

Refusal = cli.InventoryRefusal

MEMBER_BYTES = 1024 * 1024
TOTAL_BYTES = 4 * 1024 * 1024
SECONDS = 60.0


# --- Synthetic sources -------------------------------------------------------


def member_payload(rtg: str) -> bytes:
    header = ";".join(source_row().keys()) + "\n"
    body = ";".join(source_row(RtgPerSum=rtg).values()) + "\n"
    return gzip.compress((header + body).encode("utf-8"), 6, mtime=0)


def build_sources(
    root: Path, names: tuple[str, ...] = ("a.csv.gz", "b.csv.gz")
) -> list[Path]:
    root.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for index, name in enumerate(names):
        path = root / name
        path.write_bytes(member_payload(str(100 + index)))
        paths.append(path)
    return paths


def settings(**overrides: int) -> ManagedBatchSettings:
    values: dict[str, int] = {
        "max_member_expanded_bytes": 16 * 1024 * 1024,
        "max_total_expanded_bytes": 64 * 1024 * 1024,
        "max_aggregate_rows": 200_000,
        "chunk_rows": 8,
        "max_member_compressed_bytes": 64 * 1024 * 1024,
        "max_total_compressed_bytes": 128 * 1024 * 1024,
    }
    values.update(overrides)
    return ManagedBatchSettings(**values)


def blank_manifest(**overrides: object) -> dict[str, object]:
    """A manifest skeleton: caller identity and settings, no inputs yet."""
    values: dict[str, object] = {
        "schema_version": cli.SCHEMA_VERSION,
        "artifact_id": "mkobi-1.0.8-test",
        "worker_image_digest": "sha256:" + "a" * 64,
        "wheel_sha256": "b" * 64,
        "inputs": [],
        "settings": settings().model_dump(),
        "max_elapsed_seconds": SECONDS,
        "max_member_bytes": MEMBER_BYTES,
    }
    values.update(overrides)
    return values


def skeleton(**overrides: object) -> cli.SizingRunManifest:
    """The caller's own manifest, as the assembly supplies it once inputs exist."""
    values = blank_manifest(
        inputs=[{"path": "a.csv.gz", "compressed_bytes": 1, "sha256": "c" * 64}]
    )
    values.update(overrides)
    manifest: cli.SizingRunManifest = cli.SizingRunManifest.model_validate(values)
    return manifest


# --- The callable and the command -------------------------------------------


def generate(
    sources: Path,
    relative: Sequence[str],
    *,
    member_bytes: int = MEMBER_BYTES,
    total_bytes: int = TOTAL_BYTES,
    max_elapsed_seconds: float = SECONDS,
    check_cancelled: Callable[[], None] | None = None,
    manifest: cli.SizingRunManifest | None = None,
) -> cli.InventoryDraft:
    return cli.generate_inventory(
        sources,
        relative,
        max_member_bytes=member_bytes,
        max_total_bytes=total_bytes,
        max_elapsed_seconds=max_elapsed_seconds,
        check_cancelled=check_cancelled,
        manifest=manifest,
    )


def refused(
    sources: Path,
    relative: Sequence[str],
    expected: cli.InventoryRefusal,
    **overrides: object,
) -> cli.SizingError:
    with pytest.raises(cli.SizingError) as raised:
        generate(sources, relative, **overrides)  # type: ignore[arg-type]
    assert raised.value.refusal is expected
    return cast(cli.SizingError, raised.value)


def brief_arguments(
    sources: Path,
    relative: Sequence[str],
    draft_path: Path,
    brief_path: Path,
    **overrides: object,
) -> list[str]:
    values: dict[str, object] = {
        "max_member_bytes": MEMBER_BYTES,
        "max_total_bytes": TOTAL_BYTES,
        "max_elapsed_seconds": SECONDS,
    }
    values.update(overrides)
    arguments = [
        "--source-root",
        str(sources),
        "--draft",
        str(draft_path),
        "--brief",
        str(brief_path),
        "--max-member-bytes",
        str(values["max_member_bytes"]),
        "--max-total-bytes",
        str(values["max_total_bytes"]),
        "--max-elapsed-seconds",
        str(values["max_elapsed_seconds"]),
    ]
    for name in relative:
        arguments += ["--input", name]
    return arguments


def read_document(path: Path) -> dict[str, object]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


# --- Ordering ----------------------------------------------------------------


def test_the_generated_manifest_preserves_the_callers_explicit_order(
    tmp_path: Path,
) -> None:
    """The tuple is emitted in the caller's order, never sorted by path or size."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    draft = generate(sources, [second.name, first.name])
    assert [entry.path for entry in draft.entries] == [second.name, first.name]
    assert draft.entries[0].sha256 == hashlib.sha256(second.read_bytes()).hexdigest()
    assert draft.entries[0].compressed_bytes == second.stat().st_size


def test_a_different_order_yields_a_different_contents_digest(tmp_path: Path) -> None:
    """Position is part of the contents digest, so two orders are two inventories."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    forward = generate(sources, [first.name, second.name])
    reverse = generate(sources, [second.name, first.name])
    assert forward.ordered_contents_sha256 != reverse.ordered_contents_sha256
    assert forward.member_count == reverse.member_count == 2
    assert forward.total_compressed_bytes == reverse.total_compressed_bytes


def test_the_path_aware_digest_tracks_order_and_agrees_with_the_existing_value(
    tmp_path: Path,
) -> None:
    """The draft names the approved order; the approval digest is the existing value."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    forward = generate(sources, [first.name, second.name])
    reverse = generate(sources, [second.name, first.name])
    assert forward.ordered_inputs_sha256 != reverse.ordered_inputs_sha256
    manifest = skeleton(inputs=[entry.model_dump() for entry in forward.entries])
    assert cli._ordered_digest(manifest) == forward.ordered_inputs_sha256


def test_a_callers_later_mutation_cannot_change_the_draft(tmp_path: Path) -> None:
    """The ordered list is copied, so it cannot alias caller state."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    relative = [first.name, second.name]
    draft = generate(sources, relative)
    relative.reverse()
    assert [entry.path for entry in draft.entries] == [first.name, second.name]


# --- Duplicates --------------------------------------------------------------


def test_a_repeated_relative_path_is_refused(tmp_path: Path) -> None:
    """The same path twice is a duplicate position, not two members."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    detail = refused(
        sources, [first.name, second.name, first.name], Refusal.DUPLICATE_INPUT
    )
    assert first.name not in detail.detail and second.name not in detail.detail


def test_a_symlink_alias_of_a_member_is_a_duplicate(tmp_path: Path) -> None:
    """Two spellings of one file are one member; the alias is refused."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    alias = sources / "alias.csv.gz"
    alias.symlink_to(first)
    refused(sources, [first.name, alias.name], Refusal.DUPLICATE_INPUT)


def test_an_empty_inventory_is_refused(tmp_path: Path) -> None:
    """An inventory names at least one member; an empty selection is not a draft."""
    sources = tmp_path / "sources"
    build_sources(sources)
    refusal = refused(sources, [], Refusal.INVALID_MANIFEST)
    assert "at least one member" in refusal.detail


# --- Path escapes ------------------------------------------------------------


@pytest.mark.parametrize(
    "relative",
    [
        "../outside.csv.gz",
        "nested/../../outside.csv.gz",
        "/etc/passwd",
        "C:/windows/x.csv.gz",
        "a\\b.csv.gz",
        ".",
        "nested//x.csv.gz",
    ],
)
def test_an_escaping_or_non_relative_path_is_refused(
    tmp_path: Path, relative: str
) -> None:
    """``..``, absolute, drive, backslash and dotted paths never resolve to a file."""
    sources = tmp_path / "sources"
    build_sources(sources)
    (tmp_path / "outside.csv.gz").write_bytes(member_payload("1"))
    refused(sources, [relative], Refusal.PATH_ESCAPE)


def test_a_symlink_escaping_the_owned_root_is_refused(tmp_path: Path) -> None:
    """A link that resolves outside the root is an escape, not an input."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    outside = tmp_path / "secret.csv.gz"
    outside.write_bytes(first.read_bytes())
    escape = sources / "escape.csv.gz"
    escape.symlink_to(outside)
    refused(sources, [escape.name], Refusal.PATH_ESCAPE)


def test_a_directory_inside_the_root_is_not_a_member(tmp_path: Path) -> None:
    """Only regular files are members, so a directory is refused."""
    sources = tmp_path / "sources"
    build_sources(sources)
    (sources / "nested").mkdir()
    refused(sources, ["nested"], Refusal.UNSUPPORTED_PATH)


def test_a_missing_member_is_refused(tmp_path: Path) -> None:
    """An absent path is never silently skipped."""
    sources = tmp_path / "sources"
    build_sources(sources)
    refused(sources, ["absent.csv.gz"], Refusal.UNSUPPORTED_PATH)


def test_a_missing_source_root_is_refused(tmp_path: Path) -> None:
    """Without an owned directory, no path can be resolved at all."""
    refused(tmp_path / "absent-root", ["a.csv.gz"], Refusal.PATH_ESCAPE)


def test_a_source_root_that_is_not_a_directory_is_refused(tmp_path: Path) -> None:
    """A root that is not a directory cannot own an inventory."""
    target = tmp_path / "file.csv.gz"
    target.write_bytes(member_payload("1"))
    link = tmp_path / "root"
    link.symlink_to(target)
    refused(link, ["anything"], Refusal.PATH_ESCAPE)


def test_there_is_no_wildcard_discovery(tmp_path: Path) -> None:
    """A pattern is a literal relative path: refused, never expanded over the tree."""
    sources = tmp_path / "sources"
    build_sources(sources)
    refused(sources, ["*.csv.gz"], Refusal.UNSUPPORTED_PATH)
    assert not list(tmp_path.rglob("*.json"))


# --- Replacement -------------------------------------------------------------


def test_a_file_changed_between_draft_and_verification_is_detected(
    tmp_path: Path,
) -> None:
    """A same-size replacement after the draft is caught by the digest below it."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    draft = generate(sources, [first.name])
    manifest = cli.build_manifest(
        draft, tmp_path / "sizing-inputs.json", blank_manifest()
    )
    replaced = b"X" * first.stat().st_size
    assert len(replaced) == first.stat().st_size
    first.write_bytes(replaced)
    with pytest.raises(cli.SizingError) as raised:
        cli.verify_inputs(manifest, (first,))
    assert raised.value.refusal is cli.Refusal.DIGEST_MISMATCH


def test_a_draft_whose_entries_were_rewritten_is_refused_by_the_assembly(
    tmp_path: Path,
) -> None:
    """A draft whose entries no longer fold to its own digest is not a round trip."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    draft = generate(sources, [first.name])
    rewritten = draft.model_copy(
        update={"entries": (draft.entries[0].model_copy(update={"sha256": "0" * 64}),)}
    )
    with pytest.raises(cli.SizingError) as raised:
        cli.build_manifest(rewritten, tmp_path / "sizing-inputs.json", blank_manifest())
    assert raised.value.refusal is Refusal.DRAFT_REPLACED


def test_the_drafted_bytes_are_the_stored_bytes_not_the_decompressed_stream(
    tmp_path: Path,
) -> None:
    """The digest covers the stored bytes, so a re-gzip is a replacement."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    draft = generate(sources, [first.name])
    stored = first.read_bytes()
    assert draft.entries[0].sha256 == hashlib.sha256(stored).hexdigest()
    assert (
        draft.entries[0].sha256 != hashlib.sha256(gzip.decompress(stored)).hexdigest()
    )
    assert draft.entries[0].compressed_bytes == len(stored)


# --- Byte ceilings -----------------------------------------------------------


def test_the_member_ceiling_is_refused_with_its_own_type(tmp_path: Path) -> None:
    """A member larger than the per-member ceiling stops the draft there."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    refused(
        sources,
        [first.name],
        Refusal.MEMBER_CEILING,
        member_bytes=first.stat().st_size - 1,
    )


def test_the_total_ceiling_is_refused_with_its_own_type(tmp_path: Path) -> None:
    """Members that fit alone but not together exceed the total ceiling."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    combined = first.stat().st_size + second.stat().st_size
    refused(
        sources,
        [first.name, second.name],
        Refusal.TOTAL_CEILING,
        total_bytes=combined - 1,
    )


def test_the_ceilings_are_exact_boundaries(tmp_path: Path) -> None:
    """A member of exactly the ceiling fits, so the comparison is not off by one."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    draft = generate(
        sources,
        [first.name, second.name],
        member_bytes=max(first.stat().st_size, second.stat().st_size),
        total_bytes=first.stat().st_size + second.stat().st_size,
    )
    assert draft.total_compressed_bytes == first.stat().st_size + second.stat().st_size


@pytest.mark.parametrize(
    "overrides",
    [
        {"member_bytes": 0},
        {"member_bytes": -1},
        {"total_bytes": 0},
        {"total_bytes": -5},
        {"max_elapsed_seconds": 0.0},
        {"max_elapsed_seconds": -1.0},
        {"max_elapsed_seconds": float("inf")},
        {"max_elapsed_seconds": float("nan")},
    ],
)
def test_an_unbounded_or_nonfinite_bound_is_refused(
    tmp_path: Path, overrides: dict[str, object]
) -> None:
    """There is no ``None``-means-unlimited default: every bound must be stated."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    refused(sources, [first.name], Refusal.INVALID_BOUND, **overrides)


def test_a_nonfinite_bound_is_refused_even_if_the_model_is_bypassed(
    tmp_path: Path,
) -> None:
    """A model built with ``model_construct`` still cannot smuggle an infinite bound."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    bounds = cli.InventoryBounds.model_construct(
        max_member_bytes=math.inf,
        max_total_bytes=TOTAL_BYTES,
        max_elapsed_seconds=SECONDS,
    )
    paths = cli.resolve_relative_inputs(sources, [first.name])
    with pytest.raises(cli.SizingError) as raised:
        cli.describe_inputs(paths, [first.name], bounds, settings())
    assert raised.value.refusal is Refusal.INVALID_BOUND


def test_a_member_over_the_production_member_charge_is_refused(tmp_path: Path) -> None:
    """A member the production stage would refuse is refused by the inventory."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    tight = settings(max_member_compressed_bytes=first.stat().st_size - 1)
    refused(sources, [first.name], Refusal.PRODUCTION_MEMBER_CEILING, manifest=tight)


def test_an_inventory_over_the_production_total_charge_is_refused(
    tmp_path: Path,
) -> None:
    """Members that together exceed the production total are refused."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    combined = first.stat().st_size + second.stat().st_size
    tight = settings(
        max_member_compressed_bytes=combined - 1,
        max_total_compressed_bytes=combined - 1,
    )
    refused(
        sources,
        [first.name, second.name],
        Refusal.PRODUCTION_TOTAL_CEILING,
        manifest=tight,
    )


def test_the_production_charges_are_the_callers_settings(tmp_path: Path) -> None:
    """A draft held to the production charges reports exactly those charges."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    draft = generate(sources, [first.name], manifest=settings())
    assert draft.production_member_bytes == 64 * 1024 * 1024
    assert draft.production_total_bytes == 128 * 1024 * 1024


def test_the_draft_records_the_tighter_of_the_two_ceilings(tmp_path: Path) -> None:
    """The recorded ceiling is what was actually enforced, never the looser one."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    tighter = settings(max_member_compressed_bytes=700, max_total_compressed_bytes=900)
    draft = generate(
        sources,
        [first.name],
        member_bytes=MEMBER_BYTES,
        total_bytes=TOTAL_BYTES,
        manifest=tighter,
    )
    assert draft.max_member_bytes == 700
    assert draft.max_total_bytes == 900
    assert draft.production_member_bytes == 700
    assert draft.production_total_bytes == 900


# --- Deadline ----------------------------------------------------------------


def test_an_expired_deadline_refuses_the_draft(tmp_path: Path) -> None:
    """A deadline in the past stops the run before any entry is produced."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    refused(sources, [first.name], Refusal.DEADLINE, max_elapsed_seconds=1e-9)


def test_a_deadline_that_expires_between_members_stops_the_walk(tmp_path: Path) -> None:
    """The hook is consulted per member, so a late expiry still stops typing."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    budget = {"left": 1}

    def expire_after_one() -> None:
        budget["left"] -= 1
        if budget["left"] < 0:
            raise CapacityCancelled("the inventory deadline elapsed")

    with pytest.raises(cli.SizingError) as raised:
        generate(sources, [first.name, second.name], check_cancelled=expire_after_one)
    assert raised.value.refusal is Refusal.DEADLINE


# --- Private draft ownership -------------------------------------------------


def test_the_private_draft_keeps_the_paths_the_shared_brief_never_sees(
    tmp_path: Path,
) -> None:
    """Paths live in the private draft; the shared copy is counts and digests only."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    draft_path = tmp_path / "private" / "sizing-inputs.json"
    brief_path = tmp_path / "shared" / "inventory-brief.json"
    code = cli.inventory_main(
        brief_arguments(sources, [second.name, first.name], draft_path, brief_path)
    )
    assert code == EXIT_COMPLETE
    written = read_document(draft_path)
    bodies = cast(list[dict[str, object]], written["entries"])
    assert [entry["path"] for entry in bodies] == [second.name, first.name]
    assert written["approved"] is False
    brief = read_document(brief_path)
    assert sorted(brief) == sorted(cli.INVENTORY_BRIEF_KEYS)
    assert brief["member_count"] == 2
    assert brief["approved"] is False
    encoded = json.dumps(brief)
    for name in (first.name, second.name, "sources"):
        assert name not in encoded
    for setting in settings().model_dump():
        assert setting not in encoded


def test_a_sensitive_source_name_never_reaches_the_shared_brief(tmp_path: Path) -> None:
    """A real export's name can carry identity; the private draft keeps it, the brief does not."""
    sources = tmp_path / "sources"
    name = "client-acme-2026-revenue.csv.gz"
    (first,) = build_sources(sources, names=(name,))
    draft = generate(sources, [first.name])
    assert draft.entries[0].path == name
    assert "client-acme" not in json.dumps(draft.shared_brief())


@pytest.mark.parametrize(
    ("relative", "overrides"),
    [
        ("duplicate", {}),
        ("escape", {}),
        ("member", {"max_member_bytes": 1}),
        ("total", {"max_total_bytes": 1}),
        ("deadline", {"max_elapsed_seconds": 1e-9}),
    ],
)
def test_a_refused_command_writes_no_document(
    tmp_path: Path, relative: str, overrides: dict[str, object]
) -> None:
    """Ordering, duplicates, escapes, ceilings and deadline all refuse before writing."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    names = {
        "duplicate": [first.name, first.name],
        "escape": ["../escape.csv.gz"],
        "member": [first.name],
        "total": [first.name, second.name],
        "deadline": [first.name],
    }[relative]
    draft_path = tmp_path / "private" / "sizing-inputs.json"
    brief_path = tmp_path / "shared" / "inventory-brief.json"
    code = cli.inventory_main(
        brief_arguments(sources, names, draft_path, brief_path, **overrides)
    )
    assert code == EXIT_REFUSED
    assert not draft_path.exists() and not brief_path.exists()


def test_an_occupant_is_never_replaced_by_a_new_draft(tmp_path: Path) -> None:
    """The draft is created exclusively: a second run cannot overwrite one."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    draft_path = tmp_path / "private" / "sizing-inputs.json"
    cli.write_private_draft(
        draft_path, generate(sources, [first.name]), source_root=sources
    )
    kept = draft_path.read_text(encoding="utf-8")
    with pytest.raises(cli.SizingError) as raised:
        cli.write_private_draft(
            draft_path, generate(sources, [first.name]), source_root=sources
        )
    assert raised.value.refusal is Refusal.DRAFT_OCCUPIED
    assert draft_path.read_text(encoding="utf-8") == kept


def test_a_draft_inside_the_source_tree_is_refused(tmp_path: Path) -> None:
    """A draft under the owned source root would mix output with sources."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    draft_path = sources / "sizing-inputs.json"
    with pytest.raises(cli.SizingError) as raised:
        cli.write_private_draft(
            draft_path, generate(sources, [first.name]), source_root=sources
        )
    assert raised.value.refusal is Refusal.ROOT_INSIDE_SOURCES
    assert not draft_path.exists()


def test_a_symlinked_ancestor_cannot_redirect_the_draft(tmp_path: Path) -> None:
    """The destination is resolved before it is written, so an alias cannot escape."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    owned = tmp_path / "owned"
    owned.mkdir()
    alias = owned / "alias"
    alias.symlink_to(sources, target_is_directory=True)
    with pytest.raises(cli.SizingError) as raised:
        cli.write_private_draft(
            alias / "sizing-inputs.json",
            generate(sources, [first.name]),
            source_root=sources,
        )
    assert raised.value.refusal is Refusal.ROOT_INSIDE_SOURCES
    assert not (sources / "sizing-inputs.json").exists()


# --- No discovery, no source mutation ---------------------------------------


def test_the_generator_opens_sources_read_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No source byte is written or decompressed: every source open is ``rb``."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    modes: list[str] = []
    real_open = Path.open
    original = {path: path.read_bytes() for path in (first, second)}

    def recording_open(target: Path, *args: object, **kwargs: object) -> object:
        mode = str(args[0] if args else kwargs.get("mode", "r"))
        if target.name in (first.name, second.name):
            modes.append(mode)
        return real_open(target, mode)

    monkeypatch.setattr(Path, "open", recording_open)
    try:
        draft = generate(sources, [first.name, second.name])
    finally:
        monkeypatch.undo()
    assert draft.member_count == 2
    assert modes and set(modes) == {"rb"}
    assert {path: path.read_bytes() for path in (first, second)} == original


def test_the_generator_never_discovers_or_walks_the_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No globbing or directory listing is consulted at all."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)

    def forbidden(*args: object, **kwargs: object) -> object:
        raise AssertionError("the generator must not discover or walk a tree")

    monkeypatch.setattr(Path, "glob", forbidden)
    monkeypatch.setattr(Path, "rglob", forbidden)
    monkeypatch.setattr(Path, "iterdir", forbidden)
    draft = generate(sources, [first.name, second.name])
    assert [entry.path for entry in draft.entries] == [first.name, second.name]


# --- Round trip --------------------------------------------------------------


def test_the_draft_round_trips_through_the_existing_manifest_validation(
    tmp_path: Path,
) -> None:
    """Approved draft entries become the manifest's own input tuple, order intact."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    draft = generate(sources, [second.name, first.name])
    manifest = cli.build_manifest(
        draft, tmp_path / "sizing-inputs.json", blank_manifest()
    )
    assert manifest.inputs == draft.entries
    assert [entry.path for entry in manifest.inputs] == [second.name, first.name]
    assert cli.ordered_contents_digest(manifest.inputs) == draft.ordered_contents_sha256
    assert cli._ordered_digest(manifest) == draft.ordered_inputs_sha256
    # It is also a plain, closed document the existing loader accepts.
    document = blank_manifest(inputs=[entry.model_dump() for entry in draft.entries])
    reparsed = cli.SizingRunManifest.model_validate(document)
    assert reparsed.inputs == draft.entries
    assert cli.expected_members(reparsed) == (
        ExpectedMember(
            compressed_bytes=draft.entries[0].compressed_bytes,
            sha256=draft.entries[0].sha256,
        ),
        ExpectedMember(
            compressed_bytes=draft.entries[1].compressed_bytes,
            sha256=draft.entries[1].sha256,
        ),
    )


def test_the_draft_round_trips_through_staged_byte_verification(tmp_path: Path) -> None:
    """The existing bounded verification accepts the bytes the generator described."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    draft = generate(sources, [first.name, second.name])
    manifest = cli.build_manifest(
        draft, tmp_path / "sizing-inputs.json", blank_manifest()
    )
    paths = cli.resolve_inputs(manifest, sources)
    assert paths == (first.resolve(), second.resolve())
    cli.verify_inputs(manifest, paths)
    # A replaced member cannot pass the same verification.
    second.write_bytes(b"Z" * second.stat().st_size)
    with pytest.raises(cli.SizingError) as raised:
        cli.verify_inputs(manifest, paths)
    assert raised.value.refusal is cli.Refusal.DIGEST_MISMATCH


def test_an_approved_draft_drives_the_real_preparation_path(tmp_path: Path) -> None:
    """The draft is accepted end to end by the adapter, not only by the CLI model."""
    from tests.dashboard_packages import theiss_prepare_capacity as adapter

    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    draft = generate(sources, [second.name, first.name])
    manifest = cli.build_manifest(
        draft, tmp_path / "sizing-inputs.json", blank_manifest()
    )
    paths = cli.resolve_inputs(manifest, sources)
    report = adapter.prepare_capacity(
        paths,
        settings=manifest.settings,
        scratch_parent=tmp_path / "scratch",
        expected=cli.expected_members(manifest),
    )
    assert report.state is adapter.CapacityState.COMPLETE
    assert report.content_digest == draft.ordered_contents_sha256


def test_the_assembly_keeps_identity_and_settings_ownership(tmp_path: Path) -> None:
    """The generator never invents identity or settings; the assembly keeps them."""
    sources = tmp_path / "sources"
    (first, second) = build_sources(sources)
    draft = generate(sources, [second.name, first.name])
    assembly = blank_manifest(artifact_id="operator-chosen", max_member_bytes=2048)
    manifest = cli.build_manifest(draft, tmp_path / "sizing-inputs.json", assembly)
    assert manifest.artifact_id == "operator-chosen"
    assert manifest.max_member_bytes == 2048
    assert manifest.settings == settings()


@pytest.mark.parametrize(
    "overrides",
    [
        {"max_elapsed_seconds": 1e-12},
        {"max_member_bytes": 1},
        {
            "settings": settings(max_member_compressed_bytes=1).model_dump(),
            "max_member_bytes": 10**9,
        },
    ],
)
def test_the_assembly_refuses_an_effort_that_cannot_verify_the_draft(
    tmp_path: Path, overrides: dict[str, object]
) -> None:
    """A signed effort too tight for the drafted bytes is refused, not accepted."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    draft = generate(sources, [first.name])
    with pytest.raises(cli.SizingError) as raised:
        cli.build_manifest(
            draft, tmp_path / "sizing-inputs.json", blank_manifest(**overrides)
        )
    assert raised.value.refusal is Refusal.DRAFT_ENVELOPE


def test_the_assembly_refuses_a_nonfinite_deadline_even_past_the_model(
    tmp_path: Path,
) -> None:
    """The closed model already rejects ``inf``; the assembly guards against a bypass."""
    sources = tmp_path / "sources"
    (first,) = build_sources(sources, names=("a.csv.gz",))
    draft = generate(sources, [first.name])
    assembly = cli.SizingRunManifest.model_validate(
        blank_manifest(inputs=[entry.model_dump() for entry in draft.entries])
    ).model_copy(update={"max_elapsed_seconds": float("inf")})
    with pytest.raises(cli.SizingError) as raised:
        cli.build_manifest(draft, tmp_path / "sizing-inputs.json", assembly)
    assert raised.value.refusal is Refusal.DRAFT_ENVELOPE
