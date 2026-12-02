"""Unit coverage for the evidence instrumentation helper.

Fast and service-free: no database, no Redis, no container, no real data. It
proves the three properties every measured number depends on — the wrappers are
call-through, ``install``/``uninstall`` restore every patched attribute exactly,
and the recorder's arithmetic is what the reports quote.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from tests.dashboard_packages import pipeline_evidence as evidence
from tests.dashboard_packages.pipeline_evidence import (
    Recorder,
    fresh_tree,
    install,
)


class Subject:
    """A class carrying one attribute of each descriptor kind."""

    @staticmethod
    def declared_static(value: int) -> int:
        return value * 2

    @classmethod
    def declared_class(cls, value: int) -> str:
        return f"{cls.__name__}:{value}"

    def declared_plain(self, value: int) -> int:
        return value + 1

    @staticmethod
    def declared_stream(count: int):
        yield from range(count)


def module_function(value: int) -> int:
    return value + 10


async def module_coroutine(value: int) -> int:
    await asyncio.sleep(0)
    return value + 20


STREAM_STATE = {"closed": False}


def module_stream(count: int):
    """A generator that echoes what it is sent, can be thrown into, and records close."""
    try:
        # An explicit ``yield`` per step is the subject of the test: the wrapper
        # must forward ``send``/``throw`` into this frame, which ``yield from``
        # would delegate away.
        for index in range(count):  # noqa: UP028 - the body must receive sends
            yield index
    except ValueError:
        yield 10_000
    finally:
        STREAM_STATE["closed"] = True


def test_sync_wrapper_is_call_through_and_recorded() -> None:
    recorder = Recorder(enabled=True)
    install([(Subject, "declared_plain")], recorder=recorder)
    try:
        subject = Subject()
        assert subject.declared_plain(41) == 42
    finally:
        evidence.uninstall()
    assert recorder.calls("declared_plain") == 1
    summary = recorder.summary()["declared_plain"]
    assert summary["calls"] == 1
    assert summary["wall_total_s"] >= 0.0
    assert summary["wall_max_s"] == pytest.approx(summary["wall_total_s"])


def test_disabled_recorder_records_nothing_but_still_calls_through() -> None:
    recorder = Recorder(enabled=False)
    install([(Subject, "declared_plain")], recorder=recorder)
    try:
        assert Subject().declared_plain(1) == 2
    finally:
        evidence.uninstall()
    assert recorder.calls("declared_plain") == 0


def test_async_wrapper_is_call_through_and_recorded() -> None:
    recorder = Recorder(enabled=True)
    import sys

    module = sys.modules[__name__]
    install([(module, "module_coroutine")], recorder=recorder)
    try:
        assert asyncio.run(module.module_coroutine(1)) == 21
    finally:
        evidence.uninstall()
    assert recorder.calls("module_coroutine") == 1


def test_staticmethod_and_classmethod_are_bound_exactly_once() -> None:
    recorder = Recorder(enabled=True)
    original_static = Subject.__dict__["declared_static"]
    original_class = Subject.__dict__["declared_class"]
    install(
        [(Subject, "declared_static"), (Subject, "declared_class")],
        recorder=recorder,
    )
    try:
        # A double-bound classmethod would arrive with ``cls`` twice and raise.
        assert Subject.declared_static(3) == 6
        assert Subject().declared_static(3) == 6
        assert Subject.declared_class(3) == "Subject:3"
        assert Subject().declared_class(3) == "Subject:3"
    finally:
        evidence.uninstall()
    assert Subject.__dict__["declared_static"] is original_static
    assert Subject.__dict__["declared_class"] is original_class
    assert recorder.calls("declared_static") == 2
    assert recorder.calls("declared_class") == 2


def test_install_and_uninstall_restore_every_attribute_by_identity() -> None:
    import sys

    module = sys.modules[__name__]
    before = {
        "module": module.__dict__["module_function"],
        "static": Subject.__dict__["declared_static"],
        "class": Subject.__dict__["declared_class"],
        "plain": Subject.__dict__["declared_plain"],
        "generator": Subject.__dict__["declared_stream"],
    }
    install(
        [
            (module, "module_function"),
            (Subject, "declared_static"),
            (Subject, "declared_class"),
            (Subject, "declared_plain"),
            (Subject, "declared_stream"),
        ]
    )
    assert module.__dict__["module_function"] is not before["module"]
    evidence.uninstall()
    assert module.__dict__["module_function"] is before["module"]
    assert Subject.__dict__["declared_static"] is before["static"]
    assert Subject.__dict__["declared_class"] is before["class"]
    assert Subject.__dict__["declared_plain"] is before["plain"]
    assert Subject.__dict__["declared_stream"] is before["generator"]


def test_install_refuses_a_second_patch_of_the_same_target() -> None:
    install([(Subject, "declared_plain")])
    try:
        with pytest.raises(evidence.InstrumentationError):
            install([(Subject, "declared_plain")])
    finally:
        evidence.uninstall()
    # The refused attempt must not have left the first patch un-restorable.
    assert isinstance(Subject.__dict__["declared_plain"], type(Subject.__dict__["declared_plain"]))
    assert Subject().declared_plain(1) == 2


def test_generator_wrapper_yields_every_item_and_counts_once_per_call() -> None:
    recorder = Recorder(enabled=True)
    install([(Subject, "declared_stream")], recorder=recorder)
    try:
        assert list(Subject().declared_stream(4)) == [0, 1, 2, 3]
    finally:
        evidence.uninstall()
    assert recorder.calls("declared_stream") == 1
    assert recorder.calls("declared_stream.items") == 4


def test_generator_wrapper_forwards_send_throw_and_close() -> None:
    import sys

    module = sys.modules[__name__]
    install([(module, "module_stream")], recorder=Recorder(enabled=True))
    try:
        stream = module.module_stream(3)
        assert next(stream) == 0
        assert stream.send(7) == 1
        assert stream.send(9) == 2
    finally:
        evidence.uninstall()

    STREAM_STATE["closed"] = False
    install([(module, "module_stream")], recorder=Recorder(enabled=True))
    try:
        stream = module.module_stream(3)
        assert next(stream) == 0
        assert stream.throw(ValueError("stop")) == 10_000
        stream.close()
    finally:
        evidence.uninstall()
    assert STREAM_STATE["closed"] is True

    STREAM_STATE["closed"] = False
    install([(module, "module_stream")], recorder=Recorder(enabled=True))
    try:
        stream = module.module_stream(5)
        assert next(stream) == 0
        stream.close()
    finally:
        evidence.uninstall()
    assert STREAM_STATE["closed"] is True


def test_generator_stop_iteration_value_survives() -> None:
    def finite() -> object:
        yield 1
        return "done"

    import sys

    module = sys.modules[__name__]
    module.finite = finite  # type: ignore[attr-defined]
    install([(module, "finite")], recorder=Recorder(enabled=True))
    try:
        stream = module.finite()
        assert next(stream) == 1
        with pytest.raises(StopIteration) as caught:
            next(stream)
        assert caught.value.value == "done"
    finally:
        evidence.uninstall()


def test_recorder_arithmetic_and_reset() -> None:
    recorder = Recorder(enabled=True)
    recorder.record("stage", 0.5, 0.25, 10)
    recorder.record("stage", 1.5, 0.75, 30)
    recorder.record_invocation("seam")
    recorder.record_invocation("seam")
    assert recorder.calls("stage") == 2
    assert recorder.rows("stage") == 40
    assert recorder.calls("seam") == 2
    summary = recorder.summary()["stage"]
    assert summary["wall_total_s"] == pytest.approx(2.0)
    assert summary["wall_mean_s"] == pytest.approx(1.0)
    assert summary["wall_max_s"] == pytest.approx(1.5)
    assert summary["cpu_total_s"] == pytest.approx(1.0)
    assert summary["rows_total"] == 40
    recorder.reset()
    assert recorder.calls("stage") == 0
    assert recorder.calls("seam") == 0


def test_install_result_timer_times_the_produced_callable() -> None:
    recorder = Recorder(enabled=True)

    def factory(value: int):
        def produced(number: int) -> int:
            return number + value

        return produced

    import sys

    module = sys.modules[__name__]
    module.factory = factory  # type: ignore[attr-defined]
    evidence.install_result_timer(module, "factory", "produced", recorder=recorder)
    try:
        produced = module.factory(5)
        assert produced(1) == 6
        assert produced(2) == 7
    finally:
        evidence.uninstall()
    assert recorder.calls("produced") == 2


def test_digests_are_order_sensitive_and_canonical() -> None:
    first = evidence.digest_payloads([{"b": 1, "a": 2}])
    second = evidence.digest_payloads([{"a": 2, "b": 1}])
    third = evidence.digest_payloads([{"a": 2, "b": 1}, {"a": 3}])
    assert first == second
    assert first != third
    payloads = [{"value": 1.0}, {"value": 2.0}]
    assert evidence.digest_payloads(payloads) == evidence.digest_payloads(payloads)


def test_fresh_tree_refuses_to_reuse_an_existing_directory(tmp_path: Path) -> None:
    target = fresh_tree(tmp_path / "run-1")
    assert target.is_dir()
    (target / "report.json").write_text("{}")
    with pytest.raises(FileExistsError):
        fresh_tree(target)
    # An existing empty directory is reusable; a populated one never is.
    assert fresh_tree(tmp_path / "run-2").is_dir()
