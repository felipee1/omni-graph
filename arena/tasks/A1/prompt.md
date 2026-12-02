Add a `total_cents` field to the order-created event and move its consumers to read `total_cents`. Keep `total` in the event during the migration so nothing breaks.
