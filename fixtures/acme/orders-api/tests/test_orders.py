from decimal import Decimal

import pytest

from app.events import set_publisher
from app.models import Cart, CartLine, EmptyCart
from app.orders import create_order
from app.repository import OrderRepository


class MemoryPublisher:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, bytes]] = []

    def send(self, topic: str, key: str, value: bytes) -> None:
        self.sent.append((topic, key, value))


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("KAFKA_BOOTSTRAP", "localhost:9092")
    monkeypatch.setenv("ORDERS_TOPIC", "test.orders.created")
    monkeypatch.setenv("CANCEL_TOPIC", "test.orders.cancelled")
    monkeypatch.setenv("INVOICES_TOPIC", "test.invoices.issued")
    publisher = MemoryPublisher()
    set_publisher(publisher)
    return publisher


def test_total_is_integer_cents():
    cart = Cart("c1", [CartLine("sku-1", 3, Decimal("2.675"))])
    order = create_order(cart, OrderRepository())
    assert order.total == 803


def test_empty_cart_is_rejected():
    with pytest.raises(EmptyCart):
        create_order(Cart("c1", []), OrderRepository())


def test_order_created_event_is_published(env):
    create_order(Cart("c1", [CartLine("sku-1", 1, Decimal("10"))]), OrderRepository())
    assert env.sent[0][0] == "test.orders.created"
