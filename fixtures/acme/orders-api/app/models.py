from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal


@dataclass
class CartLine:
    sku: str
    quantity: int
    unit_price: Decimal


@dataclass
class Cart:
    customer_id: str
    lines: list[CartLine]
    currency: str = "EUR"
    coupon: str | None = None


@dataclass
class Order:
    order_id: str
    customer_id: str
    lines: list[CartLine]
    total: int
    currency: str
    status: str = "created"
    created_at: datetime = field(default_factory=datetime.utcnow)


class OrderNotFound(Exception):
    pass


class EmptyCart(ValueError):
    pass
