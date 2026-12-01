# billing-worker

Kafka consumer that turns order events into invoices and announces each issued invoice.

- Topics are configured in `config/app.yml`.
- Money helpers come from `acme-common`.
- Operations: see `docs/runbook.md`.
