---
name: omnigraph
description: Queries the local OmniGraph code and knowledge graph through the omni CLI. Use first before grepping, listing directories, or reading files broadly when investigating, editing, debugging, or tracing cross-file or cross-service impact, contracts, team rules, and known gotchas.
---

# OmniGraph

OmniGraph indexes the workspace's repositories, contracts, rules, and team knowledge. Run these commands from the workspace (or pass `--workspace <path>`).

1. Start every task with one brief and follow every mandatory rule it prints:
   `omni brief "<the task in one sentence>" --intent edit` (use `--intent debug` for failures or stack traces).
2. Stay in OmniGraph for lookup and cross-service tracing instead of grepping or browsing directories:
   - `omni impact "<symbol, file or contract>"`: callers and cross-service dependents with path, lines, and evidence.
   - `omni read "<symbol id>"`: exact live source span of a symbol from the brief.
   - `omni search "<text>"` and `omni trace "<start>" "<end>"`: ranked search and named paths.
   - `omni get "<id>"`: a skill playbook, document section, or claim named in the brief.
3. Trust OmniGraph's verified paths, signatures, and contracts. Do NOT list directories, run broad greps, or read sibling/config files (`tsconfig`, linters, unrelated routes or services) unless `omni` returns empty, reports an unindexed language, or fails.
4. Read a whole file only when you are about to edit it (or when `omni read` does not cover what you need to edit).
5. Do NOT run `omni sync` at the end of a task; run `omni sync` only if you need another `omni` query after editing files.
