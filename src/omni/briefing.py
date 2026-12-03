import json
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np

from omni.autosync import lazy_sync
from omni.brief import known_routes, mandatory, mmr, pack, stale_routes
from omni.clock import ulid
from omni.envs import Service, normal_root
from omni.retrieve import Candidate, calibration, describe, intent_of, ranked
from omni.schemas import BriefInput, SearchInput
from omni.store import epoch

IMPACT_LIMIT = 6
BUDGETS = {"recall": 1500, "understand": 2000, "edit": 2500, "debug": 2500, "explore": 2500}
ROUTES: dict[tuple[str, str], tuple[int, set[str]]] = {}


def search(service: Service, env: str, query: str, intent: str | None = None) -> tuple[list[Candidate], int]:
    reranker = service.reranker if service.options.reranker else None
    return ranked(service.db(env), service.vector_index(env), service.embedder, reranker, query, service.options, intent,
                  service.clock.now())


def item(candidate: Candidate) -> dict[str, Any]:
    row = candidate.row
    return {"id": candidate.node_id, "key": row.get("canonical_key"), "kind": row.get("kind"), "subtype": row.get("subtype"),
            "title": row.get("title"), "state": row.get("state"), "path": row.get("path"), "lines": row.get("lines"),
            "score": round(candidate.score, 4), "relevance": round(candidate.p, 4), "reason": candidate.reason,
            "slot": row.get("slot")}


def omni_search(service: Service, args: SearchInput) -> dict[str, Any]:
    env = service.env_for(args.workspace_path)
    lazy_sync(service, env, args.workspace_path)
    found, filtered = search(service, env, args.query)
    if args.kinds:
        found = [c for c in found if c.row.get("kind") in args.kinds]
    return {"items": [item(c) for c in found[: args.limit]], "filtered_below_relevance": filtered, "truncated": len(found) > args.limit}


def workspace_project(service: Service, workspace: str) -> str | None:
    registry, path = service.registry(), Path(workspace).resolve()
    entry = next((registry[key] for key in map(normal_root, [path, *path.parents]) if key in registry), None)
    if entry is None:
        inside = {e["name"] for e in service.entries_under(path)}
        return inside.pop() if len(inside) == 1 else None
    return str(entry["name"])


def rule_candidates(db: sqlite3.Connection, ids: list[str], present: set[str]) -> list[Candidate]:
    extra = []
    for node_id in ids:
        if node_id in present:
            continue
        rid = db.execute("SELECT MIN(c.rid) FROM chunks c JOIN nodes n ON n.current_rev = c.revision_id WHERE n.id = ?", (node_id,)).fetchone()[0]
        extra.append(Candidate(node_id, int(rid or 0), p=1.0, score=1.0, reason="governs the code being changed"))
    describe(db, extra)
    return extra


def log_retrieval(service: Service, env: str, retrieval_id: str, args: BriefInput, intent: str, kept: list[Candidate], session: str) -> None:
    now = service.clock.now()
    rows = [(retrieval_id, c.node_id, c.row.get("kind"), rank, json.dumps({"p": c.p, "trust": c.trust}), 1) for rank, c in enumerate(kept, 1)]

    def work(db: sqlite3.Connection) -> None:
        db.execute("INSERT INTO retrievals VALUES (?, ?, ?, ?, ?, ?)", (retrieval_id, session, args.query, intent, service.model_id, now))
        db.executemany("INSERT OR IGNORE INTO retrieval_items VALUES (?, ?, ?, ?, ?, ?)", rows)

    service.writer.submit(env, work)


def impact_map(db: sqlite3.Connection, found: list[Candidate], project: str | None, intent: str) -> list[Candidate]:
    from omni.impact import traverse

    anchor = next((c for c in found if c.row.get("kind") == "symbol" and str(c.row.get("path", "")).startswith(f"{project}/")), None)
    if intent != "edit" or anchor is None:
        return []
    reached, _ = traverse(db, anchor.node_id, 2, False)
    present = {c.node_id for c in found}
    rows = db.execute(f"SELECT n.id, MIN(c.rid), p.name FROM nodes n JOIN chunks c ON c.revision_id = n.current_rev JOIN projects p"
                      f" ON p.id = n.project_id WHERE n.id IN ({','.join('?' * len(reached))}) AND n.kind = 'symbol' GROUP BY n.id",
                      list(reached)).fetchall() if reached else []
    extra = [Candidate(r[0], int(r[1]), p=anchor.p, score=anchor.score * 0.5, reason=f"impact of {anchor.row['title']}: "
                       + " ".join(reached[r[0]][1])) for r in rows if r[2] != project and r[0] not in present]
    extra.sort(key=lambda c: reached[c.node_id][0])
    describe(db, extra[:IMPACT_LIMIT])
    return extra[:IMPACT_LIMIT]


def anchored_knowledge(db: sqlite3.Connection, found: list[Candidate]) -> list[Candidate]:
    focus = {c.node_id for c in found}
    marks = ",".join("?" * len(focus))
    if not focus:
        return []
    for _ in range(2):
        rows = db.execute(f"SELECT src, dst FROM edges WHERE state = 'active' AND predicate IN ('exposes', 'specifies', 'produces', 'consumes')"
                          f" AND (src IN ({marks}) OR dst IN ({marks}))", [*focus, *focus]).fetchall()
        focus |= {r[0] for r in rows} | {r[1] for r in rows}
        marks = ",".join("?" * len(focus))
    claims = db.execute(f"SELECT DISTINCT e.src, MIN(c.rid), d.title FROM edges e JOIN nodes n ON n.id = e.src JOIN nodes d ON d.id = e.dst"
                        f" JOIN chunks c ON c.revision_id = n.current_rev WHERE e.predicate = 'about' AND e.state = 'active'"
                        f" AND e.dst IN ({marks}) AND n.state IN ('proposed', 'active', 'stale') GROUP BY e.src", list(focus)).fetchall()
    present = {c.node_id for c in found}
    best = max((c.score for c in found), default=0.0)
    extra = [Candidate(r[0], int(r[1]), p=best, score=best * 0.5, reason=f"about {r[2]}") for r in claims if r[0] not in present]
    describe(db, extra)
    return extra


def brief_ratio(service: Service) -> float:
    if service.brief_ratio is not None:
        return service.brief_ratio
    return float(calibration(service.reranker.spec.name if service.options.reranker else "none").get("brief_ratio", 0.0))


def concise(found: list[Candidate], ratio: float, rules: list[str]) -> list[Candidate]:
    best = max((c.score for c in found if c.node_id not in rules), default=0.0)
    return [c for c in found if c.node_id in rules or c.score >= ratio * best]


def cached_routes(service: Service, env: str, db: sqlite3.Connection) -> set[str]:
    key, current = (str(service.home), env), epoch(db)
    if ROUTES.get(key, (-1, set()))[0] != current:
        ROUTES[key] = (current, known_routes(db))
    return ROUTES[key][1]


def pending_reviews(db: sqlite3.Connection) -> int:
    links = db.execute("SELECT COUNT(*) FROM link_candidates WHERE state = 'open' AND predicate != 'calls'").fetchone()[0]
    jobs = db.execute("SELECT COUNT(*) FROM jobs WHERE state = 'open' AND kind IN ('merge_proposal', 'reverify')").fetchone()[0]
    return int(links) + int(jobs)


def omni_brief(service: Service, args: BriefInput, session: str = "local") -> dict[str, Any]:
    env = service.env_for(args.workspace_path)
    lazy_sync(service, env, args.workspace_path)
    db = service.db(env)
    intent = intent_of(args.query, args.intent)
    found, filtered = search(service, env, args.query, intent)
    rules = mandatory(db, found, intent, workspace_project(service, args.workspace_path))
    extra = rule_candidates(db, rules, {c.node_id for c in found})
    found = concise(found, brief_ratio(service), rules)
    found += impact_map(db, found, workspace_project(service, args.workspace_path), intent)
    found += anchored_knowledge(db, found)
    index = service.vector_index(env)
    held = np.nonzero(np.isin(index.rids, [c.rid for c in found]))[0]
    vectors = {int(index.rids[i]): index.matrix[i] for i in held}
    ordered = extra + [c for c in found if c.node_id in rules] + mmr([c for c in found if c.node_id not in rules], vectors)
    retrieval_id = ulid(service.clock.now())
    footer = (f"---\nretrieval_id: {retrieval_id} | intent: {intent} | below relevance floor: {filtered}"
              f" | pending review: {pending_reviews(db)} (run /omni-review)")
    routes = cached_routes(service, env, db)
    text, kept = pack(ordered, args.token_budget or BUDGETS[intent], service.embedder.count_tokens, routes, footer)
    log_retrieval(service, env, retrieval_id, args, intent, kept, args.session_id)
    items = [item(c) | {"stale_routes": stale_routes(c, routes)} for c in kept]
    return {"retrieval_id": retrieval_id, "brief": text, "items": items, "tokens": service.embedder.count_tokens(text),
            "filtered": {"below_relevance": filtered}, "index": {"epoch": index.epoch, "builds": index.builds},
            "intent": intent, "vectors": int(np.asarray(index.rids).size)}
