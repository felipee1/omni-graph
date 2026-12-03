PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value INTEGER NOT NULL) STRICT;

CREATE TABLE IF NOT EXISTS node_kinds (name TEXT PRIMARY KEY) STRICT;

CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, root_path TEXT NOT NULL UNIQUE,
  remote_url TEXT, package_names TEXT NOT NULL DEFAULT '[]', created_at INTEGER NOT NULL) STRICT;

CREATE TABLE IF NOT EXISTS extraction_units (
  id TEXT PRIMARY KEY,
  project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
  locator TEXT NOT NULL, role TEXT NOT NULL,
  content_hash TEXT NOT NULL, extractor_version TEXT NOT NULL,
  size INTEGER, mtime INTEGER, state TEXT NOT NULL DEFAULT 'active',
  refs TEXT NOT NULL DEFAULT '{}',
  refreshed_at INTEGER NOT NULL, expires_at INTEGER) STRICT;
CREATE UNIQUE INDEX IF NOT EXISTS uq_units_scope_locator ON extraction_units(COALESCE(project_id, ''), locator);

CREATE TABLE IF NOT EXISTS node_revisions (
  id TEXT PRIMARY KEY,
  node_id TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
  version INTEGER NOT NULL, content_hash TEXT NOT NULL, ast_hash TEXT, span TEXT,
  body TEXT NOT NULL, fields TEXT NOT NULL DEFAULT '{}', derived_from TEXT NOT NULL DEFAULT '[]',
  batch_id TEXT REFERENCES batches(id),
  created_at INTEGER NOT NULL, UNIQUE(node_id, version)) STRICT;

CREATE TABLE IF NOT EXISTS nodes (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL REFERENCES node_kinds(name),
  canonical_key TEXT NOT NULL UNIQUE,
  project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
  unit_id TEXT REFERENCES extraction_units(id) ON DELETE CASCADE,
  parent_id TEXT REFERENCES nodes(id) ON DELETE CASCADE,
  origin_id TEXT, title TEXT NOT NULL, subtype TEXT NOT NULL DEFAULT '',
  current_rev TEXT REFERENCES node_revisions(id) DEFERRABLE INITIALLY DEFERRED,
  state TEXT NOT NULL DEFAULT 'active',
  superseded_by TEXT REFERENCES nodes(id) ON DELETE SET NULL,
  trust_a REAL NOT NULL, trust_b REAL NOT NULL, trust_updated_at INTEGER NOT NULL,
  searchable INTEGER NOT NULL DEFAULT 1,
  created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, deleted_at INTEGER) STRICT;
CREATE INDEX IF NOT EXISTS ix_nodes_unit ON nodes(unit_id);
CREATE INDEX IF NOT EXISTS ix_nodes_project ON nodes(project_id);
CREATE INDEX IF NOT EXISTS ix_nodes_current_rev ON nodes(current_rev);
CREATE INDEX IF NOT EXISTS ix_nodes_kind_state ON nodes(kind, state);
CREATE INDEX IF NOT EXISTS ix_nodes_title ON nodes(title);
CREATE INDEX IF NOT EXISTS ix_nodes_symbol_table ON nodes(kind, state, project_id, subtype, canonical_key);

CREATE TABLE IF NOT EXISTS chunks (
  rid INTEGER PRIMARY KEY,
  id TEXT NOT NULL UNIQUE,
  revision_id TEXT NOT NULL REFERENCES node_revisions(id) ON DELETE CASCADE,
  ordinal INTEGER NOT NULL, text TEXT NOT NULL, text_split TEXT NOT NULL,
  token_count INTEGER NOT NULL) STRICT;
CREATE INDEX IF NOT EXISTS ix_chunks_revision ON chunks(revision_id);

CREATE TABLE IF NOT EXISTS chunk_vectors (
  chunk_rid INTEGER NOT NULL REFERENCES chunks(rid) ON DELETE CASCADE,
  model_id TEXT NOT NULL, dim INTEGER NOT NULL, vec BLOB NOT NULL,
  PRIMARY KEY(chunk_rid, model_id)) STRICT;

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
  canonical_key, title, tags, text, text_split,
  tokenize="unicode61 tokenchars '_./:-'");

CREATE TABLE IF NOT EXISTS predicates (
  name TEXT PRIMARY KEY, domain TEXT NOT NULL, range TEXT NOT NULL,
  directed INTEGER NOT NULL, symmetric INTEGER NOT NULL, acyclic INTEGER NOT NULL,
  inverse_label TEXT NOT NULL, weights TEXT NOT NULL, producers TEXT NOT NULL) STRICT;

CREATE TABLE IF NOT EXISTS edges (
  id TEXT PRIMARY KEY,
  src TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
  dst TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
  predicate TEXT NOT NULL REFERENCES predicates(name),
  state TEXT NOT NULL DEFAULT 'active',
  trust_a REAL NOT NULL, trust_b REAL NOT NULL, confidence REAL NOT NULL,
  explanation TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
  UNIQUE(src, dst, predicate)) STRICT;
CREATE INDEX IF NOT EXISTS ix_edges_src ON edges(src, predicate, state);
CREATE INDEX IF NOT EXISTS ix_edges_dst ON edges(dst, predicate, state);
CREATE INDEX IF NOT EXISTS ix_edges_predicate_state ON edges(predicate, state);

CREATE TABLE IF NOT EXISTS edge_evidence (
  id TEXT PRIMARY KEY,
  edge_id TEXT NOT NULL REFERENCES edges(id) ON DELETE CASCADE,
  unit_id TEXT REFERENCES extraction_units(id) ON DELETE CASCADE,
  method TEXT NOT NULL, producer TEXT NOT NULL, producer_version TEXT NOT NULL,
  anchor_rev TEXT, detail TEXT NOT NULL DEFAULT '{}', created_at INTEGER NOT NULL) STRICT;
CREATE INDEX IF NOT EXISTS ix_evidence_edge ON edge_evidence(edge_id);
CREATE INDEX IF NOT EXISTS ix_evidence_unit ON edge_evidence(unit_id);
CREATE INDEX IF NOT EXISTS ix_evidence_producer_unit ON edge_evidence(producer, unit_id);

CREATE TABLE IF NOT EXISTS unit_mentions (unit_id TEXT PRIMARY KEY REFERENCES extraction_units(id) ON DELETE CASCADE,
  unit_hash TEXT NOT NULL, values_hash TEXT NOT NULL, mentions TEXT NOT NULL, keys_read TEXT NOT NULL) STRICT;

CREATE TABLE IF NOT EXISTS aliases (old_id TEXT PRIMARY KEY, new_id TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE) STRICT;
CREATE TABLE IF NOT EXISTS link_candidates (
  src TEXT NOT NULL, dst TEXT NOT NULL, predicate TEXT NOT NULL, p REAL NOT NULL,
  features TEXT NOT NULL DEFAULT '{}', state TEXT NOT NULL DEFAULT 'open',
  unit_id TEXT REFERENCES extraction_units(id) ON DELETE CASCADE,
  PRIMARY KEY(src, dst, predicate)) STRICT;

CREATE TABLE IF NOT EXISTS retrievals (id TEXT PRIMARY KEY, session_id TEXT NOT NULL, query TEXT NOT NULL,
  intent TEXT NOT NULL, model_id TEXT NOT NULL, created_at INTEGER NOT NULL) STRICT;
CREATE TABLE IF NOT EXISTS retrieval_items (retrieval_id TEXT REFERENCES retrievals(id) ON DELETE CASCADE,
  item_id TEXT, item_type TEXT, rank INTEGER, features TEXT, shown INTEGER, PRIMARY KEY(retrieval_id, item_id)) STRICT;
CREATE TABLE IF NOT EXISTS feedback (id TEXT PRIMARY KEY, retrieval_id TEXT REFERENCES retrievals(id) ON DELETE SET NULL,
  target_id TEXT NOT NULL, target_type TEXT NOT NULL, session_id TEXT NOT NULL,
  verdict TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL) STRICT;
CREATE INDEX IF NOT EXISTS ix_feedback_target ON feedback(target_id, verdict);

CREATE TABLE IF NOT EXISTS batches (id TEXT PRIMARY KEY, kind TEXT NOT NULL, state TEXT NOT NULL,
  ops TEXT NOT NULL DEFAULT '[]', gate_report TEXT NOT NULL DEFAULT '{}',
  created_at INTEGER NOT NULL, applied_at INTEGER) STRICT;
CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL, state TEXT NOT NULL,
  lease_until INTEGER, attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT, created_at INTEGER NOT NULL) STRICT;
CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at INTEGER NOT NULL) STRICT;
