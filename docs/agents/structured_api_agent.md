# Agent Card: `structured_api_agent`

## 1. Sources & Source Group Handled
- **Source Group**: `API / Structured Data` (Institutional Data Repositories & Bulk APIs)
I will now generate the Agent Card documentation for the `structured_api_agent`, modeling it exactly after your provided template while specifically highlighting the ICRISAT API integration.

* **Assigned Sources**:
1. **ICRISAT District Level Database (DLD) API (`[https://data.icrisat.org/dldAPI/unapportioned/district/](https://data.icrisat.org/dldAPI/unapportioned/district/)`)** — Status: `done`
* *Overview*: We are acquiring comprehensive historical agricultural data by directly hitting the live API of the ICRISAT website. This provides a much fuller, deeply granular dataset spanning from 1958 up to recent years, far exceeding what is available in standard static reports.
* *Dataset 1 (`Area production yield`)*: Extensive seasonal metrics (Kharif, Rabi, Summer, Total) for crop Area (ha), Production (tonnes), and Yield (kg/ha) across 28+ crop types.
* *Dataset 2 (`Ground-water`)*: District-wise irrigation capabilities, tracking shallow/deep tube wells and dug wells by depth and yield parameters.
* *Dataset 3 (`Warehouse`)*: Registered warehousing capacities split by Central (CWC), State (SWC), Cooperative, and Cold Storage.
* *Dataset 4 (`District-wise soil type details`)*: Granular JSON payloads defining Agro-Ecological Zones and soil composition percentages (e.g., INCEPTISOLS, VERTISOLS) per district.


2. **Agmarknet Mandi Prices API** — Status: `pending` (Scheduled for Phase 3 real-time price integration).



---

## 2. Responsibility, Inputs, and Expected Outputs

* **Responsibility**:
* Automates bulk HTTP GET extraction of deeply nested JSON payloads from institutional APIs, handling unapportioned district-level data for the state of Punjab.
* Flattens highly nested multi-level API responses, standardizes categorical headers into relational keys (`state_code`, `district_code`, `year`), normalizes missing data placeholders (e.g., `-1.0` or `.`), and stores the result in well-typed SQL tables.


* **Inputs**:
* Specific target district codes (e.g., `166, 167, 168, 169` for Punjab districts like Amritsar, Jalandhar, Ludhiana).
* Configurable boolean triggers (e.g., `all_districts=True`).


* **Expected Outputs**:
1. **Structured SQL Records (`punjab_agricultural_data.db`)**:
* Distinct, query-ready tables: `area_production`, `groundwater`, `warehouse`, and `soil_type`.
* Exact schema adherence: Enforces primary dimensional identifiers across all tables to allow seamless SQL `JOIN` operations across disparate datasets.
* Data coercions applied: All metric columns (yields, capacities, depths) strictly converted to SQL `REAL` or `INTEGER` types to support downstream agent math operations.


2. **Dynamic Mappings (`crop_map.json`)**:
* Auto-generated JSON dictionaries tracking dynamic schema changes (e.g., mapping newly introduced crops in the API to internal IDs).


3. **Error Handling & Logs**:
* Bypassed SSL/WAF blocks logged natively. Data anomalies (like text strings in expected numeric payload fields) are coerced to `NULL` to preserve mathematical integrity.





---

## 3. Models and Tools Used (with Justification)

| Component | Tool / Model Used | Justification |
| --- | --- | --- |
| **Robust HTTP Client** | `requests.Session` + `urllib3.util.retry.Retry` | Institutional servers (like ICRISAT) frequently drop connections or lack modern TLS 1.3 certificates, causing `ConnectionResetError(10054)`. Using an aggressive retry backoff adapter with full browser-emulation headers (`User-Agent`, `Accept`) and relaxed SSL verification bypasses strict WAFs and legacy firewalls. |
| **JSON Flattener & ETL** | `pandas` (`DataFrame` / `to_numeric`) | The ICRISAT bulk endpoint returns up to 24 separate sub-datasets in a single monolithic JSON payload. Pandas efficiently isolates the `subCategoryDataList`, matches arrays to `headers`, filters target states, and bulk-inserts to SQLite, replacing slow standard library iterations. |
| **Schema Standardizer** | Deterministic Python + RegEx (`re`) | Replaces spaces and special characters with underscores dynamically (`clean_sql_name()`). Standardizes the first 5 columns into standard relational keys (`state_code`, `state_name`, `district_code`, `district_name`, `year`) across completely different JSON schemas. |
| **Analytical Query Layer** | `gpt-4o` / `gemini-1.5-pro` (Text-to-SQL) | Utilized downstream by the main orchestrator agent to translate natural language questions ("What is the wheat yield trend in Amritsar?") into SQL queries executing against this cleanly structured database. |

### Explicit Separation of Fixed Code vs. Model Decisions (Block 3 Requirement)

* **Fixed Rules / Code**:
* API endpoint routing, payload parameterization (`?district-code=166`), and pagination/looping logic.
* Network error catching, retry logic, and SSL fallback configuration.
* The definition of SQL table schemas (`schema.sql`), enforcing `REAL` or `INTEGER` types, replacing empty API tokens (`-1.0`, `.`, `"NR"`) with strict SQL `NULL` values.


* **Model Decisions**:
* Semantic alignment if the API suddenly renames a column (e.g., from `RICE_KQ` to `PADDY_PROD`). The agent relies on an LLM mapping layer to match unknown API keys to the canonical schema.



---

## 4. Current Implementation Status & Known Limitations

* **Implementation Status**: `done` (Fully implemented in `agents/structured_api_agent.py`; verified by successfully polling the ICRISAT Unapportioned API for Punjab districts and generating the fully relational `db/punjab_agricultural_data.db` containing tens of thousands of historical rows).
* **Known Limitations**:
1. **Legacy Infrastructure Crashes**: High-volume, parallel requests to institutional APIs frequently trigger temporary IP bans or server-side memory limits. The current script relies on sequential fetching to avoid overwhelming the host.
2. **API Endpoint Volatility**: The script currently relies on the specific structural nesting of the `/dldAPI/unapportioned/district/` payload. If the backend architects change the JSON hierarchy, the parsing logic will require an update.
3. **Stale Historical Data**: While comprehensive, institutional API datasets like ICRISAT often have a 2-3 year publication lag. Real-time data (like current week mandi prices) must be supplemented by real-time web scrapers.



```eof

```