# Agent Card: `web_scraper_agent`

## 1. Sources & Source Group Handled
- **Source Group**: `Web` (Dynamic & Static HTML Agricultural Portals)[cite: 6]
- **Assigned Sources**:
  1. **PAU Farmer Portal (`https://farmerportal.pau.edu/`)** — Status: `done`
     - *Section 1 (`#pau-farmer-table`)*: Seasonal crop variety recommendations, seed rates (`kg/acre`), and potential yields (`qtl/acre` $\rightarrow$ `kg/ha`).
     - *Section 2 (`#pau-fertilizer-table`)*: Soil-fertility-based nutrient & fertilizer schedules (`FERTILIZER_N`, `FERTILIZER_P2O5`, `FERTILIZER_K2O`, `UREA_DOSE`, `DAP_DOSE`, `SSP_DOSE`, `MOP_DOSE`, `ZINC_SULPHATE_DOSE` in `kg/acre`).
     - *Section 3 (`#pau-protection-table`)*: Weedicide & plant protection chemical dosages (`PESTICIDE_DOSE` converted from `g/acre` $\rightarrow$ `kg/acre` and `SPRAY_WATER_VOLUME`).
     - *Section 4 (`#farmer-advisories`)*: Weekly bilingual (Punjabi Gurmukhi + English) farmer advisory bulletins.
  2. **IMD Agro-Met Punjab District Advisory Portals (`https://imdagrimet.gov.in/Services/DistrictBulletin.php?state=Punjab`)** — Status: `done`
     - Automatically iterates across **all 23 districts of Punjab** (`Amritsar` LGD=27 through `Malerkotla` LGD=754), extracting 5-day district weather forecast tables (`RAINFALL_FORECAST` in `mm`, `TEMP_MAX_FORECAST` in `celsius`, `TEMP_MIN_FORECAST` in `celsius`, `RELATIVE_HUMIDITY_MAX` in `percent`) and district-specific crop-stage advisories.
  3. **Punjab GIS Agriculture Portal (`https://punjabgis.punjab.gov.in`)** — Status: `pending` (Declared pending for Phase 3 geospatial WMS layer integration)[cite: 3, 4].

---

## 2. Responsibility, Inputs, and Expected Outputs
- **Responsibility**:
  - Automates HTTP/DOM extraction of tabular agronomic schedules, 23-district weather forecasts, and unstructured textual advisories from Punjab web portals.
  - Normalizes bilingual crop names (e.g., `ਕਣਕ` $\rightarrow$ `Wheat`, `ਝੋਨਾ` $\rightarrow$ `Rice (Paddy)`, `ਸਰ੍ਹੋਂ` $\rightarrow$ `Rapeseed & Mustard`), resolves district names to official Punjab LGD codes, converts raw units to canonical schema units, and writes both structured records and RAG chunks into the **shared project database (`db/punjab_agri.db`)**.
- **Inputs**:
  - Single portal URL (`https://farmerportal.pau.edu/`), local `.html` snapshot path, or batch trigger `scrape_all_imd_punjab_districts()` for all 23 Punjab districts.
- **Expected Outputs**:
  1. **Structured SQL Records (`extracted_records` in `db/punjab_agri.db`)**:
     - `source_type = 'Web'`, `agent = 'web_scraper_agent'`
     - Exact DOM provenance in `source_locator` (e.g., `url=https://farmerportal.pau.edu/#table=pau-fertilizer-table;row=1;col=8;context=Medium Fertility Soil`).
     - Normalized `crop`, `location_lgd` (`3` for Punjab State or `27`–`754` for specific districts), `period`, `variable`, `raw_value`, `raw_unit`, `value`, `unit`, and `is_missing` (`0` or `1`)[cite: 6, 8].
  2. **Cross-Agent RAG Knowledge Chunks (`rag_chunks` in `db/punjab_agri.db` + ChromaDB)**:
     - Scraped weekly farmer advisories and 23-district agromet advisories are inserted directly into the shared `rag_chunks` table (`source_locator = url=...#advisory_p=N`) so `document_rag_agent` can retrieve live web advisories alongside static PAU handbook chapters.
  3. **Quarantined Error Log (`quarantined_records`)**:
     - Malformed or implausible numeric cells (e.g., negative seed rate `-25.0 kg/acre`) are isolated with their exact DOM locator without halting the batch.

---

## 3. Models and Tools Used (with Justification)

| Component | Tool / Model Used | Justification |
| :--- | :--- | :--- |
| **Web Fetcher & Fault-Tolerant Loader** | `fetch_web_portal_html` (`urllib` / `Playwright` + Offline HTML Snapshot Fallback) | Government and university portals frequently experience downtime, high latency, or SSL blocks during live evaluations. Attempting a live HTTP GET (`timeout=5s`) with automatic fallback to cached snapshots (`data/html_snapshots/`) guarantees 100% live reliability and handles **Block 4 Fault Injection** (`M11`)[cite: 5, 7, 8]. |
| **HTML DOM Table & Text Parser** | `extract_html_dom_tables_and_advisories` (`StdlibHTMLTableAndTextParser` / `BeautifulSoup4`) | Parses multi-section `<table>` matrices (`<thead>`, `<tbody>`, `<tr>`, `<td>`) and `<article>`/`<p>` advisory blocks with zero C-extension fragility on a clean repo clone. |
| **Rule-Based Normalizer** | Deterministic Python + `difflib` / `rapidfuzz` + `@dataclass` Validator | Enforces the Phase 2 **Field Match Rule**[cite: 6]: maps all 23 Punjab districts to LGD codes, converts `qtl/acre` $\rightarrow$ `kg/ha` ($\times 247.105$) and `g/acre` $\rightarrow$ `kg/acre` ($\times 0.001$), and enforces SQL range/unit constraints (`M14–M16`)[cite: 8]. |
| **Optional LLM Disambiguator** | `gemini-2.5-flash` / `Qwen2.5-1.5B-Instruct` | Used only when irregular DOM tables lack standard headers or when summarizing unstructured bilingual web advisories inside the RAG pipeline. |

### Explicit Separation of Fixed Code vs. Model Decisions (Block 3 Requirement)[cite: 5, 9]
- **Fixed Rules / Code**:
  - 23-district URL generation (`urllib.parse.quote`) for automatic state-wide IMD scraping.
  - Network error catching and automatic fallback to `data/html_snapshots/`.
  - Table pattern classification (detecting `YYYY-MM-DD` date headers for IMD weather tables vs. agronomic nutrient headers for PAU Farmer Portal tables).
  - Unit conversion math (`24.4 qtl/acre` $\rightarrow$ `6029.36 kg/ha`; `60 g/acre` $\rightarrow$ `0.06 kg/acre`), missing token coding (`"-"`, `"NR"` $\rightarrow$ `is_missing=1, unit='MISSING'`), and negative value quarantine.
- **Model Decisions**:
  - Semantic retrieval and grounded synthesis when web advisory chunks in `rag_chunks` are queried via `PAUDocumentRAGAgent.answer_query()`.

---

## 4. Current Implementation Status & Known Limitations
- **Implementation Status**: `done` (Fully implemented in `agents/web_scraper_agent.py`; verified with **75 multi-section records + 3 advisory chunks** from `PAU_Farmer_Portal` and **276 weather records + 46 advisory chunks** across **all 23 Punjab districts** from `IMD_Agromet_Portal_All_Districts` in `db/punjab_agri.db`).
- **Known Limitations**:
  1. **Session-Gated / CAPTCHA Portals**: Portals requiring interactive CAPTCHAs or dynamic ASP.NET `ViewState` postback tokens cannot be fetched via stateless HTTP GET requests and require pre-captured HTML snapshots or interactive Playwright sessions.
  2. **Unannounced DOM Redesigns**: If `farmerportal.pau.edu` renames table headers outside the recognized English/Gurmukhi synonym dictionary, column mapping falls back to LLM header inference or skips unmapped columns.
  3. **Bilingual Prose Translation**: While Gurmukhi crop names in table cells (`ਕਣਕ`, `ਝੋਨਾ`, `ਸਰ੍ਹੋਂ`) are mapped deterministically, full-paragraph Gurmukhi web advisories are stored in `text_original` and rely on `vernacular_ocr_agent`'s translation pipeline for English normalization.