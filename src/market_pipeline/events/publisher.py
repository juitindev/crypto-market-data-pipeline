import asyncio
import logging
from collections import defaultdict
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)

EventHandler = Callable[[Any], Awaitable[None]]


class EventBus:
    """In-process async pub-sub. WS clients publish; downstream consumers subscribe.

    Decoupled by design: the WS adapter does not call into strategy code directly.
    Consumers can be: a logger, a CSV writer, a feature pipeline, or — in private
    forks — a trading engine.
    """

    def __init__(self) -> None:
        self._handlers: dict[str, list[EventHandler]] = defaultdict(list)
        self._queues: dict[str, asyncio.Queue] = {}

    def subscribe(self, topic: str, handler: EventHandler) -> None:
        self._handlers[topic].append(handler)

    def queue(self, topic: str, maxsize: int = 1000) -> asyncio.Queue:
        """Pull-style alternative: get an asyncio.Queue for this topic."""
        if topic not in self._queues:
            self._queues[topic] = asyncio.Queue(maxsize=maxsize)
        return self._queues[topic]

    async def publish(self, topic: str, event: Any) -> None:
        # Snapshot the handler list: an awaiting handler may yield control,
        # during which another coroutine could subscribe/unsubscribe and
        # mutate the underlying list mid-iteration.
        for handler in list(self._handlers.get(topic, [])):
            try:
                await handler(event)
            except Exception:
                logger.exception("handler failed for topic=%s", topic)
        if topic in self._queues:
            q = self._queues[topic]
            if q.full():
                _ = q.get_nowait()  # drop oldest
            q.put_nowait(event)
