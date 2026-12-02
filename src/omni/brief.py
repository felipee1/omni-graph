import fnmatch
import json
import re
import sqlite3
from collections.abc import Callable
from typing import Any

import numpy as np

from omni.retrieve import Candidate

ROUTE = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s+(/[\w/{}.:-]+)")
PARAM = re.compile(r"\{[^}]*\}")
SLOTS = [("rules", "Mandatory rules"), ("skills", "Matched skills (open a playbook with omni_get)"), ("knowledge", "Knowledge and gotchas"), ("code", "Code and impact map")]
MMR_LAMBDA = 0.75


def slot_of(candidate: Candidate) -> str:
    kind, subtype = candidate.row.get("kind"), candidate.row.get("subtype")
    if kind == "claim" and subtype == "rule":
        return "rules" if candidate.row.get("state") in {"active", "stale"} else "knowledge"
    if kind == "skill":
        return "skills"
    if kind in {"claim", "section", "mode", "document"}:
        return "knowledge"
    return "code"


def location(candidate: Candidate) -> str:
    lines = candidate.row.get("lines")
    path = candidate.row.get("path") or ""
    return f"{path}:L{lines[0]}-L{lines[1]}" if lines else path


def known_routes(db: sqlite3.Connection) -> set[str]:
    found = set()
    for (body,) in db.execute("SELECT r.body FROM nodes n JOIN node_revisions r ON r.id = n.current_rev WHERE n.state = 'active'"
                              " AND (n.kind = 'symbol' OR (n.kind = 'section' AND n.canonical_key NOT LIKE 'doc:%'))"):
        found |= {f"{m.upper()} {PARAM.sub('{}', p)}" for m, p in ROUTE.findall(body)}
        found |= {f"{m.upper()} {PARAM.sub('{}', p)}" for m, p in re.findall(r"\.(get|post|put|patch|delete)\(\s*[\"'](/[^\"']*)", body)}
    return found


def stale_routes(candidate: Candidate, routes: set[str]) -> list[str]:
    if candidate.row.get("kind") != "section" or not str(candidate.row.get("canonical_key", "")).startswith("doc:"):
        return []
    mentioned = {f"{m} {PARAM.sub('{}', p)}" for m, p in ROUTE.findall(candidate.row.get("body") or "")}
    return sorted(r for r in mentioned if r not in routes)


def render(candidate: Candidate, slot: str, stale: list[str]) -> str:
    row = candidate.row
    badge = " [stale]" if row.get("state") == "stale" or stale else ""
    if row.get("subtype") == "rule" and row.get("state") == "proposed":
        badge += " [proposed, unverified]"
    head = f"- `{row['canonical_key']}` ({row['kind']}{'/' + row['subtype'] if row.get('subtype') else ''}) {location(candidate)}{badge}"
    if slot == "rules":
        return f"{head}\n{row.get('body', '').strip()}"
    if slot == "skills":
        summary = str(row.get("body", "")).split("\n")[0].split(": ", 1)[-1]
        return f"- `{row['canonical_key']}`: {' '.join(summary.split()[:18])}"
    text = " ".join(str(row.get("text", "")).split())
    note = f"\n  Not found in code: {', '.join(stale)}. This section may describe removed behaviour." if stale else ""
    reason = f"\n  via {candidate.reason}" if candidate.reason != "seed" else ""
    return f"{head}\n  {text[:400]}{reason}{note}"


def governs(rule: dict[str, Any], paths: list[str]) -> bool:
    fields = json.loads(rule.get("fields") or "{}")
    globs = fields.get("front_matter", {}).get("applies_to", [])
    globs = globs if isinstance(globs, list) else [globs]
    rule_path = str(fields.get("path", ""))
    prefix = "" if rule_path.startswith("global/") else rule_path.split("/", 1)[0] + "/"
    return any(path.startswith(prefix) and fnmatch.fnmatch(path[len(prefix):], g) for path in paths for g in globs)


def mandatory(db: sqlite3.Connection, picked: list[Candidate], intent: str, project: str | None) -> list[str]:
    if intent != "edit":
        return []
    paths = [str(c.row.get("path")) for c in picked if c.row.get("kind") in {"symbol", "file"} and c.row.get("path")]
    if project:
        paths.append(f"{project}/")
    rows = db.execute("SELECT n.id, r.fields FROM nodes n JOIN node_revisions r ON r.id = n.current_rev WHERE n.kind = 'claim'"
                      " AND n.subtype = 'rule' AND n.state IN ('active', 'stale')").fetchall()
    return [str(r[0]) for r in rows if governs(dict(r), [p for p in paths if not p.endswith("/")])]


def mmr(candidates: list[Candidate], vectors: dict[int, np.ndarray[Any, np.dtype[np.float32]]]) -> list[Candidate]:
    chosen: list[Candidate] = []
    pool = list(candidates)
    while pool:
        def value(c: Candidate) -> float:
            similar = max((float(vectors[c.rid] @ vectors[p.rid]) for p in chosen if c.rid in vectors and p.rid in vectors), default=0.0)
            return MMR_LAMBDA * c.score - (1 - MMR_LAMBDA) * similar
        best = max(pool, key=value)
        chosen.append(best)
        pool.remove(best)
    return chosen


def pack(candidates: list[Candidate], budget: int, count: Callable[[str], int], routes: set[str], footer: str) -> tuple[str, list[Candidate]]:
    used = count(footer) + 40
    sections: dict[str, list[str]] = {slot: [] for slot, _ in SLOTS}
    kept: list[Candidate] = []
    for candidate in candidates:
        slot = slot_of(candidate)
        text = render(candidate, slot, stale_routes(candidate, routes))
        cost = count(text)
        if used + cost > budget:
            continue
        used += cost
        sections[slot].append(text)
        candidate.row["slot"] = slot
        kept.append(candidate)
    parts = [f"## {title}\n" + "\n".join(sections[slot]) for slot, title in SLOTS if sections[slot]]
    if not kept:
        parts = ["Nothing relevant was found in this environment for this query."]
    return "\n\n".join([*parts, footer]), kept
