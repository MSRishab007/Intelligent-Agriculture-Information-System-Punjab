# Project Progress Log: Intelligent Agriculture Information System (Punjab)

**Course:** CS F/U 407: Artificial Intelligence

**State Allocated:** Punjab (India)

**Repository:** `[GitHub Link](https://github.com/MSRishab007/Intelligent-Agriculture-Information-System-Punjab)`

**Team Members & Roles:**

* **Source Lead:** Data discovery, URL verification, licensing, and manifest tracking.


* **Data Engineering Lead:** Schema design, database architecture, scraper scripts, and dynamic payload parsing.


* **Model Lead:** Agentic AI workflow, multi-modal layout OCR setup, Gurmukhi NLP pipeline, and fine-tuning strategy.


* **Evaluation Lead:** Benchmark setup, eval dataset creation, provenance validation, and error analysis.



---

## Initial Setup Phase: Team Allocation & Repository Initialization (Sept 7 – Sept 12)

### September 7

* **Team Formation & State Selection:** Assembled 3-member team and selected **Punjab** as the state focus.


* **State Allocation Register:** Reserved "Punjab" on the shared state allocation spreadsheet to confirm zero state collision.


* **Preliminary Alignment:** Brainstormed domain priorities for Punjab, focusing on staple grain procurement (Wheat/Paddy), mandi logistics, and stubble burning monitoring.



### September 8

* **Team Charter & Role Declaration:** Formalized role allocations across the team (Source Lead, Data Engineering Lead, Model Lead, Evaluation Lead).


* **Scope Definition:** Defined project boundaries to cover state-level depth across 8 mandated categories (Monitoring, Production, Storage, Logistics, Prices, Trade, Advisories, Registries) while explicitly excluding record-level private farmer data.



### September 9

* **Ethics & Compliance Verification:** Signed the course IP/NDA agreements covering responsible scraping, data use, and artifact IP policies.


* **GitHub Repository Setup:** Initialized private GitHub repository `TEAMID_PUNJAB_AGRICULTURE`.


* **Collaborator Access:** Added Course Instructor (`Dajyu-20188`) and TA (`aniketaw`) as repository collaborators as required by project guidelines.



### September 10

* **Directory Structure Setup:** Standardized the workspace layout:
```text
├── docs/
├── data/
│   ├── raw/
│   └── processed/
├── src/
│   ├── scrapers/
│   └── models/
├── manifest.csv
├── PROGRESS_LOG.md
└── README.md

```


* **Git Governance:** Created `.gitignore` rules preventing accidental commit of raw PDF binaries, database dumps, and API keys.



### September 11

* **Technical Stack Selection:** Decided on PostgreSQL/PostGIS for relational and spatial database storage, Docling/Surya for vision OCR, LLaMA/Qwen-based models for fine-tuning via QLoRA, and Playwright for dynamic web automation.


* **Initial Manifest Creation:** Created baseline `manifest.csv` tracking fields: `source_id`, `source_name`, `url`, `modality`, `license`, `collection_date`.

### September 12

* **Initial Setup Submission:** Finalized team registration, uploaded initial `README.md` and repo layout, and submitted the GitHub repository link to the course portal.



---

## Phase 1: Problem Framework, Source Discovery & Schema Design (Sept 13 – Sept 21)

### September 13

* **Statement of Purpose (SoP) Drafting:** Defined the system goal: Build an end-to-end state-level AI agent system to automatically ingest, parse, and query heterogeneous agricultural data for Punjab.
* **Problem Framework Mapping:** Mapped state-specific agricultural dynamics:
* High-frequency price and arrival fluctuations (Agmarknet, Anaaj Kharid).


* Seasonal environmental monitoring (PRSC stubble burning bulletins).


* Historical yield and land-use trends (ESO, ICRISAT DLD).





### September 14

* **Core Government Source Audit:** Source Lead began probing primary state government portals:
* Economic and Statistical Organisation (ESO) Punjab.


* Agmarknet Daily Price & Arrival portal.


* Punjab Agricultural University (PAU) Kisan Portal.




* **Modality Identification:** Flagged high prevalence of non-machine-readable scanned PDFs and dynamic ASPX forms.



### September 15

* **Technical URL Verification & Bot Probing:** Tested URL connectivity, scraping barriers, and robots.txt policies:
* Identified ASPX postback requirements on `agmarknet.gov.in`.
* Identified session authentication barriers on `anaajkharid.in`.
* Flagged multi-lingual content (Punjabi / Gurmukhi) on PAU advisory documents.





### September 16

* **Expanded Source Discovery:** Added specialized and secondary data repositories to ensure comprehensive spatial and temporal coverage:
* *ICRISAT District Level Database (DLD):* Decadal agricultural statistics.


* *India Data Portal Soil Health Card:* Village/District level soil nutrient deficiency data.


* *UPAg Dashboard (`dash.upag.gov.in`):* Macro-level time series data.


* *AgriStack (`agristack.gov.in`):* Structural policy and registry frameworks.


* *PRSC PDF Bulletins (`prsc.punjab.gov.in`):* Wheat Remote Sensing 2025–26 reports.


* *Punjab GIS Portal (`punjabgis.punjab.gov.in`):* Spatial land use maps.





### September 17

* **Database Schema Taxonomy Design:** Data Engineering Lead designed target schema entities and variable extraction targets:
* `District` (`district_id`, `district_name`, `boundary_geom`)
* `Production` (`year`, `crop_name`, `area_ha`, `production_mt`, `yield_kg_ha`)
* `MandiPrices` (`date`, `mandi_id`, `commodity`, `min_price`, `max_price`, `modal_price`, `arrivals_mt`)
* `Advisory` (`advisory_id`, `date`, `crop`, `recommended_variety`, `pest_warning`, `language`)
* `Provenance` (`record_id`, `source_url`, `pdf_page_no`, `extraction_timestamp`)





### September 18

* **Excel Source Inventory Population:** Source Lead and Data Engineering Lead populated the Phase 1 Excel matrix with direct, specific URLs, modalities, language tags, variables extracted, and AI limitations:
* Documented layout OCR requirements for nested tables in ESO Statistical Abstracts.


* Highlighted multi-modal image parsing challenges for PRSC satellite bulletins.


* Noted Punjabi translation dependencies for PAU advisory manuals.





### September 19

* **Manifest & Licensing Audit:** Verified open government licenses (OGL-India) for official state portals. Cataloged non-academic terms and fallback usage policies for academic compliance.


* **AI Pipeline Architecture Mapping:** Model Lead drafted the agentic retrieval architecture:
* OCR Agent (Docling) $\rightarrow$ Language Adapter (Indic-LLaMA/Gurmukhi) $\rightarrow$ Structured JSON Extractor $\rightarrow$ PostgreSQL/PostGIS Ingestion Engine.





### September 20

* **Phase 1 Presentation Deck Creation:** Assembled slide deck covering:
1. Statement of Purpose & Punjab Agricultural Context.
2. System Architecture & 8-Category Coverage Matrix.
3. Source Inventory, Data Modalities & Extraction Challenges.
4. Target Database Schema & Provenance Design.




* **Internal Review:** Conducted dry-run presentation and verified all hyperlinks in the Excel inventory.

### September 21

* **Phase 1 Deliverables Code Freeze & Submission:**
* Updated and committed `PROGRESS_LOG.md` to GitHub.


* Uploaded final `Punjab_Agriculture_Source_Inventory.xlsx` to the submission portal.


* Submitted presentation deck and GitHub repository link for Phase 1 Evaluation (Sept 21–25 evaluation window).