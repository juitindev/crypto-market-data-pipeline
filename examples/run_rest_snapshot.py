"""Fetch a kline series and an order-book snapshot for a single symbol.

Usage:
    python examples/run_rest_snapshot.py BTC/USDT 1h 100
    python examples/run_rest_snapshot.py ETH/USDT 4h
    python examples/run_rest_snapshot.py SOL/USDT
"""
import argparse
import asyncio
import logging

from market_pipeline.adapters.binance_rest import BinanceRestAdapter


async def main(symbol: str, timeframe: str, limit: int) -> None:
    adapter = BinanceRestAdapter()

    klines, book = await asyncio.gather(
        adapter.fetch_klines(symbol, timeframe=timeframe, limit=limit),
        adapter.fetch_order_book(symbol, limit=20),
    )

    if klines:
        latest = klines[-1]
        print(f"\n{symbol} — latest {timeframe} kline:")
        print(f"  time:   {latest.open_time.isoformat()}")
        print(f"  open:   {latest.open}")
        print(f"  high:   {latest.high}")
        print(f"  low:    {latest.low}")
        print(f"  close:  {latest.close}")
        print(f"  volume: {latest.volume}")
        print(f"  trades: {latest.trades}")
        print(f"\nFetched {len(klines)} klines total.")
    else:
        print(f"No klines returned for {symbol}.")

    print(f"\n{symbol} — order book:")
    print(f"  best bid:  {book.best_bid}")
    print(f"  best ask:  {book.best_ask}")
    print(f"  spread:    {book.spread}")
    print(f"  depth:     {len(book.bids)} bids, {len(book.asks)} asks")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s | %(message)s")

    p = argparse.ArgumentParser(description="REST snapshot demo")
    p.add_argument("symbol", help="canonical symbol, e.g. BTC/USDT")
    p.add_argument("timeframe", nargs="?", default="1h",
                   help="kline timeframe (default: 1h)")
    p.add_argument("limit", nargs="?", type=int, default=100,
                   help="kline limit (default: 100)")
    args = p.parse_args()

    asyncio.run(main(args.symbol, args.timeframe, args.limit))
