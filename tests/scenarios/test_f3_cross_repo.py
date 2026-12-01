import re

from tests.conftest import KEYS, Env

ULID = re.compile(r"\b[0-9A-HJKMNP-TV-Z]{26}\b")


def projects(report: dict) -> set[str]:
    return set(report["known"])


def test_UC09_impact_reaches_consumers_in_other_repos(acme: Env) -> None:
    key = KEYS["UC09"]
    report = acme.tool("omni_impact", target=key["target"])
    assert set(key["must_include_projects"]) <= projects(report)
    assert not set(key["must_exclude_projects"]) & projects(report)
    listed = {d["key"] for group in report["known"].values() for d in group}
    assert {key["consumer"], key["order_view"]} <= listed
    assert all(d["path"] for group in report["known"].values() for d in group)


def test_UC10_impact_of_shared_library_lists_call_sites_in_both_services(acme: Env) -> None:
    key = KEYS["UC10"]
    report = acme.tool("omni_impact", target=key["target"])
    listed = {d["key"] for group in report["known"].values() for d in group}
    assert set(key["call_sites"]) <= listed
    assert {"orders-api", "billing-worker"} <= projects(report)


def test_UC11_dynamic_dispatch_is_reported_as_unknown_coverage(acme: Env) -> None:
    key = KEYS["UC11"]
    report = acme.tool("omni_impact", workspace="billing-worker", target=key["target"])
    assert key["dynamic_site"] in {u.get("site") for u in report["unknown_coverage"]}
    assert report["verdict"] != key["verdict_not"]


def test_UC12_contract_links_producer_and_consumer_through_env_resolved_topic(acme: Env) -> None:
    key = KEYS["UC12"]
    contract = acme.tool("omni_get", id=key["contract"])
    consumers = {e["key"] for e in contract["edges"].get("consumes:in", [])}
    producers = {e["key"] for e in contract["edges"].get("produces:in", [])}
    assert key["consumer"] in consumers and key["producer"] in producers
    assert not any(c.startswith(key["decoy_project"] + ":") for c in consumers)
    assert key["resolved_from"] in contract["body"]
    for decoy in key["decoys"]:
        decoy_consumers = {e["key"] for e in acme.tool("omni_get", id=decoy)["edges"].get("consumes:in", [])}
        assert not {key["consumer"]} & decoy_consumers
        assert not {e["key"] for e in acme.tool("omni_get", id=decoy)["edges"].get("produces:in", [])} & producers


def test_UC13_trace_returns_a_named_path_from_doc_to_consumer(acme: Env) -> None:
    key = KEYS["UC13"]
    trace = acme.tool("omni_trace", start=key["start"], end=key["end"])
    assert trace["found"] and trace["paths"]
    assert trace["start"] == key["start_key"] and trace["end"] == key["end_key"]
    titles = [n["title"] for path in trace["nodes"] for n in path]
    assert key["via_contract"].split(":", 1)[1] in titles
    assert not any(ULID.search(text) for text in trace["paths"])


def test_UC14_retry_policy_section_links_only_to_the_publisher(acme: Env) -> None:
    key = KEYS["UC14"]
    section = acme.tool("omni_get", id=key["section"])
    linked = {e["key"] for name, group in section["edges"].items() if name in {"documents:out", "mentions:out"} for e in group}
    candidates = {c["dst"] for c in acme.sql(
        "SELECT d.canonical_key AS dst FROM link_candidates c JOIN nodes s ON s.id = c.src JOIN nodes d ON d.id = c.dst WHERE s.canonical_key = ?",
        key["section"])}
    assert key["target"] in linked | candidates
    assert linked <= set(key["acceptable"])
