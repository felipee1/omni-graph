# Team sharing

OmniGraph keeps one SQLite file per environment on each developer's machine. This page covers how a team shares that
work: snapshots for onboarding, knowledge packs, rules and skills in Git, and promotion to global rules.

## Onboard a newcomer with a snapshot

The person (or CI job) with an up-to-date environment exports it:

```bash
omni export --env work --out work.omni.db
```

The newcomer clones the repositories, runs `omni init` once with the same profile, and imports:

```bash
omni stop                                                    # the daemon must not hold the database
omni import work.omni.db --env work --repos-root ~/code      # each project maps to ~/code/<project name>
omni import work.omni.db --env work --map billing-worker=D:/src/billing --force   # explicit locations
omni sync --env work                                         # picks up anything that changed since the export
```

What `omni import` does:

1. Refuses to replace an existing environment unless `--force` is given.
2. Checks that the snapshot's embedding profile and model match the local `config.toml`; a mismatch is a clear
   `profile_mismatch` error, because vectors from another model cannot be searched.
3. Copies the snapshot to `~/.omni-graph/envs/<env>/omni.db`.
4. Points each project at its local clone, in both `registry.json` and the database, on any OS.
5. Leaves projects that are not cloned yet in the graph: they still answer `omni_brief`, `omni_impact` and
   `omni_search`; reading their source with `omni_read_symbol` returns `not_found` until they are cloned and synced.
6. Runs `omni doctor` and prints the projects remapped, the projects not cloned, the node and claim counts, and the
   next step.

The first `omni sync` after an import skips every file whose content is unchanged, so it takes about a second instead
of a full re-index.

## Share knowledge only

To share what the team has learned without the code index:

```bash
omni export --env work --knowledge-only --out work-knowledge.jsonl
omni import work-knowledge.jsonl --env work        # on a machine where `work` already has repositories registered
```

The pack holds the active claims (statement, subtype, when/do/avoid/why, anchors). Import sends each one through the
normal write path, so duplicates become `NOOP` or `ENHANCE` and contradictions are skipped and counted instead of
overwriting anything.

## Rules and skills in Git

Team rules and playbooks are plain Markdown inside each repository and travel with the code:

- `.omni/rules/*.md`: rules. A rule file is active as soon as it is committed and appears under "Mandatory rules" in
  briefs for edits it governs.
- `.omni/skills/*.md`: skills (playbooks). Briefs show a one-line manifest; `omni_get` returns the full text.

Rules that apply to every repository go in the global sources folder (`~/.omni-graph/global/sources/`), which a team
can keep in its own Git repository.

## Promote learned knowledge

When a learned claim proves itself, promote it to a global rule file:

```bash
omni promote <claim id or key> --env work
```

This writes a Markdown file into `global/sources/` (with the original ID in its front matter); after the next sync the
original claim is superseded by the file and aliased to it, so it appears once.

## Nightly CI snapshot

A scheduled job can keep a fresh snapshot for the team:

```bash
omni add ./orders-api ./billing-worker ./storefront --env work   # first run only
omni sync --env work
omni export --env work --out artifacts/work.omni.db
```

Publish the file as a build artifact; newcomers import it with `--repos-root`.

## Privacy

- `omni export` removes the per-developer logs: `retrievals` and `retrieval_items` (every query and what was shown)
  and `jobs` (the personal review queue), then compacts the file with `VACUUM` so deleted rows do not linger in free
  pages.
- It keeps what the team needs: projects, files, nodes and revisions, chunks, vectors, the full-text index, edges and
  their evidence, aliases, link candidates, contract mentions, consolidation batches (for rollback provenance) and
  feedback verdicts (they carry the team's trust evidence, including session IDs and notes).
- Nothing leaves the machine unless you copy the file: OmniGraph makes no network calls except the one-time model
  download in `omni init`.
