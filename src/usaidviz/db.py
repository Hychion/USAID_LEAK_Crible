"""Schéma SQLite (+ FTS5) du projet."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(
  id INTEGER PRIMARY KEY, filename TEXT UNIQUE, title TEXT, doctype TEXT,
  date TEXT, pages INTEGER, ocr_pages INTEGER, score REAL, counts TEXT
);
CREATE TABLE IF NOT EXISTS pages(
  doc_id INTEGER, page INTEGER, text TEXT, ocr INTEGER DEFAULT 0
);
CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(text, doc_id UNINDEXED, page UNINDEXED);
CREATE TABLE IF NOT EXISTS hits(
  doc_id INTEGER, category TEXT, term TEXT, page INTEGER, snippet TEXT
);
CREATE TABLE IF NOT EXISTS people(key TEXT PRIMARY KEY, name TEXT, org TEXT);
CREATE TABLE IF NOT EXISTS comm_edges(
  src TEXT, dst TEXT, kind TEXT, doc_id INTEGER
);
CREATE TABLE IF NOT EXISTS doc_orgs(doc_id INTEGER, org TEXT, n INTEGER);
CREATE TABLE IF NOT EXISTS doc_countries(doc_id INTEGER, country TEXT, n INTEGER);
CREATE TABLE IF NOT EXISTS doc_themes(doc_id INTEGER, theme TEXT, n INTEGER);
CREATE INDEX IF NOT EXISTS i_hits ON hits(doc_id);
CREATE INDEX IF NOT EXISTS i_edges ON comm_edges(src, dst);
CREATE INDEX IF NOT EXISTS i_themes ON doc_themes(theme);
"""


def connect(path: str | Path, readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    else:
        con = sqlite3.connect(path, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)
    con.commit()
