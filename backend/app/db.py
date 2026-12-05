from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from .config import DATABASE_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS concepts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  canonical_name TEXT NOT NULL UNIQUE,
  definition TEXT DEFAULT '',
  conclusion TEXT DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending_verify',
  confidence REAL DEFAULT 0.5,
  source TEXT NOT NULL DEFAULT 'manual_search',
  watched INTEGER DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS concept_aliases (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  concept_id INTEGER NOT NULL,
  alias TEXT NOT NULL,
  source TEXT DEFAULT 'manual',
  UNIQUE(concept_id, alias),
  FOREIGN KEY(concept_id) REFERENCES concepts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS concept_stocks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  concept_id INTEGER NOT NULL,
  code TEXT NOT NULL,
  name TEXT NOT NULL,
  relation TEXT NOT NULL,
  chain_layer TEXT,
  intro_json TEXT DEFAULT '',
  updated_at TEXT NOT NULL,
  UNIQUE(concept_id, code),
  FOREIGN KEY(concept_id) REFERENCES concepts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chain_nodes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  concept_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  layer TEXT NOT NULL,
  sort INTEGER DEFAULT 0,
  FOREIGN KEY(concept_id) REFERENCES concepts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS evidence (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  concept_id INTEGER NOT NULL,
  code TEXT,
  chain_node_id INTEGER,
  kind TEXT NOT NULL,
  title TEXT DEFAULT '',
  source TEXT DEFAULT '',
  url TEXT DEFAULT '',
  published_at TEXT,
  excerpt TEXT DEFAULT '',
  supports INTEGER DEFAULT 1,
  hypothesis_or_fact TEXT NOT NULL DEFAULT 'hypothesis',
  created_at TEXT NOT NULL,
  FOREIGN KEY(concept_id) REFERENCES concepts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS merge_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  from_id INTEGER NOT NULL,
  to_id INTEGER NOT NULL,
  decided_by TEXT NOT NULL,
  reason TEXT DEFAULT '',
  snapshot_json TEXT DEFAULT '',
  reverted INTEGER DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pending_merges (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  a_id INTEGER NOT NULL,
  b_id INTEGER NOT NULL,
  llm_reason TEXT DEFAULT '',
  confidence REAL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'pending',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS search_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  query TEXT NOT NULL,
  source TEXT NOT NULL,
  status TEXT NOT NULL,
  stage TEXT DEFAULT '',
  message TEXT DEFAULT '',
  progress REAL DEFAULT 0,
  progress_label TEXT DEFAULT '',
  concept_id INTEGER,
  hypothesis_json TEXT DEFAULT '',
  result_json TEXT DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ingest_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT NOT NULL,
  status TEXT NOT NULL,
  summary_json TEXT DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stock_names (
  code TEXT PRIMARY KEY,
  name TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_aliases_alias ON concept_aliases(alias);
CREATE INDEX IF NOT EXISTS idx_stocks_code ON concept_stocks(code);
CREATE INDEX IF NOT EXISTS idx_stocks_name ON concept_stocks(name);
CREATE INDEX IF NOT EXISTS idx_evidence_concept ON evidence(concept_id);
CREATE INDEX IF NOT EXISTS idx_evidence_code ON evidence(code);
CREATE INDEX IF NOT EXISTS idx_evidence_excerpt ON evidence(excerpt);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        # 深度思考进度条字段（兼容旧库）
        cols = {r[1] for r in conn.execute("PRAGMA table_info(search_runs)").fetchall()}
        if "progress" not in cols:
            conn.execute("ALTER TABLE search_runs ADD COLUMN progress REAL DEFAULT 0")
        if "progress_label" not in cols:
            conn.execute(
                "ALTER TABLE search_runs ADD COLUMN progress_label TEXT DEFAULT ''"
            )
        # 搜索时用户可见结论（广场/概念页直接展示，不另做严谨改写）
        concept_cols = {r[1] for r in conn.execute("PRAGMA table_info(concepts)").fetchall()}
        if "conclusion" not in concept_cols:
            conn.execute("ALTER TABLE concepts ADD COLUMN conclusion TEXT DEFAULT ''")
        stock_cols = {r[1] for r in conn.execute("PRAGMA table_info(concept_stocks)").fetchall()}
        if "intro_json" not in stock_cols:
            conn.execute(
                "ALTER TABLE concept_stocks ADD COLUMN intro_json TEXT DEFAULT ''"
            )
        conn.commit()


@contextmanager
def get_db() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return dict(row)


def rows_to_list(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]