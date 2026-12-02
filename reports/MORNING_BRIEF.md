# Morning brief

- Commit: `a7095bd`; models: claude-sonnet-5-5; run window: ['2026-12-01T22:54:53', '2026-12-02T03:06:14'].
- API spend: $12.26 of the $25.00 cap.
- Runs completed: pilot 5/10, workweek 15/15, arena 96 (C0+C3 one attempt: 48; full design: 288).

## Scorecard (C3 with OmniGraph vs C0 without)

| Measure | Value | Note |
|---|---|---|
| Solved tasks, C3 vs C0 | +12 pp | paired over 24 tasks |
| Runs breaking other repos | +0 pp | C3 minus C0 |
| Iterations | +15% | mean turns, C3 vs C0 |
| Peak context | +26% | largest prompt per run |
| Total tokens | +55% | extraction LLM tokens = 0 (local indexing) |
| Cost per solved task | $0.21 vs $0.18 | C3 vs C0 |
| Brief latency at 256k vectors | P95 204 ms | P50 105 ms, daemon RSS 574 MB |

Five-day workweek, day 5: L0 fail (767,415 cumulative tokens), L2 fail (724,622 cumulative tokens), L3 pass (1,006,095 cumulative tokens).

## Open

- `reports/omni-empirical-proof.html` (interactive report)
- `reports/EXECUTIVE_REPORT.md`
- `arena/report.md` (H1–H8)

## Resume

```powershell
uv run python arena/run.py --model claude-sonnet-5-5 --conditions C0,C3 --attempts 1 --jobs 3 --out arena/results.jsonl
```

Already completed runs are skipped; the global cost cap counts every `arena/*.jsonl` file.
