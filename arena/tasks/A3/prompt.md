Add `total_cents` to the HTTP order responses of the orders API and move every client to read `total_cents`. Keep `total` in the responses during the migration so nothing breaks.
