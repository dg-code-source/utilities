"""
Convert a Markdown file (or GitHub URL) into:
  1. <prefix>-a6-pages.pdf   — single A6 pages (105 x 148.5 mm)
  2. <prefix>-a4-booklet.pdf — print-ready A4 portrait (210 x 297 mm) using
                               Cut-and-Stack 2-up A5 saddle-stitch imposition

Uses headless Chromium via Playwright for accurate complex-script shaping
(Devanagari, Gurmukhi, Arabic, CJK, Latin, etc.) and pypdf for imposition.
"""

from __future__ import annotations

import argparse
import html
import io
import math
import re
import urllib.request
from pathlib import Path
from typing import List, Tuple

from playwright.sync_api import sync_playwright
from pypdf import PageObject, PdfReader, PdfWriter, Transformation

# Exact ISO A-series dimensions in millimeters and PDF points (1 in = 25.4 mm = 72 pt)
MM_TO_PT = 72.0 / 25.4
A6_W_MM, A6_H_MM = 105.0, 148.5
A4_W_MM, A4_H_MM = 210.0, 297.0

A6_W_PT = A6_W_MM * MM_TO_PT
A6_H_PT = A6_H_MM * MM_TO_PT
A4_W_PT = A4_W_MM * MM_TO_PT
A4_H_PT = A4_H_MM * MM_TO_PT


def to_raw_github_url(url: str) -> str:
    """Convert a github.com/.../blob/... URL into its raw.githubusercontent.com equivalent."""
    m = re.match(r"^https?://github\.com/([^/]+)/([^/]+)/blob/([^/]+)/(.+)$", url)
    if m:
        owner, repo, branch, path = m.groups()
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}"
    return url


def load_markdown(source: str) -> Tuple[str, str]:
    """Load Markdown content from a local file path or HTTP(S) URL. Returns (text, default_prefix)."""
    if re.match(r"^https?://", source):
        raw_url = to_raw_github_url(source)
        with urllib.request.urlopen(raw_url, timeout=30) as resp:
            text = resp.read().decode("utf-8")
        stem = Path(raw_url.split("?")[0]).stem or "booklet"
        return text, stem

    md_path = Path(source).expanduser().resolve()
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
    cur_title: str | None = None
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


def render_ornament_svg(width_px: int = 90) -> str:
    return f"""
    <svg width="{width_px}" height="18" viewBox="0 0 120 24" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <line x1="2" y1="12" x2="44" y2="12" stroke="#9a6b2f" stroke-width="0.9"/>
      <path d="M48 12 L60 4 L72 12 L60 20 Z" stroke="#6b1d1d" stroke-width="1.1" fill="#f7f1e6"/>
      <circle cx="60" cy="12" r="2.2" fill="#6b1d1d"/>
      <line x1="76" y1="12" x2="118" y2="12" stroke="#9a6b2f" stroke-width="0.9"/>
    </svg>
    """


def format_multiline_html(text: str) -> str:
    """Escape text and convert literal `\\n` or `|` separators into <br/> tags."""
    normalized = text.replace("\\n", "\n").replace("|", "\n")
    return "<br/>".join(html.escape(part.strip()) for part in normalized.splitlines() if part.strip())


def format_invocation_html(text: str) -> str:
    """Give Gurmukhi Ik Onkar (ੴ) clean horizontal breathing room if present."""
    escaped = html.escape(text)
    return escaped.replace("ੴ", '<span class="ikonkar">ੴ</span>')


def build_html(
    sections: List[Tuple[int, str, List[List[str]]]],
    *,
    title: str,
    subtitle: str,
    invocation: str,
    header_left: str,
    header_right: str,
    toc_heading: str,
    toc_cont_label: str,
    item_label: str,
    cover_edition: str,
    back_invocation: str,
    back_quote: str,
    font_family: str,
    toc_pages: dict[int, int] | None = None,
    include_markers: bool = False,
    font_size_pt: float = 8.6,
    line_height: float = 1.39,
    pad_blank_pages: int = 0,
    include_back_cover: bool = True,
    include_toc: bool = True,
    toc_items_per_page: int = 16,
    lang: str = "hi",
) -> str:
    """Generate print-ready A6 HTML with alternating inner/outer binding margins."""
    toc_html_parts: List[str] = []
    if include_toc:
        groups = [
            sections[i:i + toc_items_per_page]
            for i in range(0, len(sections), toc_items_per_page)
        ]
        for gi, group in enumerate(groups):
            rows: List[str] = []
            for num, sec_title, _ in group:
                pg_str = str(toc_pages[num]) if toc_pages and num in toc_pages else "—"
                rows.append(
                    f'<div class="toc-row">'
                    f'<span class="toc-num">{num}.</span>'
                    f'<span class="toc-title">{html.escape(sec_title)}</span>'
                    f'<span class="toc-dots"></span>'
                    f'<span class="toc-pg">{pg_str}</span>'
                    f'</div>'
                )
            if gi == 0:
                heading_html = (
                    f'<div class="toc-heading">{html.escape(toc_heading)}</div>'
                    f'<div class="toc-ornament">{render_ornament_svg(72)}</div>'
                )
            else:
                heading_html = (
                    f'<div class="toc-heading toc-heading-cont">'
                    f'{html.escape(toc_heading)} ({html.escape(toc_cont_label)})'
                    f'</div>'
                )
            toc_html_parts.append(
                f'<section class="toc-page">{heading_html}'
                f'<div class="toc-list">{"".join(rows)}</div></section>'
            )

    section_html_parts: List[str] = []
    for num, sec_title, stanzas in sections:
        marker = (
            f'<span class="marker">%%SEC_{num:03d}%%</span>'
            if include_markers
            else ""
        )
        total_lines = sum(len(st) for st in stanzas)
        # Keep compact sections (<=12 lines) intact; always keep heading glued to first stanza
        cls = "section keep-together" if total_lines <= 12 else "section"
        stanza_blocks = [
            f'<p class="stanza">{"<br/>".join(html.escape(ln) for ln in st)}</p>'
            for st in stanzas
        ]
        first_stanza = stanza_blocks[0] if stanza_blocks else ""
        rest_stanzas = "".join(stanza_blocks[1:])
        section_html_parts.append(
            f'<article class="{cls}">'
            f'<div class="section-lead">'
            f'<div class="section-head">'
            f'<div class="section-title">{marker}'
            f'<span class="section-num">{num}.</span> {html.escape(sec_title)}</div>'
            f'<div class="section-rule"></div>'
            f'</div>'
            f'{first_stanza}'
            f'</div>'
            f'<div class="stanzas">{rest_stanzas}</div>'
            f'</article>'
        )

    filler_html = "".join('<section class="blank-filler"></section>' for _ in range(pad_blank_pages))

    clean_title_oneline = re.sub(r"\s+", " ", title.replace("\\n", " ").replace("|", " ")).strip()

    back_cover_html = ""
    if include_back_cover:
        back_inv_html = (
            f'<div class="back-invocation">{format_invocation_html(back_invocation)}</div>'
            if back_invocation
            else ""
        )
        back_quote_html = (
            f'<div class="back-quote">{format_multiline_html(back_quote)}</div>'
            if back_quote
            else ""
        )
        back_cover_html = f"""
        <section class="back-cover">
          <div class="back-frame">
            <div class="back-inner">
              {back_inv_html}
              <div class="back-ornament">{render_ornament_svg(78)}</div>
              {back_quote_html}
              <div class="back-meta">
                {html.escape(clean_title_oneline)} &bull; {len(sections)} {html.escape(item_label)}
              </div>
            </div>
          </div>
        </section>
        """

    css_header_left = header_left.replace('"', '\\"')
    css_header_right = header_right.replace('"', '\\"')
    inv_block = (
        f'<div class="cover-invocation">{format_invocation_html(invocation)}</div>'
        if invocation
        else '<div class="cover-invocation"></div>'
    )
    subtitle_block = (
        f'<p class="cover-subtitle">{html.escape(subtitle)}</p>'
        if subtitle
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="{html.escape(lang)}">
<head>
<meta charset="utf-8" />
<title>{html.escape(clean_title_oneline)}</title>
<style>
  @page {{
    size: 105mm 148.5mm;
    margin: 12mm 9mm 12.5mm 12.5mm;
    @bottom-center {{
      content: counter(page);
      font-family: {font_family};
      font-size: 7.2pt;
      color: #6f5c4e;
      letter-spacing: 0.04em;
    }}
  }}

  /* Right-hand (odd) pages: binding gutter on LEFT */
  @page :right {{
    margin-left: 12.5mm;
    margin-right: 8.5mm;
    @top-right {{
      content: "{css_header_right}";
      font-family: {font_family};
      font-size: 6.4pt;
      color: #8c7767;
      border-bottom: 0.4pt solid #e0d3c3;
      padding-bottom: 1.5mm;
      margin-bottom: 2mm;
      width: 100%;
      text-align: right;
    }}
  }}

  /* Left-hand (even) pages: binding gutter on RIGHT */
  @page :left {{
    margin-left: 8.5mm;
    margin-right: 12.5mm;
    @top-left {{
      content: "{css_header_left}";
      font-family: {font_family};
      font-size: 6.4pt;
      color: #8c7767;
      border-bottom: 0.4pt solid #e0d3c3;
      padding-bottom: 1.5mm;
      margin-bottom: 2mm;
      width: 100%;
      text-align: left;
    }}
  }}

  @page cover {{
    margin: 6mm;
    @top-left {{ content: none; }}
    @top-right {{ content: none; }}
    @bottom-center {{ content: none; }}
  }}

  @page toc {{
    @top-left {{ content: none; }}
    @top-right {{ content: none; }}
  }}

  @page filler {{
    @top-left {{ content: none; }}
    @top-right {{ content: none; }}
    @bottom-center {{ content: none; }}
  }}

  @page backcover {{
    margin: 6mm;
    @top-left {{ content: none; }}
    @top-right {{ content: none; }}
    @bottom-center {{ content: none; }}
  }}

  * {{
    box-sizing: border-box;
  }}

  body {{
    margin: 0;
    padding: 0;
    font-family: {font_family};
    font-size: {font_size_pt}pt;
    line-height: {line_height};
    color: #1c1614;
    background: #ffffff;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}

  /* ---- FRONT COVER ---- */
  .cover {{
    page: cover;
    break-after: page;
    width: 100%;
    height: 136mm;
    display: flex;
    align-items: stretch;
    justify-content: center;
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
  .toc-page {{
    page: toc;
    break-after: page;
  }}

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

  /* ---- SECTION CONTENT ---- */
  .content-start {{
    page: auto;
  }}

  .section {{
    margin-bottom: 4.1mm;
  }}

  .section.keep-together {{
    break-inside: avoid;
    page-break-inside: avoid;
  }}

  .section-lead {{
    break-inside: avoid;
    page-break-inside: avoid;
  }}

  .section-head {{
    break-after: avoid;
    page-break-after: avoid;
    margin-bottom: 1.9mm;
  }}

  .section-title {{
    position: relative;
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
    margin: 0 0 1.85mm 0;
    padding-left: 0.5mm;
    break-inside: avoid;
    page-break-inside: avoid;
    orphans: 2;
    widows: 2;
  }}

  .stanza:last-child {{
    margin-bottom: 0;
  }}

  .marker {{
    font-size: 3pt;
    color: #ffffff;
    position: absolute;
    left: 0;
    top: 0;
    z-index: -1;
    pointer-events: none;
  }}

  /* ---- FILLER / BLANK PAGES ---- */
  .blank-filler {{
    page: filler;
    break-before: page;
    height: 100%;
  }}

  /* ---- BACK COVER ---- */
  .back-cover {{
    page: backcover;
    break-before: page;
    width: 100%;
    height: 136mm;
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
</style>
</head>
<body>
  <section class="cover">
    <div class="cover-frame">
      <div class="cover-inner">
        <div class="corner tl"></div>
        <div class="corner tr"></div>
        <div class="corner bl"></div>
        <div class="corner br"></div>
        {inv_block}
        <div class="cover-center">
          {render_ornament_svg(100)}
          <h1 class="cover-title">{format_multiline_html(title)}</h1>
          {render_ornament_svg(82)}
          {subtitle_block}
        </div>
        <div class="cover-footer">
          {len(sections)} {html.escape(item_label)}<br/>
          {html.escape(cover_edition)}
        </div>
      </div>
    </div>
  </section>

  {"".join(toc_html_parts)}

  <main class="content-start">
    {"".join(section_html_parts)}
  </main>

  {filler_html}
  {back_cover_html}
</body>
</html>
"""


def render_pdf(html_content: str, pdf_path: Path, temp_html: Path) -> None:
    temp_html.write_text(html_content, encoding="utf-8")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(temp_html.as_uri(), wait_until="load")
        page.emulate_media(media="print")
        page.pdf(
            path=str(pdf_path),
            prefer_css_page_size=True,
            print_background=True,
        )
        browser.close()


def find_section_pages(pdf_path: Path, count: int) -> dict[int, int]:
    reader = PdfReader(str(pdf_path))
    mapping: dict[int, int] = {}
    for p_idx, page in enumerate(reader.pages, start=1):
        txt = page.extract_text() or ""
        for num in range(1, count + 1):
            if num not in mapping and f"%%SEC_{num:03d}%%" in txt:
                mapping[num] = p_idx
    return mapping


def create_cut_fold_overlay() -> PageObject:
    """
    Minimal vector PDF overlay on A4 portrait:
      - faint dashed horizontal cut line at y = 148.5 mm (exact midpoint)
      - subtle edge crop ticks and vertical center fold ticks
    """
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


def impose_cut_and_stack_a4(src_pdf: Path, dst_pdf: Path) -> dict:
    """
    Impose A6 portrait pages (105 x 148.5 mm) onto A4 portrait sheets (210 x 297 mm)
    using Cut-and-Stack 2-up A5 saddle-stitch imposition.
    """
    reader = PdfReader(str(src_pdf))
    n = len(reader.pages)
    if n % 8 != 0:
        raise ValueError(f"Page count must be a multiple of 8, got {n}")

    m = n // 4  # total A5 folded leaves
    h = m // 2  # total A4 portrait sheets

    writer = PdfWriter()
    overlay = create_cut_fold_overlay()
    sheet_map = []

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

    for s in range(h):
        k_top = s       # outer half of booklet
        k_bot = s + h   # inner half of booklet

        # Front of A4 sheet s (odd PDF page)
        f_tl, f_tr = n - 2 * k_top, 2 * k_top + 1
        f_bl, f_br = n - 2 * k_bot, 2 * k_bot + 1
        front = PageObject.create_blank_page(width=A4_W_PT, height=A4_H_PT)
        place_page(front, f_tl, 0.0, A6_H_PT)
        place_page(front, f_tr, A6_W_PT, A6_H_PT)
        place_page(front, f_bl, 0.0, 0.0)
        place_page(front, f_br, A6_W_PT, 0.0)
        front.merge_page(overlay)
        writer.add_page(front)

        # Back of A4 sheet s (even PDF page) — duplex flip on LONG edge
        b_tl, b_tr = 2 * k_top + 2, n - 2 * k_top - 1
        b_bl, b_br = 2 * k_bot + 2, n - 2 * k_bot - 1
        back = PageObject.create_blank_page(width=A4_W_PT, height=A4_H_PT)
        place_page(back, b_tl, 0.0, A6_H_PT)
        place_page(back, b_tr, A6_W_PT, A6_H_PT)
        place_page(back, b_bl, 0.0, 0.0)
        place_page(back, b_br, A6_W_PT, 0.0)
        back.merge_page(overlay)
        writer.add_page(back)

        sheet_map.append({
            "a4_sheet": s + 1,
            "front": {"top": (f_tl, f_tr), "bottom": (f_bl, f_br)},
            "back": {"top": (b_tl, b_tr), "bottom": (b_bl, b_br)},
        })

    with open(dst_pdf, "wb") as f:
        writer.write(f)

    return {
        "a6_pages": n,
        "a5_sheets": m,
        "a4_sheets": h,
        "a4_pdf_pages": h * 2,
        "sheet_map": sheet_map,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert a Markdown file or GitHub URL into a printable A6 booklet imposed on A4 paper."
    )
    parser.add_argument(
        "input",
        help="Path to a local Markdown (.md) file or an HTTP(S)/GitHub URL.",
    )
    parser.add_argument("-o", "--output-dir", default=".", help="Directory for output PDFs (default: current directory).")
    parser.add_argument("--prefix", default=None, help="Output filename prefix (default: input filename stem).")
    parser.add_argument("--title", default=None, help="Cover title (use '|' or '\\n' for manual line breaks).")
    parser.add_argument("--subtitle", default="", help="Cover subtitle.")
    parser.add_argument("--invocation", default="", help="Optional top cover invocation (e.g. '॥ ੴ सतिनाम ॥').")
    parser.add_argument("--header-left", default="", help="Running header on even (left-hand) pages.")
    parser.add_argument("--header-right", default=None, help="Running header on odd (right-hand) pages (default: title).")
    parser.add_argument("--toc-heading", default="Contents", help="Heading for table of contents.")
    parser.add_argument("--toc-cont", default="cont.", help="Suffix for continued TOC pages.")
    parser.add_argument("--toc-per-page", type=int, default=16, help="Entries per TOC page (default: 16).")
    parser.add_argument("--no-toc", action="store_true", help="Omit the table of contents.")
    parser.add_argument("--item-label", default="sections", help="Plural label shown on cover/back cover (e.g. 'शबद').")
    parser.add_argument("--edition", default="Pocket Edition (A6)", help="Footer line on the front cover.")
    parser.add_argument("--back-invocation", default="", help="Optional top line on the back cover.")
    parser.add_argument("--back-quote", default="", help="Optional quote on the back cover (use '|' for line breaks).")
    parser.add_argument("--no-back-cover", action="store_true", help="Omit the back cover.")
    parser.add_argument(
        "--font-family",
        default='"Nirmala UI", "Noto Sans Devanagari", "Segoe UI", "Kokila", "Mangal", sans-serif',
        help="CSS font-family stack.",
    )
    parser.add_argument("--font-size", type=float, default=8.6, help="Body font size in pt (default: 8.6).")
    parser.add_argument("--line-height", type=float, default=1.39, help="Body line-height ratio (default: 1.39).")
    parser.add_argument("--lang", default="hi", help="HTML lang attribute (default: hi).")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    raw_md, default_prefix = load_markdown(args.input)
    sections = parse_markdown(raw_md)
    print(f"Parsed {len(sections)} sections.")

    out_dir = Path(args.output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = args.prefix or default_prefix

    out_a6 = out_dir / f"{prefix}-a6-pages.pdf"
    out_a4 = out_dir / f"{prefix}-a4-booklet.pdf"
    temp_html = out_dir / "_booklet_render.html"
    pass1_pdf = out_dir / "_pass1.pdf"

    title = args.title or default_prefix.replace("-", " ").replace("_", " ").title()
    one_line_title = re.sub(r"\s+", " ", title.replace("\\n", " ").replace("|", " ")).strip()
    header_right = args.header_right if args.header_right is not None else one_line_title

    common_kwargs = dict(
        title=title,
        subtitle=args.subtitle,
        invocation=args.invocation,
        header_left=args.header_left,
        header_right=header_right,
        toc_heading=args.toc_heading,
        toc_cont_label=args.toc_cont,
        item_label=args.item_label,
        cover_edition=args.edition,
        back_invocation=args.back_invocation,
        back_quote=args.back_quote,
        font_family=args.font_family,
        font_size_pt=args.font_size,
        line_height=args.line_height,
        include_toc=not args.no_toc,
        toc_items_per_page=args.toc_per_page,
        lang=args.lang,
    )

    try:
        # Pass 1: measure page count and collect exact section page numbers
        html_p1 = build_html(
            sections,
            toc_pages=None,
            include_markers=True,
            pad_blank_pages=0,
            include_back_cover=False,
            **common_kwargs,
        )
        render_pdf(html_p1, pass1_pdf, temp_html)
        raw_pages = len(PdfReader(str(pass1_pdf)).pages)
        toc_map = find_section_pages(pass1_pdf, len(sections))
        if len(toc_map) != len(sections):
            missing = [n for n in range(1, len(sections) + 1) if n not in toc_map]
            raise RuntimeError(f"Failed to locate markers for sections: {missing}")

        back_pages = 0 if args.no_back_cover else 1
        total_with_back = raw_pages + back_pages
        target_n = math.ceil(total_with_back / 8) * 8
        pad_needed = target_n - total_with_back

        print(f"Pass 1 natural pages: {raw_pages} | Target A6 pages: {target_n} (blank fillers: {pad_needed})")

        # Pass 2: render final A6 PDF with exact TOC numbers, fillers, and back cover
        html_p2 = build_html(
            sections,
            toc_pages=toc_map,
            include_markers=False,
            pad_blank_pages=pad_needed,
            include_back_cover=not args.no_back_cover,
            **common_kwargs,
        )
        render_pdf(html_p2, out_a6, temp_html)
        final_a6_pages = len(PdfReader(str(out_a6)).pages)
        if final_a6_pages != target_n:
            raise RuntimeError(f"Page count mismatch! Expected {target_n}, got {final_a6_pages}.")

        # Impose onto A4 portrait sheets (Cut-and-Stack 2-up A5 saddle-stitch)
        info = impose_cut_and_stack_a4(out_a6, out_a4)
        print(f"Created: {out_a6}")
        print(f"Created: {out_a4}")
        print(
            f"Imposition: {info['a4_sheets']} A4 sheet(s) "
            f"({info['a4_pdf_pages']} PDF pages) -> {info['a5_sheets']} A5 folded leaves "
            f"-> {info['a6_pages']} A6 pages"
        )
        for row in info["sheet_map"]:
            print(
                f"  A4 Sheet {row['a4_sheet']}: "
                f"Front top {row['front']['top']} / bot {row['front']['bottom']} | "
                f"Back top {row['back']['top']} / bot {row['back']['bottom']}"
            )
    finally:
        for p in (pass1_pdf, temp_html):
            if p.exists():
                p.unlink()


if __name__ == "__main__":
    main()
