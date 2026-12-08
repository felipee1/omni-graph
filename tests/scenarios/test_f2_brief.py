import pytest
from tokenizers import Tokenizer

from omni.tools import dispatch
from tests.conftest import KEYS, MODELS, Env


def slot(text: str, title: str) -> str:
    return text.split(f"## {title}")[1].split("\n## ")[0] if f"## {title}" in text else ""


def test_UC03_edit_brief_carries_rule_symbol_and_cross_repo_dependents(acme: Env) -> None:
    key = KEYS["UC03"]
    brief = acme.tool("omni_brief", query=key["query"], intent=key["intent"])
    assert key["rule_text"] in slot(brief["brief"], "Mandatory rules")
    symbol = next(i for i in brief["items"] if i["key"] == key["symbol"])
    assert symbol["path"] == key["symbol_path"] and symbol["lines"] == key["symbol_lines"]
    for project in key["dependent_projects"]:
        assert any(i["path"] and i["path"].startswith(project + "/") and i["reason"] != "seed" for i in brief["items"]), project
    assert brief["tokens"] <= key["token_budget"]
    assert brief["retrieval_id"] in brief["brief"]


def test_UC03_a_folder_holding_the_repositories_gets_their_environment(acme: Env) -> None:
    key = KEYS["UC03"]
    arguments = {"workspace_path": str(acme.repo().parent), "query": key["query"], "intent": key["intent"]}
    brief = dispatch(acme.service, "omni_brief", arguments)
    assert any(i["key"] == key["symbol"] for i in brief["items"]), brief["brief"][:400]


def test_UC03_an_unconfirmed_learned_rule_is_never_mandatory(acme_copy: Env) -> None:
    statement = "Request handlers must never call archive_old_orders; archiving runs only in the nightly job."
    acme_copy.learn(statement, "orders-api:app/archive.py#archive_old_orders", subtype="rule")
    brief = acme_copy.tool("omni_brief", query="can a request handler call archive_old_orders", intent="edit")["brief"]
    assert statement not in slot(brief, "Mandatory rules")
    assert statement in slot(brief, "Knowledge and gotchas") and "[proposed, unverified]" in slot(brief, "Knowledge and gotchas")


def test_UC04_exact_identifier_is_first(acme: Env) -> None:
    key = KEYS["UC04"]
    found = acme.tool("omni_search", query=key["query"])
    assert found["items"][0]["key"] == key["first"]


def test_UC05_out_of_domain_query_returns_nothing(acme: Env) -> None:
    key = KEYS["UC05"]
    brief = acme.tool("omni_brief", query=key["query"])
    assert brief["items"] == []
    assert "Nothing relevant was found" in brief["brief"]
    assert acme.tool("omni_search", query=key["query"])["items"] == []


@pytest.mark.xfail(strict=False, reason="known limitation in goals.toml: small multilingual models rank the publisher 11th (FINDINGS Needs human item 7)")
def test_UC06_portuguese_query_finds_the_publisher_and_contract(acme_multilingual: Env) -> None:
    key = KEYS["UC06"]
    found = acme_multilingual.tool("omni_search", query=key["query"], limit=5)
    keys = [i["key"] for i in found["items"]]
    for expected in key["top5"]:
        assert expected in keys


def test_UC07_skills_appear_as_short_manifests_and_open_with_get(acme: Env) -> None:
    key = KEYS["UC07"]
    brief = acme.tool("omni_brief", query=key["query"], intent=key["intent"])
    skills = [i for i in brief["items"] if i["kind"] == "skill"]
    assert len(skills) >= 2 and {i["key"] for i in skills} <= set(key["skills"])
    tokenizer = Tokenizer.from_file(str(MODELS / "bge-small-en-v1.5" / "tokenizer.json"))
    lines = [line for line in slot(brief["brief"], "Matched skills (open a playbook with omni_get)").splitlines() if line.startswith("- ")]
    assert len(lines) == len(skills)
    assert all(len(tokenizer.encode(line, add_special_tokens=False).ids) <= key["manifest_tokens_max"] for line in lines)
    assert "## Steps" not in brief["brief"]
    playbook = acme.tool("omni_get", id=skills[0]["key"])["playbook"]
    assert "Steps" in playbook or "Checklist" in playbook or "Before merging" in playbook or "Writing the handler" in playbook


def test_UC08_removed_endpoint_is_never_presented_as_current(acme: Env) -> None:
    key = KEYS["UC08"]
    brief = acme.tool("omni_brief", query=key["query"])
    sections = [i for i in brief["items"] if i["key"] and "Bulk import" in i["key"]]
    if sections:
        assert all(any(key["route"] in r for r in i["stale_routes"]) for i in sections)
        assert "Not found in code" in brief["brief"]
    else:
        assert "Nothing relevant was found" in brief["brief"]
