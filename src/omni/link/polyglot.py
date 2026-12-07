import re
from typing import Any

from omni.link.mentions import LITERAL, VERBS, Mention, http_method, normal_route, resolve_expression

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
                  r"|(\w+)Client\.(?:connect|new)$|(\w+)Stub$|^(\w+Service)Client$")
RECEIVER = re.compile(r"[\w.]+")
TYPED = re.compile(r"(\w+?)(?:Blocking|Future|Coroutine|Async)?(?:Client|Stub)$")
NOISE = re.compile(r"service|svc|client|stub|grpc|_")
PRODUCE_CALL = re.compile(r"(?:^|\.)(?:send|produce|produceasync|sendmessages?)$|futurerecord\.to$|producerrecord$", re.IGNORECASE)
CONSUME_CALL = re.compile(r"(?:^|\.)(?:subscribe|subscribetopics|consumepartition)$", re.IGNORECASE)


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
    calls = [(name, c) for name, s in symbols.items() for c in s.get("calls", [])]
    stubs = sorted({next(g for g in m.groups() if g) for c in [c for _, c in calls] + refs.get("module_calls", []) if (m := STUB.search(c["callee"]))})
    for name, call in calls:
        head, _, method = call["callee"].rpartition(".")
        if not head or not RECEIVER.fullmatch(head) or head.split(".")[0] in refs.get("imports", {}) or STUB.search(call["callee"]):
            continue
        service = stub_service(head.rsplit(".", 1)[-1], stubs, refs.get("assigns", {}))
        if service:
            found.append(Mention("consumer", "grpc", f"{project}:{locator}#{name}", unit, project, f"{service}/{method}"))
    return found


def stub_service(receiver: str, stubs: list[str], assigns: dict[str, str]) -> str | None:
    typed = TYPED.match(assigns.get(receiver, ""))
    if typed:
        return typed.group(1)
    own = NOISE.sub("", receiver.lower())
    hits = [s for s in stubs if NOISE.sub("", s.lower()) == own] or [s for s in stubs if own and NOISE.sub("", s.lower()) in own]
    return hits[0] if len(hits) == 1 else stubs[0] if len(stubs) == 1 else None


def kafka_mentions(unit: str, locator: str, project: str, refs: dict[str, Any], values: dict[str, tuple[str, str]]) -> list[Mention]:
    found: list[Mention] = []
    for name, symbol in refs.get("symbols", {}).items():
        consume = [c for c in symbol.get("calls", []) if CONSUME_CALL.search(c["callee"])]
        produce = [c for c in symbol.get("calls", []) if PRODUCE_CALL.search(c["callee"])]
        listens = any("KafkaListener" in d for d in symbol.get("decorators", []))
        side = "consumer" if consume or listens else "provider" if produce or symbol.get("topics") else ""
        expressions = symbol.get("topics", []) + [c["args"][0] for c in consume + produce if c["args"]]
        topics = dict.fromkeys(t for e in expressions if (t := topic_of(e, values)))
        found += [Mention(side, "kafka", f"{project}:{locator}#{name}", unit, project, topic, source=source) for topic, source in topics if side]
    return found


def topic_of(expression: str, values: dict[str, tuple[str, str]]) -> tuple[str, str] | None:
    literal = re.search(r"\"([\w.-]+)\"", expression)
    if literal:
        return literal.group(1), ""
    return next((r for token in re.findall(r"[\w.]+", expression) if (r := resolve_expression(token, values))), None)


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
