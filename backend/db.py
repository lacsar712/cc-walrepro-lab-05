# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS db_instance(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  inst_code TEXT NOT NULL,
  engine_name TEXT NOT NULL,
  page_bytes REAL NOT NULL,
  wal_dir TEXT NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS wal_segment(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  seg_no TEXT NOT NULL,
  inst_code TEXT NOT NULL,
  start_lsn REAL NOT NULL,
  byte_len REAL NOT NULL,
  fixture_path TEXT,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS wal_checkpoint(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ckpt_no TEXT NOT NULL,
  seg_no TEXT NOT NULL,
  redo_lsn REAL NOT NULL,
  fuzzy_flag TEXT NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS torn_page(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  torn_no TEXT NOT NULL,
  seg_no TEXT NOT NULL,
  page_no REAL NOT NULL,
  half_gap REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS crash_replay(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  replay_no TEXT NOT NULL,
  ckpt_no TEXT NOT NULL,
  applied REAL NOT NULL,
  skipped REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS replay_verify(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  verify_no TEXT NOT NULL,
  replay_no TEXT NOT NULL,
  expect_lsn REAL NOT NULL,
  got_lsn REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS wal_promote(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  promo_no TEXT NOT NULL,
  verify_no TEXT NOT NULL,
  signer TEXT NOT NULL,
  seal TEXT NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password TEXT NOT NULL,
  role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  table_name TEXT,
  row_id INTEGER,
  action TEXT,
  detail TEXT,
  actor TEXT,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS gap_slot(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  gap_no TEXT NOT NULL,
  gap_key TEXT NOT NULL UNIQUE,
  scope TEXT,
  seg_no TEXT,
  prev_lsn INTEGER NOT NULL,
  missing_lsn INTEGER NOT NULL,
  missing_count INTEGER NOT NULL DEFAULT 1,
  next_lsn INTEGER NOT NULL,
  missing_lsns TEXT,
  status TEXT NOT NULL,
  reason TEXT,
  fingerprint TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  filled_at TEXT
);
CREATE TABLE IF NOT EXISTS gap_edge(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  gap_key TEXT NOT NULL,
  surface TEXT NOT NULL,
  ref_no TEXT,
  state TEXT NOT NULL,
  deny_count INTEGER NOT NULL DEFAULT 0,
  last_detail TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  UNIQUE(gap_key, surface)
);
CREATE TABLE IF NOT EXISTS gap_event(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  gap_key TEXT NOT NULL,
  surface TEXT NOT NULL,
  action TEXT NOT NULL,
  result TEXT,
  ref_no TEXT,
  detail TEXT,
  actor TEXT,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS gap_claim(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  claim_key TEXT NOT NULL UNIQUE,
  gap_key TEXT,
  replay_no TEXT,
  actor TEXT,
  created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_gap_event_key ON gap_event(gap_key);
CREATE INDEX IF NOT EXISTS idx_gap_edge_key ON gap_edge(gap_key);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def data_dir() -> Path:
    return Path(os.environ.get("WALREPRO_DATA") or "/data")


def connect() -> sqlite3.Connection:
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(folder / "walrepro.sqlite3", timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def ensure_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        conn.commit()


def audit(table: str, row_id: int, action: str, detail: str, actor: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)",
            (table, row_id, action, detail, actor, now_iso()),
        )
        conn.commit()
