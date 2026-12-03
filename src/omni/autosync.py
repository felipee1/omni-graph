import json
import math
import sqlite3
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from omni.clock import ulid
from omni.envs import Service, SourceIndexer
from omni.reconcile import Report, Source
from omni.records import NodeDraft
from omni.store import Chunk, bump_epoch, transaction

EMBED_BATCH = 32
OPEN_EMBED = "SELECT id, payload FROM jobs WHERE kind = 'embed' AND state IN ('open', 'running')"
MISSING = ("SELECT c.rid, c.text FROM chunks c WHERE NOT EXISTS (SELECT 1 FROM chunk_vectors v WHERE v.chunk_rid = c.rid"
           " AND v.model_id = ?) ORDER BY c.rid LIMIT ?")


def no_vectors(texts: list[str]) -> np.ndarray[Any, np.dtype[np.float32]]:
    return np.zeros((len(texts), 1), dtype=np.float32)


class LexicalIndexer(SourceIndexer):
    def plan(self, drafts: list[NodeDraft], old: dict[str, sqlite3.Row]) -> dict[str, list[Chunk] | None]:
        planned = super().plan(drafts, old)
        return {key: None if chunks is None else [replace(c, vector=None) for c in chunks] for key, chunks in planned.items()}


def workspace_sources(service: Service, env: str, workspace: str) -> list[Source]:
    here = Path(workspace).resolve()
    return [s for s in service.sources(env) if s.project_id is None or here.is_relative_to(s.root.resolve())]


def due_sources(service: Service, env: str, workspace: str) -> list[Source]:
    every, now, gate = float(service.config.get("auto_sync_seconds", 30)), time.monotonic(), f"{env}|{workspace}"
    if every <= 0 or now - service.checked.get(gate, -math.inf) < every:
        return []
    service.checked[gate] = now
    due = [s for s in workspace_sources(service, env, workspace) if now - service.checked.get(f"{env}:{s.name}", -math.inf) >= every]
    for source in due:
        service.checked[f"{env}:{source.name}"] = now
    return due


def lazy_sync(service: Service, env: str, workspace: str) -> Report:
    report = Report()
    due = due_sources(service, env, workspace)
    if not due:
        return report
    db = service.db(env)
    indexer = LexicalIndexer(db, service.clock.now, no_vectors, service.embedder.count_tokens, service.model_id)
    for source in due:
        indexer.sync(source, report)
    if not indexer.dirty_units and not indexer.key_projects:
        return report
    now = service.clock.now()
    payload = json.dumps({"units": sorted(indexer.dirty_units), "projects": sorted(indexer.key_projects)})
    with transaction(db):
        if not indexer.full:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('pending_links', 0)")
        db.execute("INSERT INTO jobs (id, kind, payload, state, created_at) VALUES (?, 'embed', ?, 'open', ?)", (ulid(now), payload, now))
    return report


def embed_missing(service: Service, db: sqlite3.Connection, limit: int) -> int:
    rows = db.execute(MISSING, (service.model_id, limit)).fetchall()
    if not rows:
        return 0
    vectors = service.embedder.embed([r["text"] for r in rows])
    with transaction(db):
        db.executemany("INSERT OR REPLACE INTO chunk_vectors VALUES (?, ?, ?, ?)",
                       [(r["rid"], service.model_id, vectors.shape[1], np.asarray(v, dtype=np.float16).tobytes()) for r, v in zip(rows, vectors, strict=True)])
        bump_epoch(db)
    return len(rows)


def link_pending(service: Service, env: str, jobs: list[sqlite3.Row]) -> None:
    indexer = service.indexer(env)
    for job in jobs:
        payload = json.loads(job["payload"])
        indexer.dirty_units |= set(payload["units"])
        indexer.key_projects |= set(payload["projects"])
    indexer.resolve_changes()
    with transaction(service.db(env)):
        service.db(env).executemany("UPDATE jobs SET state = 'done' WHERE id = ?", [(j["id"],) for j in jobs])


def drain_embeds(service: Service, env: str, limit: int = EMBED_BATCH) -> int:
    db = service.db(env)
    jobs = db.execute(OPEN_EMBED).fetchall()
    if not jobs:
        return 0
    done = embed_missing(service, db, limit)
    if done == 0:
        link_pending(service, env, jobs)
    return done


def pending_embed(db: sqlite3.Connection, model_id: str) -> tuple[int, bool]:
    missing = db.execute("SELECT COUNT(*) FROM chunks c WHERE NOT EXISTS (SELECT 1 FROM chunk_vectors v WHERE v.chunk_rid = c.rid"
                         " AND v.model_id = ?)", (model_id,)).fetchone()[0]
    return int(missing), db.execute(OPEN_EMBED).fetchone() is not None
