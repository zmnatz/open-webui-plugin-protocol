# Plugin pubsub library (docs/libraries.md), inserted by `include: [pubsub]`.
# Tell the open pages and streams of a plugin that something changed, at once, instead of
# making them poll. A message reaches the subscribers in this process directly. When Open-WebUI
# has Redis, it also reaches the other workers and replicas.

import asyncio as _asyncio
import json as _json
import logging as _logging
import sys as _sys
import types as _types
import uuid as _uuid

from .plugin_core import plugin_app

_pubsub_log = _logging.getLogger(__name__ + ".pubsub")

_QUEUE_SIZE = 100  # messages a slow subscriber may hold; the oldest is dropped past that


def _pubsub_state() -> _types.ModuleType:
    """State shared by every plugin's copy of this code (a function's and a tool's are separate
    modules, and Open-WebUI loads a function again after a code update): who listens to each
    channel, the Redis listener of each channel, and this process's id."""
    state = _sys.modules.get("_plugin_pubsub")
    if state is None:
        state = _types.ModuleType("_plugin_pubsub")
        state.queues, state.listeners, state.origin = {}, {}, _uuid.uuid4().hex
        _sys.modules["_plugin_pubsub"] = state
    return state


def _pubsub_channel(channel: str) -> str:
    if not isinstance(channel, str) or not channel or len(channel) > 200:
        raise ValueError("a pubsub channel must be a non-empty string of at most 200 characters")
    return channel


def _pubsub_redis():
    return getattr(getattr(plugin_app(), "state", None), "redis", None)


def _pubsub_deliver(channel: str, text: str) -> None:
    """Put the message on the queue of each subscriber of the channel in this process. A full
    queue loses its oldest message, so a slow subscriber never blocks a publisher."""
    for queue in tuple(_pubsub_state().queues.get(channel, ())):
        if queue.full():
            queue.get_nowait()
        queue.put_nowait(_json.loads(text))


async def plugin_publish(channel: str, payload) -> None:
    """Send a JSON value to every subscriber of the channel, in this process at once and, with
    Redis, in the others. It never raises for Redis: a failure is logged, and the subscribers
    in this process still get the message. The payload is a notice, not a store: keep the data in
    a database, and let a subscriber read it after a notice."""
    channel = _pubsub_channel(channel)
    text = _json.dumps(payload)
    _pubsub_deliver(channel, text)
    redis = _pubsub_redis()
    if redis is None:
        return
    try:
        await redis.publish(
            f"plugin:{channel}", _json.dumps({"origin": _pubsub_state().origin, "payload": text})
        )
    except Exception:
        _pubsub_log.warning("pubsub: Redis publish failed", exc_info=True)


async def _pubsub_listen(redis, channel: str) -> None:
    """Pass what other processes publish to the subscribers here, until cancelled. It tries
    again after a Redis failure, so an outage ends when Redis is back."""
    origin, delay = _pubsub_state().origin, 1
    while True:
        pubsub = redis.pubsub()
        try:
            await pubsub.subscribe(f"plugin:{channel}")
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                delay = 1
                data = message["data"]
                envelope = _json.loads(data.decode() if isinstance(data, bytes) else data)
                if envelope["origin"] != origin:  # this process has it already
                    _pubsub_deliver(channel, envelope["payload"])
        except _asyncio.CancelledError:
            raise
        except Exception:
            _pubsub_log.warning("pubsub: Redis listener failed, trying again", exc_info=True)
        finally:
            try:
                await pubsub.aclose()
            except Exception:
                pass
        await _asyncio.sleep(delay)
        delay = min(delay * 2, 30)


class _PubsubSubscription:
    """What plugin_subscribe returns. It listens from its creation, so a message published after
    that is not lost, whether or not the caller has started to read."""

    def __init__(self, channel: str, timeout):
        state = _pubsub_state()
        self._channel, self._timeout = channel, timeout
        self._queue = _asyncio.Queue(_QUEUE_SIZE)
        self._open = True
        state.queues.setdefault(channel, set()).add(self._queue)
        redis = _pubsub_redis()
        if redis is not None and channel not in state.listeners:
            state.listeners[channel] = _asyncio.create_task(_pubsub_listen(redis, channel))

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self._open:
            raise StopAsyncIteration
        try:
            return await _asyncio.wait_for(self._queue.get(), self._timeout)
        except TimeoutError:
            return None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        self._close()

    async def aclose(self) -> None:
        self._close()

    def __del__(self):
        self._close()

    def _close(self) -> None:
        """Stop listening, and stop the channel's Redis listener when no one else listens."""
        if not self._open:
            return
        self._open = False
        state = _pubsub_state()
        queues = state.queues.get(self._channel, set())
        queues.discard(self._queue)
        if not queues:
            state.queues.pop(self._channel, None)
            listener = state.listeners.pop(self._channel, None)
            if listener is not None:
                listener.cancel()


def plugin_subscribe(channel: str, timeout: float = None):
    """The values published to the channel from now on, as an async iterator. Call it in async
    code. It listens from the call. Leave it with `async with plugin_subscribe(...) as notices:`
    or `await notices.aclose()`; a streaming response that ends does the first for you. With
    `timeout` (seconds), the iterator yields None each time that long passes with no message: use
    it to send a heartbeat or to look at the state on your own. A message published before the
    call is lost, so read the current state after you subscribe."""
    return _PubsubSubscription(_pubsub_channel(channel), timeout)


# end plugin pubsub library
