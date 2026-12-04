from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

Intent = Literal["understand", "edit", "debug", "explore", "recall"]
Verdict = Literal["helpful", "irrelevant", "incorrect", "outdated", "missing"]


class BriefInput(BaseModel):
    query: str = Field(min_length=1, max_length=8000)
    workspace_path: str
    intent: Intent | None = None
    token_budget: int | None = Field(default=None, ge=200, le=20000, description="defaults by intent: recall 1500, understand 2000, edit/debug/explore 2500")
    session_id: str = Field(default="local", description="set by the MCP connection")


class SearchInput(BaseModel):
    query: str = Field(min_length=1, max_length=8000)
    workspace_path: str
    kinds: list[str] | None = None
    limit: int = Field(default=20, ge=1, le=50)


class GetInput(BaseModel):
    id: str = Field(description="node ID, alias or canonical key")
    workspace_path: str
    section: str | None = None
    history: bool = False


class ReadSymbolInput(BaseModel):
    id: str | None = Field(default=None, description="symbol ID or canonical key")
    project: str | None = None
    name: str | None = None
    workspace_path: str
    context_lines: int = Field(default=0, ge=0, le=50)


class ImpactInput(BaseModel):
    target: str = Field(description="symbol, file or contract: ID, canonical key or name")
    workspace_path: str
    depth: int = Field(default=3, ge=1, le=5)


class TraceInput(BaseModel):
    start: str
    workspace_path: str
    end: str | None = None
    predicates: list[str] | None = None
    max_depth: int = Field(default=6, ge=1, le=10)
    k: int = Field(default=3, ge=1, le=10)
    format: Literal["tree", "json", "mermaid"] = "tree"


class IngestInput(BaseModel):
    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$", description="short unique name, e.g. stripe-api")
    source: str = Field(min_length=1, max_length=2000, description="http(s) URL, or absolute path to a .md, .html or OpenAPI .json/.yaml file")
    workspace_path: str
    kind: Literal["html", "markdown", "openapi"] | None = Field(default=None, description="detected from the content when omitted")
    tags: list[str] = Field(default_factory=list, max_length=20)
    ttl_hours: int | None = Field(default=None, ge=1, le=8760, description="hide and remove the source after this many hours")


Trigger = Annotated[str, Field(min_length=2, max_length=80, pattern=r'^[^,"\n]+$')]


class WriteSkillInput(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$", description="file and skill name, e.g. release-service")
    summary: str = Field(min_length=3, max_length=300, pattern=r"^[^\n]+$", description="one line shown in briefs")
    triggers: list[Trigger] = Field(min_length=1, max_length=12, description="phrases of tasks this skill fits")
    body: str = Field(min_length=10, max_length=20000, description="Markdown playbook without front matter")
    workspace_path: str
    scope: Literal["project", "global"] = Field(default="project", description="project: <repo>/.omni/skills; global: every environment")
    overwrite: bool = Field(default=False, description="replace an existing skill with this slug")
    allow_similar: bool = Field(default=False, description="create even if a similar skill exists")


class ClaimDraft(BaseModel):
    statement: str = Field(min_length=3, max_length=600)
    subtype: Literal["rule", "gotcha", "decision", "fact", "procedure"] = "fact"
    when: str = ""
    do: str = ""
    avoid: str = ""
    why: str = ""
    example: str = ""
    anchors: list[str] = Field(default_factory=list)


class ProposeInput(BaseModel):
    draft: ClaimDraft | str
    workspace_path: str
    trigger_context: str = ""
    session_id: str = Field(default="local", description="set by the MCP connection")


class Operation(BaseModel):
    op: Literal["CREATE", "ENHANCE", "MERGE", "SUPERSEDE", "SPLIT", "REJECT", "NOOP", "APPROVE"]
    target: str | None = None
    sources: list[str] = Field(default_factory=list)
    draft: ClaimDraft | None = None
    confirmed: bool = False
    content: str | None = Field(default=None, description="APPROVE only: edited text of a consolidation")
    override: bool = Field(default=False, description="APPROVE only: accept after reviewing a G3 conflict flag")


class CommitInput(BaseModel):
    ops: list[Operation]
    workspace_path: str
    proposal_id: str
    session_id: str = Field(default="local", description="set by the MCP connection")


class VerdictItem(BaseModel):
    item_id: str
    verdict: Verdict
    note: str = ""


class FeedbackInput(BaseModel):
    retrieval_id: str
    workspace_path: str
    verdicts: list[VerdictItem] = Field(default_factory=list)
    outcome: dict[str, Any] | None = None
    session_id: str = Field(default="local", description="set by the MCP connection")


class ReviewInput(BaseModel):
    workspace_path: str
    kind: Literal["links", "merges", "conflicts", "stale", "extract", "jobs"] | None = None
    limit: int = Field(default=10, ge=1, le=50)
    cursor: str | None = None


DESCRIPTIONS: dict[str, tuple[str, type[BaseModel]]] = {
    "omni_brief": ("Call first for every task: rules, skills, knowledge, code locations and cross-repo impact within a token budget.", BriefInput),
    "omni_search": ("Ranked search over code, contracts, documents and knowledge.", SearchInput),
    "omni_get": ("Full content of a node (skill playbook, section, claim, symbol card) with its edges.", GetInput),
    "omni_read_symbol": ("Live source span of a symbol, checked against the indexed revision.", ReadSymbolInput),
    "omni_impact": ("Known dependents of a symbol, file or contract across repositories, unknown coverage and a verdict.", ImpactInput),
    "omni_trace": ("Named paths between two nodes, or a bounded tree from one node.", TraceInput),
    "omni_ingest_external": ("Index an external web page, Markdown file or OpenAPI spec (JSON or YAML) as a background job (status in"
                             " omni_review_queue kind=jobs); refreshed by omni sync.", IngestInput),
    "omni_propose_knowledge": ("Classify a knowledge draft against existing claims; changes nothing.", ProposeInput),
    "omni_commit_knowledge": ("Apply the chosen operations of a proposal as one batch.", CommitInput),
    "omni_feedback": ("Report verdicts on items of a retrieval and the task outcome.", FeedbackInput),
    "omni_review_queue": ("Pending review items with everything needed to decide them.", ReviewInput),
    "omni_write_skill": ("Create or update a reusable skill playbook file and index it at once. Only call when the user explicitly asks"
                         " to create or update a reusable skill/playbook.", WriteSkillInput),
}


def kind_of(spec: dict[str, Any]) -> str:
    options = spec.get("anyOf", [spec])
    return " or ".join(str(o.get("type", o.get("$ref", "object").rsplit("/", 1)[-1])) for o in options)


def tools_markdown() -> str:
    lines = ["# Tools", "", "Generated by `omni tools --markdown` from the pydantic models the daemon uses. Do not edit by hand.", ""]
    for tool in tool_schemas():
        schema = tool["inputSchema"]
        required = set(schema.get("required", []))
        lines += [f"## `{tool['name']}`", "", tool["description"], "", "| Parameter | Type | Required | Description |", "| --- | --- | --- | --- |"]
        for name, spec in schema.get("properties", {}).items():
            lines.append(f"| `{name}` | {kind_of(spec)} | {'yes' if name in required else 'no'} | {spec.get('description', '')} |")
        lines.append("")
    return "\n".join(lines)


def tool_schemas() -> list[dict[str, Any]]:
    return [{"name": name, "description": text, "inputSchema": model.model_json_schema()} for name, (text, model) in DESCRIPTIONS.items()]
