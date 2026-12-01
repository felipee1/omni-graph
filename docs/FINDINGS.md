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

### 2026-12-01 — M1 closed except human gates (tags `m1-freeze`, `m1`)

- Fixture Acme (P1–P10), `bench/keys/` (retrieval 154 queries in 8 slices with a seeded 70/30 split
  stratified by slice; impact 10 targets; use-case keys), `bench/sets/` (linking 58, contracts 43,
  paraphrase 50 + clusters, compaction 15, staleness 20, learned seeds for acme and team).
- Model profiles: `en` = bge-small-en-v1.5 + ms-marco-MiniLM-L-6-v2; `multilingual` =
  multilingual-e5-small + mmarco-mMiniLMv2-L12-H384-v1; INT8 ONNX, pinned revision and SHA-256, MIT/Apache-2.0.
  Measured: 25-pair rerank 12 ms (en) and 59 ms (multilingual) on the Ryzen 5 7600X.
- Key matching: an item matches a key entry by canonical key (route parameters normalised to `{}`), or by
  path and line overlap; a file-level item gets credit for one entry in its file (PLAN 5.1).
  Recall@20, MRR and hit@1 count entries of grade ≥ 2; nDCG uses all grades.
- Baselines, golden test split: N0 grep nDCG@10 0.622, Recall@20 0.717, MRR 0.745, exact hit@1 0.571,
  OOD silence 0.333; N1 BM25 files 0.521 / 0.725 / 0.628 / 0.429 / 0.500; N2 naive RAG (en) 0.533 / 0.669 /
  0.558 / 0.429 / 0.000. N3 blocked (Needs human 3).
- Scale generator `fixtures/scale/generate.py`: defaults give 30 repos, ~201k symbols, ~945k call edges, 51k
  doc sections. Arena: 24 tasks, hidden checks verified to fail on the unmodified fixture (except
  regression guards), harness `arena/run.py` (not run), draft `arena/PREREGISTRATION.md`.
- Self-freeze: `docs/FREEZE.md` (102 files).

```
| C1 | pass | all pass | Engineering rules E1-E10 pass |
| C1.platforms | pending | needs ci | E9 and R1 on macOS and Linux (CI matrix) |
| M1.baselines | blocked | missing retrieval/N3; BLOCKED N3: v0.8 imports fcntl and does not run on Windows |
| M1.frozen | pass | frozen set: 102 files recorded, 0 findings |
| M1.review | pending | needs human |
```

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
