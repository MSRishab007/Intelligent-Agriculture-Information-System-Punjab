# Agent Card: `vernacular_ocr_agent`

## 1. Sources & Source Group Handled
- **Source Group**: `OCR_Document` / `Vernacular_Punjabi` (Gurmukhi Punjabi PDFs & Bulletins)
- **Assigned Sources**:
  1. **PAU Gurmukhi Punjabi Agricultural Bulletins (`data/1_p.pdf` through `data/12_p.pdf`)** — Status: `done`
     - Automatically downloaded from `https://pau.edu/content/ccil/pf/1_p.pdf` .. `12_p.pdf` if missing in `data/`.
  2. **PAU Punjabi Agromet & Changi Kheti Bulletins (`data/translated_punjabi_bulletin.txt`)** — Status: `done`

---

## 2. Responsibility, Inputs, and Expected Outputs
- **Responsibility**:
  - Detects and extracts Gurmukhi Punjabi text (`\u0A00`–`\u0A7F`) and weather/agronomic layouts from Punjabi PDFs (`1_p.pdf`–`12_p.pdf`) using `PyMuPDF` (`fitz`) in `pdf_to_text.py`.
  - Translates Gurmukhi Punjabi (`pan_Guru`) paragraphs and headings into English (`eng_Latn`) in batches using **`facebook/nllb-200-distilled-600M`** (`GurmukhiTranslator` in `vernacular_ocr_agent.py`) with a singleton model instance and an offline PAU Gurmukhi Agronomic Glossary fallback.
  - Preserves numeric measurement rows and dates intact so translation never corrupts numeric values.
  - Hands off the translated `.txt` files (`data/translated_1_p.txt` .. `data/translated_12_p.txt`) to `PAUDocumentRAGAgent.process_translated_text_file()`, which indexes the unstructured translated text into its own **dedicated SQLite database (`db/translated_punjabi_rag.db`)** and **ChromaDB**.
- **Inputs**:
  - Any Punjabi Gurmukhi PDF (`data/1_p.pdf` .. `data/12_p.pdf` or custom path) or inline Gurmukhi text statement.
- **Expected Outputs**:
  1. **Translated English Text Files (`data/translated_1_p.txt` .. `data/translated_12_p.txt`)**:
     - Page-delimited (`==================== PAGE X ====================`) English translations of the Punjabi PDFs.
  2. **Dedicated Vernacular RAG Database (`rag_chunks` in `db/translated_punjabi_rag.db` + ChromaDB)**:
     - Overlapping 200-word translated English chunks (`source_locator = txt_file=translated_X_p.txt;page=P;chunk=C`, `language_original = 'Punjabi (Gurmukhi -> English Translated)'`).

---

## 3. Models and Tools Used (with Justification)

| Component | Tool / Model Used | Justification |
| :--- | :--- | :--- |
| **Gurmukhi PDF Layout Extractor** | `PyMuPDF` (`pymupdf` / `fitz` in `pdf_to_text.py`) | Extracts Unicode Gurmukhi text in reading order (`get_text("text", sort=True)`) and detects Punjabi table boundary markers (`ਪੈਰਾਮੀਟਰ`, `ਮਾਪਦੰਡ`). |
| **Neural Machine Translation Model** | `facebook/nllb-200-distilled-600M` (`AutoModelForSeq2SeqLM` in `vernacular_ocr_agent.py`) | Native Hugging Face `transformers` model supporting `pan_Guru` $\rightarrow$ `eng_Latn` in `float16` without gated-repo `401` errors or deprecated `transformers.onnx` / `IndicTransToolkit` dependencies. |
| **Offline Glossary Fallback** | `GURMUKHI_AGRI_GLOSSARY` + `GURMUKHI_DIGITS` | Guarantees 100% offline fault tolerance by translating Punjabi digits (`੦-੯` $\rightarrow$ `0-9`) and core PAU agronomic terminology if run on an air-gapped machine. |
| **Singleton Translator Cache** | `get_shared_translator()` (`pdf_to_text.py`) | Loads the 600M translation model into VRAM only **once** across all 12 PDFs (`1_p.pdf`–`12_p.pdf`), cutting batch startup overhead by 12x. |

### Explicit Separation of Fixed Code vs. Model Decisions
- **Fixed Rules / Code**:
  - Automatic downloading of missing `1_p.pdf`–`12_p.pdf` files from `https://pau.edu/content/ccil/pf/`.
  - Gurmukhi Unicode detection (`[\u0A00-\u0A7F]`), sentence-boundary chunking (`<=700 chars`), numeric row preservation (`is_number_or_date()`), and downstream chunking into `db/translated_punjabi_rag.db`.
- **Model Decisions (`facebook/nllb-200-distilled-600M`)**:
  - Sequence-to-sequence neural translation of Punjabi agronomic sentences (`pan_Guru` $\rightarrow$ `eng_Latn`).

---

## 4. Current Implementation Status & Known Limitations
- **Implementation Status**: `done` (Implemented in `vernacular_ocr_agent.py`, `pdf_to_text.py`, and orchestrated in `run.py` Stage 4 with storage in `db/translated_punjabi_rag.db`).
- **Known Limitations**:
  - Legacy non-Unicode Punjabi PDFs encoded with proprietary 8-bit ASCII fonts (e.g., *Satluj*, *AnmolLipi*, *DrChatrikWeb*) require raster OCR or font-map conversion prior to Unicode `pan_Guru` translation.