"""Builds clean preview-and-approve organization plans with explicit rename & folder/zip rules."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional

from config import RuntimeConfig
from database.models import FileRecord, OrganizationPlanItem
from processors.file_reader import ExtractedContent
from utils.file_utils import sanitize_filename

TYPE_FOLDER_MAP: Dict[str, str] = {
    "video": "Videos",
    "image": "Images",
    "audio": "Audio",
    "code": "Code",
    "document": "Documents",
    "text": "Text_And_Data",
    "archive": "Archives",
    "binary": "Other_Files",
    "folder": "Projects",
}


class OrganizationPlanner:
    """Computes proposed destinations & suggested filenames without touching disk."""

    def build_plan(
        self,
        records: List[FileRecord],
        extracted_by_id: Optional[Dict[int, ExtractedContent]],
        destination_root: Path,
        config: Optional[RuntimeConfig] = None,
    ) -> List[OrganizationPlanItem]:
        cfg = config or RuntimeConfig()
        dest_root = Path(destination_root).expanduser().resolve()
        extracted_by_id = extracted_by_id or {}
        plan: List[OrganizationPlanItem] = []

        for rec in records:
            if rec.item_kind == "folder":
                proposed = dest_root / "Projects" / rec.original_name
                plan.append(
                    OrganizationPlanItem(
                        file_id=rec.id,
                        original_path=rec.current_path,
                        original_name=rec.original_name,
                        suggested_name=rec.original_name,
                        category="Projects",
                        proposed_destination=str(proposed),
                        file_type="folder",
                        file_size=rec.file_size,
                        confidence=rec.confidence,
                        explanation="Folder kept as-is (all nested files and structure preserved intact).",
                        content_preview=rec.content_preview,
                        cluster_label="",
                        item_kind="folder",
                        allow_rename=False,
                        selected=False,
                        keywords=json.loads(rec.keywords or "[]"),
                    )
                )
                continue

            if rec.file_type == "archive":
                proposed = dest_root / "Archives" / rec.original_name
                plan.append(
                    OrganizationPlanItem(
                        file_id=rec.id,
                        original_path=rec.current_path,
                        original_name=rec.original_name,
                        suggested_name=rec.original_name,
                        category="Archives",
                        proposed_destination=str(proposed),
                        file_type="archive",
                        file_size=rec.file_size,
                        confidence=rec.confidence,
                        explanation="Archive (.zip) kept as-is (never extracted or auto-renamed).",
                        content_preview=rec.content_preview,
                        cluster_label="",
                        item_kind="file",
                        allow_rename=False,
                        selected=False,
                        keywords=json.loads(rec.keywords or "[]"),
                    )
                )
                continue

            ext_info = extracted_by_id.get(rec.id or -1)
            stem = ext_info.suggested_stem if ext_info and ext_info.suggested_stem else Path(rec.original_name).stem
            safe_stem = sanitize_filename(stem, fallback=Path(rec.original_name).stem)
            suggested_name = f"{safe_stem}{rec.extension}" if rec.confidence >= 0.55 else rec.original_name
            allow_rename = bool(cfg.default_allow_rename and rec.file_type != "binary")
            active_name = suggested_name if allow_rename else rec.original_name

            if rec.cluster_label:
                target_dir = dest_root / "Clusters" / sanitize_filename(rec.cluster_label, "Topic_Cluster")
                explanation = f"Grouped in content cluster '{rec.cluster_label}' ({rec.analysis_source})."
            else:
                type_folder = TYPE_FOLDER_MAP.get(rec.file_type, "Other_Files")
                cat_folder = sanitize_filename(rec.category or "Other", "Other")
                target_dir = dest_root / type_folder / cat_folder
                explanation = f"Categorized as {type_folder}/{cat_folder} via {rec.analysis_source}."

            plan.append(
                OrganizationPlanItem(
                    file_id=rec.id,
                    original_path=rec.current_path,
                    original_name=rec.original_name,
                    suggested_name=suggested_name,
                    category=rec.category,
                    proposed_destination=str(target_dir / active_name),
                    file_type=rec.file_type,
                    file_size=rec.file_size,
                    confidence=rec.confidence,
                    explanation=explanation,
                    content_preview=rec.content_preview,
                    cluster_label=rec.cluster_label,
                    item_kind="file",
                    allow_rename=allow_rename,
                    selected=False,
                    keywords=json.loads(rec.keywords or "[]"),
                )
            )

        return plan
