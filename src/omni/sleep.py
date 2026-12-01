import difflib
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np

from omni.batches import backup, backup_path, file_record
from omni.clock import ulid
from omni.envs import Service, ToolError
from omni.gates import conflicts, run_gates
from omni.knowledge import compatible, entailment, thresholds
from omni.merging import merge_into

SKILL_AFFINITY, NEAR, NEIGHBOURS, NEAR_EXACT = 0.67, 0.55, 5, 0.6
FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def complete_link(affinity: np.ndarray[Any, Any], cut: float) -> list[list[int]]:
    groups = [[i] for i in range(len(affinity))]
    while True:
        best, pair = cut, None
        for a in range(len(groups)):
            for b in range(a + 1, len(groups)):
                link = min(float(affinity[i, j]) for i in groups[a] for j in groups[b])
                if link >= best:
                    best, pair = link, (a, b)
        if pair is None:
            return [g for g in groups if len(g) > 1]
        groups[pair[0]] += groups.pop(pair[1])


def file_of(service: Service, env: str, project: str | None, locator: str) -> Path:
    for source in service.sources(env):
        if source.project_id == project:
            return source.root / locator.removeprefix("global:")
    raise ToolError("not_found", f"no source for {locator}")


def archive_of(service: Service, env: str, project: str | None, locator: str) -> Path:
    path = file_of(service, env, project, locator)
    root = next(s.root for s in service.sources(env) if s.project_id == project)
    return root / ".omni-graph" / "archive" / path.relative_to(root)


def demoted(text: str) -> str:
    body = FRONT.sub("", text, count=1)
    return re.sub(r"^(#+) ", lambda m: "#" + m.group(1) + " ", body, flags=re.M).strip()


def merged_skill(texts: list[str]) -> str:
    head = FRONT.match(texts[0])
    triggers: list[str] = []
    for text in texts:
        meta = FRONT.match(text)
        line = next((ln for ln in (meta.group(1) if meta else "").splitlines() if ln.startswith("triggers:")), "triggers: []")
        triggers += [t for t in json.loads(line.split(":", 1)[1]) if t not in triggers]
    front = "\n".join(f"triggers: {json.dumps(triggers)}" if ln.startswith("triggers:") else ln for ln in head.group(1).splitlines()) if head else ""
    body = FRONT.sub("", texts[0], count=1).rstrip()
    return f"---\n{front}\n---\n" + body + "".join("\n\n" + demoted(t) for t in texts[1:]) + "\n"


def skill_affinity(service: Service, snap: sqlite3.Connection, rows: list[sqlite3.Row]) -> np.ndarray[Any, Any]:
    manifests = service.embedder.embed([r["body"] for r in rows])
    sections = []
    for row in rows:
        texts = [r[0] for r in snap.execute("SELECT r.body FROM nodes n JOIN node_revisions r ON r.id = n.current_rev WHERE n.kind = 'section'"
                                            " AND n.state = 'active' AND n.canonical_key LIKE ? AND r.body != ''", (row["canonical_key"] + "#%",))]
        sections.append(service.embedder.embed(texts or [row["body"]]))
    affinity = np.asarray(manifests @ manifests.T) / 2
    for i in range(len(rows)):
        for j in range(len(rows)):
            overlap = sections[i] @ sections[j].T
            affinity[i, j] += float(overlap.max(axis=1).mean() + overlap.max(axis=0).mean()) / 4
    return affinity


def skill_ops(service: Service, env: str, snap: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = snap.execute("SELECT n.id, n.canonical_key, n.current_rev, n.state, n.project_id, r.body, u.locator FROM nodes n JOIN node_revisions r"
                        " ON r.id = n.current_rev JOIN extraction_units u ON u.id = n.unit_id WHERE n.kind = 'skill' AND n.state = 'active'"
                        " ORDER BY n.canonical_key").fetchall()
    ops = []
    for group in complete_link(skill_affinity(service, snap, rows), SKILL_AFFINITY) if len(rows) > 1 else []:
        members = sorted((rows[i] for i in group), key=lambda r: (-len(file_of(service, env, r["project_id"], r["locator"]).read_text(encoding="utf-8")), r["canonical_key"]))
        texts = [file_of(service, env, r["project_id"], r["locator"]).read_text(encoding="utf-8") for r in members]
        content = merged_skill(texts)
        keep = members[0]
        diff = "".join(difflib.unified_diff(texts[0].splitlines(True), content.splitlines(True), keep["locator"], keep["locator"]))
        report = run_gates(service, snap, [FRONT.sub("", t, count=1) for t in texts], FRONT.sub("", content, count=1), [r["id"] for r in members])
        ops.append({"gates": report,"op": "CONSOLIDATE_SKILLS", "members": [r["id"] for r in members], "keys": [r["canonical_key"] for r in members],
                    "base": {r["id"]: [r["current_rev"], r["state"]] for r in members}, "project": keep["project_id"], "locator": keep["locator"],
                    "archive": [r["locator"] for r in members[1:]], "content": content, "sources": texts,
                    "diff": diff + "".join(f"archived: {r['locator']}\n" for r in members[1:]), "auto": False})
    return ops


def shingles(text: str) -> set[tuple[str, ...]]:
    words = text.lower().split()
    return {tuple(words[i : i + 3]) for i in range(max(1, len(words) - 2))}


def jaccard(first: str, second: str) -> float:
    a, b = shingles(first), shingles(second)
    return len(a & b) / len(a | b) if a | b else 0.0


def equivalence(service: Service, statements: list[str]) -> np.ndarray[Any, Any]:
    vectors = service.embedder.embed(statements)
    sims = vectors @ vectors.T
    pairs = sorted({(min(i, j), max(i, j)) for i in range(len(statements)) for j in np.argsort(-sims[i])[1 : NEIGHBOURS + 1]
                    if sims[i, j] >= NEAR and compatible(statements[i], statements[j])})
    matrix = np.eye(len(statements))
    if pairs:
        forward = entailment(service, [(statements[i], statements[j]) for i, j in pairs])
        backward = entailment(service, [(statements[j], statements[i]) for i, j in pairs])
        cut = thresholds(service)["entail"]
        for (i, j), f, b in zip(pairs, forward, backward, strict=True):
            matrix[i, j] = matrix[j, i] = 1.0 if min(f[0], b[0]) >= cut else 0.0
    return matrix


def claim_ops(service: Service, snap: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = snap.execute("SELECT n.id, n.current_rev, n.state, n.trust_a, n.trust_b, n.created_at, r.fields FROM nodes n JOIN node_revisions r"
                        " ON r.id = n.current_rev WHERE n.kind = 'claim' AND n.subtype != 'rule' AND n.state IN ('proposed', 'active')"
                        " ORDER BY n.created_at, n.id").fetchall()
    statements = [str(json.loads(r["fields"]).get("slots", {}).get("statement", "")) for r in rows]
    anchors = {r["id"]: sorted(a[0] for a in snap.execute("SELECT dst FROM edges WHERE src = ? AND predicate = 'about' AND state = 'active'", (r["id"],)))
               for r in rows}
    ops = []
    for group in complete_link(equivalence(service, statements), 1.0) if len(rows) > 1 else []:
        keep = max(group, key=lambda i: (rows[i]["trust_a"] / (rows[i]["trust_a"] + rows[i]["trust_b"]), -rows[i]["created_at"]))
        members = [keep] + [i for i in group if i != keep]
        auto = (all(rows[i]["state"] == "proposed" for i in group) and len({tuple(anchors[rows[i]["id"]]) for i in group}) == 1
                and all(jaccard(statements[keep], statements[i]) >= NEAR_EXACT for i in group))
        found = conflicts(service, snap, statements[keep], [rows[i]["id"] for i in group], service.clock.now()) if auto else []
        auto = auto and not found
        ops.append({"gates": {"G3_conflicts": found, "priority": "high" if found else "normal"},
                    "op": "MERGE_CLAIMS", "members": [rows[i]["id"] for i in members], "statements": [statements[i] for i in members],
                    "base": {rows[i]["id"]: [rows[i]["current_rev"], rows[i]["state"]] for i in members}, "auto": auto})
    return ops


def prepare(service: Service, env: str) -> dict[str, Any]:
    folder = service.db_path(env).parent / "snapshots"
    folder.mkdir(parents=True, exist_ok=True)
    now = service.clock.now()
    run = ulid(now)
    path = folder / f"{run}.db"
    snap = sqlite3.connect(path)
    try:
        service.db(env).backup(snap)
        snap.row_factory = sqlite3.Row
        ops = skill_ops(service, env, snap) + claim_ops(service, snap)
    finally:
        snap.close()
        path.unlink(missing_ok=True)
    service.writer.call(env, lambda db: db.execute("INSERT INTO jobs (id, kind, payload, state, created_at) VALUES (?, 'sleep_run', ?, 'prepared', ?)",
                                                   (run, json.dumps({"ops": ops}), now)))
    return {"run_id": run, "operations": [{"op": o["op"], "members": o["members"], "auto": o["auto"]} for o in ops]}


def unchanged(db: sqlite3.Connection, base: dict[str, list[str]]) -> bool:
    for node_id, (revision, state) in base.items():
        row = db.execute("SELECT current_rev, state FROM nodes WHERE id = ?", (node_id,)).fetchone()
        if row is None or (row[0], row[1]) != (revision, state):
            return False
    return True


def enqueue(db: sqlite3.Connection, op: dict[str, Any], reason: str, now: int) -> str:
    job = ulid(now)
    db.execute("INSERT INTO jobs (id, kind, payload, state, created_at) VALUES (?, 'merge_proposal', ?, 'open', ?)",
               (job, json.dumps(op | {"reason": reason}), now))
    return job


def open_batch(db: sqlite3.Connection, batch: str, kind: str, now: int) -> None:
    db.execute("INSERT INTO batches (id, kind, state, created_at, applied_at) VALUES (?, ?, 'applied', ?, ?)", (batch, kind, now, now))


def close_batch(db: sqlite3.Connection, batch: str, ops: dict[str, Any]) -> None:
    db.execute("UPDATE batches SET ops = ?, gate_report = ? WHERE id = ?", (json.dumps(ops), json.dumps(ops.get("gates", {})), batch))


def apply_run(service: Service, env: str, run: str) -> dict[str, Any]:
    def work(db: sqlite3.Connection) -> dict[str, Any]:
        row = db.execute("SELECT payload FROM jobs WHERE id = ? AND kind = 'sleep_run' AND state = 'prepared'", (run,)).fetchone()
        if row is None:
            raise ToolError("not_found", f"no prepared sleep run {run}")
        now = service.clock.now()
        ops = json.loads(row[0])["ops"]
        batch = ulid(now) if any(op["auto"] for op in ops) else None
        if batch:
            backup(service, env, batch)
            open_batch(db, batch, "sleep_diff", now)
        report: dict[str, list[Any]] = {"applied": [], "queued": [], "requeued": []}
        moved: list[list[str]] = []
        for op in ops:
            if not unchanged(db, op["base"]):
                report["requeued"].append(enqueue(db, op, "base_changed", now))
            elif op["auto"] and batch:
                moved += merge_into(db, op["members"][0], op["members"][1:], batch, now)
                report["applied"].append(op["members"])
            else:
                report["queued"].append(enqueue(db, op, "needs_approval", now))
        if batch and report["applied"]:
            close_batch(db, batch, {"ops": [o for o in ops if o["members"] in report["applied"]], "feedback": moved})
        elif batch:
            db.execute("DELETE FROM batches WHERE id = ?", (batch,))
        db.execute("UPDATE jobs SET state = 'applied' WHERE id = ?", (run,))
        return report | {"batch_id": batch, "kept": bool(report["applied"])}

    result: dict[str, Any] = service.writer.call(env, work)
    kept = result.pop("kept")
    if result["batch_id"] and not kept:
        backup_path(service, env, result["batch_id"]).unlink(missing_ok=True)
        result["batch_id"] = None
    return result


def omni_sleep(service: Service, env: str) -> dict[str, Any]:
    prepared = prepare(service, env)
    return prepared | apply_run(service, env, prepared["run_id"])


def write_skill(service: Service, env: str, op: dict[str, Any], content: str) -> list[dict[str, Any]]:
    target = file_of(service, env, op["project"], op["locator"])
    moves = [(file_of(service, env, op["project"], loc), archive_of(service, env, op["project"], loc)) for loc in op["archive"]]
    records = [file_record(target)] + [r for old, new in moves for r in (file_record(new), file_record(old))]
    target.write_text(content, encoding="utf-8", newline="\n")
    for old, new in moves:
        new.parent.mkdir(parents=True, exist_ok=True)
        new.write_bytes(old.read_bytes())
        old.unlink()
    return records


def approve(service: Service, env: str, job: str, content: str | None, override: bool = False) -> dict[str, Any]:
    row = service.db(env).execute("SELECT payload FROM jobs WHERE id = ? AND kind = 'merge_proposal' AND state = 'open'", (job,)).fetchone()
    if row is None:
        raise ToolError("not_found", f"no open review item {job}")
    op = json.loads(row[0])
    skills = op["op"] == "CONSOLIDATE_SKILLS"
    text = content or (op.get("content", "") if skills else op["statements"][0])
    sources = [FRONT.sub("", t, count=1) for t in op["sources"]] if skills else op["statements"]
    gates = run_gates(service, service.db(env), sources, FRONT.sub("", text, count=1), op["members"])
    if gates["rejected"]:
        raise ToolError("gate_rejected", f"invented references: {', '.join(gates['G4_invented'])}")
    if gates["G3_conflicts"] and not override:
        raise ToolError("conflict_flagged", "contradicts verified knowledge; approve again with override after review: "
                        + "; ".join(f"{c['clause']} <> {c['conflicts_with']} ({c['id']})" for c in gates["G3_conflicts"]))
    gates["override"] = bool(gates["G3_conflicts"])

    def work(db: sqlite3.Connection) -> str:
        if not unchanged(db, op["base"]):
            raise ToolError("stale_proposal", "a member changed since the proposal was prepared")
        now = service.clock.now()
        batch = ulid(now)
        backup(service, env, batch)
        open_batch(db, batch, "consolidation" if skills else "merge", now)
        records = write_skill(service, env, op, text) if skills else []
        moved = [] if skills else merge_into(db, op["members"][0], op["members"][1:], batch, now)
        close_batch(db, batch, {"job": job, "files": records, "feedback": moved, "gates": gates})
        db.execute("UPDATE jobs SET state = 'done' WHERE id = ?", (job,))
        return batch

    batch = str(service.writer.call(env, work))
    if skills:
        service.sync(env)
        service.writer.call(env, lambda db: db.execute("UPDATE batches SET ops = json_set(ops, '$.through', (SELECT MAX(id) FROM batches))"
                                                       " WHERE id = ?", (batch,)))
    return {"batch_id": batch, "gates": gates}
