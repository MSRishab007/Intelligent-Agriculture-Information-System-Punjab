# Agent Card: `smart_router_agent`

## 1. Sources & Source Group Handled
- **Source Group**: `Orchestration, Intent Routing & Cross-Modal Synthesis`
- **Assigned Scope**:
  1. **Natural Language CLI Inputs (`--input` & `--query`)** — Status: `done`
  2. **Live URL Content-Type Probing (`http://` / `https://` links to PDFs, Excel sheets, JSON APIs, or HTML portals)** — Status: `done`
  3. **Local Document Script & Season Inspection (`.pdf`, `.txt`, `.xlsx`, `.json`)** — Status: `done`
  4. **Multi-Database QLoRA Output Summarization (`QLoRAOutputSummarizer`)** — Status: `done`

---

## 2. Responsibility, Inputs, and Expected Outputs
- **Responsibility**:
  - Acts as the **Stage 0 Intelligent Input Inspector & Router (`SmolLM3InputRouter`)** and **Stage 5 Grounded Summarizer (`QLoRAOutputSummarizer`)** in `agents/smart_router_agent.py`.
  - Inspects arbitrary user inputs to determine:
    1. Whether the input is a **pure retrieval question (`rag_qa_only`)**, a **targeted single-agent ingestion task** (`document_rag_agent`, `vernacular_translation_agent`, `structured_api_agent`, `web_scraper_agent`), or a **full 5-stage pipeline run (`all_agents`)**.
    2. If a URL is provided, probes its HTTP `Content-Type` header and extension to check if it downloads a PDF, Excel sheet, or JSON payload (auto-downloading it to `data/`) or is a live HTML webpage.
    3. If a document is provided, reads the first 3 pages to check for **Gurmukhi Unicode characters (`\u0A00`–`\u0A7F`)** vs. English Kharif/Rabi content.
  - Synthesizes retrieved evidence across all 4 databases (`db/punjab_agri.db`, `db/punjab_agricultural_data.db`, `db/web_scraper.db`, `db/translated_punjabi_rag.db`) using the fine-tuned **`HuggingFaceTB/SmolLM3-3B` + PAU-QLoRA adapter**.
- **Inputs**:
  - Natural-language commands, questions, file paths, or URLs passed via `--input` or `--query`.
- **Expected Outputs**:
  1. **Structured Routing Plan (`route_plan`)**:
     - `mode` (`run_all` vs. `targeted`), `target_agent`, `detected_type`, `is_gurmukhi`, `extracted_path`, `extracted_url`, `extracted_question`, and `router_reasoning`.
  2. **Readable Grounded Agronomic Summary (`qlora_summary`)**:
     - Human-readable synthesis combining PAU handbook facts, IMD weather advisories, translated Punjabi bulletins, and SQLite soil/groundwater/warehouse profiles with bracketed citations.

---

## 3. Models and Tools Used (with Justification)

| Component | Tool / Model Used | Justification |
| :--- | :--- | :--- |
| **Base LLM & Fine-Tuned Adapter** | `HuggingFaceTB/SmolLM3-3B` + `models/pau_agri_smollm3_3b_qlora` (4-bit NF4 via `bitsandbytes` + `peft`) | Sub-4B parameter footprint fits comfortably in consumer GPU VRAM; loaded strictly offline (`local_files_only=True`) with `/no_think` (`enable_thinking=False`) for fast, deterministic routing and summarization. |
| **Live URL Payload Inspector** | `probe_and_download_url` (`urllib` + `Content-Type` header inspection) | Automatically distinguishes links that download `.pdf`, `.xlsx`, or `.json` files from standard `text/html` web portals before choosing a downstream agent. |
| **Gurmukhi & Season Document Inspector** | `inspect_document_language_and_season` (`pypdf` + `[\u0A00-\u0A7F]` regex) | Inspects the text layer of local or downloaded PDFs to route Punjabi Gurmukhi documents to `vernacular_translation_agent` and English handbooks to `document_rag_agent`. |

### Explicit Separation of Fixed Code vs. Model Decisions
- **Fixed Rules / Code**:
  - URL regex extraction, HTTP `Content-Type` probing, Gurmukhi Unicode character counting (`>=5` chars in `\u0A00`–`\u0A7F`), command-verb stripping (`_extract_meaningful_question`), and stage-level execution isolation (`if is_full_run or target_agent == ...`).
- **Model Decisions (`SmolLM3-3B` + QLoRA)**:
  - Natural-language intent classification and Stage 5 multi-source agronomic summarization (`QLoRAOutputSummarizer.generate_readable_summary()`).

---

## 4. Current Implementation Status & Known Limitations
- **Implementation Status**: `done` (Implemented in `agents/smart_router_agent.py` and integrated into `run.py`).
- **Known Limitations**:
  - On machines without a CUDA GPU or local `SmolLM3-3B` cache, `_lazy_load_llm()` automatically falls back to deterministic rule-based routing and structured evidence formatting so CLI execution remains fast and error-free.