import json
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np

from omni.bench.calibrate import fit_logistic
from omni.envs import Service
from omni.link.contracts import PARAMS_FILE as FS_FILE
from omni.link.contracts import PRIOR_STRENGTH, PRIORS, contract_key, score
from omni.link.contracts import collect as collect_mentions
from omni.link.docs import PARAMS_FILE as DOC_FILE
from omni.link.docs import calibrated, link_params, node_vector
from omni.tools import dispatch

TARGET_PRECISION, FLOOR_PRECISION = 0.90, 0.30


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def has_edge(db: sqlite3.Connection, src: str, dst: str, predicates: tuple[str, ...]) -> bool:
    marks = ",".join("?" * len(predicates))
    return db.execute(f"SELECT 1 FROM edges e JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst WHERE s.canonical_key = ?"
                      f" AND d.canonical_key = ? AND e.state = 'active' AND e.predicate IN ({marks})", (src, dst, *predicates)).fetchone() is not None


def fit_fs(db: sqlite3.Connection, labels: list[dict[str, Any]]) -> dict[str, dict[str, list[float]]]:
    scored = {(p["consumer"].symbol, contract_key(p["provider"])): p["features"] for p in score(db, *collect_mentions(db)[:2])}
    train = [(scored[(r["consumer"], r["contract"])], r["match"]) for r in labels if r["split"] == "train" and (r["consumer"], r["contract"]) in scored]
    tables: dict[str, dict[str, list[float]]] = {}
    for feature, levels in PRIORS.items():
        rows = [(f[feature], match) for f, match in train if feature in f]
        matched, unmatched = sum(1 for _, m in rows if m), sum(1 for _, m in rows if not m)
        tables[feature] = {}
        for level, (m_prior, u_prior) in levels.items():
            m = (sum(1 for lv, mt in rows if lv == level and mt) + PRIOR_STRENGTH * m_prior) / (matched + PRIOR_STRENGTH)
            u = (sum(1 for lv, mt in rows if lv == level and not mt) + PRIOR_STRENGTH * u_prior) / (unmatched + PRIOR_STRENGTH)
            tables[feature][level] = [m, u]
    FS_FILE.write_text(json.dumps(tables, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return tables


def contracts_suite(db: sqlite3.Connection, labels: list[dict[str, Any]]) -> dict[str, Any]:
    predicted = {r["id"]: has_edge(db, r["consumer"], r["contract"], ("consumes",)) for r in labels}
    test = [r for r in labels if r["split"] == "test"]
    true_positive = sum(1 for r in test if r["match"] and predicted[r["id"]])
    claimed = sum(1 for r in test if predicted[r["id"]])
    positives = sum(1 for r in test if r["match"])
    return {"metrics": {"precision": true_positive / claimed if claimed else 1.0, "recall": true_positive / positives if positives else 1.0,
                        "decoys_linked": sum(1 for r in labels if r["decoy"] and predicted[r["id"]])}}


def section_key(db: sqlite3.Connection, short: str) -> str | None:
    path, heading = short.removeprefix("doc:").split("#", 1)
    row = db.execute("SELECT canonical_key FROM nodes WHERE kind = 'section' AND state = 'active' AND canonical_key LIKE ? AND title = ?",
                     (f"doc:{path}#%", heading)).fetchone()
    return str(row[0]) if row else None


def card(db: sqlite3.Connection, key: str) -> str:
    row = db.execute("SELECT r.body FROM nodes n JOIN node_revisions r ON r.id = n.current_rev WHERE n.canonical_key = ?", (key,)).fetchone()
    return str(row[0]) if row else ""


def pair_scores(service: Service, db: sqlite3.Connection, labels: list[dict[str, Any]]) -> list[dict[str, Any]]:
    scored = []
    index = service.vector_index("acme")
    index.refresh()
    for row in labels:
        section = section_key(db, row["section"])
        if section is None:
            continue
        logit = float(service.reranker.score(card(db, section)[:1500], [card(db, row["candidate"])])[0])
        cosine = float(node_vector(db, index, section) @ node_vector(db, index, row["candidate"]))
        deterministic = has_edge(db, section, row["candidate"], ("mentions", "documents")) and not has_crossenc(db, section, row["candidate"])
        scored.append(row | {"full": section, "logit": logit, "cosine": cosine, "deterministic": deterministic})
    return scored


def has_crossenc(db: sqlite3.Connection, src: str, dst: str) -> bool:
    return db.execute("SELECT 1 FROM edge_evidence v JOIN edges e ON e.id = v.edge_id JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst"
                      " WHERE s.canonical_key = ? AND d.canonical_key = ? AND v.method = 'crossenc'", (src, dst)).fetchone() is not None


def threshold(values: list[tuple[float, int]], target: float) -> float:
    for cut in sorted({v for v, _ in values}):
        chosen = [label for v, label in values if v >= cut]
        if chosen and sum(chosen) / len(chosen) >= target:
            return cut
    return 1.0


def fit_doclinks(service: Service, db: sqlite3.Connection, labels: list[dict[str, Any]]) -> dict[str, float]:
    train = [r for r in pair_scores(service, db, labels) if r["split"] == "train" and not r["deterministic"]]
    a, c, b = fit_logistic([[r["logit"], r["cosine"]] for r in train], [int(r["label"] == "documents") for r in train])
    params = {"a": a, "b": b, "c": c}
    probabilities = [(calibrated(r["logit"], r["cosine"], params), int(r["label"] == "documents")) for r in train]
    params["tau_hi"] = threshold(probabilities, TARGET_PRECISION)
    params["tau_lo"] = band_floor(probabilities, params["tau_hi"])
    DOC_FILE.write_text(json.dumps(params, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return params


def band_floor(values: list[tuple[float, int]], high: float) -> float:
    floor = high
    for cut in sorted((v for v, _ in values if v < high), reverse=True):
        band = [label for v, label in values if cut <= v < high]
        if sum(band) / len(band) >= FLOOR_PRECISION:
            floor = cut
    return floor


def ece(probabilities: list[tuple[float, int]], bins: int = 10) -> float:
    total = 0.0
    for index in range(bins):
        members = [(p, y) for p, y in probabilities if index / bins <= p < (index + 1) / bins or (index == bins - 1 and p == 1.0)]
        if members:
            total += len(members) / len(probabilities) * abs(np.mean([y for _, y in members]) - np.mean([p for p, _ in members]))
    return float(total)


def linking_suite(service: Service, db: sqlite3.Connection, labels: list[dict[str, Any]]) -> dict[str, Any]:
    params = link_params()
    test = [r for r in pair_scores(service, db, labels) if r["split"] == "test"]
    predicted = [(r, has_edge(db, r["full"], r["candidate"], ("documents", "mentions"))) for r in test]
    true_positive = sum(1 for r, hit in predicted if hit and r["label"] == "documents")
    claimed = sum(1 for _, hit in predicted if hit)
    positives = sum(1 for r, _ in predicted if r["label"] == "documents")
    probabilities = [(0.95 if r["deterministic"] else calibrated(r["logit"], r["cosine"], params), int(r["label"] == "documents")) for r in test]
    return {"metrics": {"precision": true_positive / claimed if claimed else 1.0, "recall": true_positive / positives if positives else 1.0,
                        "ece": ece(probabilities), "pairs": len(test)}}


def impact_suite(service: Service, workspace: str, keys: dict[str, Any]) -> dict[str, Any]:
    hits = required = correct = listed = dynamic_found = dynamic_total = verdicts = 0
    for target in keys["targets"]:
        report = dispatch(service, "omni_impact", {"target": target["target"], "workspace_path": workspace, "depth": keys["depth"]})
        known = {d["key"] for group in report["known"].values() for d in group}
        allowed = set(target["required"]) | set(target["allowed"])
        hits += len(known & set(target["required"]))
        required += len(target["required"])
        correct += sum(1 for k in known if k in allowed and k.split(":")[0] not in target["forbidden_projects"])
        listed += len(known)
        sites = {u.get("site") for u in report["unknown_coverage"]}
        dynamic_found += len(set(target["dynamic_sites"]) & sites)
        dynamic_total += len(target["dynamic_sites"])
        verdicts += int(report["verdict"] == target["verdict"] if "verdict" in target else report["verdict"] != target.get("verdict_not", ""))
    return {"metrics": {"recall": hits / required if required else 1.0, "precision": correct / listed if listed else 1.0,
                        "dynamic_unknown": dynamic_found / dynamic_total if dynamic_total else 1.0, "verdicts": verdicts / len(keys["targets"])}}
