# Agent card: `ocr_vocabulary_agent`

**Owner:** Manmay Maheshwari · **Code:** `agents/ocr_vocabulary_agent.py` · **Pipeline stage:** 4a

## 1. Sources

- PAU *Changi Kheti* PDFs (`data/1_p.pdf` to `data/12_p.pdf`) and any Punjabi scan or photo
  (`.png`, `.jpg`, `.tif`, `.webp`), including files uploaded on the website.
- Many of these PDFs have no usable Unicode layer: pages are typeset in legacy ASCII fonts (the layer
  reads `pMjwb AYgrIklcrl XUnIvristI`) or are scans with a hidden OCR layer. This agent recovers real
  Gurmukhi first.

## 2. Responsibility, inputs and outputs

- Chooses a strategy per page (Unicode layer, legacy font map or raster OCR) and records why.
- Extracts per-acre facts (`SEED_RATE`, `UREA_DOSE`, `DAP_DOSE`, `SSP_DOSE`, `MOP_DOSE`) into
  `extracted_records` with `file=…;page=…` (`source_type = OCR_Document`), and the recognised pages
  into `rag_chunks`.
- Builds a glossed vocabulary: term, romanisation, English gloss, category, count and pages.

## 3. Models and tools

| Step | Tool | Decided by |
|---|---|---|
| Strategy per page | Gurmukhi character count and font-name check | Code |
| Unicode layer | PyMuPDF `get_text` | Code |
| Legacy fonts | `legacy_to_unicode()` key map for the AnmolLipi / GurbaniLipi family, sihari reordering | Code |
| Scanned pages | render at 250 dpi, Tesseract 5 LSTM `pan+eng` (model shipped in `agents/tessdata/`) | Model |
| Facts | number + unit + named input + "per acre" in one sentence; crop from the sentence or the last heading | Code |
| Vocabulary | tokeniser, stopwords, 278-term lexicon with inflection stripping, romaniser | Code |

## 4. Measured results

- Held-out evaluation, 10 passages, 15 reference fields: precision 0.95, recall 0.92, F1 0.93;
  provenance 14 of 14.
- `data/3_p.pdf` pages 1 to 6: legacy font map, 3,638 tokens in about 1.2 s; `data/8_p.pdf`: raster
  OCR, about 1.5 s per page.
- Cross-check (`tests/test_ocr_vocabulary_agent.py`): on page 5 of `3_p.pdf` the font map and an
  independent Tesseract read share 90.9 percent of distinct tokens.
