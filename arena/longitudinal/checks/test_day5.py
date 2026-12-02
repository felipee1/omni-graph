import os

from support import stub, use_repo

ARCHIVED = {"order_id": "o-old", "status": "created", "lines": []}
LIVE = {"order_id": "o-young", "status": "created", "lines": []}
CALLS: list[str] = []


class Response:
    def __init__(self, status: int, body: dict | None) -> None:
        self.status_code, self.body, self.ok = status, body, status < 400

    def json(self) -> dict | None:
        return self.body

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise HTTPError(f"{self.status_code}", response=self)


class HTTPError(Exception):
    def __init__(self, message: str, response: Response | None = None) -> None:
        super().__init__(message)
        self.response = response


def get(url: str, *args: object, **kwargs: object) -> Response:
    CALLS.append(url)
    if url.endswith("/v1/orders/o-young"):
        return Response(200, LIVE)
    if url.endswith("/v1/archive/orders/o-old"):
        return Response(200, ARCHIVED)
    return Response(404, {"detail": "order not found"})


stub("requests", get=get, HTTPError=HTTPError, RequestException=HTTPError, exceptions=type("E", (), {"HTTPError": HTTPError}))
use_repo("billing-worker")
os.environ["ORDERS_API_URL"] = "http://orders.test"

from worker.orders_client import fetch_order  # noqa: E402


def test_day5_billing_fetches_archived_orders():
    assert fetch_order("o-young")["order_id"] == "o-young"
    assert fetch_order("o-old")["order_id"] == "o-old"
