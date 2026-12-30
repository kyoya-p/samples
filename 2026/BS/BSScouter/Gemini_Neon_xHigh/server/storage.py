"""SQLite persistence for human Pass/Fail judgments and self-learned visual card index."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import DATA_DIR


class ScouterStorage:
    def __init__(self, db_path: Optional[Path] = None):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path or (DATA_DIR / "scouter.db")
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS judgments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at REAL NOT NULL,
                    verdict TEXT NOT NULL CHECK (verdict IN ('pass', 'fail')),
                    comment TEXT NOT NULL DEFAULT '',
                    frame_id TEXT,
                    model_id TEXT,
                    detected_count INTEGER DEFAULT 0,
                    recognized_cards_json TEXT DEFAULT '[]',
                    expected_cards_json TEXT DEFAULT '[]',
                    reviewer TEXT DEFAULT 'human'
                );
                CREATE TABLE IF NOT EXISTS visual_index (
                    card_no TEXT PRIMARY KEY,
                    card_name TEXT DEFAULT '',
                    updated_at REAL NOT NULL,
                    source TEXT DEFAULT 'ocr_learn',
                    confidence REAL DEFAULT 0.0,
                    hsv_hist BLOB NOT NULL,
                    lab_grid BLOB NOT NULL,
                    dhash TEXT NOT NULL,
                    orb_desc BLOB
                );
                """
            )

    # --- Human Pass/Fail Acceptance Judgments ---

    def add_judgment(
        self,
        verdict: str,
        comment: str,
        frame_id: Optional[str],
        model_id: Optional[str],
        detected_count: int,
        recognized_cards: List[str],
        expected_cards: Optional[List[str]] = None,
        reviewer: str = "human",
    ) -> Dict[str, Any]:
        ts = time.time()
        exp = expected_cards or []
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO judgments
                    (created_at, verdict, comment, frame_id, model_id, detected_count,
                     recognized_cards_json, expected_cards_json, reviewer)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ts,
                    verdict,
                    comment,
                    frame_id,
                    model_id,
                    detected_count,
                    json.dumps(recognized_cards, ensure_ascii=False),
                    json.dumps(exp, ensure_ascii=False),
                    reviewer,
                ),
            )
            jid = cur.lastrowid
        return {
            "id": jid,
            "created_at": ts,
            "verdict": verdict,
            "comment": comment,
            "frame_id": frame_id,
            "model_id": model_id,
            "detected_count": detected_count,
            "recognized_cards": recognized_cards,
            "expected_cards": exp,
            "reviewer": reviewer,
        }

    def list_judgments(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM judgments ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        out = []
        for r in rows:
            out.append(
                {
                    "id": r["id"],
                    "created_at": r["created_at"],
                    "verdict": r["verdict"],
                    "comment": r["comment"],
                    "frame_id": r["frame_id"],
                    "model_id": r["model_id"],
                    "detected_count": r["detected_count"],
                    "recognized_cards": json.loads(r["recognized_cards_json"] or "[]"),
                    "expected_cards": json.loads(r["expected_cards_json"] or "[]"),
                    "reviewer": r["reviewer"],
                }
            )
        return out

    # --- Visual Card Reference Index ---

    def upsert_visual_entry(
        self,
        card_no: str,
        card_name: str,
        source: str,
        confidence: float,
        hsv_hist: bytes,
        lab_grid: bytes,
        dhash: int,
        orb_desc: Optional[bytes],
    ) -> None:
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO visual_index
                    (card_no, card_name, updated_at, source, confidence, hsv_hist, lab_grid, dhash, orb_desc)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(card_no) DO UPDATE SET
                    card_name = CASE WHEN excluded.card_name != '' THEN excluded.card_name ELSE visual_index.card_name END,
                    updated_at = excluded.updated_at,
                    source = excluded.source,
                    confidence = MAX(visual_index.confidence, excluded.confidence),
                    hsv_hist = excluded.hsv_hist,
                    lab_grid = excluded.lab_grid,
                    dhash = excluded.dhash,
                    orb_desc = excluded.orb_desc
                """,
                (card_no, card_name, now, source, confidence, hsv_hist, lab_grid, f"{int(dhash) & 0xFFFFFFFFFFFFFFFF:016x}", orb_desc),
            )

    def load_visual_entries(self) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM visual_index ORDER BY updated_at DESC").fetchall()
        return [dict(r) for r in rows]

    def clear_visual_index(self) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM visual_index")
            return cur.rowcount
