import json
import sqlite3

from omni.clock import ulid

DEFAULT_PRIOR = [0.6, 3.0]


def prior_of(db: sqlite3.Connection, node_id: str) -> list[float]:
    row = db.execute("SELECT r.fields FROM nodes n JOIN node_revisions r ON r.id = n.current_rev WHERE n.id = ?", (node_id,)).fetchone()
    return list(json.loads(row[0]).get("prior", DEFAULT_PRIOR)) if row else DEFAULT_PRIOR


def restamp(db: sqlite3.Connection, node_id: str, prior: list[float], batch: str, now: int) -> None:
    current = db.execute("SELECT current_rev FROM nodes WHERE id = ?", (node_id,)).fetchone()[0]
    revision = ulid(now)
    db.execute("INSERT INTO node_revisions (id, node_id, version, content_hash, ast_hash, span, body, fields, derived_from, batch_id, created_at)"
               " SELECT ?, node_id, (SELECT MAX(version) + 1 FROM node_revisions WHERE node_id = ?), content_hash, ast_hash, span, body,"
               " json_set(fields, '$.prior', json(?)), derived_from, ?, ? FROM node_revisions WHERE id = ?",
               (revision, node_id, json.dumps(prior), batch, now, current))
    db.execute("UPDATE nodes SET current_rev = ?, updated_at = ? WHERE id = ?", (revision, now, node_id))
    db.execute("UPDATE chunks SET revision_id = ? WHERE revision_id = ?", (revision, current))


def move_anchors(db: sqlite3.Connection, keep: str, source: str, now: int) -> None:
    for edge in db.execute("SELECT * FROM edges WHERE src = ? AND predicate IN ('about', 'governs') AND state = 'active'", (source,)).fetchall():
        if db.execute("SELECT 1 FROM edges WHERE src = ? AND dst = ? AND predicate = ?", (keep, edge["dst"], edge["predicate"])).fetchone():
            continue
        new = ulid(now)
        db.execute("INSERT INTO edges (id, src, dst, predicate, state, trust_a, trust_b, confidence, explanation, created_at, updated_at)"
                   " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (new, keep, edge["dst"], edge["predicate"], edge["state"], edge["trust_a"],
                                                                  edge["trust_b"], edge["confidence"], edge["explanation"], now, now))
        for evidence in db.execute("SELECT * FROM edge_evidence WHERE edge_id = ?", (edge["id"],)).fetchall():
            db.execute("INSERT INTO edge_evidence (id, edge_id, unit_id, method, producer, producer_version, anchor_rev, detail, created_at)"
                       " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (ulid(now), new, evidence["unit_id"], evidence["method"], evidence["producer"],
                                                              evidence["producer_version"], evidence["anchor_rev"], evidence["detail"], now))


def merge_into(db: sqlite3.Connection, keep: str, sources: list[str], batch: str, now: int) -> list[list[str]]:
    moved: list[list[str]] = []
    seen = {(r[0], r[1]) for r in db.execute("SELECT session_id, verdict FROM feedback WHERE target_id = ?", (keep,))}
    priors = [prior_of(db, node) for node in [keep, *sources]]
    for source in sources:
        for feedback, session, verdict in db.execute("SELECT id, session_id, verdict FROM feedback WHERE target_id = ? ORDER BY created_at",
                                                     (source,)).fetchall():
            if (session, verdict) not in seen:
                seen.add((session, verdict))
                db.execute("UPDATE feedback SET target_id = ? WHERE id = ?", (keep, feedback))
                moved.append([feedback, source])
        move_anchors(db, keep, source, now)
        db.execute("DELETE FROM edges WHERE (src = ? OR dst = ?) AND predicate NOT IN ('supersedes', 'derived_from')", (source, source))
        db.execute("UPDATE nodes SET state = 'superseded', superseded_by = ?, updated_at = ? WHERE id = ?", (keep, now, source))
        db.execute("INSERT OR REPLACE INTO aliases (old_id, new_id) VALUES (?, ?)", (source, keep))
    strongest = max(priors, key=lambda p: (p[0], p[1]))
    if strongest != priors[0]:
        restamp(db, keep, strongest, batch, now)
    return moved
