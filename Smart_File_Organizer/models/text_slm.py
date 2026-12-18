"""Small Language Model (SmolLM2-360M-Instruct) wrapper for text/code naming,
categorization, and mean-pooled local embeddings.

Zero cloud APIs and zero MiniLM: runs locally via transformers on CPU when
weights exist in local_models/SmolLM2-360M-Instruct, with clean deterministic
keyword fallback so the app and tests always work offline.
"""

from __future__ import annotations

import logging
import re
from typing import Dict, List, Optional, Tuple

from config import CODE_CATEGORIES, DOCUMENT_CATEGORIES
from models.model_manager import ModelManager
from utils.file_utils import sanitize_filename

logger = logging.getLogger(__name__)

STOP_WORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "into", "your", "about", "file", "data", "page",
    "def", "class", "import", "return", "const", "let", "var", "function",
})

DOC_TOPIC_RULES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("Invoices", ("invoice", "billing", "subtotal", "tax", "amount due", "total due")),
    ("Receipts", ("receipt", "payment received", "paid", "transaction")),
    ("Assignments", ("assignment", "homework", "coursework", "submission", "syllabus", "lab")),
    ("Research Papers", ("abstract", "methodology", "neural", "experiment", "dataset", "citation")),
    ("Reports", ("report", "quarterly", "executive summary", "findings", "kpi", "metrics")),
    ("Presentations", ("slide", "deck", "presentation", "agenda", "keynote")),
    ("Resumes", ("resume", "curriculum vitae", "experience", "skills", "education")),
    ("Contracts", ("agreement", "contract", "terms", "clause", "liability")),
    ("Certificates", ("certificate", "awarded", "completion", "diploma")),
    ("Notes", ("notes", "todo", "meeting notes", "outline", "summary")),
)


def extract_top_keywords(text: str, limit: int = 6) -> List[str]:
    tokens = re.findall(r"[a-zA-Z][a-zA-Z0-9_]{2,}", text.lower())
    counts: Dict[str, int] = {}
    for tok in tokens:
        if tok in STOP_WORDS:
            continue
        counts[tok] = counts.get(tok, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [w for w, _ in ranked[:limit]]


class TextSLM:
    """Offline Small Language Model helper using HuggingFaceTB/SmolLM2-360M-Instruct."""

    MODEL_LABEL = "HuggingFaceTB/SmolLM2-360M-Instruct"

    def __init__(self, model_manager: ModelManager) -> None:
        self.model_manager = model_manager

    def is_ready(self) -> bool:
        return self.model_manager.is_model_available("slm")

    def encode(self, texts: List[str]) -> Optional[List[List[float]]]:
        """Compute L2-normalized mean-pooled hidden-state embeddings from SmolLM2."""
        if not texts:
            return []
        handle = self.model_manager.load_slm()
        if handle is None:
            return None
        try:
            import torch

            tokenizer = handle["tokenizer"]
            model = handle["model"]
            if tokenizer.pad_token is None:
                tokenizer.pad_token = tokenizer.eos_token

            inputs = tokenizer(
                texts,
                padding=True,
                truncation=True,
                max_length=256,
                return_tensors="pt",
            )
            with torch.no_grad():
                outputs = model(**inputs, output_hidden_states=True)
                last_hidden = outputs.hidden_states[-1]
                mask = inputs["attention_mask"].unsqueeze(-1).expand(last_hidden.size()).float()
                pooled = (last_hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-9)
                normalized = torch.nn.functional.normalize(pooled, p=2, dim=1)
            return normalized.cpu().tolist()
        except Exception as exc:
            logger.warning("SLM embedding fallback triggered: %s", exc)
            return None

    def classify_and_name(
        self,
        text: str,
        file_type: str,
        fallback_stem: str,
        ext_hint: str = "",
    ) -> Tuple[str, List[str], str, float, str]:
        """Return (category, keywords, suggested_stem, confidence, source)."""
        keywords = extract_top_keywords(text, limit=6)
        slm_result = self._try_slm_prompt(text, file_type)
        if slm_result is not None:
            cat, title_stem = slm_result
            return cat, keywords, title_stem, 0.86, self.MODEL_LABEL

        # Deterministic offline fallback when SmolLM2 weights aren't downloaded
        return self._heuristic_classify(text, file_type, fallback_stem, ext_hint, keywords)

    def _try_slm_prompt(self, text: str, file_type: str) -> Optional[Tuple[str, str]]:
        handle = self.model_manager.load_slm()
        if handle is None:
            return None
        try:
            import torch

            tokenizer = handle["tokenizer"]
            model = handle["model"]
            categories = CODE_CATEGORIES if file_type in ("code", "text") else DOCUMENT_CATEGORIES
            snippet = " ".join(text.split())[:700]
            prompt = (
                f"Pick one category from [{', '.join(categories)}] and a 2-to-4 word snake_case filename "
                f"for this {file_type} content.\n"
                f"Content: {snippet}\n"
                "Reply strictly as: Category | short_name"
            )
            messages = [{"role": "user", "content": prompt}]
            if hasattr(tokenizer, "apply_chat_template"):
                formatted = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
            else:
                formatted = prompt + "\nAnswer:"

            inputs = tokenizer(formatted, return_tensors="pt", truncation=True, max_length=384)
            with torch.no_grad():
                out = model.generate(
                    **inputs,
                    max_new_tokens=24,
                    do_sample=False,
                    pad_token_id=tokenizer.eos_token_id,
                )
            gen_tokens = out[0][inputs["input_ids"].shape[1]:]
            reply = tokenizer.decode(gen_tokens, skip_special_tokens=True).strip()
            if "|" in reply:
                raw_cat, raw_name = [p.strip() for p in reply.split("|", 1)]
                matched_cat = next((c for c in categories if c.lower() == raw_cat.lower()), None)
                if matched_cat:
                    stem = sanitize_filename(raw_name.lower(), fallback="")
                    if stem:
                        return matched_cat, stem
        except Exception as exc:
            logger.debug("SLM prompt parsing fell back: %s", exc)
        return None

    def _heuristic_classify(
        self,
        text: str,
        file_type: str,
        fallback_stem: str,
        ext_hint: str,
        keywords: List[str],
    ) -> Tuple[str, List[str], str, float, str]:
        lowered = text.lower()
        ext = ext_hint.lower()

        if file_type == "code":
            if ext in (".py", ".pyw", ".ipynb"):
                cat = "Python"
            elif ext in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
                cat = "JavaScript_TypeScript"
            elif ext in (".html", ".htm", ".css", ".scss"):
                cat = "Web_Frontend"
            elif ext == ".sql":
                cat = "SQL_Database"
            elif ext in (".sh", ".bash", ".ps1", ".bat"):
                cat = "Shell_Scripts"
            else:
                cat = "Systems_Code"
            stem = "_".join(keywords[:3]) if len(keywords) >= 2 else sanitize_filename(fallback_stem)
            return cat, keywords, sanitize_filename(stem, fallback_stem), 0.78, "slm-fallback-rules"

        if file_type == "text":
            if ext == ".tmt":
                cat = "Templates"
            elif ext in (".json", ".jsonl", ".csv", ".tsv", ".xml"):
                cat = "Data_Files"
            elif ext in (".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".env"):
                cat = "Configurations"
            elif ext == ".log":
                cat = "Logs"
            else:
                cat = "Notes"
                for doc_cat, terms in DOC_TOPIC_RULES:
                    if any(t in lowered for t in terms):
                        cat = doc_cat
                        break
            stem = "_".join(keywords[:3]) if len(keywords) >= 2 else sanitize_filename(fallback_stem)
            return cat, keywords, sanitize_filename(stem, fallback_stem), 0.76, "slm-fallback-rules"

        # Document files (.pdf, .docx, .pptx, .xlsx)
        best_cat = "Other"
        for doc_cat, terms in DOC_TOPIC_RULES:
            if any(t in lowered for t in terms):
                best_cat = doc_cat
                break
        if ext == ".pptx" and best_cat == "Other":
            best_cat = "Presentations"
        stem = "_".join(keywords[:3]) if len(keywords) >= 2 else sanitize_filename(fallback_stem)
        return best_cat, keywords, sanitize_filename(stem, fallback_stem), 0.75, "slm-fallback-rules"
