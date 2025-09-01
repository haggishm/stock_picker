from __future__ import annotations

"""
SQLite-backed persistence for runs, proposals, picks, and a watchlist.

Designed to be simple and file-local, no external DB required.
"""

import json
import sqlite3
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Iterable

from .agents import Proposal
from .manager import Decision


class Memory:
    """Tiny data-access layer around a SQLite database file."""
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def init(self) -> None:
        """Create tables if missing and run lightweight migrations."""
        with self._conn() as c:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS picks (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  picked_at TEXT NOT NULL,
                  ticker TEXT NOT NULL,
                  company TEXT NOT NULL,
                  rationale TEXT NOT NULL,
                  confidence INTEGER NOT NULL,
                  sources_json TEXT NOT NULL,
                  price REAL,
                  currency TEXT
                );
                CREATE TABLE IF NOT EXISTS proposals (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  run_id INTEGER NOT NULL,
                  agent_name TEXT NOT NULL,
                  ticker TEXT NOT NULL,
                  company TEXT,
                  rationale TEXT NOT NULL,
                  confidence INTEGER NOT NULL,
                  sources_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runs (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  started_at TEXT NOT NULL,
                  completed_at TEXT,
                  decision_json TEXT
                );
                CREATE TABLE IF NOT EXISTS watchlist (
                  ticker TEXT PRIMARY KEY,
                  added_at TEXT NOT NULL,
                  notes TEXT,
                  last_checked_at TEXT,
                  last_status TEXT
                );
                """
            )
            # Migrate existing picks table to add price/currency if missing
            try:
                cols = [r["name"] for r in c.execute("PRAGMA table_info(picks)").fetchall()]
                if "price" not in cols:
                    c.execute("ALTER TABLE picks ADD COLUMN price REAL")
                if "currency" not in cols:
                    c.execute("ALTER TABLE picks ADD COLUMN currency TEXT")
            except Exception:
                pass

    def record_run(self, started_at: datetime, decision: Decision | None = None) -> int:
        """Insert a run row and return its id."""
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO runs (started_at, completed_at, decision_json) VALUES (?, ?, ?)",
                (
                    started_at.isoformat(timespec="seconds"),
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    json.dumps(asdict(decision)) if decision else None,
                ),
            )
            return int(cur.lastrowid)

    def record_proposal(self, run_id: int, proposal: Proposal) -> int:
        """Insert an agent proposal associated with a run."""
        with self._conn() as c:
            cur = c.execute(
                """
                INSERT INTO proposals (run_id, agent_name, ticker, company, rationale, confidence, sources_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    proposal.agent_name,
                    proposal.ticker,
                    proposal.company,
                    proposal.rationale,
                    int(proposal.confidence),
                    json.dumps(proposal.sources),
                ),
            )
            return int(cur.lastrowid)

    def record_pick(self, decision: Decision) -> int:
        """Insert the final pick with optional price/currency."""
        with self._conn() as c:
            cur = c.execute(
                """
                INSERT INTO picks (picked_at, ticker, company, rationale, confidence, sources_json, price, currency)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    decision.ticker,
                    decision.company,
                    decision.rationale,
                    int(decision.confidence),
                    json.dumps(decision.sources),
                    float(decision.price) if decision.price is not None else None,
                    decision.currency,
                ),
            )
            return int(cur.lastrowid)

    def list_picks(self, limit: int = 20) -> list[dict[str, Any]]:
        """Return recent picks (newest first)."""
        with self._conn() as c:
            rows = c.execute(
                "SELECT picked_at, ticker, company, confidence, price, currency FROM picks ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def add_to_watchlist(self, ticker: str, notes: str = "") -> None:
        """Upsert a watchlist entry by ticker."""
        with self._conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO watchlist (ticker, added_at, notes) VALUES (?, ?, ?)",
                (ticker.upper(), datetime.utcnow().isoformat(timespec="seconds"), notes),
            )

    def remove_from_watchlist(self, ticker: str) -> None:
        """Remove a watchlist entry by ticker."""
        with self._conn() as c:
            c.execute("DELETE FROM watchlist WHERE ticker = ?", (ticker.upper(),))

    def list_watchlist(self) -> list[dict[str, Any]]:
        """Return all watchlist rows sorted by ticker."""
        with self._conn() as c:
            rows = c.execute(
                "SELECT ticker, added_at, notes, last_checked_at, last_status FROM watchlist ORDER BY ticker"
            ).fetchall()
            return [dict(r) for r in rows]

    def update_watchlist_status(self, ticker: str, status: str) -> None:
        """Update last_checked_at and last_status for a watchlist ticker."""
        with self._conn() as c:
            c.execute(
                "UPDATE watchlist SET last_checked_at = ?, last_status = ? WHERE ticker = ?",
                (datetime.now(timezone.utc).isoformat(timespec="seconds"), status, ticker.upper()),
            )
