# OmniGraph v2 — working rules

Read `docs/PLAN.md` (definition of done) and `docs/RFC.md` (design) before any work. PLAN wins over RFC. Never edit either.

## Run mode: unattended
- No human will answer during this run. Follow PLAN section 14. Never ask questions, never use AskUserQuestion, never wait for input.
- Questions go under "Needs human" at the top of `docs/FINDINGS.md` with evidence and options; take the most conservative option and continue with independent work.
- Scope of this run: M0 to M4. Stop after the M4 gate.
- The session continues by itself after a usage limit resets. After any pause or resume: run `git status` and `git log --oneline -10`, read the newest entry of `docs/FINDINGS.md`, and continue from there.
- Commit often so a stop never loses more than one step.

## First-time setup (only if `.git` does not exist)
1. `git init -b main`. If `git config user.name` is empty, set repo-local `user.name "Claude Code"` and `user.email "noreply@anthropic.com"`.
2. Create `.gitignore`: `.venv/`, `.baselines/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `dist/`, `*.db`, `*.db-wal`, `*.db-shm`, `bench/results/raw/`.
3. `uv python install 3.12` if needed, then create the package with uv: distribution `omni-graph`, import package `omni`, `src/` layout, Python 3.12.
4. Create `docs/FINDINGS.md` if missing (newest entries first).
5. Commit: `M0: repository, docs and rules`.

## Git
- No remote. Never push. Never force, never `git reset --hard`, never `git clean`, never rewrite history.
- Commit after every green step. Message starts with the milestone (`M2: ...`); body has the `omni goals` summary.
- Tag each closed milestone `m0` to `m4`, and `m1-freeze` at the self-freeze (PLAN 14.2).

## Environment
- Windows, PowerShell. Run everything through `uv run`. Use `pathlib`; no POSIX-only calls.
- Models and caches live outside the repo, in `%USERPROFILE%\.omni-graph\`.
- v0.8 baseline (N3): install it into `.baselines\v08` (its own venv) from a local checkout of the v0.8 repository. Read only its README and its tool list to drive it. Never read, copy or adapt its source.
- No CI runner is available: write `.github/workflows/ci.yml` for Windows, macOS and Linux, and record macOS and Linux results as pending.

## Engineering rules (PLAN sections 2, 8 and 11 are authoritative)
- Built from scratch. Nothing copied from v0.8.
- No comments, no docstrings. `src/` at most 7,000 lines; files at most 400; functions at most 40.
- `mypy --strict`, `ruff`, `vulture` clean. Only allowlisted dependencies.
- Scenario tests only, named by use-case ID, through public tools. Real SQLite, real files, real models, no mocks.
- Test first, then the smallest code that passes. Prefer deleting code to adding it.
- After `m1-freeze`, never change `goals.toml`, `bench/keys/`, `bench/sets/`, `fixtures/acme/` or `arena/tasks/*/hidden/`. No fixture names in `src/`. Fit tunable parameters on training splits only.
- A goal that has not moved after three focused attempts: record attempts and measurements in `docs/FINDINGS.md` and move to the next independent goal.

## Staying unblocked in auto mode
Repeatedly blocked actions pause the run until morning. Do not pipe downloads into a shell, do not delete files that existed before the session, do not force-push or reset. Install tools and packages only through uv.

## Before stopping
Append to `docs/FINDINGS.md`: date and time, milestones closed, the latest `omni goals` table, and everything pending for the human (freeze review, holdout, arena, CI on other OSes, "Needs human" items).
