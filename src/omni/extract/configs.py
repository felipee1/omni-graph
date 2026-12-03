import json
import re
import tomllib
from typing import Any

import yaml

from omni.extract.common import Counter, contains, sha
from omni.extract.markdown import chunk
from omni.records import Extraction, NodeDraft

METHODS = {"get", "post", "put", "patch", "delete"}
PARAM = re.compile(r"\{[^}]*\}")


def env_values(text: str) -> dict[str, str]:
    found = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() and not key.lstrip().startswith("#"):
            found[key.strip()] = value.strip().strip("'\"")
    return found


def yaml_values(text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    stack: list[tuple[int, str]] = []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#") or ":" not in line:
            continue
        indent = len(line) - len(line.lstrip())
        key, _, value = line.strip().partition(":")
        stack = [s for s in stack if s[0] < indent] + [(indent, key.strip())]
        if value.strip():
            found[".".join(s[1] for s in stack)] = value.strip().strip("'\"")
    return found


def flatten(value: Any, prefix: str = "") -> dict[str, str]:
    if isinstance(value, dict):
        out: dict[str, str] = {}
        for key, inner in value.items():
            out |= flatten(inner, f"{prefix}.{key}" if prefix else str(key))
        return out
    return {prefix: json.dumps(value) if isinstance(value, list) else str(value)}


def manifest(name: str, text: str) -> dict[str, Any]:
    try:
        data = tomllib.loads(text) if name.endswith(".toml") else json.loads(text)
    except ValueError:
        return {}
    project = data.get("project", data) if isinstance(data, dict) else {}
    deps = project.get("dependencies", {}) if isinstance(project, dict) else {}
    names = list(deps) if isinstance(deps, dict) else [re.split(r"[<>=!~ \[;]", d)[0] for d in deps]
    return {"package": project.get("name", ""), "dependencies": names}


def file_node(project: str, path: str, display: str, text: str, count: Counter) -> NodeDraft:
    return NodeDraft(key=f"{project}:{path}", kind="file", title=path, body=text[:4000], content_hash=sha(text),
                     chunks=chunk(display, text[:6000], count), fields={"lines": [1, max(1, len(text.splitlines()))], "path": display},
                     span=f"{display}:L1-L{max(1, len(text.splitlines()))}", prior=(0.9, 10.0))


def schema_fields(spec: dict[str, Any], schema: Any, depth: int = 0) -> list[str]:
    if not isinstance(schema, dict) or depth > 4:
        return []
    if "$ref" in schema:
        target: Any = spec
        for part in str(schema["$ref"]).lstrip("#/").split("/"):
            target = target.get(part, {}) if isinstance(target, dict) else {}
        return schema_fields(spec, target, depth + 1)
    if schema.get("type") == "array":
        return schema_fields(spec, schema.get("items"), depth + 1)
    return [f"{k}: {v.get('type', 'object') if isinstance(v, dict) else v}" for k, v in schema.get("properties", {}).items()]


def operation_text(spec: dict[str, Any], method: str, route: str, op: dict[str, Any]) -> tuple[str, list[str]]:
    body = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
    request = schema_fields(spec, body)
    responses = []
    for status, answer in op.get("responses", {}).items():
        schema = answer.get("content", {}).get("application/json", {}).get("schema")
        responses.append(f"{status} {answer.get('description', '')}: {', '.join(schema_fields(spec, schema))}".strip())
    lines = [f"{method.upper()} {route}", op.get("summary", ""), f"operationId: {op.get('operationId', '')}"]
    lines += [f"request: {', '.join(request)}"] if request else []
    return "\n".join(lines + [f"response {r}" for r in responses]), [f.split(":")[0] for f in request]


def line_of(text: str, needle: str) -> int:
    position = text.find(needle)
    return text.count("\n", 0, position) + 1 if position >= 0 else 1


def extract_openapi(project: str, path: str, display: str, text: str, spec: dict[str, Any], count: Counter) -> Extraction:
    out = Extraction(nodes=[file_node(project, path, display, text, count)], refs={"language": "openapi", "operations": []})
    out.nodes[0].searchable = False
    for route, operations in spec.get("paths", {}).items():
        for method, op in operations.items():
            if method not in METHODS:
                continue
            body, fields = operation_text(spec, method, route, op)
            first = line_of(text, f'"{route}"' if f'"{route}"' in text else f"{route}:")
            key = f"{project}:{path}#{method.upper()} {route}"
            out.nodes.append(NodeDraft(key=key, kind="section", title=f"{method.upper()} {route}", parent=out.nodes[0].key,
                                       body=body, content_hash=sha(body), chunks=chunk(display, body, count), span=f"{display}:L{first}-L{first}",
                                       fields={"lines": [first, first], "path": display}, prior=(0.9, 10.0)))
            out.edges.append(contains(out.nodes[0].key, key))
            out.refs["operations"].append({"method": method.upper(), "route": PARAM.sub("{}", route), "operation_id": op.get("operationId", ""),
                                           "section": key, "request_fields": fields})
    return out


def openapi_of(name: str, text: str) -> dict[str, Any] | None:
    try:
        data = json.loads(text) if name.endswith(".json") else yaml.safe_load(text) if name.endswith((".yml", ".yaml")) and "openapi" in text else None
    except (ValueError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) and "openapi" in data else None


def extract_config(project: str, path: str, display: str, text: str, count: Counter) -> Extraction:
    name = path.rsplit("/", 1)[-1]
    spec = openapi_of(name, text)
    if spec is not None:
        return extract_openapi(project, path, display, text, spec, count)
    values = env_values(text) if name.startswith(".env") else yaml_values(text) if name.endswith((".yml", ".yaml")) else {}
    refs: dict[str, Any] = {"language": "config", "values": values}
    if name in {"pyproject.toml", "package.json"}:
        refs["manifest"] = manifest(name, text)
    return Extraction(nodes=[file_node(project, path, display, text, count)], refs=refs)

