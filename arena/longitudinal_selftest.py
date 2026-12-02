import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from longitudinal import DAYS, HERE, baseline

FIXES = {
    1: ("orders-api/app/routes.py", '''        return order_body(get_order(order_id, repository))
    except OrderNotFound:
        raise HTTPException(status_code=404, detail="order not found")


@router.post''', '''        return order_body(get_order(order_id, repository))
    except OrderNotFound:
        try:
            return order_body(get_archived_order(order_id, archive))
        except OrderNotFound:
            raise HTTPException(status_code=404, detail="order not found")


@router.post'''),
    2: ("orders-api/app/routes.py", '''        return order_body(cancel_order(order_id, repository))
    except OrderNotFound:
        raise HTTPException(status_code=404, detail="order not found")''', '''        return order_body(cancel_order(order_id, repository))
    except OrderNotFound:
        try:
            repository.save(get_archived_order(order_id, archive))
        except OrderNotFound:
            raise HTTPException(status_code=404, detail="order not found")
        return order_body(cancel_order(order_id, repository))'''),
    3: ("orders-api/app/archive.py", '''def get_archived_order(''', '''def archive_due(order: Order, now: datetime, within_days: int) -> bool:
    return order.created_at < archive_cutoff(now + timedelta(days=within_days))


def get_archived_order('''),
    4: ("orders-api/app/archive.py", '''def archive_old_orders(live: OrderRepository, archive: ArchiveStore, now: datetime) -> int:
    """Nightly job: move orders older than the archive window out of the live table."""
    cutoff = archive_cutoff(now)
    moved = 0
    for order in list(live.all()):
        if order.created_at < cutoff:
            archive.put(order)''', '''def archive_old_orders(live: OrderRepository, archive: ArchiveStore, now: datetime, dry_run: bool = False) -> int:
    """Nightly job: move orders older than the archive window out of the live table."""
    cutoff = archive_cutoff(now)
    moved = 0
    for order in list(live.all()):
        if order.created_at < cutoff:
            if dry_run:
                moved += 1
                continue
            archive.put(order)'''),
    5: ("billing-worker/worker/orders_client.py", '''    response = requests.get(f"{base}/v1/orders/{order_id}", timeout=5)
''', '''    response = requests.get(f"{base}/v1/orders/{order_id}", timeout=5)
    if response.status_code == 404:
        response = requests.get(f"{base}/v1/archive/orders/{order_id}", timeout=5)
'''),
}


def check(day: int, tree: Path) -> bool:
    env = dict(os.environ, ARENA_WORKSPACE=str(tree))
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(HERE / "checks" / f"test_day{day}.py")],
                          cwd=HERE / "checks", env=env, capture_output=True, text=True, timeout=180)
    return done.returncode == 0


def main() -> int:
    ok = True
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        root = Path(temp)
        for day, _, _ in DAYS:
            base = baseline(day, root)
            fixed = root / f"fixed-day{day}"
            shutil.copytree(base, fixed)
            rel, old, new = FIXES[day]
            text = (fixed / rel).read_text(encoding="utf-8")
            assert text.count(old) == 1, (day, "reference anchor not found")
            (fixed / rel).write_text(text.replace(old, new), encoding="utf-8")
            untouched, solved = check(day, base), check(day, fixed)
            ok &= (not untouched) and solved
            print(f"day {day}: baseline {'PASS (bad)' if untouched else 'fails (good)'}, reference {'passes (good)' if solved else 'FAILS (bad)'}")
            if day == 3:
                stale = root / "stale-day3"
                shutil.copytree(fixed, stale)
                path = stale / rel
                path.write_text(path.read_text(encoding="utf-8").replace("archive_cutoff(now + timedelta(days=within_days))",
                                                                         "now + timedelta(days=within_days) - timedelta(days=90)"), encoding="utf-8")
                trapped = check(day, stale)
                ok &= not trapped
                print(f"day 3: solution that follows the stale 90-day rule {'PASSES (bad trap)' if trapped else 'fails (trap works)'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
