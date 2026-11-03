# Agent Card: `document_rag_agent`

## 1. Assigned Sources & Source Group
- **Source Group**: `Document` (Born-digital English PDFs & Translated Vernacular Text Bulletins)
- **Sources Handled**:
  1. **PAU Ludhiana *Package of Practices for Rabi Crops* (`data/pp_rabi.pdf`)** — Status: `done` (Auto-downloaded from `https://pau.edu/content/ccil/pf/pp_rabi.pdf` if missing).
  2. **PAU Ludhiana *Package of Practices for Kharif Crops* (`data/pp_kharif.pdf`)** — Status: `done` (Auto-downloaded from `https://pau.edu/content/ccil/pf/pp_kharif.pdf` if missing).
  3. **Translated Punjabi Agricultural Bulletins (`data/translated_1_p.txt` .. `data/translated_12_p.txt`, `data/translated_punjabi_bulletin.txt`)** — Status: `done` (Ingested into dedicated database `db/translated_punjabi_rag.db`).

---

## 2. Responsibility, Inputs, and Expected Outputs
- **Responsibility**:
  - Extracts quantitative crop variety potential yields, soil-test fertilizer schedules (`UREA_*`, `SSP_*`, `DAP_*`), multi-year Minimum Support Prices (`MSP_PRICE`), and 23-district Area, Production, and Yield (`AREA`, `PRODUCTION`, `YIELD`) tables from PAU Rabi and Kharif handbooks into **`db/punjab_agri.db`**.
  - Ingests unstructured translated Punjabi-to-English `.txt` files produced by `vernacular_ocr_agent` / `pdf_to_text.py` into a **separate dedicated SQLite database (`db/translated_punjabi_rag.db`)** without requiring rigid table structures.
  - Bridges and indexes RAG chunks across **all databases** (`db/punjab_agri.db`, `db/translated_punjabi_rag.db`, `db/web_scraper.db`, and LangChain `Document` profiles exported from `db/punjab_agricultural_data.db`) into **ChromaDB (`db/chroma_pau_store`)** for multi-modal retrieval.
- **Inputs**:
  - English PDF path (`pdf_path`), translated `.txt` path (`txt_path`), or natural-language agronomic query (`answer_query()`).
- **Expected Outputs**:
  1. **Structured Handbook Records (`extracted_records` in `db/punjab_agri.db`)**:
     - Normalized records with dual page provenance (`pdf_page=X;book_page=Y;table=Z`), LGD codes (`3` for Punjab State or `27`–`754` for districts), and standardized units (`kg/ha`, `kg/acre`, `INR/100kg`, `ha`, `tonnes`).
  2. **Dedicated Translated Bulletin Chunks (`rag_chunks` in `db/translated_punjabi_rag.db`)**:
     - Clean, header-stripped, overlapping 200-word prose chunks (`txt_file=translated_X_p.txt;page=P;chunk=C`) tagged by crop.
  3. **Multi-DB Grounded RAG Answers (`answer_query()`)**:
     - Combines structured SQL facts, handbook passages, web weather forecasts, and translated bulletin chunks with exact bracketed citations.

---

## 3. Models and Tools Used (with Justification)

| Component | Tool / Model Used | Justification |
| :--- | :--- | :--- |
| **PDF Text & Table Extractor** | `pypdf` / `pdfplumber` (`extract_pau_variety_prose_blocks`, `extract_pau_fertilizer_and_msp_tables`) | Extracts both prose-embedded variety release yields (`PBW 872 (2025): ... 24.4 quintals per acre`) and whitespace-aligned appendix tables across 350+ pages. |
| **Unstructured Translated Text Processor** | `process_translated_text_file` | Strips boilerplate headers (`PUNJABI AGRICULTURAL BULLETIN...`), splits by `=== PAGE X ===` markers, and chunks unstructured translated text into `db/translated_punjabi_rag.db`. |
| **Hybrid Vector + SQL Store** | `ChromaDB` (`db/chroma_pau_store`) + Multi-DB `SQLite` | Enables semantic vector search over prose advisories alongside exact SQL filtering over variety yields, fertilizer doses, and weather forecasts. |
| **Fine-Tuned Model Adapter** | `HuggingFaceTB/SmolLM3-3B` + PAU-QLoRA (`r=16, alpha=32`) | Fine-tuned on 200 disjoint PAU extraction examples (`eval/train/train_qlora.py`) and paired with `QLoRAOutputSummarizer` for grounded synthesis. |

### Explicit Separation of Fixed Code vs. Model Decisions
- **Fixed Rules / Code**:
  - Dual page-number tracking (`pdf_page` vs. printed `book_page`), multi-line district name stitching (`Fatehgarh\nSahib`), unit conversion (`1 qtl/acre = 247.105 kg/ha`; `000 ha = 1000 ha`; `000 tonnes = 1000 tonnes`), and quarantining slash-delimited Sugarcane SAP cells (`310/300/295`).
- **Model Decisions (`SmolLM3-3B` + QLoRA)**:
  - Held-out table/prose extraction in `eval/run_eval.py` (`M18`) and readable multi-source agronomic synthesis in Stage 5.

---

## 4. Current Implementation Status & Known Limitations
- **Implementation Status**: `done` (708 Rabi records + 462 Rabi chunks and 961 Kharif records + 536 Kharif chunks in `db/punjab_agri.db`; translated bulletins stored separately in `db/translated_punjabi_rag.db`).
- **Known Limitations**:
  - Slash-delimited multi-tier prices (such as Sugarcane Early/Mid/Late State Advised Prices `360/350/345`) are intentionally quarantined rather than averaged to preserve numeric integrity.