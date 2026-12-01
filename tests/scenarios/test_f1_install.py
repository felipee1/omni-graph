import asyncio
import json
import os
import re
import sys
from typing import Any

import jsonschema
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from tests.conftest import KEYS, ROOT, Env

CALL = re.compile(r"^(omni_\w+) (\{.*\})$")


def skill_calls() -> list[tuple[str, dict[str, Any]]]:
    calls = []
    for path in sorted((ROOT / "src" / "omni" / "skills").glob("*.md")):
        for line in path.read_text(encoding="utf-8").splitlines():
            match = CALL.match(line.strip())
            if match:
                calls.append((match.group(1), json.loads(match.group(2))))
    return calls


async def through_mcp(env: Env) -> tuple[list[Any], str]:
    parameters = StdioServerParameters(command=sys.executable, args=["-m", "omni.cli", "mcp"], env={**os.environ, "OMNI_HOME": str(env.home)})
    async with stdio_client(parameters) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        tools = (await session.list_tools()).tools
        result = await session.call_tool("omni_search", {"query": "round_cents", "workspace_path": str(env.repo("orders-api"))})
        text = result.content[0].text
        return tools, text


def test_UC02_mcp_lists_eleven_tools_and_skill_calls_validate(acme_copy: Env) -> None:
    try:
        tools, answer = asyncio.run(through_mcp(acme_copy))
    finally:
        acme_copy.cli("stop", check=False)
    names = [t.name for t in tools]
    assert sorted(names) == sorted(KEYS["UC02"]["tools"])
    assert len(names) == KEYS["UC02"]["tool_count"]
    schemas = {t.name: t.input_schema for t in tools}
    calls = skill_calls()
    assert {name for name, _ in calls} >= {"omni_brief", "omni_get", "omni_feedback", "omni_review_queue"}
    for name, arguments in calls:
        jsonschema.validate(arguments, schemas[name])
    assert "acme_common/money.py#round_cents" in answer
