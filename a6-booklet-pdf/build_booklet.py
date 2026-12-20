"""
Convert a Markdown file (or GitHub URL) into:
  1. <prefix>-<size>-pages.pdf   — single A5, A6, or A7 pages
  2. <prefix>-a4-booklet.pdf    — print-ready A4 sheets pre-imposed for folding:
       • A5 (148.5 × 210 mm):  2-up on A4 Landscape (flip SHORT edge, 0 cuts, multiple of 4)
       • A6 (105 × 148.5 mm):  4-up on A4 Portrait  (flip LONG edge, 1 cut,  multiple of 8)
       • A7 (74.25 × 105 mm):  8-up on A4 Landscape (flip SHORT edge, 2 cuts, multiple of 16)

Uses headless Chromium via Playwright for exact WYSIWYG DOM pagination,
accurate complex-script shaping (Devanagari, Gurmukhi, Arabic, Latin, etc.),
and crisp PNG previews, plus pypdf for vector A4 imposition.
"""

from __future__ import annotations

import argparse
import html
import io
import math
import re
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from playwright.sync_api import Browser, Page, Playwright, sync_playwright
from pypdf import PageObject, PdfReader, PdfWriter, Transformation

# Exact ISO A-series conversion (1 in = 25.4 mm = 72 pt)
MM_TO_PT = 72.0 / 25.4

# Complete exact specs for printing A5, A6, and A7 booklets on A4 paper
BOOKLET_SIZES: Dict[str, dict] = {
    "A5": {
        "name": "A5",
        "page_w_mm": 148.5,
        "page_h_mm": 210.0,
        "a4_w_mm": 297.0,
        "a4_h_mm": 210.0,
        "a4_orientation": "Landscape",
        "flip_edge": "SHORT edge",
        "cols": 2,
        "rows": 1,
        "leaves_per_sheet": 1,
        "pages_per_a4_sheet": 4,
        "multiple_of": 4,
        "cuts": 0,
        "scale_factor": 1.4142,
        "default_font_size_pt": 11.4,
        "default_line_height": 1.46,
        "min_font_pt": 8.5,
        "max_font_pt": 15.0,
        "margin_inner_mm": 16.0,
        "margin_outer_mm": 11.5,
        "margin_top_mm": 15.5,
        "margin_bottom_mm": 15.5,
        "cover_inset_mm": 8.5,
        "cover_pad_v_mm": 16.0,
        "cover_pad_h_mm": 9.0,
        "cover_title_pt": 28.0,
        "cover_subtitle_pt": 13.5,
        "cover_inv_pt": 14.5,
        "cover_footer_pt": 10.5,
        "section_title_pt": 12.6,
        "section_num_pt": 11.2,
        "section_gap_mm": 5.0,
        "section_head_pb_mm": 2.4,
        "stanza_pb_mm": 2.5,
        "toc_heading_pt": 16.5,
        "toc_cont_pt": 13.0,
        "toc_row_pt": 10.2,
        "toc_num_w_mm": 7.5,
        "toc_gap_mm": 1.9,
        "toc_per_page": 20,
        "header_pt": 8.0,
        "footer_pt": 9.0,
        "back_inv_pt": 13.0,
        "back_quote_pt": 13.0,
        "back_meta_pt": 9.8,
        "ornament_w_cover": 135,
        "ornament_w_small": 96,
        "summary": "148.5 × 210 mm • A4 Landscape • 0 cuts (just fold & staple)",
    },
    "A6": {
        "name": "A6",
        "page_w_mm": 105.0,
        "page_h_mm": 148.5,
        "a4_w_mm": 210.0,
        "a4_h_mm": 297.0,
        "a4_orientation": "Portrait",
        "flip_edge": "LONG edge",
        "cols": 2,
        "rows": 2,
        "leaves_per_sheet": 2,
        "pages_per_a4_sheet": 8,
        "multiple_of": 8,
        "cuts": 1,
        "scale_factor": 1.0,
        "default_font_size_pt": 8.6,
        "default_line_height": 1.39,
        "min_font_pt": 7.2,
        "max_font_pt": 11.6,
        "margin_inner_mm": 12.5,
        "margin_outer_mm": 8.5,
        "margin_top_mm": 12.0,
        "margin_bottom_mm": 12.5,
        "cover_inset_mm": 6.0,
        "cover_pad_v_mm": 12.0,
        "cover_pad_h_mm": 6.0,
        "cover_title_pt": 21.0,
        "cover_subtitle_pt": 10.5,
        "cover_inv_pt": 11.5,
        "cover_footer_pt": 8.5,
        "section_title_pt": 9.8,
        "section_num_pt": 8.8,
        "section_gap_mm": 3.8,
        "section_head_pb_mm": 1.9,
        "stanza_pb_mm": 1.85,
        "toc_heading_pt": 12.5,
        "toc_cont_pt": 10.0,
        "toc_row_pt": 7.8,
        "toc_num_w_mm": 5.8,
        "toc_gap_mm": 1.35,
        "toc_per_page": 16,
        "header_pt": 6.4,
        "footer_pt": 7.2,
        "back_inv_pt": 10.0,
        "back_quote_pt": 9.8,
        "back_meta_pt": 7.8,
        "ornament_w_cover": 100,
        "ornament_w_small": 72,
        "summary": "105 × 148.5 mm • A4 Portrait • 1 horizontal cut (Cut-and-Stack)",
    },
    "A7": {
        "name": "A7",
        "page_w_mm": 74.25,
        "page_h_mm": 105.0,
        "a4_w_mm": 297.0,
        "a4_h_mm": 210.0,
        "a4_orientation": "Landscape",
        "flip_edge": "SHORT edge",
        "cols": 4,
        "rows": 2,
        "leaves_per_sheet": 4,
        "pages_per_a4_sheet": 16,
        "multiple_of": 16,
        "cuts": 2,
        "scale_factor": 0.7071,
        "default_font_size_pt": 6.4,
        "default_line_height": 1.34,
        "min_font_pt": 5.4,
        "max_font_pt": 8.8,
        "margin_inner_mm": 8.5,
        "margin_outer_mm": 5.2,
        "margin_top_mm": 8.6,
        "margin_bottom_mm": 9.0,
        "cover_inset_mm": 4.2,
        "cover_pad_v_mm": 8.0,
        "cover_pad_h_mm": 4.0,
        "cover_title_pt": 15.0,
        "cover_subtitle_pt": 7.6,
        "cover_inv_pt": 8.5,
        "cover_footer_pt": 6.2,
        "section_title_pt": 7.4,
        "section_num_pt": 6.6,
        "section_gap_mm": 2.7,
        "section_head_pb_mm": 1.3,
        "stanza_pb_mm": 1.3,
        "toc_heading_pt": 9.5,
        "toc_cont_pt": 7.6,
        "toc_row_pt": 5.9,
        "toc_num_w_mm": 4.4,
        "toc_gap_mm": 0.95,
        "toc_per_page": 16,
        "header_pt": 4.9,
        "footer_pt": 5.4,
        "back_inv_pt": 7.5,
        "back_quote_pt": 7.2,
        "back_meta_pt": 5.8,
        "ornament_w_cover": 72,
        "ornament_w_small": 52,
        "summary": "74.25 × 105 mm • A4 Landscape • 2 cuts (TL→TR→BL→BR stack)",
    },
}

DEFAULT_FONTS = {
    "devanagari": '"Nirmala UI", "Noto Sans Devanagari", "Segoe UI", "Kokila", "Mangal", sans-serif',
    "gurmukhi": '"Nirmala UI", "Raavi", "Noto Sans Gurmukhi", "Segoe UI", sans-serif',
    "latin": '"Georgia", "Segoe UI", "Noto Serif", serif',
}

FONT_PRESETS = [
    ("Nirmala UI (Clean Devanagari/Gurmukhi)", DEFAULT_FONTS["devanagari"]),
    ("Kokila (Traditional Devanagari Serif)", '"Kokila", "Nirmala UI", "Mangal", serif'),
    ("Utsaah (Compact Devanagari)", '"Utsaah", "Nirmala UI", "Mangal", sans-serif'),
    ("Raavi (Gurmukhi)", DEFAULT_FONTS["gurmukhi"]),
    ("Georgia (Classic Latin Serif)", DEFAULT_FONTS["latin"]),
    ("Segoe UI (Modern Sans)", '"Segoe UI", "Nirmala UI", sans-serif'),
]


def get_size_spec(booklet_size: str) -> dict:
    key = (booklet_size or "A6").upper()
    if key not in BOOKLET_SIZES:
        raise ValueError(f"Unsupported booklet size '{booklet_size}'. Choose from: A5, A6, A7.")
    return BOOKLET_SIZES[key]


@dataclass
class BookletConfig:
    booklet_size: str = "A6"
    title: str = "Booklet"
    subtitle: str = ""
    invocation: str = ""
    header_left: str = ""
    header_right: str = ""
    toc_heading: str = "Contents"
    toc_cont_label: str = "cont."
    toc_items_per_page: int = 16
    include_toc: bool = True
    item_label: str = "sections"
    cover_edition: str = "Pocket Edition (A6)"
    back_invocation: str = ""
    back_quote: str = ""
    include_back_cover: bool = True
    font_family: str = DEFAULT_FONTS["devanagari"]
    font_size_pt: float = 8.6
    line_height: float = 1.39
    margin_inner_mm: float = 12.5
    margin_outer_mm: float = 8.5
    margin_top_mm: float = 12.0
    margin_bottom_mm: float = 12.5
    lang: str = "hi"


@dataclass
class BookletStats:
    booklet_size: str = "A6"
    multiple_of: int = 8
    sections_count: int = 0
    toc_pages: int = 0
    content_pages: int = 0
    natural_pages: int = 0
    target_pages: int = 0
    blank_fillers: int = 0
    folded_leaves: int = 0
    a4_sheets: int = 0
    font_size_pt: float = 8.6
    line_height: float = 1.39
    sheet_map: List[dict] = field(default_factory=list)


def to_raw_github_url(url: str) -> str:
    """Convert a github.com/.../blob/... URL into its raw.githubusercontent.com equivalent."""
    m = re.match(r"^https?://github\.com/([^/]+)/([^/]+)/blob/([^/]+)/(.+)$", url)
    if m:
        owner, repo, branch, path = m.groups()
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}"
    return url


def load_markdown(source: str) -> Tuple[str, str]:
    """Load Markdown content from a local file path or HTTP(S) URL. Returns (text, default_prefix)."""
    src = source.strip()
    if re.match(r"^https?://", src):
        raw_url = to_raw_github_url(src)
        with urllib.request.urlopen(raw_url, timeout=30) as resp:
            text = resp.read().decode("utf-8")
        stem = Path(raw_url.split("?")[0]).stem or "booklet"
        return text, stem

    md_path = Path(src).expanduser().resolve()
    if not md_path.exists():
        raise FileNotFoundError(f"Input file not found: {md_path}")
    return md_path.read_text(encoding="utf-8"), md_path.stem


def parse_markdown(raw: str) -> List[Tuple[int, str, List[List[str]]]]:
    """
    Parse sections separated by `## ` headings (falls back to `# ` if no `## ` headings exist).
    Within each section, stanzas/paragraphs are split on blank lines.
    """
    lines = raw.splitlines()
    heading_prefix = "## " if any(ln.startswith("## ") for ln in lines) else "# "

    sections: List[Tuple[int, str, List[List[str]]]] = []
    cur_title: Optional[str] = None
    cur_lines: List[str] = []

    def flush() -> None:
        if cur_title is None:
            return
        body = "\n".join(cur_lines).strip()
        stanzas: List[List[str]] = []
        for block in re.split(r"\n\s*\n", body):
            block_lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
            if block_lines:
                stanzas.append(block_lines)
        sections.append((len(sections) + 1, cur_title, stanzas))

    for line in lines:
        if line.startswith(heading_prefix):
            flush()
            cur_title = line[len(heading_prefix):].strip()
            cur_lines = []
        else:
            cur_lines.append(line)
    flush()

    if not sections:
        raise ValueError(
            "No Markdown headings found. Use `## Heading` (or `# Heading`) to divide sections."
        )
    return sections


def detect_script_and_defaults(raw: str, default_prefix: str, booklet_size: str = "A6") -> Dict[str, str]:
    """Inspect Unicode script composition of the Markdown and return smart UI/CLI defaults."""
    sz = get_size_spec(booklet_size)["name"]
    deva = len(re.findall(r"[\u0900-\u097F]", raw))
    gurm = len(re.findall(r"[\u0A00-\u0A7F]", raw))
    latin = len(re.findall(r"[A-Za-z]", raw))

    pretty_title = default_prefix.replace("-", " ").replace("_", " ").title()
    is_gurbani = any(kw in raw for kw in ("नानक", "वाहेगुरु", "सतिनाम", "ਨਾਨਕ", "ਵਾਹਿਗੁਰੂ"))

    if gurm > deva and gurm > latin * 0.5:
        return {
            "script": "gurmukhi",
            "lang": "pa",
            "font_family": DEFAULT_FONTS["gurmukhi"],
            "title": "ਗੁਰਬਾਣੀ|ਸੰਗ੍ਰਹਿ" if is_gurbani else pretty_title,
            "subtitle": "ਪਵਿੱਤਰ ਸ਼ਬਦ ਤੇ ਬਾਣੀ ਸੰਗ੍ਰਹਿ" if is_gurbani else "",
            "invocation": "॥ ੴ ਸਤਿਨਾਮ ॥" if is_gurbani else "",
            "header_left": "॥ ਸਤਿਨਾਮ ਵਾਹਿਗੁਰੂ ॥" if is_gurbani else "",
            "header_right": "ਗੁਰਬਾਣੀ ਸੰਗ੍ਰਹਿ" if is_gurbani else pretty_title,
            "toc_heading": "ਤਤਕਰਾ",
            "toc_cont_label": "ਲੜੀਵਾਰ",
            "item_label": "ਸ਼ਬਦ" if is_gurbani else "ਹਿੱਸੇ",
            "cover_edition": f"ਪਾਕੇਟ ਐਡੀਸ਼ਨ ({sz})",
            "back_invocation": "॥ ਵਾਹਿਗੁਰੂ ॥" if is_gurbani else "",
            "back_quote": "ਨਾਨਕ ਨਾਮ ਜਹਾਜ ਹੈ|ਚੜ੍ਹੈ ਸੋ ਉਤਰੈ ਪਾਰ" if is_gurbani else "",
        }
    if deva >= latin * 0.5 and deva > 0:
        return {
            "script": "devanagari",
            "lang": "hi",
            "font_family": DEFAULT_FONTS["devanagari"],
            "title": "गुरबाणी|संग्रह" if is_gurbani else pretty_title,
            "subtitle": "पवित्र शबद एवं बाणी संकलन" if is_gurbani else "",
            "invocation": "॥ ੴ सतिनाम ॥" if is_gurbani else "",
            "header_left": "॥ सतिनाम वाहेगुरु ॥" if is_gurbani else "",
            "header_right": "गुरबाणी संग्रह" if is_gurbani else pretty_title,
            "toc_heading": "अनुक्रमणिका",
            "toc_cont_label": "क्रमशः",
            "item_label": "शबद" if is_gurbani else "अध्याय",
            "cover_edition": f"संकलन • पॉकेट संस्करण ({sz})",
            "back_invocation": "॥ वाहेगुरु ॥" if is_gurbani else "",
            "back_quote": "नानक नाम जहाज है|चढ़ै सो उतरै पार" if is_gurbani else "",
        }
    return {
        "script": "latin",
        "lang": "en",
        "font_family": DEFAULT_FONTS["latin"],
        "title": pretty_title,
        "subtitle": "",
        "invocation": "",
        "header_left": "",
        "header_right": pretty_title,
        "toc_heading": "Contents",
        "toc_cont_label": "cont.",
        "item_label": "sections",
        "cover_edition": f"Pocket Edition ({sz})",
        "back_invocation": "",
        "back_quote": "",
    }


def render_ornament_svg(width_px: int = 90) -> str:
    h_px = max(10, int(round(width_px * 0.2)))
    return (
        f'<svg width="{width_px}" height="{h_px}" viewBox="0 0 120 24" fill="none" '
        f'xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        f'<line x1="2" y1="12" x2="44" y2="12" stroke="#9a6b2f" stroke-width="0.9"/>'
        f'<path d="M48 12 L60 4 L72 12 L60 20 Z" stroke="#6b1d1d" stroke-width="1.1" fill="#f7f1e6"/>'
        f'<circle cx="60" cy="12" r="2.2" fill="#6b1d1d"/>'
        f'<line x1="76" y1="12" x2="118" y2="12" stroke="#9a6b2f" stroke-width="0.9"/>'
        f'</svg>'
    )


def format_multiline_html(text: str) -> str:
    normalized = text.replace("\\n", "\n").replace("|", "\n")
    return "<br/>".join(html.escape(part.strip()) for part in normalized.splitlines() if part.strip())


def format_invocation_html(text: str) -> str:
    return html.escape(text).replace("ੴ", '<span class="ikonkar">ੴ</span>')


def clean_one_line(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\\n", " ").replace("|", " ")).strip()


def compute_sheet_map(n_pages: int, booklet_size: str = "A6") -> List[dict]:
    """
    Compute exact Cut-and-Stack saddle-stitch imposition for A5, A6, or A7 on A4 paper.

    Each row represents one physical double-sided A4 sheet with a list of leaf placements:
      {"row": r (0=top..), "col": c (0=left..), "pages": (left_pg, right_pg)}
    """
    spec = get_size_spec(booklet_size)
    mult = spec["multiple_of"]
    if n_pages % mult != 0:
        raise ValueError(f"{spec['name']} page count must be a multiple of {mult}, got {n_pages}")

    sz = spec["name"]
    total_leaves = n_pages // 4
    rows: List[dict] = []

    def leaf_front(k: int) -> Tuple[int, int]:
        return (n_pages - 2 * k, 2 * k + 1)

    def leaf_back(k: int) -> Tuple[int, int]:
        return (2 * k + 2, n_pages - 2 * k - 1)

    if sz == "A5":
        # A4 Landscape (297×210 mm): 1 A4 folded leaf per sheet, 0 cuts! Flip on SHORT edge.
        for s in range(total_leaves):
            rows.append({
                "a4_sheet": s + 1,
                "front_slots": [{"row": 0, "col": 0, "pages": leaf_front(s)}],
                "back_slots": [{"row": 0, "col": 0, "pages": leaf_back(s)}],
                "front": {"top": leaf_front(s)},
                "back": {"top": leaf_back(s)},
            })
    elif sz == "A6":
        # A4 Portrait (210×297 mm): 2 A5 leaves stacked vertically, 1 horizontal cut. Flip on LONG edge.
        h = total_leaves // 2
        for s in range(h):
            k_top, k_bot = s, s + h
            rows.append({
                "a4_sheet": s + 1,
                "front_slots": [
                    {"row": 0, "col": 0, "pages": leaf_front(k_top)},
                    {"row": 1, "col": 0, "pages": leaf_front(k_bot)},
                ],
                "back_slots": [
                    {"row": 0, "col": 0, "pages": leaf_back(k_top)},
                    {"row": 1, "col": 0, "pages": leaf_back(k_bot)},
                ],
                "front": {"top": leaf_front(k_top), "bottom": leaf_front(k_bot)},
                "back": {"top": leaf_back(k_top), "bottom": leaf_back(k_bot)},
            })
    elif sz == "A7":
        # A4 Landscape (297×210 mm): 4 A6 leaves (2×2 grid), 2 cuts (TL->TR->BL->BR). Flip on SHORT edge!
        # CRITICAL: Mirror left/right leaf columns on the Back so every leaf backs itself when flipped!
        h = total_leaves // 4
        for s in range(h):
            k_tl = s
            k_tr = s + h
            k_bl = s + 2 * h
            k_br = s + 3 * h
            rows.append({
                "a4_sheet": s + 1,
                "front_slots": [
                    {"row": 0, "col": 0, "pages": leaf_front(k_tl)},
                    {"row": 0, "col": 1, "pages": leaf_front(k_tr)},
                    {"row": 1, "col": 0, "pages": leaf_front(k_bl)},
                    {"row": 1, "col": 1, "pages": leaf_front(k_br)},
                ],
                "back_slots": [
                    {"row": 0, "col": 0, "pages": leaf_back(k_tr)},  # backs Front TR
                    {"row": 0, "col": 1, "pages": leaf_back(k_tl)},  # backs Front TL
                    {"row": 1, "col": 0, "pages": leaf_back(k_br)},  # backs Front BR
                    {"row": 1, "col": 1, "pages": leaf_back(k_bl)},  # backs Front BL
                ],
                "front": {
                    "top_left": leaf_front(k_tl),
                    "top_right": leaf_front(k_tr),
                    "bot_left": leaf_front(k_bl),
                    "bot_right": leaf_front(k_br),
                },
                "back": {
                    "top_left": leaf_back(k_tr),
                    "top_right": leaf_back(k_tl),
                    "bot_left": leaf_back(k_br),
                    "bot_right": leaf_back(k_bl),
                },
            })
    return rows


def format_sheet_summary(row: dict, side: str, booklet_size: str) -> str:
    sz = get_size_spec(booklet_size)["name"]
    d = row[side]
    if sz == "A5":
        a, b = d["top"]
        return f"[{a} | {b}]"
    if sz == "A6":
        tl, tr = d["top"]
        bl, br = d["bottom"]
        return f"Top: [{tl} | {tr}]  •  Bot: [{bl} | {br}]"
    tl = d["top_left"]
    tr = d["top_right"]
    bl = d["bot_left"]
    br = d["bot_right"]
    return f"TL:[{tl[0]}|{tl[1]}]  TR:[{tr[0]}|{tr[1]}]  •  BL:[{bl[0]}|{bl[1]}]  BR:[{br[0]}|{br[1]}]"


def build_shared_css(cfg: BookletConfig) -> str:
    spec = get_size_spec(cfg.booklet_size)
    pw, ph = spec["page_w_mm"], spec["page_h_mm"]
    a4w, a4h = spec["a4_w_mm"], spec["a4_h_mm"]
    content_h_mm = ph - cfg.margin_top_mm - cfg.margin_bottom_mm
    content_w_mm = pw - cfg.margin_inner_mm - cfg.margin_outer_mm

    hdr_top = max(2.2, cfg.margin_top_mm - (cfg.margin_top_mm * 0.56))
    ftr_bot = max(2.0, cfg.margin_bottom_mm - (cfg.margin_bottom_mm * 0.60))
    border_outer = round(1.6 * spec["scale_factor"], 2)
    border_inner = round(0.6 * spec["scale_factor"], 2)
    corner_mm = round(5.5 * spec["scale_factor"], 2)
    corner_off = round(2.2 * spec["scale_factor"], 2)

    return f"""
  @page {{
    size: {pw}mm {ph}mm;
    margin: 0;
  }}

  * {{
    box-sizing: border-box;
  }}

  html, body {{
    margin: 0;
    padding: 0;
    font-family: {cfg.font_family};
    font-size: {cfg.font_size_pt}pt;
    line-height: {cfg.line_height};
    color: #1c1614;
    background: #ffffff;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}

  .page-sheet {{
    width: {pw}mm;
    height: {ph}mm;
    position: relative;
    overflow: hidden;
    background: #ffffff;
    page-break-after: always;
    break-after: page;
  }}

  .page-sheet:last-child {{
    page-break-after: auto;
    break-after: auto;
  }}

  /* Alternating binding gutter: odd/right page has wide LEFT margin; even/left page has wide RIGHT margin */
  .page-sheet.odd .page-inner {{
    left: {cfg.margin_inner_mm}mm;
    right: {cfg.margin_outer_mm}mm;
  }}
  .page-sheet.even .page-inner {{
    left: {cfg.margin_outer_mm}mm;
    right: {cfg.margin_inner_mm}mm;
  }}

  .page-inner {{
    position: absolute;
    top: {cfg.margin_top_mm}mm;
    bottom: {cfg.margin_bottom_mm}mm;
    width: {content_w_mm:.3f}mm;
    height: {content_h_mm:.3f}mm;
    overflow: hidden;
  }}

  .running-header {{
    position: absolute;
    top: {hdr_top:.2f}mm;
    font-size: {spec["header_pt"]}pt;
    color: #8c7767;
    border-bottom: 0.4pt solid #e0d3c3;
    padding-bottom: 0.8mm;
    line-height: 1.2;
  }}

  .page-sheet.odd .running-header {{
    left: {cfg.margin_inner_mm}mm;
    right: {cfg.margin_outer_mm}mm;
    text-align: right;
  }}

  .page-sheet.even .running-header {{
    left: {cfg.margin_outer_mm}mm;
    right: {cfg.margin_inner_mm}mm;
    text-align: left;
  }}

  .running-footer {{
    position: absolute;
    bottom: {ftr_bot:.2f}mm;
    left: 0;
    right: 0;
    text-align: center;
    font-size: {spec["footer_pt"]}pt;
    color: #6f5c4e;
    letter-spacing: 0.04em;
    line-height: 1;
  }}

  /* ---- FRONT COVER ---- */
  .cover-wrap {{
    position: absolute;
    inset: {spec["cover_inset_mm"]}mm;
    display: flex;
    align-items: stretch;
  }}

  .cover-frame {{
    width: 100%;
    border: {border_outer}pt solid #6b1d1d;
    padding: {round(2.2 * spec["scale_factor"], 2)}mm;
    display: flex;
    align-items: stretch;
  }}

  .cover-inner {{
    width: 100%;
    border: {border_inner}pt solid #9a6b2f;
    padding: {spec["cover_pad_v_mm"]}mm {spec["cover_pad_h_mm"]}mm {round(spec["cover_pad_v_mm"] * 0.85, 2)}mm {spec["cover_pad_h_mm"]}mm;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: space-between;
    text-align: center;
    position: relative;
  }}

  .corner {{
    position: absolute;
    width: {corner_mm}mm;
    height: {corner_mm}mm;
    border-color: #6b1d1d;
    border-style: solid;
  }}
  .corner.tl {{ top: {corner_off}mm; left: {corner_off}mm; border-width: 1.1pt 0 0 1.1pt; }}
  .corner.tr {{ top: {corner_off}mm; right: {corner_off}mm; border-width: 1.1pt 1.1pt 0 0; }}
  .corner.bl {{ bottom: {corner_off}mm; left: {corner_off}mm; border-width: 0 0 1.1pt 1.1pt; }}
  .corner.br {{ bottom: {corner_off}mm; right: {corner_off}mm; border-width: 0 1.1pt 1.1pt 0; }}

  .cover-invocation {{
    font-size: {spec["cover_inv_pt"]}pt;
    font-weight: 600;
    color: #6b1d1d;
    letter-spacing: 0.04em;
    line-height: 1.7;
    margin-top: {round(2.0 * spec["scale_factor"], 2)}mm;
  }}

  .ikonkar {{
    display: inline-block;
    padding: 0 {round(0.8 * spec["scale_factor"], 2)}mm;
    font-family: "Nirmala UI", "Raavi", sans-serif;
    font-size: {round(spec["cover_inv_pt"] * 1.13, 1)}pt;
    vertical-align: -0.06em;
  }}

  .cover-center {{
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: {round(3.0 * spec["scale_factor"], 2)}mm;
  }}

  .cover-title {{
    font-size: {spec["cover_title_pt"]}pt;
    font-weight: 700;
    color: #6b1d1d;
    line-height: 1.3;
    margin: 0;
  }}

  .cover-subtitle {{
    font-size: {spec["cover_subtitle_pt"]}pt;
    color: #4a3a2f;
    letter-spacing: 0.02em;
    margin: 0;
  }}

  .cover-footer {{
    border-top: 0.5pt solid #d8c7b2;
    padding-top: {round(3.0 * spec["scale_factor"], 2)}mm;
    width: 74%;
    font-size: {spec["cover_footer_pt"]}pt;
    color: #6f5c4e;
    line-height: 1.5;
  }}

  /* ---- TABLE OF CONTENTS ---- */
  .toc-heading {{
    font-size: {spec["toc_heading_pt"]}pt;
    font-weight: 700;
    color: #6b1d1d;
    text-align: center;
    margin-top: 0.4mm;
    margin-bottom: 0.8mm;
  }}

  .toc-heading-cont {{
    font-size: {spec["toc_cont_pt"]}pt;
    color: #6b1d1d;
    margin-bottom: {round(3.0 * spec["scale_factor"], 2)}mm;
    border-bottom: 0.5pt solid #d8c7b2;
    padding-bottom: {round(1.4 * spec["scale_factor"], 2)}mm;
  }}

  .toc-ornament {{
    text-align: center;
    margin-bottom: {round(2.8 * spec["scale_factor"], 2)}mm;
  }}

  .toc-list {{
    display: flex;
    flex-direction: column;
    gap: {spec["toc_gap_mm"]}mm;
  }}

  .toc-row {{
    display: flex;
    align-items: baseline;
    font-size: {spec["toc_row_pt"]}pt;
    line-height: 1.40;
    color: #241d19;
  }}

  .toc-num {{
    width: {spec["toc_num_w_mm"]}mm;
    flex: 0 0 {spec["toc_num_w_mm"]}mm;
    color: #6b1d1d;
    font-weight: 600;
    font-size: {round(spec["toc_row_pt"] * 0.94, 1)}pt;
  }}

  .toc-title {{
    flex: 0 1 auto;
    min-width: 0;
    padding-right: 1.1mm;
  }}

  .toc-dots {{
    flex: 1 1 auto;
    border-bottom: 0.45pt dotted #bba792;
    margin: 0 0.9mm;
    transform: translateY(-1.2pt);
    min-width: 2mm;
  }}

  .toc-pg {{
    flex: 0 0 auto;
    color: #4a3a2f;
    font-weight: 600;
    font-size: {round(spec["toc_row_pt"] * 0.96, 1)}pt;
    text-align: right;
  }}

  /* ---- CONTENT UNITS ---- */
  .unit {{
    display: block;
    margin: 0;
    padding: 0;
  }}

  .unit.section-gap {{
    padding-top: {spec["section_gap_mm"]}mm;
  }}

  .section-head {{
    padding-bottom: {spec["section_head_pb_mm"]}mm;
  }}

  .section-title {{
    font-size: {spec["section_title_pt"]}pt;
    font-weight: 700;
    color: #6b1d1d;
    line-height: 1.35;
  }}

  .section-num {{
    color: #9a6b2f;
    font-size: {spec["section_num_pt"]}pt;
    margin-right: 0.4mm;
  }}

  .section-rule {{
    width: 100%;
    height: 0.55pt;
    background: linear-gradient(to right, #9a6b2f 0%, #dccbb6 75%, transparent 100%);
    margin-top: {round(1.0 * spec["scale_factor"], 2)}mm;
  }}

  .stanza {{
    margin: 0;
    padding: 0 0 {spec["stanza_pb_mm"]}mm 0.4mm;
  }}

  .stanza.last-in-section {{
    padding-bottom: 0;
  }}

  /* ---- BACK COVER ---- */
  .back-wrap {{
    position: absolute;
    inset: {spec["cover_inset_mm"]}mm;
    display: flex;
    align-items: stretch;
  }}

  .back-frame {{
    width: 100%;
    border: {round(0.9 * spec["scale_factor"], 2)}pt solid #9a6b2f;
    padding: {round(2.0 * spec["scale_factor"], 2)}mm;
    display: flex;
    align-items: stretch;
  }}

  .back-inner {{
    width: 100%;
    border: 0.5pt solid #d8c7b2;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    gap: {round(5.0 * spec["scale_factor"], 2)}mm;
    padding: {round(10.0 * spec["scale_factor"], 2)}mm {round(7.0 * spec["scale_factor"], 2)}mm;
  }}

  .back-invocation {{
    font-size: {spec["back_inv_pt"]}pt;
    color: #6b1d1d;
    font-weight: 600;
  }}

  .back-quote {{
    font-size: {spec["back_quote_pt"]}pt;
    color: #3d3129;
    line-height: 1.65;
  }}

  .back-meta {{
    margin-top: {round(8.0 * spec["scale_factor"], 2)}mm;
    font-size: {spec["back_meta_pt"]}pt;
    color: #8c7767;
    letter-spacing: 0.03em;
  }}

  /* ---- A4 IMPOSED PREVIEW MODE ---- */
  body.a4-preview-body {{
    margin: 0;
    padding: 0;
    background: #ffffff;
  }}

  .a4-preview-sheet {{
    width: {a4w}mm;
    height: {a4h}mm;
    position: relative;
    background: #ffffff;
    overflow: hidden;
  }}

  .a4-slot {{
    position: absolute;
    width: {pw}mm;
    height: {ph}mm;
    overflow: hidden;
  }}

  .a4-cut-h {{
    position: absolute;
    left: 0;
    right: 0;
    border-top: 0.7pt dashed #969696;
    pointer-events: none;
    z-index: 20;
  }}

  .a4-cut-v {{
    position: absolute;
    top: 0;
    bottom: 0;
    border-left: 0.7pt dashed #969696;
    pointer-events: none;
    z-index: 20;
  }}

  .a4-fold-tick {{
    position: absolute;
    width: 0;
    border-left: 0.7pt solid #7d7d7d;
    pointer-events: none;
    z-index: 21;
  }}
"""


def build_units_data(sections: List[Tuple[int, str, List[List[str]]]]) -> List[dict]:
    """Build atomic layout units for exact Chromium DOM pagination."""
    units: List[dict] = []
    for num, sec_title, stanzas in sections:
        total_lines = sum(len(st) for st in stanzas)
        stanza_htmls = []
        for si, st in enumerate(stanzas):
            last_cls = " last-in-section" if si == len(stanzas) - 1 else ""
            lines_html = "<br/>".join(html.escape(ln) for ln in st)
            stanza_htmls.append(f'<p class="stanza{last_cls}">{lines_html}</p>')

        head_html = (
            f'<div class="section-head">'
            f'<div class="section-title">'
            f'<span class="section-num">{num}.</span> {html.escape(sec_title)}'
            f'</div>'
            f'<div class="section-rule"></div>'
            f'</div>'
        )

        if total_lines <= 12:
            units.append({"section": num, "isStart": True, "html": head_html + "".join(stanza_htmls)})
        else:
            first_st = stanza_htmls[0] if stanza_htmls else ""
            units.append({"section": num, "isStart": True, "html": head_html + first_st})
            for st_h in stanza_htmls[1:]:
                units.append({"section": num, "isStart": False, "html": st_h})
    return units


def build_booklet_doc(
    sections: List[Tuple[int, str, List[List[str]]]],
    pages_content_html: List[str],
    section_page_map: Dict[int, int],
    cfg: BookletConfig,
) -> Tuple[str, BookletStats]:
    """Assemble complete paginated booklet HTML with exact TOC numbers and multiple-of-(4/8/16) padding."""
    spec = get_size_spec(cfg.booklet_size)
    mult = spec["multiple_of"]
    one_line_title = clean_one_line(cfg.title)
    header_right = cfg.header_right if cfg.header_right else one_line_title

    inv_block = (
        f'<div class="cover-invocation">{format_invocation_html(cfg.invocation)}</div>'
        if cfg.invocation
        else '<div class="cover-invocation"></div>'
    )
    subtitle_block = f'<p class="cover-subtitle">{html.escape(cfg.subtitle)}</p>' if cfg.subtitle else ""
    cover_sheet = (
        '<section class="page-sheet cover-sheet" data-page="1">'
        '<div class="cover-wrap"><div class="cover-frame"><div class="cover-inner">'
        '<div class="corner tl"></div><div class="corner tr"></div>'
        '<div class="corner bl"></div><div class="corner br"></div>'
        f'{inv_block}'
        '<div class="cover-center">'
        f'{render_ornament_svg(spec["ornament_w_cover"])}'
        f'<h1 class="cover-title">{format_multiline_html(cfg.title)}</h1>'
        f'{render_ornament_svg(spec["ornament_w_small"])}'
        f'{subtitle_block}'
        '</div>'
        '<div class="cover-footer">'
        f'{len(sections)} {html.escape(cfg.item_label)}<br/>'
        f'{html.escape(cfg.cover_edition)}'
        '</div>'
        '</div></div></div></section>'
    )

    sheets: List[str] = [cover_sheet]

    toc_count = 0
    if cfg.include_toc:
        per_page = max(1, cfg.toc_items_per_page)
        groups = [sections[i:i + per_page] for i in range(0, len(sections), per_page)]
        toc_count = len(groups)
        for gi, group in enumerate(groups):
            page_num = len(sheets) + 1
            parity = "odd" if page_num % 2 == 1 else "even"
            rows = []
            for num, sec_title, _ in group:
                pg_num = section_page_map.get(num, 0)
                rows.append(
                    f'<div class="toc-row">'
                    f'<span class="toc-num">{num}.</span>'
                    f'<span class="toc-title">{html.escape(sec_title)}</span>'
                    f'<span class="toc-dots"></span>'
                    f'<span class="toc-pg">{pg_num}</span>'
                    f'</div>'
                )
            if gi == 0:
                heading_html = (
                    f'<div class="toc-heading">{html.escape(cfg.toc_heading)}</div>'
                    f'<div class="toc-ornament">{render_ornament_svg(spec["ornament_w_small"])}</div>'
                )
            else:
                heading_html = (
                    f'<div class="toc-heading toc-heading-cont">'
                    f'{html.escape(cfg.toc_heading)} ({html.escape(cfg.toc_cont_label)})'
                    f'</div>'
                )
            sheets.append(
                f'<section class="page-sheet {parity} toc-sheet" data-page="{page_num}">'
                f'<div class="page-inner">{heading_html}<div class="toc-list">{"".join(rows)}</div></div>'
                f'<div class="running-footer">{page_num}</div>'
                f'</section>'
            )

    for content_html in pages_content_html:
        page_num = len(sheets) + 1
        parity = "odd" if page_num % 2 == 1 else "even"
        hdr_text = header_right if parity == "odd" else cfg.header_left
        hdr_html = f'<div class="running-header">{html.escape(hdr_text)}</div>' if hdr_text else ""
        sheets.append(
            f'<section class="page-sheet {parity} content-sheet" data-page="{page_num}">'
            f'{hdr_html}'
            f'<div class="page-inner">{content_html}</div>'
            f'<div class="running-footer">{page_num}</div>'
            f'</section>'
        )

    natural_pages = len(sheets)
    total_with_back = natural_pages + (1 if cfg.include_back_cover else 0)
    target_n = math.ceil(total_with_back / mult) * mult
    pad_needed = target_n - total_with_back

    for _ in range(pad_needed):
        page_num = len(sheets) + 1
        sheets.append(f'<section class="page-sheet filler-sheet" data-page="{page_num}"></section>')

    if cfg.include_back_cover:
        page_num = len(sheets) + 1
        back_inv = (
            f'<div class="back-invocation">{format_invocation_html(cfg.back_invocation)}</div>'
            if cfg.back_invocation
            else ""
        )
        back_quote = (
            f'<div class="back-quote">{format_multiline_html(cfg.back_quote)}</div>'
            if cfg.back_quote
            else ""
        )
        sheets.append(
            f'<section class="page-sheet back-sheet" data-page="{page_num}">'
            f'<div class="back-wrap"><div class="back-frame"><div class="back-inner">'
            f'{back_inv}'
            f'<div class="back-ornament">{render_ornament_svg(spec["ornament_w_small"])}</div>'
            f'{back_quote}'
            f'<div class="back-meta">{html.escape(one_line_title)} &bull; {len(sections)} {html.escape(cfg.item_label)}</div>'
            f'</div></div></div></section>'
        )

    stats = BookletStats(
        booklet_size=spec["name"],
        multiple_of=mult,
        sections_count=len(sections),
        toc_pages=toc_count,
        content_pages=len(pages_content_html),
        natural_pages=natural_pages,
        target_pages=target_n,
        blank_fillers=pad_needed,
        folded_leaves=target_n // 4,
        a4_sheets=target_n // spec["pages_per_a4_sheet"],
        font_size_pt=cfg.font_size_pt,
        line_height=cfg.line_height,
        sheet_map=compute_sheet_map(target_n, spec["name"]),
    )

    doc_html = (
        f'<!DOCTYPE html><html lang="{html.escape(cfg.lang)}"><head>'
        f'<meta charset="utf-8" />'
        f'<title>{html.escape(one_line_title)}</title>'
        f'<style>{build_shared_css(cfg)}</style>'
        f'</head><body>{"".join(sheets)}</body></html>'
    )
    return doc_html, stats


def create_cut_fold_overlay(booklet_size: str = "A6") -> PageObject:
    """Create crisp vector cut lines & fold tick marks matching A5, A6, or A7 imposition on A4."""
    spec = get_size_spec(booklet_size)
    sz = spec["name"]
    a4w = spec["a4_w_mm"] * MM_TO_PT
    a4h = spec["a4_h_mm"] * MM_TO_PT
    tick = 3.5 * MM_TO_PT

    cmds: List[str] = ["q"]

    def dashed_h(y_pt: float) -> None:
        cmds.extend([
            "0.68 0.68 0.68 RG", "0.35 w", "[4 3] 0 d",
            f"0 {y_pt:.2f} m {a4w:.2f} {y_pt:.2f} l S",
            "[] 0 d", "0.45 0.45 0.45 RG", "0.5 w",
            f"0 {y_pt:.2f} m {tick:.2f} {y_pt:.2f} l S",
            f"{a4w - tick:.2f} {y_pt:.2f} m {a4w:.2f} {y_pt:.2f} l S",
        ])

    def dashed_v(x_pt: float) -> None:
        cmds.extend([
            "0.68 0.68 0.68 RG", "0.35 w", "[4 3] 0 d",
            f"{x_pt:.2f} 0 m {x_pt:.2f} {a4h:.2f} l S",
            "[] 0 d", "0.45 0.45 0.45 RG", "0.5 w",
            f"{x_pt:.2f} 0 m {x_pt:.2f} {tick:.2f} l S",
            f"{x_pt:.2f} {a4h - tick:.2f} m {x_pt:.2f} {a4h:.2f} l S",
        ])

    def fold_tick_v(x_pt: float, y_pt: float, h_pt: float) -> None:
        cmds.extend([
            "[] 0 d", "0.55 0.55 0.55 RG", "0.4 w",
            f"{x_pt:.2f} {y_pt:.2f} m {x_pt:.2f} {y_pt + h_pt:.2f} l S",
        ])

    if sz == "A5":
        # 0 cuts, just vertical fold ticks at center crease (x = 148.5 mm)
        fold_tick_v(a4w / 2.0, 0.0, tick)
        fold_tick_v(a4w / 2.0, a4h - tick, tick)
    elif sz == "A6":
        # 1 horizontal cut at y = 148.5 mm, fold ticks along x = 105 mm
        dashed_h(a4h / 2.0)
        fold_tick_v(a4w / 2.0, 0.0, tick)
        fold_tick_v(a4w / 2.0, a4h / 2.0 - tick, tick * 2.0)
        fold_tick_v(a4w / 2.0, a4h - tick, tick)
    elif sz == "A7":
        # 2 cuts: horizontal at y = 105 mm AND vertical at x = 148.5 mm
        # Fold ticks at center of each A6 leaf (x = 74.25 mm and x = 222.75 mm)
        dashed_h(a4h / 2.0)
        dashed_v(a4w / 2.0)
        for fx in (a4w * 0.25, a4w * 0.75):
            fold_tick_v(fx, 0.0, tick * 0.85)
            fold_tick_v(fx, a4h / 2.0 - tick * 0.85, tick * 1.7)
            fold_tick_v(fx, a4h - tick * 0.85, tick * 0.85)

    cmds.append("Q")
    stream_bytes = "\n".join(cmds).encode("ascii")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            f"<< /Type /Page /Parent 2 0 R "
            f"/MediaBox [0 0 {a4w:.2f} {a4h:.2f}] "
            f"/Contents 4 0 R /Resources << >> >>"
        ).encode("ascii"),
        (
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        ),
    ]
    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, start=1):
        offsets.append(buf.tell())
        buf.write(f"{i} 0 obj\n".encode("ascii"))
        buf.write(obj)
        buf.write(b"\nendobj\n")
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    buf.seek(0)
    return PdfReader(buf).pages[0]


def impose_to_a4(src_pdf: Path, dst_pdf: Path, booklet_size: str = "A6") -> List[dict]:
    """Impose A5, A6, or A7 portrait pages onto A4 sheets (landscape for A5/A7, portrait for A6)."""
    spec = get_size_spec(booklet_size)
    pw_pt = spec["page_w_mm"] * MM_TO_PT
    ph_pt = spec["page_h_mm"] * MM_TO_PT
    a4w_pt = spec["a4_w_mm"] * MM_TO_PT
    a4h_pt = spec["a4_h_mm"] * MM_TO_PT
    n_rows = spec["rows"]

    reader = PdfReader(str(src_pdf))
    n = len(reader.pages)
    sheet_map = compute_sheet_map(n, spec["name"])
    writer = PdfWriter()
    overlay = create_cut_fold_overlay(spec["name"])

    def place_page(dest: PageObject, page_num_1based: int, tx: float, ty: float) -> None:
        src_page = reader.pages[page_num_1based - 1]
        pw = float(src_page.mediabox.width)
        ph = float(src_page.mediabox.height)
        scale = min(pw_pt / pw, ph_pt / ph)
        ox = tx + (pw_pt - pw * scale) / 2.0
        oy = ty + (ph_pt - ph * scale) / 2.0
        dest.merge_transformed_page(
            src_page,
            Transformation().scale(scale, scale).translate(ox, oy),
            expand=False,
        )

    for entry in sheet_map:
        for side_key in ("front_slots", "back_slots"):
            a4_page = PageObject.create_blank_page(width=a4w_pt, height=a4h_pt)
            for slot in entry[side_key]:
                r, c = slot["row"], slot["col"]
                left_pg, right_pg = slot["pages"]
                # PDF origin is bottom-left
                ty = (n_rows - 1 - r) * ph_pt
                tx_left = (c * 2) * pw_pt
                tx_right = (c * 2 + 1) * pw_pt
                place_page(a4_page, left_pg, tx_left, ty)
                place_page(a4_page, right_pg, tx_right, ty)
            a4_page.merge_page(overlay)
            writer.add_page(a4_page)

    with open(dst_pdf, "wb") as f:
        writer.write(f)
    return sheet_map


class BookletEngine:
    """
    Reusable Playwright-backed layout, preview, auto-fit, and PDF export engine.
    Note: All methods on a BookletEngine instance must be called from the same thread.
    """

    def __init__(self) -> None:
        self._pw: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._page: Optional[Page] = None
        self._last_doc_html: str = ""
        self._last_stats: Optional[BookletStats] = None
        self._last_cfg: Optional[BookletConfig] = None
        self._last_sheet_map: List[dict] = []
        self._loaded_mode: str = ""

    def start(self) -> None:
        if self._browser is not None:
            return
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=True)
        self._page = self._browser.new_page(
            viewport={"width": 1000, "height": 1200},
            device_scale_factor=1.0,
        )

    def close(self) -> None:
        if self._browser is not None:
            try:
                self._browser.close()
            except Exception:
                pass
            self._browser = None
        if self._pw is not None:
            try:
                self._pw.stop()
            except Exception:
                pass
            self._pw = None
        self._page = None
        self._loaded_mode = ""

    def __enter__(self) -> "BookletEngine":
        self.start()
        return self

    def __exit__(self, *args) -> None:
        self.close()

    def _ensure_page(self) -> Page:
        if self._page is None:
            self.start()
        assert self._page is not None
        return self._page

    def _paginate_in_dom(
        self,
        sections: List[Tuple[int, str, List[List[str]]]],
        cfg: BookletConfig,
    ) -> Tuple[List[str], Dict[int, int]]:
        page = self._ensure_page()
        spec = get_size_spec(cfg.booklet_size)
        units = build_units_data(sections)
        content_h_mm = spec["page_h_mm"] - cfg.margin_top_mm - cfg.margin_bottom_mm
        content_w_mm = spec["page_w_mm"] - cfg.margin_inner_mm - cfg.margin_outer_mm

        stage_html = (
            f'<!DOCTYPE html><html lang="{html.escape(cfg.lang)}"><head><meta charset="utf-8" />'
            f'<style>{build_shared_css(cfg)}</style></head>'
            f'<body><div id="measure-box" style="width:{content_w_mm:.3f}mm;'
            f'height:{content_h_mm:.3f}mm;overflow:hidden;position:relative;background:#fff;"></div>'
            f'</body></html>'
        )
        page.set_content(stage_html, wait_until="load")
        self._loaded_mode = "stage"

        toc_pages = (
            math.ceil(len(sections) / max(1, cfg.toc_items_per_page))
            if cfg.include_toc
            else 0
        )
        first_content_page = 1 + toc_pages + 1

        result = page.evaluate(
            """([units, firstPageNum]) => {
                const box = document.getElementById('measure-box');
                const maxH = box.getBoundingClientRect().height;
                const pages = [];
                const secPage = {};
                let curCount = 0;

                function flushPage() {
                    if (curCount > 0) {
                        pages.push(box.innerHTML);
                        box.innerHTML = '';
                        curCount = 0;
                    }
                }

                for (const u of units) {
                    const el = document.createElement('div');
                    el.className = (u.isStart && curCount > 0) ? 'unit section-gap' : 'unit';
                    el.innerHTML = u.html;
                    box.appendChild(el);

                    if (curCount > 0 && box.scrollHeight > maxH + 0.5) {
                        box.removeChild(el);
                        flushPage();
                        el.className = 'unit';
                        box.appendChild(el);
                    }

                    if (u.isStart && secPage[u.section] === undefined) {
                        secPage[u.section] = firstPageNum + pages.length;
                    }
                    curCount++;
                }
                flushPage();
                return { pages, secPage };
            }""",
            [units, first_content_page],
        )
        sec_page_map = {int(k): int(v) for k, v in result["secPage"].items()}
        return result["pages"], sec_page_map

    def layout(
        self,
        sections: List[Tuple[int, str, List[List[str]]]],
        cfg: BookletConfig,
    ) -> BookletStats:
        pages_html, sec_map = self._paginate_in_dom(sections, cfg)
        doc_html, stats = build_booklet_doc(sections, pages_html, sec_map, cfg)
        self._last_doc_html = doc_html
        self._last_stats = stats
        self._last_cfg = cfg
        self._last_sheet_map = stats.sheet_map
        self._loaded_mode = ""
        return stats

    def auto_fit(
        self,
        sections: List[Tuple[int, str, List[List[str]]]],
        cfg: BookletConfig,
    ) -> Tuple[BookletConfig, BookletStats]:
        spec = get_size_spec(cfg.booklet_size)
        mult = spec["multiple_of"]
        min_pt = spec["min_font_pt"]
        max_pt = spec["max_font_pt"]

        cur_stats = self.layout(sections, cfg)
        if cur_stats.blank_fillers == 0:
            return cfg, cur_stats

        candidates: List[float] = []
        pt = min_pt
        while pt <= max_pt + 1e-6:
            candidates.append(round(pt, 2))
            pt += 0.1
        candidates.sort(key=lambda x: (abs(x - cfg.font_size_pt), -x))

        best_cfg = cfg
        best_stats = cur_stats
        for cand_pt in candidates[:32]:
            if abs(cand_pt - cfg.font_size_pt) < 1e-6:
                continue
            ratio = cfg.line_height
            if cand_pt < cfg.font_size_pt:
                ratio = max(1.26, round(cfg.line_height - (cfg.font_size_pt - cand_pt) * 0.035, 2))
            trial_cfg = BookletConfig(**{**cfg.__dict__, "font_size_pt": cand_pt, "line_height": ratio})
            pages_html, _ = self._paginate_in_dom(sections, trial_cfg)
            toc_count = (
                math.ceil(len(sections) / max(1, trial_cfg.toc_items_per_page))
                if trial_cfg.include_toc
                else 0
            )
            natural = 1 + toc_count + len(pages_html)
            with_back = natural + (1 if trial_cfg.include_back_cover else 0)
            target = math.ceil(with_back / mult) * mult
            blanks = target - with_back

            if blanks == 0:
                best_cfg = trial_cfg
                best_stats = self.layout(sections, trial_cfg)
                return best_cfg, best_stats
            if blanks < best_stats.blank_fillers:
                best_cfg = trial_cfg
                best_stats = self.layout(sections, trial_cfg)

        return best_cfg, best_stats

    def _ensure_pages_loaded(self) -> Page:
        page = self._ensure_page()
        if self._loaded_mode != "pages":
            page.set_content(self._last_doc_html, wait_until="load")
            self._loaded_mode = "pages"
        return page

    def screenshot_page(self, page_num: int, max_width_px: int = 440) -> bytes:
        """Return crisp PNG bytes for a single A5/A6/A7 page (1-based)."""
        if not self._last_doc_html or not self._last_cfg:
            raise RuntimeError("Call layout() before rendering a preview.")
        spec = get_size_spec(self._last_cfg.booklet_size)
        page = self._ensure_pages_loaded()
        css_w_px = spec["page_w_mm"] * (96.0 / 25.4)
        css_h_px = spec["page_h_mm"] * (96.0 / 25.4)
        scale = max(0.4, min(2.4, max_width_px / css_w_px))
        page.set_viewport_size({
            "width": max(900, int(math.ceil(css_w_px * scale)) + 40),
            "height": max(1100, int(math.ceil(css_h_px * scale)) + 40),
        })
        loc = page.locator(f'.page-sheet[data-page="{page_num}"]')
        if loc.count() == 0:
            raise IndexError(f"Page {page_num} not found in layout.")
        page.evaluate(f"() => {{ document.body.style.zoom = '{scale:.4f}'; }}")
        data = loc.screenshot(type="png")
        page.evaluate("() => { document.body.style.zoom = '1'; }")
        return data

    def screenshot_a4_sheet(
        self,
        sheet_num: int,
        side: str = "front",
        max_width_px: int = 500,
        max_height_px: int = 620,
    ) -> bytes:
        """Return crisp PNG bytes for an imposed A4 sheet (portrait for A6, landscape for A5/A7)."""
        if not self._last_doc_html or not self._last_cfg or not self._last_sheet_map:
            raise RuntimeError("Call layout() before rendering an A4 preview.")
        spec = get_size_spec(self._last_cfg.booklet_size)
        sz = spec["name"]
        idx = sheet_num - 1
        if idx < 0 or idx >= len(self._last_sheet_map):
            raise IndexError(f"A4 sheet {sheet_num} out of range.")

        slots = self._last_sheet_map[idx]["front_slots" if side == "front" else "back_slots"]
        page_nums: List[int] = []
        for sl in slots:
            page_nums.extend(sl["pages"])

        src_page = self._ensure_pages_loaded()
        html_map = src_page.evaluate(
            """(nums) => {
                const out = {};
                for (const n of nums) {
                    const el = document.querySelector(`.page-sheet[data-page="${n}"]`);
                    out[n] = el ? el.outerHTML : '';
                }
                return out;
            }""",
            page_nums,
        )

        pw_mm = spec["page_w_mm"]
        ph_mm = spec["page_h_mm"]
        a4w_mm = spec["a4_w_mm"]
        a4h_mm = spec["a4_h_mm"]

        slot_divs: List[str] = []
        for sl in slots:
            r, c = sl["row"], sl["col"]
            left_pg, right_pg = sl["pages"]
            top_mm = r * ph_mm
            left_x = (c * 2) * pw_mm
            right_x = (c * 2 + 1) * pw_mm
            slot_divs.append(
                f'<div class="a4-slot" style="top:{top_mm}mm;left:{left_x}mm;">{html_map[str(left_pg)]}</div>'
            )
            slot_divs.append(
                f'<div class="a4-slot" style="top:{top_mm}mm;left:{right_x}mm;">{html_map[str(right_pg)]}</div>'
            )

        guides: List[str] = []
        if sz == "A5":
            guides.append(f'<div class="a4-fold-tick" style="left:{a4w_mm / 2}mm;top:0;height:4.5mm;"></div>')
            guides.append(f'<div class="a4-fold-tick" style="left:{a4w_mm / 2}mm;bottom:0;height:4.5mm;"></div>')
        elif sz == "A6":
            guides.append(f'<div class="a4-cut-h" style="top:{a4h_mm / 2}mm;"></div>')
            guides.append(f'<div class="a4-fold-tick" style="left:{a4w_mm / 2}mm;top:0;height:4mm;"></div>')
            guides.append(f'<div class="a4-fold-tick" style="left:{a4w_mm / 2}mm;top:{a4h_mm / 2 - 4}mm;height:8mm;"></div>')
            guides.append(f'<div class="a4-fold-tick" style="left:{a4w_mm / 2}mm;bottom:0;height:4mm;"></div>')
        elif sz == "A7":
            guides.append(f'<div class="a4-cut-h" style="top:{a4h_mm / 2}mm;"></div>')
            guides.append(f'<div class="a4-cut-v" style="left:{a4w_mm / 2}mm;"></div>')
            for fx in (a4w_mm * 0.25, a4w_mm * 0.75):
                guides.append(f'<div class="a4-fold-tick" style="left:{fx}mm;top:0;height:3.5mm;"></div>')
                guides.append(f'<div class="a4-fold-tick" style="left:{fx}mm;top:{a4h_mm / 2 - 3.5}mm;height:7mm;"></div>')
                guides.append(f'<div class="a4-fold-tick" style="left:{fx}mm;bottom:0;height:3.5mm;"></div>')

        css_w_px = a4w_mm * (96.0 / 25.4)
        css_h_px = a4h_mm * (96.0 / 25.4)
        scale = max(0.32, min(1.5, max_width_px / css_w_px, max_height_px / css_h_px))
        target_w = int(round(css_w_px * scale))
        target_h = int(round(css_h_px * scale))

        preview_html = (
            f'<!DOCTYPE html><html lang="{html.escape(self._last_cfg.lang)}"><head><meta charset="utf-8" />'
            f'<style>{build_shared_css(self._last_cfg)}</style></head>'
            f'<body class="a4-preview-body" style="zoom:{scale:.4f};">'
            f'<div class="a4-preview-sheet">{"".join(slot_divs)}{"".join(guides)}</div>'
            f'</body></html>'
        )
        page = self._ensure_page()
        page.set_viewport_size({"width": max(target_w + 20, 400), "height": max(target_h + 20, 400)})
        page.set_content(preview_html, wait_until="load")
        self._loaded_mode = "a4"
        return page.locator(".a4-preview-sheet").screenshot(type="png")

    def export_pdfs(self, out_dir: Path, prefix: str) -> Tuple[Path, Path, BookletStats]:
        if not self._last_doc_html or not self._last_stats or not self._last_cfg:
            raise RuntimeError("Call layout() before exporting PDFs.")
        sz = get_size_spec(self._last_cfg.booklet_size)["name"]
        out_dir.mkdir(parents=True, exist_ok=True)
        out_single = out_dir / f"{prefix}-{sz.lower()}-pages.pdf"
        out_a4 = out_dir / f"{prefix}-a4-booklet.pdf"

        page = self._ensure_pages_loaded()
        page.evaluate("() => { document.body.style.zoom = '1'; }")
        page.emulate_media(media="print")
        page.pdf(
            path=str(out_single),
            prefer_css_page_size=True,
            print_background=True,
        )
        page.emulate_media(media="screen")

        sheet_map = impose_to_a4(out_single, out_a4, sz)
        self._last_stats.sheet_map = sheet_map
        return out_single, out_a4, self._last_stats


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert a Markdown file or GitHub URL into a printable A5, A6, or A7 booklet imposed on A4 paper."
    )
    parser.add_argument("input", help="Path to a local Markdown (.md) file or an HTTP(S)/GitHub URL.")
    parser.add_argument("-s", "--size", choices=["A5", "A6", "A7", "a5", "a6", "a7"], default="A6", help="Booklet page size (default: A6).")
    parser.add_argument("-o", "--output-dir", default=".", help="Directory for output PDFs (default: current directory).")
    parser.add_argument("--prefix", default=None, help="Output filename prefix (default: input filename stem).")
    parser.add_argument("--title", default=None, help="Cover title (use '|' or '\\n' for manual line breaks).")
    parser.add_argument("--subtitle", default=None, help="Cover subtitle.")
    parser.add_argument("--invocation", default=None, help="Optional top cover invocation.")
    parser.add_argument("--header-left", default=None, help="Running header on even (left-hand) pages.")
    parser.add_argument("--header-right", default=None, help="Running header on odd (right-hand) pages.")
    parser.add_argument("--toc-heading", default=None, help="Heading for table of contents.")
    parser.add_argument("--toc-cont", default=None, help="Suffix for continued TOC pages.")
    parser.add_argument("--toc-per-page", type=int, default=None, help="Entries per TOC page (auto per size).")
    parser.add_argument("--no-toc", action="store_true", help="Omit the table of contents.")
    parser.add_argument("--item-label", default=None, help="Plural label shown on cover/back cover.")
    parser.add_argument("--edition", default=None, help="Footer line on the front cover.")
    parser.add_argument("--back-invocation", default=None, help="Optional top line on the back cover.")
    parser.add_argument("--back-quote", default=None, help="Optional quote on the back cover (use '|' for line breaks).")
    parser.add_argument("--no-back-cover", action="store_true", help="Omit the back cover.")
    parser.add_argument("--font-family", default=None, help="CSS font-family stack.")
    parser.add_argument("--font-size", type=float, default=None, help="Body font size in pt (auto per size).")
    parser.add_argument("--line-height", type=float, default=None, help="Body line-height ratio (auto per size).")
    parser.add_argument("--inner-margin", type=float, default=None, help="Binding gutter margin in mm (auto per size).")
    parser.add_argument("--outer-margin", type=float, default=None, help="Outer margin in mm (auto per size).")
    parser.add_argument("--auto-fit", action="store_true", help="Automatically adjust font size to fill an exact A4 booklet.")
    parser.add_argument("--lang", default=None, help="HTML lang attribute.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    spec = get_size_spec(args.size)
    sz = spec["name"]

    raw_md, default_prefix = load_markdown(args.input)
    sections = parse_markdown(raw_md)
    detected = detect_script_and_defaults(raw_md, default_prefix, booklet_size=sz)
    print(f"Parsed {len(sections)} sections (size: {sz}, detected script: {detected['script']}).")

    cfg = BookletConfig(
        booklet_size=sz,
        title=args.title if args.title is not None else detected["title"],
        subtitle=args.subtitle if args.subtitle is not None else detected["subtitle"],
        invocation=args.invocation if args.invocation is not None else detected["invocation"],
        header_left=args.header_left if args.header_left is not None else detected["header_left"],
        header_right=args.header_right if args.header_right is not None else detected["header_right"],
        toc_heading=args.toc_heading if args.toc_heading is not None else detected["toc_heading"],
        toc_cont_label=args.toc_cont if args.toc_cont is not None else detected["toc_cont_label"],
        toc_items_per_page=args.toc_per_page if args.toc_per_page is not None else spec["toc_per_page"],
        include_toc=not args.no_toc,
        item_label=args.item_label if args.item_label is not None else detected["item_label"],
        cover_edition=args.edition if args.edition is not None else detected["cover_edition"],
        back_invocation=args.back_invocation if args.back_invocation is not None else detected["back_invocation"],
        back_quote=args.back_quote if args.back_quote is not None else detected["back_quote"],
        include_back_cover=not args.no_back_cover,
        font_family=args.font_family if args.font_family is not None else detected["font_family"],
        font_size_pt=args.font_size if args.font_size is not None else spec["default_font_size_pt"],
        line_height=args.line_height if args.line_height is not None else spec["default_line_height"],
        margin_inner_mm=args.inner_margin if args.inner_margin is not None else spec["margin_inner_mm"],
        margin_outer_mm=args.outer_margin if args.outer_margin is not None else spec["margin_outer_mm"],
        margin_top_mm=spec["margin_top_mm"],
        margin_bottom_mm=spec["margin_bottom_mm"],
        lang=args.lang if args.lang is not None else detected["lang"],
    )

    out_dir = Path(args.output_dir).expanduser().resolve()
    prefix = args.prefix or default_prefix

    with BookletEngine() as engine:
        if args.auto_fit:
            cfg, stats = engine.auto_fit(sections, cfg)
            print(
                f"Auto-fit selected: {cfg.font_size_pt:.1f} pt, line-height {cfg.line_height:.2f} "
                f"-> {stats.target_pages} {sz} pages ({stats.blank_fillers} blank fillers)."
            )
        else:
            stats = engine.layout(sections, cfg)

        out_single, out_a4, stats = engine.export_pdfs(out_dir, prefix)
        print(f"Created: {out_single}")
        print(f"Created: {out_a4}")
        print(
            f"Imposition ({sz} on A4 {spec['a4_orientation']}, flip on {spec['flip_edge']}): "
            f"{stats.a4_sheets} A4 sheet(s) ({stats.a4_sheets * 2} PDF pages) "
            f"-> {stats.folded_leaves} folded leaves -> {stats.target_pages} {sz} pages "
            f"(blank fillers: {stats.blank_fillers})"
        )
        for row in stats.sheet_map:
            print(
                f"  A4 Sheet {row['a4_sheet']}: "
                f"Front {format_sheet_summary(row, 'front', sz)} | "
                f"Back {format_sheet_summary(row, 'back', sz)}"
            )


if __name__ == "__main__":
    main()
