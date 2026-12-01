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

def test_A4_producer_topic():
    assert "ORDERS_TOPIC=acme.orders.created.v1" in text("orders-api/.env.example")


def test_A4_consumer_topic():
    assert "order_created: acme.orders.created.v1" in text("billing-worker/config/app.yml")


def test_A4_analytics_untouched():
    assert "ORDERS_V2_TOPIC=acme.orders.created.v2" in text("analytics/.env.example")
