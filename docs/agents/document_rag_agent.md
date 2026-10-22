# Agent Card: `document_rag_agent`

## 1. Assigned Sources & Source Group
- **Source Group**: `Document` (Born-digital English PDFs)
- **Sources Handled**:
  1. PAU Ludhiana *Package of Practices for Rabi Crops* (Wheat, Barley, Mustard, Gram) — Status: `done`
  2. PAU Ludhiana *Package of Practices for Kharif Crops* (Rice/Paddy, Cotton, Maize, Sugarcane) — Status: `done`

## 2. Responsibility, Inputs, and Expected Outputs
- **Responsibility**: Extracts quantitative variety yield, seed rate, and fertilizer dosage tables from PAU seasonal handbooks AND indexes agronomic text into ChromaDB/SQLite for grounded RAG Q&A.
- **Inputs**: PDF file path (`pdf_path`), `source_name`, `period` (e.g., `2024-25`), optional `page_range`, or natural-language query.
- **Outputs**:
  - Normalized table records in `extracted_records` (`location_lgd = 3` for Punjab State, `crop`, `variable`, `value`, `unit`, `source_locator = page=X;table=Y;row=Z`).
  - Indexed text chunks in `rag_chunks` & ChromaDB collection `pau_package_of_practices`.

## 3. Models and Tools Used (with Justification)
- **`pdfplumber`**: Chosen over `PyPDF2` because PAU Package of Practices contains dense bordered and borderless tables requiring geometric line/text-alignment strategies (`vertical_strategy="lines"`).
- **`ChromaDB` + `SQLite`**: Hybrid storage enabling semantic vector retrieval over agronomic advisories alongside exact SQL filtering over numeric variety/fertilizer tables.
- **Rule-Based Normalizer vs. Model Decisions**:
  - *Fixed Rules*: PDF text-density check (`<25 chars/page` triggers OCR handoff), range midpoint calculation (`"40-45"` -> `42.5`), unit conversion (`1 qtl/acre = 247.105 kg/ha`), and Pydantic range validation.
  - *Model (`gemini-2.5-flash` / QLoRA adapter)*: Grounded RAG synthesis and irregular table header disambiguation.

## 4. Known Limitations
- Multi-page tables spanning across page breaks without repeated column headers require header carry-over logic.
- Legacy non-Unicode Gurmukhi PDFs cannot be parsed by `pdfplumber` and are automatically routed to `vernacular_ocr_agent`.