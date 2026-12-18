# Smart File Organizer

A clean, offline-first file organizer built with **Python 3.11**, **CustomTkinter**, **SQLite**, and local Hugging Face models (**no API keys or cloud calls**).

## 1. Models Used (100% Local, Zero API Keys)

| Modality | Model | Repo ID | Size | Purpose |
|---|---|---|---|---|
| **Text, Code & Documents** | Small Language Model (**SLM**) | `HuggingFaceTB/SmolLM2-360M-Instruct` | ~720 MB | Reads extracted text/code, suggests clean names & categories, generates mean-pooled embeddings for clustering & search |
| **Images & Video Frames** | Vision-Language (**CLIP**) | `openai/clip-vit-base-patch32` | ~605 MB | Classifies images and sparsely sampled video frames across visual categories |
| **Audio (Speech)** | Speech-to-Text (**Faster-Whisper**) | `Systran/faster-whisper-tiny` | ~78 MB | Optional CPU `int8` local transcription of audio files |

> When downloaded model weights are not yet present in `local_models/`, deterministic fallback readers and keyword extractors keep every feature functional for testing and demos.

## 2. Core Rules & Workflow

1. **Universal Content Inspection**: Reads coding files (`.py`, `.js`, `.ts`, `.html`, `.css`, `.sql`, etc.), text/templates (`.tmt`, `.txt`, `.md`, `.json`, `.csv`, `.yaml`, `.log`), Office/PDF docs, images, videos, audio, and unknown text files—displaying a **Content Preview** right in the UI before any change happens.
2. **Keep Folders As-Is (`Projects/`)**: Existing subfolders inside a scanned folder are never split apart or renamed inside; if approved, the entire folder moves intact into `Projects/<folder_name>`.
3. **Keep `.zip` / Archives As-Is (`Archives/`)**: `.zip`, `.tar`, `.gz`, `.7z`, and `.rar` files are inspected for preview only, never extracted, and never auto-renamed (`Allow Rename` stays unchecked by default).
4. **Content-Based Clustering (`Clusters/`)**: Similar standalone files (code, text, docs, media) are grouped by SLM embedding similarity or keyword overlap into `Clusters/<Cluster_Name>`.
5. **Dual Approval & Safe Undo**:
   - **Move** checkbox: If unchecked, the file or folder stays in its original location untouched.
   - **Rename** checkbox: If unchecked while Move is checked, the file keeps its exact original filename.
   - **Undo**: Non-overwriting restore via SQLite operation logs.

## 3. Setup & Run (Windows 11 / Python 3.11)

```powershell
cd Smart_File_Organizer
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Optional: download offline weights into local_models/ (no API key needed)
python scripts/setup_models.py --include-whisper

# Launch Desktop UI
python main.py
```

## 4. Run Tests

```powershell
python -m unittest discover -s tests -t . -v
```
