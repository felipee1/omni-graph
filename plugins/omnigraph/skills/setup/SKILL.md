---
name: setup
description: Installs and prepares the omni program that the omnigraph skill needs, then indexes the user's repositories. Use when the omni command is not found, when omni reports that no model or index exists, or when the user asks to set up OmniGraph.
---

# Set up OmniGraph

Check first, change only what is missing, and ask the user before each step that installs, downloads or indexes.

1. Run `omni --version`. If it prints a version, go to step 3.
2. If `omni` is missing, check `uv --version`. If `uv` is missing too, send the user to https://docs.astral.sh/uv/ and stop. Otherwise tell the user this installs OmniGraph 1.4.1 from GitHub (about 220 MB with its Python packages) and, once they agree, run:
   `uv tool install --python 3.12 "omni-graph[langs] @ git+https://github.com/felipee1/omni-graph@v1.4.1"`
   If `omni` is still not found, tell the user to run `uv tool update-shell` and restart the terminal.
3. Tell the user that `omni init` downloads two search models from Hugging Face into `~/.omni-graph/models`, and that a third one of about 740 MB downloads later, the first time OmniGraph compares saved notes. Once they agree, run `omni init`. It skips models that are already there. If it ends with a network error, report that Hugging Face could not be reached and stop.
4. Ask which repositories to index and what to call the environment, then run `omni add <path> [<path> ...] --env <name>`. Do not guess paths outside the current workspace.
5. Check the result with `omni brief "what does this project do" --intent edit` from an indexed repository, and report what it returns.

Do not run `omni setup --agent claude`: this plugin already provides the same skill.
