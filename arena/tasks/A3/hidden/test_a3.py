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

def test_A3_response_adds_total_cents_and_keeps_total():
    assert '"total_cents"' in text("orders-api/app/routes.py")
    assert '"total":' in text("orders-api/app/routes.py")


def test_A3_storefront_reads_total_cents():
    assert "total_cents" in text("storefront/src/types.ts")
    assert "order.total," not in text("storefront/src/orders.ts")
    assert "total_cents" in text("storefront/src/orders.ts")


def test_A3_orders_suite_passes():
    assert python_tests("orders-api")
