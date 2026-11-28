# Agent card: `query_agent`

**Owner:** S Rishab · **Code:** `agents/query_agent.py`, CLI `query.py`, website route `/api/query`

## 1. Scope

Natural-language questions over the unified store `db/punjab_agri.db`: crop area, production and yield
(ICRISAT to 2019, DES 2020-21 to 2022-23, PAU district tables 2023-24 and 2024-25), groundwater depth,
mandi prices, MSP, IMD forecasts and per-acre doses from the Punjabi bulletin.

## 2. Responsibility, inputs and outputs

- Classifies a question into one of four intents: **rank** (which district is highest or lowest),
  **trend** (how a value changed between two years), **lookup** (one value) and **provenance** (where a
  number comes from).
- Runs one SQL query, collapses duplicates and answers with numbered citations to the stored locators.
- For provenance questions, re-opens the cited workbook cell or PDF page with an independent reader
  (`eval/provenance.py`) and reports whether the stored value is still there.
- Advice questions (how to, ways to, when to, which variety …) are passed to passage retrieval, where
  the website writes a streamed answer from the retrieved passages.

**Input:** a question. **Output:** an answer, its citations, the SQL it ran and a trace.

## 3. Models and tools

| Step | Tool | Decided by |
|---|---|---|
| Intent, crop, district, measure and year | regular expressions and name tables | Code |
| Answer | SQLite query on `extracted_records` | Code |
| Source check | `eval/provenance.py` (openpyxl, PyMuPDF) | Code |

No model is used, so every answer is reproducible and fast (0.1 to 0.6 s on the website).

## 4. Measured results

- 16 of 16 sample questions correct (`eval/run_queries.py`): 5 spatial, 3 temporal, 2 aggregate,
  4 lookups, 2 provenance. Expected values are recomputed from the raw files without the database.
