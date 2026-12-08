import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from omni.bench.metrics import Item, matches
from omni.envs import Service
from omni.retrieve import CALIBRATION, RERANK_LIMIT, describe, recall, sigmoid

OOD_FALSE_POSITIVE_MAX = 0.05
TAU_FLOOR = 0.05

BETA = 2.0


def candidate_logits(service: Service, env: str, query: dict[str, Any]) -> list[tuple[float, int]]:
    db = service.db(env)
    candidates = recall(db, service.vector_index(env), service.embedder, query["query"], service.options)[:RERANK_LIMIT]
    describe(db, candidates)
    if not candidates:
        return []
    logits = service.reranker.score(query["query"], [c.row["text"] for c in candidates])
    pairs = []
    for candidate, logit in zip(candidates, logits, strict=True):
        lines = candidate.row.get("lines")
        item = Item(id=candidate.row.get("canonical_key"), path=candidate.row.get("path"), lines=tuple(lines) if lines else None)
        relevant = any(matches(item, entry) for entry in query["relevant"] if entry["grade"] >= 1)
        pairs.append((float(logit), int(relevant)))
    return pairs


def fit_logistic(features: list[list[float]], labels: list[int]) -> list[float]:
    x = np.hstack([np.asarray(features, dtype=np.float64), np.ones((len(features), 1))])
    y = np.asarray(labels, dtype=np.float64)
    positives = y.sum()
    targets = np.where(y > 0, (positives + 1) / (positives + 2), 1 / (len(y) - positives + 2))

    def loss(params: np.ndarray[Any, np.dtype[np.float64]]) -> float:
        value = np.clip(x @ params, -60, 60)
        return float(np.sum(np.logaddexp(0, value) - targets * value) + 1e-3 * params @ params)

    params = np.zeros(x.shape[1])
    params[0] = 1.0
    for _ in range(200):
        p = 1 / (1 + np.exp(-np.clip(x @ params, -60, 60)))
        gradient = x.T @ (p - targets) + 2e-3 * params
        hessian = (x * (p * (1 - p) + 1e-9)[:, None]).T @ x + 2e-3 * np.eye(x.shape[1])
        step = np.linalg.solve(hessian, gradient)
        scale = 1.0
        while scale > 1e-6 and loss(params - scale * step) > loss(params):
            scale /= 2
        params = params - scale * step
        if np.abs(scale * step).max() < 1e-9:
            break
    return [float(v) for v in params]


def fit_platt(pairs: list[tuple[float, int]]) -> tuple[float, float]:
    a, b = fit_logistic([[p[0]] for p in pairs], [p[1] for p in pairs])
    return a, b


def choose_tau(ood: list[list[tuple[float, int]]], a: float, b: float) -> float:
    maxima = sorted(max((sigmoid(a * z + b) for z, _ in pairs), default=0.0) for pairs in ood)
    allowed = math.floor(OOD_FALSE_POSITIVE_MAX * len(maxima))
    boundary = maxima[len(maxima) - allowed - 1] if maxima else 0.0
    return max(TAU_FLOOR, boundary + 1e-4)


def calibrate(service: Service, env: str, queries: list[dict[str, Any]]) -> dict[str, float]:
    train = [q for q in queries if q["split"] == "train"]
    pairs = [p for q in train if q["relevant"] for p in candidate_logits(service, env, q)]
    a, b = fit_platt(pairs)
    tau = choose_tau([candidate_logits(service, env, q) for q in train if not q["relevant"]], a, b)
    return {"a": a, "b": b, "tau_rel": tau, "pairs": float(len(pairs))}


def f_beta(coverage: float, precision: float) -> float:
    return (1 + BETA**2) * precision * coverage / (BETA**2 * precision + coverage) if precision + coverage else 0.0


def brief_curve(service: Service, base: Path, queries: list[dict[str, Any]]) -> dict[float, tuple[float, float]]:
    from omni.bench.metrics import brief_metrics
    from omni.bench.system import to_item
    from omni.tools import dispatch

    curve = {}
    for ratio in (round(float(r), 2) for r in np.arange(0.0, 0.95, 0.05)):
        service.brief_ratio = ratio
        coverage, precision = [], []
        for query in queries:
            found = dispatch(service, "omni_brief", {"query": query["query"], "intent": query["intent"],
                                                     "workspace_path": str(base / "repos" / query["workspace"])})["items"]
            metrics = brief_metrics([to_item(i) for i in found], query["relevant"])
            if metrics.get("coverage") is not None:
                coverage.append(float(metrics["coverage"] or 0.0))
            precision.append(metrics.get("precision") or 0.0)
        curve[ratio] = (float(np.mean(coverage)), float(np.mean(precision)))
    service.brief_ratio = None
    return curve


def fit_brief_ratio(service: Service, base: Path, queries: list[dict[str, Any]], current: float | None = None) -> float:
    train = [q for q in queries if q["split"] == "train" and q["relevant"]]
    curve = brief_curve(service, base, train)
    best = max(curve, key=lambda ratio: (f_beta(*curve[ratio]), -ratio))
    keep = current in curve and f_beta(*curve[best]) - f_beta(*curve[current]) <= 1 / len(train)
    return current if keep and current is not None else best


def write_calibration(name: str, params: dict[str, float], path: Path = CALIBRATION) -> None:
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data[name] = params
    path.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
