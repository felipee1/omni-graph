import os
import sys
import types
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

WORKSPACE = Path(os.environ["ARENA_WORKSPACE"])
NOW = datetime(2026, 11, 30, 12, 0, 0)


class HTTPException(Exception):
    def __init__(self, status_code: int = 500, detail: object = None, **_: object) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class Router:
    def __getattr__(self, name: str):
        return lambda *args, **kwargs: (lambda function: function)


def stub(name: str, **members: object) -> None:
    module = types.ModuleType(name)
    module.__dict__.update(members)
    module.__getattr__ = lambda attribute: (lambda *args, **kwargs: None)
    sys.modules[name] = module


def use_repo(name: str) -> None:
    for module in [m for m in sys.modules if m == "app" or m.startswith("app.") or m == "worker" or m.startswith("worker.")]:
        del sys.modules[module]
    for path in (WORKSPACE / "acme-common", WORKSPACE / name):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    stub("fastapi", HTTPException=HTTPException, APIRouter=lambda *a, **k: Router(), FastAPI=lambda *a, **k: Router())
    os.environ.update({"KAFKA_BOOTSTRAP": "localhost:9092", "ORDERS_TOPIC": "t.created", "CANCEL_TOPIC": "t.cancelled",
                       "INVOICES_TOPIC": "t.invoices"})


class Publisher:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, bytes]] = []

    def send(self, topic: str, key: str, value: bytes) -> None:
        self.sent.append((topic, key, value))


def order(order_id: str, age_days: float, status: str = "created"):
    from app.models import CartLine, Order

    return Order(order_id=order_id, customer_id="c-1", lines=[CartLine("sku-1", 1, Decimal("10.00"))], total=1000, currency="EUR",
                 status=status, created_at=NOW - timedelta(days=age_days))
