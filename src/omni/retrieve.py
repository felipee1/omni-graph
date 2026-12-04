import json
import math
import re
import sqlite3
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from omni.graph import Arc, expand
from omni.models import Embedder, Reranker
from omni.store import split_words
from omni.trust import freshness, node_trust, trust_factor
from omni.vectors import VectorIndex

CALIBRATION = Path(__file__).parent / "calibration.json"
STOP = set(["a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for", "from", "has", "have", "how", "i", "if", "in", "into", "is", "it", "its", "of", "on", "or", "that", "the", "this", "to", "was", "what", "when", "where", "which", "who", "why", "will", "with", "my", "me", "we", "you", "your", "should", "get", "o", "os", "um", "uma", "de", "do", "da", "dos", "das", "no", "na", "em", "e", "é", "que", "como", "para", "por", "com", "se", "ao"])
WORD = re.compile(r"[\w][\w./{}:-]*", re.UNICODE)
IDENTIFIER = re.compile(r"[A-Za-z_][\w.]*[\w]|/[\w/{}.-]+")
INTENT_WORDS = [("debug", {"error", "bug", "fails", "failing", "broken", "404", "500", "crash", "exception", "wrong"}),
                ("edit", {"add", "change", "rename", "remove", "implement", "fix", "refactor", "update", "support"}),
                ("explore", {"overview", "architecture", "explore", "map"})]
LEXICAL_LIMIT = 50
LEXICAL_POOL = 1000
DENSE_LIMIT = 50
RERANK_LIMIT = 15
PROSE_TERMS = 32
LONG_QUERY = 1800
QUERY_VIEW = 1600
QUERY_TAIL = 700
EXCERPT = 300
DEMOTE_BOILERPLATE = 0.25
DEMOTE_TEST = 0.45
BOILERPLATE = re.compile(r"(^|/)(\.github/(workflows|issue_template|pull_request_template)|\.circleci/|asv\.conf|tox\.ini$"
                         r"|azure-pipelines)", re.I)
TEST_PATH = re.compile(r"(^|/)(tests?|testing)/|(^|/)(test_[^/]*|conftest\.py)$|_test\.\w+$|\.(spec|test)\.\w+$", re.I)
TEST_CUES = re.compile(r"\b(unit tests?|test (suite|coverage)s?|which tests|tests? (cover\w*|for))\b", re.I)
CI_CUES = re.compile(r"\b(github (workflow|action)s?|ci (pipeline|job|config)s?|workflow files?|issue templates?|pull request templates?)\b",
                     re.I)
TRACE_LINE = re.compile(r"File \"|line \d+|Traceback|\w(Error|Exception)\b|^\s*at \S+\(|\w\.\w+\(")
RRF_K = 60
SEED_LIMIT = 10


@dataclass
class Options:
    lexical: bool = True
    dense: bool = True
    reranker: bool = True
    trust_factor: bool = True
    graph: bool = True


@dataclass
class Candidate:
    node_id: str
    rid: int
    lex: int | None = None
    vec: int | None = None
    rrf: float = 0.0
    p: float = 0.0
    trust: float = 1.0
    score: float = 0.0
    row: dict[str, Any] = field(default_factory=dict)
    reason: str = "seed"
    demote: float = 1.0


def sigmoid(value: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-60.0, min(60.0, value))))


def calibration(model: str) -> dict[str, float]:
    data = json.loads(CALIBRATION.read_text(encoding="utf-8")) if CALIBRATION.exists() else {}
    found: dict[str, float] = data.get(model, {"a": 1.0, "b": 0.0, "tau_rel": 0.25})
    return found


def query_words(query: str) -> list[str]:
    words = [w.strip(".:-/").lower() for w in WORD.findall(query)]
    return list(dict.fromkeys(w for w in words if w and w not in STOP))


def exact_tokens(query: str) -> list[str]:
    found = []
    for token in IDENTIFIER.findall(query):
        if "_" in token or "." in token.strip(".") or "/" in token or re.search(r"[a-z][A-Z]", token) or (token.isupper() and len(token) > 3):
            found.append(token.strip("."))
    return found


def intent_of(query: str, given: str | None) -> str:
    if given:
        return given
    words = set(query_words(query))
    return next((intent for intent, keys in INTENT_WORDS if words & keys), "understand")


def live_filter(alias: str = "n", fields: bool = False, now: int | None = None) -> str:
    reachable = "{a}.searchable = 1 OR {a}.subtype = 'field'" if fields else "{a}.searchable = 1 AND {a}.subtype != 'field'"
    expiry = "" if now is None else f" AND COALESCE({alias}.unit_id, '') NOT IN (SELECT id FROM extraction_units WHERE expires_at <= {int(now)})"
    return f"{alias}.state IN ('active', 'stale', 'proposed') AND ({reachable.format(a=alias)}){expiry}"


def lexical_terms(query: str) -> list[str]:
    words = query_words(query)
    if len(words) > PROSE_TERMS:
        counts = Counter(w.strip(".:-/").lower() for w in WORD.findall(query))
        words = sorted(words, key=lambda w: -counts[w])[:PROSE_TERMS]
    return [t for t in dict.fromkeys(words + exact_tokens(query)) if t]


def query_view(query: str) -> str:
    if len(query) <= LONG_QUERY:
        return query
    tail = "\n".join(dict.fromkeys(line.strip() for line in query.splitlines() if TRACE_LINE.search(line)))[-QUERY_TAIL:]
    return query[:QUERY_VIEW - len(tail)] + "\n" + tail


def lexical(db: sqlite3.Connection, query: str, now: int | None = None) -> list[tuple[int, str]]:
    terms = lexical_terms(query)
    expression = " OR ".join('"' + t.replace('"', "") + '"' for t in terms)
    if not expression:
        return []
    rows = db.execute(
        "SELECT f.rid, n.id FROM (SELECT rowid AS rid, bm25(chunks_fts, 4.0, 3.0, 2.0, 1.0, 1.0) AS score FROM chunks_fts"
        " WHERE chunks_fts MATCH ? ORDER BY score LIMIT ?) f CROSS JOIN chunks c ON c.rid = f.rid"
        f" CROSS JOIN nodes n ON n.current_rev = c.revision_id WHERE {live_filter(now=now)} ORDER BY f.score LIMIT ?",
        (expression, LEXICAL_POOL, LEXICAL_LIMIT)).fetchall()
    return [(int(r[0]), str(r[1])) for r in rows]


def exact_seeds(db: sqlite3.Connection, tokens: list[str], now: int | None = None) -> list[tuple[int, str]]:
    seeds = []
    for token in tokens:
        rows = db.execute(
            "SELECT MIN(c.rid), n.id FROM nodes n CROSS JOIN chunks c ON c.revision_id = n.current_rev WHERE " + live_filter(fields=True, now=now) +
            " AND (n.title = ? OR n.canonical_key = ?) GROUP BY n.id ORDER BY length(n.canonical_key) LIMIT 3",
            (token, token)).fetchall()
        seeds += [(int(r[0]), str(r[1])) for r in rows]
    return seeds


def dense(db: sqlite3.Connection, index: VectorIndex, embedder: Embedder, query: str, now: int | None = None) -> list[tuple[int, str]]:
    hits = index.search(embedder.embed([query], query=True)[0], DENSE_LIMIT * 2)
    if not hits:
        return []
    marks = ",".join("?" * len(hits))
    owners = dict(db.execute(f"SELECT c.rid, n.id FROM chunks c CROSS JOIN nodes n ON n.current_rev = c.revision_id WHERE c.rid IN ({marks})"
                             f" AND {live_filter(now=now)}", [h[0] for h in hits]).fetchall())
    return [(rid, owners[rid]) for rid, _ in hits if rid in owners][:DENSE_LIMIT]


def unembedded(db: sqlite3.Connection, hits: list[tuple[int, str]]) -> set[int]:
    rids = [rid for rid, _ in hits]
    if not rids:
        return set()
    held = {r[0] for r in db.execute(f"SELECT chunk_rid FROM chunk_vectors WHERE chunk_rid IN ({','.join('?' * len(rids))})", rids)}
    return set(rids) - held


def fuse(lexical_hits: list[tuple[int, str]], dense_hits: list[tuple[int, str]], code_query: bool, waiting: set[int] | None = None) -> list[Candidate]:
    weights = (1.2, 1.0) if code_query else (0.8, 1.2)
    found: dict[str, Candidate] = {}
    for channel, hits in ((0, lexical_hits), (1, dense_hits)):
        for rank, (rid, node_id) in enumerate(hits, 1):
            candidate = found.setdefault(node_id, Candidate(node_id, rid))
            if channel == 0 and candidate.lex is None:
                candidate.lex = rank
                candidate.rid = rid
            elif channel == 1 and candidate.vec is None:
                candidate.vec = rank
                candidate.rid = rid if candidate.lex is None else candidate.rid
    for candidate in found.values():
        if candidate.vec is None and candidate.rid in (waiting or set()):
            candidate.vec = candidate.lex
        candidate.rrf = sum(w / (RRF_K + r) for w, r in zip(weights, (candidate.lex, candidate.vec), strict=True) if r is not None)
    return sorted(found.values(), key=lambda c: -c.rrf)


def describe(db: sqlite3.Connection, candidates: list[Candidate]) -> None:
    if not candidates:
        return
    marks = ",".join("?" * len(candidates))
    rows = db.execute(
        "SELECT n.id, n.canonical_key, n.kind, n.subtype, n.title, n.state, n.trust_a, n.trust_b, n.unit_id, n.project_id, n.created_at,"
        f" r.fields, r.body FROM nodes n JOIN node_revisions r ON r.id = n.current_rev WHERE n.id IN ({marks})",
        [c.node_id for c in candidates]).fetchall()
    by_id = {r["id"]: dict(r) for r in rows}
    texts = {r[0]: r[1:] for r in db.execute(f"SELECT rid, text, text_split FROM chunks WHERE rid IN ({','.join('?' * len(candidates))})",
                                             [c.rid for c in candidates])}
    for candidate in candidates:
        candidate.row = by_id.get(candidate.node_id, {})
        candidate.row["text"], candidate.row["text_split"] = texts.get(candidate.rid, ("", ""))
        fields = json.loads(candidate.row.get("fields") or "{}")
        candidate.row["path"], candidate.row["lines"] = fields.get("path"), fields.get("lines")


def demotion(query: str, path: str) -> float:
    if BOILERPLATE.search(path) and not CI_CUES.search(query):
        return DEMOTE_BOILERPLATE
    return DEMOTE_TEST if TEST_PATH.search(path) and not TEST_CUES.search(query) else 1.0


def demoted(query: str, pool: list[Candidate]) -> list[Candidate]:
    for candidate in pool:
        candidate.demote = demotion(query, str(candidate.row.get("path") or "").partition("/")[2])
        candidate.rrf *= candidate.demote
    return sorted(pool, key=lambda c: -c.rrf)


def excerpt(row: dict[str, Any], terms: list[str]) -> str:
    card = str(row.get("text") or "")
    body = str(row.get("text_split") or "")[len(split_words(card)) + 1:]
    lower = body.lower()
    hits = [i for i in (lower.find(t.lower()) for t in terms if t.lower() not in card.lower()) if i >= 0]
    if not hits:
        return ""
    start = max(0, min(hits) - EXCERPT // 2)
    return "\n" + body[start:start + EXCERPT]


def rerank(reranker: Reranker | None, query: str, candidates: list[Candidate], params: dict[str, float]) -> None:
    if reranker is None:
        top = max((c.rrf for c in candidates), default=1.0) or 1.0
        for candidate in candidates:
            candidate.p = candidate.rrf / top
        return
    terms = lexical_terms(query)
    logits = reranker.score(query, [c.row["text"] + excerpt(c.row, terms) for c in candidates])
    for candidate, logit in zip(candidates, logits, strict=True):
        candidate.p = sigmoid(params["a"] * float(logit) + params["b"])


def trust_of(db: sqlite3.Connection, candidate: Candidate, now: int) -> float:
    row = candidate.row
    if row.get("kind") == "claim" and row.get("subtype") != "rule":
        a, b, verified = node_trust(db, candidate.node_id, now)
        return trust_factor(a, b, row["state"]) * freshness(int(row.get("created_at") or now), now, verified)
    return trust_factor(row["trust_a"], row["trust_b"], row["state"])


def apply_trust(db: sqlite3.Connection, candidates: list[Candidate], enabled: bool, now: int) -> None:
    for candidate in candidates:
        candidate.trust = trust_of(db, candidate, now) if enabled else 1.0
        candidate.score = candidate.p * candidate.trust * candidate.demote


def recall(db: sqlite3.Connection, index: VectorIndex, embedder: Embedder, query: str, options: Options, now: int | None = None) -> list[Candidate]:
    tokens = exact_tokens(query)
    lexical_hits = exact_seeds(db, tokens, now) + lexical(db, query, now) if options.lexical else []
    dense_hits = dense(db, index, embedder, query_view(query), now) if options.dense else []
    return fuse(lexical_hits, dense_hits, bool(tokens), unembedded(db, lexical_hits) if options.dense else None)


def ranked(db: sqlite3.Connection, index: VectorIndex, embedder: Embedder, reranker: Reranker | None, query: str,
           options: Options, intent: str | None = None, now: int | None = None) -> tuple[list[Candidate], int]:
    params = calibration(reranker.spec.name if reranker is not None else "none")
    moment = now if now is not None else int(time.time() * 1000)
    pool = recall(db, index, embedder, query, options, moment)
    describe(db, pool)
    candidates = demoted(query, pool)[:RERANK_LIMIT]
    rerank(reranker if options.reranker else None, query_view(query), candidates, params)
    apply_trust(db, candidates, options.trust_factor, moment)
    kept = sorted((c for c in candidates if c.p >= params["tau_rel"]), key=lambda c: -c.score)
    if options.graph and kept:
        kept += expanded(db, kept, intent_of(query, intent), options.trust_factor, moment)
    return sorted(kept, key=lambda c: -c.score), len(candidates) - len([c for c in kept if c.reason == "seed"])


def titles(db: sqlite3.Connection, ids: set[str]) -> dict[str, str]:
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    return {r[0]: r[1] for r in db.execute(f"SELECT id, title FROM nodes WHERE id IN ({marks})", list(ids))}


def render_path(path: list[tuple[str, Arc]], names: dict[str, str]) -> str:
    parts = [f"`{names.get(path[0][0], path[0][0])}`"] if path else []
    for _, arc in path:
        arrow = f"-{arc.predicate}->" if arc.direction == "out" else f"<-{arc.predicate}-"
        parts.append(f"{arrow} `{names.get(arc.target, arc.target)}`")
    return " ".join(parts)


def expanded(db: sqlite3.Connection, seeds: list[Candidate], intent: str, use_trust: bool, now: int) -> list[Candidate]:
    found, support = expand(db, {c.node_id: c.score for c in seeds[:SEED_LIMIT]}, intent)
    for seed in seeds[:SEED_LIMIT]:
        seed.score = max(seed.score, support.get(seed.node_id, 0.0) * seed.trust)
    if not found:
        return []
    marks = ",".join("?" * len(found))
    rows = {r[0]: r[1] for r in db.execute(f"SELECT n.id, MIN(c.rid) FROM nodes n JOIN chunks c ON c.revision_id = n.current_rev"
                                            f" WHERE n.id IN ({marks}) AND {live_filter(fields=True, now=now)} GROUP BY n.id", [f[0] for f in found])}
    extra = [Candidate(node, int(rows[node]), p=score, reason="path") for node, score, _ in found if node in rows]
    describe(db, extra)
    names = titles(db, {n for _, _, path in found for n, _ in path} | {a.target for _, _, path in found for _, a in path})
    paths = {node: path for node, _, path in found}
    for candidate in extra:
        candidate.trust = trust_of(db, candidate, now) if use_trust else 1.0
        candidate.score = candidate.p * candidate.trust
        candidate.reason = render_path(paths.get(candidate.node_id, []), names) or "graph"
    return extra
