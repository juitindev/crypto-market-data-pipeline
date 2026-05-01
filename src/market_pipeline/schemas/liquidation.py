from datetime import datetime, timezone
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ._validators import ensure_utc, normalize_symbol
from .trade import Side


class Liquidation(BaseModel):
    """Forced liquidation from Binance Futures !forceOrder@arr stream."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: str
    side: Side = Field(..., description="Side of the liquidated position's exit order")
    price: Decimal
    quantity: Decimal
    avg_price: Decimal
    timestamp: datetime
    order_status: str = Field(default="FILLED")

    @field_validator("symbol")
    @classmethod
    def _norm_symbol(cls, v: str) -> str:
        return normalize_symbol(v)

    @field_validator("timestamp")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        return ensure_utc(v)

    @model_validator(mode="after")
    def _check_positive(self) -> "Liquidation":
        if self.price <= 0:
            raise ValueError(f"price must be > 0, got {self.price}")
        if self.quantity <= 0:
            raise ValueError(f"quantity must be > 0, got {self.quantity}")
        return self

    @property
    def notional_usd(self) -> Decimal:
        return self.price * self.quantity

    @classmethod
    def from_binance_force_order(cls, payload: dict) -> "Liquidation":
        o = payload.get("o", payload)
        return cls(
            symbol=o["s"],
            side=Side(o["S"]),
            price=Decimal(o["p"]),
            quantity=Decimal(o["q"]),
            avg_price=Decimal(o.get("ap", o["p"])),
            timestamp=datetime.fromtimestamp(o["T"] / 1000, tz=timezone.utc),
            order_status=o.get("X", "FILLED"),
        )
