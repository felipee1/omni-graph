import json
import os
from collections import Counter

from analytics.reports import DailyRevenue

PAGE_VIEWS: Counter[str] = Counter()
REVENUE = DailyRevenue()


def consume_events(message: bytes) -> None:
    """Count generic clickstream events from the shared events topic."""
    event = json.loads(message)
    PAGE_VIEWS[event["page"]] += 1


def consume_orders_v2(message: bytes) -> None:
    """Orders from the new checkout platform. Schema v2: nested order, amounts in minor units."""
    event = json.loads(message)
    order = event["order"]
    REVENUE.add(order["uuid"], order["amount_minor"], order["iso_currency"], event["ts"])


def consume_invoice_issued(message: bytes) -> None:
    """Invoices issued by billing, used to reconcile revenue."""
    invoice = json.loads(message)
    REVENUE.mark_invoiced(invoice["order_id"], invoice["amount_cents"])


SUBSCRIPTIONS = {
    os.environ.get("EVENTS_TOPIC", "events"): consume_events,
    os.environ["ORDERS_V2_TOPIC"]: consume_orders_v2,
    os.environ["INVOICES_TOPIC"]: consume_invoice_issued,
}


def run() -> None:
    from confluent_kafka import Consumer

    consumer = Consumer({"bootstrap.servers": os.environ["ANALYTICS_BOOTSTRAP"], "group.id": "analytics"})
    consumer.subscribe(list(SUBSCRIPTIONS))
    while True:
        message = consumer.poll(1.0)
        if message is not None and message.error() is None:
            SUBSCRIPTIONS[message.topic()](message.value())
