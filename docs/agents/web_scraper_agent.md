# Agent card: `web_scraper_agent`

**Owner:** S Rishab · **Code:** `agents/web_scraper_agent.py` · **Pipeline stage:** 3

## 1. Sources

| # | Source | Format | Output |
|---|---|---|---|
| S9 | IMD Agromet district forecasts, all 23 Punjab districts | HTML tables | 276 records (rainfall, maximum and minimum temperature, humidity) and 46 advisory chunks |
| S10 | PAU Farmer Portal (`farmerportal.pau.edu`) | HTML tables and advisories | 75 records and 6 chunks |
| – | Any URL given with `--url` or uploaded on the website | HTML or JSON | records and chunks |

## 2. Responsibility, inputs and outputs

- Fetches each page after checking robots.txt, waiting `AGRI_SCRAPE_DELAY` seconds between requests to
  one host, and saves the HTML in `data/html_snapshots/` so re-runs reuse it.
- Parses tables with a locator per cell, for example
  `url=https://farmerportal.pau.edu/#table=pau-fertilizer-table;row=1;col=8`.
- Maps Punjabi and English crop names to canonical names and district names to LGD codes, converts
  units (`qtl/acre` to `kg/ha`, `g/acre` to `kg/acre`) and quarantines implausible cells.

**Input:** a URL or a saved page. **Output:** rows in `extracted_records`, advisory text in `rag_chunks`.

## 3. Models and tools

| Step | Tool | Decided by |
|---|---|---|
| Fetching | `urllib`, robots.txt check, per-host delay, snapshot cache | Code |
| Known layouts (IMD, PAU portal) | BeautifulSoup table parsers | Code |
| Other tables | header-keyword mapper (prices, APY, weather, soil) | Code |
| Pages with no recognisable table | SmolLM3-3B + QLoRA (`SmartWebLLMExtractor`) | Model |

## 4. Measured results

- Held-out evaluation, 10 pages, 120 reference fields, checked with an independent BeautifulSoup parse:
  F1 1.00; provenance 25 of 25.
- Sample query Q11 (Ludhiana maximum temperature forecast) comes from this agent's records.
