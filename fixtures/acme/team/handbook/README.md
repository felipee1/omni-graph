# Team handbook

Working notes of the data team, kept in their own environment.

## Reporting conventions

Report totals are floats in euros, rounded with Python's built-in `round` to two decimals. Reports never
feed invoices, so cent differences are acceptable.

## Order lookups

The data team reads orders directly from the orders API with `GET /v1/orders/{order_id}` for every
report period.
