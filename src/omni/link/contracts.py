import hashlib
import json
import math
import re
import sqlite3
from dataclasses import asdict
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from omni.link.mentions import (
    PRODUCER_WORDS,
    Mention,
    http_clients,
    http_providers,
    kafka_topics,
    normal_route,
    project_values,
    registry_topics,
    resolve_expression,
)
from omni.link.polyglot import GENERIC, canonical_grpc, grpc_mentions, http_mentions, kafka_mentions
from omni.records import EdgeDraft, NodeDraft
from omni.store import tombstone

PARAMS_FILE = Path(__file__).parent / "fs_params.json"
PRIOR_STRENGTH = 20.0
LINK, CANDIDATE = 0.80, 0.40
KAPPA = 0.85
PRIOR_MATCH = 0.075
PRIORS: dict[str, dict[str, tuple[float, float]]] = {
    "value": {"exact": (0.80, 0.002), "template": (0.15, 0.003), "generic": (0.01, 0.05), "unresolved": (0.03, 0.10), "conflicting": (0.01, 0.845)},
    "broker": {"same": (0.60, 0.30), "unresolved": (0.39, 0.40), "conflicting": (0.01, 0.30)},
    "schema": {"contained": (0.60, 0.05), "partial": (0.15, 0.15), "untyped": (0.24, 0.30), "disjoint": (0.01, 0.50)},
    "method": {"equal": (0.97, 0.30), "different": (0.03, 0.70)},
    "naming": {"match": (0.60, 0.05), "none": (0.40, 0.95)},
}


def fs_tables() -> dict[str, dict[str, tuple[float, float]]]:
    if PARAMS_FILE.exists():
        stored = json.loads(PARAMS_FILE.read_text(encoding="utf-8"))
        return {f: {level: (pair[0], pair[1]) for level, pair in levels.items()} for f, levels in stored.items()}
    return PRIORS


def stem(topic: str) -> str:
    return re.sub(r"[._-]v\d+$", "", topic)


def value_level(consumer: Mention, provider: Mention) -> str:
    if not consumer.value:
        return "unresolved"
    if consumer.value == provider.value:
        return "generic" if consumer.family == "kafka" and "." not in consumer.value else "exact"
    if consumer.family == "http" and consumer.value.replace("{}", "") == provider.value.replace("{}", ""):
        return "template"
    return "conflicting"


def schema_level(consumer: Mention, fields: set[str]) -> str:
    read = set(consumer.keys_read)
    if not read or not fields:
        return "untyped"
    shared = len(read & fields) / len(read)
    return "contained" if shared >= 0.75 and len(read & fields) >= 2 else "partial" if shared > 0 else "disjoint"


def features(consumer: Mention, provider: Mention, brokers: dict[str, str], fields: set[str]) -> dict[str, str]:
    found = {"value": value_level(consumer, provider)}
    if consumer.family == "kafka":
        mine, theirs = brokers.get(consumer.project), brokers.get(provider.project)
        found["broker"] = "unresolved" if not mine or not theirs else "same" if mine == theirs else "conflicting"
        found["schema"] = schema_level(consumer, fields)
    else:
        found["method"] = "equal" if consumer.method == provider.method else "different"
        found["naming"] = "match" if consumer.base_host and provider.project in consumer.base_host else "none"
    return found


def probability(found: dict[str, str], tables: dict[str, dict[str, tuple[float, float]]]) -> tuple[float, dict[str, float]]:
    weights = {f: math.log(tables[f][level][0] / tables[f][level][1]) for f, level in found.items()}
    damped = found.get("broker") == "unresolved" and found.get("value") in {"exact", "template"} and found.get("schema") == "contained"
    total = math.log(PRIOR_MATCH / (1 - PRIOR_MATCH)) + sum(w * (KAPPA if damped and f in {"value", "schema"} else 1.0) for f, w in weights.items())
    return 1 / (1 + math.exp(-max(-60, min(60, total)))), weights


def unit_mentions(unit: str, locator: str, project: str, refs: dict[str, Any], values: dict[str, tuple[str, str]]) -> list[Mention]:
    found: list[Mention] = []
    for name, symbol in refs.get("symbols", {}).items():
        key = f"{project}:{locator}#{name}"
        for method, route in http_providers(symbol):
            found.append(Mention("provider", "http", key, unit, project, route, method))
        for method, route, base in http_clients(symbol):
            host = resolve_expression(symbol.get("locals", {}).get(base, base), values, topical=False)
            found.append(Mention("consumer", "http", key, unit, project, route, method, urlparse(host[0]).netloc if host else ""))
        topics = [] if refs.get("language") in GENERIC else kafka_topics(symbol, values)
        side = "provider" if any(w in name.lower() for w in PRODUCER_WORDS) else "consumer"
        if side == "consumer" and not any(c["callee"].endswith("subscribe") for c in symbol.get("calls", [])):
            topics = []
        found += [Mention(side, "kafka", key, unit, project, topic, source=source) for topic, source in topics]
        for topic, source, handler in registry_topics(symbol.get("entries", {}), values):
            found.append(Mention("consumer", "kafka", handler_key(project, locator, refs, handler), unit, project, topic, source=source))
    if refs.get("language") in GENERIC:
        found += http_mentions(unit, locator, project, refs) + kafka_mentions(unit, locator, project, refs, values)
    return found + grpc_mentions(unit, locator, project, refs)


def handler_key(project: str, locator: str, refs: dict[str, Any], handler: str) -> str:
    module, _, original = str(refs.get("imports", {}).get(handler, "")).partition(":")
    if module and original:
        return f"{project}:{module.replace('.', '/')}.py#{original}"
    return f"{project}:{locator}#{handler}"


def unit_record(db: sqlite3.Connection, unit: str, locator: str, project: str, values: dict[str, tuple[str, str]]) -> tuple[list[Mention], dict[str, list[str]]]:
    refs = json.loads(db.execute("SELECT refs FROM extraction_units WHERE id = ?", (unit,)).fetchone()[0])
    read = {f"{project}:{locator}#{name}": symbol["keys_read"] for name, symbol in refs.get("symbols", {}).items() if symbol.get("keys_read")}
    return unit_mentions(unit, locator, project, refs, values), read


def collect(db: sqlite3.Connection) -> tuple[list[Mention], dict[str, list[str]], list[tuple[str, ...]]]:
    values = project_values(db)
    stamps = {p: hashlib.sha256(json.dumps(v, sort_keys=True).encode()).hexdigest() for p, v in values.items()}
    cached = {r[0]: r[1:] for r in db.execute("SELECT unit_id, unit_hash, values_hash, mentions, keys_read FROM unit_mentions")}
    mentions: list[Mention] = []
    reads: dict[str, list[str]] = {}
    fresh: list[tuple[str, ...]] = []
    for unit, locator, project, stamp in db.execute(
            "SELECT u.id, u.locator, p.name, u.content_hash || ':' || u.extractor_version FROM extraction_units u"
            " JOIN projects p ON p.id = u.project_id WHERE u.state = 'active' AND u.role = 'code'").fetchall():
        hit = cached.get(unit)
        if hit and hit[0] == stamp and hit[1] == stamps.get(project, ""):
            found, read = [Mention(**m) for m in json.loads(hit[2])], json.loads(hit[3])
        else:
            found, read = unit_record(db, unit, locator, project, values.get(project, {}))
            fresh.append((unit, stamp, stamps.get(project, ""), json.dumps([asdict(m) for m in found]), json.dumps(read)))
        mentions += found
        reads.update(read)
    return mentions, reads, fresh


def brokers(db: sqlite3.Connection) -> dict[str, str]:
    found = {}
    for project, values in project_values(db).items():
        for key, (value, _) in values.items():
            if "bootstrap" in key.lower():
                found[project] = value
    return found


def node_of(db: sqlite3.Connection, key: str) -> str | None:
    row = db.execute("SELECT id FROM nodes WHERE canonical_key = ? AND state != 'tombstoned'", (key,)).fetchone()
    return str(row[0]) if row else None


def symbol_fields(db: sqlite3.Connection, symbol: str, depth: int = 2) -> set[str]:
    fields: set[str] = set()
    frontier = [symbol]
    for _ in range(depth):
        rows = db.execute(f"SELECT d.id, d.canonical_key, d.subtype FROM edges e JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst"
                          f" WHERE e.predicate = 'calls' AND e.state = 'active' AND s.canonical_key IN ({','.join('?' * len(frontier))})",
                          frontier).fetchall()
        for node_id, _, subtype in rows:
            if subtype == "class":
                fields |= {r[0].rsplit(".", 1)[-1] for r in db.execute("SELECT title FROM nodes WHERE parent_id = ? AND subtype = 'field'", (node_id,))}
        frontier = [r[1] for r in rows] or frontier
    return fields


def consumer_reads(db: sqlite3.Connection, mention: Mention, refs_by_key: dict[str, list[str]]) -> list[str]:
    read = set(refs_by_key.get(mention.symbol, []))
    for (callee,) in db.execute("SELECT d.canonical_key FROM edges e JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst"
                                " WHERE e.predicate = 'calls' AND e.state = 'active' AND s.canonical_key = ?", (mention.symbol,)):
        read |= set(refs_by_key.get(callee, []))
    return sorted(read)


def contract_key(mention: Mention) -> str:
    return f"http:{mention.method}:{mention.value}" if mention.family == "http" else f"{mention.family}:{mention.value}"


def score(db: sqlite3.Connection, mentions: list[Mention], reads: dict[str, list[str]]) -> list[dict[str, Any]]:
    tables, hosts = fs_tables(), brokers(db)
    providers = [m for m in mentions if m.side == "provider"]
    fields = {p.symbol: symbol_fields(db, p.symbol) for p in providers if p.family == "kafka"}
    pairs = []
    for consumer in (m for m in mentions if m.side == "consumer"):
        consumer.keys_read = consumer_reads(db, consumer, reads)
        for provider in (p for p in providers if p.family == consumer.family and p.project != consumer.project):
            found = features(consumer, provider, hosts, fields.get(provider.symbol, set()))
            p, weights = probability(found, tables)
            pairs.append({"consumer": consumer, "provider": provider, "p": p, "features": found, "weights": weights})
    return pairs


def contract_draft(key: str, providers: list[Mention], consumers: list[Mention], specs: list[str]) -> NodeDraft:
    family, _, rest = key.partition(":")
    title = rest.replace(":", " ", 1) if family == "http" else rest
    lines = [f"{family} contract {title}", "provided by: " + ", ".join(sorted({m.symbol for m in providers})),
             "consumed by: " + ", ".join(sorted({m.symbol for m in consumers}))]
    if specs:
        lines.append("specified by: " + ", ".join(sorted(specs)))
    sources = sorted({m.source for m in providers + consumers if m.source})
    if sources:
        lines.append("configured in: " + ", ".join(sources))
    body = "\n".join(lines)
    return NodeDraft(key=key, kind="contract", subtype=family, title=title, body=body, content_hash=body, chunks=[body],
                     fields={"sources": sources}, prior=(0.95, 10.0))


def plan(db: sqlite3.Connection) -> tuple[dict[str, NodeDraft], dict[str, list[EdgeDraft]], list[dict[str, Any]], list[tuple[str, ...]]]:
    mentions, reads, fresh = collect(db)
    operations = spec_operations(db)
    mentions = canonical_grpc(mentions, {key for _, _, key in operations})
    pairs = score(db, mentions, reads)
    edges: dict[str, list[EdgeDraft]] = {}
    members: dict[str, tuple[list[Mention], list[Mention]]] = {}
    for provider in (m for m in mentions if m.side == "provider"):
        key = contract_key(provider)
        members.setdefault(key, ([], []))[0].append(provider)
        predicate = "exposes" if provider.family in {"http", "grpc"} else "produces"
        edges.setdefault(provider.unit, []).append(EdgeDraft(src=provider.symbol, dst=key, predicate=predicate, method="contracts:extract",
                                                             producer="contracts", p=0.95, detail={"source": provider.source}))
    candidates = []
    for consumer in (m for m in mentions if m.side == "consumer"):
        ranked = sorted((p for p in pairs if p["consumer"] is consumer), key=lambda p: -p["p"])
        best = ranked[0] if ranked else None
        if best is not None and best["p"] >= LINK:
            key, method, p = contract_key(best["provider"]), "contract_fs", best["p"]
        else:
            key, method, p = contract_key(consumer), "contracts:extract", 0.9
            candidates += [pair for pair in ranked if CANDIDATE <= pair["p"] < LINK]
        members.setdefault(key, ([], []))[1].append(consumer)
        detail = {"features": best["features"], "log_odds": best["weights"]} if method == "contract_fs" and best else {"unmatched": True}
        edges.setdefault(consumer.unit, []).append(EdgeDraft(src=consumer.symbol, dst=key, predicate="consumes", method=method,
                                                             producer="contracts", p=p, detail=detail | {"source": consumer.source}))
    specs: dict[str, list[str]] = {}
    for _, section, key in operations:
        specs.setdefault(key, []).append(section)
        members.setdefault(key, ([], []))
    drafts = {key: contract_draft(key, providers, consumers, specs.get(key, [])) for key, (providers, consumers) in members.items()}
    return drafts, edges, candidates, fresh


def spec_operations(db: sqlite3.Connection) -> list[tuple[str, str, str]]:
    rows = db.execute("SELECT id, refs FROM extraction_units WHERE state = 'active' AND role = 'config' AND refs LIKE '%operations%'")
    return [(unit, op["section"], op.get("contract") or f"http:{op['method']}:{normal_route(op['route'])}")
            for unit, refs in rows for op in json.loads(refs).get("operations", [])]


def spec_edges(db: sqlite3.Connection) -> dict[str, list[EdgeDraft]]:
    edges: dict[str, list[EdgeDraft]] = {}
    for unit, section, key in spec_operations(db):
        edges.setdefault(unit, []).append(EdgeDraft(src=section, dst=key, predicate="specifies", method="contracts:spec", producer="contracts", p=0.95))
    return edges


def gc_contracts(db: sqlite3.Connection, keep: set[str], now: int) -> None:
    for node_id, key in db.execute("SELECT id, canonical_key FROM nodes WHERE kind = 'contract' AND state = 'active'").fetchall():
        if key not in keep:
            tombstone(db, node_id, now)
