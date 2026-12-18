"""Clean, single-window CustomTkinter desktop UI for Smart File Organizer."""

from __future__ import annotations

import threading
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any, Dict, List

import customtkinter as ctk

from config import APP_NAME, APP_VERSION
from core.analyzer import AnalysisPipeline
from core.executor import OperationManager
from core.organizer import OrganizationPlanner
from core.scanner import FolderScanner
from database.db_manager import DatabaseManager
from database.models import OrganizationPlanItem
from models.model_manager import ModelManager


class SmartFileOrganizerApp(ctk.CTk):
    """Simple 3-tab desktop UI: Scan & Preview | Search | History & Undo."""

    def __init__(self) -> None:
        super().__init__()
        self.db = DatabaseManager()
        self.model_manager = ModelManager(offline_mode=self.db.get_runtime_config().offline_mode)
        self.scanner = FolderScanner()
        self.analyzer = AnalysisPipeline(self.db, self.model_manager)
        self.planner = OrganizationPlanner()
        self.executor = OperationManager(self.db, self.model_manager)

        self.source_folders: List[Path] = []
        self.destination_folder: Path | None = None
        self.plan_items: List[OrganizationPlanItem] = []
        self._row_vars: List[Dict[str, Any]] = []

        ctk.set_appearance_mode(self.db.get_runtime_config().theme)
        ctk.set_default_color_theme("blue")
        self.title(f"{APP_NAME} ({APP_VERSION})")
        self.geometry("1180x760")
        self.minsize(960, 620)

        self._build_layout()
        self._refresh_history()

    def _build_layout(self) -> None:
        top = ctk.CTkFrame(self)
        top.pack(fill="x", padx=16, pady=(14, 8))

        ctk.CTkLabel(top, text=APP_NAME, font=ctk.CTkFont(size=20, weight="bold")).pack(side="left", padx=12, pady=10)
        self.status_label = ctk.CTkLabel(
            top,
            text="SLM: SmolLM2-360M-Instruct | Vision: CLIP ViT-B/32 | Audio: Whisper Tiny (Offline)",
            text_color=("gray35", "gray70"),
        )
        self.status_label.pack(side="right", padx=12)

        self.tabs = ctk.CTkTabview(self)
        self.tabs.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        self.tab_preview = self.tabs.add("Scan & Organization Preview")
        self.tab_search = self.tabs.add("Local Search")
        self.tab_history = self.tabs.add("History & Undo")

        self._build_preview_tab()
        self._build_search_tab()
        self._build_history_tab()

    def _build_preview_tab(self) -> None:
        controls = ctk.CTkFrame(self.tab_preview)
        controls.pack(fill="x", padx=8, pady=8)

        ctk.CTkButton(controls, text="Select Source Folder", command=self._pick_source).pack(side="left", padx=6, pady=8)
        ctk.CTkButton(controls, text="Select Output Folder", command=self._pick_destination).pack(side="left", padx=6, pady=8)
        self.scan_btn = ctk.CTkButton(controls, text="Scan & Inspect Content", command=self._start_scan)
        self.scan_btn.pack(side="left", padx=6, pady=8)
        ctk.CTkButton(controls, text="Approve All Moves", command=self._approve_all_moves).pack(side="left", padx=6, pady=8)
        ctk.CTkButton(controls, text="Apply Approved Changes", fg_color="#15803d", command=self._apply_plan).pack(
            side="right", padx=6, pady=8
        )

        self.folder_info_label = ctk.CTkLabel(
            self.tab_preview,
            text="Source: None selected | Folders and .zip files stay intact as-is.",
            anchor="w",
        )
        self.folder_info_label.pack(fill="x", padx=10, pady=(0, 6))

        self.preview_scroll = ctk.CTkScrollableFrame(self.tab_preview)
        self.preview_scroll.pack(fill="both", expand=True, padx=8, pady=4)

    def _build_search_tab(self) -> None:
        bar = ctk.CTkFrame(self.tab_search)
        bar.pack(fill="x", padx=8, pady=8)

        self.search_entry = ctk.CTkEntry(bar, placeholder_text="Search files by topic, code symbol, or keyword...")
        self.search_entry.pack(side="left", fill="x", expand=True, padx=6, pady=8)
        self.search_type = ctk.CTkOptionMenu(
            bar, values=["all", "code", "text", "document", "image", "video", "audio", "archive", "folder"]
        )
        self.search_type.set("all")
        self.search_type.pack(side="left", padx=6)
        ctk.CTkButton(bar, text="Search", command=self._run_search).pack(side="left", padx=6)

        self.search_results_frame = ctk.CTkScrollableFrame(self.tab_search)
        self.search_results_frame.pack(fill="both", expand=True, padx=8, pady=4)

    def _build_history_tab(self) -> None:
        bar = ctk.CTkFrame(self.tab_history)
        bar.pack(fill="x", padx=8, pady=8)
        ctk.CTkButton(bar, text="Refresh History", command=self._refresh_history).pack(side="left", padx=6, pady=8)

        self.history_frame = ctk.CTkScrollableFrame(self.tab_history)
        self.history_frame.pack(fill="both", expand=True, padx=8, pady=4)

    def _pick_source(self) -> None:
        chosen = filedialog.askdirectory(title="Select Folder to Scan")
        if chosen:
            self.source_folders = [Path(chosen)]
            if self.destination_folder is None:
                self.destination_folder = Path(chosen).parent / f"{Path(chosen).name}_Organized"
            self.folder_info_label.configure(
                text=f"Source: {self.source_folders[0]}  ->  Output: {self.destination_folder}"
            )

    def _pick_destination(self) -> None:
        chosen = filedialog.askdirectory(title="Select Destination Root")
        if chosen:
            self.destination_folder = Path(chosen)
            src_txt = str(self.source_folders[0]) if self.source_folders else "None"
            self.folder_info_label.configure(text=f"Source: {src_txt}  ->  Output: {self.destination_folder}")

    def _start_scan(self) -> None:
        if not self.source_folders:
            messagebox.showinfo(APP_NAME, "Please select a source folder first.")
            return
        self.scan_btn.configure(state="disabled", text="Scanning...")

        def worker() -> None:
            try:
                files, folders = self.scanner.scan_folders(self.source_folders, keep_folders_as_is=True)
                records, extracted = self.analyzer.analyze_items(files, folders)
                dest = self.destination_folder or (self.source_folders[0].parent / "Organized")
                plan = self.planner.build_plan(records, extracted, dest, self.db.get_runtime_config())
                self.after(0, lambda: self._render_plan(plan))
            except Exception as exc:
                self.after(0, lambda: messagebox.showerror(APP_NAME, f"Scan failed: {exc}"))
            finally:
                self.after(0, lambda: self.scan_btn.configure(state="normal", text="Scan & Inspect Content"))

        threading.Thread(target=worker, daemon=True).start()

    def _render_plan(self, plan: List[OrganizationPlanItem]) -> None:
        self.plan_items = plan
        self._row_vars = []
        for w in self.preview_scroll.winfo_children():
            w.destroy()

        if not plan:
            ctk.CTkLabel(self.preview_scroll, text="No files or folders found in the selected folder.").pack(pady=20)
            return

        for item in plan:
            card = ctk.CTkFrame(self.preview_scroll)
            card.pack(fill="x", padx=4, pady=4)

            is_locked_name = item.item_kind == "folder" or item.file_type == "archive"
            move_var = ctk.BooleanVar(value=item.selected)
            rename_var = ctk.BooleanVar(value=False if is_locked_name else item.allow_rename)
            name_var = ctk.StringVar(value=item.suggested_name)

            header = ctk.CTkFrame(card, fg_color="transparent")
            header.pack(fill="x", padx=8, pady=(6, 2))
            ctk.CTkCheckBox(header, text="Move", variable=move_var, width=70).pack(side="left", padx=4)
            rename_cb = ctk.CTkCheckBox(header, text="Allow Rename", variable=rename_var, width=115)
            rename_cb.pack(side="left", padx=4)
            if is_locked_name:
                rename_cb.configure(state="disabled")

            tag = "[FOLDER AS-IS]" if item.item_kind == "folder" else ("[ZIP AS-IS]" if item.file_type == "archive" else item.file_type.upper())
            cluster_txt = f" | Cluster: {item.cluster_label}" if item.cluster_label else ""
            ctk.CTkLabel(
                header,
                text=f"{tag}  {item.original_name}{cluster_txt}  ->  {item.category}",
                font=ctk.CTkFont(weight="bold"),
            ).pack(side="left", padx=8)

            if not is_locked_name:
                ctk.CTkEntry(header, textvariable=name_var, width=230).pack(side="right", padx=6)

            if item.content_preview:
                ctk.CTkLabel(
                    card,
                    text=f"Content Preview: {item.content_preview[:240]}",
                    justify="left",
                    anchor="w",
                    wraplength=1040,
                    text_color=("gray30", "gray75"),
                ).pack(fill="x", padx=12, pady=(0, 6))

            self._row_vars.append({"item": item, "move": move_var, "rename": rename_var, "name": name_var})

    def _approve_all_moves(self) -> None:
        for row in self._row_vars:
            row["move"].set(True)

    def _apply_plan(self) -> None:
        if not self._row_vars:
            return
        updated: List[OrganizationPlanItem] = []
        for row in self._row_vars:
            it: OrganizationPlanItem = row["item"]
            it.selected = bool(row["move"].get())
            it.allow_rename = bool(row["rename"].get())
            it.suggested_name = row["name"].get().strip() or it.original_name
            updated.append(it)

        approved_count = sum(1 for it in updated if it.selected)
        if approved_count == 0:
            messagebox.showinfo(APP_NAME, "No items approved. All files remain in their original folder.")
            return
        if not messagebox.askyesno(
            APP_NAME, f"Apply {approved_count} approved change(s)? Unapproved items stay in place."
        ):
            return

        report = self.executor.apply_plan(updated)
        messagebox.showinfo(
            APP_NAME, f"Batch {report.batch_id}: {report.succeeded} moved, {report.skipped} kept in original folder."
        )
        self._refresh_history()
        self._start_scan()

    def _run_search(self) -> None:
        for w in self.search_results_frame.winfo_children():
            w.destroy()
        q = self.search_entry.get()
        ftype = self.search_type.get()
        hits = self.executor.search_files(q, None if ftype == "all" else ftype)
        if not hits:
            ctk.CTkLabel(self.search_results_frame, text="No matching files found.").pack(pady=16)
            return
        for hit in hits:
            rec = hit["file"]
            row = ctk.CTkFrame(self.search_results_frame)
            row.pack(fill="x", padx=4, pady=4)
            ctk.CTkLabel(
                row,
                text=f"{rec.current_name} ({rec.file_type} | {rec.category}) — score {hit['score']} [{hit['match_mode']}]",
                font=ctk.CTkFont(weight="bold"),
                anchor="w",
            ).pack(fill="x", padx=10, pady=(6, 2))
            ctk.CTkLabel(row, text=rec.current_path, anchor="w", text_color=("gray35", "gray70")).pack(
                fill="x", padx=10, pady=(0, 6)
            )

    def _refresh_history(self) -> None:
        for w in self.history_frame.winfo_children():
            w.destroy()
        ops = self.db.get_operations(limit=50)
        if not ops:
            ctk.CTkLabel(self.history_frame, text="No operations recorded yet.").pack(pady=16)
            return
        for op in ops:
            row = ctk.CTkFrame(self.history_frame)
            row.pack(fill="x", padx=4, pady=4)
            ctk.CTkLabel(
                row,
                text=f"#{op.id} [{op.operation_status}] {op.old_path} -> {op.new_path}",
                anchor="w",
                wraplength=920,
            ).pack(side="left", fill="x", expand=True, padx=10, pady=8)
            if op.operation_status == "completed" and op.id is not None:
                ctk.CTkButton(
                    row, text="Undo", width=80, command=lambda oid=op.id: self._undo(oid)
                ).pack(side="right", padx=10)

    def _undo(self, op_id: int) -> None:
        res = self.executor.undo_operation(op_id)
        messagebox.showinfo(APP_NAME, res["message"])
        self._refresh_history()
