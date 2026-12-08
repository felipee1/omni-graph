import json
import os
import platform
import subprocess
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from omni.bench.baselines import FileIndex, NaiveRag, corpus, grep
from omni.bench.calibrate import calibrate, fit_brief_ratio, write_calibration
from omni.bench.knowledge_suites import dedup_suite, fit_entailment, staleness_suite
from omni.bench.linking import contracts_suite, fit_doclinks, fit_fs, impact_suite, linking_suite
from omni.bench.metrics import Item, brief_metrics, query_metrics
from omni.bench.sleep_suites import compaction_suite, rollback_suite
from omni.bench.system import briefer, build, components, repos
from omni.bench.system import systems as v2_systems
from omni.bench.v08 import unavailable_reason, v08_system
from omni.models import embedder
from omni.retrieve import CALIBRATION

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


def brief_suite(queries: list[dict[str, Any]], brief: Callable[[dict[str, Any]], tuple[list[Item], int]]) -> dict[str, Any]:
    per_query = {}
    tokens = []
    for query in queries:
        items, used = brief(query)
        per_query[query["id"]] = brief_metrics(items, query["relevant"])
        tokens.append(used)
    meta = {q["id"]: {"slices": q["slices"], "split": q["split"]} for q in queries}
    return {"queries": meta, "systems": {"v2": {"per_query": per_query}}, "metrics": {"tokens_p95": float(np.percentile(tokens, 95))}}


LANGUAGE_PROFILE = {"pt": "multilingual"}


def shipped_ratio(name: str) -> float | None:
    data = json.loads(CALIBRATION.read_text(encoding="utf-8")) if CALIBRATION.exists() else {}
    value = data.get(name, {}).get("brief_ratio")
    return float(value) if value is not None else None


def fit_profile(root: Path, profile: str, queries: list[dict[str, Any]], results: dict[str, Any], links: bool) -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        service = build(root, Path(temp), profile, models_dir())
        try:
            db = service.db("acme")
            if links:
                results.setdefault("fits", {})["entail"] = fit_entailment(service, load_jsonl(root / "bench" / "sets" / "paraphrase.jsonl"))
                results["fits"] |= {"contracts": fit_fs(db, load_jsonl(root / "bench" / "sets" / "contracts.jsonl")),
                                   "doclinks": fit_doclinks(service, db, load_jsonl(root / "bench" / "sets" / "linking.jsonl"))}
            current = shipped_ratio(service.reranker.spec.name)
            params = calibrate(service, "acme", queries)
            write_calibration(service.reranker.spec.name, params)
            params["brief_ratio"] = fit_brief_ratio(service, Path(temp), queries, current)
            write_calibration(service.reranker.spec.name, params)
            results.setdefault("calibration", {})[profile] = params
        finally:
            service.close()


def fit_all(root: Path, profile: str, queries: list[dict[str, Any]], results: dict[str, Any]) -> None:
    fit_profile(root, profile, queries, results, True)
    for language, other in LANGUAGE_PROFILE.items():
        if other != profile:
            fit_profile(root, other, [q for q in queries if language in q["slices"] or not q["relevant"]], results, False)


def routed(main: Callable[[dict[str, Any]], Any], others: dict[str, Callable[[dict[str, Any]], Any]]) -> Callable[[dict[str, Any]], Any]:
    def run(query: dict[str, Any]) -> Any:
        language = next((s for s in query["slices"] if s in others), None)
        return others[language](query) if language else main(query)

    return run

def link_suites(root: Path, service: Any, workspace: str, suites: set[str], results: dict[str, Any]) -> None:
    db = service.db("acme")
    if "linking" in suites:
        results["suites"]["linking"] = linking_suite(service, db, load_jsonl(root / "bench" / "sets" / "linking.jsonl"))
    if "contracts" in suites:
        results["suites"]["contracts"] = contracts_suite(db, load_jsonl(root / "bench" / "sets" / "contracts.jsonl"))
    if "impact" in suites:
        keys = json.loads((root / "bench" / "keys" / "impact.json").read_text(encoding="utf-8"))
        results["suites"]["impact"] = impact_suite(service, workspace, keys)


def knowledge_suites(root: Path, service: Any, base: Path, suites: set[str], results: dict[str, Any]) -> None:
    if "dedup" in suites:
        results["suites"]["dedup"] = dedup_suite(service, load_jsonl(root / "bench" / "sets" / "paraphrase.jsonl"))
    if "staleness" in suites:
        rows = load_jsonl(root / "bench" / "sets" / "staleness.jsonl")
        results["suites"]["staleness"] = staleness_suite(service, base, rows, str(base / "repos" / repos(root)[0]))
    if "compaction" in suites:
        results["suites"]["compaction"] = compaction_suite(service, load_jsonl(root / "bench" / "sets" / "compaction.jsonl"))
    if "rollback" in suites:
        results["suites"]["rollback"] = rollback_suite(service, base)


def v2_suites(root: Path, suites: set[str], profile: str, fit: bool, queries: list[dict[str, Any]], results: dict[str, Any]) -> None:
    if fit:
        fit_all(root, profile, queries, results)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as other:
        service = build(root, Path(temp), profile, models_dir())
        languages = {lang: build(root, Path(other), name, models_dir()) for lang, name in LANGUAGE_PROFILE.items() if name != profile}
        try:
            results["components"] = components(service)
            results["language_profiles"] = {lang: LANGUAGE_PROFILE[lang] for lang in languages}
            if "retrieval" in suites:
                extra = {lang: v2_systems(s, Path(other)) for lang, s in languages.items()}
                mine = v2_systems(service, Path(temp))
                systems = baseline_systems(root, profile) | {n: routed(f, {lang: extra[lang][n] for lang in extra}) for n, f in mine.items()}
                results["suites"]["retrieval"] = retrieval_suite(queries, systems)
            if "brief" in suites:
                brief = routed(briefer(service, Path(temp)), {lang: briefer(s, Path(other)) for lang, s in languages.items()})
                results["suites"]["brief"] = brief_suite(queries, brief)
            link_suites(root, service, str(Path(temp) / "repos" / repos(root)[0]), suites, results)
            knowledge_suites(root, service, Path(temp), suites, results)
            if "doctor" in suites:
                from omni.doctor import run_doctor

                findings = run_doctor(service, "acme")
                results["suites"]["doctor"] = {"metrics": {"findings": len(findings)}, "findings": findings[:50]}
        finally:
            service.close()
            for other_service in languages.values():
                other_service.close()

def run_bench(root: Path, suites: set[str], profile: str, out: Path | None, fit: bool = False, blocked: dict[str, str] | None = None) -> Path:
    started = time.perf_counter()
    queries = load_jsonl(root / "bench" / "keys" / "retrieval.jsonl")
    results: dict[str, Any] = {"commit": commit(root), "date": datetime.now(UTC).isoformat(), "machine": machine()}
    results["profile"] = profile
    results["components"] = []
    reason = unavailable_reason(root)
    results["unavailable"] = {"N3": reason} if reason else {}
    results["suites"] = {}
    results["blocked_suites"] = blocked or {}
    suites = suites - set(results["blocked_suites"])
    if suites & {"retrieval", "brief", "linking", "contracts", "impact", "dedup", "staleness", "compaction", "rollback", "doctor"} or fit:
        v2_suites(root, suites, profile, fit, queries, results)
    setup = 0.0
    if "perf" in results["blocked_suites"]:
        from omni.bench.perf import acme_first_index

        results["suites"]["perf"] = {"metrics": {"acme_first_index_s": acme_first_index(root, profile, models_dir())}}
    if "perf" in suites:
        from omni.bench.perf import perf_suite

        results["suites"]["perf"] = perf_suite(root, profile, models_dir())
        setup = float(results["suites"]["perf"]["setup_seconds"])
    results["seconds"] = time.perf_counter() - started - setup
    target = out or root / "bench" / "results" / f"{datetime.now(UTC):%Y-%m-%d}-{results['commit']}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(results, indent=1), encoding="utf-8")
    return target
