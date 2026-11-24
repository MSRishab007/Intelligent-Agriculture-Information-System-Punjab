# Agent card: `vernacular_ocr_agent`

**Owner:** Manmay Maheshwari · **Code:** `agents/vernacular_ocr_agent.py`, `pdf_to_text.py` · **Pipeline stage:** 4

## 1. Sources

| # | Source | Format | Files |
|---|---|---|---|
| S11 | PAU *Changi Kheti* monthly magazine | Punjabi PDF (Unicode, legacy font or scanned) | `data/1_p.pdf` to `data/12_p.pdf`, downloaded from `pau.edu` when missing |

## 2. Responsibility, inputs and outputs

- Reads Gurmukhi text from Punjabi PDFs page by page and translates it to English, keeping numbers and
  dates unchanged.
- Writes page-delimited translations to `data/translated_<n>_p.txt` and hands them to
  `document_rag_agent`, which stores them as passages with `txt_file=…;page=…;chunk=…`.
- Works with `ocr_vocabulary_agent`, which recovers Unicode text from legacy-font and scanned pages
  before translation.

**Input:** a Punjabi PDF or Gurmukhi text. **Output:** English text files and passages, original Gurmukhi kept alongside.

## 3. Models and tools

| Step | Tool | Decided by |
|---|---|---|
| Text layer and Gurmukhi detection (`U+0A00` to `U+0A7F`) | PyMuPDF | Code |
| Translation, `pan_Guru` to `eng_Latn` | `facebook/nllb-200-distilled-600M`, loaded once and shared across files | Model |
| Offline translation | Gurmukhi agricultural glossary and Punjabi numerals (`੦` to `੯`) | Code |
| Numbers and dates | passed through unchanged | Code |

## 4. Measured results

- Five issues (42 pages) are processed in the logged full run; 40 passages are indexed with their
  original Gurmukhi and English text.
- Sample query Q12 (urea doses from the Punjabi bulletin) is answered from this path.
