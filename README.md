# Project Progress Log: Intelligent Agriculture Information System (Punjab)

**Course:** CS F/U 407: Artificial Intelligence

**State Allocated:** Punjab

**Repository:** [GitHub Link](https://github.com/MSRishab007/Intelligent-Agriculture-Information-System-Punjab)

**Group:** 4

**Team members and roles:**

* **Ashish Shetty (2025H1030064P)**: QLoRA training, document RAG agent, dashboard. Also owns the
  website's retrieval and streamed answer generation, and the adapter evaluation.
* **Manmay Maheshwari (2025H1030049P)**: schema design, database architecture, OCR agents (Punjabi
  OCR and vocabulary). Also owns data validation, LGD mapping, the DES and CGWB loaders, backup and
  restore.
* **S Rishab (2025H1030066P)**: agentic AI workflow (router and orchestrator), structured API agent,
  web scraper, model evaluation. Also owns the query agent, automation logging and tracing, and the
  evaluation scripts.

See `CONTRIBUTIONS.md` and the agent cards in `docs/agents/`.

## 🌐 Live demo

| Site | Link | What it runs |
|---|---|---|
| ModelScope Studio | **[besthospital-punjab.ms.fun](https://besthospital-punjab.ms.fun/)** | Full system: cited answers **plus** answers written by our fine-tuned SmolLM3-3B + PAU QLoRA adapter (CPU) |
| Render | **[agriagent-punjab.onrender.com](https://agriagent-punjab.onrender.com/)** | Lite mode: cited answers from the knowledge base, no language model |

Both are free tiers, so expect some waiting:
- **ModelScope:** the model runs on 2 CPU cores, so a written answer takes a minute or more; the quoted
  answer and sources appear at once. After a restart the model needs a few minutes to load.
- **Render:** the site sleeps after 15 idle minutes, and the first visit after that takes about a minute.

## 🌾 Data sources

| Lifecycle stage | Source | Agent | Coverage |
|---|---|---|---|
| Pre-sowing | PAU Package of Practices, Rabi 2025-26 and Kharif 2026 | document_rag_agent | varieties, seed rates, fertilizer, MSP, district tables |
| Pre-sowing | Soil Health Card District soil summary (pH, organic carbon, N, P, K, Zn) | structured_api_agent | 12 districts, `data/soil_health_card_punjab.json` |
| Production | ICRISAT District Level Database | structured_api_agent | crop area, production, yield 1997 to 2019; groundwater 1996 to 2017 |
| Production | DES crop production statistics | structured_api_agent | 23 districts, 20 crops, 2020-21 to 2022-23 |
| Production | CGWB groundwater assessments | structured_api_agent | stage of extraction 2023 to 2026; district well levels 2023 |
| Monitoring | IMD Agromet district forecasts | web_scraper_agent | all 23 districts |
| Monitoring | PAU *Changi Kheti* (Punjabi) | vernacular_ocr_agent, ocr_vocabulary_agent | Gurmukhi text, per-acre doses, vocabulary |
| Monitoring | PAU Farmer Portal | web_scraper_agent | seed, fertilizer and plant-protection tables, advisories |
| Post-harvest | Agmarknet daily mandi prices | structured_api_agent | 19 districts, min / max / modal price |

# **Submissions**
### September 21

**Phase 1 Deliverables Code Freeze & Submission:**
* Updated and committed [Progress Log file](logs/Progress_logs.md) to GitHub.
* Uploaded final [Phase 1 CSV file](docs/Punjab-Phase-1-Submission.csv) to the submission portal.

### October 22 

**Phase 2 Deliverables Code Freeze & Submission:**
* Implemented and Pushed Phase 2 requirements to the  GitHub Repository.

### November (Phase 3)

**Phase 3 deliverables** (`docs/phase3/`): project report (Word and PDF), conference poster and
technical presentation (PowerPoint and PDF), and the user manual with FAQs (Word and PDF), all for
Group 4. Agent cards are in `docs/agents/`.


## 🏗️ Multi-Agent Orchestration Diagram

The system uses a **Hub-and-Spoke Deterministic Router + Shared Hybrid Storage (`SQLite` + `ChromaDB`)** orchestration pattern (`run.py`). Incoming files or URLs are inspected by MIME/extension and text-layer script density (`[\u0A00-\u0A7F]` Gurmukhi Unicode check) and routed to the appropriate domain agent:

```mermaid
flowchart TD
    CLI["One-Command Entry Point<br/><code>python run.py --input &lt;file_or_url&gt;</code>"] --> ROUTER{"Master Orchestrator & Router<br/>(<code>run.py</code>)"}

    ROUTER -->|".xlsx / .csv / .json<br/>(ICRISAT, SHC, Groundwater, Warehouse)"| A1["<b>Agent 1: Structured Registry Agent</b><br/>(<code>agents/structured_api_agent.py</code>)<br/>• Pandas / JSON Schema Mapper<br/>• Punjab District & Year Filter"]
    ROUTER -->|"Born-Digital English PDF<br/>(<code>pp_rabi.pdf</code>, <code>pp_kharif.pdf</code>)"| A2["<b>Agent 2: Document & RAG Agent</b><br/>(<code>agents/document_rag_agent.py</code>)<br/>• Prose Variety Yield Extractor<br/>• Fertilizer / MSP / 23-District APY Parser<br/>• Semantic Chunker (Dual Page Locator)"]
    ROUTER -->|"Live Web Portal / .html<br/>(<code>farmerportal.pau.edu</code>, <code>imdagrimet.gov.in</code>)"| A3["<b>Agent 3: Web Scraper Agent</b><br/>(<code>agents/web_scraper_agent.py</code>)<br/>• 23-District Auto-Crawler<br/>• Offline HTML Snapshot Fallback (M11)<br/>• Multi-Section DOM Table Parser"]
    ROUTER -->|"Punjabi Gurmukhi PDF / .txt<br/>(<code>pau_gurmukhi_bulletin.pdf</code>)"| A4["<b>Agent 4: Vernacular Translation Agent</b><br/>(<code>pdf_to_text.py</code> + <code>translation_model.py</code>)<br/>• PyMuPDF Layout & Table Boundary Detector<br/>• IndicTrans2 (<code>pan_Guru</code> → <code>eng_Latn</code>)"]

    A4 -->|"Translated English .txt<br/>(Cross-Agent Handoff)"| A2

    A1 --> DB1[("<b>Structured Registry DB</b><br/><code>db/punjab_agricultural_data.db</code>")]
    A2 --> NORM["<b>Deterministic Normalizer & Validator</b><br/>• 23 Punjab LGD District Codes (State=3)<br/>• Unit Math: <code>1 qtl/acre = 247.105 kg/ha</code><br/>• Plausible Range & Missing Token Check"]
    A3 --> NORM
    A3 --> DB3[("<b>Dedicated Web DB</b><br/><code>db/web_scraper.db</code>")]

    NORM -->|Valid Records| DB2[("<b>Unified Phase 2 SQLite DB</b><br/><code>db/punjab_agri.db</code><br/>• <code>extracted_records</code> (1,151 rows)<br/>• <code>rag_chunks</code> (1,049 chunks)<br/>• <code>lgd_locations</code> (24 LGD codes)")]
    NORM -->|Malformed / Slash Cells| QUAR["<b>Quarantine Log</b><br/>(Isolated Error JSON)"]

    DB2 <-->|"Sync All 1,049 Chunks"| CHROMA[("<b>ChromaDB Vector Store</b><br/><code>db/chroma_pau_store</code>")]
    CHROMA --> QA["<b>Grounded RAG QA Engine</b><br/>Exact Citations: <code>[pdf_page=X;book_page=Y]</code>"]
```

### Why This Orchestration Pattern? (Trade-offs & Alternatives)
1. **Deterministic Router vs. Autonomous LLM Router**: Routing by deterministic file inspection (`.pdf` + Gurmukhi Unicode regex `[\u0A00-\u0A7F]` vs. `.xlsx` vs. `https://`) achieves **0% routing hallucination** and keeps our **Redundant Call Ratio (`M13 = 0.0588`, Target <= 0.10)** minimal compared to a ReAct loop.
2. **Cross-Agent Handoff (`Agent 4` -> `Agent 2`)**: When `pdf_to_text.py` translates a Punjabi Gurmukhi bulletin into English (`data/translated_punjabi_bulletin.txt`), it hands the output directly to `PAUDocumentRAGAgent.process_translated_text_file()`, which extracts structured weather/yield rows into `extracted_records` and indexes the translated prose into `rag_chunks` + ChromaDB.
3. **Fault Injection Resilience (`M11 = 1.00`)**: If a live government/university portal (`farmerportal.pau.edu` or `imdagrimet.gov.in`) times out or is unreachable during a live fault injection (`python run.py --simulate-fault`), `fetch_web_portal_html()` catches the `URLError` and seamlessly falls back to cached HTML snapshots (`data/html_snapshots/`), guaranteeing workflow completion.

---

## 🚀 Quickstart & One-Command Entry Point

### 1. Clone & Install Dependencies
```bash
git clone [https://github.com/MSRishab007/Intelligent-Agriculture-Information-System-Punjab.git](https://github.com/MSRishab007/Intelligent-Agriculture-Information-System-Punjab.git)
cd Intelligent-Agriculture-Information-System-Punjab
pip install pypdf pdfplumber pandas openpyxl chromadb torch transformers peft trl datasets
```

### 2. One-Command Entry Point (`run.py`)
Run the entire 4-agent pipeline (Structured Registries + Rabi & Kharif Handbooks + PAU Farmer Portal + 23 IMD Districts + Translated Gurmukhi Bulletin + ChromaDB RAG Sync):
```bash
# Run full end-to-end multi-agent pipeline on default corpus
python run.py

# Run on any specific unseen / surprise input file (PDF, Gurmukhi PDF, .txt, or URL)
# 1. Pure Retrieval Mode (Fast Read-Only Query across Structured + Unstructured DBs)
python run.py --query "Give me information on what weather and soil to grow Wheat in?"

# 2. Targeted Single-Agent Execution via Natural Language, File Path, or Any URL
python run.py --input "Could you parse data/pp_kharif.pdf?"
python run.py --input "Translate data/5_p.pdf"
python run.py --input "Scrape [https://farmerportal.pau.edu/](https://farmerportal.pau.edu/) and summarize wheat advisories"

# Run live fault-injection demonstration (Block 4 — Metric M11)
python run.py --simulate-fault

# Run custom Grounded RAG Query across all ingested sources
python run.py --query "What is the recommended seed rate, average yield, and weather advisory for Wheat PBW 872 in Ludhiana?"
```

### Hosted websites (free)
The site is deployed on two free hosts (links under [Live demo](#-live-demo)):

| | Render | ModelScope Docker Studio |
|---|---|---|
| Config | `render.yaml` + `Dockerfile` | `Dockerfile.modelscope` (copied to the Studio as `Dockerfile`) |
| Machine | 512 MB RAM | 2 vCPU, 16 GB RAM, Python 3.10 |
| Answers | Cited answers only (`AGRI_LLM=off`) | Cited answers + SmolLM3-3B with the PAU QLoRA adapter on CPU (`AGRI_LLM=local`) |
| Deploys | Automatically on every push to `main` | `scripts/push_to_modelscope.ps1`, then **Launch** in the Studio ([guide](docs/deploy_modelscope.md)) |

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/MSRishab007/Intelligent-Agriculture-Information-System-Punjab)

Notes for the ModelScope Studio:
- The Studio stores large files through Git LFS, and some arrive as pointers. The server then downloads the
  real database dump and adapter weights from this repository's `main` branch, so keep
  `db/dump/punjab_agri_dump.sql` and `models/pau_agri_smollm3_3b_qlora/` committed as normal files.
- SmolLM3 is downloaded once from Hugging Face (`AGRI_MODEL_SOURCE=hf`) to the Studio's persistent disk;
  `AGRI_MODEL_SOURCE=modelscope` downloads it from ModelScope instead (slower from the Singapore region).
- Uploads on both hosts are temporary and cleared when the service restarts.

### Quick start on a fresh clone (website + cited answers)
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dashboard.txt        # ~1 min; full pipeline: pip install -r requirements.txt
cp .env.example .env                              # settings live outside the code; never commit .env
python -m pytest tests/ -q                        # 41 passed
python query.py "Which district had the highest wheat yield in 2019?"   # restores db/ from the dump on first use
python eval/run_queries.py                        # 14 sample queries, expected values recomputed from raw files
cd web && npm ci && npm run build && cd .. && python dashboard.py      # http://127.0.0.1:8000
python db/restore.py --force                      # rebuild db/punjab_agri.db from db/dump/punjab_agri_dump.sql
```
Full user manual, report, poster and slides: `docs/phase3/`.

### 3. Reproduce Evaluation (`M1`–`M18`), Phase 3
```bash
# Measured, not typed: every number in eval/phase2_metrics.csv is written by these commands
python eval/run_e2e.py --fresh      # 12 end-to-end runs through run.py (M6-M9, M11-M13)
python eval/run_eval.py             # all metrics -> eval/phase2_metrics.csv, eval/adapter_comparison.csv
python eval/provenance.py --n 3     # live trace-back of 3 random database rows (M17)
python db/make_dump.py              # refresh db/dump/punjab_agri_dump.sql
```
See `eval/README.md` for the evaluation set and the declared normalisation, and
`docs/phase3_notes.md` for what changed in Phase 3.

Older helpers (training data and adapter fine-tuning):
```bash
# 1. Rebuild 20 held-out evaluation cases (10 Rabi + 10 Kharif), 200 disjoint training examples, and data/manifest.csv
python eval/train/create_train_examples.py

# 2. Run M18 Base vs. QLoRA Adapter evaluation & SHA-256 zero-contamination check
python eval/run_eval.py

# 3. (Optional) Fine-tune QLoRA adapter from scratch on GPU
python eval/train/train_qlora.py
```

---

## 📊 Public website (`dashboard.py`, `server/`, `web/`)

A public-facing site about farming in Punjab, with district filtering, question answering and uploads.

```bash
pip install -r requirements-dashboard.txt          # fastapi, uvicorn, pymupdf, openpyxl (no torch needed)
cd web && npm install && npm run build && cd ..    # builds web/dist once
python dashboard.py                                # http://localhost:8000
```

The site reads `db/punjab_agri.db`. If `python run.py` has not built it, the server restores it
from `db/dump/punjab_agri_dump.sql` on first request, so a fresh clone works without the pipeline.

| Page | What a visitor gets | Reads from |
| :--- | :--- | :--- |
| **Punjab** (home) | State figures, a district tile map, crop mix and crop trends 1997 to 2022-23, groundwater depth, extraction and well levels, IMD weather forecast, soil health by district, mandi prices and PAU varieties. One district filter changes the whole page and is kept in the address (`#/punjab?district=37`). | `extracted_records` (ICRISAT, DES, CGWB, Agmarknet, IMD, PAU handbooks), `data/soil_health_card_punjab.json` |
| **Ask** | Chat. Answers stream in, quote the sources and cite them. Can be focused on a district and on the visitor's uploaded files. | `server/retrieval.py` |
| **Your data** | Upload any file: CSV, Excel, JSON, PDF, Word, text, web pages, images. Tables get column summaries and totals by district; Punjabi scans go through the OCR vocabulary agent. | `server/uploads.py` |
| **Evaluation** (small link) | M1-M18 scorecard, evidence checks, agents, automation log. | `eval/`, `logs/`, `docs/` |

**Weather and soil.** The IMD Agromet forecasts, the PAU portal content and the Soil Health Card
summary are shown on the home page and answered in the chat, from the files in `data/`.

**Crop and groundwater sources.** Crop area, production and yield come from the ICRISAT district
database up to 2019 and from the DES crop production statistics for 2020-21 to 2022-23
(`data/des_apy_punjab_2020_2023.xls`). Groundwater adds the stage of extraction for 2023 to 2026 and
the 2023 district water-level change in CGWB monitoring wells (`data/cgwb_punjab_groundwater.json`,
each figure with its source link).

**Uploads are saved to disk** under `uploads/<id>/` (the original file, `result.json` and
`passages.json`). Set `AGRI_UPLOAD_DIR` to move the folder and `AGRI_UPLOAD_MAX_MB` (default 2048) to
change the size at which the oldest uploads are pruned. Ids are random 32-character tokens; the
browser remembers its own ids, and Remove deletes the folder. Mount this folder as a volume in Docker.

**Deploying.** `Dockerfile` builds the web app and runs the server on port 8000 (it installs
Tesseract for scans). Put it behind HTTPS. The server sets security headers and limits each client
to 30 questions and 10 uploads a minute. For front-end development run `python dashboard.py --reload` and `npm run dev` in `web/`.

**Query engines.** The default engine (`server/retrieval.py`) is BM25 retrieval with quoted, cited
answers and no model, so it runs anywhere. `AGRI_QUERY_ENGINE=pipeline python dashboard.py` passes
questions to `python run.py --query ...` instead (needs the model stack).

**Design tokens.** Every colour, radius, shadow, type size and motion timing is defined once in
`web/src/index.css` (`@theme`). `npm run check` in `web/` runs the type check, a raw-colour scan and
the WCAG AA contrast check.

**Tests:** `python -m pytest tests -q`

---

## 📁 Repository Structure & Phase 2 Submission Checklist Map

| # | Required Deliverable | Path in Repository |
| :---: | :--- | :--- |
| **1** | Source-to-Agent Mapping | `docs/source_agent_map.csv` |
| **2** | Agent Cards (1 per agent) | `docs/agents/README.md`<br/>`docs/agents/structured_api_agent.md`<br/>`docs/agents/document_rag_agent.md`<br/>`docs/agents/web_scraper_agent.md`<br/>`docs/agents/vernacular_ocr_agent.md`<br/>`docs/agents/ocr_vocabulary_agent.md`<br/>`docs/agents/smart_router_agent.md`<br/>`docs/agents/query_agent.md` |
| **3** | Technical Challenge & Benchmark Report | `docs/challenge.md` |
| **4** | Orchestration Diagram & One-Command Entry Point | `README.md` & `run.py` |
| **5** | Checked Evaluation Set & References (0% train overlap) | `eval/cases/` & `eval/reference/` |
| **6** | Evaluation & Contamination Verification Scripts | `eval/run_eval.py`, `eval/scoring.py`, `eval/run_e2e.py`, `eval/provenance.py`, `eval/build_cases.py` |
| **7** | Standard Phase 2 Metrics Report | `eval/phase2_metrics.csv` |
| **8** | Automation Log (1 row per input attempted) | `logs/automation_log.csv` |
| **9** | Database Schema DDL, Data Dictionary, Validation Rules & Dump | `db/schema.sql`, `db/dictionary.md`, `db/validation.sql`, `db/dump/punjab_agri_dump.sql` (the `.db` files are rebuilt by `python run.py`) |
| **10** | Base vs. QLoRA Adapter Comparison on Held-Out Set | `eval/adapter_comparison.csv` & `eval/train/train_qlora.py` |
| **11** | Full Dataset & Corpus Manifest (with SHA-256 Hashes) | `data/manifest.csv` |

---

