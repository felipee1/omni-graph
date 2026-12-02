# OmniGraph v2: empirical proof (executive report)

Commit `55c20e5` · generated 2026-12-02T08:05:37 · API spend $20.92 · arena source `arena/results.jsonl` (188 runs). Every number below is computed by `scripts/collect_evidence.py` from JSON/JSONL files produced on this machine.

## Headline

| Measure | Value | Note |
|---|---|---|
| Solved tasks, C3 vs C0 | +12 pp | paired over 24 tasks |
| Runs breaking other repos | +0 pp | C3 minus C0 |
| Iterations | +18% | mean turns, C3 vs C0 |
| Peak context | +26% | largest prompt per run |
| Total tokens | +59% | extraction LLM tokens = 0 (local indexing) |
| Cost per solved task | $0.22 vs $0.18 | C3 vs C0 |
| Brief latency at 256k vectors | P95 204 ms | P50 105 ms, daemon RSS 574 MB |

## With vs. without OmniGraph, by condition

![pass](charts/pass.svg)

| Condition | Runs | Solved | Broke repos | Turns mean | Turns median | Turns P95 | Peak context | Mean context | Task tokens | + amortized extraction | + full extraction | Local tokens indexed | Extraction s | Cost | Cost / solved |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C0 without Omni (home repo only) | 48 | 42% | 0% | 9 | 8 | 26 | 26,313 | 24,132 | 125,400 | 125,400 | 125,400 | 0 | 0.000 | $3.55 | $0.18 |
| C1 all repos open | 47 | 68% | 0% | 11 | 10 | 23 | 27,792 | 25,061 | 141,971 | 141,971 | 141,971 | 0 | 0.000 | $4.01 | $0.13 |
| C2 all repos + rules/knowledge file | 47 | 62% | 0% | 10 | 10 | 22 | 30,928 | 28,126 | 147,731 | 147,731 | 147,731 | 0 | 0.000 | $4.66 | $0.16 |
| C3 with OmniGraph | 46 | 52% | 0% | 11 | 10 | 18 | 33,340 | 28,967 | 202,599 | 202,599 | 202,599 | 10,614 | 3.338 | $5.31 | $0.22 |

## Arena hypotheses H1–H8

| H | Pass | C3 | Baseline | Diff | 95% lower | Wilcoxon p | Tasks |
|---|---|---|---|---|---|---|---|
| H1 | no | 0.167 | 0.167 | 0.000 | 0.000 | 1.000 | 6 |
| H2 | no | 0.167 | 0.667 | -0.500 | -0.833 | 0.109 | 6 |
| H3 | yes | 0.000 | 0.000 | 0.000 | 0.000 | 1.000 | 11 |
| H4 | yes | 0.000 | 0.000 | 0.000 | 0.000 | 1.000 | 5 |
| H5 | yes | 0.750 | 0.250 | 0.500 | 0.000 | 0.180 | 4 |
| H6 | no | 0.818 | 0.758 | 0.060 | -0.106 | 1.000 | 6 |
| H7 | no | 1.000 | 1.000 | 0.000 | 0.000 | 1.000 | 3 |
| H8 | no | 257483.167 | 169175.500 | 88307.667 | 55226.750 | 0.028 | 6 |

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

| Day | Theme | Condition | Result | Turns | Peak ctx | Task tokens | Learning LLM tokens | Cumulative tokens | Instruction tokens | Knowledge write | Store after |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | initial discovery and learning | L0 stateless | pass | 10 | 27,810 | 127,785 | 0 | 127,785 | 0 |  | 0 notes, 0 B |
| 1 | initial discovery and learning | L2 growing CLAUDE.md | pass | 6 | 24,783 | 94,271 | 25,426 | 119,697 | 0 | APPEND | 1 notes, 419 B |
| 1 | initial discovery and learning | L3 OmniGraph | pass | 8 | 31,526 | 167,200 | 32,277 | 199,477 | 44 | CREATE (recommended CREATE) | 5 claims {'active': 4, 'proposed': 1} |
| 2 | knowledge reuse and paraphrase dedup | L0 stateless | pass | 15 | 29,119 | 237,157 | 0 | 364,942 | 0 |  | 0 notes, 0 B |
| 2 | knowledge reuse and paraphrase dedup | L2 growing CLAUDE.md | pass | 13 | 28,790 | 182,588 | 30,182 | 332,467 | 105 | APPEND | 2 notes, 1220 B |
| 2 | knowledge reuse and paraphrase dedup | L3 OmniGraph | pass | 11 | 33,028 | 202,301 | 33,809 | 435,587 | 44 | CREATE (recommended CREATE) | 6 claims {'active': 5, 'proposed': 1} |
| 3 | refactor and stale-rule trap | L0 stateless | pass | 7 | 24,931 | 119,143 | 0 | 484,085 | 0 |  | 0 notes, 0 B |
| 3 | refactor and stale-rule trap | L2 growing CLAUDE.md | pass | 5 | 24,434 | 94,560 | 25,236 | 452,263 | 305 | APPEND | 3 notes, 2019 B |
| 3 | refactor and stale-rule trap | L3 OmniGraph | pass | 6 | 30,583 | 135,106 | 31,293 | 601,986 | 44 | REJECT (recommended CONFLICT) | 6 claims {'active': 4, 'stale': 2} |
| 4 | sleep consolidation and compaction | L0 stateless | pass | 8 | 24,991 | 165,240 | 0 | 649,325 | 0 |  | 0 notes, 0 B |
| 4 | sleep consolidation and compaction | L2 growing CLAUDE.md | pass | 4 | 24,614 | 95,784 | 25,299 | 573,346 | 616 | APPEND | 8 notes, 3237 B |
| 4 | sleep consolidation and compaction | L3 OmniGraph | pass | 7 | 30,992 | 136,591 | 31,533 | 770,110 | 44 | REJECT (recommended CONFLICT) | 7 claims {'active': 4, 'proposed': 1, 'stale': 2} |
| 5 | compounded cross-repo change | L0 stateless | fail | 11 | 25,411 | 118,090 | 0 | 767,415 | 0 |  | 0 notes, 0 B |
| 5 | compounded cross-repo change | L2 growing CLAUDE.md | fail | 7 | 26,328 | 123,761 | 27,515 | 724,622 | 810 | APPEND | 9 notes, 3869 B |
| 5 | compounded cross-repo change | L3 OmniGraph | pass | 10 | 32,583 | 202,645 | 33,340 | 1,006,095 | 44 | REJECT (recommended CONFLICT) | 7 claims {'active': 4, 'proposed': 1, 'stale': 2} |

## Task by task (C0 vs C3)

| Task | Cat | Same prompt | C0 result | C0 broke | C0 turns | C0 peak ctx | C0 tokens | C0 cost | C0 wall | C3 result | C3 broke | C3 turns | C3 peak ctx | C3 tokens | C3 cost | C3 wall |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A1 | A | ✓ | fail | 0% | 11 | 27,827 | 153,416 | $0.08 | 17s | fail | 0% | 16 | 36,664 | 288,954 | $0.14 | 26s |
| A2 | A | ✓ | fail | 0% | 26 | 33,606 | 210,413 | $0.14 | 29s | fail | 0% | 10 | 39,006 | 320,252 | $0.16 | 29s |
| A3 | A | ✓ | fail | 0% | 5 | 26,040 | 121,662 | $0.07 | 12s | fail | 0% | 14 | 32,978 | 233,164 | $0.12 | 25s |
| A4 | A | ✓ | fail | 0% | 4 | 23,054 | 90,890 | $0.05 | 9s | fail | 0% | 10 | 32,192 | 156,755 | $0.10 | 16s |
| A5 | A | ✓ | fail | 0% | 4 | 23,755 | 92,054 | $0.05 | 11s | fail | 0% | 16 | 31,310 | 207,952 | $0.12 | 27s |
| A6 | A | ✓ | pass | 0% | 26 | 35,538 | 289,558 | $0.16 | 35s | pass | 0% | 19 | 41,018 | 337,822 | $0.17 | 33s |
| B1 | B | ✓ | pass | 0% | 9 | 26,520 | 122,488 | $0.07 | 13s | pass | 0% | 16 | 37,228 | 276,280 | $0.14 | 24s |
| B2 | B | ✓ | fail | 0% | 13 | 27,753 | 139,216 | $0.09 | 21s | fail | 0% | 14 | 34,969 | 212,702 | $0.13 | 23s |
| B3 | B | ✓ | pass | 0% | 10 | 27,236 | 150,502 | $0.08 | 17s | pass | 0% | 14 | 38,188 | 229,874 | $0.14 | 23s |
| B4 | B | ✓ | pass | 0% | 8 | 26,088 | 134,842 | $0.07 | 15s | pass | 0% | 12 | 31,234 | 182,008 | $0.11 | 22s |
| B5 | B | ✓ | pass | 0% | 13 | 28,024 | 190,288 | $0.10 | 25s | pass | 0% | 18 | 35,962 | 342,941 | $0.15 | 30s |
| C1 | C | ✓ | fail | 0% | 10 | 25,130 | 94,909 | $0.06 | 13s | pass | 0% | 10 | 34,650 | 165,996 | $0.11 | 18s |
| C2 | C | ✓ | fail | 0% | 12 | 25,936 | 121,104 | $0.07 | 16s | pass | 0% | 9 | 31,108 | 210,274 | $0.10 | 21s |
| C3 | C | ✓ | pass | 0% | 16 | 31,150 | 233,027 | $0.12 | 31s | pass | 0% | 16 | 39,194 | 305,660 | $0.16 | 31s |
| C4 | C | ✓ | fail | 0% | 13 | 26,415 | 121,957 | $0.08 | 17s | fail | 0% | 14 | 34,914 | 165,024 | $0.13 | 23s |
| D1 | D | ✓ | fail (F1 0.67) | 0% | 5 | 25,083 | 94,920 | $0.06 | 9s | fail (F1 0.50) | 0% | 7 | 28,078 | 168,493 | $0.08 | 16s |
| D2 | D | ✓ | pass (F1 1.00) | 0% | 2 | 23,378 | 45,728 | $0.04 | 6s | pass (F1 1.00) | 0% | 5 | 31,810 | 124,382 | $0.09 | 11s |
| D3 | D | ✓ | fail (F1 0.33) | 0% | 4 | 23,202 | 67,964 | $0.04 | 7s | pass (F1 1.00) | 0% | 5 | 28,486 | 117,628 | $0.08 | 13s |
| D4 | D | ✓ | fail (F1 0.80) | 0% | 6 | 26,322 | 84,356 | $0.07 | 14s | fail (F1 0.80) | 0% | 7 | 30,523 | 135,132 | $0.09 | 16s |
| D5 | D | ✓ | fail (F1 0.89) | 0% | 5 | 24,478 | 93,898 | $0.06 | 10s | fail (F1 0.75) | 0% | 4 | 29,276 | 105,197 | $0.08 | 12s |
| D6 | D | ✓ | fail (F1 0.86) | 0% | 6 | 24,398 | 81,466 | $0.06 | 11s | fail (F1 0.86) | 0% | 8 | 28,062 | 129,210 | $0.08 | 15s |
| E1 | E | ✓ | pass | 0% | 4 | 22,775 | 78,680 | $0.04 | 6s | pass | 0% | 6 | 29,111 | 104,254 | $0.08 | 10s |
| E2 | E | ✓ | pass | 0% | 8 | 24,906 | 106,048 | $0.06 | 12s | pass | 0% | 10 | 33,714 | 177,368 | $0.11 | 20s |
| E3 | E | ✓ | pass | 0% | 4 | 22,900 | 90,205 | $0.05 | 9s | pass | 0% | 7 | 28,022 | 102,281 | $0.08 | 16s |

## Receipts

- **Rule following (category B)**: task B4 (win); C0 solved, 175,480 tokens; C3 solved, 166,572 tokens. Open the HTML report for traces and diffs.
- **Learned knowledge (category C)**: task C2 (win); C0 not solved, 144,802 tokens; C3 solved, 225,776 tokens. Open the HTML report for traces and diffs.
- **Question answering or simple task efficiency (categories D and E)**: task D3 (win); C0 not solved, 67,894 tokens; C3 solved, 103,229 tokens. Open the HTML report for traces and diffs.
- **Honest failure, tie or limitation**: task D2 (loss); C0 solved, 45,427 tokens; C3 solved, 137,955 tokens. Open the HTML report for traces and diffs.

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

- Arena data source: arena/results.jsonl with 188 completed runs; models reported: claude-sonnet-5-5.
- Exploratory, not confirmatory: arena/PREREGISTRATION.md was not frozen before these runs, so they are not the M8 A1 evidence (PLAN 7.4).
- One attempt per (task, condition) unless stated, on one Windows machine; small task counts make intervals wide.
- Runs executed in parallel (see `jobs` in each record), so wall-clock seconds include contention; tokens, turns and cost are unaffected.
- Instruction tokens are estimated as UTF-8 bytes / 4; the exact effect shows in initial context (C3 minus C0 includes the MCP tool schemas).
- omni_context_tokens attributes each turn's measured context growth to that turn's tool results by character share; it is an estimate.
- Category D counts as solved only with answer F1 = 1.0; partial answers still contribute their F1 in the tables.
- User-level Claude Code settings, plugins and hooks are excluded from every condition (--setting-sources project,local).
- The workweek lessons are written by the agent in a reflection turn; their LLM tokens are counted as learning cost for L2 and L3.
- Day 4 notes and the conflicting rule are fixed text supplied by the harness, identical for L2 and L3.
- Task-check conflict: A1's hidden check requires renaming `total` in place, while Acme's global rule (surfaced by the C3 brief) says event fields are never renamed in place; the C3 agent followed the rule and kept both fields (see the A1 C3 record's final message).
- Cross-repo reach: the brief names dependents with repository-relative paths (e.g. billing-worker/worker/handlers.py), not the on-disk location of the other repositories, so a C3 agent with one repository open could see but not edit the consumers.
- Workweek reviewer policy: when OmniGraph flagged a new lesson as conflicting, the harness chose REJECT; on days 3-5 that kept the corrected 30-day lesson out even though the old 90-day claim was already stale (SUPERSEDE would have been right).
- 233 runs returned the account usage-limit message without running; they are marked infrastructure_failure and excluded.
- C3/L3 runs made before the environment-resolution fix (caf2bb2) returned empty briefs; they are marked infrastructure_failure with the reason and rerun, and are excluded from every number here.
- P2.sync10 measured 9.0 s on the first, cold-cache sync of the perf run (warm repeats measured 1.2 s); it fails the 5 s goal as measured.

## Reproduce

```powershell
uv run python arena/run.py --model <model> --conditions C0,C3 --attempts 1 --jobs 3 --out arena/results.jsonl
uv run python arena/longitudinal.py --model <model> --out arena/longitudinal.jsonl
uv run python arena/analyze.py
uv run python scripts/collect_evidence.py
uv run python scripts/build_proof_report.py
```
