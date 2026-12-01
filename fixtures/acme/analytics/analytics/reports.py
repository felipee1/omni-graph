from collections import defaultdict


class DailyRevenue:
    """Revenue per day and currency, in minor units."""

    def __init__(self) -> None:
        self.by_day: dict[tuple[str, str], int] = defaultdict(int)
        self.invoiced: dict[str, int] = {}

    def add(self, order_uuid: str, amount_minor: int, currency: str, timestamp: str) -> None:
        self.by_day[(timestamp[:10], currency)] += amount_minor

    def mark_invoiced(self, order_id: str, amount_cents: int) -> None:
        self.invoiced[order_id] = amount_cents

    def report(self) -> list[str]:
        return [f"{day} {currency} {amount}" for (day, currency), amount in sorted(self.by_day.items())]
