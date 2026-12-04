import gc
import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from omni.clock import mark, ulid
from omni.extract.common import Counter
from omni.extract.dispatch import EXTRACTOR_VERSION, extract_unit, role
from omni.link.contracts import contract_key, gc_contracts, spec_edges
from omni.link.contracts import plan as plan_contracts
from omni.link.docs import Scorer, plan_links
from omni.records import EdgeDraft, Extraction, NodeDraft
from omni.resolve import FileResolver, load_table
from omni.scan import FileStat, file_hash, scan
from omni.store import (
    Chunk,
    add_evidence,
    indexed_words,
    insert_node,
    remove_evidence,
    tombstone,
    transaction,
    write_revision,
)

RELIEF_EVERY = 200
Embed = Callable[[list[str]], np.ndarray[Any, np.dtype[np.float32]]]


@dataclass
class Source:
    project_id: str | None
    name: str
    root: Path
    prefix: str


@dataclass
class Report:
    changed: int = 0
    deleted: int = 0
    renamed: int = 0
    projects: set[str] = field(default_factory=set)


def stale_dependents(db: sqlite3.Connection, node_id: str, reason: str, now: int) -> None:
    anchor = db.execute("SELECT canonical_key FROM nodes WHERE id = ?", (node_id,)).fetchone()
    rows = db.execute("SELECT c.id, c.title FROM edges e JOIN nodes c ON c.id = e.src WHERE e.dst = ? AND e.predicate = 'about'"
                      " AND e.state = 'active' AND c.state IN ('active', 'proposed')", (node_id,)).fetchall()
    for claim, statement in rows:
        db.execute("UPDATE nodes SET state = 'stale', updated_at = ? WHERE id = ?", (now, claim))
        payload = {"claim": claim, "statement": statement, "anchor": anchor[0] if anchor else node_id, "reason": reason}
        db.execute("INSERT INTO jobs (id, kind, payload, state, created_at) VALUES (?, 'reverify', ?, 'open', ?)",
                   (ulid(now), json.dumps(payload), now))


class Indexer:
    def __init__(self, db: sqlite3.Connection, now: Callable[[], int], embed: Embed, count: Counter, model_id: str,
                 links: Callable[[], tuple[Any, Scorer]] | None = None) -> None:
        self.db, self.now, self.embed, self.count, self.model_id = db, now, embed, count, model_id
        self.links = links
        self.batch: str | None = None
        self.dirty_units: set[str] = set()
        self.key_projects: set[str] = set()
        row = db.execute("SELECT value FROM meta WHERE key = 'pending_links'").fetchone()
        self.full = bool(row and row[0])
        self.reconciled = 0

    def locator(self, source: Source, rel: str) -> str:
        return f"global:{rel}" if source.project_id is None else rel

    def units(self, source: Source) -> dict[str, sqlite3.Row]:
        rows = self.db.execute("SELECT id, locator, size, mtime, extractor_version, content_hash FROM extraction_units"
                               " WHERE COALESCE(project_id, '') = ? AND state = 'active'",
                               (source.project_id or "",)).fetchall()
        return {row["locator"]: row for row in rows}

    def sync(self, source: Source, report: Report) -> None:
        mark("extract")
        files = scan(source.root)
        known = self.units(source)
        present = {self.locator(source, rel): stat for rel, stat in files.items()}
        dirty: list[tuple[str, FileStat, str]] = []
        for locator, stat in present.items():
            row = known.get(locator)
            if row is not None and row["size"] == stat.size and row["mtime"] == stat.mtime and row["extractor_version"] == EXTRACTOR_VERSION:
                continue
            digest = file_hash(source.root / stat.rel)
            if row is not None and row["content_hash"] == digest and row["extractor_version"] == EXTRACTOR_VERSION:
                continue
            dirty.append((locator, stat, digest))
        gone = {loc: row for loc, row in known.items() if loc not in present}
        self.renames(source, dirty, gone, report)
        for locator, stat, digest in dirty:
            self.reconcile(source, locator, stat, digest)
            self.relieve()
            report.changed += 1
            report.projects.add(source.name)
        for row in gone.values():
            self.delete_unit(row)
            self.key_projects.add(source.name)
            report.deleted += 1
            report.projects.add(source.name)

    def relieve(self) -> None:
        self.reconciled += 1
        if self.reconciled % RELIEF_EVERY == 0:
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            gc.collect()

    def renames(self, source: Source, dirty: list[tuple[str, FileStat, str]], gone: dict[str, sqlite3.Row], report: Report) -> None:
        by_hash = {row["content_hash"]: loc for loc, row in gone.items()}
        for locator, _, digest in dirty:
            old = by_hash.pop(digest, None)
            if old is None:
                continue
            row = gone.pop(old)
            with transaction(self.db):
                self.move_unit(source, row, locator)
            report.renamed += 1
            self.key_projects.add(source.name)

    def move_unit(self, source: Source, row: sqlite3.Row, locator: str) -> None:
        old_rel, new_rel = row["locator"].removeprefix("global:"), locator.removeprefix("global:")
        self.db.execute("UPDATE extraction_units SET locator = ? WHERE id = ?", (locator, row["id"]))
        for node_id, key in self.db.execute("SELECT id, canonical_key FROM nodes WHERE unit_id = ?", (row["id"],)).fetchall():
            self.db.execute("UPDATE nodes SET canonical_key = ? WHERE id = ?", (key.replace(old_rel, new_rel, 1), node_id))

    def ensure_batch(self) -> str:
        if self.batch is None:
            self.batch = ulid(self.now())
            self.db.execute("INSERT OR REPLACE INTO meta VALUES ('pending_links', 1)")
            self.db.execute("INSERT INTO batches (id, kind, state, created_at, applied_at) VALUES (?, 'reconcile', 'applied', ?, ?)",
                            (self.batch, self.now(), self.now()))
        return self.batch

    def extract(self, source: Source, locator: str, stat: FileStat) -> Extraction:
        rel = locator.removeprefix("global:")
        text = (source.root / stat.rel).read_text(encoding="utf-8", errors="replace")
        extraction = extract_unit(source.name, rel, f"{source.prefix}{rel}", text, self.count)
        if source.project_id is not None:
            for draft in extraction.nodes:
                if draft.parent is None and draft.kind in {"file", "document"}:
                    extraction.edges.append(EdgeDraft(src=f"project:{source.name}", dst=draft.key, predicate="contains",
                                                      method="ast", producer="extract", p=1.0))
        return extraction

    def existing(self, unit_id: str | None) -> dict[str, sqlite3.Row]:
        rows = self.db.execute(
            "SELECT n.*, r.content_hash AS rev_hash, r.span AS rev_span, r.body AS rev_body, r.ast_hash AS rev_ast FROM nodes n"
            " LEFT JOIN node_revisions r ON r.id = n.current_rev WHERE n.unit_id = ? AND n.state != 'tombstoned'", (unit_id,))
        return {row["canonical_key"]: row for row in rows}

    def chunk_texts(self, revision: str | None) -> list[tuple[str, str]]:
        return [(r[0], r[1]) for r in self.db.execute("SELECT text, text_split FROM chunks WHERE revision_id = ? ORDER BY ordinal", (revision,))]

    def plan(self, drafts: list[NodeDraft], old: dict[str, sqlite3.Row]) -> dict[str, list[Chunk] | None]:
        needed: dict[str, list[str] | None] = {}
        lexicals = {draft.key: draft.lexical for draft in drafts}
        for draft in drafts:
            row = old.get(draft.key)
            if row is not None and (row["rev_hash"], row["rev_span"], row["rev_body"], row["title"]) == (draft.content_hash, draft.span, draft.body, draft.title):
                continue
            texts = draft.chunks if draft.searchable else []
            stored = [(t, indexed_words(t, draft.lexical if i == 0 else "")) for i, t in enumerate(texts)]
            needed[draft.key] = None if row is not None and self.chunk_texts(row["current_rev"]) == stored and row["title"] == draft.title else texts
        flat = [t for wanted in needed.values() if wanted for t in wanted]
        vectors = self.embed(flat) if flat else np.zeros((0, 0), dtype=np.float32)
        result: dict[str, list[Chunk] | None] = {}
        position = 0
        for key, wanted in needed.items():
            if wanted is None:
                result[key] = None
                continue
            vector = [np.asarray(vectors[position + i], dtype=np.float16).tobytes() for i in range(len(wanted))]
            result[key] = [Chunk(t, self.count(t), vector[i], lexicals[key] if i == 0 else "") for i, t in enumerate(wanted)]
            position += len(wanted)
        return result

    def reconcile(self, source: Source, locator: str, stat: FileStat, digest: str) -> None:
        extraction = self.extract(source, locator, stat)
        unit = self.db.execute("SELECT id FROM extraction_units WHERE COALESCE(project_id, '') = ? AND locator = ?",
                               (source.project_id or "", locator)).fetchone()
        unit_id = unit[0] if unit else ulid(self.now())
        old = self.existing(unit_id) if unit else {}
        planned = self.plan(extraction.nodes, old)
        self.dirty_units.add(unit_id)
        with transaction(self.db):
            self.write_unit(source, unit_id, locator, stat, digest, extraction, unit is None)
            self.write_nodes((source.project_id, source.name), unit_id, extraction.nodes, planned, old)
            self.diff_evidence(unit_id, extraction.edges, "extract")

    def write_unit(self, source: Source, unit_id: str, locator: str, stat: FileStat, digest: str, extraction: Extraction, new: bool) -> None:
        values = (digest, EXTRACTOR_VERSION, stat.size, stat.mtime, json.dumps(extraction.refs), self.now())
        if new:
            self.db.execute("INSERT INTO extraction_units (id, project_id, locator, role, content_hash, extractor_version, size, mtime,"
                            " refs, refreshed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (unit_id, source.project_id, locator, role(f"{source.prefix}{locator.removeprefix('global:')}"), *values))
        else:
            self.db.execute("UPDATE extraction_units SET content_hash = ?, extractor_version = ?, size = ?, mtime = ?, refs = ?,"
                            " refreshed_at = ?, state = 'active' WHERE id = ?", (*values, unit_id))

    def write_nodes(self, owner: tuple[str | None, str], unit_id: str | None, drafts: list[NodeDraft], planned: dict[str, list[Chunk] | None],
                    old: dict[str, sqlite3.Row]) -> None:
        now = self.now()
        ids = {key: row["id"] for key, row in old.items()}
        for draft in drafts:
            if draft.key not in planned:
                continue
            node_id = ids.get(draft.key) or self.revive(draft, unit_id)
            parent = ids.get(draft.parent or "") or self.node_id(draft.parent)
            if node_id is None or draft.key not in old:
                self.key_projects.add(owner[1])
            if node_id is None:
                node_id = insert_node(self.db, draft, owner[0], unit_id, parent, now)
            ids[draft.key] = node_id
            write_revision(self.db, node_id, draft, planned[draft.key], self.model_id, self.ensure_batch(), now)
            if draft.origin:
                self.supersede_origin(draft.origin, node_id, now)
            previous = old.get(draft.key)
            if previous is not None and previous["rev_ast"] and draft.ast_hash and previous["rev_ast"] != draft.ast_hash:
                stale_dependents(self.db, node_id, "anchor logic changed", now)
        for key, row in old.items():
            if key not in {d.key for d in drafts}:
                stale_dependents(self.db, row["id"], "anchor removed", now)
                tombstone(self.db, row["id"], now)
                self.key_projects.add(owner[1])

    def supersede_origin(self, origin: str, copy: str, now: int) -> None:
        if self.db.execute("SELECT 1 FROM nodes WHERE id = ? AND id != ? AND state NOT IN ('tombstoned', 'superseded')", (origin, copy)).fetchone():
            self.db.execute("DELETE FROM edges WHERE (src = ? OR dst = ?) AND predicate NOT IN ('supersedes', 'derived_from')", (origin, origin))
            self.db.execute("UPDATE nodes SET state = 'superseded', superseded_by = ?, updated_at = ? WHERE id = ?", (copy, now, origin))
            self.db.execute("INSERT OR REPLACE INTO aliases (old_id, new_id) VALUES (?, ?)", (origin, copy))

    def node_id(self, key: str | None) -> str | None:
        row = self.db.execute("SELECT id FROM nodes WHERE canonical_key = ?", (key,)).fetchone() if key else None
        return row[0] if row else None

    def revive(self, draft: NodeDraft, unit_id: str | None) -> str | None:
        node_id = self.node_id(draft.key)
        if node_id is not None:
            self.db.execute("UPDATE nodes SET state = 'active', deleted_at = NULL, unit_id = ? WHERE id = ?", (unit_id, node_id))
        return node_id

    def diff_evidence(self, unit_id: str, edges: list[EdgeDraft], producer: str) -> None:
        rows = self.db.execute(
            "SELECT ev.id, s.canonical_key, d.canonical_key, e.predicate, ev.method, ev.producer FROM edge_evidence ev"
            " JOIN edges e ON e.id = ev.edge_id JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst"
            " WHERE ev.unit_id = ? AND ev.producer = ?", (unit_id, producer)).fetchall()
        old = {tuple(r[1:]): r[0] for r in rows}
        new = {e.identity(): e for e in edges}
        now = self.now()
        for identity, evidence_id in old.items():
            if identity not in new:
                remove_evidence(self.db, evidence_id, now)
        for identity, edge in new.items():
            if identity in old:
                continue
            src, dst = self.node_id(edge.src), self.node_id(edge.dst)
            if src and dst:
                add_evidence(self.db, edge, src, dst, unit_id, now)

    def delete_unit(self, row: sqlite3.Row) -> None:
        now = self.now()
        with transaction(self.db):
            self.ensure_batch()
            for (node_id,) in self.db.execute("SELECT id FROM nodes WHERE unit_id = ? AND state != 'tombstoned'", (row["id"],)).fetchall():
                stale_dependents(self.db, node_id, "anchor removed", now)
                tombstone(self.db, node_id, now)
            for (evidence_id,) in self.db.execute("SELECT id FROM edge_evidence WHERE unit_id = ?", (row["id"],)).fetchall():
                remove_evidence(self.db, evidence_id, now)
            self.db.execute("DELETE FROM link_candidates WHERE unit_id = ?", (row["id"],))
            self.db.execute("UPDATE extraction_units SET state = 'deleted', refreshed_at = ? WHERE id = ?", (now, row["id"]))

    def importers(self, projects: set[str]) -> set[str]:
        marks = ",".join("?" * len(projects))
        rows = self.db.execute(
            "SELECT DISTINCT sp.name FROM edges e JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst JOIN projects sp ON sp.id = s.project_id"
            f" JOIN projects dp ON dp.id = d.project_id WHERE e.predicate = 'imports' AND dp.name IN ({marks})", tuple(projects)).fetchall()
        return {r[0] for r in rows}

    def resolve_changes(self) -> None:
        projects = self.key_projects - {"global"}
        if self.full:
            projects = {r[0] for r in self.db.execute("SELECT name FROM projects")}
        if not projects and not self.dirty_units:
            return
        if projects:
            projects |= self.importers(projects)
        mark("resolve_calls")
        table = load_table(self.db)
        rows = self.db.execute("SELECT u.id, u.locator, p.name FROM extraction_units u JOIN projects p ON p.id = u.project_id"
                               " WHERE u.state = 'active' AND u.role = 'code'").fetchall()
        for unit_id, locator, project in rows:
            if project not in projects and unit_id not in self.dirty_units:
                continue
            refs = self.db.execute("SELECT refs FROM extraction_units WHERE id = ?", (unit_id,)).fetchone()[0]
            resolver = FileResolver(table, project, locator, json.loads(refs))
            self.relieve()
            edges, ambiguous = resolver.edges()
            with transaction(self.db):
                self.diff_evidence(unit_id, edges + resolver.file_imports(), "resolver")
                self.write_candidates(unit_id, ambiguous)
        mark("link_contracts")
        self.link_contracts()
        mark("link_docs")
        self.link_docs()
        with transaction(self.db):
            self.db.execute("INSERT OR REPLACE INTO meta VALUES ('pending_links', 0)")
        mark("done")

    def link_docs(self) -> None:
        units = {r[0] for r in self.db.execute("SELECT id FROM extraction_units WHERE role = 'doc' AND state = 'active'")}
        units = units if self.full else units & self.dirty_units
        if not units or self.links is None:
            return
        edges, review = plan_links(self.db, units, *self.links())
        with transaction(self.db):
            for unit_id in units:
                self.diff_evidence(unit_id, edges.get(unit_id, []), "doclinker")
            self.db.execute(f"DELETE FROM link_candidates WHERE predicate = 'documents' AND unit_id IN ({','.join('?' * len(units))})", tuple(units))
            for section, target, p in review:
                ids = self.node_id(section), self.node_id(target)
                if ids[0] and ids[1]:
                    unit = self.db.execute("SELECT unit_id FROM nodes WHERE id = ?", (ids[0],)).fetchone()[0]
                    self.db.execute("INSERT OR IGNORE INTO link_candidates (src, dst, predicate, p, unit_id) VALUES (?, ?, 'documents', ?, ?)",
                                    (ids[0], ids[1], p, unit))

    def link_contracts(self) -> None:
        drafts, edges, candidates, fresh = plan_contracts(self.db)
        rows = self.db.execute("SELECT n.*, r.content_hash AS rev_hash, r.span AS rev_span, r.body AS rev_body, r.ast_hash AS rev_ast FROM nodes n LEFT JOIN"
                               " node_revisions r ON r.id = n.current_rev WHERE n.kind = 'contract' AND n.state != 'tombstoned'").fetchall()
        old = {row["canonical_key"]: row for row in rows}
        planned = self.plan(list(drafts.values()), old)
        for unit_id, extra in spec_edges(self.db).items():
            edges.setdefault(unit_id, []).extend(extra)
        units = {r[0] for r in self.db.execute("SELECT DISTINCT unit_id FROM edge_evidence WHERE producer = 'contracts'")} | set(edges)
        with transaction(self.db):
            self.db.executemany("INSERT OR REPLACE INTO unit_mentions VALUES (?, ?, ?, ?, ?)", fresh)
            self.write_nodes((None, "contracts"), None, list(drafts.values()), planned, {k: v for k, v in old.items() if k in drafts})
            for unit_id in units:
                self.diff_evidence(unit_id, edges.get(unit_id, []), "contracts")
            gc_contracts(self.db, set(drafts), self.now())
            self.db.execute("DELETE FROM link_candidates WHERE predicate = 'consumes'")
            for pair in candidates:
                ids = self.node_id(pair["consumer"].symbol), self.node_id(contract_key(pair["provider"]))
                if ids[0] and ids[1]:
                    self.db.execute("INSERT OR IGNORE INTO link_candidates (src, dst, predicate, p, features, unit_id) VALUES (?, ?, 'consumes', ?, ?, ?)",
                                    (ids[0], ids[1], pair["p"], json.dumps(pair["features"]), pair["consumer"].unit))

    def write_candidates(self, unit_id: str, ambiguous: list[tuple[str, str, float]]) -> None:
        old = {(r[0], r[1]) for r in self.db.execute("SELECT s.canonical_key, d.canonical_key FROM link_candidates c JOIN nodes s ON s.id = c.src"
                                                    " JOIN nodes d ON d.id = c.dst WHERE c.unit_id = ? AND c.predicate = 'calls'", (unit_id,))}
        new = {(s, d): p for s, d, p in ambiguous}
        if old == set(new):
            return
        self.db.execute("DELETE FROM link_candidates WHERE unit_id = ? AND predicate = 'calls'", (unit_id,))
        for (src, dst), p in new.items():
            ids = self.node_id(src), self.node_id(dst)
            if ids[0] and ids[1]:
                self.db.execute("INSERT OR IGNORE INTO link_candidates (src, dst, predicate, p, unit_id) VALUES (?, ?, 'calls', ?, ?)",
                                (ids[0], ids[1], p, unit_id))
