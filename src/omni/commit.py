import json
import sqlite3
from typing import Any

from omni.clock import ulid
from omni.envs import Service, ToolError
from omni.knowledge import (
    anchor_ids,
    check_choice,
    claim_draft,
    create,
    event,
    load_proposal,
    normalized,
    render,
)
from omni.records import EdgeDraft
from omni.schemas import ClaimDraft, CommitInput, Operation
from omni.store import Chunk, add_evidence, write_revision


def target_row(db: sqlite3.Connection, reference: str | None) -> sqlite3.Row:
    row: sqlite3.Row | None = db.execute(
        "SELECT n.*, r.fields AS rev_fields FROM nodes n JOIN node_revisions r ON r.id = n.current_rev WHERE n.id = ? AND n.kind = 'claim'",
        (reference,)).fetchone()
    if row is None:
        raise ToolError("not_found", f"no claim {reference}")
    return row


def independent(db: sqlite3.Connection, node: sqlite3.Row, session: str) -> bool:
    origin = json.loads(node["rev_fields"]).get("session")
    seen = db.execute("SELECT 1 FROM feedback WHERE target_id = ? AND session_id = ? AND verdict = 'equivalent'", (node["id"], session)).fetchone()
    return origin != session and seen is None


def activate(db: sqlite3.Connection, node_id: str, now: int) -> None:
    db.execute("UPDATE nodes SET state = 'active', updated_at = ? WHERE id = ? AND state = 'proposed'", (now, node_id))


def enhance(db: sqlite3.Connection, draft: ClaimDraft, op: Operation, context: dict[str, Any]) -> str:
    node = target_row(db, op.target)
    fields = json.loads(node["rev_fields"])
    slots = {k: v or fields.get("slots", {}).get(k, "") for k, v in draft.model_dump(exclude={"anchors"}).items()}
    merged = ClaimDraft(**slots)
    revision = claim_draft(merged, node["canonical_key"], tuple(fields.get("prior", [0.6, 3.0])), fields.get("session", ""), context["now"])
    revision.fields["created"] = fields.get("created", context["now"])
    write_revision(db, node["id"], revision, [Chunk(revision.body, context["tokens"], context["vector"])], context["model"], context["batch"],
                   context["now"])
    if independent(db, node, context["session"]):
        event(db, node["id"], context["session"], "equivalent", context["now"])
        activate(db, node["id"], context["now"])
    return str(node["id"])


def noop(db: sqlite3.Connection, op: Operation, context: dict[str, Any]) -> str:
    node = target_row(db, op.target)
    if independent(db, node, context["session"]):
        event(db, node["id"], context["session"], "equivalent", context["now"])
        activate(db, node["id"], context["now"])
    return str(node["id"])


def supersede(db: sqlite3.Connection, draft: ClaimDraft, op: Operation, context: dict[str, Any]) -> str:
    old = target_row(db, op.target)
    new_id = create(db, draft, op.model_copy(update={"sources": []}), context)
    new_key = db.execute("SELECT canonical_key FROM nodes WHERE id = ?", (new_id,)).fetchone()[0]
    add_evidence(db, EdgeDraft(src=new_key, dst=old["canonical_key"], predicate="supersedes", method="agent", producer="knowledge", p=1.0),
                 new_id, old["id"], None, context["now"])
    db.execute("DELETE FROM edges WHERE (src = ? OR dst = ?) AND predicate NOT IN ('supersedes', 'derived_from')", (old["id"], old["id"]))
    db.execute("UPDATE nodes SET state = 'superseded', superseded_by = ?, updated_at = ? WHERE id = ?", (new_id, context["now"], old["id"]))
    db.execute("INSERT OR REPLACE INTO aliases VALUES (?, ?)", (old["id"], new_id))
    event(db, old["id"], context["session"], "contradicted", context["now"])
    return new_id


def merge(db: sqlite3.Connection, draft: ClaimDraft, op: Operation, context: dict[str, Any]) -> str:
    target = enhance(db, draft, op, context)
    for source in op.sources:
        db.execute("UPDATE feedback SET target_id = ? WHERE target_id = ?", (target, source))
        db.execute("DELETE FROM edges WHERE (src = ? OR dst = ?) AND predicate NOT IN ('supersedes', 'derived_from')", (source, source))
        db.execute("UPDATE nodes SET state = 'superseded', superseded_by = ?, updated_at = ? WHERE id = ?", (target, context["now"], source))
        db.execute("INSERT OR REPLACE INTO aliases VALUES (?, ?)", (source, target))
    return target


def apply(db: sqlite3.Connection, op: Operation, draft: ClaimDraft, context: dict[str, Any]) -> dict[str, Any]:
    if op.op == "REJECT":
        return {"op": op.op, "id": None}
    handlers = {"CREATE": lambda: create(db, op.draft or draft, op, context), "ENHANCE": lambda: enhance(db, op.draft or draft, op, context),
                "NOOP": lambda: noop(db, op, context), "SUPERSEDE": lambda: supersede(db, op.draft or draft, op, context),
                "MERGE": lambda: merge(db, op.draft or draft, op, context)}
    if op.op not in handlers:
        raise ToolError("not_found", f"operation {op.op} is applied through the sleep path")
    return {"op": op.op, "id": handlers[op.op]()}


def omni_commit_knowledge(service: Service, args: CommitInput) -> dict[str, Any]:
    env = service.env_for(args.workspace_path)
    if args.ops and args.ops[0].op == "APPROVE":
        from omni.sleep import approve

        return approve(service, env, args.proposal_id, args.ops[0].content)
    payload = load_proposal(service, env, args.proposal_id)
    check_choice(payload, args.ops)
    draft = normalized(ClaimDraft(**payload["draft"]))
    text = render(draft)
    vector = service.embedder.embed([text])[0]
    context = {"session": args.session_id, "model": service.model_id, "tokens": service.embedder.count_tokens(text),
               "vector": vector.astype("float16").tobytes(), "anchors": anchor_ids(service.db(env), draft)}

    def work(db: sqlite3.Connection) -> dict[str, Any]:
        now = service.clock.now()
        batch = ulid(now)
        db.execute("INSERT INTO batches (id, kind, state, ops, created_at, applied_at) VALUES (?, 'write', 'applied', ?, ?, ?)",
                   (batch, json.dumps([op.model_dump() for op in args.ops]), now, now))
        results = [apply(db, op, draft, context | {"now": now, "batch": batch}) for op in args.ops]
        db.execute("UPDATE jobs SET state = 'done' WHERE id = ?", (args.proposal_id,))
        return {"batch_id": batch, "results": results}

    return dict(service.writer.call(env, work))
