import hashlib
import json
import sqlite3
import sys
from typing import Any

from omni.autosync import drain_embeds
from omni.clock import ulid
from omni.envs import Service, ToolError
from omni.external import (
    EXTERNAL,
    FAILURES,
    ExternalIndexer,
    Fetched,
    extraction,
    is_url,
    kind_of,
    load,
    local_path,
)
from omni.scan import FileStat
from omni.schemas import IngestInput
from omni.store import transaction

LEASE_MS = 300_000
UNITS = "SELECT * FROM extraction_units WHERE project_id IS NULL AND role = 'external' AND state = 'active'"


def locator_of(source: str, name: str) -> str:
    if is_url(source):
        return source.split("#", 1)[0].strip()
    local_path(source)
    return f"external:{name}"


def store(service: Service, env: str, locator: str, meta: dict[str, Any], fetched: Fetched, expires: int | None) -> int:
    indexer = service.indexer(env, ExternalIndexer)
    assert isinstance(indexer, ExternalIndexer)
    indexer.pending = extraction(meta["name"], meta["kind"], fetched.data, service.embedder.count_tokens)
    now = service.clock.now()
    indexer.reconcile(EXTERNAL, locator, FileStat(locator, len(fetched.data), now), hashlib.sha256(fetched.data).hexdigest())
    db = service.db(env)
    with transaction(db):
        db.execute("UPDATE extraction_units SET role = 'external', refs = ?, expires_at = ? WHERE project_id IS NULL AND locator = ?",
                   (json.dumps(indexer.pending.refs | {"external": meta}), expires, locator))
        if not indexer.full:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('pending_links', 0)")
    row = db.execute("SELECT COUNT(*) FROM nodes n JOIN extraction_units u ON u.id = n.unit_id WHERE u.project_id IS NULL"
                     " AND u.locator = ? AND n.state = 'active'", (locator,)).fetchone()
    return int(row[0])


def ingest(service: Service, env: str, args: IngestInput) -> dict[str, Any]:
    locator = locator_of(args.source, args.name)
    db = service.db(env)
    for row in db.execute(UNITS).fetchall():
        if json.loads(row["refs"])["external"]["name"] == args.name and row["locator"] != locator:
            raise ToolError("exists", f"the name {args.name} is already used by {row['locator']}")
    fetched = load(args.source, {})
    kind = kind_of(args.source, fetched, args.kind)
    meta = {"name": args.name, "source": args.source, "tags": args.tags, "kind": kind, "etag": fetched.etag,
            "last_modified": fetched.last_modified, "fail_count": 0, "ttl_hours": args.ttl_hours}
    expires = service.clock.now() + args.ttl_hours * 3_600_000 if args.ttl_hours else None
    nodes = store(service, env, locator, meta, fetched, expires)
    return {"name": args.name, "locator": locator, "kind": kind, "nodes": nodes, "expires_at": expires}


def remove(service: Service, env: str, rows: list[sqlite3.Row]) -> None:
    if not rows:
        return
    indexer = service.indexer(env)
    for row in rows:
        indexer.delete_unit(row)
    if not indexer.full:
        with transaction(service.db(env)):
            service.db(env).execute("INSERT OR REPLACE INTO meta VALUES ('pending_links', 0)")


def refresh_one(service: Service, env: str, row: sqlite3.Row) -> str:
    db, meta = service.db(env), json.loads(row["refs"])["external"]
    try:
        fetched = load(meta["source"], meta)
    except ToolError as error:
        if error.code not in {"fetch_failed", "fetch_blocked", "payload_too_large"}:
            raise
        meta["fail_count"] = int(meta.get("fail_count", 0)) + 1
        if meta["fail_count"] >= FAILURES:
            remove(service, env, [row])
            return "removed"
        with transaction(db):
            db.execute("UPDATE extraction_units SET refs = ? WHERE id = ?", (json.dumps(json.loads(row["refs"]) | {"external": meta}), row["id"]))
        return "failed"
    if fetched.status == 304 or hashlib.sha256(fetched.data).hexdigest() == row["content_hash"]:
        meta["fail_count"] = 0
        with transaction(db):
            db.execute("UPDATE extraction_units SET refreshed_at = ?, refs = ? WHERE id = ?",
                       (service.clock.now(), json.dumps(json.loads(row["refs"]) | {"external": meta}), row["id"]))
        return "not_modified"
    meta |= {"etag": fetched.etag, "last_modified": fetched.last_modified, "fail_count": 0}
    store(service, env, row["locator"], meta, fetched, row["expires_at"])
    return "updated"


def refresh(service: Service, env: str) -> dict[str, int]:
    rows = service.db(env).execute(UNITS).fetchall()
    now = service.clock.now()
    expired = [r for r in rows if r["expires_at"] is not None and r["expires_at"] <= now]
    gone = {r["id"] for r in expired}
    remove(service, env, expired)
    counts = {"expired": len(expired), "not_modified": 0, "updated": 0, "failed": 0, "removed": 0}
    for row in rows:
        if row["id"] not in gone:
            counts[refresh_one(service, env, row)] += 1
    return counts


def omni_ingest_external(service: Service, args: IngestInput) -> dict[str, Any]:
    env = service.env_for(args.workspace_path)
    locator_of(args.source, args.name)
    now = service.clock.now()
    job = ulid(now)
    with transaction(service.db(env)):
        service.db(env).execute("INSERT INTO jobs (id, kind, payload, state, created_at) VALUES (?, 'ingest', ?, 'open', ?)",
                                (job, args.model_dump_json(), now))
    return {"job_id": job, "status": "queued", "next": "the daemon fetches and indexes it; see omni_review_queue kind=jobs"}


def run_ingest_job(service: Service, env: str) -> bool:
    db, now = service.db(env), service.clock.now()
    job = db.execute("SELECT id, payload FROM jobs WHERE kind = 'ingest' AND (state = 'open' OR (state = 'running' AND lease_until < ?))"
                     " ORDER BY created_at LIMIT 1", (now,)).fetchone()
    if job is None:
        return False
    with transaction(db):
        db.execute("UPDATE jobs SET state = 'running', lease_until = ?, attempts = attempts + 1 WHERE id = ?", (now + LEASE_MS, job["id"]))
    request = json.loads(job["payload"])
    try:
        state, outcome, error = "done", ingest(service, env, IngestInput.model_validate(request)), None
    except ToolError as failure:
        state, outcome, error = "failed", None, f"{failure.code}: {failure.message}"
    with transaction(db):
        db.execute("UPDATE jobs SET state = ?, payload = ?, last_error = ?, lease_until = NULL WHERE id = ?",
                   (state, json.dumps(request | {"result": outcome}), error, job["id"]))
    return True


def background(service: Service) -> None:
    for env in service.envs():
        try:
            if run_ingest_job(service, env) or drain_embeds(service, env):
                return
        except Exception as error:
            print(f"omni background job in {env} failed: {error!r}", file=sys.stderr)
