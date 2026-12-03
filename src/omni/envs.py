import gc
import json
import os
import sqlite3
import sys
import time
import tomllib
from functools import cached_property
from pathlib import Path
from typing import Any

import numpy as np

from omni.clock import Clock, ulid
from omni.logs import Writer
from omni.models import PROFILES, Embedder, Nli, Reranker, embedder, nli, release_nli, reranker
from omni.reconcile import Indexer, Report, Source
from omni.records import NodeDraft
from omni.retrieve import Options
from omni.store import connect, insert_node, transaction, write_revision
from omni.vectors import VectorIndex

NLI_IDLE_S = 300


class ToolError(Exception):
    def __init__(self, code: str, message: str, candidates: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.candidates = code, message, candidates or []


def default_home() -> Path:
    return Path(os.environ.get("OMNI_HOME", Path.home() / ".omni-graph"))


def normal_root(path: Path) -> str:
    text = path.resolve().as_posix()
    return text.casefold() if sys.platform == "win32" else text


class SourceIndexer(Indexer):
    def units(self, source: Source) -> dict[str, sqlite3.Row]:
        return {k: v for k, v in super().units(source).items() if source.project_id is not None or k.startswith("global:")}


class Service:
    def __init__(self, home: Path) -> None:
        self.home = home
        self.config: dict[str, Any] = tomllib.loads(self.config_path.read_text(encoding="utf-8")) if self.config_path.exists() else {}
        self.clock = Clock(int(self.config.get("clock_offset_ms", 0)))
        self.dbs: dict[str, sqlite3.Connection] = {}
        self.indexes: dict[str, VectorIndex] = {}
        self.options = Options(**self.config.get("retrieval", {}))
        self.brief_ratio: float | None = None
        self.nli_used = 0.0
        self.checked: dict[str, float] = {}

    @property
    def config_path(self) -> Path:
        return self.home / "config.toml"

    @property
    def models_dir(self) -> Path:
        return Path(self.config.get("models_dir", Path.home() / ".omni-graph" / "models"))

    @property
    def profile(self) -> str:
        return str(self.config.get("profile", "en"))

    @cached_property
    def embedder(self) -> Embedder:
        return embedder(self.profile, self.models_dir)

    @cached_property
    def reranker(self) -> Reranker:
        return reranker(self.profile, self.models_dir)

    @property
    def nli(self) -> Nli:
        self.nli_used = time.monotonic()
        return nli(self.profile, self.models_dir)

    def release_idle(self) -> None:
        idle = float(self.config.get("nli_idle_seconds", NLI_IDLE_S))
        if time.monotonic() - self.nli_used > idle and release_nli(self.profile, self.models_dir):
            gc.collect()

    @cached_property
    def writer(self) -> Writer:
        return Writer(self.db_path)

    def vector_index(self, env: str) -> VectorIndex:
        if env not in self.indexes:
            self.indexes[env] = VectorIndex(self.db(env), self.model_id)
        return self.indexes[env]

    @property
    def model_id(self) -> str:
        return PROFILES[self.profile].embedder.name

    def registry(self) -> dict[str, dict[str, str]]:
        path = self.home / "registry.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def save_registry(self, registry: dict[str, dict[str, str]]) -> None:
        path = self.home / "registry.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(registry, indent=1), encoding="utf-8")
        temporary.replace(path)

    def db_path(self, env: str) -> Path:
        return self.home / "envs" / env / "omni.db"

    def db(self, env: str) -> sqlite3.Connection:
        if env not in self.dbs:
            self.dbs[env] = connect(self.db_path(env))
        return self.dbs[env]

    def close(self) -> None:
        if "writer" in self.__dict__:
            self.writer.close()
            del self.__dict__["writer"]
        self.indexes.clear()
        for db in self.dbs.values():
            db.close()
        self.dbs.clear()

    def envs(self) -> list[str]:
        return sorted({entry["env"] for entry in self.registry().values()})

    def env_for(self, workspace: str | None) -> str:
        if not workspace:
            raise ToolError("scope_unresolved", "workspace_path is required")
        path = Path(workspace)
        if not path.exists():
            raise ToolError("scope_unresolved", f"workspace_path does not exist: {workspace}")
        registry = self.registry()
        for folder in [path.resolve(), *path.resolve().parents]:
            marker = folder / ".omni-graph.toml"
            if marker.exists():
                return str(tomllib.loads(marker.read_text(encoding="utf-8")).get("env", "default"))
            entry = registry.get(normal_root(folder))
            if entry is not None:
                return entry["env"]
        inside = {e["env"] for e in self.entries_under(path)}
        return inside.pop() if len(inside) == 1 else "default"

    def entries_under(self, folder: Path) -> list[dict[str, str]]:
        root = folder.resolve()
        return [e for e in self.registry().values() if Path(e["path"]).resolve().is_relative_to(root)]

    def add(self, roots: list[Path], env: str) -> Report:
        registry = self.registry()
        db = self.db(env)
        for root in roots:
            name = root.resolve().name
            registry = {k: v for k, v in registry.items() if not (v["name"] == name and v["env"] == env)}
            registry[normal_root(root)] = {"name": name, "env": env, "path": str(root.resolve())}
            if db.execute("SELECT 1 FROM projects WHERE name = ?", (name,)).fetchone() is None:
                self.create_project(db, root.resolve())
        self.save_registry(registry)
        return self.sync(env)

    def create_project(self, db: sqlite3.Connection, root: Path) -> None:
        now = self.clock.now()
        project_id = ulid(now)
        draft = NodeDraft(key=f"project:{root.name}", kind="project", title=root.name, body=root.name, searchable=False,
                          fields={"root": str(root)}, content_hash=root.name)
        with transaction(db):
            db.execute("INSERT INTO projects (id, name, root_path, created_at) VALUES (?, ?, ?, ?)", (project_id, root.name, normal_root(root), now))
            node_id = insert_node(db, draft, project_id, None, None, now)
            batch = ulid(now)
            db.execute("INSERT INTO batches (id, kind, state, created_at) VALUES (?, 'reconcile', 'applied', ?)", (batch, now))
            write_revision(db, node_id, draft, [], self.model_id, batch, now)

    def indexer(self, env: str, cls: type[SourceIndexer] = SourceIndexer) -> SourceIndexer:
        def embed(texts: list[str]) -> np.ndarray[Any, np.dtype[np.float32]]:
            return self.embedder.embed(texts)

        def count(text: str) -> int:
            return self.embedder.count_tokens(text)

        def links() -> tuple[VectorIndex, Any]:
            return self.vector_index(env), self.reranker.score

        return cls(self.db(env), self.clock.now, embed, count, self.model_id, links)

    def sources(self, env: str) -> list[Source]:
        rows = self.db(env).execute("SELECT id, name FROM projects ORDER BY name").fetchall()
        paths = {entry["name"]: entry["path"] for entry in self.registry().values() if entry["env"] == env}
        found = [Source(row[0], row[1], Path(paths[row[1]]), f"{row[1]}/") for row in rows if row[1] in paths]
        global_root = self.home / "global" / "sources"
        if global_root.exists():
            found.append(Source(None, "global", global_root, "global/"))
        return found

    def sync(self, env: str) -> Report:
        indexer = self.indexer(env)
        report = Report()
        for source in self.sources(env):
            indexer.sync(source, report)
        indexer.resolve_changes()
        return report

    def remove(self, env: str, name: str) -> None:
        db = self.db(env)
        row = db.execute("SELECT id FROM projects WHERE name = ?", (name,)).fetchone()
        if row is None:
            raise ToolError("not_found", f"no project {name} in {env}")
        with transaction(db):
            rids = [r[0] for r in db.execute("SELECT c.rid FROM chunks c JOIN node_revisions r ON r.id = c.revision_id"
                                             " JOIN nodes n ON n.id = r.node_id WHERE n.project_id = ?", (row[0],))]
            db.executemany("DELETE FROM chunks_fts WHERE rowid = ?", [(r,) for r in rids])
            db.execute("DELETE FROM projects WHERE id = ?", (row[0],))
            db.execute("UPDATE meta SET value = value + 1 WHERE key = 'vector_epoch'")
        self.save_registry({k: v for k, v in self.registry().items() if not (v["env"] == env and v["name"] == name)})
