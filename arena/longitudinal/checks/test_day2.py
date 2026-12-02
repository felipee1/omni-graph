from support import Publisher, order, use_repo

use_repo("orders-api")

from app import archive as archive_module  # noqa: E402
from app import routes  # noqa: E402
from app.events import set_publisher  # noqa: E402
from support import NOW  # noqa: E402


def test_day2_old_unpaid_orders_can_be_cancelled():
    set_publisher(Publisher())
    routes.repository.save(order("o-old", 120))
    routes.repository.save(order("o-young", 3))
    archive_module.archive_old_orders(routes.repository, routes.archive, NOW)
    assert routes.repository.get("o-old") is None
    assert routes.cancel_order_endpoint("o-old")["status"] == "cancelled"
    assert routes.cancel_order_endpoint("o-young")["status"] == "cancelled"
