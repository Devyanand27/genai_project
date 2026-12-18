"""One-time offline download script for SmolLM2-360M-Instruct, CLIP, and optional Whisper Tiny."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import MODEL_SPECS
from models.model_manager import ModelManager


def main() -> int:
    parser = argparse.ArgumentParser(description="Download local Hugging Face models (no API key needed).")
    parser.add_argument("--include-whisper", action="store_true", help="Also download Faster-Whisper Tiny (~78 MB).")
    args = parser.parse_args()

    mm = ModelManager(offline_mode=False)
    keys = ["slm", "clip"] + (["whisper"] if args.include_whisper else [])
    for key in keys:
        spec = MODEL_SPECS[key]
        print(f"Downloading {spec.repo_id} (~{spec.approx_size_mb} MB) -> {mm.model_path(key)}")
        mm.download_model(key)
    print("All requested local models are ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
