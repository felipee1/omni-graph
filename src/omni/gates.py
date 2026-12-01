import re
import sqlite3
from typing import Any

import numpy as np

from omni.envs import Service
from omni.knowledge import IDENTIFIER

ENTAILED, PREMISES, REPLAY = 0.75, 3, 5
CLAUSE = re.compile(r"(?<=[.;!?])\s+|\n+")
POSITIVE = ("helpful", "used_success")


def clauses(text: str) -> list[str]:
    found = (part.strip(" \t-*#>`") for part in CLAUSE.split(text))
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
    names = sorted({n for n in IDENTIFIER.findall(text) if n not in known})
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
        scores = service.nli.probabilities([(premise, claim) for premise in candidates])
        if float(scores[:, 0].max()) < ENTAILED:
            missing.append(claim)
    return missing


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
                              "G6_size": round(size, 3)}
    report["rejected"] = bool(report["G4_invented"])
    report["flags"] = [g for g in ("G1_uncovered", "G2_unsupported") if report[g]] + (["G6_size"] if size > 1.0 else [])
    return report
