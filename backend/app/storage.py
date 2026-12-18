"""Persistent SQLite + JSON file storage for Research Assistant.

Stores:
  - SQLite database (`papers.db`) containing paper metadata, references, and
    pre-generated annotations JSON.
  - Per-paper standalone JSON annotation files (`annotations/{paper_id}.json`)
    tagged with the article source (`url:...`, `upload:...`, `sample:...`).
  - Cached PDF files (`pdfs/{paper_id}.pdf`) so stored papers can be selected
    from the library menu or force-reparsed at any time.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _default_data_dir() -> Path:
    env_dir = os.environ.get("PAPER_READER_DATA_DIR")
    if env_dir:
        return Path(env_dir)
    # Default: backend/data/
    return Path(__file__).resolve().parent.parent / "data"


class PaperStorage:
    """SQLite + JSON file store for scientific papers and their annotations."""

    def __init__(self, data_dir: Path | str | None = None) -> None:
        self.data_dir = Path(data_dir) if data_dir else _default_data_dir()
        self.pdfs_dir = self.data_dir / "pdfs"
        self.annotations_dir = self.data_dir / "annotations"
        self.db_path = self.data_dir / "papers.db"

        self.pdfs_dir.mkdir(parents=True, exist_ok=True)
        self.annotations_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS papers (
                    paper_id TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    num_pages INTEGER NOT NULL,
                    content_hash TEXT NOT NULL,
                    pdf_path TEXT NOT NULL,
                    annotations_path TEXT NOT NULL,
                    annotations_json TEXT NOT NULL,
                    variable_count INTEGER NOT NULL DEFAULT 0,
                    function_count INTEGER NOT NULL DEFAULT 0,
                    equation_count INTEGER NOT NULL DEFAULT 0,
                    reference_count INTEGER NOT NULL DEFAULT 0,
                    notes_json TEXT NOT NULL DEFAULT '{"notes": []}',
                    reading_state_json TEXT NOT NULL DEFAULT '{}',
                    version TEXT NOT NULL DEFAULT '0.15.0',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            # Lightweight migrations for existing databases
            cols = {
                r["name"]
                for r in conn.execute("PRAGMA table_info(papers)").fetchall()
            }
            if "notes_json" not in cols:
                conn.execute(
                    """ALTER TABLE papers ADD COLUMN notes_json TEXT NOT NULL DEFAULT '{"notes": []}'"""
                )
            if "reference_count" not in cols:
                conn.execute(
                    "ALTER TABLE papers ADD COLUMN reference_count INTEGER NOT NULL DEFAULT 0"
                )
            if "reading_state_json" not in cols:
                conn.execute(
                    """ALTER TABLE papers ADD COLUMN reading_state_json TEXT NOT NULL DEFAULT '{}'"""
                )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_papers_source ON papers(source)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_papers_hash ON papers(content_hash)"
            )

    @staticmethod
    def compute_hash(pdf_bytes: bytes) -> str:
        return hashlib.sha256(pdf_bytes).hexdigest()

    @staticmethod
    def compute_paper_id(content_hash: str) -> str:
        return content_hash[:12]

    def _row_to_summary(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "paper_id": row["paper_id"],
            "source": row["source"],
            "source_type": row["source_type"],
            "title": row["title"],
            "num_pages": row["num_pages"],
            "variable_count": row["variable_count"],
            "function_count": row["function_count"],
            "equation_count": row["equation_count"],
            "reference_count": row["reference_count"] if "reference_count" in row.keys() else 0,
            "version": row["version"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def _row_to_payload(self, row: sqlite3.Row, cached: bool = True) -> dict[str, Any]:
        # Prefer reading the standalone JSON file if present; fall back to SQLite column
        ann_path = Path(row["annotations_path"])
        if ann_path.is_file():
            ann = json.loads(ann_path.read_text(encoding="utf-8"))
        else:
            ann = json.loads(row["annotations_json"])

        try:
            reading_state = json.loads(
                row["reading_state_json"]
                if "reading_state_json" in row.keys() and row["reading_state_json"]
                else "{}"
            )
            if not isinstance(reading_state, dict):
                reading_state = {}
        except Exception:
            reading_state = {}

        return {
            "paper_id": row["paper_id"],
            "version": ann.get("version", row["version"]),
            "source": row["source"],
            "source_type": row["source_type"],
            "title": row["title"],
            "num_pages": row["num_pages"],
            "pages": ann.get("pages", []),
            "definitions": ann.get("definitions", {}),
            "equations": ann.get("equations", {}),
            "sections": ann.get("sections", []),
            "references": ann.get("references", {}),
            "variable_count": row["variable_count"],
            "function_count": row["function_count"],
            "equation_count": row["equation_count"],
            "reference_count": len(ann.get("references", {})) if isinstance(ann.get("references"), dict) else (row["reference_count"] if "reference_count" in row.keys() else 0),
            "reading_state": reading_state,
            "pdf_url": f"/api/papers/{row['paper_id']}/pdf",
            "cached": cached,
            "updated_at": row["updated_at"],
        }

    def list_papers(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM papers ORDER BY updated_at DESC"
            ).fetchall()
        return [self._row_to_summary(r) for r in rows]

    def get_by_id(self, paper_id: str, cached: bool = True) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM papers WHERE paper_id = ?", (paper_id,)
            ).fetchone()
        if not row:
            return None
        return self._row_to_payload(row, cached=cached)

    def get_by_source(self, source: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM papers WHERE source = ? ORDER BY updated_at DESC LIMIT 1",
                (source,),
            ).fetchone()
        if not row:
            return None
        return self._row_to_payload(row, cached=True)

    def get_by_hash(self, content_hash: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM papers WHERE content_hash = ? ORDER BY updated_at DESC LIMIT 1",
                (content_hash,),
            ).fetchone()
        if not row:
            return None
        return self._row_to_payload(row, cached=True)

    def get_pdf_bytes(self, paper_id: str) -> bytes | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT pdf_path FROM papers WHERE paper_id = ?", (paper_id,)
            ).fetchone()
        if not row:
            return None
        pdf_path = Path(row["pdf_path"])
        if not pdf_path.is_file():
            return None
        return pdf_path.read_bytes()

    def get_record_meta(self, paper_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM papers WHERE paper_id = ?", (paper_id,)
            ).fetchone()
        return dict(row) if row else None

    def get_annotations_json_str(self, paper_id: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT annotations_path, annotations_json FROM papers WHERE paper_id = ?",
                (paper_id,),
            ).fetchone()
        if not row:
            return None
        ann_path = Path(row["annotations_path"])
        if ann_path.is_file():
            return ann_path.read_text(encoding="utf-8")
        return row["annotations_json"]

    def save_paper(
        self,
        *,
        pdf_bytes: bytes,
        source: str,
        source_type: str,
        title: str,
        num_pages: int,
        pages: list[dict[str, Any]],
        definitions: dict[str, Any],
        equations: dict[str, Any],
        sections: list[dict[str, Any]],
        references: dict[str, Any],
        variable_count: int,
        function_count: int,
        equation_count: int,
        reference_count: int,
        version: str,
    ) -> dict[str, Any]:
        content_hash = self.compute_hash(pdf_bytes)
        paper_id = self.compute_paper_id(content_hash)
        now = _utc_now_iso()

        existing = self.get_record_meta(paper_id)
        created_at = existing["created_at"] if existing else now

        pdf_path = self.pdfs_dir / f"{paper_id}.pdf"
        if not pdf_path.is_file():
            pdf_path.write_bytes(pdf_bytes)

        annotations_doc = {
            "version": version,
            "paper_id": paper_id,
            "source": source,
            "source_type": source_type,
            "title": title,
            "num_pages": num_pages,
            "content_hash": content_hash,
            "created_at": created_at,
            "updated_at": now,
            "definitions": definitions,
            "equations": equations,
            "sections": sections,
            "references": references,
            "pages": pages,
        }
        annotations_str = json.dumps(annotations_doc, ensure_ascii=False, indent=2)
        annotations_path = self.annotations_dir / f"{paper_id}.json"
        annotations_path.write_text(annotations_str, encoding="utf-8")

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO papers (
                    paper_id, source, source_type, title, num_pages, content_hash,
                    pdf_path, annotations_path, annotations_json,
                    variable_count, function_count, equation_count, reference_count,
                    version, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(paper_id) DO UPDATE SET
                    source = excluded.source,
                    source_type = excluded.source_type,
                    title = excluded.title,
                    num_pages = excluded.num_pages,
                    pdf_path = excluded.pdf_path,
                    annotations_path = excluded.annotations_path,
                    annotations_json = excluded.annotations_json,
                    variable_count = excluded.variable_count,
                    function_count = excluded.function_count,
                    equation_count = excluded.equation_count,
                    reference_count = excluded.reference_count,
                    version = excluded.version,
                    updated_at = excluded.updated_at
                """,
                (
                    paper_id,
                    source,
                    source_type,
                    title,
                    num_pages,
                    content_hash,
                    str(pdf_path),
                    str(annotations_path),
                    annotations_str,
                    variable_count,
                    function_count,
                    equation_count,
                    reference_count,
                    version,
                    created_at,
                    now,
                ),
            )

        existing_reading_state: dict[str, Any] = {}
        if existing and existing.get("reading_state_json"):
            try:
                parsed_rs = json.loads(existing["reading_state_json"])
                if isinstance(parsed_rs, dict):
                    existing_reading_state = parsed_rs
            except Exception:
                existing_reading_state = {}

        return {
            "paper_id": paper_id,
            "version": version,
            "source": source,
            "source_type": source_type,
            "title": title,
            "num_pages": num_pages,
            "pages": pages,
            "definitions": definitions,
            "equations": equations,
            "sections": sections,
            "references": references,
            "variable_count": variable_count,
            "function_count": function_count,
            "equation_count": equation_count,
            "reference_count": reference_count,
            "reading_state": existing_reading_state,
            "pdf_url": f"/api/papers/{paper_id}/pdf",
            "cached": False,
            "updated_at": now,
        }

    def import_annotations(
        self,
        paper_id: str,
        imported_data: dict[str, Any],
        version: str,
    ) -> dict[str, Any] | None:
        """Merge/replace stored annotations JSON (definitions, equations, optional pages)
        for an existing paper in both the JSON file and SQLite."""
        existing = self.get_record_meta(paper_id)
        if not existing:
            return None

        current_ann = json.loads(self.get_annotations_json_str(paper_id) or "{}")
        definitions = imported_data.get("definitions", current_ann.get("definitions", {}))
        equations = imported_data.get("equations", current_ann.get("equations", {}))
        pages = imported_data.get("pages") or current_ann.get("pages", [])
        title = imported_data.get("title") or existing["title"]

        if not isinstance(definitions, dict) or not isinstance(equations, dict):
            raise ValueError("Imported JSON must contain 'definitions' and 'equations' objects.")

        function_syms = {
            sym
            for sym, entries in definitions.items()
            if isinstance(entries, list) and any(isinstance(e, dict) and e.get("kind") == "function" for e in entries)
        }
        variable_syms = set(definitions.keys()) - function_syms
        var_count = len(variable_syms)
        func_count = len(function_syms)
        eq_count = len(equations)
        now = _utc_now_iso()

        updated_doc = {
            "version": imported_data.get("version", version),
            "paper_id": paper_id,
            "source": imported_data.get("source") or existing["source"],
            "source_type": existing["source_type"],
            "title": title,
            "num_pages": existing["num_pages"],
            "content_hash": existing["content_hash"],
            "created_at": existing["created_at"],
            "updated_at": now,
            "definitions": definitions,
            "equations": equations,
            "pages": pages,
        }
        annotations_str = json.dumps(updated_doc, ensure_ascii=False, indent=2)
        annotations_path = Path(existing["annotations_path"])
        annotations_path.parent.mkdir(parents=True, exist_ok=True)
        annotations_path.write_text(annotations_str, encoding="utf-8")

        with self._connect() as conn:
            conn.execute(
                """
                UPDATE papers
                SET title = ?,
                    annotations_json = ?,
                    variable_count = ?,
                    function_count = ?,
                    equation_count = ?,
                    updated_at = ?
                WHERE paper_id = ?
                """,
                (title, annotations_str, var_count, func_count, eq_count, now, paper_id),
            )

        return self.get_by_id(paper_id, cached=False)

    def rename_paper(self, paper_id: str, new_title: str) -> dict[str, Any] | None:
        """Update the label/title used to reference a stored paper in SQLite and JSON."""
        cleaned = new_title.strip()
        if not cleaned:
            raise ValueError("Paper label cannot be empty.")
        if len(cleaned) > 220:
            raise ValueError("Paper label must be 220 characters or fewer.")

        existing = self.get_record_meta(paper_id)
        if not existing:
            return None

        now = _utc_now_iso()
        current_ann = json.loads(self.get_annotations_json_str(paper_id) or "{}")
        current_ann["title"] = cleaned
        current_ann["updated_at"] = now
        annotations_str = json.dumps(current_ann, ensure_ascii=False, indent=2)

        annotations_path = Path(existing["annotations_path"])
        annotations_path.parent.mkdir(parents=True, exist_ok=True)
        annotations_path.write_text(annotations_str, encoding="utf-8")

        with self._connect() as conn:
            conn.execute(
                """
                UPDATE papers
                SET title = ?,
                    annotations_json = ?,
                    updated_at = ?
                WHERE paper_id = ?
                """,
                (cleaned, annotations_str, now, paper_id),
            )

        return self.get_by_id(paper_id, cached=True)

    def get_notes(self, paper_id: str) -> dict[str, Any] | None:
        """Return the paper's notes JSON object stored in SQLite."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT paper_id, title, source, notes_json FROM papers WHERE paper_id = ?",
                (paper_id,),
            ).fetchone()
        if not row:
            return None
        try:
            parsed = json.loads(row["notes_json"] or '{"notes": []}')
        except Exception:
            parsed = {"notes": []}
        notes_list = parsed.get("notes", []) if isinstance(parsed, dict) else []
        if not isinstance(notes_list, list):
            notes_list = []
        return {
            "paper_id": row["paper_id"],
            "title": row["title"],
            "source": row["source"],
            "notes": notes_list,
        }

    def save_notes(self, paper_id: str, notes: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Persist the full notes list as a JSON object in SQLite."""
        existing = self.get_record_meta(paper_id)
        if not existing:
            return None

        cleaned_notes: list[dict[str, Any]] = []
        now = _utc_now_iso()
        for item in notes:
            if not isinstance(item, dict):
                continue
            content = str(item.get("content", "")).strip()
            if not content:
                continue
            cleaned_notes.append(
                {
                    "id": str(item.get("id") or f"note-{len(cleaned_notes) + 1}"),
                    "content": content,
                    "section_id": item.get("section_id") or None,
                    "section_title": item.get("section_title") or None,
                    "section_page": item.get("section_page"),
                    "section_token_index": item.get("section_token_index"),
                    "selected_text": (
                        str(item.get("selected_text")).strip() or None
                        if item.get("selected_text") is not None
                        else None
                    ),
                    "selected_page": item.get("selected_page"),
                    "selected_token_index": item.get("selected_token_index"),
                    "created_at": str(item.get("created_at") or now),
                    "updated_at": str(item.get("updated_at") or now),
                }
            )

        notes_doc = {
            "paper_id": paper_id,
            "title": existing["title"],
            "source": existing["source"],
            "updated_at": now,
            "notes": cleaned_notes,
        }
        notes_str = json.dumps(notes_doc, ensure_ascii=False, indent=2)

        with self._connect() as conn:
            conn.execute(
                "UPDATE papers SET notes_json = ?, updated_at = ? WHERE paper_id = ?",
                (notes_str, now, paper_id),
            )

        return notes_doc

    def save_reading_state(
        self,
        paper_id: str,
        *,
        scroll_top: float,
        scroll_left: float,
        scroll_ratio: float | None = None,
    ) -> dict[str, Any] | None:
        """Persist the last main-frame scroll position for a paper in SQLite."""
        existing = self.get_record_meta(paper_id)
        if not existing:
            return None

        state: dict[str, Any] = {
            "scroll_top": max(0.0, float(scroll_top)),
            "scroll_left": max(0.0, float(scroll_left)),
        }
        if scroll_ratio is not None:
            state["scroll_ratio"] = max(0.0, min(1.0, float(scroll_ratio)))
        state["updated_at"] = _utc_now_iso()

        with self._connect() as conn:
            conn.execute(
                "UPDATE papers SET reading_state_json = ? WHERE paper_id = ?",
                (json.dumps(state), paper_id),
            )
        return state
