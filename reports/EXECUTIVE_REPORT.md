# OmniGraph v2: empirical proof (executive report)

Commit `151d12a` · generated 2026-12-01T22:54:43 · API spend $0.00 · arena source `arena/pilot.jsonl (pilot only)` (0 runs). Every number below is computed by `scripts/collect_evidence.py` from JSON/JSONL files produced on this machine.

## Headline

| Measure | Value | Note |
|---|---|---|
| Solved tasks, C3 vs C0 | n/a | paired over 0 tasks |
| Runs breaking other repos | n/a | C3 minus C0 |
| Iterations | n/a | mean turns, C3 vs C0 |
| Peak context | n/a | largest prompt per run |
| Total tokens | n/a | extraction LLM tokens = 0 (local indexing) |
| Cost per solved task | n/a vs n/a | C3 vs C0 |
| Brief latency at 256k vectors | P95 204 ms | P50 105 ms, daemon RSS 574 MB |

## With vs. without OmniGraph, by condition

![pass](charts/pass.svg)

_No data yet._

## Arena hypotheses H1–H8

_No data yet._

## Iterations, context and tokens

![iterations](charts/iterations.svg)

![context](charts/context.svg)

![tokens](charts/tokens.svg)

## Engine ground truth

![retrieval](charts/retrieval.svg)

![ablation](charts/ablation.svg)

| System | nDCG@10 | Recall@20 | MRR | OOD silence |
|---|---|---|---|---|
| N0 | 0.622 | 0.717 | 0.745 | 0.333 |
| N1 | 0.521 | 0.725 | 0.628 | 0.500 |
| N2 | 0.554 | 0.691 | 0.588 | 0.000 |
| v2 | 0.744 | 0.869 | 0.847 | 1.000 |
| A1 | 0.697 | 0.730 | 0.828 | 1.000 |
| A2 | 0.653 | 0.878 | 0.810 | 0.000 |
| A3 | 0.706 | 0.862 | 0.781 | 1.000 |
| A4 | 0.729 | 0.863 | 0.848 | 1.000 |

Scale perf: {"acme_first_index_s": 2.294260499998927, "sync_no_change_s": 0.7202607999934116, "sync_10_files_s": 8.974554400003399, "brief_p50_ms": 104.82924999814713, "brief_p95_ms": 204.4144099985715, "brief_p99_ms": 233.03324100692404, "daemon_rss_mb": 574.08203125, "index_peak_mb": 1037.5}

## Five-day workweek

![week](charts/week.svg)

![week context](charts/week_context.svg)

_No data yet._

## Task by task (C0 vs C3)

_No data yet._

## Receipts



## Glossary

- **nDCG@10**: How well the top 10 results are ordered, weighting the first positions most (1.0 = every relevant item at the top). It decides whether the agent sees the right code first.
- **Recall@20**: Share of all relevant items found in the top 20. Missing items cannot be used by the agent, however well the rest is ranked.
- **MRR**: Average of 1/rank of the first relevant result (1.0 = always first). It measures how fast the first useful hit appears.
- **OOD silence**: For questions the corpus cannot answer, the share of briefs that return nothing instead of plausible noise. Higher is better: noise costs tokens and misleads.
- **Iterations (turns)**: Number of model turns the agent needed (each turn is one API round trip). Fewer turns usually means less searching and a faster result.
- **Peak context size**: The largest prompt the model saw in a run: input + cache-read + cache-creation tokens on the biggest turn. It drives cost and the risk of losing details in a long context.
- **Total vs non-cached tokens**: Total counts every token sent or produced, including cached reads; non-cached excludes cache reads, which are billed at a fraction. Both are shown because they answer different cost questions.
- **Extraction accountability**: Tokens spent preparing knowledge before a task. OmniGraph indexing is local (tree-sitter + ONNX), so it costs 0 LLM tokens; LLM-written lessons in the workweek are counted and added to C3/L3 totals.
- **Cost per solved task**: Total API dollars of a condition divided by the tasks it solved. A cheaper condition that solves fewer tasks can still be more expensive per solution.
- **Bootstrap 95% interval**: Range of the average difference over 10,000 resamples of the tasks. If the whole interval is above zero, the improvement is unlikely to be luck.
- **Wilcoxon p**: Paired signed-rank test over tasks: the probability of a difference this consistent if both conditions were equal. Small samples make it large, so read it together with the interval.
- **AST staleness**: When the code a learned fact is anchored to changes its syntax tree (not just formatting), the fact is marked stale and shown with a badge instead of as current truth.

## Limitations and threats to validity

- Arena data source: arena/pilot.jsonl (pilot only) with 0 completed runs; models reported: none.
- Exploratory, not confirmatory: arena/PREREGISTRATION.md was not frozen before these runs, so they are not the M8 A1 evidence (PLAN 7.4).
- One attempt per (task, condition) unless stated, on one Windows machine; small task counts make intervals wide.
- Runs executed in parallel (see `jobs` in each record), so wall-clock seconds include contention; tokens, turns and cost are unaffected.
- Instruction tokens are estimated as UTF-8 bytes / 4; the exact effect shows in initial context (C3 minus C0 includes the MCP tool schemas).
- omni_context_tokens attributes each turn's measured context growth to that turn's tool results by character share; it is an estimate.
- Category D counts as solved only with answer F1 = 1.0; partial answers still contribute their F1 in the tables.
- User-level Claude Code settings, plugins and hooks are excluded from every condition (--setting-sources project,local).
- The workweek lessons are written by the agent in a reflection turn; their LLM tokens are counted as learning cost for L2 and L3.
- Day 4 notes and the conflicting rule are fixed text supplied by the harness, identical for L2 and L3.
- P2.sync10 measured 9.0 s on the first, cold-cache sync of the perf run (warm repeats measured 1.2 s); it fails the 5 s goal as measured.

## Reproduce

```powershell
uv run python arena/run.py --model <model> --conditions C0,C3 --attempts 1 --jobs 3 --out arena/results.jsonl
uv run python arena/longitudinal.py --model <model> --out arena/longitudinal.jsonl
uv run python arena/analyze.py
uv run python scripts/collect_evidence.py
uv run python scripts/build_proof_report.py
```
