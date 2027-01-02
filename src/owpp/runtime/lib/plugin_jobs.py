# Plugin jobs library (docs/libraries.md), inserted by `include: [jobs]`.
# Run work in the background and on a repeat, once across all workers and
# replicas, and stop it when the function is disabled.

import asyncio as _asyncio
import contextlib as _contextlib
import json as _json
import logging as _logging
import sys as _sys
import time as _time
import types as _types

from .plugin_core import (
    plugin_app,
    plugin_env,
    plugin_is_active,
    plugin_stored_valves,
)
from .plugin_events import PluginEvents, on
from .plugin_identity import PLUGIN_FUNCTION_ID, PLUGIN_ID

_jlog = _logging.getLogger(__name__ + ".jobs")

# {"sync_every_minutes": 60 | "${NAME:-60}", "adopt_markers": [...]}, from plugin.yaml's `jobs:`
__JOBS_DATA__ = '{"sync_every_minutes": 60}'  # for imports; the bundler drops it
_JOBS = _json.loads(__JOBS_DATA__)


def plugin_sync_markers() -> set:
    """The `managed_by` markers a sync treats as its own: this function's id, plus the markers
    of an earlier sync that plugin.yaml's `jobs: adopt_markers` names. Entries carrying one are
    replaced and pruned like the sync's own; everything else is left alone. Empty when the
    function id is unknown, so nothing can match by accident."""
    own = PLUGIN_FUNCTION_ID
    if not own:
        return set()
    return {own, *_JOBS.get("adopt_markers", [])}


def plugin_sync_minutes() -> int:
    """The default sync interval: plugin.yaml's `jobs: sync_every_minutes`, a number or a
    `${NAME:-60}` read from the container's environment. 60 when it is not a whole number."""
    minutes = plugin_env(_JOBS["sync_every_minutes"])
    if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes < 0:
        if minutes is not None:
            _jlog.warning(
                "jobs: sync_every_minutes %r is not a whole number of minutes, using 60",
                _JOBS["sync_every_minutes"],
            )
        return 60
    return minutes


def _sync_valves(base):
    """`base` (the function's own Valves class, or None) plus the valve the sync mixin
    needs, unless the function defines it itself."""
    from pydantic import BaseModel, Field, create_model

    existing = getattr(base, "model_fields", {})
    if "SYNC_INTERVAL_MINUTES" in existing:
        return base
    field = Field(
        default=plugin_sync_minutes(),
        description=(
            "Also re-sync this often, on one worker, so changes are picked up without a "
            "restart. 0 syncs only at startup, on enable and when valves change."
        ),
    )
    return create_model("Valves", __base__=base or BaseModel, SYNC_INTERVAL_MINUTES=(int, field))


def _jobs_state():
    """Survives this module being loaded again (Open-WebUI reloads functions), so a
    new load replaces the old load's loops instead of doubling them."""
    key = f"_plugin_jobs_{PLUGIN_FUNCTION_ID or __name__}"
    state = _sys.modules.get(key)
    if state is None:
        state = _types.ModuleType(key)
        state.loops, state.tasks, state.lock = {}, set(), None
        state.claims = {}  # read by owpp 0.13 and before, if an older bundle is loaded after this
        _sys.modules[key] = state
    return state


def _jobs_claims() -> dict:
    """The claims of this process, which a function and a tool with the same id share."""
    key = f"_plugin_claims_{PLUGIN_ID or __name__}"
    state = _sys.modules.get(key)
    if state is None:
        state = _types.ModuleType(key)
        state.claims = {}
        _sys.modules[key] = state
    return state.claims


def _jobs_redis():
    return getattr(getattr(plugin_app(), "state", None), "redis", None)


async def _jobs_take(key: str, ttl_seconds: float):
    """Claim `key`. Returns where the claim is, "redis" or "process", or None without it."""
    ttl = max(1, int(ttl_seconds))
    redis = _jobs_redis()
    if redis is not None:
        try:
            took = await redis.set(f"plugin:{PLUGIN_ID}:{key}", "1", nx=True, ex=ttl)
            return "redis" if took else None
        except Exception:
            _jlog.warning("jobs: Redis claim failed, using the in-process fallback", exc_info=True)
    claims, now = _jobs_claims(), _time.time()
    if claims.get(key, 0) > now:
        return None
    claims[key] = now + ttl
    return "process"


async def _jobs_release(key: str, where: str) -> None:
    """End a claim where it is. A claim made while Redis was down is in this process: the key in
    Redis can be another worker's by now."""
    if where == "process":
        _jobs_claims().pop(key, None)
        return
    try:
        await _jobs_redis().delete(f"plugin:{PLUGIN_ID}:{key}")
    except Exception:
        _jlog.debug("jobs: Redis unclaim failed", exc_info=True)


async def plugin_claim(key: str, ttl_seconds: float) -> bool:
    """True for exactly one caller across all workers within the ttl (Redis SET NX
    EX when Open-WebUI has Redis, else a per-process expiry map). The ttl doubles
    as a cooldown. A function and a tool with the same id share their claims."""
    return await _jobs_take(key, ttl_seconds) is not None


async def plugin_unclaim(key: str) -> None:
    """Undo a claim whose work never ran, so the cooldown is not burned."""
    here = _jobs_redis() is None or _jobs_claims().get(key, 0) > _time.time()
    await _jobs_release(key, "process" if here else "redis")


@_contextlib.asynccontextmanager
async def plugin_claimed(key: str, ttl_seconds: float, wait: float = 0):
    """`async with plugin_claimed("sync", 300) as mine:` holds a claim for the block, and
    undoes it at the end, also after an error. `mine` is False when another caller has the
    claim: the block runs all the same, so look at it first. With `wait`, it tries again
    for that many seconds before it gives up. Work that outlasts the ttl loses its claim:
    another caller can then get it, and the end of this block does not take it away."""
    give_up = _time.monotonic() + wait
    while True:
        expires = _time.monotonic() + max(1, int(ttl_seconds))
        where = await _jobs_take(key, ttl_seconds)
        if where or _time.monotonic() >= give_up:
            break
        await _asyncio.sleep(0.2)
    try:
        yield where is not None
    finally:
        if where and _time.monotonic() < expires:
            await _jobs_release(key, where)


async def _jobs_run(name: str, factory, on_skip=None) -> None:
    state = _jobs_state()
    if state.lock is None:
        state.lock = _asyncio.Lock()
    if state.lock.locked():
        _jlog.info("jobs: skipping %r, another job is running", name)
        if on_skip:
            on_skip()
        return
    async with state.lock:
        try:
            await factory()
        except Exception:
            _jlog.exception("jobs: %r failed", name)


def _jobs_keep(task) -> None:
    """Hold a task until it is done: the event loop itself does not."""
    tasks = _jobs_state().tasks
    tasks.add(task)
    task.add_done_callback(tasks.discard)


def plugin_spawn(name: str, factory, on_skip=None):
    """Run `factory()` (an async function) in the background, one job at a time
    per function in this process. Needs a running event loop; returns the task or
    None."""
    try:
        loop = _asyncio.get_running_loop()
    except RuntimeError:
        return None
    task = loop.create_task(_jobs_run(name, factory, on_skip))
    _jobs_keep(task)
    return task


def plugin_background(job):
    """Run the coroutine `job` in the background, beside any others: `plugin_background(work(1))`.
    It goes on when the function or tool is loaded again. Returns the task. An error is logged.
    Needs a running event loop."""
    task = _asyncio.get_running_loop().create_task(job)
    _jobs_keep(task)
    task.add_done_callback(_jobs_log_failure)
    return task


def _jobs_log_failure(task) -> None:
    error = None if task.cancelled() else task.exception()
    if error is not None:
        name = getattr(task.get_coro(), "__qualname__", task.get_name())
        _jlog.error("jobs: %r failed", name, exc_info=error)


def plugin_every(
    name: str, seconds: float, factory, first_after: float = None, every_replica: bool = False
):
    """Run `factory()` every `seconds`, on one worker per period (a claim, so extra
    workers and replicas skip), until the function is disabled or deleted (checked
    each period; a later load or enable starts it again). `every_replica` leaves out
    the claim, so each process that has this loop runs the job. Calling it again with the
    same name replaces the earlier loop, so re-running it on every load is safe.
    The claim lasts at least a second (Redis expiry is whole seconds), so a period
    shorter than that still runs at most once a second. Needs a running event
    loop; returns the task or None."""
    if seconds <= 0:
        raise ValueError("seconds must be positive")
    try:
        loop = _asyncio.get_running_loop()
    except RuntimeError:
        return None
    state = _jobs_state()
    previous = state.loops.pop(name, None)
    if previous is not None:
        previous.cancel()

    async def repeat():
        await _asyncio.sleep(seconds if first_after is None else first_after)
        while await plugin_is_active():
            if every_replica or await plugin_claim(f"every:{name}", seconds * 0.9):
                await _jobs_run(name, factory)
            await _asyncio.sleep(seconds)

    task = loop.create_task(repeat())
    state.loops[name] = task
    return task


def plugin_stop_jobs() -> None:
    """Cancel this function's repeating jobs."""
    state = _jobs_state()
    for task in list(state.loops.values()):
        task.cancel()
    state.loops.clear()


class PluginScheduledSync(PluginEvents):
    """Mixin for an Event function that repeats one job: `class Event(PluginScheduledSync)`.
    It needs `self.valves` (`self.valves = self.Valves()`) and an async `sync()`. It runs
    `sync()` on those lifecycle events and then every interval, on one worker, and stops
    when the function is disabled. It is a PluginEvents class, so `@on` handlers of your own
    work beside it.

    The `SYNC_INTERVAL_MINUTES` valve is added to the class's `Valves` for you (the default
    interval is plugin.yaml's `jobs.sync_every_minutes`); define it yourself to change its
    description or default.

    `owner` is this function's id: the marker on every entry this sync writes and the only
    thing it prunes (`plugin_sync_markers()` covers it plus any `jobs: adopt_markers`). It
    is None when the module is not a function bundle (outside Open-WebUI), so a sync that
    writes a marker stops rather than match entries with no marker.

    Override it to mark entries with something other than the function id.
    """

    @property
    def owner(self) -> str:
        return PLUGIN_FUNCTION_ID

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        cls.Valves = _sync_valves(getattr(cls, "Valves", None))

    def every_replica(self) -> bool:
        """Override to return True when `sync()` writes to the memory of its own process, so
        that each replica must run it on the interval."""
        return False

    @on("system.startup.completed", "function.enabling", "function.valves_updated", own=True)
    async def _sync_on_lifecycle(self):
        """Open-WebUI started, or this function was enabled or had its valves saved."""
        try:
            await self.sync()
        except Exception:  # its source may not be up yet: try again at the next interval
            self._schedule()
            raise
        self._schedule()

    def _schedule(self):
        minutes = int(self.valves.SYNC_INTERVAL_MINUTES or 0)
        if minutes > 0:
            plugin_every(  # replaces an earlier loop
                "sync", minutes * 60, self._scheduled, every_replica=self.every_replica()
            )
        else:
            plugin_stop_jobs()

    async def _scheduled(self):
        valves = await plugin_stored_valves(self.Valves)  # fresh: no event applied them
        self.valves = valves
        await self.sync()


# end plugin jobs library
