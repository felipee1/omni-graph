import json
import math
import re
import sqlite3
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from omni.clock import mark
from omni.records import EdgeDraft

PARAMS_FILE = Path(__file__).parent / "doclink.json"
CODE_SPAN = re.compile(r"`([^`\n]{2,120})`")
ROUTE = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s*\|?\s*`?(/[\w/{}.:-]+)")
PARAM = re.compile(r"\{[^}]*\}")
CANDIDATES = 10
BLOCK = 64
PROGRESS = 5120
Scorer = Callable[[str, list[str]], np.ndarray[Any, np.dtype[np.float32]]]


def link_params() -> dict[str, float]:
    if PARAMS_FILE.exists():
        found: dict[str, float] = json.loads(PARAMS_FILE.read_text(encoding="utf-8"))
        return found
    return {"a": 0.2, "b": -0.8, "tau_hi": 0.8, "tau_lo": 0.3}


def calibrated(logit: float, cosine: float, params: dict[str, float]) -> float:
    value = params["a"] * logit + params.get("c", 0.0) * cosine + params["b"]
    return 1 / (1 + math.exp(-max(-60, min(60, value))))


def name_index(db: sqlite3.Connection) -> dict[str, list[tuple[str, str]]]:
    index: dict[str, list[tuple[str, str]]] = defaultdict(list)
    rows = db.execute("SELECT n.canonical_key, n.title, p.name FROM nodes n JOIN projects p ON p.id = n.project_id"
                      " WHERE n.kind = 'symbol' AND n.state = 'active' AND n.subtype IN ('function', 'method', 'class', 'constant', 'object')")
    for key, title, project in rows:
        index[title].append((key, project))
        if "." in title:
            index[title.rsplit(".", 1)[-1]].append((key, project))
    return index


def contract_keys(db: sqlite3.Connection) -> set[str]:
    return {r[0] for r in db.execute("SELECT canonical_key FROM nodes WHERE kind = 'contract' AND state = 'active'")}


def span_targets(span: str, project: str, names: dict[str, list[tuple[str, str]]]) -> list[str]:
    token = span.strip().rstrip("()").split("(")[0]
    token = token.rsplit(".", 1)[-1] if token.count(".") > 1 else token
    found = names.get(token, [])
    choice = [key for key, owner in found if owner == project] or [key for key, _ in found]
    return choice if len(choice) == 1 else []


def anchors(section: str, project: str, body: str, names: dict[str, list[tuple[str, str]]], contracts: set[str]) -> list[EdgeDraft]:
    edges = []
    for span in dict.fromkeys(CODE_SPAN.findall(body)):
        for key in span_targets(span, project, names):
            edges.append(EdgeDraft(src=section, dst=key, predicate="mentions", method="lexical", producer="doclinker", p=0.95))
    for method, path in set(ROUTE.findall(body)):
        key = f"http:{method}:{PARAM.sub('{}', path).rstrip('/')}"
        if key in contracts:
            edges.append(EdgeDraft(src=section, dst=key, predicate="documents", method="lexical", producer="doclinker", p=0.95))
    for key in contracts:
        if key.startswith("kafka:") and re.search(rf"(?<![\w.]){re.escape(key[6:])}(?![\w.])", body):
            edges.append(EdgeDraft(src=section, dst=key, predicate="documents", method="lexical", producer="doclinker", p=0.95))
    return edges


def contract_sides(db: sqlite3.Connection, contract: str, project: str) -> list[str]:
    rows = db.execute("SELECT s.canonical_key FROM edges e JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst JOIN projects p"
                      " ON p.id = s.project_id WHERE d.canonical_key = ? AND p.name = ? AND e.state = 'active'"
                      " AND e.predicate IN ('exposes', 'produces', 'consumes')", (contract, project)).fetchall()
    return [str(r[0]) for r in rows]


def through_contracts(db: sqlite3.Connection, section: str, project: str, edges: list[EdgeDraft]) -> list[EdgeDraft]:
    extra = []
    for edge in [e for e in edges if e.predicate == "documents" and e.dst.split(":", 1)[0] in {"http", "kafka"}]:
        for symbol in contract_sides(db, edge.dst, project):
            extra.append(EdgeDraft(src=section, dst=symbol, predicate="documents", method="lexical", producer="doclinker", p=0.9,
                                   detail={"via": edge.dst}))
    return extra


def nearest(index: Any, rows: list[int], limit: int) -> list[list[tuple[int, float]]]:
    found = []
    for scores in index.matrix[rows] @ index.matrix.T:
        top = np.argpartition(-scores, min(limit, len(scores) - 1))[:limit]
        found.append([(int(index.rids[i]), float(scores[i])) for i in top[np.argsort(-scores[top])]])
    return found


def candidate_cards(db: sqlite3.Connection, hits: list[tuple[int, float]], projects: set[str]) -> list[tuple[str, str, float]]:
    if not hits:
        return []
    marks = ",".join("?" * len(hits))
    rows = db.execute(
        "SELECT c.rid, n.canonical_key, c.text, COALESCE(p.name, '') FROM chunks c CROSS JOIN nodes n ON n.current_rev = c.revision_id"
        f" LEFT JOIN projects p ON p.id = n.project_id WHERE c.rid IN ({marks}) AND n.kind IN ('symbol', 'contract')"
        " AND n.state = 'active' AND n.canonical_key NOT LIKE '%:tests/%'", [h[0] for h in hits]).fetchall()
    by_rid = {r[0]: (r[1], r[2], r[3]) for r in rows}
    ordered = [(*by_rid[rid], cosine) for rid, cosine in hits if rid in by_rid and (by_rid[rid][2] in projects or not by_rid[rid][2])]
    return [(key, text, cosine) for key, text, _, cosine in ordered[:CANDIDATES]]


def node_vector(db: sqlite3.Connection, index: Any, key: str) -> np.ndarray[Any, np.dtype[np.float32]]:
    row = db.execute("SELECT MIN(c.rid) FROM chunks c JOIN nodes n ON n.current_rev = c.revision_id WHERE n.canonical_key = ?", (key,)).fetchone()
    positions = np.nonzero(index.rids == row[0])[0] if row and row[0] is not None else []
    if len(positions) == 0:
        return np.zeros(index.matrix.shape[1], dtype=np.float32)
    found: np.ndarray[Any, np.dtype[np.float32]] = index.matrix[positions[0]]
    return found


def section_rows(db: sqlite3.Connection, units: set[str] | None) -> list[sqlite3.Row]:
    rows = db.execute(
        "SELECT n.id, n.canonical_key, n.unit_id, r.body, p.name AS project, (SELECT MIN(rid) FROM chunks c WHERE c.revision_id = n.current_rev) AS rid"
        " FROM nodes n JOIN node_revisions r ON r.id = n.current_rev LEFT JOIN projects p ON p.id = n.project_id"
        " WHERE n.kind = 'section' AND n.state = 'active' AND n.canonical_key LIKE 'doc:%' AND n.searchable = 1").fetchall()
    return [r for r in rows if units is None or r["unit_id"] in units]


def related_projects(db: sqlite3.Connection, project: str) -> set[str]:
    rows = db.execute(
        "SELECT DISTINCT p2.name FROM projects p1 CROSS JOIN nodes a ON a.project_id = p1.id CROSS JOIN edges e ON e.src = a.id"
        " CROSS JOIN nodes b ON b.id = e.dst CROSS JOIN projects p2 ON p2.id = b.project_id"
        " WHERE p1.name = ? AND e.state = 'active' AND e.predicate IN ('calls', 'imports')", (project,))
    return {project} | {r[0] for r in rows}


def score_section(section: sqlite3.Row, cards: list[tuple[str, str, float]], scorer: Scorer, params: dict[str, float]) -> list[tuple[str, float]]:
    if not cards:
        return []
    logits = scorer(section["body"][:1500], [text for _, text, _ in cards])
    return [(key, calibrated(float(z), cosine, params)) for (key, _, cosine), z in zip(cards, logits, strict=True)]


@dataclass
class Linker:
    db: sqlite3.Connection
    scorer: Scorer
    params: dict[str, float] = field(default_factory=link_params)
    related: dict[str, set[str]] = field(default_factory=dict)
    review: list[tuple[str, str, float]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.names, self.contracts = name_index(self.db), contract_keys(self.db)

    def section(self, section: sqlite3.Row, hits: list[tuple[int, float]] | None) -> list[EdgeDraft]:
        key, project = section["canonical_key"], section["project"] or ""
        found = anchors(key, project, section["body"], self.names, self.contracts)
        found += through_contracts(self.db, key, project, found)
        if hits is None:
            return found
        linked = {e.dst for e in found}
        if project not in self.related:
            self.related[project] = related_projects(self.db, project)
        cards = candidate_cards(self.db, hits, self.related[project])
        for target, p in score_section(section, [c for c in cards if c[0] not in linked], self.scorer, self.params):
            if p >= self.params["tau_hi"]:
                found.append(EdgeDraft(src=key, dst=target, predicate="documents", method="crossenc", producer="doclinker", p=p))
            elif p >= self.params["tau_lo"]:
                self.review.append((key, target, p))
        return found


def plan_links(db: sqlite3.Connection, units: set[str] | None, index: Any, scorer: Scorer) -> tuple[dict[str, list[EdgeDraft]], list[tuple[str, str, float]]]:
    linker = Linker(db, scorer)
    edges: dict[str, list[EdgeDraft]] = defaultdict(list)
    index.refresh()
    positions = {int(r): i for i, r in enumerate(index.rids)}
    sections = section_rows(db, units)
    for start in range(0, len(sections), BLOCK):
        block = sections[start:start + BLOCK]
        searched = [s["id"] for s in block if s["rid"] in positions]
        rows = [positions[s["rid"]] for s in block if s["rid"] in positions]
        hits = dict(zip(searched, nearest(index, rows, CANDIDATES * 8), strict=True)) if rows else {}
        for section in block:
            edges[section["unit_id"]] += linker.section(section, hits.get(section["id"]))
        if (start + len(block)) % PROGRESS == 0:
            mark(f"link_docs {start + len(block)}/{len(sections)}")
    return edges, linker.review
