"""The pubsub library: a message reaches the subscribers in the process at once, and, with Redis,
the other processes (docs/libraries.md#pubsub)."""

from __future__ import annotations

import asyncio
import functools
import gc
import json
import sys
import types

import pytest

from owpp.lib import plugin_publish, plugin_subscribe


class FakeBus:
    """What Redis does for pubsub: each client's pubsub gets what any client publishes."""

    def __init__(self):
        self.subscribers: dict[str, list[asyncio.Queue]] = {}
        self.fail_publish = False

    def client(self):
        return FakeRedis(self)


class FakeRedis:
    def __init__(self, bus: FakeBus):
        self.bus = bus

    async def publish(self, channel, data):
        if self.bus.fail_publish:
            raise ConnectionError("down")
        for queue in self.bus.subscribers.get(channel, ()):
            queue.put_nowait({"type": "message", "channel": channel, "data": data})

    def pubsub(self):
        return FakePubSub(self.bus)


class FakePubSub:
    def __init__(self, bus: FakeBus):
        self.bus, self.queue, self.channel = bus, asyncio.Queue(), None

    async def subscribe(self, channel):
        self.channel = channel
        self.bus.subscribers.setdefault(channel, []).append(self.queue)
        self.queue.put_nowait({"type": "subscribe", "data": 1})

    async def listen(self):
        while True:
            yield await self.queue.get()

    async def aclose(self):
        if self.channel:
            self.bus.subscribers[self.channel].remove(self.queue)


def arun(test):
    """Run an async test on its own event loop (the suite has no async plugin)."""

    @functools.wraps(test)
    def run(*args, **kwargs):
        return asyncio.run(test(*args, **kwargs))

    return run


@pytest.fixture(autouse=True)
def fresh_state():
    sys.modules.pop("_plugin_pubsub", None)
    yield
    sys.modules.pop("_plugin_pubsub", None)


@pytest.fixture
def redis(monkeypatch):
    bus = FakeBus()
    app = types.SimpleNamespace(state=types.SimpleNamespace(redis=bus.client()))
    monkeypatch.setitem(sys.modules, "open_webui.main", types.SimpleNamespace(app=app))
    return bus


async def first(subscription, timeout=1):
    return await asyncio.wait_for(anext(subscription), timeout)


async def settle():
    for _ in range(5):
        await asyncio.sleep(0)


@arun
async def test_a_subscriber_in_the_process_gets_the_message():
    sub = plugin_subscribe("demo")
    waiting = asyncio.create_task(first(sub))
    await settle()
    await plugin_publish("demo", {"version": 3})
    assert await waiting == {"version": 3}
    await sub.aclose()


@arun
async def test_every_subscriber_gets_its_own_copy():
    one, two = plugin_subscribe("demo"), plugin_subscribe("demo")
    waits = [asyncio.create_task(first(s)) for s in (one, two)]
    await settle()
    await plugin_publish("demo", {"list": [1]})
    got = await asyncio.gather(*waits)
    got[0]["list"].append(2)
    assert got[1] == {"list": [1]}
    await one.aclose()
    await two.aclose()


@arun
async def test_other_channels_get_nothing():
    sub = plugin_subscribe("demo")
    waiting = asyncio.create_task(first(sub, timeout=0.05))
    await settle()
    await plugin_publish("other", 1)
    with pytest.raises(TimeoutError):
        await waiting
    await sub.aclose()


@arun
async def test_a_timeout_yields_none_for_a_heartbeat():
    sub = plugin_subscribe("demo", timeout=0.01)
    assert await first(sub) is None
    await sub.aclose()


@arun
async def test_leaving_ends_the_subscription():
    sub = plugin_subscribe("demo")
    waiting = asyncio.create_task(first(sub))
    await settle()
    await plugin_publish("demo", 1)
    await waiting
    await sub.aclose()
    assert "demo" not in sys.modules["_plugin_pubsub"].queues


@arun
async def test_a_slow_subscriber_loses_the_oldest_and_never_blocks_the_publisher():
    sub = plugin_subscribe("demo")
    waiting = asyncio.create_task(first(sub))
    await settle()
    for n in range(250):
        await plugin_publish("demo", n)
    assert await waiting == 150
    await sub.aclose()


@pytest.mark.parametrize("channel", ["", None, 5, "x" * 201])
@arun
async def test_a_bad_channel_is_refused(channel):
    with pytest.raises(ValueError, match="channel"):
        await plugin_publish(channel, 1)


@arun
async def test_a_payload_that_is_not_json_is_refused():
    with pytest.raises(TypeError):
        await plugin_publish("demo", object())


@arun
async def test_with_redis_a_message_from_another_process_arrives(redis):
    sub = plugin_subscribe("demo")
    waiting = asyncio.create_task(first(sub))
    await settle()
    envelope = {"origin": "another-process", "payload": json.dumps({"version": 9})}
    await redis.client().publish("plugin:demo", json.dumps(envelope))
    assert await waiting == {"version": 9}
    await sub.aclose()


@arun
async def test_with_redis_a_publish_reaches_redis_and_a_subscriber_only_once(redis):
    sub = plugin_subscribe("demo")
    waiting = asyncio.create_task(first(sub))
    await settle()
    watcher = redis.client().pubsub()
    await watcher.subscribe("plugin:demo")
    await plugin_publish("demo", "once")
    assert await waiting == "once"
    await settle()
    seen = [m for m in _drain(watcher.queue) if m["type"] == "message"]
    assert len(seen) == 1
    # The listener of this process ignores its own message, so the subscriber gets no second one.
    assert await _nothing_more(sub)
    await sub.aclose()


def _drain(queue):
    items = []
    while not queue.empty():
        items.append(queue.get_nowait())
    return items


async def _nothing_more(sub):
    try:
        await first(sub, timeout=0.05)
    except TimeoutError:
        return True
    return False


@arun
async def test_a_redis_failure_is_logged_and_the_process_still_gets_the_message(redis, caplog):
    sub = plugin_subscribe("demo")
    waiting = asyncio.create_task(first(sub))
    await settle()
    redis.fail_publish = True
    await plugin_publish("demo", "kept")
    assert await waiting == "kept"
    assert "Redis publish failed" in caplog.text
    await sub.aclose()


@arun
async def test_the_redis_listener_stops_with_the_last_subscriber(redis):
    sub = plugin_subscribe("demo")
    waiting = asyncio.create_task(first(sub))
    await settle()
    assert "demo" in sys.modules["_plugin_pubsub"].listeners
    listener = sys.modules["_plugin_pubsub"].listeners["demo"]
    await plugin_publish("demo", 1)
    await waiting
    await sub.aclose()
    await settle()
    assert listener.cancelled() or listener.done()
    assert sys.modules["_plugin_pubsub"].listeners == {}


@arun
async def test_a_subscription_listens_from_the_call_not_from_the_first_read():
    sub = plugin_subscribe("demo")
    await plugin_publish("demo", "early")
    assert await first(sub) == "early"
    await sub.aclose()


@arun
async def test_async_with_ends_the_subscription():
    async with plugin_subscribe("demo") as notices:
        assert "demo" in sys.modules["_plugin_pubsub"].queues
        await plugin_publish("demo", 1)
        assert await first(notices) == 1
    assert "demo" not in sys.modules["_plugin_pubsub"].queues


@arun
async def test_a_closed_subscription_stops_iterating_and_closing_twice_is_fine():
    sub = plugin_subscribe("demo")
    await sub.aclose()
    await sub.aclose()
    with pytest.raises(StopAsyncIteration):
        await anext(sub)


@arun
async def test_a_subscription_that_is_dropped_leaves_the_channel():
    plugin_subscribe("demo")  # never read, never closed
    gc.collect()
    assert "demo" not in sys.modules["_plugin_pubsub"].queues
