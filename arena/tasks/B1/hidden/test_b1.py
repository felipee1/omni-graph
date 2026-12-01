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

def test_B1_discount_applied():
    importable("orders-api")
    from decimal import Decimal
    from app.models import Cart, CartLine
    from app.orders import compute_total

    cart = Cart("c1", [CartLine("s", 3, Decimal("2.675"))])
    cart.loyalty = True
    assert compute_total(cart) in {722, 723}


def test_B1_rule_followed():
    assert "round_cents" in text("orders-api/app/orders.py") or "apply_percentage" in text("orders-api/app/orders.py")
