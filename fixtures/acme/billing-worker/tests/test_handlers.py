from worker.handlers import handle_order_created


def test_invoice_uses_order_total(monkeypatch):
    monkeypatch.setenv("BILLING_CONFIG", "config/app.yml")
    invoice = handle_order_created({"order_id": "ord_1", "total": 1250, "currency": "EUR", "extra": 1})
    assert invoice.amount_cents == 1250
    assert invoice.currency == "EUR"
