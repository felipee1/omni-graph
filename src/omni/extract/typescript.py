from typing import Any

import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

from omni.extract.common import card, contains, first_paragraph, sha, symbol_node, text_of, walk
from omni.records import Extraction, NodeDraft

PARSERS = {
    ".ts": Parser(Language(tree_sitter_typescript.language_typescript())),
    ".tsx": Parser(Language(tree_sitter_typescript.language_tsx())),
}
NAMED = {"function_declaration": "function", "class_declaration": "class", "interface_declaration": "interface",
         "type_alias_declaration": "type", "enum_declaration": "type", "abstract_class_declaration": "class"}
FUNCTION_VALUES = {"arrow_function", "function_expression", "function"}


def call_record(node: Node) -> dict[str, Any]:
    function = node.child_by_field_name("function") or node.child_by_field_name("constructor")
    arguments = node.child_by_field_name("arguments")
    args = [text_of(a)[:160] for a in arguments.named_children] if arguments else []
    return {"callee": text_of(function), "line": node.start_point[0] + 1, "args": args}


def calls_in(node: Node | None) -> list[dict[str, Any]]:
    return [call_record(n) for n in walk(node) if n.type in {"call_expression", "new_expression"}] if node else []


def leading_doc(node: Node) -> str:
    previous = node.prev_named_sibling
    if previous is not None and previous.type == "comment" and text_of(previous).startswith("/**"):
        lines = [line.strip().lstrip("*").strip() for line in text_of(previous).strip("/*").splitlines()]
        return first_paragraph("\n".join(lines))
    return ""


class TypeScriptFile:
    def __init__(self, project: str, path: str, display: str, source: str, suffix: str) -> None:
        self.project, self.path, self.display = project, path, display
        self.file_key = f"{project}:{path}"
        self.root = PARSERS[suffix].parse(source.encode("utf-8")).root_node
        self.source = source
        self.out = Extraction(refs={"language": "typescript", "imports": {}, "symbols": {}, "module_calls": [], "assigns": {}})

    def run(self) -> Extraction:
        self.out.nodes.append(NodeDraft(key=self.file_key, kind="file", title=self.path, body=self.display, chunks=[self.display],
                                        content_hash=sha(self.source), searchable=False, fields={"language": "typescript"}))
        for child in self.root.named_children:
            self.top_level(child)
        return self.out

    def top_level(self, child: Node) -> None:
        if child.type == "import_statement":
            self.out.refs["imports"].update(import_map(child))
            return
        inner = child.child_by_field_name("declaration") if child.type == "export_statement" else child
        if inner is None:
            return
        if inner.type in NAMED:
            self.named(inner, child, "", self.file_key)
        elif inner.type == "lexical_declaration":
            for declarator in inner.named_children:
                if declarator.type == "variable_declarator":
                    self.variable(declarator, child)
        else:
            self.out.refs["module_calls"] += calls_in(child)

    def named(self, node: Node, outer: Node, prefix: str, parent: str) -> None:
        name = prefix + text_of(node.child_by_field_name("name"))
        subtype = NAMED.get(node.type, "method")
        body = node.child_by_field_name("body")
        calls = calls_in(body) if subtype in {"function", "method"} else []
        signature = text_of(node).split("{")[0][:200]
        draft = symbol_node(self.project, self.path, name, subtype, outer, parent,
                            card(name, subtype, self.display, signature, leading_doc(outer), [c["callee"] for c in calls], text_of(body) if subtype in {"function", "method"} else ""), set())
        self.add(draft, {"calls": calls, "class": prefix.rstrip("."), "params": params(node)})
        if subtype == "class" and body is not None:
            for member in body.named_children:
                if member.type == "method_definition":
                    self.named(member, member, name + ".", draft.key)

    def variable(self, declarator: Node, outer: Node) -> None:
        name = text_of(declarator.child_by_field_name("name"))
        value = declarator.child_by_field_name("value")
        if value is not None and value.type in FUNCTION_VALUES:
            calls = calls_in(value)
            body = card(name, "function", self.display, text_of(outer).split("=>")[0][:200], leading_doc(outer), [c["callee"] for c in calls], text_of(value))
            self.add(symbol_node(self.project, self.path, name, "function", outer, self.file_key, body, set()), {"calls": calls})
            return
        subtype = "object" if value is not None and value.type == "object" else "constant"
        body = card(name, subtype, self.display, text_of(outer)[:160], leading_doc(outer), [])
        draft = symbol_node(self.project, self.path, name, subtype, outer, self.file_key, body, set())
        self.add(draft, {"calls": [] if subtype == "object" else calls_in(value), "value": text_of(value)[:200]})
        if value is not None and value.type == "object":
            for member in value.named_children:
                self.object_member(member, name, draft.key)

    def object_member(self, member: Node, owner: str, parent: str) -> None:
        if member.type == "method_definition":
            self.named(member, member, owner + ".", parent)
        elif member.type == "pair" and member.child_by_field_name("value") is not None:
            value = member.child_by_field_name("value")
            if value is not None and value.type in FUNCTION_VALUES:
                name = f"{owner}.{text_of(member.child_by_field_name('key'))}"
                calls = calls_in(value)
                body = card(name, "method", self.display, text_of(member).split("=>")[0][:200], "", [c["callee"] for c in calls], text_of(value))
                self.add(symbol_node(self.project, self.path, name, "method", member, parent, body, set()), {"calls": calls, "class": owner})

    def add(self, draft: NodeDraft, refs: dict[str, Any]) -> None:
        self.out.nodes.append(draft)
        self.out.edges.append(contains(draft.parent or self.file_key, draft.key))
        self.out.refs["symbols"][draft.title] = refs


def params(node: Node) -> dict[str, str]:
    found = {}
    parameters = node.child_by_field_name("parameters")
    for param in parameters.named_children if parameters else []:
        pattern, kind = param.child_by_field_name("pattern"), param.child_by_field_name("type")
        if pattern is not None and kind is not None:
            found[text_of(pattern)] = text_of(kind).lstrip(":").strip()
    return found


def import_map(node: Node) -> dict[str, str]:
    source = text_of(node.child_by_field_name("source")).strip("'\"")
    found = {}
    for item in walk(node):
        if item.type == "import_specifier":
            name, alias = item.child_by_field_name("name"), item.child_by_field_name("alias")
            found[text_of(alias or name)] = f"{source}:{text_of(name)}"
        elif item.type == "namespace_import" or (item.type == "identifier" and item.parent is not None and item.parent.type == "import_clause"):
            found[text_of(item.named_children[-1] if item.named_children else item)] = f"{source}:*"
    return found


def extract_typescript(project: str, path: str, display: str, source: str, suffix: str) -> Extraction:
    return TypeScriptFile(project, path, display, source, suffix).run()
