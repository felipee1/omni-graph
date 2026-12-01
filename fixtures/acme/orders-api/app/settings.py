import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    kafka_bootstrap: str
    orders_topic: str
    cancel_topic: str
    invoices_topic: str
    publish_max_attempts: int


def load_settings() -> Settings:
    """Read service settings from the environment (see .env.example)."""
    return Settings(
        kafka_bootstrap=os.environ["KAFKA_BOOTSTRAP"],
        orders_topic=os.environ["ORDERS_TOPIC"],
        cancel_topic=os.environ["CANCEL_TOPIC"],
        invoices_topic=os.environ["INVOICES_TOPIC"],
        publish_max_attempts=int(os.environ.get("PUBLISH_MAX_ATTEMPTS", "5")),
    )
