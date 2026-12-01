from app.models import Order


class OrderRepository:
    """Live orders table. Orders move to the archive database after ARCHIVE_AFTER_DAYS."""

    def __init__(self) -> None:
        self._orders: dict[str, Order] = {}

    def save(self, order: Order) -> None:
        self._orders[order.order_id] = order

    def get(self, order_id: str) -> Order | None:
        return self._orders.get(order_id)

    def remove(self, order_id: str) -> Order | None:
        return self._orders.pop(order_id, None)

    def all(self) -> list[Order]:
        return list(self._orders.values())
