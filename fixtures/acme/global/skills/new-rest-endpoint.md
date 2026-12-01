---
name: new-rest-endpoint
triggers: ["new REST endpoint", "add an endpoint", "create an API route"]
summary: Checklist for adding a REST endpoint to any Acme Python service.
---

# New REST endpoint

## Checklist

1. Agree the path and payload with the consuming team before writing code.
2. Add the route and its handler.
3. Return 200 with the created resource for creation requests.
4. Update the OpenAPI document.
5. Tell the storefront team if the endpoint is public.
