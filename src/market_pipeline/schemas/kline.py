from datetime import datetime, timezone
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ._validators import ensure_utc, normalize_symbol


class Kline(BaseModel):
    """Single OHLCV candle. Timestamps in UTC; prices/volumes as Decimal for precision."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: str = Field(..., description="Standardized symbol, e.g. 'BTC/USDT'")
    timeframe: str = Field(..., description="e.g. '1m', '15m', '1h', '4h', '1d'")
    open_time: datetime
    close_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal = Field(..., description="Base-asset volume")
    quote_volume: Decimal = Field(default=Decimal(0))
    trades: int = Field(default=0, ge=0)
    taker_buy_base: Decimal = Field(default=Decimal(0))
    taker_buy_quote: Decimal = Field(default=Decimal(0))
    is_closed: bool = Field(default=True, description="False for in-progress kline from WS")

    @field_validator("symbol")
    @classmethod
    def _norm_symbol(cls, v: str) -> str:
        return normalize_symbol(v)

    @field_validator("open_time", "close_time")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        return ensure_utc(v)

    @model_validator(mode="after")
    def _check_ohlc(self) -> "Kline":
        body_lo = min(self.open, self.close)
        body_hi = max(self.open, self.close)
        if self.low > body_lo:
            raise ValueError(
                f"low ({self.low}) must be <= min(open, close) ({body_lo})"
            )
        if self.high < body_hi:
            raise ValueError(
                f"high ({self.high}) must be >= max(open, close) ({body_hi})"
            )
        return self

    @classmethod
    def from_binance_rest(cls, symbol: str, timeframe: str, row: list) -> "Kline":
        """Parse a single row from /fapi/v1/klines."""
        return cls(
            symbol=symbol,
            timeframe=timeframe,
            open_time=datetime.fromtimestamp(row[0] / 1000, tz=timezone.utc),
            open=Decimal(str(row[1])),
            high=Decimal(str(row[2])),
            low=Decimal(str(row[3])),
            close=Decimal(str(row[4])),
            volume=Decimal(str(row[5])),
            close_time=datetime.fromtimestamp(row[6] / 1000, tz=timezone.utc),
            quote_volume=Decimal(str(row[7])),
            trades=int(row[8]),
            taker_buy_base=Decimal(str(row[9])),
            taker_buy_quote=Decimal(str(row[10])),
            is_closed=True,
        )
