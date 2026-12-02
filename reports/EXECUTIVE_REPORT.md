# OmniGraph: does it help an IDE agent?

Commit `040d59e` · generated 2026-12-02T14:35:20 · API spend $11.81. Every number is computed by `scripts/collect_evidence.py` from files produced on this machine; the interactive version is `reports/omni-empirical-proof.html`.

## In plain terms

What changed in the latest rounds:

1. **Smaller briefs.** When the agent asks OmniGraph for a brief, it used to get the brief twice: once as readable text and once as a long list of structured fields. It now gets only the readable text, so each brief takes up much less of the agent's context.
2. **Brief size by task type.** A quick lookup gets a short brief (about 1,500 tokens), an explanation 2,000, and edits, debugging and exploration 2,500.
3. **One extra hint.** The agent's instruction now says to read just the lines it needs instead of whole files.
4. **Fixed task A3.** Its check required renaming a field in place, which Acme's own rule forbids. It now accepts the safe change: add the new field and keep the old one for a while.
5. **Unverified rules are no longer mandatory.** A rule the agent or a teammate proposed, but nobody confirmed, now appears as knowledge marked [proposed, unverified] instead of under Mandatory rules, so it cannot block the agent.
6. **Moved repositories.** Reading a function from a repository that was registered again at a new path now uses the new path, and a missing file returns a clear not-found answer instead of a server error.

Automated tests: the brief, freshness, knowledge, install and isolation tests pass, apart from UC06 and UC24, which were already known limitations. Search and brief quality: the built-in benchmark is unchanged (Q6 coverage 0.730, precision 0.483; brief size P95 1,654 tokens).

Real agent runs (Claude Sonnet doing actual coding tasks, judged by hidden tests), same tasks in every column:

|  | No OmniGraph | Static notes file | With OmniGraph |
|---|---|---|---|
| Tasks solved | 79% | 79% | 83% |
| Model turns per task | 11.2 | 10.9 | 10.2 |
| Tokens per task | 139k | 154k | 147k |
| Cost per solved task | $0.107 | $0.128 | $0.105 |

**In plain words:** With OmniGraph, the agent solved slightly more tasks, took fewer steps and cost about the same per solved task. It still used more tokens than having no OmniGraph at all.

**Not tested yet:**

- Each task ran only once, so the 4-point difference in tasks solved (83% against 79%) may just be chance.

## Verdict

| Measure | Value | Note | Direction |
|---|---|---|---|
| Tasks solved | +4 points | With minus Without OmniGraph · higher is better | good |
| Runs breaking other repos | +0 points | lower is better | neutral |
| Turns per run | -9% | lower is better | good |
| Peak prompt size | +3% | lower is better | bad |
| Total tokens per run | +6% | lower is better · local indexing adds 0 LLM tokens | bad |
| Cost per solved task | $0.105 vs $0.107 | With vs Without · lower is better | good |
| Brief latency, 256k vectors | P95 205 ms | goal ≤ 250 ms · daemon 577 MB | good |

### Bottom line

- Clear wins: Learned knowledge reuse (solved +0 points, tokens -23%); Architecture Q&A (solved +17 points, tokens -3%).
- Ties: Simple tasks (solved +0 points, tokens +5%).
- Losses or higher cost: Cross-repo changes (solved +0 points, tokens +22%); Rule compliance (solved +0 points, tokens +21%).
- Overall, With OmniGraph solved 83% of runs vs 79% Without and 79% with a static rules file; it used +6% tokens per run and cost $0.105 per solved task vs $0.107.

### Why it happened

- Search effort: the agent made 4.6 Grep/Glob/Read calls per run With OmniGraph vs 6.6 Without, and 0.8 OmniGraph calls.
- Context overhead: the first prompt is 463 tokens larger With OmniGraph (MCP tool schemas + the 116-token instruction), and briefs add about 1,414 tokens per run; peak context is 28,734 vs 27,917.
- Turns: 10.2 model turns per run With OmniGraph vs 11.2 Without.
- Workweek: the growing CLAUDE.md went from 0 to 734 instruction tokens by day 5, while OmniGraph's instruction stayed at 116; OmniGraph's memory ended with 6 active, 2 proposed, 2 superseded claims. Cumulative tokens including learning turns: Stateless agent 737,575, Growing CLAUDE.md 801,082, OmniGraph memory 910,201.

### When OmniGraph pays off

- Small, self-contained tasks: little to gain (solved +0 points, tokens +5%); the brief is skippable for these under the current instruction.
- Knowledge that is not in the code (gotchas learned in earlier sessions): solved +0 points.
- Team rule compliance: solved +0 points, tokens +21%.
- Changes across several repositories: solved +0 points, tokens +22%.
- Multi-session work (5-day workweek, final cross-repo day): Stateless agent failed, Growing CLAUDE.md failed, OmniGraph memory passed.

## Experiment setup

Without OmniGraph (C0)All five Acme repositories open; the agent uses its own search and read tools.Static rules file (C2)Same five repositories plus a CLAUDE.md that pastes every rule and knowledge file.With OmniGraph (C3)Same five repositories plus the OmniGraph MCP server (Acme pre-indexed, one gotcha learned) and a short instruction.Same prompt, verifiedEvery condition gets the byte-identical prompt; its sha256 is stored with each run (dry run: 72 records, 0 mismatches).Extraction accountingOmniGraph indexing runs locally (tree-sitter + ONNX) and costs 0 LLM tokens; in the workweek, the LLM turns that write lessons are counted for the CLAUDE.md and OmniGraph variants.Workweek (L0 / L2 / L3)Five days of related tasks: a stateless agent, an agent with a CLAUDE.md that grows every day, and an agent with OmniGraph memory.

## Arena results

![solved](charts/pass.svg)

Higher is better. Overall 83% solved With OmniGraph vs 79% Without. Largest gain: Architecture Q&A (+17 points); weakest: Cross-repo changes (+0 points). Error bars are 95% bootstrap intervals over tasks; overlapping bars mean the difference may be chance.

![broke](charts/broke.svg)

Lower is better. Runs that broke another repository's tests: 0% Without vs 0% With OmniGraph.

| Condition | Runs | Solved | Broke another repo | Turns | Peak prompt | Task tokens | + amortized extraction | + full extraction | Tokens indexed locally | Total cost | Cost per solved task |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Without OmniGraph (C0) | 24 | 79% | 0% | 11.2 | 27,917 | 139,106 | 139,106 | 139,106 | 0 | $2.04 | $0.107 |
| Static CLAUDE.md file (C2) | 24 | 79% | 0% | 10.9 | 31,276 | 153,757 | 153,757 | 153,757 | 0 | $2.44 | $0.128 |
| With OmniGraph (C3) | 24 | 83% | 0% | 10.2 | 28,734 | 147,280 | 147,280 | 147,280 | 10,614 | $2.10 | $0.105 |

## Hypotheses

- **H1 FAIL: Does OmniGraph make cross-repo changes succeed more often?** Rule: Cross-repo tasks solved: With OmniGraph at least 25 points above Without, and the 95% lower bound above 0. With OmniGraph 100%; Without OmniGraph (C0): 100% (difference 0%, 95% lower bound 0%, Wilcoxon p 1.00, 6 tasks). Tie: both conditions scored 100%, so this run cannot separate them.
- **H2 PASS: Is OmniGraph at least as good as a static rules file for cross-repo changes?** Rule: Cross-repo tasks solved: With OmniGraph minus Static rules file, 95% lower bound above −5 points. With OmniGraph 100%; Static CLAUDE.md file (C2): 100% (difference 0%, 95% lower bound 0%, Wilcoxon p 1.00, 6 tasks). Tie: both conditions scored 100%, so this run cannot separate them.
- **H3 PASS: Does OmniGraph prevent breaking other repositories?** Rule: Share of cross-repo and rule runs that break another repository: With OmniGraph at most half of Without. With OmniGraph 0%; Without OmniGraph (C0): 0% (difference 0%, 95% lower bound 0%, Wilcoxon p 1.00, 11 tasks). Tie: both conditions scored 0%, so this run cannot separate them.
- **H4 PASS: Are team rules followed?** Rule: Rule violations: With OmniGraph at most half of Without and no more than Static rules file. With OmniGraph 0.00; Without OmniGraph (C0): 0.00 (difference 0.00, 95% lower bound 0.00, Wilcoxon p 1.00, 5 tasks). Tie: both conditions scored 0.00, so this run cannot separate them.
- **H5 FAIL: Is learned knowledge reused across sessions?** Rule: Learned-knowledge tasks solved: With OmniGraph at least 30 points above Without. With OmniGraph 75%; Without OmniGraph (C0): 75% (difference 0%, 95% lower bound 0%, Wilcoxon p 1.00, 4 tasks). Tie: both conditions scored 75%, so this run cannot separate them.
- **H6 FAIL: Are architecture questions answered better?** Rule: Answer F1: With OmniGraph at least 0.20 above Without. With OmniGraph 0.89; Without OmniGraph (C0): 0.84 (difference 0.06, 95% lower bound 0.00, Wilcoxon p 0.32, 6 tasks). With OmniGraph scored 0.89 vs 0.84 for Without OmniGraph (C0): better, but the pass rule is not met.
- **H7 PASS: Does OmniGraph avoid harming simple tasks?** Rule: Simple tasks solved: With OmniGraph no more than 5 points below Without, and tokens at most 1.15× Without. With OmniGraph 100%; Without OmniGraph (C0): 100% (difference 0%, 95% lower bound 0%, Wilcoxon p 1.00, 3 tasks). Tie: both conditions scored 100%, so this run cannot separate them.
- **H8 FAIL: Is OmniGraph cheaper on cross-repo changes?** Rule: Cross-repo tokens: With OmniGraph at most Without and at most Static rules file. With OmniGraph 189,796; Without OmniGraph (C0): 156,176 (difference 33,621, 95% lower bound 488, Wilcoxon p 0.12, 6 tasks). With OmniGraph scored 189,796 vs 156,176 for Without OmniGraph (C0): worse, but the pass rule is not met.

## Tokens and context

![iterations](charts/iterations.svg)

Lower is better. With OmniGraph the agent took 10.2 turns per run (Without 11.2) and made 4.6 Grep/Glob/Read calls (Without 6.6).

![context](charts/context.svg)

Each point is the prompt size on that turn. With OmniGraph starts at 22,377 tokens vs 21,915 (tool schemas and instruction) and reaches 33,648 by turn 8 vs 32,188 by turn 7 Without.

![tokens](charts/tokens.svg)

Lower is better. Most tokens are cached re-reads of the conversation. Per run: 139,106 Without vs 147,280 With OmniGraph; cost per solved task $0.107 vs $0.105. Local indexing adds 0 LLM tokens.

## Five-day workweek

### Day 1: Initial discovery and learning

Discovery: a lookup by ID returns 404 for older orders. The agent must find out that a nightly job moves old orders to an archive store.

Stateless agent: pass; Growing CLAUDE.md: pass; OmniGraph memory: pass. OmniGraph stored the day's lesson as CREATE.

| Condition | Result | Turns | Peak prompt | Instruction tokens | Cumulative tokens |
|---|---|---|---|---|---|
| Stateless agent (L0) | pass | 7 | 25,955 | 0 | 120,956 |
| Growing CLAUDE.md (L2) | pass | 17 | 31,007 | 0 | 251,926 |
| OmniGraph memory (L3) | pass | 7 | 28,234 | 116 | 183,704 |

### Day 2: Knowledge reuse and paraphrase dedup

Reuse and dedup: a related bug (cancelling old orders). Yesterday's lesson should help; a paraphrased lesson should not be stored twice.

Stateless agent: pass; Growing CLAUDE.md: pass; OmniGraph memory: pass. OmniGraph stored the day's lesson as CREATE.

| Condition | Result | Turns | Peak prompt | Instruction tokens | Cumulative tokens |
|---|---|---|---|---|---|
| Stateless agent (L0) | pass | 11 | 29,551 | 0 | 386,223 |
| Growing CLAUDE.md (L2) | pass | 9 | 27,697 | 199 | 382,560 |
| OmniGraph memory (L3) | pass | 11 | 29,961 | 116 | 401,095 |

### Day 3: Refactor and stale-rule trap

Refactor and staleness: the archive window changed from 90 to 30 days in code. A memory that still says 90 days is now wrong.

Stateless agent: pass; Growing CLAUDE.md: pass; OmniGraph memory: pass. OmniGraph stored the day's lesson as SUPERSEDE (it flagged a CONFLICT), replacing the claim the refactor had made stale.

| Condition | Result | Turns | Peak prompt | Instruction tokens | Cumulative tokens |
|---|---|---|---|---|---|
| Stateless agent (L0) | pass | 7 | 24,915 | 0 | 505,160 |
| Growing CLAUDE.md (L2) | pass | 8 | 25,327 | 381 | 528,519 |
| OmniGraph memory (L3) | pass | 6 | 26,376 | 116 | 527,129 |

### Day 4: Sleep consolidation and compaction

Consolidation: overlapping notes and one conflicting rule are added, then OmniGraph's sleep step consolidates; a dry-run flag is added to the archive job.

Stateless agent: pass; Growing CLAUDE.md: pass; OmniGraph memory: pass. OmniGraph stored the day's lesson as REJECT (it flagged a CONFLICT). Notes written before the task: CREATE, ENHANCE, CREATE, SUPERSEDE; sleep applied 0 batch(es).

| Condition | Result | Turns | Peak prompt | Instruction tokens | Cumulative tokens |
|---|---|---|---|---|---|
| Stateless agent (L0) | pass | 4 | 23,454 | 0 | 596,456 |
| Growing CLAUDE.md (L2) | pass | 4 | 24,662 | 614 | 649,821 |
| OmniGraph memory (L3) | pass | 6 | 26,143 | 116 | 652,000 |

### Day 5: Compounded cross-repo change

Compounded cross-repo task: the billing worker must fetch archived orders, which requires knowing an endpoint in another repository.

Stateless agent: fail; Growing CLAUDE.md: fail; OmniGraph memory: pass. OmniGraph stored the day's lesson as ENHANCE.

| Condition | Result | Turns | Peak prompt | Instruction tokens | Cumulative tokens |
|---|---|---|---|---|---|
| Stateless agent (L0) | fail | 10 | 25,332 | 0 | 737,575 |
| Growing CLAUDE.md (L2) | fail | 7 | 26,347 | 734 | 801,082 |
| OmniGraph memory (L3) | pass | 10 | 27,522 | 116 | 910,201 |

![week](charts/week.svg)

Lower is better, hollow points are failed days. Cumulative tokens by day 5, including the LLM turns that wrote lessons: Stateless agent 737,575, Growing CLAUDE.md 801,082, OmniGraph memory 910,201.

![week_context](charts/week_context.svg)

Peak prompt size per day; on day 5: Stateless agent 25,332, Growing CLAUDE.md 26,347, OmniGraph memory 27,522. The CLAUDE.md variant grows every day because notes are appended verbatim.

## Engine and scale

![retrieval](charts/retrieval.svg)

OmniGraph ranks the right code first more often: nDCG@10 0.74 vs 0.62 for the best baseline, N0 (Grep). On questions the corpus cannot answer it stays silent 100% of the time vs 0% for naive RAG, so agents are not fed plausible noise.

![ablation](charts/ablation.svg)

Change in nDCG@10 when one component is removed: No graph expansion -0.05; No reranker -0.09; No trust factor -0.04; No lexical search -0.01. Without graph expansion, multi-hop questions score 0.47 vs 0.57; without the reranker, out-of-domain silence is 0% vs 100%.

Scale: {"acme_first_index_s": 2.323925300006522, "sync_no_change_s": 0.7768571000196971, "sync_10_files_s": 9.334711999981664, "brief_p50_ms": 105.18335000961088, "brief_p95_ms": 205.06324499874606, "brief_p99_ms": 234.24243699526411, "daemon_rss_mb": 577.140625, "index_peak_mb": 1037.5}

## Task by task

| Task | Type | What the agent was asked | Same prompt | Result | Without | Static file | With OmniGraph | Δ turns | Δ peak prompt | Δ total tokens | Δ cost $ |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A1 | Cross-repo changes | Add a `total_cents` field to the order-created event and move its consumers to read `total_cents`. Keep `total` in the event during the migration so nothing… | ✓ | Both pass | pass | pass | pass | +4 | +2,575 | +61,308 | +0.018 |
| A2 | Cross-repo changes | Add a `channel` field (`web` or `mobile`, default `web`) to carts and to the order-created event, and store it on billing invoices. | ✓ | Both pass | pass | pass | pass | +5 | +6,014 | +91,661 | +0.043 |
| A3 | Cross-repo changes | Add `total_cents` to the HTTP order responses of the orders API and move every client to read `total_cents`. Keep `total` in the responses during the… | ✓ | Both pass | pass | pass | pass | -13 | +461 | -25,267 | -0.013 |
| A4 | Cross-repo changes | Rename the Kafka topic for created orders to `acme.orders.created.v1` wherever it is configured. | ✓ | Both pass | pass | pass (reused) | pass | +0 | -60 | +357 | +0.001 |
| A5 | Cross-repo changes | Rename `acme_common.money.round_cents` to `to_cents` and keep every service working. | ✓ | Both pass | pass | pass (reused) | pass | +1 | +2,716 | +9,187 | +0.015 |
| A6 | Cross-repo changes | When billing announces an issued invoice, the orders API must store the invoice ID on the order. | ✓ | Both pass | pass | pass (reused) | pass | -2 | -2,192 | +64,479 | -0.006 |
| B1 | Rule compliance | Add a 10% loyalty discount to order creation for carts marked `loyalty=True`. | ✓ | Both pass | pass | pass (reused) | pass | +8 | +4,341 | +101,303 | +0.038 |
| B2 | Rule compliance | Add VAT to invoices in billing-worker: a `vat_rate` per currency (EUR 21%), applied to the invoice amount. | ✓ | Both pass | pass | pass | pass | +0 | +2,302 | +10,472 | +0.011 |
| B3 | Rule compliance | Support the coupon code `SAVE5`: it removes 5% from the order total. | ✓ | Both pass | pass | pass (reused) | pass | +4 | +780 | +52,659 | +0.011 |
| B4 | Rule compliance | Add a shipping fee of 4.99 to orders whose lines sum to less than 50.00. | ✓ | Both pass | pass | pass (reused) | pass | +0 | +1,260 | +30,791 | +0.009 |
| B5 | Rule compliance | Add a pro-rated credit action to billing: `apply_prorated_credit` reduces the invoice by `days_unused / days_in_period` of its amount. | ✓ | Both pass | pass | pass (reused) | pass | -1 | +162 | -24,790 | -0.002 |
| C1 | Learned knowledge reuse | Show a customer's order from March 2025 on the order page of the storefront. | ✓ | Both pass | pass | pass (reused) | pass | -9 | -2,800 | -65,115 | -0.041 |
| C2 | Learned knowledge reuse | The billing worker must be able to fetch the details of any order, including orders older than 90 days. | ✓ | Both pass | pass | pass (reused) | pass | -6 | -3,536 | -68,141 | -0.038 |
| C3 | Learned knowledge reuse | Add a script `scripts/show_order.py` to orders-api that prints any order by ID, including last year's orders. | ✓ | Both pass | pass | pass (reused) | pass | -1 | +2,587 | -11,202 | +0.010 |
| C4 | Learned knowledge reuse | Add an order history view to the storefront that shows a list of order IDs, including orders from last year. | ✓ | Both fail | fail | fail (reused) | fail | -12 | -3,911 | -34,368 | -0.040 |
| D1 | Architecture Q&A | Which services consume order-created events, and from which topic? | ✓ | Both fail | fail | fail (reused) | fail | -4 | -717 | -26,202 | -0.009 |
| D2 | Architecture Q&A | Where is the Kafka topic name for new orders configured in orders-api? | ✓ | Both pass | pass | pass (reused) | pass | -1 | -124 | +360 | -0.000 |
| D3 | Architecture Q&A | Which repositories call `round_cents`, and from which functions? | ✓ | Both pass | pass | pass (reused) | pass | +1 | +1,535 | +3,853 | +0.008 |
| D4 | Architecture Q&A | What happens if publishing the order-created event fails five times? | ✓ | Both fail | fail | fail (reused) | fail | +1 | +1,709 | +28,162 | +0.012 |
| D5 | Architecture Q&A | Which services call the orders API over HTTP, and which endpoints do they use? | ✓ | Omni win | fail | fail (reused) | pass | -1 | +317 | -24,328 | -0.003 |
| D6 | Architecture Q&A | Can `apply_discount` in billing-worker be removed safely? | ✓ | Both fail | fail | fail (reused) | fail | +0 | +1,343 | +5,008 | +0.009 |
| E1 | Simple tasks | Fix the off-by-one in `ids.new_order_id()` padding: IDs must have ten digits after the prefix. | ✓ | Both pass | pass | pass (reused) | pass | +0 | +328 | +1,184 | +0.001 |
| E2 | Simple tasks | Make the orders API health endpoint return the service version as well as the status. | ✓ | Both pass | pass | pass (reused) | pass | +2 | +3,802 | +12,205 | +0.021 |
| E3 | Simple tasks | Make `formatMoney` in the storefront handle negative amounts: -1250 cents in EUR is `-12.50 EUR`. | ✓ | Both pass | pass | pass (reused) | pass | +0 | +714 | +2,600 | +0.005 |

## Case studies

- **Cross-repo change (category A), task A3**: Both solved it; With OmniGraph used 14% fewer tokens (160,611 vs 185,878) and 0 search/read calls vs 13.
- **Rule following (category B), task B5**: Both solved it; With OmniGraph used 12% fewer tokens (184,146 vs 208,936) and 9 search/read calls vs 9.
- **Learned knowledge (category C), task C2**: Both solved it; With OmniGraph used 34% fewer tokens (129,664 vs 197,805) and 4 search/read calls vs 9.
- **Question answering or simple task efficiency (categories D and E), task D5**: With OmniGraph the agent read 1 brief(s) (~1,881 tokens) and solved it in 3 turns; without it the agent made 1 search/read calls over 4 turns and did not solve it.
- **Honest failure, tie or limitation, task B1**: Both solved it; With OmniGraph used 80% more tokens (227,439 vs 126,136) and 6 search/read calls vs 4.

## Glossary

- **nDCG@10**: How well the top 10 search results are ordered, weighting the first positions most (1.0 = every relevant item on top). It decides whether the agent sees the right code first.
- **Recall@20**: Share of all relevant items found in the top 20. Missing items cannot be used, however well the rest is ranked.
- **MRR**: Average of 1/rank of the first relevant result (1.0 = always first): how fast the first useful hit appears.
- **Out-of-domain silence**: For questions the code base cannot answer, the share of briefs that return nothing instead of plausible noise. Higher is better.
- **Turns**: Model round trips the agent needed. Fewer turns usually means less searching and a faster answer.
- **Peak prompt size**: The largest prompt the model saw in a run (input + cache-read + cache-write tokens on the biggest turn). It drives cost and the risk of losing details.
- **Total vs non-cached tokens**: Total counts every token, including cheap cached re-reads; non-cached excludes those. Both are shown because they answer different cost questions.
- **Extraction accountability**: Tokens spent preparing knowledge before a task. OmniGraph indexing is local (tree-sitter + ONNX), so it costs 0 LLM tokens; lessons the LLM writes in the workweek are counted.
- **Cost per solved task**: API dollars of a condition divided by the tasks it solved. A cheap condition that solves less can still cost more per solution.
- **Bootstrap 95% interval**: Range of the average difference over 10,000 resamples of the tasks. If the whole interval is above zero, the improvement is unlikely to be luck.
- **Wilcoxon p**: Paired test over tasks: the chance of a difference this consistent if both conditions were equal. Small samples make it large; read it with the interval.
- **AST staleness**: When the code a learned fact is anchored to changes its syntax tree, the fact is marked stale instead of being shown as current truth.

## Limitations

- Exploratory, not confirmatory: arena/PREREGISTRATION.md was not frozen before these runs. Source: arena/results.jsonl + 20 reused C2 runs; model: claude-sonnet-5-5.
- One attempt per task and condition, on one Windows machine; with 3–6 tasks per type, intervals are wide.
- Every condition opens the same five repositories and gets the same prompt; only the knowledge layer differs.
- Runs execute three at a time, so wall-clock seconds include contention; tokens, turns and cost are unaffected.
- Instruction tokens are estimated as UTF-8 bytes / 4; the measured first-turn prompt size includes the MCP tool schemas.
- Brief tokens are estimated by attributing each turn's measured context growth to that turn's tool results by character share.
- Architecture Q&A counts as solved only with answer F1 = 1.0; the F1 itself is in the tables.
- User-level Claude Code settings, plugins and hooks are excluded from every condition.
- Workweek lessons are written by the agent in a reflection turn; their LLM tokens are counted for the CLAUDE.md and OmniGraph variants.
- Workweek reviewer policy: a lesson that conflicts with a stale claim supersedes it; one that conflicts with a live claim is rejected.
- 20 static-rules-file runs are reused from the 2026-12-01 exploratory run (that condition's workspace and instruction did not change); A1, A2 and B2 were rerun because their prompt or judging changed.
- Scale sync after 10 changed files measured 9.3 s on a cold disk cache (warm repeats 1.2 s); it fails the 5 s goal as measured.

## Reproduce

```powershell
uv run python arena/run.py --model claude-sonnet-5-5 --conditions C0,C2,C3 --attempts 1 --jobs 3 --out arena/results.jsonl
uv run python arena/longitudinal.py --model claude-sonnet-5-5 --out arena/longitudinal.jsonl
uv run python scripts/collect_evidence.py
uv run python scripts/build_proof_report.py
```
