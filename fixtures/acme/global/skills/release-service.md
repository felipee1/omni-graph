---
name: release-service
triggers: ["release", "deploy a service", "ship a version"]
summary: Release a service: version bump, changelog, tag and deploy.
---

# Release a service

## Steps

1. Bump the version in the manifest.
2. Write the changelog entry.
3. Tag the commit `v<version>` and push the tag.
4. The deploy pipeline picks up the tag; watch the health endpoint after deploy.
