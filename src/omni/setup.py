import importlib.util
import json
from pathlib import Path
from typing import Any

SKILL = Path(__file__).resolve().parent / "skills" / "omnigraph" / "SKILL.md"
SKILL_DIRS = {"claude": {"project": ".claude/skills", "global": ".claude/skills"},
              "antigravity": {"project": ".agents/skills", "global": ".gemini/config/skills"},
              "cursor": {"project": ".cursor/skills", "global": ".cursor/skills"}}
MCP_FILES = {"claude": {"project": ".mcp.json"}, "cursor": {"project": ".cursor/mcp.json", "global": ".cursor/mcp.json"}}
SERVER = {"command": "omni", "args": ["mcp"]}
MCP_MISSING = 'the mcp package is not installed; install it with: uv tool install "omni-graph[mcp]"'


def agents_of(value: str) -> list[str]:
    names = list(SKILL_DIRS) if value == "all" else [name.strip() for name in value.split(",") if name.strip()]
    unknown = sorted(set(names) - set(SKILL_DIRS))
    if unknown or not names:
        raise ValueError(f"unknown agent: {', '.join(unknown) or value!r}; choose claude, antigravity, cursor or all")
    return names


def install_skill(target: Path, force: bool) -> dict[str, str]:
    text = SKILL.read_text(encoding="utf-8")
    if target.exists() and target.read_text(encoding="utf-8") != text and not force:
        return {"path": str(target), "status": "kept: the file differs; pass --force to overwrite"}
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    return {"path": str(target), "status": "installed"}


def merge_server(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except ValueError:
        return {"path": str(path), "status": "skipped: not valid JSON, left unchanged"}
    servers = data.setdefault("mcpServers", {}) if isinstance(data, dict) else None
    if not isinstance(servers, dict):
        return {"path": str(path), "status": "skipped: mcpServers is not an object, left unchanged"}
    servers["omni"] = SERVER
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    return {"path": str(path), "status": "merged"}


def enable_mcp(agent: str, scope: str, base: Path) -> dict[str, Any]:
    relative = MCP_FILES[agent].get(scope) if agent in MCP_FILES else None
    if relative:
        return merge_server(base / relative)
    if agent == "claude":
        return {"command": "claude mcp add omni -- omni mcp"}
    return {"snippet": {"mcpServers": {"omni": SERVER}}, "status": "printed: add it in Antigravity's raw MCP config"}


def setup(agent: str, scope: str | None, path: Path | None, mcp: bool, force: bool) -> dict[str, Any]:
    scope = scope or ("project" if path else "global")
    base = (path or Path.cwd()).resolve() if scope == "project" else Path.home()
    names = agents_of(agent)
    skills = [{"agent": name, **install_skill(base / SKILL_DIRS[name][scope] / "omnigraph" / "SKILL.md", force)} for name in names]
    result: dict[str, Any] = {"scope": scope, "skills": skills, "mcp_enabled": mcp}
    if mcp:
        result["mcp"] = [{"agent": name, **enable_mcp(name, scope, base)} for name in names]
        if importlib.util.find_spec("mcp") is None:
            result["warning"] = MCP_MISSING
    result["next"] = ["omni init", "omni add <repo> --env <name>", "restart the agent so it loads the omnigraph skill"]
    return result
