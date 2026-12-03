# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [1.1.0] - Unreleased

### Added

- Lazy auto-sync: `omni_brief` and `omni_search` pick up edited code, docs, rules and skills in the active workspace
  without `omni sync` (rate-limited by `auto_sync_seconds`, default 30); changes are searchable lexically at once and
  embedded and linked by the daemon in the background. `omni doctor` reports `pending_embed`.
- `omni_ingest_external` (background job) and `omni ingest`: web pages, Markdown files and OpenAPI JSON specs from
  outside the repositories, with SSRF protection, size and time limits, conditional refresh (`omni refresh`, also run
  by `omni sync`), removal after three failed refreshes, and `ttl_hours` expiry enforced at read time.

### Changed

- 12 MCP tools (`omni_write_skill` and `omni_ingest_external` added since the 11 of the RFC).

### Known limitations

- OpenAPI YAML specs are refused (no YAML parser on the dependency allow-list); convert them to JSON.
- Operations of an external OpenAPI spec are searchable sections; they are not yet contract providers for code that
  calls them.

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

[1.1.0]: https://github.com/<your-username>/omni-graph/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/<your-username>/omni-graph/releases/tag/v1.0.0
