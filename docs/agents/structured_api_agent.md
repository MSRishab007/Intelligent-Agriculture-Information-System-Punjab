# Agent card: `structured_api_agent`

**Owner:** S Rishab · **Code:** `agents/structured_api_agent.py`, loaders in `agents/unified_store.py` · **Pipeline stage:** 1

## 1. Sources

| # | Source | Format | File in `data/` | Coverage |
|---|---|---|---|---|
| S1 | ICRISAT District Level Database, crops | XLSX | `area-production.xlsx` | 22 districts, 1997 to 2019; 11,546 records |
| S2 | ICRISAT District Level Database, groundwater | XLSX | `groundwater.xlsx` | 19 districts, 1996 to 2017; 1,054 records |
| S3 | DES crop production statistics (Ministry of Agriculture) | HTML table export | `des_apy_punjab_2020_2023.xls` | 23 districts, 2020-21 to 2022-23, 20 crops; 1,633 records |
| S4 | CGWB groundwater assessments (Ministry of Jal Shakti) | JSON with source links | `cgwb_punjab_groundwater.json` | stage of extraction 2023 to 2026; district well levels 2023; 50 records |
| S5 | Agmarknet daily mandi prices | OGD REST API, JSON | `agmarknet_punjab_daily.json` | 200 market rows, 19 districts; 600 records |
| S6 | Soil Health Card district summaries | JSON (India Data Portal CKAN) | `soil_health_card_punjab.json` | 12 districts, 2024-25 |

## 2. Responsibility, inputs and outputs

- Downloads the ICRISAT workbooks when they are missing, calls the Agmarknet OGD API and the India Data
  Portal CKAN endpoint, and caches every response in `data/`.
- Builds the relational registry `db/punjab_agricultural_data.db` (area-production, groundwater,
  warehouse, soil type, mandi prices, soil health).
- Normalises every value into `extracted_records` of `db/punjab_agri.db` with its canonical unit and LGD
  code: workbook cells as `file=…;sheet=…;row=…;column=…`, DES cells as
  `file=data/des_apy_punjab_2020_2023.xls;table=apyreport;row=…;column=…`, CGWB figures with the
  parliamentary reply or report they come from.
- DES crop years are stored under the first year (`2022` = 2022-23), the same convention as ICRISAT,
  so the website and the query agent join both series without a gap. Cotton is stored as area only
  because both sources report its output in bales.
- Mandi rows are stored only when market, date and all three prices are present.

**Input:** the files above, or the APIs when reachable. **Output:** rows in `extracted_records`,
the registry tables, and LangChain `Document` profiles for retrieval.

## 3. Models and tools

| Step | Tool | Decided by |
|---|---|---|
| Download and cache | `urllib` with an SSL context, dated JSON caches | Code |
| Workbook parsing | `openpyxl`, `pandas` (8 to 9 banner rows skipped) | Code |
| DES report parsing | `lxml.html` over the `apyreport` table (district cells span three rows) | Code |
| District names to LGD codes | `resolve_district()` with aliases (Tarntaran, Ropar (Rupnagar), Nawanshahr …) | Code |
| Units and ranges | canonical unit map; `validate_record()` range rules | Code |

No model is used: every decision in this agent is a fixed rule, which is why it reproduces the reference
values exactly.

## 4. Measured results

- Held-out evaluation (10 slices, 276 reference fields, independent openpyxl and json readers):
  precision 1.00, recall 1.00, F1 1.00; provenance 25 of 25 sampled rows.
- DES state totals reproduce the report: wheat 3,517,500 ha and 16,567,400 t in 2022-23
  (`tests/test_des_cgwb.py`).
- Sample queries Q01 to Q08 and Q15 to Q16 are answered from this agent's records and recomputed from
  the raw files by `eval/run_queries.py`.
