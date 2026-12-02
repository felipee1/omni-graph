# Morning brief

- Commit `040d59e`; model claude-sonnet-5-5; window ['2026-12-02T08:42:29', '2026-12-02T14:10:20'].
- API spend for these runs: $11.81. Arena runs 52 new + 20 reused; workweek 15/15.

## Verdict

- Clear wins: Learned knowledge reuse (solved +0 points, tokens -23%); Architecture Q&A (solved +17 points, tokens -3%).
- Ties: Simple tasks (solved +0 points, tokens +5%).
- Losses or higher cost: Cross-repo changes (solved +0 points, tokens +22%); Rule compliance (solved +0 points, tokens +21%).
- Overall, With OmniGraph solved 83% of runs vs 79% Without and 79% with a static rules file; it used +6% tokens per run and cost $0.105 per solved task vs $0.107.

| Measure | Value | Note | Direction |
|---|---|---|---|
| Tasks solved | +4 points | With minus Without OmniGraph · higher is better | good |
| Runs breaking other repos | +0 points | lower is better | neutral |
| Turns per run | -9% | lower is better | good |
| Peak prompt size | +3% | lower is better | bad |
| Total tokens per run | +6% | lower is better · local indexing adds 0 LLM tokens | bad |
| Cost per solved task | $0.105 vs $0.107 | With vs Without · lower is better | good |
| Brief latency, 256k vectors | P95 205 ms | goal ≤ 250 ms · daemon 577 MB | good |

Open `reports/omni-empirical-proof.html`, `reports/EXECUTIVE_REPORT.md` and `arena/report.md`.
