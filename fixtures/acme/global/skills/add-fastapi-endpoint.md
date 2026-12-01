---
name: add-fastapi-endpoint
triggers: ["add an endpoint", "new FastAPI route", "expose an API"]
summary: Add a route to a FastAPI service with its handler, tests and spec entry.
---

# Add a FastAPI endpoint

## Steps

1. Write the business function in the service module first, without FastAPI types.
2. Add the route in `app/routes.py` with `@router.<method>("/v1/...")` and call the business function.
3. Map domain errors to `HTTPException` in the route, never inside the business function.
4. Add the operation to `openapi.json` with an `operationId` equal to the handler name.
5. Add a test that calls the business function and one that calls the route.

## Status codes

Creation returns 201, reads return 200, missing resources return 404.
