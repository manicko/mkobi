"""The retained handoff's lifetime record and its re-entrant start guard (task 082).

A retained browser target is a disposable Compose project that is deliberately
left running for the next reader. "Retained" and "no leaked resources" reconcile
through records rather than prose:

* a **lifetime** recorded in the handoff artifact -- ``started_at``,
  ``expires_at`` and ``lifetime_minutes``, all UTC, the expiry always computed
  from the start so it cannot drift from the lifetime it was derived from;
* a **consumption sidecar** next to the artifact, written by the reader that
  took the handoff, so the primary artifact stays byte-stable;
* a **pre-start guard** that refuses a second stage while an expired,
  unconsumed project still owns resources -- the leak becomes detectable instead
  of remembered.

This module is pure data in and out, plus one optional listing callback for the
Docker query the guard needs; the operator's stage driver supplies that callable,
so the module itself never shells out.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any

#: The consumption sidecar's file name, beside the handoff artifact.
CONSUMED_SIDECAR_NAME = "browser-handoff.consumed.json"

#: The handoff block the lifetime is recorded under.
LIFETIME_BLOCK = "lifetime"

#: The retention rule, recorded verbatim in the artifact so it is read, not remembered.
TEARDOWN_DUE = "the stage must be torn down at or before expires_at, or when the handoff is consumed"


class LifetimeRefused(ValueError):
    """The retention inputs cannot produce a truthful, bounded record."""


class Clock(StrEnum):
    """The time base every recorded instant is stated in."""

    UTC = "UTC"


def utc_now() -> datetime:
    """The one clock the stage reads, always timezone-aware and in UTC."""
    return datetime.now(UTC)


def _utc(moment: datetime) -> datetime:
    """Refuse a naive instant rather than guess its timezone."""
    if moment.tzinfo is None:
        raise LifetimeRefused("a recorded instant must carry a timezone")
    return moment.astimezone(UTC)


def iso(moment: datetime) -> str:
    """One recorded instant in the handoff's own ``Z``-suffixed UTC form."""
    return _utc(moment).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_iso(text: str) -> datetime:
    """Read a recorded instant back; a naive or malformed one is refused."""
    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError as exc:
        raise LifetimeRefused(f"{text!r} is not an ISO-8601 instant") from exc
    return _utc(moment)


# --- One stage's records -----------------------------------------------------


@dataclass(frozen=True)
class Consumption:
    """Who took the handoff, when, and on what evidence.

    A handoff is consumed when the acceptance captures exist for exactly the
    handed-off dashboards; the record names them so a reader can check the claim.
    """

    at: str | None = None
    by: str | None = None
    evidence: str | None = None

    @classmethod
    def pending(cls) -> Consumption:
        """The record a handoff starts with: nobody has taken it yet."""
        return cls()

    @classmethod
    def from_document(cls, raw: Any) -> Consumption:
        """Read a sidecar body, refusing a malformed one."""
        if not isinstance(raw, dict):
            raise LifetimeRefused("the consumption sidecar is not a JSON object")
        values = {name: raw.get(name) for name in ("at", "by", "evidence")}
        if values["at"] is not None:
            parse_iso(str(values["at"]))
        return cls(
            at=values["at"],
            by=values["by"],
            evidence=values["evidence"],
        )

    @property
    def consumed(self) -> bool:
        """Whether a reader recorded taking the handoff."""
        return self.at is not None

    def as_payload(self) -> dict[str, Any]:
        """The wire form, with every absent field stated rather than omitted."""
        return {"at": self.at, "by": self.by, "evidence": self.evidence}


@dataclass(frozen=True)
class Liveness:
    """What was observed about the project immediately before the handoff.

    A retained target that is not answering is not a retained target, so the
    observations are recorded, never only printed.
    """

    origin: str
    health_status: int
    routes: dict[str, int] = field(default_factory=dict)
    services: dict[str, str] = field(default_factory=dict)

    @property
    def live(self) -> bool:
        """Every recorded observation is healthy and every route answered."""
        return (
            self.health_status == 200
            and bool(self.routes)
            and all(status == 200 for status in self.routes.values())
            and all(state == "running" for state in self.services.values())
        )

    def as_payload(self) -> dict[str, Any]:
        return {
            "origin": self.origin,
            "health_status": self.health_status,
            "routes": dict(sorted(self.routes.items())),
            "services": dict(sorted(self.services.items())),
            "retained": self.live,
        }


@dataclass(frozen=True)
class RetentionRecord:
    """One stage's bounded lifetime, consumption and last observed liveness."""

    project: str
    started_at: datetime
    expires_at: datetime
    lifetime_minutes: int
    consumed: Consumption = field(default_factory=Consumption.pending)
    liveness: Liveness | None = None

    def __post_init__(self) -> None:
        if self.lifetime_minutes <= 0:
            raise LifetimeRefused("a retained target needs a positive lifetime")
        start, expiry = _utc(self.started_at), _utc(self.expires_at)
        if expiry != start + timedelta(minutes=self.lifetime_minutes):
            raise LifetimeRefused(
                "expires_at must equal started_at + lifetime_minutes "
                f"({iso(start)} + {self.lifetime_minutes} min != {iso(expiry)})"
            )
        if expiry <= start:
            raise LifetimeRefused("a retained target must expire after it started")

    @classmethod
    def begin(
        cls,
        *,
        project: str,
        lifetime_minutes: int,
        started_at: datetime,
    ) -> RetentionRecord:
        """Start one lifetime from the process clock; the expiry is derived."""
        return cls(
            project=project,
            started_at=started_at,
            expires_at=started_at + timedelta(minutes=lifetime_minutes),
            lifetime_minutes=lifetime_minutes,
        )

    def expired(self, now: datetime) -> bool:
        """Whether the recorded deadline has passed."""
        return _utc(now) >= self.expires_at

    def with_consumption(self, consumed: Consumption) -> RetentionRecord:
        return RetentionRecord(
            project=self.project,
            started_at=self.started_at,
            expires_at=self.expires_at,
            lifetime_minutes=self.lifetime_minutes,
            consumed=consumed,
            liveness=self.liveness,
        )

    def with_liveness(self, liveness: Liveness) -> RetentionRecord:
        return RetentionRecord(
            project=self.project,
            started_at=self.started_at,
            expires_at=self.expires_at,
            lifetime_minutes=self.lifetime_minutes,
            consumed=self.consumed,
            liveness=liveness,
        )

    def as_payload(self) -> dict[str, Any]:
        """The handoff's ``lifetime`` block: every instant UTC and explicit."""
        return {
            "started_at": iso(self.started_at),
            "expires_at": iso(self.expires_at),
            "lifetime_minutes": self.lifetime_minutes,
            "clock": Clock.UTC.value,
            "teardown_due": TEARDOWN_DUE,
            "project": self.project,
        }

    @classmethod
    def from_document(cls, raw: Any) -> RetentionRecord:
        """Read a handoff's ``lifetime`` block back, refusing an inconsistent one."""
        if not isinstance(raw, dict):
            raise LifetimeRefused("the recorded lifetime is not a JSON object")
        return cls(
            project=str(raw["project"]),
            started_at=parse_iso(str(raw["started_at"])),
            expires_at=parse_iso(str(raw["expires_at"])),
            lifetime_minutes=int(raw["lifetime_minutes"]),
        )


# --- Reading a previous handoff from disk ------------------------------------


def read_previous(root: Path) -> RetentionRecord | None:
    """The record of a previous stage in ``root``, or ``None`` when there is none."""
    root = Path(root)
    handoff = root / "browser-handoff.json"
    if not handoff.is_file():
        return None
    try:
        document = json.loads(handoff.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise LifetimeRefused(f"{handoff} is unreadable: {exc}") from exc
    browser = document.get("browser") if isinstance(document, dict) else None
    lifetime = browser.get(LIFETIME_BLOCK) if isinstance(browser, dict) else None
    if not isinstance(lifetime, dict):
        raise LifetimeRefused(
            f"{handoff} records no browser.{LIFETIME_BLOCK}; its expiry is unknown, so "
            "the guard cannot prove the previous stage was retired"
        )
    record = RetentionRecord.from_document(lifetime)
    sidecar = Path(root) / CONSUMED_SIDECAR_NAME
    if sidecar.is_file():
        record = record.with_consumption(
            Consumption.from_document(json.loads(sidecar.read_text(encoding="utf-8")))
        )
    return record


def write_sidecar(root: Path, consumed: Consumption) -> Path:
    """Write the consumption record beside the handoff; the handoff stays byte-stable."""
    sidecar = Path(root) / CONSUMED_SIDECAR_NAME
    sidecar.write_text(
        json.dumps(consumed.as_payload(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return sidecar


# --- The re-entrant start guard ----------------------------------------------

#: ``project_networks(project)`` from the stage: the resources the project still owns.
ResourceListing = Callable[[str], Sequence[str]]


@dataclass(frozen=True)
class StaleProject:
    """A previous stage that was never retired and whose lifetime has run out."""

    project: str
    expires_at: datetime
    remaining: tuple[str, ...]

    def refusal(self, teardown: str) -> str:
        """The refusal text, naming the exact teardown that clears it."""
        return (
            f"project {self.project} still owns {', '.join(self.remaining)} and its recorded "
            f"lifetime expired at {iso(self.expires_at)} without being consumed; retire it "
            f"first: {teardown}"
        )


def stale_project(
    *,
    project: str,
    previous: RetentionRecord | None,
    listed: Sequence[str],
    now: datetime,
) -> StaleProject | None:
    """The previous project that blocks a second stage, or ``None`` when it may start.

    A live project with no recorded lifetime is always stale: without a deadline
    nothing bounds it. A retained project whose deadline has passed is stale
    unless a reader consumed it. A consumed or still-live project never blocks
    the guard -- the *stage* still refuses to reuse its name elsewhere.
    """
    if not listed:
        return None
    if previous is None:
        return StaleProject(project=project, expires_at=now, remaining=tuple(listed))
    if previous.consumed.consumed or not previous.expired(now):
        return None
    return StaleProject(
        project=project,
        expires_at=previous.expires_at,
        remaining=tuple(listed),
    )


def require_no_stale_project(
    *,
    project: str,
    previous: RetentionRecord | None,
    listed: Sequence[str],
    now: datetime,
    teardown: str,
) -> None:
    """Refuse to begin while an expired, unconsumed project still owns resources."""
    stale = stale_project(project=project, previous=previous, listed=listed, now=now)
    if stale is not None:
        raise LifetimeRefused(stale.refusal(teardown))
