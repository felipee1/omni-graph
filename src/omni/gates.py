import json
import re
import sqlite3
from typing import Any

import numpy as np

from omni.envs import Service
from omni.knowledge import distinct_subjects, entailment, thresholds
from omni.trust import node_trust

ENTAILED, PREMISES, REPLAY, CONFLICT = 0.75, 3, 5, 0.5
PARAGRAPH = re.compile(r"\n\s*\n|\n(?=\s*(?:[-*+]|\d+\.|#)\s)")
FRONT = re.compile(r"\A---\n.*?\n---\n", re.S)
SENTENCE = re.compile(r"(?<=[.;!?])\s+")
POSITIVE = ("helpful", "used_success")
NAMES = re.compile(r"(?<![\w-])(?:--[a-z][\w-]+|[A-Za-z_]\w*(?:[._/][\w{}]+)+|[a-z]+[A-Z]\w*|[A-Z][a-z0-9]+[A-Z]\w*|/[\w/{}.-]+)")


def clauses(text: str) -> list[str]:
    found = [p.strip(" \t-*#>`") for block in PARAGRAPH.split(text) for p in SENTENCE.split(" ".join(block.split()))]
    return [c for c in found if len(c.split()) >= 3]


def flat(text: str) -> str:
    return " ".join(re.sub(r"[`*_#>-]", " ", text).lower().split())


def grounded(db: sqlite3.Connection, name: str) -> bool:
    token = name.strip("/")
    if "/" in token and "." in token.rsplit("/", 1)[-1] and not token.startswith(("v1", "http")):
        found = db.execute("SELECT 1 FROM extraction_units WHERE locator = ? OR locator LIKE ? LIMIT 1", (token, f"%/{token}")).fetchone()
        return found is not None
    phrase = '"' + token.replace('"', "") + '"'
    if db.execute("SELECT 1 FROM chunks_fts WHERE chunks_fts MATCH ? LIMIT 1", (phrase,)).fetchone():
        return True
    leaf = re.split(r"[./]", token)[-1]
    return db.execute("SELECT 1 FROM nodes WHERE title = ? AND state != 'tombstoned' LIMIT 1", (leaf,)).fetchone() is not None


def invented(db: sqlite3.Connection, sources: list[str], text: str) -> list[str]:
    known = " ".join(sources)
    names = sorted({n for n in NAMES.findall(text) if n not in known})
    return [n for n in names if not grounded(db, n)]


def uncovered(service: Service, premises: list[str], claims: list[str], joined: bool) -> list[str]:
    whole = flat(" ".join(premises))
    pending = [c for c in claims if flat(c) not in whole]
    if not pending or not premises:
        return pending
    pool = premises + ([" ".join(premises)] if joined else [])
    vectors = service.embedder.embed(pool)
    targets = service.embedder.embed(pending)
    missing = []
    for claim, vector in zip(pending, targets, strict=True):
        candidates = [pool[i] for i in np.argsort(-(vectors @ vector))[:PREMISES]]
        scores = entailment(service, [(premise, claim) for premise in candidates])
        if float(scores[:, 0].max()) < ENTAILED:
            missing.append(claim)
    return missing


def authorities(db: sqlite3.Connection, ids: list[str], now: int) -> list[tuple[str, str, set[str]]]:
    rows = db.execute("SELECT n.id, n.subtype, r.body, r.fields FROM nodes n JOIN node_revisions r ON r.id = n.current_rev"
                      " WHERE n.kind = 'claim' AND n.state = 'active'").fetchall()
    found = []
    for row in rows:
        if row["id"] in ids or (row["subtype"] != "rule" and not node_trust(db, row["id"], now)[2]):
            continue
        text = FRONT.sub("", row["body"], count=1) if row["subtype"] == "rule" else str(json.loads(row["fields"]).get("slots", {}).get("statement", row["body"]))
        anchors = {r[0] for r in db.execute("SELECT dst FROM edges WHERE src = ? AND predicate IN ('about', 'governs') AND state = 'active'", (row["id"],))}
        found += [(row["id"], clause, anchors) for clause in clauses(text) or [text]]
    return found


def conflicts(service: Service, db: sqlite3.Connection, text: str, ids: list[str], now: int) -> list[dict[str, str]]:
    scope = authorities(db, ids, now)
    new = clauses(text) or [text]
    if not scope or (not ids and not new):
        return []
    marks = ",".join("?" * len(ids))
    anchored = {r[0] for r in db.execute(f"SELECT dst FROM edges WHERE src IN ({marks}) AND predicate = 'about'", ids)} if ids else set()
    similarity = service.embedder.embed(new) @ service.embedder.embed([c for _, c, _ in scope]).T
    related = thresholds(service)["related"]
    pairs = [(new[i], scope[j][1], scope[j][0]) for i in range(len(new)) for j in range(len(scope))
             if (similarity[i, j] >= related or anchored & scope[j][2]) and not distinct_subjects(new[i], scope[j][1])]
    if not pairs:
        return []
    forward = entailment(service, [(a, b) for a, b, _ in pairs])
    backward = entailment(service, [(b, a) for a, b, _ in pairs])
    found = {(node, clause, authority) for (clause, authority, node), f, b in zip(pairs, forward, backward, strict=True) if max(f[2], b[2]) >= CONFLICT}
    return [{"id": node, "clause": clause, "conflicts_with": authority} for node, clause, authority in sorted(found)]


def replay_history(db: sqlite3.Connection, ids: list[str]) -> int:
    marks = ",".join("?" * len(ids))
    row = db.execute(f"SELECT COUNT(DISTINCT retrieval_id) FROM feedback WHERE target_id IN ({marks})"
                     f" AND verdict IN ({','.join('?' * len(POSITIVE))})", (*ids, *POSITIVE)).fetchone()
    return int(row[0]) if ids else 0


def run_gates(service: Service, db: sqlite3.Connection, sources: list[str], text: str, ids: list[str]) -> dict[str, Any]:
    new = clauses(text)
    old = [c for source in sources for c in clauses(source)]
    history = replay_history(db, ids)
    size = service.embedder.count_tokens(text) / max(1, sum(service.embedder.count_tokens(s) for s in sources))
    report: dict[str, Any] = {"G4_invented": invented(db, sources, text), "G1_uncovered": uncovered(service, new, old, True),
                              "G2_unsupported": uncovered(service, old, new, False), "G5": "no_history" if history < REPLAY else f"{history} retrievals",
                              "G6_size": round(size, 3), "G3_conflicts": conflicts(service, db, text, ids, service.clock.now())}
    report["rejected"] = bool(report["G4_invented"])
    report["flags"] = [g for g in ("G3_conflicts", "G1_uncovered", "G2_unsupported") if report[g]] + (["G6_size"] if size > 1.0 else [])
    report["priority"] = "high" if report["G3_conflicts"] else "normal"
    return report
