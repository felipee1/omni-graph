import json
import sqlite3
from typing import Any

from omni.clock import ulid
from omni.envs import Service, ToolError
from omni.schemas import FeedbackInput, ReviewInput
from omni.tools import resolve_node
from omni.trust import lower_bound, node_trust

TRUST_VERDICTS = {"helpful", "incorrect", "outdated"}


def trust_view(db: sqlite3.Connection, node_id: str, now: int) -> dict[str, Any]:
    a, b, verified = node_trust(db, node_id, now)
    return {"lower_bound": round(lower_bound(a, b), 4), "mean": round(a / (a + b), 4), "verified": verified}


def record(db: sqlite3.Connection, args: FeedbackInput, node: sqlite3.Row, verdict: str, note: str, now: int) -> None:
    db.execute("INSERT INTO feedback (id, retrieval_id, target_id, target_type, session_id, verdict, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
               (ulid(now), args.retrieval_id, node["id"], node["kind"], args.session_id, verdict, note, now))
    if verdict == "helpful":
        origin = db.execute("SELECT json_extract(r.fields, '$.session') FROM node_revisions r WHERE r.id = ?", (node["current_rev"],)).fetchone()[0]
        if origin != args.session_id:
            db.execute("UPDATE nodes SET state = 'active' WHERE id = ? AND state = 'proposed'", (node["id"],))


def benchmark_case(db: sqlite3.Connection, args: FeedbackInput, item: Any, now: int) -> None:
    query = db.execute("SELECT query, intent FROM retrievals WHERE id = ?", (args.retrieval_id,)).fetchone()
    payload = {"retrieval_id": args.retrieval_id, "query": query[0] if query else "", "intent": query[1] if query else "",
               "expected": item.item_id, "verdict": item.verdict, "note": item.note}
    db.execute("INSERT INTO jobs (id, kind, payload, state, created_at) VALUES (?, 'benchmark_case', ?, 'open', ?)",
               (ulid(now), json.dumps(payload), now))


def omni_feedback(service: Service, args: FeedbackInput) -> dict[str, Any]:
    env = service.env_for(args.workspace_path)

    def work(db: sqlite3.Connection) -> dict[str, Any]:
        now = service.clock.now()
        changed = []
        for item in args.verdicts:
            if item.verdict == "missing" or (item.note and item.verdict in {"incorrect", "irrelevant"}):
                benchmark_case(db, args, item, now)
            if item.verdict == "missing":
                continue
            node = resolve_node(db, item.item_id)
            before = trust_view(db, node["id"], now)
            verdicts = [item.verdict] + (["used_success"] if args.outcome and args.outcome.get("success") and item.verdict == "helpful" else [])
            for verdict in verdicts:
                record(db, args, node, verdict, item.note, now)
            changed.append({"item_id": node["id"], "verdict": item.verdict, "trust_before": before, "trust_after": trust_view(db, node["id"], now),
                            "trust_changed": item.verdict in TRUST_VERDICTS})
        return {"retrieval_id": args.retrieval_id, "changed": changed}

    if service.db(env).execute("SELECT 1 FROM retrievals WHERE id = ?", (args.retrieval_id,)).fetchone() is None:
        service.writer.call(env, lambda db: None)
    if service.db(env).execute("SELECT 1 FROM retrievals WHERE id = ?", (args.retrieval_id,)).fetchone() is None:
        raise ToolError("not_found", f"no retrieval {args.retrieval_id}")
    return dict(service.writer.call(env, work))


def stale_items(db: sqlite3.Connection, limit: int) -> list[dict[str, Any]]:
    rows = db.execute("SELECT j.id, j.payload FROM jobs j WHERE j.kind = 'reverify' AND j.state = 'open' ORDER BY j.created_at LIMIT ?", (limit,))
    return [{"kind": "stale", "job": r[0], **json.loads(r[1]), "action": "omni_propose_knowledge (ENHANCE or SUPERSEDE) or confirm with omni_feedback"}
            for r in rows]


def link_items(db: sqlite3.Connection, limit: int) -> list[dict[str, Any]]:
    rows = db.execute("SELECT s.canonical_key, d.canonical_key, c.predicate, c.p FROM link_candidates c JOIN nodes s ON s.id = c.src"
                      " JOIN nodes d ON d.id = c.dst WHERE c.state = 'open' AND c.predicate != 'calls' ORDER BY abs(c.p - 0.5) LIMIT ?", (limit,))
    return [{"kind": "links", "src": r[0], "dst": r[1], "predicate": r[2], "p": round(r[3], 3)} for r in rows]


def conflict_items(db: sqlite3.Connection, limit: int) -> list[dict[str, Any]]:
    rows = db.execute("SELECT s.id, s.title, d.id, d.title FROM edges e JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst"
                      " WHERE e.predicate = 'contradicts' AND e.state = 'active' LIMIT ?", (limit,))
    return [{"kind": "conflicts", "a": {"id": r[0], "statement": r[1]}, "b": {"id": r[2], "statement": r[3]}} for r in rows]


def job_items(db: sqlite3.Connection, kind: str, limit: int) -> list[dict[str, Any]]:
    kinds = {"jobs": None, "merges": "merge_proposal", "extract": "extract"}
    query = "SELECT id, kind, payload, state FROM jobs WHERE kind != 'proposal'" + (" AND kind = ?" if kinds[kind] else "") + " LIMIT ?"
    rows = db.execute(query, (kinds[kind], limit) if kinds[kind] else (limit,))
    found = [{"kind": r[1], "job": r[0], "state": r[3], **json.loads(r[2])} for r in rows]
    return sorted(found, key=lambda item: item.get("gates", {}).get("priority") != "high")


def omni_review_queue(service: Service, args: ReviewInput) -> dict[str, Any]:
    db = service.db(service.env_for(args.workspace_path))
    kinds = [args.kind] if args.kind else ["merges", "stale", "conflicts", "links"]
    items: list[dict[str, Any]] = []
    for kind in kinds:
        source = {"stale": stale_items, "links": link_items, "conflicts": conflict_items}.get(kind)
        items += source(db, args.limit) if source else job_items(db, kind, args.limit)
    return {"items": items[: args.limit], "truncated": len(items) > args.limit}
