import re
from typing import Any

from omni.link.mentions import LITERAL, VERBS, Mention, http_method, normal_route

GENERIC = {"go", "java", "kotlin", "csharp", "cpp", "rust"}
VERB = re.compile(r"(get|post|put|patch|delete)", re.IGNORECASE)
ANNOTATED = [re.compile(r"^@?(Get|Post|Put|Patch|Delete)Mapping\b(?:\(\s*(?:value\s*=\s*|path\s*=\s*)?\"([^\"]*)\")?"),
             re.compile(r"^\[?Http(Get|Post|Put|Patch|Delete)\b(?:\(\s*\"([^\"]*)\")?"),
             re.compile(r"^#\[(get|post|put|patch|delete)\(\s*\"([^\"]*)\"")]
PREFIX = re.compile(r"^(?:@RequestMapping|\[Route)\(\s*(?:value\s*=\s*|path\s*=\s*)?\"([^\"]*)\"")
REGISTER = {"HandleFunc", "Handle", "route", *VERBS, *(v.title() for v in VERBS), *(v.lower() for v in VERBS)}
LISTED = re.compile(r"^(GET|POST|PUT|PATCH|DELETE)\s+(/\S*)$")
CLIENT_URLS = [re.compile(r"^([\w.]+)\s*\+\s*\"(/[^\"?]*)"), re.compile(r"^\$\"\{([\w.]+)\}(/[^\"?]*)"),
               re.compile(r"^\"\$\{?(\w+)\}?(/[^\"?]*)")]
SERVER = re.compile(r"Unimplemented(\w+)Server$|(\w+)Grpc(?:Kt)?\.\w*ImplBase$|(\w+)\.\3Base$|(\w+)\.Service$|(\w+)Servicer$|\w+_server\.(\w+)$")
STUB = re.compile(r"New(\w+)Client$|(\w+)Grpc\.new\w*Stub$|(\w+)GrpcKt\.\w*CoroutineStub$|(\w+)\.\4Client$|(\w+)\.NewStub$"
                  r"|(\w+)Client\.(?:connect|new)$|(\w+)Stub$")
RECEIVER = re.compile(r"(?:this\.|self\.)?\w+")


def joined(*parts: str) -> str:
    return normal_route("/" + "/".join(p.strip("/") for p in parts if p.strip("/")))


def annotated_routes(symbol: dict[str, Any], owner: dict[str, Any]) -> list[tuple[str, str]]:
    prefix = next((m.group(1) for d in owner.get("decorators", []) if (m := PREFIX.match(d))), "")
    found = []
    for decorator in symbol.get("decorators", []):
        for pattern in ANNOTATED:
            match = pattern.match(decorator)
            if match:
                found.append((match.group(1).upper(), joined(prefix, match.group(2) or "")))
    return found


def registered_routes(symbol: dict[str, Any]) -> list[tuple[str, str]]:
    found = []
    for call in symbol.get("calls", []):
        last, args = call["callee"].rsplit(".", 1)[-1], call["args"]
        literal = LITERAL.match(args[0].strip()) if args else None
        if last not in REGISTER or literal is None or (len(args) < 2 and "." in call["callee"]):
            continue
        listed = LISTED.match(literal.group(1))
        method, path = listed.groups() if listed else ("", literal.group(1))
        verb = VERB.fullmatch(last) or (VERB.match(args[1].strip()) if len(args) > 1 else None)
        if path.startswith("/"):
            found.append((method or (verb.group(1).upper() if verb else "GET"), normal_route(path)))
    return found


def http_clients(symbol: dict[str, Any]) -> list[tuple[str, str, str]]:
    found = []
    for call in symbol.get("calls", []):
        verb = VERB.match(call["callee"].rsplit(".", 1)[-1])
        for argument in call["args"]:
            match = next((m for pattern in CLIENT_URLS if (m := pattern.match(argument.strip()))), None)
            if match:
                found.append((verb.group(1).upper() if verb else http_method(call), normal_route(match.group(2)), match.group(1)))
    return found


def http_mentions(unit: str, locator: str, project: str, refs: dict[str, Any]) -> list[Mention]:
    found: list[Mention] = []
    symbols = refs.get("symbols", {})
    for name, symbol in symbols.items():
        key = f"{project}:{locator}#{name}"
        routes = annotated_routes(symbol, symbols.get(symbol.get("class", ""), {})) + registered_routes(symbol)
        found += [Mention("provider", "http", key, unit, project, route, method) for method, route in dict.fromkeys(routes)]
        found += [Mention("consumer", "http", key, unit, project, route, method) for method, route, _ in http_clients(symbol)]
    return found


def grpc_mentions(unit: str, locator: str, project: str, refs: dict[str, Any]) -> list[Mention]:
    symbols = refs.get("symbols", {})
    bases = {name: symbol.get("bases", []) for name, symbol in symbols.items()} | refs.get("impls", {})
    services = {name: next(g for g in m.groups() if g) for name, found in bases.items() for base in found if (m := SERVER.search(base))}
    found = [Mention("provider", "grpc", f"{project}:{locator}#{name}", unit, project, f"{services[s['class']]}/{name.rsplit('.', 1)[-1]}")
             for name, s in symbols.items() if s.get("class") in services and "." in name]
    stubs = sorted({next(g for g in m.groups() if g) for s in symbols.values() for c in s.get("calls", []) if (m := STUB.search(c["callee"]))})
    for service in stubs:
        for name, symbol in symbols.items():
            for call in symbol.get("calls", []):
                head, _, method = call["callee"].rpartition(".")
                if head and RECEIVER.fullmatch(head) and not STUB.search(call["callee"]):
                    found.append(Mention("consumer", "grpc", f"{project}:{locator}#{name}", unit, project, f"{service}/{method}"))
    return found


def grpc_key(value: str) -> str:
    service, _, method = value.partition("/")
    return f"{service.rsplit('.', 1)[-1]}/{re.sub(r'async$', '', method.lower().replace('_', ''))}".lower()


def canonical_grpc(mentions: list[Mention], spec_keys: set[str]) -> list[Mention]:
    specs = {grpc_key(k[5:]): k[5:] for k in spec_keys if k.startswith("grpc:")}
    providers = {grpc_key(m.value): m.value for m in mentions if m.family == "grpc" and m.side == "provider"}
    consumers = {grpc_key(m.value) for m in mentions if m.family == "grpc" and m.side == "consumer"}
    kept = []
    for mention in mentions:
        if mention.family == "grpc":
            normal = grpc_key(mention.value)
            if normal not in specs and normal not in (consumers if mention.side == "provider" else providers):
                continue
            mention.value = specs.get(normal) or providers.get(normal, mention.value)
        kept.append(mention)
    return kept
