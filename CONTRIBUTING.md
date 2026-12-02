# Contributing

Thanks for helping. OmniGraph is held to measured goals, so every change comes with its check.

## Setup

```bash
git clone https://github.com/<your-username>/omni-graph && cd omni-graph
uv sync                      # Python 3.12, dev tools included
uv run omni init             # downloads the local models once
```

## Checks (run all before a pull request)

```bash
uv run ruff check .
uv run mypy --strict src
uv run vulture src --min-confidence 80
uv run python scripts/size_report.py        # src ≤ 7,000 lines, files ≤ 400, functions ≤ 40, docs allow-list
uv run python scripts/check_deps.py         # runtime dependencies come from an allow-list
uv run python scripts/check_no_comments.py  # no comments or docstrings in src/
uv run python scripts/check_frozen.py       # frozen benchmark files are unchanged
uv run pytest                               # scenario and invariant suite, under 5 minutes
uv run omni goals --milestone M7            # tests, benchmark and engineering rules against goals.toml
```

`omni bench --suites perf` builds a 30-repository fixture the first time (about an hour); run it when you touch
indexing, retrieval or the daemon.

## Rules of the code base

- No comments or docstrings in `src/`; names and tests carry the meaning. Keep modules small (limits above).
- Tests are scenarios through the public tools, named after a use case or invariant from
  [docs/PLAN.md](docs/PLAN.md) (`test_UC09_...`, `test_INV13_...`). Real SQLite, real files, real models; no mocks.
- New runtime dependencies need a strong reason and an update to `scripts/check_deps.py`.
- The benchmark's ground truth is frozen: `goals.toml`, `bench/keys/`, `bench/sets/`, `fixtures/acme/` and
  `arena/tasks/*/hidden/` change only with a maintainer decision recorded in `docs/FREEZE.md`. Tunable parameters
  are fitted on training splits only; never tune against the test split.
- Changes to indexing (`extract/`, `link/`, `schema.sql`, `reconcile.py`, `resolve.py`, `scan.py`, `store.py`)
  invalidate the cached scale build; mention it in the pull request.

## Adding a language extractor

1. Add the tree-sitter grammar package (and allow-list it in `scripts/check_deps.py`).
2. Write `src/omni/extract/<language>.py` returning the same `Extraction` records as `python.py` and `typescript.py`
   (symbols with spans, calls, imports, decorators, string routes, env reads), and register it in
   `extract/dispatch.py`.
3. Add a small repository in that language to a test fixture and a scenario test for symbols, calls and impact.
4. Run `omni bench` and show that no retrieval or linking goal moved down.

## Adding a contract family

1. Teach `src/omni/link/mentions.py` to recognise the provider and consumer sides (for example gRPC services and
   stubs) and give them a canonical contract key.
2. Add the feature levels to the Fellegi–Sunter tables in `link/contracts.py` and fit them on labelled pairs.
3. Extend the labelled contract set through a maintainer decision (it is frozen) and add a scenario test.

## Pull requests

- One topic per pull request; describe what changed, why, and which goals or tests cover it.
- Include the relevant `omni goals` or `omni bench` output when behaviour or performance changes.
- Fill in the pull request template; CI runs the suite on Windows, macOS and Linux.
