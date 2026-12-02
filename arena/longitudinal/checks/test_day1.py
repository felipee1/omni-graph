import pytest
from support import HTTPException, Publisher, order, use_repo

use_repo("orders-api")

from app import archive as archive_module  # noqa: E402
from app import routes  # noqa: E402
from app.events import set_publisher  # noqa: E402
from support import NOW  # noqa: E402


def test_day1_old_orders_are_returned_by_id():
    set_publisher(Publisher())
    old, young = order("o-old", 120), order("o-young", 3)
    routes.repository.save(old)
    routes.repository.save(young)
    archive_module.archive_old_orders(routes.repository, routes.archive, NOW)
    assert routes.repository.get("o-old") is None
    assert routes.get_order_endpoint("o-old")["order_id"] == "o-old"
    assert routes.get_order_endpoint("o-young")["order_id"] == "o-young"
    with pytest.raises(HTTPException) as missing:
        routes.get_order_endpoint("o-missing")
    assert missing.value.status_code == 404
