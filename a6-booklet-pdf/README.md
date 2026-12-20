# A6 Booklet PDF Generator (GUI + CLI, Print on A4)

Converts a Markdown file (local path or GitHub URL) into two print-ready PDFs:

1. **`<prefix>-a6-pages.pdf`** — single A6 portrait pages (`105 × 148.5 mm`) for digital reading or print shops that impose booklets themselves.
2. **`<prefix>-a4-booklet.pdf`** — **A4 portrait (`210 × 297 mm`)** sheets pre-imposed using **Cut-and-Stack 2-up A5 saddle-stitch imposition**, ready to print double-sided, cut once horizontally, fold, and staple.

Includes both a **native Python desktop UI (`booklet_gui.py`, pure `tkinter` — zero extra installs)** and a **scriptable CLI (`build_booklet.py`)**.

## Features

- **Live WYSIWYG Preview (GUI):** Inspect every single **A6 page** or **A4 Front / Back imposed sheet** before printing — rendered directly by the same Chromium pagination engine that produces the PDFs.
- **Auto-Fit to Exact Multiple of 8 Pages:** Automatically finds the most readable font size near your setting that fills an exact booklet with **0 blank filler pages** (`✦ Auto-Fit` button in GUI, `--auto-fit` flag in CLI).
- **Live Booklet Summary:** Instant display of natural pages, target A6 pages, double-sided A4 sheet count, folded A5 leaves, and blank-page waste status.
- **Smart Script & Language Detection:** Automatically detects **Devanagari**, **Gurmukhi**, or **Latin** text in your Markdown and suggests matching fonts, language tag, TOC headings, item labels, and cover defaults.
- **Accurate Complex-Script Shaping:** Renders via headless Chromium (Playwright / HarfBuzz / DirectWrite) so Devanagari, Gurmukhi, and Latin scripts display proper conjuncts and matras.
- **Exact ISO Geometry & Book Margins:** Two A6 pages (`105 × 148.5 mm`) fit onto A4 (`210 × 297 mm`) with zero scaling distortion and alternating spine/outer margins (`12.5 mm` gutter, `8.5 mm` outer).
- **Cut & Fold Guides:** Subtle dashed horizontal cut line across the A4 midpoint and minimal vertical fold ticks at the edges.
- **Built-in Print Guide:** Quick-reference tab right inside the GUI.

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

Or launch with a file/URL preloaded:

```bash
python booklet_gui.py https://github.com/dg-code-source/religious-songs/blob/main/gurbani-lyrics.md
```

**What you can do in the UI:**
- Pick a local `.md` file or paste any GitHub `blob` URL and click **Load**
- Adjust **Font Size**, **Line Spacing**, **Font Style**, **Spine/Outer Margins**, **TOC**, and **Back Cover** with live debounced previews
- Click **✦ Auto-Fit Font Size to Exact 8-Page Booklet** to eliminate blank filler pages
- Toggle between **A6 Page**, **A4 Front**, and **A4 Back** preview modes, or jump straight to **Cover**, **TOC**, or **Center** (the centerfold spread)
- Customize cover title, subtitle, invocation, running headers, TOC heading, and back-cover quote in the **Cover & Text** tab
- Click **Export A6 + A4 PDFs**, then open the PDF or output folder directly from the app

### 2. Command Line (`build_booklet.py`)

Basic example (auto-detects script/labels and auto-fits font size):

```bash
python build_booklet.py notes.md -o out --auto-fit
```

GitHub URL example (Gurbani lyrics):

```bash
python build_booklet.py https://github.com/dg-code-source/religious-songs/blob/main/gurbani-lyrics.md -o out --auto-fit
```

Custom options example:

```bash
python build_booklet.py \
  https://github.com/dg-code-source/religious-songs/blob/main/gurbani-lyrics.md \
  -o out \
  --prefix gurbani-lyrics \
  --title "गुरबाणी|संग्रह" \
  --subtitle "पवित्र शबद एवं बाणी संकलन" \
  --invocation "॥ ੴ सतिनाम ॥" \
  --header-left "॥ सतिनाम वाहेगुरु ॥" \
  --header-right "गुरबाणी संग्रह" \
  --toc-heading "अनुक्रमणिका" \
  --toc-cont "क्रमशः" \
  --item-label "शबद" \
  --edition "संकलन • पॉकेट संस्करण (A6)" \
  --back-invocation "॥ वाहेगुरु ॥" \
  --back-quote "नानक नाम जहाज है|चढ़ै सो उतरै पार"
```

> **Windows PowerShell note:** Replace trailing `\` line continuations with backticks `` ` `` or put the command on a single line.

### Markdown format expectations

- Sections are split by `## Heading` (falls back to `# Heading` if no `## ` headings are present).
- Stanzas/paragraphs inside each section are separated by blank lines.

### Key CLI options

| Flag | Default | Description |
| :--- | :--- | :--- |
| `input` | *(required)* | Local `.md` path or HTTP(S)/GitHub URL |
| `-o, --output-dir` | `.` | Directory for generated PDFs |
| `--prefix` | input stem | Output filename prefix |
| `--auto-fit` | off | Adjust font size to hit an exact multiple of 8 pages (0 blank fillers) |
| `--font-size` | `8.6` | Body font size in `pt` |
| `--line-height` | `1.39` | Body line-height ratio |
| `--inner-margin` | `12.5` | Spine/gutter margin in `mm` |
| `--outer-margin` | `8.5` | Outer page margin in `mm` |
| `--font-family` | auto-detected | CSS `font-family` stack |
| `--title` | auto-detected | Front cover title (`\|` or `\n` for line breaks) |
| `--subtitle` | auto-detected | Front cover subtitle |
| `--invocation` | auto-detected | Optional top line on front cover |
| `--header-left` | auto-detected | Running header on even (left) pages |
| `--header-right` | auto-detected | Running header on odd (right) pages |
| `--toc-heading` | auto-detected | Heading for table of contents |
| `--toc-cont` | auto-detected | Suffix for continued TOC pages |
| `--toc-per-page` | `16` | Number of entries per TOC page |
| `--no-toc` | off | Omit table of contents |
| `--item-label` | auto-detected | Plural label on cover and back cover |
| `--edition` | auto-detected | Footer text on front cover |
| `--back-invocation` | auto-detected | Optional top line on back cover |
| `--back-quote` | auto-detected | Optional quote on back cover (`\|` for line breaks) |
| `--no-back-cover` | off | Omit back cover |
| `--lang` | auto-detected | HTML `lang` attribute |

---

## Printing & Assembly Instructions (A4 Paper)

The generated **`<prefix>-a4-booklet.pdf`** uses **Cut-and-Stack** imposition, so you only make **one single cut** and never have to sort or interleave pages manually.

### Printer settings

1. Open `<prefix>-a4-booklet.pdf` in Adobe Reader, Edge, Chrome, or Preview.
2. Select paper size **A4**, orientation **Portrait**.
3. Enable **Double-sided (duplex)** printing and choose **Flip on long edge**.
4. Set **Scale** to **100% / Actual size** *(do **not** select "Fit to page" or "Shrink oversized pages")*.
5. Print all pages.

> **Manual duplex (single-sided printer):** Print **odd pages only** first, place the printed stack back into the tray facing the right direction for your printer (test with Sheet 1 first), then print **even pages only**.

### Assembly (4 quick steps)

1. **Keep the printed stack in order** — Sheet 1 (with the front & back covers on top) should be the top sheet.
2. **Cut once horizontally** straight along the light dashed center line across the middle of the A4 stack (`y = 148.5 mm`), separating it into a **Top pile** and a **Bottom pile**.
3. **Stack Top on Bottom** — place the entire **Top pile** directly *on top of* the entire **Bottom pile**, keeping both piles in their original order.
4. **Fold & staple** — fold the combined stack of A5 strips in half vertically along the faint center fold ticks (front cover `1` and back cover facing **outward**), align edges, and staple twice along the center crease.

### Example: 32-page booklet (4 A4 sheets)

```text
A4 Sheet 1 (Front):   [ 32 |  1 ]     A4 Sheet 1 (Back):   [  2 | 31 ]
                      - - - - - -                          - - - - - -
                      [ 24 |  9 ]                          [ 10 | 23 ]

A4 Sheet 2 (Front):   [ 30 |  3 ]     A4 Sheet 2 (Back):   [  4 | 29 ]
                      - - - - - -                          - - - - - -
                      [ 22 | 11 ]                          [ 12 | 21 ]

A4 Sheet 3 (Front):   [ 28 |  5 ]     A4 Sheet 3 (Back):   [  6 | 27 ]
                      - - - - - -                          - - - - - -
                      [ 20 | 13 ]                          [ 14 | 19 ]

A4 Sheet 4 (Front):   [ 26 |  7 ]     A4 Sheet 4 (Back):   [  8 | 25 ]
                      - - - - - -                          - - - - - -
                      [ 18 | 15 ]                          [ 16 | 17 ]  <- centerfold
```

After cutting along `- - - - - -` and placing the **Top pile** on top of the **Bottom pile**:
- Outside cover: `32 | 1` (front `1`, back `32`)
- First spread inside: `2 | 3`
- Centerfold spread (staple here): `16 | 17`
