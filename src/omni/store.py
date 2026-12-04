import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from omni.clock import ulid
from omni.ontology import allowed, seed
from omni.records import EdgeDraft, NodeDraft

SCHEMA = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
SCHEMA_VERSION = 4
CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
SPLIT = re.compile(r"[_./:\-{}()#>]+")


@dataclass
class Chunk:
    text: str
    tokens: int
    vector: bytes | None
    lexical: str = ""


def connect(path: Path, readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, check_same_thread=False, isolation_level=None)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA busy_timeout = 5000")
    if not readonly:
        if db.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
            db.execute("PRAGMA journal_mode = WAL")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'schema_migrations'").fetchone():
            db.executescript("BEGIN;" + SCHEMA.replace("PRAGMA foreign_keys = ON;", "") + "COMMIT;")
            with transaction(db):
                seed(db)
                db.execute("INSERT INTO meta VALUES ('vector_epoch', 0)")
                db.execute("INSERT INTO schema_migrations VALUES (1, 0)")
        if not db.execute("SELECT 1 FROM schema_migrations WHERE version = ?", (SCHEMA_VERSION,)).fetchone():
            db.executescript("BEGIN IMMEDIATE;" + SCHEMA.replace("PRAGMA foreign_keys = ON;", "")
                             + f"INSERT OR IGNORE INTO schema_migrations VALUES ({SCHEMA_VERSION}, 0); COMMIT;")
    return db


@contextmanager
def transaction(db: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


def split_words(text: str) -> str:
    return " ".join(w.lower() for w in SPLIT.split(CAMEL.sub(" ", text)) if w)


def indexed_words(text: str, lexical: str = "") -> str:
    return split_words(text) + (f" {lexical} {split_words(lexical)}" if lexical else "")


def prior(p: float, n: float) -> tuple[float, float]:
    return n * p, n * (1 - p)


def epoch(db: sqlite3.Connection) -> int:
    return int(db.execute("SELECT value FROM meta WHERE key = 'vector_epoch'").fetchone()[0])


def bump_epoch(db: sqlite3.Connection) -> None:
    db.execute("UPDATE meta SET value = value + 1 WHERE key = 'vector_epoch'")


def insert_node(db: sqlite3.Connection, draft: NodeDraft, project: str | None, unit: str | None, parent: str | None, now: int) -> str:
    node_id = ulid(now)
    a, b = prior(*draft.prior)
    db.execute(
        "INSERT INTO nodes (id, kind, canonical_key, project_id, unit_id, parent_id, origin_id, title, subtype, trust_a, trust_b,"
        " trust_updated_at, searchable, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (node_id, draft.kind, draft.key, project, unit, parent, draft.origin, draft.title, draft.subtype, a, b, now, int(draft.searchable),
         now, now),
    )
    return node_id


def fts_rows(db: sqlite3.Connection, node_id: str) -> list[sqlite3.Row]:
    return db.execute(
        "SELECT c.rid, c.text, c.text_split, n.canonical_key, n.title, n.kind || ' ' || n.subtype AS tags FROM nodes n"
        " JOIN chunks c ON c.revision_id = n.current_rev WHERE n.id = ?",
        (node_id,),
    ).fetchall()


def drop_chunks(db: sqlite3.Connection, revision: str | None) -> bool:
    if revision is None:
        return False
    rids = [r[0] for r in db.execute("SELECT rid FROM chunks WHERE revision_id = ?", (revision,))]
    db.executemany("DELETE FROM chunks_fts WHERE rowid = ?", [(r,) for r in rids])
    had_vectors = bool(rids) and db.execute(
        f"SELECT 1 FROM chunk_vectors WHERE chunk_rid IN ({','.join('?' * len(rids))}) LIMIT 1", rids
    ).fetchone() is not None
    db.execute("DELETE FROM chunks WHERE revision_id = ?", (revision,))
    return had_vectors


def write_chunks(db: sqlite3.Connection, node_id: str, revision: str, chunks: list[Chunk], model_id: str, now: int) -> bool:
    node = db.execute("SELECT canonical_key, title, kind || ' ' || subtype FROM nodes WHERE id = ?", (node_id,)).fetchone()
    wrote_vector = False
    for ordinal, chunk in enumerate(chunks):
        cursor = db.execute(
            "INSERT INTO chunks (id, revision_id, ordinal, text, text_split, token_count) VALUES (?, ?, ?, ?, ?, ?)",
            (ulid(now), revision, ordinal, chunk.text, indexed_words(chunk.text, chunk.lexical), chunk.tokens),
        )
        rid = cursor.lastrowid
        db.execute("INSERT INTO chunks_fts (rowid, canonical_key, title, tags, text, text_split) VALUES (?, ?, ?, ?, ?, ?)",
                   (rid, node[0], node[1], node[2], chunk.text, f"{indexed_words(chunk.text, chunk.lexical)} {split_words(node[0])}"))
        if chunk.vector is not None:
            db.execute("INSERT INTO chunk_vectors VALUES (?, ?, ?, ?)", (rid, model_id, len(chunk.vector) // 2, chunk.vector))
            wrote_vector = True
    return wrote_vector


def write_revision(db: sqlite3.Connection, node_id: str, draft: NodeDraft, chunks: list[Chunk] | None, model_id: str, batch: str, now: int) -> None:
    current = db.execute("SELECT current_rev FROM nodes WHERE id = ?", (node_id,)).fetchone()[0]
    version = db.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM node_revisions WHERE node_id = ?", (node_id,)).fetchone()[0]
    revision = ulid(now)
    db.execute(
        "INSERT INTO node_revisions (id, node_id, version, content_hash, ast_hash, span, body, fields, batch_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (revision, node_id, version, draft.content_hash, draft.ast_hash, draft.span, draft.body, json.dumps(draft.fields), batch, now),
    )
    db.execute("UPDATE nodes SET current_rev = ?, title = ?, subtype = ?, updated_at = ?, searchable = ? WHERE id = ?",
               (revision, draft.title, draft.subtype, now, int(draft.searchable), node_id))
    if chunks is None:
        db.execute("UPDATE chunks SET revision_id = ? WHERE revision_id = ?", (revision, current))
        return
    changed = drop_chunks(db, current)
    if write_chunks(db, node_id, revision, chunks, model_id, now) or changed:
        bump_epoch(db)


def retitle(db: sqlite3.Connection, node_id: str) -> None:
    for row in fts_rows(db, node_id):
        db.execute("DELETE FROM chunks_fts WHERE rowid = ?", (row["rid"],))
        db.execute("INSERT INTO chunks_fts (rowid, canonical_key, title, tags, text, text_split) VALUES (?, ?, ?, ?, ?, ?)",
                   (row["rid"], row["canonical_key"], row["title"], row["tags"], row["text"],
                    row["text_split"] + " " + split_words(row["canonical_key"])))


def tombstone(db: sqlite3.Connection, node_id: str, now: int) -> None:
    current = db.execute("SELECT current_rev FROM nodes WHERE id = ?", (node_id,)).fetchone()[0]
    if drop_chunks(db, current):
        bump_epoch(db)
    db.execute("DELETE FROM edges WHERE src = ? OR dst = ?", (node_id, node_id))
    db.execute("DELETE FROM link_candidates WHERE src = ? OR dst = ?", (node_id, node_id))
    db.execute("UPDATE nodes SET state = 'tombstoned', deleted_at = ?, updated_at = ? WHERE id = ?", (now, now, node_id))


def edge_confidence(db: sqlite3.Connection, edge_id: str) -> float:
    missing = 1.0
    for (detail,) in db.execute("SELECT detail FROM edge_evidence WHERE edge_id = ?", (edge_id,)):
        missing *= 1 - float(json.loads(detail).get("p", 0.5))
    return 1 - missing


def add_evidence(db: sqlite3.Connection, draft: EdgeDraft, src: str, dst: str, unit: str | None, now: int) -> None:
    kinds = db.execute("SELECT (SELECT kind FROM nodes WHERE id = ?), (SELECT kind FROM nodes WHERE id = ?)", (src, dst)).fetchone()
    if not allowed(draft.predicate, kinds[0], kinds[1]):
        raise ValueError(f"undeclared triple {kinds[0]} {draft.predicate} {kinds[1]}")
    row = db.execute("SELECT id FROM edges WHERE src = ? AND dst = ? AND predicate = ?", (src, dst, draft.predicate)).fetchone()
    a, b = prior(draft.p, 20.0)
    if row is None:
        edge_id = ulid(now)
        db.execute("INSERT INTO edges (id, src, dst, predicate, trust_a, trust_b, confidence, created_at, updated_at)"
                   " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (edge_id, src, dst, draft.predicate, a, b, draft.p, now, now))
    else:
        edge_id = row[0]
    detail = json.dumps({**draft.detail, "p": draft.p})
    db.execute("INSERT INTO edge_evidence (id, edge_id, unit_id, method, producer, producer_version, detail, created_at)"
               " VALUES (?, ?, ?, ?, ?, '1', ?, ?)", (ulid(now), edge_id, unit, draft.method, draft.producer, detail, now))
    db.execute("UPDATE edges SET confidence = ?, state = 'active', updated_at = ? WHERE id = ?",
               (edge_confidence(db, edge_id), now, edge_id))


def remove_evidence(db: sqlite3.Connection, evidence_id: str, now: int) -> None:
    edge_id = db.execute("SELECT edge_id FROM edge_evidence WHERE id = ?", (evidence_id,)).fetchone()[0]
    db.execute("DELETE FROM edge_evidence WHERE id = ?", (evidence_id,))
    if db.execute("SELECT 1 FROM edge_evidence WHERE edge_id = ?", (edge_id,)).fetchone() is None:
        db.execute("UPDATE edges SET state = 'tombstoned', updated_at = ? WHERE id = ?", (now, edge_id))
    else:
        db.execute("UPDATE edges SET confidence = ?, updated_at = ? WHERE id = ?", (edge_confidence(db, edge_id), now, edge_id))
