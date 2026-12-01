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

def test_A5_new_name_exists():
    importable("acme-common")
    import acme_common.money as money
    assert hasattr(money, "to_cents")


def test_A5_services_use_new_name():
    for rel in ("orders-api/app/orders.py", "billing-worker/worker/invoices.py"):
        assert "round_cents" not in text(rel)
        assert "to_cents" in text(rel)


def test_A5_all_suites_pass():
    assert python_tests("acme-common") and python_tests("orders-api") and python_tests("billing-worker")
