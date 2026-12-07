import hashlib
import heapq
import json
import re
import sqlite3
from collections import defaultdict
from typing import Any

from omni.envs import Service, ToolError
from omni.graph import Arc, load, yen
from omni.proof import coverage, proofs, schemas
from omni.schemas import ImpactInput, TraceInput
from omni.tools import resolve_node

INBOUND = ("calls", "inherits", "implements")
PRODUCE = ("exposes", "produces")


def callers(db: sqlite3.Connection, node: str, kind: str) -> list[tuple[str, str]]:
    predicates = INBOUND + (("imports",) if kind == "file" else ()) + (("consumes", *PRODUCE) if kind == "contract" else ())
    marks = ",".join("?" * len(predicates))
    return [(r[0], r[1]) for r in db.execute(f"SELECT src, predicate FROM edges WHERE dst = ? AND state = 'active' AND predicate IN ({marks})",
                                             (node, *predicates))]


def contracts_of(db: sqlite3.Connection, node: str) -> list[str]:
    return [r[0] for r in db.execute("SELECT dst FROM edges WHERE src = ? AND state = 'active' AND predicate IN ('exposes', 'produces')", (node,))]


def consumers(db: sqlite3.Connection, contract: str) -> list[str]:
    return [r[0] for r in db.execute("SELECT src FROM edges WHERE dst = ? AND state = 'active' AND predicate = 'consumes'", (contract,))]


def callees(db: sqlite3.Connection, node: str) -> list[str]:
    return [r[0] for r in db.execute("SELECT dst FROM edges WHERE src = ? AND state = 'active' AND predicate = 'calls'", (node,))]


def crossings(db: sqlite3.Connection, node: str) -> list[tuple[str, str]]:
    return [(contract, consumer) for contract in contracts_of(db, node) for consumer in consumers(db, contract)]


def traverse(db: sqlite3.Connection, target: str, depth: int, kind: str) -> tuple[dict[str, tuple[int, list[str]]], set[str]]:
    found: dict[str, tuple[int, list[str]]] = {target: (0, [])}
    crossed: set[str] = {target} if kind == "contract" else set()
    queue: list[tuple[int, str]] = [(0, target)]

    def reach(node: str, level: int, path: list[str]) -> None:
        if level <= depth and (node not in found or found[node][0] > level):
            found[node] = (level, path)
            heapq.heappush(queue, (level, node))

    for callee in callees(db, target):
        for contract, consumer in crossings(db, callee):
            crossed.add(contract)
            reach(consumer, 2, [f"calls {callee}", f"{contract} consumed by"])
    while queue:
        level, node = heapq.heappop(queue)
        if level != found[node][0] or level >= depth:
            continue
        path = found[node][1]
        for source, predicate in callers(db, node, kind):
            reach(source, level + 1, [*path, f"{predicate} by"])
        for contract, consumer in crossings(db, node):
            crossed.add(contract)
            reach(consumer, level + 1, [*path, f"{contract} consumed by"])
    return {k: v for k, v in found.items() if k != target}, crossed

def dynamic_sites(db: sqlite3.Connection, names: dict[str, str]) -> list[dict[str, Any]]:
    sites = []
    rows = db.execute("SELECT u.locator, u.refs, p.name FROM extraction_units u JOIN projects p ON p.id = u.project_id"
                      " WHERE u.state = 'active' AND u.role = 'code'")
    for locator, refs, project in rows:
        data = json.loads(refs)
        constants = {n: s.get("entries", {}) for n, s in data.get("symbols", {}).items()}
        for symbol, info in data.get("symbols", {}).items():
            for call in info.get("calls", []):
                reach = possible_targets(call, constants, project, names)
                if reach:
                    sites.append({"site": f"{project}:{locator}#{symbol}", "line": call["line"], "call": call["callee"], "may_reach": sorted(reach)})
    return sites


def possible_targets(call: dict[str, Any], constants: dict[str, dict[str, str]], project: str, names: dict[str, str]) -> set[str]:
    if call.get("dynamic") == "getattr":
        prefix = re.sub(r"^f?[\"']|\{.*$", "", str(call.get("pattern", "")))
        return {key for key, title in names.items() if key.startswith(project + ":") and title.rsplit(".", 1)[-1].startswith(prefix) and prefix}
    if call.get("dynamic") == "subscript":
        handlers = set(constants.get(str(call.get("registry")), {}).values())
        return {key for key, title in names.items() if key.startswith(project + ":") and title in handlers}
    return set()


def omni_impact(service: Service, args: ImpactInput) -> dict[str, Any]:
    env = service.env_for(args.workspace_path)
    db = service.db(env)
    node = resolve_node(db, args.target)
    found, crossed = traverse(db, node["id"], args.depth, node["kind"])
    sources = service.sources(env)
    rows = {r["id"]: r for r in db.execute(f"SELECT n.id, n.canonical_key, n.kind, n.title, p.name AS project FROM nodes n LEFT JOIN projects p"
                                          f" ON p.id = n.project_id WHERE n.id IN ({','.join('?' * len(found))})", list(found))} if found else {}
    listed = [n for n in found if n in rows and rows[n]["kind"] in {"symbol", "file"}]
    proof = proofs(db, {s.project_id: s.root for s in sources if s.project_id}, listed, {node["id"], *found, *crossed}) if listed else {}
    known: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for node_id, (level, path) in sorted(found.items(), key=lambda pair: pair[1][0]):
        if node_id in listed:
            row = rows[node_id]
            known[row["project"]].append({"id": node_id, "key": row["canonical_key"], "title": row["title"], "depth": level,
                                          "via": [node["title"], *path, row["title"]], **proof.get(node_id, {})})
    keys = {row["canonical_key"] for row in rows.values()} | {node["canonical_key"]}
    names = {r[0]: r[1] for r in db.execute("SELECT canonical_key, title FROM nodes WHERE kind = 'symbol' AND state = 'active'")}
    unknown = [s for s in dynamic_sites(db, names) if set(s["may_reach"]) & keys]
    unknown += [{"site": r[0], "candidate_for": r[1], "p": round(r[2], 3)} for r in db.execute(
        f"SELECT s.canonical_key, d.canonical_key, c.p FROM link_candidates c JOIN nodes s ON s.id = c.src JOIN nodes d ON d.id = c.dst"
        f" WHERE c.state = 'open' AND c.dst IN ({','.join('?' * (len(found) + len(crossed) + 1))})", [node["id"], *found, *crossed])]
    total = sum(len(v) for v in known.values())
    contracts = crossed | set(contracts_of(db, node["id"]))
    verdict = "no known dependents" if not total and not unknown else (
        f"{total} known dependents in {len(known)} projects; {len(unknown)} call sites could not be resolved statically")
    return {"target": {"id": node["id"], "key": node["canonical_key"]}, "known": dict(known), "unknown_coverage": unknown,
            "contracts": sorted(r[0] for r in db.execute(f"SELECT canonical_key FROM nodes WHERE id IN ({','.join('?' * len(crossed))})", list(crossed))) if crossed else [],
            "schemas": schemas(db, contracts) if contracts else [], "coverage": coverage(db, [s.root for s in sources]), "verdict": verdict}


def resolve_reference(db: sqlite3.Connection, reference: str) -> sqlite3.Row:
    if "#" in reference and not reference.startswith(("doc:", "skill:")) and ":" not in reference.split("#")[0]:
        path, heading = reference.split("#", 1)
        rows: list[sqlite3.Row] = db.execute("SELECT * FROM nodes WHERE state = 'active' AND canonical_key LIKE ? ESCAPE '\\'",
                          (f"doc:%{path}#%{heading}",)).fetchall()
        if len(rows) == 1:
            return rows[0]
    parts = reference.split()
    if len(parts) == 2:
        rows = list(db.execute("SELECT n.* FROM nodes n JOIN projects p ON p.id = n.project_id WHERE p.name = ? AND n.title = ? AND n.state = 'active'",
                          parts))
        if len(rows) == 1:
            return rows[0]
    return resolve_node(db, reference)


def render(path: list[tuple[str, Arc]], names: dict[str, tuple[str, str, str]]) -> str:
    def label(node: str) -> str:
        title, kind, location = names.get(node, (node, "", ""))
        return f"{title} ({kind}{', ' + location if location else ''})"

    parts = [label(path[0][0])] if path else []
    for _, arc in path:
        parts.append(f"  {'->' if arc.direction == 'out' else '<-'} {arc.predicate} {'->' if arc.direction == 'out' else '<-'} {label(arc.target)}")
    return "\n".join(parts)


def node_labels(db: sqlite3.Connection, ids: set[str]) -> dict[str, tuple[str, str, str]]:
    if not ids:
        return {}
    rows = db.execute(f"SELECT n.id, n.title, n.kind, r.fields FROM nodes n JOIN node_revisions r ON r.id = n.current_rev"
                      f" WHERE n.id IN ({','.join('?' * len(ids))})", list(ids)).fetchall()
    found = {}
    for node_id, title, kind, fields in rows:
        data = json.loads(fields)
        lines = data.get("lines")
        found[node_id] = (title, kind, f"{data.get('path')}:L{lines[0]}-L{lines[1]}" if lines and data.get("path") else "")
    return found


def omni_trace(service: Service, args: TraceInput) -> dict[str, Any]:
    db = service.db(service.env_for(args.workspace_path))
    start = resolve_reference(db, args.start)
    if args.end is None:
        raise ToolError("not_found", "omni_trace without an end node returns a tree in a later milestone; give end")
    end = resolve_reference(db, args.end)
    graph = load(db, [start["id"]], args.max_depth, "explore", set(args.predicates) if args.predicates else None)
    paths = yen(graph, start["id"], end["id"], args.k, args.max_depth)
    names = node_labels(db, {n for p in paths for n, _ in p} | {a.target for p in paths for _, a in p})
    rendered = [render(p, names) for p in paths]
    if args.format == "mermaid":
        rendered = [mermaid(p, names) for p in paths]
    return {"start": start["canonical_key"], "end": end["canonical_key"], "paths": rendered,
            "nodes": [[{"id": n, "title": names.get(n, (n, "", ""))[0]} for n in [p[0][0], *[a.target for _, a in p]]] for p in paths if p],
            "found": bool(paths), "truncated": "depth limit" if not paths else ""}


def mermaid(path: list[tuple[str, Arc]], names: dict[str, tuple[str, str, str]]) -> str:
    def ident(node: str) -> str:
        return "n" + hashlib.sha1(node.encode("utf-8")).hexdigest()[:16]

    lines = ["graph LR"]
    for node, arc in path:
        left, right = names.get(node, (node, "", ""))[0], names.get(arc.target, (arc.target, "", ""))[0]
        lines.append(f'  {ident(node)}["{left.replace(chr(34), chr(39))}"] -->|{arc.predicate}| {ident(arc.target)}["{right.replace(chr(34), chr(39))}"]')
    return "\n".join(lines)
