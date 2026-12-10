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
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def data_dir() -> Path:
    return Path(os.environ.get("WALREPRO_DATA") or "/data")


def connect() -> sqlite3.Connection:
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(folder / "walrepro.sqlite3")
    conn.row_factory = sqlite3.Row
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
