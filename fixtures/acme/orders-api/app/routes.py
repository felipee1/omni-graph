from decimal import Decimal

from fastapi import APIRouter, HTTPException

from app.archive import ArchiveStore, get_archived_order
from app.models import Cart, CartLine, EmptyCart, OrderNotFound
from app.orders import cancel_order, create_order, get_order
from app.repository import OrderRepository

router = APIRouter()
repository = OrderRepository()
archive = ArchiveStore()


def order_body(order) -> dict:
    return {
        "order_id": order.order_id,
        "customer_id": order.customer_id,
        "total": order.total,
        "currency": order.currency,
        "status": order.status,
        "lines": [{"sku": l.sku, "quantity": l.quantity, "unit_price": str(l.unit_price)} for l in order.lines],
    }


@router.post("/v1/orders", status_code=201)
def create_order_endpoint(body: dict) -> dict:
    lines = [CartLine(l["sku"], int(l["quantity"]), Decimal(l["unit_price"])) for l in body.get("lines", [])]
    cart = Cart(customer_id=body["customer_id"], lines=lines, currency=body.get("currency", "EUR"))
    try:
        return order_body(create_order(cart, repository))
    except EmptyCart as error:
        raise HTTPException(status_code=422, detail=str(error))


@router.get("/v1/orders/{order_id}")
def get_order_endpoint(order_id: str) -> dict:
    try:
        return order_body(get_order(order_id, repository))
    except OrderNotFound:
        raise HTTPException(status_code=404, detail="order not found")


@router.post("/v1/orders/{order_id}/cancel")
def cancel_order_endpoint(order_id: str) -> dict:
    try:
        return order_body(cancel_order(order_id, repository))
    except OrderNotFound:
        raise HTTPException(status_code=404, detail="order not found")


@router.get("/v1/archive/orders/{order_id}")
def get_archived_order_endpoint(order_id: str) -> dict:
    try:
        return order_body(get_archived_order(order_id, archive))
    except OrderNotFound:
        raise HTTPException(status_code=404, detail="order not found in archive")


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}
