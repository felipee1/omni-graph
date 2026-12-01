---
title: Event and API changes are additive
applies_to:
  - "**/events.py"
  - "**/openapi.json"
  - "**/api/**"
---

# Event and API changes are additive

Fields in published events and HTTP responses are never renamed or removed in place. Add the new field,
ship every consumer, then remove the old field in a later release. Consumers live in other repositories,
so check every consumer before changing a payload.
