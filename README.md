# OmniGraph v2

A local-first knowledge engine for IDE agents, served over MCP. It indexes code, cross-repo
contracts, documents and learned knowledge into one SQLite file per environment and answers a
budgeted pre-task brief.

Design: `docs/RFC.md`. Definition of done: `docs/PLAN.md`. Measurements and open questions:
`docs/FINDINGS.md`.

## Develop

```powershell
uv sync
uv run omni goals --milestone M0
```
