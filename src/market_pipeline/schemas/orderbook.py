from datetime import datetime, timezone
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ._validators import ensure_utc, normalize_symbol


class OrderBookLevel(BaseModel):
    """A single price level (price, quantity) in an order book."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    price: Decimal
    quantity: Decimal


class OrderBookSnapshot(BaseModel):
    """Point-in-time depth snapshot. Bids sorted desc, asks sorted asc, uncrossed."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: str
    bids: list[OrderBookLevel] = Field(
        default_factory=list, description="Sorted desc by price"
    )
    asks: list[OrderBookLevel] = Field(
        default_factory=list, description="Sorted asc by price"
    )
    update_id: int | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("symbol")
    @classmethod
    def _norm_symbol(cls, v: str) -> str:
        return normalize_symbol(v)

    @field_validator("timestamp")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        return ensure_utc(v)

    @model_validator(mode="after")
    def _check_book(self) -> "OrderBookSnapshot":
        for i in range(1, len(self.bids)):
            if self.bids[i].price > self.bids[i - 1].price:
                raise ValueError(
                    f"bids must be sorted descending by price; "
                    f"bids[{i}]={self.bids[i].price} > bids[{i-1}]={self.bids[i-1].price}"
                )
        for i in range(1, len(self.asks)):
            if self.asks[i].price < self.asks[i - 1].price:
                raise ValueError(
                    f"asks must be sorted ascending by price; "
                    f"asks[{i}]={self.asks[i].price} < asks[{i-1}]={self.asks[i-1].price}"
                )
        if self.bids and self.asks and self.asks[0].price <= self.bids[0].price:
            raise ValueError(
                f"crossed book: best_ask ({self.asks[0].price}) "
                f"<= best_bid ({self.bids[0].price})"
            )
        return self

    @property
    def best_bid(self) -> Decimal | None:
        return self.bids[0].price if self.bids else None

    @property
    def best_ask(self) -> Decimal | None:
        return self.asks[0].price if self.asks else None

    @property
    def spread(self) -> Decimal | None:
        if self.best_bid is not None and self.best_ask is not None:
            return self.best_ask - self.best_bid
        return None

    @classmethod
    def from_binance(cls, symbol: str, payload: dict) -> "OrderBookSnapshot":
        return cls(
            symbol=symbol,
            bids=[
                OrderBookLevel(price=Decimal(p), quantity=Decimal(q))
                for p, q in payload.get("bids", [])
            ],
            asks=[
                OrderBookLevel(price=Decimal(p), quantity=Decimal(q))
                for p, q in payload.get("asks", [])
            ],
            update_id=payload.get("lastUpdateId"),
        )
