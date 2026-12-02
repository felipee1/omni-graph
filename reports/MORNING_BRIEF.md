# Morning brief

- Commit: `8c6a577`; models: claude-sonnet-5-5; run window: ['2026-12-01T22:54:53', '2026-12-02T03:18:05'].
- API spend: $20.92 of the $25.00 cap.
- Runs completed: pilot 5/10, workweek 15/15, arena 188 (C0+C3 one attempt: 48; full design: 288).

## Scorecard (C3 with OmniGraph vs C0 without)

| Measure | Value | Note |
|---|---|---|
| Solved tasks, C3 vs C0 | +12 pp | paired over 24 tasks |
| Runs breaking other repos | +0 pp | C3 minus C0 |
| Iterations | +18% | mean turns, C3 vs C0 |
| Peak context | +26% | largest prompt per run |
| Total tokens | +59% | extraction LLM tokens = 0 (local indexing) |
| Cost per solved task | $0.22 vs $0.18 | C3 vs C0 |
| Brief latency at 256k vectors | P95 204 ms | P50 105 ms, daemon RSS 574 MB |

Five-day workweek, day 5: L0 fail (767,415 cumulative tokens), L2 fail (724,622 cumulative tokens), L3 pass (1,006,095 cumulative tokens).

## Open

- `reports/omni-empirical-proof.html` (interactive report)
- `reports/EXECUTIVE_REPORT.md`
- `arena/report.md` (H1–H8)

## Resume

Stage 3 stopped when the account usage limit was reached during attempt 2, past the 8-hour wall budget. One command finishes attempts 2-3:

```powershell
uv run python arena/run.py --model claude-sonnet-5-5 --conditions C0,C1,C2,C3 --attempts 3 --jobs 3 --max-cost-usd 25 --out arena/results.jsonl
```

Completed runs are skipped; the cost cap counts every `arena/*.jsonl` file; a usage-limit reply stops the run and is retried next time.
