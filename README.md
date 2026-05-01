# crypto-market-data-pipeline

Async ingestion pipeline for Binance USD-M Futures market data, with typed
Pydantic v2 models, Redis-backed caching, REST + WebSocket clients, and a
pluggable in-process event bus.

This repository is the **public ingestion-layer extract** of a private
algorithmic trading system. All strategy, decision-engine, LLM, and
trade-execution code is intentionally absent — what remains is a clean,
production-pattern reference implementation focused on data ingestion only.

## Highlights

- **Typed end-to-end** — every WebSocket frame and REST row parses into a
  frozen Pydantic v2 model (`Kline`, `OrderBookSnapshot`, `Trade`,
  `Liquidation`). Naive datetimes rejected at the boundary; symbols
  normalized to canonical `BASE/QUOTE` form; OHLC and order-book invariants
  validated on construction.
- **Decoupled by design** — the WebSocket adapter publishes parsed events
  to an in-process `EventBus`. Consumers subscribe. The ingestion layer
  knows nothing about strategy.
- **Production-tested patterns** — graceful WebSocket reconnect, async
  rate limiter with per-platform locks, SQLite kline cache with TTL +
  UPSERT, Redis-backed symbol screener with 1h cache.
- **Public-data only** — no signed requests, no API keys required for any
  endpoint or example in this repo.

## Architecture

```
  ┌─────────────────┐  publish  ┌──────────────┐
  │ BinancePublicWS │──────────▶│              │──▶ your handler
  └─────────────────┘           │   EventBus   │──▶ TickRecorder (JSONL)
  ┌─────────────────┐  publish  │              │──▶ feature builder
  │ MarketMonitor   │──────────▶│              │──▶ trading engine (private fork)
  └─────────────────┘           └──────────────┘
       │ uses
       ▼
  ┌─────────────────┐   ┌─────────────┐   ┌──────────────┐
  │ BinanceREST     │   │ KlineCache  │   │ RedisCache   │
  │ (public-only)   │   │ (sqlite)    │   │ (whitelist,  │
  │                 │   │             │   │  vol24h)     │
  └─────────────────┘   └─────────────┘   └──────────────┘
```

## Quick start

```bash
# 1. Install
pip install -e ".[dev]"

# 2. (Optional) Redis — only needed for the screener example
docker compose up -d redis

# 3. Run the WS demo — prints liquidations as they happen
python examples/run_ws_stream.py

# 4. Snapshot 100 1h klines for BTC/USDT
python examples/run_rest_snapshot.py BTC/USDT 1h 100

# 5. List the top 10 highest-volume USDT-perpetual symbols
python examples/run_screener.py
```

## Pydantic schemas

| Model              | Source                            |
|--------------------|-----------------------------------|
| `Kline`            | REST `/fapi/v1/klines`            |
| `OrderBookSnapshot`| REST `/fapi/v1/depth`             |
| `Trade`            | WS `<symbol>@aggTrade`            |
| `Liquidation`      | WS `!forceOrder@arr`              |

All four are **frozen** (immutable), reject **extra fields**, store
prices/quantities as `Decimal` for precision, and require
**timezone-aware UTC** datetimes. Cross-field invariants are enforced:

- `Kline`: `low ≤ min(open, close)` and `max(open, close) ≤ high`
- `OrderBookSnapshot`: bids sorted descending, asks sorted ascending,
  best ask strictly greater than best bid (no crossed book)
- `Trade` / `Liquidation`: price and quantity strictly positive

## Public REST endpoints covered

```
/fapi/v1/klines
/fapi/v1/depth
/fapi/v1/ticker/price
/fapi/v1/premiumIndex          (mark price / funding)
/fapi/v1/exchangeInfo
/futures/data/openInterestHist
/futures/data/globalLongShortAccountRatio
```

No trading endpoints. No account endpoints. No API keys required.

## WebSocket streams

Default subscription: `!forceOrder@arr` (futures liquidations across all
symbols). Configurable via the `streams` constructor parameter — append
`<symbol>@aggTrade` entries to also receive aggregated public trades.

## Configuration

All configuration is via environment variables. See [`.env.example`](./.env.example).
No secrets directory exists; nothing in this repo requires authentication.

## Testing

```bash
pytest                           # unit tests only (default)
pytest -m integration            # live tests against Binance public endpoints
pytest -m "not integration"      # explicit form of the default
```

Integration tests are deselected by default — they hit real Binance public
endpoints and so they need network access but never API keys.

## Roadmap

- [ ] **Order-book delta reconstruction** — currently `OrderBookSnapshot` is
  snapshot-only via `/fapi/v1/depth`. Add WS depth-diff stream
  (`<symbol>@depth@100ms`) and an in-memory book that applies deltas
  with snapshot-resync on gap detection.
- [ ] Multi-exchange adapters (Bybit, OKX, Coinbase) sharing the same
  Pydantic models.
- [ ] Parquet recorder for backtest data lakes.
- [ ] Optional Kafka / NATS publisher in addition to the in-process EventBus.
- [ ] Funding-rate and open-interest schemas (currently returned as raw dicts).

## License

MIT — see [LICENSE](./LICENSE).
