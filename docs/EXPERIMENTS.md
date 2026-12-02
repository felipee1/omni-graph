# Experiments

How OmniGraph is measured, what the latest numbers are, and how to reproduce them. Every number here is produced by
code in this repository on one machine (Windows 11, 12 logical cores, 15.6 GB RAM); the full report is
[reports/EXECUTIVE_REPORT.md](../reports/EXECUTIVE_REPORT.md), and its interactive version
`reports/omni-empirical-proof.html` opens in any browser from a local clone.

## 1. Benchmark and goals

`omni bench` runs measurement suites and writes one JSON file; `omni goals` evaluates that file, the test suite and
the engineering rules against the thresholds in [`goals.toml`](../goals.toml), which is frozen: thresholds and answer
keys change only by a recorded human decision ([FREEZE.md](FREEZE.md)).

| Suite | Measures |
| --- | --- |
| `retrieval` | nDCG@10, Recall@20, MRR, out-of-domain silence, per slice, for OmniGraph, baselines and ablations |
| `brief` | brief coverage and precision against expected items; brief size P95 |
| `linking`, `contracts`, `impact` | doc ↔ code link precision/recall/ECE; contract precision/recall; impact recall |
| `dedup`, `staleness` | paraphrase merging vs distinct claims kept apart; stale on logic change, not on reformatting |
| `compaction`, `rollback` | sleep gates catch invented and dropped references; rollback is byte-identical |
| `doctor`, `perf` | database invariants; scale latency, memory and sync time |

## 2. Ground truth

- **Acme fixture** (`fixtures/acme/`): five services (Python and TypeScript) with HTTP and Kafka contracts, docs, team
  rules, skills and planted gotchas.
- **Answer keys** (`bench/keys/`): the retrieval golden set (154 queries in slices: exact identifiers, Portuguese,
  cross-repo, contracts, learned knowledge, conceptual, out-of-domain, multi-hop), use-case keys and brief keys.
- **Labelled sets** (`bench/sets/`): linking pairs, contract pairs, paraphrase and distinct claim pairs, staleness edits,
  compaction seeds. Every tunable parameter is fitted on the training split; goals are evaluated on the test split.

## 3. Baselines and ablations (retrieval, test split)

| System | nDCG@10 | Recall@20 | MRR | Out-of-domain silence |
| --- | --- | --- | --- | --- |
| Grep (N0) | 0.622 | 0.717 | 0.745 | 33% |
| BM25 (N1) | 0.521 | 0.725 | 0.628 | 50% |
| Naive RAG (N2) | 0.554 | 0.691 | 0.588 | 0% |
| **OmniGraph** | **0.744** | **0.869** | **0.847** | **100%** |
| without graph expansion (A1) | 0.697 | 0.730 | 0.828 | 100% |
| without reranker (A2) | 0.653 | 0.878 | 0.810 | 0% |
| without trust factor (A3) | 0.706 | 0.862 | 0.781 | 100% |
| without lexical search (A4) | 0.729 | 0.863 | 0.848 | 100% |

The reranker is what makes the system stay silent on out-of-domain questions; graph expansion carries recall on
multi-hop questions.

## 4. Scale

`fixtures/scale/generate.py` generates 30 repositories (4,560 files, 2.16M lines of code): about 201k symbols, 945k
calls, 51k documentation sections and 256k embedded chunks. The perf suite builds it once (cached by a digest of the
indexing code and model specs), then measures sync after no change and after 10 changed files, 1,000 briefs through a
real daemon, and the daemon's memory afterwards.

| Measure | Result | Goal |
| --- | --- | --- |
| Brief latency P50 / P95 / P99 | 105 / 205 / 234 ms | P50 ≤ 150, P95 ≤ 250 |
| Daemon memory after 1,000 briefs | 577 MB | ≤ 700 MB |
| Sync with no change | 0.78 s | ≤ 10 s |
| Sync after 10 changed files | 9.3 s cold, 1.2 s warm | ≤ 5 s |
| First index of Acme | 2.3 s | ≤ 60 s |
| LLM tokens for indexing | 0 | — |

The 10-file sync fails its goal on the first, cold run: the perf suite runs right after a benchmark that evicts the
1.8 GB database from the OS file cache. Repeated runs measure 1.2 s. This is an open item ([FINDINGS](FINDINGS.md)).

## 5. Agent arena

24 tasks in five categories, each with hidden checks the agent never sees: A cross-repo changes (6), B rule compliance
(5), C learned knowledge (4), D architecture questions (6, scored by answer F1), E simple tasks (3).

| Condition | Workspace | Knowledge |
| --- | --- | --- |
| C0 without OmniGraph | all five Acme repositories | none |
| C2 static rules file | the same | a `CLAUDE.md` pasting every rule and knowledge file |
| C3 with OmniGraph | the same | the OmniGraph MCP server (Acme indexed, one gotcha learned) and a short instruction |

Every run records the prompt's SHA-256 (identical across conditions), tokens by kind, the prompt size on every turn,
tool calls, cost, the final diff and the judge's output (`arena/run.py`, `arena/stream.py`). Local indexing costs 0 LLM
tokens and is accounted for in every total.

Latest exploratory results (Claude Sonnet, one attempt per task):

| | Without OmniGraph | Static `CLAUDE.md` | With OmniGraph |
| --- | --- | --- | --- |
| Tasks solved | 79% | 79% | 83% |
| Model turns per task | 11.2 | 10.9 | 10.2 |
| Tokens per task | 139k | 154k | 147k |
| Cost per solved task | $0.107 | $0.128 | $0.105 |

The confirmatory run (three attempts per task, hypotheses H1–H8 frozen in
[arena/PREREGISTRATION.md](../arena/PREREGISTRATION.md)) has not run yet; with one attempt, a 4-point difference may
be chance.

## 6. Five-day workweek

`arena/longitudinal.py` gives the same five related tasks, one per day, to three agents: stateless (L0), one whose
`CLAUDE.md` grows with each day's lesson (L2), and one with OmniGraph memory (L3). Day 3 refactors the code so the
Day 1 lesson becomes wrong; Day 4 adds overlapping notes and a conflicting rule; Day 5 needs knowledge from another
repository. Lessons are written by the agent in a reflection turn whose tokens count as learning cost.

| | Stateless | Growing `CLAUDE.md` | OmniGraph |
| --- | --- | --- | --- |
| Days passed | 4 of 5 | 4 of 5 | **5 of 5** |
| Cumulative tokens incl. learning | 0.74M | 0.80M | 0.91M |

## 7. Known limitations

- **Portuguese query (UC06).** In the multilingual profile, the publisher of the order event ranks 11th instead of top 5.
- **One paraphrase pair (UC24, `pp17`).** The NLI model judges it neutral in both directions, so it is stored twice.
- **Write-time conflicts.** A rule that contradicts a gotcha in different words is not always flagged (NLI rates it
  neutral); unconfirmed rules are therefore never shown as mandatory.
- **Cold-cache sync** at scale, above.
- **Agent results are exploratory** until the pre-registered run.

## 8. Reproduce

```bash
uv sync
uv run omni bench --suites retrieval,brief,linking,contracts,impact,dedup,staleness,compaction,rollback,doctor --out bench/results/raw/goals.json
uv run omni bench --suites perf --out bench/results/raw/perf.json       # builds the scale fixture once (about an hour)
uv run omni goals --milestone M7 --results bench/results/raw/goals.json
uv run python arena/run.py --dry-run --attempts 1 --out arena/dry-run.jsonl             # harness check, no API calls
uv run python arena/run.py --model <model-id> --conditions C0,C2,C3 --attempts 3 --out arena/results.jsonl
uv run python arena/longitudinal.py --model <model-id> --out arena/longitudinal.jsonl
uv run python scripts/collect_evidence.py && uv run python scripts/build_proof_report.py
```
