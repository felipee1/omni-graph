import json
import sqlite3

KINDS = ["project", "file", "symbol", "contract", "external_system", "package", "document", "section",
         "claim", "skill", "mode", "log_template", "session"]
INTENTS = ["understand", "edit", "debug", "explore", "recall"]
CODE = ["symbol"]
LINKABLE = ["symbol", "contract", "file"]
ANY = [k for k in KINDS if k != "session"]


def weights(out: float, inward: float, edit: float | None = None) -> dict[str, dict[str, float]]:
    table = {intent: {"out": out, "in": inward} for intent in INTENTS}
    if edit is not None:
        table["edit"] = {"out": out, "in": edit}
    return table


PREDICATES: dict[str, dict[str, object]] = {
    "contains": {"domain": ["project", "file", "symbol", "document", "section", "skill"], "range": ["file", "symbol", "section", "document"],
                 "acyclic": 1, "inverse": "contained in", "weights": weights(0.3, 0.5), "producers": ["extract"]},
    "calls": {"domain": CODE, "range": CODE, "inverse": "called by", "weights": weights(0.7, 0.6, 0.9), "producers": ["resolver"]},
    "imports": {"domain": ["file"], "range": ["file", "package"], "inverse": "imported by", "weights": weights(0.3, 0.3), "producers": ["resolver"]},
    "inherits": {"domain": CODE, "range": CODE, "acyclic": 1, "inverse": "inherited by", "weights": weights(0.5, 0.5), "producers": ["resolver"]},
    "implements": {"domain": CODE, "range": CODE, "acyclic": 1, "inverse": "implemented by", "weights": weights(0.5, 0.5), "producers": ["resolver"]},
    "references": {"domain": CODE, "range": CODE, "inverse": "referenced by", "weights": weights(0.4, 0.4), "producers": ["scip"]},
    "provides": {"domain": ["package"], "range": ["project"], "inverse": "provided by", "weights": weights(0.3, 0.3), "producers": ["packages"]},
    "exposes": {"domain": CODE, "range": ["contract"], "inverse": "exposed by", "weights": weights(0.9, 0.9), "producers": ["contracts"]},
    "produces": {"domain": CODE, "range": ["contract"], "inverse": "produced by", "weights": weights(0.9, 0.9), "producers": ["contracts"]},
    "consumes": {"domain": CODE, "range": ["contract"], "inverse": "consumed by", "weights": weights(0.9, 0.9), "producers": ["contracts"]},
    "hosted_on": {"domain": ["contract"], "range": ["external_system"], "inverse": "hosts", "weights": weights(0.2, 0.2), "producers": ["contracts"]},
    "specifies": {"domain": ["section"], "range": ["contract"], "inverse": "specified by", "weights": weights(0.8, 0.8), "producers": ["contracts"]},
    "documents": {"domain": ["section"], "range": LINKABLE, "inverse": "documented by", "weights": weights(0.8, 0.8), "producers": ["doclinker"]},
    "mentions": {"domain": ["section", "claim"], "range": [*LINKABLE, "package"], "inverse": "mentioned by", "weights": weights(0.6, 0.6), "producers": ["doclinker"]},
    "about": {"domain": ["claim"], "range": ANY, "inverse": "subject of", "weights": weights(0.8, 0.8), "producers": ["knowledge"]},
    "governs": {"domain": ["claim", "skill"], "range": ["project", "file", "symbol", "contract"], "inverse": "governed by",
                "weights": weights(0.8, 0.8), "producers": ["rules"]},
    "refines": {"domain": ["claim"], "range": ["claim"], "inverse": "refined by", "weights": weights(0.5, 0.5), "producers": ["knowledge"]},
    "contradicts": {"domain": ["claim"], "range": ["claim"], "symmetric": 1, "inverse": "contradicts", "weights": weights(0.5, 0.5), "producers": ["knowledge"]},
    "supersedes": {"domain": ["claim", "skill", "section"], "range": ["claim", "skill", "section"], "acyclic": 1,
                   "inverse": "superseded by", "weights": weights(0.0, 0.0), "producers": ["knowledge"]},
    "derived_from": {"domain": ["claim"], "range": ["section", "symbol", "session", "claim"], "inverse": "source of",
                     "weights": weights(0.0, 0.0), "producers": ["knowledge"]},
    "observed_in": {"domain": ["log_template"], "range": ["symbol", "file"], "inverse": "observed", "weights": weights(0.3, 0.3), "producers": ["logs"]},
}


def seed(db: sqlite3.Connection) -> None:
    db.executemany("INSERT OR IGNORE INTO node_kinds(name) VALUES (?)", [(k,) for k in KINDS])
    rows = []
    for name, spec in PREDICATES.items():
        symmetric = int(str(spec.get("symmetric", 0)))
        rows.append((name, json.dumps(spec["domain"]), json.dumps(spec["range"]), 0 if symmetric else 1, symmetric,
                     int(str(spec.get("acyclic", 0))), str(spec["inverse"]), json.dumps(spec["weights"]), json.dumps(spec["producers"])))
    db.executemany("INSERT OR REPLACE INTO predicates VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)


def allowed(predicate: str, src_kind: str, dst_kind: str) -> bool:
    spec = PREDICATES.get(predicate)
    if spec is None:
        return False
    domain = spec["domain"]
    target = spec["range"]
    return isinstance(domain, list) and isinstance(target, list) and src_kind in domain and dst_kind in target
