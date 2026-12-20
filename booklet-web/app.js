/*
 * Booklet PDF Generator — Static Browser App (Desktop & Android)
 * Supports A5 (0 cuts), A6 (1 cut), and A7 (2 cuts) booklets imposed on A4 paper.
 * Zero backend, zero WASM overhead — uses the browser's own HarfBuzz shaping & CSS layout.
 */
(() => {
  "use strict";

  const MM_TO_PX = 96 / 25.4;
  const SAMPLE_GURBANI_URL =
    "https://github.com/dg-code-source/religious-songs/blob/main/gurbani-lyrics.md";

  const BOOKLET_SIZES = {
    A5: {
      name: "A5",
      pageW: 148.5,
      pageH: 210.0,
      a4W: 297.0,
      a4H: 210.0,
      a4Orientation: "Landscape",
      flipEdge: "SHORT edge",
      cols: 2,
      rows: 1,
      pagesPerSheet: 4,
      multipleOf: 4,
      cuts: 0,
      scaleFactor: 1.4142,
      defaultFontPt: 11.4,
      defaultLh: 1.46,
      minFontPt: 8.5,
      maxFontPt: 15.0,
      marginInner: 16.0,
      marginOuter: 11.5,
      marginTop: 15.5,
      marginBottom: 15.5,
      coverInset: 8.5,
      coverPadV: 16.0,
      coverPadH: 9.0,
      coverTitlePt: 28.0,
      coverSubtitlePt: 13.5,
      coverInvPt: 14.5,
      coverFooterPt: 10.5,
      sectionTitlePt: 12.6,
      sectionNumPt: 11.2,
      sectionGap: 5.0,
      sectionHeadPb: 2.4,
      stanzaPb: 2.5,
      tocHeadingPt: 16.5,
      tocContPt: 13.0,
      tocRowPt: 10.2,
      tocNumW: 7.5,
      tocGap: 1.9,
      tocPerPage: 20,
      headerPt: 8.0,
      footerPt: 9.0,
      backInvPt: 13.0,
      backQuotePt: 13.0,
      backMetaPt: 9.8,
      ornCover: 135,
      ornSmall: 96,
      summary: "148.5 × 210 mm • A4 Landscape • Flip SHORT edge • 0 cuts (fold & staple)",
    },
    A6: {
      name: "A6",
      pageW: 105.0,
      pageH: 148.5,
      a4W: 210.0,
      a4H: 297.0,
      a4Orientation: "Portrait",
      flipEdge: "LONG edge",
      cols: 2,
      rows: 2,
      pagesPerSheet: 8,
      multipleOf: 8,
      cuts: 1,
      scaleFactor: 1.0,
      defaultFontPt: 8.6,
      defaultLh: 1.39,
      minFontPt: 7.2,
      maxFontPt: 11.6,
      marginInner: 12.5,
      marginOuter: 8.5,
      marginTop: 12.0,
      marginBottom: 12.5,
      coverInset: 6.0,
      coverPadV: 12.0,
      coverPadH: 6.0,
      coverTitlePt: 21.0,
      coverSubtitlePt: 10.5,
      coverInvPt: 11.5,
      coverFooterPt: 8.5,
      sectionTitlePt: 9.8,
      sectionNumPt: 8.8,
      sectionGap: 3.8,
      sectionHeadPb: 1.9,
      stanzaPb: 1.85,
      tocHeadingPt: 12.5,
      tocContPt: 10.0,
      tocRowPt: 7.8,
      tocNumW: 5.8,
      tocGap: 1.35,
      tocPerPage: 16,
      headerPt: 6.4,
      footerPt: 7.2,
      backInvPt: 10.0,
      backQuotePt: 9.8,
      backMetaPt: 7.8,
      ornCover: 100,
      ornSmall: 72,
      summary: "105 × 148.5 mm • A4 Portrait • Flip LONG edge • 1 horizontal cut",
    },
    A7: {
      name: "A7",
      pageW: 74.25,
      pageH: 105.0,
      a4W: 297.0,
      a4H: 210.0,
      a4Orientation: "Landscape",
      flipEdge: "SHORT edge",
      cols: 4,
      rows: 2,
      pagesPerSheet: 16,
      multipleOf: 16,
      cuts: 2,
      scaleFactor: 0.7071,
      defaultFontPt: 6.4,
      defaultLh: 1.34,
      minFontPt: 5.4,
      maxFontPt: 8.8,
      marginInner: 8.5,
      marginOuter: 5.2,
      marginTop: 8.6,
      marginBottom: 9.0,
      coverInset: 4.2,
      coverPadV: 8.0,
      coverPadH: 4.0,
      coverTitlePt: 15.0,
      coverSubtitlePt: 7.6,
      coverInvPt: 8.5,
      coverFooterPt: 6.2,
      sectionTitlePt: 7.4,
      sectionNumPt: 6.6,
      sectionGap: 2.7,
      sectionHeadPb: 1.3,
      stanzaPb: 1.3,
      tocHeadingPt: 9.5,
      tocContPt: 7.6,
      tocRowPt: 5.9,
      tocNumW: 4.4,
      tocGap: 0.95,
      tocPerPage: 16,
      headerPt: 4.9,
      footerPt: 5.4,
      backInvPt: 7.5,
      backQuotePt: 7.2,
      backMetaPt: 5.8,
      ornCover: 72,
      ornSmall: 52,
      summary: "74.25 × 105 mm • A4 Landscape • Flip SHORT edge • 2 cuts (TL→TR→BL→BR)",
    },
  };

  const DEFAULT_FONTS = {
    devanagari:
      '"Nirmala UI", "Noto Sans Devanagari", "Kohinoor Devanagari", "Mangal", sans-serif',
    gurmukhi:
      '"Nirmala UI", "Raavi", "Noto Sans Gurmukhi", "Kohinoor Gurmukhi", sans-serif',
    latin: 'Georgia, "Segoe UI", "Noto Serif", serif',
  };

  const FONT_PRESETS = [
    { label: "Noto Sans / Nirmala UI (Devanagari)", css: DEFAULT_FONTS.devanagari },
    {
      label: "Noto Serif / Kokila (Traditional Devanagari)",
      css: '"Noto Serif Devanagari", "Kokila", "Nirmala UI", serif',
    },
    { label: "Noto Sans / Raavi (Gurmukhi)", css: DEFAULT_FONTS.gurmukhi },
    { label: "Georgia (Classic Latin Serif)", css: DEFAULT_FONTS.latin },
    { label: "System Sans (Modern Clean)", css: 'system-ui, "Segoe UI", Roboto, sans-serif' },
  ];

  const PRINT_GUIDES = {
    A5: `A5 BOOKLET ON A4 PAPER (148.5 × 210 mm)

Printer Settings
  1. Tap "Print / Save A4 Booklet PDF"
  2. Paper size: ISO A4, Orientation: LANDSCAPE
  3. Two-sided (duplex): Flip on SHORT edge
  4. Margins: None • Scale: 100% / Actual size

Assembly (0 cuts — easiest!)
  1. Keep printed stack in order (Sheet 1 on top).
  2. Fold the entire stack in half vertically
     along the center fold ticks (Cover out).
  3. Staple twice along the center crease.

Example — 16-page A5 booklet (4 A4 sheets):
  Sheet 1 Front: [16 |  1]   Back: [ 2 | 15]
  Sheet 2 Front: [14 |  3]   Back: [ 4 | 13]
  Sheet 3 Front: [12 |  5]   Back: [ 6 | 11]
  Sheet 4 Front: [10 |  7]   Back: [ 8 |  9] ← centerfold`,
    A6: `A6 BOOKLET ON A4 PAPER (105 × 148.5 mm)

Printer Settings
  1. Tap "Print / Save A4 Booklet PDF"
  2. Paper size: ISO A4, Orientation: PORTRAIT
  3. Two-sided (duplex): Flip on LONG edge
  4. Margins: None • Scale: 100% / Actual size

Assembly (1 horizontal cut — Cut-and-Stack!)
  1. Keep printed stack in order (Sheet 1 on top).
  2. Cut ONCE horizontally along the faint dashed
     line across the exact middle (y = 148.5 mm).
  3. Place the entire TOP pile directly ON TOP
     of the entire BOTTOM pile.
  4. Fold in half vertically along the center fold
     ticks (Cover out) & staple twice.

Example — 32-page A6 booklet (4 A4 sheets):
  Sheet 1 Front: [32 |  1]   Back: [ 2 | 31]
                 - - - - -         - - - - -
                 [24 |  9]         [10 | 23]`,
    A7: `A7 BOOKLET ON A4 PAPER (74.25 × 105 mm)

Printer Settings
  1. Tap "Print / Save A4 Booklet PDF"
  2. Paper size: ISO A4, Orientation: LANDSCAPE
  3. Two-sided (duplex): Flip on SHORT edge
  4. Margins: None • Scale: 100% / Actual size

Assembly (2 straight cuts — Cut-and-Stack!)
  1. Keep printed stack in order (Sheet 1 on top).
  2. Cut along both dashed lines (1 horizontal +
     1 vertical) to get 4 piles: TL, TR, BL, BR.
  3. Stack in Z-order (keep each pile's order):
     TL  on top of  TR  on top of  BL  on top of  BR.
  4. Fold in half vertically along the center fold
     ticks (Cover out) & staple twice.

Example — 32-page A7 booklet (2 A4 sheets):
  Sheet 1 Front: [32| 1] : [28| 5]   Back: [ 6|27] : [ 2|31]
                 - - - - + - - - -         - - - - + - - - -
                 [24| 9] : [20|13]         [14|19] : [10|23]`,
  };

  // App state
  const state = {
    rawMd: "",
    defaultPrefix: "booklet",
    sections: [],
    detected: null,
    size: "A6",
    mode: "page", // page | a4_front | a4_back
    index: 1,
    pageSheetsHtml: [],
    sheetMap: [],
    stats: null,
    lastCfg: null,
    debounceTimer: null,
  };

  const $ = (id) => document.getElementById(id);

  // ---- Utilities ----
  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatMultiline(str) {
    return String(str)
      .replace(/\\n/g, "\n")
      .replace(/\|/g, "\n")
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean)
      .map(escapeHtml)
      .join("<br/>");
  }

  function formatInvocation(str) {
    return escapeHtml(str).replace(/ੴ/g, '<span class="ikonkar">ੴ</span>');
  }

  function oneLine(str) {
    return String(str).replace(/\\n|\|/g, " ").replace(/\s+/g, " ").trim();
  }

  function toRawGitHubUrl(url) {
    const m = url.trim().match(/^https?:\/\/github\.com\/([^/]+)\/([^/]+)\/blob\/([^/]+)\/(.+)$/);
    if (m) return `https://raw.githubusercontent.com/${m[1]}/${m[2]}/${m[3]}/${m[4]}`;
    return url.trim();
  }

  function urlStem(url) {
    const clean = url.split("?")[0].split("#")[0];
    const base = clean.split("/").pop() || "booklet";
    return base.replace(/\.[^.]+$/, "") || "booklet";
  }

  function setStatus(text) {
    $("status-pill").textContent = text;
  }

  function renderOrnamentSvg(widthPx) {
    const hPx = Math.max(10, Math.round(widthPx * 0.2));
    return (
      `<svg width="${widthPx}" height="${hPx}" viewBox="0 0 120 24" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">` +
      `<line x1="2" y1="12" x2="44" y2="12" stroke="#9a6b2f" stroke-width="0.9"/>` +
      `<path d="M48 12 L60 4 L72 12 L60 20 Z" stroke="#6b1d1d" stroke-width="1.1" fill="#f7f1e6"/>` +
      `<circle cx="60" cy="12" r="2.2" fill="#6b1d1d"/>` +
      `<line x1="76" y1="12" x2="118" y2="12" stroke="#9a6b2f" stroke-width="0.9"/>` +
      `</svg>`
    );
  }

  // ---- Markdown & Script Detection ----
  function parseMarkdown(raw) {
    const lines = raw.split(/\r?\n/);
    const prefix = lines.some((l) => l.startsWith("## ")) ? "## " : "# ";
    const sections = [];
    let curTitle = null;
    let curLines = [];

    function flush() {
      if (curTitle === null) return;
      const body = curLines.join("\n").trim();
      const stanzas = body
        .split(/\n\s*\n/)
        .map((blk) =>
          blk
            .split(/\r?\n/)
            .map((x) => x.trim())
            .filter(Boolean)
        )
        .filter((arr) => arr.length > 0);
      sections.push({ num: sections.length + 1, title: curTitle, stanzas });
    }

    for (const ln of lines) {
      if (ln.startsWith(prefix)) {
        flush();
        curTitle = ln.slice(prefix.length).trim();
        curLines = [];
      } else {
        curLines.push(ln);
      }
    }
    flush();

    if (sections.length === 0) {
      throw new Error("No Markdown headings found. Use '## Heading' (or '# Heading') to divide sections.");
    }
    return sections;
  }

  function detectScriptAndDefaults(raw, defaultPrefix, sz) {
    const deva = (raw.match(/[\u0900-\u097F]/g) || []).length;
    const gurm = (raw.match(/[\u0A00-\u0A7F]/g) || []).length;
    const latin = (raw.match(/[A-Za-z]/g) || []).length;

    const prettyTitle = defaultPrefix
      .replace(/[-_]+/g, " ")
      .replace(/\b\w/g, (c) => c.toUpperCase());
    const isGurbani = ["नानक", "वाहेगुरु", "सतिनाम", "ਨਾਨਕ", "ਵਾਹਿਗੁਰੂ"].some((kw) =>
      raw.includes(kw)
    );

    if (gurm > deva && gurm > latin * 0.5) {
      return {
        script: "gurmukhi",
        lang: "pa",
        fontCss: DEFAULT_FONTS.gurmukhi,
        title: isGurbani ? "ਗੁਰਬਾਣੀ|ਸੰਗ੍ਰਹਿ" : prettyTitle,
        subtitle: isGurbani ? "ਪਵਿੱਤਰ ਸ਼ਬਦ ਤੇ ਬਾਣੀ ਸੰਗ੍ਰਹਿ" : "",
        invocation: isGurbani ? "॥ ੴ ਸਤਿਨਾਮ ॥" : "",
        headerLeft: isGurbani ? "॥ ਸਤਿਨਾਮ ਵਾਹਿਗੁਰੂ ॥" : "",
        headerRight: isGurbani ? "ਗੁਰਬਾਣੀ ਸੰਗ੍ਰਹਿ" : prettyTitle,
        tocHeading: "ਤਤਕਰਾ",
        tocCont: "ਲੜੀਵਾਰ",
        itemLabel: isGurbani ? "ਸ਼ਬਦ" : "ਹਿੱਸੇ",
        edition: `ਪਾਕੇਟ ਐਡੀਸ਼ਨ (${sz})`,
        backInv: isGurbani ? "॥ ਵਾਹਿਗੁਰੂ ॥" : "",
        backQuote: isGurbani ? "ਨਾਨਕ ਨਾਮ ਜਹਾਜ ਹੈ|ਚੜ੍ਹੈ ਸੋ ਉਤਰੈ ਪਾਰ" : "",
      };
    }
    if (deva >= latin * 0.5 && deva > 0) {
      return {
        script: "devanagari",
        lang: "hi",
        fontCss: DEFAULT_FONTS.devanagari,
        title: isGurbani ? "गुरबाणी|संग्रह" : prettyTitle,
        subtitle: isGurbani ? "पवित्र शबद एवं बाणी संकलन" : "",
        invocation: isGurbani ? "॥ ੴ सतिनाम ॥" : "",
        headerLeft: isGurbani ? "॥ सतिनाम वाहेगुरु ॥" : "",
        headerRight: isGurbani ? "गुरबाणी संग्रह" : prettyTitle,
        tocHeading: "अनुक्रमणिका",
        tocCont: "क्रमशः",
        itemLabel: isGurbani ? "शबद" : "अध्याय",
        edition: `संकलन • पॉकेट संस्करण (${sz})`,
        backInv: isGurbani ? "॥ वाहेगुरु ॥" : "",
        backQuote: isGurbani ? "नानक नाम जहाज है|चढ़ै सो उतरै पार" : "",
      };
    }
    return {
      script: "latin",
      lang: "en",
      fontCss: DEFAULT_FONTS.latin,
      title: prettyTitle,
      subtitle: "",
      invocation: "",
      headerLeft: "",
      headerRight: prettyTitle,
      tocHeading: "Contents",
      tocCont: "cont.",
      itemLabel: "sections",
      edition: `Pocket Edition (${sz})`,
      backInv: "",
      backQuote: "",
    };
  }

  // ---- Imposition Math (identical to Python build_booklet.py) ----
  function computeSheetMap(nPages, sz) {
    const spec = BOOKLET_SIZES[sz];
    const totalLeaves = nPages / 4;
    const rows = [];
    const leafFront = (k) => [nPages - 2 * k, 2 * k + 1];
    const leafBack = (k) => [2 * k + 2, nPages - 2 * k - 1];

    if (sz === "A5") {
      for (let s = 0; s < totalLeaves; s++) {
        rows.push({
          a4Sheet: s + 1,
          frontSlots: [{ row: 0, col: 0, pages: leafFront(s) }],
          backSlots: [{ row: 0, col: 0, pages: leafBack(s) }],
        });
      }
    } else if (sz === "A6") {
      const h = totalLeaves / 2;
      for (let s = 0; s < h; s++) {
        rows.push({
          a4Sheet: s + 1,
          frontSlots: [
            { row: 0, col: 0, pages: leafFront(s) },
            { row: 1, col: 0, pages: leafFront(s + h) },
          ],
          backSlots: [
            { row: 0, col: 0, pages: leafBack(s) },
            { row: 1, col: 0, pages: leafBack(s + h) },
          ],
        });
      }
    } else if (sz === "A7") {
      const h = totalLeaves / 4;
      for (let s = 0; s < h; s++) {
        const kTL = s;
        const kTR = s + h;
        const kBL = s + 2 * h;
        const kBR = s + 3 * h;
        rows.push({
          a4Sheet: s + 1,
          frontSlots: [
            { row: 0, col: 0, pages: leafFront(kTL) },
            { row: 0, col: 1, pages: leafFront(kTR) },
            { row: 1, col: 0, pages: leafFront(kBL) },
            { row: 1, col: 1, pages: leafFront(kBR) },
          ],
          backSlots: [
            { row: 0, col: 0, pages: leafBack(kTR) }, // mirrored! backs Front TR
            { row: 0, col: 1, pages: leafBack(kTL) }, // backs Front TL
            { row: 1, col: 0, pages: leafBack(kBR) }, // backs Front BR
            { row: 1, col: 1, pages: leafBack(kBL) }, // backs Front BL
          ],
        });
      }
    }
    return rows;
  }

  function formatSheetSummary(row, side, sz) {
    const slots = side === "front" ? row.frontSlots : row.backSlots;
    if (sz === "A5") {
      return `[${slots[0].pages[0]} | ${slots[0].pages[1]}]`;
    }
    if (sz === "A6") {
      const t = slots[0].pages;
      const b = slots[1].pages;
      return `Top: [${t[0]} | ${t[1]}]  •  Bot: [${b[0]} | ${b[1]}]`;
    }
    const [tl, tr, bl, br] = slots.map((s) => s.pages);
    return `TL:[${tl[0]}|${tl[1]}] TR:[${tr[0]}|${tr[1]}] • BL:[${bl[0]}|${bl[1]}] BR:[${br[0]}|${br[1]}]`;
  }

  // ---- Dynamic Scoped CSS for Exact Booklet Rendering ----
  function buildBookletCss(cfg) {
    const spec = BOOKLET_SIZES[cfg.size];
    const pw = spec.pageW;
    const ph = spec.pageH;
    const cw = pw - cfg.marginInner - cfg.marginOuter;
    const ch = ph - spec.marginTop - spec.marginBottom;
    const hdrTop = Math.max(2.2, spec.marginTop - spec.marginTop * 0.56);
    const ftrBot = Math.max(2.0, spec.marginBottom - spec.marginBottom * 0.6);
    const sf = spec.scaleFactor;

    return `
      .bk-measure-box,
      .page-sheet {
        font-family: ${cfg.fontCss};
        font-size: ${cfg.fontPt}pt;
        line-height: ${cfg.lineHeight};
        color: #1c1614;
        background: #ffffff;
        box-sizing: border-box;
      }
      .page-sheet * { box-sizing: border-box; }
      .bk-measure-box * { box-sizing: border-box; }

      .bk-measure-box {
        width: ${cw.toFixed(3)}mm;
        height: ${ch.toFixed(3)}mm;
        overflow: hidden;
        position: relative;
      }

      .page-sheet {
        width: ${pw}mm;
        height: ${ph}mm;
        position: relative;
        overflow: hidden;
        background: #ffffff;
      }
      .page-sheet.odd .page-inner {
        left: ${cfg.marginInner}mm;
        right: ${cfg.marginOuter}mm;
      }
      .page-sheet.even .page-inner {
        left: ${cfg.marginOuter}mm;
        right: ${cfg.marginInner}mm;
      }
      .page-inner {
        position: absolute;
        top: ${spec.marginTop}mm;
        bottom: ${spec.marginBottom}mm;
        width: ${cw.toFixed(3)}mm;
        height: ${ch.toFixed(3)}mm;
        overflow: hidden;
      }
      .running-header {
        position: absolute;
        top: ${hdrTop.toFixed(2)}mm;
        font-size: ${spec.headerPt}pt;
        color: #8c7767;
        border-bottom: 0.4pt solid #e0d3c3;
        padding-bottom: 0.8mm;
        line-height: 1.2;
      }
      .page-sheet.odd .running-header {
        left: ${cfg.marginInner}mm;
        right: ${cfg.marginOuter}mm;
        text-align: right;
      }
      .page-sheet.even .running-header {
        left: ${cfg.marginOuter}mm;
        right: ${cfg.marginInner}mm;
        text-align: left;
      }
      .running-footer {
        position: absolute;
        bottom: ${ftrBot.toFixed(2)}mm;
        left: 0;
        right: 0;
        text-align: center;
        font-size: ${spec.footerPt}pt;
        color: #6f5c4e;
        letter-spacing: 0.04em;
        line-height: 1;
      }
      .cover-wrap {
        position: absolute;
        inset: ${spec.coverInset}mm;
        display: flex;
        align-items: stretch;
      }
      .cover-frame {
        width: 100%;
        border: ${(1.6 * sf).toFixed(2)}pt solid #6b1d1d;
        padding: ${(2.2 * sf).toFixed(2)}mm;
        display: flex;
        align-items: stretch;
      }
      .cover-inner {
        width: 100%;
        border: ${(0.6 * sf).toFixed(2)}pt solid #9a6b2f;
        padding: ${spec.coverPadV}mm ${spec.coverPadH}mm ${(spec.coverPadV * 0.85).toFixed(2)}mm ${spec.coverPadH}mm;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: space-between;
        text-align: center;
        position: relative;
      }
      .corner {
        position: absolute;
        width: ${(5.5 * sf).toFixed(2)}mm;
        height: ${(5.5 * sf).toFixed(2)}mm;
        border-color: #6b1d1d;
        border-style: solid;
      }
      .corner.tl { top: ${(2.2 * sf).toFixed(2)}mm; left: ${(2.2 * sf).toFixed(2)}mm; border-width: 1.1pt 0 0 1.1pt; }
      .corner.tr { top: ${(2.2 * sf).toFixed(2)}mm; right: ${(2.2 * sf).toFixed(2)}mm; border-width: 1.1pt 1.1pt 0 0; }
      .corner.bl { bottom: ${(2.2 * sf).toFixed(2)}mm; left: ${(2.2 * sf).toFixed(2)}mm; border-width: 0 0 1.1pt 1.1pt; }
      .corner.br { bottom: ${(2.2 * sf).toFixed(2)}mm; right: ${(2.2 * sf).toFixed(2)}mm; border-width: 0 1.1pt 1.1pt 0; }
      .cover-invocation {
        font-size: ${spec.coverInvPt}pt;
        font-weight: 600;
        color: #6b1d1d;
        letter-spacing: 0.04em;
        line-height: 1.7;
        margin-top: ${(2 * sf).toFixed(2)}mm;
      }
      .ikonkar {
        display: inline-block;
        padding: 0 ${(0.8 * sf).toFixed(2)}mm;
        font-family: "Noto Sans Gurmukhi", "Nirmala UI", "Raavi", sans-serif;
        font-size: ${(spec.coverInvPt * 1.13).toFixed(1)}pt;
        vertical-align: -0.06em;
      }
      .cover-center {
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: ${(3 * sf).toFixed(2)}mm;
      }
      .cover-title {
        font-size: ${spec.coverTitlePt}pt;
        font-weight: 700;
        color: #6b1d1d;
        line-height: 1.3;
        margin: 0;
      }
      .cover-subtitle {
        font-size: ${spec.coverSubtitlePt}pt;
        color: #4a3a2f;
        letter-spacing: 0.02em;
        margin: 0;
      }
      .cover-footer {
        border-top: 0.5pt solid #d8c7b2;
        padding-top: ${(3 * sf).toFixed(2)}mm;
        width: 74%;
        font-size: ${spec.coverFooterPt}pt;
        color: #6f5c4e;
        line-height: 1.5;
      }
      .toc-heading {
        font-size: ${spec.tocHeadingPt}pt;
        font-weight: 700;
        color: #6b1d1d;
        text-align: center;
        margin-top: 0.4mm;
        margin-bottom: 0.8mm;
      }
      .toc-heading-cont {
        font-size: ${spec.tocContPt}pt;
        color: #6b1d1d;
        margin-bottom: ${(3 * sf).toFixed(2)}mm;
        border-bottom: 0.5pt solid #d8c7b2;
        padding-bottom: ${(1.4 * sf).toFixed(2)}mm;
      }
      .toc-ornament {
        text-align: center;
        margin-bottom: ${(2.8 * sf).toFixed(2)}mm;
      }
      .toc-list {
        display: flex;
        flex-direction: column;
        gap: ${spec.tocGap}mm;
      }
      .toc-row {
        display: flex;
        align-items: baseline;
        font-size: ${spec.tocRowPt}pt;
        line-height: 1.4;
        color: #241d19;
      }
      .toc-num {
        width: ${spec.tocNumW}mm;
        flex: 0 0 ${spec.tocNumW}mm;
        color: #6b1d1d;
        font-weight: 600;
        font-size: ${(spec.tocRowPt * 0.94).toFixed(1)}pt;
      }
      .toc-title {
        flex: 0 1 auto;
        min-width: 0;
        padding-right: 1.1mm;
      }
      .toc-dots {
        flex: 1 1 auto;
        border-bottom: 0.45pt dotted #bba792;
        margin: 0 0.9mm;
        transform: translateY(-1.2pt);
        min-width: 2mm;
      }
      .toc-pg {
        flex: 0 0 auto;
        color: #4a3a2f;
        font-weight: 600;
        font-size: ${(spec.tocRowPt * 0.96).toFixed(1)}pt;
        text-align: right;
      }
      .unit { display: block; margin: 0; padding: 0; }
      .unit.section-gap { padding-top: ${spec.sectionGap}mm; }
      .section-head { padding-bottom: ${spec.sectionHeadPb}mm; }
      .section-title {
        font-size: ${spec.sectionTitlePt}pt;
        font-weight: 700;
        color: #6b1d1d;
        line-height: 1.35;
      }
      .section-num {
        color: #9a6b2f;
        font-size: ${spec.sectionNumPt}pt;
        margin-right: 0.4mm;
      }
      .section-rule {
        width: 100%;
        height: 0.55pt;
        background: linear-gradient(to right, #9a6b2f 0%, #dccbb6 75%, transparent 100%);
        margin-top: ${(1.0 * sf).toFixed(2)}mm;
      }
      .stanza {
        margin: 0;
        padding: 0 0 ${spec.stanzaPb}mm 0.4mm;
      }
      .stanza.last-in-section { padding-bottom: 0; }
      .back-wrap {
        position: absolute;
        inset: ${spec.coverInset}mm;
        display: flex;
        align-items: stretch;
      }
      .back-frame {
        width: 100%;
        border: ${(0.9 * sf).toFixed(2)}pt solid #9a6b2f;
        padding: ${(2 * sf).toFixed(2)}mm;
        display: flex;
        align-items: stretch;
      }
      .back-inner {
        width: 100%;
        border: 0.5pt solid #d8c7b2;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        text-align: center;
        gap: ${(5 * sf).toFixed(2)}mm;
        padding: ${(10 * sf).toFixed(2)}mm ${(7 * sf).toFixed(2)}mm;
      }
      .back-invocation {
        font-size: ${spec.backInvPt}pt;
        color: #6b1d1d;
        font-weight: 600;
      }
      .back-quote {
        font-size: ${spec.backQuotePt}pt;
        color: #3d3129;
        line-height: 1.65;
      }
      .back-meta {
        margin-top: ${(8 * sf).toFixed(2)}mm;
        font-size: ${spec.backMetaPt}pt;
        color: #8c7767;
        letter-spacing: 0.03em;
      }
      /* A4 sheet container (used for both preview & print) */
      .a4-sheet-box {
        width: ${spec.a4W}mm;
        height: ${spec.a4H}mm;
        position: relative;
        background: #ffffff;
        overflow: hidden;
      }
      .a4-slot {
        position: absolute;
        width: ${pw}mm;
        height: ${ph}mm;
        overflow: hidden;
      }
      .a4-cut-h {
        position: absolute;
        left: 0;
        right: 0;
        border-top: 0.7pt dashed #969696;
        pointer-events: none;
        z-index: 20;
      }
      .a4-cut-v {
        position: absolute;
        top: 0;
        bottom: 0;
        border-left: 0.7pt dashed #969696;
        pointer-events: none;
        z-index: 20;
      }
      .a4-fold-tick {
        position: absolute;
        width: 0;
        border-left: 0.7pt solid #7d7d7d;
        pointer-events: none;
        z-index: 21;
      }
    `;
  }

  function buildUnits(sections) {
    const units = [];
    for (const sec of sections) {
      const totalLines = sec.stanzas.reduce((acc, st) => acc + st.length, 0);
      const stanzaHtmls = sec.stanzas.map((st, si) => {
        const lastCls = si === sec.stanzas.length - 1 ? " last-in-section" : "";
        return `<p class="stanza${lastCls}">${st.map(escapeHtml).join("<br/>")}</p>`;
      });
      const headHtml =
        `<div class="section-head">` +
        `<div class="section-title"><span class="section-num">${sec.num}.</span> ${escapeHtml(sec.title)}</div>` +
        `<div class="section-rule"></div>` +
        `</div>`;

      if (totalLines <= 12) {
        units.push({ section: sec.num, isStart: true, html: headHtml + stanzaHtmls.join("") });
      } else {
        units.push({ section: sec.num, isStart: true, html: headHtml + (stanzaHtmls[0] || "") });
        for (let i = 1; i < stanzaHtmls.length; i++) {
          units.push({ section: sec.num, isStart: false, html: stanzaHtmls[i] });
        }
      }
    }
    return units;
  }

  function readConfig() {
    const spec = BOOKLET_SIZES[state.size];
    return {
      size: state.size,
      fontPt: parseFloat($("range-font").value) || spec.defaultFontPt,
      lineHeight: parseFloat($("range-lh").value) || spec.defaultLh,
      fontCss: $("select-font").value || DEFAULT_FONTS.devanagari,
      marginInner: Math.max(3, parseFloat($("input-inner-margin").value) || spec.marginInner),
      marginOuter: Math.max(2, parseFloat($("input-outer-margin").value) || spec.marginOuter),
      includeToc: $("chk-toc").checked,
      tocPerPage: Math.max(4, parseInt($("input-toc-per-page").value, 10) || spec.tocPerPage),
      includeBack: $("chk-back").checked,
      title: $("fld-title").value.trim() || "Booklet",
      subtitle: $("fld-subtitle").value.trim(),
      invocation: $("fld-invocation").value.trim(),
      edition: $("fld-edition").value.trim(),
      itemLabel: $("fld-item-label").value.trim() || "sections",
      headerLeft: $("fld-hdr-left").value.trim(),
      headerRight: $("fld-hdr-right").value.trim(),
      tocHeading: $("fld-toc-heading").value.trim() || "Contents",
      tocCont: $("fld-toc-cont").value.trim() || "cont.",
      backInv: $("fld-back-inv").value.trim(),
      backQuote: $("fld-back-quote").value.trim(),
    };
  }

  function paginate(sections, cfg) {
    const spec = BOOKLET_SIZES[cfg.size];
    $("dynamic-booklet-style").textContent = buildBookletCss(cfg);
    const sandbox = $("measure-sandbox");
    sandbox.innerHTML = '<div class="bk-measure-box" id="bk-box"></div>';
    const box = $("bk-box");
    const maxH = box.getBoundingClientRect().height;
    const units = buildUnits(sections);

    const tocPages = cfg.includeToc ? Math.ceil(sections.length / Math.max(1, cfg.tocPerPage)) : 0;
    const firstContentPage = 1 + tocPages + 1;

    const pages = [];
    const secPage = {};
    let curCount = 0;

    function flushPage() {
      if (curCount > 0) {
        pages.push(box.innerHTML);
        box.innerHTML = "";
        curCount = 0;
      }
    }

    for (const u of units) {
      const el = document.createElement("div");
      el.className = u.isStart && curCount > 0 ? "unit section-gap" : "unit";
      el.innerHTML = u.html;
      box.appendChild(el);

      if (curCount > 0 && box.scrollHeight > maxH + 0.5) {
        box.removeChild(el);
        flushPage();
        el.className = "unit";
        box.appendChild(el);
      }

      if (u.isStart && secPage[u.section] === undefined) {
        secPage[u.section] = firstContentPage + pages.length;
      }
      curCount++;
    }
    flushPage();
    sandbox.innerHTML = "";
    return { pages, secPage, tocPages };
  }

  function assembleSheets(sections, pagesHtml, secPage, cfg) {
    const spec = BOOKLET_SIZES[cfg.size];
    const mult = spec.multipleOf;
    const titleOneLine = oneLine(cfg.title);
    const hdrRight = cfg.headerRight || titleOneLine;
    const sheets = [];

    // Page 1: Cover
    const invHtml = cfg.invocation
      ? `<div class="cover-invocation">${formatInvocation(cfg.invocation)}</div>`
      : '<div class="cover-invocation"></div>';
    const subHtml = cfg.subtitle ? `<p class="cover-subtitle">${escapeHtml(cfg.subtitle)}</p>` : "";
    sheets.push(
      `<section class="page-sheet cover-sheet" data-page="1">` +
        `<div class="cover-wrap"><div class="cover-frame"><div class="cover-inner">` +
        `<div class="corner tl"></div><div class="corner tr"></div>` +
        `<div class="corner bl"></div><div class="corner br"></div>` +
        invHtml +
        `<div class="cover-center">${renderOrnamentSvg(spec.ornCover)}` +
        `<h1 class="cover-title">${formatMultiline(cfg.title)}</h1>` +
        `${renderOrnamentSvg(spec.ornSmall)}${subHtml}</div>` +
        `<div class="cover-footer">${sections.length} ${escapeHtml(cfg.itemLabel)}<br/>${escapeHtml(cfg.edition)}</div>` +
        `</div></div></div></section>`
    );

    // TOC Pages
    let tocCount = 0;
    if (cfg.includeToc) {
      const perPage = Math.max(1, cfg.tocPerPage);
      for (let i = 0; i < sections.length; i += perPage) {
        const group = sections.slice(i, i + perPage);
        const pageNum = sheets.length + 1;
        const parity = pageNum % 2 === 1 ? "odd" : "even";
        const rows = group
          .map(
            (s) =>
              `<div class="toc-row">` +
              `<span class="toc-num">${s.num}.</span>` +
              `<span class="toc-title">${escapeHtml(s.title)}</span>` +
              `<span class="toc-dots"></span>` +
              `<span class="toc-pg">${secPage[s.num] || 0}</span></div>`
          )
          .join("");
        const heading =
          tocCount === 0
            ? `<div class="toc-heading">${escapeHtml(cfg.tocHeading)}</div><div class="toc-ornament">${renderOrnamentSvg(spec.ornSmall)}</div>`
            : `<div class="toc-heading toc-heading-cont">${escapeHtml(cfg.tocHeading)} (${escapeHtml(cfg.tocCont)})</div>`;
        sheets.push(
          `<section class="page-sheet ${parity}" data-page="${pageNum}">` +
            `<div class="page-inner">${heading}<div class="toc-list">${rows}</div></div>` +
            `<div class="running-footer">${pageNum}</div></section>`
        );
        tocCount++;
      }
    }

    // Content pages
    for (const contentHtml of pagesHtml) {
      const pageNum = sheets.length + 1;
      const parity = pageNum % 2 === 1 ? "odd" : "even";
      const hdrText = parity === "odd" ? hdrRight : cfg.headerLeft;
      const hdrHtml = hdrText ? `<div class="running-header">${escapeHtml(hdrText)}</div>` : "";
      sheets.push(
        `<section class="page-sheet ${parity}" data-page="${pageNum}">` +
          `${hdrHtml}<div class="page-inner">${contentHtml}</div>` +
          `<div class="running-footer">${pageNum}</div></section>`
      );
    }

    const naturalPages = sheets.length;
    const withBack = naturalPages + (cfg.includeBack ? 1 : 0);
    const targetPages = Math.ceil(withBack / mult) * mult;
    const blankFillers = targetPages - withBack;

    for (let i = 0; i < blankFillers; i++) {
      const pageNum = sheets.length + 1;
      sheets.push(`<section class="page-sheet" data-page="${pageNum}"></section>`);
    }

    if (cfg.includeBack) {
      const pageNum = sheets.length + 1;
      const backInv = cfg.backInv
        ? `<div class="back-invocation">${formatInvocation(cfg.backInv)}</div>`
        : "";
      const backQuote = cfg.backQuote
        ? `<div class="back-quote">${formatMultiline(cfg.backQuote)}</div>`
        : "";
      sheets.push(
        `<section class="page-sheet" data-page="${pageNum}">` +
          `<div class="back-wrap"><div class="back-frame"><div class="back-inner">` +
          `${backInv}<div>${renderOrnamentSvg(spec.ornSmall)}</div>${backQuote}` +
          `<div class="back-meta">${escapeHtml(titleOneLine)} &bull; ${sections.length} ${escapeHtml(cfg.itemLabel)}</div>` +
          `</div></div></div></section>`
      );
    }

    const sheetMap = computeSheetMap(targetPages, cfg.size);
    return {
      sheets,
      sheetMap,
      stats: {
        size: cfg.size,
        tocPages: tocCount,
        contentPages: pagesHtml.length,
        naturalPages,
        targetPages,
        blankFillers,
        a4Sheets: targetPages / spec.pagesPerSheet,
        foldedLeaves: targetPages / 4,
        fontPt: cfg.fontPt,
        lineHeight: cfg.lineHeight,
      },
    };
  }

  function buildA4SheetHtml(row, side, sz, pageSheetsHtml) {
    const spec = BOOKLET_SIZES[sz];
    const slots = side === "front" ? row.frontSlots : row.backSlots;
    const parts = [];

    for (const sl of slots) {
      const topMm = sl.row * spec.pageH;
      const leftX = sl.col * 2 * spec.pageW;
      const rightX = (sl.col * 2 + 1) * spec.pageW;
      const [pL, pR] = sl.pages;
      parts.push(`<div class="a4-slot" style="top:${topMm}mm;left:${leftX}mm;">${pageSheetsHtml[pL - 1] || ""}</div>`);
      parts.push(`<div class="a4-slot" style="top:${topMm}mm;left:${rightX}mm;">${pageSheetsHtml[pR - 1] || ""}</div>`);
    }

    if (sz === "A5") {
      parts.push(`<div class="a4-fold-tick" style="left:${spec.a4W / 2}mm;top:0;height:4.5mm;"></div>`);
      parts.push(`<div class="a4-fold-tick" style="left:${spec.a4W / 2}mm;bottom:0;height:4.5mm;"></div>`);
    } else if (sz === "A6") {
      parts.push(`<div class="a4-cut-h" style="top:${spec.a4H / 2}mm;"></div>`);
      parts.push(`<div class="a4-fold-tick" style="left:${spec.a4W / 2}mm;top:0;height:4mm;"></div>`);
      parts.push(`<div class="a4-fold-tick" style="left:${spec.a4W / 2}mm;top:${spec.a4H / 2 - 4}mm;height:8mm;"></div>`);
      parts.push(`<div class="a4-fold-tick" style="left:${spec.a4W / 2}mm;bottom:0;height:4mm;"></div>`);
    } else if (sz === "A7") {
      parts.push(`<div class="a4-cut-h" style="top:${spec.a4H / 2}mm;"></div>`);
      parts.push(`<div class="a4-cut-v" style="left:${spec.a4W / 2}mm;"></div>`);
      for (const fx of [spec.a4W * 0.25, spec.a4W * 0.75]) {
        parts.push(`<div class="a4-fold-tick" style="left:${fx}mm;top:0;height:3.5mm;"></div>`);
        parts.push(`<div class="a4-fold-tick" style="left:${fx}mm;top:${spec.a4H / 2 - 3.5}mm;height:7mm;"></div>`);
        parts.push(`<div class="a4-fold-tick" style="left:${fx}mm;bottom:0;height:3.5mm;"></div>`);
      }
    }

    return `<div class="a4-sheet-box">${parts.join("")}</div>`;
  }

  // ---- Layout / Auto-Fit / Preview ----
  function refreshLayout() {
    if (!state.sections.length) return;
    const cfg = readConfig();
    const { pages, secPage } = paginate(state.sections, cfg);
    const built = assembleSheets(state.sections, pages, secPage, cfg);
    state.pageSheetsHtml = built.sheets;
    state.sheetMap = built.sheetMap;
    state.stats = built.stats;
    state.lastCfg = cfg;
    updateStatsUi();
    renderPreview();
    setStatus("Ready");
  }

  function runAutoFit() {
    if (!state.sections.length) return;
    setStatus("Auto-fitting…");
    const baseCfg = readConfig();
    const spec = BOOKLET_SIZES[baseCfg.size];

    const basePag = paginate(state.sections, baseCfg);
    const baseBuilt = assembleSheets(state.sections, basePag.pages, basePag.secPage, baseCfg);
    if (baseBuilt.stats.blankFillers === 0) {
      refreshLayout();
      setStatus("Already 0 blanks!");
      return;
    }

    const candidates = [];
    for (let pt = spec.minFontPt; pt <= spec.maxFontPt + 1e-6; pt += 0.1) {
      candidates.push(Math.round(pt * 10) / 10);
    }
    candidates.sort((a, b) => Math.abs(a - baseCfg.fontPt) - Math.abs(b - baseCfg.fontPt) || b - a);

    let bestCfg = baseCfg;
    let bestBlanks = baseBuilt.stats.blankFillers;

    for (const candPt of candidates.slice(0, 36)) {
      if (Math.abs(candPt - baseCfg.fontPt) < 1e-6) continue;
      let lh = baseCfg.lineHeight;
      if (candPt < baseCfg.fontPt) {
        lh = Math.max(1.26, Math.round((baseCfg.lineHeight - (baseCfg.fontPt - candPt) * 0.035) * 100) / 100);
      }
      const trial = { ...baseCfg, fontPt: candPt, lineHeight: lh };
      const pag = paginate(state.sections, trial);
      const nat = 1 + pag.tocPages + pag.pages.length;
      const withBack = nat + (trial.includeBack ? 1 : 0);
      const target = Math.ceil(withBack / spec.multipleOf) * spec.multipleOf;
      const blanks = target - withBack;

      if (blanks < bestBlanks) {
        bestBlanks = blanks;
        bestCfg = trial;
      }
      if (blanks === 0) break;
    }

    $("range-font").value = bestCfg.fontPt.toFixed(1);
    $("val-font").textContent = bestCfg.fontPt.toFixed(1);
    $("range-lh").value = bestCfg.lineHeight.toFixed(2);
    $("val-lh").textContent = bestCfg.lineHeight.toFixed(2);
    refreshLayout();
    setStatus(`Auto-Fit: ${bestCfg.fontPt.toFixed(1)} pt (${bestBlanks} blank)`);
  }

  function currentMaxIndex() {
    if (!state.stats) return 1;
    return state.mode === "page" ? state.stats.targetPages : state.stats.a4Sheets;
  }

  function updateStatsUi() {
    const s = state.stats;
    if (!s) return;
    const spec = BOOKLET_SIZES[s.size];
    $("stat-pages").textContent = `${s.size}: ${s.naturalPages} natural → ${s.targetPages} pages (${s.tocPages} TOC, ${s.contentPages} content)`;
    $("stat-sheets").textContent = `Print: ${s.a4Sheets} A4 ${spec.a4Orientation} sheet(s) • flip ${spec.flipEdge} • ${spec.cuts} cut(s)`;
    const bEl = $("stat-blanks");
    if (s.blankFillers === 0) {
      bEl.textContent = "✓ 0 blank filler pages — Perfect fit!";
      bEl.className = "stat-badge ok";
    } else {
      bEl.textContent = `⚠ ${s.blankFillers} blank filler page(s) — tap Auto-Fit!`;
      bEl.className = "stat-badge warn";
    }

    const mx = currentMaxIndex();
    $("input-page-num").max = String(mx);
    $("page-total-lbl").textContent = `/ ${mx}`;
  }

  function renderPreview() {
    if (!state.stats || !state.lastCfg) return;
    const spec = BOOKLET_SIZES[state.size];
    const mx = currentMaxIndex();
    state.index = Math.max(1, Math.min(state.index, mx));
    $("input-page-num").value = String(state.index);

    $("preview-empty").hidden = true;
    const wrap = $("preview-scaler-wrap");
    const scaler = $("preview-scaler");
    wrap.hidden = false;

    let docWmm, docHmm, innerHtml, caption;
    if (state.mode === "page") {
      docWmm = spec.pageW;
      docHmm = spec.pageH;
      innerHtml = state.pageSheetsHtml[state.index - 1] || "";
      const lbl =
        state.index === 1
          ? "Front Cover"
          : state.lastCfg.includeBack && state.index === state.stats.targetPages
          ? "Back Cover"
          : `${state.size} Page ${state.index} of ${state.stats.targetPages}`;
      caption = `${lbl}  •  ${spec.pageW} × ${spec.pageH} mm  •  Font ${state.lastCfg.fontPt.toFixed(1)} pt`;
    } else {
      const side = state.mode === "a4_front" ? "front" : "back";
      const row = state.sheetMap[state.index - 1];
      docWmm = spec.a4W;
      docHmm = spec.a4H;
      innerHtml = buildA4SheetHtml(row, side, state.size, state.pageSheetsHtml);
      const extra =
        side === "back" && state.index === state.stats.a4Sheets ? "  ← centerfold!" : "";
      caption = `A4 ${spec.a4Orientation} Sheet ${state.index} (${side === "front" ? "Front" : "Back"})  •  ${formatSheetSummary(row, side, state.size)}${extra}`;
    }

    scaler.innerHTML = innerHtml;
    scaler.style.width = `${docWmm}mm`;
    scaler.style.height = `${docHmm}mm`;

    // Scale cleanly to fit preview stage (works on narrow Android phones too!)
    const stage = $("preview-stage");
    const availW = Math.max(180, stage.clientWidth - 36);
    const availH = Math.max(240, stage.clientHeight - 36);
    const rawW = docWmm * MM_TO_PX;
    const rawH = docHmm * MM_TO_PX;
    const scale = Math.min(availW / rawW, availH / rawH, 1.35);

    wrap.style.width = `${Math.round(rawW * scale)}px`;
    wrap.style.height = `${Math.round(rawH * scale)}px`;
    scaler.style.transform = `scale(${scale.toFixed(4)})`;
    $("preview-caption").textContent = caption;
  }

  function scheduleRefresh() {
    if (!state.sections.length) return;
    clearTimeout(state.debounceTimer);
    state.debounceTimer = setTimeout(refreshLayout, 180);
  }

  // ---- Print / Save as PDF ----
  function printPdf(kind) {
    if (!state.stats || !state.lastCfg) {
      alert("Please load a Markdown file first.");
      return;
    }
    refreshLayout();
    const spec = BOOKLET_SIZES[state.size];
    const printRoot = $("print-root");
    const printStyle = $("dynamic-print-style");

    if (kind === "a4") {
      printStyle.textContent = `@media print { @page { size: ${spec.a4W}mm ${spec.a4H}mm; margin: 0; } .print-page { page-break-after: always; break-after: page; } .print-page:last-child { page-break-after: auto; break-after: auto; } }`;
      const pages = [];
      for (const row of state.sheetMap) {
        pages.push(`<div class="print-page">${buildA4SheetHtml(row, "front", state.size, state.pageSheetsHtml)}</div>`);
        pages.push(`<div class="print-page">${buildA4SheetHtml(row, "back", state.size, state.pageSheetsHtml)}</div>`);
      }
      printRoot.innerHTML = pages.join("");
    } else {
      printStyle.textContent = `@media print { @page { size: ${spec.pageW}mm ${spec.pageH}mm; margin: 0; } .print-page { page-break-after: always; break-after: page; } .print-page:last-child { page-break-after: auto; break-after: auto; } }`;
      printRoot.innerHTML = state.pageSheetsHtml
        .map((html) => `<div class="print-page">${html}</div>`)
        .join("");
    }

    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        window.print();
      });
    });
  }

  // ---- Loading Sources ----
  async function loadMarkdownText(raw, prefix) {
    state.rawMd = raw;
    state.defaultPrefix = prefix;
    state.sections = parseMarkdown(raw);
    state.detected = detectScriptAndDefaults(raw, prefix, state.size);

    $("detect-badge").textContent = `Loaded ${state.sections.length} sections • Detected: ${state.detected.script} (${state.detected.lang})`;

    if ($("chk-auto-labels").checked) {
      applyDetectedDefaults(false);
    }

    setStatus("Loading fonts…");
    if (document.fonts && document.fonts.ready) {
      try {
        await Promise.race([document.fonts.ready, new Promise((r) => setTimeout(r, 1500))]);
      } catch (_) {}
    }
    state.index = 1;
    refreshLayout();
  }

  async function fetchFromUrl(urlInput) {
    const clean = urlInput.trim();
    if (!clean) return;
    setStatus("Fetching…");
    try {
      const rawUrl = toRawGitHubUrl(clean);
      const resp = await fetch(rawUrl);
      if (!resp.ok) throw new Error(`HTTP ${resp.status} loading URL`);
      const text = await resp.text();
      await loadMarkdownText(text, urlStem(rawUrl));
    } catch (err) {
      setStatus("Load failed");
      alert(`Could not load URL:\n${err.message}`);
    }
  }

  function applyDetectedDefaults(shouldRefresh = true) {
    const d = state.detected;
    if (!d) return;
    $("fld-title").value = d.title;
    $("fld-subtitle").value = d.subtitle;
    $("fld-invocation").value = d.invocation;
    $("fld-hdr-left").value = d.headerLeft;
    $("fld-hdr-right").value = d.headerRight;
    $("fld-toc-heading").value = d.tocHeading;
    $("fld-toc-cont").value = d.tocCont;
    $("fld-item-label").value = d.itemLabel;
    $("fld-edition").value = d.edition.replace(/\((A5|A6|A7)\)/, `(${state.size})`);
    $("fld-back-inv").value = d.backInv;
    $("fld-back-quote").value = d.backQuote;
    $("select-font").value = d.fontCss;
    if (shouldRefresh) refreshLayout();
  }

  function selectSize(sz) {
    state.size = sz;
    const spec = BOOKLET_SIZES[sz];
    document.querySelectorAll("#size-selector .seg-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.size === sz);
    });
    $("size-summary").textContent = spec.summary;
    $("btn-mode-page").textContent = `${sz} Page`;

    const rangeFont = $("range-font");
    rangeFont.min = String(spec.minFontPt);
    rangeFont.max = String(spec.maxFontPt);
    rangeFont.value = String(spec.defaultFontPt);
    $("val-font").textContent = spec.defaultFontPt.toFixed(1);

    $("range-lh").value = String(spec.defaultLh);
    $("val-lh").textContent = spec.defaultLh.toFixed(2);
    $("input-inner-margin").value = String(spec.marginInner);
    $("input-outer-margin").value = String(spec.marginOuter);
    $("input-toc-per-page").value = String(spec.tocPerPage);
    $("fld-edition").value = $("fld-edition").value.replace(/\((A5|A6|A7)\)/, `(${sz})`);
    $("guide-content").textContent = PRINT_GUIDES[sz];

    state.index = 1;
    refreshLayout();
  }

  // ---- Wire UI Events ----
  function init() {
    // Populate font dropdown
    const selFont = $("select-font");
    for (const p of FONT_PRESETS) {
      const opt = document.createElement("option");
      opt.value = p.css;
      opt.textContent = p.label;
      selFont.appendChild(opt);
    }

    $("guide-content").textContent = PRINT_GUIDES.A6;

    // Source tabs
    document.querySelectorAll(".mini-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".mini-tab").forEach((b) => b.classList.remove("active"));
        document.querySelectorAll(".src-pane").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        $(`src-${btn.dataset.srcTab}-pane`).classList.add("active");
      });
    });

    // Control tabs
    document.querySelectorAll(".ctrl-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".ctrl-tab").forEach((b) => b.classList.remove("active"));
        document.querySelectorAll(".ctrl-pane").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        $(`ctrl-${btn.dataset.ctrlTab}-pane`).classList.add("active");
      });
    });

    // Source loaders
    $("btn-load-url").addEventListener("click", () => fetchFromUrl($("input-url").value));
    $("input-url").addEventListener("keydown", (e) => {
      if (e.key === "Enter") fetchFromUrl($("input-url").value);
    });
    $("btn-sample-gurbani").addEventListener("click", () => {
      $("input-url").value = SAMPLE_GURBANI_URL;
      fetchFromUrl(SAMPLE_GURBANI_URL);
    });

    const fileInput = $("input-file");
    fileInput.addEventListener("change", async () => {
      const file = fileInput.files && fileInput.files[0];
      if (!file) return;
      const text = await file.text();
      await loadMarkdownText(text, file.name.replace(/\.[^.]+$/, "") || "booklet");
    });

    const dropZone = $("drop-zone");
    ["dragover", "dragenter"].forEach((ev) =>
      dropZone.addEventListener(ev, (e) => {
        e.preventDefault();
        dropZone.classList.add("dragover");
      })
    );
    ["dragleave", "drop"].forEach((ev) =>
      dropZone.addEventListener(ev, (e) => {
        e.preventDefault();
        dropZone.classList.remove("dragover");
      })
    );
    dropZone.addEventListener("drop", async (e) => {
      const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (!file) return;
      const text = await file.text();
      await loadMarkdownText(text, file.name.replace(/\.[^.]+$/, "") || "booklet");
    });

    $("btn-load-paste").addEventListener("click", async () => {
      const text = $("input-paste").value;
      if (!text.trim()) return;
      try {
        await loadMarkdownText(text, "pasted-booklet");
      } catch (err) {
        alert(err.message);
      }
    });

    // Size selector
    document.querySelectorAll("#size-selector .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => selectSize(btn.dataset.size));
    });

    // Sliders & steppers
    $("range-font").addEventListener("input", () => {
      $("val-font").textContent = parseFloat($("range-font").value).toFixed(1);
      scheduleRefresh();
    });
    $("range-lh").addEventListener("input", () => {
      $("val-lh").textContent = parseFloat($("range-lh").value).toFixed(2);
      scheduleRefresh();
    });
    document.querySelectorAll(".step-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const isFont = btn.dataset.stepTarget === "font";
        const el = $(isFont ? "range-font" : "range-lh");
        const delta = parseFloat(btn.dataset.delta);
        const next = Math.max(
          parseFloat(el.min),
          Math.min(parseFloat(el.max), parseFloat(el.value) + delta)
        );
        el.value = next.toFixed(isFont ? 1 : 2);
        $(isFont ? "val-font" : "val-lh").textContent = el.value;
        scheduleRefresh();
      });
    });

    // Live inputs
    [
      "select-font",
      "input-inner-margin",
      "input-outer-margin",
      "chk-toc",
      "input-toc-per-page",
      "chk-back",
      "fld-title",
      "fld-subtitle",
      "fld-invocation",
      "fld-edition",
      "fld-item-label",
      "fld-hdr-left",
      "fld-hdr-right",
      "fld-toc-heading",
      "fld-toc-cont",
      "fld-back-inv",
      "fld-back-quote",
    ].forEach((id) => {
      $(id).addEventListener("input", scheduleRefresh);
      $(id).addEventListener("change", scheduleRefresh);
    });

    $("btn-autofit").addEventListener("click", runAutoFit);
    $("btn-reapply-defaults").addEventListener("click", () => applyDetectedDefaults(true));
    $("btn-print-a4").addEventListener("click", () => printPdf("a4"));
    $("btn-print-single").addEventListener("click", () => printPdf("single"));

    // Preview mode selector
    document.querySelectorAll("#mode-selector .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#mode-selector .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.mode = btn.dataset.mode;
        state.index = 1;
        updateStatsUi();
        renderPreview();
      });
    });

    // Navigation
    $("btn-prev").addEventListener("click", () => {
      state.index = Math.max(1, state.index - 1);
      renderPreview();
    });
    $("btn-next").addEventListener("click", () => {
      state.index = Math.min(currentMaxIndex(), state.index + 1);
      renderPreview();
    });
    $("input-page-num").addEventListener("change", () => {
      const val = parseInt($("input-page-num").value, 10) || 1;
      state.index = Math.max(1, Math.min(currentMaxIndex(), val));
      renderPreview();
    });
    $("btn-jump-cover").addEventListener("click", () => {
      state.mode = "page";
      document.querySelectorAll("#mode-selector .seg-btn").forEach((b) =>
        b.classList.toggle("active", b.dataset.mode === "page")
      );
      state.index = 1;
      updateStatsUi();
      renderPreview();
    });
    $("btn-jump-toc").addEventListener("click", () => {
      state.mode = "page";
      document.querySelectorAll("#mode-selector .seg-btn").forEach((b) =>
        b.classList.toggle("active", b.dataset.mode === "page")
      );
      state.index = state.stats && state.stats.tocPages > 0 ? 2 : 1;
      updateStatsUi();
      renderPreview();
    });
    $("btn-jump-center").addEventListener("click", () => {
      if (!state.stats) return;
      state.mode = "a4_back";
      document.querySelectorAll("#mode-selector .seg-btn").forEach((b) =>
        b.classList.toggle("active", b.dataset.mode === "a4_back")
      );
      state.index = state.stats.a4Sheets;
      updateStatsUi();
      renderPreview();
    });

    window.addEventListener("resize", () => {
      if (state.stats) renderPreview();
    });

    // Auto-load URL passed via ?src=... (great for shareable Android links!)
    const params = new URLSearchParams(window.location.search);
    const paramSize = (params.get("size") || "").toUpperCase();
    if (["A5", "A6", "A7"].includes(paramSize)) selectSize(paramSize);
    const paramSrc = params.get("src");
    if (paramSrc) {
      $("input-url").value = paramSrc;
      fetchFromUrl(paramSrc);
    }
  }

  init();
})();
