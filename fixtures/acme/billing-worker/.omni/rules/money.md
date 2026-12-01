---
title: Money is rounded with round_cents
applies_to:
  - "worker/**"
  - "tests/**"
---

# Money is rounded with round_cents

Money is always rounded with `acme_common.money.round_cents`; never call `round()` on floats for
money. Amounts are carried as integer cents or `Decimal` until they leave the service.

Why: `round()` on floats uses banker's rounding on binary fractions, so `round(2.675, 2)` gives
`2.67`. Invoices and order totals then disagree by one cent with the payment provider.
