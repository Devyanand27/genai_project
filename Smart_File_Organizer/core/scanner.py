"""Folder scanner that preserves existing subfolders & project directories as-is."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Tuple

from utils.file_utils import classify_file_type, is_temp_or_hidden, validate_user_folder


@dataclass
class ScannedFileInfo:
    path: Path
    name: str
    extension: str
    file_type: str
    size: int
    modified_date: str


@dataclass
class ScannedFolderInfo:
    """Any non-empty subfolder inside a scanned root — kept 100% as-is."""
    path: Path
    name: str
    total_size: int
    file_count: int
    sample_entries: List[str] = field(default_factory=list)


def _summarize_subfolder(folder: Path) -> Tuple[int, int, List[str]]:
    total_size = 0
    count = 0
    samples: List[str] = []
    for root, dirs, files in os.walk(folder, followlinks=False):
        dirs[:] = [d for d in sorted(dirs) if d not in (".git", "node_modules", "__pycache__", ".venv")]
        for fname in sorted(files):
            fp = Path(root) / fname
            if fp.is_symlink():
                continue
            try:
                total_size += fp.stat().st_size
                count += 1
                if len(samples) < 8:
                    samples.append(str(fp.relative_to(folder)).replace("\\", "/"))
            except OSError:
                continue
    return total_size, count, samples


class FolderScanner:
    """Scans selected root folders while keeping subfolders intact as whole units."""

    def scan_folders(
        self,
        roots: List[Path],
        keep_folders_as_is: bool = True,
    ) -> Tuple[List[ScannedFileInfo], List[ScannedFolderInfo]]:
        files_out: List[ScannedFileInfo] = []
        folders_out: List[ScannedFolderInfo] = []

        for root in roots:
            valid, _ = validate_user_folder(root)
            if not valid:
                continue
            resolved_root = root.expanduser().resolve()

            for entry in sorted(resolved_root.iterdir(), key=lambda p: p.name.lower()):
                if entry.is_symlink() or is_temp_or_hidden(entry):
                    continue
                if entry.is_dir():
                    if keep_folders_as_is:
                        size_bytes, count, samples = _summarize_subfolder(entry)
                        if count > 0:
                            folders_out.append(
                                ScannedFolderInfo(
                                    path=entry,
                                    name=entry.name,
                                    total_size=size_bytes,
                                    file_count=count,
                                    sample_entries=samples,
                                )
                            )
                        # Never split or scatter subfolder contents
                        continue
                    # Optional flat scan if user explicitly disables keep_folders_as_is
                    for sub_root, sub_dirs, sub_files in os.walk(entry, followlinks=False):
                        sub_dirs[:] = [d for d in sorted(sub_dirs) if not d.startswith(".")]
                        for fn in sorted(sub_files):
                            fp = Path(sub_root) / fn
                            if not fp.is_symlink() and not is_temp_or_hidden(fp):
                                files_out.append(self._file_info(fp))
                elif entry.is_file():
                    files_out.append(self._file_info(entry))

        return files_out, folders_out

    @staticmethod
    def _file_info(path: Path) -> ScannedFileInfo:
        st = path.stat()
        mtime = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
        return ScannedFileInfo(
            path=path,
            name=path.name,
            extension=path.suffix.lower(),
            file_type=classify_file_type(path),
            size=int(st.st_size),
            modified_date=mtime,
        )
