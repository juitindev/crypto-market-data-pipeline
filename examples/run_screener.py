"""Print the top-N highest-volume USDT-perpetual symbols.

Requires Redis (the screener caches results for 1h):
    docker compose up -d redis
    python examples/run_screener.py
"""
import asyncio
import logging

from market_pipeline.ingestion.screener import SymbolScreener


async def main() -> None:
    screener = SymbolScreener()
    whitelist = await screener.get_dynamic_whitelist(limit=10, sort_by="volume")

    print("\nTop 10 USDT-perpetual symbols by 24h quote volume:\n")
    for rank, symbol in enumerate(whitelist, start=1):
        print(f"  {rank:2d}. {symbol}")


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s | %(message)s",
    )
    asyncio.run(main())
