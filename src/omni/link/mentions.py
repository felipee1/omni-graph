import json
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any

VERBS = ("GET", "POST", "PUT", "PATCH", "DELETE")
ROUTE_DECORATOR = re.compile(r"^[\w.]*\.(get|post|put|patch|delete)\(\s*[\"'](/[^\"']*)[\"']", re.IGNORECASE)
FLASK_ROUTE = re.compile(r"route\(\s*[\"'](/[^\"']*)[\"'](?:.*methods=\[\s*[\"'](\w+))?", re.IGNORECASE)
TEMPLATE_URL = re.compile(r"^[`f]?[\"'`]?\$?\{([\w.]+)\}(/[^\"'`?]*)")
ENV_KEY = re.compile(r"(?:environ(?:\.get)?\s*[\[(]\s*|getenv\(\s*)[\"'](\w+)[\"']")
LITERAL = re.compile(r"^[\"']([^\"']+)[\"']$")
PARAM = re.compile(r"\{[^}]*\}|\$\{[^}]*\}|:\w+")
PRODUCER_WORDS = ("publish", "produce", "emit", "send")


@dataclass
class Mention:
    side: str
    family: str
    symbol: str
    unit: str
    project: str
    value: str
    method: str = ""
    base_host: str = ""
    source: str = ""
    keys_read: list[str] = field(default_factory=list)


def normal_route(path: str) -> str:
    return PARAM.sub("{}", path.split("?")[0]).rstrip("/") or "/"


def project_values(db: sqlite3.Connection) -> dict[str, dict[str, tuple[str, str]]]:
    values: dict[str, dict[str, tuple[str, str]]] = {}
    rows = db.execute("SELECT p.name, u.locator, u.refs FROM extraction_units u JOIN projects p ON p.id = u.project_id"
                      " WHERE u.state = 'active' AND u.role = 'config'")
    for project, locator, refs in rows:
        for key, value in json.loads(refs).get("values", {}).items():
            values.setdefault(project, {})[key] = (value, f"{project}/{locator}")
    code = db.execute("SELECT p.name, u.locator, u.refs FROM extraction_units u JOIN projects p ON p.id = u.project_id"
                      " WHERE u.state = 'active' AND u.role = 'code' AND u.refs LIKE '%\"constants\": {\"%'")
    for project, locator, refs in code.fetchall():
        own = values.setdefault(project, {})
        for name, (env, default) in json.loads(refs).get("constants", {}).items():
            value = own[env][0] if env in own else default
            if value and name not in own:
                own[name] = (value, f"{project}/{locator}")
    return values


def lookup(values: dict[str, tuple[str, str]], name: str, topical: bool) -> tuple[str, str] | None:
    wanted = name.lower()
    for key, found in values.items():
        lowered = key.lower()
        if (lowered == wanted or lowered.endswith("." + wanted)) and (not topical or "topic" in lowered):
            return found
    return None


def resolve_expression(expression: str, values: dict[str, tuple[str, str]], topical: bool = True) -> tuple[str, str] | None:
    expression = expression.strip()
    env = ENV_KEY.search(expression)
    if env:
        return lookup(values, env.group(1), topical)
    call = re.match(r"^\w+\(\s*[\"'](\w+)[\"']\s*\)$", expression)
    if call:
        return lookup(values, call.group(1), topical)
    name = re.match(r"^[\w.]+$", expression)
    if name:
        return lookup(values, expression.rsplit(".", 1)[-1], topical)
    return None


def nested_arguments(call: dict[str, Any]) -> list[str]:
    found = []
    for argument in call["args"]:
        found.append(argument)
        found += re.findall(r"[\w.]+\(\s*[\"'][\w.]+[\"']\s*\)", argument)
        found += [part.strip() for part in re.split(r"[(),\[\]]", argument) if part.strip()]
    return found


def http_providers(symbol: dict[str, Any]) -> list[tuple[str, str]]:
    routes = []
    for decorator in symbol.get("decorators", []):
        match = ROUTE_DECORATOR.match(decorator)
        if match:
            routes.append((match.group(1).upper(), normal_route(match.group(2))))
            continue
        flask = FLASK_ROUTE.search(decorator)
        if flask:
            routes.append(((flask.group(2) or "GET").upper(), normal_route(flask.group(1))))
    return routes


def http_method(call: dict[str, Any]) -> str:
    for argument in call["args"]:
        literal = LITERAL.match(argument.strip())
        if literal and literal.group(1).upper() in VERBS:
            return literal.group(1).upper()
        method = re.search(r"method:\s*[\"'](\w+)", argument)
        if method:
            return method.group(1).upper()
    last = call["callee"].rsplit(".", 1)[-1].upper()
    return last if last in VERBS else "GET"


def http_clients(symbol: dict[str, Any]) -> list[tuple[str, str, str]]:
    found = []
    for call in symbol.get("calls", []):
        for argument in call["args"]:
            match = TEMPLATE_URL.match(argument.strip())
            if match:
                found.append((http_method(call), normal_route(match.group(2)), match.group(1)))
    return found


def kafka_topics(symbol: dict[str, Any], values: dict[str, tuple[str, str]]) -> list[tuple[str, str]]:
    found = []
    for call in symbol.get("calls", []):
        for argument in nested_arguments(call):
            resolved = resolve_expression(argument, values)
            if resolved:
                found.append(resolved)
    return list(dict.fromkeys(found))


def registry_topics(entries: dict[str, str], values: dict[str, tuple[str, str]]) -> list[tuple[str, str, str]]:
    found = []
    for key, handler in entries.items():
        resolved = resolve_expression(key, values)
        if resolved:
            found.append((resolved[0], resolved[1], handler))
    return found
