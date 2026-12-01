import base64
import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from omni.envs import Service, ToolError
from omni.store import bump_epoch, connect, transaction

GRAPH = ("extraction_units", "node_revisions", "nodes", "chunks", "chunk_vectors", "edges", "edge_evidence", "aliases", "link_candidates")
FTS = "canonical_key, title, tags, text, text_split"


def backup_path(service: Service, env: str, batch: str) -> Path:
    return service.db_path(env).parent / "backups" / f"{batch}.db"


def backup(service: Service, env: str, batch: str) -> Path:
    path = backup_path(service, env, batch)
    path.parent.mkdir(parents=True, exist_ok=True)
    source, target = connect(service.db_path(env), readonly=True), sqlite3.connect(path)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    return path


def file_record(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "before": None}
    return {"path": str(path), "before": base64.b64encode(path.read_bytes()).decode(), "mtime_ns": path.stat().st_mtime_ns}


def restore_file(record: dict[str, Any]) -> None:
    path = Path(record["path"])
    if record["before"] is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(base64.b64decode(record["before"]))
    os.utime(path, ns=(record["mtime_ns"], record["mtime_ns"]))


def restore_tables(service: Service, env: str, source: Path, batches: list[str], moved: list[list[str]]) -> None:
    db = connect(service.db_path(env))
    db.execute("ATTACH DATABASE ? AS b", (str(source),))
    try:
        with transaction(db):
            db.execute("PRAGMA defer_foreign_keys = ON")
            db.execute("DELETE FROM chunks_fts")
            for table in reversed(GRAPH):
                db.execute(f"DELETE FROM main.{table}")
            for table in GRAPH:
                db.execute(f"INSERT INTO main.{table} SELECT * FROM b.{table}")
            db.execute(f"INSERT INTO chunks_fts (rowid, {FTS}) SELECT rowid, {FTS} FROM b.chunks_fts")
            db.executemany("UPDATE feedback SET target_id = ? WHERE id = ?", [(old, feedback) for feedback, old in moved])
            bump_epoch(db)
            db.executemany("UPDATE batches SET state = 'rolled_back' WHERE id = ?", [(b,) for b in batches])
    finally:
        db.execute("DETACH DATABASE b")
        db.close()


def rollback(service: Service, env: str, batch: str) -> dict[str, Any]:
    db = service.db(env)
    row = db.execute("SELECT ops, state FROM batches WHERE id = ?", (batch,)).fetchone()
    if row is None or row["state"] != "applied":
        raise ToolError("not_found", f"no applied batch {batch}")
    ops = json.loads(row["ops"])
    source = backup_path(service, env, batch)
    if not isinstance(ops, dict) or not source.exists():
        raise ToolError("not_found", f"batch {batch} has no rollback snapshot")
    through = ops.get("through", batch)
    later = [r[0] for r in db.execute("SELECT id FROM batches WHERE id > ? AND state = 'applied'", (through,))]
    if later:
        raise ToolError("conflict", f"roll back the later batches first: {', '.join(later)}")
    covered = [r[0] for r in db.execute("SELECT id FROM batches WHERE id >= ? AND id <= ? AND state = 'applied'", (batch, through))]
    for record in reversed(ops.get("files", [])):
        restore_file(record)
    restore_tables(service, env, source, covered, ops.get("feedback", []))
    source.unlink()
    return {"rolled_back": covered, "files": len(ops.get("files", []))}
