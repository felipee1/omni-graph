import json
import sqlite3
import time

import jsonschema

from tests.conftest import Env
from tests.scenarios.test_f1_install import skill_calls


def test_INV14_ontology_is_complete_and_skill_calls_validate(acme: Env) -> None:
    report = acme.cli("doctor", "--env", "acme")
    assert not [f for f in report["findings"] if "predicate" in f]
    schemas = {s["name"]: s["inputSchema"] for s in acme.cli("tools")["tools"]}
    assert len(schemas) == 11
    for name, arguments in skill_calls():
        jsonschema.validate(arguments, schemas[name])


def test_INV18_a_thousand_briefs_never_rebuild_the_vector_matrix(acme_copy: Env) -> None:
    first = acme_copy.tool("omni_brief", query="how is the order total computed")
    queries = ["round_cents", "who consumes order created events", "health check endpoint", "how are invoices created in billing"]
    last = first
    for index in range(999):
        last = acme_copy.call("omni_brief", query=queries[index % 4])
    assert last["index"] == first["index"]
    assert first["index"]["builds"] == 1
    acme_copy.service.close()
    assert acme_copy.sql("SELECT COUNT(*) FROM retrievals")[0][0] == 1000


def test_INV22_brief_returns_while_ingestion_holds_the_writer_lock(acme_copy: Env) -> None:
    acme_copy.tool("omni_brief", query="how is the order total computed")
    holder = sqlite3.connect(acme_copy.db_file(), isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    holder.execute("UPDATE meta SET value = value WHERE key = 'vector_epoch'")
    try:
        started = time.perf_counter()
        brief = acme_copy.tool("omni_brief", query="who consumes order created events")
        elapsed = time.perf_counter() - started
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert brief["items"]
    assert elapsed <= 0.25, json.dumps({"seconds": elapsed})
