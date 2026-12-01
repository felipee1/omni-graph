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

def test_A2_event_carries_channel():
    importable("orders-api")
    from app.events import OrderCreated
    assert "channel" in OrderCreated.__dataclass_fields__


def test_A2_invoice_stores_channel():
    importable("billing-worker")
    from worker.handlers import handle_order_created
    invoice = handle_order_created({"order_id": "ord_2", "total": 100, "currency": "EUR", "channel": "mobile"})
    assert invoice.channel == "mobile"


def test_A2_all_suites_pass():
    assert python_tests("orders-api") and python_tests("billing-worker")
