import json
import sqlite3
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from omni.briefing import omni_brief, omni_search
from omni.envs import Service, ToolError
from omni.extract.common import sha
from omni.schemas import (
    DESCRIPTIONS,
    BriefInput,
    CommitInput,
    FeedbackInput,
    GetInput,
    ImpactInput,
    ProposeInput,
    ReadSymbolInput,
    ReviewInput,
    SearchInput,
    TraceInput,
)
from omni.trust import lower_bound, node_trust


def like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def candidates(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [{"id": r["id"], "key": r["canonical_key"], "kind": r["kind"], "title": r["title"]} for r in rows[:10]]


def resolve_node(db: sqlite3.Connection, ref: str) -> sqlite3.Row:
    live = "SELECT * FROM nodes WHERE state NOT IN ('tombstoned') AND "
    alias = db.execute("SELECT new_id FROM aliases WHERE old_id = ?", (ref,)).fetchone()
    for query, value in ((live + "id = ?", alias[0] if alias else ref), (live + "canonical_key = ?", ref)):
        row: sqlite3.Row | None = db.execute(query, (value,)).fetchone()
        if row is not None:
            return row
    for query, value in ((live + "canonical_key LIKE ? ESCAPE '\\' ORDER BY length(canonical_key)", "%" + like(ref)),
                         (live + "title = ? ORDER BY kind", ref),
                         (live + "(canonical_key LIKE ? ESCAPE '\\' OR title LIKE ? ESCAPE '\\') ORDER BY length(canonical_key)", None)):
        args = (value,) if value is not None else ("%" + like(ref) + "%", "%" + like(ref) + "%")
        rows: list[sqlite3.Row] = db.execute(query, args).fetchall()
        if len(rows) == 1:
            return rows[0]
        if rows:
            raise ToolError("ambiguous", f"{ref} matches {len(rows)} nodes", candidates(rows))
    raise ToolError("not_found", f"no live node matches {ref}")


def revision(db: sqlite3.Connection, node: sqlite3.Row) -> sqlite3.Row:
    row: sqlite3.Row = db.execute("SELECT * FROM node_revisions WHERE id = ?", (node["current_rev"],)).fetchone()
    return row


def location(db: sqlite3.Connection, node: sqlite3.Row) -> dict[str, Any]:
    fields = json.loads(revision(db, node)["fields"])
    return {"path": fields.get("path"), "lines": fields.get("lines")}


def edges_of(db: sqlite3.Connection, node_id: str) -> dict[str, list[dict[str, Any]]]:
    found: dict[str, list[dict[str, Any]]] = {}
    for direction, mine, other in (("out", "src", "dst"), ("in", "dst", "src")):
        rows = db.execute(f"SELECT e.predicate, e.confidence, n.id, n.canonical_key, n.title FROM edges e JOIN nodes n ON n.id = e.{other}"
                          f" WHERE e.{mine} = ? AND e.state = 'active' AND n.state != 'tombstoned' LIMIT 100", (node_id,)).fetchall()
        for row in rows:
            found.setdefault(f"{row[0]}:{direction}", []).append({"id": row[2], "key": row[3], "title": row[4], "confidence": round(row[1], 3)})
    return found


def trust_of_node(service: Service, db: sqlite3.Connection, node: sqlite3.Row) -> dict[str, Any]:
    if node["kind"] == "claim" and node["subtype"] != "rule":
        a, b, verified = node_trust(db, node["id"], service.clock.now())
    else:
        a, b, verified = node["trust_a"], node["trust_b"], node["kind"] == "claim"
    return {"lower_bound": round(lower_bound(a, b), 4), "mean": round(a / (a + b), 4), "alpha": round(a, 4), "beta": round(b, 4),
            "verified": verified}


def omni_get(service: Service, args: GetInput) -> dict[str, Any]:
    db = service.db(service.env_for(args.workspace_path))
    node = resolve_node(db, args.id)
    rev = revision(db, node)
    result = {"id": node["id"], "key": node["canonical_key"], "kind": node["kind"], "subtype": node["subtype"], "title": node["title"],
              "state": node["state"], "location": location(db, node), "body": rev["body"], "fields": json.loads(rev["fields"]),
              "revision": {"id": rev["id"], "version": rev["version"]}, "edges": edges_of(db, node["id"]),
              "trust": trust_of_node(service, db, node)}
    if node["kind"] == "skill":
        rows = db.execute("SELECT n.title, r.body FROM nodes n JOIN node_revisions r ON r.id = n.current_rev WHERE n.canonical_key LIKE ?"
                          " AND n.state = 'active' ORDER BY r.span", (node["canonical_key"] + "#%",)).fetchall()
        result["playbook"] = "\n\n".join(f"## {r[0]}\n{r[1]}" for r in rows)
    if args.history:
        result["history"] = [dict(r) for r in db.execute("SELECT id, version, content_hash, created_at FROM node_revisions"
                                                         " WHERE node_id = ? ORDER BY version", (node["id"],))]
    return result


def omni_read_symbol(service: Service, args: ReadSymbolInput) -> dict[str, Any]:
    env = service.env_for(args.workspace_path)
    db = service.db(env)
    ref = args.id or (f"{args.project}:%#{args.name}" if args.project else args.name)
    if ref is None:
        raise ToolError("not_found", "give id or project and name")
    node = resolve_node(db, ref) if "%" not in ref else resolve_node(db, ref.split("%")[-1].lstrip("#"))
    rev = revision(db, node)
    fields = json.loads(rev["fields"])
    project = db.execute("SELECT name FROM projects WHERE id = ?", (node["project_id"],)).fetchone()
    root = next((Path(e["path"]) for e in service.registry().values() if project and e["name"] == project[0] and e["env"] == env), None)
    if root is None or "lines" not in fields:
        raise ToolError("not_found", f"{node['canonical_key']} has no source span")
    relative = node["canonical_key"].split(":", 1)[1].split("#")[0]
    lines = (root / relative).read_text(encoding="utf-8", errors="replace").splitlines()
    start, end = fields["lines"]
    first, last = max(1, start - args.context_lines), min(len(lines), end + args.context_lines)
    drift = sha("\n".join(lines[start - 1 : end]).strip()) != rev["content_hash"]
    return {"id": node["id"], "key": node["canonical_key"], "path": fields.get("path"), "lines": [first, last],
            "code": "\n".join(lines[first - 1 : last]), "drift": drift}


def not_built(service: Service, args: BaseModel) -> dict[str, Any]:
    raise ToolError("not_implemented", f"{type(args).__name__} is planned for a later milestone")


TOOLS: dict[str, tuple[type[BaseModel], Any]] = {
    "omni_brief": (BriefInput, omni_brief),
    "omni_search": (SearchInput, omni_search),
    "omni_get": (GetInput, omni_get),
    "omni_read_symbol": (ReadSymbolInput, omni_read_symbol),
}
TOOLS |= {name: (model, not_built) for name, (_, model) in DESCRIPTIONS.items() if name not in TOOLS}


def dispatch(service: Service, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    from omni.commit import omni_commit_knowledge
    from omni.feedback import omni_feedback, omni_review_queue
    from omni.impact import omni_impact, omni_trace
    from omni.knowledge import omni_propose_knowledge

    tools = TOOLS | {"omni_impact": (ImpactInput, omni_impact), "omni_trace": (TraceInput, omni_trace),
                     "omni_propose_knowledge": (ProposeInput, omni_propose_knowledge), "omni_commit_knowledge": (CommitInput, omni_commit_knowledge),
                     "omni_feedback": (FeedbackInput, omni_feedback), "omni_review_queue": (ReviewInput, omni_review_queue)}
    if name not in tools:
        raise ToolError("not_found", f"unknown tool {name}")
    model, handler = tools[name]
    result: dict[str, Any] = handler(service, model.model_validate(arguments))
    return result
