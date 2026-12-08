import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
import psutil

from omni.bench.system import repos
from omni.models import PROFILES

CHANGED_FILES = 10
WARMUP, BRIEFS = 50, 1000
INDEXING_MODULES = ["schema.sql", "store.py", "reconcile.py", "resolve.py", "scan.py", "ontology.py", "records.py"]


def cli(home: Path, *args: str) -> float:
    started = time.perf_counter()
    environment = dict(os.environ, OMNI_HOME=str(home))
    subprocess.run([sys.executable, "-m", "omni.cli", *args], env=environment, check=True, capture_output=True)
    return time.perf_counter() - started


def tree_rss(process: psutil.Process) -> int:
    total = 0
    for member in [process, *process.children(recursive=True)]:
        try:
            total += member.memory_info().rss
        except psutil.Error:
            continue
    return total


def phase_peaks(samples: list[tuple[float, int]], log: Path) -> dict[str, float]:
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    marks = sorted((float(at), name) for at, name, *_ in (line.split(" ") for line in lines))
    peaks: dict[str, float] = {}
    for at, rss in samples:
        phase = next((name for when, name in reversed(marks) if when <= at), "startup")
        peaks[phase] = max(peaks.get(phase, 0.0), round(rss / 2**20, 1))
    return peaks


def sampled(home: Path, *args: str) -> tuple[float, dict[str, float]]:
    log = home / "phases.log"
    log.unlink(missing_ok=True)
    environment = dict(os.environ, OMNI_HOME=str(home), OMNI_PHASE_LOG=str(log))
    started = time.perf_counter()
    errors = (home / "index.err").open("wb")
    process = subprocess.Popen([sys.executable, "-m", "omni.cli", *args], env=environment, stdout=subprocess.DEVNULL, stderr=errors)
    watched, samples = psutil.Process(process.pid), []
    while process.poll() is None:
        samples.append((time.time(), tree_rss(watched)))
        time.sleep(0.5)
    errors.close()
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, args, stderr=(home / "index.err").read_bytes()[-4000:])
    return time.perf_counter() - started, phase_peaks(samples, log)


def write_config(home: Path, profile: str, models: Path) -> None:
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.toml").write_text(f'profile = "{profile}"\nmodels_dir = "{models.as_posix()}"\n', encoding="utf-8")


def acme_first_index(root: Path, profile: str, models: Path) -> float:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        base = Path(temp)
        for name in repos(root):
            shutil.copytree(root / "fixtures" / "acme" / name, base / "repos" / name)
        shutil.copytree(root / "fixtures" / "acme" / "global", base / "home" / "global" / "sources")
        write_config(base / "home", profile, models)
        return cli(base / "home", "add", *[str(base / "repos" / n) for n in repos(root)], "--env", "acme")


def source_digest(root: Path, profile: str) -> str:
    digest = hashlib.sha256()
    package = root / "src" / "omni"
    indexing = [*sorted((package / "extract").glob("*.py")), *sorted((package / "link").glob("*.py")),
                *(package / n for n in INDEXING_MODULES), root / "fixtures" / "scale" / "generate.py"]
    for path in indexing:
        digest.update(path.read_bytes())
    for spec in (PROFILES[profile].embedder, PROFILES[profile].reranker):
        digest.update(f"{spec.name}:{spec.revision}:{spec.onnx_sha256}".encode())
    return digest.hexdigest()[:16]


def scale_home(root: Path, profile: str, models: Path) -> tuple[Path, Path, float | None]:
    cache = models.parent / "bench" / f"scale-{profile}-{source_digest(root, profile)}"
    fixture, home = cache / "fixture", cache / "home"
    if (cache / "complete").exists():
        return home, fixture, None
    if not (fixture / "svc-00").exists():
        subprocess.run([sys.executable, str(root / "fixtures" / "scale" / "generate.py"), str(fixture)], check=True, capture_output=True)
    write_config(home, profile, models)
    seconds, memory = sampled(home, "add", *[str(p) for p in sorted(fixture.iterdir()) if p.is_dir()], "--env", "scale")
    (cache / "memory.json").write_text(json.dumps(memory, indent=1), encoding="utf-8")
    (cache / "complete").write_text(f"{seconds:.1f}", encoding="utf-8")
    return home, fixture, seconds


def sync_timings(home: Path, fixture: Path) -> dict[str, float]:
    targets = [repo / "app" / "module_000.py" for repo in sorted(p for p in fixture.iterdir() if p.is_dir())][:CHANGED_FILES]
    originals = {path: path.read_text(encoding="utf-8") for path in targets}
    no_change = cli(home, "sync", "--env", "scale")
    try:
        for path, text in originals.items():
            path.write_text(text.replace("    result = value\n", "    result = value + 1\n", 1), encoding="utf-8")
        changed = cli(home, "sync", "--env", "scale")
    finally:
        for path, text in originals.items():
            path.write_text(text, encoding="utf-8")
        cli(home, "sync", "--env", "scale")
    return {"sync_no_change_s": no_change, "sync_10_files_s": changed}


def brief_latency(home: Path, fixture: Path, queries: list[str]) -> dict[str, float]:
    from omni.client import call_daemon

    environment = dict(os.environ, OMNI_HOME=str(home))
    daemon = subprocess.Popen([sys.executable, "-m", "omni.cli", "daemon"], env=environment)
    try:
        deadline = time.time() + 120
        while not (home / "daemon.json").exists() and time.time() < deadline:
            time.sleep(0.1)
        workspace = str(sorted(p for p in fixture.iterdir() if p.is_dir())[0])
        rng = random.Random(20261130)
        order = [rng.choice(queries) for _ in range(WARMUP + BRIEFS)]
        timings = []
        for index, query in enumerate(order):
            started = time.perf_counter()
            call_daemon(home, "/call", {"tool": "omni_brief", "arguments": {"query": query, "workspace_path": workspace}})
            if index >= WARMUP:
                timings.append((time.perf_counter() - started) * 1000)
        state = json.loads((home / "daemon.json").read_text(encoding="utf-8"))
        rss = psutil.Process(int(state["pid"])).memory_info().rss / 2**20
        call_daemon(home, "/shutdown", {})
    finally:
        daemon.wait(timeout=60)
    return {"brief_p50_ms": float(np.percentile(timings, 50)), "brief_p95_ms": float(np.percentile(timings, 95)),
            "brief_p99_ms": float(np.percentile(timings, 99)), "daemon_rss_mb": rss}


def perf_suite(root: Path, profile: str, models: Path) -> dict[str, Any]:
    metrics: dict[str, Any] = {"acme_first_index_s": acme_first_index(root, profile, models)}
    home, fixture, built = scale_home(root, profile, models)
    if built is not None:
        metrics["scale_index_s"] = built
    metrics |= sync_timings(home, fixture)
    keys = root / "bench" / "keys" / "retrieval.jsonl"
    queries = [json.loads(line)["query"] for line in keys.read_text(encoding="utf-8").splitlines() if line.strip()]
    metrics |= brief_latency(home, fixture, queries)
    memory_file = home.parent / "memory.json"
    memory = json.loads(memory_file.read_text(encoding="utf-8")) if memory_file.exists() else {}
    if memory:
        metrics["index_peak_mb"] = max(memory.values())
    return {"metrics": metrics, "index_memory_mb": memory, "setup_seconds": built or 0.0}
