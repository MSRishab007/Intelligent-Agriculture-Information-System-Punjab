<div align="center">

# 🌾 AgriAgent Punjab

**A multi-agent system that turns Punjab's scattered farm data into one validated, searchable database, and a website that answers questions about it, with a source behind every number.**

[![Live demo: ModelScope](https://img.shields.io/badge/Live_demo-ModelScope_(with_LLM)-6d28d9)](https://besthospital-punjab.ms.fun/)
[![Live demo: Render](https://img.shields.io/badge/Live_demo-Render_(lite)-1d4ed8)](https://agriagent-punjab.onrender.com/)
![Python](https://img.shields.io/badge/Python-3.10_|_3.12-3776ab)
![FastAPI + React](https://img.shields.io/badge/FastAPI_+_React-site-0f766e)
![SmolLM3-3B + QLoRA](https://img.shields.io/badge/SmolLM3--3B-QLoRA_r%3D16-b45309)

CS F/U 407 Artificial Intelligence · BITS Pilani · Group 4 · State: Punjab

<img src="docs/figures/screenshots/ask.png" alt="The Ask page: a question about wheat PBW 872 answered with quoted, cited passages from PAU handbooks and the PAU Farmer Portal" width="900">

</div>

---

## Contents
[Live demo](#-live-demo) · [What it does](#-what-it-does) · [Screenshots](#-screenshots) · [Results](#-results) ·
[Architecture](#-architecture) · [Data sources](#-data-sources) · [Fine-tuned model](#-fine-tuned-model-smollm3-3b--qlora) ·
[Quick start](#-quick-start) · [The website](#-the-website) · [Deployment](#-deployment) · [Repository map](#-repository-map) ·
[Team](#-team) · [Course submissions](#-course-submissions)

## 🌐 Live demo

| Site | Link | What it runs |
|---|---|---|
| ModelScope Studio | **[besthospital-punjab.ms.fun](https://besthospital-punjab.ms.fun/)** | Full system: cited answers **plus** answers written by our fine-tuned SmolLM3-3B + PAU QLoRA adapter (CPU) |
| Render | **[agriagent-punjab.onrender.com](https://agriagent-punjab.onrender.com/)** | Lite mode: cited answers from the knowledge base, no language model |

Both run on free tiers, so expect some waiting:
- **ModelScope:** the model runs on 2 CPU cores, so a written answer takes a minute or more (the page shows a
  timer); the quoted answer and sources appear at once. After a restart the model needs a few minutes to load.
- **Render:** the site sleeps after 15 idle minutes, and the first visit after that takes about a minute.

**Try asking:** *"When should I sow wheat PBW 872 and at what seed rate?"* ·
*"How much wheat did Ludhiana produce in 2018?"* · *"What is the minimum support price of paddy?"* ·
*"Where does the wheat production figure for Sangrur in 2022-23 come from?"*

## ✨ What it does

1. **Ingests 9 public sources with 7 agents.** PAU handbooks (English PDFs), the Punjabi *Changi Kheti* magazine
   (Gurmukhi scans), ICRISAT, DES and CGWB statistics, IMD forecasts for all 23 districts, Soil Health Cards and
   Agmarknet mandi prices. A smart router sends each file or URL to the right agent.
2. **Validates everything into one database.** **15,234 records** across 23 districts with LGD codes, standard
   units (e.g. 1 quintal/acre = 247.105 kg/ha) and a `source_locator` on every row that leads back to the exact
   page, table row or web element.
3. **Answers questions on a public website.** District dashboards, a chat that quotes and cites its sources,
   uploads of your own files (including Punjabi scans), and an evaluation page that re-checks every reported
   metric against the files in this repository.

## 📸 Screenshots

| Punjab overview | District profile (Ludhiana) |
|---|---|
| <img src="docs/figures/screenshots/home.png" alt="Home page: state figures and how Punjab's cropped land is shared between crops" width="440"> | <img src="docs/figures/screenshots/district.png" alt="Ludhiana district profile with production, yield and groundwater figures" width="440"> |
| **Your data: upload any file** | **Evaluation evidence** |
| <img src="docs/figures/screenshots/data.png" alt="Upload page for CSV, Excel, PDF, Word, Punjabi scans and photos" width="440"> | <img src="docs/figures/screenshots/evaluation.png" alt="Evaluation page: metrics recomputed from the repository files" width="440"> |

<details>
<summary>Mobile view and groundwater animation</summary>
<br>
<img src="docs/figures/screenshots/mobile.png" alt="The home page on a phone" width="260">
&nbsp;&nbsp;
<img src="docs/figures/anim_groundwater_1996_2017.gif" alt="Animated map of groundwater depth by district, 1996 to 2017" width="420">
</details>

## 📊 Results

Every number below is measured by the scripts in `eval/` and written to [`eval/phase2_metrics.csv`](eval/phase2_metrics.csv),
not typed by hand.

| Metric | Result | Target |
|---|---|---|
| Field-level F1 across agents (M3, 50 held-out cases) | **0.98** (document, structured, web 1.00; Punjabi OCR 0.93) | 0.85 |
| Provenance accuracy (M4, 89 sampled rows) | **1.00**: every locator leads to the stored value | 0.95 |
| Groundedness (M10, direct check, no LLM judge) | **1.00** | 0.95 |
| End-to-end workflow success (M11, incl. fault injection) | **12 / 12** runs | 0.90 |
| Automation rate (M12) | **54 / 54** inputs, no manual steps | 0.80 |
| Validation pass rate (M15, 15,234 rows) | **99.98 %** | 0.98 |
| Duplicate rate (M16) | **0** | 0 |
| Adapter vs base model (M18, 20 held-out pages) | F1 **0.34** vs **0.00** | > 0 |

<p align="center"><img src="docs/figures/fig5_results_by_agent.png" alt="Precision, recall and F1 by agent, all above the 0.85 target" width="700"></p>

Read with care: the document agent's references were generated by its own extractors, so its 1.00 is a
consistency check (211 of 212 reference values were also found verbatim on the source page). See
[`eval/README.md`](eval/README.md) for the evaluation set and the declared normalisation.

## 🧩 Architecture

<p align="center"><img src="docs/figures/fig2_architecture.png" alt="Sources flow through a smart router to seven agents, into a validated SQLite store, and out to answers on the website" width="850"></p>

**Design choices**
- **Code-first router.** File type, URL and keywords decide the agent; SmolLM3 is consulted only for ambiguous
  queries. Routing cannot hallucinate, and redundant calls stay low (M13 = 0.024, target ≤ 0.10).
- **Cross-agent hand-off.** The vernacular OCR agent turns Gurmukhi bulletins into text, and the document agent
  extracts records and passages from it.
- **Fault tolerance.** If a live portal (PAU Farmer Portal, IMD) is unreachable, the web agent falls back to
  saved HTML snapshots (`python run.py --simulate-fault`), so a run still completes.
- **Rules for numbers, models for language.** Unit conversion, LGD mapping and range checks are deterministic
  (`db/validation.sql`); the language model only writes summaries from retrieved sources.

## 🌾 Data sources

| Lifecycle stage | Source | Agent | Coverage |
|---|---|---|---|
| Pre-sowing | PAU Package of Practices, Rabi 2025-26 and Kharif 2026 | document_rag_agent | varieties, seed rates, fertilizer, MSP, district tables |
| Pre-sowing | Soil Health Card district soil summary (pH, organic carbon, N, P, K, Zn) | structured_api_agent | 12 districts, `data/soil_health_card_punjab.json` |
| Production | ICRISAT District Level Database | structured_api_agent | crop area, production, yield 1997 to 2019; groundwater 1996 to 2017 |
| Production | DES crop production statistics | structured_api_agent | 23 districts, 20 crops, 2020-21 to 2022-23 |
| Production | CGWB groundwater assessments | structured_api_agent | stage of extraction 2023 to 2026; district well levels 2023 |
| Monitoring | IMD Agromet district forecasts | web_scraper_agent | all 23 districts |
| Monitoring | PAU *Changi Kheti* (Punjabi) | vernacular_ocr_agent, ocr_vocabulary_agent | Gurmukhi text, per-acre doses, vocabulary |
| Monitoring | PAU Farmer Portal | web_scraper_agent | seed, fertilizer and plant-protection tables, advisories |
| Post-harvest | Agmarknet daily mandi prices | structured_api_agent | 19 districts, min / max / modal price |

Agent cards (inputs, outputs, failure modes, metrics) are in [`docs/agents/`](docs/agents/); the source-to-agent
map is [`docs/source_agent_map.csv`](docs/source_agent_map.csv).

## 🧠 Fine-tuned model: SmolLM3-3B + QLoRA

We adapted [SmolLM3-3B](https://huggingface.co/HuggingFaceTB/SmolLM3-3B) to read PAU handbook pages into
structured JSON records (crop, variety, LGD code, period, variable, value, unit).

| Setting | Value |
|---|---|
| Method | QLoRA: 4-bit NF4 base with double quantization, LoRA r = 16, α = 32, dropout 0.05 |
| Layers adapted | all attention and MLP projections (q, k, v, o, gate, up, down) |
| Training data | 200 instruction examples from 46 PAU pages, disjoint from the 20 test pages (0 overlap by SHA-256 and by page) |
| Training | 3 epochs, lr 2e-4 cosine, batch 1 × 8 accumulation, paged 8-bit AdamW (`eval/train/train_qlora.py`) |
| Adapter | [`models/pau_agri_smollm3_3b_qlora/`](models/pau_agri_smollm3_3b_qlora/) (58 MB) |

<p align="center"><img src="docs/figures/fig6_adapter_vs_base.png" alt="Field F1: base model 0.00, adapter 0.68 on prose pages, 0.00 on appendix tables, 0.34 overall; the rule-based parser scores 1.00" width="600"></p>

The base model never produced the required schema (F1 0.00). The adapter reaches **0.68 on prose pages** and
**0.34 overall**, but scores 0 on dense appendix tables, where our rule-based parser stays at 1.00. That is why
the pipeline keeps deterministic parsers for numbers and uses the model for summaries and unseen layouts.
On the website the same SmolLM3 + adapter writes the violet "written answer" from the retrieved sources.

## 🚀 Quick start

**Website with cited answers** (no GPU, about a minute to install):
```bash
git clone https://github.com/MSRishab007/Intelligent-Agriculture-Information-System-Punjab.git
cd Intelligent-Agriculture-Information-System-Punjab
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dashboard.txt
cd web && npm ci && npm run build && cd ..
python dashboard.py                                   # http://127.0.0.1:8000
```
The database is rebuilt from `db/dump/punjab_agri_dump.sql` on first use, so a fresh clone works without
running the pipeline. To have a model write answers too, set `AGRI_LLM=local` (needs `torch`, `transformers`,
`peft`) or `AGRI_LLM=openai` with `AGRI_LLM_URL`, `AGRI_LLM_MODEL` and `AGRI_LLM_API_KEY` (see `.env.example`).

**Command line**
```bash
python query.py "Which district had the highest wheat yield in 2019?"
python eval/run_queries.py           # 14 sample queries, expected values recomputed from raw files
python -m pytest tests -q
```

**Full multi-agent pipeline** (`pip install -r requirements.txt`):
```bash
python run.py                    # all agents on the default corpus
python run.py --simulate-fault   # live fault-injection demo (M11)

# Read-only retrieval across the structured and unstructured stores
python run.py --query "Seed rate and weather advisory for wheat PBW 872 in Ludhiana?"

# One agent, chosen by the router, for any file or URL
python run.py --input "Could you parse data/pp_kharif.pdf?"
python run.py --input "Translate data/5_p.pdf"
```

**Reproduce the evaluation**
```bash
python eval/run_e2e.py --fresh       # 12 end-to-end runs through run.py (M6-M9, M11-M13)
python eval/run_eval.py              # all metrics -> eval/phase2_metrics.csv, eval/adapter_comparison.csv
python eval/provenance.py --n 3      # live trace-back of 3 random database rows (M17)
python db/make_dump.py               # refresh db/dump/punjab_agri_dump.sql
python db/restore.py --force         # rebuild db/punjab_agri.db from the dump
```
Training helpers: `python eval/train/create_train_examples.py` rebuilds the 200 training examples and the 20
held-out cases; `python eval/train/train_qlora.py` fine-tunes the adapter on a GPU.

## 💻 The website

`dashboard.py` serves a FastAPI back end (`server/`) and a React front end (`web/`).

| Page | What a visitor gets | Reads from |
| :--- | :--- | :--- |
| **Punjab** (home) | State figures, a district tile map, crop mix and trends 1997 to 2022-23, groundwater depth, extraction and well levels, IMD forecasts, soil health, mandi prices and PAU varieties. One district filter changes the whole page and is kept in the address (`#/punjab?district=37`). | `extracted_records`, `data/soil_health_card_punjab.json` |
| **Ask** | Chat. Quoted, cited answers stream in first; a model-written answer follows when a model is configured. Can focus on a district and on your uploads. | `server/retrieval.py`, `agents/query_agent.py`, `server/llm.py` |
| **Your data** | Upload CSV, Excel, JSON, PDF, Word, text, web pages or images. Tables get column summaries and totals by district; Punjabi scans go through the OCR vocabulary agent. | `server/uploads.py` |
| **Evaluation** | M1-M18 scorecard, evidence checks, agents, automation log. | `eval/`, `logs/`, `docs/` |

<details>
<summary>Configuration and development notes</summary>

- **Query engines.** The default (`AGRI_QUERY_ENGINE=lite`) is BM25 retrieval over 7,191 passages with quoted,
  cited answers and SQL for rankings, trends and provenance; it runs anywhere. `AGRI_QUERY_ENGINE=pipeline`
  passes questions to `python run.py --query ...` instead (needs the model stack).
- **Written answers.** `AGRI_LLM=off | local | openai`. With `local`, `AGRI_LLM_MODEL` and `AGRI_LLM_ADAPTER`
  choose the model and adapter; `AGRI_LLM_DTYPE=bfloat16` and `AGRI_LLM_THREADS` help on CPU-only hosts.
- **Uploads** are saved under `uploads/<id>/` (`AGRI_UPLOAD_DIR`; oldest pruned beyond `AGRI_UPLOAD_MAX_MB`,
  default 2048). Ids are random 32-character tokens, and Remove deletes the folder.
- **Security.** Security headers on every response; each client is limited to 30 questions and 10 uploads a
  minute. `AGRI_FRAME_ANCESTORS` lists sites allowed to embed the app (used for ModelScope).
- **Design tokens.** Every colour, radius, shadow, type size and motion timing is defined once in
  `web/src/index.css`. `npm run check` in `web/` runs the type check, a raw-colour scan and a WCAG AA contrast check.
- **Front-end development:** `python dashboard.py --reload` and `npm run dev` in `web/`.
</details>

## 🚢 Deployment

| | Render | ModelScope Docker Studio |
|---|---|---|
| Config | `render.yaml` + `Dockerfile` | `Dockerfile.modelscope` (copied to the Studio as `Dockerfile`) |
| Machine | 512 MB RAM, Python 3.12 | 2 vCPU, 16 GB RAM, Python 3.10 |
| Answers | Cited answers only (`AGRI_LLM=off`) | Cited answers + SmolLM3-3B with the QLoRA adapter on CPU (`AGRI_LLM=local`) |
| Deploys | Automatically on every push to `main` | `scripts/push_to_modelscope.ps1`, then **Launch** ([guide](docs/deploy_modelscope.md)) |

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/MSRishab007/Intelligent-Agriculture-Information-System-Punjab)

The ModelScope Studio receives some large files as Git LFS pointers; the server then downloads the real database
dump and adapter weights from this repository's `main` branch, so keep `db/dump/punjab_agri_dump.sql` and
`models/pau_agri_smollm3_3b_qlora/` committed as normal files. The [deployment guide](docs/deploy_modelscope.md)
lists every problem we hit on the free tier and its fix.

## 📁 Repository map

```text
run.py                 multi-agent orchestrator (one-command entry point)
dashboard.py, server/  website back end (FastAPI): retrieval, Punjab data API, uploads, LLM streaming
web/                   website front end (React, Vite, Tailwind)
agents/                structured_api, document_rag, web_scraper, vernacular_ocr, ocr_vocabulary,
                       smart_router and query agents
db/                    schema, data dictionary, validation rules, SQL dump, restore script
data/                  raw sources and corpus manifest (SHA-256 per file)
eval/                  evaluation cases, references, scorers, metrics, adapter comparison, training scripts
models/                PAU QLoRA adapter for SmolLM3-3B
docs/                  agent cards, figures, deployment guide, Phase 3 report, poster, slides, manual
logs/                  automation log and run trajectories
tests/                 pytest suite
```

<details>
<summary>Phase 2 submission checklist map</summary>

| # | Required deliverable | Path in repository |
| :---: | :--- | :--- |
| **1** | Source-to-agent mapping | `docs/source_agent_map.csv` |
| **2** | Agent cards (1 per agent) | `docs/agents/structured_api_agent.md`, `document_rag_agent.md`, `web_scraper_agent.md`, `vernacular_ocr_agent.md`, `ocr_vocabulary_agent.md`, `smart_router_agent.md`, `query_agent.md` |
| **3** | Technical challenge and benchmark report | `docs/challenge.md` |
| **4** | Orchestration diagram and one-command entry point | `README.md` (Architecture) and `run.py` |
| **5** | Checked evaluation set and references (0% train overlap) | `eval/cases/` and `eval/reference/` |
| **6** | Evaluation and contamination verification scripts | `eval/run_eval.py`, `eval/scoring.py`, `eval/run_e2e.py`, `eval/provenance.py`, `eval/build_cases.py` |
| **7** | Standard Phase 2 metrics report | `eval/phase2_metrics.csv` |
| **8** | Automation log (1 row per input attempted) | `logs/automation_log.csv` |
| **9** | Database schema DDL, data dictionary, validation rules and dump | `db/schema.sql`, `db/dictionary.md`, `db/validation.sql`, `db/dump/punjab_agri_dump.sql` (the `.db` files are rebuilt by `python run.py`) |
| **10** | Base vs QLoRA adapter comparison on held-out set | `eval/adapter_comparison.csv` and `eval/train/train_qlora.py` |
| **11** | Full dataset and corpus manifest (with SHA-256 hashes) | `data/manifest.csv` |
</details>

## 👥 Team

| Member | Role |
|---|---|
| **Ashish Shetty** (2025H1030064P) | QLoRA training, document RAG agent, dashboard; the website's retrieval and streamed answer generation; adapter evaluation |
| **Manmay Maheshwari** (2025H1030049P) | Schema design, database architecture, OCR agents (Punjabi OCR and vocabulary); data validation, LGD mapping, DES and CGWB loaders, backup and restore |
| **S Rishab** (2025H1030066P) | Agentic AI workflow (router and orchestrator), structured API agent, web scraper, model evaluation; query agent, automation logging and tracing, evaluation scripts |

## 📅 Course submissions

| Phase | Date | Deliverables |
|---|---|---|
| Phase 1 | September 21 | [Progress log](logs/Progress_logs.md), [Phase 1 CSV](docs/Punjab-Phase-1-Submission.csv) |
| Phase 2 | October 22 | Multi-agent pipeline, evaluation set, metrics and database (checklist map above) |
| Phase 3 | November | [`docs/phase3/`](docs/phase3/): project report and user manual with FAQs (Word), conference poster and technical presentation (PowerPoint); public website and live demos |

## 🙏 Acknowledgements

Data from Punjab Agricultural University (Package of Practices, *Changi Kheti*, Farmer Portal), ICRISAT District
Level Database, Directorate of Economics and Statistics, Central Ground Water Board, India Meteorological
Department, Soil Health Card and Agmarknet. This is a student research project: figures come from the sources
listed above, are not official statistics, and nothing here replaces advice from your Krishi Vigyan Kendra or PAU.
