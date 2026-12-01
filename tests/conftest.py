import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from omni.envs import Service
from omni.tools import dispatch

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "fixtures" / "acme"
REPOS = ["orders-api", "storefront", "billing-worker", "acme-common", "analytics"]
KEYS = json.loads((ROOT / "bench" / "keys" / "usecases.json").read_text(encoding="utf-8"))
MODELS = Path(os.environ.get("OMNI_MODELS", Path.home() / ".omni-graph" / "models"))


class Env:
    def __init__(self, base: Path) -> None:
        self.base = base
        self.home = base / "home"
        self.service = Service(self.home)

    def repo(self, name: str = "orders-api") -> Path:
        return self.base / "repos" / name

    def tool(self, name: str, workspace: str = "orders-api", **arguments: Any) -> dict[str, Any]:
        result = dispatch(self.service, name, {"workspace_path": str(self.repo(workspace)), **arguments})
        print(json.dumps(result, indent=1, default=str)[:4000])
        return result

    def call(self, name: str, workspace: str = "orders-api", **arguments: Any) -> dict[str, Any]:
        return dispatch(self.service, name, {"workspace_path": str(self.repo(workspace)), **arguments})

    def learn(self, statement: str, about: str | None = None, session: str = "s-learn", confirmed: bool = False, **slots: str) -> str:
        draft = {"statement": statement, "anchors": [about] if about else [], **slots}
        proposal = self.call("omni_propose_knowledge", draft=draft, session_id=session)
        result = self.call("omni_commit_knowledge", proposal_id=proposal["proposal_id"], session_id=session,
                           ops=[{"op": "CREATE", "confirmed": confirmed, "sources": [c["id"] for c in proposal["candidates"]
                                                                                     if c["classification"] == "contradiction"]}])
        return str(result["results"][0]["id"])

    def advance(self, days: int) -> None:
        self.service.close()
        config = self.home / "config.toml"
        lines = [line for line in config.read_text(encoding="utf-8").splitlines() if not line.startswith("clock_offset_ms")]
        config.write_text("\n".join([*lines, f"clock_offset_ms = {days * 86_400_000}"]) + "\n", encoding="utf-8")
        self.service = Service(self.home)

    def cli(self, *args: str, check: bool = True) -> dict[str, Any]:
        environment = dict(os.environ, OMNI_HOME=str(self.home))
        done = subprocess.run([sys.executable, "-m", "omni.cli", *args], capture_output=True, text=True, env=environment, encoding="utf-8")
        print(done.stdout[-4000:], done.stderr[-4000:])
        if check:
            assert done.returncode == 0, done.stderr
        return json.loads(done.stdout) if done.stdout.strip().startswith("{") else {}

    def cli_text(self, *args: str) -> str:
        environment = dict(os.environ, OMNI_HOME=str(self.home))
        done = subprocess.run([sys.executable, "-m", "omni.cli", *args], capture_output=True, text=True, env=environment, encoding="utf-8")
        assert done.returncode == 0, done.stderr
        return done.stdout

    def edit(self, rel: str, old: str, new: str) -> None:
        path = self.base / "repos" / rel
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, f"{old!r} not unique in {rel}"
        path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")

    def db_file(self, env: str = "acme") -> Path:
        return self.home / "envs" / env / "omni.db"

    def sql(self, query: str, *params: Any, env: str = "acme") -> list[sqlite3.Row]:
        db = sqlite3.connect(self.db_file(env))
        db.execute("PRAGMA query_only = ON")
        db.row_factory = sqlite3.Row
        try:
            return db.execute(query, params).fetchall()
        finally:
            db.close()

    def node(self, key: str) -> sqlite3.Row | None:
        rows = self.sql("SELECT * FROM nodes WHERE canonical_key = ?", key)
        return rows[0] if rows else None

    def checkpoint_hash(self) -> str:
        self.service.close()
        db = sqlite3.connect(self.db_file())
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        db.close()
        return hashlib.sha256(self.db_file().read_bytes()).hexdigest()


SLOTS = ("statement", "subtype", "when", "do", "avoid", "why")
SEEDS = {s["label"]: s for name in ("learned-acme.json", "learned-team.json")
         for s in json.loads((ROOT / "bench" / "sets" / name).read_text(encoding="utf-8"))}


def add_team(env: Env) -> str:
    target = env.base / "repos" / "handbook"
    shutil.copytree(FIXTURE / "team" / "handbook", target)
    env.service.add([target], "team")
    return "handbook"


def learn_seed_in(env: Env, workspace: str, label: str, session: str) -> str:
    seed = SEEDS[label]
    draft = {k: seed[k] for k in SLOTS if k in seed} | {"anchors": seed.get("anchors", [])}
    proposal = env.call("omni_propose_knowledge", workspace=workspace, draft=draft, session_id=session)
    result = env.call("omni_commit_knowledge", workspace=workspace, proposal_id=proposal["proposal_id"], session_id=session,
                      ops=[{"op": "CREATE", "confirmed": True}])
    return str(result["results"][0]["id"])


def build(base: Path, profile: str = "en") -> Env:
    for name in REPOS:
        shutil.copytree(FIXTURE / name, base / "repos" / name)
    shutil.copytree(FIXTURE / "global", base / "home" / "global" / "sources")
    (base / "home" / "config.toml").write_text(f'profile = "{profile}"\nmodels_dir = "{MODELS.as_posix()}"\n', encoding="utf-8")
    env = Env(base)
    env.service.add([base / "repos" / name for name in REPOS], "acme")
    env.service.close()
    return env


def clone(source: Env, base: Path) -> Env:
    source.checkpoint_hash()
    shutil.copytree(source.base, base, dirs_exist_ok=True)
    registry_path = base / "home" / "registry.json"
    text = registry_path.read_text(encoding="utf-8")
    old, new = json.dumps(str(source.base))[1:-1], json.dumps(str(base))[1:-1]
    registry = json.loads(text.replace(old, new))
    registry = {k.replace(source.base.resolve().as_posix().casefold(), base.resolve().as_posix().casefold()): v for k, v in registry.items()}
    registry_path.write_text(json.dumps(registry), encoding="utf-8")
    return Env(base)


@pytest.fixture(scope="session")
def acme_base(tmp_path_factory: pytest.TempPathFactory) -> Env:
    return build(tmp_path_factory.mktemp("acme-base"))


@pytest.fixture(scope="session")
def acme(acme_base: Env, tmp_path_factory: pytest.TempPathFactory) -> Env:
    return clone(acme_base, tmp_path_factory.mktemp("acme-shared"))


@pytest.fixture(scope="session")
def acme_multilingual(tmp_path_factory: pytest.TempPathFactory) -> Env:
    return build(tmp_path_factory.mktemp("acme-multilingual"), "multilingual")


@pytest.fixture
def acme_copy(acme_base: Env, tmp_path: Path) -> Iterator[Env]:
    env = clone(acme_base, tmp_path / "acme")
    yield env
    env.service.close()
