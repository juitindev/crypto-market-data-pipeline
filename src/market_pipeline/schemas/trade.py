from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ._validators import ensure_utc, normalize_symbol


class Side(str, Enum):
    """Trade aggressor side."""

    BUY = "BUY"
    SELL = "SELL"


class Trade(BaseModel):
    """Public market trade (aggTrade or similar)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: str
    trade_id: int
    price: Decimal
    quantity: Decimal
    side: Side = Field(..., description="Aggressor side")
    timestamp: datetime
    is_buyer_maker: bool = Field(default=False)

    @field_validator("symbol")
    @classmethod
    def _norm_symbol(cls, v: str) -> str:
        return normalize_symbol(v)

    @field_validator("timestamp")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        return ensure_utc(v)

    @model_validator(mode="after")
    def _check_positive(self) -> "Trade":
        if self.price <= 0:
            raise ValueError(f"price must be > 0, got {self.price}")
        if self.quantity <= 0:
            raise ValueError(f"quantity must be > 0, got {self.quantity}")
        return self

    @property
    def quote_value(self) -> Decimal:
        return self.price * self.quantity

    @classmethod
    def from_binance_aggtrade(cls, payload: dict) -> "Trade":
        return cls(
            symbol=payload["s"],
            trade_id=int(payload["a"]),
            price=Decimal(payload["p"]),
            quantity=Decimal(payload["q"]),
            side=Side.SELL if payload.get("m") else Side.BUY,
            timestamp=datetime.fromtimestamp(payload["T"] / 1000, tz=timezone.utc),
            is_buyer_maker=bool(payload.get("m", False)),
        )
