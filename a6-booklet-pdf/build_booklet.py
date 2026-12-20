"""
Convert a Markdown file (or GitHub URL) into:
  1. <prefix>-a6-pages.pdf   — single A6 pages (105 x 148.5 mm)
  2. <prefix>-a4-booklet.pdf — print-ready A4 portrait (210 x 297 mm) using
                               Cut-and-Stack 2-up A5 saddle-stitch imposition

Uses headless Chromium via Playwright for exact WYSIWYG DOM pagination,
accurate complex-script shaping (Devanagari, Gurmukhi, Arabic, Latin, etc.),
and crisp PNG previews, plus pypdf for vector A4 imposition.
"""

from __future__ import annotations

import argparse
import html
import io
import json
import math
import re
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from playwright.sync_api import Browser, Page, Playwright, sync_playwright
from pypdf import PageObject, PdfReader, PdfWriter, Transformation

# Exact ISO A-series dimensions in millimeters and PDF points (1 in = 25.4 mm = 72 pt)
MM_TO_PT = 72.0 / 25.4
A6_W_MM, A6_H_MM = 105.0, 148.5
A4_W_MM, A4_H_MM = 210.0, 297.0

A6_W_PT = A6_W_MM * MM_TO_PT
A6_H_PT = A6_H_MM * MM_TO_PT
A4_W_PT = A4_W_MM * MM_TO_PT
A4_H_PT = A4_H_MM * MM_TO_PT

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


@dataclass
class BookletConfig:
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
    sections_count: int = 0
    toc_pages: int = 0
    content_pages: int = 0
    natural_pages: int = 0
    target_a6_pages: int = 0
    blank_fillers: int = 0
    a5_leaves: int = 0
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


def detect_script_and_defaults(raw: str, default_prefix: str) -> Dict[str, str]:
    """
    Inspect Unicode script composition of the Markdown and return smart UI/CLI defaults.
    """
    deva = len(re.findall(r"[\u0900-\u097F]", raw))
    gurm = len(re.findall(r"[\u0A00-\u0A7F]", raw))
    latin = len(re.findall(r"[A-Za-z]", raw))

    pretty_title = default_prefix.replace("-", " ").replace("_", " ").title()
    is_gurbani = any(kw in raw for kw in ("नानक", "वाहेगुरु", "सतिनाम", "ਨਾਨਕ", "ਵਾਹਿਗੁਰੂ"))

    if gurm > deva and gurm > latin * 0.5:
        script = "gurmukhi"
        defaults = {
            "script": script,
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
            "cover_edition": "ਪਾਕੇਟ ਐਡੀਸ਼ਨ (A6)",
            "back_invocation": "॥ ਵਾਹਿਗੁਰੂ ॥" if is_gurbani else "",
            "back_quote": "ਨਾਨਕ ਨਾਮ ਜਹਾਜ ਹੈ|ਚੜ੍ਹੈ ਸੋ ਉਤਰੈ ਪਾਰ" if is_gurbani else "",
        }
    elif deva >= latin * 0.5 and deva > 0:
        script = "devanagari"
        defaults = {
            "script": script,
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
            "cover_edition": "संकलन • पॉकेट संस्करण (A6)",
            "back_invocation": "॥ वाहेगुरु ॥" if is_gurbani else "",
            "back_quote": "नानक नाम जहाज है|चढ़ै सो उतरै पार" if is_gurbani else "",
        }
    else:
        script = "latin"
        defaults = {
            "script": script,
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
            "cover_edition": "Pocket Edition (A6)",
            "back_invocation": "",
            "back_quote": "",
        }
    return defaults


def render_ornament_svg(width_px: int = 90) -> str:
    return (
        f'<svg width="{width_px}" height="18" viewBox="0 0 120 24" fill="none" '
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


def compute_sheet_map(n_pages: int) -> List[dict]:
    """Compute Cut-and-Stack 2-up A5 saddle-stitch imposition map for an A6 page count divisible by 8."""
    m = n_pages // 4
    h = m // 2
    rows: List[dict] = []
    for s in range(h):
        k_top = s
        k_bot = s + h
        rows.append({
            "a4_sheet": s + 1,
            "front": {
                "top": (n_pages - 2 * k_top, 2 * k_top + 1),
                "bottom": (n_pages - 2 * k_bot, 2 * k_bot + 1),
            },
            "back": {
                "top": (2 * k_top + 2, n_pages - 2 * k_top - 1),
                "bottom": (2 * k_bot + 2, n_pages - 2 * k_bot - 1),
            },
        })
    return rows


def build_shared_css(cfg: BookletConfig) -> str:
    # Usable box height reserves space for running header (~7mm) + footer (~7mm) inside top/bottom margins
    # Actually we position running header and footer INSIDE the top/bottom margins just like CSS @page!
    content_h_mm = A6_H_MM - cfg.margin_top_mm - cfg.margin_bottom_mm
    content_w_mm = A6_W_MM - cfg.margin_inner_mm - cfg.margin_outer_mm

    return f"""
  @page {{
    size: 105mm 148.5mm;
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

  /* ---- EXACT A6 SHEET CONTAINER (105 x 148.5 mm) ---- */
  .a6-sheet {{
    width: 105mm;
    height: 148.5mm;
    position: relative;
    overflow: hidden;
    background: #ffffff;
    page-break-after: always;
    break-after: page;
  }}

  .a6-sheet:last-child {{
    page-break-after: auto;
    break-after: auto;
  }}

  /* Alternating binding gutter: odd/right page has wide LEFT margin; even/left page has wide RIGHT margin */
  .a6-sheet.odd .a6-inner {{
    left: {cfg.margin_inner_mm}mm;
    right: {cfg.margin_outer_mm}mm;
  }}
  .a6-sheet.even .a6-inner {{
    left: {cfg.margin_outer_mm}mm;
    right: {cfg.margin_inner_mm}mm;
  }}

  .a6-inner {{
    position: absolute;
    top: {cfg.margin_top_mm}mm;
    bottom: {cfg.margin_bottom_mm}mm;
    width: {content_w_mm:.3f}mm;
    height: {content_h_mm:.3f}mm;
    overflow: hidden;
  }}

  .running-header {{
    position: absolute;
    top: {max(3.5, cfg.margin_top_mm - 6.8):.2f}mm;
    font-size: 6.4pt;
    color: #8c7767;
    border-bottom: 0.4pt solid #e0d3c3;
    padding-bottom: 1.0mm;
    line-height: 1.2;
  }}

  .a6-sheet.odd .running-header {{
    left: {cfg.margin_inner_mm}mm;
    right: {cfg.margin_outer_mm}mm;
    text-align: right;
  }}

  .a6-sheet.even .running-header {{
    left: {cfg.margin_outer_mm}mm;
    right: {cfg.margin_inner_mm}mm;
    text-align: left;
  }}

  .running-footer {{
    position: absolute;
    bottom: {max(3.0, cfg.margin_bottom_mm - 7.5):.2f}mm;
    left: 0;
    right: 0;
    text-align: center;
    font-size: 7.2pt;
    color: #6f5c4e;
    letter-spacing: 0.04em;
    line-height: 1;
  }}

  /* ---- FRONT COVER ---- */
  .cover-wrap {{
    position: absolute;
    inset: 6mm;
    display: flex;
    align-items: stretch;
  }}

  .cover-frame {{
    width: 100%;
    border: 1.6pt solid #6b1d1d;
    padding: 2.2mm;
    display: flex;
    align-items: stretch;
  }}

  .cover-inner {{
    width: 100%;
    border: 0.6pt solid #9a6b2f;
    padding: 12mm 6mm 10mm 6mm;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: space-between;
    text-align: center;
    position: relative;
  }}

  .corner {{
    position: absolute;
    width: 5.5mm;
    height: 5.5mm;
    border-color: #6b1d1d;
    border-style: solid;
  }}
  .corner.tl {{ top: 2.2mm; left: 2.2mm; border-width: 1.2pt 0 0 1.2pt; }}
  .corner.tr {{ top: 2.2mm; right: 2.2mm; border-width: 1.2pt 1.2pt 0 0; }}
  .corner.bl {{ bottom: 2.2mm; left: 2.2mm; border-width: 0 0 1.2pt 1.2pt; }}
  .corner.br {{ bottom: 2.2mm; right: 2.2mm; border-width: 0 1.2pt 1.2pt 0; }}

  .cover-invocation {{
    font-size: 11.5pt;
    font-weight: 600;
    color: #6b1d1d;
    letter-spacing: 0.04em;
    line-height: 1.7;
    margin-top: 2mm;
  }}

  .ikonkar {{
    display: inline-block;
    padding: 0 0.8mm;
    font-family: "Nirmala UI", "Raavi", sans-serif;
    font-size: 13pt;
    vertical-align: -0.06em;
  }}

  .cover-center {{
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 3mm;
  }}

  .cover-title {{
    font-size: 21pt;
    font-weight: 700;
    color: #6b1d1d;
    line-height: 1.3;
    margin: 0;
  }}

  .cover-subtitle {{
    font-size: 10.5pt;
    color: #4a3a2f;
    letter-spacing: 0.02em;
    margin: 0;
  }}

  .cover-footer {{
    border-top: 0.5pt solid #d8c7b2;
    padding-top: 3mm;
    width: 72%;
    font-size: 8.5pt;
    color: #6f5c4e;
    line-height: 1.5;
  }}

  /* ---- TABLE OF CONTENTS ---- */
  .toc-heading {{
    font-size: 12.5pt;
    font-weight: 700;
    color: #6b1d1d;
    text-align: center;
    margin-top: 0.5mm;
    margin-bottom: 1mm;
  }}

  .toc-heading-cont {{
    font-size: 10pt;
    color: #6b1d1d;
    margin-bottom: 3mm;
    border-bottom: 0.6pt solid #d8c7b2;
    padding-bottom: 1.5mm;
  }}

  .toc-ornament {{
    text-align: center;
    margin-bottom: 3mm;
  }}

  .toc-list {{
    display: flex;
    flex-direction: column;
    gap: 1.35mm;
  }}

  .toc-row {{
    display: flex;
    align-items: baseline;
    font-size: 7.8pt;
    line-height: 1.42;
    color: #241d19;
  }}

  .toc-num {{
    width: 5.8mm;
    flex: 0 0 5.8mm;
    color: #6b1d1d;
    font-weight: 600;
    font-size: 7.4pt;
  }}

  .toc-title {{
    flex: 0 1 auto;
    min-width: 0;
    padding-right: 1.5mm;
  }}

  .toc-dots {{
    flex: 1 1 auto;
    border-bottom: 0.5pt dotted #bba792;
    margin: 0 1.2mm;
    transform: translateY(-1.5pt);
    min-width: 3mm;
  }}

  .toc-pg {{
    flex: 0 0 auto;
    color: #4a3a2f;
    font-weight: 600;
    font-size: 7.5pt;
    text-align: right;
  }}

  /* ---- CONTENT UNITS ---- */
  .unit {{
    display: block;
    margin: 0;
    padding: 0;
  }}

  .unit.section-gap {{
    padding-top: 3.8mm;
  }}

  .section-head {{
    padding-bottom: 1.9mm;
  }}

  .section-title {{
    font-size: 9.8pt;
    font-weight: 700;
    color: #6b1d1d;
    line-height: 1.35;
  }}

  .section-num {{
    color: #9a6b2f;
    font-size: 8.8pt;
    margin-right: 0.5mm;
  }}

  .section-rule {{
    width: 100%;
    height: 0.6pt;
    background: linear-gradient(to right, #9a6b2f 0%, #dccbb6 75%, transparent 100%);
    margin-top: 1mm;
  }}

  .stanza {{
    margin: 0;
    padding: 0 0 1.85mm 0.5mm;
  }}

  .stanza.last-in-section {{
    padding-bottom: 0;
  }}

  /* ---- BACK COVER ---- */
  .back-wrap {{
    position: absolute;
    inset: 6mm;
    display: flex;
    align-items: stretch;
  }}

  .back-frame {{
    width: 100%;
    border: 0.9pt solid #9a6b2f;
    padding: 2mm;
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
    gap: 5mm;
    padding: 10mm 8mm;
  }}

  .back-invocation {{
    font-size: 10pt;
    color: #6b1d1d;
    font-weight: 600;
  }}

  .back-quote {{
    font-size: 9.8pt;
    color: #3d3129;
    line-height: 1.65;
  }}

  .back-meta {{
    margin-top: 10mm;
    font-size: 7.8pt;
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
    width: 210mm;
    height: 297mm;
    position: relative;
    background: #ffffff;
    overflow: hidden;
  }}

  .a4-slot {{
    position: absolute;
    width: 105mm;
    height: 148.5mm;
    overflow: hidden;
  }}

  .a4-slot.tl {{ top: 0; left: 0; }}
  .a4-slot.tr {{ top: 0; left: 105mm; }}
  .a4-slot.bl {{ top: 148.5mm; left: 0; }}
  .a4-slot.br {{ top: 148.5mm; left: 105mm; }}

  .a4-cut-line {{
    position: absolute;
    top: 148.5mm;
    left: 0;
    right: 0;
    border-top: 0.6pt dashed #9e9e9e;
    pointer-events: none;
    z-index: 20;
  }}

  .a4-fold-tick {{
    position: absolute;
    left: 105mm;
    width: 0;
    border-left: 0.6pt solid #888888;
    pointer-events: none;
    z-index: 20;
  }}
  .a4-fold-tick.top {{ top: 0; height: 4mm; }}
  .a4-fold-tick.mid {{ top: 144.5mm; height: 8mm; }}
  .a4-fold-tick.bot {{ bottom: 0; height: 4mm; }}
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
            # Keep short sections completely intact on one page
            units.append({
                "section": num,
                "isStart": True,
                "html": head_html + "".join(stanza_htmls),
            })
        else:
            # Keep heading attached to first stanza; break cleanly between subsequent stanzas
            first_st = stanza_htmls[0] if stanza_htmls else ""
            units.append({
                "section": num,
                "isStart": True,
                "html": head_html + first_st,
            })
            for st_h in stanza_htmls[1:]:
                units.append({
                    "section": num,
                    "isStart": False,
                    "html": st_h,
                })
    return units


def build_booklet_doc(
    sections: List[Tuple[int, str, List[List[str]]]],
    pages_content_html: List[str],
    section_page_map: Dict[int, int],
    cfg: BookletConfig,
) -> Tuple[str, BookletStats]:
    """Assemble the complete paginated A6 booklet HTML with exact TOC numbers and multiple-of-8 padding."""
    one_line_title = clean_one_line(cfg.title)
    header_right = cfg.header_right if cfg.header_right else one_line_title

    # Build Front Cover
    inv_block = (
        f'<div class="cover-invocation">{format_invocation_html(cfg.invocation)}</div>'
        if cfg.invocation
        else '<div class="cover-invocation"></div>'
    )
    subtitle_block = (
        f'<p class="cover-subtitle">{html.escape(cfg.subtitle)}</p>'
        if cfg.subtitle
        else ""
    )
    cover_sheet = (
        '<section class="a6-sheet cover-sheet" data-page="1">'
        '<div class="cover-wrap"><div class="cover-frame"><div class="cover-inner">'
        '<div class="corner tl"></div><div class="corner tr"></div>'
        '<div class="corner bl"></div><div class="corner br"></div>'
        f'{inv_block}'
        '<div class="cover-center">'
        f'{render_ornament_svg(100)}'
        f'<h1 class="cover-title">{format_multiline_html(cfg.title)}</h1>'
        f'{render_ornament_svg(82)}'
        f'{subtitle_block}'
        '</div>'
        '<div class="cover-footer">'
        f'{len(sections)} {html.escape(cfg.item_label)}<br/>'
        f'{html.escape(cfg.cover_edition)}'
        '</div>'
        '</div></div></div></section>'
    )

    sheets: List[str] = [cover_sheet]

    # Build TOC sheets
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
                    f'<div class="toc-ornament">{render_ornament_svg(72)}</div>'
                )
            else:
                heading_html = (
                    f'<div class="toc-heading toc-heading-cont">'
                    f'{html.escape(cfg.toc_heading)} ({html.escape(cfg.toc_cont_label)})'
                    f'</div>'
                )
            sheets.append(
                f'<section class="a6-sheet {parity} toc-sheet" data-page="{page_num}">'
                f'<div class="a6-inner">{heading_html}<div class="toc-list">{"".join(rows)}</div></div>'
                f'<div class="running-footer">{page_num}</div>'
                f'</section>'
            )

    # Build Content sheets
    for content_html in pages_content_html:
        page_num = len(sheets) + 1
        parity = "odd" if page_num % 2 == 1 else "even"
        hdr_text = header_right if parity == "odd" else cfg.header_left
        hdr_html = (
            f'<div class="running-header">{html.escape(hdr_text)}</div>'
            if hdr_text
            else ""
        )
        sheets.append(
            f'<section class="a6-sheet {parity} content-sheet" data-page="{page_num}">'
            f'{hdr_html}'
            f'<div class="a6-inner">{content_html}</div>'
            f'<div class="running-footer">{page_num}</div>'
            f'</section>'
        )

    natural_pages = len(sheets)
    back_pages = 1 if cfg.include_back_cover else 0
    total_with_back = natural_pages + back_pages
    target_n = math.ceil(total_with_back / 8) * 8
    pad_needed = target_n - total_with_back

    # Blank filler sheets before back cover
    for _ in range(pad_needed):
        page_num = len(sheets) + 1
        sheets.append(f'<section class="a6-sheet filler-sheet" data-page="{page_num}"></section>')

    # Back cover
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
            f'<section class="a6-sheet back-sheet" data-page="{page_num}">'
            f'<div class="back-wrap"><div class="back-frame"><div class="back-inner">'
            f'{back_inv}'
            f'<div class="back-ornament">{render_ornament_svg(78)}</div>'
            f'{back_quote}'
            f'<div class="back-meta">{html.escape(one_line_title)} &bull; {len(sections)} {html.escape(cfg.item_label)}</div>'
            f'</div></div></div></section>'
        )

    stats = BookletStats(
        sections_count=len(sections),
        toc_pages=toc_count,
        content_pages=len(pages_content_html),
        natural_pages=natural_pages,
        target_a6_pages=target_n,
        blank_fillers=pad_needed,
        a5_leaves=target_n // 4,
        a4_sheets=target_n // 8,
        font_size_pt=cfg.font_size_pt,
        line_height=cfg.line_height,
        sheet_map=compute_sheet_map(target_n),
    )

    doc_html = (
        f'<!DOCTYPE html><html lang="{html.escape(cfg.lang)}"><head>'
        f'<meta charset="utf-8" />'
        f'<title>{html.escape(one_line_title)}</title>'
        f'<style>{build_shared_css(cfg)}</style>'
        f'</head><body>{"".join(sheets)}</body></html>'
    )
    return doc_html, stats


def create_cut_fold_overlay() -> PageObject:
    """Minimal vector PDF overlay on A4 portrait with dashed horizontal cut line and fold ticks."""
    mid_x = A4_W_PT / 2.0
    mid_y = A4_H_PT / 2.0
    tick = 3.5 * MM_TO_PT

    cmds = [
        "q",
        "0.68 0.68 0.68 RG",
        "0.35 w",
        "[4 3] 0 d",
        f"0 {mid_y:.2f} m {A4_W_PT:.2f} {mid_y:.2f} l S",
        "[] 0 d",
        "0.45 0.45 0.45 RG",
        "0.5 w",
        f"0 {mid_y:.2f} m {tick:.2f} {mid_y:.2f} l S",
        f"{A4_W_PT - tick:.2f} {mid_y:.2f} m {A4_W_PT:.2f} {mid_y:.2f} l S",
        "0.55 0.55 0.55 RG",
        "0.4 w",
        f"{mid_x:.2f} 0 m {mid_x:.2f} {tick:.2f} l S",
        f"{mid_x:.2f} {mid_y - tick:.2f} m {mid_x:.2f} {mid_y + tick:.2f} l S",
        f"{mid_x:.2f} {A4_H_PT - tick:.2f} m {mid_x:.2f} {A4_H_PT:.2f} l S",
        "Q",
    ]
    stream_bytes = "\n".join(cmds).encode("ascii")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            f"<< /Type /Page /Parent 2 0 R "
            f"/MediaBox [0 0 {A4_W_PT:.2f} {A4_H_PT:.2f}] "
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


def impose_cut_and_stack_a4(src_pdf: Path, dst_pdf: Path) -> List[dict]:
    """Impose A6 portrait pages onto A4 portrait sheets (Cut-and-Stack 2-up A5 saddle-stitch)."""
    reader = PdfReader(str(src_pdf))
    n = len(reader.pages)
    if n % 8 != 0:
        raise ValueError(f"Page count must be a multiple of 8, got {n}")

    sheet_map = compute_sheet_map(n)
    writer = PdfWriter()
    overlay = create_cut_fold_overlay()

    def place_page(dest: PageObject, page_num_1based: int, tx: float, ty: float) -> None:
        src_page = reader.pages[page_num_1based - 1]
        pw = float(src_page.mediabox.width)
        ph = float(src_page.mediabox.height)
        scale = min(A6_W_PT / pw, A6_H_PT / ph)
        ox = tx + (A6_W_PT - pw * scale) / 2.0
        oy = ty + (A6_H_PT - ph * scale) / 2.0
        dest.merge_transformed_page(
            src_page,
            Transformation().scale(scale, scale).translate(ox, oy),
            expand=False,
        )

    for row in sheet_map:
        f_tl, f_tr = row["front"]["top"]
        f_bl, f_br = row["front"]["bottom"]
        front = PageObject.create_blank_page(width=A4_W_PT, height=A4_H_PT)
        place_page(front, f_tl, 0.0, A6_H_PT)
        place_page(front, f_tr, A6_W_PT, A6_H_PT)
        place_page(front, f_bl, 0.0, 0.0)
        place_page(front, f_br, A6_W_PT, 0.0)
        front.merge_page(overlay)
        writer.add_page(front)

        b_tl, b_tr = row["back"]["top"]
        b_bl, b_br = row["back"]["bottom"]
        back = PageObject.create_blank_page(width=A4_W_PT, height=A4_H_PT)
        place_page(back, b_tl, 0.0, A6_H_PT)
        place_page(back, b_tr, A6_W_PT, A6_H_PT)
        place_page(back, b_bl, 0.0, 0.0)
        place_page(back, b_br, A6_W_PT, 0.0)
        back.merge_page(overlay)
        writer.add_page(back)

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
        self._loaded_mode: str = ""  # "a6" or "a4"

    def start(self) -> None:
        if self._browser is not None:
            return
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=True)
        self._page = self._browser.new_page(
            viewport={"width": 900, "height": 1200},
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
        """Measure and paginate exact A6 content boxes directly inside Chromium."""
        page = self._ensure_page()
        units = build_units_data(sections)
        content_h_mm = A6_H_MM - cfg.margin_top_mm - cfg.margin_bottom_mm
        content_w_mm = A6_W_MM - cfg.margin_inner_mm - cfg.margin_outer_mm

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
        """Compute exact layout, build final WYSIWYG A6 HTML, and return live booklet stats."""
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
        min_pt: float = 7.4,
        max_pt: float = 11.2,
    ) -> Tuple[BookletConfig, BookletStats]:
        """
        Intelligently find the most readable font size near `cfg.font_size_pt`
        that lands cleanly on an exact multiple of 8 A6 pages (0 blank filler pages).
        """
        # Try current setting first
        cur_stats = self.layout(sections, cfg)
        if cur_stats.blank_fillers == 0:
            return cfg, cur_stats

        # Search candidates sorted by closeness to current font size (slight preference for larger text on tie)
        candidates: List[float] = []
        pt = min_pt
        while pt <= max_pt + 1e-6:
            candidates.append(round(pt, 2))
            pt += 0.1
        candidates.sort(key=lambda x: (abs(x - cfg.font_size_pt), -x))

        best_cfg = cfg
        best_stats = cur_stats
        for cand_pt in candidates[:28]:
            if abs(cand_pt - cfg.font_size_pt) < 1e-6:
                continue
            ratio = cfg.line_height
            if cand_pt < cfg.font_size_pt:
                # Gently tighten line-height if needed for small text
                ratio = max(1.30, round(cfg.line_height - (cfg.font_size_pt - cand_pt) * 0.04, 2))
            trial_cfg = BookletConfig(**{**cfg.__dict__, "font_size_pt": cand_pt, "line_height": ratio})
            pages_html, _ = self._paginate_in_dom(sections, trial_cfg)
            toc_count = (
                math.ceil(len(sections) / max(1, trial_cfg.toc_items_per_page))
                if trial_cfg.include_toc
                else 0
            )
            natural = 1 + toc_count + len(pages_html)
            with_back = natural + (1 if trial_cfg.include_back_cover else 0)
            target = math.ceil(with_back / 8) * 8
            blanks = target - with_back

            if blanks == 0:
                best_cfg = trial_cfg
                best_stats = self.layout(sections, trial_cfg)
                return best_cfg, best_stats
            if blanks < best_stats.blank_fillers:
                best_cfg = trial_cfg
                best_stats = self.layout(sections, trial_cfg)

        return best_cfg, best_stats

    def _ensure_a6_loaded(self) -> Page:
        page = self._ensure_page()
        if self._loaded_mode != "a6":
            page.set_content(self._last_doc_html, wait_until="load")
            self._loaded_mode = "a6"
        return page

    def screenshot_a6_page(self, page_num: int, max_width_px: int = 440) -> bytes:
        """Return crisp PNG bytes for a single A6 page (1-based)."""
        if not self._last_doc_html:
            raise RuntimeError("Call layout() before rendering a preview.")
        page = self._ensure_a6_loaded()
        # Scale factor so screenshot fits cleanly inside max_width_px without Pillow resize
        # At 96 CSS dpi, 105mm = 396.85 CSS px
        css_w_px = A6_W_MM * (96.0 / 25.4)
        css_h_px = A6_H_MM * (96.0 / 25.4)
        scale = max(0.5, min(2.0, max_width_px / css_w_px))
        page.set_viewport_size({
            "width": max(900, int(math.ceil(css_w_px * scale)) + 40),
            "height": max(1200, int(math.ceil(css_h_px * scale)) + 40),
        })
        loc = page.locator(f'.a6-sheet[data-page="{page_num}"]')
        if loc.count() == 0:
            raise IndexError(f"Page {page_num} not found in layout.")
        page.evaluate(f"() => {{ document.body.style.zoom = '{scale:.4f}'; }}")
        data = loc.screenshot(type="png")
        page.evaluate("() => { document.body.style.zoom = '1'; }")
        return data

    def screenshot_a4_sheet(self, sheet_num: int, side: str = "front", max_width_px: int = 480) -> bytes:
        """Return crisp PNG bytes for an imposed A4 portrait sheet (`front` or `back`, 1-based)."""
        if not self._last_doc_html or not self._last_cfg or not self._last_sheet_map:
            raise RuntimeError("Call layout() before rendering an A4 preview.")
        idx = sheet_num - 1
        if idx < 0 or idx >= len(self._last_sheet_map):
            raise IndexError(f"A4 sheet {sheet_num} out of range.")
        entry = self._last_sheet_map[idx][side]
        tl, tr = entry["top"]
        bl, br = entry["bottom"]

        # Extract the exact inner <section class="a6-sheet"...> markup for those 4 pages
        a6_page = self._ensure_a6_loaded()
        slot_htmls = a6_page.evaluate(
            """(nums) => nums.map(n => {
                const el = document.querySelector(`.a6-sheet[data-page="${n}"]`);
                return el ? el.outerHTML : '';
            })""",
            [tl, tr, bl, br],
        )

        # At 96 CSS dpi, A4 width 210mm = 793.7 CSS px
        css_w_px = A4_W_MM * (96.0 / 25.4)
        scale = max(0.35, min(1.5, max_width_px / css_w_px))
        target_w = int(round(css_w_px * scale))
        target_h = int(round((A4_H_MM * (96.0 / 25.4)) * scale))

        preview_html = (
            f'<!DOCTYPE html><html lang="{html.escape(self._last_cfg.lang)}"><head><meta charset="utf-8" />'
            f'<style>{build_shared_css(self._last_cfg)}</style></head>'
            f'<body class="a4-preview-body" style="zoom:{scale:.4f};">'
            f'<div class="a4-preview-sheet">'
            f'<div class="a4-slot tl">{slot_htmls[0]}</div>'
            f'<div class="a4-slot tr">{slot_htmls[1]}</div>'
            f'<div class="a4-slot bl">{slot_htmls[2]}</div>'
            f'<div class="a4-slot br">{slot_htmls[3]}</div>'
            f'<div class="a4-cut-line"></div>'
            f'<div class="a4-fold-tick top"></div>'
            f'<div class="a4-fold-tick mid"></div>'
            f'<div class="a4-fold-tick bot"></div>'
            f'</div></body></html>'
        )
        # Set viewport to exact scaled A4 dimensions (device_scale_factor=1.5 is active, so use separate clip)
        page = self._ensure_page()
        page.set_viewport_size({"width": max(target_w + 20, 400), "height": max(target_h + 20, 500)})
        page.set_content(preview_html, wait_until="load")
        self._loaded_mode = "a4"
        return page.locator(".a4-preview-sheet").screenshot(type="png")

    def export_pdfs(self, out_dir: Path, prefix: str) -> Tuple[Path, Path, BookletStats]:
        """Export exact vector A6 single-page PDF and imposed A4 portrait booklet PDF."""
        if not self._last_doc_html or not self._last_stats:
            raise RuntimeError("Call layout() before exporting PDFs.")
        out_dir.mkdir(parents=True, exist_ok=True)
        out_a6 = out_dir / f"{prefix}-a6-pages.pdf"
        out_a4 = out_dir / f"{prefix}-a4-booklet.pdf"

        page = self._ensure_a6_loaded()
        page.evaluate("() => { document.body.style.zoom = '1'; }")
        page.emulate_media(media="print")
        page.pdf(
            path=str(out_a6),
            prefer_css_page_size=True,
            print_background=True,
        )
        page.emulate_media(media="screen")

        sheet_map = impose_cut_and_stack_a4(out_a6, out_a4)
        self._last_stats.sheet_map = sheet_map
        return out_a6, out_a4, self._last_stats


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert a Markdown file or GitHub URL into a printable A6 booklet imposed on A4 paper."
    )
    parser.add_argument("input", help="Path to a local Markdown (.md) file or an HTTP(S)/GitHub URL.")
    parser.add_argument("-o", "--output-dir", default=".", help="Directory for output PDFs (default: current directory).")
    parser.add_argument("--prefix", default=None, help="Output filename prefix (default: input filename stem).")
    parser.add_argument("--title", default=None, help="Cover title (use '|' or '\\n' for manual line breaks).")
    parser.add_argument("--subtitle", default=None, help="Cover subtitle.")
    parser.add_argument("--invocation", default=None, help="Optional top cover invocation.")
    parser.add_argument("--header-left", default=None, help="Running header on even (left-hand) pages.")
    parser.add_argument("--header-right", default=None, help="Running header on odd (right-hand) pages.")
    parser.add_argument("--toc-heading", default=None, help="Heading for table of contents.")
    parser.add_argument("--toc-cont", default=None, help="Suffix for continued TOC pages.")
    parser.add_argument("--toc-per-page", type=int, default=16, help="Entries per TOC page (default: 16).")
    parser.add_argument("--no-toc", action="store_true", help="Omit the table of contents.")
    parser.add_argument("--item-label", default=None, help="Plural label shown on cover/back cover.")
    parser.add_argument("--edition", default=None, help="Footer line on the front cover.")
    parser.add_argument("--back-invocation", default=None, help="Optional top line on the back cover.")
    parser.add_argument("--back-quote", default=None, help="Optional quote on the back cover (use '|' for line breaks).")
    parser.add_argument("--no-back-cover", action="store_true", help="Omit the back cover.")
    parser.add_argument("--font-family", default=None, help="CSS font-family stack.")
    parser.add_argument("--font-size", type=float, default=8.6, help="Body font size in pt (default: 8.6).")
    parser.add_argument("--line-height", type=float, default=1.39, help="Body line-height ratio (default: 1.39).")
    parser.add_argument("--inner-margin", type=float, default=12.5, help="Binding gutter margin in mm (default: 12.5).")
    parser.add_argument("--outer-margin", type=float, default=8.5, help="Outer margin in mm (default: 8.5).")
    parser.add_argument("--auto-fit", action="store_true", help="Automatically adjust font size to hit an exact multiple of 8 pages.")
    parser.add_argument("--lang", default=None, help="HTML lang attribute.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    raw_md, default_prefix = load_markdown(args.input)
    sections = parse_markdown(raw_md)
    detected = detect_script_and_defaults(raw_md, default_prefix)
    print(f"Parsed {len(sections)} sections (detected script: {detected['script']}).")

    cfg = BookletConfig(
        title=args.title if args.title is not None else detected["title"],
        subtitle=args.subtitle if args.subtitle is not None else detected["subtitle"],
        invocation=args.invocation if args.invocation is not None else detected["invocation"],
        header_left=args.header_left if args.header_left is not None else detected["header_left"],
        header_right=args.header_right if args.header_right is not None else detected["header_right"],
        toc_heading=args.toc_heading if args.toc_heading is not None else detected["toc_heading"],
        toc_cont_label=args.toc_cont if args.toc_cont is not None else detected["toc_cont_label"],
        toc_items_per_page=args.toc_per_page,
        include_toc=not args.no_toc,
        item_label=args.item_label if args.item_label is not None else detected["item_label"],
        cover_edition=args.edition if args.edition is not None else detected["cover_edition"],
        back_invocation=args.back_invocation if args.back_invocation is not None else detected["back_invocation"],
        back_quote=args.back_quote if args.back_quote is not None else detected["back_quote"],
        include_back_cover=not args.no_back_cover,
        font_family=args.font_family if args.font_family is not None else detected["font_family"],
        font_size_pt=args.font_size,
        line_height=args.line_height,
        margin_inner_mm=args.inner_margin,
        margin_outer_mm=args.outer_margin,
        lang=args.lang if args.lang is not None else detected["lang"],
    )

    out_dir = Path(args.output_dir).expanduser().resolve()
    prefix = args.prefix or default_prefix

    with BookletEngine() as engine:
        if args.auto_fit:
            cfg, stats = engine.auto_fit(sections, cfg)
            print(
                f"Auto-fit selected: {cfg.font_size_pt:.1f} pt, line-height {cfg.line_height:.2f} "
                f"-> {stats.target_a6_pages} pages ({stats.blank_fillers} blank fillers)."
            )
        else:
            stats = engine.layout(sections, cfg)

        out_a6, out_a4, stats = engine.export_pdfs(out_dir, prefix)
        print(f"Created: {out_a6}")
        print(f"Created: {out_a4}")
        print(
            f"Imposition: {stats.a4_sheets} A4 sheet(s) "
            f"({stats.a4_sheets * 2} PDF pages) -> {stats.a5_leaves} A5 folded leaves "
            f"-> {stats.target_a6_pages} A6 pages (blank fillers: {stats.blank_fillers})"
        )
        for row in stats.sheet_map:
            print(
                f"  A4 Sheet {row['a4_sheet']}: "
                f"Front top {row['front']['top']} / bot {row['front']['bottom']} | "
                f"Back top {row['back']['top']} / bot {row['back']['bottom']}"
            )


if __name__ == "__main__":
    main()
