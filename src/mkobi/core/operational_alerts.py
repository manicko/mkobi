"""Provider-neutral operational alert classification and threshold evaluation.

The Product Owner approved the alert threshold set and ownership on 2026-12-21
(``R513-TELEMETRY-THRESHOLDS``, ``R513-TELEMETRY-SCOPE``). This module is the
tested pure contract over bounded metric samples and events: it carries no
receiver provisioning, no automatic limit/stop/restart and no dependency on a
monitoring stack. The maintainer (manicko) is the alert/escalation owner; the
Tech Lead owns the runbook and the diagnostic command.

Four classes, highest precedence first:

1. ``missing_data`` - ``mkobi_metrics_scrape_up`` is 0 or absent, a required
   series is absent for more than 5 minutes, health is ``unavailable`` or
   ``unknown``, or a reading is typed unavailable. Missing is never zero and
   never a pass.
2. ``capacity_refusal`` - a typed 503 storage/queue refusal
   (``UPLOAD_STORAGE_UNAVAILABLE`` / ``UPLOAD_QUEUE_UNAVAILABLE``) with a finite
   ``Retry-After`` or a rising admission/queue refusal counter. Normal refusals
   at configured limits are capacity, not critical correctness failures.
3. ``correctness_failure`` - a non-refusal 5xx, a failed settled batch, an
   unhealthy health state, or a typed capacity refusal missing its finite
   ``Retry-After`` contract. Correctness failure owns attribution before SLO
   regression.
4. ``slo_regression`` - a measured healthy signal breaches an owner-approved
   threshold while telemetry is healthy, no missing data precedes it and no
   correctness failure owns attribution: options/filter p95 > 200 ms over five
   minutes, queue admission depth at the admission limit sustained five minutes,
   oldest job age > 4500 s, storage free headroom below the 4 GiB reserve,
   memory > 80 % of the declared container limit sustained five minutes or CPU
   throttling > 25 % sustained five minutes. The memory 80 % and CPU throttling
   25 % thresholds are PRELIMINARY warning thresholds calibratable from real
   operation.

Stage and throughput signals are trends only; no threshold is derived from the
noise-rejected 510 reference.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

logger = logging.getLogger(__name__)

# --- Approved thresholds (Product Owner, 2026-12-21) -------------------------

WINDOW_SECONDS: Final[float] = 300.0
CAPACITY_REFUSAL_WINDOW_SECONDS: Final[float] = 300.0
CORRECTNESS_WINDOW_SECONDS: Final[float] = 300.0
MISSING_DATA_MAX_ABSENCE_SECONDS: Final[float] = 300.0
SLO_WINDOW_SECONDS: Final[float] = 300.0
SLO_OPTIONS_FILTER_P95_THRESHOLD_MS: Final[float] = 200.0
QUEUE_ADMISSION_LIMIT_DEFAULT: Final[int] = 4
QUEUE_ADMISSION_DEPTH_SUSTAINED_SECONDS: Final[float] = 300.0
QUEUE_OLDEST_JOB_AGE_THRESHOLD_SECONDS: Final[float] = 4500.0
QUEUE_REFUSAL_WINDOW_SECONDS: Final[float] = 300.0
STORAGE_FREE_HEADROOM_RESERVE_BYTES: Final[int] = 4 * 1024**3
RESOURCE_MEMORY_UTILIZATION_THRESHOLD: Final[float] = 0.80
RESOURCE_CPU_THROTTLING_THRESHOLD: Final[float] = 0.25
RESOURCE_SUSTAINED_SECONDS: Final[float] = 300.0

CAPACITY_REFUSAL_CODES: Final[frozenset[str]] = frozenset({
    "UPLOAD_STORAGE_UNAVAILABLE",
    "UPLOAD_QUEUE_UNAVAILABLE",
})
HEALTH_MISSING_STATUSES: Final[frozenset[str]] = frozenset({
    "unavailable",
    "unknown",
    "disconnected",
    "stale",
    "not_started",
})
HEALTH_FAILED_STATUSES: Final[frozenset[str]] = frozenset({
    "unhealthy",
    "failed",
    "error",
})
HEALTH_HEALTHY_STATUSES: Final[frozenset[str]] = frozenset({
    "healthy",
    "ok",
    "connected",
})
_ALLOWED_HEALTH_STATUSES: Final[frozenset[str]] = (
    HEALTH_HEALTHY_STATUSES | HEALTH_MISSING_STATUSES | HEALTH_FAILED_STATUSES
)
SEVERITY_CRITICAL: Final[str] = "critical"
SEVERITY_WARNING: Final[str] = "warning"


class AlertClass(StrEnum):
    """The four operational alert classes."""

    CAPACITY_REFUSAL = "capacity_refusal"
    CORRECTNESS_FAILURE = "correctness_failure"
    MISSING_DATA = "missing_data"
    SLO_REGRESSION = "slo_regression"


#: Precedence order: missing telemetry first, capacity refusal its own class,
#: correctness failure before SLO regression.
ALERT_CLASS_PRECEDENCE: Final[tuple[AlertClass, ...]] = (
    AlertClass.MISSING_DATA,
    AlertClass.CAPACITY_REFUSAL,
    AlertClass.CORRECTNESS_FAILURE,
    AlertClass.SLO_REGRESSION,
)


def classify_http_response(
    *,
    status: int,
    error_code: str | None,
    retry_after_seconds: float | None,
) -> AlertClass | None:
    """Classify one HTTP response into an alert class, or ``None`` when fine.

    A typed 503 storage/queue refusal with a finite non-negative ``Retry-After``
    is ``capacity_refusal``. The same typed 503 without that finite retry
    window violates the refusal contract and is ``correctness_failure``. Any
    other 5xx is a correctness failure; 4xx and 2xx responses classify as
    ``None``.
    """
    if status == 503 and error_code in CAPACITY_REFUSAL_CODES:
        finite_retry = (
            retry_after_seconds is not None
            and math.isfinite(retry_after_seconds)
            and retry_after_seconds >= 0
        )
        return (
            AlertClass.CAPACITY_REFUSAL
            if finite_retry
            else AlertClass.CORRECTNESS_FAILURE
        )
    if 500 <= status <= 599:
        return AlertClass.CORRECTNESS_FAILURE
    return None


def classify_health_status(status: str | None) -> AlertClass | None:
    """Classify one health status reading into an alert class or ``None``.

    An absent reading, ``unavailable`` and ``unknown`` are missing data (never
    a fabricated healthy state); ``unhealthy`` and other failed states are
    correctness failures; a healthy status classifies as ``None``.
    """
    if status is None:
        return AlertClass.MISSING_DATA
    normalized = status.strip().lower()
    if not normalized or normalized in HEALTH_MISSING_STATUSES:
        return AlertClass.MISSING_DATA
    if normalized in HEALTH_FAILED_STATUSES:
        return AlertClass.CORRECTNESS_FAILURE
    return None


class OperationalSnapshot(BaseModel):
    """One bounded evaluation-window summary over metric samples and events.

    ``None`` readings mean absent or typed unavailable, never zero. Optional
    series that did not exist in the window stay ``None`` unless the adapter
    names them in :attr:`required_series_absent` or :attr:`typed_unavailable`.
    The snapshot boundary is a strict finite Pydantic v2 contract: field types
    are not coerced, booleans stay booleans, measurement domains are bounded
    and the evaluation window is the declared 300 seconds.
    """

    model_config = ConfigDict(
        frozen=True,
        strict=True,
        extra="forbid",
        allow_inf_nan=False,
    )

    window_seconds: float = Field(
        default=WINDOW_SECONDS, ge=WINDOW_SECONDS, le=WINDOW_SECONDS
    )
    scrape_up: int | None = Field(default=None, ge=0, le=1)
    health_status: str | None = None
    required_series_absent: tuple[str, ...] = ()
    required_series_absent_seconds: float = Field(default=0.0, ge=0.0)
    typed_unavailable: tuple[str, ...] = ()
    capacity_refusals: int | None = Field(default=None, ge=0)
    non_refusal_5xx: int | None = Field(default=None, ge=0)
    failed_settled_batches: int | None = Field(default=None, ge=0)
    telemetry_healthy: bool = True
    options_filter_p95_ms: float | None = Field(default=None, ge=0.0)
    queue_depth: int | None = Field(default=None, ge=0)
    queue_admission_limit: int | None = Field(default=None, ge=1)
    queue_at_limit_seconds: float | None = Field(default=None, ge=0.0)
    oldest_job_age_seconds: float | None = Field(default=None, ge=0.0)
    admission_refusals_delta: int | None = Field(default=None, ge=0)
    storage_free_bytes: int | None = Field(default=None, ge=0)
    storage_budget_refusals: int | None = Field(default=None, ge=0)
    memory_utilization_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    memory_above_threshold_seconds: float | None = Field(default=None, ge=0.0)
    cpu_throttling_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    cpu_above_threshold_seconds: float | None = Field(default=None, ge=0.0)

    @field_validator("health_status")
    @classmethod
    def _validate_health_status(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if not normalized or normalized not in _ALLOWED_HEALTH_STATUSES:
            raise ValueError("health_status is not an approved health status")
        return normalized

    @field_validator("required_series_absent", "typed_unavailable", mode="before")
    @classmethod
    def _validate_string_sequence(cls, value: Any, info: Any) -> tuple[str, ...]:
        field_name = getattr(info, "field_name", "snapshot field")
        if value is None:
            return ()
        if not isinstance(value, (list, tuple)) or not all(
            isinstance(item, str) and item.strip() for item in value
        ):
            raise ValueError(f"{field_name} must be a list of strings")
        return tuple(value)


@dataclass(frozen=True)
class Alert:
    """One firing alert rule instance."""

    rule: str
    alert_class: AlertClass
    severity: str
    detail: str

    def to_dict(self) -> dict[str, str]:
        """Return a JSON-serializable form."""
        return {
            "rule": self.rule,
            "alert_class": self.alert_class.value,
            "severity": self.severity,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class AlertEvaluation:
    """The pure evaluation result for one snapshot window."""

    alerts: tuple[Alert, ...]
    primary_class: AlertClass | None
    missing_signals: tuple[str, ...]
    telemetry_healthy: bool

    @property
    def firing(self) -> bool:
        """Whether any alert rule is firing."""
        return bool(self.alerts)

    @property
    def passed(self) -> bool:
        """Whether the window is clean: no alert and no missing telemetry."""
        return not self.alerts and not self.missing_signals and self.telemetry_healthy

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable form."""
        return {
            "alerts": [alert.to_dict() for alert in self.alerts],
            "primary_class": (
                self.primary_class.value if self.primary_class is not None else None
            ),
            "missing_signals": list(self.missing_signals),
            "telemetry_healthy": self.telemetry_healthy,
            "firing": self.firing,
            "passed": self.passed,
        }


def _primary_class(
    alerts: list[Alert], missing_signals: list[str]
) -> AlertClass | None:
    """Choose the primary class by the documented precedence."""
    present = {alert.alert_class for alert in alerts}
    if AlertClass.MISSING_DATA in present or missing_signals:
        return AlertClass.MISSING_DATA
    for candidate in ALERT_CLASS_PRECEDENCE:
        if candidate in present:
            return candidate
    return None


def evaluate_alerts(
    snapshot: OperationalSnapshot | Mapping[str, Any],
) -> AlertEvaluation:
    """Evaluate the approved alert rules over one window snapshot.

    The result is deterministic and provider-neutral. A missing signal never
    becomes zero and never yields ``passed``; correctness failure suppresses
    SLO-regression attribution; measured-signal thresholds (queue, storage
    headroom, resources, latency) are evaluated only while telemetry is
    reported healthy and no missing signal precedes them. A mapping is validated
    through the strict snapshot boundary before any rule runs.
    """
    if isinstance(snapshot, Mapping):
        snapshot = snapshot_from_mapping(snapshot)
    elif not isinstance(snapshot, OperationalSnapshot):
        raise ValueError("snapshot must be an object")

    alerts: list[Alert] = []
    missing: list[str] = []

    # --- Missing telemetry first -------------------------------------------
    if snapshot.scrape_up != 1:
        missing.append("mkobi_metrics_scrape_up")
        observed = "absent" if snapshot.scrape_up is None else str(snapshot.scrape_up)
        alerts.append(
            Alert(
                rule="missing_data.metrics_scrape",
                alert_class=AlertClass.MISSING_DATA,
                severity=SEVERITY_CRITICAL,
                detail=f"mkobi_metrics_scrape_up={observed}",
            )
        )
    health_class = classify_health_status(snapshot.health_status)
    if health_class is AlertClass.MISSING_DATA:
        missing.append("health_status")
        observed_health = (
            "absent" if snapshot.health_status is None else snapshot.health_status
        )
        alerts.append(
            Alert(
                rule="missing_data.health_unavailable",
                alert_class=AlertClass.MISSING_DATA,
                severity=SEVERITY_CRITICAL,
                detail=f"health_status={observed_health}",
            )
        )
    elif health_class is AlertClass.CORRECTNESS_FAILURE:
        alerts.append(
            Alert(
                rule="correctness_failure.health_unhealthy",
                alert_class=AlertClass.CORRECTNESS_FAILURE,
                severity=SEVERITY_CRITICAL,
                detail=f"health_status={snapshot.health_status}",
            )
        )
    if snapshot.required_series_absent:
        missing.extend(snapshot.required_series_absent)
        if snapshot.required_series_absent_seconds > MISSING_DATA_MAX_ABSENCE_SECONDS:
            alerts.append(
                Alert(
                    rule="missing_data.required_series_absent",
                    alert_class=AlertClass.MISSING_DATA,
                    severity=SEVERITY_CRITICAL,
                    detail=(
                        "absent_for_seconds="
                        f"{snapshot.required_series_absent_seconds:.3f} "
                        "series=" + ",".join(snapshot.required_series_absent)
                    ),
                )
            )
    if snapshot.typed_unavailable:
        missing.extend(snapshot.typed_unavailable)
        alerts.append(
            Alert(
                rule="missing_data.typed_unavailable",
                alert_class=AlertClass.MISSING_DATA,
                severity=SEVERITY_CRITICAL,
                detail="unavailable=" + ",".join(snapshot.typed_unavailable),
            )
        )
    if not snapshot.telemetry_healthy:
        missing.append("telemetry_healthy")
        alerts.append(
            Alert(
                rule="missing_data.telemetry_unhealthy",
                alert_class=AlertClass.MISSING_DATA,
                severity=SEVERITY_CRITICAL,
                detail="telemetry_healthy=false",
            )
        )

    # --- Capacity refusals: their own class, not critical correctness -------
    if snapshot.capacity_refusals is not None and snapshot.capacity_refusals > 0:
        alerts.append(
            Alert(
                rule="capacity_refusal.typed_503",
                alert_class=AlertClass.CAPACITY_REFUSAL,
                severity=SEVERITY_WARNING,
                detail=f"typed_503_refusals={snapshot.capacity_refusals}",
            )
        )
    if (
        snapshot.admission_refusals_delta is not None
        and snapshot.admission_refusals_delta > 0
    ):
        alerts.append(
            Alert(
                rule="queue_admission_refusal",
                alert_class=AlertClass.CAPACITY_REFUSAL,
                severity=SEVERITY_WARNING,
                detail=(
                    f"admission_refusals_delta={snapshot.admission_refusals_delta}"
                ),
            )
        )
    if (
        snapshot.storage_budget_refusals is not None
        and snapshot.storage_budget_refusals > 0
    ):
        alerts.append(
            Alert(
                rule="storage_budget_refusal",
                alert_class=AlertClass.CAPACITY_REFUSAL,
                severity=SEVERITY_WARNING,
                detail=(f"storage_budget_refusals={snapshot.storage_budget_refusals}"),
            )
        )

    # --- Correctness failures own attribution before SLO regression ---------
    if snapshot.non_refusal_5xx is not None and snapshot.non_refusal_5xx > 0:
        alerts.append(
            Alert(
                rule="correctness_failure.non_refusal_5xx",
                alert_class=AlertClass.CORRECTNESS_FAILURE,
                severity=SEVERITY_CRITICAL,
                detail=f"non_refusal_5xx={snapshot.non_refusal_5xx}",
            )
        )
    if (
        snapshot.failed_settled_batches is not None
        and snapshot.failed_settled_batches > 0
    ):
        alerts.append(
            Alert(
                rule="correctness_failure.failed_settled_batch",
                alert_class=AlertClass.CORRECTNESS_FAILURE,
                severity=SEVERITY_CRITICAL,
                detail=(f"failed_settled_batches={snapshot.failed_settled_batches}"),
            )
        )

    classes_present = {alert.alert_class for alert in alerts}
    correctness_owns = AlertClass.CORRECTNESS_FAILURE in classes_present
    measured_signals_trusted = not missing and snapshot.telemetry_healthy

    # --- SLO regression and measured-signal thresholds ----------------------
    if (
        measured_signals_trusted
        and not correctness_owns
        and snapshot.options_filter_p95_ms is not None
        and math.isfinite(snapshot.options_filter_p95_ms)
        and snapshot.options_filter_p95_ms > SLO_OPTIONS_FILTER_P95_THRESHOLD_MS
    ):
        alerts.append(
            Alert(
                rule="slo_regression.options_filter_p95",
                alert_class=AlertClass.SLO_REGRESSION,
                severity=SEVERITY_WARNING,
                detail=(
                    "options_filter_p95_ms="
                    f"{snapshot.options_filter_p95_ms:.3f} "
                    f"threshold_ms={SLO_OPTIONS_FILTER_P95_THRESHOLD_MS:g}"
                ),
            )
        )
    if measured_signals_trusted:
        _evaluate_measured_thresholds(snapshot, alerts)

    missing_signals = tuple(dict.fromkeys(missing))
    primary = _primary_class(alerts, list(missing_signals))
    return AlertEvaluation(
        alerts=tuple(alerts),
        primary_class=primary,
        missing_signals=missing_signals,
        telemetry_healthy=snapshot.telemetry_healthy,
    )


def _evaluate_measured_thresholds(
    snapshot: OperationalSnapshot, alerts: list[Alert]
) -> None:
    """Append queue, storage-headroom and resource warning alerts.

    Caller guarantees telemetry is healthy and no missing data precedes the
    measured values. Thresholds are the approved constants; none of them
    triggers an automatic limit, stop or restart.
    """
    if snapshot.queue_depth is not None:
        limit = (
            snapshot.queue_admission_limit
            if snapshot.queue_admission_limit is not None
            else QUEUE_ADMISSION_LIMIT_DEFAULT
        )
        if (
            snapshot.queue_at_limit_seconds is not None
            and snapshot.queue_depth >= limit
            and snapshot.queue_at_limit_seconds
            >= QUEUE_ADMISSION_DEPTH_SUSTAINED_SECONDS
        ):
            alerts.append(
                Alert(
                    rule="queue_admission_depth_at_limit",
                    alert_class=AlertClass.SLO_REGRESSION,
                    severity=SEVERITY_WARNING,
                    detail=(
                        f"queue_depth={snapshot.queue_depth} limit={limit} "
                        "sustained_seconds="
                        f"{snapshot.queue_at_limit_seconds:.3f}"
                    ),
                )
            )
    if (
        snapshot.oldest_job_age_seconds is not None
        and snapshot.oldest_job_age_seconds > QUEUE_OLDEST_JOB_AGE_THRESHOLD_SECONDS
    ):
        alerts.append(
            Alert(
                rule="queue_oldest_job_age",
                alert_class=AlertClass.SLO_REGRESSION,
                severity=SEVERITY_WARNING,
                detail=(
                    "oldest_job_age_seconds="
                    f"{snapshot.oldest_job_age_seconds:.3f} "
                    f"threshold_seconds={QUEUE_OLDEST_JOB_AGE_THRESHOLD_SECONDS:g}"
                ),
            )
        )
    if (
        snapshot.storage_free_bytes is not None
        and snapshot.storage_free_bytes < STORAGE_FREE_HEADROOM_RESERVE_BYTES
    ):
        alerts.append(
            Alert(
                rule="storage_free_headroom",
                alert_class=AlertClass.SLO_REGRESSION,
                severity=SEVERITY_WARNING,
                detail=(
                    f"storage_free_bytes={snapshot.storage_free_bytes} "
                    "reserve_bytes="
                    f"{STORAGE_FREE_HEADROOM_RESERVE_BYTES}"
                ),
            )
        )
    if (
        snapshot.memory_utilization_ratio is not None
        and snapshot.memory_above_threshold_seconds is not None
        and math.isfinite(snapshot.memory_utilization_ratio)
        and snapshot.memory_utilization_ratio > RESOURCE_MEMORY_UTILIZATION_THRESHOLD
        and snapshot.memory_above_threshold_seconds >= RESOURCE_SUSTAINED_SECONDS
    ):
        alerts.append(
            Alert(
                rule="resource_memory_headroom",
                alert_class=AlertClass.SLO_REGRESSION,
                severity=SEVERITY_WARNING,
                detail=(
                    "preliminary_warning_threshold: memory_utilization_ratio="
                    f"{snapshot.memory_utilization_ratio:.6f} "
                    f"threshold={RESOURCE_MEMORY_UTILIZATION_THRESHOLD:g} "
                    "sustained_seconds="
                    f"{snapshot.memory_above_threshold_seconds:.3f}"
                ),
            )
        )
    if (
        snapshot.cpu_throttling_ratio is not None
        and snapshot.cpu_above_threshold_seconds is not None
        and math.isfinite(snapshot.cpu_throttling_ratio)
        and snapshot.cpu_throttling_ratio > RESOURCE_CPU_THROTTLING_THRESHOLD
        and snapshot.cpu_above_threshold_seconds >= RESOURCE_SUSTAINED_SECONDS
    ):
        alerts.append(
            Alert(
                rule="resource_cpu_throttling",
                alert_class=AlertClass.SLO_REGRESSION,
                severity=SEVERITY_WARNING,
                detail=(
                    "preliminary_warning_threshold: cpu_throttling_ratio="
                    f"{snapshot.cpu_throttling_ratio:.6f} "
                    f"threshold={RESOURCE_CPU_THROTTLING_THRESHOLD:g} "
                    "sustained_seconds="
                    f"{snapshot.cpu_above_threshold_seconds:.3f}"
                ),
            )
        )


_SNAPSHOT_FIELDS: Final[frozenset[str]] = frozenset(OperationalSnapshot.model_fields)


def _validation_message(error: ValidationError) -> str:
    """Return a bounded, payload-free validation summary."""
    parts: list[str] = []
    for detail in error.errors(
        include_url=False,
        include_context=False,
        include_input=False,
    )[:8]:
        location = detail.get("loc") or ()
        field_name = ".".join(
            str(part)
            for part in location
            if isinstance(part, (str, int)) and not isinstance(part, bool)
        )
        message = detail.get("msg")
        if not isinstance(message, str) or not message:
            message = "invalid value"
        parts.append(f"{field_name}: {message}" if field_name else message)
    summary = "; ".join(parts)
    if len(summary) > 320:
        summary = summary[:317].rstrip() + "..."
    return (
        f"invalid operational snapshot: {summary}"
        if summary
        else "invalid operational snapshot"
    )


def snapshot_from_mapping(data: Mapping[str, Any]) -> OperationalSnapshot:
    """Build a strict finite snapshot from a mapping, rejecting malformed data."""
    if not isinstance(data, Mapping):
        raise ValueError("snapshot document must be a JSON object")
    if any(not isinstance(key, str) or key not in _SNAPSHOT_FIELDS for key in data):
        raise ValueError("unknown snapshot field(s) are not allowed")
    try:
        return OperationalSnapshot(**dict(data))
    except ValidationError as error:
        raise ValueError(_validation_message(error)) from None


def _write_stdout_json(document: Mapping[str, Any]) -> None:
    sys.stdout.write(json.dumps(document, sort_keys=True, allow_nan=False) + "\n")


def _reject_snapshot(reason_code: str) -> int:
    logger.error("operational alert snapshot rejected: %s", reason_code)
    _write_stdout_json({
        "status": "invalid",
        "error_code": reason_code,
        "exit_code": 3,
    })
    return 3


def main(argv: list[str] | None = None) -> int:
    """Evaluate a snapshot JSON document and print the typed result.

    Exit codes: ``0`` passed/normal, ``1`` firing or missing telemetry (never
    read as zero or pass), ``3`` usage or invalid input. Diagnostics are a
    bounded machine-readable JSON stdout document plus fixed sanitized logging;
    raw snapshot values or rejection payloads are never printed.
    """
    parser = argparse.ArgumentParser(
        prog="mkobi.core.operational_alerts",
        description=(
            "Evaluate the approved operational alert contract over a"
            " provider-neutral snapshot JSON document."
        ),
    )
    parser.add_argument(
        "--snapshot",
        default="-",
        help="Path to the snapshot JSON document, or '-' for standard input.",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 3 if exc.code else 0

    source = args.snapshot
    try:
        if source == "-":
            raw = json.load(sys.stdin)
        else:
            with open(source, encoding="utf-8") as handle:
                raw = json.load(handle)
        snapshot = snapshot_from_mapping(raw)
    except json.JSONDecodeError:
        return _reject_snapshot("snapshot_invalid_json")
    except OSError:
        return _reject_snapshot("snapshot_unreadable")
    except (ValueError, RecursionError):
        return _reject_snapshot("snapshot_invalid_contract")
    evaluation = evaluate_alerts(snapshot)
    _write_stdout_json(evaluation.to_dict())
    return 0 if evaluation.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
