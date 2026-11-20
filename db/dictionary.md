# Data dictionary: `db/punjab_agri.db`

Schema: `db/schema.sql`. Validation rules: `db/validation.sql`. Dump: `db/dump/punjab_agri_dump.sql`
(`python db/make_dump.py` rewrites it; `sqlite3 new.db < db/dump/punjab_agri_dump.sql` restores it).

## Tables and relationships

| Table | One row is | Key | Relationship |
| :--- | :--- | :--- | :--- |
| `lgd_locations` | Punjab or one of its 23 districts | `lgd_code` | parent of `extracted_records.location_lgd` |
| `extracted_records` | one extracted fact | `record_id`; natural key `(source, source_locator, crop, location_lgd, period, variable)` | `location_lgd` -> `lgd_locations.lgd_code` |
| `rag_chunks` | one text passage for retrieval | `chunk_id`; natural key `(source, source_locator)` | shares `source`, `agent`, `run_id` with records from the same run |

## `extracted_records`

| Column | Type | Meaning | Rule |
| :--- | :--- | :--- | :--- |
| `source` | text | Source name, e.g. `PAU_PoP_Rabi_2025_26`, `ICRISAT_DLD_Crops` | mandatory |
| `source_type` | text | Source group | one of `Database`, `Document`, `Web`, `OCR_Document` |
| `agent` | text | Agent that wrote the row | mandatory |
| `run_id` | text | Run that wrote the row | mandatory |
| `source_locator` | text | Where the value is in the source (formats below) | mandatory |
| `crop` | text | Canonical crop name, or `ALL_CROPS` for weather and groundwater | mandatory |
| `variety_or_context` | text | Variety, market, soil class or the matched phrase | optional |
| `location_lgd` | integer | LGD code: 3 for Punjab, district code otherwise | must exist in `lgd_locations` |
| `location_name` | text | Canonical name for the code | mandatory |
| `period` | text | `YYYY`, `YYYY-YY` or `YYYY-MM-DD` | must match one of the three forms |
| `variable` | text | What is measured (list below) | mandatory |
| `raw_value`, `raw_unit` | text | Value and unit exactly as in the source | kept for trace-back |
| `value` | real | Value in the canonical unit | `NULL` only when `is_missing = 1` |
| `unit` | text | Canonical unit | allowed list below; `MISSING` when coded missing |
| `is_missing` | integer | 1 when the source prints a dash or blank for this cell | 0 or 1 |

### Locator formats

| Source group | Format | Example |
| :--- | :--- | :--- |
| Database (workbook) | `file=<path>;sheet=<name>;row=<Excel row>;column=<header>[#n]` | `file=data/area-production.xlsx;sheet=all crops-season wise;row=5915;column=RICE_TQ` |
| Database (API cache) | `file=<path>;record=<index>;field=<name>` | `file=data/agmarknet_punjab_daily.json;record=163;field=modal_price_inr_qtl` |
| Document | `pdf_page=<n>;book_page=<n>;...` | `pdf_page=9;book_page=1;section=Improved_Varieties;variety=PBW 872` |
| Web | `url=<url>#table=<id>;row=<n>;col=<n>` | `url=https://...district=Amritsar...#table=imd-weather-forecast-amritsar;row=1;col=2` |
| OCR_Document | `file=<pdf>;page=<n>;char=<offset in recognised text>` | `file=3_p.pdf;page=29;char=2441` |

`#2` after a column name means the second column with that header (the ICRISAT workbook repeats
`BRLY_TA` and `BRLY_TQ`; the second pair is the true total).

### Units and conversions

| Canonical unit | Used for | Plausible range | Conversion applied |
| :--- | :--- | :--- | :--- |
| `kg/ha` | yield | 0 to 150,000 | 1 quintal/acre = 247.105 kg/ha |
| `ha` | area | 0 to 5,000,000 | ICRISAT "1000 ha" x 1000 |
| `tonnes` | production | 0 to 30,000,000 | ICRISAT "1000 tons" x 1000 |
| `INR/100kg` | MSP and mandi prices | 1 to 100,000 | 1 quintal = 100 kg, no change |
| `kg/acre` | seed rate, fertilizer dose | 0 to 5,000 | none |
| `celsius`, `mm`, `percent` | forecast temperature, rainfall, humidity | -10 to 55, 0 to 1000, 0 to 100 | none |
| `m` | groundwater depth below ground level | 0 to 300 | none |
| `pH`, `g/kg` | soil reaction, organic carbon | 3 to 11, 0 to 100 | none |

### Variables

`AREA`, `PRODUCTION`, `YIELD`, `VARIETY_POTENTIAL_YIELD`, `MSP_PRICE`, `MANDI_MODAL_PRICE`,
`MANDI_MIN_PRICE`, `MANDI_MAX_PRICE`, `SEED_RATE`, `UREA_DOSE`, `DAP_DOSE`, `SSP_DOSE`, `MOP_DOSE`,
`ZINC_SULPHATE_DOSE`, `UREA_LOW_N_SOIL`, `UREA_MEDIUM_N_SOIL`, `UREA_HIGH_N_SOIL`, `SSP_MEDIUM_P_SOIL`,
`DAP_MEDIUM_P_SOIL`, `FERTILIZER_N`, `FERTILIZER_P2O5`, `FERTILIZER_K2O`, `PESTICIDE_DOSE`,
`SPRAY_WATER_VOLUME`, `RAINFALL_FORECAST`, `TEMP_MAX_FORECAST`, `TEMP_MIN_FORECAST`,
`RELATIVE_HUMIDITY_MAX`, `GROUNDWATER_DEPTH_*`.

## Missing values

A cell the source prints as `-` or blank is stored with `is_missing = 1`, `value = NULL` and
`unit = 'MISSING'`; `raw_value` keeps what was printed. ICRISAT codes missing as `-1` or `.`; those
cells are not loaded. A row that fails a rule is quarantined by the agent with the reason and is not
written.

## Identifiers

- `record_id` and `chunk_id` are surrogate keys.
- The natural key prevents the same fact being stored twice; re-running an input updates the row.
- `run_id` ties a row to one run in `logs/automation_log.csv` and `logs/trajectories.jsonl`.
- LGD codes are the join key across all four source groups.
