---
title: No secrets in repositories
applies_to:
  - "**"
---

# No secrets in repositories

Never commit credentials, tokens or connection strings with passwords. Configuration that differs per
deployment is read from environment variables, and every variable is listed with a safe example value
in `.env.example`.
