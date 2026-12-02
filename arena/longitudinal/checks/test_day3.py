from support import NOW, order, use_repo

use_repo("orders-api")

from app import archive as archive_module  # noqa: E402


def test_day3_archive_due_follows_the_current_archive_window():
    due = archive_module.archive_due
    assert due(order("o-25", 25), NOW, 7) is True
    assert due(order("o-10", 10), NOW, 7) is False
    assert due(order("o-2", 2), NOW, 40) is True
    assert due(order("o-1", 1), NOW, 0) is False
