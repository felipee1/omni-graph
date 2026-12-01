import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from omni.bench.metrics import Item

KINDS = {".md": "markdown", ".json": "openapi"}


def v08_paths(root: Path) -> tuple[Path, Path, Path]:
    scripts = "Scripts" if sys.platform == "win32" else "bin"
    suffix = ".exe" if sys.platform == "win32" else ""
    base = root / ".baselines"
    return base / "v08" / scripts / f"omni{suffix}", base / "v08-home", base / "v08-results.json"


def unavailable_reason(root: Path) -> str | None:
    executable, _, _ = v08_paths(root)
    if not executable.exists():
        return "v0.8 is not installed in .baselines/v08"
    if sys.platform == "win32":
        return "v0.8 imports fcntl and does not run on Windows"
    return None


def call(root: Path, *args: str) -> str:
    executable, home, _ = v08_paths(root)
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), PYTHONIOENCODING="utf-8")
    done = subprocess.run([str(executable), *args], capture_output=True, text=True, encoding="utf-8", env=env)
    return done.stdout


def ingest(root: Path, files: dict[str, str]) -> str:
    fixture = root / "fixtures" / "acme"
    digest = hashlib.sha256("".join(sorted(files)).encode()).hexdigest()[:16]
    marker = v08_paths(root)[1] / f"ingested-{digest}"
    if not marker.exists():
        for rel in files:
            kind = KINDS.get(Path(rel).suffix, "text")
            call(root, "ingest-external", rel, str(fixture / rel), "--kind", kind, "--no-link")
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("ok", encoding="utf-8")
    return digest


def parse(output: str, files: dict[str, str]) -> list[Item]:
    found: list[Item] = []
    for line in output.splitlines():
        for rel in files:
            if rel in line and all(i.path != rel for i in found):
                found.append(Item(path=rel))
    return found


def v08_system(root: Path, files: dict[str, str]) -> Callable[[dict[str, Any]], list[Item]] | None:
    if unavailable_reason(root) is not None:
        return None
    digest = ingest(root, files)
    cache_path = v08_paths(root)[2]
    cache: dict[str, str] = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    def search(query: dict[str, Any]) -> list[Item]:
        key = f"{digest}:{query['query']}"
        if key not in cache:
            cache[key] = call(root, "search-knowledge", query["query"], "--limit", "10")
            cache_path.write_text(json.dumps(cache), encoding="utf-8")
        return parse(cache[key], files)

    return search
