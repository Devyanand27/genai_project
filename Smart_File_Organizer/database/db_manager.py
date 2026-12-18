"""SQLite persistence layer (WAL mode) for Smart File Organizer."""

from __future__ import annotations

import json
import sqlite3
import struct
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from config import DB_PATH, DEFAULT_SETTINGS, RuntimeConfig, ensure_runtime_directories
from database.models import FileRecord, OperationRecord


def pack_embedding(vector: List[float]) -> bytes:
    return struct.pack(f"<{len(vector)}f", *vector)


def unpack_embedding(blob: bytes) -> List[float]:
    if not blob:
        return []
    count = len(blob) // 4
    return list(struct.unpack(f"<{count}f", blob[: count * 4]))


class DatabaseManager:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        ensure_runtime_directories()
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    original_path TEXT NOT NULL,
                    current_path TEXT NOT NULL UNIQUE,
                    original_name TEXT NOT NULL,
                    current_name TEXT NOT NULL,
                    extension TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    file_size INTEGER NOT NULL,
                    modified_date TEXT NOT NULL,
                    sha256_hash TEXT NOT NULL,
                    category TEXT NOT NULL,
                    description TEXT NOT NULL,
                    keywords TEXT NOT NULL,
                    confidence REAL NOT NULL DEFAULT 0.0,
                    analyzed_at TEXT NOT NULL,
                    analysis_source TEXT NOT NULL,
                    content_preview TEXT NOT NULL DEFAULT '',
                    cluster_label TEXT NOT NULL DEFAULT '',
                    item_kind TEXT NOT NULL DEFAULT 'file'
                );

                CREATE TABLE IF NOT EXISTS operations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_id INTEGER,
                    operation_type TEXT NOT NULL,
                    old_path TEXT NOT NULL,
                    new_path TEXT NOT NULL,
                    operation_status TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    batch_id TEXT NOT NULL DEFAULT '',
                    details TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS embeddings (
                    file_id INTEGER PRIMARY KEY,
                    model_name TEXT NOT NULL,
                    dim INTEGER NOT NULL,
                    vector BLOB NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (file_id) REFERENCES files(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            for k, v in DEFAULT_SETTINGS.items():
                conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))

    def upsert_file(self, record: FileRecord) -> int:
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT id FROM files WHERE current_path = ? OR original_path = ?",
                (record.current_path, record.original_path),
            ).fetchone()
            if existing:
                file_id = int(existing["id"])
                conn.execute(
                    """
                    UPDATE files SET
                        original_path = ?, current_path = ?, original_name = ?, current_name = ?,
                        extension = ?, file_type = ?, file_size = ?, modified_date = ?,
                        sha256_hash = ?, category = ?, description = ?, keywords = ?,
                        confidence = ?, analyzed_at = ?, analysis_source = ?,
                        content_preview = ?, cluster_label = ?, item_kind = ?
                    WHERE id = ?
                    """,
                    (
                        record.original_path, record.current_path, record.original_name, record.current_name,
                        record.extension, record.file_type, record.file_size, record.modified_date,
                        record.sha256_hash, record.category, record.description, record.keywords,
                        record.confidence, record.analyzed_at, record.analysis_source,
                        record.content_preview, record.cluster_label, record.item_kind, file_id,
                    ),
                )
                return file_id

            cur = conn.execute(
                """
                INSERT INTO files (
                    original_path, current_path, original_name, current_name,
                    extension, file_type, file_size, modified_date,
                    sha256_hash, category, description, keywords,
                    confidence, analyzed_at, analysis_source,
                    content_preview, cluster_label, item_kind
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.original_path, record.current_path, record.original_name, record.current_name,
                    record.extension, record.file_type, record.file_size, record.modified_date,
                    record.sha256_hash, record.category, record.description, record.keywords,
                    record.confidence, record.analyzed_at, record.analysis_source,
                    record.content_preview, record.cluster_label, record.item_kind,
                ),
            )
            return int(cur.lastrowid)

    @staticmethod
    def _row_to_file(row: sqlite3.Row) -> FileRecord:
        return FileRecord(
            id=int(row["id"]),
            original_path=row["original_path"],
            current_path=row["current_path"],
            original_name=row["original_name"],
            current_name=row["current_name"],
            extension=row["extension"],
            file_type=row["file_type"],
            file_size=int(row["file_size"]),
            modified_date=row["modified_date"],
            sha256_hash=row["sha256_hash"],
            category=row["category"],
            description=row["description"],
            keywords=row["keywords"],
            confidence=float(row["confidence"]),
            analyzed_at=row["analyzed_at"],
            analysis_source=row["analysis_source"],
            content_preview=row["content_preview"],
            cluster_label=row["cluster_label"],
            item_kind=row["item_kind"],
        )

    def get_all_files(self, file_type: Optional[str] = None) -> List[FileRecord]:
        with self._lock, self._connect() as conn:
            if file_type:
                rows = conn.execute(
                    "SELECT * FROM files WHERE file_type = ? ORDER BY analyzed_at DESC, id DESC",
                    (file_type,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM files ORDER BY analyzed_at DESC, id DESC").fetchall()
            return [self._row_to_file(r) for r in rows]

    def update_file_location(self, file_id: int, new_path: str, new_name: str, category: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE files SET current_path = ?, current_name = ?, category = ? WHERE id = ?",
                (new_path, new_name, category, file_id),
            )

    def update_cluster_labels(self, labels_by_id: Dict[int, str]) -> None:
        with self._lock, self._connect() as conn:
            for fid, label in labels_by_id.items():
                conn.execute("UPDATE files SET cluster_label = ? WHERE id = ?", (label, fid))

    def save_embedding(self, file_id: int, model_name: str, vector: List[float], updated_at: str) -> None:
        if not vector:
            return
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO embeddings (file_id, model_name, dim, vector, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(file_id) DO UPDATE SET
                    model_name = excluded.model_name,
                    dim = excluded.dim,
                    vector = excluded.vector,
                    updated_at = excluded.updated_at
                """,
                (file_id, model_name, len(vector), pack_embedding(vector), updated_at),
            )

    def get_embeddings(self, file_ids: Optional[List[int]] = None) -> Dict[int, Tuple[str, List[float]]]:
        with self._lock, self._connect() as conn:
            if file_ids:
                placeholders = ",".join("?" for _ in file_ids)
                rows = conn.execute(
                    f"SELECT file_id, model_name, vector FROM embeddings WHERE file_id IN ({placeholders})",
                    file_ids,
                ).fetchall()
            else:
                rows = conn.execute("SELECT file_id, model_name, vector FROM embeddings").fetchall()
            return {int(r["file_id"]): (r["model_name"], unpack_embedding(r["vector"])) for r in rows}

    def record_operation(self, op: OperationRecord) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO operations (file_id, operation_type, old_path, new_path, operation_status, timestamp, batch_id, details)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (op.file_id, op.operation_type, op.old_path, op.new_path, op.operation_status, op.timestamp, op.batch_id, op.details),
            )
            return int(cur.lastrowid)

    def get_operations(self, limit: int = 100) -> List[OperationRecord]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM operations ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [
                OperationRecord(
                    id=int(r["id"]),
                    file_id=int(r["file_id"]) if r["file_id"] is not None else None,
                    operation_type=r["operation_type"],
                    old_path=r["old_path"],
                    new_path=r["new_path"],
                    operation_status=r["operation_status"],
                    timestamp=r["timestamp"],
                    batch_id=r["batch_id"],
                    details=r["details"],
                )
                for r in rows
            ]

    def get_operation_by_id(self, op_id: int) -> Optional[OperationRecord]:
        with self._lock, self._connect() as conn:
            r = conn.execute("SELECT * FROM operations WHERE id = ?", (op_id,)).fetchone()
            if not r:
                return None
            return OperationRecord(
                id=int(r["id"]),
                file_id=int(r["file_id"]) if r["file_id"] is not None else None,
                operation_type=r["operation_type"],
                old_path=r["old_path"],
                new_path=r["new_path"],
                operation_status=r["operation_status"],
                timestamp=r["timestamp"],
                batch_id=r["batch_id"],
                details=r["details"],
            )

    def mark_operation_undone(self, op_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE operations SET operation_status = 'undone' WHERE id = ?", (op_id,))

    def get_settings(self) -> Dict[str, str]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
            merged = dict(DEFAULT_SETTINGS)
            for r in rows:
                merged[r["key"]] = r["value"]
            return merged

    def get_runtime_config(self) -> RuntimeConfig:
        return RuntimeConfig.from_settings_dict(self.get_settings())

    def set_setting(self, key: str, value: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def get_stats(self) -> Dict[str, int]:
        with self._lock, self._connect() as conn:
            total_files = int(conn.execute("SELECT COUNT(*) FROM files").fetchone()[0])
            organized_files = int(
                conn.execute("SELECT COUNT(*) FROM files WHERE current_path != original_path").fetchone()[0]
            )
            completed_ops = int(
                conn.execute("SELECT COUNT(*) FROM operations WHERE operation_status = 'completed'").fetchone()[0]
            )
            return {
                "total_files": total_files,
                "organized_files": organized_files,
                "completed_operations": completed_ops,
            }
