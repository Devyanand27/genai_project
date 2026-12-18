"""JSON CLI bridge linking the React Companion Workbench directly to the Python 3.11 Smart File Organizer."""

from __future__ import annotations

import io
import json
import os
import platform
import shutil
import struct
import sys
import wave
import zipfile
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SANDBOX_ROOT = Path(os.environ.get("SFO_SANDBOX_DIR", "/tmp/sfo_web_sandbox")).resolve()
INBOX_DIR = SANDBOX_ROOT / "Inbox"
ORGANIZED_DIR = SANDBOX_ROOT / "Organized"
SANDBOX_DB = SANDBOX_ROOT / "workbench.db"

from config import MAX_MODEL_BUDGET_MB, PREFERRED_MODEL_BUDGET_MB
from core.analyzer import AnalysisPipeline
from core.executor import OperationManager
from core.organizer import OrganizationPlanner
from core.scanner import FolderScanner
from database.db_manager import DatabaseManager
from database.models import OrganizationPlanItem
from models.model_manager import ModelManager


def _create_tiny_png(path: Path) -> None:
    """Write a minimal valid 1x1 RGB PNG using Python stdlib only."""
    import zlib

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\x20\x80\xe0")
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    path.write_bytes(png)


def _create_tiny_wav(path: Path) -> None:
    """Write a valid 0.2s mono 8kHz WAV audio clip."""
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(b"\x00\x00" * 1600)


def _seed_sandbox() -> None:
    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    ORGANIZED_DIR.mkdir(parents=True, exist_ok=True)

    if any(INBOX_DIR.iterdir()) or any(ORGANIZED_DIR.iterdir()):
        return

    # 1 & 2: Two files sharing topic content -> automatic Cluster
    (INBOX_DIR / "ml_notes_draft.tmt").write_text(
        "Template: Neural Compression Notes\nTopic: neural compression, quantization, autoencoder pruning.\n",
        encoding="utf-8",
    )
    (INBOX_DIR / "neural_compression_report.txt").write_text(
        "Executive Report: Neural compression and quantization reduced model memory by 52%.\n",
        encoding="utf-8",
    )

    # 3: Coding file (.py)
    (INBOX_DIR / "data_pipeline.py").write_text(
        '"""Clean CSV records and aggregate student attendance metrics."""\n\n'
        "def compute_attendance_rate(rows):\n"
        "    return sum(r['present'] for r in rows) / max(1, len(rows))\n",
        encoding="utf-8",
    )

    # 4: Real .zip file (must stay completely as-is!)
    with zipfile.ZipFile(INBOX_DIR / "project_bundle.zip", "w") as zf:
        zf.writestr("notes.txt", "Archived class reference notes.")
        zf.writestr("config.json", '{"version": 1}')

    # 5, 6, 7: Image, Audio, Video samples
    _create_tiny_png(INBOX_DIR / "mountain_landscape.png")
    _create_tiny_wav(INBOX_DIR / "meeting_standup.wav")
    (INBOX_DIR / "lecture_recording.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom")

    # 8: Intact subfolder (must move whole into Projects/my_react_app or stay untouched as-is!)
    proj = INBOX_DIR / "my_react_app"
    (proj / "src").mkdir(parents=True, exist_ok=True)
    (proj / "package.json").write_text('{"name": "my-react-app", "private": true}\n', encoding="utf-8")
    (proj / "src" / "App.tsx").write_text("export default function App() { return null; }\n", encoding="utf-8")
    (proj / "README.md").write_text("# My React App\nKeep this folder structure intact.\n", encoding="utf-8")


def _list_entries(folder: Path) -> List[str]:
    if not folder.exists():
        return []
    out: List[str] = []
    for p in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
        if p.is_dir():
            count = sum(1 for _ in p.rglob("*") if _.is_file())
            out.append(f"{p.name}/ ({count} files kept as-is)")
        else:
            out.append(p.name)
    return out


def _list_organized_files(folder: Path) -> List[str]:
    if not folder.exists():
        return []
    out: List[str] = []
    for p in sorted(folder.rglob("*")):
        rel = str(p.relative_to(folder)).replace("\\", "/")
        if p.is_dir() and p.parent == folder / "Projects":
            count = sum(1 for _ in p.rglob("*") if _.is_file())
            out.append(f"{rel}/ ({count} files intact)")
        elif p.is_file() and (folder / "Projects") not in p.parents:
            out.append(rel)
    return out


def _build_state(db: DatabaseManager) -> Dict[str, Any]:
    scanner = FolderScanner()
    planner = OrganizationPlanner()
    mm = ModelManager()

    # Build current plan from items still in Inbox
    all_records = db.get_all_files()
    inbox_records = [r for r in all_records if Path(r.current_path).parent == INBOX_DIR and Path(r.current_path).exists()]
    plan = planner.build_plan(inbox_records, None, ORGANIZED_DIR, db.get_runtime_config())

    # Exact SHA-256 duplicates across indexed files
    by_hash: Dict[str, List[Dict[str, Any]]] = {}
    for rec in all_records:
        if rec.item_kind == "file" and Path(rec.current_path).exists():
            by_hash.setdefault(rec.sha256_hash, []).append(rec.to_dict())
    duplicates = [
        {"duplicate_type": "Exact SHA-256", "similarity_label": "100% identical bytes", "files": grp}
        for grp in by_hash.values()
        if len(grp) > 1
    ]

    stats = db.get_stats()
    return {
        "stats": {
            "total_files": stats["total_files"],
            "organized_files": stats["organized_files"],
            "pending_suggestions": len(plan),
            "exact_duplicate_groups": len(duplicates),
        },
        "inbox_path": str(INBOX_DIR),
        "organized_path": str(ORGANIZED_DIR),
        "inbox_files": _list_entries(INBOX_DIR),
        "organized_files": _list_organized_files(ORGANIZED_DIR),
        "files": [r.to_dict() for r in all_records],
        "plan": [p.to_dict() for p in plan],
        "duplicates": duplicates,
        "operations": [op.to_dict() for op in db.get_operations(limit=40)],
        "models": mm.get_status(),
        "system": {
            "os_name": platform.system(),
            "python_version": platform.python_version(),
            "cpu_count": os.cpu_count() or 4,
            "max_model_budget_mb": MAX_MODEL_BUDGET_MB,
            "preferred_model_budget_mb": PREFERRED_MODEL_BUDGET_MB,
        },
    }


def main() -> int:
    _seed_sandbox()
    db = DatabaseManager(SANDBOX_DB)
    raw = sys.stdin.read().strip()
    payload = json.loads(raw) if raw else {"action": "state"}
    action = payload.get("action", "state")

    if action == "reset":
        shutil.rmtree(SANDBOX_ROOT, ignore_errors=True)
        _seed_sandbox()
        db = DatabaseManager(SANDBOX_DB)
        print(json.dumps({"ok": True, "state": _build_state(db)}))
        return 0

    if action == "add_file":
        filename = Path(str(payload.get("filename", "sample.txt"))).name
        content = str(payload.get("content", ""))
        (INBOX_DIR / filename).write_text(content, encoding="utf-8")
        print(json.dumps({"ok": True, "added": filename, "state": _build_state(db)}))
        return 0

    if action == "scan":
        scanner = FolderScanner()
        analyzer = AnalysisPipeline(db)
        planner = OrganizationPlanner()
        files, folders = scanner.scan_folders([INBOX_DIR], keep_folders_as_is=True)
        records, extracted = analyzer.analyze_items(files, folders)
        # Keep plan up to date inside state
        _ = planner.build_plan(records, extracted, ORGANIZED_DIR, db.get_runtime_config())
        print(
            json.dumps(
                {
                    "ok": True,
                    "scanned": len(files) + len(folders),
                    "files_count": len(files),
                    "folders_count": len(folders),
                    "state": _build_state(db),
                }
            )
        )
        return 0

    if action == "apply":
        raw_items = payload.get("items", [])
        plan_items = [
            OrganizationPlanItem(
                file_id=it.get("file_id"),
                original_path=it["original_path"],
                original_name=it["original_name"],
                suggested_name=it.get("suggested_name", it["original_name"]),
                category=it.get("category", "Other"),
                proposed_destination=it["proposed_destination"],
                file_type=it.get("file_type", "text"),
                file_size=int(it.get("file_size", 0)),
                confidence=float(it.get("confidence", 0.5)),
                explanation=it.get("explanation", ""),
                content_preview=it.get("content_preview", ""),
                cluster_label=it.get("cluster_label", ""),
                item_kind=it.get("item_kind", "file"),
                allow_rename=bool(it.get("allow_rename", True)),
                selected=bool(it.get("selected", False)),
                keywords=list(it.get("keywords", [])),
            )
            for it in raw_items
        ]
        executor = OperationManager(db)
        report = executor.apply_plan(plan_items)
        print(
            json.dumps(
                {
                    "ok": report.failed == 0,
                    "report": {
                        "batch_id": report.batch_id,
                        "succeeded": report.succeeded,
                        "failed": report.failed,
                        "skipped": report.skipped,
                        "errors": report.errors,
                    },
                    "state": _build_state(db),
                }
            )
        )
        return 0

    if action == "undo":
        op_id = int(payload.get("op_id", 0))
        executor = OperationManager(db)
        res = executor.undo_operation(op_id)
        print(json.dumps({"ok": res["ok"], "message": res["message"], "state": _build_state(db)}))
        return 0

    if action == "search":
        executor = OperationManager(db)
        results = executor.search_files(
            str(payload.get("query", "")),
            payload.get("file_type"),
        )
        formatted = [
            {"file": h["file"].to_dict(), "score": h["score"], "match_mode": h["match_mode"]}
            for h in results
        ]
        print(json.dumps({"ok": True, "results": formatted}))
        return 0

    print(json.dumps({"ok": True, "state": _build_state(db)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
