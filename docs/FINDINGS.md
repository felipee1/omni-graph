# Findings

Newest entries first.

## Needs human

1. **R2 scope per milestone (PLAN 9.5 vs 10).** R2 says "INV01–INV22, M2 onward", but M2 lists only the
   "INV storage set" and M7 lists "all INV"; many invariants need claims (M5), sleep (M6) or environments (M7).
   Taken (conservative, keeps every invariant gated): `goals.toml` assigns each invariant to the milestone that
   builds its feature, and R2 at milestone Mx requires every invariant assigned to M0..Mx to pass.
   Assignment: M2 = INV01, 02, 05, 06, 07, 11, 16, 17, 19; M3 = INV14, 18, 22; M5 = INV03, 04, 12, 13;
   M6 = INV15, 20; M7 = INV08, 09, 10, 21. Numbering follows RFC 16.4 in order (15 + 7 = 22).
   Options: keep; or move some to earlier milestones.
2. **docs/FREEZE.md vs E10.** E10 allows only RFC, PLAN, TOOLS and FINDINGS in `docs/`; PLAN 14.2 requires
   `docs/FREEZE.md`. Taken: section 14 wins for unattended runs; `size_report.py` allows FREEZE.md.

3. **N3 (v0.8) cannot run on this machine.** v0.8 is installed in `.baselines/v08` but every command fails
   with `ModuleNotFoundError: No module named 'fcntl'` (POSIX-only import); no WSL or Docker here.
   Taken: `src/omni/bench/v08.py` drives v0.8 through its CLI (`ingest-external` per fixture file,
   `search-knowledge` per query, cached) and reports N3 as unavailable on Windows; goals that compare
   against N3 (Q1, M1.baselines) show `blocked`, not pass. Options: run the bench on Linux/macOS CI, or
   install WSL. The driver's output parsing is unverified because v0.8 could not be run.

## Log

### 2026-11-30 — M1 in progress (paused at usage limit)

- Done and committed: Acme fixture (P1–P10), `bench/keys/` (retrieval 154 queries, impact, use cases),
  `bench/sets/` (linking 58, contracts 43, paraphrase 50 + clusters, compaction 15, staleness 20, learned seeds).
- Done, uncommitted at pause: `models.py` (en: bge-small + ms-marco-MiniLM; multilingual: e5-small +
  mmarco-mMiniLMv2; pinned revisions and SHA-256), `bench/metrics.py`, `bench/baselines.py` (N0–N2),
  `bench/runner.py`, `bench/v08.py`, `omni bench` CLI, `blocked` status in `omni goals`.
- Next: run `omni bench` and record N0–N2, scale generator, arena tasks/harness/pre-registration,
  self-freeze (`docs/FREEZE.md`, tag `m1-freeze`), then M2.

### 2026-11-30 22:50 — M0 foundations

- Repository, `pyproject.toml` (uv, `src/` layout, package `omni`, Python 3.12), `.gitattributes` forcing LF so
  frozen-file hashes are identical on every OS.
- Check scripts: `check_no_v08.py` (E1, v0.8 names taken from its README), `check_no_fixture_names.py` (11.1,
  run under E1), `check_no_comments.py` (E2), `size_report.py` (E3, E10), `check_deps.py` (E6),
  `check_tests.py` (E7, per milestone), `check_frozen.py` (11.1 / 14.2). E4 = `mypy --strict src` + `ruff`;
  E5 = `vulture src --min-confidence 80`; E8 = timings measured by `omni goals`; E9 = local suite result plus a
  pending CI goal.
- Dev tools (pytest, mypy, ruff, vulture) are a uv dependency group, not runtime dependencies; E6 checks
  `[project.dependencies]` and optional extras only.
- `goals.toml` holds every goal of PLAN section 9 plus the M0/M1 gates, the use-case and invariant map per
  milestone, and the human-only gates as `pending`.
- `.github/workflows/ci.yml` runs `omni goals` on Windows, macOS and Linux. No runner here: macOS and Linux
  results are pending.

```
| C1 | pass | all pass | Engineering rules E1-E10 pass |
| C1.platforms | pending | needs ci | E9 and R1 on macOS and Linux (CI matrix) |
```
