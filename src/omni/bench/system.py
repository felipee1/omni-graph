import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from omni.bench.metrics import Item
from omni.envs import Service
from omni.retrieve import Options
from omni.tools import dispatch

SHARED = {"global", "team"}
ABLATIONS = {"A1": {"graph": False}, "A2": {"reranker": False}, "A3": {"trust_factor": False}, "A4": {"lexical": False}}


def repos(root: Path) -> list[str]:
    return sorted(p.name for p in (root / "fixtures" / "acme").iterdir() if p.is_dir() and p.name not in SHARED)


def build(root: Path, base: Path, profile: str, models: Path) -> Service:
    for name in repos(root):
        shutil.copytree(root / "fixtures" / "acme" / name, base / "repos" / name)
    shutil.copytree(root / "fixtures" / "acme" / "global", base / "home" / "global" / "sources")
    (base / "home" / "config.toml").write_text(f'profile = "{profile}"\nmodels_dir = "{models.as_posix()}"\n', encoding="utf-8")
    service = Service(base / "home")
    service.add([base / "repos" / name for name in repos(root)], "acme")
    from omni.bench.knowledge_suites import learn_seeds

    LEARNED.update(learn_seeds(service, str(base / "repos" / repos(root)[0]), root / "bench" / "sets" / "learned-acme.json"))
    return service


LEARNED: dict[str, str] = {}


def to_item(found: dict[str, Any]) -> Item:
    lines = found.get("lines")
    return Item(id=LEARNED.get(str(found.get("id")), found.get("key")), path=found.get("path"), lines=tuple(lines) if lines else None)


def searcher(service: Service, base: Path, options: Options) -> Callable[[dict[str, Any]], list[Item]]:
    def search(query: dict[str, Any]) -> list[Item]:
        service.options = options
        workspace = str(base / "repos" / query["workspace"])
        found = dispatch(service, "omni_search", {"query": query["query"], "workspace_path": workspace, "limit": 50})
        return [to_item(i) for i in found["items"]]

    return search


def briefer(service: Service, base: Path) -> Callable[[dict[str, Any]], tuple[list[Item], int]]:
    def brief(query: dict[str, Any]) -> tuple[list[Item], int]:
        service.options = Options()
        workspace = str(base / "repos" / query["workspace"])
        found = dispatch(service, "omni_brief", {"query": query["query"], "workspace_path": workspace, "intent": query["intent"]})
        return [to_item(i) for i in found["items"]], int(found["tokens"])

    return brief


def systems(service: Service, base: Path) -> dict[str, Callable[[dict[str, Any]], list[Item]]]:
    found = {"v2": searcher(service, base, Options())}
    for name, change in ABLATIONS.items():
        found[name] = searcher(service, base, Options(**change))
    return found


def components(service: Service) -> list[str]:
    return [name for name, enabled in vars(Options()).items() if enabled]
