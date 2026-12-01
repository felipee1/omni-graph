import json
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import Decimal

from acme_common.money import round_cents

from worker.config import load_config, topic


@dataclass
class Invoice:
    invoice_id: str
    order_id: str
    amount_cents: int
    currency: str
    due_date: str
    status: str = "open"


ISSUED: list[Invoice] = []
OUTBOX: list[tuple[str, bytes]] = []


def create_invoice(order_id: str, total_cents: int, currency: str, tax_rate: Decimal = Decimal("0")) -> Invoice:
    """Issue an invoice for an order total given in cents, adding tax with round_cents."""
    due_days = int(load_config()["invoices"]["due_days"])
    gross = Decimal(total_cents) / 100 * (1 + tax_rate)
    invoice = Invoice(
        invoice_id=f"inv_{order_id}",
        order_id=order_id,
        amount_cents=round_cents(gross),
        currency=currency,
        due_date=(date.today() + timedelta(days=due_days)).isoformat(),
    )
    ISSUED.append(invoice)
    publish_invoice_issued(invoice)
    return invoice


def void_invoice(order_id: str) -> None:
    for invoice in ISSUED:
        if invoice.order_id == order_id:
            invoice.status = "void"


def publish_invoice_issued(invoice: Invoice) -> None:
    """Announce the invoice on the invoice-issued topic so the order can be marked paid."""
    OUTBOX.append((topic("invoice_issued"), json.dumps(asdict(invoice)).encode()))
