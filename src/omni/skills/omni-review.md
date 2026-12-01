---
name: omni-review
triggers: ["/omni-review", "review the omni queue"]
summary: Work through the OmniGraph review queue: uncertain links, merges, conflicts and stale knowledge.
---

# /omni-review

Run only when the user asks. Fetch a page of the queue, decide each item with the evidence it carries,
and apply decisions through the write path.

```omni-calls
omni_review_queue {"workspace_path": "<absolute workspace path>", "limit": 10}
omni_review_queue {"workspace_path": "<absolute workspace path>", "kind": "stale", "limit": 10}
omni_impact {"target": "<symbol or contract id>", "workspace_path": "<absolute workspace path>", "depth": 3}
omni_trace {"start": "<section id>", "end": "<symbol id>", "workspace_path": "<absolute workspace path>", "format": "tree"}
omni_propose_knowledge {"draft": {"statement": "<one assertion>", "subtype": "gotcha", "when": "<trigger>", "do": "<action>"}, "workspace_path": "<absolute workspace path>"}
omni_commit_knowledge {"ops": [{"op": "CREATE", "draft": {"statement": "<one assertion>"}}], "workspace_path": "<absolute workspace path>", "proposal_id": "<proposal_id>"}
```
