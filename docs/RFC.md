# OmniGraph v2.0 — Final Architecture (signed off)

Nov 30, 2026 · @D R P

## 1. Summary

OmniGraph v2 is a local-first, open-source knowledge engine for IDE agents, written in Python and served over MCP. It stores code structure, cross-repo contracts, documentation and learned knowledge as one typed, versioned graph, with one SQLite file per environment. The IDE agent does all generative reasoning, so no API key is required. It answers a pre-task brief in under 250 ms at P95 on a laptop CPU, and nothing in it changes without evidence, provenance and a rollback path.

This RFC merges two proposals through three review rounds. **Proposal A** is the target architecture written after the first audit (Python, single store, reconciliation, linking pipeline). **Proposal B** is the other architect's v2 RFC (per-environment databases, IDE-agent reasoning, Fellegi–Sunter contracts, sleep consolidation). Both architects signed off this version on 2026-11-30. The decision log (section 2) records where each choice came from; rows changed or added in the final round are marked "final round", and several of them rest on measurements made during review (sections 2 and 17). The language is Python because the design is not yet proven; section 4 states the conditions under which parts move to Rust.

### Goals

1. Give an IDE agent, before it acts, the rules, knowledge, code locations and cross-repo impact that matter for the task, within a fixed token budget.
2. Keep that information correct as code and documents change: stale facts are flagged or retired automatically.
3. Turn what agents and users learn into concise, deduplicated, trustworthy knowledge, without silent overwrites.
4. Install with one command on Windows, macOS and Linux, and work without API keys.
5. Prove every claim above with a reproducible benchmark.

### Non-goals for v2.0

- Real-time multi-user sync. Teams share knowledge through git-tracked rule and skill files and exported packs.
- Full compiler-grade type resolution for every language. SCIP indexes are ingested when present; tree-sitter is the default.
- Hosting or calling LLMs inside the core. An optional local or hosted LLM backend exists only for unattended consolidation.

### Operating envelope

| Dimension | Target |
| --- | --- |
| Platforms | Windows 10+, macOS 13+ (Intel and Apple silicon), Linux glibc x86-64 and arm64 |
| Install | `uv tool install omni-graph` or `uvx omni-graph` in an MCP config; `omni init` downloads models (\~200–600 MB by profile) |
| Scale per environment | 5–50 repositories, up to 2M lines of code, up to 200k symbols, 50k knowledge and document chunks, 1M edges |
| `omni_brief` latency | P95 ≤ 250 ms, target 150 ms, on a 4-core laptop CPU with reranking and graph expansion |
| Incremental update | changed files reflected in under 5 s for a typical commit (parse + embed changed symbols) |
| Memory | daemon steady state ≤ 700 MB with models loaded; NLI model loaded lazily |
| LLM | none required; reasoning supplied by the IDE agent; optional backend for unattended consolidation |

### Core invariants

Each is enforced by code and checked by an automated test (section 16).

1. **One ACID boundary per environment.** Nodes, revisions, edges, text, FTS and vectors for an environment live in one SQLite file, `PRAGMA foreign_keys=ON`. No second store exists to drift.
2. **Physical isolation.** Each environment is its own database file, and global rules and skills are copied into it from files rather than attached. A query bug cannot return another environment's data.
3. **Stable identity.** Entity IDs never change when content changes; content hashes identify revisions.
4. **Closed, typed ontology.** Every predicate declares domain, range, direction, a producer and a traversal weight per intent. Undeclared triples are rejected on write.
5. **Provenance on every fact.** Every edge and revision records method, producer, version and evidence.
6. **Sources define derived facts.** Re-extracting an unchanged source writes nothing; a changed or deleted source retires exactly its old facts.
7. **Exposure is neither trust nor distrust.** Being retrieved changes no score and triggers no write.
8. **Similarity proposes, classification decides.** No merge, link or conflict is decided by a cosine threshold alone.
9. **Every automated change is a revision in a batch** that can be rolled back, and a change prepared from a snapshot applies only if its base revision is still current.
10. **Scope comes from the request.** No process-wide variable decides which environment a call reads.

## 2. Decision log

Each row is a decision the reviewer can challenge independently. "Origin" says which proposal it came from: A, B, both, or new in this RFC (usually a fix for a flaw found in A or B). "Final round" marks decisions changed or added in the last review round.

| # | Decision | Chosen | Rejected alternatives | Origin | Reason |
| --- | --- | --- | --- | --- | --- |
| D1 | Language | Python 3.12, typed (mypy strict, pydantic v2) | Rust now; Rust core + Python | A | Design unproven; benchmark-driven iteration, ML and parsing libraries, contributor reach. Hot paths are already native (SQLite, ONNX Runtime, tree-sitter, numpy). Rust via PyO3 on measured triggers (section 4) |
| D2 | Distribution | `uv tool install` / `uvx`, prebuilt wheels only; signed standalone binary (PyApp) in v2.1 | PyInstaller binary; unsigned PyApp binary in v2.0 | new, confirmed by B in final round | MCP users already use `uvx`; no compiler on install; unsigned binaries trigger SmartScreen and Gatekeeper warnings |
| D3 | Store | SQLite WAL, STRICT tables, FKs on, epoch-ms integer timestamps | ChromaDB + SQLite; Postgres | both (timestamps from B) | One transaction boundary ends dual-store drift; integer time ends string-comparison TTL bugs |
| D4 | Isolation | One SQLite file per environment; global rules, skills and modes kept as `.md` files in `global/sources/` and copied into each environment by reconciliation | Scope column in one file; global database attached read-only (earlier draft) | B, final round | Physical isolation that a query bug cannot break, with every foreign key, FTS statistic and vector in one file. The copied files total well under 1 MB |
| D5 | Promotion to global | Atomic write of a `.md` file with `origin_id` front matter into `global/sources/`; reconciliation copies it everywhere | `xref` soft references and a two-transaction promotion (earlier draft) | final round | No cross-database stitching in retrieval, traversal or impact, and no partial-failure state to repair |
| D6 | Vector search | f16 vectors in SQLite for storage; in memory an f32 matrix at 384 dimensions up to 100k vectors; above that, 256-dimension f32 vectors or a disposable int8 HNSW cache, chosen by benchmark | sqlite-vec; ChromaDB; f16 matrix in memory with block conversion | B, layout final round | Measured at 200k×384: f32 29 ms, f16 converted in blocks 97–134 ms, f32 at 256 dimensions 17 ms (section 17) |
| D7 | Lexical search | FTS5 BM25 with field weights and a pre-split `text_split` column | dense only | both | Exact identifiers, routes and error codes fail in dense retrieval |
| D8 | Models | Benchmark-selected per profile (`en`, `multilingual`): bi-encoder, cross-encoder reranker, NLI cross-encoder, INT8 ONNX; `omni init` offers the profile from the share of non-English text | one fixed English set; `bge-reranker-v2-m3` | new, final round | \~568M-parameter rerankers cost on the order of a second per brief on CPU |
| D9 | Code structure | tree-sitter by default; SCIP index ingested when present | SCIP required; tree-sitter only | new | SCIP needs per-language toolchains and working builds; tree-sitter alone guesses calls. Confidence comes from measured precision per resolution method |
| D10 | Change detection | Content-hash reconciliation per extraction unit; directory scan (mtime + size, then hash) on sync and lazily for the active workspace; git only as a rename hint | `git diff` since last commit; a file watcher as the source of truth | A, scanning final round | Covers uncommitted edits, non-git folders, docs and URLs; Windows watchers drop events when their buffer overflows |
| D11 | Ontology | Closed predicate table with domain, range, direction, producers and per-intent weights; CI checks coverage; no `relates_to` or `similar_to` | closed enum only | A | An enum alone allows predicates nobody produces or traverses (a v0.8 failure) |
| D12 | Edge provenance | Separate `edge_evidence` rows (many per edge) with a cached combined confidence on the edge | one provenance column | new (fixes B) | An AST edge later confirmed by a user keeps both pieces of evidence; deleting one source keeps the edge while others support it |
| D13 | Doc ↔ code linking | Deterministic anchors → candidate generation over symbol cards → calibrated cross-encoder → agent adjudication of the uncertain band | anchors at commit time only (B); hosted-LLM verification (A) | A, with B's agent model | B left `documents` without a producer; A needed API keys |
| D14 | Cross-repo contracts | Canonical contract nodes + Fellegi–Sunter linkage; m/u fitted by MAP-EM with Beta/Dirichlet priors from the labelled fixture; correlation damping κ when the broker is unresolved | exact keys only (A); hand-set weights (B); unregularised EM | B, fitting method new and final round | Probabilistic linking handles env vars and templates; unregularised EM collapses with the 5–15 true matches a typical environment has |
| D15 | Shared libraries across repos | Manifest-based package resolution (`pyproject.toml`, `package.json`, `go.mod`, …) | not covered (B) | new | Shared-library imports are the most common cross-repo dependency |
| D16 | Fusion | Weighted RRF, then calibrated cross-encoder probability | raw-score blends; learning-to-rank in v2.0 | both | Rank fusion needs no common scale; LTR needs label volume a single user will not produce |
| D17 | Final score | Calibrated relevance × bounded trust factor; freshness only for unconfirmed claims; no impression term | multipliers with impression penalty (B); log-linear with LTR (A) | new, accepted by B in final round | An impression penalty sinks the most-retrieved rules when feedback is sparse |
| D18 | Graph expansion | Bounded personalised PageRank (push) over the 2-hop seed neighbourhood, loaded in one batch, damped by target in-degree and normalised per query, for scores; best-first search with (node, depth) labels on the same in-memory subgraph for exact explanation paths | best-first energy alone; PPR with parent pointers; BFS (v0.8) | both, final round | PPR sums evidence over several paths; a separate exact pass gives true strongest paths in under a millisecond |
| D19 | Knowledge unit | Structured atomic claim (when/do/avoid/why/example/scope/anchors) with stable ID | free text | both | Canonical slots reduce paraphrase variance and keep examples from being split off |
| D20 | Write decisions | Bidirectional NLI on the 5 closest candidates classifies; IDE agent adjudicates conflicts and merges | thresholds on cosine; hosted LLM; NLI over all 15–30 blocked candidates | both (agent from B), candidate cap final round | Deterministic and cheap; 30–60 passes of a base-size model would take seconds per write |
| D21 | Dedup clustering | Connected components over equivalence edges, then complete-link verification | single-link union-find (v0.8); co-retrieval clustering (B) | new | Single link chains dissimilar items; co-retrieval mirrors the ranker's own bias |
| D22 | Trust | Beta reputation per claim and per edge; ranking on the lower bound; evidence decay by source: none for git-tracked rule files, anchor-driven for code-anchored claims, half-life decay towards the prior for unanchored claims | hit counts (v0.8); "verified never decays" (B); one decay rate for every state (earlier draft) | A, decay split final round | Rule files track their repository; unanchored claims such as "staging uses Redis 6" must lose authority without reconfirmation |
| D23 | Staleness | Anchors record the AST structural hash of the anchored revision; drift marks dependents stale | none | both | Knowledge about code tracks the code |
| D24 | Consolidation | Hot path point-wise; sleep path global; unattended runs work on an online-backup snapshot and apply a diff whose operations carry `base_rev_id` and base state (compare-and-set on both); gated, quarantined, rollback batches | a long savepoint on the live database (earlier drafts) | B, gates and snapshot final round | A long transaction holds the single writer lock for hours and starves WAL checkpoints; compare-and-set stops a night run from overwriting the day's edits |
| D25 | Agent interface | 11 MCP tools, layered disclosure; raw SQL only as the CLI command `omni sql`; pending-review count in the brief footer, processed with `/omni-review` | 12 tools with `omni_query` (earlier draft); agents polling the queue | B, plus `impact` from A; final round | Raw SQL couples prompts to internal tables; agents do not reliably poll queues |
| D26 | Evaluation | Benchmark built first: \~250 seed labels and exact invariants, grown from feedback; a second evaluation on real repositories; paired bootstrap gates | \~1,500 labels before release (earlier draft); none (v0.8) | both, sizing final round | Ships early; real repositories guard against fitting thresholds to the fixture |
| D27 | Vector cache invalidation | Persisted `meta.vector_epoch`, incremented only when `chunk_vectors` changes; in-memory matrix patched by row, compacted at 20% dead rows | `PRAGMA data_version` (earlier drafts of both) | final round | `data_version` is per connection, resets on reopen and changes on any write, so every logged brief would rebuild the matrix (verified on SQLite 3.53) |
| D28 | Full-text index | Normal FTS5 table whose rowid is `chunks.rid` (`INTEGER PRIMARY KEY`), written by the store in the same transaction as chunks | contentless FTS5 maintained by triggers (earlier draft) | final round | Contentless tables refuse `DELETE` (verified); triggers on chunks cannot see title changes on nodes; tables without an integer key can renumber rowids on `VACUUM` |
| D29 | Tombstoning | The tombstone operation explicitly deletes chunks, FTS rows, vectors, edges and evidence; node row and revisions kept 30 days | relying on FK cascades | final round | Tombstoning is an `UPDATE`, which never fires `ON DELETE CASCADE` |
| D30 | Writes on the read path | Retrieval logs go through a FIFO asynchronous writer queue; feedback runs on the same queue and waits for its result | synchronous inserts inside `omni_brief` | final round | A brief must never wait behind an ingestion transaction for the writer lock |
| D31 | Compaction gates | Contradiction (G3) and grounding (G4) block; coverage and faithfulness (G1, G2) flag for review, checked clause by clause against each source claim; approval for every consolidation touching active or verified items in v2.0 | hard 0.75 NLI gates (earlier draft); checks against the concatenated sources | final round | Small NLI models score valid technical paraphrases as neutral; concatenation overflows the 512-token input |
| D32 | Dependencies | No `scipy`, `igraph`, `leidenalg`, `drain3` or `watchdog` in v2.0; Beta quantile and bootstrap in numpy | the earlier component list | final round | Smaller install and fewer native wheels on Windows ARM and musl Linux |
| D33 | Scope of v2.0 | Python and TypeScript; HTTP and Kafka contracts; Markdown and OpenAPI; package manifests | 12 grammars and five contract families | both, final round | Ships; other languages and contract families plug into the same interfaces in v2.1 |

## 3. At a glance

```text
 Code repositories        Docs and contracts         IDE agent sessions
 (tree-sitter, SCIP)      (Markdown, OpenAPI)        (proposals, feedback)
        |                        |                           |
        v                        v                           v
 Reconciliation (content hash per unit; extract, link, embed)   Knowledge write path (propose, NLI, commit/review)
        |                                                         |
        v                                                         v
 Environment database (SQLite: nodes, edges, evidence, claims, FTS5, f16 vectors, trust)  <-- Global sources (.md files, copied in)
        |                                              ^
        v                                              | new revisions
 omni_brief retrieval (BM25 + dense, RRF, rerank, PPR expansion, trust, MMR)    Sleep path (dedup, gates, refits)
        |                                              ^
        v                                              | feedback, outcomes
 MCP daemon and IDE agent (11 tools) ------------------+
```

Source files are reconciled into the environment database; agent knowledge enters only through the propose/commit write path. Reads come from one place, `omni_brief`, and feedback from the agent goes to the sleep path, which writes new revisions rather than editing in place. Global rules and skills are files, copied into every environment's database by the same reconciliation.

## 4. Runtime stack and packaging

One Python package, installed with uv from prebuilt wheels, running one daemon per user. Every dependency must ship wheels for all target platforms; anything that needs a compiler on the user's machine is rejected.

### Components

| Concern | Choice | Notes |
| --- | --- | --- |
| Language | Python 3.12+, `mypy --strict`, pydantic v2 for every record, tool input and tool output | Typed models replace the dict-key typos found in v0.8 (`title` vs `name`, `skill_name`) |
| Distribution | `uv tool install omni-graph` / `uvx omni-graph`, prebuilt wheels only | Signed standalone binaries (PyApp + python-build-standalone) in v2.1 |
| Store | stdlib `sqlite3` (SQLite ≥ 3.40 bundled in CPython wheels), WAL, `foreign_keys=ON`, `busy_timeout=5000`, STRICT tables | No extensions loaded |
| Vectors | f16 BLOBs in SQLite; in memory an f32 `numpy` matrix per environment (384 dimensions up to 100k vectors), patched by row and invalidated by `meta.vector_epoch` | Above 100k: 256-dimension f32 vectors or a disposable `usearch` int8 HNSW cache, chosen by benchmark |
| Lexical | Normal (content-storing) FTS5 table, `unicode61` + `tokenchars "_./:-"`, plus a `text_split` column that splits camelCase and snake\_case; written in the chunk transaction | Exact identifiers and their parts both match |
| Models | `onnxruntime` CPU, INT8 quantised; `tokenizers` (HF, Rust-backed) | Same engine a Rust build would use |
| Code parsing | `tree-sitter` + prebuilt grammars; Python and TypeScript/JavaScript in v2.0 | More languages behind the same extractor interface in v2.1 |
| Optional code resolution | SCIP index reader (`scip` protobuf) | Used only when a repo ships `index.scip` (often produced in CI) |
| Docs | `markdown-it-py`; `trafilatura` for HTML; OpenAPI loaded with `$ref` resolution (`jsonref` / `prance`) |  |
| Change detection | `os.scandir` with mtime + size as a pre-check, then SHA-256 | No file-watcher dependency; scans run on `omni sync` and lazily for the active workspace |
| Near-duplicates | `datasketch` MinHash LSH |  |
| Graph algorithms | In-house bounded PPR push, best-first explanation paths and Yen's K shortest paths | No graph library in v2.0 |
| Statistics | `numpy` only: Beta quantiles by inverting the regularised incomplete beta function; paired bootstrap | No `scipy` |
| MCP | official MCP Python SDK |  |
| Locks and processes | `filelock`, `psutil` | No `fcntl`, `SIGHUP` or `os.kill(pid, 0)` |
| Jobs | durable `jobs` table with lease, heartbeat, retry and dead-letter state | No stuck "running" rows after a crash |
| Deferred to v2.1 | log-template mining (`drain3`), community detection (`igraph` + `leidenalg`) | Kept out of the v2.0 install |

### Model profiles

Models are not hard-coded. Each profile lists candidates; the benchmark (section 16) picks the default per profile, and the choice is recorded with each index so a change triggers a planned re-embed. `omni init` measures the share of non-English text in the registered repositories and offers `en` or `multilingual`. Large cross-encoders such as `bge-reranker-v2-m3` (\~568M parameters) are excluded: they cost on the order of a second per brief on CPU.

| Role | `en` candidates | `multilingual` candidates | Constraint |
| --- | --- | --- | --- |
| Bi-encoder | `nomic-embed-text-v1.5` (Matryoshka, 512d truncation) | `multilingual-e5-small` / `multilingual-e5-base` | input ≥ 512 tokens; chunk to its tokenizer |
| Reranker | `ms-marco-MiniLM-L-6-v2` | `mmarco-mMiniLMv2-L12-H384` | 25 pairs within \~80 ms on 4 cores |
| NLI | `nli-deberta-v3-small` (xsmall if latency requires) | `mDeBERTa-v3-base-xnli` family | loaded lazily; at most 5 pairs per write on the hot path, the rest on the sleep path |

Model licences are checked before a model enters a profile; `omni init` pins versions and SHA-256 checksums and shows the download size before starting.

### Process model

- One daemon per OS user. It owns one **writer thread** per environment database (all writes go through a queue) and a pool of read connections. Retrieval logs are enqueued asynchronously on a FIFO writer queue, so a brief never waits for the writer lock. omni\_feedback runs on the same queue but waits for its own result, so it always runs after the retrieval it refers to and can return what changed.
- Each IDE launches `omni mcp`, a thin stdio proxy that forwards to the daemon on `127.0.0.1` with a per-user token file. The proxy passes the caller's `workspace_path` and session ID; the daemon never reads scope from its own environment variables.
- Shutdown, liveness and locking go through one platform abstraction tested on all three operating systems.

### When parts move to Rust

Rust modules (PyO3/maturin, shipped as wheels) replace a Python component only when a benchmark shows one of these:

1. AST walking and symbol extraction take more than 30% of incremental update time (measured: a 74 KB file parses in 6.4 ms and walks in 6.0 ms in Python; Rust would cut the walk 10–30×).
2. Traversal or result assembly exceeds 20% of the `omni_brief` budget.
3. Install failure rate or daemon memory becomes a top user complaint.

The store, traversal and extraction modules sit behind narrow interfaces so that replacement does not touch the rest.

## 5. Storage, isolation and schema

Each environment is one SQLite file holding everything derived from its repositories, everything learned in it, and a copy of the global rules, skills and modes. Global content is kept as files and reconciled into every environment like any other source, so no query ever spans two databases. Derived caches (vector matrix, HNSW) can be deleted at any time and are rebuilt from SQLite.

### Layout

```text
~/.omni-graph/
  global/sources/         rules, skills, modes and promoted claims as .md files (copied into every environment)
  envs/<env>/omni.db      projects, files, symbols, contracts, docs, claims, edges, text, FTS, vectors, telemetry,
                          plus the reconciled copy of global/sources
  envs/<env>/ann.usearch  optional disposable ANN cache, tagged with the meta.vector_epoch it was built from
  models/<profile>/...    ONNX weights + tokenizer files, pinned by checksum
  config.toml             profile, budgets, optional consolidation LLM
  backups/                SQLite online backups before migrations and nightly
```

The environment is resolved per request: `workspace_path` → walk up to `.omni-graph.toml` → `env`; else the project's registered env; else `default`. A path that cannot be resolved is an error (`scope_unresolved`), never a silent fallback to another environment.

### Writing to global

Promoting a claim, rule or skill to global writes a `.md` file into `global/sources/` atomically (write to a temporary file, then rename). Its front matter carries `origin_id`, the item's ID in the environment it came from, and its structured slots. Reconciliation then copies the file into every environment as an extraction unit. In the source environment, the original item is superseded by the copy (matched through `origin_id`), so it never appears twice. Editing or deleting the file updates or retires it everywhere on the next sync. There is no second database and no two-transaction operation; a crash leaves either no file or a complete one.

### Schema (abbreviated DDL, environment database)

All timestamps are UTC epoch milliseconds (`INTEGER`). All IDs are ULIDs unless stated.

```sql
PRAGMA journal_mode = WAL;  PRAGMA foreign_keys = ON;

CREATE TABLE meta (key TEXT PRIMARY KEY, value INTEGER NOT NULL) STRICT;
-- 'vector_epoch': incremented in every transaction that changes chunk_vectors (never PRAGMA data_version)

CREATE TABLE projects (
  id TEXT PRIMARY KEY, name TEXT NOT NULL,
  root_path TEXT NOT NULL UNIQUE,            -- normalised: absolute, POSIX separators, case-folded on Windows
  remote_url TEXT, package_names TEXT NOT NULL DEFAULT '[]',  -- from manifests, for cross-repo imports
  created_at INTEGER NOT NULL) STRICT;

CREATE TABLE extraction_units (               -- one per file, URL, spec or global source; the unit of reconciliation
  id TEXT PRIMARY KEY,
  project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,  -- NULL for global sources and URLs
  locator TEXT NOT NULL,                     -- repo-relative POSIX path, 'global:<path>' or canonical URL
  role TEXT NOT NULL,                        -- code|config|schema|doc|skill|rule|mode|claim|external
  content_hash TEXT NOT NULL, extractor_version TEXT NOT NULL,
  size INTEGER, mtime INTEGER,               -- scan pre-check before hashing
  state TEXT NOT NULL DEFAULT 'active',      -- active|deleted
  refreshed_at INTEGER NOT NULL, expires_at INTEGER) STRICT;
CREATE UNIQUE INDEX uq_units_scope_locator      -- not a table UNIQUE: NULL project_id values never collide
  ON extraction_units(COALESCE(project_id, ''), locator);  -- upserts use this expression as the conflict target

CREATE TABLE nodes (
  id TEXT PRIMARY KEY,                       -- stable; never changes on edit
  kind TEXT NOT NULL REFERENCES node_kinds(name),
  canonical_key TEXT NOT NULL UNIQUE,        -- e.g. scip-like symbol path, http:GET:/v1/users/{id}, doc:path#Heading>Sub
  project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
  unit_id TEXT REFERENCES extraction_units(id) ON DELETE CASCADE,  -- NULL for learned claims
  parent_id TEXT REFERENCES nodes(id) ON DELETE CASCADE,
  origin_id TEXT,                            -- for copies of global sources: the item's ID where it was promoted from
  title TEXT NOT NULL,
  current_rev TEXT REFERENCES node_revisions(id) DEFERRABLE INITIALLY DEFERRED,
  state TEXT NOT NULL DEFAULT 'active',      -- proposed|active|stale|superseded|archived|tombstoned
  superseded_by TEXT REFERENCES nodes(id) ON DELETE SET NULL,
  trust_a REAL NOT NULL, trust_b REAL NOT NULL,   -- Beta parameters (section 12)
  trust_updated_at INTEGER NOT NULL,
  searchable INTEGER NOT NULL DEFAULT 1,     -- 0 for hierarchy parents
  created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, deleted_at INTEGER) STRICT;

CREATE TABLE node_revisions (
  id TEXT PRIMARY KEY,
  node_id TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
  version INTEGER NOT NULL, content_hash TEXT NOT NULL,
  ast_hash TEXT,                             -- whitespace/comment-insensitive hash for code symbols
  span TEXT,                                 -- 'path:Lstart-Lend' or URL#offset
  body TEXT NOT NULL,                        -- card text for symbols; full text for claims and sections
  fields TEXT NOT NULL DEFAULT '{}',         -- validated by the kind's pydantic model (claim slots, signature, ...)
  derived_from TEXT NOT NULL DEFAULT '[]',   -- revision IDs this was synthesised from
  batch_id TEXT REFERENCES batches(id),
  created_at INTEGER NOT NULL, UNIQUE(node_id, version)) STRICT;

CREATE TABLE chunks (                        -- searchable text views of a revision
  rid INTEGER PRIMARY KEY,                   -- stable integer key; also the FTS5 rowid
  id TEXT NOT NULL UNIQUE,                   -- ULID used in tool output
  revision_id TEXT NOT NULL REFERENCES node_revisions(id) ON DELETE CASCADE,
  ordinal INTEGER NOT NULL, text TEXT NOT NULL, text_split TEXT NOT NULL,  -- text_split: camelCase/snake_case split
  token_count INTEGER NOT NULL) STRICT;
CREATE TABLE chunk_vectors (
  chunk_rid INTEGER NOT NULL REFERENCES chunks(rid) ON DELETE CASCADE,
  model_id TEXT NOT NULL, dim INTEGER NOT NULL, vec BLOB NOT NULL,  -- f16, unit-normalised
  PRIMARY KEY(chunk_rid, model_id)) STRICT;
CREATE VIRTUAL TABLE chunks_fts USING fts5(  -- normal (content-storing) table; rowid = chunks.rid
  canonical_key, title, tags, text, text_split,
  tokenize='unicode61 tokenchars "_./:-"');
-- Written by the store layer in the same transaction as chunks, never by triggers.
-- A node title or tag change rewrites the FTS rows of that node's current chunks.

CREATE TABLE predicates (                    -- the ontology (section 6)
  name TEXT PRIMARY KEY, domain TEXT NOT NULL, range TEXT NOT NULL,  -- JSON arrays of node kinds
  directed INTEGER NOT NULL, symmetric INTEGER NOT NULL, acyclic INTEGER NOT NULL,
  inverse_label TEXT NOT NULL, weights TEXT NOT NULL) STRICT;       -- JSON {intent: {out: w, in: w}}

CREATE TABLE edges (
  id TEXT PRIMARY KEY,
  src TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
  dst TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
  predicate TEXT NOT NULL REFERENCES predicates(name),
  state TEXT NOT NULL DEFAULT 'active',      -- candidate|active|rejected|tombstoned
  trust_a REAL NOT NULL, trust_b REAL NOT NULL,
  confidence REAL NOT NULL,                  -- cached combination of evidence; recomputed when evidence changes
  explanation TEXT NOT NULL DEFAULT '',      -- why src relates to dst; never copied from a node's docstring
  created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
  UNIQUE(src, dst, predicate)) STRICT;
CREATE TABLE edge_evidence (                 -- many pieces of evidence per edge
  id TEXT PRIMARY KEY,
  edge_id TEXT NOT NULL REFERENCES edges(id) ON DELETE CASCADE,
  unit_id TEXT REFERENCES extraction_units(id) ON DELETE CASCADE,  -- retire with its source
  method TEXT NOT NULL,                      -- ast|scip|resolver|contract_fs|lexical|crossenc|nli|agent|user
  producer TEXT NOT NULL, producer_version TEXT NOT NULL,
  anchor_rev TEXT,                           -- revision whose ast_hash the evidence relied on
  detail TEXT NOT NULL DEFAULT '{}',         -- spans, FS feature log-odds, scores
  created_at INTEGER NOT NULL) STRICT;

CREATE TABLE aliases (old_id TEXT PRIMARY KEY, new_id TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE) STRICT;
CREATE TABLE link_candidates (src TEXT, dst TEXT, predicate TEXT, p REAL, features TEXT, state TEXT, PRIMARY KEY(src, dst, predicate)) STRICT;

CREATE TABLE retrievals (id TEXT PRIMARY KEY, session_id TEXT NOT NULL, query TEXT NOT NULL, intent TEXT NOT NULL,
  model_id TEXT NOT NULL, created_at INTEGER NOT NULL) STRICT;           -- written through the async log queue
CREATE TABLE retrieval_items (retrieval_id TEXT REFERENCES retrievals(id) ON DELETE CASCADE, item_id TEXT,
  item_type TEXT, rank INTEGER, features TEXT, shown INTEGER, PRIMARY KEY(retrieval_id, item_id)) STRICT;
CREATE TABLE feedback (id TEXT PRIMARY KEY, retrieval_id TEXT REFERENCES retrievals(id) ON DELETE SET NULL,
  target_id TEXT NOT NULL, target_type TEXT NOT NULL, session_id TEXT NOT NULL,
  verdict TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL) STRICT;

CREATE TABLE batches (id TEXT PRIMARY KEY, kind TEXT NOT NULL,  -- reconcile|write|merge|compaction|promotion|sleep_diff
  state TEXT NOT NULL, ops TEXT NOT NULL DEFAULT '[]',          -- sleep diffs: each op carries base_rev_id
  gate_report TEXT NOT NULL DEFAULT '{}', created_at INTEGER NOT NULL, applied_at INTEGER) STRICT;
CREATE TABLE jobs (id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL, state TEXT NOT NULL,
  lease_until INTEGER, attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT, created_at INTEGER NOT NULL) STRICT;
CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at INTEGER NOT NULL) STRICT;
```

### Why this shape

- Revisions separate from nodes: a node's ID survives edits, so edges, feedback and anchors stay valid; history supports rollback and staleness checks.
- Chunks hang off revisions: superseding or purging a revision removes its text and vectors through FK cascades, and the store removes its FTS rows in the same transaction. Only the current revision's chunks are searchable.
- An integer key on chunks: FTS5 identifies rows by integer rowid, and a table without an `INTEGER PRIMARY KEY` may renumber rowids on `VACUUM`.
- Evidence separate from edges: an edge stays alive while any evidence remains; when the source unit of its last evidence row is deleted, the reconciler tombstones the edge. The edge's `confidence` column caches the combined evidence so traversal needs no join.
- `fields` as JSON validated by pydantic per kind: flexible storage, strict application-level schema; frequently filtered fields (state, kind, project, trust) are real columns.
- Telemetry in the same database: feedback and retrieval logs reference items by stable ID, so they survive edits and merges (through `aliases`). They are written through an asynchronous queue, so logging never delays a brief.
- `current_rev` and `node_revisions` reference each other; the deferred foreign key is checked at commit, so a node and its first revision can be inserted in one transaction in either order.

## 6. Ontology

The ontology is data, not convention: node kinds and predicates are rows that every writer validates against and every reader takes its traversal weights from. Three checks run in CI: every predicate has at least one producer, every predicate has a weight for every intent (zero is allowed, missing is not), and every producer writes only declared triples.

### Node kinds

| Layer | Kind | Canonical key | Searchable text |
| --- | --- | --- | --- |
| Structure | `project` | normalised root path | name, README summary card |
| Structure | `file` | `project:path` | path + module docstring |
| Code | `symbol` (subtype: function, method, class, struct, interface, type, constant) | `project:path#Qualified.name(signature)` | symbol card: signature, qualified path, docstring, names it calls |
| Boundary | `contract` (http, grpc, graphql, kafka, amqp, sql\_table, openapi\_op) | normalised, e.g. `http:GET:/v1/users/{id}`, `kafka:orders.created` | method/topic, schema fields, description |
| Boundary | `external_system` | `kafka/<cluster>`, `stripe-api` | name, description |
| Boundary | `package` | `pypi:acme-auth`, `npm:@acme/client` | name, version range |
| Docs | `document` (searchable = 0) | `doc:<path or URL>` | none; its sections are searched |
| Docs | `section` | `doc:<locator>#H1>H2>H3` | heading path + section text |
| Knowledge | `claim` (subtype: rule, gotcha, decision, fact, procedure) | ULID (no natural key) | canonical statement + when/do/avoid/why |
| Knowledge | `skill` (manifest searchable, playbook sections searchable = 0) | `skill:<slug>` | triggers + one-line summary |
| Knowledge | `mode` | `mode:<slug>` | role description |
| Ops | `log_template` | Drain template hash | template text + counts (v2.1) |
| Meta | `session` | ULID | none |

Skills follow B's split: the manifest is what retrieval finds; the full playbook is fetched only when the agent decides to use it.

### Predicates

| Predicate | Domain → range | Properties | Producers |
| --- | --- | --- | --- |
| `contains` | project→file, file→symbol, symbol→symbol, document→section, section→section, skill→section | directed, acyclic (DAG) | extractors |
| `calls` | symbol→symbol | directed | tree-sitter resolver, SCIP |
| `imports` | file→file, file→package | directed | resolver, manifest resolver |
| `inherits`, `implements` | symbol→symbol | directed, acyclic | resolver, SCIP |
| `references` | symbol→symbol | directed | SCIP only |
| `provides` | package→project | directed | manifest resolver |
| `exposes` | symbol→contract | directed | route/handler extractors, OpenAPI `operationId` |
| `produces`, `consumes` | symbol→contract | directed | client, producer and consumer extractors |
| `hosted_on` | contract→external\_system | directed | config/IaC extractors, Fellegi–Sunter |
| `specifies` | section→contract | directed | OpenAPI/AsyncAPI parsers |
| `documents` | section→symbol/contract/file | directed | doc↔code linker (section 8) |
| `mentions` | section/claim→symbol/contract/file/package | directed | entity linker (lexical stage) |
| `about` | claim→any non-meta node | directed | write path anchoring |
| `governs` | claim(rule)/skill→project/file/symbol/contract | directed | rule front-matter globs, write path |
| `refines` | claim→claim | directed (one-way entailment) | NLI classifier |
| `contradicts` | claim↔claim | symmetric (stored src < dst) | NLI classifier |
| `supersedes` | claim/skill/section→same kind | directed, acyclic; not traversed for retrieval | write path, reconciler, consolidation |
| `derived_from` | claim→section/symbol/session/claim | directed; provenance, not traversed | every producer of claims |
| `observed_in` | log\_template→symbol/file | directed | log linker (v2.1) |

Two deliberate absences:

- **No stored `similar_to` or `relates_to`.** Similarity is a query-time score, never a persisted fact. Storing it (as v0.8 did) creates an O(n²) graph whose edges carry no meaning and whose direction is arbitrary.
- **No knowledge-to-knowledge verb inferred from where items are stored.** Only `refines`, `contradicts` and `supersedes` link claims, and only the NLI classifier or an explicit operation writes them.

### Invariants checked on write and by `omni doctor`

1. The `(kind(src), predicate, kind(dst))` triple is declared.
2. Acyclic predicates stay acyclic: an insert that would close a cycle is rejected (checked by a bounded DFS from `dst` over that predicate).
3. Symmetric predicates are stored once, with `src < dst`.
4. No active edge points at a tombstoned or superseded node (superseded nodes keep `supersedes` and `derived_from` only).
5. Every active edge has at least one evidence row.

## 7. Ingestion and reconciliation

Ingestion is an idempotent function from an extraction unit to a fact set, applied by set difference. Re-running it on unchanged input writes nothing; a changed or deleted input retires exactly the facts it produced. Correctness of deletion therefore follows from the algorithm, not from remembering to clean up in each code path.

### Change detection

1. Walk each project honouring `.gitignore` and `.omniignore` with `os.scandir`. A file whose size and mtime match `extraction_units` is skipped; otherwise compute SHA-256 of its bytes.
2. A unit is dirty if `content_hash` or `extractor_version` differs from `extraction_units`. Uncommitted edits are covered because the working tree is hashed, not git history.
3. A unit present before and missing now is deleted. If a new unit has the same hash, it is a rename and node IDs are carried over (identity = canonical key rewritten for the new path). For renames with edits, `git log --follow` similarity is used as a hint when git is available.
4. Scans run on daemon start, on `omni sync`, and lazily for the active workspace when `omni_brief` is called (rate-limited). There is no file watcher in v2.0: Windows watchers drop events when their buffer overflows during branch switches or package installs, and hold directory handles that block renames. A watcher may be added later as a hint only; the scan stays authoritative.
5. Global sources in `global/sources/` are scanned the same way and reconciled into every environment.
6. External units (URLs, specs) refresh on schedule using `ETag`/`Last-Modified`.

### Reconciliation algorithm

For each dirty or deleted unit `u`, in one write transaction:

```text
N = extract(u)                      # nodes (by canonical_key), revisions, edges with evidence; empty if deleted
O = facts whose unit_id = u         # previous output of this unit
for key in N.nodes ∖ O.nodes:  insert node (new ULID), revision v1, chunks, FTS rows, vectors
for key in N.nodes ∩ O.nodes:  if content_hash changed: append revision, move current_rev, rechunk (FTS rows rewritten)
                               if ast_hash changed: enqueue staleness check for claims anchored to it
for key in O.nodes ∖ N.nodes:  tombstone node: set state, then explicitly delete its chunks, FTS rows,
                               vectors, edges in both directions and their evidence (an UPDATE fires no cascade)
                               enqueue staleness check for claims anchored to it
for ev in N.evidence ∖ O.evidence: insert evidence (create edge if missing), recompute edges.confidence
for ev in O.evidence ∖ N.evidence: delete evidence; tombstone edge if it has no evidence left
if any vector changed: meta.vector_epoch += 1
update extraction_units(u) and record a 'reconcile' batch
```

This is incremental view maintenance (Gupta & Mumick, 1995): the graph is kept equal to *f(current sources)* by applying the difference between old and new outputs of *f* per unit. Cross-unit edges (a call from file A to a symbol in file B) are owned by the unit that contains the evidence (file A); if B's symbol disappears, the tombstoning transaction deletes the edges into it and A's next reconciliation re-resolves the call.

### Code extraction

1. **Parse** each file with tree-sitter and run per-language tag queries (`tags.scm` style) to get definitions, references, imports and spans.
2. **Symbol identity:** `project:path#Qualified.name(signature)`; overloads are distinguished by a normalised parameter signature.
3. **AST structural hash:** hash of the symbol's subtree with comments, docstrings and whitespace tokens removed and identifiers kept. A formatting-only change does not mark knowledge stale; a logic change does.
4. **Call and import resolution** produces edges with a method label that carries its own measured precision:

| Resolution method | Example | Prior precision (refit on fixture) |
| --- | --- | --- |
| `scip` | SCIP reference to a definition | 0.99 |
| `resolver:import` | `from a.b import f; f()` resolved through the module path | 0.95 |
| `resolver:local` | call to a function defined in the same file or class | 0.93 |
| `resolver:member` | `self.x.f()` where the type of `x` is annotated or assigned in `__init__` | 0.80 |
| `resolver:unique_name` | only one symbol named `f` in scope of the project | 0.65 |
| ambiguous name | several candidates | not an edge; stored in `link_candidates` |

The numbers are starting priors for the edge's Beta trust (section 12) and are refit from labelled fixture edges. This replaces B's single "AST = 0.95" prior, which overstates name-based resolution in dynamic languages.

5. **Symbol cards** are the searchable text for code: qualified name, signature, first docstring paragraph, file path, and the names of up to 10 callees. Raw bodies are not stored; `omni_read_symbol` reads the live span from disk and verifies its hash.
6. **Contracts:** framework-aware extractors find route decorators and registrations (FastAPI, Flask, Django, Express, NestJS, Spring, ASP.NET, Go `net/http`/gin), HTTP clients with URL templates, Kafka/AMQP producers and consumers, gRPC services from `.proto`, GraphQL schemas, and SQL table names. v2.0 ships the HTTP extractors for FastAPI, Flask, Django, Express and NestJS and the Kafka extractors; the others follow in v2.1 behind the same interface. Values read from environment variables are resolved by constant propagation within the repository to `.env.example`, `application.yml`, Helm values, docker-compose and Terraform defaults when possible; otherwise they remain unresolved (neutral evidence for linking).
7. **Packages:** manifests (`pyproject.toml`, `package.json`, `go.mod`, `Cargo.toml`, `pom.xml`) give each project the package names it provides; imports of those names in another project become cross-repo `imports` edges to `package` nodes, `provides` links the package to its project, and SCIP or the resolver links calls through to the target symbols.

### Documents, skills, rules and external sources

- **Markdown** is parsed with markdown-it-py into a heading tree. Code fences are never split. Front matter becomes structured fields (`applies_to` globs for rules, `triggers` for skills).
- **Sections are chunked by the embedding model's tokenizer**: target 256–400 tokens, hard cap below the model's limit, split at paragraph then sentence boundaries (a real sentence splitter, not a reversed regex). Each chunk text starts with a header `document title > heading path` (contextual chunk headers).
- **Parents are not searchable** (`searchable = 0`): a document or skill playbook is reached through its sections or manifest, never competing with them in the top-k.
- **OpenAPI/AsyncAPI** specs are loaded with `$ref` resolution; each operation becomes a `contract` node plus a `section` that includes parameters, request body and response schemas, chunked by the same token rule. Nothing is silently truncated; large schemas become their own sections.
- **HTML** goes through trafilatura; entities are decoded, not deleted.
- **In v2.1, logs** are mined into templates with Drain; only templates, counts, first/last seen and example lines are stored, with `expires_at`.

### Semantic extraction (optional, agent-driven)

The IDE agent can enrich documents with concepts and claims through a queue (`omni_review_queue` kind `extract`). The daemon sends one section at a time with its heading path and a candidate list of existing node IDs found by the linker. The agent returns JSON validated by a schema: claims and links **to candidate IDs only**, each with an evidence quote that must occur verbatim in the section (checked by exact substring match; failures are rejected and counted). Results are cached by `(section revision, prompt version)` so unchanged sections are never re-sent. Unattended runs may use the optional consolidation LLM with the same schema.

### Embedding

Chunks are embedded by a background job per environment, batched, with the profile's bi-encoder. Vectors are unit-normalised and stored as f16; a 384-dimension vector costs 768 bytes. Query and document prefixes required by the model (for example `search_query:` / `search_document:` for nomic, `query:` / `passage:` for E5) are applied consistently. A model change creates a new `model_id` column of vectors and a re-embed job; retrieval switches when the job finishes.

## 8. Linking

Four linkers connect the graph's layers, each with its own method label and measured precision: doc↔code entity linking, cross-repo contract linkage, package resolution, and knowledge anchoring. Every linker can answer "no link", and the uncertain band goes to the agent's review queue instead of being guessed.

### 8.1 Doc ↔ code entity linking

This is classic entity linking: candidate generation, then disambiguation, then NIL handling (Shen, Wang & Han, 2015).

**Stage 1 — deterministic anchors (precision first).**

| Signal | Technique | Edge | Prior precision |
| --- | --- | --- | --- |
| Docstring or comment inside a symbol | AST containment | becomes part of the symbol card, no edge needed | 1.0 |
| Inline code span naming an identifier | Aho–Corasick automaton over all qualified and short symbol names in the environment; longest match; disambiguated by same project, then imported packages | `mentions` | 0.95 if unique, else candidate |
| File or module path | path normaliser + exact lookup | `mentions` file | 0.97 |
| Route or topic (`GET /v1/users/{id}`, `orders.created`) | route/topic normaliser + exact contract lookup | `documents` contract | 0.95 |
| OpenAPI `operationId` equal to a handler name | exact match | `exposes` (handler→contract) | 0.95 |
| Rule front matter `applies_to: src/api/**` | glob match against files | `governs` | 1.0 |

**Stage 2 — candidate generation (recall).** For each section with no deterministic `documents` edge, take the top 20 symbols and contracts by hybrid search (BM25 + dense, RRF) against symbol cards and contract cards, restricted to projects the section's project depends on.

**Stage 3 — scoring and bands.** A cross-encoder scores each (section, card) pair. Its logit is mapped to a probability with Platt scaling fitted on the labelled linking set:

```latex
p(\text{link}\mid s,c) = \sigma(a\,z(s,c) + b), \qquad \sigma(x) = \frac{1}{1+e^{-x}}
```

Two thresholds are fitted on the labelled set: τ\_hi as the lowest value giving precision ≥ 0.90, and τ\_lo as the value below which precision < 0.30.

- p ≥ τ\_hi: write `documents` with method `crossenc`.
- τ\_lo ≤ p < τ\_hi: write a `link_candidates` row; the review queue asks the agent to adjudicate the most valuable ones (section 13).
- p < τ\_lo: discard.

This gives B's `documents` predicate a producer (B left it without one) without requiring API keys (A did).

### 8.2 Cross-repo contracts: Fellegi–Sunter linkage

Services that talk over HTTP or a broker share no imports. Each side's code yields a contract mention (a route registration, a client call, a producer, a consumer) with features. Whether a producer-side mention *p* and consumer-side mention *c* refer to the same contract is a record-linkage problem (Fellegi & Sunter, 1969).

For comparison vector γ = (γ₁ … γₖ), with each γᵢ a discrete agreement level, *M* the set of true matches and *U* non-matches:

```latex
m_i(g) = P(\gamma_i = g \mid M), \qquad u_i(g) = P(\gamma_i = g \mid U)
```

```latex
L(p,c) = \log\frac{\pi}{1-\pi} + \sum_{i=1}^{k} \log\frac{m_i(\gamma_i)}{u_i(\gamma_i)}, \qquad P(M\mid\gamma) = \sigma\big(L(p,c)\big)
```

**Features** (agreement levels in brackets):

| Feature | Levels |
| --- | --- |
| Broker or host fingerprint | exact cluster/host/ARN match; same schema-registry subject; unresolved (neutral); conflicting |
| Topic or route | exact specific match; template match (`{env}.orders.created`, `/users/{id}` vs `/users/:id`); generic single token (`events`); unresolved; conflicting |
| Payload schema | identical `.proto`/`.avsc` hash; IDF-weighted containment ≥ 0.75 with ≥ 2 non-trivial fields; partial; untyped (neutral); disjoint typed schemas |
| Wire format and discriminator | matching rare discriminator literal; compatible; incompatible (Protobuf vs JSON) |
| HTTP method (HTTP only) | equal; different |
| Service naming | client base-URL host or env-var name contains the target project's service name; no signal |

Schema containment uses B's IDF-weighted consumer containment, because consumers usually read a subset of producer fields (tolerant reader):

```latex
C_{\text{IDF}}(F_p, F_c) = \frac{\sum_{k \in F_p \cap F_c} \text{idf}(k)\,\mathbb{1}[\text{type-compatible}(k)]}{\sum_{k \in F_c} \text{idf}(k)}, \qquad \text{idf}(k) = \log\frac{N_{\text{schemas}}}{1 + n_k}
```

**Where the weights come from.** B's hand-set weights (+4.0, −6.0, …) become the starting prior, not the answer. m and u are estimated by EM under the conditional-independence assumption (Winkler, 1988; Dempster, Laird & Rubin, 1977) over all candidate pairs from blocking, as a maximum a posteriori estimate: each mᵢ and uᵢ has a Beta prior (Dirichlet for features with more than two levels) centred on the fixture-fitted value, with a strength equivalent to 20 labelled pairs. A typical environment has only 5–15 true matches, and unregularised EM on so few would push mᵢ to 0 or 1 and the log-odds to ±∞; the prior keeps every weight finite and lets it move only as adjudicated pairs accumulate. The prior π starts at 0.075 (B's skeptical prior) and is re-estimated the same way. Unresolved values are a separate level whose m/u ratio stays near 1 (neutral).

Topic and schema agreement are correlated (teams that share a topic name usually share the payload), which violates the independence assumption. Following B, their combined log-odds is multiplied by κ = 0.85 when the broker is unresolved and both agree:

```latex
L(p,c) = \log\frac{\pi}{1-\pi} + w_{\text{broker}} + \kappa\,\big(w_{\text{topic}} + w_{\text{schema}}\big) + \sum_{i \notin \{\text{broker, topic, schema}\}} w_i, \qquad w_i = \log\frac{m_i(\gamma_i)}{u_i(\gamma_i)}
```

κ is refit on the labelled contract set; if that set shows a stronger correlation than one factor can absorb, a log-linear model with an interaction term replaces it.

**Decisions** follow the Fellegi–Sunter rule with two thresholds chosen for target error rates on the fixture: link when P(M|γ) ≥ 0.80 (edge `active`, method `contract_fs`, feature log-odds stored in `edge_evidence.detail`); candidate between 0.40 and 0.80 (shown with an "unconfirmed" marker, queued for adjudication); reject below 0.40. Confirmations and rejections from the agent or user are added to the labelled set, and EM is rerun in the sleep job.

**Blocking** keeps the work sub-quadratic: pairs are generated only within the same contract family and the same normalised topic/route stem, or the same schema hash.

### 8.3 Package resolution

Each project's manifest gives the package names it provides. An import of a provided name in another project creates `file → imports → package` and `package → provides → project` edges with method `resolver:manifest` (precision \~0.99). Calls through those imports are resolved against the target project's symbol table with the same rules as section 7, or by SCIP when both sides have indexes.

### 8.4 Knowledge anchoring

When a claim is committed, the linker's Stage 1 runs over its text and slots. Each resolved symbol, file or contract becomes an `about` edge whose evidence records `anchor_rev` (the anchored node's current revision and its `ast_hash`). The agent may add anchors explicitly in `omni_commit_knowledge`. Section 12 describes how anchor drift marks claims stale.

## 9. Retrieval and ranking

`omni_brief` runs seven stages: scope and parse, lexical and dense recall, rank fusion, cross-encoder rerank with calibration, trust and freshness adjustment, graph expansion (section 10), and slot-budgeted packing with diversity. Ranking is driven by calibrated relevance; trust only reorders among relevant items, and nothing irrelevant is shown to fill space.

### 9.1 Scope, filters and query parsing

- Resolve the environment from `workspace_path` (section 5).
- Hard filters applied in SQL before scoring: `state IN ('active','stale')`, `searchable = 1`, `(expires_at IS NULL OR expires_at > now)`, current revision only.
- **Intent** is a tool argument (`understand | edit | debug | explore | recall`). When absent, a word-boundary keyword classifier with a fixed priority order is the fallback; substring matching is not used.
- Extract exact tokens from the query: identifiers, paths, routes, error codes, quoted strings. They feed the lexical channel with high field weights and become direct seeds when they resolve exactly to a node.

### 9.2 Recall: two channels

**Lexical** (FTS5, BM25; Robertson & Zaragoza, 2009), top 50, with field weights canonical\_key 4, title 3, tags 2, text 1, text\_split 1:

```latex
\text{BM25}(q,d) = \sum_{t \in q} \text{idf}(t)\,\frac{f(t,d)\,(k_1+1)}{f(t,d) + k_1\left(1 - b + b\,\frac{|d|}{\text{avgdl}}\right)}, \quad k_1 = 1.2,\ b = 0.75
```

**Dense**, top 50, exact cosine over the environment's in-memory f32 matrix (384 dimensions up to 100k vectors; above that 256-dimension vectors or the HNSW cache, section 17) (unit vectors, so cosine is a dot product):

```latex
s_{\cos}(q,d) = \mathbf{e}_q^{\top}\mathbf{e}_d \in [-1, 1]
```

Scores are kept as `Optional[float]`: a distance or similarity of 0 is a value, never "missing" (v0.8's `distance or 999` bug).

### 9.3 Fusion: weighted Reciprocal Rank Fusion

RRF combines rankings without putting BM25 and cosine on a common scale (Cormack, Clarke & Büttcher, 2009). Items are mapped from chunk to owning node first; a node takes its best chunk rank per channel.

```latex
\text{RRF}(d) = \sum_{c \in \{\text{lex},\,\text{vec}\}} \frac{w_c}{k + r_c(d)}, \qquad k = 60
```

w\_lex = 1.2 and w\_vec = 1.0 when the query contains exact code tokens; 0.8 and 1.2 otherwise. A document missing from a channel contributes 0 from it. Exact-resolution seeds are inserted at rank 1 in the lexical list.

### 9.4 Rerank and calibration

The top 25 nodes by RRF are scored by the cross-encoder on (query, best chunk text) (Nogueira & Cho, 2019). Logits are calibrated on the golden set (section 16) with Platt scaling, or isotonic regression once there are ≥ 1,000 labelled pairs (Platt, 1999; Zadrozny & Elkan, 2002):

```latex
p_{\text{rel}}(q,d) = \sigma\big(a\,z_{\text{CE}}(q,d) + b\big)
```

Items with p\_rel < τ\_rel are dropped. τ\_rel is chosen on the golden set as the value that keeps out-of-domain false positives under 5% (B's floor of 0.25 is the starting value). If nothing passes, the brief says so; it does not pad.

### 9.5 Trust and freshness adjustment

```latex
S(d) = p_{\text{rel}}(q,d)\cdot T(d)\cdot F(d)
```

```latex
T(d) = 0.6 + 0.4\,\text{LCB}_{0.05}(d)\cdot \rho_{\text{state}}(d), \qquad \rho_{\text{active}} = 1,\ \rho_{\text{stale}} = 0.5
```

```latex
F(d) = \begin{cases} \max\!\left(0.5,\ 2^{-\Delta t/h}\right) & d \text{ is an unconfirmed claim} \\ 1 & \text{otherwise} \end{cases}, \qquad h = 45 \text{ days}
```

LCB₀.₀₅ is the 5th percentile of the item's Beta trust (section 12). Code, contracts and document sections carry their method precision as trust, so they are not penalised for lacking user feedback.

Why this form, not A's or B's:

- Relevance dominates: T ranges over \[0.6, 1.0\], so trust can reorder relevant items but cannot lift an irrelevant one above a relevant one by more than a factor of 1.67.
- **No impression term.** B's utility U(d) falls as impressions grow when feedback is sparse, so the most-retrieved core rules would sink. Exposure is neither evidence for nor against an item.
- No learning-to-rank in v2.0 (A's plan). The weights here are few, bounded and checked by the benchmark; LTR is revisited when labelled volume justifies it.

### 9.6 Graph expansion

The top items by S become seeds for bounded personalised PageRank (section 10.1). Expanded nodes receive a score from their normalised PPR mass and trust, and enter the same packing step marked with the exact strongest path that reached them.

### 9.7 Packing: slots, diversity and budget

The brief is packed into named slots, in this order, within `token_budget` (default 2,500 tokens):

| Slot | Content | Rule |
| --- | --- | --- |
| Mandatory rules | `governs` a file or symbol in the workspace, or high-relevance rules | full text, never truncated mid-sentence; trust and stale badges |
| Matched skills | skill manifests | one line each (\~25 tokens): id, trigger summary, score; playbook fetched with `omni_get` |
| Knowledge and gotchas | claims, external contract notes | canonical text + provenance |
| Code and impact map | symbols, contracts, cross-repo dependents | `repo/path:Lstart-Lend`, named paths from expansion |
| Footer | `retrieval_id`, what was filtered and why (counts), and how many items are pending review | always present |

Within each slot, Maximal Marginal Relevance selects diverse items (Carbonell & Goldstein, 1998), with at most 2 chunks per parent node:

```latex
\text{MMR} = \arg\max_{d \in R \setminus P}\Big[\lambda\,S(d) - (1-\lambda)\max_{d' \in P}\ s_{\cos}(d, d')\Big], \qquad \lambda = 0.75
```

The slot budget is filled greedily by S(d) per token, a standard approximation to the knapsack problem. Every packed item carries its stable ID, kind, location, trust badge and the reason it was included (seed, or the named path from a seed).

## 10. Graph expansion, impact and tracing

Graph work uses three algorithms with explicit bounds. Expansion scores nodes with bounded personalised PageRank, which adds up evidence arriving over several paths, and explains each expanded node with its exact strongest path found by best-first search on the same small in-memory subgraph. Impact uses a bounded reverse traversal that reports what it could not see. Tracing uses exact resolution plus Yen's K shortest loopless paths. All three return named paths, never bare hashes.

### 10.1 Expansion: bounded PPR for scores, best-first for paths (`omni_brief`)

**Step 0 — seed-induced edges.** Fetch every active edge whose two endpoints are both seeds, in one query. These connections between already-relevant items are the strongest signal and are never hidden by a visited set (a v0.8 bug).

**Step 1 — load the neighbourhood.** One batched query per hop loads the active edges within H\_max hops of the seeds (2 for `edit`, `understand`, `debug`, `recall`; 3 for `explore`), using the indexes on `(src, predicate, state)` and `(dst, predicate, state)`. Neighbours per (node, predicate, direction) are capped at 8, taken in order of c\_e · w\_intent, and the subgraph at 5,000 edges. Everything after this step runs in memory; there are no per-node queries (v0.8's N+1 pattern).

**Step 2 — edge weights.** For an edge e from u to v with predicate p traversed in direction dir, c\_e the edge's cached confidence and w\_intent from the predicate table (section 13 adjusts it):

```latex
w(e) = \frac{c_e \cdot w_{\text{intent}}(p,\text{dir})}{\log_2\!\big(1 + \deg_{\text{in}}(v)\big)}, \qquad P(u \to v) = \frac{w(e)}{\sum_{e' \in \text{out}(u)} w(e')}
```

Hub damping uses the target's in-degree and is applied before normalisation. Damping by the source's own degree would cancel out when the row is normalised; damping the target means a logger called from 500 places receives little from each caller. deg\_in(v) is the node's full in-degree in the database for that predicate and direction, fetched for all subgraph nodes in one GROUP BY query, not its degree in the capped subgraph; otherwise the neighbour cap would let hubs escape damping.

**Step 3 — bounded PPR by push** (Andersen, Chung & Lang, 2006; Haveliwala, 2002). The restart vector s puts mass on the seeds in proportion to their scores S(u), summing to 1. Start with estimate p = 0 and residual r = s. While some node has r(u) > ε · deg\_out(u) and fewer than 500 pushes have run:

```latex
p(u) \leftarrow p(u) + \alpha\, r(u), \qquad r(v) \leftarrow r(v) + (1-\alpha)\, r(u)\, P(u \to v)\ \ \forall v, \qquad r(u) \leftarrow 0
```

with α = 0.2 and ε = 10⁻³. Here deg\_out(u) is the out-degree within the loaded subgraph, taken as max(1, deg\_out), so a seed with a large global degree can still push. A node with no outgoing weight in the subgraph (a boundary node) keeps its residual: r(u) is added to p(u) and set to 0, with no division. The push method's work is bounded by O(1/(εα)) independently of graph size; with the cap it is a few hundred in-memory operations, well under 5 ms.

**Step 4 — scores.** PPR mass depends on how many seeds share the restart vector, so it is normalised per query before use:

```latex
\hat{p}(v) = \frac{p(v)}{\max\big(p_{\min},\ \max_{w \notin \text{seeds}} p(w)\big)}, \quad p_{\min} = 10^{-3}, \qquad S(v) = \hat{p}(v)\cdot \max_{u \in \text{seeds}} S(u)\cdot T(v) \quad \text{for } v \notin \text{seeds}
```

The floor p\_min stops a lone distant node holding a trace of mass from being scaled up to 1, and makes the formula safe when no non-seed node received mass. A non-seed node is kept when p̂(v) ≥ τ\_E (0.15), up to 40 expanded nodes (80 for `explore`). Its score never exceeds the best seed's, so expansion can add context but not outrank direct hits.

**Step 5 — exact explanation paths.** On the same in-memory subgraph, run best-first search (Dijkstra, 1959) from all seeds with non-negative edge costs

```latex
\text{cost}(e) = -\log w(e) \ \ge\ 0
```

(c\_e ≤ 1, w\_intent ≤ 1 and the degree term ≥ 1). Each seed u starts at depth 0 with cost −log S(u), not 0, so a path from a stronger seed beats an equally weighted path from a weaker one; edges with w(e) = 0 are skipped. Because depth is capped, the search keeps one label per (node, depth) rather than one per node: otherwise a strong path reaching v at depth 2 would block a weaker path reaching v at depth 1 that can still extend to a neighbour at depth 2. With H\_max ≤ 3 there are at most 3 labels per node, and the search takes well under a millisecond for a few hundred nodes. Each expanded node is shown with its strongest path, rendered with names and predicates: "`refresh_token()` ← calls ← `AuthClient.login()` ← documents ← Auth guide > Token refresh". Nodes on the path are resolved to title, kind, location and trust in one batch query.

**Bounds.** Loaded edges ≤ 5,000; pushes ≤ 500; expanded nodes ≤ 40 (80 for `explore`); depth ≤ 3. There is no "9999 hops" class.

**Learned weights.** w\_intent(p, dir) starts from the predicate table and is adjusted by empirical-Bayes shrinkage on session-level utility (B's method; section 13):

```latex
w_{\text{eff}}(p,\text{dir}) = \frac{n_0\, w_0(p,\text{dir}) + \sum_{s=1}^{N} u_s(p,\text{dir})}{n_0 + N}, \qquad n_0 = 10
```

u\_s is the utility observed in session *s* for items reached through that predicate (1 if used or marked helpful, 0 if marked irrelevant, no term if no signal). One session can move the weight by at most 1/(n₀ + 1).

### 10.2 Impact analysis (`omni_impact`)

Given a symbol, file or contract, traverse **inbound** `calls`, `imports`, `inherits`, `implements`, and across contracts (`exposes` → contract ← `consumes`/`produces`, `provides` → package ← `imports`), up to depth 3 (configurable to 5), across all projects in the environment.

The result has three parts:

1. **Known dependents**, grouped by project, each with its path and evidence method.
2. **Unknown coverage**: ambiguous call sites still in `link_candidates`, contract candidates below the link threshold, and projects whose index is stale or failed. Each one is listed.
3. **Verdict**: "no known dependents" only when part 2 is empty. It never says "safe to modify" (v0.8's fail-open behaviour).

### 10.3 Path tracing (`omni_trace`)

- **Resolution:** accepts a node ID, an alias, a canonical key, or `(project, name)`. Exact name matches rank before qualified-suffix matches, which rank before fuzzy matches. LIKE patterns escape `%` and `_`. Ambiguity returns a ranked list with full IDs that the same tool accepts back.
- **With an end node:** bidirectional BFS to test reachability, then Yen's algorithm for the K shortest loopless paths (Yen, 1971), K ≤ 10, each path with its own visited set. Only paths that end at the end node are returned; diamonds return every distinct shortest path.
- **Without an end node:** a bounded forward tree, with truncation marked as "depth limit" or "fan-out limit", never as "no further edges".
- **Output formats:** tree text, JSON, and Mermaid with collision-free node IDs (hash of the full ID, not an 8-character prefix) and escaped labels.

### 10.4 Communities (v2.1)

Leiden community detection (Traag, Waltman & van Eck, 2019) for module summary cards (GraphRAG-style; Edge et al., 2024) is deferred to v2.1 to keep `igraph` and `leidenalg` out of the v2.0 install. When added, it runs only in the sleep path and only for communities whose members changed.

## 11. Knowledge layer: write, merge, deduplicate, consolidate

Learned knowledge is stored as structured atomic claims with stable IDs. Every write is a two-step propose/commit protocol: the daemon classifies the draft against its neighbours with a bidirectional NLI model and proposes operations; the IDE agent decides; the commit applies them atomically as revisions in a batch. Global work — clustering, skill consolidation, compaction — runs in the sleep path behind verification gates that cannot pass vacuously.

### 11.1 The claim

| Slot | Content | Rule |
| --- | --- | --- |
| `statement` | one assertion in canonical form | ≤ 60 words; one assertion (linted) |
| `when` | trigger condition | required for rules and gotchas |
| `do` / `avoid` | the action and the anti-pattern | at least one present for rules |
| `why` | reason or consequence | recommended |
| `example` | short code or command | stored separately; never split from the claim |
| `scope` | env, project, optional anchors | narrowest resolved scope by default |
| `subtype` | rule, gotcha, decision, fact, procedure |  |
| `trigger_context` | situation in which it was learned | stored as a field, not embedded into the statement |

The embedded text is the canonical rendering "When {when}: {do}; avoid {avoid}. Because {why}." Rendering from slots collapses grammatical variance before embedding (B's canonical framing). Keeping `trigger_context` out of the embedded text stops situational detail from turning one fact into many near-duplicates (a v0.8 problem).

### 11.2 Write path: propose, then commit

**`omni_propose_knowledge(draft, workspace_path)`** — read-only, no state change:

1. Normalise the draft into slots (deterministic linter plus the agent's own structuring, guided by the tool's schema).
2. **Blocking:** union of the top 15 by dense similarity (s\_cos ≥ 0.55), the top 15 by BM25, claims sharing an anchor, and claims sharing ≥ 2 tags, within the same scope and its parent scopes.
3. **Bidirectional NLI** on the 5 closest (draft, candidate) pairs, in both directions, with the small NLI model; the rest of the blocked set is checked later in the sleep path (Williams et al., 2018; He et al., 2021):

| Result | Condition (start values; refit on the paraphrase benchmark) | Proposed operation |
| --- | --- | --- |
| Equivalent | P\_ent(a→b) ≥ 0.80 and P\_ent(b→a) ≥ 0.80 | `NOOP` + add evidence (same content) or `ENHANCE` (better wording or new detail) |
| Draft refines existing | P\_ent(a→b) ≥ 0.80 only | `CREATE` + `refines` edge, or `ENHANCE` the existing claim if the draft is strictly more complete |
| Existing refines draft | P\_ent(b→a) ≥ 0.80 only | `NOOP` (the existing one already covers it) |
| Contradiction | P\_con in either direction ≥ 0.70 | `CONFLICT`: user or agent must choose `SUPERSEDE`, keep both with scopes, or reject |
| Neutral | otherwise | `CREATE` |

4. Return the proposal: candidates with their texts, the classification, and the recommended operation set.

**`omni_commit_knowledge(ops, workspace_path)`** — one transaction, one batch:

| Operation | Effect |
| --- | --- |
| `CREATE` | new node and revision v1; anchors linked (section 8.4); state `proposed`, or `active` if the user confirmed it |
| `ENHANCE(target)` | new revision of the **same ID**; edges, feedback and trust are kept; evidence unioned |
| `MERGE(sources → target)` | target gets a new revision with unioned evidence and anchors; sources become `superseded` with `aliases` rows; trust combined (section 12) |
| `SUPERSEDE(old → new)` | old becomes `superseded`, `supersedes` edge, part of trust carried (section 12) |
| `SPLIT(target → parts)` | explicit only; target superseded by parts, each with `derived_from` |
| `REJECT(draft)` | nothing written except a suppression entry so the same draft is not proposed again from the same session |

Nothing is deleted by a write; old content remains as revisions. This removes v0.8's "delete then fail to save" path and its "`force=True` creates a duplicate" path by construction.

### 11.3 Background deduplication (sleep path)

1. **Blocking with MinHash LSH** (Broder, 1997) for near-exact text, using word 3-shingles. With b bands of r rows, a pair with Jaccard similarity s becomes a candidate with probability:

```latex
P(\text{candidate}\mid s) = 1 - \left(1 - s^{r}\right)^{b}
```

With b = 32 and r = 4 (128 permutations), pairs at s ≥ 0.6 are caught with probability ≥ 0.98 and pairs at s ≤ 0.2 with probability ≤ 0.05. Dense neighbours (top 10, s\_cos ≥ 0.55) and shared anchors add paraphrase candidates.

2. **Pair classification** with the same bidirectional NLI. Only mutual entailment counts as "equivalent".
3. **Clustering:** connected components over *equivalence* edges only, then a complete-link check — every member must be equivalent to the proposed representative. Members that fail are split off. This prevents the chaining of single-link clustering over raw similarity (v0.8's union-find).
4. **Representative:** the member with the highest trust lower bound, then most evidence, then most recent confirmation.
5. The cluster becomes a `MERGE` proposal in the review queue. Merges of `verified` claims, rules or skills always need explicit approval; merges of unconfirmed claims with identical anchors may auto-apply as a quarantined batch (section 11.5).

### 11.4 Skill consolidation ("five skills that should be one")

Skills are compared by three signals that do not depend on the ranker:

- intent similarity: cosine between manifest (triggers + summary) embeddings;
- scope overlap: Jaccard over the files, contracts and projects they govern;
- section overlap: share of one skill's sections entailed by another's (NLI).

B's co-retrieval overlap is used only as a tie-breaker and is computed on **recall-stage candidates** (before reranking), because items that are co-retrieved partly because the ranker returns them together would otherwise reinforce the ranker's own bias. Complete-link clustering over the combined affinity (a few dozen lines of Python; environments hold tens of skills, not thousands) proposes `MERGE_TO_ONE`, `CONSOLIDATE` (one skill with sections) or `RESOLVE_CONFLICT`. For git-tracked skill files, the proposal is a file diff; on approval the daemon writes the new `.md`, moves the old ones to the project's archive folder, and reconciliation re-indexes them, so disk and database never diverge.

### 11.5 Compaction and synthesis gates (sleep path)

A candidate K\_new replacing S\_old = {k₁ … kₙ} is built on a snapshot (section 13.5), never inside a long transaction on the live database, and goes through these gates. Contradiction and grounding block; the NLI entailment checks flag for review, because small NLI models score valid technical paraphrases (`AsyncIOMotorClient` vs "Motor client") as neutral.

| Gate | Test | On failure |
| --- | --- | --- |
| G1 Coverage | every atomic clause of every active kᵢ is entailed by some clause of K\_new (P\_ent ≥ 0.75), checked clause by clause | flag for review, listing each uncovered clause |
| G2 Faithfulness | every clause of K\_new is entailed by at least one individual kᵢ or by an anchored code fact (P\_ent ≥ 0.75); sources are checked one at a time, never concatenated (a concatenation overflows the 512-token input) | flag for review, listing each unsupported clause |
| G3 Consistency | no contradiction (P\_con < 0.5) with any active `verified` claim or rule in scope | reject and open a conflict |
| G4 Grounding | every identifier, path, flag and contract named in K\_new exists in the current graph | reject: hallucinated reference |
| G5 Replay | if S\_old has ≥ 5 historical retrievals with positive feedback: K\_new ranks in the top 5 for ≥ 90% of them and MRR drops by ≤ 0.05 | result shown to the reviewer; a failure is a flag |
| G6 Size | report tokens(K\_new) / Σ tokens(kᵢ); flag if > 1.0 | flag only |

In v2.0 every consolidation that touches an `active` or `verified` item needs explicit approval, whatever the gates say. Only near-exact duplicates among `proposed` claims with identical anchors may auto-apply, as a quarantined batch.

Changes from B's original gates: G5 cannot pass vacuously when there is no history, and size is reported rather than forced to ≤ 80%, which would push synthesis to drop clauses. Changes from this RFC's earlier draft, agreed in the final round: G1 and G2 flag rather than reject, and G2 checks each source separately.

Passing batches are applied with quarantine: synthesised claims enter as `proposed` and are labelled "synthesised, unverified" until confirmed. Every batch can be rolled back with `omni sleep rollback <batch_id>`, which restores the previous revisions and states. Only nodes changed since the last run are eligible, and synthesis always reads original revisions through `derived_from`, never earlier syntheses, to avoid recursive summarisation drift (Shumailov et al., 2024).

## 12. Trust model

Every claim and every edge carries a Beta distribution over "this is correct", updated only by evidence about correctness: confirmations, refutations, outcomes and independent sources. Evidence fades with time only where nothing else keeps it current: rule files follow their repository, code-anchored claims follow their anchors, and unanchored claims decay towards their prior. Ranking uses the distribution's lower bound, so an item needs real confirmations, not luck, to rank as trusted.

### 12.1 The model

This is the Beta reputation system (Jøsang & Ismail, 2002), a Beta–Bernoulli posterior over the probability that the item is correct:

```latex
\theta \sim \text{Beta}(\alpha, \beta), \qquad \alpha = \alpha_0 + \sum_i w_i\,\lambda^{\Delta t_i}\,\mathbb{1}[\text{positive}_i], \qquad \beta = \beta_0 + \sum_i w_i\,\lambda^{\Delta t_i}\,\mathbb{1}[\text{negative}_i]
```

```latex
\text{mean} = \frac{\alpha}{\alpha+\beta}, \qquad \text{LCB}_{0.05} = F^{-1}_{\text{Beta}(\alpha,\beta)}(0.05), \qquad \lambda = 2^{-1/h}
```

The half-life h depends on where the item lives:

| Source | Time decay | What keeps it current |
| --- | --- | --- |
| Git-tracked rule or skill file | none (h = ∞) | the file in the repository; its globs and named symbols act as anchors |
| Code-anchored learned claim | fallback h = 365 days | anchor drift (12.5) is the primary signal |
| Unanchored learned claim (decision, fact) | h = 180 days | reconfirmation |
| Unanchored gotcha | h = 90 days | reconfirmation |

The prior (α₀, β₀) does not decay; evidence does. A claim confirmed many times long ago therefore drifts back to its prior, never below it, and loses the "verified" badge unless reconfirmed. This replaces both B's "verified never decays", which would keep an unanchored claim such as "staging uses Redis 6" authoritative for years, and this RFC's earlier single decay rate, which would have made a rule file such as "never force-push main" lose its badge after 180 days.

The lower bound is computed in numpy by inverting the regularised incomplete beta function (continued-fraction evaluation plus bisection, about 40 lines, tested against reference values) and cached on write.

### 12.2 Priors

Priors are written as a mean *p* and a strength *n*: α₀ = n·p, β₀ = n·(1 − p). Means for code methods come from measured precision on the fixture (section 7); everything is refit once labels exist.

| Source | p | n |
| --- | --- | --- |
| Human-authored rule file in a repository | 0.90 | 10 |
| Claim confirmed by the user when committed | 0.85 | 6 |
| Claim extracted from official documentation with a verified evidence quote | 0.80 | 5 |
| Claim proposed by the agent from a session | 0.60 | 3 |
| Imported knowledge pack | 0.60 | 3 |
| Synthesised by consolidation (passed gates) | 0.60 | 3 |
| Edge, `scip` / `ast` containment | measured (\~0.99) | 50 |
| Edge, `resolver:*` | measured per tier | 20 |
| Edge, `contract_fs` | P(M\|γ) from section 8.2 | 10 |
| Edge, `crossenc` | calibrated p from section 8.1 | 10 |

### 12.3 Evidence events

| Event | Effect | Weight w |
| --- | --- | --- |
| User marks correct or helpful | positive | 1.0 |
| User confirms during commit or review | positive | 1.0 |
| Agent reports it used the item and the task check passed (tests, build, user accepted the change) | positive | 0.5 |
| Equivalent claim arrives from an independent session or source | positive | 1.0 |
| Agent cites the item in a committed claim's `derived_from` | positive | 0.25 |
| User marks incorrect or outdated | negative | 2.0 |
| Contradiction resolved against the item | negative | 3.0, and state `superseded` |
| Agent used the item, the task check failed, and the item is named as the cause | negative | 1.0 |
| Retrieved but not used | none | — |
| User marks "irrelevant to this task" | none for trust; counts against the ranking weight (section 13) | — |

"Irrelevant" and "incorrect" are kept apart deliberately: a correct rule shown for the wrong task is a ranking problem, not a truth problem. Evidence from the same session counts once per item, so a single session cannot verify anything on its own.

### 12.4 Combining trust on merge and supersede

- **Merge:** the target's evidence is the union of the members' evidence events, deduplicated by (session, event type); the prior is the strongest member's prior. Merging never manufactures confidence that the members did not have.
- **Supersede:** the new claim starts from its own prior plus 50% of the old claim's positive evidence (it inherits support for the shared content, not certainty about the change).

### 12.5 Staleness through anchors

Every `about` and `governs` edge records the anchored node's revision and `ast_hash` (section 8.4). When reconciliation changes or removes an anchor:

1. `ast_hash` unchanged (formatting or comment change): nothing happens.
2. `ast_hash` changed: dependent claims move to `stale` (ρ = 0.5 in ranking) and a re-verification item enters the review queue, carrying the old and new code and the claim.
3. Anchor deleted: dependent claims move to `stale` with reason "anchor removed"; their `about` edge is tombstoned with the node.

Re-verification outcomes: "still true" restores `active` and refreshes the anchor revision (positive evidence, w = 0.5); "needs rewording" becomes an `ENHANCE`; "no longer true" becomes a `SUPERSEDE` or archive.

### 12.6 State machine

| From | To | Trigger |
| --- | --- | --- |
| `proposed` | `active` | user confirmation, or one independent positive event |
| `active` | `verified` (a badge, not a separate storage state) | explicit user confirmation, or a git-tracked rule file; otherwise LCB₀.₀₅ ≥ 0.80 with positive evidence from ≥ 2 distinct sessions |
| `active` / verified | `stale` | anchor drift or deletion; or a contradiction opened against it |
| `stale` | `active` | re-verification "still true" |
| any active state | `superseded` | `SUPERSEDE` or `MERGE` into another node |
| `active` / `stale` | `archived` | utility-based archiving (section 14) or user archive |
| `proposed` | `archived` | no confirmation and no use for 90 days |
| any | `tombstoned` | source deleted or user "forget" |

Exposure appears nowhere in this table. Retrieval writes only to the retrieval log, never to a node, which also removes v0.8's re-embedding on every read.

## 13. Self-improvement

The system improves through five loops, all driven by the persisted retrieval and feedback log rather than in-memory state: trust, traversal weights, calibration, active repair of uncertain links and stale knowledge, and growth of its own benchmark. Every loop is rate-limited and shrunk towards its prior, and any change that affects ranking must pass the benchmark before it takes effect.

### 13.1 Signals

| Signal | Captured by | Used for |
| --- | --- | --- |
| Explicit verdicts (`helpful`, `irrelevant`, `incorrect`, `outdated`, `missing`) | `omni_feedback(retrieval_id, verdicts)` | trust (12.3), traversal weights, calibration labels, benchmark growth |
| Use | the agent calls `omni_get`, `omni_read_symbol` or cites an item from a retrieval within the same session | weak positive for ranking; weak trust evidence only when cited |
| Outcome | `omni_feedback(..., outcome={success, evidence})` after a task | trust (w = 0.5) for items marked used |
| Adjudications | review-queue decisions on links, merges, conflicts | link calibration, NLI thresholds, FS weights |
| Missing | `missing` verdict with the expected item, or a re-query within 60 s | recall failures for the benchmark |

Feedback references `retrieval_id` and stable item IDs, so it works across processes, daemon restarts and IDE sessions. This replaces v0.8's `_last_traversal`, which was lost on every call.

### 13.2 Loop 1 — trust

Section 12. Each session contributes at most one evidence event per item.

### 13.3 Loop 2 — traversal and fusion weights

- Predicate weights per intent move by empirical-Bayes shrinkage (section 10.1); one session moves a weight by at most 1/(n₀ + 1) ≈ 9%.
- RRF channel weights and τ\_rel are refit weekly on logged labels, but only adopted if they win on the benchmark (13.7).

### 13.4 Loop 3 — calibration

Platt parameters for the reranker (9.4) and the doc↔code linker (8.1) are refit when ≥ 200 new labels exist. Fellegi–Sunter m/u parameters are re-estimated by EM with adjudicated pairs as anchors (8.2). Calibration quality is tracked with expected calibration error (Guo et al., 2017); a refit that worsens ECE on held-out labels is discarded.

### 13.5 Loop 4 — the gardener (repair and enrichment queue)

A durable job queue, run when the machine is idle or on `omni sleep`, prioritised by expected value:

```latex
\text{priority}(x) = \log\big(1 + \text{uses}_{90d}(x)\big)\cdot H\big(p(x)\big)\cdot\big(1 + \mathbb{1}[\text{stale}(x)]\big), \qquad H(p) = -p\log_2 p - (1-p)\log_2(1-p)
```

H is binary entropy, highest when the model is least sure (p ≈ 0.5): this is uncertainty sampling (Settles, 2009), weighted by how often the item matters. Job kinds:

- adjudicate link candidates and contract candidates in the uncertain band;
- re-verify stale claims against the changed code;
- propose merges, consolidations and compactions (section 11);
- extract claims and concepts from unprocessed doc sections (section 7);
- link new symbols to existing sections, and new sections to existing symbols;
- scan for contradictions among claims sharing an anchor;
- regenerate community summaries whose members changed (v2.1).

In the default mode (no API key), the daemon prepares each job deterministically. The brief's footer shows how many items are pending, and the user runs `/omni-review` (or `/omni-sleep`) to have the IDE agent work through them; agents are not expected to poll the queue during coding turns.

With the optional consolidation LLM, unattended runs never hold a transaction on the live database (that would block the single writer for hours and starve WAL checkpoints). Instead:

1. Take a snapshot with the SQLite online backup API.
2. Run the jobs against the snapshot and produce a diff. Every operation records, for each node it changes or relies on, the `base_rev_id` and `base_state` it saw.
3. Apply the diff in one short transaction on the live database, with compare-and-set: an operation applies only if each node still has `current_rev = base_rev_id AND state = base_state`. Checking the revision alone would miss state-only changes made during the day (a claim marked `stale` by anchor drift, archived, superseded or tombstoned).
4. Operations whose base changed are dropped and re-queued for review, never forced. Applied operations land as a quarantined batch that can be rolled back. The snapshot file is deleted in a `finally` block, whether the run succeeded or not.

### 13.6 Loop 5 — the benchmark grows

Every `missing`, `incorrect` or `irrelevant` verdict with a note becomes a candidate benchmark case (query, intent, scope, expected or unwanted item IDs). Cases enter the benchmark after approval in the review queue. Failures that once happened stay tested.

### 13.7 Guardrails

1. **Benchmark gate for ranking changes:** a new set of weights, thresholds or a new model is adopted only if nDCG@10 on the benchmark does not drop (paired bootstrap, 95% interval of the difference above −0.005) and no intent slice drops more than 2 points.
2. **Human approval** for any change to `verified` claims, human-authored rules and git-tracked skill files, and in v2.0 for every consolidation touching an active claim.
3. **Everything is a revision in a batch,** reversible with `omni rollback <batch_id>`.
4. **Anti-poisoning:** per-session caps, shrinkage priors (n₀ = 10), one evidence event per item per session, and no learning from exposure.
5. **Budgets:** daily caps on queue items surfaced to the agent (default 10) and on optional LLM calls; jobs beyond the budget wait.

## 14. Data lifecycle

Facts derived from sources follow their sources exactly through reconciliation; learned knowledge is never hard-deleted automatically; expiry is enforced at read time and cleaned up by a sweeper; and every deletion cascades inside one transaction. `omni doctor` proves these properties on the user's own database.

### 14.1 Retention by kind

| Kind | Lives while | Then |
| --- | --- | --- |
| Code nodes and edges | their extraction unit exists with that content | tombstoned by reconciliation; purged after 30 days |
| Document sections | their document exists | tombstoned; purged after 30 days |
| External web sources | refreshed on schedule (`ETag` / `Last-Modified`); a changed page reconciles like a file | tombstoned after 3 consecutive failed refreshes or on removal |
| Log templates (v2.1) | `expires_at` (default 7 days after last occurrence) | excluded at read time immediately; swept every 5 minutes |
| Claims | indefinitely while active | archived on low utility; purged only on explicit "forget" |
| Superseded revisions | indefinitely (they are the rollback history) | compacted after 1 year to the first, last and every revision referenced by a batch |
| Retrieval log and feedback | 180 days raw | aggregated into benchmark cases and calibration sets, then purged |
| Jobs | until finished or dead-lettered | purged after 7 days; expired leases are retried, then dead-lettered with the error |
| Batches | indefinitely for applied ones (small) | rolled-back and rejected batches purged after 30 days |

### 14.2 Utility-based archiving

When an environment exceeds its claim budget (default 20,000 active claims), the lowest-utility claims are archived first:

```latex
\text{utility}(d) = \text{LCB}_{0.05}(d)\cdot\log\big(1 + \text{uses}_{180d}(d)\big)\cdot\big(1 + \log(1 + \deg_{\text{in}}(d))\big)
```

"Uses" counts items the agent actually opened, cited or marked helpful, not retrieval impressions. Human-authored rules, verified claims, and claims anchored to code that still exists are exempt. Rationale and synthesised content have their own budget and never push out user knowledge (v0.8 evicted user learnings to make room for extraction output).

### 14.3 Deletion guarantees

1. **One transaction per change.** Nodes, revisions, chunks, FTS rows, vectors, edges and evidence change together. FTS rows and `vector_epoch` increments are written by the store layer inside that transaction, never by triggers. `PRAGMA foreign_keys=ON` on every connection, enforced by a test that opens every connection path.
2. **Tombstoning deletes explicitly.** Setting `state = 'tombstoned'` is an `UPDATE` and fires no `ON DELETE CASCADE`. The store's tombstone operation therefore deletes the node's chunks, FTS rows, vectors, edges in both directions and their evidence in the same transaction, and keeps only the node row and its revisions for 30 days (for aliases, staleness reasons and rollback). The purge after 30 days is a real `DELETE`, which cascades.
3. **Reconciliation.** Every source-derived node and every piece of edge evidence records its extraction unit; removing a unit retires exactly its facts (section 7).
4. **Project removal** is `DELETE FROM projects WHERE id = ?`, cascading to units, nodes, edges, evidence and vectors; the same transaction removes the project's FTS rows and increments meta.vector\_epoch, because the cascade deleted vectors. Claims anchored to the project's code become `stale` with reason "project removed" (they may still hold, so they are not deleted).
5. **Aliases.** Merged and superseded IDs redirect, so stored references never dangle.
6. **Forget** tombstones the claim, removes it from every index in the same transaction, deletes its revisions after confirmation, and records a suppression hash so the same text is not re-learned from the same session.
7. **Derived caches.** The in-memory vector matrix and the HNSW file record the `meta.vector_epoch` they were built from. Small changes are patched in place: deleted rows are zeroed and masked, new rows appended, and the matrix is compacted when 20% of its rows are dead. A cache whose epoch is behind the database (for example after a crash) is rebuilt. `PRAGMA data_version` is not used: it is per connection, resets when the database is reopened, and changes on writes to any table, so every logged brief would have invalidated the matrix.

### 14.4 `omni doctor` checks

| Check | Query or method |
| --- | --- |
| No active edge to a tombstoned, superseded or missing node | join on `edges` and `nodes` by state |
| Every active edge has evidence, and its cached `confidence` matches its evidence | anti-join and recomputation on `edge_evidence` |
| Every chunk belongs to a current revision; FTS rows match current chunks one to one | join on rowid = `chunks.rid` both ways |
| Tombstoned nodes have no chunks, FTS rows, vectors or edges | counts per tombstoned node |
| Every vector matches the active model and dimension | group by `model_id`, `dim` |
| The in-memory matrix matches `chunk_vectors` | `vector_epoch` comparison and a sampled checksum |
| Copies of global sources match their files in `global/sources/` | content-hash comparison |
| Acyclic predicates have no cycles | DFS per predicate |
| Every predicate has a producer and per-intent weights | ontology table check |
| Foreign keys hold | `PRAGMA foreign_key_check` |
| SQLite integrity | `PRAGMA integrity_check` |

`omni doctor --fix` repairs what is mechanical (rebuild FTS, re-embed missing vectors, tombstone orphaned edges) and reports the rest.

### 14.5 Migrations and backups

- Numbered, transactional migrations recorded in `schema_migrations`, each tested in CI against databases produced by every previous released version.
- Before every migration and nightly, the SQLite online backup API writes `backups/<env>-<timestamp>.db`; the last 7 are kept.
- Extractor, prompt and model versions are part of provenance. Bumping one marks the affected units dirty and they are re-extracted in the background, with retrieval continuing on the old data until each unit is reconciled.
- Maintenance in the sleep path: `PRAGMA wal_checkpoint(TRUNCATE)`, FTS `optimize`, and `PRAGMA incremental_vacuum`.

## 15. Agent interface

Agents use 11 MCP tools with typed schemas generated from the same pydantic models the daemon uses internally, so prompts, skill files and tools cannot drift apart. Context is disclosed in layers: a short standing instruction, one budgeted brief per task, then precise fetches only for what the agent decides to use.

### 15.1 Layers of disclosure

| Layer | What | Size |
| --- | --- | --- |
| L0 | standing instruction installed in the IDE: call `omni_brief` first with `workspace_path` and an intent; follow returned rules; fetch skills only when they apply; report outcomes with `omni_feedback` | \~200 tokens |
| L1 | `omni_brief`: rules in full, skill manifests, knowledge, code and impact map, `retrieval_id` | `token_budget`, default 2,500 |
| L2 | `omni_get` (a skill playbook or section, a claim with history), `omni_read_symbol` (live code span) | on demand |
| L3 | writes, feedback, review queue | on demand |

### 15.2 Tools

| Tool | Input | Output |
| --- | --- | --- |
| `omni_brief` | `query`, `workspace_path`, `intent?`, `token_budget?` | slotted brief (9.7), `retrieval_id`, filter report |
| `omni_search` | `query`, `workspace_path`, `kinds?`, `limit?` (≤ 50) | ranked items with IDs, kinds, locations, scores |
| `omni_get` | `id` (node, alias, or canonical key), `section?`, `history?` | full content, current revision, key edges by predicate, optional revision history |
| `omni_read_symbol` | `id` or (`project`, `name`), `workspace_path`, `context_lines?` | live source span with path and lines; hash check against the stored revision (reports drift) |
| `omni_impact` | `target` (symbol, file or contract), `depth?` | known dependents by project with paths, unknown coverage, verdict (10.2) |
| `omni_trace` | `start`, `end?`, `predicates?`, `max_depth?`, `k?`, `format?` | named paths (10.3) |
| `omni_ingest_external` | `name`, `source` (path or URL), `workspace_path`, `kind?`, `tags?`, `ttl_hours?` | `job_id`; status through `omni_review_queue(kind="jobs")` |
| `omni_propose_knowledge` | `draft` (slots or free text), `workspace_path`, `trigger_context?` | normalised draft, candidates, NLI classification, recommended operations (11.2) |
| `omni_commit_knowledge` | `ops` list, `workspace_path`, `proposal_id` | per-operation result with node IDs and batch ID |
| `omni_feedback` | `retrieval_id`, `verdicts` \[{`item_id`, `verdict`, `note?`}\], `outcome?` | what changed (trust, weights) per item |
| `omni_review_queue` | `kind?` (links, merges, conflicts, stale, extract, jobs), `limit?`, `cursor?` | queued items with everything needed to decide, plus the action to call |

### 15.3 Contract rules

- **Schemas from code.** Tool input and output schemas are generated from pydantic models. A CI test parses every tool call written in skill files and docs and validates it against the generated schema; a renamed parameter fails the build (v0.8 had three such mismatches).
- **Full IDs everywhere.** Every ID shown is complete and accepted back by every tool. Names resolve by exact match first, then qualified-suffix match, then fuzzy, with a ranked disambiguation list.
- **Bounded output.** Every tool has a size limit and says when it truncated.
- **Typed errors:** `scope_unresolved`, `not_found`, `ambiguous` (with candidates), `stale_proposal`, `budget_exceeded`, `read_only_violation`, `index_building`. No silent fallback to a different behaviour.
- **Stateless calls.** Session identity comes from the MCP connection; anything a later call needs (a retrieval, a proposal) is persisted and referenced by ID.
- **Read-only SQL is a CLI command, not a tool.** Agents get no raw SQL: it would invite them to bypass `omni_brief` and `omni_impact` and couple prompts and skills to internal tables. For debugging, `omni sql` opens the environment database with `mode=ro`, sets `PRAGMA query_only=ON`, and installs a `sqlite3` authorizer that allows only read actions, so comment tricks such as `/**/DELETE` cannot work (unlike v0.8's keyword filter); output is capped at 200 rows.
- **Proposals expire.** A `proposal_id` is valid for 30 minutes and only if none of its candidate nodes changed since; otherwise `omni_commit_knowledge` returns `stale_proposal`.

### 15.4 CLI parity

Every tool has a CLI equivalent (`omni brief`, `omni impact`, `omni trace`, `omni review`, `omni sleep`, `omni doctor`, `omni bench`, `omni rollback`), implemented by calling the same service functions, so CLI and MCP produce identical state for identical input (v0.8's CLI ingestion wrote no edges while MCP ingestion did). `omni sql` exists only on the CLI. The IDE commands `/omni-review` and `/omni-sleep` are skill files that drive `omni_review_queue` when the user asks.

## 16. Evaluation

`omni bench` is built before the engine and run in CI on Windows, macOS and Linux. It has deterministic invariant tests that must pass exactly, and quality metrics with release gates judged by paired bootstrap intervals rather than single averages. The v0.8 harness, which grades the prose style of a chat skill, is removed from this repository.

### 16.1 Datasets

| Set | Content | Seed size at v2.0 | Target as it grows |
| --- | --- | --- | --- |
| Fixture corpus | 4 repositories: Python service (FastAPI), TypeScript client calling it over HTTP, a Kafka producer/consumer pair, a shared library used by two of them; Markdown docs, an OpenAPI spec, rules and skills | version-pinned in the repo | grows with v2.1 languages |
| Retrieval golden set | (query, intent, scope, graded relevant IDs 0–3); slices: exact code, conceptual, contract, cross-repo, out-of-domain (should return nothing), Portuguese and mixed-language | 100 queries, incl. a multi-hop subset of ≥ 25 | ≥ 300, multi-hop ≥ 60 |
| Linking set | (section, candidate, correct predicate or none) | 40 pairs | ≥ 400 |
| Contract set | labelled producer/consumer pairs, including decoys with generic topic names and env-var-only configuration | 30 pairs | ≥ 150 |
| Paraphrase set | claim pairs labelled equivalent / refines / contradicts / unrelated, with negation and identifier-swap cases; skill clusters labelled "should be one" | 50 pairs, 5 clusters | ≥ 500 pairs, ≥ 20 clusters |
| Compaction set | groups of claims with a reference consolidation and seeded errors (dropped clause, invented flag) | 15 groups | ≥ 40 |
| Real repositories | this repository and the maintainers' own working repositories, with queries taken from real tasks | from phase 4 | grows with use |

v2.0 ships with about 250 seed labels and grows them through Loop 5 (section 13.6), rather than waiting for \~1,500 before release. Queries are seeded by generating questions from the fixture's docs and code, then filtered and labelled by a person. Because a fixture this small invites thresholds that fit it and nothing else, every gate is also run on the real-repository set, and a change that helps the fixture but hurts real repositories is rejected. With 100 queries, bootstrap intervals are wide, so gates apply to the whole set until a slice reaches 50 queries.

### 16.2 Metrics

Retrieval (Manning, Raghavan & Schütze, 2008; Järvelin & Kekäläinen, 2002):

```latex
\text{Recall@}k = \frac{|\text{Rel} \cap \text{Top}_k|}{|\text{Rel}|}, \qquad \text{MRR} = \frac{1}{|Q|}\sum_{q \in Q} \frac{1}{\text{rank}_q}
```

```latex
\text{DCG@}k = \sum_{i=1}^{k} \frac{2^{g_i} - 1}{\log_2(i + 1)}, \qquad \text{nDCG@}k = \frac{\text{DCG@}k}{\text{IDCG@}k}
```

Calibration (Guo et al., 2017), over M confidence bins B\_m:

```latex
\text{ECE} = \sum_{m=1}^{M} \frac{|B_m|}{n}\,\big|\,\text{acc}(B_m) - \text{conf}(B_m)\,\big|
```

Clustering (Bagga & Baldwin, 1998), per item i with cluster C(i) and gold cluster G(i):

```latex
P_{B^3} = \frac{1}{n}\sum_i \frac{|C(i) \cap G(i)|}{|C(i)|}, \qquad R_{B^3} = \frac{1}{n}\sum_i \frac{|C(i) \cap G(i)|}{|G(i)|}
```

**Statistical test:** for a candidate vs the current release, resample queries with replacement 10,000 times and compute the difference in the metric each time (paired bootstrap; Efron & Tibshirani, 1993). A change passes when the 95% interval's lower bound is above the stated tolerance.

### 16.3 Release gates

| Area | Metric | Gate |
| --- | --- | --- |
| Retrieval | nDCG@10, Recall@20, MRR, overall and per slice | no regression beyond −0.005 (95% lower bound); no slice down > 2 points once the slice has ≥ 50 queries |
| Out-of-domain | share of out-of-domain queries returning any item | ≤ 5% |
| Graph value | nDCG@10 on the multi-hop subset with vs without expansion | expansion must win (lower bound > 0); otherwise expansion is disabled by default |
| Doc↔code linking | precision at τ\_hi; recall; ECE | precision ≥ 0.90; ECE ≤ 0.05 |
| Contracts | precision, recall, F1 at the link threshold | precision ≥ 0.95; recall reported |
| Dedup | pairwise precision for "equivalent"; B³ F1 for clusters | precision ≥ 0.95 (a wrong merge is worse than a missed one) |
| Compaction gates | seeded errors caught | 100% of seeded invented references rejected; 100% of seeded dropped clauses flagged |
| Trust calibration | reliability of trust mean vs observed correctness | ECE ≤ 0.10 once ≥ 500 labelled items exist |
| Latency | P95 `omni_brief`, measured on the fixture scaled to 200k symbols / 1M edges | ≤ 250 ms on the reference 4-core machine, all three OSes |
| Brief size | tokens per brief at default budget | never above budget |

### 16.4 Invariant tests (exact)

- Delete a file: its nodes, chunks, vectors, FTS rows and edges are gone; claims anchored to it are `stale`.
- Edit a section: only the new revision is retrievable; the node ID is unchanged.
- Reformat a function without changing logic: anchored claims stay `active` (AST hash unchanged).
- Change a function's logic: anchored claims become `stale`.
- Rename a file with no edits: node IDs carry over.
- Re-run ingestion on unchanged input: zero rows written.
- Remove a project: no row in any table references it; its claims are `stale`.
- Two environments with conflicting claims: zero cross-environment items from every tool and from `omni sql`.
- Two IDE sessions in different environments sharing one daemon: each sees only its own environment.
- `omni sql` with DML, DDL, comment-glued keywords, `ATTACH` or `PRAGMA` writes: all refused.
- Kill the daemon mid-reconciliation and mid-commit: the database is consistent and the job resumes.
- An exact-text query of a stored claim returns that claim at rank 1.
- `omni_feedback` after `omni_brief`, through a restarted daemon: the feedback is applied.
- Every predicate has a producer and weights; every skill-file tool call validates against the schema.
- A consolidation with no replay history is not auto-applied.

Added in the final review round, after three SQLite bugs survived two drafts because nothing had been executed:

- Kill the daemon midway through a vector write: on restart the in-memory matrix equals `chunk_vectors` (epoch and row checksum).
- Tombstone a node: in the same transaction its chunks, FTS rows, vectors, edges and evidence are gone, and the FTS row count equals the chunk count.
- Run 1,000 briefs while nothing else changes: the vector matrix is never rebuilt (logging does not touch `vector_epoch`).
- Change a node's title: its FTS rows carry the new title.
- A snapshot diff whose base revision or state changed during the run (including a node marked stale): the operation is re-queued, the live revision is untouched.
- Edit, rename and delete a file in `global/sources/`: every environment reflects it after one sync; promotion of a claim yields exactly one copy in its source environment.
- A brief issued while an ingestion transaction holds the writer lock returns within its latency budget.

## 17. Performance budgets and measured baselines

The 250 ms brief budget is dominated by two model calls, query embedding and reranking, which cost the same in Python or Rust because both use ONNX Runtime. The Python-specific parts measured so far take single-digit milliseconds. The numbers below were measured on a 2-core cloud VM with Python 3.13, so they are conservative against the 4-core reference machine; model timings could not be measured there and are estimates to be replaced by `omni bench`.

### 17.1 `omni_brief` budget (P95, 4-core laptop CPU)

| Stage | Budget | Basis |
| --- | --- | --- |
| Scope resolution, query parsing | 2 ms | estimate |
| Query embedding (bi-encoder, one short text) | 40 ms | estimate; depends on model profile |
| FTS5 BM25 top 50 | 3 ms | measured 0.7 ms over 50k chunks |
| Exact dense scan top 50 | 25 ms | measured 1.5 ms at 25k×384, 6.3 ms at 100k×384, 21 ms at 200k×384 |
| RRF + node mapping | 2 ms | estimate |
| Cross-encoder rerank, 25 pairs | 100 ms | estimate; INT8 MiniLM-class model, batched |
| Graph expansion (≤ 500 PPR pushes + path pass, batched SQL) | 15 ms | measured 0.2 ms on a synthetic 1M-edge graph with a simple loop; budget allows for label resolution |
| Packing, MMR, rendering | 10 ms | estimate |
| MCP proxy round trip | 10 ms | estimate (localhost HTTP) |
| **Total** | **≤ 207 ms + margin to 250 ms** |  |

If the reranker breaks its budget on a machine, the brief degrades to reranking the top 15 and says so in the filter report; it never skips the relevance floor.

### 17.2 Indexing and update

| Operation | Measured / expected | Notes |
| --- | --- | --- |
| tree-sitter parse | 6.4 ms per 74 KB file (measured) | native C; same in Rust |
| Python walk of that tree (12k nodes) | 6.0 ms (measured) | the main Rust candidate: 10–30× faster there |
| Full parse + walk, 2M lines | \~10–15 s (extrapolated) | one-off, parallel across processes |
| Embedding symbol cards and chunks, 200k items | tens of minutes on CPU (estimate) | one-off, background, resumable; same cost in any language |
| Typical commit (10 files, \~80 changed symbols) | < 5 s including re-embedding | target |

### 17.3 Memory and storage at the envelope (200k vectors, 384 dimensions)

| Item | Size |
| --- | --- |
| Vectors stored as f16 in SQLite (storage only) | \~150 MB |
| In-memory f32 matrix at 384 dimensions, up to 100k vectors | \~150 MB |
| Above 100k: f32 matrix at 256 dimensions (200k vectors) | \~200 MB |
| Above 100k, alternative: HNSW cache with int8 storage | \~80–100 MB |
| Models loaded (bi-encoder + reranker; NLI lazy) | \~150–400 MB by profile |
| Python runtime and libraries | \~100–150 MB |

In-memory layouts measured during the final review (200k × 384, median of 7 runs, 2-core VM, numpy):

| Layout | Scan time | RAM | Decision |
| --- | --- | --- | --- |
| f32, 384 dimensions | 29 ms | 300 MB | used up to 100k vectors (\~150 MB) |
| f16, converted to f32 in blocks of 1k–16k rows | 97–99 ms | 150 MB | rejected |
| f16, blocks of 64k rows | 123 ms | 150 MB | rejected |
| f16, converted per query (first run) | 134 ms | 150 MB | rejected |
| f32, first 256 dimensions | 17 ms | 200 MB | candidate above 100k |

Keeping vectors as f16 in memory was proposed to halve RAM and rejected on measurement: numpy converts f16 to f32 on one thread, so the conversion alone costs about 100 ms at 200k vectors and more cores do not help. The 700 MB target is met instead by switching above 100k vectors to 256-dimension Matryoshka vectors (faster than the full f32 scan) or to the int8 HNSW cache; the benchmark chooses between them after checking that 256 dimensions do not reduce recall. Both caches record the `meta.vector_epoch` they were built from (section 14.3).

### 17.4 Startup

Measured: bare Python 11 ms; importing numpy 72 ms; importing onnxruntime 99 ms. Model sessions add a few hundred milliseconds. This is paid once per daemon start, not per tool call; the per-IDE proxy imports neither.

## 18. Risks, trade-offs and open questions

The largest risks are not algorithmic. They are the volume of fixture labelling the benchmark needs, the quality of tree-sitter-only resolution in dynamic languages, and how much adjudication work agents and users will actually do. Each risk below has a mitigation and, where relevant, a question for the reviewer.

### 18.1 Risks

| # | Risk | Impact | Mitigation |
| --- | --- | --- | --- |
| R1 | Labelling effort: golden set, linking, contract and paraphrase sets start from \~250 seed labels and must grow towards \~1,500 | without them, thresholds and priors stay guesses | LLM-assisted seeding plus human filtering; labels grow from feedback; gate on the whole set until slices reach 50 queries; evaluate on real repositories as well as the fixture |
| R2 | tree-sitter resolution in Python/JS with dynamic dispatch | missed or wrong call edges; impact analysis under-reports | method-tiered precision; ambiguous calls become candidates, not edges; impact reports unknown coverage; SCIP ingested when present |
| R3 | Sparse feedback: agents rarely send verdicts | trust and weights move slowly | outcomes and "use" signals are captured automatically; shrinkage keeps defaults sane; nothing decays because of missing feedback |
| R4 | Review-queue fatigue | conflicts and candidates pile up | value-ranked queue, daily cap, auto-apply only for low-risk quarantined batches, everything else waits without blocking retrieval |
| R5 | NLI model errors on technical text (code identifiers, negations in rules) | wrong merges or missed conflicts | precision-first thresholds; merges of verified items need approval; paraphrase benchmark includes negation and identifier-swap cases |
| R6 | Multilingual quality | Portuguese or mixed rules classified poorly | `multilingual` profile chosen by the benchmark's language slice; profile recorded per index |
| R7 | Packaging: missing wheels on some platforms (Windows ARM, musl Linux) | install failures | CI matrix installs from built packages; unsupported platforms documented; pure-Python fallbacks for optional native pieces |
| R8 | Constant propagation for contract configuration is hard | unresolved topics and URLs | unresolved values are neutral in Fellegi–Sunter, never negative; manifests (AsyncAPI, Helm, Terraform) raise recall when present |
| R9 | Model download size and licences | slow first run; licence conflicts | sizes shown before download; profiles only include models with compatible licences |
| R10 | Scope creep: many languages and frameworks | v2.0 never ships | v2.0 supports Python and TypeScript fully, HTTP and Kafka contracts, Markdown and OpenAPI; everything else behind the same interfaces later |

### 18.2 Trade-offs accepted

- **Python over Rust:** slower AST walking and a heavier daemon, in exchange for iteration speed while the design is proven (D1). Exit criteria are in section 4.
- **Per-environment files over one file:** global rules and skills are copied into every environment (well under 1 MB each), in exchange for isolation that query bugs cannot break and every foreign key inside one file (D4, D5).
- **Agent-driven reasoning over a built-in LLM:** quality depends on the user's agent and uses its context, in exchange for no API keys and no data leaving the machine by default.
- **Fewer learned components:** no learning-to-rank in v2.0; simpler, bounded scores that the benchmark can check.
- **Precision over recall in linking and dedup:** some true links and duplicates are missed, rather than corrupting the graph.

### 18.3 Self-criticism: weakest parts of this RFC

1. Most numeric thresholds (τ\_E, n₀, trust priors, NLI cut-offs, half-lives) are still starting values. The design says how each is refit, but until the benchmark exists they are as arbitrary as v0.8's.
2. The trust factor range \[0.6, 1.0\] in ranking is a judgment call meant to keep relevance dominant; it has not been tested.
3. Agent adjudication assumes agents follow queue instructions reliably; v0.8 shows agents and tools drift apart easily. Schema validation of skill files mitigates this only for syntax, not behaviour.
4. The 250 ms budget rests on estimated model latencies; a slower reranker could force a smaller candidate set and lower quality.
5. Fellegi–Sunter assumes conditional independence of features; topic names and schemas are correlated, so EM may overstate confidence. The κ damping factor is a stopgap; the labelled contract set decides whether an interaction term is needed.

A lesson from the review itself: three SQLite bugs (cache keyed to `data_version`, contentless FTS5 with triggers, tombstones relying on cascades) and one too-slow memory layout survived two drafts by two architects and were found only when someone ran the code. Every storage claim in this RFC now has an invariant test in section 16.4, and phase 2 cannot close until they pass.

### 18.4 Questions resolved in the final review round

| Question | Answer |
| --- | --- |
| Per-environment isolation vs foreign keys into global | Keep per-environment files and copy the global `.md` sources into each (D4, D5): isolation and every foreign key, with no `ATTACH` |
| Does `verified` need two sessions? | One explicit user confirmation, or a git-tracked rule file, is enough; agent-inferred claims need positive evidence from ≥ 2 distinct sessions |
| Exact scan to 100k or 200k vectors? | f32 at 384 dimensions to 100k; above that, 256-dimension f32 or int8 HNSW by benchmark. f16 in memory was measured and rejected (section 17.3) |
| Default model profile | Chosen at `omni init` from the share of non-English text; no large multilingual cross-encoders |
| G5 replay or always approval? | Always approval in v2.0 for consolidations touching active or verified items; replay results are shown to the reviewer. Auto-apply only for near-exact duplicates among proposed claims with identical anchors |
| Which IDE agents, and do they handle the queue? | Claude Code, Cursor, Windsurf and VS Code-based agents first. Agents are not trusted to poll the queue: the brief footer shows the pending count and the user runs `/omni-review` |

## 19. Build plan and migration from v0.8

Build the measuring stick first, then the store, then each layer that depends on it, with a gate between phases. v0.8 keeps running until v2 beats it on the benchmark; existing knowledge is migrated through the new write path, and the code graph is rebuilt from source.

### 19.1 Phases

1. **Benchmark and fixture.** Fixture corpus, about 250 seed labels (100 retrieval queries, 40 linking pairs, 30 contract pairs, 50 paraphrase pairs, 15 compaction groups), invariant test skeleton, `omni bench` runner; run against v0.8 as the baseline. *Gate: baseline numbers recorded on all three OSes.*
2. **Store, ontology and platform.** Per-environment schema, predicate table, migrations, `omni doctor`, daemon, MCP proxy, locks, packaging with uv, CI matrix, vector epoch and in-transaction FTS and tombstone handling, asynchronous log queue. *Gate: integrity and isolation invariants pass, including vector-matrix parity after a simulated crash and FTS parity after tombstoning; `uvx omni-graph` installs on Windows, macOS and Linux.*
3. **Reconciliation and extraction.** Extraction units, tree-sitter for Python and TypeScript with tiered resolution, Markdown, OpenAPI, symbol cards, tokenizer-based chunking, embeddings. *Gate: delete/edit/rename/reformat invariants; zero writes on unchanged re-run.*
4. **Retrieval.** FTS5, exact dense scan, RRF, reranker with calibration, trust factor, packing, `omni_brief`/`omni_search`/`omni_get`/`omni_read_symbol`. *Gate: beats v0.8 on nDCG@10 and Recall@20 (paired bootstrap); out-of-domain ≤ 5%; latency budget.*
5. **Linking and graph.** Doc↔code linker, package resolution, HTTP and Kafka contracts with regularised Fellegi–Sunter, bounded PPR expansion with exact explanation paths, `omni_impact`, `omni_trace`. *Gate: multi-hop subset improves with expansion; linking precision ≥ 0.90; contract precision ≥ 0.95.*
6. **Knowledge write path.** Claims, NLI classification, propose/commit, aliases, review queue, migration of v0.8 knowledge. *Gate: dedup precision ≥ 0.95; no data-loss path in tests.*
7. **Trust and staleness.** Beta trust, evidence events, decay, anchor drift, re-verification. *Gate: logic change marks claims stale; reformat does not.*
8. **Sleep path and self-improvement.** Gardener queue, background dedup, skill consolidation, compaction gates, batches and rollback, snapshot runs with compare-and-set diffs, the review command, weight and calibration loops. *Gate: seeded compaction errors 100% rejected; rollback restores exact prior state.*
9. **Public release v2.0.** Docs generated from schemas, migration guide, model profiles finalised by benchmark. v2.1 then adds signed standalone binaries, more languages, frameworks and contract types, community summaries and log mining, behind the same interfaces.

### 19.2 Migrating v0.8 data

| v0.8 data | v2 treatment | Why |
| --- | --- | --- |
| `exposed_interfaces`, `project_dependencies`, `unified_edges` (code and project graphs) | discarded; rebuilt by extraction | IDs, intra-project dependency rows and edge types are not trustworthy |
| Manual `register_dependency` edges | imported as contract evidence with method `user`, then re-checked by the linker | they carry human knowledge worth keeping |
| Skills, rules, modes from files | re-indexed from their files | files are the source of truth |
| ChromaDB knowledge entries | each entry goes through `omni_propose_knowledge` in a batch; duplicates and conflicts land in the review queue; trust reset to the "imported" prior, original hit counts ignored | v0.8 contains superseded versions, duplicates and exposure-promoted "concrete" entries |
| Rationale nodes | discarded; regenerated from docstrings and the optional extraction queue | most were reduced to bare labels |
| External sources | re-ingested from their registered source paths and URLs | content-hashed duplicates and orphaned chunks exist |
| `knowledge_links`, similarity edges | discarded | v2 does not store similarity as edges |
| `edge_feedback`, hop policy adjustments | discarded | collected by a feedback loop that never ran end to end |

`omni migrate --from v0.8` runs this as a dry run first, printing counts per category and the review-queue size it will create, then applies it into new environment databases without touching the v0.8 files.

## 20. References

Grouped by where they are used. Each entry is a source for a technique or formula in this RFC; none is cited as evidence that the technique will work on this corpus, which is what the benchmark (section 16) is for.

### Retrieval and ranking (section 9)

- Robertson, S. & Zaragoza, H. (2009). The Probabilistic Relevance Framework: BM25 and Beyond. *Foundations and Trends in Information Retrieval*, 3(4), 333–389. — BM25 scoring in FTS5.
- Cormack, G. V., Clarke, C. L. A. & Büttcher, S. (2009). Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods. *SIGIR 2009*. — RRF, k = 60.
- Reimers, N. & Gurevych, I. (2019). Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks. *EMNLP 2019*. — bi-encoder retrieval.
- Nogueira, R. & Cho, K. (2019). Passage Re-ranking with BERT. arXiv:1901.04085. — cross-encoder reranking.
- Carbonell, J. & Goldstein, J. (1998). The Use of MMR, Diversity-Based Reranking for Reordering Documents and Producing Summaries. *SIGIR 1998*. — MMR in packing.
- Lewis, P. et al. (2020). Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks. *NeurIPS 2020*. — framing of retrieval for generation.
- Manning, C. D., Raghavan, P. & Schütze, H. (2008). *Introduction to Information Retrieval*. Cambridge University Press. — inverted indexes, evaluation measures.

### Embeddings and vector search (sections 4, 9, 17)

- Nussbaum, Z., Morris, J. X., Duderstadt, B. & Mulyar, A. (2024). Nomic Embed: Training a Reproducible Long Context Text Embedder. arXiv:2402.01613. — `en` profile candidate.
- Wang, L. et al. (2024). Multilingual E5 Text Embeddings: A Technical Report. arXiv:2402.05672. — `multilingual` profile candidate.
- Kusupati, A. et al. (2022). Matryoshka Representation Learning. *NeurIPS 2022*. — 256-dimension truncation option.
- Malkov, Yu. A. & Yashunin, D. A. (2020). Efficient and Robust Approximate Nearest Neighbor Search Using Hierarchical Navigable Small World Graphs. *IEEE TPAMI*, 42(4), 824–836. — optional HNSW cache.
- Radovanović, M., Nanopoulos, A. & Ivanović, M. (2010). Hubs in Space: Popular Nearest Neighbors in High-Dimensional Data. *JMLR*, 11, 2487–2531. — why similarity is not stored as graph edges.

### Calibration (sections 8, 9, 12, 16)

- Platt, J. (1999). Probabilistic Outputs for Support Vector Machines and Comparisons to Regularized Likelihood Methods. In *Advances in Large Margin Classifiers*, MIT Press. — Platt scaling.
- Zadrozny, B. & Elkan, C. (2002). Transforming Classifier Scores into Accurate Multiclass Probability Estimates. *KDD 2002*. — isotonic alternative.
- Guo, C., Pleiss, G., Sun, Y. & Weinberger, K. Q. (2017). On Calibration of Modern Neural Networks. *ICML 2017*. — ECE.

### Linking and record linkage (section 8)

- Fellegi, I. P. & Sunter, A. B. (1969). A Theory for Record Linkage. *Journal of the American Statistical Association*, 64(328), 1183–1210. — contract matching.
- Winkler, W. E. (1988). Using the EM Algorithm for Weight Computation in the Fellegi–Sunter Model of Record Linkage. *Proceedings of the Section on Survey Research Methods, American Statistical Association*. — EM-fitted m/u.
- Dempster, A. P., Laird, N. M. & Rubin, D. B. (1977). Maximum Likelihood from Incomplete Data via the EM Algorithm. *JRSS Series B*, 39(1), 1–38.
- Shen, W., Wang, J. & Han, J. (2015). Entity Linking with a Knowledge Base: Issues, Techniques, and Solutions. *IEEE TKDE*, 27(2), 443–460. — mention detection, candidate generation, disambiguation for doc↔code.
- Aho, A. V. & Corasick, M. J. (1975). Efficient String Matching: An Aid to Bibliographic Search. *Communications of the ACM*, 18(6), 333–340. — symbol dictionary scan.

### Deduplication and NLI (section 11)

- Broder, A. Z. (1997). On the Resemblance and Containment of Documents. *Compression and Complexity of Sequences 1997*. — MinHash.
- Leskovec, J., Rajaraman, A. & Ullman, J. D. (2020). *Mining of Massive Datasets*, 3rd ed., ch. 3. Cambridge University Press. — LSH banding (b, r) and the S-curve.
- Williams, A., Nangia, N. & Bowman, S. R. (2018). A Broad-Coverage Challenge Corpus for Sentence Understanding through Inference. *NAACL 2018*. — MNLI.
- Conneau, A. et al. (2018). XNLI: Evaluating Cross-lingual Sentence Representations. *EMNLP 2018*. — multilingual NLI.
- He, P., Gao, J. & Chen, W. (2023). DeBERTaV3: Improving DeBERTa using ELECTRA-Style Pre-Training with Gradient-Disentangled Embedding Sharing. *ICLR 2023*. — NLI model family.
- Shumailov, I. et al. (2024). AI Models Collapse When Trained on Recursively Generated Data. *Nature*, 631, 755–759. — why compaction keeps sources and gates rewrites.

### Graph algorithms (section 10)

- Dijkstra, E. W. (1959). A Note on Two Problems in Connexion with Graphs. *Numerische Mathematik*, 1, 269–271. — exact explanation paths on −log costs.
- Yen, J. Y. (1971). Finding the K Shortest Loopless Paths in a Network. *Management Science*, 17(11), 712–716. — `omni_trace`.
- Crestani, F. (1997). Application of Spreading Activation Techniques in Information Retrieval. *Artificial Intelligence Review*, 11(6), 453–482. — spreading-activation lineage of graph expansion.
- Haveliwala, T. H. (2002). Topic-Sensitive PageRank. *WWW 2002*. — seed-biased PageRank; the restart vector of the expansion step.
- Andersen, R., Chung, F. & Lang, K. (2006). Local Graph Partitioning using PageRank Vectors. FOCS 2006. — bounded PPR by push, work independent of graph size.
- Traag, V. A., Waltman, L. & van Eck, N. J. (2019). From Louvain to Leiden: Guaranteeing Well-Connected Communities. *Scientific Reports*, 9, 5233. — community summaries (v2.1).
- Edge, D. et al. (2024). From Local to Global: A Graph RAG Approach to Query-Focused Summarization. arXiv:2404.16130. — GraphRAG (compared; community summaries kept optional).
- Gutiérrez, B. J. et al. (2024). HippoRAG: Neurobiologically Inspired Long-Term Memory for Large Language Models. *NeurIPS 2024*. — seed-then-propagate retrieval over a knowledge graph.

### Trust, statistics and learning loops (sections 12, 13, 16)

- Jøsang, A. & Ismail, R. (2002). The Beta Reputation System. *15th Bled Electronic Commerce Conference*. — Beta trust with forgetting factor.
- Efron, B. & Morris, C. (1975). Data Analysis Using Stein's Estimator and Its Generalizations. *JASA*, 70(350), 311–319. — empirical-Bayes shrinkage of predicate weights.
- Settles, B. (2009). *Active Learning Literature Survey*. Computer Sciences Technical Report 1648, University of Wisconsin–Madison. — review-queue ordering by uncertainty and value.
- Efron, B. & Tibshirani, R. J. (1993). *An Introduction to the Bootstrap*. Chapman & Hall. — paired bootstrap gates.
- Järvelin, K. & Kekäläinen, J. (2002). Cumulated Gain-Based Evaluation of IR Techniques. *ACM TOIS*, 20(4), 422–446. — nDCG.
- Bagga, A. & Baldwin, B. (1998). Algorithms for Scoring Coreference Chains. *LREC 1998 Workshop on Linguistic Coreference*. — B³ clustering metric.

### Incremental processing and provenance (sections 5, 7, 14)

- Gupta, A. & Mumick, I. S. (1995). Maintenance of Materialized Views: Problems, Techniques, and Applications. *IEEE Data Engineering Bulletin*, 18(2), 3–18. — reconciliation as incremental view maintenance.
- Wagner, T. A. & Graham, S. L. (1998). Efficient and Flexible Incremental Parsing. *ACM TOPLAS*, 20(5), 980–1013. — basis of tree-sitter's incremental parsing.
- Moreau, L. & Missier, P. (eds.) (2013). PROV-DM: The PROV Data Model. W3C Recommendation. — evidence and revision provenance model.
- He, P., Zhu, J., Zheng, Z. & Lyu, M. R. (2017). Drain: An Online Log Parsing Approach with Fixed Depth Tree. *ICWS 2017*. — template extraction for log-like sources (later phase).

### Specifications and software

- SQLite: FTS5 extension, WAL mode, STRICT tables, online backup API, PRAGMA data\_version semantics (why it is not used), `sqlite3_set_authorizer` — sqlite.org documentation.
- tree-sitter parser generator and grammars — tree-sitter.github.io.
- SCIP Code Intelligence Protocol — Sourcegraph, github.com/sourcegraph/scip.
- Model Context Protocol specification — modelcontextprotocol.io.
- ONNX Runtime — onnxruntime.ai.
- OpenAPI Specification 3.1 and AsyncAPI Specification 3.0 — contract sources.
- uv / uvx — Astral, docs.astral.sh/uv.
