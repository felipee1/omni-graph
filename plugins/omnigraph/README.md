# OmniGraph for Claude Code

OmniGraph indexes your repositories into a graph on your own computer. This plugin teaches Claude Code to use it, so
Claude can find the code, the callers in other services and the team rules for a task without searching every folder.

It helps most with changes that cross several services or repositories. For a quick lookup in one repository, plain
search is usually cheaper: in our tests on 20 such lookups, OmniGraph used 23% more tokens than no tool.

## Install

You need [uv](https://docs.astral.sh/uv/). In your terminal:

```bash
claude plugin marketplace add felipee1/omni-graph
claude plugin install omnigraph@omni-graph
```

Then start Claude Code and run `/omnigraph:setup`. It checks what is missing and asks before it installs, downloads or
indexes anything.

## What is inside

| Skill | What it does |
| --- | --- |
| `omnigraph` | Tells Claude when and how to call `omni brief`, `impact`, `read`, `search`, `trace` and `get`. |
| `setup` | Installs the `omni` program, downloads its models and indexes the repositories you choose. |

The plugin has no hooks, no MCP server and no scripts. If you installed the skill earlier with
`omni setup --agent claude`, delete `~/.claude/skills/omnigraph` so Claude does not load it twice.

## What it installs, downloads and stores

- **Program:** `omni-graph` 1.4.1 from this GitHub repository, with its Python packages (about 220 MB).
- **Models:** two search models from Hugging Face when `omni init` runs. A third model of about 740 MB downloads the first
  time OmniGraph compares saved notes. Each one has a fixed version and is checked by SHA-256.
- **Your data:** the index stays in `~/.omni-graph` on your computer. OmniGraph sends no code anywhere. Claude Code still
  sends what it reads, including `omni` output, to the model you use, as it does with any other command.
- **Local service:** `omni` starts a background process that listens only on `127.0.0.1`. Stop it with `omni stop`.
- **Web pages:** OmniGraph fetches a web address only when you or Claude add it with `omni ingest`, and `omni sync` checks
  those pages again.

## Remove it

```bash
claude plugin uninstall omnigraph@omni-graph
omni stop
uv tool uninstall omni-graph
```

Your index and the models stay in `~/.omni-graph` until you delete that folder.

## More

[Documentation](https://github.com/felipee1/omni-graph) ·
[Paper](https://doi.org/10.5281/zenodo.25537374) ·
[Report a problem](https://github.com/felipee1/omni-graph/issues) · MIT license
