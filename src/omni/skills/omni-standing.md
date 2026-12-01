# OmniGraph standing instruction

Before each task, call `omni_brief` with the workspace path and an intent. Follow the mandatory rules it
returns. Fetch a skill playbook with `omni_get` only when the skill applies. After the task, report the
outcome with `omni_feedback`.

```omni-calls
omni_brief {"query": "<the task in one sentence>", "workspace_path": "<absolute workspace path>", "intent": "edit"}
omni_get {"id": "<skill or section id from the brief>", "workspace_path": "<absolute workspace path>"}
omni_feedback {"retrieval_id": "<retrieval_id from the brief>", "workspace_path": "<absolute workspace path>", "verdicts": [{"item_id": "<id>", "verdict": "helpful"}], "outcome": {"success": true, "evidence": "tests passed"}}
```
