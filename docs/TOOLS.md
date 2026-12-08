# Tools

Agents use these tools through CLI commands by default (`omni brief`, `omni search`, `omni get`, `omni read`,
`omni impact`, `omni trace`; see the `omnigraph` skill installed by `omni setup`). The same tools are served over MCP
by `omni mcp`, which is optional and needs the `omni-graph[mcp]` extra.

The tool schemas are generated from the code and live in the repository root: [TOOLS.md](../TOOLS.md). Regenerate them
with `uv run omni tools --markdown > TOOLS.md`; the install test (UC02) checks that the file matches the code.

| Tool | Use |
| --- | --- |
| `omni_brief` | Rules, skills, knowledge and code for a task, packed to a token budget (Markdown over MCP) |
| `omni_search` | Ranked items for a query |
| `omni_get` | One item with its revision and its edges |
| `omni_read_symbol` | The exact source of a symbol, with optional context lines |
| `omni_impact` | Dependents of a symbol, file or contract, with the path to each |
| `omni_trace` | The strongest paths between two items |
| `omni_ingest_external` | Queue a web page, Markdown file or OpenAPI spec (JSON or YAML) for indexing (public addresses only, 10 MB, 30 s); status in `omni_review_queue` with `kind=jobs` |
| `omni_propose_knowledge` | Check a learned fact against existing knowledge and get a recommended operation |
| `omni_commit_knowledge` | Apply the chosen operations to a proposal |
| `omni_feedback` | Mark brief items helpful, irrelevant, incorrect, outdated or missing |
| `omni_review_queue` | Pending merges, re-verifications and link candidates |
| `omni_write_skill` | Create or update a skill file (`<repo>/.omni/skills/` or the global folder) and index it at once; refuses near-duplicates (manifest cosine ≥ 0.65) and silent overwrites. Only on the user's explicit request |

Every tool takes `workspace_path`, which selects the environment of the repository (or folder of repositories) the
agent is working in.
