---
name: http-handler-howto
triggers: ["http handler", "add an endpoint", "write a handler"]
summary: How to write an HTTP handler in an Acme service, including error handling.
---

# HTTP handler how-to

## Writing the handler

Put the handler in the routes module. Parse the body into domain objects, call the service function,
and convert the result to a dictionary. Raise `HTTPException` with 404 when the service reports a missing
resource. Generate the OpenAPI document from the code with FastAPI instead of editing it by hand.

## Testing

Use the FastAPI test client against the router.
