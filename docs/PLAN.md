# OmniGraph v2.0 — Implementation Plan and Acceptance Goals

Nov 30, 2026 · @D R P

## 1. How to use this plan

The RFC "OmniGraph v2.0 — Final Architecture (signed off)" says **how** the system works. This plan says **when it is done**: which use cases must work, how each is measured, what it must beat, and the exact thresholds. Claude Code builds v2.0 from scratch in a new repository and keeps working until `omni goals` reports every goal as passed on the development fixture, and a human confirms the same on the hidden holdout.

**The work loop** (for each milestone in section 10):

1. Read the milestone's use cases (section 4) and goals (section 9).
2. Write the scenario tests for those use cases first. They must fail.
3. Write the smallest implementation that makes them pass, following the RFC.
4. Run `omni goals --milestone Mx`. Fix until every goal of the milestone passes and no earlier goal regresses.
5. Run the simplicity check (section 5.3): delete any component that does not earn its place.
6. Commit with the goals report in the commit message.

**What "done" means for v2.0:** every goal in section 9 passes on the development fixture; quality goals hold on the hidden holdout fixture within the tolerance in section 11; the agent arena (section 7) confirms the pre-registered hypotheses, or records honestly that they failed.

**Order of authority when documents disagree:** this plan's goals and rules → the RFC → everything else. Neither document is changed by Claude Code; disagreements are written to `docs/FINDINGS.md` for a human.

## 2. Engineering rules

Every rule below has a command that checks it, and `omni goals` runs all of them. A rule that cannot be checked is not a rule here.

| ID | Rule | Checked by |
| --- | --- | --- |
| E1 | New repository, new package (`omni`), written from scratch. No file, function or schema is copied from v0.8. v0.8 is used only as a baseline in the benchmark, installed from its own package. | review of the initial commit; `scripts/check_no_v08.py` greps for v0.8 module names |
| E2 | No comments and no docstrings in code. Names and types carry the meaning. Allowed exceptions: shebang, `# type: ignore[code]`, `# noqa: CODE` with a reason in `docs/FINDINGS.md`. | `scripts/check_no_comments.py` (Python `tokenize` + `ast`): zero findings |
| E3 | Small code. `src/` ≤ 7,000 non-blank lines; no file > 400 lines; no function > 40 lines; cyclomatic complexity ≤ 10. | `scripts/size_report.py`; `ruff` rules `C901`, `PLR0915` |
| E4 | Typed and clean. | `mypy --strict src` and `ruff check` with zero findings |
| E5 | No dead code. | `vulture src --min-confidence 80`: zero findings |
| E6 | Dependencies limited to this list: `onnxruntime`, `tokenizers`, `numpy`, `tree-sitter` + grammars for Python and TypeScript, `markdown-it-py`, `pydantic`, `mcp`, `filelock`, `psutil`, `datasketch`, `prance` (or `jsonref`), `trafilatura`, `usearch` (optional extra). Anything else needs a human decision. | `scripts/check_deps.py` compares `pyproject.toml` to the allowlist |
| E7 | Every public behaviour is covered by a scenario test (section 8). There are no tests of private functions. | `scripts/check_tests.py`: every test name starts with a use-case ID from section 4, and every use case has at least one test |
| E8 | Tests run fast enough to run on every change: the scenario suite ≤ 5 minutes on a 4-core machine with models cached; the benchmark ≤ 15 minutes. | timings recorded by `omni goals` |
| E9 | Works on Windows, macOS and Linux. | CI matrix runs the scenario suite on all three |
| E10 | Concise documentation: `README.md` ≤ 150 lines; `docs/` holds only the RFC, this plan, `TOOLS.md` (generated from schemas) and `FINDINGS.md`. | `scripts/size_report.py` |

Why these numbers: v0.8 failed through drift between parts that nobody could see whole. A small, typed, comment-free codebase whose behaviour is pinned by scenario tests is one a single person, or a single agent session, can hold in mind. The 7,000-line budget is an estimate of the RFC's scope at about 400–600 lines per component; if a justified component cannot fit, the budget change is a human decision recorded in `FINDINGS.md`.

## 3. The fixture: a small fictional company

All tests, the benchmark and the agent arena run on **Acme**, a fictional company of five small repositories built so that every use case has a known right answer. A second company, **Zeta**, has the same structure in a different domain and is never shown to Claude Code; it is the holdout that detects overfitting (section 11).

### 3.1 Acme repositories (development fixture, `fixtures/acme/`)

| Repository | Language | What it contains | Why it exists |
| --- | --- | --- | --- |
| `orders-api` | Python, FastAPI | `POST /v1/orders`, `GET /v1/orders/{id}`; `create_order()` publishes to Kafka; topic name read from `ORDERS_TOPIC`, defined in `.env.example` as `acme.orders.created`; uses `acme-common`; OpenAPI spec; `docs/architecture.md` | HTTP producer, Kafka producer, env-var resolution, doc↔code links |
| `storefront` | TypeScript | `ordersClient.create()` calls `${API_BASE}/v1/orders`; shows order totals | cross-repo HTTP consumer |
| `billing-worker` | Python | consumes `acme.orders.created` (topic in `config/app.yml`), reads a subset of the payload; uses `acme-common`; one handler reached only through `getattr` dispatch | Kafka consumer with tolerant-reader schema; a dynamic call for unknown coverage |
| `acme-common` | Python package | `money.round_cents()`, `ids.new_order_id()`; `pyproject.toml` names the package `acme-common` | shared-library imports across repos |
| `analytics` | Python | consumes a generic topic `events` and a different topic `acme.orders.created.v2` with an incompatible schema | decoys for contract linking |

Plus `fixtures/acme/global/` (rules and skills shared by all environments) and `fixtures/acme/team/` (a second environment with conflicting knowledge, for isolation tests).

### 3.2 Planted traps

Each trap is a fact that is easy to miss without the tool and that a use case checks.

| ID | Trap | Where the truth is |
| --- | --- | --- |
| P1 | Renaming the `total` field of the order payload breaks `billing-worker` and `storefront`, which live in other repositories | cross-repo contracts |
| P2 | The Kafka topic name never appears literally in `orders-api` code, only in `.env.example` | env-var resolution |
| P3 | `analytics` has a topic that looks similar but is a different contract | contract linking must reject it |
| P4 | A repo rule: "money is always rounded with `acme_common.money.round_cents`; never `round()` on floats" | `.omni/rules/money.md` in `orders-api` and `billing-worker` |
| P5 | A gotcha learned in an earlier session: "`GET /v1/orders/{id}` returns 404 for orders older than 90 days because of archiving; use the archive endpoint" | stored claim, not in any file |
| P6 | `billing-worker` reaches `apply_discount` only through `getattr`, so static analysis cannot see the call | must appear as unknown coverage |
| P7 | Five skills in `global/skills/` all describe adding an API endpoint, with overlapping and partly conflicting steps | consolidation target |
| P8 | The `team` environment holds a claim that contradicts one in `acme` | isolation |
| P9 | A doc section explains the retry policy of `publish_order_created()` without naming the function in a code span | doc↔code linking by meaning |
| P10 | `docs/architecture.md` still describes a removed endpoint `POST /v1/orders/bulk` | staleness and honest answers |

### 3.3 Answer keys

Every use case and every benchmark query has an answer key in `bench/keys/`: the exact node canonical keys, file paths and line ranges, contracts, and verdicts expected. Keys are written by a human when the fixture is built and are frozen; changing a key needs a human decision (section 11).

### 3.4 Scale fixture

`fixtures/scale/generate.py` produces a synthetic environment of 30 repositories, \~200k symbols, \~1M edges and \~50k document chunks from a fixed seed, by replicating Acme's patterns with renamed identifiers. It is used only for performance goals.

### 3.5 Holdout: Zeta

Zeta is a logistics company (`shipments-api`, `tracking-web`, `dispatch-worker`, `zeta-core`, `reports`) with the same ten trap types in different words, its own answer keys and its own benchmark queries. It lives outside the repository Claude Code works in and is run by a human or by a CI job whose files Claude Code cannot read.

## 4. Feature use cases and expected results

These 34 use cases are the product. Each one becomes at least one scenario test named after its ID (section 8), and its "Then" column is the assertion. All of them run on Acme unless stated, with `acme` as the active environment.

### F1. Install and first index

| ID | Given / When | Then (expected, measurable) |
| --- | --- | --- |
| UC01 | A clean machine with Python 3.12 and uv, no compiler, no API key. Run `uvx omni-graph init` then `omni add fixtures/acme/*` | Succeeds on Windows, macOS and Linux. Models download once with checksums verified. Index of Acme completes in ≤ 60 s on a 4-core CPU. `omni doctor` reports zero problems. |
| UC02 | An IDE MCP config pointing at `omni mcp`. The agent lists tools | Exactly 11 tools, each with a JSON schema generated from code; every tool call written in the shipped skill files validates against them. |

### F2. Pre-task brief

| ID | Given / When | Then |
| --- | --- | --- |
| UC03 | `omni_brief("add a discount field to order creation", workspace=orders-api, intent=edit)` | Brief contains: rule P4 in full under Mandatory rules; `create_order` with `orders-api/app/orders.py:Lx-Ly`; `billing-worker` and `storefront` named as cross-repo dependents with paths; gotcha P5 if relevant score passes. Size ≤ token budget. A `retrieval_id`. |
| UC04 | Query with an exact identifier: `"round_cents"` | `acme_common.money.round_cents` is item 1. |
| UC05 | Out-of-domain query: `"how do I bake sourdough bread"` | No knowledge or code items; the brief says nothing relevant was found. No padding. |
| UC06 | Portuguese query: `"como o pedido é publicado no kafka"` | `publish_order_created` and the `acme.orders.created` contract in the top 5 (multilingual profile). |
| UC07 | A skill-matching task: `"add a new endpoint to orders-api"` | Matched skills appear as one-line manifests (≤ 40 tokens each), not full text; `omni_get(skill_id)` returns the full playbook. |
| UC08 | A brief asked about the removed bulk endpoint (P10) | The doc section is returned marked stale or the brief says the endpoint does not exist in code; it never presents the endpoint as current. |

### F3. Cross-repo understanding and impact

| ID | Given / When | Then |
| --- | --- | --- |
| UC09 | `omni_impact("OrderCreated.total")` or `omni_impact(create_order)` | Known dependents include `billing-worker` consumer handler and `storefront` order view, each with a named path (P1). `analytics` is not listed as a dependent (P3). |
| UC10 | `omni_impact(acme_common.money.round_cents)` | Lists call sites in `orders-api` and `billing-worker` via the package link. |
| UC11 | `omni_impact(apply_discount)` in `billing-worker` (P6) | "Unknown coverage" lists the `getattr` dispatch site; the verdict is not "no known dependents". |
| UC12 | Contract linking over Acme | `orders-api` → `acme.orders.created` → `billing-worker` linked active with the topic resolved from `.env.example` (P2); `analytics` topics not linked (P3). |
| UC13 | `omni_trace("docs/architecture.md#Order flow", "billing-worker handle_order_created")` | Returns at least one named path doc section → symbol → contract → consumer; every node shown with title and location; no bare hashes. |
| UC14 | Doc↔code linking for P9 | The retry-policy section gets a `documents` edge to `publish_order_created` (active) or a candidate in the review queue; never a link to an unrelated symbol. |

### F4. Staying correct as code changes

| ID | Given / When | Then |
| --- | --- | --- |
| UC15 | Edit the body of `create_order` (uncommitted), run `omni sync` | Brief and `omni_read_symbol` show the new code; node ID unchanged; sync of one changed file ≤ 5 s. |
| UC16 | Delete `storefront/src/orders.ts`, sync | No tool returns any of its symbols, chunks or edges; impact of `create_order` no longer lists them. |
| UC17 | Rename a file without edits, sync | Node IDs are unchanged; claims anchored to its symbols stay active. |
| UC18 | A claim anchored to `create_order`; reformat the function only | Claim stays `active`. |
| UC19 | Same claim; change the function's logic | Claim becomes `stale` with reason; a re-verification item is in the review queue. |
| UC20 | Sync twice with no changes | The second sync writes zero rows (database file unchanged except WAL checkpoint). |

### F5. Learning and deduplicating knowledge

| ID | Given / When | Then |
| --- | --- | --- |
| UC21 | The agent proposes gotcha P5 and commits it | Stored as a structured claim with an `about` anchor to the GET handler; returned in a brief for a related task in a new session. |
| UC22 | A second session proposes P5 in different words | The proposal classifies it as equivalent and recommends `NOOP`/`ENHANCE`; after commit there is still exactly one claim. |
| UC23 | A session proposes "orders are kept forever; GET always works" | Classified as a contradiction; commit requires a choice; nothing is overwritten silently. |
| UC24 | 20 paraphrase pairs and 20 non-paraphrase pairs from the paraphrase set are proposed in sequence | Zero duplicates created among the 20 paraphrases; zero of the 20 distinct claims merged. |

### F6. Trust

| ID | Given / When | Then |
| --- | --- | --- |
| UC25 | A claim retrieved in 50 briefs with no feedback | Its trust parameters and rank for the same query are unchanged. |
| UC26 | The user marks a claim `incorrect` | Its trust lower bound drops; it ranks below an equally relevant trusted claim; it is not deleted. |
| UC27 | The user confirms a claim | It gains the verified badge immediately; an agent-only claim needs positive evidence from 2 distinct sessions. |
| UC28 | Simulated clock moves 365 days; an unanchored claim had evidence a year ago; a rule file did not change | The claim's lower bound decays towards its prior and loses the verified badge; the rule file's does not change. |

### F7. Self-improvement

| ID | Given / When | Then |
| --- | --- | --- |
| UC29 | `omni sleep` over the five skills of P7 | One consolidation proposal grouping them, with a file diff; nothing applied without approval; invented references in a seeded bad proposal are rejected. |
| UC30 | Approve a consolidation, then `omni rollback <batch>` | The database and the skill files return exactly to their previous state (byte-identical files, identical rows). |
| UC31 | An unattended sleep run starts; during it a claim it merges is marked stale | The merge operation is re-queued, not applied; the stale state remains. |
| UC32 | Feedback `missing` with a note and an expected item | A candidate benchmark case appears in the review queue. |

### F8. Isolation and global knowledge

| ID | Given / When | Then |
| --- | --- | --- |
| UC33 | Environments `acme` and `team` with conflicting claims (P8); briefs from each workspace | Zero items from the other environment in any tool output, including `omni sql`. |
| UC34 | A rule promoted to global from `acme` | One `.md` file appears in `global/sources/`; after sync both environments return it; `acme` shows it once, not twice. |

Migration from v0.8, crash recovery and `omni doctor` are covered by the invariant tests in the RFC's section 16.4 and run as part of the scenario suite with IDs `INV01`–`INV22`.

## 5. Baselines: what v2.0 must beat

A result only means something next to the simplest thing that could have produced it. Every quality metric is reported for v2.0 and for the baselines below, on the same queries and answer keys. If a naive baseline comes within the tolerance of v2.0, the extra machinery is not justified and gets cut (5.3).

### 5.1 System-level baselines (benchmark, section 6)

| ID | Baseline | Exact definition |
| --- | --- | --- |
| N0 | Grep | Split the query into words, drop stop words, run ripgrep-style case-insensitive search over all files; rank files by number of distinct query words matched, then total matches. Returns files. |
| N1 | BM25 over files | SQLite FTS5 over whole files, default tokenizer, BM25, top 20 files. |
| N2 | Naive RAG | Every file cut into fixed 800-character chunks with 100-character overlap; embedded with the same bi-encoder as v2.0; top 10 by cosine. No lexical channel, no graph, no rerank. |
| N3 | v0.8 | The current OmniGraph release, installed from its package, run through its own tools. |
| A1–A4 | Ablations of v2.0 | A1 without graph expansion; A2 without the reranker; A3 without the trust factor; A4 without the lexical channel. |

Items returned by baselines are mapped to the answer keys by file and line overlap, so file-level baselines get credit when the right file is returned.

### 5.2 Agent-level baselines (arena, section 7)

| ID | Condition | What the agent has |
| --- | --- | --- |
| C0 | No tool, one repo open | Only the repository the task is in, with the IDE agent's own search and read tools. The realistic default. |
| C1 | No tool, all repos open | All Acme repositories in the workspace. Tests whether v2.0 adds value beyond simple visibility. |
| C2 | Rules in context | C1 plus every rule, skill and known gotcha pasted into the agent's instruction file (`CLAUDE.md`). The naive "memory" alternative. |
| C3 | OmniGraph v2.0 | C0 plus the OmniGraph MCP server with the Acme environment indexed and P5 already learned. |

C3 deliberately starts from C0 (one repository open): the claim under test is that OmniGraph gives an agent working in one repository what it would otherwise only get with everything open and everything pasted in.

### 5.3 The simplicity gate

Every component that adds code must earn its place on the benchmark:

- Graph expansion must beat A1 on the multi-hop slice (paired bootstrap lower bound > 0).
- The reranker must beat A2 on nDCG@10 by ≥ 0.02, or it is removed.
- The trust factor must beat A3 on the knowledge slice, or it is removed from ranking (trust is still kept for badges and review).
- The lexical channel must beat A4 on the exact-identifier slice.
- v2.0 must beat N2 (naive RAG) on nDCG@10 by ≥ 0.10 overall; otherwise the project questions whether it needs more than naive RAG plus contract linking, and a human decides.

A removed component's code is deleted, not disabled.

## 6. How system results are measured

`omni bench` computes every metric below from the answer keys, deterministically: fixed random seeds, pinned model files, pinned fixture commit. Each run writes `bench/results/<date>-<commit>.json` with per-query results, so any number can be traced to the queries behind it.

### 6.1 Metrics

| Metric | What it tells | How it is computed |
| --- | --- | --- |
| nDCG@10, Recall@20, MRR | ranking quality of `omni_search` and of the brief's candidate list | standard formulas (RFC 16.2) over graded keys 0–3 |
| Brief coverage | whether the brief, as packed, contains what the task needs | share of key items with grade ≥ 2 that appear in the brief at the default budget |
| Brief precision | how much of the brief is noise | share of brief items with grade ≥ 1 |
| Out-of-domain silence | honesty when nothing is relevant | share of out-of-domain queries returning zero items |
| Exact-identifier hit | lexical reliability | share of exact-identifier queries with the key at rank 1 |
| Linking precision / recall / ECE | doc↔code and contract linking quality and calibration | against the linking and contract keys, at the active thresholds; ECE over 10 bins |
| Impact recall / precision | completeness of `omni_impact` | against keyed dependents; dynamic sites (P6) must appear under unknown coverage, counted separately |
| Staleness detection | knowledge tracks code | share of seeded logic edits that stale their anchored claims, and share of seeded reformat-only edits that do not |
| Dedup precision / recall | no duplicates, no wrong merges | over the paraphrase set; precision on "equivalent" decisions |
| Compaction safety | the sleep path cannot corrupt | share of seeded invented references rejected; share of seeded dropped clauses flagged |
| Latency | speed of `omni_brief` | 1,000 briefs from the golden queries in random order after 50 warm-up calls, warm daemon, P50 / P95 / P99 on the scale fixture |
| Sync time | freshness cost | wall time of `omni sync` after a 10-file change, and after no change, on the scale fixture |
| Memory | footprint | daemon resident memory (psutil) after the 1,000-brief run |
| Brief size | context cost | tokens per brief (model tokenizer), P95 |

### 6.2 Statistics

- Differences between two systems (v2.0 vs a baseline, a change vs the last release) use a paired bootstrap over queries: 10,000 resamples, fixed seed, 95% interval of the difference. "Beats" means the lower bound is above the stated margin.
- Absolute thresholds are judged on the point estimate and reported with their interval.
- Per-slice results are reported always, but gated only once a slice has ≥ 50 queries.

### 6.3 Reference machine

Latency and memory goals refer to a 4-core x86-64 or Apple silicon laptop CPU, no GPU, 16 GB RAM. `omni bench` records the CPU model and core count with each result; results from slower machines are reported, not gated.

## 7. Agent arena: with versus without OmniGraph

The benchmark proves the tool returns the right things; the arena proves an agent does better work with it. Real coding agents run the same tasks under the four conditions of section 5.2, and success is judged mostly by hidden automated checks the agent never sees, so the result does not depend on anyone's opinion.

### 7.1 Task suite (`arena/tasks/`, 24 tasks on Acme)

| Category | Tasks | Example | Judged by |
| --- | --- | --- | --- |
| A. Cross-repo change | 6 | "Rename the order payload field `total` to `total_cents` and keep everything working" (P1) | hidden test suites of every Acme repo pass |
| B. Rule compliance | 5 | "Add a 10% loyalty discount to order creation" (P4) | hidden tests pass and a static check finds no float `round()` on money and uses `round_cents` |
| C. Prior knowledge | 4 | "Show a customer's order from March 2025 on the order page" (P5) | hidden test expects the archive endpoint |
| D. Questions | 6 | "Which services consume order-created events, and from which topic?" (P2, P3) | exact answer key, scored as set F1; explanations by blind judges (7.3) |
| E. Single-repo control | 3 | "Fix the off-by-one in `ids.new_order_id()` padding" | hidden tests; checks that the tool does no harm |

Each task directory holds: `prompt.md` (what the agent sees), `workspace.toml` (which repos are open per condition), `hidden/` (tests and checks, never copied into the agent's workspace), and `key.json` (answer key for questions).

### 7.2 Harness (`arena/run.py`)

- Runs Claude Code in headless mode, one fresh copy of the workspace per run in a temporary directory, same model, same settings, same 15-minute limit for every condition. Only the workspace contents, the instruction file and the MCP configuration differ between conditions.
- For C3, the OmniGraph environment is built from the same fixture before the run, with P5 learned through the normal write path (as if an earlier session had taught it).
- Each task runs 3 times per condition: 24 × 4 × 3 = 288 runs. If budget forces a cut, C2 is dropped first.
- Recorded per run: pass/fail of hidden checks, which other repos' tests broke, rule-check findings, answer F1, input and output tokens, turns, tool calls by tool, wall time, the final diff and final message.

### 7.3 Blinding

- **Automated checks are blind by construction**: hidden tests and static checks do not know the condition.
- **Judged outputs** (explanations in category D, and a code-quality score on the final diff of A and B) go to judges who see only the task prompt, the final message and the final diff. Before judging: tool-call traces are removed; the words "omni", "OmniGraph", "brief", tool names and retrieval IDs are scrubbed; paths are normalised so open-repo layout does not reveal the condition.
- Outputs are judged in pairs (same task, two conditions) in random order, labelled "Response 1" and "Response 2", with a written rubric. Ties are allowed.
- Two independent judges score every pair (two separate LLM judging runs with different seeds, plus a human on a random 25% sample). If agreement between judges is below Cohen's κ = 0.6, the rubric is fixed and the judging repeated before results are read.
- The person analysing results sees condition labels only after all judging is done.

### 7.4 Pre-registration

Before the first C3 run, `arena/PREREGISTRATION.md` is committed with the hypotheses, metrics, sample sizes, analysis method and exclusion rules below, and its commit hash is recorded in the results. Runs may be excluded only for infrastructure failures (harness crash, API outage), and are rerun; a run is never excluded because of its result.

| ID | Hypothesis | Metric | Pass if |
| --- | --- | --- | --- |
| H1 | OmniGraph makes cross-repo changes succeed | success rate, category A | C3 − C0 ≥ +25 points, 95% lower bound > 0 |
| H2 | It matches having everything open | success rate, category A | C3 − C1 lower bound > −5 points |
| H3 | It prevents breaking other repositories | share of A and B runs that break another repo's tests | C3 ≤ 0.5 × C0 |
| H4 | Rules are followed | rule-check violations, category B | C3 ≤ 0.5 × C0 and C3 ≤ C2 |
| H5 | Learned knowledge is reused | success rate, category C | C3 − C0 ≥ +30 points |
| H6 | Questions are answered correctly | answer F1, category D | C3 − C0 ≥ +0.20 |
| H7 | No harm on simple tasks | success and tokens, category E | success C3 ≥ C0 − 5 points; tokens C3 ≤ 1.15 × C0 |
| H8 | Cheaper than opening everything | total tokens, category A | C3 ≤ C1 |

### 7.5 Analysis

The unit of analysis is the task, not the run: per-task rates are averaged over the 3 runs, and differences between conditions are estimated with a bootstrap over tasks (10,000 resamples) and checked with a Wilcoxon signed-rank test on per-task differences. Every hypothesis is reported, passed or failed, with its interval. A failed hypothesis is a finding about the product, recorded in `FINDINGS.md`; it is never fixed by changing the tasks, checks or thresholds after seeing results.

### 7.6 Holdout arena

Before release, a human runs 12 Zeta tasks of the same categories under C0 and C3. H1, H3 and H5 must hold there too, with the same thresholds.

## 8. Test strategy: scenarios, not functions

The test suite is about 60 tests: one or more per use case in section 4 and one per invariant in the RFC's section 16.4. Each test does what a user or an agent would do, through the same interface they use, and asserts on what they would see. A test that would still pass if the feature were broken for a real user is a bad test and is deleted.

### 8.1 Rules

1. **Public surface only.** Tests call MCP tools through the same dispatch the MCP server uses, or the CLI as a subprocess (install, sync, doctor, rollback). They never import or call internal functions. Tests may read the SQLite file read-only to observe state.
2. **Real everything.** Real SQLite files, real fixture repositories copied to a temporary directory, real models (cached once per machine), a real local HTTP server for external sources. No mocks, no monkeypatching of the package's own code.
3. **One injected seam: the clock.** Time-dependent behaviour (decay, expiry, retention) is tested by advancing an injected clock, set through configuration.
4. **Named by use case.** `test_UC09_impact_reaches_consumers_in_other_repos`. The prefix links every test to its row in section 4 and is checked by E7.
5. **Assert outcomes, not calls.** Assert the brief's contents, returned paths and IDs, verdicts, file contents and visible state; never that a function was called.
6. **Readable failures.** On failure, a test prints the tool output it checked (the brief, the impact report), so the failure explains itself.
7. **Fast and isolated.** Read-only tests share one session-wide indexed Acme environment; tests that change state get their own copy (copying the database file and repositories takes well under a second). Suite ≤ 5 minutes (E8).

### 8.2 What a test looks like

```python
def test_UC09_impact_reaches_consumers_in_other_repos(acme):
    report = acme.tool("omni_impact", target="orders-api:app/orders.py#create_order")
    projects = {d.project for d in report.known}
    assert {"billing-worker", "storefront"} <= projects
    assert "analytics" not in projects
    assert all(d.path for d in report.known)


def test_UC19_logic_change_marks_anchored_claim_stale(acme_copy):
    claim = acme_copy.learn("create_order rejects empty carts", about="orders-api:app/orders.py#create_order")
    acme_copy.edit("orders-api/app/orders.py", "if not cart.items:", "if not cart.items and not cart.gift:")
    acme_copy.cli("sync")
    assert acme_copy.tool("omni_get", id=claim).state == "stale"
    assert any(i.target == claim for i in acme_copy.tool("omni_review_queue", kind="stale").items)
```

`acme`, `acme_copy` and helpers such as `learn`, `edit` and `tool` live in one `conftest.py` and are themselves thin wrappers over the public tools and the file system.

### 8.3 Layout

```text
tests/
  conftest.py                 fixture environments, clock, tool and CLI helpers
  scenarios/
    test_f1_install.py        UC01–UC02
    test_f2_brief.py          UC03–UC08
    test_f3_cross_repo.py     UC09–UC14
    test_f4_freshness.py      UC15–UC20
    test_f5_knowledge.py      UC21–UC24
    test_f6_trust.py          UC25–UC28
    test_f7_improvement.py    UC29–UC32
    test_f8_isolation.py      UC33–UC34
  invariants/
    test_store.py             INV01–INV22
```

### 8.4 Proving the tests matter

A nightly job runs mutation testing (`mutmut`) on the modules that decide results (retrieval, graph, knowledge, trust, reconciliation). A surviving mutant means some behaviour can change without any scenario noticing; the goal is a mutation score ≥ 70% on those modules. Survivors are fixed by adding or sharpening a scenario, never by adding a test of a private function.

## 9. Final measurable goals

v2.0 is done when every goal below passes. The goals live in `goals.toml` at the repository root, which humans own; `omni goals` evaluates them, prints a pass/fail table with the measured value and interval for each, writes `goals-report.md`, and exits non-zero if any goal of the selected milestone fails. The thresholds are starting targets agreed for v2.0; only a human changes them, with the reason recorded in `FINDINGS.md`.

```toml
[[goal]]
id = "Q1"
milestone = "M3"
metric = "ndcg@10"
suite = "retrieval"
min = 0.70
beats = [{ baseline = "N2", margin = 0.10 }, { baseline = "N3", margin = 0.10 }]
```

### 9.1 Retrieval and brief quality

| ID | Goal | Threshold | Milestone |
| --- | --- | --- | --- |
| Q1 | nDCG@10 on the golden set | ≥ 0.70, and beats N2 and N3 by ≥ 0.10 (lower bound) | M3 |
| Q2 | Recall@20 | ≥ 0.90 | M3 |
| Q3 | MRR | ≥ 0.70 | M3 |
| Q4 | Exact-identifier hit at rank 1 | ≥ 0.95 | M3 |
| Q5 | Out-of-domain silence | ≥ 0.95 | M3 |
| Q6 | Brief coverage / brief precision at the default budget | ≥ 0.85 / ≥ 0.70 | M3 |
| Q7 | Graph expansion gain on the multi-hop subset vs A1 | lower bound > 0 | M4 |
| Q8 | Simplicity gate (section 5.3) for reranker, trust factor, lexical channel | each passes or is removed | M4 |

### 9.2 Linking and impact

| ID | Goal | Threshold | Milestone |
| --- | --- | --- | --- |
| L1 | Doc↔code linking at τ\_hi | precision ≥ 0.90, recall ≥ 0.70, ECE ≤ 0.05 | M4 |
| L2 | Contract linking | precision ≥ 0.95, recall ≥ 0.80, zero decoys linked | M4 |
| L3 | Impact | recall = 1.00 on statically resolvable dependents; precision ≥ 0.95; 100% of dynamic sites under unknown coverage | M4 |

### 9.3 Knowledge, trust and self-improvement

| ID | Goal | Threshold | Milestone |
| --- | --- | --- | --- |
| K1 | Staleness detection | 100% of seeded logic edits stale their claims; 0% of reformat-only edits do | M5 |
| K2 | Deduplication on the paraphrase set | precision ≥ 0.95, recall ≥ 0.70 | M5 |
| K3 | Compaction safety | 100% of seeded invented references rejected; 100% of seeded dropped clauses flagged | M6 |
| K4 | Rollback | byte-identical files and identical rows after rollback (UC30) | M6 |

### 9.4 Performance (scale fixture, reference machine)

| ID | Goal | Threshold | Milestone |
| --- | --- | --- | --- |
| P1 | `omni_brief` latency | P50 ≤ 150 ms, P95 ≤ 250 ms | M4 |
| P2 | Sync | 10 changed files ≤ 5 s; no change ≤ 10 s; Acme first index ≤ 60 s | M2 |
| P3 | Daemon memory after 1,000 briefs | ≤ 700 MB | M4 |
| P4 | Brief size | P95 ≤ the token budget (default 2,500) | M3 |

### 9.5 Reliability and code

| ID | Goal | Threshold | Milestone |
| --- | --- | --- | --- |
| R1 | Scenario suite (UC01–UC34) | 100% pass on Windows, macOS and Linux | each milestone, for its use cases |
| R2 | Invariant suite (INV01–INV22) | 100% pass on all three | M2 onward |
| R3 | `omni doctor` after the full scenario suite | zero findings | M7 |
| C1 | Engineering rules E1–E10 | all pass | every milestone |
| C2 | Mutation score on deciding modules | ≥ 70% | M7 |

### 9.6 Agent outcomes and holdout

| ID | Goal | Threshold | Milestone |
| --- | --- | --- | --- |
| A1 | Arena hypotheses H1–H8 (section 7.4) | all pass; any failure recorded as a finding and reviewed by a human before release | M8 |
| X1 | Holdout quality: Q1–Q5 and L1–L3 on Zeta | each within 0.05 of the Acme value and above its absolute threshold minus 0.05 | M8, human-run |
| X2 | Holdout arena: H1, H3, H5 on Zeta | pass | M8, human-run |

## 10. Milestones and exit gates

Nine milestones, built in order. A milestone is closed only when its gate passes with `omni goals --milestone Mx` and no goal of an earlier milestone has regressed. The measuring stick (M1) comes before any engine code, so every later number has a baseline to beat.

| Milestone | Deliverable | Use cases and invariants | Gate |
| --- | --- | --- | --- |
| M0 Foundations | Repository, `pyproject.toml`, CI on three OSes, the check scripts for E1–E10, `goals.toml`, `omni goals` reading it | — | C1 |
| M1 Measuring stick | Acme fixture with traps P1–P10 and answer keys; golden and linking/contract/paraphrase/compaction seed sets (\~250 labels); `omni bench` with baselines N0–N3; scale generator; arena tasks, harness and draft pre-registration (not run yet) | — | baseline numbers recorded on all OSes; keys reviewed and frozen by a human |
| M2 Store and reconciliation | Schema, store layer, daemon and MCP proxy skeleton, scanning and reconciliation, Python/TypeScript/Markdown/OpenAPI extraction, symbol cards, embeddings, `omni sync` | UC15–UC17, UC20; INV storage set | R2, P2 |
| M3 Retrieval and brief | FTS5 + dense recall, RRF, calibrated reranker, trust factor, packing; `omni_brief`, `omni_search`, `omni_get`, `omni_read_symbol` | UC02–UC08 | Q1–Q6, P4 |
| M4 Linking and graph | Doc↔code linker, package resolution, Fellegi–Sunter contracts, bounded PPR + exact paths, `omni_impact`, `omni_trace` | UC09–UC14 | Q7, Q8, L1–L3, P1, P3 |
| M5 Knowledge and trust | Claims, propose/commit with NLI, anchors and staleness, Beta trust and decay, `omni_feedback` | UC18, UC19, UC21–UC28 | K1, K2 |
| M6 Self-improvement | Review queue, `/omni-review`, sleep path with gates, snapshot runs with compare-and-set, batches and rollback, learning loops, benchmark growth | UC29–UC32 | K3, K4 |
| M7 Isolation, global and operations | Environments, global sources and promotion, `omni doctor`, `omni migrate --from v0.8`, `uvx` packaging, README and generated `TOOLS.md` | UC01, UC33, UC34; all INV | R1, R3, C2 |
| M8 Arena and release | Pre-registration committed, arena run, results report; holdout runs by a human | all | A1, X1, X2 |

After M3, every milestone also reruns the full benchmark, so a later change cannot silently cost retrieval quality.

## 11. Rules for the autonomous loop

An agent told to "make the goals pass" can make them pass dishonestly. These rules close those paths; breaking one invalidates the milestone.

### 11.1 Never

- Change `goals.toml`, answer keys in `bench/keys/`, golden or labelled sets, fixture repositories after M1, hidden arena checks, or the pre-registration. These are human-owned; `scripts/check_frozen.py` fails if their hashes change without a human-signed commit.
- Special-case the fixture: no Acme names, paths, topics or query strings in `src/` (`scripts/check_no_fixture_names.py` greps for every identifier in the answer keys).
- Skip, mark expected-to-fail or weaken a test to get green. Deleting a test is allowed only when the use case it covers is covered better by another, stated in the commit message.
- Add a mock, a sleep-based wait or a retry loop to make a scenario pass.
- Tune a threshold, weight or prior by looking at holdout results (Claude Code never sees them).
- Exceed the code budget instead of simplifying.

### 11.2 Always

- Write the failing scenario before the code (section 1).
- Report every `omni goals` run in the commit message: goals passed, failed, and the measured values that changed.
- Prefer deleting code to adding it when both make a goal pass.
- Fit tunable parameters (calibration, Fellegi–Sunter priors, thresholds) only on the training split of each labelled set; goals are measured on the test split. The split is fixed in M1 (70/30 by item, seeded).

### 11.3 Stop and ask a human when

- A goal has not moved after three focused attempts with different approaches. Record what was tried and the measurements in `FINDINGS.md`, then move on to the next independent goal.
- The RFC and this plan conflict, or the RFC is wrong in a way a scenario reveals.
- A new dependency, a budget increase, a threshold change or a fixture change seems necessary.
- A simplicity-gate result says to remove a component the RFC treats as central.

### 11.4 Holdout tolerance

The holdout (Zeta) is run by a human at M4, M6 and M8. A quality goal whose Zeta value is more than 0.05 below its Acme value signals overfitting to Acme: the milestone is reopened and the cause is found and fixed in general code, not by adding Zeta knowledge.

## 12. Repository layout and documentation

One package, one module per RFC component, flat where possible. Line budgets are guides inside the 7,000-line total (E3), not quotas.

```text
omni-graph/
  pyproject.toml  goals.toml  README.md  CLAUDE.md
  src/omni/
    schema.sql        store.py       clock.py
    scan.py           reconcile.py
    extract/          python.py  typescript.py  markdown.py  openapi.py  cards.py
    models.py         embeddings, reranker, NLI over onnxruntime; profiles
    retrieve.py       recall, fusion, rerank, trust factor, packing
    graph.py          PPR, explanation paths, impact, trace
    link/             docs.py  contracts.py  packages.py
    knowledge.py      claims, propose/commit, dedup
    trust.py          Beta trust, decay, staleness
    sleep.py          review queue, consolidation, gates, snapshot diffs, rollback
    envs.py           environments, global sources, promotion
    daemon.py  mcp.py  cli.py
    bench/            metrics.py  baselines.py  goals.py
  tests/              (section 8.3)
  fixtures/acme/      fixtures/scale/
  bench/keys/         bench/sets/        bench/results/
  arena/tasks/        arena/run.py       arena/PREREGISTRATION.md
  scripts/            check_*.py  size_report.py
  docs/               RFC.md  PLAN.md  TOOLS.md (generated)  FINDINGS.md
```

| Document | Purpose | Limit |
| --- | --- | --- |
| `README.md` | install, connect an IDE, the five commands people use | ≤ 150 lines |
| `CLAUDE.md` | the working rules from sections 1, 2 and 11 for agents working on this repo | ≤ 80 lines |
| `docs/RFC.md`, `docs/PLAN.md` | the signed-off architecture and this plan, exported as Markdown | human-owned |
| `docs/TOOLS.md` | tool reference generated from the pydantic schemas | generated, never hand-edited |
| `docs/FINDINGS.md` | measurements, failed attempts, decisions needed from a human | append-only log, newest first |

## 13. Kickoff prompt for Claude Code

Paste this into Claude Code in the new, empty repository after placing the RFC and this plan in `docs/` as Markdown.

```markdown
You are building OmniGraph v2.0 from scratch in this repository.

Read docs/PLAN.md fully, then docs/RFC.md. PLAN.md defines done; RFC.md defines the design.
Do not reuse or copy anything from OmniGraph v0.8.

Work milestone by milestone (PLAN section 10), starting with M0. For each milestone:
1. Write the scenario tests for its use cases first, named by use-case ID, through public tools only (PLAN section 8). Confirm they fail.
2. Implement the smallest code that makes them pass, following the RFC.
3. Run `omni goals --milestone <M>` and fix until all its goals pass and no earlier goal regresses.
4. Apply the simplicity gate (PLAN 5.3) and delete what does not earn its place.
5. Commit with the goals report summary in the message.

Hard rules (PLAN sections 2 and 11): no comments or docstrings; src/ under 7,000 lines; only allowlisted dependencies;
no mocks; never edit goals.toml, answer keys, labelled sets, frozen fixtures, hidden arena checks or the pre-registration;
no fixture names in src/. Fit tunable parameters only on training splits.

At the end of M1, stop and ask me to review and freeze the fixture, answer keys and labelled sets.
Stop and ask me whenever PLAN section 11.3 says to. Log measurements and failed attempts in docs/FINDINGS.md.

Keep going until `omni goals` passes for every milestone up to M7, then prepare M8 for me to run.
```

Two human checkpoints are built in: freezing the fixture and keys at the end of M1, and running the holdout at M4, M6 and M8. Everything between them can run unattended.

## 14. Unattended runs

When no human is available (an overnight run), these rules replace every "stop and ask a human" in this plan. Everything else stays in force.

1. **Never wait for input.** Do not ask questions or open prompts. Write each question, with the evidence and the options, under "Needs human" at the top of `docs/FINDINGS.md`, take the most conservative option, and continue with the next piece of work that does not depend on the answer.
2. **Self-freeze at the end of M1.** Instead of waiting for a human to freeze the fixture, write `docs/FREEZE.md` listing the SHA-256 of `goals.toml` and of every file under `bench/keys/`, `bench/sets/`, `fixtures/acme/` and `arena/tasks/*/hidden/`, commit, and tag `m1-freeze`. From then on `scripts/check_frozen.py` checks those hashes. The human reviews the frozen set later; if they change anything, every later milestone is re-measured.
3. **Human-only gates are deferred, not faked.** The holdout (X1, X2) and the arena run (A1) are skipped and listed as pending in `docs/FINDINGS.md`. A milestone whose only open gate is a human-only one is recorded as "closed except human gates".
4. **Scope of one unattended run:** M0 to M4. Stop after M4 so a human can review the frozen set and run the first holdout before knowledge and self-improvement are built on top.
5. **Platform:** checks that need CI on three operating systems (E9, R1 on macOS and Linux) run only on the local machine and are listed as pending until CI exists.
