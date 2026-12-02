"""Interpreter-startup hook that activates the in-worker span probe.

Placed on ``PYTHONPATH`` in the benchmark worker service, so CPython's ``site``
module imports it during startup — before ``python -m mkobi.rq_worker_wrapper``
imports any ``mkobi`` module, and therefore before any production call site is
resolved.

Activation is deliberately gated, because the container healthcheck runs
``python -c ...`` in the same container with the same environment:

1. ``MKOBI_PROBE_DIR`` must be set (this is the inert switch: unset it and this
   file returns without importing anything);
2. ``MKOBI_PROBE_FORCE=1``, **or** one ``sys.argv`` entry contains the marker
   from ``MKOBI_PROBE_MATCH_ARGV`` (default ``rq_worker_wrapper``). The
   healthcheck's ``-c`` command does not match, so it neither installs seams nor
   writes a probe document every ten seconds.

Nothing here may break a worker: every failure is caught and reported on stderr,
and the interpreter continues unpatched.

UNVERIFIED: that no earlier ``sitecustomize``/``usercustomize`` on ``sys.path``
shadows this file inside ``mkobi/codex-review:182``. ``site`` imports the first
``sitecustomize`` it finds; a competing module would silently disable the probe.
There is no way to detect from inside this file that it was shadowed.
"""

from __future__ import annotations

import contextlib
import os
import sys

_MARKER_DEFAULT = "rq_worker_wrapper"


def _should_activate() -> bool:
    if not os.environ.get("MKOBI_PROBE_DIR"):
        return False
    if os.environ.get("MKOBI_PROBE_FORCE", "").strip() in {"1", "true", "yes", "on"}:
        return True
    # The container's main process is the measured one: it is the only process
    # that owns the job loop, and it is PID 1 under the compose command. This is
    # the gate that actually holds, because at `site` time CPython has not yet
    # handed `-m <module>` to ``sys.argv`` — the argv marker below never matched
    # a real worker start (measured: no document on a real run, while the same
    # argv forced on produced one). The healthcheck runs as a separate
    # `docker exec` process, so its pid is not 1 and it stays silent.
    if os.getpid() == 1:
        return True
    marker = os.environ.get("MKOBI_PROBE_MATCH_ARGV") or _MARKER_DEFAULT
    return any(marker in argument for argument in sys.argv)


def _activate() -> None:
    try:
        if not _should_activate():
            return
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import worker_probe  # noqa: PLC0415 - only when the probe is wanted

        worker_probe.activate()
    except BaseException as exc:  # noqa: BLE001 - startup must never fail here
        with contextlib.suppress(Exception):  # stderr unavailable
            sys.stderr.write(f"sitecustomize: worker probe disabled: {exc!r}\n")


_activate()
