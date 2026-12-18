"""Optional offline audio speech transcription via Faster-Whisper Tiny."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Tuple

from models.model_manager import ModelManager

logger = logging.getLogger(__name__)


class AudioTranscriber:
    """CPU int8 Whisper Tiny transcriber (reads up to 90s when weights exist)."""

    MODEL_LABEL = "Systran/faster-whisper-tiny"

    def __init__(self, model_manager: ModelManager) -> None:
        self.model_manager = model_manager

    def transcribe(self, audio_path: Path, max_seconds: int = 90) -> Tuple[str, str]:
        """Return (transcript_text, source_label)."""
        model = self.model_manager.load_whisper()
        if model is None:
            return "", "whisper-weights-absent"
        try:
            segments, _ = model.transcribe(str(audio_path), beam_size=1, vad_filter=True)
            chunks = []
            for seg in segments:
                if getattr(seg, "end", 0.0) > max_seconds:
                    break
                text = (getattr(seg, "text", "") or "").strip()
                if text:
                    chunks.append(text)
            return " ".join(chunks)[:2000], self.MODEL_LABEL
        except Exception as exc:
            logger.warning("Audio transcription failed for %s: %s", audio_path.name, exc)
            return "", "whisper-error"
