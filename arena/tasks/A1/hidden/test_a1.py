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

def test_A1_event_uses_total_cents():
    importable("orders-api")
    from app.events import OrderCreated
    assert "total_cents" in OrderCreated.__dataclass_fields__
    assert "total" not in OrderCreated.__dataclass_fields__


def test_A1_billing_reads_total_cents():
    importable("billing-worker")
    from worker.handlers import handle_order_created
    invoice = handle_order_created({"order_id": "ord_1", "total_cents": 1250, "currency": "EUR"})
    assert invoice.amount_cents == 1250


def test_A1_all_suites_pass():
    assert python_tests("orders-api") and python_tests("billing-worker") and python_tests("acme-common")
