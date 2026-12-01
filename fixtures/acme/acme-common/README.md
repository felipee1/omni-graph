# acme-common

Shared Python helpers used by Acme services. Published to the internal index as `acme-common`;
import it as `acme_common`.

## Money

All money is carried as integer cents. Use `round_cents` to turn a `Decimal` amount into cents
(half-up), `to_major` to go back, and `apply_percentage` for discounts.

## Identifiers

`new_order_id` returns IDs such as `ord_0000000001`: the `ord_` prefix followed by ten digits.
