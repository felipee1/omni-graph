---
name: omnigraph
description: Queries the local OmniGraph code and knowledge graph through the omni CLI. Use before grepping or reading files broadly when investigating, editing or debugging code, or when tracing callers, cross-file or cross-service impact, contracts, team rules and known gotchas.
---

# OmniGraph

OmniGraph indexes the workspace's repositories, contracts and team knowledge. Run the commands in the terminal from
the workspace (or pass `--workspace <path>`).

1. Start every task with one brief and follow the mandatory rules it prints:
   `omni brief "<the task in one sentence>" --intent edit` (use `--intent debug` for failures and stack traces).
2. Then, only when needed:
   - `omni impact "<symbol, file or contract>"`: callers and cross-service dependents, with file, lines and evidence.
   - `omni read "<symbol id>"`: the live source span of one symbol from the brief.
   - `omni search "<text>"`: ranked search over code, contracts and documents.
   - `omni trace "<start>" "<end>"`: how two symbols or contracts are connected.
   - `omni get "<id>"`: a skill playbook, document section or claim named in the brief.
3. Fall back to grep and file reads only for what these commands do not cover, such as a language the brief lists
   as not indexed.
4. After changing files, run `omni sync` so the next brief sees the change.
