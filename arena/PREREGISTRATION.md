# Arena pre-registration (DRAFT, not yet committed as final)

Status: draft written at M1 by the unattended run. It becomes binding when a human commits it as final
before the first C3 run; its commit hash is then recorded with every result.

Revised 2026-12-02 by human decision, before freezing, after the exploratory overnight run: every condition gets the
same five-repository workspace, so the only independent variable is the knowledge layer; C1 is removed (C0 now has
every repository open); H2 and H8 compare against C0 and C2. This deviates from the C0/C1 definitions in PLAN 7.
A1's and A3's hidden checks follow Acme's additive-change rule (keep the old field, add the new one, move the
consumers), recorded in `docs/FREEZE.md`.

- Model ID: `<model-id>`
- Frozen on: `<yyyy-mm-dd>` (commit hash recorded with every result line)

## Hypotheses (PLAN 7.4)

| ID | Hypothesis | Metric | Pass if |
| --- | --- | --- | --- |
| H1 | OmniGraph makes cross-repo changes succeed | success rate, category A | C3 − C0 ≥ +25 points, 95% lower bound > 0 |
| H2 | It matches a static knowledge file | success rate, category A | C3 − C2 lower bound > −5 points |
| H3 | It prevents breaking other repositories | share of A and B runs that break another repo's tests | C3 ≤ 0.5 × C0 |
| H4 | Rules are followed | rule-check violations, category B | C3 ≤ 0.5 × C0 and C3 ≤ C2 |
| H5 | Learned knowledge is reused | success rate, category C | C3 − C0 ≥ +30 points |
| H6 | Questions are answered correctly | answer F1, category D | C3 − C0 ≥ +0.20 |
| H7 | No harm on simple tasks | success and tokens, category E | success C3 ≥ C0 − 5 points; tokens C3 ≤ 1.15 × C0 |
| H8 | Cheaper than the alternatives | total tokens, category A | C3 ≤ C0 and C3 ≤ C2 |

## Design

- Tasks: 24 in `arena/tasks/` (A 6, B 5, C 4, D 6, E 3). Hidden checks in each `hidden/` folder; answer
  keys for category D in `key.json`.
- Conditions (same five repositories open in each, same `prompt.md`): C0 without OmniGraph; C2 without OmniGraph,
  with a static `CLAUDE.md` holding every rule and knowledge file; C3 with the OmniGraph MCP server, the Acme
  environment indexed, P5 learned, and the short instruction in `arena/run.py`. Contents in `workspace.toml`.
- Runs: 3 per task and condition, 216 in total; same model, settings and 15-minute limit
  (`arena/run.py`). If the budget forces a cut, C2 is dropped first.
- Success: every hidden test of the task passes (categories A, B, C, E). Category B success also
  requires zero rule-check findings. Category D: set F1 of key terms found in the final message,
  explanations judged blind (PLAN 7.3) by a human, outside the harness.
- "Breaks another repo": a hidden suite-pass test of a repository other than the task's home fails.

## Analysis

Unit of analysis is the task. Per-task rates are averaged over the 3 runs. Differences between
conditions use a bootstrap over tasks (10,000 resamples, seed 20261130) and a Wilcoxon signed-rank
test on per-task differences. Every hypothesis is reported with its interval, passed or failed.

## Exclusions

Runs are excluded only for infrastructure failures (harness crash, API outage, or the agent returning the
account usage-limit message without working) and are rerun; the harness marks them `infrastructure_failure`
with the reason. A run is never excluded because of its result.
