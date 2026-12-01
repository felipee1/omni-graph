# analytics

Counts clickstream events and builds daily revenue reports.

## Sources

- `events`: the shared clickstream topic used by every front end.
- `acme.orders.created.v2`: orders from the new checkout platform (pilot). Its schema is not the
  orders API event: the order is nested, amounts are `amount_minor`, IDs are UUIDs.
- `acme.invoices.issued`: invoices from billing, to reconcile revenue.
