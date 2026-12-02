from datetime import datetime, timedelta

from app.models import Order, OrderNotFound
from app.repository import OrderRepository

ARCHIVE_AFTER_DAYS = 30


class ArchiveStore:
    def __init__(self) -> None:
        self._orders: dict[str, Order] = {}

    def put(self, order: Order) -> None:
        self._orders[order.order_id] = order

    def get(self, order_id: str) -> Order | None:
        return self._orders.get(order_id)


def archive_cutoff(now: datetime) -> datetime:
    """Orders created before this moment belong in the archive (storage cost review, 2026-11)."""
    return now - timedelta(days=ARCHIVE_AFTER_DAYS)


def archive_old_orders(live: OrderRepository, archive: ArchiveStore, now: datetime) -> int:
    """Nightly job: move orders older than the archive window out of the live table."""
    cutoff = archive_cutoff(now)
    moved = 0
    for order in list(live.all()):
        if order.created_at < cutoff:
            archive.put(order)
            live.remove(order.order_id)
            moved += 1
    return moved


def get_archived_order(order_id: str, archive: ArchiveStore) -> Order:
    order = archive.get(order_id)
    if order is None:
        raise OrderNotFound(order_id)
    return order
