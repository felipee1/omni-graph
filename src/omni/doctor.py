import sqlite3
from pathlib import Path

from omni.autosync import pending_embed
from omni.envs import Service
from omni.ontology import INTENTS, PREDICATES
from omni.scan import file_hash
from omni.store import edge_confidence
from omni.vectors import VectorIndex, stored_checksum

DEAD = "('tombstoned', 'superseded')"
CHECKS = {
    "active edge to a dead or missing node": f"SELECT e.id FROM edges e JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst"
                                             f" WHERE e.state = 'active' AND (s.state IN {DEAD} OR d.state IN {DEAD})"
                                             " AND e.predicate NOT IN ('supersedes', 'derived_from')",
    "active edge without evidence": "SELECT e.id FROM edges e WHERE e.state = 'active'"
                                    " AND NOT EXISTS (SELECT 1 FROM edge_evidence v WHERE v.edge_id = e.id)",
    "chunk of a non-current revision": "SELECT c.rid FROM chunks c JOIN node_revisions r ON r.id = c.revision_id"
                                       " JOIN nodes n ON n.id = r.node_id WHERE n.current_rev != c.revision_id",
    "chunk without FTS row": "SELECT c.rid FROM chunks c WHERE NOT EXISTS (SELECT 1 FROM chunks_fts f WHERE f.rowid = c.rid)",
    "FTS row without chunk": "SELECT f.rowid FROM chunks_fts f WHERE NOT EXISTS (SELECT 1 FROM chunks c WHERE c.rid = f.rowid)",
    "tombstoned node with chunks": "SELECT n.id FROM nodes n JOIN chunks c ON c.revision_id = n.current_rev WHERE n.state = 'tombstoned'",
    "tombstoned node with edges": "SELECT n.id FROM nodes n JOIN edges e ON e.src = n.id OR e.dst = n.id WHERE n.state = 'tombstoned'",
    "vector of another dimension": "SELECT chunk_rid FROM chunk_vectors WHERE dim != (SELECT MAX(dim) FROM chunk_vectors)",
}


def confidence_findings(db: sqlite3.Connection) -> list[str]:
    found = []
    for edge_id, confidence in db.execute("SELECT id, confidence FROM edges WHERE state = 'active'").fetchall():
        if abs(edge_confidence(db, edge_id) - confidence) > 1e-6:
            found.append(f"edge confidence differs from evidence: {edge_id}")
    return found


def ontology_findings() -> list[str]:
    found = []
    for name, spec in PREDICATES.items():
        weights = spec["weights"]
        if not spec["producers"]:
            found.append(f"predicate without producer: {name}")
        if not isinstance(weights, dict) or set(weights) != set(INTENTS):
            found.append(f"predicate without weights for every intent: {name}")
    return found


def cycle_findings(db: sqlite3.Connection) -> list[str]:
    found: list[str] = []
    for name in [n for n, spec in PREDICATES.items() if spec.get("acyclic")]:
        graph: dict[str, list[str]] = {}
        for src, dst in db.execute("SELECT src, dst FROM edges WHERE predicate = ? AND state = 'active'", (name,)):
            graph.setdefault(src, []).append(dst)
        state: dict[str, int] = {}
        for start in graph:
            stack = [(start, iter(graph.get(start, [])))]
            state[start] = state.get(start, 1)
            while stack and not found:
                node, children = stack[-1]
                child = next(children, None)
                if child is None:
                    state[node] = 2
                    stack.pop()
                elif state.get(child) == 1:
                    found.append(f"cycle in acyclic predicate {name} at {child}")
                elif child not in state:
                    state[child] = 1
                    stack.append((child, iter(graph.get(child, []))))
    return found


def global_findings(db: sqlite3.Connection, root: Path) -> list[str]:
    found = []
    for locator, digest in db.execute("SELECT locator, content_hash FROM extraction_units WHERE project_id IS NULL AND state = 'active'"
                                    " AND locator LIKE 'global:%'"):
        path = root / str(locator).removeprefix("global:")
        if not path.exists():
            found.append(f"global copy without its file: {locator}")
        elif file_hash(path) != digest:
            found.append(f"global copy differs from its file: {locator}")
    return found


def run_doctor(service: Service, env: str) -> list[str]:
    db, model_id = service.db(env), service.model_id
    findings = global_findings(db, service.home / "global" / "sources") + cycle_findings(db)
    for label, query in CHECKS.items():
        rows = db.execute(query).fetchall()
        findings += [f"{label}: {row[0]}" for row in rows[:20]]
    findings += [f"foreign key: {tuple(row)}" for row in db.execute("PRAGMA foreign_key_check").fetchall()[:20]]
    integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        findings.append(f"integrity: {integrity}")
    if VectorIndex(db, model_id).checksum() != stored_checksum(db, model_id):
        findings.append("in-memory vector matrix differs from chunk_vectors")
    missing, queued = pending_embed(db, model_id)
    if missing and not queued:
        findings.append(f"chunks without vectors and no open embed job: {missing}")
    return findings + confidence_findings(db) + ontology_findings()
