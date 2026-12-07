import json
import re
import sqlite3
import time
from collections import Counter
from pathlib import Path
from typing import Any

from omni.extract.dispatch import is_indexed
from omni.scan import files_under

CODE_SUFFIXES = frozenset({".rb", ".php", ".ex", ".exs", ".erl", ".swift", ".scala", ".dart", ".lua", ".pl", ".pm", ".r", ".jl", ".clj",
                           ".hs", ".fs", ".vb", ".groovy", ".m", ".mm", ".c", ".zig", ".nim", ".ml", ".elm", ".cr"})
TOPIC_WORDS = ("subscribe", "consume", "produce", "send", "topic")
SCAN_TTL = 300.0
COMMENT = re.compile(r"^\s*(?://|/\*|\*|#(?!\[)|--)")
SCANNED: dict[str, tuple[float, Counter[str]]] = {}


def repo_path(key: str) -> str:
    return key.split(":", 1)[1].split("#")[0] if ":" in key else key


def tokens(keys: set[str]) -> list[str]:
    contract, leaves = [], []
    for key in keys:
        family, _, rest = key.partition(":")
        if family in {"grpc", "http", "kafka"}:
            contract.append(rest.rsplit("/", 1)[-1] if family == "grpc" else rest.split(":", 1)[-1].split("{")[0].rstrip("/") or "/")
        else:
            leaves.append(key.rsplit("#", 1)[-1].rsplit(".", 1)[-1])
    kafka = TOPIC_WORDS if any(k.startswith("kafka:") for k in keys) else ()
    return [*sorted(set(contract), key=len, reverse=True), *kafka, *sorted(set(leaves), key=len, reverse=True)]


def evidence(lines: list[str], span: list[int], wanted: list[str], own: str) -> str:
    start, end = span
    body = list(enumerate(lines[start - 1:end], start))
    for token in (t for t in wanted if t and t.lower() != own.lower()):
        pattern = re.compile(re.escape(token), re.IGNORECASE)
        hit = next(((n, line) for n, line in body[1:] or body if pattern.search(line) and not COMMENT.match(line)), None)
        if hit:
            return f"L{hit[0]}: {hit[1].strip()[:160]}"
    return ""


def proofs(db: sqlite3.Connection, roots: dict[str, Path], ids: list[str], reached: set[str]) -> dict[str, dict[str, Any]]:
    marks, near = ",".join("?" * len(ids)), ",".join("?" * len(reached))
    rows = db.execute(f"SELECT n.id, n.canonical_key, n.title, n.project_id, r.body, r.fields FROM nodes n JOIN node_revisions r"
                      f" ON r.id = n.current_rev WHERE n.id IN ({marks})", ids).fetchall()
    confidence = dict(db.execute(f"SELECT src, MAX(confidence) FROM edges WHERE state = 'active' AND src IN ({marks}) AND dst IN ({near})"
                                 " GROUP BY src", [*ids, *reached]).fetchall())
    titles = {r[0] for r in db.execute(f"SELECT canonical_key FROM nodes WHERE id IN ({near})", list(reached))}
    wanted, sources, found = tokens(titles), {}, {}
    for node_id, key, title, project, body, fields in rows:
        span, path = json.loads(fields).get("lines"), repo_path(key)
        file = roots[project] / path if project in roots else None
        if file is not None and file not in sources:
            sources[file] = file.read_text(encoding="utf-8", errors="replace").splitlines() if file.is_file() else []
        text = sources.get(file, []) if file is not None else []
        card = body.splitlines()[1] if len(body.splitlines()) > 1 else ""
        signature = (text[span[0] - 1].strip() if span and len(text) >= span[0] else card)[:160]
        proof = {"path": path, "lines": span, "signature": signature, "confidence": round(confidence.get(node_id, 0.0), 3)}
        line = evidence(text, span, wanted, title.rsplit(".", 1)[-1]) if span and len(text) >= span[1] else ""
        found[node_id] = proof | ({"evidence_line": line} if line else {})
    return found


def schemas(db: sqlite3.Connection, contracts: set[str]) -> list[dict[str, Any]]:
    rows = db.execute(f"SELECT DISTINCT n.canonical_key, n.title, r.fields FROM edges e JOIN nodes n ON n.id = e.src JOIN node_revisions r"
                      f" ON r.id = n.current_rev WHERE e.predicate = 'specifies' AND e.state = 'active' AND n.state = 'active'"
                      f" AND e.dst IN ({','.join('?' * len(contracts))}) ORDER BY n.canonical_key", list(contracts)).fetchall()
    return [{"path": repo_path(key), "lines": json.loads(fields).get("lines"), "title": title} for key, title, fields in rows]


def unindexed(root: Path) -> Counter[str]:
    now, cached = time.monotonic(), SCANNED.get(str(root))
    if cached and now - cached[0] < SCAN_TTL:
        return cached[1]
    found = Counter(Path(rel).suffix.lower() for rel, _ in files_under(root)
                    if Path(rel).suffix.lower() in CODE_SUFFIXES and not is_indexed(rel)) if root.is_dir() else Counter()
    SCANNED[str(root)] = (now, found)
    return found


def coverage(db: sqlite3.Connection, roots: list[Path]) -> dict[str, Any]:
    languages = dict(db.execute("SELECT json_extract(refs, '$.language'), COUNT(*) FROM extraction_units"
                                " WHERE state = 'active' AND role = 'code' GROUP BY 1").fetchall())
    skipped = sum((unindexed(root) for root in roots), Counter[str]())
    return {"indexed_languages": sorted(k for k in languages if k), "indexed_files": sum(languages.values()),
            "unindexed_code_extensions": dict(skipped.most_common())}
