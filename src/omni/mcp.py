import asyncio
from pathlib import Path
from typing import Any

import mcp.types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from omni.client import SESSION, call_daemon, tool_text
from omni.schemas import tool_schemas


def build_server(home: Path) -> Server[Any]:
    async def list_tools(_context: Any, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        tools = [types.Tool(name=s["name"], description=s["description"], input_schema=s["inputSchema"]) for s in tool_schemas()]
        return types.ListToolsResult(tools=tools)

    async def call_tool(_context: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        payload = {"tool": params.name, "arguments": params.arguments or {}, "session": SESSION}
        body = await asyncio.to_thread(call_daemon, home, "/call", payload)
        return types.CallToolResult(content=[types.TextContent(type="text", text=tool_text(params.name, body))], is_error="error" in body)

    return Server("omni-graph", on_list_tools=list_tools, on_call_tool=call_tool)


def run_proxy(home: Path) -> None:
    server = build_server(home)

    async def main() -> None:
        async with stdio_server() as (reader, writer):
            await server.run(reader, writer, server.create_initialization_options())

    asyncio.run(main())
