"""
Native Python (tkinter + ttk) GUI for the A5 / A6 / A7 Booklet PDF Generator (Print on A4).

Zero extra dependencies beyond the CLI's requirements (`playwright`, `pypdf`).
Features:
  - Choose booklet size: A5 (0 cuts), A6 (1 cut), or A7 (2 cuts) — all imposed on A4
  - Load local Markdown files or GitHub URLs directly
  - Auto-detect script/language (Devanagari, Gurmukhi, Latin) and suggest labels
  - Interactive font size, line spacing, font preset, and margin controls
  - Live page count, A4 sheet count, and blank-page waste indicator
  - One-click Auto-Fit to exact booklet multiples (4 / 8 / 16 pages, zero blank fillers)
  - Live WYSIWYG preview of single pages and imposed A4 Front/Back sheets
  - Dynamic size-specific A4 printing & assembly guide
  - One-click export to vector single-page + imposed A4 PDFs

Usage:
    python booklet_gui.py
    python booklet_gui.py https://github.com/dg-code-source/religious-songs/blob/main/gurbani-lyrics.md
"""

from __future__ import annotations

import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, List, Optional, Tuple

from build_booklet import (
    BOOKLET_SIZES,
    DEFAULT_FONTS,
    FONT_PRESETS,
    BookletConfig,
    BookletEngine,
    BookletStats,
    detect_script_and_defaults,
    format_sheet_summary,
    get_size_spec,
    load_markdown,
    parse_markdown,
)

BG = "#f6f2ec"
SURFACE = "#ffffff"
DESK = "#e7e1d8"
ACCENT = "#6b1d1d"
ACCENT_HOVER = "#531515"
TEXT = "#1c1614"
MUTED = "#6f5c4e"
OK_GREEN = "#1e6b3a"
WARN_AMBER = "#9a5200"
BORDER = "#d8cec0"

PRINT_GUIDES = {
    "A5": """A5 BOOKLET ON A4 PAPER (148.5 × 210 mm)

Printer Settings
  1. Open  <prefix>-a4-booklet.pdf
  2. Paper size: A4, Orientation: LANDSCAPE
  3. Duplex (two-sided): Flip on SHORT edge
  4. Scale: 100% / Actual size
     (Do NOT select "Fit to page")

Assembly (0 cuts — easiest!)
  1. Keep the printed stack in order.
     Sheet 1 (Front/Back Cover) is on top.
  2. Fold the entire stack in half vertically
     along the center fold ticks (Cover out).
  3. Staple twice along the center crease.

Example — 16-page A5 booklet (4 A4 sheets):
  Sheet 1 Front: [ 16 |  1 ]   Back: [  2 | 15 ]
  Sheet 2 Front: [ 14 |  3 ]   Back: [  4 | 13 ]
  Sheet 3 Front: [ 12 |  5 ]   Back: [  6 | 11 ]
  Sheet 4 Front: [ 10 |  7 ]   Back: [  8 |  9 ] ← centerfold

Manual Duplex: Print odd pages first, reload
correctly (test Sheet 1 first), then even pages.
""",
    "A6": """A6 BOOKLET ON A4 PAPER (105 × 148.5 mm)

Printer Settings
  1. Open  <prefix>-a4-booklet.pdf
  2. Paper size: A4, Orientation: PORTRAIT
  3. Duplex (two-sided): Flip on LONG edge
  4. Scale: 100% / Actual size
     (Do NOT select "Fit to page")

Assembly (1 horizontal cut — Cut-and-Stack!)
  1. Keep the printed stack in order.
     Sheet 1 (Front/Back Cover) is on top.
  2. Cut ONCE horizontally along the faint
     dashed line across the exact middle.
  3. Place the entire TOP pile directly
     ON TOP of the entire BOTTOM pile.
     (Keep both piles in printed order.)
  4. Fold in half vertically along the center
     fold ticks (Cover out) & staple twice.

Example — 32-page A6 booklet (4 A4 sheets):
  Sheet 1 Front: [ 32 |  1 ]   Back: [  2 | 31 ]
                 - - - - - -         - - - - - -
                 [ 24 |  9 ]         [ 10 | 23 ]
  ...
  Sheet 4 Front: [ 26 |  7 ]   Back: [  8 | 25 ]
                 - - - - - -         - - - - - -
                 [ 18 | 15 ]         [ 16 | 17 ] ← centerfold
""",
    "A7": """A7 BOOKLET ON A4 PAPER (74.25 × 105 mm)

Printer Settings
  1. Open  <prefix>-a4-booklet.pdf
  2. Paper size: A4, Orientation: LANDSCAPE
  3. Duplex (two-sided): Flip on SHORT edge
  4. Scale: 100% / Actual size
     (Do NOT select "Fit to page")

Assembly (2 straight cuts — Cut-and-Stack!)
  1. Keep the printed stack in order.
     Sheet 1 (Front/Back Cover in Top-Left) on top.
  2. Make 2 straight cuts along the faint dashed
     lines (1 horizontal + 1 vertical) to get
     4 piles: Top-Left, Top-Right,
              Bottom-Left, Bottom-Right.
  3. Stack in Z-order (keep each pile's order):
     TL  on top of  TR  on top of  BL  on top of  BR.
  4. Fold in half vertically along the center
     fold ticks (Cover out) & staple twice.

Example — 32-page A7 booklet (2 A4 sheets):
  Sheet 1 Front: [32| 1] : [28| 5]
                 - - - - + - - - -
                 [24| 9] : [20|13]
  Sheet 1 Back:  [ 6|27] : [ 2|31]   (mirrored!)
                 - - - - + - - - -
                 [14|19] : [10|23]
  (Sheet 2 BL Back holds centerfold [16 | 17])
""",
}


def enable_windows_dpi_awareness() -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


def open_path_in_os(path: Path) -> None:
    if not path.exists():
        return
    try:
        if sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception as exc:
        messagebox.showerror("Open Failed", str(exc))


class BookletWorker(threading.Thread):
    """Dedicated background worker thread owning the single Playwright BookletEngine instance."""

    def __init__(self, cmd_queue: "queue.Queue[tuple]", evt_queue: "queue.Queue[tuple]") -> None:
        super().__init__(daemon=True)
        self.cmd_queue = cmd_queue
        self.evt_queue = evt_queue
        self.engine = BookletEngine()

    def run(self) -> None:
        try:
            while True:
                item = self.cmd_queue.get()
                kind = item[0]
                if kind == "quit":
                    break
                try:
                    if kind == "load":
                        _, source, size, req_id = item
                        raw_md, default_prefix = load_markdown(source)
                        sections = parse_markdown(raw_md)
                        detected = detect_script_and_defaults(raw_md, default_prefix, booklet_size=size)
                        self.evt_queue.put(("loaded", req_id, raw_md, default_prefix, sections, detected))

                    elif kind == "layout_and_preview":
                        _, sections, cfg, mode, index, max_w, max_h, req_id = item
                        stats = self.engine.layout(sections, cfg)
                        png, resolved_idx = self._render(stats, mode, index, max_w, max_h)
                        self.evt_queue.put(("preview", req_id, stats, mode, resolved_idx, png))

                    elif kind == "preview_only":
                        _, stats, mode, index, max_w, max_h, req_id = item
                        png, resolved_idx = self._render(stats, mode, index, max_w, max_h)
                        self.evt_queue.put(("preview_only", req_id, mode, resolved_idx, png))

                    elif kind == "autofit":
                        _, sections, cfg, mode, index, max_w, max_h, req_id = item
                        new_cfg, stats = self.engine.auto_fit(sections, cfg)
                        png, resolved_idx = self._render(stats, mode, index, max_w, max_h)
                        self.evt_queue.put(("autofitted", req_id, new_cfg, stats, mode, resolved_idx, png))

                    elif kind == "export":
                        _, sections, cfg, out_dir, prefix, req_id = item
                        self.engine.layout(sections, cfg)
                        out_single, out_a4, stats = self.engine.export_pdfs(Path(out_dir), prefix)
                        self.evt_queue.put(("exported", req_id, out_single, out_a4, stats))
                except Exception as exc:
                    self.evt_queue.put(("error", kind, str(exc)))
        finally:
            self.engine.close()

    def _render(self, stats: BookletStats, mode: str, index: int, max_w: int, max_h: int) -> Tuple[bytes, int]:
        if mode == "page":
            idx = max(1, min(index, stats.target_pages))
            w = min(max_w, int(max_h / 1.4142))
            png = self.engine.screenshot_page(idx, max_width_px=w)
            return png, idx
        side = "front" if mode == "a4_front" else "back"
        idx = max(1, min(index, max(1, stats.a4_sheets)))
        png = self.engine.screenshot_a4_sheet(idx, side=side, max_width_px=max_w, max_height_px=max_h)
        return png, idx


class BookletApp:
    def __init__(self, root: tk.Tk, initial_source: Optional[str] = None, initial_size: str = "A6") -> None:
        self.root = root
        self.root.title("Booklet PDF Generator — A5 / A6 / A7 on A4")
        self.root.geometry("1180x780")
        self.root.minsize(980, 640)
        self.root.configure(bg=BG)

        self.cmd_queue: "queue.Queue[tuple]" = queue.Queue()
        self.evt_queue: "queue.Queue[tuple]" = queue.Queue()
        self.worker = BookletWorker(self.cmd_queue, self.evt_queue)
        self.worker.start()

        self.sections: List[Tuple[int, str, List[List[str]]]] = []
        self.raw_md: str = ""
        self.detected: dict = {}
        self.stats: Optional[BookletStats] = None
        self.last_out_a4: Optional[Path] = None
        self.last_out_dir: Optional[Path] = None
        self.preview_photo: Optional[tk.PhotoImage] = None
        self._req_counter = 0
        self._latest_layout_req = 0
        self._debounce_job: Optional[str] = None
        self._busy = False
        self._suppress_trace = False
        self._font_label_to_css = {lbl: css for lbl, css in FONT_PRESETS}

        sz_key = initial_size.upper() if initial_size.upper() in BOOKLET_SIZES else "A6"
        spec = get_size_spec(sz_key)

        self.var_size = tk.StringVar(value=sz_key)
        self.var_size_summary = tk.StringVar(value=spec["summary"])
        self.var_source = tk.StringVar(value=initial_source or "")
        self.var_detect_badge = tk.StringVar(value="No Markdown loaded yet — pick a file or paste a GitHub URL.")
        self.var_out_dir = tk.StringVar(value=str(Path.cwd()))
        self.var_prefix = tk.StringVar(value="booklet")

        self.var_font_size = tk.DoubleVar(value=spec["default_font_size_pt"])
        self.var_line_height = tk.DoubleVar(value=spec["default_line_height"])
        self.var_font_choice = tk.StringVar(value=FONT_PRESETS[0][0])
        self.var_margin_inner = tk.DoubleVar(value=spec["margin_inner_mm"])
        self.var_margin_outer = tk.DoubleVar(value=spec["margin_outer_mm"])
        self.var_include_toc = tk.BooleanVar(value=True)
        self.var_toc_per_page = tk.IntVar(value=spec["toc_per_page"])
        self.var_include_back = tk.BooleanVar(value=True)
        self.var_auto_apply_detected = tk.BooleanVar(value=True)

        self.var_title = tk.StringVar(value="My Booklet")
        self.var_subtitle = tk.StringVar(value="")
        self.var_invocation = tk.StringVar(value="")
        self.var_edition = tk.StringVar(value=f"Pocket Edition ({sz_key})")
        self.var_item_label = tk.StringVar(value="sections")
        self.var_header_left = tk.StringVar(value="")
        self.var_header_right = tk.StringVar(value="")
        self.var_toc_heading = tk.StringVar(value="Contents")
        self.var_toc_cont = tk.StringVar(value="cont.")
        self.var_back_inv = tk.StringVar(value="")
        self.var_back_quote = tk.StringVar(value="")
        self.var_lang = tk.StringVar(value="hi")

        self.var_view_mode = tk.StringVar(value="page")  # page | a4_front | a4_back
        self.var_page_idx = tk.IntVar(value=1)
        self.var_page_total_lbl = tk.StringVar(value="/ —")
        self.var_preview_caption = tk.StringVar(value="Load a Markdown file to see a live preview.")
        self.var_status = tk.StringVar(value="Ready.")
        self.var_stat_pages = tk.StringVar(value="—")
        self.var_stat_sheets = tk.StringVar(value="—")
        self.var_stat_blanks = tk.StringVar(value="—")

        self._configure_styles()
        self._build_ui()
        self._update_guide_text(sz_key)
        self._bind_live_traces()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(80, self._poll_events)

        if initial_source:
            self.root.after(150, self._on_load)

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=BG, foreground=TEXT, font=("Segoe UI", 9))
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=SURFACE, relief="solid", borderwidth=1)
        style.configure("TLabel", background=BG, foreground=TEXT)
        style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=("Segoe UI", 8))
        style.configure("CardLabel.TLabel", background=SURFACE, foreground=TEXT)
        style.configure("CardTitle.TLabel", background=SURFACE, foreground=ACCENT, font=("Segoe UI", 9, "bold"))
        style.configure("Heading.TLabel", background=BG, foreground=ACCENT, font=("Segoe UI", 12, "bold"))
        style.configure("Badge.TLabel", background=BG, foreground=MUTED, font=("Segoe UI", 8, "italic"))
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(10, 5), font=("Segoe UI", 9))
        style.map("TNotebook.Tab", background=[("selected", SURFACE)], foreground=[("selected", ACCENT)])
        style.configure("Primary.TButton", background=ACCENT, foreground="#ffffff", font=("Segoe UI", 9, "bold"), padding=(12, 6), borderwidth=0)
        style.map("Primary.TButton", background=[("active", ACCENT_HOVER), ("disabled", "#a88f8f")])
        style.configure("AutoFit.TButton", background="#f4eadb", foreground=ACCENT, font=("Segoe UI", 9, "bold"), padding=(10, 5))
        style.map("AutoFit.TButton", background=[("active", "#e9dac3")])
        style.configure("TLabelframe", background=BG, bordercolor=BORDER)
        style.configure("TLabelframe.Label", background=BG, foreground=ACCENT, font=("Segoe UI", 9, "bold"))

    def _build_ui(self) -> None:
        top = ttk.Frame(self.root, padding=(12, 8, 12, 4))
        top.pack(fill="x")
        ttk.Label(top, text="Booklet PDF Generator", style="Heading.TLabel").pack(side="left")
        ttk.Label(top, text="  •  A5 / A6 / A7 imposed on A4 paper", style="Muted.TLabel").pack(side="left", pady=(3, 0))
        ttk.Label(top, textvariable=self.var_status, style="Muted.TLabel").pack(side="right", pady=(3, 0))

        paned = ttk.PanedWindow(self.root, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=10, pady=(4, 10))

        left = ttk.Frame(paned, padding=(2, 2, 8, 2))
        right = ttk.Frame(paned, padding=(8, 2, 2, 2))
        paned.add(left, weight=2)
        paned.add(right, weight=3)

        self._build_left_panel(left)
        self._build_right_panel(right)

    def _build_left_panel(self, parent: ttk.Frame) -> None:
        src_box = ttk.LabelFrame(parent, text="1. Source Markdown (local .md or GitHub URL)", padding=8)
        src_box.pack(fill="x", pady=(0, 8))

        row = ttk.Frame(src_box)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.var_source).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ttk.Button(row, text="Browse…", command=self._browse_input, width=9).pack(side="left", padx=(0, 4))
        self.btn_load = ttk.Button(row, text="Load", style="Primary.TButton", command=self._on_load, width=7)
        self.btn_load.pack(side="left")

        badge_row = ttk.Frame(src_box)
        badge_row.pack(fill="x", pady=(5, 0))
        ttk.Label(badge_row, textvariable=self.var_detect_badge, style="Badge.TLabel").pack(side="left")
        ttk.Checkbutton(badge_row, text="Auto-fill labels", variable=self.var_auto_apply_detected).pack(side="right")

        nb = ttk.Notebook(parent)
        nb.pack(fill="both", expand=True, pady=(0, 8))

        tab_layout = ttk.Frame(nb, padding=10)
        tab_cover = ttk.Frame(nb, padding=10)
        tab_guide = ttk.Frame(nb, padding=8)
        nb.add(tab_layout, text="Layout & Smart Fit")
        nb.add(tab_cover, text="Cover & Text")
        nb.add(tab_guide, text="Print Guide")

        self._build_layout_tab(tab_layout)
        self._build_cover_tab(tab_cover)
        self._build_guide_tab(tab_guide)

        out_box = ttk.LabelFrame(parent, text="2. Output & Export", padding=8)
        out_box.pack(fill="x")

        out_row = ttk.Frame(out_box)
        out_row.pack(fill="x", pady=(0, 5))
        ttk.Label(out_row, text="Folder:", width=7).pack(side="left")
        ttk.Entry(out_row, textvariable=self.var_out_dir).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ttk.Button(out_row, text="Browse…", command=self._browse_output, width=9).pack(side="left")

        pfx_row = ttk.Frame(out_box)
        pfx_row.pack(fill="x", pady=(0, 8))
        ttk.Label(pfx_row, text="Prefix:", width=7).pack(side="left")
        ttk.Entry(pfx_row, textvariable=self.var_prefix).pack(side="left", fill="x", expand=True)

        btn_row = ttk.Frame(out_box)
        btn_row.pack(fill="x")
        self.btn_refresh = ttk.Button(btn_row, text="Refresh Preview", command=self._trigger_layout_preview)
        self.btn_refresh.pack(side="left", padx=(0, 6))
        self.btn_export = ttk.Button(btn_row, text="Export Booklet PDFs", style="Primary.TButton", command=self._on_export)
        self.btn_export.pack(side="left", fill="x", expand=True)

        quick_row = ttk.Frame(out_box)
        quick_row.pack(fill="x", pady=(6, 0))
        self.btn_open_a4 = ttk.Button(
            quick_row, text="Open A4 PDF",
            command=lambda: self.last_out_a4 and open_path_in_os(self.last_out_a4),
            state="disabled",
        )
        self.btn_open_a4.pack(side="left", expand=True, fill="x", padx=(0, 4))
        self.btn_open_folder = ttk.Button(
            quick_row, text="Open Folder",
            command=lambda: self.last_out_dir and open_path_in_os(self.last_out_dir),
            state="disabled",
        )
        self.btn_open_folder.pack(side="left", expand=True, fill="x", padx=(4, 0))

    def _build_layout_tab(self, tab: ttk.Frame) -> None:
        # Booklet size selector (A5 / A6 / A7)
        sz_frame = ttk.Frame(tab)
        sz_frame.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 2))
        ttk.Label(sz_frame, text="Booklet Size:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 8))
        for sz in ("A5", "A6", "A7"):
            ttk.Radiobutton(
                sz_frame,
                text=f"{sz}",
                value=sz,
                variable=self.var_size,
                command=self._on_size_change,
            ).pack(side="left", padx=6)

        ttk.Label(tab, textvariable=self.var_size_summary, style="Muted.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )

        # Font size
        ttk.Label(tab, text="Body Font Size (pt)").grid(row=2, column=0, sticky="w", pady=(0, 2))
        fs_row = ttk.Frame(tab)
        fs_row.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 7))
        self.scale_font = ttk.Scale(fs_row, from_=5.2, to=15.0, variable=self.var_font_size, orient="horizontal")
        self.scale_font.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.spin_font = ttk.Spinbox(fs_row, from_=5.2, to=15.0, increment=0.1, textvariable=self.var_font_size, width=6, format="%.1f")
        self.spin_font.pack(side="left")

        # Line spacing
        ttk.Label(tab, text="Line Spacing").grid(row=4, column=0, sticky="w", pady=(0, 2))
        lh_row = ttk.Frame(tab)
        lh_row.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(0, 7))
        ttk.Scale(lh_row, from_=1.18, to=1.80, variable=self.var_line_height, orient="horizontal").pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Spinbox(lh_row, from_=1.18, to=1.80, increment=0.02, textvariable=self.var_line_height, width=6, format="%.2f").pack(side="left")

        # Font family
        ttk.Label(tab, text="Font Style").grid(row=6, column=0, sticky="w", pady=(0, 2))
        ttk.Combobox(tab, textvariable=self.var_font_choice, values=[lbl for lbl, _ in FONT_PRESETS], state="readonly").grid(
            row=7, column=0, columnspan=2, sticky="ew", pady=(0, 7)
        )

        # Margins
        m_row = ttk.Frame(tab)
        m_row.grid(row=8, column=0, columnspan=2, sticky="ew", pady=(0, 7))
        ttk.Label(m_row, text="Spine Gutter (mm):").pack(side="left")
        ttk.Spinbox(m_row, from_=4.0, to=24.0, increment=0.5, textvariable=self.var_margin_inner, width=5, format="%.1f").pack(side="left", padx=(4, 14))
        ttk.Label(m_row, text="Outer (mm):").pack(side="left")
        ttk.Spinbox(m_row, from_=3.0, to=20.0, increment=0.5, textvariable=self.var_margin_outer, width=5, format="%.1f").pack(side="left", padx=(4, 0))

        # TOC & Back Cover options
        opt_row = ttk.Frame(tab)
        opt_row.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(0, 9))
        ttk.Checkbutton(opt_row, text="Include TOC", variable=self.var_include_toc).pack(side="left", padx=(0, 8))
        ttk.Label(opt_row, text="Per page:").pack(side="left")
        ttk.Spinbox(opt_row, from_=6, to=36, textvariable=self.var_toc_per_page, width=4).pack(side="left", padx=(4, 12))
        ttk.Checkbutton(opt_row, text="Back cover", variable=self.var_include_back).pack(side="left")

        # Live Booklet Stats Card
        card = ttk.Frame(tab, style="Card.TFrame", padding=10)
        card.grid(row=10, column=0, columnspan=2, sticky="ew", pady=(0, 9))
        ttk.Label(card, text="Live Booklet Summary", style="CardTitle.TLabel").pack(anchor="w", pady=(0, 4))
        ttk.Label(card, textvariable=self.var_stat_pages, style="CardLabel.TLabel").pack(anchor="w")
        ttk.Label(card, textvariable=self.var_stat_sheets, style="CardLabel.TLabel").pack(anchor="w", pady=(2, 0))
        self.lbl_stat_blanks = tk.Label(card, textvariable=self.var_stat_blanks, bg=SURFACE, fg=MUTED, font=("Segoe UI", 9, "bold"), anchor="w")
        self.lbl_stat_blanks.pack(fill="x", pady=(4, 0))

        # Auto-Fit button
        self.btn_autofit = ttk.Button(tab, text="✦ Auto-Fit Font Size to Exact Booklet (0 Blanks)", style="AutoFit.TButton", command=self._on_autofit)
        self.btn_autofit.grid(row=11, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        ttk.Label(tab, text="Fills an exact multiple of 4 (A5), 8 (A6), or 16 (A7) pages.", style="Muted.TLabel").grid(
            row=12, column=0, columnspan=2, sticky="w"
        )

        tab.columnconfigure(0, weight=1)
        tab.columnconfigure(1, weight=1)

    def _build_cover_tab(self, tab: ttk.Frame) -> None:
        fields = [
            ("Cover Title (use | for breaks):", self.var_title),
            ("Cover Subtitle:", self.var_subtitle),
            ("Top Invocation:", self.var_invocation),
            ("Edition Footer:", self.var_edition),
            ("Item Label (plural):", self.var_item_label),
            ("Header Left (even pages):", self.var_header_left),
            ("Header Right (odd pages):", self.var_header_right),
            ("TOC Heading:", self.var_toc_heading),
            ("TOC Continued Label:", self.var_toc_cont),
            ("Back Invocation:", self.var_back_inv),
            ("Back Quote (use | for breaks):", self.var_back_quote),
        ]
        for r, (label, var) in enumerate(fields):
            ttk.Label(tab, text=label).grid(row=r, column=0, sticky="w", pady=2, padx=(0, 6))
            ttk.Entry(tab, textvariable=var).grid(row=r, column=1, sticky="ew", pady=2)

        ttk.Button(tab, text="Re-apply Auto-Detected Defaults", command=self._apply_detected_defaults).grid(
            row=len(fields), column=0, columnspan=2, sticky="ew", pady=(10, 0)
        )
        tab.columnconfigure(1, weight=1)

    def _build_guide_tab(self, tab: ttk.Frame) -> None:
        self.guide_text = tk.Text(
            tab, wrap="word", bg=SURFACE, fg=TEXT, font=("Consolas", 8),
            relief="solid", borderwidth=1, padx=10, pady=10,
        )
        self.guide_text.pack(fill="both", expand=True)

    def _update_guide_text(self, size: str) -> None:
        self.guide_text.configure(state="normal")
        self.guide_text.delete("1.0", "end")
        self.guide_text.insert("1.0", PRINT_GUIDES.get(size, PRINT_GUIDES["A6"]))
        self.guide_text.configure(state="disabled")

    def _build_right_panel(self, parent: ttk.Frame) -> None:
        top_bar = ttk.Frame(parent)
        top_bar.pack(fill="x", pady=(0, 6))

        mode_frame = ttk.LabelFrame(top_bar, text="Preview Mode", padding=(6, 3))
        mode_frame.pack(side="left", padx=(0, 10))
        self.rb_single = ttk.Radiobutton(
            mode_frame, text=f"{self.var_size.get()} Page", value="page",
            variable=self.var_view_mode, command=self._on_mode_change,
        )
        self.rb_single.pack(side="left", padx=4)
        ttk.Radiobutton(mode_frame, text="A4 Front", value="a4_front", variable=self.var_view_mode, command=self._on_mode_change).pack(side="left", padx=4)
        ttk.Radiobutton(mode_frame, text="A4 Back", value="a4_back", variable=self.var_view_mode, command=self._on_mode_change).pack(side="left", padx=4)

        nav = ttk.LabelFrame(top_bar, text="Navigate", padding=(6, 3))
        nav.pack(side="left", fill="x", expand=True)
        ttk.Button(nav, text="◀", width=3, command=lambda: self._step_page(-1)).pack(side="left")
        self.spin_page = ttk.Spinbox(nav, from_=1, to=999, textvariable=self.var_page_idx, width=4, command=self._on_page_spin)
        self.spin_page.pack(side="left", padx=(4, 2))
        self.spin_page.bind("<Return>", lambda _e: self._on_page_spin())
        ttk.Label(nav, textvariable=self.var_page_total_lbl, width=5).pack(side="left")
        ttk.Button(nav, text="▶", width=3, command=lambda: self._step_page(1)).pack(side="left", padx=(0, 8))
        ttk.Button(nav, text="Cover", width=6, command=self._jump_cover).pack(side="left", padx=2)
        ttk.Button(nav, text="TOC", width=5, command=self._jump_toc).pack(side="left", padx=2)
        ttk.Button(nav, text="Center", width=6, command=self._jump_center).pack(side="left", padx=2)

        canvas_wrap = ttk.Frame(parent)
        canvas_wrap.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(canvas_wrap, bg=DESK, highlightthickness=1, highlightbackground=BORDER)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_canvas_resize)

        cap_bar = ttk.Frame(parent, padding=(2, 5, 2, 0))
        cap_bar.pack(fill="x")
        ttk.Label(cap_bar, textvariable=self.var_preview_caption, style="Muted.TLabel").pack(side="left")

    def _bind_live_traces(self) -> None:
        for v in (
            self.var_font_size, self.var_line_height, self.var_font_choice,
            self.var_margin_inner, self.var_margin_outer,
            self.var_include_toc, self.var_toc_per_page, self.var_include_back,
        ):
            v.trace_add("write", lambda *_: self._schedule_debounced_refresh())

    def _schedule_debounced_refresh(self) -> None:
        if self._suppress_trace or not self.sections:
            return
        if self._debounce_job is not None:
            self.root.after_cancel(self._debounce_job)
        self._debounce_job = self.root.after(450, self._trigger_layout_preview)

    def _on_size_change(self) -> None:
        sz = self.var_size.get()
        spec = get_size_spec(sz)
        self._suppress_trace = True
        try:
            self.var_size_summary.set(spec["summary"])
            self.var_font_size.set(spec["default_font_size_pt"])
            self.var_line_height.set(spec["default_line_height"])
            self.var_margin_inner.set(spec["margin_inner_mm"])
            self.var_margin_outer.set(spec["margin_outer_mm"])
            self.var_toc_per_page.set(spec["toc_per_page"])
            # Update edition tag suffix e.g. (A6) -> (A5)
            ed = self.var_edition.get()
            new_ed = re.sub(r"\((A5|A6|A7)\)", f"({sz})", ed)
            if new_ed == ed and f"({sz})" not in ed:
                new_ed = f"{ed} ({sz})" if ed else f"Pocket Edition ({sz})"
            self.var_edition.set(new_ed)
            self.rb_single.configure(text=f"{sz} Page")
            self.scale_font.configure(from_=spec["min_font_pt"], to=spec["max_font_pt"])
            self.spin_font.configure(from_=spec["min_font_pt"], to=spec["max_font_pt"])
            self._update_guide_text(sz)
        finally:
            self._suppress_trace = False
        self.var_page_idx.set(1)
        if self.sections:
            self._trigger_layout_preview()

    def _current_font_css(self) -> str:
        return self._font_label_to_css.get(self.var_font_choice.get(), DEFAULT_FONTS["devanagari"])

    def _build_config(self) -> BookletConfig:
        sz = self.var_size.get()
        spec = get_size_spec(sz)

        def safe_float(var: tk.DoubleVar, fallback: float) -> float:
            try:
                return float(var.get())
            except tk.TclError:
                return fallback

        def safe_int(var: tk.IntVar, fallback: int) -> int:
            try:
                return max(4, int(var.get()))
            except tk.TclError:
                return fallback

        return BookletConfig(
            booklet_size=sz,
            title=self.var_title.get().strip() or "Booklet",
            subtitle=self.var_subtitle.get().strip(),
            invocation=self.var_invocation.get().strip(),
            header_left=self.var_header_left.get().strip(),
            header_right=self.var_header_right.get().strip(),
            toc_heading=self.var_toc_heading.get().strip() or "Contents",
            toc_cont_label=self.var_toc_cont.get().strip() or "cont.",
            toc_items_per_page=safe_int(self.var_toc_per_page, spec["toc_per_page"]),
            include_toc=bool(self.var_include_toc.get()),
            item_label=self.var_item_label.get().strip() or "sections",
            cover_edition=self.var_edition.get().strip(),
            back_invocation=self.var_back_inv.get().strip(),
            back_quote=self.var_back_quote.get().strip(),
            include_back_cover=bool(self.var_include_back.get()),
            font_family=self._current_font_css(),
            font_size_pt=round(safe_float(self.var_font_size, spec["default_font_size_pt"]), 2),
            line_height=round(safe_float(self.var_line_height, spec["default_line_height"]), 2),
            margin_inner_mm=round(safe_float(self.var_margin_inner, spec["margin_inner_mm"]), 1),
            margin_outer_mm=round(safe_float(self.var_margin_outer, spec["margin_outer_mm"]), 1),
            margin_top_mm=spec["margin_top_mm"],
            margin_bottom_mm=spec["margin_bottom_mm"],
            lang=self.var_lang.get() or "hi",
        )

    def _compute_preview_dims(self) -> Tuple[int, int]:
        cw = self.canvas.winfo_width()
        ch = self.canvas.winfo_height()
        if cw < 120 or ch < 120:
            return (540, 560)
        return (max(260, min(cw - 44, 760)), max(280, min(ch - 40, 680)))

    def _next_req(self) -> int:
        self._req_counter += 1
        return self._req_counter

    def _set_busy(self, busy: bool, message: str) -> None:
        self._busy = busy
        self.var_status.set(message)
        state = "disabled" if busy else "normal"
        for btn in (self.btn_load, self.btn_autofit, self.btn_export, self.btn_refresh):
            btn.configure(state=state)

    def _browse_input(self) -> None:
        path = filedialog.askopenfilename(
            title="Select Markdown File",
            filetypes=[("Markdown files", "*.md *.markdown *.txt"), ("All files", "*.*")],
        )
        if path:
            self.var_source.set(path)
            self._on_load()

    def _browse_output(self) -> None:
        folder = filedialog.askdirectory(title="Select Output Folder")
        if folder:
            self.var_out_dir.set(folder)

    def _on_load(self) -> None:
        src = self.var_source.get().strip()
        if not src:
            messagebox.showinfo("Select Source", "Please choose a local Markdown file or paste a GitHub URL.")
            return
        self._set_busy(True, "Loading Markdown…")
        self.cmd_queue.put(("load", src, self.var_size.get(), self._next_req()))

    def _apply_detected_defaults(self) -> None:
        if not self.detected:
            return
        d = self.detected
        sz = self.var_size.get()
        self._suppress_trace = True
        try:
            self.var_lang.set(d.get("lang", "hi"))
            self.var_title.set(d.get("title", "Booklet"))
            self.var_subtitle.set(d.get("subtitle", ""))
            self.var_invocation.set(d.get("invocation", ""))
            self.var_header_left.set(d.get("header_left", ""))
            self.var_header_right.set(d.get("header_right", ""))
            self.var_toc_heading.set(d.get("toc_heading", "Contents"))
            self.var_toc_cont.set(d.get("toc_cont_label", "cont."))
            self.var_item_label.set(d.get("item_label", "sections"))
            ed = re.sub(r"\((A5|A6|A7)\)", f"({sz})", d.get("cover_edition", f"Pocket Edition ({sz})"))
            self.var_edition.set(ed)
            self.var_back_inv.set(d.get("back_invocation", ""))
            self.var_back_quote.set(d.get("back_quote", ""))
            target_css = d.get("font_family", "")
            for lbl, css in FONT_PRESETS:
                if css == target_css:
                    self.var_font_choice.set(lbl)
                    break
        finally:
            self._suppress_trace = False
        if self.sections:
            self._trigger_layout_preview()

    def _trigger_layout_preview(self) -> None:
        if not self.sections:
            return
        if self._debounce_job is not None:
            self.root.after_cancel(self._debounce_job)
            self._debounce_job = None
        cfg = self._build_config()
        req_id = self._next_req()
        self._latest_layout_req = req_id
        max_w, max_h = self._compute_preview_dims()
        self.var_status.set("Updating preview…")
        self.cmd_queue.put((
            "layout_and_preview", self.sections, cfg,
            self.var_view_mode.get(), int(self.var_page_idx.get() or 1), max_w, max_h, req_id,
        ))

    def _trigger_preview_only(self) -> None:
        if not self.stats:
            return
        req_id = self._next_req()
        self._latest_layout_req = req_id
        max_w, max_h = self._compute_preview_dims()
        self.var_status.set("Rendering page…")
        self.cmd_queue.put((
            "preview_only", self.stats,
            self.var_view_mode.get(), int(self.var_page_idx.get() or 1), max_w, max_h, req_id,
        ))

    def _on_autofit(self) -> None:
        if not self.sections:
            messagebox.showinfo("Load First", "Load a Markdown file before running Auto-Fit.")
            return
        self._set_busy(True, f"Auto-fitting {self.var_size.get()} booklet…")
        cfg = self._build_config()
        req_id = self._next_req()
        self._latest_layout_req = req_id
        max_w, max_h = self._compute_preview_dims()
        self.cmd_queue.put((
            "autofit", self.sections, cfg,
            self.var_view_mode.get(), int(self.var_page_idx.get() or 1), max_w, max_h, req_id,
        ))

    def _on_export(self) -> None:
        if not self.sections:
            messagebox.showinfo("Load First", "Load a Markdown file before exporting PDFs.")
            return
        out_dir = self.var_out_dir.get().strip() or str(Path.cwd())
        prefix = self.var_prefix.get().strip() or "booklet"
        cfg = self._build_config()
        self._set_busy(True, f"Exporting {cfg.booklet_size} + A4 PDFs…")
        self.cmd_queue.put(("export", self.sections, cfg, out_dir, prefix, self._next_req()))

    def _on_mode_change(self) -> None:
        if not self.stats:
            return
        self.var_page_idx.set(1)
        self._update_nav_bounds()
        self._trigger_preview_only()

    def _step_page(self, delta: int) -> None:
        if not self.stats:
            return
        limit = self._current_max_index()
        self.var_page_idx.set(max(1, min(limit, int(self.var_page_idx.get() or 1) + delta)))
        self._trigger_preview_only()

    def _on_page_spin(self) -> None:
        if not self.stats:
            return
        limit = self._current_max_index()
        try:
            cur = max(1, min(limit, int(self.var_page_idx.get())))
        except tk.TclError:
            cur = 1
        self.var_page_idx.set(cur)
        self._trigger_preview_only()

    def _jump_cover(self) -> None:
        if not self.stats:
            return
        self.var_view_mode.set("page")
        self.var_page_idx.set(1)
        self._update_nav_bounds()
        self._trigger_preview_only()

    def _jump_toc(self) -> None:
        if not self.stats:
            return
        self.var_view_mode.set("page")
        self.var_page_idx.set(2 if self.stats.toc_pages > 0 else 1)
        self._update_nav_bounds()
        self._trigger_preview_only()

    def _jump_center(self) -> None:
        if not self.stats:
            return
        self.var_view_mode.set("a4_back")
        self.var_page_idx.set(max(1, self.stats.a4_sheets))
        self._update_nav_bounds()
        self._trigger_preview_only()

    def _current_max_index(self) -> int:
        if not self.stats:
            return 1
        if self.var_view_mode.get() == "page":
            return max(1, self.stats.target_pages)
        return max(1, self.stats.a4_sheets)

    def _update_nav_bounds(self) -> None:
        mx = self._current_max_index()
        self.spin_page.configure(to=mx)
        self.var_page_total_lbl.set(f"/ {mx}")

    def _update_stats_ui(self, stats: BookletStats) -> None:
        self.stats = stats
        spec = get_size_spec(stats.booklet_size)
        self.var_stat_pages.set(
            f"{stats.booklet_size}: {stats.natural_pages} natural → {stats.target_pages} pages ({stats.toc_pages} TOC, {stats.content_pages} content)"
        )
        self.var_stat_sheets.set(
            f"Print: {stats.a4_sheets} A4 {spec['a4_orientation']} sheet(s)  •  flip {spec['flip_edge']}  •  {spec['cuts']} cut(s)"
        )
        if stats.blank_fillers == 0:
            self.var_stat_blanks.set("✓ 0 blank filler pages — Perfect fit!")
            self.lbl_stat_blanks.configure(fg=OK_GREEN)
        else:
            self.var_stat_blanks.set(f"⚠ {stats.blank_fillers} blank filler page(s) — click Auto-Fit to eliminate!")
            self.lbl_stat_blanks.configure(fg=WARN_AMBER)
        self._update_nav_bounds()

    def _show_preview_png(self, png_bytes: bytes, mode: str, idx: int) -> None:
        try:
            self.preview_photo = tk.PhotoImage(data=png_bytes)
        except Exception as exc:
            self.var_preview_caption.set(f"Preview decode error: {exc}")
            return
        self._draw_centered_image()

        if self.stats:
            spec = get_size_spec(self.stats.booklet_size)
            if mode == "page":
                label = "Front Cover" if idx == 1 else (
                    "Back Cover" if (self.var_include_back.get() and idx == self.stats.target_pages)
                    else f"{self.stats.booklet_size} Page {idx} of {self.stats.target_pages}"
                )
                self.var_preview_caption.set(
                    f"{label}  •  {spec['page_w_mm']} × {spec['page_h_mm']} mm  •  Font {self.stats.font_size_pt:.1f} pt"
                )
            else:
                side = "front" if mode == "a4_front" else "back"
                summary = format_sheet_summary(self.stats.sheet_map[idx - 1], side, self.stats.booklet_size)
                extra = "  ← centerfold!" if (side == "back" and idx == self.stats.a4_sheets) else ""
                self.var_preview_caption.set(
                    f"A4 {spec['a4_orientation']} Sheet {idx} ({side.title()})  •  {summary}{extra}"
                )

    def _draw_centered_image(self) -> None:
        if self.preview_photo is None:
            return
        cw = max(100, self.canvas.winfo_width())
        ch = max(100, self.canvas.winfo_height())
        iw = self.preview_photo.width()
        ih = self.preview_photo.height()
        x = (cw - iw) // 2
        y = (ch - ih) // 2
        self.canvas.delete("all")
        self.canvas.create_rectangle(x + 5, y + 5, x + iw + 5, y + ih + 5, fill="#cfc7bb", outline="")
        self.canvas.create_image(x, y, anchor="nw", image=self.preview_photo)
        self.canvas.create_rectangle(x, y, x + iw, y + ih, outline="#c0b6a8")

    def _on_canvas_resize(self, _event: Any) -> None:
        self._draw_centered_image()

    def _poll_events(self) -> None:
        try:
            while True:
                ev = self.evt_queue.get_nowait()
                kind = ev[0]

                if kind == "loaded":
                    _, _req_id, raw_md, default_prefix, sections, detected = ev
                    self.raw_md = raw_md
                    self.sections = sections
                    self.detected = detected
                    self.var_prefix.set(default_prefix)
                    self.var_detect_badge.set(
                        f"Loaded {len(sections)} sections  •  Detected script: {detected['script'].title()} ({detected['lang']})"
                    )
                    self._set_busy(False, "Loaded. Building preview…")
                    if self.var_auto_apply_detected.get():
                        self._apply_detected_defaults()
                    else:
                        self._trigger_layout_preview()

                elif kind == "preview":
                    _, req_id, stats, mode, resolved_idx, png = ev
                    self._update_stats_ui(stats)
                    if req_id == self._latest_layout_req:
                        self.var_page_idx.set(resolved_idx)
                        self._show_preview_png(png, mode, resolved_idx)
                        self._set_busy(False, "Ready.")

                elif kind == "preview_only":
                    _, req_id, mode, resolved_idx, png = ev
                    if req_id == self._latest_layout_req:
                        self.var_page_idx.set(resolved_idx)
                        self._show_preview_png(png, mode, resolved_idx)
                        self._set_busy(False, "Ready.")

                elif kind == "autofitted":
                    _, _req_id, new_cfg, stats, mode, resolved_idx, png = ev
                    self._suppress_trace = True
                    try:
                        self.var_font_size.set(round(new_cfg.font_size_pt, 1))
                        self.var_line_height.set(round(new_cfg.line_height, 2))
                    finally:
                        self._suppress_trace = False
                    if self._debounce_job is not None:
                        self.root.after_cancel(self._debounce_job)
                        self._debounce_job = None
                    self._update_stats_ui(stats)
                    self.var_page_idx.set(resolved_idx)
                    self._show_preview_png(png, mode, resolved_idx)
                    self._set_busy(
                        False,
                        f"Auto-Fit ({stats.booklet_size}): {new_cfg.font_size_pt:.1f} pt → {stats.target_pages} pages ({stats.blank_fillers} blank)",
                    )

                elif kind == "exported":
                    _, _req_id, out_single, out_a4, stats = ev
                    spec = get_size_spec(stats.booklet_size)
                    self.last_out_a4 = out_a4
                    self.last_out_dir = out_a4.parent
                    self.btn_open_a4.configure(state="normal")
                    self.btn_open_folder.configure(state="normal")
                    self._update_stats_ui(stats)
                    self._set_busy(False, f"Exported {out_a4.name} ({stats.a4_sheets} A4 sheets)")
                    messagebox.showinfo(
                        "Export Complete",
                        f"Created:\n\n• {out_single.name} ({stats.target_pages} {stats.booklet_size} pages)\n"
                        f"• {out_a4.name} ({stats.a4_sheets} A4 {spec['a4_orientation']} sheets)\n\n"
                        f"Print duplex: flip on {spec['flip_edge']}, 100% scale ({spec['cuts']} cut(s)).\n"
                        "See the 'Print Guide' tab for step-by-step folding instructions!",
                    )

                elif kind == "error":
                    _, failed_kind, msg = ev
                    self._set_busy(False, f"Error during {failed_kind}")
                    messagebox.showerror("Error", msg)
        except queue.Empty:
            pass
        self.root.after(80, self._poll_events)

    def _on_close(self) -> None:
        self.cmd_queue.put(("quit",))
        self.root.destroy()


def main() -> None:
    enable_windows_dpi_awareness()
    root = tk.Tk()
    initial = sys.argv[1] if len(sys.argv) > 1 else None
    size = sys.argv[2] if len(sys.argv) > 2 else "A6"
    BookletApp(root, initial_source=initial, initial_size=size)
    root.mainloop()


if __name__ == "__main__":
    main()
