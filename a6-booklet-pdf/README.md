# Booklet PDF Generator — A5 / A6 / A7 on A4 (GUI + CLI)

Converts a Markdown file (local path or GitHub URL) into two print-ready PDFs:

1. **`<prefix>-<size>-pages.pdf`** — single **A5**, **A6**, or **A7** portrait pages for digital reading or print shops that impose booklets themselves.
2. **`<prefix>-a4-booklet.pdf`** — **A4 sheets** pre-imposed using exact ISO **Cut-and-Stack** saddle-stitch imposition, ready to print double-sided, cut (if needed), fold, and staple.

Includes both a **native Python desktop UI (`booklet_gui.py`, pure `tkinter` — zero extra installs)** and a **scriptable CLI (`build_booklet.py`)**.

## Supported Booklet Sizes (all printed on A4 paper)

| Size | Page Dimensions | Pages per A4 Sheet (duplex) | A4 Orientation | Duplex Flip | Page Multiple | Cuts Needed |
| :--- | :--- | :---: | :--- | :--- | :---: | :--- |
| **A5** | `148.5 × 210 mm` | **4** (2-up) | **Landscape** (`297 × 210 mm`) | **Short edge** | Multiple of **4** | **0 cuts** (fold & staple) |
| **A6** | `105 × 148.5 mm` | **8** (4-up) | **Portrait** (`210 × 297 mm`) | **Long edge** | Multiple of **8** | **1 horizontal cut** |
| **A7** | `74.25 × 105 mm` | **16** (8-up) | **Landscape** (`297 × 210 mm`) | **Short edge** | Multiple of **16** | **2 cuts** (horizontal + vertical) |

## Features

- **A5, A6 & A7 Size Support:** Automatically scales margins, ornaments, cover typography, TOC density, font presets, cut/fold marks, and duplex mirroring for each size.
- **Live WYSIWYG Preview (GUI):** Inspect every single **A5/A6/A7 page** or **A4 Front / Back imposed sheet** before printing — rendered directly by the same Chromium pagination engine that generates the PDFs.
- **Auto-Fit to Exact Booklet Multiples:** Finds the most readable font size near your setting that fills an exact multiple of `4` (A5), `8` (A6), or `16` (A7) pages with **0 blank filler pages** (`✦ Auto-Fit` button in GUI, `--auto-fit` flag in CLI).
- **Live Booklet Summary:** Instant display of natural pages, target pages, double-sided A4 sheet count, duplex flip direction, cut count, and blank-page waste indicator.
- **Smart Script & Language Detection:** Detects **Devanagari**, **Gurmukhi**, or **Latin** text in your Markdown and suggests matching fonts, language tag, TOC headings, item labels, and cover defaults.
- **Accurate Complex-Script Shaping:** Uses headless Chromium (Playwright / HarfBuzz / DirectWrite) so Devanagari, Gurmukhi, and Latin scripts render cleanly.
- **Dynamic Print Guide:** The GUI's **Print Guide** tab automatically updates with exact printing and folding instructions for A5, A6, or A7.

## Requirements

- Python 3.10+ (with standard-library `tkinter`, included with official Python installers on Windows/macOS)
- `playwright` (with Chromium installed)
- `pypdf`
- A font covering your script (e.g., Windows built-in `Nirmala UI` / `Kokila` / `Utsaah` / `Raavi`, or `Noto Sans Devanagari` / `Noto Sans Gurmukhi` on Linux/macOS)

## Setup

```bash
pip install -r requirements.txt
playwright install chromium
```

## Usage

### 1. Desktop UI (`booklet_gui.py`)

```bash
python booklet_gui.py
```

Or launch with a file/URL and optional size (`A5`, `A6`, or `A7`):

```bash
python booklet_gui.py https://github.com/dg-code-source/religious-songs/blob/main/gurbani-lyrics.md A7
```

**What you can do in the UI:**
- Switch **Booklet Size** between **A5**, **A6**, and **A7** (typography, margins, sheet orientation, and Print Guide update automatically)
- Adjust **Font Size**, **Line Spacing**, **Font Style**, **Spine/Outer Margins**, **TOC**, and **Back Cover** with live debounced previews
- Click **✦ Auto-Fit Font Size to Exact Booklet (0 Blanks)** to eliminate blank filler pages
- Toggle between **Page**, **A4 Front**, and **A4 Back** previews, or jump straight to **Cover**, **TOC**, or **Center** (the centerfold spread)
- Export both vector PDFs and open them directly from the app

### 2. Command Line (`build_booklet.py`)

```bash
# A5 booklet (0 cuts, A4 Landscape)
python build_booklet.py notes.md --size A5 -o out --auto-fit

# A6 pocket booklet (1 cut, A4 Portrait — default)
python build_booklet.py notes.md --size A6 -o out --auto-fit

# A7 mini pocket booklet (2 cuts, A4 Landscape)
python build_booklet.py notes.md --size A7 -o out --auto-fit
```

GitHub URL example:

```bash
python build_booklet.py https://github.com/dg-code-source/religious-songs/blob/main/gurbani-lyrics.md --size A7 -o out --auto-fit
```

### Markdown format expectations

- Sections are split by `## Heading` (falls back to `# Heading` if no `## ` headings are present).
- Stanzas/paragraphs inside each section are separated by blank lines.

### Key CLI options

| Flag | Default | Description |
| :--- | :--- | :--- |
| `input` | *(required)* | Local `.md` path or HTTP(S)/GitHub URL |
| `-s, --size` | `A6` | Booklet size: `A5`, `A6`, or `A7` |
| `-o, --output-dir` | `.` | Directory for generated PDFs |
| `--prefix` | input stem | Output filename prefix |
| `--auto-fit` | off | Adjust font size to fill an exact booklet (0 blank fillers) |
| `--font-size` | auto per size | Body font size in `pt` |
| `--line-height` | auto per size | Body line-height ratio |
| `--inner-margin` | auto per size | Spine/gutter margin in `mm` |
| `--outer-margin` | auto per size | Outer page margin in `mm` |
| `--font-family` | auto-detected | CSS `font-family` stack |
| `--title` | auto-detected | Front cover title (`\|` or `\n` for line breaks) |
| `--subtitle` | auto-detected | Front cover subtitle |
| `--invocation` | auto-detected | Optional top line on front cover |
| `--header-left` | auto-detected | Running header on even (left) pages |
| `--header-right` | auto-detected | Running header on odd (right) pages |
| `--toc-heading` | auto-detected | Heading for table of contents |
| `--toc-cont` | auto-detected | Suffix for continued TOC pages |
| `--toc-per-page` | auto per size | Number of entries per TOC page |
| `--no-toc` | off | Omit table of contents |
| `--item-label` | auto-detected | Plural label on cover and back cover |
| `--edition` | auto-detected | Footer text on front cover |
| `--back-invocation` | auto-detected | Optional top line on back cover |
| `--back-quote` | auto-detected | Optional quote on back cover (`\|` for line breaks) |
| `--no-back-cover` | off | Omit back cover |
| `--lang` | auto-detected | HTML `lang` attribute |

---

## Printing & Assembly Instructions (A4 Paper)

Always print at **100% / Actual size** *(never "Fit to page")* and keep the printed stack in order (Sheet 1 on top).

> **Manual duplex (single-sided printer):** Print **odd pages only** first, re-insert the stack matching your printer's feed direction (test Sheet 1 first), then print **even pages only**.

### A5 Booklet (`148.5 × 210 mm`, **0 cuts**)
1. **Printer settings:** A4 **Landscape**, double-sided, flip on **SHORT edge**, **100% scale**.
2. **Assemble:** Fold the stack in half vertically along the center fold ticks (front cover facing out) and staple twice along the center crease.

### A6 Booklet (`105 × 148.5 mm`, **1 horizontal cut**)
1. **Printer settings:** A4 **Portrait**, double-sided, flip on **LONG edge**, **100% scale**.
2. **Cut** the stack once horizontally along the dashed center line (`y = 148.5 mm`).
3. **Stack** the entire **Top pile** directly *on top of* the entire **Bottom pile**.
4. **Fold & staple** vertically along the center fold ticks (front cover facing out).

```text
A4 Sheet 1 Front:   [ 32 |  1 ]     Back:   [  2 | 31 ]
                    - - - - - -             - - - - - -
                    [ 24 |  9 ]             [ 10 | 23 ]
```

### A7 Booklet (`74.25 × 105 mm`, **2 straight cuts**)
1. **Printer settings:** A4 **Landscape**, double-sided, flip on **SHORT edge**, **100% scale**.
2. **Cut** along both faint dashed lines (1 horizontal at `y = 105 mm`, 1 vertical at `x = 148.5 mm`) to make 4 piles: **TL** (top-left), **TR** (top-right), **BL** (bottom-left), **BR** (bottom-right).
3. **Stack in Z-order** (keep each pile in printed order):
   **TL** on top of **TR** on top of **BL** on top of **BR**.
4. **Fold & staple** vertically along the center fold ticks (front cover facing out).

```text
Example (32-page A7 booklet = 2 A4 Landscape sheets):

Sheet 1 Front:  [32| 1] : [28| 5]     Back:  [ 6|27] : [ 2|31]  (mirrored!)
                - - - - + - - - -            - - - - + - - - -
                [24| 9] : [20|13]            [14|19] : [10|23]

Sheet 2 Front:  [30| 3] : [26| 7]     Back:  [ 8|25] : [ 4|29]
                - - - - + - - - -            - - - - + - - - -
                [22|11] : [18|15]            [16|17] : [12|21]
                                              ^ centerfold
```
