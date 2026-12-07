from typing import Any

import tree_sitter_python
from tree_sitter import Language, Node, Parser

from omni.extract.common import card, contains, first_paragraph, sha, symbol_node, text_of, walk
from omni.records import Extraction, NodeDraft

PARSER = Parser(Language(tree_sitter_python.language()))
DEFINITIONS = {"function_definition", "class_definition"}


def docstring(block: Node | None) -> tuple[str, set[int]]:
    if block is None or not block.named_children:
        return "", set()
    first = block.named_children[0]
    if first.type == "expression_statement" and first.named_children and first.named_children[0].type == "string":
        return first_paragraph(text_of(first.named_children[0]).strip('"\'')), {first.id}
    return "", set()


def call_record(node: Node) -> dict[str, Any]:
    function = node.child_by_field_name("function")
    arguments = node.child_by_field_name("arguments")
    args = [text_of(a)[:120] for a in arguments.named_children] if arguments else []
    record: dict[str, Any] = {"callee": text_of(function), "line": node.start_point[0] + 1, "args": args}
    if function is not None and function.type == "subscript":
        record["dynamic"] = "subscript"
        record["registry"] = text_of(function.child_by_field_name("value"))
    elif text_of(function) == "getattr" and len(args) > 1 and not args[1].startswith(("'", '"')):
        record["dynamic"] = "getattr"
        record["pattern"] = args[1]
    return record


def calls_in(node: Node) -> list[dict[str, Any]]:
    return [call_record(n) for n in walk(node) if n.type == "call"]


def local_assignments(node: Node | None) -> dict[str, str]:
    found = {}
    for item in walk(node) if node is not None else []:
        if item.type == "assignment":
            left, right = item.child_by_field_name("left"), item.child_by_field_name("right")
            if left is not None and right is not None and left.type == "identifier":
                found[text_of(left)] = text_of(right)[:200]
    return found


def keys_read(node: Node | None) -> list[str]:
    found = []
    for item in walk(node) if node is not None else []:
        if item.type == "subscript":
            index = item.child_by_field_name("subscript")
            if index is not None and index.type == "string":
                found.append(text_of(index).strip("'\""))
    return sorted(set(found))


def parameters(node: Node) -> dict[str, str]:
    found = {}
    params = node.child_by_field_name("parameters")
    for param in params.named_children if params else []:
        name = param.child_by_field_name("name") or (param.named_children[0] if param.named_children else None)
        kind = param.child_by_field_name("type")
        if name is not None and kind is not None:
            found[text_of(name)] = text_of(kind)
    return found


def dict_entries(value: Node | None) -> dict[str, str]:
    if value is None or value.type != "dictionary":
        return {}
    return {text_of(p.child_by_field_name("key")): text_of(p.child_by_field_name("value"))
            for p in value.named_children if p.type == "pair"}


class PythonFile:
    def __init__(self, project: str, path: str, display: str, source: str) -> None:
        self.project, self.path, self.display = project, path, display
        self.file_key = f"{project}:{path}"
        self.out = Extraction(refs={"language": "python", "imports": {}, "symbols": {}, "module_calls": [], "assigns": {}})
        self.root = PARSER.parse(source.encode("utf-8")).root_node
        self.source = source

    def run(self) -> Extraction:
        doc, _ = docstring(self.root)
        body = f"{self.display}\n{doc}".strip()
        self.out.nodes.append(NodeDraft(key=self.file_key, kind="file", title=self.path, body=body, content_hash=sha(self.source),
                                        chunks=[body], searchable=bool(doc), fields={"language": "python"}))
        for child in self.root.named_children:
            self.top_level(child)
        return self.out

    def top_level(self, child: Node) -> None:
        definition, decorators = unwrap(child)
        if definition.type in DEFINITIONS:
            self.definition(definition, child, "", self.file_key, decorators)
        elif child.type in {"import_statement", "import_from_statement"}:
            self.out.refs["imports"].update(import_map(child))
        elif child.type == "expression_statement":
            self.statement(child)
        elif child.type == "if_statement":
            self.out.refs["module_calls"] += calls_in(child)

    def statement(self, child: Node) -> None:
        inner = child.named_children[0] if child.named_children else None
        if inner is not None and inner.type == "assignment":
            name = text_of(inner.child_by_field_name("left"))
            value = inner.child_by_field_name("right")
            if value is not None and value.type == "call":
                self.out.refs["assigns"][name] = text_of(value.child_by_field_name("function"))
            if name.isidentifier() and name.isupper():
                self.constant(inner, name, value)
        self.out.refs["module_calls"] += calls_in(child)

    def constant(self, node: Node, name: str, value: Node | None) -> None:
        body = card(name, "constant", self.display, text_of(node)[:300], "", [])
        draft = symbol_node(self.project, self.path, name, "constant", node, self.file_key, body, set())
        self.add(draft, {"calls": calls_in(node), "entries": dict_entries(value), "value": text_of(value)[:200]})

    def definition(self, node: Node, outer: Node, prefix: str, parent: str, decorators: list[str]) -> None:
        name = prefix + text_of(node.child_by_field_name("name"))
        block = node.child_by_field_name("body")
        doc, skip = docstring(block)
        calls = calls_in(block) if block is not None else []
        is_class = node.type == "class_definition"
        subtype = "class" if is_class else "method" if prefix else "function"
        signature = text_of(node).split(":\n")[0].split("\n")[0][:200]
        decorated = "\n".join("@" + d for d in decorators) + "\n" + signature if decorators else signature
        body = card(name, subtype, self.display, decorated, doc, [c["callee"] for c in calls], "" if is_class else text_of(block))
        draft = symbol_node(self.project, self.path, name, subtype, outer, parent, body, skip)
        superclasses = node.child_by_field_name("superclasses")
        bases = [text_of(b) for b in superclasses.named_children] if is_class and superclasses is not None else []
        self.add(draft, {"calls": [] if is_class else calls, "params": parameters(node), "bases": bases, "decorators": decorators,
                         "class": prefix.rstrip(".") if prefix else "", "keys_read": keys_read(block), "locals": local_assignments(block)})
        if is_class and block is not None:
            self.members(block, name, draft.key)

    def members(self, block: Node, owner: str, parent: str) -> None:
        for child in block.named_children:
            definition, decorators = unwrap(child)
            if definition.type == "function_definition":
                self.definition(definition, child, owner + ".", parent, decorators)
            elif child.type == "expression_statement" and child.named_children and child.named_children[0].type == "assignment":
                self.field(child.named_children[0], owner, parent)

    def field(self, node: Node, owner: str, parent: str) -> None:
        name, kind = node.child_by_field_name("left"), node.child_by_field_name("type")
        if name is None or kind is None or name.type != "identifier":
            return
        qualified = f"{owner}.{text_of(name)}"
        body = card(qualified, "field", self.display, text_of(node)[:200], "", [])
        self.add(symbol_node(self.project, self.path, qualified, "field", node, parent, body, set()), {"type": text_of(kind)})

    def add(self, draft: NodeDraft, refs: dict[str, Any]) -> None:
        self.out.nodes.append(draft)
        self.out.edges.append(contains(draft.parent or self.file_key, draft.key))
        self.out.refs["symbols"][draft.title] = refs


def unwrap(node: Node) -> tuple[Node, list[str]]:
    if node.type != "decorated_definition":
        return node, []
    definition = node.child_by_field_name("definition")
    decorators = [text_of(d).lstrip("@") for d in node.named_children if d.type == "decorator"]
    return (definition if definition is not None else node), decorators


def import_map(node: Node) -> dict[str, str]:
    found = {}
    if node.type == "import_statement":
        for name in node.named_children:
            target = text_of(name.child_by_field_name("name") or name)
            alias = name.child_by_field_name("alias")
            found[text_of(alias) if alias else target.split(".")[0]] = target if alias else target.split(".")[0]
        return found
    module = text_of(node.child_by_field_name("module_name"))
    for name in node.named_children[1:]:
        original = text_of(name.child_by_field_name("name") or name)
        alias = name.child_by_field_name("alias")
        found[text_of(alias) if alias else original] = f"{module}:{original}"
    return found


def extract_python(project: str, path: str, display: str, source: str) -> Extraction:
    return PythonFile(project, path, display, source).run()
