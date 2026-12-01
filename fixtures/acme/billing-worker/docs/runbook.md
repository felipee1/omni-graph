# Billing worker runbook

## What the worker does

The billing worker reads order events from Kafka and issues one invoice per order. It reads only the
order ID, the total and the currency from each event and ignores every other field, so producers can
add fields without breaking it.

## Consumer lag

If invoices arrive late, check the consumer group `billing-worker` for lag. The worker processes one
message at a time; scaling out beyond the number of partitions does not help.

## Replaying events

To re-issue invoices after an incident, reset the consumer group offset to the first affected message.
Invoices are keyed by order, so a replay overwrites rather than duplicates them.

## Finance actions

Finance can attach an `action` header to an order event, for example `discount` or `credit`. The worker
looks up the matching adjustment by name at run time, so a typo in the header raises an error and the
message is retried.

## Due dates

Invoices are due 14 days after issue. The value comes from the `invoices` section of the worker
configuration.
