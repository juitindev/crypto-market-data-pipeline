"""Shared field validators used across schema models."""
from datetime import datetime, timezone


def ensure_utc(v: datetime) -> datetime:
    """Normalize a datetime to UTC. Rejects naive datetimes with a clear error.

    Naive datetimes are rejected on principle: silently assuming UTC for a
    naive value is a known source of cross-zone bugs. Callers must pass
    timezone-aware datetimes (e.g. ``datetime.now(timezone.utc)``).
    """
    if v.tzinfo is None:
        raise ValueError(
            "datetime must be timezone-aware (e.g. tz=timezone.utc); "
            "naive datetimes are rejected to prevent silent timezone bugs"
        )
    return v.astimezone(timezone.utc)


# Quote assets recognized when normalizing 'BTCUSDT' → 'BTC/USDT'.
# Order matters: longer suffixes first so 'USDT' isn't matched as 'USD' + 'T'.
_KNOWN_QUOTES: tuple[str, ...] = (
    "USDT", "USDC", "BUSD", "TUSD", "FDUSD", "DAI",
    "BTC", "ETH", "BNB", "USD",
)


def normalize_symbol(symbol: str) -> str:
    """Normalize an exchange symbol to canonical 'BASE/QUOTE' form.

    Examples:
        'BTCUSDT'   → 'BTC/USDT'
        'BTC/USDT'  → 'BTC/USDT'  (idempotent)
        'BTC-USD'   → 'BTC/USD'   (Coinbase form)
        'eth/usdt'  → 'ETH/USDT'  (uppercased)

    If no known quote suffix matches, returns the uppercased input unchanged.
    """
    s = symbol.upper()
    if "/" in s:
        return s
    if "-" in s:
        return s.replace("-", "/", 1)
    for quote in _KNOWN_QUOTES:
        if s.endswith(quote) and len(s) > len(quote):
            return f"{s[:-len(quote)]}/{quote}"
    return s
