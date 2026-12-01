import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from omni.envs import Service, ToolError
from omni.knowledge import normalized, render
from omni.schemas import ClaimDraft
from omni.sleep import FRONT, file_of
from omni.store import connect
from omni.tools import resolve_node

ROWS = 200
READ = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
FOLDERS = {"rule": "rules", "skill": "skills", "mode": "modes"}


def read_only(action: int, *_: Any) -> int:
    return sqlite3.SQLITE_OK if action in READ else sqlite3.SQLITE_DENY


def run_sql(service: Service, env: str, query: str) -> dict[str, Any]:
    if not service.db_path(env).exists():
        raise ToolError("scope_unresolved", f"no environment {env}")
    db = connect(service.db_path(env), readonly=True)
    try:
        db.execute("PRAGMA query_only = ON")
        db.set_authorizer(read_only)
        try:
            cursor = db.execute(query)
            rows = cursor.fetchmany(ROWS + 1)
        except sqlite3.Error as error:
            raise ToolError("read_only_violation", str(error)) from error
        columns = [d[0] for d in cursor.description or []]
        return {"env": env, "columns": columns, "rows": [list(r) for r in rows[:ROWS]], "truncated": len(rows) > ROWS}
    finally:
        db.close()


def with_origin(text: str, origin: str) -> str:
    meta = FRONT.match(text)
    if meta is None:
        return f"---\norigin_id: {origin}\n---\n{text}"
    lines = [ln for ln in meta.group(1).splitlines() if not ln.startswith("origin_id:")] + [f"origin_id: {origin}"]
    return "---\n" + "\n".join(lines) + "\n---\n" + text[meta.end():]


def claim_file(row: sqlite3.Row, db: sqlite3.Connection) -> tuple[str, str]:
    fields = json.loads(db.execute("SELECT fields FROM node_revisions WHERE id = ?", (row["current_rev"],)).fetchone()[0])
    draft = normalized(ClaimDraft(**{k: v for k, v in fields.get("slots", {}).items() if v}))
    slots = {k: " ".join(str(v).split()) for k, v in draft.model_dump().items() if k in {"statement", "when", "do", "avoid", "why"} and v}
    meta = "\n".join([f"origin_id: {row['id']}", f"subtype: {row['subtype'] or 'fact'}"] + [f"{k}: {v}" for k, v in slots.items()])
    slug = "-".join(re.findall(r"[a-z0-9]+", draft.statement.lower())[:8]) or row["id"].lower()
    return f"{slug}.md", f"---\n{meta}\n---\n{render(draft)}\n"


def promotion(service: Service, env: str, row: sqlite3.Row) -> tuple[Path, str]:
    db = service.db(env)
    root = service.home / "global" / "sources"
    kind = "rule" if row["kind"] == "claim" and row["subtype"] == "rule" else row["kind"]
    if kind == "claim":
        name, text = claim_file(row, db)
        return root / "claims" / name, text
    if kind not in FOLDERS or row["unit_id"] is None:
        raise ToolError("not_found", f"{row['canonical_key']} cannot be promoted")
    unit = db.execute("SELECT locator FROM extraction_units WHERE id = ?", (row["unit_id"],)).fetchone()
    source = file_of(service, env, row["project_id"], unit[0])
    return root / FOLDERS[kind] / source.name, with_origin(source.read_text(encoding="utf-8"), row["id"])


def promote(service: Service, env: str, reference: str) -> dict[str, Any]:
    db = service.db(env)
    row = resolve_node(db, reference)
    unit = db.execute("SELECT locator FROM extraction_units WHERE id = ?", (row["unit_id"],)).fetchone() if row["unit_id"] else None
    if unit is not None and str(unit[0]).startswith("global:"):
        raise ToolError("not_found", f"{row['canonical_key']} is already global")
    target, text = promotion(service, env, row)
    if target.exists() and f"origin_id: {row['id']}" not in target.read_text(encoding="utf-8"):
        raise ToolError("ambiguous", f"{target.name} already exists in global sources")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    temporary.replace(target)
    synced = {name: vars(service.sync(name)) | {"projects": None} for name in service.envs()}
    return {"path": str(target), "origin_id": row["id"], "synced": sorted(synced)}
