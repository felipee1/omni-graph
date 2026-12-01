import json

from worker.config import load_config, topic
from worker.handlers import InvoiceActions, handle_order_cancelled, handle_order_created

ACTIONS = InvoiceActions()

HANDLERS = {
    topic("order_created"): handle_order_created,
    topic("order_cancelled"): handle_order_cancelled,
}


def dispatch(topic_name: str, payload: dict, headers: dict[str, str]) -> None:
    """Route one message to its handler, then apply the finance action named in its headers."""
    result = HANDLERS[topic_name](payload)
    action = headers.get("action")
    if action and result is not None:
        getattr(ACTIONS, f"apply_{action}")(result, payload)


def run() -> None:
    from confluent_kafka import Consumer

    config = load_config()
    consumer = Consumer({"bootstrap.servers": config["kafka"]["bootstrap"], "group.id": config["kafka"]["group_id"]})
    consumer.subscribe(list(HANDLERS))
    while True:
        message = consumer.poll(1.0)
        if message is None or message.error() is not None:
            continue
        headers = {k: v.decode() for k, v in (message.headers() or [])}
        dispatch(message.topic(), json.loads(message.value()), headers)
