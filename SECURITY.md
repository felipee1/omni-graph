# Security

## Model

OmniGraph runs on your machine and keeps your code there.

- **No outbound data.** Indexing, embeddings, reranking and NLI run locally with ONNX Runtime. The only network access
  is `omni init` downloading the models from Hugging Face at pinned revisions, each verified by SHA-256.
- **Local daemon.** The daemon listens on `127.0.0.1` only, on a random port, and every request must carry a random
  token stored in `daemon.json` in your OmniGraph home.
- **Read-only SQL.** `omni sql` opens the database read-only, sets `query_only`, and installs an SQLite authorizer that
  allows only `SELECT`, reads and functions; writes, attaches and pragmas are refused.
- **Environment isolation.** Each environment is a separate SQLite file; no tool reads across environments.
- **Exports.** `omni export` removes query logs and the personal review queue and compacts the file before you share
  it. Learned knowledge, code, and feedback verdicts are included, so treat an export like the source code it
  describes ([docs/TEAM_SHARING.md](docs/TEAM_SHARING.md)).
- **What an agent can do.** MCP tools read the graph and write knowledge claims; they never edit your code. Two
  tools write Markdown skill files: `omni_write_skill` creates or, with `overwrite=true`, replaces one
  `.omni/skills/<slug>.md` (the slug is validated, so it cannot leave that folder; a replaced file is kept under
  `.omni-graph/archive/`), and an approved skill consolidation
  rewrites the files it merges, which `omni rollback` restores byte-identically.

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's private reporting: the repository's **Security** tab, then
**Report a vulnerability** (https://github.com/<your-username>/omni-graph/security/advisories/new). Include the
version, the steps to reproduce and the impact. You should get an answer within a week.

## Supported versions

Security fixes are released for the latest minor version.
