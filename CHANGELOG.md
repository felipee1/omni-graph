# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [1.4.1] - 2026-12-08

### Changed

- The `omnigraph` agent skill (`SKILL.md`, installed by `omni setup`) is trust-first: start with one `omni brief`, stay
  in `omni impact`, `read`, `search`, `trace` and `get` for lookups, do not list directories, grep broadly or read
  sibling and config files unless `omni` comes back empty, read a whole file only before editing it, and run
  `omni sync` only when another query follows an edit. In single-run smoke tests on one task, agents made fewer file
  reads and no end-of-task sync at equal correctness. Rerun `omni setup --force` to replace an installed copy.

### Added

- `omni --version`.

## [1.4.0] - 2026-12-08

First tagged release since 1.0.0: it ships everything in the 1.1.0 to 1.3.2 sections below.

### Upgrade note (breaking change for MCP users)

`mcp` is no longer installed by default. If you use `omni mcp` or `claude mcp add omni -- omni mcp`, reinstall with
the extra: `uv tool install "omni-graph[mcp] @ git+https://github.com/felipee1/omni-graph"` (or `[all]`). Without it
`omni mcp` prints that command and exits with code 1. Agents can instead use the CLI and the skill (`omni setup`).

### Added

- Query commands for agents without MCP: `omni brief` (`--intent`), `omni impact` (`--depth`), `omni search`
  (`--limit`, `--kinds`), `omni read`, `omni trace <start> <end>` and `omni get`. They use the running daemon
  (started on first use, as `omni mcp` does), print the same text as the MCP tools (`omni read` prints the source
  span), default the workspace to the current directory and take `--json` for the raw response.
- CLI-first by default: the official `omnigraph` Agent Skill (`src/omni/skills/omnigraph/SKILL.md`, also at
  `.claude/skills/omnigraph/SKILL.md` in this repository) and `omni setup [--agent claude|antigravity|cursor|all]
  [--scope global|project] [--path DIR] [--mcp] [--force]`, which installs it for Claude Code, Antigravity and Cursor.
  `omni setup` writes no MCP configuration unless `--mcp` is passed.

### Changed

- **Breaking:** `mcp` is now an optional extra. Install `omni-graph[mcp]` (or `[all]`) to keep using `omni mcp`;
  without it `omni mcp` prints the install command and exits with code 1. The query commands never import `mcp`.
- CI tests the committed calibration (no refit in CI); the brief-ratio fit keeps the shipped value unless a new one
  beats it by more than one training query. GitHub-runner latency (P1, P2) is reported, not gated. The nightly job
  is split into perf, five mutation shards (mutmut 3) and one goals job.

## [1.3.2] - 2026-12-07

### Changed

- `omni_impact` returns verifiable evidence for each known dependent: `path`, `lines`, `signature`, `confidence`
  and the call, route or topic `evidence_line` read from disk (comments skipped; omitted when the source is absent).
  The traversal path is now `via`. `schemas` lists the `.proto` and OpenAPI sections that specify the contracts
  involved; `coverage` lists the indexed languages and counts unindexed code files under the registered roots.

## [1.3.1] - 2026-12-07

### Fixed

- gRPC clients link only to their own stub's contract (Go struct fields, TypeScript `new` clients, Python stubs).
- Kafka produce and subscribe calls, keyed topics and topic constants resolve `kafka:` contracts in Go, Java,
  Kotlin, C#, C++ and Rust. Kotlin companion objects are extracted. Extractor version 5.

### Added

- `omni_impact` on a contract returns its providers and consumers.

## [1.3.0] - Unreleased (shipped in 1.4.0)

### Changed

- Symbol cards add raised exception types and error or log messages (at most 240 characters); the FTS index holds
  the first 1,500 characters of each function body, not embedded. Extractor version 4 (a full re-extract on sync).
- Search and brief: test files (x0.45) and CI or issue-template files (x0.25) rank lower unless the query asks about
  tests or CI; the reranker also reads a 300-character excerpt of the function body around the first query
  term missing from the card.
- Queries up to 8,000 characters. Long queries are embedded and reranked as their head plus their traceback lines;
  FTS keeps every identifier and the 32 most frequent other words.

## [1.2.0] - Unreleased (shipped in 1.4.0)

### Added

- Go, Java, Kotlin, C#, C++ and Rust: symbols, calls, imports (Go packages, JVM packages, C++ local includes, Rust
  `crate::` paths), annotations, base types and comment-insensitive AST hashes through one table-driven extractor.
  Grammars are optional extras (`langs`, or `go`, `java`, `kotlin`, `csharp`, `cpp`, `rust`); `omni doctor` reports them.
- JavaScript (`.js`, `.jsx`, `.mjs`, `.cjs`) through the TypeScript extractor; minified `*.min.*` files are skipped.
- gRPC contracts from `.proto` files: servers and stubs in every supported language link to `grpc:<pkg.Service>/<Method>`.
- HTTP routes and clients in the new languages (Spring, ASP.NET, Ktor, net/http, gin/chi/echo, axum, actix).
- OpenAPI operations (local or external, JSON or YAML) are `http:` contracts with `specifies` edges.

### Changed

- Faster indexing: embedder batch 8 (1.8x the throughput of 32 on a 6-core CPU); `link_docs` computes related
  projects once per project (6x faster at 256k chunks); schema migration 4 adds covering indexes so a changed sync
  reads 83 MB instead of 347 MB at 30 repositories. Extractor version 3: existing environments re-extract on the next sync.

### Performance

| Measure (256k chunks, 30 repos, this machine) | Before | After | Target |
| --- | --- | --- | --- |
| Cold extract + embed | ~29 min | 17.9 min (1.6×) | ≥ 2.5×: missed |
| Cold `link_docs` | ~20 min (1,219 s) | 1.9 min (116.5 s, 10.5×) | ≥ 4×: met |
| Total cold index | ~49 min | 20.8 min (1,251 s, 2.35×) | — |
| Peak RAM while indexing | 1,037 MB | 944 MB | ≤ 1,050 MB: met |
| `sync_no_change` | 0.72 s | 0.62–0.67 s | — |
| `sync_10_files` | 8.97–9.3 s first, 1.2 s repeated | 1.11–1.66 s first after build; 83 MB read (was 347 MB) | ≤ 5.0 s: met |
| `omni_brief` P50 / P95 / P99 | 105 / 204 / – ms | 115 / 212–214 / 242–245 ms | P95 ≤ 250 ms: met |
| Daemon RSS after 1,000 briefs | 574 MB | 578–579 MB | ≤ 600 MB: met |

### Known limitations

- gRPC message-field containment is not scored yet: gRPC links use service and method.

## [1.1.0] - Unreleased (shipped in 1.4.0)

### Added

- Lazy auto-sync: `omni_brief` and `omni_search` pick up edited code, docs, rules and skills in the active workspace
  without `omni sync` (rate-limited by `auto_sync_seconds`, default 30); changes are searchable lexically at once and
  embedded and linked by the daemon in the background. `omni doctor` reports `pending_embed`.
- `omni_ingest_external` (background job) and `omni ingest`: web pages, Markdown files and OpenAPI specs (JSON or YAML) from
  outside the repositories, with SSRF protection, size and time limits, conditional refresh (`omni refresh`, also run
  by `omni sync`), removal after three failed refreshes, and `ttl_hours` expiry enforced at read time.

### Changed

- 12 MCP tools (`omni_write_skill` and `omni_ingest_external` added since the 11 of the RFC).

### Known limitations

- Operations of an external OpenAPI spec are searchable sections; making them contract providers for code that calls
  them is planned for v1.2.

## [1.0.0] - 2026-12-02

First public release.

### Added

- Local knowledge graph over code, documentation, rules and learned knowledge: one SQLite file per environment,
  versioned nodes with stable IDs, typed edges with evidence and trust.
- Extraction with tree-sitter for Python and TypeScript, plus Markdown and configuration files; incremental sync that
  skips unchanged files and marks knowledge stale when the anchored code's syntax tree changes.
- Cross-repo contracts (HTTP and Kafka) matched with Fellegi–Sunter linkage; documentation linked to code by anchors,
  dense candidates and a calibrated cross-encoder.
- Retrieval with BM25, dense search, reciprocal rank fusion, a calibrated reranker with a relevance floor, trust
  weighting, bounded personalised PageRank expansion with explanation paths, and MMR packing.
- MCP server with `omni_brief` (Markdown brief within a token budget chosen by intent), `omni_search`, `omni_get`,
  `omni_read_symbol`, `omni_impact`, `omni_trace`, knowledge write tools, feedback, a review queue and
  `omni_write_skill` (writes and indexes a skill playbook on request, refusing near-duplicates and silent overwrites).
- Knowledge write path with NLI-based deduplication and conflict detection, and an `ADJUDICATE` band left to the agent.
- Sleep consolidation behind gates G1–G6 with exact rollback.
- `omni export` and `omni import` for team onboarding (snapshot without personal logs, or a knowledge-only pack).
- `omni sql` (read-only), `omni promote`, `omni doctor`, and a daemon that releases the NLI model when idle.
- Benchmark (`omni bench`), goals (`omni goals`), an agent arena with exact token and context accounting, and a
  five-day workweek benchmark.

### Known limitations

- Portuguese queries in the multilingual profile miss one expected item (UC06).
- One paraphrase pair is stored twice because the NLI model rates it neutral (UC24).
- A rule that contradicts existing knowledge in different words is not always flagged at write time; unconfirmed
  rules are never shown as mandatory.
- At 30 repositories, the first sync after 10 changed files can take about 9 s on a cold disk cache (1.2 s warm).
- Ingesting external documents and URLs (`omni_ingest_external` in the RFC) is deferred to v1.1.

[1.4.1]: https://github.com/felipee1/omni-graph/releases/tag/v1.4.1
[1.4.0]: https://github.com/felipee1/omni-graph/releases/tag/v1.4.0
