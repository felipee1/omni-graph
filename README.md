# OmniGraph v2

A local-first knowledge engine for IDE agents, served over MCP. It indexes code, cross-repo
contracts, documents and learned knowledge into one SQLite file per environment and answers a
budgeted pre-task brief. No API key is needed.

Design: `docs/RFC.md`. Definition of done: `docs/PLAN.md`. Measurements and open questions:
`docs/FINDINGS.md`.

## Install

```powershell
uv tool install .
omni init --profile en          # downloads pinned models to ~/.omni-graph/models
omni add path\to\repo-a path\to\repo-b --env work
```

## Connect an IDE

```json
{"mcpServers": {"omni": {"command": "omni", "args": ["mcp"]}}}
```

The proxy starts the daemon on first use. Agents call `omni_brief` first, with the workspace path.

## The five commands

| Command | What it does |
| --- | --- |
| `omni sync --env work` | reconcile changed, renamed and deleted files |
| `omni doctor --env work` | check the environment database |
| `omni tool omni_impact '{"target": "...", "workspace_path": "..."}'` | call any tool from the shell |
| `omni bench --suites retrieval,brief` | run the benchmark |
| `omni goals --milestone M4` | evaluate `goals.toml` |

## Develop

```powershell
uv sync
uv run pytest
uv run omni goals --milestone M4
```
