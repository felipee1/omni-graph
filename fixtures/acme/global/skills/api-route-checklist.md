---
name: api-route-checklist
triggers: ["api route", "add an endpoint", "route review"]
summary: Review list for a new HTTP route before it is merged.
---

# API route checklist

## Before merging

- The route path starts with `/v1/`.
- The handler only translates HTTP to a business call; logic lives in the service module.
- Errors map to 404 for missing resources and 422 for invalid input.
- The OpenAPI document lists the operation.
- A test covers the success path and one error path.
