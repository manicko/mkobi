"""The additive coverage contract, enforced once and through the model.

`validate_additive_metrics` validates through `AggregateCoverage.model_validate`,
and the two invariants that every caller shares are the module-level functions
`enforce_population_invariants` and `enforce_pair_sum_parity`, which the model
validators delegate to. These tests pin the six arms, the boundaries that must
stay accepted, the structural refusals the model owns, and direct invocation of
the two shared functions over plain data.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from mkobi.models import ingestion_batch as contract
from mkobi.models.ingestion_batch import (
    COVERAGE_KEY,
    AggregateCoverage,
    PairObservation,
    enforce_pair_sum_parity,
    enforce_population_invariants,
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


REFUSALS = [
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
        ValueError,
        "carries a value with zero observations",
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
        ValueError,
        "carries observations but no value",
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
        ValidationError,
        "Observed count exceeds eligible facts",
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
        ValidationError,
        "A joint pair count exceeds its measure observation count",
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
        ValidationError,
        "A joint pair count exceeds its measure observation count",
    ),
    (
        "arm 5: a pair sum without a joint observation",
        _metrics(_coverage(pairs={PAIR: {"raw_sum": 1.0}})),
        ValidationError,
        "A pair without a joint observation has no pair sums",
    ),
    (
        "arm 5: a zero joint count with sums",
        _metrics(
            _coverage(
                pairs={PAIR: {"joint_observed": 0, "raw_sum": 1.0, "standard_sum": 1.0}}
            )
        ),
        ValidationError,
        "A pair without a joint observation has no pair sums",
    ),
    (
        "arm 6: a jointly observed pair missing a sum",
        _metrics(_coverage(pairs={PAIR: {"joint_observed": 1, "raw_sum": 1.0}})),
        ValidationError,
        "A jointly observed pair states both of its sums",
    ),
]


@pytest.mark.parametrize(
    ("label", "metrics", "error", "sentence"),
    REFUSALS,
    ids=[case[0] for case in REFUSALS],
)
def test_the_six_arms_refuse_with_the_model_class_and_sentence(
    label: str, metrics: dict[str, Any], error: type[Exception], sentence: str
) -> None:
    """Every arm refuses through the model, with the class and sentence it owns."""
    with pytest.raises(error, match=sentence) as raised:
        validate_additive_metrics(metrics)
    assert sentence in str(raised.value), label


ACCEPTED = [
    ("consistent coverage", _metrics(_coverage())),
    ("legacy row without coverage", _metrics(with_coverage=False)),
    (
        "joint equals its marginal and the population",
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
    ),
    (
        "negated pair sums",
        _metrics(
            _coverage(
                pairs={
                    PAIR: {"joint_observed": 1, "raw_sum": -1.0, "standard_sum": -2.0}
                }
            )
        ),
    ),
    (
        "pair key naming no declared measure",
        _metrics(
            _coverage(
                eligible_facts=5,
                pairs={
                    "X__Y": {"joint_observed": 5, "raw_sum": 1.0, "standard_sum": 1.0}
                },
            )
        ),
    ),
    (
        "measure mapping stating only that the count is unstated",
        _metrics(
            _coverage(measures={"RtgPerSum": {}, "StandRtgPerSum": {"observed": 1}})
        ),
    ),
    ("pair mapping stating nothing", _metrics(_coverage(pairs={PAIR: {}}))),
]


@pytest.mark.parametrize(
    ("label", "metrics"), ACCEPTED, ids=[case[0] for case in ACCEPTED]
)
def test_boundaries_and_unstated_shapes_are_accepted(
    label: str, metrics: dict[str, Any]
) -> None:
    """A boundary or an unstated field withholds a comparison; it never refuses."""
    validate_additive_metrics(metrics)


STRUCTURAL_REFUSALS = [
    (
        "empty coverage object",
        _metrics({}),
        "Field required",
    ),
    (
        "extra coverage key",
        _metrics(_coverage(extra=1)),
        "Extra inputs are not permitted",
    ),
    (
        "measure value is not a mapping",
        _metrics(
            _coverage(measures={"RtgPerSum": 1, "StandRtgPerSum": {"observed": 1}})
        ),
        "Input should be a valid dictionary or instance of MeasureObservation",
    ),
    (
        "negative observed count",
        _metrics(
            _coverage(
                measures={
                    "RtgPerSum": {"observed": -1},
                    "StandRtgPerSum": {"observed": 1},
                }
            )
        ),
        "Input should be greater than or equal to 0",
    ),
    (
        "infinite sum",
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
        "Input should be a finite number",
    ),
    (
        "coverage is a list",
        _metrics([{}]),
        "Input should be a valid dictionary or instance of AggregateCoverage",
    ),
    (
        "measures is a list",
        _metrics(_coverage(measures=[])),
        "Input should be a valid dictionary",
    ),
]


@pytest.mark.parametrize(
    ("label", "metrics", "sentence"),
    STRUCTURAL_REFUSALS,
    ids=[case[0] for case in STRUCTURAL_REFUSALS],
)
def test_structural_refusals_are_the_models(
    label: str, metrics: dict[str, Any], sentence: str
) -> None:
    """Every structural defect is refused by the schema, with its own message."""
    with pytest.raises(ValidationError, match=sentence):
        validate_additive_metrics(metrics)


def test_the_store_check_validates_through_the_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`validate_additive_metrics` constructs `AggregateCoverage`; there is no other path."""
    calls: list[Any] = []
    original = AggregateCoverage.model_validate

    def spy(cls, value, *args, **kwargs):
        calls.append(value)
        return original.__func__(cls, value, *args, **kwargs)

    monkeypatch.setattr(AggregateCoverage, "model_validate", classmethod(spy))
    validate_additive_metrics(_metrics(_coverage()))
    assert len(calls) == 1


def test_the_model_validators_call_the_shared_rules(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both invariants are the module functions the validators delegate to."""
    population_calls: list[dict[str, Any]] = []
    parity_calls: list[tuple[Any, Any, Any]] = []
    original_population = contract.enforce_population_invariants
    original_parity = contract.enforce_pair_sum_parity

    def population_spy(**kwargs: Any) -> None:
        population_calls.append(kwargs)
        original_population(**kwargs)

    def parity_spy(joint_observed, raw_sum, standard_sum):
        parity_calls.append((joint_observed, raw_sum, standard_sum))
        original_parity(joint_observed, raw_sum, standard_sum)

    monkeypatch.setattr(contract, "enforce_population_invariants", population_spy)
    monkeypatch.setattr(contract, "enforce_pair_sum_parity", parity_spy)

    AggregateCoverage.model_validate(_coverage())
    assert len(population_calls) == 1
    assert len(parity_calls) == 1

    PairObservation(joint_observed=1, raw_sum=1.0, standard_sum=1.0)
    assert len(parity_calls) == 2


def test_the_population_rule_is_callable_over_plain_data() -> None:
    """The shared population rule needs no model: plain counts are enough."""
    with pytest.raises(ValueError, match="Observed count exceeds eligible facts"):
        enforce_population_invariants(eligible_facts=1, observed={"a": 2}, joints={})
    with pytest.raises(ValueError, match="Observed count exceeds eligible facts"):
        enforce_population_invariants(
            eligible_facts=1,
            observed={"a": 1},
            joints={"a__b": 2},
        )
    with pytest.raises(
        ValueError, match="A joint pair count exceeds its measure observation count"
    ):
        enforce_population_invariants(
            eligible_facts=None,
            observed={"a": 1, "b": 5},
            joints={"a__b": 2},
        )

    # Boundaries and unstated counts are accepted.
    enforce_population_invariants(
        eligible_facts=2, observed={"a": 2, "b": 2}, joints={"a__b": 2}
    )
    enforce_population_invariants(
        eligible_facts=None, observed={"a": None}, joints={"a__b": 3}
    )
    enforce_population_invariants(
        eligible_facts=1,
        observed={"a": 1},
        joints={"unknown__key": 1},
    )


def test_the_pair_sum_rule_is_callable_over_plain_data() -> None:
    """The shared pair-sum rule needs no model: plain values are enough."""
    with pytest.raises(ValueError, match="no pair sums"):
        enforce_pair_sum_parity(None, 1.0, None)
    with pytest.raises(ValueError, match="no pair sums"):
        enforce_pair_sum_parity(0, 1.0, 1.0)
    with pytest.raises(ValueError, match="states both of its sums"):
        enforce_pair_sum_parity(1, 1.0, None)

    enforce_pair_sum_parity(1, 1.0, 2.0)
    enforce_pair_sum_parity(None, None, None)
    enforce_pair_sum_parity(0, None, None)


def test_the_model_names_the_pair_arm_before_the_population_arm() -> None:
    """Nested pairs validate first, so a pair defect pre-empts the population arm."""
    document = _coverage(
        eligible_facts=1,
        measures={
            "RtgPerSum": {"observed": 2},
            "StandRtgPerSum": {"observed": 1},
        },
        pairs={PAIR: {"raw_sum": 1.0}},
    )
    with pytest.raises(ValidationError) as raised:
        AggregateCoverage.model_validate(document)
    message = str(raised.value)
    assert "A pair without a joint observation has no pair sums" in message
    assert "Observed count exceeds eligible facts" not in message


def test_the_model_aggregates_every_bad_pair() -> None:
    """Each malformed pair becomes its own entry in one validation error."""
    document = _coverage(
        pairs={
            PAIR: {"raw_sum": 1.0},
            "SalesRtgPerSum__StandSalesRtgPerSum": {
                "joint_observed": 1,
                "raw_sum": 1.0,
            },
        }
    )
    with pytest.raises(ValidationError) as raised:
        AggregateCoverage.model_validate(document)
    message = str(raised.value)
    assert "2 validation errors" in message
    assert "A pair without a joint observation has no pair sums" in message
    assert "A jointly observed pair states both of its sums" in message


def _spy_model_validate(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Count every ``AggregateCoverage.model_validate`` call through the model."""
    calls: list[Any] = []
    original = AggregateCoverage.model_validate

    def spy(cls, value, *args, **kwargs):
        calls.append(value)
        return original.__func__(cls, value, *args, **kwargs)

    monkeypatch.setattr(AggregateCoverage, "model_validate", classmethod(spy))
    return calls


def test_merge_parses_each_side_once_through_the_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public merge parses each side's coverage once and reuses it."""
    calls = _spy_model_validate(monkeypatch)
    existing = _metrics(_coverage(), {"RtgPerSum": 1.0, "StandRtgPerSum": 1.0})
    incoming = _metrics(_coverage(), {"RtgPerSum": 2.0, "StandRtgPerSum": 3.0})
    merged = contract.merge_additive_metrics(existing, incoming)
    assert len(calls) == 2
    assert merged["RtgPerSum"] == 3.0
    assert merged["StandRtgPerSum"] == 4.0
    # The merged coverage is built from the parsed models, not re-parsed.
    assert len(calls) == 2
    assert merged[COVERAGE_KEY]["measures"]["RtgPerSum"]["observed"] == 2


def test_validate_returns_the_single_coverage_it_parsed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Validation hands its parsed coverage back so a merge need not parse again."""
    calls = _spy_model_validate(monkeypatch)
    coverage = validate_additive_metrics(_metrics(_coverage()))
    assert isinstance(coverage, AggregateCoverage)
    assert coverage.eligible_facts == 2
    assert coverage.measures["RtgPerSum"].observed == 1
    assert len(calls) == 1
    assert validate_additive_metrics(_metrics(with_coverage=False)) is None
    assert len(calls) == 1


def test_merge_checks_keys_before_parsing_and_validates_existing_before_incoming(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public refusal arms keep their order while validating both sides."""
    calls = _spy_model_validate(monkeypatch)
    with pytest.raises(ValueError, match="identical measure key sets"):
        contract.merge_additive_metrics(
            _metrics(_coverage()),
            {"RtgPerSum": 1.0},
        )
    assert calls == []

    malformed_existing = _metrics(
        _coverage(
            measures={
                "RtgPerSum": {"observed": 0},
                "StandRtgPerSum": {"observed": 1},
            },
            pairs={},
        ),
        {"RtgPerSum": 1.0, "StandRtgPerSum": 1.0},
    )
    with pytest.raises(ValueError, match="carries a value with zero observations"):
        contract.merge_additive_metrics(malformed_existing, _metrics(_coverage()))
    assert len(calls) == 1

    malformed_incoming = _metrics(
        _coverage(
            measures={
                "RtgPerSum": {"observed": 0},
                "StandRtgPerSum": {"observed": 1},
            },
            pairs={},
        ),
        {"RtgPerSum": 1.0, "StandRtgPerSum": 1.0},
    )
    with pytest.raises(ValueError, match="carries a value with zero observations"):
        contract.merge_additive_metrics(_metrics(_coverage()), malformed_incoming)
    assert len(calls) == 3
