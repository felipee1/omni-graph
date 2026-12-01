from decimal import Decimal

from acme_common.ids import new_order_id
from acme_common.money import round_cents

from app.events import publish_order_cancelled, publish_order_created
from app.models import Cart, EmptyCart, Order, OrderNotFound
from app.repository import OrderRepository


def validate_cart(cart: Cart) -> None:
    """Reject carts that cannot become an order."""
    if not cart.lines:
        raise EmptyCart("cart has no lines")
    for line in cart.lines:
        if line.quantity <= 0:
            raise ValueError(f"invalid quantity for {line.sku}")


def compute_total(cart: Cart) -> int:
    """Sum the cart lines and return the order total in integer cents."""
    amount = sum((line.unit_price * line.quantity for line in cart.lines), Decimal("0"))
    return round_cents(amount)


def create_order(cart: Cart, repository: OrderRepository) -> Order:
    """Create an order from a cart, store it and announce it to other services."""
    validate_cart(cart)
    order = Order(
        order_id=new_order_id(),
        customer_id=cart.customer_id,
        lines=list(cart.lines),
        total=compute_total(cart),
        currency=cart.currency,
    )
    repository.save(order)
    publish_order_created(order)
    return order


def get_order(order_id: str, repository: OrderRepository) -> Order:
    """Return a live order. Archived orders are not in the live table."""
    order = repository.get(order_id)
    if order is None:
        raise OrderNotFound(order_id)
    return order


def cancel_order(order_id: str, repository: OrderRepository) -> Order:
    """Cancel an order that has not been invoiced yet."""
    order = get_order(order_id, repository)
    if order.status == "paid":
        raise ValueError("paid orders are refunded, not cancelled")
    order.status = "cancelled"
    repository.save(order)
    publish_order_cancelled(order)
    return order


def mark_order_paid(order_id: str, repository: OrderRepository) -> None:
    """Mark an order as paid once billing has issued its invoice."""
    order = get_order(order_id, repository)
    order.status = "paid"
    repository.save(order)
