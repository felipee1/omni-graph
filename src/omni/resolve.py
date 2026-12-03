import posixpath
import sqlite3
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from omni.records import EdgeDraft

PRECISION = {"resolver:import": 0.95, "resolver:local": 0.93, "resolver:member": 0.80, "resolver:unique_name": 0.65}
JVM = {"java", "kotlin"}
GENERIC = JVM | {"go", "csharp", "cpp", "rust"}
TS_SUFFIXES = ("", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", "/index.ts", "/index.tsx", "/index.js", "/index.jsx")


@dataclass
class SymbolTable:
    keys: set[str] = field(default_factory=set)
    files: dict[tuple[str, str], dict[str, str]] = field(default_factory=lambda: defaultdict(dict))
    modules: dict[str, tuple[str, str]] = field(default_factory=dict)
    short: dict[str, dict[str, list[str]]] = field(default_factory=lambda: defaultdict(lambda: defaultdict(list)))
    names: dict[str, list[tuple[str, str]]] = field(default_factory=lambda: defaultdict(list))


def module_names(path: str) -> list[str]:
    if path.endswith((".java", ".kt")):
        stem = path.rsplit(".", 1)[0]
        for root in ("/java/", "/kotlin/"):
            stem = stem.split(root, 1)[-1]
        return [stem.replace("/", ".")]
    if not path.endswith(".py"):
        return []
    dotted = path[:-3].replace("/", ".").removesuffix(".__init__")
    return [dotted, dotted.removeprefix("src.")] if dotted.startswith("src.") else [dotted]


def load_table(db: sqlite3.Connection) -> SymbolTable:
    table = SymbolTable()
    rows = db.execute("SELECT n.canonical_key, n.kind, n.subtype, p.name FROM nodes n JOIN projects p ON p.id = n.project_id"
                      " WHERE n.state = 'active' AND n.kind IN ('symbol', 'file')")
    for key, kind, subtype, project in rows:
        table.keys.add(key)
        path, _, qualified = key[len(project) + 1 :].partition("#")
        if kind == "file":
            for name in module_names(path):
                table.modules[name] = (project, path)
            table.names[posixpath.basename(path)].append((project, path))
            if path.endswith(".go"):
                table.names[posixpath.basename(posixpath.dirname(path)) + "/"].append((project, path))
            continue
        table.files[(project, path)][qualified] = subtype
        if subtype in {"function", "method", "class"}:
            table.short[project][qualified.rsplit(".", 1)[-1]].append(key)
    return table


class FileResolver:
    def __init__(self, table: SymbolTable, project: str, path: str, refs: dict[str, Any]) -> None:
        self.table, self.project, self.path, self.refs = table, project, path, refs
        self.local = table.files.get((project, path), {})
        self.imports: dict[str, str] = refs.get("imports", {})

    def key(self, project: str, path: str, qualified: str) -> str | None:
        found = f"{project}:{path}#{qualified}"
        return found if found in self.table.keys else None

    def located(self, name: str, match: Callable[[str], bool]) -> list[tuple[str, str]]:
        return sorted(((p, f) for p, f in self.table.names.get(name, []) if match(f)), key=lambda item: item[0] != self.project)

    def package(self, module: str) -> list[tuple[str, str]]:
        return self.located(module.rsplit("/", 1)[-1] + "/", lambda f: module == posixpath.dirname(f) or module.endswith("/" + posixpath.dirname(f)))

    def rust_file(self, module: str) -> tuple[str, str] | None:
        head, *parts = module.split(".")
        roots = {"crate": self.path.split("src/", 1)[0] + "src" if "src/" in self.path else posixpath.dirname(self.path),
                 "self": posixpath.dirname(self.path), "super": posixpath.dirname(posixpath.dirname(self.path))}
        base = posixpath.join(roots[head], *parts) if head in roots and parts else ""
        return next(((self.project, base + s) for s in (".rs", "/mod.rs") if base and f"{self.project}:{base}{s}" in self.table.keys), None)

    def module_file(self, module: str) -> tuple[str, str] | None:
        language = self.refs.get("language")
        if language == "typescript":
            base = posixpath.normpath(posixpath.join(posixpath.dirname(self.path), module))
            for suffix in TS_SUFFIXES:
                if (self.project, base + suffix) in self.table.files or f"{self.project}:{base + suffix}" in self.table.keys:
                    return self.project, base + suffix
            return None
        if language == "cpp":
            return next(iter(self.located(posixpath.basename(module), lambda f: f == module or f.endswith("/" + module))), None)
        if language == "rust":
            return self.rust_file(module)
        if language == "go":
            return next(iter(self.package(module)), None)
        return self.table.modules.get(module)

    def imported(self, name: str, rest: str) -> str | None:
        target = self.imports.get(name)
        if target is None:
            return None
        module, _, original = target.partition(":")
        language = self.refs.get("language")
        if original in {"", "*"}:
            if language == "go":
                return next((k for p, f in self.package(module) if (k := self.key(p, f, rest))), None) if rest else None
            where = self.module_file(module)
            return self.key(*where, rest) if where and rest else None
        where = self.module_file(module)
        if where is None and language == "python":
            where = self.table.modules.get(f"{module}.{original}")
            return self.key(*where, rest) if where and rest else None
        where = where or (self.table.modules.get(f"{module}.{original}") if language in JVM else None)
        return self.key(*where, f"{original}.{rest}" if rest else original) if where else None

    def sibling(self, kind: str, rest: str) -> str | None:
        classes = [k for k in self.table.short[self.project].get(kind, []) if k.endswith("#" + kind)]
        project, _, path = classes[0].split("#")[0].partition(":") if len(classes) == 1 else ("", "", "")
        return self.key(project, path, f"{kind}.{rest}") if project else None

    def typed(self, symbol: dict[str, Any], name: str, rest: str) -> str | None:
        kind = symbol.get("params", {}).get(name) or self.refs.get("assigns", {}).get(name)
        if not kind or not rest:
            return None
        kind = kind.split("[")[0].split("|")[0].strip()
        if kind in self.local:
            return self.key(self.project, self.path, f"{kind}.{rest}")
        found = self.imported(kind, rest)
        return self.sibling(kind, rest) if found is None and self.refs.get("language") in GENERIC else found

    def resolve(self, symbol_name: str, symbol: dict[str, Any], callee: str) -> tuple[list[str], str]:
        head, _, rest = callee.removeprefix("this.").removeprefix("self.").partition(".")
        owner = symbol.get("class", "")
        if callee.startswith(("self.", "this.")) and owner:
            found = self.key(self.project, self.path, f"{owner}.{head}")
            return ([found], "resolver:local") if found else ([], "")
        if not rest and head in self.local:
            return [f"{self.project}:{self.path}#{head}"], "resolver:local"
        if rest and head in self.local and f"{head}.{rest}" in self.local:
            return [f"{self.project}:{self.path}#{head}.{rest}"], "resolver:local"
        found = self.imported(head, rest)
        if found:
            return [found], "resolver:import"
        found = self.typed(symbol, head, rest)
        if found:
            return [found], "resolver:member"
        if rest or not head.isidentifier():
            return [], ""
        candidates = [k for k in self.table.short[self.project].get(head, []) if k != f"{self.project}:{self.path}#{symbol_name}"]
        return candidates, "resolver:unique_name" if len(candidates) == 1 else "ambiguous"

    def edges(self) -> tuple[list[EdgeDraft], list[tuple[str, str, float]]]:
        edges: list[EdgeDraft] = []
        ambiguous: list[tuple[str, str, float]] = []
        for name, symbol in self.refs.get("symbols", {}).items():
            source = f"{self.project}:{self.path}#{name}"
            for call in symbol.get("calls", []):
                if call.get("dynamic"):
                    continue
                targets, method = self.resolve(name, symbol, call["callee"])
                if method == "ambiguous":
                    ambiguous += [(source, t, 1.0 / len(targets)) for t in targets]
                elif targets and targets[0] != source:
                    edges.append(EdgeDraft(src=source, dst=targets[0], predicate="calls", method=method, producer="resolver",
                                           p=PRECISION[method], detail={"line": call["line"]}))
            for base in symbol.get("bases", []):
                targets, method = self.resolve(name, {}, base)
                if targets and method in PRECISION:
                    edges.append(EdgeDraft(src=source, dst=targets[0], predicate="inherits", method=method, producer="resolver", p=PRECISION[method]))
        return dedupe(edges), ambiguous

    def file_imports(self) -> list[EdgeDraft]:
        found = []
        for target in set(self.imports.values()):
            module, _, original = target.partition(":")
            where = self.module_file(module) or self.table.modules.get(f"{module}.{original}")
            if where and where != (self.project, self.path):
                found.append(EdgeDraft(src=f"{self.project}:{self.path}", dst=f"{where[0]}:{where[1]}", predicate="imports",
                                       method="resolver:import", producer="resolver", p=0.95))
        return dedupe(found)


def dedupe(edges: list[EdgeDraft]) -> list[EdgeDraft]:
    seen: dict[tuple[str, str, str], EdgeDraft] = {}
    for edge in edges:
        seen.setdefault((edge.src, edge.dst, edge.predicate), edge)
    return list(seen.values())
