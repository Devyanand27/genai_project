"""Central configuration for Smart File Organizer.

Simple, offline-first file organizer for Windows 11 CPU machines (8 GB RAM)
using a Small Language Model (SmolLM2-360M-Instruct) for text/code,
CLIP ViT-B/32 for images & video frames, and optional Faster-Whisper Tiny for audio.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, FrozenSet, Tuple


APP_NAME = "Smart File Organizer"
APP_VERSION = "2.0.0"


def get_runtime_root() -> Path:
    env_root = os.environ.get("SFO_HOME")
    if env_root:
        return Path(env_root).expanduser().resolve()
    return Path(__file__).resolve().parent


BASE_DIR: Path = Path(__file__).resolve().parent
RUNTIME_DIR: Path = get_runtime_root()

DATA_DIR: Path = Path(os.environ.get("SFO_DATA_DIR", str(RUNTIME_DIR / "data"))).resolve()
LOGS_DIR: Path = Path(os.environ.get("SFO_LOGS_DIR", str(RUNTIME_DIR / "logs"))).resolve()
MODELS_DIR: Path = Path(os.environ.get("SFO_MODELS_DIR", str(RUNTIME_DIR / "local_models"))).resolve()

DB_PATH: Path = DATA_DIR / "smart_file_organizer.db"


def ensure_runtime_directories() -> None:
    for directory in (DATA_DIR, LOGS_DIR, MODELS_DIR):
        directory.mkdir(parents=True, exist_ok=True)


@dataclass(frozen=True)
class ModelSpec:
    key: str
    repo_id: str
    local_subdir: str
    purpose: str
    approx_size_mb: int
    required: bool
    license_name: str


MODEL_SPECS: Dict[str, ModelSpec] = {
    "slm": ModelSpec(
        key="slm",
        repo_id="HuggingFaceTB/SmolLM2-360M-Instruct",
        local_subdir="SmolLM2-360M-Instruct",
        purpose="Local Small Language Model (SLM) for text/code naming, categorization & embeddings",
        approx_size_mb=720,
        required=True,
        license_name="Apache-2.0",
    ),
    "clip": ModelSpec(
        key="clip",
        repo_id="openai/clip-vit-base-patch32",
        local_subdir="clip-vit-base-patch32",
        purpose="Local image & sampled video-frame visual classification",
        approx_size_mb=605,
        required=True,
        license_name="MIT",
    ),
    "whisper": ModelSpec(
        key="whisper",
        repo_id="Systran/faster-whisper-tiny",
        local_subdir="faster-whisper-tiny",
        purpose="Optional local speech-to-text transcription for audio files",
        approx_size_mb=78,
        required=False,
        license_name="MIT",
    ),
}

MAX_MODEL_BUDGET_MB = 6144
PREFERRED_MODEL_BUDGET_MB = 2048


# ---------------------------------------------------------------------------
# Supported Extensions & Categories
# ---------------------------------------------------------------------------

IMAGE_EXTENSIONS: FrozenSet[str] = frozenset({
    ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".gif", ".ico", ".svg",
})
VIDEO_EXTENSIONS: FrozenSet[str] = frozenset({
    ".mp4", ".mov", ".avi", ".mkv", ".webm", ".wmv", ".m4v",
})
AUDIO_EXTENSIONS: FrozenSet[str] = frozenset({
    ".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac", ".wma",
})
CODE_EXTENSIONS: FrozenSet[str] = frozenset({
    ".py", ".pyw", ".ipynb", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx",
    ".html", ".htm", ".css", ".scss", ".java", ".kt", ".c", ".h", ".cpp",
    ".hpp", ".cs", ".go", ".rs", ".rb", ".php", ".swift", ".r", ".sql",
    ".sh", ".bash", ".ps1", ".bat",
})
TEXT_DATA_EXTENSIONS: FrozenSet[str] = frozenset({
    ".txt", ".tmt", ".md", ".markdown", ".rst", ".csv", ".tsv", ".json",
    ".jsonl", ".yaml", ".yml", ".toml", ".xml", ".ini", ".cfg", ".conf",
    ".log", ".env", ".tex", ".srt", ".vtt",
})
DOCUMENT_EXTENSIONS: FrozenSet[str] = frozenset({
    ".pdf", ".docx", ".pptx", ".xlsx", ".doc", ".rtf", ".odt",
})
ARCHIVE_EXTENSIONS: FrozenSet[str] = frozenset({
    ".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar",
})

TEMP_DOWNLOAD_EXTENSIONS: FrozenSet[str] = frozenset({
    ".crdownload", ".part", ".tmp", ".temp", ".download", ".partial", ".opdownload", ".!ut",
})
TEMP_FILENAME_PREFIXES: Tuple[str, ...] = ("~$", ".~", "~WRL")

IMAGE_CATEGORIES: Tuple[str, ...] = (
    "Nature", "Landscapes", "Mountains", "Animals", "Food", "People",
    "Architecture", "Vehicles", "Screenshots", "Documents", "Receipts",
    "Technology", "Art", "Travel", "Products", "Other",
)

VIDEO_CATEGORIES: Tuple[str, ...] = (
    "Education", "Travel", "Personal", "Screen Recordings", "Presentations", "Other",
)

AUDIO_CATEGORIES: Tuple[str, ...] = (
    "Meetings", "Lectures", "Interviews", "Voice Notes", "Recordings", "Other",
)

DOCUMENT_CATEGORIES: Tuple[str, ...] = (
    "Assignments", "Research Papers", "Reports", "Invoices", "Receipts",
    "Presentations", "Notes", "Resumes", "Certificates", "Contracts", "Books", "Other",
)

CODE_CATEGORIES: Tuple[str, ...] = (
    "Python", "JavaScript_TypeScript", "Web_Frontend", "SQL_Database",
    "Shell_Scripts", "Systems_Code", "Templates", "Configurations",
    "Data_Files", "Logs", "Other",
)


DEFAULT_SETTINGS: Dict[str, str] = {
    "offline_mode": "true",
    "destination_mode": "separate",   # separate | inside_original
    "default_destination": "",
    "video_sample_interval_sec": "12",
    "max_video_frames": "6",
    "enable_audio_transcription": "true",
    "enable_content_clustering": "true",
    "keep_folders_as_is": "true",
    "keep_archives_as_is": "true",
    "default_allow_rename": "true",
    "theme": "Dark",
}


def get_protected_directories() -> Tuple[Path, ...]:
    protected = [RUNTIME_DIR.resolve(), DATA_DIR.resolve(), MODELS_DIR.resolve(), LOGS_DIR.resolve(), BASE_DIR.resolve()]
    if os.name == "nt":
        for var in ("WINDIR", "SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
            val = os.environ.get(var)
            if val:
                protected.append(Path(val).resolve())
    else:
        for sys_dir in ("/bin", "/sbin", "/usr", "/etc", "/var", "/lib", "/proc", "/sys"):
            p = Path(sys_dir)
            if p.exists():
                protected.append(p.resolve())
    return tuple(protected)


@dataclass
class RuntimeConfig:
    offline_mode: bool = True
    destination_mode: str = "separate"
    default_destination: str = ""
    video_sample_interval_sec: int = 12
    max_video_frames: int = 6
    enable_audio_transcription: bool = True
    enable_content_clustering: bool = True
    keep_folders_as_is: bool = True
    keep_archives_as_is: bool = True
    default_allow_rename: bool = True
    theme: str = "Dark"

    @classmethod
    def from_settings_dict(cls, raw: Dict[str, str]) -> "RuntimeConfig":
        def as_bool(k: str, default: bool) -> bool:
            val = raw.get(k)
            if val is None:
                return default
            return str(val).strip().lower() in ("1", "true", "yes", "on")

        def as_int(k: str, default: int, low: int, high: int) -> int:
            try:
                return max(low, min(high, int(raw.get(k, default))))
            except (TypeError, ValueError):
                return default

        return cls(
            offline_mode=as_bool("offline_mode", True),
            destination_mode=raw.get("destination_mode", "separate"),
            default_destination=raw.get("default_destination", ""),
            video_sample_interval_sec=as_int("video_sample_interval_sec", 12, 5, 60),
            max_video_frames=as_int("max_video_frames", 6, 1, 12),
            enable_audio_transcription=as_bool("enable_audio_transcription", True),
            enable_content_clustering=as_bool("enable_content_clustering", True),
            keep_folders_as_is=as_bool("keep_folders_as_is", True),
            keep_archives_as_is=as_bool("keep_archives_as_is", True),
            default_allow_rename=as_bool("default_allow_rename", True),
            theme=raw.get("theme", "Dark"),
        )
