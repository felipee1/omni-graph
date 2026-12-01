import json
from pathlib import Path
from typing import Any

from omni.batches import GRAPH, rollback
from omni.envs import Service
from omni.gates import run_gates
from omni.sleep import approve, omni_sleep


def compaction_suite(service: Service, rows: list[dict[str, Any]]) -> dict[str, Any]:
    db = service.db("acme")
    outcomes: dict[str, list[bool]] = {"invented": [], "dropped": [], "reference": []}
    for row in rows:
        clean = run_gates(service, db, row["sources"], row["reference"], [])
        outcomes["reference"].append(not clean["rejected"] and not clean["G1_uncovered"])
        for bad in row["bad"]:
            report = run_gates(service, db, row["sources"], bad["text"], [])
            if bad["kind"] == "invented":
                outcomes["invented"].append(report["rejected"] and any(bad["invented"] in name for name in report["G4_invented"]))
            else:
                outcomes["dropped"].append(bool(report["G1_uncovered"]))
    share = {k: sum(v) / len(v) if v else 1.0 for k, v in outcomes.items()}
    return {"metrics": {"invented_rejected": share["invented"], "dropped_flagged": share["dropped"], "references_clean": share["reference"],
                        "seeds": len(rows)}}


def state(service: Service, base: Path) -> tuple[dict[str, bytes], dict[str, list[Any]]]:
    root = base / "home" / "global" / "sources"
    files = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*.md")}
    db = service.db("acme")
    rows = {t: sorted(tuple(r) for r in db.execute(f"SELECT * FROM {t}")) for t in GRAPH}
    return files, rows | {"chunks_fts": sorted(tuple(r) for r in db.execute("SELECT rowid, * FROM chunks_fts"))}


def rollback_suite(service: Service, base: Path) -> dict[str, Any]:
    omni_sleep(service, "acme")
    jobs = service.db("acme").execute("SELECT id, payload FROM jobs WHERE kind = 'merge_proposal' AND state = 'open'").fetchall()
    chosen = [job for job, payload in jobs if json.loads(payload)["op"] == "CONSOLIDATE_SKILLS"]
    if not chosen:
        return {"metrics": {"identical": 0.0, "batches": 0}}
    before = state(service, base)
    batch = approve(service, "acme", chosen[0], None)["batch_id"]
    changed = state(service, base) != before
    rollback(service, "acme", batch)
    after = state(service, base)
    return {"metrics": {"identical": 1.0 if changed and after == before else 0.0, "files_identical": float(after[0] == before[0]),
                        "rows_identical": float(after[1] == before[1]), "batches": 1}}
