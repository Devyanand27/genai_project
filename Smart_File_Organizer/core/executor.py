"""Approved-only file/folder execution, safe non-overwriting Undo, and local SLM/keyword search."""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from database.db_manager import DatabaseManager
from database.models import FileRecord, OperationRecord, OrganizationPlanItem
from models.model_manager import ModelManager
from models.text_slm import TextSLM, extract_top_keywords
from utils.file_utils import safe_move, sanitize_filename, utc_now_iso


@dataclass
class ExecutionReport:
    batch_id: str
    attempted: int
    succeeded: int
    failed: int
    skipped: int
    operation_ids: List[int] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)


class OperationManager:
    """Applies user-approved moves/renames, keeps unapproved files untouched, and supports Undo."""

    def __init__(self, db: DatabaseManager, model_manager: Optional[ModelManager] = None) -> None:
        self.db = db
        self.model_manager = model_manager or ModelManager()

    def apply_plan(self, items: List[OrganizationPlanItem]) -> ExecutionReport:
        approved = [it for it in items if it.selected]
        skipped = len(items) - len(approved)
        batch_id = uuid.uuid4().hex[:10]
        succeeded = 0
        failed = 0
        op_ids: List[int] = []
        errors: List[str] = []

        for item in approved:
            src = Path(item.original_path)
            raw_dest = Path(item.proposed_destination)

            # Enforce keeping original name if allow_rename is False or item is folder/archive
            if item.item_kind == "folder" or item.file_type == "archive" or not item.allow_rename:
                target_name = item.original_name
            else:
                safe_stem = sanitize_filename(Path(item.suggested_name).stem, Path(item.original_name).stem)
                ext = Path(item.original_name).suffix
                target_name = f"{safe_stem}{ext}"

            dest = raw_dest.parent / target_name
            if not src.exists():
                failed += 1
                errors.append(f"Missing source: {src}")
                continue

            try:
                final_dest = safe_move(src, dest)
                op_type = (
                    "move_folder"
                    if item.item_kind == "folder"
                    else ("move" if final_dest.name == item.original_name else "move_rename")
                )
                op_id = self.db.record_operation(
                    OperationRecord(
                        file_id=item.file_id,
                        operation_type=op_type,
                        old_path=str(src),
                        new_path=str(final_dest),
                        operation_status="completed",
                        timestamp=utc_now_iso(),
                        batch_id=batch_id,
                        details=json.dumps({"item_kind": item.item_kind, "category": item.category}),
                    )
                )
                if item.file_id is not None:
                    self.db.update_file_location(item.file_id, str(final_dest), final_dest.name, item.category)
                op_ids.append(op_id)
                succeeded += 1
            except Exception as exc:
                failed += 1
                errors.append(f"{item.original_name}: {exc}")

        return ExecutionReport(
            batch_id=batch_id,
            attempted=len(approved),
            succeeded=succeeded,
            failed=failed,
            skipped=skipped,
            operation_ids=op_ids,
            errors=errors,
        )

    def undo_operation(self, op_id: int) -> Dict[str, Any]:
        op = self.db.get_operation_by_id(op_id)
        if not op:
            return {"ok": False, "message": f"Operation #{op_id} not found."}
        if op.operation_status == "undone":
            return {"ok": False, "message": f"Operation #{op_id} was already undone."}

        new_path = Path(op.new_path)
        old_path = Path(op.old_path)
        if not new_path.exists():
            return {"ok": False, "message": f"Cannot undo: moved item missing at {new_path}."}
        if old_path.exists():
            return {"ok": False, "message": f"Cannot undo safely: {old_path} already exists (no overwrite)."}

        restored = safe_move(new_path, old_path)
        self.db.mark_operation_undone(op_id)
        if op.file_id is not None:
            self.db.update_file_location(op.file_id, str(restored), restored.name, "")
        return {"ok": True, "message": f"Restored '{restored.name}' back to {restored}."}

    def search_files(self, query: str, file_type: Optional[str] = None, top_k: int = 25) -> List[Dict[str, Any]]:
        records = self.db.get_all_files(file_type=file_type if file_type and file_type != "all" else None)
        q = query.strip()
        if not q:
            return [{"file": r, "score": 1.0, "match_mode": "recent"} for r in records[:top_k]]

        query_vec: Optional[List[float]] = None
        text_slm = TextSLM(self.model_manager)
        if text_slm.is_ready():
            vecs = text_slm.encode([q])
            if vecs:
                query_vec = vecs[0]
            self.model_manager.unload()

        stored_embeddings = self.db.get_embeddings([r.id for r in records if r.id is not None])
        q_tokens = set(extract_top_keywords(q, limit=8)) | set(q.lower().split())

        hits: List[Dict[str, Any]] = []
        for rec in records:
            haystack = f"{rec.current_name} {rec.category} {rec.cluster_label} {rec.keywords} {rec.content_preview}".lower()
            kw_score = 0.0
            if q.lower() in haystack:
                kw_score += 0.65
            if q_tokens:
                matched = sum(1 for tok in q_tokens if tok in haystack)
                kw_score += 0.35 * (matched / len(q_tokens))

            sem_score = 0.0
            mode = "keyword"
            if query_vec and rec.id in stored_embeddings:
                _, doc_vec = stored_embeddings[rec.id]
                if len(doc_vec) == len(query_vec):
                    dot = sum(a * b for a, b in zip(query_vec, doc_vec))
                    na = math.sqrt(sum(a * a for a in query_vec))
                    nb = math.sqrt(sum(b * b for b in doc_vec))
                    sem_score = (dot / (na * nb)) if (na and nb) else 0.0
                    mode = "slm-embedding"

            score = max(kw_score, sem_score)
            if score >= 0.20:
                hits.append({"file": rec, "score": round(score, 3), "match_mode": mode})

        hits.sort(key=lambda h: h["score"], reverse=True)
        return hits[:top_k]
