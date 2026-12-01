import json
import os
import platform
import subprocess
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from omni.bench.baselines import FileIndex, NaiveRag, corpus, grep
from omni.bench.metrics import Item, query_metrics
from omni.bench.v08 import unavailable_reason, v08_system
from omni.models import embedder

Search = Callable[[dict[str, Any]], list[Item]]
FIXTURE_SKIP = {"team"}


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def models_dir() -> Path:
    return Path(os.environ.get("OMNI_MODELS", Path.home() / ".omni-graph" / "models"))


def baseline_systems(root: Path, profile: str) -> dict[str, Search]:
    files = corpus(root / "fixtures" / "acme", FIXTURE_SKIP)
    index = FileIndex(files)
    rag = NaiveRag(files, embedder(profile, models_dir()))
    systems: dict[str, Search] = {
        "N0": lambda q: grep(files, q["query"]),
        "N1": lambda q: index.search(q["query"]),
        "N2": lambda q: rag.search(q["query"]),
    }
    found = v08_system(root, files)
    if found is not None:
        systems["N3"] = found
    return systems


def retrieval_suite(queries: list[dict[str, Any]], systems: dict[str, Search]) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for name, search in systems.items():
        per_query = {}
        for query in queries:
            per_query[query["id"]] = query_metrics(search(query), query["relevant"])
        results[name] = {"per_query": per_query}
    meta = {q["id"]: {"slices": q["slices"], "split": q["split"]} for q in queries}
    return {"queries": meta, "systems": results}


def commit(root: Path) -> str:
    done = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True, text=True)
    return done.stdout.strip() or "nocommit"


def machine() -> dict[str, Any]:
    return {"platform": platform.platform(), "cpu": platform.processor(), "cores": os.cpu_count()}


def run_bench(root: Path, suites: set[str], profile: str, out: Path | None) -> Path:
    started = time.perf_counter()
    queries = load_jsonl(root / "bench" / "keys" / "retrieval.jsonl")
    results: dict[str, Any] = {"commit": commit(root), "date": datetime.now(UTC).isoformat(), "machine": machine()}
    results["profile"] = profile
    results["components"] = []
    reason = unavailable_reason(root)
    results["unavailable"] = {"N3": reason} if reason else {}
    results["suites"] = {}
    if "retrieval" in suites:
        results["suites"]["retrieval"] = retrieval_suite(queries, baseline_systems(root, profile))
    results["seconds"] = time.perf_counter() - started
    target = out or root / "bench" / "results" / f"{datetime.now(UTC):%Y-%m-%d}-{results['commit']}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(results, indent=1), encoding="utf-8")
    return target
