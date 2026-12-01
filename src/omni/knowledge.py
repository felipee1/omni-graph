import json
import re
import sqlite3
from typing import Any

import numpy as np

from omni.clock import ulid
from omni.envs import Service, ToolError
from omni.records import EdgeDraft, NodeDraft
from omni.retrieve import CALIBRATION
from omni.schemas import ClaimDraft, Operation, ProposeInput
from omni.store import Chunk, add_evidence, insert_node, write_revision
from omni.tools import resolve_node

ENTAIL, CONTRADICT, NEAR, UNCERTAIN, RELATED = 0.80, 0.70, 0.55, 0.50, 0.70
NLI_PAIRS, BLOCK = 5, 15
PROPOSAL_MS = 30 * 60 * 1000
PRIORS = {"agent": (0.60, 3.0), "user": (0.85, 6.0)}
IDENTIFIER = re.compile(r"[A-Za-z_][\w]*(?:[._/][\w{}]+)+|[a-z]+[A-Z]\w*|/[\w/{}.-]+")
NUMBER = re.compile(r"\b\d+(?:\.\d+)?\b")
LIVE = "('proposed', 'active', 'stale')"
SPELLED = {w: i for i, w in enumerate(["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"], 1)}
DAYS = {"day": 1, "week": 7, "month": 30, "year": 365}
DURATION = re.compile(r"\b(\d+|" + "|".join(SPELLED) + r")\s+(second|minute|hour|day|week|month|year)s?\b", re.I)


def normalized(draft: ClaimDraft | str) -> ClaimDraft:
    found = ClaimDraft(statement=draft) if isinstance(draft, str) else draft
    return found.model_copy(update={k: " ".join(str(v).split()) for k, v in found.model_dump().items() if isinstance(v, str)})


def render(draft: ClaimDraft) -> str:
    parts = [draft.statement.rstrip(".") + "."]
    if draft.when or draft.do:
        parts.append(f"When {draft.when or 'relevant'}: {draft.do or draft.statement.rstrip('.')}.")
    if draft.avoid:
        parts.append(f"Avoid {draft.avoid}.")
    if draft.why:
        parts.append(f"Because {draft.why}.")
    return " ".join(parts)


def canonical(text: str) -> str:
    def days(match: re.Match[str]) -> str:
        count = int(match.group(1)) if match.group(1).isdigit() else SPELLED[match.group(1).lower()]
        unit = match.group(2).lower()
        if unit in DAYS:
            total = count * DAYS[unit]
            return f"{total} day" if total == 1 else f"{total} days"
        return f"{count} {unit}" if count == 1 else f"{count} {unit}s"

    return DURATION.sub(days, text)


def distinct_subjects(first: str, second: str) -> bool:
    names = leaves(first), leaves(second)
    return bool(names[0] and names[1] and not names[0] & names[1])


def numbers_differ(first: str, second: str) -> bool:
    numbers = set(NUMBER.findall(canonical(first))), set(NUMBER.findall(canonical(second)))
    return not (numbers[0] <= numbers[1] or numbers[1] <= numbers[0])


def compatible(first: str, second: str) -> bool:
    return not distinct_subjects(first, second) and not numbers_differ(first, second)


def entailment(service: Service, pairs: list[tuple[str, str]]) -> np.ndarray[Any, np.dtype[np.float32]]:
    return service.nli.probabilities([(canonical(a), canonical(b)) for a, b in pairs])


def leaves(text: str) -> set[str]:
    return {re.split(r"[./]", name.strip("/"))[-1] for name in IDENTIFIER.findall(text)}


def thresholds(service: Service) -> dict[str, float]:
    stored = json.loads(CALIBRATION.read_text(encoding="utf-8")) if CALIBRATION.exists() else {}
    found: dict[str, float] = {"entail": ENTAIL, "contradict": CONTRADICT, "related": RELATED} | stored.get(f"nli:{service.nli.spec.name}", {})
    return found


def write_thresholds(service: Service, values: dict[str, float]) -> None:
    stored = json.loads(CALIBRATION.read_text(encoding="utf-8")) if CALIBRATION.exists() else {}
    stored[f"nli:{service.nli.spec.name}"] = thresholds(service) | values
    CALIBRATION.write_text(json.dumps(stored, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def classify(forward: np.ndarray[Any, np.dtype[np.float32]], backward: np.ndarray[Any, np.dtype[np.float32]],
             texts: tuple[str, str], cuts: dict[str, float], similarity: float) -> str:
    entail_ab, entail_ba = float(forward[0]), float(backward[0])
    if distinct_subjects(*texts):
        return "neutral"
    if similarity >= cuts["related"] and max(float(forward[2]), float(backward[2])) >= cuts["contradict"]:
        return "contradiction"
    if numbers_differ(*texts):
        return "neutral"
    if min(entail_ab, entail_ba) >= cuts["entail"]:
        return "equivalent"
    if entail_ab >= cuts["entail"]:
        return "draft_refines"
    if entail_ba >= cuts["entail"]:
        return "existing_refines"
    return "uncertain" if max(entail_ab, entail_ba) >= UNCERTAIN else "neutral"


def claim_row(db: sqlite3.Connection, node_id: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = db.execute(
        f"SELECT n.id, n.canonical_key, n.current_rev, n.state, r.fields FROM nodes n JOIN node_revisions r ON r.id = n.current_rev"
        f" WHERE n.id = ? AND n.kind = 'claim' AND n.subtype != 'rule' AND n.state IN {LIVE}", (node_id,)).fetchone()
    return row


def blocked(service: Service, env: str, text: str, anchors: list[str]) -> list[tuple[str, float]]:
    db, index = service.db(env), service.vector_index(env)
    vector = service.embedder.embed([text], query=True)[0]
    owners = dict(db.execute("SELECT c.rid, n.id FROM chunks c JOIN nodes n ON n.current_rev = c.revision_id"
                             f" WHERE n.kind = 'claim' AND n.subtype != 'rule' AND n.state IN {LIVE}").fetchall())
    scored: dict[str, float] = {}
    for rid, score in index.search(vector, 200):
        if rid in owners and score >= NEAR:
            scored[owners[rid]] = max(score, scored.get(owners[rid], -1.0))
    for (node_id,) in db.execute("SELECT DISTINCT e.src FROM edges e JOIN nodes d ON d.id = e.dst WHERE e.predicate = 'about'"
                                 f" AND e.state = 'active' AND d.id IN ({','.join('?' * len(anchors))})", anchors).fetchall() if anchors else []:
        scored.setdefault(node_id, NEAR)
    return sorted(scored.items(), key=lambda pair: -pair[1])[:BLOCK]


def anchor_ids(db: sqlite3.Connection, draft: ClaimDraft) -> list[str]:
    found = []
    for reference in draft.anchors:
        try:
            found.append(str(resolve_node(db, reference)["id"]))
        except ToolError:
            continue
    return found


def statement_of(db: sqlite3.Connection, node_id: str) -> str:
    row = claim_row(db, node_id)
    return str(json.loads(row["fields"]).get("slots", {}).get("statement", "")) if row else ""


def recommend(classes: dict[str, str]) -> list[dict[str, Any]]:
    labels = set(classes.values())
    known = next((k for k, v in classes.items() if v in {"equivalent", "existing_refines"}), None)
    if known:
        return [{"op": "NOOP", "target": known}]
    if "contradiction" in labels:
        conflicts = [k for k, v in classes.items() if v == "contradiction"]
        return [{"op": "CONFLICT", "with": conflicts, "choices": ["SUPERSEDE", "CREATE (keep both, sources=[...])", "REJECT"]}]
    for label, op in (("equivalent", "NOOP"), ("existing_refines", "NOOP"), ("draft_refines", "ENHANCE")):
        target = next((k for k, v in classes.items() if v == label), None)
        if target:
            return [{"op": op, "target": target}]
    if "uncertain" in labels:
        return [{"op": "ADJUDICATE", "with": [k for k, v in classes.items() if v == "uncertain"], "choices": ["NOOP", "CREATE"]}]
    return [{"op": "CREATE"}]


def omni_propose_knowledge(service: Service, args: ProposeInput) -> dict[str, Any]:
    env = service.env_for(args.workspace_path)
    db = service.db(env)
    draft = normalized(args.draft)
    anchors = anchor_ids(db, draft)
    candidates = blocked(service, env, render(draft), anchors)[:NLI_PAIRS]
    texts = {node_id: statement_of(db, node_id) for node_id, _ in candidates}
    pairs = [(draft.statement, texts[n]) for n, _ in candidates] + [(texts[n], draft.statement) for n, _ in candidates]
    probabilities = entailment(service, pairs)
    count = len(candidates)
    cuts = thresholds(service)
    classes = {node_id: classify(probabilities[i], probabilities[count + i], (draft.statement, texts[node_id]), cuts, similarity)
               for i, (node_id, similarity) in enumerate(candidates)}
    proposal = ulid(service.clock.now())
    revisions = {n: str(row["current_rev"]) for n in classes if (row := claim_row(db, n)) is not None}
    payload = {"draft": draft.model_dump(), "candidates": revisions, "classes": classes, "session": args.session_id}
    now = service.clock.now()
    service.writer.call(env, lambda w: w.execute("INSERT INTO jobs (id, kind, payload, state, lease_until, created_at) VALUES"
                                                 " (?, 'proposal', ?, 'open', ?, ?)", (proposal, json.dumps(payload), now + PROPOSAL_MS, now)))
    return {"proposal_id": proposal, "draft": draft.model_dump(), "anchors": anchors, "recommended": recommend(classes),
            "candidates": [{"id": n, "statement": texts[n], "classification": classes[n], "similarity": round(s, 3)} for n, s in candidates],
            "classification": next((c for c in ("contradiction", "equivalent", "existing_refines", "draft_refines", "uncertain") if c in classes.values()), "neutral")}


def load_proposal(service: Service, env: str, proposal_id: str) -> dict[str, Any]:
    db = service.db(env)
    row = db.execute("SELECT payload, lease_until, state FROM jobs WHERE id = ? AND kind = 'proposal'", (proposal_id,)).fetchone()
    if row is None:
        raise ToolError("not_found", f"no proposal {proposal_id}")
    payload: dict[str, Any] = json.loads(row[0])
    if row[2] != "open" or service.clock.now() > row[1]:
        raise ToolError("stale_proposal", "the proposal expired or was already committed; propose again")
    for node_id, revision in payload["candidates"].items():
        current = claim_row(db, node_id)
        if current is None or current["current_rev"] != revision:
            raise ToolError("stale_proposal", f"candidate {node_id} changed since the proposal; propose again")
    return payload


def check_choice(payload: dict[str, Any], ops: list[Operation]) -> None:
    conflicts = {k for k, v in payload["classes"].items() if v == "contradiction"}
    if not conflicts:
        return
    resolved = any(op.op in {"SUPERSEDE", "REJECT"} and (op.target in conflicts or op.op == "REJECT") for op in ops)
    kept = any(op.op == "CREATE" and conflicts <= set(op.sources) for op in ops)
    if not (resolved or kept):
        raise ToolError("choice_required", f"the draft contradicts {sorted(conflicts)}: choose SUPERSEDE, CREATE with sources, or REJECT",
                        [{"id": c} for c in sorted(conflicts)])


def claim_draft(draft: ClaimDraft, key: str, prior: tuple[float, float], session: str, now: int) -> NodeDraft:
    text = render(draft)
    fields = {"slots": draft.model_dump(exclude={"anchors"}), "prior": list(prior), "session": session, "created": now}
    return NodeDraft(key=key, kind="claim", subtype=draft.subtype, title=draft.statement[:120], body=text, content_hash=text,
                     chunks=[text], fields=fields, prior=prior)


def event(db: sqlite3.Connection, node_id: str, session: str, verdict: str, now: int, note: str = "") -> None:
    db.execute("INSERT INTO feedback (id, retrieval_id, target_id, target_type, session_id, verdict, note, created_at)"
               " VALUES (?, NULL, ?, 'claim', ?, ?, ?, ?)", (ulid(now), node_id, session, verdict, note, now))


def anchor_edges(db: sqlite3.Connection, node_id: str, key: str, anchors: list[str], now: int) -> None:
    for anchor in anchors:
        row = db.execute("SELECT n.canonical_key, r.id, r.ast_hash FROM nodes n JOIN node_revisions r ON r.id = n.current_rev WHERE n.id = ?",
                         (anchor,)).fetchone()
        draft = EdgeDraft(src=key, dst=row[0], predicate="about", method="agent", producer="knowledge", p=0.9,
                          detail={"anchor_rev": row[1], "ast_hash": row[2]})
        add_evidence(db, draft, node_id, anchor, None, now)


def create(db: sqlite3.Connection, draft: ClaimDraft, op: Operation, context: dict[str, Any]) -> str:
    now, session = context["now"], context["session"]
    key = f"claim:{ulid(now)}"
    prior = PRIORS["user" if op.confirmed else "agent"]
    node = claim_draft(draft, key, prior, session, now)
    node_id = insert_node(db, node, None, None, None, now)
    write_revision(db, node_id, node, [Chunk(node.body, context["tokens"], context["vector"])], context["model"], context["batch"], now)
    db.execute("UPDATE nodes SET state = ? WHERE id = ?", ("active" if op.confirmed else "proposed", node_id))
    anchor_edges(db, node_id, key, context["anchors"], now)
    if op.confirmed:
        event(db, node_id, session, "confirmed", now)
    for other in op.sources:
        target = db.execute("SELECT canonical_key FROM nodes WHERE id = ?", (other,)).fetchone()
        if target:
            low, high = sorted([(node_id, key), (other, target[0])])
            add_evidence(db, EdgeDraft(src=low[1], dst=high[1], predicate="contradicts", method="nli", producer="knowledge", p=0.8),
                         low[0], high[0], None, now)
    return node_id
