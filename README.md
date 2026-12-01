# OmniGraph v2

A local-first knowledge engine for IDE agents, served over MCP. It indexes code, cross-repo
contracts, documents and learned knowledge into one SQLite file per environment and answers a
budgeted pre-task brief. No API key is needed.

Design: `docs/RFC.md`. Definition of done: `docs/PLAN.md`. Measurements and open questions:
`docs/FINDINGS.md`.

## Install

```powershell
uvx omni-graph init              # downloads pinned models to ~/.omni-graph/models, checksums verified
uvx --from omni-graph omni add path\to\repo-a path\to\repo-b --env work
```

Or install the commands once with `uv tool install omni-graph`, then use `omni` directly.

## Connect an IDE

```json
{"mcpServers": {"omni": {"command": "omni", "args": ["mcp"]}}}
```

The proxy starts the daemon on first use. Agents call `omni_brief` first, with the workspace path. The 11 tools and
their parameters are listed in `TOOLS.md`, generated from the same models the daemon validates against.

## Commands

| Command | What it does |
| --- | --- |
| `omni sync --env work` | reconcile changed, renamed and deleted files |
| `omni doctor --env work` | check the environment database |
| `omni sql "SELECT ..." --env work` | read-only SQL for debugging (writes, `ATTACH` and `PRAGMA` writes are refused) |
| `omni sleep --env work` | snapshot the database, propose merges and skill consolidations, apply only safe ones |
| `omni rollback <batch> --env work` | restore the files and rows a batch changed |
| `omni promote <id> --env work` | copy a claim, rule, skill or mode to `global/sources/` for every environment |
| `omni tool omni_impact '{"target": "...", "workspace_path": "..."}'` | call any tool from the shell |
| `omni bench --suites retrieval,brief` | run the benchmark |
| `omni goals --milestone M7` | evaluate `goals.toml` |

Each environment is one SQLite file under `~/.omni-graph/envs/`; nothing crosses between environments except files
in `~/.omni-graph/global/sources/`.

## Develop

```powershell
uv sync
uv run pytest
uv run omni goals --milestone M7
```
