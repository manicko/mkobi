"""Verify a state-bearing task move without writing to the worktree, index, or Git objects.

The move records implementation; the closure block records the terminal state
and the evidence that proves it.  A closure may change only the five lifecycle
fields in :data:`LIFECYCLE_FIELDS`; every other top-level field is protected and
is proven byte-identical to the snapshot taken before the move by
:func:`protected_digest`.

``snapshot`` records two digests: the record digest over the whole file, and the
protected digest over every top-level field except the lifecycle ones.  The
protected projection keeps each surviving field's own text, including its
formatting, and only removes the lifecycle fields' text spans, so formatting
elsewhere is untouched rather than reserialised.

``verify`` requires the protected digest unchanged.  A changed record digest is
accepted only when the protected digest proves that every difference lies inside
:data:`LIFECYCLE_FIELDS`; a protected difference fails naming the field and both
values.  The helper never rewrites a value to make a check pass: a terminal state
it cannot prove stays visible as a non-terminal status.

Refusal and finding codes
-------------------------
``DESTINATION-COLLISION``      the destination path already exists
``WRONG-DIRECTORY``            the destination is not the terminal ``done/`` queue
``PROTECTED-FIELD``            a protected top-level field changed
``PROTECTED-CONTENT``          protected text changed without a nameable field
``PROTECTED-PARSE``            the record is not a YAML mapping
``NON-TERMINAL-STATUS``        the recorded status is not a terminal status
``MILESTONE-MISMATCH``         ``roadmap_milestone`` disagrees with the reviewed one
``OPEN-PREREQUISITE``          ``depends_on`` names a task that is not terminal
``INCOMPLETE-CLOSURE``         the closure block is missing or malformed
``MISSING-VERDICT``            a research or audit closure records no verdict
``UNDISPOSED-FINDING``         a material finding has no residual disposition
``OWNER-DECISION-WITHOUT-OWNER`` a residual item defers without naming an owner
``NO-GO-NOT-CANCELLED``        a ``no-go`` verdict was not recorded as a cancellation
``VERDICT-NOT-CANCELLED``      a releasing verdict was recorded as a cancellation
``CANCELLED-WITHOUT-REASON``   a cancellation records no reason
``CANCELLED-WITHOUT-SOURCE-VERDICT`` a research cancellation omits its verdict
``GO-WITH-CHANGES-UNAMENDED``  a ``go-with-changes`` adjustment has no amendment
``RENDER-PIN-STALE``           the live ``roadmap-tree`` region digest and
                               ``LIVE_REGION_SHA256`` disagree at the commit

A ``type: batch`` parent is refused through the same list, because its
``closure.state: done`` is an integrated acceptance rather than one task's
verdict.  Membership is derived from every member's ``batch_parent``; the parent
stores no list, so no second store can disagree about who is in the batch.  The
eight refusals are:

``BATCH-MEMBER-OPEN``            a member is still in the open queue or non-terminal
``BATCH-CRITERION-UNMAPPED``     an acceptance criterion is not mapped exactly once
``BATCH-SELF-ACCEPTANCE``        the acceptor is not independent of the executor
``BATCH-VALIDATION-ARTEFACT-MISSING`` no evidence names a durable validation report
``BATCH-MEMBER-UNDISPOSED``      a research or audit member is not disposed
``BATCH-VERIFIER-NOT-INDEPENDENT`` a member verifies a member of the same executor
``BATCH-CANCELLED-UNAMENDED``    a cancelled member has no owner-authorised amendment
``BATCH-MEMBER-REOPENED``        a member is open while the parent already records done

The first seven are decided from the parent record and the task index alone.
The last is the same rule as the first, reported when the helper re-runs over a
settled corpus (``roadmap.py check``) instead of over a move.  Whether the
documentation and architectural constraints a batch promised were verified is
not decided here: that answer lives in the acceptance gate, which reads the
documentation checker, so this helper never invents a documentation field.
"""

import argparse
import hashlib
import logging
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

#: Exactly the fields a closure may change.  Everything else is protected.
LIFECYCLE_FIELDS = (
    "status",
    "closure",
    "research_verdict",
    "residual_items",
    "amendments",
)
TERMINAL_STATUSES = frozenset({
    "done",
    "accepted",
    "superseded",
    "archived",
    "cancelled",
})
RESEARCH_TYPES = frozenset({"research", "audit"})
RESEARCH_VERDICTS = ("go", "go-with-changes", "no-go")
NO_CHANGE = "no-change"
OWNER_DECISION = "owner-decision"
BATCH_TYPE = "batch"
#: The only actors that may record a batch parent's integrated acceptance.
ACCEPTOR_ROLES = frozenset({"validator", "maintainer"})
#: The evidence prefix that authorises narrowing a batch's mandatory scope.
AMENDMENT_EVIDENCE = "AMENDMENT:"
#: The one durable home of a validation report; a tmp lane report never stands in.
VALIDATION_REPORT_PREFIX = ".ai/tasks/validation/"
#: The rendered document whose generated region a closure that moves a task
#: changes, and the module that pins that region. Both are read as blobs of the
#: verified commit, never the working tree.
ROADMAP_DOCUMENT = "docs/ROADMAP.md"
RENDER_PIN_SOURCE = "tests/test_roadmap_render.py"
#: The marker pair the renderer emits and the constant the regression control
#: pins. ``tests/test_check_task_move.py`` asserts these equal
#: ``planning_render``'s markers and the render module's pin on the live document,
#: so a renamed marker or constant cannot silently disable this guard.
ROADMAP_TREE_BEGIN = "<!-- BEGIN:roadmap-tree -->"
ROADMAP_TREE_END = "<!-- END:roadmap-tree -->"
RENDER_PIN_NAME = "LIVE_REGION_SHA256"
_MISSING = "<missing>"
_DIGEST = re.compile(r"[0-9a-f]{64}")
_COMMIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_CRITERION_EVIDENCE = re.compile(r"^\s*AC(\d+)\s*:")
_RENDER_PIN = re.compile(
    rf"^{re.escape(RENDER_PIN_NAME)}\s*=\s*\(?\s*[\"']([0-9a-f]{{64}})[\"']",
    re.MULTILINE,
)


def git(*args: str) -> bytes:
    """Run one read-only Git command and return its stdout."""
    return subprocess.run(
        ["git", *args], check=True, capture_output=True
    ).stdout


def refuse(code: str, detail: str) -> ValueError:
    """Return one coded refusal."""
    return ValueError(f"{code}: {detail}")


def task_paths(value: str, destination: str | None = None) -> tuple[Path, Path]:
    """Return the todo path and its terminal ``done/`` destination.

    The destination is derived from the todo path unless ``destination`` is
    supplied.  Either way it must name the terminal queue: a move to any other
    directory is refused rather than silently normalised.
    """
    original = Path(value)
    if (
        original.anchor
        or ".." in original.parts
        or original.parent.name != "todo"
        or original.suffix not in (".yaml", ".md")
        or original.stem.endswith("_DONE")
    ):
        raise ValueError("Use a repository-relative todo task path ending in .yaml or .md.")
    if not original.resolve().is_relative_to(Path.cwd()):
        raise ValueError("The task path must stay inside the repository.")
    if destination is None:
        done = original.parent.with_name("done") / f"{original.stem}_DONE{original.suffix}"
    else:
        done = Path(destination)
        if done.parent.name != "done":
            raise refuse(
                "WRONG-DIRECTORY",
                f"the destination directory is not the terminal queue: {done.parent}",
            )
        if done.suffix != original.suffix:
            raise refuse(
                "WRONG-DIRECTORY",
                f"the destination suffix {done.suffix!r} differs from {original.suffix!r}",
            )
    if not done.resolve().is_relative_to(Path.cwd()):
        raise ValueError("The done path must stay inside the repository.")
    return original, done


def digest(path: Path) -> str:
    """Return the SHA-256 digest of the whole file."""
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Expected a regular task file: {path}")
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _read_text(path: Path) -> str:
    """Return the file's text after refusing a missing or linked file."""
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Expected a regular task file: {path}")
    return path.read_text(encoding="utf-8")


def _field_spans(text: str) -> list[tuple[str, int, int]]:
    """Return ``(key, start, end)`` character spans of the top-level fields.

    The span starts at the field's own line and ends after its value's last
    line, so deleting it removes the field and nothing else.  YAML is composed,
    never constructed or reserialised.
    """
    try:
        node = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as exc:
        raise refuse("PROTECTED-PARSE", f"the record is not readable as YAML: {exc}") from exc
    if not isinstance(node, yaml.MappingNode):
        raise refuse("PROTECTED-PARSE", "the record must hold a YAML mapping at the top level")
    spans: list[tuple[str, int, int]] = []
    for key_node, value_node in node.value:
        if not isinstance(key_node, yaml.ScalarNode):
            raise refuse("PROTECTED-PARSE", "every top-level key must be a scalar")
        start = text.rfind("\n", 0, key_node.start_mark.index) + 1
        end = value_node.end_mark.index
        if text.startswith("\r\n", end):
            end += 2
        elif text.startswith("\n", end):
            end += 1
        spans.append((str(key_node.value), start, end))
    return spans


def protected_text(text: str) -> str:
    """Return ``text`` with the lifecycle fields' own spans removed."""
    spans = sorted(
        (
            (name, start, end)
            for name, start, end in _field_spans(text)
            if name in LIFECYCLE_FIELDS
        ),
        key=lambda span: span[1],
        reverse=True,
    )
    result = text
    for _name, start, end in spans:
        result = result[:start] + result[end:]
    return result.rstrip("\r\n") + "\n"


def protected_digest(path: Path) -> str:
    """Return the digest of every top-level field except the lifecycle fields."""
    return hashlib.sha256(protected_text(_read_text(path)).encode("utf-8")).hexdigest()


def snapshot(original: Path, done: Path) -> tuple[str, str]:
    """Return the record and protected digests, refusing a destination collision."""
    if done.exists() or done.is_symlink():
        raise refuse("DESTINATION-COLLISION", f"the done path already exists: {done}")
    return digest(original), protected_digest(original)


def _fields(text: str) -> dict[str, object]:
    """Return one task document as a mapping, refusing a non-mapping record."""
    try:
        document = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise refuse("PROTECTED-PARSE", f"the record is not readable as YAML: {exc}") from exc
    if not isinstance(document, Mapping):
        raise refuse("PROTECTED-PARSE", "the record must hold a YAML mapping")
    return {str(key): value for key, value in document.items()}


def _shown(value: object) -> str:
    """Return a bounded representation of one field value for a refusal."""
    text = repr(value)
    return text if len(text) <= 160 else f"{text[:157]}..."


def _protected_difference(original_text: str, done_text: str) -> str | None:
    """Return the first protected field that differs, or ``None``."""
    before = _fields(original_text)
    after = _fields(done_text)
    for key in sorted(set(before) | set(after)):
        if key in LIFECYCLE_FIELDS:
            continue
        old = before.get(key, _MISSING)
        new = after.get(key, _MISSING)
        if old != new:
            return (
                f"PROTECTED-FIELD: field {key!r} changed from {_shown(old)} "
                f"to {_shown(new)}"
            )
    return None


def _original_text(original: Path, commit: str) -> str | None:
    """Return the todo file as the move commit's parent recorded it."""
    try:
        raw = git("show", f"{commit}^:{original.as_posix()}")
    except subprocess.CalledProcessError:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _as_sequence(value: object) -> list[object]:
    """Return a scalar or a list as a list."""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _task_documents(root: Path) -> dict[str, tuple[Path, Mapping[str, object]]]:
    """Return every task record under the queues, indexed by id and prefix."""
    base = root / ".ai" / "tasks"
    if not base.is_dir():
        return {}
    index: dict[str, tuple[Path, Mapping[str, object]]] = {}
    for directory in sorted(
        path
        for path in base.iterdir()
        if path.is_dir() and path.name not in {"templates", "validation"}
    ):
        for path in sorted(
            candidate
            for candidate in directory.iterdir()
            if candidate.is_file() and candidate.suffix in {".yaml", ".yml"}
        ):
            try:
                document = _fields(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            identifier = document.get("id")
            if isinstance(identifier, (str, int)) and not isinstance(identifier, bool):
                index[str(identifier).strip()] = (path, document)
            match = re.match(r"^(\d+)", path.name)
            if match:
                index.setdefault(match.group(1), (path, document))
    return index


def _valid_amendment(value: object) -> bool:
    """Return whether one amendment carries actor, date, rationale and field."""
    if not isinstance(value, Mapping):
        return False
    if any(not str(value.get(name) or "").strip() for name in ("actor", "rationale", "field")):
        return False
    try:
        date.fromisoformat(str(value.get("date")))
    except (TypeError, ValueError):
        return False
    return True


def _valid_amendments(value: object) -> list[Mapping[str, object]]:
    """Return the amendments that carry their attribution."""
    return [entry for entry in _as_sequence(value) if _valid_amendment(entry)]


def _unamended_dependents(
    record: Mapping[str, object],
    index: Mapping[str, tuple[Path, Mapping[str, object]]],
    amendments: Sequence[Mapping[str, object]],
) -> list[str]:
    """Return findings for open dependents missing an attributed amendment."""
    identifier = str(record.get("id") or "").strip()
    fields = {
        str(amendment.get("field") or "").strip()
        for amendment in amendments
        if str(amendment.get("field") or "").strip()
    }
    problems: list[str] = []
    for dependent_id, (_path, dependent) in sorted(index.items()):
        if dependent_id == identifier:
            continue
        status = str(dependent.get("status") or "").strip().lower()
        if status in TERMINAL_STATUSES:
            continue
        references = {
            str(reference).strip()
            for reference in _as_sequence(dependent.get("depends_on"))
        }
        if identifier not in references:
            continue
        amended = {
            str(amendment.get("field") or "").strip()
            for amendment in _valid_amendments(dependent.get("amendments"))
        }
        for field in sorted(fields - amended):
            problems.append(
                "GO-WITH-CHANGES-UNAMENDED: dependent "
                f"{dependent_id!r} depends on {identifier!r} but has no attributed "
                f"amendment for field {field!r}"
            )
    return problems


def _batch_members(
    record: Mapping[str, object],
    index: Mapping[str, tuple[Path, Mapping[str, object]]],
) -> list[tuple[str, Path, Mapping[str, object]]]:
    """Return one batch's members, derived from ``batch_parent`` alone.

    The parent stores no member list, so this one join is the only answer: a
    record is a member when its own ``batch_parent`` names this parent.  The
    index may hold the same document under its declared id and its numeric file
    prefix; the first path wins so a document is never counted twice.
    """
    identifier = str(record.get("id") or "").strip()
    if not identifier:
        return []
    members: dict[str, tuple[Path, Mapping[str, object]]] = {}
    for path, document in index.values():
        if str(document.get("batch_parent") or "").strip() != identifier:
            continue
        member_id = str(document.get("id") or "").strip() or path.stem
        members.setdefault(member_id, (path, document))
    return [
        (member_id, path, document)
        for member_id, (path, document) in sorted(members.items())
    ]


def _open_member_findings(
    members: Sequence[tuple[str, Path, Mapping[str, object]]],
    during_move: bool,
) -> list[str]:
    """Return one refusal per member that is not terminal or sits in ``todo/``."""
    code = "BATCH-MEMBER-OPEN" if during_move else "BATCH-MEMBER-REOPENED"
    problems: list[str] = []
    for member_id, path, document in members:
        status = str(document.get("status") or "").strip().lower()
        if path.parent.name != "todo" and status in TERMINAL_STATUSES:
            continue
        problems.append(
            f"{code}: member {member_id!r} sits in {path.parent.name!r} with status "
            f"{status or '<missing>'!r}; the parent cannot claim integrated "
            "acceptance while a member is open"
        )
    return problems


def _criterion_findings(
    record: Mapping[str, object],
    closure: Mapping[str, object],
) -> list[str]:
    """Return one refusal per acceptance criterion not mapped exactly once.

    Acceptance criteria are prose without ids, so position is the stable join:
    ``AC1`` is the first criterion, ``AC2`` the second, and each ``evidence``
    entry that proves one begins ``AC<n>:``.  A missing, duplicated or
    out-of-range index is refused with the index and the criterion it names.
    """
    criteria = [str(item) for item in _as_sequence(record.get("acceptance_criteria"))]
    if not criteria:
        return []
    counts: dict[int, int] = {}
    problems: list[str] = []
    for entry in _as_sequence(closure.get("evidence")):
        match = _CRITERION_EVIDENCE.match(str(entry))
        if match is None:
            continue
        position = int(match.group(1))
        if not 1 <= position <= len(criteria):
            problems.append(
                f"BATCH-CRITERION-UNMAPPED: evidence names AC{position}, which is "
                f"outside the parent's {len(criteria)} acceptance criteria"
            )
            continue
        counts[position] = counts.get(position, 0) + 1
    for position, criterion in enumerate(criteria, start=1):
        text = " ".join(criterion.split())
        seen = counts.get(position, 0)
        if seen == 0:
            problems.append(
                f"BATCH-CRITERION-UNMAPPED: acceptance criterion AC{position} "
                f"({text!r}) has no evidence entry prefixed 'AC{position}:'"
            )
        elif seen > 1:
            problems.append(
                f"BATCH-CRITERION-UNMAPPED: acceptance criterion AC{position} "
                f"({text!r}) is mapped {seen} times; each index proves once"
            )
    return problems


def _acceptance_actor_findings(
    record: Mapping[str, object],
    closure: Mapping[str, object],
) -> list[str]:
    """Return the refusals for an acceptor that is not independent of the batch."""
    actor = str(closure.get("closed_by") or "").strip()
    executor = str(record.get("executor") or "").strip()
    problems: list[str] = []
    if actor not in ACCEPTOR_ROLES:
        problems.append(
            f"BATCH-SELF-ACCEPTANCE: closed_by {actor or '<missing>'!r} is not an "
            "acceptance role; an independent Validator or the maintainer must "
            "record the acceptance"
        )
    if not executor:
        problems.append(
            "BATCH-SELF-ACCEPTANCE: the batch records no executor, so independence "
            f"from closed_by {actor or '<missing>'!r} cannot be proven"
        )
    elif actor and actor == executor:
        problems.append(
            f"BATCH-SELF-ACCEPTANCE: closed_by {actor!r} equals the batch executor "
            f"{executor!r}; the acceptance must come from an independent lane"
        )
    return problems


def _validation_report(entry: object) -> str | None:
    """Return the durable validation path one evidence entry names, if any."""
    text = str(entry)
    start = text.find(VALIDATION_REPORT_PREFIX)
    if start < 0:
        return None
    token = text[start:].split()[0]
    return token.rstrip(".,;:)]}>`'\"")


def _validation_artefact_findings(
    closure: Mapping[str, object],
    root: Path | None,
) -> list[str]:
    """Refuse a closure that names no existing report under ``.ai/tasks/validation/``."""
    base = root if root is not None else Path.cwd()
    for entry in _as_sequence(closure.get("evidence")):
        report = _validation_report(entry)
        if report is not None and (base / report).is_file():
            return []
    return [
        "BATCH-VALIDATION-ARTEFACT-MISSING: no closure evidence names an existing "
        f"report under {VALIDATION_REPORT_PREFIX!r}; a tmp lane report never stands "
        "in for the durable validation artefact"
    ]


def _member_disposition_findings(
    member_id: str,
    document: Mapping[str, object],
) -> list[str]:
    """Return the refusals for a research or audit member that is not disposed."""
    kind = str(document.get("type") or "").strip().lower()
    if kind not in RESEARCH_TYPES:
        return []
    problems: list[str] = []
    verdict = document.get("research_verdict")
    if verdict not in RESEARCH_VERDICTS:
        problems.append(
            f"BATCH-MEMBER-UNDISPOSED: {kind} member {member_id!r} records "
            f"research_verdict {verdict!r}; a closed research member carries go, "
            "go-with-changes or no-go"
        )
    disposed: set[str] = set()
    for item in _as_sequence(document.get("residual_items")):
        if not isinstance(item, Mapping):
            problems.append(
                f"BATCH-MEMBER-UNDISPOSED: {kind} member {member_id!r} has a "
                "residual item that is not a mapping"
            )
            continue
        item_id = str(item.get("id") or "").strip()
        if not str(item.get("disposition") or "").strip():
            problems.append(
                f"BATCH-MEMBER-UNDISPOSED: {kind} member {member_id!r} leaves "
                f"residual item {item_id or '<missing>'} without a disposition"
            )
        if item_id:
            disposed.add(item_id)
    for finding in _as_sequence(document.get("source_findings")):
        name = str(finding).strip()
        if name and name not in disposed:
            problems.append(
                f"BATCH-MEMBER-UNDISPOSED: {kind} member {member_id!r} leaves "
                f"source finding {name!r} without a residual item"
            )
    return problems


def _verifier_findings(
    members: Sequence[tuple[str, Path, Mapping[str, object]]],
) -> list[str]:
    """Refuse a member whose ``verifies`` names a member it is not independent of.

    ``verifies`` stays a semantic edge: this refusal reads it, it never rewrites
    it, and a parent verifying its own children records no acceptance here.
    """
    executors = {
        member_id: str(document.get("executor") or "").strip()
        for member_id, _path, document in members
    }
    problems: list[str] = []
    for member_id, _path, document in members:
        for reference in _as_sequence(document.get("verifies")):
            target = str(reference).strip()
            if target in ("", member_id) or target not in executors:
                continue
            verifier = executors[member_id]
            verified = executors[target]
            if verifier and verified and verifier != verified:
                continue
            problems.append(
                f"BATCH-VERIFIER-NOT-INDEPENDENT: member {member_id!r} verifies "
                f"member {target!r}, but their executors "
                f"{verifier or '<missing>'!r} and {verified or '<missing>'!r} are "
                "not independent"
            )
    return problems


def _amendment_evidence(closure: Mapping[str, object]) -> bool:
    """Return whether the closure quotes an owner-authorised scope amendment."""
    for entry in _as_sequence(closure.get("evidence")):
        text = str(entry).strip()
        if not text.startswith(AMENDMENT_EVIDENCE):
            continue
        if text[len(AMENDMENT_EVIDENCE) :].strip():
            return True
    return False


def _cancelled_member_findings(
    members: Sequence[tuple[str, Path, Mapping[str, object]]],
    closure: Mapping[str, object],
) -> list[str]:
    """Refuse a cancelled member unless the closure carries its authorisation."""
    if _amendment_evidence(closure):
        return []
    return [
        f"BATCH-CANCELLED-UNAMENDED: member {member_id!r} is cancelled, and the "
        "parent closure carries no 'AMENDMENT: <path-or-id>' evidence citing the "
        "owner authorisation that narrowed scope"
        for member_id, _path, document in members
        if str(document.get("status") or "").strip().lower() == "cancelled"
    ]


def _batch_closure_findings(
    record: Mapping[str, object],
    index: Mapping[str, tuple[Path, Mapping[str, object]]],
    root: Path | None,
    *,
    during_move: bool,
) -> list[str]:
    """Return every integrated-acceptance refusal for a ``type: batch`` parent.

    The rules are read only when the parent records ``closure.state: done``: a
    cancelled or superseded parent made a different claim, and the refusals
    below exist to stop a premature ``done``.  Every rule names the member,
    criterion or actor that must change; none rewrites a record to pass.
    """
    closure = record.get("closure")
    if not isinstance(closure, Mapping):
        return []
    if str(closure.get("state") or "").strip() != "done":
        return []
    members = _batch_members(record, index)
    problems = _open_member_findings(members, during_move)
    problems.extend(_criterion_findings(record, closure))
    problems.extend(_acceptance_actor_findings(record, closure))
    problems.extend(_validation_artefact_findings(closure, root))
    for member_id, _path, document in members:
        problems.extend(_member_disposition_findings(member_id, document))
    problems.extend(_verifier_findings(members))
    problems.extend(_cancelled_member_findings(members, closure))
    return problems


def region_digest(document: str) -> str | None:
    """Return the SHA-256 of the ``roadmap-tree`` region, or ``None`` when absent.

    The digest is taken over the region's own lines joined by ``\\n``, markers
    included, exactly as ``tests/test_roadmap_render.py`` pins it. The document's
    line endings are normalised before the split, so a CRLF checkout and an LF
    checkout agree on the digest. A repeated marker or an ``end`` before its
    ``begin`` is not a region, so the caller is inert rather than guessing.
    """
    lines = document.replace("\r\n", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    starts = [
        index for index, line in enumerate(lines) if line.strip() == ROADMAP_TREE_BEGIN
    ]
    ends = [
        index for index, line in enumerate(lines) if line.strip() == ROADMAP_TREE_END
    ]
    if len(starts) != 1 or len(ends) != 1 or ends[0] < starts[0]:
        return None
    body = "\n".join(lines[starts[0] : ends[0] + 1])
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def live_region_pin(pin_source: str) -> str | None:
    """Return the ``LIVE_REGION_SHA256`` one render module pins, or ``None``."""
    match = _RENDER_PIN.search(pin_source)
    return match.group(1) if match is not None else None


def _committed_blob(commit: str, path: str) -> str | None:
    """Return one file's text at ``commit``, or ``None`` when it is absent."""
    try:
        raw = git("show", f"{commit}:{path}")
    except subprocess.CalledProcessError:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def render_pin_findings(commit: str) -> list[str]:
    """Refuse a closure whose generated region and its pin disagree at ``commit``.

    The ``docs/ROADMAP.md`` region renders task state labels and counts, so a move
    between queues changes it. The pin in ``tests/test_roadmap_render.py`` is the
    regression control over those bytes, and the rule is that the render and the
    re-pin land in the same commit (see the ``Closure`` clause of
    ``docs/00-overview/development-process.md``). Both facts are read as blobs of
    the verified commit, so the answer is decided at the revision the closure
    claims rather than in a working tree that may already be re-rendered.

    The guard is inert when either file, the constant or the region is absent, so
    a disposable fixture repository and a closure whose region already matches the
    pin are unaffected. A difference is the only refusal, and it names both
    digests and the next action.
    """
    document = _committed_blob(commit, ROADMAP_DOCUMENT)
    pin_source = _committed_blob(commit, RENDER_PIN_SOURCE)
    if document is None or pin_source is None:
        return []
    pin = live_region_pin(pin_source)
    region = region_digest(document)
    if pin is None or region is None or pin == region:
        return []
    return [
        f"RENDER-PIN-STALE: the {ROADMAP_TREE_BEGIN!r} region in "
        f"{ROADMAP_DOCUMENT} digests {region} at {commit}, but {RENDER_PIN_NAME} "
        f"in {RENDER_PIN_SOURCE} pins {pin}; a closure that moves a task "
        "regenerates the region and re-pins it in the same commit - next: run "
        "roadmap.py render, set the pin to the new region digest, and re-run the "
        "render module before committing"
    ]


def closure_findings(
    record: Mapping[str, object],
    index: Mapping[str, tuple[Path, Mapping[str, object]]] | None = None,
    root: Path | None = None,
    *,
    during_move: bool = False,
) -> list[str]:
    """Return every closure-completeness finding for one terminal record.

    A ``type: batch`` record is refused through its integrated-acceptance
    rules; a record of any other type keeps exactly the base and research/audit
    findings it had before, so a batch-free corpus is unaffected.  ``root`` is
    the checkout whose ``.ai/tasks/validation/`` artefacts are read; it defaults
    to the current directory.  ``during_move`` selects the closure-time code for
    an open member (``BATCH-MEMBER-OPEN``) over the settled-corpus one
    (``BATCH-MEMBER-REOPENED``).
    """
    problems: list[str] = []
    closure = record.get("closure")
    if not isinstance(closure, Mapping):
        return ["INCOMPLETE-CLOSURE: the closure block is missing"]
    state = str(closure.get("state") or "").strip()
    if state not in TERMINAL_STATUSES:
        problems.append(
            f"INCOMPLETE-CLOSURE: closure.state {state or '<missing>'!r} is not terminal"
        )
    for name in ("closed_by", "revision"):
        if not str(closure.get(name) or "").strip():
            problems.append(f"INCOMPLETE-CLOSURE: closure.{name} is missing")
    try:
        date.fromisoformat(str(closure.get("closed_at")))
    except (TypeError, ValueError):
        problems.append(
            f"INCOMPLETE-CLOSURE: closure.closed_at {closure.get('closed_at')!r} "
            "is not an ISO date"
        )
    kind = str(record.get("type") or "").strip().lower()
    if kind == BATCH_TYPE:
        problems.extend(
            _batch_closure_findings(
                record,
                index or {},
                root,
                during_move=during_move,
            )
        )
        return problems
    if kind not in RESEARCH_TYPES:
        return problems
    verdict = record.get("research_verdict")
    if verdict not in RESEARCH_VERDICTS:
        problems.append(
            f"MISSING-VERDICT: {kind} task has research_verdict {verdict!r}"
        )
        return problems
    entries = _as_sequence(record.get("residual_items"))
    disposed: set[str] = set()
    for entry in entries:
        if not isinstance(entry, Mapping):
            problems.append("INCOMPLETE-CLOSURE: a residual item is not a mapping")
            continue
        identifier = str(entry.get("id") or "").strip()
        disposition = str(entry.get("disposition") or "").strip()
        if not identifier:
            problems.append("INCOMPLETE-CLOSURE: a residual item has no id")
        if not disposition:
            problems.append(
                f"UNDISPOSED-FINDING: residual item {identifier or '<missing>'} "
                "has no disposition"
            )
        if disposition == OWNER_DECISION and not str(entry.get("owner") or "").strip():
            problems.append(
                f"OWNER-DECISION-WITHOUT-OWNER: residual item {identifier or '<missing>'} "
                "requires an owner"
            )
        if identifier:
            disposed.add(identifier)
    for finding in _as_sequence(record.get("source_findings")):
        name = str(finding).strip()
        if name and name not in disposed:
            problems.append(
                f"UNDISPOSED-FINDING: source finding {name!r} has no residual item"
            )
    if verdict == "no-go":
        if state != "cancelled":
            problems.append(
                "NO-GO-NOT-CANCELLED: a no-go verdict requires closure.state "
                "'cancelled'"
            )
        evidence = " ".join(
            str(item) for item in _as_sequence(closure.get("evidence"))
        ).strip()
        if not evidence:
            problems.append(
                "CANCELLED-WITHOUT-REASON: a cancelled closure requires evidence "
                "naming its reason"
            )
        if "no-go" not in evidence:
            problems.append(
                "CANCELLED-WITHOUT-SOURCE-VERDICT: a cancelled research closure "
                "must record its source verdict 'no-go'"
            )
        return problems
    if state == "cancelled":
        problems.append(
            f"VERDICT-NOT-CANCELLED: research_verdict {verdict!r} cannot close as "
            "cancelled"
        )
    if verdict == "go-with-changes":
        amendments = _valid_amendments(record.get("amendments"))
        if not amendments:
            problems.append(
                "GO-WITH-CHANGES-UNAMENDED: a go-with-changes verdict requires an "
                "attributed amendment"
            )
        if index is not None:
            problems.extend(_unamended_dependents(record, index, amendments))
    return problems


def _check_prerequisites(
    record: Mapping[str, object],
    index: Mapping[str, tuple[Path, Mapping[str, object]]],
) -> None:
    """Refuse a move whose open prerequisite is not terminal.

    "Open" follows the repository's queue rule: a task is open when it sits in
    ``todo/`` and its declared status is not terminal.  A record in ``done/`` is
    finished by location even when a legacy move left its status non-terminal;
    ``roadmap.py check`` reports that contradiction, and ``395`` classifies it.
    A cancelled prerequisite satisfies nothing, whatever its queue.
    """
    for reference in _as_sequence(record.get("depends_on")):
        identifier = str(reference).strip()
        if not identifier:
            continue
        entry = index.get(identifier)
        if entry is None:
            raise refuse(
                "OPEN-PREREQUISITE",
                f"depends_on names {identifier!r}, which no task record resolves",
            )
        path, prerequisite = entry
        status = str(prerequisite.get("status") or "").strip().lower()
        if status == "cancelled":
            raise refuse(
                "OPEN-PREREQUISITE",
                f"depends_on names {identifier!r}, which is cancelled and never "
                "satisfies a dependent",
            )
        queue = path.parent.name
        if queue == "todo" and status not in TERMINAL_STATUSES:
            raise refuse(
                "OPEN-PREREQUISITE",
                f"depends_on names {identifier!r} in the open queue with "
                f"non-terminal status {status or '<missing>'!r}",
            )


def verify(
    original: Path,
    done: Path,
    expected_record: str,
    expected_protected: str,
    commit: str,
    milestone: str | None = None,
    root: Path | None = None,
) -> None:
    """Verify a state-bearing move, refusing every unproven terminal state."""
    if not _DIGEST.fullmatch(expected_record):
        raise ValueError("Expected the record SHA-256 digest from snapshot.")
    if not _DIGEST.fullmatch(expected_protected):
        raise ValueError("Expected the protected SHA-256 digest from snapshot.")
    if not _COMMIT.fullmatch(commit):
        raise ValueError("Expected a full Git commit hash.")
    git("rev-parse", "--verify", f"{commit}^{{commit}}")
    if done.parent.name != "done":
        raise refuse(
            "WRONG-DIRECTORY",
            f"the destination directory is not the terminal queue: {done.parent}",
        )
    if original.exists() or original.is_symlink():
        raise ValueError(f"The original task still exists: {original}")
    actual_protected = protected_digest(done)
    if actual_protected != expected_protected:
        original_text = _original_text(original, commit)
        if original_text is not None:
            difference = _protected_difference(original_text, _read_text(done))
            if difference is not None:
                raise ValueError(difference)
        raise refuse(
            "PROTECTED-CONTENT",
            f"the protected content of {done} changed (protected "
            f"{actual_protected}, expected {expected_protected})",
        )
    paths = git(
        "--literal-pathspecs", "ls-tree", "-z", "--name-only", commit, "--",
        original.as_posix(), done.as_posix(),
    )
    if paths != done.as_posix().encode() + b"\0":
        raise ValueError("The commit must contain the done path and omit the todo path.")
    committed = git("rev-parse", "--verify", f"{commit}:{done.as_posix()}")
    local = git("hash-object", f"--path={done.as_posix()}", "--", done.as_posix())
    if committed != local:
        raise ValueError("The committed task differs from the verified working file.")
    document = _fields(_read_text(done))
    status = str(document.get("status") or "").strip().lower()
    if status not in TERMINAL_STATUSES:
        raise refuse(
            "NON-TERMINAL-STATUS",
            f"the recorded status {status or '<missing>'!r} is not terminal",
        )
    if milestone is not None:
        claimed = str(document.get("roadmap_milestone") or "").strip()
        if claimed != milestone:
            raise refuse(
                "MILESTONE-MISMATCH",
                f"roadmap_milestone {claimed or '<missing>'!r} disagrees with the "
                f"reviewed {milestone!r}",
            )
    index = _task_documents(root if root is not None else Path.cwd())
    _check_prerequisites(document, index)
    problems = closure_findings(document, index, root, during_move=True)
    problems.extend(render_pin_findings(commit))
    if problems:
        raise ValueError("; ".join(problems))
    logger.info("Verified task move in %s", commit)


def main() -> int:
    """Run the snapshot or verify command."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    snapshot_args = commands.add_parser("snapshot")
    snapshot_args.add_argument("task")
    snapshot_args.add_argument("--destination")
    verify_args = commands.add_parser("verify")
    for argument in ("task", "record", "protected", "commit"):
        verify_args.add_argument(argument)
    verify_args.add_argument("--milestone")
    verify_args.add_argument("--destination")
    args = parser.parse_args()
    try:
        original, done = task_paths(args.task, args.destination)
        if args.command == "snapshot":
            record, protected = snapshot(original, done)
            sys.stdout.write(f"record {record}\nprotected {protected}\n")
        else:
            verify(
                original,
                done,
                args.record,
                args.protected,
                args.commit,
                milestone=args.milestone,
            )
    except subprocess.CalledProcessError as error:
        logger.error("%s", error.stderr.decode(errors="replace").strip() or error)
        return 1
    except (OSError, ValueError) as error:
        logger.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
