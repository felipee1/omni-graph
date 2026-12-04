import hashlib
import re
from collections.abc import Callable, Iterator

from tree_sitter import Node

from omni.records import EdgeDraft, NodeDraft

Counter = Callable[[str], int]
COMMENTS = {"comment", "line_comment", "block_comment", "multiline_comment"}
SYMBOL_PRIOR = (0.99, 50.0)
RAISED = re.compile(r"\b(?:raise|throw)\s+(?:new\s+)?((?:\w+\.)*[A-Z]\w*)")
MESSAGE_LINE = re.compile(r"raise|throw|panic|log|warn|error|fatal|critical|exception", re.I)
STRING = re.compile(r"[\"']([^\"'\n]*\w \w[^\"'\n]*)[\"']")
SIGNAL_CHARS = 240
LEXICAL_CHARS = 1500


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def text_of(node: Node | None) -> str:
    if node is None or node.text is None:
        return ""
    return node.text.decode("utf-8", errors="replace")


def walk(node: Node) -> Iterator[Node]:
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.children))


def structural_hash(node: Node, skip: set[int]) -> str:
    parts = []
    stack = [node]
    while stack:
        current = stack.pop()
        if current.type in COMMENTS or current.id in skip:
            continue
        if current.child_count == 0:
            parts.append(text_of(current))
        stack.extend(reversed(current.children))
    return sha("\x1f".join(parts))


def first_paragraph(text: str) -> str:
    cleaned = text.strip().strip("\"'").strip()
    return cleaned.split("\n\n")[0].strip()


def card(qualified: str, subtype: str, display: str, signature: str, doc: str, callees: list[str], source: str = "") -> str:
    lines = [f"{qualified} ({subtype}) in {display}", signature.strip()]
    if doc:
        lines.append(doc)
    simple = [c for c in dict.fromkeys(callees) if c.replace(".", "").replace("_", "").isalnum()]
    if simple:
        lines.append("calls: " + ", ".join(simple[:10]))
    raised = ", ".join(dict.fromkeys(RAISED.findall(source)))
    messages = "; ".join(dict.fromkeys(m.strip()[:100] for line in source.splitlines() if MESSAGE_LINE.search(line)
                                       for m in STRING.findall(line)))
    signals = "\n".join(x for x in (raised and "raises: " + raised, messages and "messages: " + messages) if x)
    lines.append(signals[:SIGNAL_CHARS])
    return "\n".join(line for line in lines if line)


def symbol_node(project: str, path: str, qualified: str, subtype: str, node: Node, parent: str, body: str, skip: set[int]) -> NodeDraft:
    start, end = node.start_point[0] + 1, node.end_point[0] + 1
    return NodeDraft(
        key=f"{project}:{path}#{qualified}", kind="symbol", subtype=subtype, title=qualified, parent=parent, body=body,
        span=f"{path}:L{start}-L{end}", content_hash=sha(text_of(node)), ast_hash=structural_hash(node, skip),
        chunks=[body], fields={"lines": [start, end], "path": f"{project}/{path}"}, prior=SYMBOL_PRIOR,
        lexical=text_of(node)[:LEXICAL_CHARS] if subtype in {"function", "method"} else "",
    )


def contains(parent: str, child: str) -> EdgeDraft:
    return EdgeDraft(src=parent, dst=child, predicate="contains", method="ast", producer="extract", p=1.0)
