# Agent Card: `web_scraper_agent`

## 1. Sources & Source Group Handled
- **Source Group**: `Web` (Dynamic & Static HTML Portals, Live Web Articles, and JSON APIs)
- **Assigned Sources**:
  1. **PAU Farmer Portal (`https://farmerportal.pau.edu/`)** — Status: `ongoing`
     - *Section 1 (`#pau-farmer-table`)*: Seasonal crop variety recommendations, seed rates (`kg/acre`), and potential yields (`qtl/acre` $\rightarrow$ `kg/ha`).
     - *Section 2 (`#pau-fertilizer-table`)*: Soil-fertility-based nutrient & fertilizer schedules (`FERTILIZER_N`, `FERTILIZER_P2O5`, `FERTILIZER_K2O`, `UREA_DOSE`, `DAP_DOSE`, `SSP_DOSE`, `MOP_DOSE`, `ZINC_SULPHATE_DOSE` in `kg/acre`).
     - *Section 3 (`#pau-protection-table`)*: Weedicide & plant protection chemical dosages (`PESTICIDE_DOSE` converted from `g/acre` $\rightarrow$ `kg/acre` and `SPRAY_WATER_VOLUME`).
     - *Section 4 (`#farmer-advisories`)*: Weekly bilingual (Punjabi Gurmukhi + English) farmer advisory bulletins.
  2. **IMD Agro-Met Punjab District Advisory Portals (`https://imdagrimet.gov.in/Services/DistrictBulletin.php?state=Punjab`)** — Status: `done`
     - Automatically iterates across **all 23 districts of Punjab** (`Amritsar` LGD=27 through `Malerkotla` LGD=754), extracting 5-day district weather forecast tables (`RAINFALL_FORECAST` in `mm`, `TEMP_MAX_FORECAST` in `celsius`, `TEMP_MIN_FORECAST` in `celsius`, `RELATIVE_HUMIDITY_MAX` in `percent`) and district-specific crop-stage advisories.
  3. **Arbitrary Agricultural Web URLs & Portals (`--url` / `--input <url>`)** — Status: `done`
     - Handles any live HTML page, KVK bulletin, Mandi price table, or JSON endpoint via the 3-tier hybrid DOM + `SmartWebLLMExtractor` (`HuggingFaceTB/SmolLM3-3B` + QLoRA) pipeline.
  4. **Punjab GIS Agriculture Portal (`https://punjabgis.punjab.gov.in`)** — Status: `pending` (Declared pending for Phase 3 geospatial WMS layer integration).

---

## 2. Responsibility, Inputs, and Expected Outputs
- **Responsibility**:
  - Automates HTTP/DOM extraction of tabular agronomic schedules, 23-district weather forecasts, and unstructured textual advisories from both known Punjab web portals and arbitrary user-supplied URLs.
  - Uses a **3-Tier Hybrid Extraction Engine**:
    - *Tier 1*: Fast-path deterministic parsers for PAU Farmer Portal and 23-district IMD weather matrices.
    - *Tier 2*: Universal header/prose heuristic mapper for Mandi prices, APY tables, and soil/weather metrics.
    - *Tier 3*: `SmartWebLLMExtractor` (`HuggingFaceTB/SmolLM3-3B` + QLoRA) for unknown table schemas and unstructured web articles.
  - Normalizes bilingual crop names (`ਕਣਕ` $\rightarrow$ `Wheat`, `ਝੋਨਾ` $\rightarrow$ `Rice (Paddy)`), resolves district names to official Punjab LGD codes, converts raw units to canonical schema units, and writes outputs to **`db/web_scraper.db`** and **`db/punjab_agri.db`**.
- **Inputs**:
  - Any live URL (`http://` or `https://`), local `.html`/`.json` snapshot path, or batch trigger `scrape_all_imd_punjab_districts()`.
- **Expected Outputs**:
  1. **Structured SQL Records (`extracted_records` in `db/web_scraper.db` & `db/punjab_agri.db`)**:
     - `source_type = 'Web'`, `agent = 'web_scraper_agent'`
     - Exact DOM/LLM provenance in `source_locator` (e.g., `url=https://farmerportal.pau.edu/#table=pau-fertilizer-table;row=1;col=8`).
     - Normalized `crop`, `location_lgd` (`3` for Punjab State or `27`–`754` for districts), `period`, `variable`, `raw_value`, `raw_unit`, `value`, `unit`, and `is_missing` (`0` or `1`).
  2. **Cross-Agent RAG Knowledge Chunks (`rag_chunks` in `db/web_scraper.db` & `db/punjab_agri.db` + ChromaDB)**:
     - Scraped weekly farmer advisories, 23-district agromet advisories, and article paragraphs (`<p>`, `<li>`, `<article>`) are indexed for multi-DB retrieval.
  3. **Quarantined Error Log (`quarantined_records`)**:
     - Malformed or implausible numeric cells (e.g., negative seed rate `-25.0 kg/acre`) are isolated with their exact DOM locator without halting execution.

---

## 3. Models and Tools Used (with Justification)

| Component | Tool / Model Used | Justification |
| :--- | :--- | :--- |
| **Universal Web Fetcher & Fault-Tolerant Loader** | `fetch_web_portal_html` (`urllib` + SSL Tolerance + Offline HTML Snapshot Fallback) | Government and university portals frequently experience downtime, expired SSL certificates, or JS-rendered shells. Live HTTP GET (`timeout=8s`) with automatic caching (`data/html_snapshots/`) guarantees 100% live reliability and handles **Block 4 Fault Injection** (`M11`). |
| **Full-DOM HTML & JSON-LD Parser** | `extract_html_dom_tables_and_advisories` (`SmartHTMLDOMParser`) | Extracts `<table>` structures, `<p>`, `<li>`, `<dd>`, `<article>`, headings, and `application/json` blocks while stripping `<script>`, `<style>`, `<nav>`, and `<footer>` noise. |
| **Smart LLM Web Extractor** | `SmartWebLLMExtractor` (`HuggingFaceTB/SmolLM3-3B` + PAU-QLoRA Adapter) | Loaded offline (`local_files_only=True`) with `/no_think` mode to extract structured JSON records and page summaries from arbitrary URLs and unmapped HTML tables. |
| **Rule-Based Normalizer & Validator** | `normalize_web_unit_and_value` + `@dataclass WebExtractedRecord` | Enforces the Phase 2 **Field Match Rule**: maps all 23 Punjab districts to LGD codes, converts `qtl/acre` $\rightarrow$ `kg/ha` ($\times 247.105$) and `g/acre` $\rightarrow$ `kg/acre` ($\times 0.001$), and enforces the 11 allowed SQLite units (`M14–M16`). |

### Explicit Separation of Fixed Code vs. Model Decisions (Block 3 Requirement)
- **Fixed Rules / Code**:
  - 23-district URL generation (`urllib.parse.quote`) for automatic state-wide IMD scraping.
  - Network error catching, SSL bypass for government domains, and automatic fallback to `data/html_snapshots/`.
  - Unit conversion math (`24.4 qtl/acre` $\rightarrow$ `6029.36 kg/ha`; `60 g/acre` $\rightarrow$ `0.06 kg/acre`), LGD code lookup, missing token coding (`"-"`, `"NR"` $\rightarrow$ `is_missing=1, unit='MISSING'`), and negative value quarantine.
- **Model Decisions (`SmolLM3-3B` + QLoRA)**:
  - Extracting quantitative facts (`crop`, `variable`, `raw_value`, `raw_unit`) and page summaries from arbitrary/unseen webpage layouts where deterministic table headers are absent.

---

## 4. Current Implementation Status & Known Limitations
- **Implementation Status**: `done` (Fully implemented in `agents/web_scraper_agent.py`; stores dedicated outputs in `db/web_scraper.db` and syncs to `db/punjab_agri.db`).
- **Known Limitations**:
  1. **Interactive CAPTCHA / Login Walls**: Portals requiring human CAPTCHA solving cannot be fetched via stateless HTTP GET requests and rely on cached snapshots.
  2. **Client-Side SPA Rendering**: Pure client-side React/Angular SPAs that return empty `<body>` tags without server-side HTML require pre-rendered snapshots.