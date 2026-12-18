"""Sequential local analyzer + content-based topic clustering (SLM embeddings + keyword overlap)."""

from __future__ import annotations

import json
import math
from typing import Callable, Dict, List, Optional, Tuple

from core.scanner import ScannedFileInfo, ScannedFolderInfo
from database.db_manager import DatabaseManager
from database.models import FileRecord
from models.audio_transcriber import AudioTranscriber
from models.image_classifier import ImageClassifier
from models.model_manager import ModelManager
from models.text_slm import TextSLM, extract_top_keywords
from processors.file_reader import ExtractedContent, FileContentReader
from utils.file_utils import compute_sha256, sanitize_filename, utc_now_iso


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


class ContentClusterer:
    """Groups standalone non-archive files sharing similar content into named clusters."""

    def assign_clusters(
        self,
        records: List[FileRecord],
        embeddings_by_id: Dict[int, List[float]],
    ) -> Dict[int, str]:
        eligible = [
            r for r in records
            if r.id is not None and r.item_kind == "file" and r.file_type not in ("archive", "binary")
        ]
        n = len(eligible)
        if n < 2:
            return {}

        parent = list(range(n))

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(x: int, y: int) -> None:
            rx, ry = find(x), find(y)
            if rx != ry:
                parent[ry] = rx

        kw_sets = [
            set(json.loads(r.keywords or "[]")) | set(extract_top_keywords(r.content_preview, limit=6))
            for r in eligible
        ]

        for i in range(n):
            for j in range(i + 1, n):
                rid_i = eligible[i].id or -1
                rid_j = eligible[j].id or -1
                vec_i = embeddings_by_id.get(rid_i, [])
                vec_j = embeddings_by_id.get(rid_j, [])
                shared = kw_sets[i] & kw_sets[j]
                union_sz = len(kw_sets[i] | kw_sets[j]) or 1
                jaccard = len(shared) / union_sz

                similar = False
                if vec_i and vec_j and _cosine_similarity(vec_i, vec_j) >= 0.78:
                    similar = True
                elif len(shared) >= 2 and jaccard >= 0.20:
                    similar = True

                if similar:
                    union(i, j)

        groups: Dict[int, List[int]] = {}
        for idx in range(n):
            groups.setdefault(find(idx), []).append(idx)

        assigned: Dict[int, str] = {}
        for member_indices in groups.values():
            if len(member_indices) < 2:
                continue
            counts: Dict[str, int] = {}
            for idx in member_indices:
                for kw in kw_sets[idx]:
                    counts[kw] = counts.get(kw, 0) + 1
            top_terms = [w for w, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:2]]
            raw_label = "_".join(t.capitalize() for t in top_terms) if top_terms else "Topic_Cluster"
            label = sanitize_filename(raw_label, fallback="Topic_Cluster")
            for idx in member_indices:
                fid = eligible[idx].id
                if fid is not None:
                    assigned[fid] = label
        return assigned


class AnalysisPipeline:
    """Runs content extraction, SLM classification/embeddings, and topic clustering."""

    def __init__(self, db: DatabaseManager, model_manager: Optional[ModelManager] = None) -> None:
        self.db = db
        self.config = db.get_runtime_config()
        self.model_manager = model_manager or ModelManager(offline_mode=self.config.offline_mode)
        self.text_slm = TextSLM(self.model_manager)
        self.image_classifier = ImageClassifier(self.model_manager)
        self.audio_transcriber = AudioTranscriber(self.model_manager)
        self.reader = FileContentReader(
            self.text_slm, self.image_classifier, self.audio_transcriber, self.config
        )
        self.clusterer = ContentClusterer()

    def analyze_items(
        self,
        scanned_files: List[ScannedFileInfo],
        scanned_folders: List[ScannedFolderInfo],
        progress_cb: Optional[Callable[[int, int, str], None]] = None,
    ) -> Tuple[List[FileRecord], Dict[int, ExtractedContent]]:
        total = len(scanned_files) + len(scanned_folders)
        records: List[FileRecord] = []
        extracted_by_id: Dict[int, ExtractedContent] = {}
        embed_texts: List[Tuple[int, str]] = []
        step = 0

        # 1. Analyze standalone files
        for sf in scanned_files:
            step += 1
            if progress_cb:
                progress_cb(step, max(1, total), f"Reading {sf.name}")
            extracted = self.reader.read(sf.path, sf.file_type)
            now = utc_now_iso()
            rec = FileRecord(
                original_path=str(sf.path),
                current_path=str(sf.path),
                original_name=sf.name,
                current_name=sf.name,
                extension=sf.extension,
                file_type=extracted.file_type,
                file_size=sf.size,
                modified_date=sf.modified_date,
                sha256_hash=compute_sha256(sf.path),
                category=extracted.category,
                description=extracted.description,
                keywords=json.dumps(extracted.keywords),
                confidence=extracted.confidence,
                analyzed_at=now,
                analysis_source=extracted.analysis_source,
                content_preview=extracted.content_preview,
                cluster_label="",
                item_kind="file",
            )
            fid = self.db.upsert_file(rec)
            rec.id = fid
            records.append(rec)
            extracted_by_id[fid] = extracted
            if extracted.embedding_text.strip():
                embed_texts.append((fid, extracted.embedding_text[:1000]))

        # 2. Index intact folders (kept completely as-is)
        for folder in scanned_folders:
            step += 1
            if progress_cb:
                progress_cb(step, max(1, total), f"Indexing folder {folder.name}/")
            now = utc_now_iso()
            preview = (
                f"Folder kept as-is ({folder.file_count} files inside): "
                + (", ".join(folder.sample_entries[:6]) or folder.name)
            )
            rec = FileRecord(
                original_path=str(folder.path),
                current_path=str(folder.path),
                original_name=folder.name,
                current_name=folder.name,
                extension="",
                file_type="folder",
                file_size=folder.total_size,
                modified_date=now,
                sha256_hash=f"folder:{folder.file_count}:{folder.total_size}",
                category="Projects",
                description=f"Intact folder ({folder.file_count} items) preserved as-is.",
                keywords=json.dumps(["folder", "project", folder.name.lower()]),
                confidence=1.0,
                analyzed_at=now,
                analysis_source="folder-as-is",
                content_preview=preview[:500],
                cluster_label="",
                item_kind="folder",
            )
            fid = self.db.upsert_file(rec)
            rec.id = fid
            records.append(rec)

        # 3. Compute SLM embeddings when SmolLM2 weights exist
        embeddings_by_id: Dict[int, List[float]] = {}
        if embed_texts and self.text_slm.is_ready():
            vectors = self.text_slm.encode([txt for _, txt in embed_texts])
            if vectors:
                now = utc_now_iso()
                for (fid, _), vec in zip(embed_texts, vectors):
                    embeddings_by_id[fid] = vec
                    self.db.save_embedding(fid, self.text_slm.MODEL_LABEL, vec, now)

        # 4. Content-based clustering across eligible files
        if self.config.enable_content_clustering:
            clusters = self.clusterer.assign_clusters(records, embeddings_by_id)
            if clusters:
                self.db.update_cluster_labels(clusters)
                for r in records:
                    if r.id in clusters:
                        r.cluster_label = clusters[r.id]

        self.model_manager.unload()
        return records, extracted_by_id
