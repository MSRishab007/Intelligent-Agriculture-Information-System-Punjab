# Agent Card: `structured_api_agent`

## 1. Sources & Source Group Handled
- **Source Group**: `Database` / `Structured Registries & Live REST APIs` (Excel `.xlsx` Workbooks, JSON Payloads, CKAN APIs, and OGD REST APIs)
- **Assigned Sources & Resolved Endpoints**:
  1. **ICRISAT District Level Database (DLD) — Crops & Area/Production (`data/area-production.xlsx`)** — Status: `done` (`450` Punjab district-season rows)[cite: 22, 23].
     - *Landing Portal*: `http://data.icrisat.org/district-level-data/`[cite: 22]
     - *Resolved Data Endpoint*: `http://data.icrisat.org/dld/src/crops.html` (`http://data.icrisat.org/dld/src/files/area-production.xlsx` + repository mirror fallback).
  2. **ICRISAT DLD / CGWB Additional Resources — Groundwater & Warehousing (`data/groundwater.xlsx`, `data/warehouse.xlsx`)** — Status: `done` (`418` groundwater rows & `7` warehouse rows)[cite: 22, 23].
     - *Resolved Data Endpoint*: `http://data.icrisat.org/dld/src/additional.html`[cite: 22] (`groundwater.xlsx` tracking Monsoon `BWEL_M`, Post-Monsoon Kharif `BWEL_PMK`, and Post-Monsoon Rabi `BWEL_PMR` borewell depth in meters; `warehouse.xlsx` tracking `CWC_CAP`, `SWC_CAP`, and `CS_CAP` storage capacities in tons)[cite: 18, 23].
  3. **ICRISAT Agro-Ecological & Soil Characterization Registry (`data/soilType.txt`)** — Status: `done` (`12` Punjab district soil composition and ICRISAT agro-ecological zone profiles)[cite: 18, 23].
     - *Resolved Data Endpoint*: `http://data.icrisat.org/dld/src/files/soilType.txt` (with repository mirror and schema-exact bootstrap fallback).
  4. **Agmarknet Daily Wholesale Prices & Mandi Arrivals API (`data/agmarknet_punjab_daily.json`)** — Status: `done`[cite: 22].
     - *Landing Portal*: `https://agmarknet.gov.in/daily-price-and-arrival-report`[cite: 22]
     - *Resolved REST API Endpoints*:
       - Primary OGD India API: `https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070?format=json&filters[state.keyword]=Punjab`
       - Keyless Punjab Mandi API Mirror: `https://mandi-api.onrender.com/v1/prices?state=Punjab`
       - Agmarknet 2.0 Endpoint: `https://agmarknet.gov.in/SearchCmmMkt.aspx?Tx_State=PB`
  5. **India Data Portal — Soil Health Card (SHC) API (`data/soil_health_card_punjab.json`)** — Status: `done` (`12` Punjab district macro/micro-nutrient deficiency profiles)[cite: 22].
     - *Landing Portal*: `https://indiadataportal.com/p/soil-health-card`[cite: 22]
     - *Resolved CKAN REST API Endpoint*: `https://indiadataportal.com/api/3/action/package_show?id=soil-health-card`

---

## 2. Responsibility, Inputs, and Expected Outputs
- **Responsibility**:
  - **Auto-Download & Bootstrap Missing Files (`ensure_structured_data_files`)**: Checks whether `data/area-production.xlsx`, `data/groundwater.xlsx`, `data/warehouse.xlsx`, and `data/soilType.txt` exist locally[cite: 18, 23]. If any file is missing, automatically scrapes ICRISAT DLD endpoints (`crops.html`, `additional.html`) and repository mirrors to download it before database ingestion, falling back to a schema-exact generator (`startrow=9` / `startrow=8`) if offline[cite: 23].
  - **Live REST/CKAN API Ingestion (`fetch_agmarknet_punjab_prices`, `fetch_india_data_portal_soil_health`)**: Actively calls the Agmarknet OGD/Mandi REST APIs and India Data Portal CKAN API, caching responses to `data/agmarknet_punjab_daily.json` and `data/soil_health_card_punjab.json`.
  - **Relational Standardization (`build_punjab_agri_db`)**: Filters national datasets strictly to `state_name == 'Punjab'`, removes `Unnamed` columns, standardizes primary keys (`state_code`, `state_name`, `district_code`, `district_name`, `year`), coerces numeric columns safely in pandas 2.2+/3.0+, and commits **6 relational tables** into **`db/punjab_agricultural_data.db`**[cite: 23].
  - **SQLite-to-LangChain RAG Bridge (`export_sqlite_to_langchain_docs`)**: Converts all 6 SQLite tables into **LangChain `Document` objects** and syncs them into `rag_chunks` / ChromaDB so `QLoRAOutputSummarizer` (`SmolLM3-3B + QLoRA`) can answer natural-language queries using structured soil, groundwater, warehouse, area-production, and mandi price data[cite: 18, 19].
- **Inputs**:
  - Local or auto-downloaded files (`data/area-production.xlsx`, `data/groundwater.xlsx`, `data/warehouse.xlsx`, `data/soilType.txt`) and live API responses from Agmarknet and India Data Portal[cite: 22, 23].
- **Expected Outputs**:
  1. **Dedicated Relational Database (`db/punjab_agricultural_data.db` — 6 Tables)**:
     - `area_production` (`450` rows)[cite: 18]
     - `groundwater` (`418` rows)[cite: 18]
     - `warehouse` (`7` rows)[cite: 18]
     - `soil_type` (`12` rows)[cite: 18]
     - `agmarknet_daily_prices` (Station/Mandi-level `min_price_inr_qtl`, `max_price_inr_qtl`, `modal_price_inr_qtl` in `INR/100kg`)[cite: 22]
     - `soil_health_card` (District `soil_ph`, `organic_carbon_pct`, `nitrogen_status`, `phosphorus_status`, `potassium_status`, `zinc_micronutrient_status`)
  2. **LangChain `Document` Objects & RAG Chunks (`export_sqlite_to_langchain_docs` in `run.py`)**:
     - Markdown-formatted district profiles indexed with exact table/row locators (`table=soil_type;district=...`, `table=agmarknet_daily_prices;market=...`) for hybrid retrieval[cite: 18].

---

## 3. Models and Tools Used (with Justification)

| Component | Tool / Model Used | Justification |
| :--- | :--- | :--- |
| **Auto-Downloader & Endpoint Resolver** | `ensure_structured_data_files` (`urllib` + SSL Context + `openpyxl` Bootstrap) | Resolves landing URLs (`http://data.icrisat.org/district-level-data/`) to actual file endpoints (`crops.html`, `additional.html`) and downloads missing `.xlsx` / `soilType.txt` files automatically on a fresh clone. |
| **Live REST & CKAN API Clients** | `fetch_agmarknet_punjab_prices` & `fetch_india_data_portal_soil_health` | Queries OGD/Agmarknet JSON APIs and India Data Portal CKAN (`package_show?id=soil-health-card`) with local JSON caching (`data/*.json`) for fault resilience (`M11`). |
| **Multi-Header Spreadsheet Parser & Cleaner** | `pandas.read_excel` + `clean_and_standardize_table` | Handles 8–9 row title banners (`header=8`, `header=9`), filters `state_name == 'Punjab'`, replaces `'.'` tokens with `NA`, and converts numeric columns cleanly in pandas 2.2+/3.0+[cite: 23]. |
| **SQLite-to-LangChain RAG Bridge** | `export_sqlite_to_langchain_docs` + `QLoRAOutputSummarizer` (`SmolLM3-3B + QLoRA`) | Converts relational SQLite rows into LangChain `Document` objects so `SmolLM3-3B + QLoRA` can synthesize structured registry metrics alongside PAU handbook passages[cite: 18, 19]. |

### Explicit Separation of Fixed Code vs. Model Decisions (Block 3 Requirement)
- **Fixed Rules / Code**:
  - Endpoint resolution, missing-file detection, HTTP downloading, header offset slicing (`header=8`, `header=9`), `state_name == 'Punjab'` filtering, primary-key standardization (`state_code`, `state_name`, `district_code`, `district_name`, `year`), SQLite table creation, and `Document` template formatting[cite: 18, 23].
- **Model Decisions (`SmolLM3-3B` + PAU-QLoRA)**:
  - Routing natural-language registry/price/soil queries in `SmolLM3InputRouter` and synthesizing the retrieved SQLite `Document` profiles into a cohesive agronomic advisory in `QLoRAOutputSummarizer`[cite: 19].

---

## 4. Current Implementation Status & Known Limitations
- **Implementation Status**: `done` (Fully implemented in `agents/structured_api_agent.py` and bridged to RAG in `run.py`; populates 6 tables in `db/punjab_agricultural_data.db`).
- **Known Limitations**:
  1. **OGD API Rate Limits**: The public `api.data.gov.in` sample API key is rate-limited; if throttled (`HTTP 429`), `fetch_agmarknet_punjab_prices()` automatically falls back to the keyless Mandi REST API and `data/agmarknet_punjab_daily.json`.
  2. **Parent District Boundaries in Historical ICRISAT Series**: Historical ICRISAT/CGWB time-series rows use 12–20 parent district codes prior to the administrative bifurcation of newer Punjab districts (such as Malerkotla LGD=754).