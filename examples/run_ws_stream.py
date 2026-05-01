"""Live WebSocket demo: connect to Binance public streams and print events.

By default subscribes to the all-symbol forced-liquidation stream. Pass
symbols on the command line to also receive aggTrade events for each:

    python examples/run_ws_stream.py
    python examples/run_ws_stream.py BTCUSDT ETHUSDT

Press Ctrl+C to stop.
"""
import argparse
import asyncio
import logging
import sys

from market_pipeline.adapters.binance_ws import BinancePublicWS
from market_pipeline.events.publisher import EventBus
from market_pipeline.schemas import Liquidation, Trade


async def on_liquidation(liq: Liquidation) -> None:
    print(
        f"LIQ  {liq.timestamp.isoformat()}  "
        f"{liq.symbol:<14} {liq.side.value:<4} "
        f"qty={liq.quantity}  px={liq.price}  notional={liq.notional_usd:,.0f}"
    )


async def on_trade(t: Trade) -> None:
    print(
        f"TRD  {t.timestamp.isoformat()}  "
        f"{t.symbol:<14} {t.side.value:<4} "
        f"qty={t.quantity}  px={t.price}"
    )


async def main(symbols: list[str]) -> None:
    bus = EventBus()
    bus.subscribe("liquidation", on_liquidation)
    bus.subscribe("trade", on_trade)

    streams = ["!forceOrder@arr"]
    for sym in symbols:
        streams.append(f"{sym.lower()}@aggTrade")

    ws = BinancePublicWS(bus, streams=streams)

    print(f"Subscribing to: {streams}")
    print("Press Ctrl+C to stop.\n")

    await ws.run()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s | %(message)s",
    )

    p = argparse.ArgumentParser(description="WebSocket stream demo")
    p.add_argument("symbols", nargs="*",
                   help="optional symbols (Binance form, e.g. BTCUSDT) to subscribe to aggTrade for")
    args = p.parse_args()

    try:
        asyncio.run(main(args.symbols))
    except KeyboardInterrupt:
        print("\nshutdown")
        sys.exit(0)
