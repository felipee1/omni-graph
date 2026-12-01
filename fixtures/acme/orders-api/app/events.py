import json
import time
from dataclasses import asdict, dataclass
from typing import Protocol

from app.models import Order
from app.settings import load_settings


@dataclass
class OrderCreated:
    order_id: str
    customer_id: str
    total: int
    currency: str
    line_count: int
    created_at: str


@dataclass
class OrderCancelled:
    order_id: str
    customer_id: str
    cancelled_at: str


class Publisher(Protocol):
    def send(self, topic: str, key: str, value: bytes) -> None: ...


class KafkaPublisher:
    def __init__(self, bootstrap: str) -> None:
        from confluent_kafka import Producer

        self._producer = Producer({"bootstrap.servers": bootstrap, "enable.idempotence": True})

    def send(self, topic: str, key: str, value: bytes) -> None:
        self._producer.produce(topic, key=key, value=value)
        self._producer.flush(5)


_publisher: Publisher | None = None


def get_publisher() -> Publisher:
    global _publisher
    if _publisher is None:
        _publisher = KafkaPublisher(load_settings().kafka_bootstrap)
    return _publisher


def set_publisher(publisher: Publisher) -> None:
    global _publisher
    _publisher = publisher


def build_order_created(order: Order) -> OrderCreated:
    return OrderCreated(
        order_id=order.order_id,
        customer_id=order.customer_id,
        total=order.total,
        currency=order.currency,
        line_count=len(order.lines),
        created_at=order.created_at.isoformat(),
    )


def send_with_retry(topic: str, key: str, value: bytes, attempts: int) -> None:
    delay = 0.2
    for attempt in range(1, attempts + 1):
        try:
            get_publisher().send(topic, key, value)
            return
        except Exception:
            if attempt == attempts:
                raise
            time.sleep(delay)
            delay *= 2


def publish_order_created(order: Order) -> None:
    settings = load_settings()
    payload = json.dumps(asdict(build_order_created(order))).encode()
    send_with_retry(settings.orders_topic, order.order_id, payload, settings.publish_max_attempts)


def publish_order_cancelled(order: Order) -> None:
    settings = load_settings()
    event = OrderCancelled(order.order_id, order.customer_id, time.strftime("%Y-%m-%dT%H:%M:%SZ"))
    send_with_retry(settings.cancel_topic, order.order_id, json.dumps(asdict(event)).encode(), 3)
