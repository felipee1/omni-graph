import re
from typing import Any

from tree_sitter import Node

from omni.extract.common import COMMENTS, card, contains, first_paragraph, sha, symbol_node, text_of, walk
from omni.extract.langs import LangSpec, parser
from omni.records import Extraction, NodeDraft

ARGUMENTS = {"argument_list", "arguments", "value_arguments"}
KEYS_READ = re.compile(r"\[\s*\"(\w+)\"\s*\]|\.get\(\s*\"(\w+)\"\s*\)")
DOC_MARKS = re.compile(r"^\s*(?:/\*\*?|\*/?|///?|#)\s?|<[^>]+>|\*/")
KEYWORDS = {"extends", "implements", "public", "private", "protected", "virtual", "internal"}
KEYED_TOPIC = re.compile(r"\btopics?\s*[:=]\s*(?!=)([^,;)\n]+)", re.IGNORECASE)
TOPIC_CONSTANT = re.compile(r"\b(?P<name>\w*topic\w*)\s*(?::\s*[^=\n]+?)?\s*:?=(?!=)\s*(?P<value>[^\n;]+)", re.IGNORECASE)
ENV_READ = re.compile(r"(?:getenv|GetEnvironmentVariable|environ\.get|env::var|getProperty)\(\s*\"(\w+)\"", re.IGNORECASE)
STRING = re.compile(r"\"([^\"\n]*)\"")


def topic_constants(source: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for match in TOPIC_CONSTANT.finditer(source):
        value = match["value"]
        helper = re.fullmatch(r"\s*(\w+)\(\)\s*", value)
        body = re.search(rf"\b{helper[1]}\s*\([^)]*\)[^{{\n]*\{{(.*?)\n\}}", source, re.DOTALL) if helper else None
        text = body[1] if body else value
        env = ENV_READ.search(text)
        literals = [s for s in STRING.findall(text) if s and (not env or s != env[1])]
        if env or literals:
            found.setdefault(match["name"], [env[1] if env else "", literals[-1] if literals else ""])
    return found


def clean(name: str) -> str:
    return re.sub(r"\s+", "", name.replace("::", ".").replace("->", "."))


def leading_doc(node: Node) -> str:
    blocks: list[str] = []
    previous = node.prev_named_sibling
    while previous is not None and (previous.type in COMMENTS or previous.type == "attribute_item"):
        if previous.type in COMMENTS:
            blocks.insert(0, text_of(previous))
        previous = previous.prev_named_sibling
    return first_paragraph("\n".join(DOC_MARKS.sub("", line) for block in blocks for line in block.splitlines()))


def name_of(node: Node) -> str:
    named = node.child_by_field_name("name")
    if named is not None:
        return clean(text_of(named))
    current = node.child_by_field_name("declarator")
    while current is not None and current.type != "function_declarator":
        current = current.child_by_field_name("declarator")
    return clean(text_of(current.child_by_field_name("declarator"))) if current is not None else ""


def receiver(node: Node) -> str:
    found = node.child_by_field_name("receiver")
    types = [n for n in walk(found) if n.type == "type_identifier"] if found is not None else []
    return text_of(types[0]) if types else ""


def callee_text(node: Node) -> tuple[str, Node | None]:
    member = node.child_by_field_name("name")
    if node.type == "method_invocation" and member is not None:
        target = node.child_by_field_name("object")
        return (f"{text_of(target)}." if target is not None else "") + text_of(member), member
    found = node.child_by_field_name("function") or node.child_by_field_name("type")
    if found is None and node.named_children:
        found = node.named_children[0]
    return text_of(found), found


def call_record(node: Node, calls: frozenset[str]) -> dict[str, Any] | None:
    text, callee = callee_text(node)
    if callee is None or callee.type in calls or not text:
        return None
    holder = node.child_by_field_name("arguments") or next((c for c in node.named_children if c.type in ARGUMENTS), None)
    args = [text_of(a)[:160] for a in holder.named_children] if holder is not None else []
    return {"callee": clean(text), "line": node.start_point[0] + 1, "args": args}


def annotations_of(node: Node, spec: LangSpec) -> list[str]:
    found = [c for c in node.named_children if c.type in spec.annotations]
    found += [g for c in node.named_children if c.type == "modifiers" for g in c.named_children if g.type in spec.annotations]
    previous = node.prev_named_sibling
    while previous is not None and previous.type in spec.annotations | COMMENTS:
        found += [previous] if previous.type in spec.annotations else []
        previous = previous.prev_named_sibling
    return [re.sub(r"\s+", " ", text_of(a)) for a in found]


def bases_of(node: Node, spec: LangSpec) -> list[str]:
    body, found = node.child_by_field_name("body"), []
    stack = [c for c in node.children if body is None or c.id != body.id]
    while stack:
        current = stack.pop()
        if current.type in spec.bases and current.child_by_field_name("name") is None:
            text = re.sub(r"<[^>]*>|\([^)]*\)", "", text_of(current))
            found += [clean(n) for n in re.findall(r"[A-Za-z_][\w.:]*", text) if n not in KEYWORDS]
        elif current.type not in spec.callables:
            stack.extend(current.children)
    return found


def go_import(node: Node) -> dict[str, str]:
    path = text_of(node.child_by_field_name("path")).strip("\"`")
    alias = text_of(node.child_by_field_name("name")) or path.rsplit("/", 1)[-1]
    return {alias: f"{path}:*"} if alias not in {"_", "."} else {}


def dotted_import(node: Node) -> dict[str, str]:
    text = re.sub(r"^\s*import\s+(?:static\s+)?|;\s*$", "", text_of(node)).strip()
    dotted, _, alias = text.partition(" as ")
    module, _, name = dotted.strip().rpartition(".")
    return {alias.strip() or name: f"{module}:{name}"} if name and name != "*" else {}


def using_import(node: Node) -> dict[str, str]:
    namespace = re.sub(r"^\s*(?:global\s+)?using\s+(?:static\s+)?|;\s*$", "", text_of(node)).strip()
    return {namespace: f"{namespace}:*"} if "=" not in namespace else {}


def include_import(node: Node) -> dict[str, str]:
    path = node.child_by_field_name("path")
    return {text_of(path).strip('"'): f"{text_of(path).strip('"')}:*"} if path is not None and path.type == "string_literal" else {}


def rust_import(node: Node) -> dict[str, str]:
    if node.type == "mod_item":
        return {} if node.child_by_field_name("body") is not None else {name_of(node): f"crate.{name_of(node)}:*"}
    text = re.sub(r"^\s*(?:pub(?:\([^)]*\))?\s+)?use\s+|;\s*$", "", text_of(node)).strip()
    prefix, _, inner = text.partition("::{")
    items = [f"{prefix}::{i.strip()}" for i in inner.rstrip("}").split(",") if i.strip()] if inner else [text]
    found = {}
    for item in items:
        module, _, name = item.rpartition("::")
        if name and name not in {"*", "self"}:
            found[name] = f"{module.replace('::', '.')}:{name}"
    return found


IMPORTS = {"go": go_import, "java": dotted_import, "kotlin": dotted_import, "csharp": using_import, "cpp": include_import, "rust": rust_import}


class GenericFile:
    def __init__(self, spec: LangSpec, project: str, path: str, display: str, source: str) -> None:
        self.spec, self.project, self.path, self.display, self.source = spec, project, path, display, source
        self.file_key = f"{project}:{path}"
        language = parser(spec.name)
        assert language is not None
        self.root = language.parse(source.encode("utf-8")).root_node
        self.out = Extraction(refs={"language": spec.name, "imports": {}, "symbols": {}, "assigns": {}, "impls": {}})

    def run(self) -> Extraction:
        self.out.nodes.append(NodeDraft(key=self.file_key, kind="file", title=self.path, body=self.display, chunks=[self.display],
                                        content_hash=sha(self.source), searchable=False, fields={"language": self.spec.name}))
        for node in walk(self.root):
            if not node.is_named:
                continue
            if node.type in self.spec.imports:
                self.out.refs["imports"].update(IMPORTS[self.spec.name](node))
            elif node.type in self.spec.fields and (found := re.search(self.spec.assign, text_of(node))):
                self.out.refs["assigns"][found["name"]] = found["type"].rsplit(".", 1)[-1]
        self.visit(self.root, "", self.file_key)
        self.out.refs["constants"] = topic_constants(self.source)
        return self.out

    def visit(self, node: Node, owner: str, parent: str) -> None:
        for child in node.named_children:
            if child.type in self.spec.containers:
                self.container(child, owner, parent)
            elif child.type in self.spec.callables:
                self.callable(child, owner, parent)
            elif child.type in self.spec.owners:
                self.implementation(child, parent)
            elif child.type in self.spec.scopes:
                self.visit(child, owner, parent)

    def body_of(self, node: Node) -> Node | None:
        return node.child_by_field_name("body") or next((c for c in node.named_children if c.type in self.spec.scopes), None)

    def container(self, node: Node, owner: str, parent: str) -> None:
        name = f"{owner}.{name_of(node)}" if owner else name_of(node)
        body, subtype = self.body_of(node), self.spec.containers[node.type]
        nested = self.spec.callables | set(self.spec.containers)
        skip = {n.id for n in walk(body) if n.type in nested} if body is not None else set()
        signature = text_of(node).split("{")[0][:200]
        draft = symbol_node(self.project, self.path, name, subtype, node, parent,
                            card(name, subtype, self.display, signature, leading_doc(node), []), skip)
        self.add(draft, {"bases": bases_of(node, self.spec), "decorators": annotations_of(node, self.spec), "class": owner, "calls": []})
        if body is not None:
            self.visit(body, name, draft.key)

    def callable(self, node: Node, owner: str, parent: str) -> None:
        owner, name = receiver(node) or owner, name_of(node)
        if "." in name and not owner:
            scope, _, name = name.rpartition(".")
            owner = scope.rsplit(".", 1)[-1]
        if not name:
            return
        qualified, subtype = (f"{owner}.{name}", "method") if owner else (name, "function")
        calls = [r for r in (call_record(n, self.spec.calls) for n in walk(node) if n.type in self.spec.calls) if r]
        signature = text_of(node).split("{")[0][:200]
        body = card(qualified, subtype, self.display, signature, leading_doc(node), [c["callee"] for c in calls], text_of(node))
        keys = sorted({a or b for a, b in KEYS_READ.findall(text_of(node))})
        self.add(symbol_node(self.project, self.path, qualified, subtype, node, parent, body, set()),
                 {"calls": calls, "class": owner, "decorators": annotations_of(node, self.spec), "keys_read": keys,
                  "topics": [t.strip() for t in KEYED_TOPIC.findall(text_of(node))]})

    def implementation(self, node: Node, parent: str) -> None:
        type_field, trait_field = self.spec.owners[node.type]
        owner = clean(re.sub(r"<.*", "", text_of(node.child_by_field_name(type_field)))).rsplit(".", 1)[-1]
        trait = clean(text_of(node.child_by_field_name(trait_field)))
        if trait:
            self.out.refs["impls"].setdefault(owner, []).append(trait)
        body = node.child_by_field_name("body")
        if body is not None:
            self.visit(body, owner, parent)

    def add(self, draft: NodeDraft, refs: dict[str, Any]) -> None:
        if draft.title in self.out.refs["symbols"]:
            return
        self.out.nodes.append(draft)
        self.out.edges.append(contains(draft.parent or self.file_key, draft.key))
        self.out.refs["symbols"][draft.title] = refs


def extract_generic(spec: LangSpec, project: str, path: str, display: str, source: str) -> Extraction:
    return GenericFile(spec, project, path, display, source).run()
