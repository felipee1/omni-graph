## What and why

<!-- What does this change do, and what problem does it solve? -->

## How it is checked

- [ ] `uv run ruff check .` and `uv run mypy --strict src`
- [ ] `uv run vulture src --min-confidence 80`, `scripts/size_report.py`, `scripts/check_deps.py`, `scripts/check_no_comments.py`
- [ ] `uv run pytest` (new behaviour has a scenario test named after its use case)
- [ ] `uv run omni goals --milestone M7`, or the relevant `omni bench` suites, with output below when behaviour or performance changes

## Notes

- [ ] Touches indexing (invalidates the cached scale build)
- [ ] Touches a frozen file (`goals.toml`, `bench/keys/`, `bench/sets/`, `fixtures/acme/`, `arena/tasks/*/hidden/`); decision recorded in `docs/FREEZE.md`
