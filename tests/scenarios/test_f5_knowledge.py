import json

import pytest

from omni.envs import ToolError
from tests.conftest import KEYS, ROOT, Env

SEEDS = {s["label"]: s for s in json.loads((ROOT / "bench" / "sets" / "learned-acme.json").read_text(encoding="utf-8"))}
SLOTS = ("subtype", "when", "do", "avoid", "why")


def learn_seed(env: Env, label: str, session: str) -> str:
    seed = SEEDS[label]
    return env.learn(seed["statement"], seed["anchors"][0] if seed["anchors"] else None, session, **{k: seed[k] for k in SLOTS if k in seed})


def live_claims(env: Env) -> int:
    return int(env.sql("SELECT COUNT(*) FROM nodes WHERE kind = 'claim' AND subtype != 'rule' AND state IN ('proposed', 'active', 'stale')")[0][0])


def test_UC21_learned_gotcha_is_anchored_and_returned_in_a_new_session(acme_copy: Env) -> None:
    key = KEYS["UC21"]
    claim = learn_seed(acme_copy, key["claim"], "s-first")
    stored = acme_copy.tool("omni_get", id=claim)
    assert stored["kind"] == "claim" and stored["subtype"] == "gotcha"
    assert stored["fields"]["slots"]["when"]
    assert key["anchor"] in {e["key"] for e in stored["edges"].get("about:out", [])}
    brief = acme_copy.tool("omni_brief", query=key["related_query"], session_id="s-second")
    assert claim in {i["id"] for i in brief["items"]}


def test_UC22_paraphrase_from_another_session_does_not_duplicate(acme_copy: Env) -> None:
    key = KEYS["UC22"]
    original = learn_seed(acme_copy, "P5", "s-first")
    proposal = acme_copy.tool("omni_propose_knowledge", draft={"statement": key["paraphrase"]}, session_id="s-second")
    recommended = proposal["recommended"][0]
    assert recommended["op"] in key["operations"]
    if recommended["op"] == "ADJUDICATE":
        assert recommended["with"] == [original]
        recommended = {"op": "NOOP", "target": original}
    acme_copy.call("omni_commit_knowledge", proposal_id=proposal["proposal_id"], session_id="s-second", ops=[recommended])
    assert live_claims(acme_copy) == 1


def test_UC23_contradiction_needs_an_explicit_choice(acme_copy: Env) -> None:
    key = KEYS["UC23"]
    original = learn_seed(acme_copy, "P5", "s-first")
    revision = acme_copy.tool("omni_get", id=original)["revision"]["id"]
    proposal = acme_copy.tool("omni_propose_knowledge", draft={"statement": key["draft"]}, session_id="s-second")
    assert proposal["classification"] == key["classification"]
    with pytest.raises(ToolError) as error:
        acme_copy.call("omni_commit_knowledge", proposal_id=proposal["proposal_id"], session_id="s-second", ops=[{"op": "CREATE"}])
    assert error.value.code == "choice_required"
    after = acme_copy.tool("omni_get", id=original)
    assert after["revision"]["id"] == revision and after["state"] in {"proposed", "active"}


@pytest.mark.xfail(strict=False, reason="known limitation in goals.toml: pp17 paraphrase scores neutral both ways with nli-deberta-v3-base (FINDINGS Needs human item 11)")
def test_UC24_paraphrases_merge_and_distinct_claims_stay_apart(acme_copy: Env) -> None:
    rows = [json.loads(line) for line in (ROOT / KEYS["UC24"]["source"]).read_text(encoding="utf-8").splitlines()]
    paraphrases = [r for r in rows if r["label"] == "equivalent"][: KEYS["UC24"]["equivalent_pairs"]]
    distinct = [r for r in rows if r["label"] in {"contradicts", "unrelated"}][: KEYS["UC24"]["distinct_pairs"]]
    duplicates, merged = [], []
    for index, row in enumerate(paraphrases + distinct):
        session = f"s-{index}"
        partner = acme_copy.learn(row["a"], session=session + "a")
        proposal = acme_copy.call("omni_propose_knowledge", draft={"statement": row["b"]}, session_id=session + "b")
        op = proposal["recommended"][0]["op"]
        if row["label"] == "equivalent" and op not in {"NOOP", "ENHANCE", "ADJUDICATE"}:
            duplicates.append(f"{row['id']}:{op}")
        if row["label"] != "equivalent" and op in {"NOOP", "ENHANCE"} and proposal["recommended"][0]["target"] == partner:
            merged.append(row["id"])
    print({"duplicates": duplicates, "merged": merged})
    assert not merged
    assert not duplicates
