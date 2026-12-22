# OmniGraph

**A local knowledge graph that gives IDE agents the right code, rules and team knowledge in one call.**

![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Local-first](https://img.shields.io/badge/runs-100%25%20local-6a4ce2)
![CLI + Agent Skills](https://img.shields.io/badge/agents-CLI%20%2B%20Skills-black)
![MCP optional](https://img.shields.io/badge/MCP-optional-lightgrey)
[![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.25537374-1682D4)](https://doi.org/10.5281/zenodo.25537374)

## The problem

Coding agents are good at reading code, but they work blind across repository boundaries and forget everything
between sessions:

- They spend turns grepping for the producer of an event, the consumer of an API or the one rule that applies.
- The gotcha a teammate (or the agent itself) learned yesterday is gone today.
- The usual fix, a hand-written `CLAUDE.md`, grows every week, is pasted into every prompt, and is never checked
  against the code it describes.

## What OmniGraph does

OmniGraph indexes your repositories, docs and team rules into a typed, versioned graph in one SQLite file per
environment, and serves it to the agent through plain CLI commands and an Agent Skill, so no tool schemas are
added to the prompt (an MCP server is optional). Before a task the agent runs `omni brief` and gets a short Markdown
brief: the rules that apply, the code locations, the contracts between services
and the gotchas learned in earlier sessions. Everything runs on your CPU: no API key, no Docker, no cloud.

## How it works

```mermaid
flowchart LR
    R[Repos, docs, rules] --> X[Tree-sitter extraction<br/>+ local ONNX embeddings]
    X --> G[(SQLite graph<br/>one file per environment)]
    G --> L[Contracts and doc links<br/>Fellegi–Sunter, calibrated cross-encoder]
    L --> G
    G --> M[CLI + Agent Skill, optional MCP<br/>omni brief · impact · read · trace]
    M --> A[IDE agent]
    A -- learned lessons, feedback --> G
```

- **Hybrid retrieval.** BM25 and dense search fused with reciprocal rank fusion, a calibrated cross-encoder that
  drops irrelevant items, and bounded personalised PageRank to reach callers, consumers and docs two hops away,
  each with the exact path that explains why it is there.
- **Knowledge that stays true.** Learned facts are anchored to code. When the anchored function's syntax tree changes,
  the fact is marked stale instead of being served as current truth. Paraphrases are deduplicated with an NLI model.
- **Sleep consolidation.** An offline pass merges duplicates and consolidates skills behind six gates (coverage,
  faithfulness, consistency, grounding, history, size); every applied batch can be rolled back exactly.
- **Isolation.** Each environment is its own SQLite file; nothing crosses environments, and `omni sql` is read-only.

## Results

All numbers were measured on one Windows machine with the benchmark in this repository. Details, methods and
limitations are in [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md) and the
[full report](reports/EXECUTIVE_REPORT.md) (interactive version: `reports/omni-empirical-proof.html`, open it locally).

| What | OmniGraph | Comparison |
| --- | --- | --- |
| Retrieval quality, nDCG@10 (golden set, test split) | **0.744** | Grep 0.622 · BM25 0.521 · naive RAG 0.554 |
| Silence on questions the code cannot answer | **100%** | Grep 33% · BM25 50% · naive RAG 0% |
| Brief latency at scale (30 repos, 2.2M lines of code, 256k vectors) | **P95 205 ms**, P50 105 ms | goal ≤ 250 ms |
| Daemon memory at that scale | **577 MB** | goal ≤ 700 MB |
| LLM tokens spent on indexing | **0** | tree-sitter and ONNX run locally |
| Agent tasks solved (24 tasks, Claude Sonnet, same prompt and repos) | **83%** | no OmniGraph 79% · static `CLAUDE.md` 79% |
| Model turns per task | **10.2** | 11.2 · 10.9 |
| Cost per solved task | **$0.105** | $0.107 · $0.128 |
| 5-day workweek (related tasks, knowledge carried between sessions) | **5 of 5 days** | stateless 4 of 5 · growing `CLAUDE.md` 4 of 5 |

The agent runs are exploratory: one attempt per task, so the 4-point difference in tasks solved may be chance. The
pre-registered three-attempt run is the next step ([docs/EXPERIMENTS.md](docs/EXPERIMENTS.md)).

## When it helps (and when plain grep wins)

From the companion benchmark `omni-graph-bench` (small samples; intervals in its `PAPER_INDEX.md`). It helps most with:

- **Many repositories and languages.** `rg` cannot search repositories you have not cloned or follow gRPC, HTTP and
  Kafka contracts between services; OmniGraph draws 22 cross-service links through them in the OpenTelemetry demo.
- **Team knowledge that must expire.** Memories anchored to a function's AST went stale on 25 of 25 logic changes and
  on 0 of 25 other commits (Code-STALE, 50 real commits).
- **Smaller models.** On three cross-service tasks, Claude Haiku with the CLI skill used 44% fewer tokens than with
  the MCP server and 31% fewer than with no tool (22% fewer non-cached; only that interval excludes zero). It passed
  6 of 9 tasks strictly, against 7 of 9 for both.
- **Turn-heavy harnesses.** Antigravity took 24% fewer turns (26.1 vs 34.3); its token use did not change measurably.

Skip it for one-off lookups in one cloned repository with a frontier model: Claude Sonnet used as many tokens with it
as with `rg` and file reads, and an MCP server that loads its tool schemas eagerly pays for them on every turn.
With Claude Code and a smaller model, add a one-line pointer to the skill in `CLAUDE.md`: in pilot runs Haiku ignored
[SKILL.md](.claude/skills/omnigraph/SKILL.md) in 2 of 2 runs without it, and invoked it on turn 1 with it.

## Quick start

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

1. Install the `omni` command:

```bash
uv tool install git+https://github.com/felipee1/omni-graph           # latest main
uv tool install git+https://github.com/felipee1/omni-graph@v1.4.1    # or a pinned release
```

Python, TypeScript and JavaScript work out of the box. For Go, Java, Kotlin, C#, C++ and Rust install the grammars
with the `langs` extra (or one extra per language: `go`, `java`, `kotlin`, `csharp`, `cpp`, `rust`):

```bash
uv tool install "omni-graph[langs] @ git+https://github.com/felipee1/omni-graph"
```

2. Initialize and index:

```bash
omni init                                                    # writes config, downloads the local models
omni add ~/code/orders-api ~/code/billing-worker --env work  # index repositories into one environment
```

3. Install the official `omnigraph` agent skill ([SKILL.md](.claude/skills/omnigraph/SKILL.md)) in one command.
   It is global by default; add `--scope project` (or `--path DIR`) to write it into a project instead:

| Agent | Command | Global | Project |
| --- | --- | --- | --- |
| Claude Code | `omni setup --agent claude` | `~/.claude/skills/omnigraph/` | `.claude/skills/omnigraph/` |
| Antigravity | `omni setup --agent antigravity` | `~/.gemini/config/skills/omnigraph/` | `.agents/skills/omnigraph/` |
| Cursor | `omni setup --agent cursor` | `~/.cursor/skills/omnigraph/` | `.cursor/skills/omnigraph/` |
| All three | `omni setup --agent all` | | |

   In Claude Code you can install the skill as a plugin instead ([plugins/omnigraph](plugins/omnigraph/README.md)):
   `claude plugin marketplace add felipee1/omni-graph`, then `claude plugin install omnigraph@omni-graph`.

   The skill tells the agent to start with `omni brief "<task>" --intent edit|debug`, then use `omni impact`,
   `omni read`, `omni search`, `omni trace` and `omni get`. The commands share one warm daemon; the workspace is the
   current directory (or `--workspace`), and `--json` prints the raw response.

4. **Optional MCP mode (off by default).** Only if you want the MCP server:

```bash
uv tool install "omni-graph[mcp] @ git+https://github.com/felipee1/omni-graph"
omni setup --agent cursor --scope project --mcp   # merges .cursor/mcp.json; Claude Code: claude mcp add omni -- omni mcp
```

Keep the index fresh with `omni sync --env work` (unchanged files are skipped in about a second).

## Instant team onboarding

A senior developer (or a nightly CI job) exports the environment once; a newcomer imports it and is productive
without re-indexing:

```bash
omni export --env work --out work.omni.db                      # snapshot; personal logs removed
omni import work.omni.db --env work --repos-root ~/code         # remaps every project to the newcomer's clones
```

Projects the newcomer has not cloned stay queryable through the graph. `omni export --knowledge-only` writes a small
JSONL pack of confirmed team knowledge instead. See [docs/TEAM_SHARING.md](docs/TEAM_SHARING.md).

## Tools

Agents call the query tools as CLI commands through the skill; every tool is also served by the optional MCP server.

| CLI command (MCP tool) | Use |
| --- | --- |
| `omni brief` (`omni_brief`) | Rules, skills, knowledge and code for a task, packed to a token budget |
| `omni search`, `omni get`, `omni read` (`omni_search`, `omni_get`, `omni_read_symbol`) | Find and read items and exact code spans |
| `omni impact`, `omni trace` (`omni_impact`, `omni_trace`) | Who breaks if this changes; how two things are connected |
| `omni_propose_knowledge`, `omni_commit_knowledge` | Learn a fact with deduplication and conflict checks |
| `omni_feedback`, `omni_review_queue` | Report wrong or missing items; review proposed merges |
| `omni_write_skill` | Save a reusable playbook when you ask for one; live in briefs at once |
| `omni_ingest_external` (also `omni ingest`) | Index a vendor doc page, Markdown file or OpenAPI spec (JSON or YAML); refreshed on sync |

The knowledge tools are called with `omni tool <name> '<json>'` or over MCP. Full schemas: [docs/TOOLS.md](docs/TOOLS.md).

## Documentation

- [Architecture](docs/ARCHITECTURE.md): storage, ontology, extraction, linking, retrieval, knowledge and sleep.
- [Algorithms and references](docs/ALGORITHMS_AND_REFERENCES.md): every formula, with the papers behind it.
- [Experiments](docs/EXPERIMENTS.md): benchmark, baselines, ablations, scale, agent arena, workweek, reproduction.
- [Team sharing](docs/TEAM_SHARING.md): export and import, shared rules and skills, privacy.
- [Tools](docs/TOOLS.md): every tool, as a CLI command and over MCP, with its schema.
- Engineering record: [design RFC](docs/RFC.md), [build plan](docs/PLAN.md), [findings log](docs/FINDINGS.md).

## Paper and citation

Santos, F. S. C. dos (2026). *OmniGraph: Local-First Polyglot Code Graphs and Change-Aware Notes for Coding Agents*. Preprint, Zenodo. <https://doi.org/10.5281/zenodo.25537374>

```bibtex
@misc{santos2026omnigraph,
  author    = {Santos, Felipe Stefani Correia dos},
  title     = {{OmniGraph}: Local-First Polyglot Code Graphs and Change-Aware Notes for Coding Agents},
  year      = {2026},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.25537374},
  url       = {https://doi.org/10.5281/zenodo.25537374}
}
```

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). Released under the [MIT License](LICENSE).
