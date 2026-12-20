# Booklet PDF Generator — Browser App (Desktop & Android)

A lightweight, zero-backend static web app (`index.html`, `styles.css`, `app.js`) that runs **100% client-side in any modern browser**, including **Android Chrome**.

- **No Python, no Playwright, no server, no large WASM download** — the browser's own HarfBuzz + CSS engine handles Devanagari, Gurmukhi, and Latin shaping, pagination, live previews, and vector PDF output.
- **PWA-ready (`manifest.json`)** — on Android Chrome, tap **Menu → Add to Home screen** to use it like an app.

## Features

- **A5, A6 & A7 booklets on A4 paper** (exact ISO dimensions, auto-mirrored duplex imposition, cut & fold marks)
- **3 input options:** GitHub URL (auto-converts `blob` → `raw`), local `.md` file picker / drag-and-drop, or paste Markdown directly
- **Shareable URL parameters:** append `?src=<github-url>&size=A6` to preload any Markdown file directly
- **Live WYSIWYG Preview:** Single page (`A5` / `A6` / `A7`), **A4 Front**, and **A4 Back** with Cover / TOC / Centerfold jumps
- **Instant Auto-Fit:** Finds the largest comfortable font size with **0 blank filler pages** (`multiple of 4 / 8 / 16`)
- **Smart script detection:** Auto-detects Devanagari, Gurmukhi, or Latin and suggests fonts, headings, and labels (with Google Fonts fallback for Android devices)
- **Both PDF outputs:** Print/Save **A4 Booklet PDF** (pre-imposed with cut/fold guides) or **Single Pages PDF**

## Printing on Android Chrome

1. Tap **Print / Save A4 Booklet PDF**.
2. Choose **Save as PDF** (or pick your wireless printer).
3. Set **Paper size:** `ISO A4`.
4. Set **Orientation:** `Landscape` (for **A5** or **A7**) or `Portrait` (for **A6**).
5. Set **Margins:** `None` (Scale `100%`).

See the built-in **Print Guide** tab inside the app (or [`../a6-booklet-pdf/README.md`](../a6-booklet-pdf/README.md)) for full cutting, stacking, folding, and stapling steps.
