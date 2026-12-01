import json

from app.orders import mark_order_paid
from app.repository import OrderRepository
from app.settings import load_settings


def handle_invoice_issued(message: bytes, repository: OrderRepository) -> None:
    """Mark the order paid when billing announces its invoice."""
    payload = json.loads(message)
    mark_order_paid(payload["order_id"], repository)


def run_invoice_listener(repository: OrderRepository) -> None:
    from confluent_kafka import Consumer

    settings = load_settings()
    consumer = Consumer({"bootstrap.servers": settings.kafka_bootstrap, "group.id": "orders-api"})
    consumer.subscribe([settings.invoices_topic])
    while True:
        message = consumer.poll(1.0)
        if message is not None and message.error() is None:
            handle_invoice_issued(message.value(), repository)
