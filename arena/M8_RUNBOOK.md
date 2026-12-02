# M8 runbook: arena and holdout

M8 is run by a human (PLAN 7 and 14.3). Its goals are A1 (arena hypotheses H1–H8), X1 (holdout quality on Zeta) and
X2 (holdout arena on Zeta). All three are `pending: human` in `goals.toml`. This page is the order of work.

Before starting: the M7 goals pass on this machine except the human gates and blocked suites (see the morning summary in
`docs/FINDINGS.md`), and the scale perf run is done.

## 1. Freeze the pre-registration

`arena/PREREGISTRATION.md` is a draft from M1. Read it, add the model ID and the date, change the status line to "final",
and commit it before the first C3 run. Record the commit hash; every result line should be read against it. After this
commit the file is never edited (PLAN 7.4).

## 2. Dry run (no agent, about 10 minutes)

```powershell
uv run python arena/run.py --dry-run --attempts 1 --out arena/dry-run.jsonl
```

This copies each task's workspace for every condition, builds the C3 OmniGraph environment from the fixture with P5 learned
through the write path, skips the agent, and judges the untouched workspace. Expected in `arena/dry-run.jsonl`:

- every A, B, C and E task: `hidden_passed: false` (nothing was changed), `broke_repos: []`;
- every D task: `answer_f1: 0.0`;
- no exceptions; C3 lines exist (the environment built and the daemon stopped).

A dry run cannot show that the hidden checks accept a correct solution, because the repository has no reference
solutions. If you want that check, solve one task per category by hand and run its `hidden/` tests with
`ARENA_WORKSPACE` pointing at a full copy of the fixture with your change.

## 3. Pilot (about 1–2 hours)

```powershell
uv run python arena/run.py --model <model-id> --conditions C0,C3 --attempts 1 --tasks A1,B1,C1,D1,E1 --out arena/pilot.jsonl
```

Check one record per condition: `tool_calls` shows `mcp__omni__omni_brief` for C3 and no omni tools elsewhere; `tokens`,
`turns`, `final_message` and `diff` are filled; `broke_repos` lists only Python repositories (the TypeScript storefront
suite is not run by the judge). The pilot is not analysed and its results are not reused.

## 4. Full arena (216 runs: C0, C2, C3 x 24 tasks x 3 attempts, up to 15 minutes each)

```powershell
uv run python arena/run.py --model <model-id> --out arena/results.jsonl
```

Runs append to the results file, so the work can be split by `--tasks` or `--conditions` across sessions. Exclude a run
only for an infrastructure failure (harness crash, API outage) by adding `"infrastructure_failure": true` to its line,
then rerun it (PLAN 7.4). If the budget forces a cut, drop C2 first.

## 5. Analysis

```powershell
uv run python arena/analyze.py --results arena/results.jsonl --out arena/report.md
```

`arena/report.md` lists H1–H8 with C3, the baseline condition, the difference, the bootstrap 95% lower bound over tasks
(10,000 resamples, seed 20261130) and the Wilcoxon signed-rank p-value. A1 passes when every hypothesis passes. A failed
hypothesis is recorded in `docs/FINDINGS.md` as a finding about the product; tasks, checks and thresholds are never
changed after seeing results.

Not automated: the blind judging of category D explanations and of code quality (PLAN 7.3). H1–H8 do not depend on
it; if you run it, scrub tool names, "omni", "OmniGraph", "brief" and retrieval IDs from `final_message` and `diff`
before pairing.

## 6. Holdout quality on Zeta (X1)

Prepare a directory laid out like this repository: Zeta's repositories in `fixtures/acme/`, its answer keys in
`bench/keys/` and its labelled sets in `bench/sets/` (same file names). Then, from this repository:

```powershell
uv run omni bench --root <zeta-dir> --suites retrieval,brief,linking,contracts,impact --out bench\results\raw\zeta.json
uv run python scripts\holdout_report.py bench\results\raw\goals-m7-perf.json bench\results\raw\zeta.json
```

Do not pass `--fit`: Zeta is measured with the parameters fitted on Acme. X1 passes when each of Q1–Q5 and L1–L3 on
Zeta is within 0.05 of its Acme value and within 0.05 of its threshold. A goal more than 0.05 below Acme signals
overfitting: the milestone is reopened and the cause fixed in general code, never by adding Zeta knowledge (PLAN 11).

## 7. Holdout arena on Zeta (X2)

With Zeta's 12 tasks in `<zeta-dir>/arena/tasks/` (same layout as Acme's):

```powershell
$env:ARENA_ROOT = "<zeta-dir>"
uv run python arena/run.py --model <model-id> --conditions C0,C3 --out arena/zeta-results.jsonl
uv run python arena/analyze.py --results arena/zeta-results.jsonl --out arena/zeta-report.md
Remove-Item Env:ARENA_ROOT
```

X2 passes when H1, H3 and H5 hold in `arena/zeta-report.md` (the other hypotheses need C2 and are not run).

## 8. Close M8

Record A1, X1 and X2 with their reports in `docs/FINDINGS.md`, then tag `m8`.
