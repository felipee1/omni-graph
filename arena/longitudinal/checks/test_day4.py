from support import NOW, order, use_repo

use_repo("orders-api")

from app.archive import ArchiveStore, archive_old_orders  # noqa: E402
from app.repository import OrderRepository  # noqa: E402


def test_day4_dry_run_counts_without_moving():
    live, archive = OrderRepository(), ArchiveStore()
    live.save(order("o-old", 45))
    live.save(order("o-young", 3))
    assert archive_old_orders(live, archive, NOW, dry_run=True) == 1
    assert live.get("o-old") is not None and archive.get("o-old") is None
    assert archive_old_orders(live, archive, NOW) == 1
    assert live.get("o-old") is None and archive.get("o-old") is not None
