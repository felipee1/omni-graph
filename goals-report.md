# omni goals --milestone M5

| Goal | Status | Value | Title |
| --- | --- | --- | --- |
| C1 | FAIL | E4: [*] 1 fixable with `--fix`.; E9: win32: 39/43 tests pass | Engineering rules E1-E10 pass |
| C1.platforms | pending | needs ci | E9 and R1 on macOS and Linux (CI matrix) |
| M1.baselines | pass | recorded: N0, N1, N2; BLOCKED N3: v0.8 imports fcntl and does not run on Windows | Baseline numbers recorded |
| M1.frozen | pass | frozen set: 102 files recorded, 0 findings | Frozen set matches docs/FREEZE.md |
| M1.review | pending | needs human | Fixture, keys and labelled sets reviewed by a human |
| R1 | FAIL | 24/27 pass; failing UC06, UC22, UC24 | Scenario suite for the milestone's use cases |
| R2 | FAIL | 15/16 pass; failing INV01 | Invariant suite for the milestone's invariants |
| P2.sync10 | blocked | BLOCKED: scale perf suite is run by the human outside Claude Code (FINDINGS item 8) | Sync after 10 changed files (scale) |
| P2.sync0 | blocked | BLOCKED: scale perf suite is run by the human outside Claude Code (FINDINGS item 8) | Sync with no change (scale) |
| P2.first | pass | 2.689 | Acme first index |
| Q1 | FAIL | 0.727; vs N2: diff +0.173, lower bound +0.075 (need > 0.1) | nDCG@10 on the golden set |
| Q2 | FAIL | 0.851 | Recall@20 |
| Q3 | pass | 0.853 | MRR |
| Q4 | pass | 1.000 | Exact-identifier hit at rank 1 |
| Q5 | pass | 1.000 | Out-of-domain silence |
| Q6.coverage | FAIL | 0.674 | Brief coverage at the default budget |
| Q6.precision | FAIL | 0.521 | Brief precision at the default budget |
| P4 | pass | 1165.700 | Brief size P95 within the default token budget |
| Q7 | pass | vs A1: diff +0.088, lower bound +0.021 (need > 0.0) | Graph expansion gain on the multi-hop subset |
| Q8.reranker | FAIL | vs A2: diff +0.072, lower bound +0.008 (need > 0.02) | Simplicity gate: reranker |
| Q8.trust | pending | vs A3: diff +0.008, lower bound +0.000 (need > 0.0); not gated: slice has 6 queries < 50 (PLAN 6.2) | Simplicity gate: trust factor |
| Q8.lexical | pending | vs A4: diff +0.000, lower bound +0.000 (need > 0.0); not gated: slice has 7 queries < 50 (PLAN 6.2) | Simplicity gate: lexical channel |
| L1.precision | pass | 1.000 | Doc-code linking precision at tau_hi |
| L1.recall | pending | 0.667; deferred: pairs 17 < 100 (human decision) | Doc-code linking recall |
| L1.ece | pending | 0.137; deferred: pairs 17 < 100 (human decision) | Doc-code linking calibration error |
| L2.precision | pass | 1.000 | Contract linking precision |
| L2.recall | pass | 1.000 | Contract linking recall |
| L2.decoys | pass | 0.000 | Zero decoy contracts linked |
| L3.recall | pass | 1.000 | Impact recall on statically resolvable dependents |
| L3.precision | pass | 1.000 | Impact precision |
| L3.dynamic | pass | 1.000 | Dynamic sites listed under unknown coverage |
| P1.p50 | blocked | BLOCKED: scale perf suite is run by the human outside Claude Code (FINDINGS item 8) | omni_brief latency P50 (scale) |
| P1.p95 | blocked | BLOCKED: scale perf suite is run by the human outside Claude Code (FINDINGS item 8) | omni_brief latency P95 (scale) |
| P3 | blocked | BLOCKED: scale perf suite is run by the human outside Claude Code (FINDINGS item 8) | Daemon memory after 1,000 briefs (scale) |
| M4.holdout | pending | needs human | Holdout (Zeta) run by a human at M4 |
| K1.logic | pass | 1.000 | Seeded logic edits stale their claims |
| K1.reformat | pass | 0.000 | Seeded reformat-only edits do not stale claims |
| K2.precision | FAIL | 0.000 | Deduplication precision |
| K2.recall | FAIL | 0.000 | Deduplication recall |

passed 17, failed 10, pending 7, blocked 5
