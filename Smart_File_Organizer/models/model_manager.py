"""Single-model CPU memory manager for offline Hugging Face weights."""

from __future__ import annotations

import gc
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional

from config import MODEL_SPECS, MODELS_DIR, ModelSpec

logger = logging.getLogger(__name__)


class ModelManager:
    """Manages local_models/ storage, offline loading, and RAM unloading."""

    def __init__(self, models_dir: Path = MODELS_DIR, offline_mode: bool = True) -> None:
        self.models_dir = Path(models_dir)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.offline_mode = offline_mode
        self._active_key: Optional[str] = None
        self._active_handle: Any = None
        if offline_mode:
            os.environ["HF_HUB_OFFLINE"] = "1"
            os.environ["TRANSFORMERS_OFFLINE"] = "1"

    def model_path(self, key: str) -> Path:
        spec: ModelSpec = MODEL_SPECS[key]
        return self.models_dir / spec.local_subdir

    def is_model_available(self, key: str) -> bool:
        path = self.model_path(key)
        if not path.is_dir():
            return False
        has_config = (path / "config.json").is_file() or (path / "model.bin").is_file()
        has_weights = any(
            path.glob(pat) for pat in ("*.safetensors", "*.bin", "*.pt", "model.bin")
        )
        return has_config and has_weights

    def get_status(self) -> Dict[str, Dict[str, Any]]:
        status: Dict[str, Dict[str, Any]] = {}
        for key, spec in MODEL_SPECS.items():
            ok = self.is_model_available(key)
            status[key] = {
                "repo_id": spec.repo_id,
                "local_dir": str(self.model_path(key)),
                "complete": ok,
                "installed": ok,
                "approx_size_mb": spec.approx_size_mb,
                "required": spec.required,
                "purpose": spec.purpose,
                "license": spec.license_name,
                "message": "Ready locally" if ok else "Not downloaded (fallback active)",
            }
        return status

    def unload(self) -> None:
        self._active_handle = None
        self._active_key = None
        gc.collect()

    def load_slm(self) -> Optional[Dict[str, Any]]:
        if self._active_key == "slm" and self._active_handle is not None:
            return self._active_handle
        if not self.is_model_available("slm"):
            return None
        self.unload()
        try:
            from transformers import AutoModelForCausalLM, AutoTokenizer

            path = str(self.model_path("slm"))
            tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
            model = AutoModelForCausalLM.from_pretrained(path, local_files_only=True)
            model.eval()
            self._active_key = "slm"
            self._active_handle = {"model": model, "tokenizer": tokenizer}
            return self._active_handle
        except Exception as exc:
            logger.warning("Could not load SmolLM2 SLM locally: %s", exc)
            return None

    def load_clip(self) -> Optional[Dict[str, Any]]:
        if self._active_key == "clip" and self._active_handle is not None:
            return self._active_handle
        if not self.is_model_available("clip"):
            return None
        self.unload()
        try:
            from transformers import CLIPModel, CLIPProcessor

            path = str(self.model_path("clip"))
            processor = CLIPProcessor.from_pretrained(path, local_files_only=True)
            model = CLIPModel.from_pretrained(path, local_files_only=True)
            model.eval()
            self._active_key = "clip"
            self._active_handle = {"model": model, "processor": processor}
            return self._active_handle
        except Exception as exc:
            logger.warning("Could not load CLIP locally: %s", exc)
            return None

    def load_whisper(self) -> Optional[Any]:
        if self._active_key == "whisper" and self._active_handle is not None:
            return self._active_handle
        if not self.is_model_available("whisper"):
            return None
        self.unload()
        try:
            from faster_whisper import WhisperModel

            path = str(self.model_path("whisper"))
            model = WhisperModel(path, device="cpu", compute_type="int8", local_files_only=True)
            self._active_key = "whisper"
            self._active_handle = model
            return self._active_handle
        except Exception as exc:
            logger.warning("Could not load Faster-Whisper locally: %s", exc)
            return None

    def download_model(self, key: str) -> Path:
        """Download a public Hugging Face repo into local_models/ (setup time only, no API key)."""
        from huggingface_hub import snapshot_download

        spec = MODEL_SPECS[key]
        target = self.model_path(key)
        target.mkdir(parents=True, exist_ok=True)
        os.environ.pop("HF_HUB_OFFLINE", None)
        os.environ.pop("TRANSFORMERS_OFFLINE", None)
        snapshot_download(repo_id=spec.repo_id, local_dir=str(target))
        if self.offline_mode:
            os.environ["HF_HUB_OFFLINE"] = "1"
            os.environ["TRANSFORMERS_OFFLINE"] = "1"
        return target
