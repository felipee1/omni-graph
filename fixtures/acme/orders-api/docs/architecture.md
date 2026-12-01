# Orders API architecture

The orders API owns the order lifecycle at Acme: it accepts orders from the storefront, stores them,
and tells the rest of the company about them through Kafka events.

## Order flow

1. The storefront sends the cart to `POST /v1/orders`.
2. `create_order` validates the cart, computes the total in integer cents and stores the order.
3. The service announces the new order on the order-created topic. The billing worker listens to it
   and issues the invoice.
4. When billing confirms the invoice, the order moves to `paid`.

Order totals are always integer cents. The `total` field of the order-created event is read by the
billing worker, so renaming it is a breaking change for another team.

## Publishing order events

Events are JSON documents keyed by order ID. The topic names are configuration, not code: each
deployment sets them in its environment.

### Retry policy

Sending an order-created event is retried when the broker does not acknowledge it. The service makes
up to five attempts. It waits 200 ms before the second attempt and doubles the wait after each failure,
so the last wait is 1.6 s. If the fifth attempt fails, the error is raised to the HTTP handler and the
client receives a 500; the order row is already stored, so a retry from the client creates a second
order. The number of attempts comes from `PUBLISH_MAX_ATTEMPTS`.

### Cancellations

Cancelling an order publishes an order-cancelled event with three attempts and the same backoff.
Paid orders cannot be cancelled; they go through refunds.

## Bulk import

Large business customers upload orders in batches with `POST /v1/orders/bulk`. A batch holds up to 500
orders and is processed asynchronously; the response returns a batch ID that can be polled.

## Data storage

Orders live in the `orders` PostgreSQL database. A nightly job moves old orders to a separate
archive database to keep the live table small.
