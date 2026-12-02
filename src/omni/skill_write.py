import json
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from omni.envs import Service, ToolError
from omni.reconcile import Source
from omni.scan import FileStat, file_hash
from omni.schemas import WriteSkillInput
from omni.store import transaction

SIMILAR = 0.65


def skill_source(service: Service, env: str, args: WriteSkillInput) -> tuple[Source, Path]:
    if args.scope == "global":
        root = service.home / "global" / "sources"
        return Source(None, "global", root, "global/"), root / "skills" / f"{args.slug}.md"
    here = Path(args.workspace_path).resolve()
    for source in service.sources(env):
        if source.project_id is not None and here.is_relative_to(source.root.resolve()):
            return source, source.root / ".omni" / "skills" / f"{args.slug}.md"
    raise ToolError("scope_unresolved", "workspace_path is not inside an indexed project; open one project or pass scope=\"global\"")


def manifest(args: WriteSkillInput) -> str:
    return f"{args.slug}: {args.summary}\ntriggers: {', '.join(args.triggers)}"


def similar_skills(service: Service, db: sqlite3.Connection, args: WriteSkillInput) -> list[dict[str, Any]]:
    rows = db.execute("SELECT n.id, n.canonical_key, r.body FROM nodes n JOIN node_revisions r ON r.id = n.current_rev"
                      " WHERE n.kind = 'skill' AND n.state = 'active' AND n.canonical_key != ?", (f"skill:{args.slug}",)).fetchall()
    if not rows:
        return []
    vectors = service.embedder.embed([manifest(args)] + [r["body"] for r in rows])
    scored = sorted(zip((float(s) for s in vectors[1:] @ vectors[0]), rows, strict=True), key=lambda pair: -pair[0])
    return [{"id": r["id"], "key": r["canonical_key"], "manifest": r["body"], "similarity": round(s, 3)} for s, r in scored if s >= SIMILAR]


def check_target(db: sqlite3.Connection, args: WriteSkillInput, target: Path) -> None:
    row = db.execute("SELECT n.id, u.locator FROM nodes n JOIN extraction_units u ON u.id = n.unit_id WHERE n.canonical_key = ?"
                     " AND n.state = 'active'", (f"skill:{args.slug}",)).fetchone()
    found = [{"id": row["id"], "key": f"skill:{args.slug}", "locator": row["locator"]}] if row else []
    if target.exists() and args.overwrite:
        return
    if target.exists() or row:
        where = "at this scope" if target.exists() else f"elsewhere ({row['locator']}); update it at its own scope"
        raise ToolError("exists", f"skill {args.slug} already exists {where}; read it with omni_get, then pass overwrite=true to replace it", found)


def rendered(args: WriteSkillInput) -> str:
    body = args.body.strip()
    body = body if body.startswith("#") else f"# {args.slug}\n\n{body}"
    front = f"name: {args.slug}\nsummary: {args.summary.strip()}\ntriggers: {json.dumps(args.triggers, ensure_ascii=False)}"
    return f"---\n{front}\n---\n\n{body}\n"


def reindex(service: Service, env: str, source: Source, target: Path) -> None:
    indexer = service.indexer(env)
    rel = target.relative_to(source.root).as_posix()
    stat = target.stat()
    indexer.reconcile(source, indexer.locator(source, rel), FileStat(rel, stat.st_size, stat.st_mtime_ns // 1_000_000), file_hash(target))
    if not indexer.full:
        with transaction(service.db(env)):
            service.db(env).execute("INSERT OR REPLACE INTO meta VALUES ('pending_links', 0)")


def omni_write_skill(service: Service, args: WriteSkillInput) -> dict[str, Any]:
    env = service.env_for(args.workspace_path)
    db = service.db(env)
    source, target = skill_source(service, env, args)
    check_target(db, args, target)
    updated = target.exists()
    if not updated and not args.allow_similar:
        close = similar_skills(service, db, args)
        if close:
            raise ToolError("similar_skill", f"{len(close)} existing skill(s) cover this; update one of them (omni_get, then overwrite=true)"
                            " or pass allow_similar=true if it is really different", close)
    previous = source.root / ".omni-graph" / "archive" / target.relative_to(source.root)
    if updated:
        previous.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, previous)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(rendered(args), encoding="utf-8", newline="\n")
    temporary.replace(target)
    reindex(service, env, source, target)
    node = db.execute("SELECT id FROM nodes WHERE canonical_key = ? AND state = 'active'", (f"skill:{args.slug}",)).fetchone()
    return {"id": node["id"] if node else None, "key": f"skill:{args.slug}", "path": str(target), "scope": args.scope,
            "status": "updated" if updated else "created", "previous": str(previous) if updated else None, "next": "live in omni_brief and omni_get now; commit the file to share it"}
