"""Entry point for Smart File Organizer desktop UI."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import LOGS_DIR, ensure_runtime_directories


def main() -> int:
    ensure_runtime_directories()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(LOGS_DIR / "app.log", encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

    try:
        import customtkinter  # noqa: F401
    except ImportError as exc:
        print(
            "CustomTkinter is required to launch the desktop UI.\n"
            "Install dependencies with:\n"
            "  pip install -r requirements.txt\n"
            f"Details: {exc}",
            file=sys.stderr,
        )
        return 1

    from gui.app import SmartFileOrganizerApp

    app = SmartFileOrganizerApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
