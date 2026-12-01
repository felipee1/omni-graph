import json
from pathlib import Path
from typing import Any

import numpy as np

from omni.envs import Service
from omni.knowledge import compatible, thresholds, write_thresholds
from omni.tools import dispatch

SLOTS = ("statement", "subtype", "when", "do", "avoid", "why")
TARGET_PRECISION = 0.95


def learn(service: Service, workspace: str, draft: dict[str, Any], session: str) -> str:
    proposal = dispatch(service, "omni_propose_knowledge", {"draft": draft, "workspace_path": workspace, "session_id": session})
    conflicts = [c["id"] for c in proposal["candidates"] if c["classification"] == "contradiction"]
    result = dispatch(service, "omni_commit_knowledge", {"proposal_id": proposal["proposal_id"], "workspace_path": workspace, "session_id": session,
                                                          "ops": [{"op": "CREATE", "sources": conflicts}]})
    return str(result["results"][0]["id"])


def learn_seeds(service: Service, workspace: str, path: Path) -> dict[str, str]:
    mapping = {}
    for seed in json.loads(path.read_text(encoding="utf-8")):
        draft = {k: seed[k] for k in SLOTS if k in seed} | {"anchors": seed.get("anchors", [])}
        node = learn(service, workspace, draft, seed["sessions"][0])
        mapping[node] = f"claim:{seed['label']}"
        for verdict in seed.get("feedback", []):
            brief = dispatch(service, "omni_brief", {"query": seed["statement"], "workspace_path": workspace, "session_id": verdict["session"]})
            dispatch(service, "omni_feedback", {"retrieval_id": brief["retrieval_id"], "workspace_path": workspace, "session_id": verdict["session"],
                                                "verdicts": [{"item_id": node, "verdict": verdict["verdict"], "note": verdict.get("note", "")}]})
    return mapping


def pair_scores(service: Service, rows: list[dict[str, Any]]) -> list[tuple[dict[str, Any], float, float]]:
    forward = service.nli.probabilities([(r["a"], r["b"]) for r in rows])
    backward = service.nli.probabilities([(r["b"], r["a"]) for r in rows])
    return [(r, float(min(f[0], b[0])), float(max(f[2], b[2]))) for r, f, b in zip(rows, forward, backward, strict=True)]


def equivalence(scored: list[tuple[dict[str, Any], float, float]], cut: float) -> tuple[float, float]:
    predicted = [(r["label"] == "equivalent") for r, entail, _ in scored if entail >= cut and compatible(r["a"], r["b"])]
    gold = sum(1 for r, _, _ in scored if r["label"] == "equivalent")
    hits = sum(predicted)
    return (hits / len(predicted) if predicted else 1.0), (hits / gold if gold else 1.0)


def fit_entailment(service: Service, rows: list[dict[str, Any]]) -> float:
    scored = pair_scores(service, [r for r in rows if r["split"] == "train"])
    cuts = sorted({round(e, 3) for _, e, _ in scored} | {thresholds(service)["entail"]})
    feasible = [(equivalence(scored, cut)[1], -cut) for cut in cuts if equivalence(scored, cut)[0] >= TARGET_PRECISION]
    chosen = -max(feasible)[1] if feasible else max(cuts)
    write_thresholds(service, {"entail": chosen})
    return chosen


def dedup_suite(service: Service, rows: list[dict[str, Any]]) -> dict[str, Any]:
    scored = pair_scores(service, [r for r in rows if r["split"] == "test"])
    precision, recall = equivalence(scored, thresholds(service)["entail"])
    return {"metrics": {"precision": precision, "recall": recall, "pairs": len(scored)}}


def staleness_suite(service: Service, base: Path, rows: list[dict[str, Any]], workspace: str) -> dict[str, Any]:
    outcomes: dict[str, list[float]] = {"logic": [], "reformat": []}
    for row in rows:
        claim = learn(service, workspace, {"statement": row["claim"], "anchors": [row["anchor"]]}, f"stale-{row['id']}")
        path = base / "repos" / row["path"]
        original = path.read_text(encoding="utf-8")
        path.write_text(original.replace(row["old"], row["new"], 1), encoding="utf-8", newline="\n")
        service.sync("acme")
        state = dispatch(service, "omni_get", {"id": claim, "workspace_path": workspace})["state"]
        outcomes[row["kind"]].append(1.0 if state == "stale" else 0.0)
        path.write_text(original, encoding="utf-8", newline="\n")
        service.sync("acme")
    return {"metrics": {"logic_stale_rate": float(np.mean(outcomes["logic"])), "reformat_stale_rate": float(np.mean(outcomes["reformat"])),
                        "seeds": len(rows)}}
