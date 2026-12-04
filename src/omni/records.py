from typing import Any

from pydantic import BaseModel, Field


class NodeDraft(BaseModel):
    key: str
    kind: str
    title: str
    subtype: str = ""
    parent: str | None = None
    body: str = ""
    fields: dict[str, Any] = Field(default_factory=dict)
    span: str | None = None
    content_hash: str = ""
    ast_hash: str | None = None
    searchable: bool = True
    chunks: list[str] = Field(default_factory=list)
    lexical: str = ""
    tags: str = ""
    prior: tuple[float, float] = (0.99, 50.0)
    origin: str | None = None


class EdgeDraft(BaseModel):
    src: str
    dst: str
    predicate: str
    method: str
    producer: str
    p: float
    detail: dict[str, Any] = Field(default_factory=dict)

    def identity(self) -> tuple[str, str, str, str, str]:
        return self.src, self.dst, self.predicate, self.method, self.producer


class Extraction(BaseModel):
    nodes: list[NodeDraft] = Field(default_factory=list)
    edges: list[EdgeDraft] = Field(default_factory=list)
    refs: dict[str, Any] = Field(default_factory=dict)
