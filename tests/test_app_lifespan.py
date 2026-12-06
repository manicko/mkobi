"""Tests for the application lifespan after the queue-worker removal.

The in-process queue worker was removed from app.py::lifespan. These tests
assert the lifespan source no longer references any task-queue symbol, that
teardown cancels only the stale-processing cleanup task, and that the orphan
reclamation is NOT run at boot - it rides the lease-guarded periodic loop
started here, so a stranded ``uploaded`` row recovers on a tick, not only on a
restart.
"""

import asyncio
import inspect
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import mkobi.app as app_module


class TestLifespanSourceHasNoQueueWorker:
    """The lifespan source carries no task-queue references."""

    def test_lifespan_source_references_no_task_queue_symbol(self):
        """No retired task-queue symbol appears in the lifespan source."""
        source = inspect.getsource(app_module.lifespan)
        for symbol in (
            "get_task_queue",
            "TaskQueue",
            "queue_worker",
            "queue_worker_task",
            "default_queue",
        ):
            assert symbol not in source, f"lifespan still references {symbol}"

    def test_module_does_not_import_task_queue(self):
        """app.py no longer imports the submission seam or a task queue factory."""
        source = inspect.getsource(app_module)
        assert "get_task_queue" not in source
        assert "from mkobi.core.task_queue import" not in source

    def test_lifespan_does_not_run_the_orphan_sweep_at_boot(self):
        """The boot path no longer runs the orphan reclamation.

        The sweep moved onto the lease-guarded periodic loop, so it must not
        appear in the lifespan body at all. This is the pin that replaced the
        former boot-only call.
        """
        source = inspect.getsource(app_module.lifespan)
        assert "mark_orphaned_uploaded_logs_failed" not in source
        assert "orphan" not in source.lower().replace("orphan reclamation", "")


class TestLifespanTeardown:
    """Teardown cancels the cleanup task and disposes the engine."""

    @pytest.mark.asyncio
    async def test_teardown_cancels_only_cleanup_task(self):
        """Lifespan teardown creates no queue-worker task and disposes the engine."""
        app = MagicMock()
        starter = MagicMock()
        starter.startup = AsyncMock()
        starter.shutdown = AsyncMock()

        # Patch site 1 of 5: the whole file pins the boot path to NOT sweep
        # orphans. It rides the periodic loop instead, so every lifespan test
        # that used to patch-and-permit the boot call now patches-and-forbids it.
        orphan_repair = AsyncMock()

        with patch.object(app_module, "DatabaseStarter", return_value=starter):
            with patch(
                "mkobi.workers.data_worker.mark_orphaned_uploaded_logs_failed",
                new=orphan_repair,
            ):
                with patch.object(
                    app_module,
                    "start_stale_processing_cleanup_task",
                    new=AsyncMock(return_value=None),
                ):
                    with patch.object(
                        app_module, "dispose_engine", new=AsyncMock()
                    ) as mock_dispose:
                        async with app_module.lifespan(app):
                            pass

        # Engine disposed exactly once on teardown; starter shut down afterwards.
        mock_dispose.assert_awaited_once()
        starter.shutdown.assert_awaited_once()
        # The boot path must not reclaim orphans any more.
        orphan_repair.assert_not_awaited()


class TestLifespanLeaseGuard:
    """The lease is elected at boot; the orphan sweep rides the periodic loop."""

    @pytest.mark.asyncio
    async def test_boot_acquires_lease_but_does_not_sweep_orphans(self):
        """A boot that wins the lease elects itself but runs no orphan sweep.

        The sweep now runs on the periodic loop; running it here as well would
        make it boot-only again for the lease-acquired path.
        """
        app = MagicMock()
        starter = MagicMock()
        starter.startup = AsyncMock()
        starter.shutdown = AsyncMock()

        # Patch site 2 of 5.
        orphan_repair = AsyncMock()
        periodic_started = AsyncMock(return_value=None)
        dispose = AsyncMock()

        with patch.object(app_module, "DatabaseStarter", return_value=starter):
            with patch.object(
                app_module, "get_async_redis_client", return_value=_FreeRedis()
            ):
                with patch(
                    "mkobi.workers.data_worker.mark_orphaned_uploaded_logs_failed",
                    new=orphan_repair,
                ):
                    with patch.object(app_module, "dispose_engine", new=dispose):
                        with patch.object(
                            app_module,
                            "start_stale_processing_cleanup_task",
                            new=periodic_started,
                        ):
                            async with app_module.lifespan(app):
                                pass

        # Boot elected the lease and started the periodic loop, but did not sweep.
        assert app.state.reconciler_status.lease_state.value == "holder"
        periodic_started.assert_called_once()
        orphan_repair.assert_not_awaited()
        dispose.assert_awaited_once()
        starter.shutdown.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_boot_completes_with_redis_down(self):
        """Redis down at boot: lifespan still starts, elects nobody, starts the loop."""
        app = MagicMock()
        starter = MagicMock()
        starter.startup = AsyncMock()
        starter.shutdown = AsyncMock()

        # Patch site 3 of 5.
        orphan_repair = AsyncMock()
        periodic_started = AsyncMock(return_value=None)
        dispose = AsyncMock()

        with patch.object(app_module, "DatabaseStarter", return_value=starter):
            with patch.object(
                app_module, "get_async_redis_client", return_value=_UnreachableRedis()
            ):
                with patch(
                    "mkobi.workers.data_worker.mark_orphaned_uploaded_logs_failed",
                    new=orphan_repair,
                ):
                    with patch.object(app_module, "dispose_engine", new=dispose):
                        with patch.object(
                            app_module,
                            "start_stale_processing_cleanup_task",
                            new=periodic_started,
                        ):
                            async with app_module.lifespan(app):
                                pass

        # Boot completed despite the unreachable lease (fail open) and still
        # started the periodic loop; teardown reached dispose_engine.
        assert app.state.reconciler_status.lease_state.value == "unprotected"
        periodic_started.assert_called_once()
        orphan_repair.assert_not_awaited()
        dispose.assert_awaited_once()
        starter.shutdown.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_boot_not_holder_still_starts_the_periodic_loop(self):
        """Reachable Redis held by another replica: this replica starts the loop.

        The loop is what re-elects later, so it must start even when this boot
        is not the holder. The skip case itself is covered at loop level in
        tests/test_data_worker.py::TestReconcilerLoop, which asserts a
        non-holder performs no sweep.
        """
        app = MagicMock()
        starter = MagicMock()
        starter.startup = AsyncMock()
        starter.shutdown = AsyncMock()

        # Patch site 4 of 5.
        orphan_repair = AsyncMock()
        periodic_started = AsyncMock(return_value=None)
        dispose = AsyncMock()

        holder_client = _HeldRedis()

        with patch.object(app_module, "DatabaseStarter", return_value=starter):
            with patch.object(
                app_module, "get_async_redis_client", return_value=holder_client
            ):
                with patch(
                    "mkobi.workers.data_worker.mark_orphaned_uploaded_logs_failed",
                    new=orphan_repair,
                ):
                    with patch.object(app_module, "dispose_engine", new=dispose):
                        with patch.object(
                            app_module,
                            "start_stale_processing_cleanup_task",
                            new=periodic_started,
                        ):
                            async with app_module.lifespan(app):
                                pass

        # The key is held by a foreign replica, so this boot is not the holder.
        assert app.state.reconciler_status.lease_state.value == "not_holder"
        periodic_started.assert_called_once()
        orphan_repair.assert_not_awaited()
        dispose.assert_awaited_once()


class TestLifespanTeardownFailIsolation:
    """One failing teardown step must not skip the remaining releases."""

    @pytest.mark.asyncio
    async def test_lease_release_failure_still_disposes_and_shuts_down(self):
        """A raising lease.release() must not skip dispose_engine or starter.shutdown.

        ``ReconcilerLease.release`` swallows its own Redis errors, so this can
        only be raised from the lease call boundary itself. The existing
        boot-time-unreachable-lease test short-circuits ``release()`` before any
        Redis call, so it does not cover this path.
        """
        app = MagicMock()
        starter = MagicMock()
        starter.startup = AsyncMock()
        starter.shutdown = AsyncMock()

        dispose = AsyncMock()
        # Patch site 5 of 5.
        orphan_repair = AsyncMock()

        with patch.object(app_module, "DatabaseStarter", return_value=starter):
            with patch.object(
                app_module, "get_async_redis_client", return_value=_UnreachableRedis()
            ):
                with patch.object(
                    app_module.ReconcilerLease,
                    "release",
                    new=AsyncMock(side_effect=RuntimeError("release blew up")),
                ):
                    with patch(
                        "mkobi.workers.data_worker.mark_orphaned_uploaded_logs_failed",
                        new=orphan_repair,
                    ):
                        with patch.object(app_module, "dispose_engine", new=dispose):
                            with patch.object(
                                app_module,
                                "start_stale_processing_cleanup_task",
                                new=AsyncMock(return_value=None),
                            ):
                                async with app_module.lifespan(app):
                                    pass

        # The release raised, yet both later releases still ran.
        dispose.assert_awaited_once()
        starter.shutdown.assert_awaited_once()
        orphan_repair.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_engine_dispose_failure_still_shuts_down_starter(self):
        """A raising dispose_engine() must not skip starter.shutdown()."""
        app = MagicMock()
        starter = MagicMock()
        starter.startup = AsyncMock()
        starter.shutdown = AsyncMock()

        with patch.object(app_module, "DatabaseStarter", return_value=starter):
            with patch.object(
                app_module, "get_async_redis_client", return_value=_UnreachableRedis()
            ):
                with patch.object(
                    app_module,
                    "dispose_engine",
                    new=AsyncMock(side_effect=RuntimeError("dispose blew up")),
                ):
                    with patch.object(
                        app_module,
                        "start_stale_processing_cleanup_task",
                        new=AsyncMock(return_value=None),
                    ):
                        async with app_module.lifespan(app):
                            pass

        starter.shutdown.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_redis_close_failure_still_shuts_down_starter(self):
        """A raising shared-Redis close must not skip starter.shutdown().

        ``close_async_redis_client`` is its own fail-isolated teardown step.
        This pins that a failure there cannot short-circuit the releases that
        follow it -- the property commit b646ef1 established for the whole
        ``finally`` block.
        """
        app = MagicMock()
        starter = MagicMock()
        starter.startup = AsyncMock()
        starter.shutdown = AsyncMock()

        redis_close = AsyncMock(side_effect=RuntimeError("redis close blew up"))
        dispose = AsyncMock()

        with patch.object(app_module, "DatabaseStarter", return_value=starter):
            with patch.object(
                app_module, "get_async_redis_client", return_value=_UnreachableRedis()
            ):
                with patch.object(app_module, "dispose_engine", new=dispose):
                    with patch.object(
                        app_module, "close_async_redis_client", new=redis_close
                    ):
                        with patch.object(
                            app_module,
                            "start_stale_processing_cleanup_task",
                            new=AsyncMock(return_value=None),
                        ):
                            async with app_module.lifespan(app):
                                pass

        # The close raised, yet dispose and the starter shutdown still ran.
        redis_close.assert_awaited_once()
        dispose.assert_awaited_once()
        starter.shutdown.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_redis_close_runs_even_when_dispose_raises(self):
        """The Redis close runs after a failing dispose_engine().

        Ordering matters: the Redis close step sits between engine disposal and
        starter shutdown, so this pins that an earlier failure does not skip it.
        """
        app = MagicMock()
        starter = MagicMock()
        starter.startup = AsyncMock()
        starter.shutdown = AsyncMock()

        redis_close = AsyncMock()

        with patch.object(app_module, "DatabaseStarter", return_value=starter):
            with patch.object(
                app_module, "get_async_redis_client", return_value=_UnreachableRedis()
            ):
                with patch.object(
                    app_module,
                    "dispose_engine",
                    new=AsyncMock(side_effect=RuntimeError("dispose blew up")),
                ):
                    with patch.object(
                        app_module, "close_async_redis_client", new=redis_close
                    ):
                        with patch.object(
                            app_module,
                            "start_stale_processing_cleanup_task",
                            new=AsyncMock(return_value=None),
                        ):
                            async with app_module.lifespan(app):
                                pass

        redis_close.assert_awaited_once()
        starter.shutdown.assert_awaited_once()


class TestStartupFailureTerminates:
    """B12: a failed startup terminates the process after teardown.

    The lifespan arms raise on a startup failure. uvicorn would otherwise
    restart the worker in-process, so the process acquires the lease, fails
    again, and loops forever without becoming healthy or reporting why. The
    terminal signal is taken *after* the fail-isolated teardown has run.
    """

    @pytest.mark.asyncio
    async def test_startup_failure_runs_teardown_then_terminates(self):
        """A raising startup() still disposes and shuts down, then terminates."""
        app = MagicMock()
        starter = MagicMock()
        starter.startup = AsyncMock(side_effect=RuntimeError("startup blew up"))
        starter.shutdown = AsyncMock()

        dispose = AsyncMock()
        terminate = MagicMock()

        with patch.object(app_module, "DatabaseStarter", return_value=starter):
            with patch.object(app_module, "dispose_engine", new=dispose):
                with patch.object(
                    app_module,
                    "start_stale_processing_cleanup_task",
                    new=AsyncMock(return_value=None),
                ):
                    with patch.object(app_module, "_terminate_process", new=terminate):
                        with pytest.raises(RuntimeError, match="startup blew up"):
                            async with app_module.lifespan(app):
                                pass

        # Teardown ran to completion, then the process was terminated once.
        dispose.assert_awaited_once()
        starter.shutdown.assert_awaited_once()
        terminate.assert_called_once_with()

    @pytest.mark.asyncio
    async def test_termination_happens_after_every_teardown_step(self):
        """A failing release step does not skip the rest before termination.

        This re-pins the ``b646ef1`` property on the startup-failure path: the
        terminal exit must not be taken before, or inside, the fail-isolated
        teardown. Ordering is asserted through a shared event list.
        """
        app = MagicMock()
        starter = MagicMock()
        starter.startup = AsyncMock(side_effect=RuntimeError("startup blew up"))
        starter.shutdown = AsyncMock()

        order: list[str] = []

        async def failing_release() -> bool:
            order.append("release")
            raise RuntimeError("release blew up")

        async def disposing() -> None:
            order.append("dispose")

        async def shutting_down() -> None:
            order.append("starter.shutdown")

        async def closing_redis() -> None:
            order.append("close_redis")

        starter.shutdown = AsyncMock(side_effect=shutting_down)

        with patch.object(app_module, "DatabaseStarter", return_value=starter):
            with patch.object(
                app_module, "get_async_redis_client", return_value=_UnreachableRedis()
            ):
                with patch.object(
                    app_module.ReconcilerLease,
                    "release",
                    new=AsyncMock(side_effect=RuntimeError("release blew up")),
                ):
                    with patch.object(app_module, "dispose_engine", new=disposing):
                        with patch.object(
                            app_module,
                            "close_async_redis_client",
                            new=closing_redis,
                        ):
                            with patch.object(
                                app_module,
                                "start_stale_processing_cleanup_task",
                                new=AsyncMock(return_value=None),
                            ):
                                with patch.object(
                                    app_module,
                                    "_terminate_process",
                                    new=lambda: order.append("terminate"),
                                ):
                                    with pytest.raises(RuntimeError):
                                        async with app_module.lifespan(app):
                                            pass

        # Every fail-isolated step ran, and termination came last.
        assert order.index("dispose") < order.index("close_redis")
        assert order.index("close_redis") < order.index("starter.shutdown")
        assert order[-1] == "terminate"

    @pytest.mark.asyncio
    async def test_slow_successful_startup_does_not_terminate(self):
        """A slow but succeeding startup reaches teardown without terminating.

        The terminal signal is gated strictly on the startup-failure arms, so a
        successful boot must fall through the normal context-manager exit even
        when startup is slow.
        """
        app = MagicMock()
        starter = MagicMock()

        async def slow_success() -> None:
            await asyncio.sleep(0)
            return None

        starter.startup = AsyncMock(side_effect=slow_success)
        starter.shutdown = AsyncMock()

        terminate = MagicMock()

        with patch.object(app_module, "DatabaseStarter", return_value=starter):
            with patch.object(
                app_module,
                "get_async_redis_client",
                return_value=_UnreachableRedis(),
            ):
                with patch.object(
                    app_module,
                    "start_stale_processing_cleanup_task",
                    new=AsyncMock(return_value=None),
                ):
                    with patch.object(app_module, "_terminate_process", new=terminate):
                        async with app_module.lifespan(app):
                            pass

        terminate.assert_not_called()
        starter.shutdown.assert_awaited_once()


class TestLeaseDoesNotCloseSharedClient:
    """The reconciler lease borrows the process-wide client; it never closes it.

    Defect this pins: ``ReconcilerLease.aclose`` closed the shared async client,
    so lifespan teardown closed it once through the lease and again through
    ``close_async_redis_client``. Worse, the lease docstring claimed ownership of
    the client, which would make a maintainer reintroduce the pooled-connection
    eviction ``app.py:456-458`` warns against. The lease now closes nothing; the
    single process-wide close step owns the resource.
    """

    @pytest.mark.asyncio
    async def test_lease_has_no_client_close_method(self):
        """The lease exposes no ``aclose`` that could close the shared client."""
        from mkobi.core.reconciler_lease import ReconcilerLease

        assert not hasattr(ReconcilerLease, "aclose")

    @pytest.mark.asyncio
    async def test_shared_client_is_closed_exactly_once_and_not_by_the_lease(self):
        """On shutdown the shared client is closed once, and not by the lease.

        The borrowed client records every ``aclose``; the process-wide close is
        counted through the patched ``close_async_redis_client``. The lease's own
        ``release`` still runs, so the lease is released without closing the
        client.
        """
        app = MagicMock()
        starter = MagicMock()
        starter.startup = AsyncMock()
        starter.shutdown = AsyncMock()

        borrowed = _AcloseRecordingRedis()
        close_calls: list[int] = []

        async def process_wide_close() -> None:
            close_calls.append(1)

        release_calls: list[int] = []

        async def counting_release(self):
            release_calls.append(1)
            return True

        with patch.object(app_module, "DatabaseStarter", return_value=starter):
            with patch.object(
                app_module, "get_async_redis_client", return_value=borrowed
            ):
                with patch.object(
                    app_module.ReconcilerLease, "release", new=counting_release
                ):
                    with patch.object(
                        app_module, "close_async_redis_client", new=process_wide_close
                    ):
                        with patch.object(
                            app_module,
                            "start_stale_processing_cleanup_task",
                            new=AsyncMock(return_value=None),
                        ):
                            async with app_module.lifespan(app):
                                pass

        assert release_calls == [1], "the lease's own release must still run"
        assert borrowed.aclose_calls == 0, "the lease must not close the shared client"
        assert close_calls == [1], "the process-wide close must run exactly once"


class TestLifespanTempPasswordStore:
    """The delegated-credential store is one per process and dies with it."""

    @pytest.mark.asyncio
    async def test_lifespan_publishes_exactly_one_store_and_disposes_it(self):
        """One store per process, exposed on application state, emptied on exit."""
        app = MagicMock()
        starter = MagicMock()
        starter.startup = AsyncMock()
        starter.shutdown = AsyncMock()

        redis = _LocatorRedisDouble()
        created: list[object] = []
        real_store = app_module.TempPasswordStore

        def counting_store(*args, **kwargs):
            instance = real_store(*args, **kwargs)
            created.append(instance)
            return instance

        with patch.object(app_module, "DatabaseStarter", return_value=starter):
            with patch.object(
                app_module, "get_async_redis_client", return_value=redis
            ):
                with patch.object(
                    app_module,
                    "TempPasswordStore",
                    new=MagicMock(side_effect=counting_store),
                ):
                    with patch.object(
                        app_module,
                        "start_stale_processing_cleanup_task",
                        new=AsyncMock(return_value=None),
                    ):
                        async with app_module.lifespan(app):
                            published = app.state.temp_password_store
                            assert published is created[0]
                            assert await published.store(
                                "lifespan_handle", "LifespanPass123"
                            )
                            assert len(published.holder) == 1

        assert len(created) == 1, "the lifespan must build exactly one store"
        assert app.state.temp_password_store is None, (
            "shutdown must dispose the published store"
        )
        assert len(created[0].holder) == 0, "no plaintext may survive the process"

    @pytest.mark.asyncio
    async def test_restart_then_fresh_issue_is_claimable(self):
        """A restart drops the plaintext; a fresh issue/claim succeeds afterwards.

        The Redis locator outlives the process, which is exactly why a handle
        delivered by a previous process reports "not found" rather than leaking
        a stale credential.
        """
        redis = _LocatorRedisDouble()
        handle = "restart_fixture_handle"

        starter = MagicMock()
        starter.startup = AsyncMock()
        starter.shutdown = AsyncMock()

        first_app = MagicMock()
        with patch.object(app_module, "DatabaseStarter", return_value=starter):
            with patch.object(
                app_module, "get_async_redis_client", return_value=redis
            ):
                with patch.object(
                    app_module,
                    "start_stale_processing_cleanup_task",
                    new=AsyncMock(return_value=None),
                ):
                    async with app_module.lifespan(first_app):
                        first_store = first_app.state.temp_password_store
                        assert await first_store.store(
                            handle, "RestartPass123"
                        ) is True

        second_app = MagicMock()
        with patch.object(app_module, "DatabaseStarter", return_value=starter):
            with patch.object(
                app_module, "get_async_redis_client", return_value=redis
            ):
                with patch.object(
                    app_module,
                    "start_stale_processing_cleanup_task",
                    new=AsyncMock(return_value=None),
                ):
                    async with app_module.lifespan(second_app):
                        second_store = second_app.state.temp_password_store
                        assert second_store is not first_store
                        assert await second_store.retrieve(handle) is None
                        assert await second_store.store(
                            handle, "FreshPass1234"
                        ) is True
                        assert await second_store.retrieve(handle) == "FreshPass1234"


class _LocatorRedisDouble:
    """Async Redis double supporting the lease commands and the locator claim."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    async def set(self, key, value, nx=False, ex=None):
        if nx and key in self.data:
            return None
        self.data[key] = value
        return True

    async def getdel(self, key):
        return self.data.pop(key, None)

    async def eval(self, *args, **kwargs):
        return 1

    async def aclose(self) -> None:
        pass


class _AcloseRecordingRedis:

    """Async Redis double that counts ``aclose`` calls, for the lease teardown."""

    def __init__(self) -> None:
        self.aclose_calls = 0

    async def set(self, *args, **kwargs):
        return True

    async def eval(self, *args, **kwargs):
        return 1

    async def get(self, *args, **kwargs):
        return None

    async def aclose(self) -> None:
        self.aclose_calls += 1


class _UnreachableRedis:
    """Async Redis double whose every command raises, modelling an outage."""

    async def set(self, *args, **kwargs):
        raise OSError("redis unavailable")

    async def eval(self, *args, **kwargs):
        raise OSError("redis unavailable")

    async def aclose(self) -> None:
        pass


class _FreeRedis:
    """Async Redis double whose key is free, so the first NX wins."""

    def __init__(self) -> None:
        self._data: dict[str, str] = {}

    async def set(self, key, value, nx=False, ex=None):
        if nx and key in self._data:
            return None
        self._data[key] = value
        return True

    async def eval(self, *args, **kwargs):
        return 1

    async def aclose(self) -> None:
        pass


class _HeldRedis:
    """Async Redis double whose key is held by another replica."""

    async def set(self, key, value, nx=False, ex=None):
        return None  # NX never wins: the key already exists.

    async def eval(self, script, numkeys, *args):
        return 0

    async def aclose(self) -> None:
        pass
