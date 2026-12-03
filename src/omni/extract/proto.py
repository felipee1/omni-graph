import re

from omni.extract.common import Counter, contains, sha
from omni.extract.configs import file_node, line_of
from omni.extract.markdown import chunk
from omni.records import Extraction, NodeDraft

COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
PACKAGE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.M)
BLOCK = re.compile(r"\b(service|message)\s+(\w+)\s*\{")
RPC = re.compile(r"\brpc\s+(\w+)\s*\(\s*(?:stream\s+)?([\w.]+)\s*\)\s*returns\s*\(\s*(?:stream\s+)?([\w.]+)\s*\)")
FIELD = re.compile(r"^\s*(?:repeated\s+|optional\s+)?[\w.<>, ]+?\s+(\w+)\s*=\s*\d+", re.M)


def blocks(text: str) -> list[tuple[str, str, str]]:
    found = []
    for match in BLOCK.finditer(text):
        depth, end = 1, match.end()
        while depth and end < len(text):
            depth += {"{": 1, "}": -1}.get(text[end], 0)
            end += 1
        found.append((match.group(1), match.group(2), text[match.end():end - 1]))
    return found


def section(project: str, path: str, display: str, text: str, title: str, body: str, count: Counter) -> NodeDraft:
    first = line_of(text, title.rsplit(".", 1)[-1].split("/")[-1])
    return NodeDraft(key=f"{project}:{path}#{title}", kind="section", title=title, parent=f"{project}:{path}", body=body,
                     content_hash=sha(body), chunks=chunk(display, body, count), span=f"{display}:L{first}-L{first}",
                     fields={"lines": [first, first], "path": display}, prior=(0.9, 10.0))


def extract_proto(project: str, path: str, display: str, text: str, count: Counter) -> Extraction:
    out = Extraction(nodes=[file_node(project, path, display, text, count)], refs={"language": "proto", "operations": []})
    out.nodes[0].searchable = False
    bare = COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)
    declared = PACKAGE.search(bare)
    package = declared.group(1) if declared else ""
    found = blocks(bare)
    fields = {name: FIELD.findall(body) for kind, name, body in found if kind == "message"}
    for kind, name, body in found:
        if kind == "message":
            node = section(project, path, display, text, name, f"message {name}\nfields: {', '.join(fields[name])}", count)
            out.nodes.append(node)
            out.edges.append(contains(out.nodes[0].key, node.key))
            continue
        for method, request, response in RPC.findall(body):
            service = f"{package}.{name}" if package else name
            lines = [f"rpc {service}/{method}({request}) returns ({response})",
                     f"request: {', '.join(fields.get(request.rsplit('.', 1)[-1], []))}",
                     f"response: {', '.join(fields.get(response.rsplit('.', 1)[-1], []))}"]
            node = section(project, path, display, text, f"{name}.{method}", "\n".join(lines), count)
            out.nodes.append(node)
            out.edges.append(contains(out.nodes[0].key, node.key))
            out.refs["operations"].append({"contract": f"grpc:{service}/{method}", "section": node.key})
    return out
