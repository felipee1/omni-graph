# Morning brief

- Commit `a4a8f8e`; model claude-sonnet-5-5; window ['2026-12-02T08:42:29', '2026-12-02T09:18:21'].
- API spend for these runs: $8.07. Arena runs 51 new + 21 reused; workweek 15/15.

## Verdict

- Clear wins: Architecture Q&A (solved +17 points, tokens +5%).
- Ties: Learned knowledge reuse (solved +0 points, tokens +0%); Simple tasks (solved +0 points, tokens -2%).
- Losses or higher cost: Cross-repo changes (solved -17 points, tokens +48%); Rule compliance (solved +0 points, tokens +22%).
- Overall, With OmniGraph solved 79% of runs vs 79% Without and 75% with a static rules file; it used +19% tokens per run and cost $0.13 per solved task vs $0.11.

| Measure | Value | Note | Direction |
|---|---|---|---|
| Tasks solved | +0 points | With minus Without OmniGraph · higher is better | neutral |
| Runs breaking other repos | +0 points | lower is better | neutral |
| Turns per run | +9% | lower is better | bad |
| Peak prompt size | +15% | lower is better | bad |
| Total tokens per run | +19% | lower is better · local indexing adds 0 LLM tokens | bad |
| Cost per solved task | $0.13 vs $0.11 | With vs Without · lower is better | bad |
| Brief latency, 256k vectors | P95 204 ms | goal ≤ 250 ms · daemon 574 MB | good |

Open `reports/omni-empirical-proof.html`, `reports/EXECUTIVE_REPORT.md` and `arena/report.md`.
