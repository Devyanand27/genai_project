"""Unified multi-format content extractor & classifier.

Supports:
- Coding files (.py, .js, .ts, .html, .css, .sql, .c, .cpp, .java, etc.)
- Text, templates & structured data (.tmt, .txt, .md, .json, .csv, .yaml, .log)
- Documents (.pdf, .docx, .pptx, .xlsx)
- Images (.jpg, .png, .bmp, .webp, ...) via Pillow + CLIP ViT-B/32
- Video (.mp4, .mov, .mkv, .avi, .webm) via OpenCV frame sampling + CLIP ViT-B/32
- Audio (.wav, .mp3, .m4a, .flac, .ogg) via wave/metadata + Faster-Whisper Tiny
- Archives (.zip, .tar, .tgz) — reads entry list for preview ONLY, keeps file as-is
"""

from __future__ import annotations

import ast
import json
import re
import struct
import tarfile
import wave
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from config import RuntimeConfig, VIDEO_CATEGORIES
from models.audio_transcriber import AudioTranscriber
from models.image_classifier import ImageClassifier
from models.text_slm import TextSLM, extract_top_keywords
from utils.file_utils import sanitize_filename


@dataclass
class ExtractedContent:
    file_type: str
    category: str
    keywords: List[str] = field(default_factory=list)
    description: str = ""
    content_preview: str = ""
    suggested_stem: str = ""
    confidence: float = 0.0
    analysis_source: str = ""
    allow_rename_default: bool = True
    embedding_text: str = ""


def _read_png_or_bmp_size(path: Path) -> Optional[str]:
    try:
        with path.open("rb") as fh:
            head = fh.read(32)
        if head.startswith(b"\x89PNG\r\n\x1a\n") and len(head) >= 24:
            w, h = struct.unpack(">II", head[16:24])
            return f"PNG {w}x{h}px"
        if head.startswith(b"BM") and len(head) >= 26:
            w, h = struct.unpack("<ii", head[18:26])
            return f"BMP {abs(w)}x{abs(h)}px"
        if head.startswith(b"GIF8") and len(head) >= 10:
            w, h = struct.unpack("<HH", head[6:10])
            return f"GIF {w}x{h}px"
    except OSError:
        pass
    return None


class FileContentReader:
    """Reads actual file contents across every supported modality."""

    def __init__(
        self,
        text_slm: TextSLM,
        image_classifier: ImageClassifier,
        audio_transcriber: AudioTranscriber,
        runtime_config: Optional[RuntimeConfig] = None,
    ) -> None:
        self.text_slm = text_slm
        self.image_classifier = image_classifier
        self.audio_transcriber = audio_transcriber
        self.config = runtime_config or RuntimeConfig()

    def read(self, path: Path, file_type: str) -> ExtractedContent:
        if file_type == "archive":
            return self._read_archive(path)
        if file_type == "code":
            return self._read_code(path)
        if file_type == "text":
            return self._read_text(path)
        if file_type == "document":
            return self._read_document(path)
        if file_type == "image":
            return self._read_image(path)
        if file_type == "video":
            return self._read_video(path)
        if file_type == "audio":
            return self._read_audio(path)
        return self._read_binary(path)

    # ------------------------------------------------------------------
    # Archives (.zip, .tar, ...) — KEEP AS-IS
    # ------------------------------------------------------------------
    def _read_archive(self, path: Path) -> ExtractedContent:
        ext = path.suffix.lower()
        names: List[str] = []
        try:
            if ext == ".zip" and zipfile.is_zipfile(path):
                with zipfile.ZipFile(path, "r") as zf:
                    names = zf.namelist()[:15]
            elif ext in (".tar", ".tgz", ".gz", ".bz2", ".xz"):
                with tarfile.open(path, "r:*") as tf:
                    names = tf.getnames()[:15]
        except Exception:
            names = []

        listing = ", ".join(names[:8]) if names else "Archive header detected"
        preview = f"Archive ({ext or 'archive'}) kept as-is — {len(names)} shown entries: {listing}"
        return ExtractedContent(
            file_type="archive",
            category="Archives",
            keywords=extract_top_keywords(f"{path.stem} {listing}", limit=5),
            description=f"Archive kept intact ({len(names)} entries inspected for preview only).",
            content_preview=preview[:500],
            suggested_stem=path.stem,
            confidence=0.95,
            analysis_source="archive-toc-as-is",
            allow_rename_default=False,
            embedding_text="",
        )

    # ------------------------------------------------------------------
    # Coding Files (.py, .js, .ts, .html, .sql, ...)
    # ------------------------------------------------------------------
    def _read_code(self, path: Path) -> ExtractedContent:
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")[:8000]
        except OSError:
            raw = ""

        ext = path.suffix.lower()
        symbols: List[str] = []
        docstring = ""
        if ext in (".py", ".pyw"):
            try:
                tree = ast.parse(raw)
                docstring = (ast.get_docstring(tree) or "").strip()
                for node in tree.body:
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        symbols.append(node.name)
            except SyntaxError:
                pass
        else:
            symbols = re.findall(r"(?:function|class|interface|def|CREATE TABLE)\s+([A-Za-z0-9_]+)", raw)[:8]

        summary_text = "\n".join(p for p in [docstring, f"Symbols: {', '.join(symbols[:8])}" if symbols else "", raw[:1200]] if p)
        cat, keywords, stem, conf, src = self.text_slm.classify_and_name(
            summary_text, "code", path.stem, ext_hint=ext
        )
        preview_lines = [line.strip() for line in raw.splitlines() if line.strip()][:8]
        preview = "\n".join(preview_lines)[:500]
        if symbols:
            preview = f"Symbols: {', '.join(symbols[:6])}\n{preview}"[:500]

        return ExtractedContent(
            file_type="code",
            category=cat,
            keywords=keywords,
            description=f"{cat} source file ({len(raw.splitlines())} lines).",
            content_preview=preview,
            suggested_stem=stem,
            confidence=conf,
            analysis_source=src,
            allow_rename_default=self.config.default_allow_rename,
            embedding_text=f"{cat} {' '.join(keywords)} {docstring} {' '.join(symbols)} {raw[:800]}",
        )

    # ------------------------------------------------------------------
    # Text, Templates & Data (.tmt, .txt, .md, .json, .csv, .yaml, .log)
    # ------------------------------------------------------------------
    def _read_text(self, path: Path) -> ExtractedContent:
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")[:8000]
        except OSError:
            raw = ""

        ext = path.suffix.lower()
        snippet = raw
        if ext == ".json":
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    snippet = f"JSON keys: {', '.join(list(parsed.keys())[:10])}\n{raw[:1000]}"
            except Exception:
                pass

        cat, keywords, stem, conf, src = self.text_slm.classify_and_name(
            snippet, "text", path.stem, ext_hint=ext
        )
        preview = "\n".join(line.rstrip() for line in raw.splitlines() if line.strip())[:500]
        return ExtractedContent(
            file_type="text",
            category=cat,
            keywords=keywords,
            description=f"Text/data file ({cat}) read for SLM topic analysis.",
            content_preview=preview or f"Empty text file ({path.name})",
            suggested_stem=stem,
            confidence=conf,
            analysis_source=src,
            allow_rename_default=self.config.default_allow_rename,
            embedding_text=f"{cat} {' '.join(keywords)} {raw[:1000]}",
        )

    # ------------------------------------------------------------------
    # Office & PDF Documents (.pdf, .docx, .pptx, .xlsx)
    # ------------------------------------------------------------------
    def _read_document(self, path: Path) -> ExtractedContent:
        ext = path.suffix.lower()
        text = ""
        try:
            if ext == ".pdf":
                import fitz
                with fitz.open(str(path)) as doc:
                    text = "\n".join(page.get_text("text") for page in doc[:5])
            elif ext == ".docx":
                from docx import Document
                doc = Document(str(path))
                text = "\n".join(p.text for p in doc.paragraphs[:60] if p.text.strip())
            elif ext == ".pptx":
                from pptx import Presentation
                prs = Presentation(str(path))
                parts = []
                for slide in list(prs.slides)[:10]:
                    for shape in slide.shapes:
                        if getattr(shape, "has_text_frame", False):
                            parts.append(shape.text_frame.text)
                text = "\n".join(parts)
            elif ext == ".xlsx":
                import openpyxl
                wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
                rows = []
                for sheet in wb.sheetnames[:3]:
                    ws = wb[sheet]
                    for r in ws.iter_rows(max_row=20, values_only=True):
                        vals = [str(c) for c in r if c is not None]
                        if vals:
                            rows.append(" | ".join(vals))
                wb.close()
                text = "\n".join(rows)
            else:
                text = path.read_text(encoding="utf-8", errors="replace")[:6000]
        except Exception:
            text = ""

        if not text.strip():
            # Last resort readable ASCII strings from file bytes (e.g. minimal sample PDF)
            try:
                raw_bytes = path.read_bytes()[:4096]
                ascii_runs = re.findall(rb"[A-Za-z0-9 ,.:;_-]{6,}", raw_bytes)
                text = " ".join(chunk.decode("ascii", errors="ignore") for chunk in ascii_runs[:20])
            except OSError:
                text = ""

        cat, keywords, stem, conf, src = self.text_slm.classify_and_name(
            text or path.stem, "document", path.stem, ext_hint=ext
        )
        preview = "\n".join(line.strip() for line in text.splitlines() if line.strip())[:500]
        return ExtractedContent(
            file_type="document",
            category=cat,
            keywords=keywords,
            description=f"Document ({ext}) classified under {cat}.",
            content_preview=preview or f"Document file {path.name} ({ext})",
            suggested_stem=stem,
            confidence=conf,
            analysis_source=src,
            allow_rename_default=self.config.default_allow_rename,
            embedding_text=f"{cat} {' '.join(keywords)} {text[:1000]}",
        )

    # ------------------------------------------------------------------
    # Images (.jpg, .png, .bmp, .webp, ...) via CLIP
    # ------------------------------------------------------------------
    def _read_image(self, path: Path) -> ExtractedContent:
        meta_info = _read_png_or_bmp_size(path) or f"Image ({path.suffix.lower()})"
        cat = "Other"
        conf = 0.55
        src = "image-metadata-fallback"
        top_labels: List[str] = []

        try:
            from PIL import Image
            with Image.open(path) as img:
                rgb = img.convert("RGB")
                meta_info = f"{img.format or 'Image'} {img.width}x{img.height}px"
                cat, conf, src, top_labels = self.image_classifier.classify_pil_images([rgb])
        except Exception:
            pass

        if cat == "Other":
            lower = path.stem.lower()
            for clue, mapped in (
                ("screenshot", "Screenshots"), ("receipt", "Receipts"),
                ("mountain", "Mountains"), ("dog", "Animals"), ("cat", "Animals"),
                ("food", "Food"), ("doc", "Documents"), ("scan", "Documents"),
            ):
                if clue in lower:
                    cat = mapped
                    conf = 0.68
                    break

        keywords = extract_top_keywords(f"{cat} {path.stem} {' '.join(top_labels)}", limit=5)
        stem = sanitize_filename(f"{cat.lower()}_{path.stem}" if cat != "Other" else path.stem)
        preview = f"{meta_info} | Visual category: {cat}" + (f" | Top matches: {', '.join(top_labels)}" if top_labels else "")
        return ExtractedContent(
            file_type="image",
            category=cat,
            keywords=keywords,
            description=preview,
            content_preview=preview,
            suggested_stem=stem,
            confidence=conf,
            analysis_source=src,
            allow_rename_default=self.config.default_allow_rename,
            embedding_text=f"image {cat} {' '.join(keywords)} {meta_info}",
        )

    # ------------------------------------------------------------------
    # Video (.mp4, .mov, .mkv, .avi, .webm) via sparse frame sampling + CLIP
    # ------------------------------------------------------------------
    def _read_video(self, path: Path) -> ExtractedContent:
        info = f"Video ({path.suffix.lower()})"
        frames = []
        try:
            import cv2
            from PIL import Image

            cap = cv2.VideoCapture(str(path))
            if cap.isOpened():
                fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
                total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
                h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
                duration = total_frames / fps if fps > 0 else 0.0
                info = f"Video {w}x{h}px, {duration:.1f}s ({fps:.0f} fps)"
                step = max(1, int(fps * self.config.video_sample_interval_sec))
                pos = 0
                while len(frames) < self.config.max_video_frames and (total_frames == 0 or pos < total_frames):
                    cap.set(cv2.CAP_PROP_POS_FRAMES, pos)
                    ok, bgr = cap.read()
                    if not ok:
                        break
                    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                    frames.append(Image.fromarray(rgb))
                    pos += step
            cap.release()
        except Exception:
            pass

        cat = "Other"
        conf = 0.55
        src = "video-metadata-fallback"
        top_labels: List[str] = []
        if frames:
            cat, conf, src, top_labels = self.image_classifier.classify_pil_images(frames, VIDEO_CATEGORIES)
        else:
            lower = path.stem.lower()
            for clue, mapped in (
                ("lecture", "Education"), ("tutorial", "Education"), ("course", "Education"),
                ("screen", "Screen Recordings"), ("recording", "Screen Recordings"),
                ("demo", "Presentations"), ("trip", "Travel"), ("travel", "Travel"),
            ):
                if clue in lower:
                    cat = mapped
                    conf = 0.66
                    break

        keywords = extract_top_keywords(f"video {cat} {path.stem} {' '.join(top_labels)}", limit=5)
        stem = sanitize_filename(f"{cat.lower()}_{path.stem}" if cat != "Other" else path.stem)
        preview = f"{info} | Sampled frames: {len(frames)} | Topic: {cat}"
        return ExtractedContent(
            file_type="video",
            category=cat,
            keywords=keywords,
            description=preview,
            content_preview=preview,
            suggested_stem=stem,
            confidence=conf,
            analysis_source=src,
            allow_rename_default=self.config.default_allow_rename,
            embedding_text=f"video {cat} {' '.join(keywords)} {info}",
        )

    # ------------------------------------------------------------------
    # Audio (.wav, .mp3, .m4a, .flac, .ogg) via metadata + Faster-Whisper
    # ------------------------------------------------------------------
    def _read_audio(self, path: Path) -> ExtractedContent:
        meta = f"Audio ({path.suffix.lower()})"
        if path.suffix.lower() == ".wav":
            try:
                with wave.open(str(path), "rb") as wf:
                    ch = wf.getnchannels()
                    sr = wf.getframerate()
                    dur = wf.getnframes() / float(sr or 1)
                    meta = f"WAV {dur:.1f}s, {sr} Hz, {ch} ch"
            except Exception:
                pass

        transcript, src = ("", "whisper-disabled")
        if self.config.enable_audio_transcription:
            transcript, src = self.audio_transcriber.transcribe(path)

        basis = f"{transcript} {path.stem}".lower()
        cat = "Recordings"
        for clue, mapped in (
            ("meeting", "Meetings"), ("standup", "Meetings"),
            ("lecture", "Lectures"), ("class", "Lectures"),
            ("interview", "Interviews"), ("voice", "Voice Notes"), ("memo", "Voice Notes"),
        ):
            if clue in basis:
                cat = mapped
                break

        keywords = extract_top_keywords(f"{cat} {transcript} {path.stem}", limit=6)
        stem = sanitize_filename("_".join(keywords[:3]) if len(keywords) >= 2 else path.stem)
        preview = f"{meta} | Transcript: {transcript[:250]}" if transcript else f"{meta} | Category hint: {cat}"
        return ExtractedContent(
            file_type="audio",
            category=cat,
            keywords=keywords,
            description=preview,
            content_preview=preview[:500],
            suggested_stem=stem,
            confidence=0.82 if transcript else 0.60,
            analysis_source=src,
            allow_rename_default=self.config.default_allow_rename,
            embedding_text=f"audio {cat} {' '.join(keywords)} {transcript[:800]}",
        )

    # ------------------------------------------------------------------
    # Binary fallback
    # ------------------------------------------------------------------
    def _read_binary(self, path: Path) -> ExtractedContent:
        tokens = ""
        try:
            raw = path.read_bytes()[:1024]
            runs = re.findall(rb"[A-Za-z0-9_.-]{5,}", raw)
            tokens = ", ".join(r.decode("ascii", errors="ignore") for r in runs[:6])
        except OSError:
            pass
        preview = f"Binary file ({path.suffix or 'no extension'})" + (f" | Tokens: {tokens}" if tokens else "")
        return ExtractedContent(
            file_type="binary",
            category="Binary_Files",
            keywords=extract_top_keywords(f"{path.stem} {tokens}", limit=4),
            description=preview,
            content_preview=preview[:400],
            suggested_stem=path.stem,
            confidence=0.5,
            analysis_source="binary-header",
            allow_rename_default=False,
            embedding_text="",
        )
