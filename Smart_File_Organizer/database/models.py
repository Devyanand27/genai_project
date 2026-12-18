"""Typed dataclasses for indexed files/folders, organization plans, and undo history."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class FileRecord:
    original_path: str
    current_path: str
    original_name: str
    current_name: str
    extension: str
    file_type: str
    file_size: int
    modified_date: str
    sha256_hash: str
    category: str
    description: str
    keywords: str
    confidence: float
    analyzed_at: str
    analysis_source: str
    content_preview: str = ""
    cluster_label: str = ""
    item_kind: str = "file"  # "file" | "folder"
    id: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class OperationRecord:
    file_id: Optional[int]
    operation_type: str
    old_path: str
    new_path: str
    operation_status: str
    timestamp: str
    batch_id: str = ""
    details: str = ""
    id: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class OrganizationPlanItem:
    file_id: Optional[int]
    original_path: str
    original_name: str
    suggested_name: str
    category: str
    proposed_destination: str
    file_type: str
    file_size: int
    confidence: float
    explanation: str
    content_preview: str = ""
    cluster_label: str = ""
    item_kind: str = "file"     # "file" | "folder"
    allow_rename: bool = True   # Always False for "folder" and ".zip"/"archive"
    status: str = "pending"
    selected: bool = False      # Explicit approval required before moving
    keywords: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
