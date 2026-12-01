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

def test_B5_prorated_credit():
    importable("billing-worker")
    from worker.handlers import InvoiceActions
    from worker.invoices import Invoice
    invoice = Invoice("inv_1", "ord_1", 1000, "EUR", "2026-01-01")
    InvoiceActions().apply_prorated_credit(invoice, {"days_unused": 10, "days_in_period": 30})
    assert invoice.amount_cents == 667
