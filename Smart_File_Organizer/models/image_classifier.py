"""Offline CLIP ViT-B/32 visual classifier for images and sampled video frames."""

from __future__ import annotations

import logging
from typing import List, Sequence, Tuple

from config import IMAGE_CATEGORIES
from models.model_manager import ModelManager

logger = logging.getLogger(__name__)


class ImageClassifier:
    """Zero-shot CLIP classifier with safe fallback when weights are absent."""

    MODEL_LABEL = "openai/clip-vit-base-patch32"

    def __init__(self, model_manager: ModelManager) -> None:
        self.model_manager = model_manager

    def classify_pil_images(
        self,
        images: Sequence[object],
        candidate_labels: Sequence[str] = IMAGE_CATEGORIES,
    ) -> Tuple[str, float, str, List[str]]:
        """Return (top_category, confidence, source, top_labels)."""
        if not images:
            return "Other", 0.0, "no-image-frames", []

        handle = self.model_manager.load_clip()
        if handle is None:
            return "Other", 0.45, "clip-weights-absent", []

        try:
            import torch

            processor = handle["processor"]
            model = handle["model"]
            prompts = [f"a photo or frame of {label.lower()}" for label in candidate_labels]
            inputs = processor(text=prompts, images=list(images), return_tensors="pt", padding=True)
            with torch.no_grad():
                outputs = model(**inputs)
                probs = outputs.logits_per_image.softmax(dim=1).mean(dim=0)
            ranked = torch.argsort(probs, descending=True).tolist()
            top_idx = ranked[0]
            top_labels = [str(candidate_labels[i]) for i in ranked[:3]]
            return str(candidate_labels[top_idx]), float(probs[top_idx].item()), self.MODEL_LABEL, top_labels
        except Exception as exc:
            logger.warning("CLIP classification fallback triggered: %s", exc)
            return "Other", 0.45, "clip-fallback", []
