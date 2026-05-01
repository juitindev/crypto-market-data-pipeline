"""EventBus tests — subscribe/publish, queue-pull, drop-oldest, snapshot iteration."""
import asyncio

from market_pipeline.events.publisher import EventBus


async def test_subscribe_and_publish_invokes_handler():
    bus = EventBus()
    received = []

    async def handler(ev):
        received.append(ev)

    bus.subscribe("trade", handler)
    await bus.publish("trade", {"id": 1})
    await bus.publish("trade", {"id": 2})

    assert received == [{"id": 1}, {"id": 2}]


async def test_publish_with_no_subscribers_does_not_raise():
    bus = EventBus()
    # Should be a no-op.
    await bus.publish("nobody-listening", "hello")


async def test_queue_pull_pattern():
    bus = EventBus()
    q = bus.queue("trade", maxsize=10)

    await bus.publish("trade", "a")
    await bus.publish("trade", "b")

    assert q.qsize() == 2
    assert q.get_nowait() == "a"
    assert q.get_nowait() == "b"


async def test_queue_drops_oldest_when_full():
    bus = EventBus()
    q = bus.queue("trade", maxsize=2)

    await bus.publish("trade", "a")
    await bus.publish("trade", "b")
    await bus.publish("trade", "c")  # 'a' should be evicted

    assert q.qsize() == 2
    items = [q.get_nowait() for _ in range(2)]
    assert items == ["b", "c"]


async def test_handler_exception_isolated_from_other_handlers():
    bus = EventBus()
    received = []

    async def bad(ev):
        raise RuntimeError("boom")

    async def good(ev):
        received.append(ev)

    bus.subscribe("trade", bad)
    bus.subscribe("trade", good)

    # Should not propagate the exception.
    await bus.publish("trade", "x")
    assert received == ["x"]


async def test_subscribe_during_publish_uses_snapshot():
    """Race-condition fix from Phase 2.5: handler list is snapshotted per publish.

    A handler that subscribes a new handler during iteration must NOT cause that
    new handler to fire for the in-flight event.
    """
    bus = EventBus()
    received = []
    inserted_once = False

    async def handler_b(ev):
        received.append(("b", ev))

    async def handler_a(ev):
        nonlocal inserted_once
        received.append(("a", ev))
        if not inserted_once:
            bus.subscribe("trade", handler_b)
            inserted_once = True

    bus.subscribe("trade", handler_a)

    # First publish: only handler_a in the snapshot. handler_b is added during
    # handler_a's await but must NOT fire for this event.
    await bus.publish("trade", "event1")
    assert received == [("a", "event1")]

    # Second publish: snapshot now includes both.
    await bus.publish("trade", "event2")
    assert ("a", "event2") in received
    assert ("b", "event2") in received


async def test_topics_are_independent():
    bus = EventBus()
    trade_received = []
    liq_received = []

    async def t_handler(ev):
        trade_received.append(ev)

    async def l_handler(ev):
        liq_received.append(ev)

    bus.subscribe("trade", t_handler)
    bus.subscribe("liquidation", l_handler)

    await bus.publish("trade", "T1")
    await bus.publish("liquidation", "L1")
    await bus.publish("trade", "T2")

    assert trade_received == ["T1", "T2"]
    assert liq_received == ["L1"]


async def test_queue_returns_same_instance_for_same_topic():
    bus = EventBus()
    q1 = bus.queue("trade")
    q2 = bus.queue("trade")
    assert q1 is q2


async def test_concurrent_publishers():
    """Two coroutines publishing on the same topic should both deliver events."""
    bus = EventBus()
    received = []

    async def handler(ev):
        # Yield to give the other publisher a chance to interleave.
        await asyncio.sleep(0)
        received.append(ev)

    bus.subscribe("trade", handler)

    await asyncio.gather(
        bus.publish("trade", 1),
        bus.publish("trade", 2),
        bus.publish("trade", 3),
    )

    assert sorted(received) == [1, 2, 3]
