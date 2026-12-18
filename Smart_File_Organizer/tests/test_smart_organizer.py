"""Automated tests for Smart File Organizer (SLM + CLIP + Whisper architecture)."""

from __future__ import annotations

import shutil
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path

from config import MODEL_SPECS
from core.analyzer import AnalysisPipeline
from core.executor import OperationManager
from core.organizer import OrganizationPlanner
from core.scanner import FolderScanner
from database.db_manager import DatabaseManager, pack_embedding, unpack_embedding
from models.model_manager import ModelManager


class SmartFileOrganizerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="sfo_test_"))
        self.inbox = self.tmp / "Inbox"
        self.organized = self.tmp / "Organized"
        self.inbox.mkdir(parents=True, exist_ok=True)
        self.organized.mkdir(parents=True, exist_ok=True)
        self.db = DatabaseManager(self.tmp / "test.db")
        self.mm = ModelManager(models_dir=self.tmp / "models", offline_mode=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_uses_slm_not_minilm(self) -> None:
        self.assertIn("slm", MODEL_SPECS)
        self.assertEqual(MODEL_SPECS["slm"].repo_id, "HuggingFaceTB/SmolLM2-360M-Instruct")
        self.assertNotIn("minilm", MODEL_SPECS)

    def test_embedding_pack_unpack_roundtrip(self) -> None:
        vec = [0.25, -0.5, 0.75, 0.125]
        self.db.save_embedding(
            file_id=self._insert_dummy_file(),
            model_name="HuggingFaceTB/SmolLM2-360M-Instruct",
            vector=vec,
            updated_at="2026-01-01T00:00:00+00:00",
        )
        packed = pack_embedding(vec)
        unpacked = unpack_embedding(packed)
        self.assertEqual(len(unpacked), len(vec))
        for a, b in zip(vec, unpacked):
            self.assertAlmostEqual(a, b, places=5)

    def _insert_dummy_file(self) -> int:
        p = self.inbox / "dummy.txt"
        p.write_text("dummy content", encoding="utf-8")
        files, folders = FolderScanner().scan_folders([self.inbox])
        records, _ = AnalysisPipeline(self.db, self.mm).analyze_items(files, folders)
        return int(records[0].id)

    def test_keeps_folders_and_zip_files_as_is(self) -> None:
        # Create a subfolder with internal files — must stay completely intact
        sub = self.inbox / "my_project"
        (sub / "src").mkdir(parents=True)
        (sub / "src" / "main.py").write_text("print('hello')\n", encoding="utf-8")
        (sub / "notes.txt").write_text("keep me inside my_project\n", encoding="utf-8")

        # Create a .zip file — must stay unextracted & un-renamed
        zpath = self.inbox / "course_archive.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("week1/slides.txt", "week 1 notes")

        files, folders = FolderScanner().scan_folders([self.inbox], keep_folders_as_is=True)
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].name, "course_archive.zip")
        self.assertEqual(len(folders), 1)
        self.assertEqual(folders[0].name, "my_project")

        records, extracted = AnalysisPipeline(self.db, self.mm).analyze_items(files, folders)
        plan = OrganizationPlanner().build_plan(records, extracted, self.organized, self.db.get_runtime_config())

        zip_item = next(p for p in plan if p.original_name == "course_archive.zip")
        folder_item = next(p for p in plan if p.item_kind == "folder")

        self.assertFalse(zip_item.allow_rename)
        self.assertIn("Archives/course_archive.zip", zip_item.proposed_destination.replace("\\", "/"))
        self.assertFalse(folder_item.allow_rename)
        self.assertIn("Projects/my_project", folder_item.proposed_destination.replace("\\", "/"))

        # Approve both moves
        zip_item.selected = True
        folder_item.selected = True
        report = OperationManager(self.db, self.mm).apply_plan(plan)
        self.assertEqual(report.succeeded, 2)
        self.assertTrue((self.organized / "Archives" / "course_archive.zip").is_file())
        self.assertTrue((self.organized / "Projects" / "my_project" / "src" / "main.py").is_file())

    def test_video_image_audio_code_tmt_clustering_permissions_and_undo(self) -> None:
        # Coding file
        (self.inbox / "pipeline.py").write_text(
            '"""Attendance processor."""\ndef calc_average(vals):\n    return sum(vals) / len(vals)\n',
            encoding="utf-8",
        )
        # .tmt and .txt sharing same topic -> Cluster
        (self.inbox / "draft1.tmt").write_text(
            "neural quantization compression benchmark metrics\n", encoding="utf-8"
        )
        (self.inbox / "draft2.txt").write_text(
            "neural quantization compression experiment report\n", encoding="utf-8"
        )
        # Audio WAV
        with wave.open(str(self.inbox / "meeting_notes.wav"), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(8000)
            wf.writeframes(b"\x00\x00" * 800)
        # Video header sample
        (self.inbox / "tutorial_demo.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom")
        # Unapproved stay-behind file
        (self.inbox / "keep_here.txt").write_text("do not move this file", encoding="utf-8")

        files, folders = FolderScanner().scan_folders([self.inbox])
        records, extracted = AnalysisPipeline(self.db, self.mm).analyze_items(files, folders)
        plan = OrganizationPlanner().build_plan(records, extracted, self.organized, self.db.get_runtime_config())

        # Verify clustering grouped draft1.tmt and draft2.txt
        tmt_item = next(p for p in plan if p.original_name == "draft1.tmt")
        txt_item = next(p for p in plan if p.original_name == "draft2.txt")
        self.assertTrue(tmt_item.cluster_label)
        self.assertEqual(tmt_item.cluster_label, txt_item.cluster_label)

        # Verify audio & video previews exist
        audio_item = next(p for p in plan if p.original_name == "meeting_notes.wav")
        video_item = next(p for p in plan if p.original_name == "tutorial_demo.mp4")
        self.assertIn("WAV", audio_item.content_preview)
        self.assertIn("Video", video_item.content_preview)

        # Approve pipeline.py with allow_rename=False (keeps original filename!)
        py_item = next(p for p in plan if p.original_name == "pipeline.py")
        py_item.selected = True
        py_item.allow_rename = False
        tmt_item.selected = True
        # Leave keep_here.txt unselected -> must stay in Inbox

        executor = OperationManager(self.db, self.mm)
        report = executor.apply_plan(plan)
        self.assertEqual(report.succeeded, 2)
        self.assertTrue((self.organized / "Code" / "Python" / "pipeline.py").is_file())
        self.assertTrue((self.inbox / "keep_here.txt").is_file())

        # Test local search & Undo
        hits = executor.search_files("quantization")
        self.assertGreaterEqual(len(hits), 1)
        py_op = next(op for op in self.db.get_operations() if op.old_path.endswith("pipeline.py"))
        undo_res = executor.undo_operation(int(py_op.id))
        self.assertTrue(undo_res["ok"])
        self.assertTrue((self.inbox / "pipeline.py").is_file())
