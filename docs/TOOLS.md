# MCP tools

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
| `omni_ingest_external` | Planned: returns `not_implemented` in v1.0.0 |
| `omni_propose_knowledge` | Check a learned fact against existing knowledge and get a recommended operation |
| `omni_commit_knowledge` | Apply the chosen operations to a proposal |
| `omni_feedback` | Mark brief items helpful, irrelevant, incorrect, outdated or missing |
| `omni_review_queue` | Pending merges, re-verifications and link candidates |

Every tool takes `workspace_path`, which selects the environment of the repository (or folder of repositories) the
agent is working in.
