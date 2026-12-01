# orders-api

The Acme order service. FastAPI application exposing the order endpoints and publishing order events
to Kafka.

## Running locally

Copy `.env.example` to `.env`, start Kafka and PostgreSQL with `docker compose up`, then run
`uvicorn app.main:app --reload`.

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| POST | /v1/orders | create an order from a cart |
| GET | /v1/orders/{order_id} | read a live order |
| POST | /v1/orders/{order_id}/cancel | cancel an unpaid order |
| GET | /v1/archive/orders/{order_id} | read an archived order |

The full contract is in `openapi.json`.

## Tests

`pytest` from the repository root. The tests replace the Kafka publisher with an in-memory one.
