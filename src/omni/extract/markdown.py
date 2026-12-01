import re
from pathlib import PurePosixPath
from typing import Any

from markdown_it import MarkdownIt

from omni.extract.common import Counter, contains, sha
from omni.records import Extraction, NodeDraft

PARSER = MarkdownIt("commonmark")
TARGET_TOKENS = 400
DOC_PRIOR = (0.8, 5.0)
FILE_PRIOR = (0.9, 10.0)
SLOTS = ("statement", "when", "do", "avoid", "why")


def parse_scalar(value: str) -> Any:
    value = value.strip()
    if value.startswith("[") and value.endswith("]"):
        return [v.strip().strip("'\"") for v in value[1:-1].split(",") if v.strip()]
    return value.strip("'\"")


def front_matter(text: str) -> tuple[dict[str, Any], int]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, 0
    data: dict[str, Any] = {}
    key = ""
    for number, line in enumerate(lines[1:], 1):
        if line.strip() == "---":
            return data, number + 1
        if line.lstrip().startswith("- ") and key:
            data.setdefault(key, [])
            data[key].append(parse_scalar(line.lstrip()[2:]))
        elif ":" in line:
            key, _, value = line.partition(":")
            key = key.strip()
            if value.strip():
                data[key] = parse_scalar(value)
    return {}, 0


def blocks(text: str) -> list[str]:
    parts: list[str] = []
    fence = False
    for piece in re.split(r"\n\s*\n", text):
        if fence:
            parts[-1] += "\n\n" + piece
        else:
            parts.append(piece)
        if piece.count("```") % 2 == 1:
            fence = not fence
    return [p for p in parts if p.strip()]


def chunk(header: str, text: str, count: Counter) -> list[str]:
    chunks: list[str] = []
    current = ""
    for block in blocks(text):
        candidate = f"{current}\n\n{block}" if current else block
        if current and count(candidate) > TARGET_TOKENS:
            chunks.append(current)
            current = block
        else:
            current = candidate
    chunks.append(current)
    return [f"{header}\n{c}".strip() for c in chunks]


def headings(text: str, offset: int) -> list[tuple[int, str, int]]:
    found = []
    for index, token in enumerate(tokens := PARSER.parse(text)):
        if token.type == "heading_open" and token.map:
            found.append((int(token.tag[1:]), tokens[index + 1].content.strip(), token.map[0] + offset))
    return found


class MarkdownFile:
    def __init__(self, display: str, source: str, count: Counter) -> None:
        self.display, self.count = display, count
        self.meta, start = front_matter(source)
        self.lines = source.splitlines()
        self.body = "\n".join(self.lines[start:])
        self.heads = headings(self.body, start)
        self.out = Extraction(refs={"language": "markdown", "front_matter": self.meta})
        self.source = source

    def title(self) -> str:
        return str(self.meta.get("title") or self.meta.get("name") or (self.heads[0][1] if self.heads else PurePosixPath(self.display).stem))

    def section_text(self, index: int) -> tuple[str, int, int]:
        start = self.heads[index][2]
        end = self.heads[index + 1][2] - 1 if index + 1 < len(self.heads) else len(self.lines) - 1
        return "\n".join(self.lines[start + 1 : end + 1]).strip(), start + 1, end + 1

    def sections(self, root_key: str, prefix: str, searchable: bool) -> None:
        path: list[tuple[int, str]] = []
        for index, (level, heading, _) in enumerate(self.heads):
            path = [p for p in path if p[0] < level] + [(level, heading)]
            names = [p[1] for p in path]
            key = f"{prefix}#{'>'.join(names)}"
            parent = f"{prefix}#{'>'.join(names[:-1])}" if len(names) > 1 else root_key
            text, first, last = self.section_text(index)
            header = " > ".join([self.title(), *names[1:]] if names[0] == self.title() else [self.title(), *names])
            draft = NodeDraft(key=key, kind="section", title=heading, parent=parent, body=text, span=f"{self.display}:L{first}-L{last}",
                              content_hash=sha(header + text), searchable=searchable and bool(text), chunks=chunk(header, text, self.count),
                              fields={"lines": [first, last], "heading_path": names, "path": self.display}, prior=DOC_PRIOR)
            self.out.nodes.append(draft)
            self.out.edges.append(contains(parent, key))

    def whole(self, key: str, kind: str, subtype: str, body: str, prior: tuple[float, float]) -> NodeDraft:
        fields = {"lines": [1, len(self.lines)], "path": self.display, "front_matter": self.meta}
        if kind == "claim" and subtype != "rule":
            fields["slots"] = {k: str(self.meta[k]) for k in SLOTS if k in self.meta}
        return NodeDraft(key=key, kind=kind, subtype=subtype, title=self.title(), body=body, span=f"{self.display}:L1-L{len(self.lines)}",
                         content_hash=sha(self.source), chunks=chunk(self.title(), body, self.count), fields=fields, prior=prior,
                         origin=str(self.meta["origin_id"]) if self.meta.get("origin_id") else None)


def role_of(display: str) -> str:
    parts = PurePosixPath(display).parts
    folder = parts[-2] if len(parts) > 1 else ""
    if folder == "claims" and parts[0] == "global":
        return "claim"
    if folder in {"rules", "skills", "modes"} and (parts[0] == "global" or ".omni" in parts):
        return folder[:-1]
    return "doc"


def extract_markdown(display: str, source: str, count: Counter) -> Extraction:
    page = MarkdownFile(display, source, count)
    role = role_of(display)
    slug = str(page.meta.get("name") or PurePosixPath(display).stem)
    if role == "rule":
        page.out.nodes.append(page.whole(f"rule:{display}", "claim", "rule", page.body.strip(), FILE_PRIOR))
    elif role == "claim":
        page.out.nodes.append(page.whole(f"claim:{display}", "claim", str(page.meta.get("subtype") or "fact"), page.body.strip(), FILE_PRIOR))
    elif role == "mode":
        page.out.nodes.append(page.whole(f"mode:{slug}", "mode", "", page.body.strip(), FILE_PRIOR))
    elif role == "skill":
        triggers = page.meta.get("triggers", [])
        manifest = f"{slug}: {page.meta.get('summary', page.title())}\ntriggers: {', '.join(triggers) if isinstance(triggers, list) else triggers}"
        page.out.nodes.append(page.whole(f"skill:{slug}", "skill", "", manifest, FILE_PRIOR))
        page.sections(f"skill:{slug}", f"skill:{slug}", False)
    else:
        document = page.whole(f"doc:{display}", "document", "", page.title(), DOC_PRIOR)
        document.searchable = False
        page.out.nodes.append(document)
        page.sections(f"doc:{display}", f"doc:{display}", True)
    page.out.refs["role"] = role
    return page.out
