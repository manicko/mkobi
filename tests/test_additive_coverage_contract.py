"""One additive coverage contract, two paths (PERF-02 `L2`).

The store check (:func:`validate_additive_metrics`) and the coverage models
enforce the same six arms. These tests pin that with two proofs:

* a differential against the pre-`L2` body over every arm, both of its sides,
  both boundaries, and every shape that must fall back to the model -- accepted
  or refused exactly as the reference is, with the model's class and message
  wherever the model is reached;
* a spy that observes both paths invoking the shared rule functions, so a
  future refactor cannot fork the rules silently.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest
from pydantic import ValidationError

from mkobi.models import ingestion_batch as contract
from mkobi.models.ingestion_batch import (
    COVERAGE_KEY,
    AggregateCoverage,
    PairObservation,
    validate_additive_metrics,
)

PAIR = "RtgPerSum__StandRtgPerSum"


def _coverage(**overrides: Any) -> dict[str, Any]:
    """A consistent two-measure coverage document, with fields overridden."""
    document: dict[str, Any] = {
        "eligible_facts": 2,
        "measures": {
            "RtgPerSum": {"observed": 1},
            "StandRtgPerSum": {"observed": 1},
        },
        "pairs": {PAIR: {"joint_observed": 1, "raw_sum": 10.0, "standard_sum": 4.0}},
    }
    document.update(overrides)
    return document


def _metrics(
    coverage: Any = None,
    values: dict[str, Any] | None = None,
    *,
    with_coverage: bool = True,
) -> dict[str, Any]:
    document = dict(
        values if values is not None else {"RtgPerSum": 1.0, "StandRtgPerSum": 1.0}
    )
    if with_coverage:
        document[COVERAGE_KEY] = coverage
    return document


def _reference_validate(metrics: Mapping[str, Any]) -> None:
    """The pre-`L2` body verbatim: `coverage_of` plus the measure-value loop."""
    coverage = contract.coverage_of(dict(metrics))
    for measure in contract._measure_keys(metrics):
        contract._validate_measure_value(
            measure, metrics.get(measure), contract._observed_of(coverage, measure)
        )


def _outcome(
    validate, metrics: Mapping[str, Any]
) -> tuple[str, type[BaseException] | None, str | None]:
    try:
        validate(metrics)
    except Exception as error:  # noqa: BLE001 - the differential compares classes
        return ("refused", type(error), str(error))
    return ("accepted", None, None)


ACCEPT = "accept"
BARE = ("bare",)  # shape-certain, refused with the bare rule sentence
MODEL = ("model",)  # not shape-certain: the reference is the oracle


CASES: list[tuple[str, dict[str, Any], tuple[Any, ...]]] = [
    ("accept: consistent", _metrics(_coverage()), ACCEPT),
    (
        "accept: legacy row without coverage",
        _metrics(with_coverage=False),
        ACCEPT,
    ),
    (
        "accept: joint equals its marginal and the population",
        _metrics(
            _coverage(
                eligible_facts=2,
                measures={
                    "RtgPerSum": {"observed": 2},
                    "StandRtgPerSum": {"observed": 2},
                },
                pairs={
                    PAIR: {"joint_observed": 2, "raw_sum": 2.0, "standard_sum": 2.0}
                },
            )
        ),
        ACCEPT,
    ),
    (
        "accept: negated pair sums",
        _metrics(
            _coverage(
                pairs={
                    PAIR: {"joint_observed": 1, "raw_sum": -1.0, "standard_sum": -2.0}
                }
            )
        ),
        ACCEPT,
    ),
    (
        "accept: pair key naming no declared measure",
        _metrics(
            _coverage(
                eligible_facts=5,
                pairs={
                    "X__Y": {"joint_observed": 5, "raw_sum": 1.0, "standard_sum": 1.0}
                },
            )
        ),
        ACCEPT,
    ),
    (
        "arm 1: value with zero observations",
        _metrics(
            _coverage(
                measures={
                    "RtgPerSum": {"observed": 0},
                    "StandRtgPerSum": {"observed": 1},
                },
                pairs={},
            )
        ),
        BARE,
    ),
    (
        "arm 2: observations without a value",
        _metrics(
            _coverage(
                eligible_facts=1,
                measures={
                    "RtgPerSum": {"observed": 1},
                    "StandRtgPerSum": {"observed": 1},
                },
                pairs={},
            ),
            {"RtgPerSum": None, "StandRtgPerSum": 1.0},
        ),
        BARE,
    ),
    (
        "arm 3: observed count over the population",
        _metrics(
            _coverage(
                eligible_facts=1,
                measures={
                    "RtgPerSum": {"observed": 2},
                    "StandRtgPerSum": {"observed": 1},
                },
                pairs={},
            )
        ),
        BARE,
    ),
    (
        "arm 4a: joint count over its raw marginal",
        _metrics(
            _coverage(
                eligible_facts=None,
                measures={
                    "RtgPerSum": {"observed": 1},
                    "StandRtgPerSum": {"observed": 5},
                },
                pairs={
                    PAIR: {"joint_observed": 2, "raw_sum": 1.0, "standard_sum": 1.0}
                },
            )
        ),
        BARE,
    ),
    (
        "arm 4b: joint count over its standard marginal",
        _metrics(
            _coverage(
                eligible_facts=None,
                measures={
                    "RtgPerSum": {"observed": 5},
                    "StandRtgPerSum": {"observed": 1},
                },
                pairs={
                    PAIR: {"joint_observed": 2, "raw_sum": 1.0, "standard_sum": 1.0}
                },
            )
        ),
        BARE,
    ),
    (
        "arm 5: a pair sum without a joint observation",
        _metrics(_coverage(pairs={PAIR: {"raw_sum": 1.0}})),
        BARE,
    ),
    (
        "arm 5: a zero joint count with sums",
        _metrics(
            _coverage(
                pairs={PAIR: {"joint_observed": 0, "raw_sum": 1.0, "standard_sum": 1.0}}
            )
        ),
        BARE,
    ),
    (
        "arm 6: a jointly observed pair missing a sum",
        _metrics(
            _coverage(
                pairs={PAIR: {"joint_observed": 1, "raw_sum": 1.0}},
            )
        ),
        BARE,
    ),
    ("model: empty coverage object", _metrics({}), MODEL),
    ("model: extra coverage key", _metrics(_coverage(extra=1)), MODEL),
    (
        "model: measure value is not a mapping",
        _metrics(
            _coverage(measures={"RtgPerSum": 1, "StandRtgPerSum": {"observed": 1}})
        ),
        MODEL,
    ),
    (
        "model: negative observed count",
        _metrics(
            _coverage(
                measures={
                    "RtgPerSum": {"observed": -1},
                    "StandRtgPerSum": {"observed": 1},
                }
            )
        ),
        MODEL,
    ),
    ("model: boolean population", _metrics(_coverage(eligible_facts=True)), MODEL),
    (
        "model: float population",
        _metrics(_coverage(eligible_facts=2.0)),
        MODEL,
    ),
    (
        "model: infinite sum",
        _metrics(
            _coverage(
                pairs={
                    PAIR: {
                        "joint_observed": 1,
                        "raw_sum": float("inf"),
                        "standard_sum": 1.0,
                    }
                }
            )
        ),
        MODEL,
    ),
    (
        "model: not-a-number sum",
        _metrics(
            _coverage(
                pairs={
                    PAIR: {
                        "joint_observed": 1,
                        "raw_sum": 1.0,
                        "standard_sum": float("nan"),
                    }
                }
            )
        ),
        MODEL,
    ),
    ("model: coverage is a list", _metrics([{}]), MODEL),
    ("model: measures is a list", _metrics(_coverage(measures=[])), MODEL),
    (
        "model: measure mapping without its field",
        _metrics(
            _coverage(measures={"RtgPerSum": {}, "StandRtgPerSum": {"observed": 1}})
        ),
        MODEL,
    ),
    (
        "model: pair mapping without any field",
        _metrics(_coverage(pairs={PAIR: {}})),
        MODEL,
    ),
    (
        "model: string count",
        _metrics(
            _coverage(
                measures={
                    "RtgPerSum": {"observed": "1"},
                    "StandRtgPerSum": {"observed": 1},
                }
            )
        ),
        MODEL,
    ),
    (
        "two arms: population overrun and a pair with sums but no joint count",
        _metrics(
            _coverage(
                eligible_facts=1,
                measures={
                    "RtgPerSum": {"observed": 2},
                    "StandRtgPerSum": {"observed": 1},
                },
                pairs={PAIR: {"raw_sum": 1.0}},
            )
        ),
        BARE,
    ),
    (
        "two arms: two pairs, one without a joint count and one missing a sum",
        _metrics(
            _coverage(
                pairs={
                    PAIR: {"raw_sum": 1.0},
                    "SalesRtgPerSum__StandSalesRtgPerSum": {
                        "joint_observed": 1,
                        "raw_sum": 1.0,
                    },
                }
            )
        ),
        BARE,
    ),
]


@pytest.mark.parametrize(
    ("label", "metrics", "expected"),
    CASES,
    ids=[case[0] for case in CASES],
)
def test_differential_against_the_pre_l2_body(
    label: str, metrics: dict[str, Any], expected: tuple[Any, ...]
) -> None:
    """Verdicts match the pre-`L2` body; class and message differ only where stated."""
    reference = _outcome(_reference_validate, metrics)
    shipped = _outcome(validate_additive_metrics, metrics)

    assert shipped[0] == reference[0], f"{label}: verdict changed"

    if expected == ACCEPT:
        assert shipped[0] == "accepted"

    if expected == BARE:
        # A shape-certain refusal: the fast path raises the rule sentence itself.
        assert shipped[0] == "refused"
        assert shipped[1] is ValueError, f"{label}: {shipped[1]}"
        assert not issubclass(shipped[1], ValidationError)
        if reference[1] is ValidationError:
            # A model arm: Pydantic wrapped the same sentence in its own error.
            assert shipped[2] in reference[2]
        else:
            # A measure-value arm: both paths raise the identical bare error.
            assert shipped[1] is reference[1]
            assert shipped[2] == reference[2]

    if expected == MODEL:
        # Not shape-certain: the model path runs, so class and message are identical.
        assert shipped[1] is reference[1], f"{label}: {shipped[1]} != {reference[1]}"
        assert shipped[2] == reference[2], f"{label}: message changed"


def test_the_fast_path_constructs_no_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """A shape-certain document is checked without `AggregateCoverage.model_validate`."""
    calls: list[Any] = []
    original = AggregateCoverage.model_validate

    def spy(cls, value, *args, **kwargs):
        calls.append(value)
        return original.__func__(cls, value, *args, **kwargs)

    monkeypatch.setattr(AggregateCoverage, "model_validate", classmethod(spy))
    validate_additive_metrics(_metrics(_coverage()))
    assert calls == []

    # Sanity: the spy does see the fallback path, so the empty list above means
    # "the fast path did not construct", not "the spy never fires".
    validate_additive_metrics(
        _metrics(
            _coverage(measures={"RtgPerSum": {}, "StandRtgPerSum": {"observed": 1}})
        )
    )
    assert len(calls) == 1


def test_both_paths_call_the_shared_population_rule(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The model validator and the fast path both invoke the one population rule."""
    calls: list[dict[str, Any]] = []
    original = contract.enforce_population_invariants

    def spy(**kwargs: Any) -> None:
        calls.append(kwargs)
        original(**kwargs)

    monkeypatch.setattr(contract, "enforce_population_invariants", spy)

    AggregateCoverage.model_validate(_coverage())
    assert len(calls) == 1, "the model path no longer calls the shared rule"

    validate_additive_metrics(_metrics(_coverage()))
    assert len(calls) == 2, "the fast path does not call the shared rule"

    # A non-conforming shape falls back to the model, which still calls it.
    validate_additive_metrics(
        _metrics(
            _coverage(measures={"RtgPerSum": {}, "StandRtgPerSum": {"observed": 1}})
        )
    )
    assert len(calls) == 3, "the fallback path no longer calls the shared rule"


def test_both_paths_call_the_shared_pair_sum_rule(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The pair validator and the fast path both invoke the one sum-parity rule."""
    calls: list[tuple[Any, Any, Any]] = []
    original = contract.enforce_pair_sum_parity

    def spy(joint_observed, raw_sum, standard_sum):
        calls.append((joint_observed, raw_sum, standard_sum))
        original(joint_observed, raw_sum, standard_sum)

    monkeypatch.setattr(contract, "enforce_pair_sum_parity", spy)

    PairObservation(joint_observed=1, raw_sum=1.0, standard_sum=1.0)
    assert len(calls) == 1, "the model path no longer calls the shared rule"

    validate_additive_metrics(_metrics(_coverage()))
    assert len(calls) == 2, "the fast path does not call the shared rule"


def test_a_refusal_in_the_fast_path_still_raises_the_model_sentence() -> None:
    """The fast path refuses arm 5 with the model's own sentence, as a bare error."""
    with pytest.raises(ValueError, match="no pair sums") as raised:
        validate_additive_metrics(_metrics(_coverage(pairs={PAIR: {"raw_sum": 1.0}})))
    assert not isinstance(raised.value, ValidationError)
    assert str(raised.value) == "A pair without a joint observation has no pair sums"

    with pytest.raises(ValidationError, match="no pair sums"):
        PairObservation(joint_observed=None, raw_sum=1.0)


def test_an_already_validated_coverage_takes_the_model_path() -> None:
    """A model instance in the document is accepted without re-validation."""
    coverage = AggregateCoverage.model_validate(_coverage())
    validate_additive_metrics(_metrics(coverage))


def test_two_arms_at_once_name_the_same_arm_on_both_paths() -> None:
    """A population overrun beside a sums-without-joint pair refuses on the pair arm.

    The model builds nested pair models before the coverage validator runs, so the
    pair arm pre-empts the population arm there too; the fast path makes the same
    choice. The verdicts agree and both sentences name the pair rule -- the
    population arm is named by neither, which is the model's own order, not a
    difference the fast path introduced.
    """
    metrics = _metrics(
        _coverage(
            eligible_facts=1,
            measures={
                "RtgPerSum": {"observed": 2},
                "StandRtgPerSum": {"observed": 1},
            },
            pairs={PAIR: {"raw_sum": 1.0}},
        )
    )
    with pytest.raises(ValueError) as shipped:
        validate_additive_metrics(metrics)
    assert type(shipped.value) is ValueError
    assert str(shipped.value) == "A pair without a joint observation has no pair sums"

    with pytest.raises(ValidationError) as reference:
        _reference_validate(metrics)
    reference_text = str(reference.value)
    assert "A pair without a joint observation has no pair sums" in reference_text
    assert "Observed count exceeds eligible facts" not in reference_text


def test_two_arm_case_verdict_matches_while_the_model_aggregates() -> None:
    """Two bad pairs: the model lists both arms, the fast path names the first.

    This is the one place the two paths' messages differ in *which* arms they
    name, and it changes no verdict: both refuse. The fast path stops at the first
    offending pair it meets, as it must without constructing a model; the model
    collects one error per pair. Recorded here so the divergence cannot drift
    silently.
    """
    metrics = _metrics(
        _coverage(
            pairs={
                PAIR: {"raw_sum": 1.0},
                "SalesRtgPerSum__StandSalesRtgPerSum": {
                    "joint_observed": 1,
                    "raw_sum": 1.0,
                },
            }
        )
    )
    with pytest.raises(ValueError) as shipped:
        validate_additive_metrics(metrics)
    assert type(shipped.value) is ValueError
    assert str(shipped.value) == "A pair without a joint observation has no pair sums"

    with pytest.raises(ValidationError) as reference:
        _reference_validate(metrics)
    reference_text = str(reference.value)
    assert "A pair without a joint observation has no pair sums" in reference_text
    assert "A jointly observed pair states both of its sums" in reference_text
