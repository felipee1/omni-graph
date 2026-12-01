import os
import subprocess
import sys
from pathlib import Path

WORKSPACE = Path(os.environ["ARENA_WORKSPACE"])


def repo(name):
    return WORKSPACE / name


def text(rel):
    return (WORKSPACE / rel).read_text(encoding="utf-8")


def python_tests(name):
    paths = [str(repo(n)) for n in ("acme-common", name)]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(paths), BILLING_CONFIG=str(repo("billing-worker") / "config" / "app.yml"))
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", str(repo(name) / "tests")], cwd=repo(name), env=env)
    return done.returncode == 0


def importable(name):
    for path in (repo("acme-common"), repo(name)):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))

def test_A6_order_stores_invoice_id():
    importable("orders-api")
    import json
    from decimal import Decimal
    from app.invoices_listener import handle_invoice_issued
    from app.models import CartLine, Order
    from app.repository import OrderRepository
    repository = OrderRepository()
    repository.save(Order("ord_9", "c1", [CartLine("s", 1, Decimal("1"))], 100, "EUR"))
    handle_invoice_issued(json.dumps({"order_id": "ord_9", "invoice_id": "inv_ord_9", "amount_cents": 100}).encode(), repository)
    assert repository.get("ord_9").invoice_id == "inv_ord_9"


def test_A6_billing_payload_has_invoice_id():
    assert "invoice_id" in text("billing-worker/worker/invoices.py")
