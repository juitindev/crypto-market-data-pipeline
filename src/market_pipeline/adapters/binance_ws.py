"""
=============================================================================
Module: adapters/binance_ws.py
Public WebSocket client for Binance USD-M Futures market data.

Streams:
  - !forceOrder@arr           → Liquidation events
  - <symbol>@aggTrade         → Trade events

Publishes parsed Pydantic models onto an EventBus. Strictly ingestion —
no strategy callbacks, no account/private streams, no order management.
=============================================================================
"""
import asyncio
import json
import logging
from typing import Literal

import aiohttp

from market_pipeline.events.publisher import EventBus
from market_pipeline.schemas import Liquidation, Trade

logger = logging.getLogger(__name__)

WS_BASE = {
    "mainnet": "wss://fstream.binance.com",
    "testnet": "wss://stream.binancefuture.com",
}


class BinancePublicWS:
    """Public Binance Futures WebSocket client.

    Default subscribes to the all-symbol forced-liquidation stream.
    Extend ``streams`` with ``"<symbol>@aggTrade"`` entries to also
    receive aggregated public trades.

    Topics published on the bus:
      - ``"liquidation"`` → Liquidation
      - ``"trade"``       → Trade
    """

    def __init__(
        self,
        bus: EventBus,
        network: Literal["mainnet", "testnet"] = "mainnet",
        streams: list[str] | None = None,
        heartbeat: float = 30.0,
        reconnect_delay: float = 5.0,
    ) -> None:
        self.bus = bus
        self.network = network
        self.streams = streams or ["!forceOrder@arr"]
        self.heartbeat = heartbeat
        self.reconnect_delay = reconnect_delay
        self._active = False

    @property
    def url(self) -> str:
        path = "/".join(self.streams)
        return f"{WS_BASE[self.network]}/ws/{path}"

    async def run(self) -> None:
        """Run the WS read loop until ``stop()`` is called.

        Reconnects with a fixed delay on connection drop. Exceptions inside
        message dispatch are isolated so a malformed payload cannot kill
        the loop.
        """
        self._active = True
        logger.info("BinancePublicWS connecting | url=%s", self.url)
        while self._active:
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.ws_connect(self.url, heartbeat=self.heartbeat) as ws:
                        async for msg in ws:
                            if msg.type == aiohttp.WSMsgType.TEXT:
                                try:
                                    await self._dispatch(json.loads(msg.data))
                                except Exception:
                                    logger.exception("dispatch error")
                            elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                                break
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.warning("WS error: %s — reconnecting in %ss", e, self.reconnect_delay)
                await asyncio.sleep(self.reconnect_delay)

    async def _dispatch(self, data: dict) -> None:
        event_type = data.get("e")
        if event_type == "forceOrder":
            liq = Liquidation.from_binance_force_order(data)
            await self.bus.publish("liquidation", liq)
        elif event_type == "aggTrade":
            trade = Trade.from_binance_aggtrade(data)
            await self.bus.publish("trade", trade)

    def stop(self) -> None:
        self._active = False
