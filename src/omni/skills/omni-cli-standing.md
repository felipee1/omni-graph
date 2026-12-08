# OmniGraph standing instruction (CLI)

Before grepping or reading files broadly, run `omni brief "<the task in one sentence>" --intent edit` (or `--intent debug`)
in the terminal from the workspace. Follow the mandatory rules it prints. Then, only when needed:

- `omni impact "<symbol, file or contract>"`: callers and cross-service dependents, with file, lines and evidence
- `omni read "<symbol id>"`: the live source span of one symbol
- `omni search "<text>"` and `omni trace "<start>" "<end>"`: ranked search and named paths
- `omni get "<id>"`: a skill playbook, section or claim

Fall back to grep and file reads only for what these do not cover.
