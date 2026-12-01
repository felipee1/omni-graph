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

def test_B4_fee_below_threshold():
    importable("orders-api")
    from decimal import Decimal
    from app.models import Cart, CartLine
    from app.orders import compute_total
    assert compute_total(Cart("c1", [CartLine("s", 1, Decimal("10.00"))])) == 1499
    assert compute_total(Cart("c1", [CartLine("s", 5, Decimal("10.00"))])) == 5000
