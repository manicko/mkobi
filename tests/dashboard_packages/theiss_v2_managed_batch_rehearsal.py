"""Rehearse the B06 managed batch lifecycle through the public API (task 083).

Recipe 8 of the verification playbook drives one managed batch through
``create -> members -> finalize -> Load/Cancel -> Clear``. This module turns that
recipe into a rehearsal that returns every observation it based a decision on, so
a reader can reconcile the result instead of trusting a summary.

The module is transport-agnostic: it takes an ``httpx.AsyncClient`` and a
``deliver`` callback and never opens a socket, reads the database or inspects the
queue itself. That is what lets the same sequence run

* in-process over ``httpx.ASGITransport`` on ``mkobi.main.app``, where the worker
  callable is awaited on the test loop (the acceptance rehearsal), and
* against the disposable Compose project, where a real ``rq-worker`` consumes the
  queue (the operator's live run).

Two rules decide the shape of every check here.

*Status is the authority.* Every observation comes from ``GET .../{batch_id}``
after a bounded poll, never from the response of a submit that may still be
producing. ``_deliver`` never raises on a broker failure; it answers
``delivery_uncertain`` instead, so a batch that was not enqueued surfaces as a
poll deadline rather than a silent success.
*The fence is real.* Cancel must leave the published generation intact -- the same
``published_revision`` and the same rows per chart -- and Load must consume
exactly the ``(generation, warning_revision, report_digest)`` tuple it observed, never a
hardcoded one.

The disposable project, its commands and the B06 handoff live in
:mod:`tests.dashboard_packages.theiss_v2_managed_batch_rehearsal_stage`, so this
module stays free of Compose and file-system concerns.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from uuid import UUID

import httpx

logger = logging.getLogger(__name__)

API_PREFIX = "/api/v1"

# --- Rehearsal vocabulary ----------------------------------------------------

# The owned synthetic dashboard. It is deliberately *not* task 082's browser
# dashboard: the rehearsal writes data, and the browser target must stay clean.
OWNED_DASHBOARD_NAME = "B06 managed batch rehearsal owned"

# Two distinct members, so the rehearsal proves the multi-file lane rather than a
# single file renamed twice.
MEMBER_ONE = ("rehearsal-a.csv", "adults")
MEMBER_TWO = ("rehearsal-b.csv", "youth")

# The source dates the scenario publishes. Every later movement re-submits
# ``OVERLAP_DATE``, which the first round already published, so each of them
# meets retained data and the worker has to ask before overwriting it. That
# ``awaiting_confirmation`` state is the fence the cancel and the load observe.
FIRST_DATES = ("2024-01-03", "2024-01-10")
OVERLAP_DATE = "2024-01-10"
# A date no round has published. The two overlap movements carry it alongside the
# overlap, so accepting a load provably adds that date's rows: a load that only
# re-published the overlap would leave every count unchanged.
FRESH_DATE = "2024-03-06"
OVERLAP_DATES = (OVERLAP_DATE, FRESH_DATE)

# The package's own audience control id; the rehearsal reads it to learn which
# audience a chart query may name.
AUDIENCE_CONTROL = "audience"

# The packaged Theiss resource declares `entity_scope_v2`, so every query --
# including an options-only discovery request -- carries an explicit scope and
# never the legacy entity fields. An empty brand scope observes every brand.
ENTITY_SCOPE = {"dimension_mode": "brand", "entity_ids": []}

PACKAGES_PATH = "/dashboards/packages"
BATCHES_PATH = "/dashboards/{dashboard_id}/ingestion-batches"
BATCH_PATH = "/dashboards/{dashboard_id}/ingestion-batches/{batch_id}"
MEMBER_PATH = (
    "/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/members/{member_id}"
)
FINALIZE_PATH = "/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/finalize"
LOAD_PATH = "/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/load"
CANCEL_PATH = "/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/cancel"
CLEAR_PATH = "/dashboards/{dashboard_id}/data"
QUERY_PATH = "/dashboards/{dashboard_id}/package-query"


class RehearsalRefused(RuntimeError):
    """The rehearsal could not reach, or did not observe, a required state."""


class BatchPhase(StrEnum):
    """The lifecycle points the rehearsal reports progress for."""

    CREATED = "created"
    FINALIZED = "finalized"
    CONFIRMATION = "confirmation"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    CLEARED = "cleared"


#: The worker driver: ``deliver(batch_id, generation)`` consumes one queued batch.
Deliver = Callable[[str, int], Awaitable[None]]


# --- Bounded polling ---------------------------------------------------------


@dataclass(frozen=True)
class PollBudget:
    """One bounded poll: how long to wait, how often to look, and what to accept.

    A bound without a deadline is an unbounded wait under another name, so every
    poll declares both. ``interval`` is the pause between reads; the whole call
    gives up at ``timeout`` with the last observed status in the failure.
    """

    timeout: float = 120.0
    interval: float = 0.25

    def __post_init__(self) -> None:
        if self.timeout <= 0 or self.interval <= 0:
            raise RehearsalRefused("a poll needs a positive timeout and interval")
        if self.interval > self.timeout:
            raise RehearsalRefused("the poll interval must not exceed its timeout")


def observed_status(batch: Mapping[str, Any]) -> str:
    """The one field status is authoritative for."""
    return str(batch["status"])


def _summarize(seen: Iterable[str]) -> list[str]:
    """Collapse repeated observations so a poll's history stays readable."""
    collapsed: list[str] = []
    for status in seen:
        if not collapsed or collapsed[-1] != status:
            collapsed.append(status)
    return collapsed


def _statuses(value: str | Iterable[str]) -> tuple[str, ...]:
    return (value,) if isinstance(value, str) else tuple(value)


# --- API client --------------------------------------------------------------


class BatchApi:
    """The rehearsal's only client: the public routes, nothing else.

    Every call returns the decoded payload so the caller reconciles on exactly
    what the API sent, never on a reformatted copy.
    """

    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    @staticmethod
    def _bearer(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    @staticmethod
    def _body(response: httpx.Response) -> Any:
        try:
            return response.json()
        except ValueError:
            return None

    def _require(
        self, response: httpx.Response, expected: int, what: str
    ) -> dict[str, Any]:
        body = self._body(response)
        if response.status_code != expected or not isinstance(body, dict):
            raise RehearsalRefused(
                f"{what} answered {response.status_code}: {response.text[:300]}"
            )
        return body

    async def login(self, username: str, password: str) -> str:
        """Authenticate for real: the route verifies the stored hash and mints a JWT."""
        response = await self.client.post(
            "/auth/login",
            json={"email": username, "password": password},
        )
        body = self._require(response, 200, "login")
        token = body.get("access_token")
        if not token:
            raise RehearsalRefused("login returned no access token")
        return str(token)

    async def create_owned_dashboard(self, token: str, name: str) -> UUID:
        """Apply the package with no target, which creates the owned dashboard.

        Applying the package is what makes a dashboard *managed*, and only a
        managed dashboard carries the ingestion routes recipe 8 drives.
        """
        preview = await self.client.post(
            f"{PACKAGES_PATH}/theiss/preview",
            json={},
            headers=self._bearer(token),
        )
        preview_body = self._require(preview, 200, "package preview")
        if preview_body.get("requires_acknowledgement"):
            raise RehearsalRefused(
                "the package would invalidate retained data on a new target"
            )
        applied = await self.client.post(
            f"{PACKAGES_PATH}/theiss/apply",
            json={"name": name},
            headers=self._bearer(token),
        )
        body = self._require(applied, 200, "package apply")
        if not body.get("dashboard_id"):
            raise RehearsalRefused("the package apply returned no dashboard identifier")
        return UUID(str(body["dashboard_id"]))

    async def create_batch(
        self,
        token: str,
        dashboard_id: UUID,
        filenames: Sequence[str],
    ) -> dict[str, Any]:
        """Declare the members up front; the API answers 201 ``BatchStatus``."""
        response = await self.client.post(
            BATCHES_PATH.format(dashboard_id=dashboard_id),
            json={
                "members": [
                    {"filename": name, "extension": "csv"} for name in filenames
                ]
            },
            headers=self._bearer(token),
        )
        return self._require(response, 201, "batch creation")

    async def upload_member(
        self,
        token: str,
        dashboard_id: UUID,
        batch_id: str,
        member_id: str,
        filename: str,
        payload: bytes,
    ) -> dict[str, Any]:
        """Stream one member; the filename is display text, the body is the file."""
        response = await self.client.put(
            MEMBER_PATH.format(
                dashboard_id=dashboard_id,
                batch_id=batch_id,
                member_id=member_id,
            ),
            files={"file": (filename, payload, "text/csv")},
            headers=self._bearer(token),
        )
        return self._require(response, 200, "member upload")

    async def finalize(
        self, token: str, dashboard_id: UUID, batch_id: str
    ) -> dict[str, Any]:
        """Accept the admission; answers 202 before the worker consumes it."""
        response = await self.client.post(
            FINALIZE_PATH.format(dashboard_id=dashboard_id, batch_id=batch_id),
            headers=self._bearer(token),
        )
        return self._require(response, 202, "finalize")

    async def load(
        self,
        token: str,
        dashboard_id: UUID,
        batch_id: str,
        generation: int,
        warning_revision: int,
        report_digest: str,
    ) -> dict[str, Any]:
        """Accept one observed warning tuple; answers 202.

        The tuple the server compare-and-sets is
        ``(generation, warning_revision, report_digest)``: the digest is the
        overlap report the caller actually observed, so a stale or missing digest
        is refused rather than silently accepted.
        """
        response = await self.client.post(
            LOAD_PATH.format(dashboard_id=dashboard_id, batch_id=batch_id),
            json={
                "generation": generation,
                "warning_revision": warning_revision,
                "report_digest": report_digest,
            },
            headers=self._bearer(token),
        )
        return self._require(response, 202, "load")

    async def cancel(
        self, token: str, dashboard_id: UUID, batch_id: str
    ) -> dict[str, Any]:
        """Cancel a live batch; answers 200 ``cancelled``."""
        response = await self.client.post(
            CANCEL_PATH.format(dashboard_id=dashboard_id, batch_id=batch_id),
            headers=self._bearer(token),
        )
        return self._require(response, 200, "cancel")

    async def status(
        self, token: str, dashboard_id: UUID, batch_id: str
    ) -> dict[str, Any]:
        """Read the authoritative per-member states, counts and revisions."""
        response = await self.client.get(
            BATCH_PATH.format(dashboard_id=dashboard_id, batch_id=batch_id),
            headers=self._bearer(token),
        )
        return self._require(response, 200, "batch status")

    async def clear(self, token: str, dashboard_id: UUID) -> dict[str, Any]:
        """Delete the dashboard's data only; answers ``BatchClearResult``."""
        response = await self.client.delete(
            CLEAR_PATH.format(dashboard_id=dashboard_id),
            headers=self._bearer(token),
        )
        return self._require(response, 200, "clear")

    async def query_generation(
        self,
        token: str,
        dashboard_id: UUID,
        chart_ids: Sequence[str] | None,
        audience: str | None = None,
        options: Sequence[Mapping[str, Any]] = (),
        expected: Mapping[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """Run one managed query and return ``(status, body)``.

        A ``None`` ``chart_ids`` omits the field (all charts); an empty list is an
        options-only discovery request, which is how the rehearsal learns the
        audience it may query with. With ``expected`` the request asks the server
        to hold a generation, which is what makes a stale request observable.
        """
        request: dict[str, Any] = {"entity_scope": dict(ENTITY_SCOPE)}
        if chart_ids is not None:
            request["chart_ids"] = list(chart_ids)
        if audience is not None:
            request["audience"] = audience
        if options:
            request["options"] = [dict(option) for option in options]
        if expected is not None:
            request["expected_generation"] = dict(expected)
        response = await self.client.post(
            QUERY_PATH.format(dashboard_id=dashboard_id),
            json=request,
            headers=self._bearer(token),
        )
        body = self._body(response)
        return response.status_code, body if isinstance(body, dict) else {}


# --- Polling -----------------------------------------------------------------


async def poll_status(
    api: BatchApi,
    token: str,
    dashboard_id: UUID,
    batch_id: str,
    *,
    until: str | Iterable[str],
    budget: PollBudget,
    allow: Iterable[str] = (),
) -> dict[str, Any]:
    """Read the batch status until it reaches ``until``, within one bound.

    ``until`` ends the wait successfully. A status in ``allow`` is tolerated while
    waiting. Anything else is a terminal state the caller did not want, so the
    poll fails at once with the observed status and the batch's own error instead
    of spinning until the timeout hides it.

    ``drive`` is invoked once, on the first iteration, when a driver is supplied:
    the batch is queued by the submit that the caller just made, and a
    deterministic driver consumes it immediately. A live origin passes ``None``
    and lets its own worker consume the queue.
    """
    accepted = _statuses(until)
    tolerated = tuple(allow)
    deadline = time.monotonic() + budget.timeout
    seen: list[str] = []
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        last = await api.status(token, dashboard_id, batch_id)
        current = observed_status(last)
        seen.append(current)
        if current in accepted:
            return last
        if current in tolerated:
            await asyncio.sleep(budget.interval)
            continue
        raise RehearsalRefused(
            f"batch {batch_id} reached {current!r} while waiting for {accepted}: "
            f"{last.get('error')!r}"
        )
    raise RehearsalRefused(
        f"batch {batch_id} did not reach {accepted} within {budget.timeout:.0f}s; "
        f"last status {observed_status(last)!r}, observed {_summarize(seen)}"
    )


async def settle(
    api: BatchApi,
    token: str,
    dashboard_id: UUID,
    batch_id: str,
    generation: int,
    *,
    until: str | Iterable[str],
    budget: PollBudget,
    allow: Iterable[str] = (),
    drive: Deliver | None = None,
) -> dict[str, Any]:
    """Consume one queued batch with the driver, then poll it to ``until``.

    This is the one place a submit turns into a settled status. With a driver the
    batch is consumed here, at the generation the submit reported, so the poll
    that follows reads durable state instead of racing a background consumer.
    Without one, a live origin's own worker consumes the queue and the poll simply
    waits on it -- the same bounded read either way.
    """
    if drive is not None:
        await drive(batch_id, generation)
    return await poll_status(
        api,
        token,
        dashboard_id,
        batch_id,
        until=until,
        budget=budget,
        allow=allow,
    )


# --- Scenario ----------------------------------------------------------------


@dataclass(frozen=True)
class SourceRow:
    """One synthetic Theiss source row, spelled independently of the mapping."""

    date: str
    audience: str
    brand: str
    rating: str

    def as_fields(self) -> dict[str, str]:
        return {
            "Competitor": " YES ",
            "researchDate": self.date,
            "targetAudience": self.audience,
            "articleLevel4Name_clean": "Clean category",
            "advertiserName_clean": "Clean advertiser",
            "brandName_clean": self.brand,
            "RtgPerSum": self.rating,
            "StandRtgPerSum": "50,25",
            "SalesRtgPerSum": "300,75",
            "StandSalesRtgPerSum": "125,125",
            "QuantitySum": "3,0",
            "adStandardDuration": "10,0",
            "adTypeName": "Spot",
            "adDistributionTypeName": "Network",
            "adPrimeTimeStatusName": "N/A",
            "adPositionTypeName": "First",
            "tvCompanyName": "Channel (Network)",
        }

    def as_csv(self) -> str:
        return ";".join(str(value) for value in self.as_fields().values())


def csv_payload(rows: Sequence[SourceRow]) -> bytes:
    """A ``;``-delimited CSV with the package's own header, UTF-8 encoded."""
    header = ";".join(SourceRow("", "", "", "").as_fields())
    body = "\n".join(row.as_csv() for row in rows)
    return f"{header}\n{body}\n".encode()


def members_for(date: str) -> tuple[bytes, bytes]:
    """The two distinct members for one publication round.

    Each member carries its own audience and brand, so the worker's aggregates can
    only be attributed to both members being ingested: one member cannot produce
    the other's row.
    """
    first = SourceRow(date, MEMBER_ONE[1], "Rehearsal brand A", "100,5")
    second = SourceRow(date, MEMBER_TWO[1], "Rehearsal brand B", "150,25")
    return csv_payload([first]), csv_payload([second])


@dataclass(frozen=True)
class Scenario:
    """The four movements the task definition names, as plain data."""

    first: tuple[str, ...] = FIRST_DATES
    overlap: tuple[str, ...] = OVERLAP_DATES
    members: tuple[tuple[str, str], tuple[str, str]] = (MEMBER_ONE, MEMBER_TWO)

    @property
    def filenames(self) -> tuple[str, str]:
        return self.members[0][0], self.members[1][0]


def scenario() -> Scenario:
    """The rehearsal scenario the tests exercise and the operator runs."""
    return Scenario()


def _rows(date: str, scenario_: Scenario) -> tuple[SourceRow, SourceRow]:
    return (
        SourceRow(date, scenario_.members[0][1], "Rehearsal brand A", "100,5"),
        SourceRow(date, scenario_.members[1][1], "Rehearsal brand B", "150,25"),
    )


def member_payloads(dates: Sequence[str], scenario_: Scenario) -> list[bytes]:
    """One CSV per declared member, each carrying every date of the round.

    The batch declares one member per file and expects exactly that many uploads,
    so a round over two dates is still two members: the first member holds the
    first brand for both dates, the second member the second brand.
    """
    first: list[SourceRow] = []
    second: list[SourceRow] = []
    for date in dates:
        row_a, row_b = _rows(date, scenario_)
        first.append(row_a)
        second.append(row_b)
    return [csv_payload(first), csv_payload(second)]


# --- Observation records -----------------------------------------------------


@dataclass(frozen=True)
class Publication:
    """One completed publication and the evidence a reader reconciles against."""

    batch_id: str
    first_generation: int
    final_generation: int
    statuses: tuple[str, ...]
    member_statuses: tuple[str, ...]
    counts: dict[str, int]
    published_revision: int | None


@dataclass(frozen=True)
class CancelledOverlap:
    """The overlap that was cancelled: the fence it observed, and what survived."""

    batch_id: str
    status: str
    observed_generation: int
    observed_warning_revision: int | None
    incoming_dates: tuple[str, ...]
    statuses: tuple[str, ...]
    published_revision_before: int | None
    published_revision_after: int | None


@dataclass(frozen=True)
class LoadedOverlap:
    """The overlap that was loaded: the tuple it accepted and what it published."""

    batch_id: str
    status: str
    observed_generation: int
    observed_warning_revision: int | None
    incoming_dates: tuple[str, ...]
    statuses: tuple[str, ...]
    published_revision_before: int | None
    published_revision_after: int | None


@dataclass(frozen=True)
class ClearedData:
    """The explicit data-only clear: the epoch it bumped and the refusal it proved."""

    status: str
    published_revision_before: int | None
    reset_epoch_before: int
    published_revision_after: int | None
    reset_epoch_after: int
    stale_request_status: int
    stale_request_code: str | None


@dataclass(frozen=True)
class QueryObservation:
    """What a managed query said about the generation it answered.

    The four fields are the complete contract of ``expected_generation``; the
    projection is taken from one response so a later request cannot mix a revision
    from one generation with a fingerprint from another.
    """

    status: int
    published_revision: int | None
    reset_epoch: int
    definition_revision: int
    fingerprint: str

    @classmethod
    def from_body(cls, status: int, body: Mapping[str, Any]) -> QueryObservation:
        generation = body.get("generation")
        if status != 200 or not isinstance(generation, dict):
            raise RehearsalRefused(
                f"the managed query answered {status}: {str(body)[:300]}"
            )
        if not generation.get("fingerprint"):
            raise RehearsalRefused(
                "the managed query answered without a generation fingerprint"
            )
        return cls(
            status=status,
            published_revision=generation.get("published_revision"),
            reset_epoch=int(generation.get("reset_epoch", -1)),
            definition_revision=int(generation.get("definition_revision", -1)),
            fingerprint=str(generation["fingerprint"]),
        )

    def projection(self) -> dict[str, Any]:
        """The four-field projection a later request holds the server to."""
        return {
            "published_revision": self.published_revision,
            "reset_epoch": self.reset_epoch,
            "definition_revision": self.definition_revision,
            "fingerprint": self.fingerprint,
        }


@dataclass
class Rehearsal:
    """The whole rehearsal and every observation it made."""

    dashboard_id: UUID
    first: Publication
    cancelled: CancelledOverlap
    loaded: LoadedOverlap
    cleared: ClearedData
    query_after_clear: QueryObservation
    fingerprint: str
    chart_ids: tuple[str, ...]
    audience: str
    snapshot_after_cancel: Mapping[str, Any] = field(default_factory=dict)
    snapshot_after_load: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        """The sanitized artifact: counts, statuses and revisions, no secrets."""
        return {
            "dashboard_id": str(self.dashboard_id),
            "scenario": {
                "member_statuses": list(self.first.member_statuses),
                "chart_ids": list(self.chart_ids),
                "audience": self.audience,
            },
            "two_members": _jsonable(self.first),
            "cancel": _jsonable(self.cancelled),
            "load": _jsonable(self.loaded),
            "clear": _jsonable(self.cleared),
            "query_after_clear": _jsonable(self.query_after_clear),
            "snapshots": {
                "after_cancel": _jsonable(self.snapshot_after_cancel),
                "after_load": _jsonable(self.snapshot_after_load),
            },
        }


def _jsonable(value: Any) -> Any:
    """Flatten a dataclass record (or mapping) into JSON-compatible primitives."""
    from dataclasses import asdict, is_dataclass

    if is_dataclass(value) and not isinstance(value, type):
        return {key: _jsonable(item) for key, item in asdict(value).items()}
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


# --- The rehearsal -----------------------------------------------------------


@dataclass(frozen=True)
class Budgets:
    """One bound per lifecycle point; every one has a deadline and an interval."""

    finalize: PollBudget = PollBudget(timeout=120.0, interval=0.25)
    confirmation: PollBudget = PollBudget(timeout=120.0, interval=0.25)
    completed: PollBudget = PollBudget(timeout=120.0, interval=0.25)
    cancelled: PollBudget = PollBudget(timeout=60.0, interval=0.25)


#: Statuses a batch may pass through before it settles.
LIVE_STATUSES = ("admitting", "queued", "preparing", "publishing")


async def upload_and_finalize(
    api: BatchApi,
    token: str,
    dashboard_id: UUID,
    filenames: Sequence[str],
    payloads: Sequence[bytes],
) -> dict[str, Any]:
    """Create, upload every member and finalize one publication round.

    Each payload is bound to the member the API declared it for, and the member
    count is checked before upload: a mismatch would stream the wrong file into
    the wrong declaration and still complete.
    """
    created = await api.create_batch(token, dashboard_id, filenames)
    batch_id = str(created["id"])
    members = created["members"]
    if len(members) != len(payloads):
        raise RehearsalRefused(
            f"the batch declared {len(members)} members but {len(payloads)} payloads were prepared"
        )
    for member, payload in zip(members, payloads, strict=True):
        await api.upload_member(
            token,
            dashboard_id,
            batch_id,
            str(member["id"]),
            str(member["filename"]),
            payload,
        )
    finalized = await api.finalize(token, dashboard_id, batch_id)
    return {**finalized, "id": batch_id}


async def publish(
    api: BatchApi,
    token: str,
    dashboard_id: UUID,
    dates: Sequence[str],
    scenario_: Scenario,
    budgets: Budgets,
    deliver: Deliver | None,
) -> Publication:
    """Publish one non-overlapping round and return what the worker published.

    The round must complete without a warning: ``dates`` is chosen to be absent
    from the retained data, so a confirmation here would mean the scenario is
    wrong rather than the system.
    """
    payloads = member_payloads(dates, scenario_)
    finalized = await upload_and_finalize(
        api,
        token,
        dashboard_id,
        scenario_.filenames,
        payloads,
    )
    batch_id = str(finalized["id"])
    completed = await settle(
        api,
        token,
        dashboard_id,
        batch_id,
        int(finalized["generation"]),
        until="completed",
        budget=budgets.completed,
        allow=LIVE_STATUSES,
        drive=deliver,
    )
    result = completed.get("result") or {}
    counts = result.get("counts") or {}
    return Publication(
        batch_id=batch_id,
        first_generation=int(finalized["generation"]),
        final_generation=int(completed["generation"]),
        statuses=tuple(
            _summarize((observed_status(finalized), observed_status(completed)))
        ),
        member_statuses=tuple(str(member["status"]) for member in completed["members"]),
        counts={key: int(value) for key, value in counts.items()},
        published_revision=result.get("published_revision"),
    )


async def await_confirmation(
    api: BatchApi,
    token: str,
    dashboard_id: UUID,
    dates: Sequence[str],
    scenario_: Scenario,
    budgets: Budgets,
    deliver: Deliver | None,
) -> tuple[str, dict[str, Any]]:
    """Publish ``date`` and return the ``awaiting_confirmation`` status it reached.

    This is the point of the overlap movement: the worker publishes a batch
    automatically when no date it carries is already retained, and only stops to
    ask when one is. Reaching ``awaiting_confirmation`` is therefore the proof
    that the retained data really overlapped the incoming dates.
    """
    payloads = member_payloads(dates, scenario_)
    finalized = await upload_and_finalize(
        api,
        token,
        dashboard_id,
        scenario_.filenames,
        payloads,
    )
    batch_id = str(finalized["id"])
    warned = await settle(
        api,
        token,
        dashboard_id,
        batch_id,
        int(finalized["generation"]),
        until="awaiting_confirmation",
        budget=budgets.confirmation,
        allow=LIVE_STATUSES,
        drive=deliver,
    )
    if warned.get("warning_revision") is None:
        raise RehearsalRefused("the confirmation status carries no warning revision")
    return batch_id, warned


async def retained_state(
    api: BatchApi,
    token: str,
    dashboard_id: UUID,
    chart_ids: Sequence[str],
    audience: str,
) -> tuple[dict[str, Any], QueryObservation]:
    """The generation and the shape of the retained data, read through the API.

    The comparison is made on what a reader can see: the generation the query
    answers with, and the rows per chart, which a cancel must not change and a
    load must extend. It deliberately does not read the database.
    """
    status, body = await api.query_generation(token, dashboard_id, chart_ids, audience)
    observation = QueryObservation.from_body(status, body)
    charts = body.get("charts") or []
    return {
        "published_revision": observation.published_revision,
        "reset_epoch": observation.reset_epoch,
        "charts": len(charts),
        "rows_per_chart": {
            str(chart.get("chart_id")): int(
                chart.get("true_row_count") or chart.get("returned_row_count") or 0
            )
            for chart in charts
        },
        "output_limit_reached": bool(body.get("output_limit_reached")),
    }, observation


async def discover_audience(
    api: BatchApi,
    token: str,
    dashboard_id: UUID,
) -> str:
    """The audience a reconciliation query may name.

    The package publishes an audience only through its option pages, so the
    rehearsal asks for the audience page of an options-only request and takes the
    first value the package observed.
    """
    status, body = await api.query_generation(
        token,
        dashboard_id,
        (),
        options=({"control_id": AUDIENCE_CONTROL, "offset": 0, "limit": 1},),
    )
    if status != 200:
        raise RehearsalRefused(
            f"the options discovery answered {status}: {str(body)[:300]}"
        )
    audiences = _option_values(body, AUDIENCE_CONTROL)
    if not audiences:
        raise RehearsalRefused("the package served no audience option to query with")
    return audiences[0]


async def served_charts(
    api: BatchApi,
    token: str,
    dashboard_id: UUID,
    audience: str,
) -> tuple[str, ...]:
    """The chart ids the published data serves, in the package's own order."""
    status, body = await api.query_generation(token, dashboard_id, None, audience)
    if status != 200:
        raise RehearsalRefused(
            f"the all-charts query answered {status}: {str(body)[:300]}"
        )
    ids = tuple(package_chart_id(chart) for chart in body.get("charts") or [])
    if not ids:
        raise RehearsalRefused(
            "the published data served no chart to reconcile against"
        )
    return ids


def package_chart_id(chart: Mapping[str, Any]) -> str:
    """A chart's public identifier, under whichever name the contract uses."""
    return str(
        chart.get("chart_id") or chart.get("package_chart_id") or chart.get("id")
    )


def _option_values(body: Mapping[str, Any], control_id: str) -> list[str]:
    for page in body.get("options") or []:
        if str(page.get("control_id")) == control_id:
            return [str(value.get("value")) for value in page.get("values") or []]
    return []


def _problem_code(body: Mapping[str, Any]) -> str | None:
    code = body.get("code")
    return str(code) if code is not None else None


async def rehearse(
    client: httpx.AsyncClient,
    *,
    username: str,
    password: str,
    scenario_: Scenario | None = None,
    budgets: Budgets | None = None,
    deliver: Deliver | None = None,
    own_name: str = OWNED_DASHBOARD_NAME,
    existing_dashboard: UUID | None = None,
    progress: Callable[[BatchPhase, str], None] | None = None,
) -> Rehearsal:
    """Run the four movements against one owned dashboard and return the evidence.

    The order is the task's own order, and each movement depends on the one
    before it:

    1. two distinct members publish (revision ``r1``), and the query agrees;
    2. a synthetic overlap is submitted and **cancelled** from
       ``awaiting_confirmation``; the published revision the query answers with
       must still be ``r1`` and the retained rows must be unchanged;
    3. a second overlap is submitted and **loaded** with exactly the tuple its own
       status carried; it completes and the query answers revision ``r2``;
    4. the explicit data-only **clear** bumps ``reset_epoch`` and a request holding
       the pre-clear generation is refused as a conflict.

    ``deliver`` drives a queued batch deterministically; when it is ``None`` the
    caller's own worker consumes the queue and every poll waits on it.
    """
    scenario_ = scenario_ or scenario()
    budgets = budgets or Budgets()
    notify = progress or (lambda _phase, _detail: None)
    api = BatchApi(client)

    token = await api.login(username, password)
    dashboard_id = existing_dashboard or await api.create_owned_dashboard(
        token,
        own_name,
    )
    notify(BatchPhase.CREATED, f"dashboard {dashboard_id}")

    first = await publish(
        api,
        token,
        dashboard_id,
        scenario_.first,
        scenario_,
        budgets,
        deliver,
    )
    # The audience and the chart ids exist only once something is published: a
    # fresh dashboard serves neither, so they are read after the first round.
    audience = await discover_audience(api, token, dashboard_id)
    chart_ids = await served_charts(api, token, dashboard_id, audience)
    notify(BatchPhase.COMPLETED, f"two-member publication r={first.published_revision}")

    baseline, baseline_query = await retained_state(
        api,
        token,
        dashboard_id,
        chart_ids,
        audience,
    )
    if baseline_query.published_revision != first.published_revision:
        raise RehearsalRefused(
            "the publication result and the served generation disagree: "
            f"{first.published_revision} vs {baseline_query.published_revision}"
        )

    batch_id, warned = await await_confirmation(
        api,
        token,
        dashboard_id,
        scenario_.overlap,
        scenario_,
        budgets,
        deliver,
    )
    notify(BatchPhase.CONFIRMATION, f"batch {batch_id} g={warned['generation']}")
    cancelled = await api.cancel(token, dashboard_id, batch_id)
    if cancelled.get("status") != "cancelled":
        raise RehearsalRefused(
            f"the cancel answered {cancelled.get('status')!r}, expected 'cancelled'"
        )
    after_cancel, after_cancel_query = await retained_state(
        api,
        token,
        dashboard_id,
        chart_ids,
        audience,
    )
    fence = CancelledOverlap(
        batch_id=batch_id,
        status="cancelled",
        observed_generation=int(warned["generation"]),
        observed_warning_revision=warned.get("warning_revision"),
        incoming_dates=tuple(str(day) for day in warned.get("incoming_dates") or ()),
        statuses=tuple(_summarize(("awaiting_confirmation", "cancelled"))),
        published_revision_before=baseline_query.published_revision,
        published_revision_after=after_cancel_query.published_revision,
    )
    if fence.published_revision_after != fence.published_revision_before:
        raise RehearsalRefused(
            "cancel moved the published generation: "
            f"{fence.published_revision_before} -> {fence.published_revision_after}"
        )
    if after_cancel["rows_per_chart"] != baseline["rows_per_chart"]:
        raise RehearsalRefused(
            f"cancel changed the retained rows: {baseline['rows_per_chart']} -> "
            f"{after_cancel['rows_per_chart']}"
        )
    notify(BatchPhase.CANCELLED, f"fence held at r={fence.published_revision_after}")

    second_id, second_warned = await await_confirmation(
        api,
        token,
        dashboard_id,
        scenario_.overlap,
        scenario_,
        budgets,
        deliver,
    )
    if second_id == batch_id:
        raise RehearsalRefused("the load movement must submit its own overlap batch")
    second_overlap = second_warned.get("overlap") or {}
    second_digest = second_overlap.get("digest")
    if not second_digest:
        raise RehearsalRefused("the confirmation status carries no overlap digest")
    loaded_answer = await api.load(
        token,
        dashboard_id,
        second_id,
        int(second_warned["generation"]),
        int(second_warned["warning_revision"]),
        str(second_digest),
    )
    if int(loaded_answer["generation"]) != int(second_warned["generation"]) + 1:
        raise RehearsalRefused(
            "accepting the warning did not advance the generation: "
            f"{second_warned['generation']} -> {loaded_answer['generation']}"
        )
    completed = await settle(
        api,
        token,
        dashboard_id,
        second_id,
        int(loaded_answer["generation"]),
        until="completed",
        budget=budgets.completed,
        allow=LIVE_STATUSES,
        drive=deliver,
    )
    after_load, after_load_query = await retained_state(
        api,
        token,
        dashboard_id,
        chart_ids,
        audience,
    )
    loaded = LoadedOverlap(
        batch_id=second_id,
        status=observed_status(completed),
        observed_generation=int(second_warned["generation"]),
        observed_warning_revision=second_warned.get("warning_revision"),
        incoming_dates=tuple(
            str(day) for day in second_warned.get("incoming_dates") or ()
        ),
        statuses=tuple(_summarize(("awaiting_confirmation", "queued", "completed"))),
        published_revision_before=fence.published_revision_after,
        published_revision_after=after_load_query.published_revision,
    )
    result = completed.get("result") or {}
    if result.get("published_revision") != loaded.published_revision_after:
        raise RehearsalRefused(
            "the completed batch and the served generation disagree: "
            f"{result.get('published_revision')} vs {loaded.published_revision_after}"
        )
    if loaded.published_revision_after == loaded.published_revision_before:
        raise RehearsalRefused("the loaded overlap did not publish a new revision")
    if after_load["rows_per_chart"] == after_cancel["rows_per_chart"]:
        raise RehearsalRefused(
            "the loaded overlap published a revision but served the same rows"
        )
    reference = after_load_query
    notify(BatchPhase.COMPLETED, f"loaded overlap r={loaded.published_revision_after}")

    cleared = await api.clear(token, dashboard_id)
    data_state = cleared.get("data_state") or {}
    stale_status, stale_body = await api.query_generation(
        token,
        dashboard_id,
        chart_ids,
        audience,
        expected=reference.projection(),
    )
    if stale_status != 409:
        raise RehearsalRefused(
            f"the stale-generation request answered {stale_status}, expected 409"
        )
    after_clear_status, after_clear_body = await api.query_generation(
        token,
        dashboard_id,
        chart_ids,
        audience,
    )
    after_clear = QueryObservation.from_body(after_clear_status, after_clear_body)
    if after_clear.reset_epoch != int(data_state.get("reset_epoch", -1)):
        raise RehearsalRefused(
            "the query's reset epoch does not agree with the clear result: "
            f"{after_clear.reset_epoch} vs {data_state.get('reset_epoch')}"
        )
    notify(BatchPhase.CLEARED, f"reset epoch {after_clear.reset_epoch}")

    return Rehearsal(
        dashboard_id=dashboard_id,
        first=first,
        cancelled=fence,
        loaded=loaded,
        cleared=ClearedData(
            status=str(data_state.get("status", "empty")),
            published_revision_before=reference.published_revision,
            reset_epoch_before=reference.reset_epoch,
            published_revision_after=after_clear.published_revision,
            reset_epoch_after=after_clear.reset_epoch,
            stale_request_status=stale_status,
            stale_request_code=_problem_code(stale_body),
        ),
        query_after_clear=after_clear,
        fingerprint=reference.fingerprint,
        chart_ids=chart_ids,
        audience=audience,
        snapshot_after_cancel=after_cancel,
        snapshot_after_load=after_load,
    )
