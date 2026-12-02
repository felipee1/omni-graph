import asyncio
import json
import os
import re
import sys

import psutil
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from tests.conftest import ROOT, Env

STALENESS = [json.loads(line) for line in (ROOT / "bench" / "sets" / "staleness.jsonl").read_text(encoding="utf-8").splitlines()]


def seed(kind: str) -> dict:
    return next(s for s in STALENESS if s["kind"] == kind and s["anchor"].endswith("#compute_total"))


def apply_seed(env: Env, row: dict) -> str:
    claim = env.learn(row["claim"], row["anchor"])
    env.edit(row["path"], row["old"], row["new"])
    env.cli("sync", "--env", "acme")
    return claim


def test_INV03_reformat_keeps_anchored_claims_active(acme_copy: Env) -> None:
    claim = apply_seed(acme_copy, seed("reformat"))
    assert acme_copy.tool("omni_get", id=claim)["state"] in {"proposed", "active"}


def test_INV04_logic_change_makes_anchored_claims_stale(acme_copy: Env) -> None:
    claim = apply_seed(acme_copy, seed("logic"))
    assert acme_copy.tool("omni_get", id=claim)["state"] == "stale"


def test_INV12_exact_text_of_a_stored_claim_is_rank_one(acme_copy: Env) -> None:
    text = "Invoices for partner accounts are always issued in the partner's own currency."
    claim = acme_copy.learn(text, confirmed=True)
    assert acme_copy.tool("omni_search", query=text)["items"][0]["id"] == claim


async def mcp_text(env: Env, name: str, arguments: dict) -> str:
    parameters = StdioServerParameters(command=sys.executable, args=["-m", "omni.cli", "mcp"], env={**os.environ, "OMNI_HOME": str(env.home)})
    async with stdio_client(parameters) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        result = await session.call_tool(name, arguments)
        return str(result.content[0].text)


async def mcp_call(env: Env, name: str, arguments: dict) -> dict:
    return dict(json.loads(await mcp_text(env, name, arguments)))


async def idle_release(env: Env, arguments: dict) -> tuple[int, int]:
    parameters = StdioServerParameters(command=sys.executable, args=["-m", "omni.cli", "mcp"], env={**os.environ, "OMNI_HOME": str(env.home)})
    async with stdio_client(parameters) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        await session.call_tool("omni_propose_knowledge", arguments)
        daemon = psutil.Process(int(json.loads((env.home / "daemon.json").read_text(encoding="utf-8"))["pid"]))
        loaded = daemon.memory_info().rss
        await asyncio.sleep(3)
        return loaded, daemon.memory_info().rss


def test_INV13_an_idle_daemon_releases_the_nli_model(acme_copy: Env) -> None:
    config = acme_copy.home / "config.toml"
    config.write_text(config.read_text(encoding="utf-8") + "nli_idle_seconds = 1\n", encoding="utf-8")
    acme_copy.service.close()
    draft = {"statement": "Refunds are issued to the original payment method."}
    try:
        loaded, released = asyncio.run(idle_release(acme_copy, {"draft": draft, "workspace_path": str(acme_copy.repo())}))
    finally:
        acme_copy.cli("stop", check=False)
    assert loaded - released > 300 * 2**20


def test_INV13_feedback_after_brief_applies_through_a_restarted_daemon(acme_copy: Env) -> None:
    claim = acme_copy.learn("Order cancellations are refused once billing has issued the invoice.", "orders-api:app/orders.py#cancel_order")
    acme_copy.service.close()
    workspace = str(acme_copy.repo())
    try:
        brief = asyncio.run(mcp_text(acme_copy, "omni_brief", {"query": "can a paid order be cancelled", "workspace_path": workspace}))
        retrieval_id = re.search(r"retrieval_id: (\S+)", brief)
        assert retrieval_id and not brief.lstrip().startswith("{"), brief[:300]
        acme_copy.cli("stop")
        verdicts = [{"item_id": claim, "verdict": "incorrect"}]
        answer = asyncio.run(mcp_call(acme_copy, "omni_feedback", {"retrieval_id": retrieval_id.group(1), "workspace_path": workspace,
                                                                    "verdicts": verdicts}))
    finally:
        acme_copy.cli("stop", check=False)
    assert answer["result"]["changed"][0]["trust_after"]["lower_bound"] < answer["result"]["changed"][0]["trust_before"]["lower_bound"]
