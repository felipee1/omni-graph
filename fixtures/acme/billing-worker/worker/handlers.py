from decimal import Decimal

from acme_common.money import apply_percentage

from worker.invoices import Invoice, create_invoice, void_invoice


def handle_order_created(payload: dict) -> Invoice:
    """Issue the invoice for a newly created order. Reads only the fields billing needs."""
    return create_invoice(payload["order_id"], int(payload["total"]), payload["currency"])


def handle_order_cancelled(payload: dict) -> None:
    void_invoice(payload["order_id"])


class InvoiceActions:
    """Adjustments requested by the finance team, selected by the message's action header."""

    def apply_discount(self, invoice: Invoice, payload: dict) -> Invoice:
        percent = Decimal(str(payload.get("discount_percent", "0")))
        invoice.amount_cents = apply_percentage(invoice.amount_cents, percent)
        return invoice

    def apply_credit(self, invoice: Invoice, payload: dict) -> Invoice:
        invoice.amount_cents = max(0, invoice.amount_cents - int(payload["credit_cents"]))
        return invoice
