# Agent Card: `ocr_vocabulary_agent`

## 1. Sources & Source Group Handled
- **Source Group**: `OCR_Document` / `Vernacular_Punjabi`
- **Sources**: PAU *Changi Kheti* monthly magazine PDFs (`data/1_p.pdf` .. `data/12_p.pdf`), plus any
  Punjabi scan or photo (`.png`, `.jpg`, `.tif`, `.webp`).
- **Why a second agent for the same source**: these PDFs have no usable Unicode text layer. Pages are
  either typeset in legacy ASCII fonts (the layer reads `pMjwb AYgrIklcrl XUnIvristI`) or are scanned
  images with a junk hidden-OCR layer. `pdf_to_text.py` reads that layer directly, so its output for
  such pages is not Punjabi (see `data/translated_1_p.txt`). This agent recovers real Gurmukhi first.

## 2. Responsibility, Inputs, Outputs
- **Responsibility**: recover Unicode Gurmukhi page by page, then build a glossed agronomic vocabulary.
- **Input**: a PDF (optional page range) or an image.
- **Output** (`process_document()` / `--out file.json`):
  - `pages[]`: page number, chosen strategy, reason, recognised text, latency.
  - `vocabulary[]`: `term`, `roman`, `english`, `category`, `count`, `pages`, `locator`
    (`file=<name>;page=<n>`), sorted by frequency.
  - `summary`: token counts, glossed vs. unglossed terms, glossary token coverage, category split.
  - `trace_log`: source -> decision -> tool call -> tool result -> output.

## 3. Models and Tools

| Step | Tool | Decided by |
| :--- | :--- | :--- |
| Strategy per page | Gurmukhi character count + font-name check (`LEGACY_FONT_RE`) | Fixed code |
| `unicode_text_layer` | PyMuPDF `get_text` | Fixed code |
| `legacy_font_map` | `legacy_to_unicode()` (AnmolLipi / GurbaniLipi key map, sihari reordering) | Fixed code |
| `raster_ocr` | PyMuPDF render at 250 dpi -> Tesseract 5 LSTM, `pan+eng` | **Model** |
| Facts | `extract_facts()`: number + kg + named input + "per acre" in one sentence; crop from the same sentence, else the last `crop:` heading | Fixed code |
| Vocabulary | tokeniser, stopword list, 278-term lexicon with inflection stripping, romaniser | Fixed code |

The only model decision is character recognition in `raster_ocr`.

## 4. Measured on this repository
- `data/3_p.pdf` pages 1-6: all `legacy_font_map`, 3,638 tokens in about 1.2 s total.
- `data/8_p.pdf`: `raster_ocr`, masthead read correctly in about 1.5 s.
- Cross-check (`tests/test_ocr_vocabulary_agent.py`): on `3_p.pdf` page 5 the font map and an
  independent Tesseract read of the rendered page share 90.9% of the OCR's distinct tokens.

## 5. Status and Limitations
- **Status**: `done`. Runs as stage 4a of `run.py` for every Punjabi PDF: writes per-acre facts
  (`SEED_RATE`, `UREA_DOSE`, `DAP_DOSE`, `SSP_DOSE`, `MOP_DOSE`) to `extracted_records`
  (`source_type = OCR_Document`) and the recognised Gurmukhi pages to `rag_chunks`.
- Evaluated on 10 pages of `3_p.pdf` (15 checked fields): macro F1 0.93. Misses: a fertilizer dose on
  a continuation page is attributed to the wrong crop, and a seed rate written without the word
  "seed" next to the number is not picked up.
- Artwork-heavy covers (for example `10_p.pdf`) yield little or no text.
- The font map covers the AnmolLipi / GurbaniLipi family. Other legacy fonts (Satluj, Asees) match
  the font-name check but may need their own key map.
- The lexicon is hand-written and small; unglossed terms are reported, not guessed.
- Needs the `tesseract` binary for scans. The Punjabi model ships in `agents/tessdata/`.
