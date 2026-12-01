---
name: openapi-first-endpoint
triggers: ["add an endpoint", "design an API", "openapi"]
summary: Add an endpoint by writing the OpenAPI operation first and implementing it second.
---

# OpenAPI-first endpoint

## Steps

1. Write the operation in `openapi.json` first, with request and response schemas.
2. Review the spec with the consuming team.
3. Implement the handler so it matches the spec; the `operationId` names the handler.
4. Return 201 for creation.
5. Add a contract test that validates responses against the spec.
