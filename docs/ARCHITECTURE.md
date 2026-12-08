# Architecture (as built)

This document describes the code as built, updated through v1.4.1. The design rationale, alternatives and decision log are in the
[RFC](RFC.md); where the code differs from the RFC, this document says so. Formulas are in
[ALGORITHMS_AND_REFERENCES.md](ALGORITHMS_AND_REFERENCES.md).

## 1. Process model

```mermaid
flowchart LR
    IDE[IDE agent] -- stdio MCP --> P[omni mcp<br/>proxy]
    P -- HTTP 127.0.0.1 + token --> D[omni daemon<br/>Service]
    SH[agent shell: omni brief / impact / read ...] -- HTTP 127.0.0.1 + token --> D
    CLI[omni CLI] --> S[Service in process]
    D --> DB[(envs/&lt;env&gt;/omni.db)]
    S --> DB
    D --> W[Writer thread<br/>FIFO log queue]
    W --> DB
```

- **`omni mcp`** is a thin stdio proxy. It starts the daemon on first use (detached, breaking away from the IDE's job
  object where the OS allows it) and forwards tool calls. `omni_brief` returns plain Markdown; other tools return
  compact JSON.
- **Query commands** (`omni brief`, `impact`, `search`, `read`, `trace`, `get`) are the default agent interface.
  They call the same daemon route as the proxy (`client.py`, which never imports `mcp`) and print the same text, so
  an agent with only a shell gets the answers without an MCP server or tool schemas. `omni setup` installs the
  `omnigraph` Agent Skill for Claude Code, Antigravity and Cursor. The MCP proxy (`mcp.py`) is optional: it needs
  the `omni-graph[mcp]` extra. The workspace defaults to the current directory; `--json` prints the raw response.
- **The daemon** (`daemon.py`) is a `ThreadingHTTPServer` bound to `127.0.0.1` on a random port. Its port, pid and a
  random token are written to `daemon.json`; every request must carry the token. Tool calls are serialised by a lock.
  The NLI model is released after 300 s idle (`nli_idle_seconds`) and reloaded on demand.
- **`Service`** (`envs.py`) owns configuration, the registry (`registry.json`: repository root to environment), one
  SQLite connection per environment, the shared models and the in-memory vector index.
- **The writer** (`logs.py`) is one thread with a FIFO queue. Retrieval logs and other bookkeeping are written there,
  each job inside `BEGIN IMMEDIATE`, so briefs never wait on disk writes.

## 2. Storage

One SQLite file per environment (`~/.omni-graph/envs/<env>/omni.db`) in WAL mode, `STRICT` tables, foreign keys on.

| Table | Holds |
| --- | --- |
| `projects`, `extraction_units` | registered repositories; one row per indexed file with size, mtime, content hash, extractor version, extracted `refs` |
| `nodes`, `node_revisions` | typed nodes with a stable ID and canonical key; every content change is a new revision (body, fields, AST hash, span) |
| `chunks`, `chunk_vectors`, `chunks_fts` | text chunks per revision; f16 embeddings; FTS5 index written in the same transaction |
| `edges`, `edge_evidence` | typed edges with Beta trust; every edge keeps the evidence (method, producer, unit, detail) that supports it |
| `aliases` | old ID to new ID after merges, renames and supersessions |
| `link_candidates` | uncertain links waiting for review |
| `unit_mentions` | per-file cache of contract mentions, so a sync re-derives only changed files |
| `retrievals`, `retrieval_items`, `feedback` | what each brief showed and the verdicts on it |
| `jobs`, `batches` | review queue and applied consolidation batches (for rollback) |
| `meta`, `schema_migrations` | `vector_epoch` (bumped on every revision write) and schema version |

- **Migrations.** 1: initial schema. 2: indexes on `nodes(current_rev)`, `nodes(kind, state)`, `nodes(title)`,
  `edges(predicate, state)`, `feedback(target_id, verdict)`. 3: `unit_mentions`. 4: covering indexes
  `edge_evidence(producer, unit_id)` and `nodes(kind, state, project_id, subtype, canonical_key)`, so a changed sync
  reads indexes instead of whole tables. The schema file is idempotent, so a migration re-runs it and records its
  version.
- **Tombstones.** Deleting a file tombstones its nodes (`state = 'tombstoned'`) and removes their chunks and edges;
  IDs are never reused and aliases keep old references working.
- **Vectors.** Stored as f16 per chunk and model; held in memory as one float32 matrix rebuilt only when `vector_epoch`
  changes. Search is an exact matrix-vector product (no approximate index at 256k vectors).

## 3. Ontology

Node kinds: `project`, `file`, `symbol`, `section`, `document`, `contract`, `external_system`, `package`, `claim`,
`skill`, `mode`, `session`, `log_template`. Claims carry a subtype (`rule`, `gotcha`, `decision`, `fact`,
`procedure`) and a state (`proposed`, `active`, `stale`, `superseded`, `tombstoned`).

Predicates (each with domain, range, direction and per-intent weights): `contains`, `imports`, `calls`, `inherits`,
`implements`, `references`, `exposes`, `produces`, `consumes`, `specifies`, `documents`, `mentions`, `about`,
`governs`, `refines`, `contradicts`, `supersedes`, `derived_from`, `provides`, `hosted_on`, `observed_in`.

## 4. Extraction and reconciliation

- **Scan.** Each sync walks the registered roots; a file whose size and mtime are unchanged is skipped, otherwise its
  content hash decides.
- **Extractors.** Python and TypeScript/JavaScript through tree-sitter (symbols, calls, imports, decorators, routes,
  env reads). Go, Java, Kotlin, C#, C++ and Rust through one table-driven extractor (`extract/generic.py`, one
  `LangSpec` per language in `extract/langs.py`): symbols, spans, calls, imports, annotations, base types and a
  comment-insensitive AST hash. Their grammars are optional extras loaded lazily; a missing or ABI-incompatible
  grammar skips those files and `omni doctor` reports it under `grammars`. Markdown (sections, front matter, rules,
  skills, claims); configuration (YAML, `.env`, JSON, OpenAPI operations in JSON or YAML); `.proto` services.
- **Reconciliation** (`reconcile.py`) diffs each unit's new extraction against stored nodes by canonical key: unchanged
  nodes keep their revision, changed ones get a new revision, missing ones are tombstoned, renames are detected by
  content hash. Each node keeps an AST hash; a change in the AST hash of an anchored symbol marks the claims about it
  `stale`, while formatting-only changes do not.
- **Resolution.** Calls and imports are resolved within and across projects through a symbol table; ambiguous calls
  become link candidates.
- **Resumable.** The scale build can be stopped and restarted; extraction is committed per file and linking runs again
  while `pending_links` is set.
- **Lazy sync** (`autosync.py`). `omni_brief` and `omni_search` rescan the repository holding the workspace and the global
  sources at most every `auto_sync_seconds` (config, default 30, 0 disables); an unchanged scan writes nothing. Changed
  files are reconciled without vectors, so FTS5 finds them at once, and an `embed` job is queued. A lexical hit whose
  chunk has no vector yet gets the dense channel's credit at its lexical rank, so it still reaches the reranker. The
  daemon drains `embed` jobs between requests (32 chunks per step), then links the changed units. `omni add` and
  `omni sync` stay fully synchronous; `omni doctor` reports waiting chunks as `pending_embed`, not as findings.

### External sources (`external.py`, `ingest.py`)

- `omni_ingest_external` queues an `ingest` job (leased, visible in `omni_review_queue kind=jobs`); `omni ingest` runs
  the same function synchronously. Sources are http(s) URLs or absolute paths to `.md`, `.html` or OpenAPI `.json`/`.yaml` files.
- Fetching: only http and https; every host, including each redirect target, must resolve to public addresses only
  (`ipaddress.is_global`, IPv4-mapped IPv6 unwrapped); 30 s timeout; 10 MB cap; `If-None-Match` and
  `If-Modified-Since` on refresh.
- Extraction: HTML through trafilatura to Markdown sections (`doc:external:<name>#...`); Markdown directly; OpenAPI
  JSON or YAML (PyYAML `safe_load`) with `$ref` resolved by jsonref into one section per operation (`external:<name>#POST /path`).
- Storage: an `extraction_units` row with no project, `role = 'external'`, the URL (or `external:<name>`) as locator,
  name, source, tags, ETag, Last-Modified and failure count in `refs`, and `expires_at` from `ttl_hours`.
- Refresh (`omni refresh`, and every `omni sync`): 304 or identical content touches `refreshed_at` only; changed
  content is reconciled by canonical key (unchanged sections keep their IDs); three failures in a row, or expiry,
  tombstone the unit with its chunks, vectors and edges. Retrieval hides expired units at read time.

## 5. Linking

**Cross-repo contracts.** HTTP routes and clients, Kafka producers and consumers, and gRPC servers and stubs become
mentions (`grpc:<package.Service>/<Method>`, named from the `.proto`; gRPC mentions that match no rpc of a spec and no
other side are dropped). Every operation of an active OpenAPI spec and every rpc of a `.proto` is a contract with a
`specifies` edge from its section, kept while the spec is active. A provider and a
consumer are matched with Fellegi–Sunter log-odds over value, broker, schema, method and naming features, fitted by
MAP-EM on the labelled set, with κ = 0.85 damping when the broker is unresolved. Link at P ≥ 0.80, candidate between
0.40 and 0.80. Mentions are cached per file in `unit_mentions`.

**Documentation to code**, in three stages:

1. Deterministic anchors: code spans naming a known symbol, route strings matching a contract, topic names
   (`mentions`/`documents`, p = 0.95), plus the symbols behind a documented contract.
2. Candidates: for each section, the nearest cards by dense similarity (computed 64 sections at a time), restricted to
   the section's project and the projects it imports or calls.
3. Scoring: the reranker scores each (section, card) pair; Platt scaling with a cosine term maps it to a probability.
   Above τ_hi the link is written; between τ_lo and τ_hi it becomes a review candidate.

## 6. Retrieval and the brief

`omni_brief` runs these stages:

1. **Recall.** Exact-name seeds (title or canonical key), FTS5 BM25 (top 1,000 ranked by BM25, then the first 50 live
   ones) and dense search (top 100 chunks), fused by weighted RRF (k = 60).
2. **Rerank.** Test files (×0.45) and CI or issue-template files (×0.25) are demoted unless the query asks about tests
   or CI. The top 15 nodes are scored by the cross-encoder on the card plus a 300-character body excerpt around the
   first query term the card lacks, and calibrated with Platt scaling; items below τ_rel are dropped, so an out-of-domain question gets an empty brief. Queries over 1,800 characters are embedded and
   reranked as their head plus their traceback lines (1,600 characters); FTS keeps every identifier and the 32 most
   frequent other words.
3. **Trust.** Scores are multiplied by a trust factor from each item's Beta lower confidence bound and state.
4. **Graph expansion.** Bounded personalised PageRank by push from the top seeds (α = 0.2, ε = 10⁻³, at most 500
   pushes), then best-first search on −log edge weights for the exact path shown next to each expanded item.
5. **Packing.** Mandatory rules (active or stale rules that govern the touched paths, for edit intent), then skills as one-line
   manifests, knowledge and code; MMR (λ = 0.75) for diversity; a token budget by intent (recall 1,500, understand
   2,000, edit, debug and explore 2,500) unless the caller sets one. A proposed rule is never mandatory: it is shown as
   knowledge with a `[proposed, unverified]` badge.

The RFC specifies 25 reranked candidates; v1.0.0 and later rerank 15 ([FINDINGS](FINDINGS.md)).
Symbol cards carry the raised exception types and error or log messages (at most 240 characters); the FTS index also
holds the first 1,500 characters of each function body, which is never embedded.

## 7. Knowledge: write path and deduplication

`omni_propose_knowledge` blocks candidates (dense top matches above a similarity floor plus claims sharing an
anchor), then classifies the draft against each with an NLI cross-encoder (`nli-deberta-v3-base`, FP32, both
directions). Fitted thresholds: entailment 0.981, contradiction 0.70, relatedness 0.68. Durations are normalised to
days and conflicting numbers block equivalence. The recommendation is `CREATE`, `NOOP`, `ENHANCE`, `MERGE`,
`SUPERSEDE`, `CONFLICT` (the commit must then choose `SUPERSEDE`, `CREATE` or `REJECT`) or `ADJUDICATE` (the uncertain
band, left to the agent). `omni_commit_knowledge` applies the chosen operations; claims start `proposed` and become
`active` on confirmation or through trust.

## 8. Sleep consolidation and rollback

`omni sleep` works on a snapshot taken with the SQLite online backup API, prepares operations, and applies them with
compare-and-set on each node's revision and state, so concurrent edits are never overwritten:

- Near-exact merges of proposed claims with identical anchors are applied automatically; everything else becomes a
  review item (`omni_review_queue`).
- Skills are consolidated by complete-link clustering (0.5 × manifest cosine + 0.5 × section overlap, cut 0.67).
  New ones written by `omni_write_skill` are checked first: a manifest cosine of 0.65 or more against an existing
  skill returns `similar_skill` with the matches, so the agent updates that skill instead; the file is written
  atomically and only that file is reconciled, so it is live without `omni sync`.
- Gates: G1 coverage and G2 faithfulness flag; G3 consistency flags a conflict and blocks auto-apply (an approval can
  override it); G4 grounding (invented names or paths) rejects; G5 history; G6 size ratio.
- Every applied batch records the rows and files it touched; `omni rollback <batch>` restores them byte-identically,
  newest batch first, including re-pointed feedback.

## 9. Trust, freshness and self-improvement

Nodes and edges carry a Beta(α, β) trust; feedback adds decayed evidence and the lower confidence bound drives
ranking. Learned claims also lose weight with age unless they are re-verified, and anything anchored to code turns
stale when the code's syntax tree changes. Reranker and linker calibration,
brief cut-offs and contract parameters are refit on training splits only.

## 10. Team sharing

`omni export` writes either a snapshot (online backup; `retrievals`, `retrieval_items` and `jobs` removed; `VACUUM`ed;
profile and model recorded in an `export_info` table) or a JSONL pack of active claims. `omni import` checks the
profile and model, copies the snapshot, remaps every project to the newcomer's clones in both the registry and
`projects.root_path`, leaves uncloned projects queryable, and runs `omni doctor`. See [TEAM_SHARING.md](TEAM_SHARING.md).

## 11. Models

| Profile | Embeddings | Reranker | NLI |
| --- | --- | --- | --- |
| `en` | bge-small-en-v1.5 (INT8 ONNX) | ms-marco-MiniLM-L-6-v2 (INT8) | nli-deberta-v3-base (FP32) |
| `multilingual` | multilingual-e5-small (INT8) | mmarco-mMiniLMv2-L12-H384-v1 | mDeBERTa-v3-base-xnli |

Models are downloaded once by `omni init` with pinned revisions and SHA-256 checks, and run with ONNX Runtime on CPU.

## 12. Module map

| Area | Modules |
| --- | --- |
| Interface | `cli.py`, `client.py`, `setup.py`, `skills/`, `mcp.py`, `daemon.py`, `tools.py`, `schemas.py` |
| Environments and storage | `envs.py`, `store.py`, `schema.sql`, `logs.py`, `vectors.py`, `clock.py` |
| Indexing | `scan.py`, `extract/`, `reconcile.py`, `resolve.py`, `ontology.py`, `records.py`, `link/` |
| Retrieval | `retrieve.py`, `graph.py`, `brief.py`, `briefing.py`, `impact.py`, `proof.py`, `trust.py`, `feedback.py` |
| Knowledge | `knowledge.py`, `commit.py`, `merging.py`, `sleep.py`, `gates.py`, `batches.py` |
| Operations | `operations.py` (read-only SQL, promotion), `doctor.py`, `sharing.py`, `models.py`, `skill_write.py` |
| Freshness and external sources | `autosync.py`, `external.py`, `ingest.py` |
| Benchmark | `bench/` |
