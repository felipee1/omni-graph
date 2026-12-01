---
name: omni-sleep
triggers: ["/omni-sleep", "consolidate knowledge"]
summary: Review consolidation proposals prepared by the sleep path and approve or reject each one.
---

# /omni-sleep

Run only when the user asks. Each proposal lists its sources, the gate report and a diff. Approve one only after
the user agrees; pass `content` to approve an edited version, which goes through the gates again. Every approval is a
batch that `omni rollback <batch_id>` restores exactly.

```omni-calls
omni_review_queue {"workspace_path": "<absolute workspace path>", "kind": "merges", "limit": 5}
omni_commit_knowledge {"proposal_id": "<job of the review item>", "workspace_path": "<absolute workspace path>", "ops": [{"op": "APPROVE"}]}
omni_search {"query": "<topic of the proposal>", "workspace_path": "<absolute workspace path>", "limit": 10}
omni_read_symbol {"id": "<symbol id named in the proposal>", "workspace_path": "<absolute workspace path>", "context_lines": 3}
omni_ingest_external {"name": "<source name>", "source": "<path or URL>", "workspace_path": "<absolute workspace path>"}
```
