"""Portable filesystem helpers, safe move/undo, and path validation."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Tuple

from config import (
    ARCHIVE_EXTENSIONS,
    AUDIO_EXTENSIONS,
    CODE_EXTENSIONS,
    DOCUMENT_EXTENSIONS,
    IMAGE_EXTENSIONS,
    TEMP_DOWNLOAD_EXTENSIONS,
    TEMP_FILENAME_PREFIXES,
    TEXT_DATA_EXTENSIONS,
    VIDEO_EXTENSIONS,
    get_protected_directories,
)

INVALID_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
WHITESPACE_RE = re.compile(r"\s+")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def classify_file_type(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in VIDEO_EXTENSIONS:
        return "video"
    if ext in IMAGE_EXTENSIONS:
        return "image"
    if ext in AUDIO_EXTENSIONS:
        return "audio"
    if ext in CODE_EXTENSIONS:
        return "code"
    if ext in ARCHIVE_EXTENSIONS:
        return "archive"
    if ext in DOCUMENT_EXTENSIONS:
        return "document"
    if ext in TEXT_DATA_EXTENSIONS:
        return "text"
    if is_likely_text_file(path):
        return "text"
    return "binary"


def is_likely_text_file(path: Path, sample_bytes: int = 2048) -> bool:
    try:
        with path.open("rb") as fh:
            raw = fh.read(sample_bytes)
        if not raw or b"\x00" in raw:
            return False
        try:
            raw.decode("utf-8")
            return True
        except UnicodeDecodeError:
            printable = sum(1 for b in raw if 32 <= b <= 126 or b in (9, 10, 13))
            return (printable / len(raw)) >= 0.85
    except OSError:
        return False


def is_temp_or_hidden(path: Path) -> bool:
    name = path.name
    if name.startswith(".") or any(name.startswith(p) for p in TEMP_FILENAME_PREFIXES):
        return True
    return path.suffix.lower() in TEMP_DOWNLOAD_EXTENSIONS


def is_path_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def validate_user_folder(path: Path) -> Tuple[bool, str]:
    resolved = path.expanduser().resolve()
    if not resolved.exists():
        return False, f"Folder does not exist: {resolved}"
    if not resolved.is_dir():
        return False, f"Path is not a directory: {resolved}"
    for protected in get_protected_directories():
        if resolved == protected or is_path_within(resolved, protected):
            return False, f"Protected system or app folder cannot be organized: {resolved}"
    return True, ""


def compute_sha256(path: Path, chunk_size: int = 65536) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def sanitize_filename(name: str, fallback: str = "renamed_file") -> str:
    cleaned = INVALID_CHARS_RE.sub("_", name.strip()).strip(". ")
    cleaned = WHITESPACE_RE.sub("_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return (cleaned or fallback)[:120]


def make_unique_destination(dest: Path) -> Path:
    if not dest.exists():
        return dest
    stem = dest.stem
    suffix = dest.suffix
    parent = dest.parent
    counter = 1
    while True:
        candidate = parent / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def safe_move(source: Path, dest: Path) -> Path:
    """Move a file or intact directory without ever overwriting an existing target."""
    if not source.exists():
        raise FileNotFoundError(f"Source does not exist: {source}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    final_dest = make_unique_destination(dest)
    if source.resolve() == final_dest.resolve():
        return final_dest
    shutil.move(str(source), str(final_dest))
    return final_dest


def format_file_size(num_bytes: int) -> str:
    size = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0 or unit == "GB":
            return f"{int(size)} B" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{num_bytes} B"
