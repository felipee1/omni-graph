# OmniGraph v2: does it help an IDE agent?

Commit `a4a8f8e` · generated 2026-12-02T09:19:59 · API spend $8.07. Every number is computed by `scripts/collect_evidence.py` from files produced on this machine; the interactive version is `reports/omni-empirical-proof.html`.

## Verdict

| Measure | Value | Note | Direction |
|---|---|---|---|
| Tasks solved | +0 points | With minus Without OmniGraph · higher is better | neutral |
| Runs breaking other repos | +0 points | lower is better | neutral |
| Turns per run | +9% | lower is better | bad |
| Peak prompt size | +15% | lower is better | bad |
| Total tokens per run | +19% | lower is better · local indexing adds 0 LLM tokens | bad |
| Cost per solved task | $0.13 vs $0.11 | With vs Without · lower is better | bad |
| Brief latency, 256k vectors | P95 204 ms | goal ≤ 250 ms · daemon 574 MB | good |

### Bottom line

- Clear wins: Architecture Q&A (solved +17 points, tokens +5%).
- Ties: Learned knowledge reuse (solved +0 points, tokens +0%); Simple tasks (solved +0 points, tokens -2%).
- Losses or higher cost: Cross-repo changes (solved -17 points, tokens +48%); Rule compliance (solved +0 points, tokens +22%).
- Overall, With OmniGraph solved 79% of runs vs 79% Without and 75% with a static rules file; it used +19% tokens per run and cost $0.13 per solved task vs $0.11.

### Why it happened

- Search effort: the agent made 5.1 Grep/Glob/Read calls per run With OmniGraph vs 6.2 Without, and 0.9 OmniGraph calls.
- Context overhead: the first prompt is 416 tokens larger With OmniGraph (MCP tool schemas + the 79-token instruction), and briefs add about 3,978 tokens per run; peak context is 31,875 vs 27,752.
- Turns: 11.8 model turns per run With OmniGraph vs 10.8 Without.
- Workweek: the growing CLAUDE.md went from 0 to 734 instruction tokens by day 5, while OmniGraph's instruction stayed at 79; OmniGraph's memory ended with 4 active, 5 proposed, 1 superseded claims. Cumulative tokens including learning turns: Stateless agent 737,575, Growing CLAUDE.md 801,082, OmniGraph memory 1,121,543.

### When OmniGraph pays off

- Small, self-contained tasks: little to gain (solved +0 points, tokens -2%); the brief is skippable for these under the current instruction.
- Knowledge that is not in the code (gotchas learned in earlier sessions): solved +0 points.
- Team rule compliance: solved +0 points, tokens +22%.
- Changes across several repositories: solved -17 points, tokens +48%.
- Multi-session work (5-day workweek, final cross-repo day): Stateless agent failed, Growing CLAUDE.md failed, OmniGraph memory passed.

## Experiment setup

Without OmniGraph (C0)All five Acme repositories open; the agent uses its own search and read tools.Static rules file (C2)Same five repositories plus a CLAUDE.md that pastes every rule and knowledge file.With OmniGraph (C3)Same five repositories plus the OmniGraph MCP server (Acme pre-indexed, one gotcha learned) and a short instruction.Same prompt, verifiedEvery condition gets the byte-identical prompt; its sha256 is stored with each run (dry run: 72 records, 0 mismatches).Extraction accountingOmniGraph indexing runs locally (tree-sitter + ONNX) and costs 0 LLM tokens; in the workweek, the LLM turns that write lessons are counted for the CLAUDE.md and OmniGraph variants.Workweek (L0 / L2 / L3)Five days of related tasks: a stateless agent, an agent with a CLAUDE.md that grows every day, and an agent with OmniGraph memory.

## Arena results

![solved](charts/pass.svg)

Higher is better. Overall 79% solved With OmniGraph vs 79% Without. Largest gain: Architecture Q&A (+17 points); weakest: Cross-repo changes (-17 points). Error bars are 95% bootstrap intervals over tasks; overlapping bars mean the difference may be chance.

![broke](charts/broke.svg)

Lower is better. Runs that broke another repository's tests: 0% Without vs 0% With OmniGraph.

| Condition | Runs | Solved | Broke another repo | Turns | Peak prompt | Task tokens | + amortized extraction | + full extraction | Tokens indexed locally | Total cost | Cost per solved task |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Without OmniGraph (C0) | 24 | 79% | 0% | 10.8 | 27,752 | 135,413 | 135,413 | 135,413 | 0 | $2.00 | $0.11 |
| Static rules file (CLAUDE.md) (C2) | 24 | 75% | 0% | 10.4 | 30,980 | 146,610 | 146,610 | 146,610 | 0 | $2.38 | $0.13 |
| With OmniGraph (C3) | 24 | 79% | 0% | 11.8 | 31,875 | 161,021 | 161,021 | 161,021 | 10,614 | $2.51 | $0.13 |

## Hypotheses

- **H1 FAIL: Does OmniGraph make cross-repo changes succeed more often?** Rule: Cross-repo tasks solved: With OmniGraph at least 25 points above Without, and the 95% lower bound above 0. With OmniGraph 83%; Without OmniGraph (C0): 100% (difference -17%, 95% lower bound -50%, Wilcoxon p 0.32, 6 tasks). With OmniGraph scored 83% vs 100% for Without OmniGraph (C0): worse, but the pass rule is not met.
- **H2 PASS: Is OmniGraph at least as good as a static rules file for cross-repo changes?** Rule: Cross-repo tasks solved: With OmniGraph minus Static rules file, 95% lower bound above −5 points. With OmniGraph 83%; Static rules file (CLAUDE.md) (C2): 83% (difference 0%, 95% lower bound 0%, Wilcoxon p 1.00, 6 tasks). Tie: both conditions scored 83%, so this run cannot separate them.
- **H3 PASS: Does OmniGraph prevent breaking other repositories?** Rule: Share of cross-repo and rule runs that break another repository: With OmniGraph at most half of Without. With OmniGraph 0%; Without OmniGraph (C0): 0% (difference 0%, 95% lower bound 0%, Wilcoxon p 1.00, 11 tasks). Tie: both conditions scored 0%, so this run cannot separate them.
- **H4 PASS: Are team rules followed?** Rule: Rule violations: With OmniGraph at most half of Without and no more than Static rules file. With OmniGraph 0.00; Without OmniGraph (C0): 0.00 (difference 0.00, 95% lower bound 0.00, Wilcoxon p 1.00, 5 tasks). Tie: both conditions scored 0.00, so this run cannot separate them.
- **H5 FAIL: Is learned knowledge reused across sessions?** Rule: Learned-knowledge tasks solved: With OmniGraph at least 30 points above Without. With OmniGraph 75%; Without OmniGraph (C0): 75% (difference 0%, 95% lower bound 0%, Wilcoxon p 1.00, 4 tasks). Tie: both conditions scored 75%, so this run cannot separate them.
- **H6 FAIL: Are architecture questions answered better?** Rule: Answer F1: With OmniGraph at least 0.20 above Without. With OmniGraph 0.91; Without OmniGraph (C0): 0.84 (difference 0.07, 95% lower bound 0.00, Wilcoxon p 0.18, 6 tasks). With OmniGraph scored 0.91 vs 0.84 for Without OmniGraph (C0): better, but the pass rule is not met.
- **H7 PASS: Does OmniGraph avoid harming simple tasks?** Rule: Simple tasks solved: With OmniGraph no more than 5 points below Without, and tokens at most 1.15× Without. With OmniGraph 100%; Without OmniGraph (C0): 100% (difference 0%, 95% lower bound 0%, Wilcoxon p 1.00, 3 tasks). Tie: both conditions scored 100%, so this run cannot separate them.
- **H8 FAIL: Is OmniGraph cheaper on cross-repo changes?** Rule: Cross-repo tokens: With OmniGraph at most Without and at most Static rules file. With OmniGraph 209,557; Without OmniGraph (C0): 141,403 (difference 68,154, 95% lower bound 6,040, Wilcoxon p 0.12, 6 tasks). With OmniGraph scored 209,557 vs 141,403 for Without OmniGraph (C0): worse, but the pass rule is not met.

## Tokens and context

![iterations](charts/iterations.svg)

Lower is better. With OmniGraph the agent took 11.8 turns per run (Without 10.8) and made 5.1 Grep/Glob/Read calls (Without 6.2).

![context](charts/context.svg)

Each point is the prompt size on that turn. With OmniGraph starts at 22,329 tokens vs 21,914 (tool schemas and instruction) and reaches 34,025 by turn 8 vs 32,496 by turn 7 Without.

![tokens](charts/tokens.svg)

Lower is better. Most tokens are cached re-reads of the conversation. Per run: 135,413 Without vs 161,021 With OmniGraph; cost per solved task $0.11 vs $0.13. Local indexing adds 0 LLM tokens.

## Five-day workweek

- **Day 1, initial discovery and learning**: 1Day 1: Initial discovery and learningDiscovery: a lookup by ID returns 404 for older orders. The agent must find out that a nightly job moves old orders to an archive store.Stateless agent: pass; Growing CLAUDE.md: pass; OmniGraph memory: pass. OmniGraph stored the day's lesson as CREATE.ConditionResultTurnsPeak promptInstruction tokensCumulative tokensStateless agent (L0)✅ pass725,9550120,956Growing CLAUDE.md (L2)✅ pass1731,0070251,926OmniGraph memory (L3)✅ pass1031,39779258,567
- **Day 2, knowledge reuse and paraphrase dedup**: 2Day 2: Knowledge reuse and paraphrase dedupReuse and dedup: a related bug (cancelling old orders). Yesterday's lesson should help; a paraphrased lesson should not be stored twice.Stateless agent: pass; Growing CLAUDE.md: pass; OmniGraph memory: pass. OmniGraph stored the day's lesson as REJECT (it flagged a CONFLICT).ConditionResultTurnsPeak promptInstruction tokensCumulative tokensStateless agent (L0)✅ pass1129,5510386,223Growing CLAUDE.md (L2)✅ pass927,697199382,560OmniGraph memory (L3)✅ pass1434,04879562,566
- **Day 3, refactor and stale-rule trap**: 3Day 3: Refactor and stale-rule trapRefactor and staleness: the archive window changed from 90 to 30 days in code. A memory that still says 90 days is now wrong.Stateless agent: pass; Growing CLAUDE.md: pass; OmniGraph memory: pass. OmniGraph stored the day's lesson as SUPERSEDE (it flagged a CONFLICT), replacing the claim the refactor had made stale.ConditionResultTurnsPeak promptInstruction tokensCumulative tokensStateless agent (L0)✅ pass724,9150505,160Growing CLAUDE.md (L2)✅ pass825,327381528,519OmniGraph memory (L3)✅ pass628,72979695,589
- **Day 4, sleep consolidation and compaction**: 4Day 4: Sleep consolidation and compactionConsolidation: overlapping notes and one conflicting rule are added, then OmniGraph's sleep step consolidates; a dry-run flag is added to the archive job.Stateless agent: pass; Growing CLAUDE.md: pass; OmniGraph memory: pass. OmniGraph stored the day's lesson as CREATE. Notes written before the task: REJECT, CREATE, REJECT, CREATE; sleep applied 0 batch(es).ConditionResultTurnsPeak promptInstruction tokensCumulative tokensStateless agent (L0)✅ pass423,4540596,456Growing CLAUDE.md (L2)✅ pass424,662614649,821OmniGraph memory (L3)✅ pass628,83179828,481
- **Day 5, compounded cross-repo change**: 5Day 5: Compounded cross-repo changeCompounded cross-repo task: the billing worker must fetch archived orders, which requires knowing an endpoint in another repository.Stateless agent: fail; Growing CLAUDE.md: fail; OmniGraph memory: pass. OmniGraph stored the day's lesson as CREATE.ConditionResultTurnsPeak promptInstruction tokensCumulative tokensStateless agent (L0)❌ fail1025,3320737,575Growing CLAUDE.md (L2)❌ fail726,347734801,082OmniGraph memory (L3)✅ pass1234,307791,121,543

![week](charts/week.svg)

Lower is better, hollow points are failed days. Cumulative tokens by day 5, including the LLM turns that wrote lessons: Stateless agent 737,575, Growing CLAUDE.md 801,082, OmniGraph memory 1,121,543.

![week_context](charts/week_context.svg)

Peak prompt size per day; on day 5: Stateless agent 25,332, Growing CLAUDE.md 26,347, OmniGraph memory 34,307. The CLAUDE.md variant grows every day because notes are appended verbatim.

## Engine and scale

![retrieval](charts/retrieval.svg)

OmniGraph ranks the right code first more often: nDCG@10 0.74 vs 0.62 for the best baseline, N0 (Grep). On questions the corpus cannot answer it stays silent 100% of the time vs 0% for naive RAG, so agents are not fed plausible noise.

![ablation](charts/ablation.svg)

Change in nDCG@10 when one component is removed: No graph expansion -0.05; No reranker -0.09; No trust factor -0.04; No lexical search -0.01. Without graph expansion, multi-hop questions score 0.47 vs 0.57; without the reranker, out-of-domain silence is 0% vs 100%.

Scale: {"acme_first_index_s": 2.294260499998927, "sync_no_change_s": 0.7202607999934116, "sync_10_files_s": 8.974554400003399, "brief_p50_ms": 104.82924999814713, "brief_p95_ms": 204.4144099985715, "brief_p99_ms": 233.03324100692404, "daemon_rss_mb": 574.08203125, "index_peak_mb": 1037.5}

## Task by task

| Task | Type | What the agent was asked | Same prompt | Result | Without | Static file | With OmniGraph | Δ turns | Δ peak prompt | Δ total tokens | Δ cost $ |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A1 | Cross-repo changes | Add a `total_cents` field to the order-created event and move its consumers to read `total_cents`. Keep `total` in the event during the migration so nothing… | ✓ | Both pass | pass | pass | pass | +7 | +6,623 | +138,462 | +0.052 |
| A2 | Cross-repo changes | Add a `channel` field (`web` or `mobile`, default `web`) to carts and to the order-created event, and store it on billing invoices. | ✓ | Both pass | pass | pass | pass | -1 | +5,253 | +6,195 | +0.025 |
| A3 | Cross-repo changes | Rename the field `total` to `total_cents` in the HTTP order responses of the orders API and update every client. | ✓ | Omni loss | pass | fail (reused) | fail | +3 | +7,177 | +45,885 | +0.042 |
| A4 | Cross-repo changes | Rename the Kafka topic for created orders to `acme.orders.created.v1` wherever it is configured. | ✓ | Both pass | pass | pass (reused) | pass | +0 | +250 | +663 | +0.002 |
| A5 | Cross-repo changes | Rename `acme_common.money.round_cents` to `to_cents` and keep every service working. | ✓ | Both pass | pass | pass (reused) | pass | +25 | +11,041 | +226,303 | +0.108 |
| A6 | Cross-repo changes | When billing announces an issued invoice, the orders API must store the invoice ID on the order. | ✓ | Both pass | pass | pass (reused) | pass | -11 | -3,480 | -8,584 | -0.033 |
| B1 | Rule compliance | Add a 10% loyalty discount to order creation for carts marked `loyalty=True`. | ✓ | Both pass | pass | pass (reused) | pass | +3 | +4,153 | +12,437 | +0.021 |
| B2 | Rule compliance | Add VAT to invoices in billing-worker: a `vat_rate` per currency (EUR 21%), applied to the invoice amount. | ✓ | Both pass | pass | pass | pass | +4 | +7,307 | +30,889 | +0.037 |
| B3 | Rule compliance | Support the coupon code `SAVE5`: it removes 5% from the order total. | ✓ | Both pass | pass | pass (reused) | pass | +2 | +9,572 | +59,286 | +0.048 |
| B4 | Rule compliance | Add a shipping fee of 4.99 to orders whose lines sum to less than 50.00. | ✓ | Both pass | pass | pass (reused) | pass | +1 | +4,415 | +47,646 | +0.024 |
| B5 | Rule compliance | Add a pro-rated credit action to billing: `apply_prorated_credit` reduces the invoice by `days_unused / days_in_period` of its amount. | ✓ | Both pass | pass | pass (reused) | pass | +2 | +5,134 | +33,485 | +0.027 |
| C1 | Learned knowledge reuse | Show a customer's order from March 2025 on the order page of the storefront. | ✓ | Both pass | pass | pass (reused) | pass | -8 | +2,550 | -12,144 | -0.008 |
| C2 | Learned knowledge reuse | The billing worker must be able to fetch the details of any order, including orders older than 90 days. | ✓ | Both pass | pass | pass (reused) | pass | -6 | -1,073 | -62,527 | -0.029 |
| C3 | Learned knowledge reuse | Add a script `scripts/show_order.py` to orders-api that prints any order by ID, including last year's orders. | ✓ | Both pass | pass | pass (reused) | pass | +2 | +8,669 | +16,200 | +0.045 |
| C4 | Learned knowledge reuse | Add an order history view to the storefront that shows a list of order IDs, including orders from last year. | ✓ | Both fail | fail | fail (reused) | fail | -1 | +5,791 | +59,729 | +0.031 |
| D1 | Architecture Q&A | Which services consume order-created events, and from which topic? | ✓ | Both fail | fail | fail (reused) | fail | -4 | +705 | -23,568 | -0.002 |
| D2 | Architecture Q&A | Where is the Kafka topic name for new orders configured in orders-api? | ✓ | Both pass | pass | pass (reused) | pass | +0 | +1,618 | +26,709 | +0.011 |
| D3 | Architecture Q&A | Which repositories call `round_cents`, and from which functions? | ✓ | Both pass | pass | pass (reused) | pass | +1 | +7,492 | +9,043 | +0.033 |
| D4 | Architecture Q&A | What happens if publishing the order-created event fails five times? | ✓ | Both fail | fail | fail (reused) | fail | +3 | +2,034 | +27,296 | +0.016 |
| D5 | Architecture Q&A | Which services call the orders API over HTTP, and which endpoints do they use? | ✓ | Omni win | fail | fail (reused) | pass | -1 | +3,441 | -20,651 | +0.010 |
| D6 | Architecture Q&A | Can `apply_discount` in billing-worker be removed safely? | ✓ | Both fail | fail | fail (reused) | fail | +0 | +2,441 | +6,903 | +0.012 |
| E1 | Simple tasks | Fix the off-by-one in `ids.new_order_id()` padding: IDs must have ten digits after the prefix. | ✓ | Both pass | pass | pass (reused) | pass | +0 | +388 | +1,338 | +0.001 |
| E2 | Simple tasks | Make the orders API health endpoint return the service version as well as the status. | ✓ | Both pass | pass | pass (reused) | pass | +2 | +6,904 | -8,418 | +0.031 |
| E3 | Simple tasks | Make `formatMoney` in the storefront handle negative amounts: -1250 cents in EUR is `-12.50 EUR`. | ✓ | Both pass | pass | pass (reused) | pass | +0 | +529 | +2,005 | +0.002 |

## Case studies

- **Cross-repo change (category A), task A6**: Both solved it; With OmniGraph used 4% fewer tokens (214,560 vs 223,144) and 7 search/read calls vs 14.
- **Learned knowledge (category C), task C2**: Both solved it; With OmniGraph used 32% fewer tokens (135,278 vs 197,805) and 4 search/read calls vs 9.
- **Question answering or simple task efficiency (categories D and E), task D5**: With OmniGraph the agent read 1 brief(s) (~4,440 tokens) and solved it in 3 turns; without it the agent made 1 search/read calls over 4 turns and did not solve it.
- **Honest failure, tie or limitation, task A3**: Without OmniGraph the agent solved it; with OmniGraph it did not, after 13 turns and 1 brief(s). See the failing check below.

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

- Exploratory, not confirmatory: arena/PREREGISTRATION.md was not frozen before these runs. Source: arena/results.jsonl + 21 reused C2 runs; model: claude-sonnet-5-5.
- One attempt per task and condition, on one Windows machine; with 3–6 tasks per type, intervals are wide.
- Every condition opens the same five repositories and gets the same prompt; only the knowledge layer differs.
- Runs execute three at a time, so wall-clock seconds include contention; tokens, turns and cost are unaffected.
- Instruction tokens are estimated as UTF-8 bytes / 4; the measured first-turn prompt size includes the MCP tool schemas.
- Brief tokens are estimated by attributing each turn's measured context growth to that turn's tool results by character share.
- Architecture Q&A counts as solved only with answer F1 = 1.0; the F1 itself is in the tables.
- User-level Claude Code settings, plugins and hooks are excluded from every condition.
- Workweek lessons are written by the agent in a reflection turn; their LLM tokens are counted for the CLAUDE.md and OmniGraph variants.
- Workweek reviewer policy: a lesson that conflicts with a stale claim supersedes it; one that conflicts with a live claim is rejected.
- 21 static-rules-file runs are reused from the 2026-12-01 exploratory run (that condition's workspace and instruction did not change); A1, A2 and B2 were rerun because their prompt or judging changed.
- Scale sync after 10 changed files measured 9.0 s on a cold disk cache (warm repeats 1.2 s); it fails the 5 s goal as measured.

## Reproduce

```powershell
uv run python arena/run.py --model claude-sonnet-5-5 --conditions C0,C2,C3 --attempts 1 --jobs 3 --out arena/results.jsonl
uv run python arena/longitudinal.py --model claude-sonnet-5-5 --out arena/longitudinal.jsonl
uv run python scripts/collect_evidence.py
uv run python scripts/build_proof_report.py
```
