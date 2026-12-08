import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

from omni.envs import Service, ToolError, normal_root
from omni.store import transaction

PERSONAL = ("retrieval_items", "retrievals", "jobs")
EXPORT_VERSION = "1"


def export_env(service: Service, env: str, out: Path, knowledge_only: bool) -> dict[str, Any]:
    if not service.db_path(env).exists():
        raise ToolError("scope_unresolved", f"no environment {env}")
    out.parent.mkdir(parents=True, exist_ok=True)
    return export_knowledge(service, env, out) if knowledge_only else export_snapshot(service, env, out)


def export_snapshot(service: Service, env: str, out: Path) -> dict[str, Any]:
    out.unlink(missing_ok=True)
    target = sqlite3.connect(out, isolation_level=None)
    try:
        service.db(env).backup(target)
        target.execute("PRAGMA foreign_keys = ON")
        for table in PERSONAL:
            target.execute(f"DELETE FROM {table}")
        target.execute("CREATE TABLE export_info (key TEXT PRIMARY KEY, value TEXT NOT NULL) STRICT")
        target.executemany("INSERT INTO export_info VALUES (?, ?)",
                           [("export_profile", service.profile), ("export_model_id", service.model_id), ("export_version", EXPORT_VERSION)])
        target.execute("VACUUM")
        counts = {t: target.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("projects", "nodes", "edges", "chunks", "chunk_vectors")}
    finally:
        target.close()
    return {"env": env, "out": str(out), "mode": "snapshot", "stripped": list(PERSONAL), "counts": counts}


def export_knowledge(service: Service, env: str, out: Path) -> dict[str, Any]:
    db = service.db(env)
    lines = []
    rows = db.execute("SELECT n.id, r.fields FROM nodes n JOIN node_revisions r ON r.id = n.current_rev WHERE n.kind = 'claim' AND n.state = 'active'")
    for node_id, fields in rows.fetchall():
        slots = json.loads(fields).get("slots")
        if not slots:
            continue
        anchors = [r[0] for r in db.execute("SELECT d.canonical_key FROM edges e JOIN nodes d ON d.id = e.dst WHERE e.src = ?"
                                            " AND e.predicate = 'about' AND e.state = 'active'", (node_id,))]
        lines.append(json.dumps({k: v for k, v in slots.items() if v} | {"anchors": anchors}))
    out.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return {"env": env, "out": str(out), "mode": "knowledge", "claims": len(lines)}


def import_env(service: Service, source: Path, env: str, repos_root: Path | None, mapping: dict[str, Path], force: bool) -> dict[str, Any]:
    if not source.is_file():
        raise ToolError("not_found", f"no file {source}")
    if source.suffix == ".jsonl":
        return import_knowledge(service, source, env)
    from omni.client import alive

    if alive(service.home / "daemon.json"):
        raise ToolError("daemon_running", "stop the daemon first: omni stop")
    if service.db_path(env).exists() and not force:
        raise ToolError("exists", f"environment {env} already exists; pass --force to replace it")
    copy_snapshot(service, source, env)
    remapped, uncloned = remap(service, env, repos_root, mapping)
    from omni.doctor import run_doctor

    findings = run_doctor(service, env)
    db = service.db(env)
    return {"env": env, "projects_remapped": remapped, "projects_uncloned": uncloned,
            "nodes": db.execute("SELECT COUNT(*) FROM nodes").fetchone()[0],
            "claims": db.execute("SELECT COUNT(*) FROM nodes WHERE kind = 'claim'").fetchone()[0],
            "doctor_findings": len(findings), "findings": findings[:20], "next": f"omni sync --env {env}"}


def copy_snapshot(service: Service, source: Path, env: str) -> None:
    snapshot = sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True)
    try:
        try:
            info = dict(snapshot.execute("SELECT key, value FROM export_info").fetchall())
        except sqlite3.DatabaseError as error:
            raise ToolError("invalid_snapshot", f"{source} is not an omni export ({error})") from error
        if (info.get("export_profile"), info.get("export_model_id")) != (service.profile, service.model_id):
            raise ToolError("profile_mismatch", f"snapshot uses profile {info.get('export_profile')} with {info.get('export_model_id')}; "
                                                f"this machine uses {service.profile} with {service.model_id}")
        service.close()
        target = service.db_path(env)
        target.parent.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm"):
            Path(f"{target}{suffix}").unlink(missing_ok=True)
        copy = sqlite3.connect(target, isolation_level=None)
        try:
            snapshot.backup(copy)
            copy.execute("DROP TABLE export_info")
        finally:
            copy.close()
    finally:
        snapshot.close()


def remap(service: Service, env: str, repos_root: Path | None, mapping: dict[str, Path]) -> tuple[list[str], list[str]]:
    db = service.db(env)
    registry = {k: v for k, v in service.registry().items() if v["env"] != env}
    remapped, uncloned = [], []
    for (name,) in db.execute("SELECT name FROM projects ORDER BY name").fetchall():
        path = mapping.get(name) or (repos_root / name if repos_root else None)
        if path is None or not path.is_dir():
            uncloned.append(name)
            continue
        registry[normal_root(path)] = {"name": name, "env": env, "path": str(path.resolve())}
        with transaction(db):
            db.execute("UPDATE projects SET root_path = ? WHERE name = ?", (normal_root(path), name))
        remapped.append(name)
    service.save_registry(registry)
    return remapped, uncloned


def import_knowledge(service: Service, source: Path, env: str) -> dict[str, Any]:
    from omni.tools import dispatch

    workspace = next((e["path"] for e in service.registry().values() if e["env"] == env), None)
    if workspace is None:
        raise ToolError("scope_unresolved", f"register a repository in {env} first: omni add <repo> --env {env}")
    ops: Counter[str] = Counter()
    for line in (raw for raw in source.read_text(encoding="utf-8").splitlines() if raw.strip()):
        context = {"workspace_path": workspace, "session_id": "import"}
        try:
            proposal = dispatch(service, "omni_propose_knowledge", context | {"draft": json.loads(line)})
            op = (proposal.get("recommended") or [{"op": "CREATE"}])[0]
            if op["op"] not in {"CREATE", "NOOP", "ENHANCE"}:
                ops[f"skipped_{op['op'].lower()}"] += 1
                continue
            chosen = {"op": op["op"]} | ({"target": op["target"]} if op.get("target") else {})
            dispatch(service, "omni_commit_knowledge", context | {"proposal_id": proposal["proposal_id"], "ops": [chosen]})
            ops[op["op"]] += 1
        except ToolError as error:
            ops[f"failed_{error.code}"] += 1
    return {"env": env, "mode": "knowledge", "ops": dict(ops)}
