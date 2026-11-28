"""
unified_store.py
Shared access to the unified SQLite store (`db/punjab_agri.db`):

  * the schema comes from `db/schema.sql` (one definition for every agent),
  * `validate_record()` applies the declared rules before a row is written; failing rows are
    quarantined with a reason, never silently dropped,
  * `load_structured_records()` normalises the structured registries (ICRISAT crop and
    groundwater tables, Agmarknet prices, DES district crop statistics 2020-23 and the CGWB
    groundwater assessments) into `extracted_records`, so the Database source
    group is queryable and traceable in the same table as the Document, Web and OCR groups.

All of this is fixed code. No model decisions are made here.
"""

import os
import re
import sqlite3
import uuid
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_PATH = os.path.join(PROJECT_ROOT, "db", "schema.sql")
VALIDATION_PATH = os.path.join(PROJECT_ROOT, "db", "validation.sql")

PUNJAB_STATE_LGD = 3
# NOTE: these LGD district codes are the ones already used across the project. They could not be
# re-verified against lgdirectory.gov.in from the build machine; check them against the official
# download before the demo (see docs/phase3_notes.md).
LGD_CODES: Dict[str, int] = {
    "Punjab": 3, "Amritsar": 27, "Bathinda": 28, "Faridkot": 29, "Fatehgarh Sahib": 30, "Firozpur": 31,
    "Gurdaspur": 32, "Hoshiarpur": 33, "Jalandhar": 34, "Kapurthala": 35, "Ludhiana": 37, "Mansa": 38,
    "Moga": 39, "Sri Muktsar Sahib": 40, "Patiala": 41, "Rupnagar": 42, "Sangrur": 43,
    "Shaheed Bhagat Singh Nagar": 44, "Tarn Taran": 45, "Barnala": 604,
    "Sahibzada Ajit Singh Nagar": 605, "Fazilka": 650, "Pathankot": 651, "Malerkotla": 754,
}
DISTRICT_ALIASES: Dict[str, str] = {
    "roopnagar": "Rupnagar", "ropar": "Rupnagar", "ferozpur": "Firozpur", "ferozepur": "Firozpur",
    "firozepur": "Firozpur", "bhatinda": "Bathinda", "s.b.s nagar": "Shaheed Bhagat Singh Nagar",
    "sbs nagar": "Shaheed Bhagat Singh Nagar", "nawanshahr": "Shaheed Bhagat Singh Nagar",
    "shahid bhagat singh nagar": "Shaheed Bhagat Singh Nagar",
    "shri mukatsar sahib": "Sri Muktsar Sahib", "muktsar": "Sri Muktsar Sahib", "muktesar": "Sri Muktsar Sahib",
    "taran taran": "Tarn Taran", "tarntaran": "Tarn Taran", "tarantaran": "Tarn Taran", "s.a.s nagar": "Sahibzada Ajit Singh Nagar",
    "sas nagar": "Sahibzada Ajit Singh Nagar", "mohali": "Sahibzada Ajit Singh Nagar",
    "fatehgarh": "Fatehgarh Sahib", "nawan shahr": "Shaheed Bhagat Singh Nagar", "gurdaspur": "Gurdaspur",
}

ALLOWED_UNITS = ("kg/ha", "ha", "tonnes", "INR/100kg", "kg/acre", "pH", "g/kg", "celsius", "mm", "percent", "m", "MISSING")
PLAUSIBLE_RANGE: Dict[str, Tuple[float, float]] = {
    "kg/ha": (0, 150000), "ha": (0, 5_000_000), "tonnes": (0, 30_000_000), "INR/100kg": (1, 100000),
    "kg/acre": (0, 5000), "pH": (3, 11), "g/kg": (0, 100), "celsius": (-10, 55), "mm": (0, 1000),
    "percent": (0, 100), "m": (0, 300),
}
PERIOD_RE = re.compile(r"^[12]\d{3}(-\d{2}|-[01]\d-[0-3]\d)?$")
MANDATORY = ("source", "source_type", "agent", "run_id", "source_locator", "crop", "location_lgd", "period", "variable", "unit")

# ICRISAT district-level database: column prefix -> canonical crop
ICRISAT_CROPS: Dict[str, str] = {
    "RICE": "Rice (Paddy)", "WHT": "Wheat", "MAIZ": "Maize", "BRLY": "Barley", "CPEA": "Gram",
    "RM": "Rapeseed & Mustard", "COTN": "Cotton", "PMLT": "Bajra", "SUNF": "Sunflower",
    "GNUT": "Groundnut", "POTA": "Potato", "ONIO": "Onion", "LENT": "Lentil", "PPEA": "Arhar",
    "SESA": "Sesamum",
}
# suffix -> (variable, canonical unit, factor, raw unit as documented by ICRISAT)
ICRISAT_MEASURES = {
    "TA": ("AREA", "ha", 1000.0, "1000 ha"),
    "TQ": ("PRODUCTION", "tonnes", 1000.0, "1000 tons"),
    "TY": ("YIELD", "kg/ha", 1.0, "kg/ha"),
}
GROUNDWATER_COLUMNS = {
    "DWEL_PM": "GROUNDWATER_DEPTH_DUG_WELL_PRE_MONSOON",
    "DWEL_M": "GROUNDWATER_DEPTH_DUG_WELL_MONSOON",
    "TWEL_PM": "GROUNDWATER_DEPTH_TUBE_WELL_PRE_MONSOON",
    "BWEL_PM": "GROUNDWATER_DEPTH_BORE_WELL_PRE_MONSOON",
}
AGMARKNET_FIELDS = {
    "modal_price_inr_qtl": "MANDI_MODAL_PRICE", "min_price_inr_qtl": "MANDI_MIN_PRICE", "max_price_inr_qtl": "MANDI_MAX_PRICE",
}

INSERT_SQL = """
INSERT INTO extracted_records (source, source_type, agent, run_id, source_locator, crop, variety_or_context,
    location_lgd, location_name, period, variable, raw_value, raw_unit, value, unit, is_missing)
VALUES (:source, :source_type, :agent, :run_id, :source_locator, :crop, :variety_or_context,
    :location_lgd, :location_name, :period, :variable, :raw_value, :raw_unit, :value, :unit, :is_missing)
ON CONFLICT(source, source_locator, crop, location_lgd, period, variable) DO UPDATE SET
    run_id = excluded.run_id, raw_value = excluded.raw_value, raw_unit = excluded.raw_unit,
    value = excluded.value, unit = excluded.unit, is_missing = excluded.is_missing,
    variety_or_context = excluded.variety_or_context, location_name = excluded.location_name
"""


def resolve_district(raw: Any) -> Optional[Tuple[int, str]]:
    """Exact, alias-based district resolution. Returns None when the name is not a Punjab district."""
    name = re.sub(r"\s+", " ", str(raw or "")).strip()
    lower = name.lower()
    for canon, code in LGD_CODES.items():
        if canon.lower() == lower:
            return code, canon
    if lower in DISTRICT_ALIASES:
        canon = DISTRICT_ALIASES[lower]
        return LGD_CODES[canon], canon
    bracket = re.match(r"^(.*?)\s*\((.*?)\)\s*$", name)  # "Ropar (Rupnagar)": try both names
    if bracket:
        return resolve_district(bracket.group(1)) or resolve_district(bracket.group(2))
    return None


def connect(db_path: str) -> sqlite3.Connection:
    """Open the unified store, creating tables from db/schema.sql and seeding LGD codes."""
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path)
    with open(SCHEMA_PATH, encoding="utf-8") as handle:
        conn.executescript(handle.read())
    conn.executemany(
        "INSERT OR IGNORE INTO lgd_locations (lgd_code, canonical_name, admin_level) VALUES (?, ?, ?)",
        [(code, name, "STATE" if code == PUNJAB_STATE_LGD else "DISTRICT") for name, code in LGD_CODES.items()],
    )
    conn.commit()
    return conn


# Variables whose plausible range differs from their unit's default
VARIABLE_RANGE = {"GROUNDWATER_STAGE_OF_EXTRACTION": (0, 1000)}  # percent of extractable recharge; Sangrur exceeds 300


def validate_record(record: Dict[str, Any]) -> Optional[str]:
    """Return None when the row passes every declared rule, else the reason it fails."""
    for key in MANDATORY:
        if record.get(key) in (None, ""):
            return f"mandatory field '{key}' is empty"
    if record["unit"] not in ALLOWED_UNITS:
        return f"unit '{record['unit']}' is not an allowed unit"
    if record["location_lgd"] not in LGD_CODES.values():
        return f"LGD code {record['location_lgd']} is not a Punjab code"
    if not PERIOD_RE.match(str(record["period"])):
        return f"period '{record['period']}' is not YYYY, YYYY-YY or YYYY-MM-DD"
    if record.get("is_missing"):
        return None
    value = record.get("value")
    if value is None or value != value:  # None or NaN
        return "value is empty but the row is not coded as missing"
    low, high = VARIABLE_RANGE.get(record["variable"], PLAUSIBLE_RANGE[record["unit"]])
    if not low <= float(value) <= high:
        return f"value {value} {record['unit']} is outside the plausible range {low}-{high}"
    return None


def upsert_records(conn: sqlite3.Connection, records: List[Dict[str, Any]]) -> Tuple[int, List[Dict[str, Any]]]:
    """Validate then write. Returns (rows written, quarantined rows with reasons)."""
    good, quarantined = [], []
    for record in records:
        record.setdefault("variety_or_context", None)
        record.setdefault("is_missing", 0)
        reason = validate_record(record)
        if reason:
            quarantined.append({**record, "error": reason})
        else:
            good.append(record)
    conn.executemany(INSERT_SQL, good)
    conn.commit()
    return len(good), quarantined


def _number(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number


# DES (Directorate of Economics & Statistics) crop names -> the canonical names used for ICRISAT
DES_APY_FILE = "des_apy_punjab_2020_2023.xls"
DES_CROPS: Dict[str, str] = {
    "Rice": "Rice (Paddy)", "Wheat": "Wheat", "Maize": "Maize", "Barley": "Barley", "Gram": "Gram",
    "Rapeseed &Mustard": "Rapeseed & Mustard", "Rapeseed & Mustard": "Rapeseed & Mustard", "Cotton(lint)": "Cotton",
    "Bajra": "Bajra", "Sunflower": "Sunflower", "Groundnut": "Groundnut", "Masoor": "Lentil", "Arhar/Tur": "Arhar",
    "Sesamum": "Sesamum", "Sugarcane": "Sugarcane", "Moong(Green Gram)": "Moong", "Urad": "Urad",
    "Guar seed": "Guar seed", "Peas & beans (Pulses)": "Peas & beans", "Small millets": "Small millets",
    "other oilseeds": "Other oilseeds",
}
# Cotton production is reported in bales of 170 kg, not tonnes
DES_NO_TONNAGE = {"Cotton"}
CGWB_FILE = "cgwb_punjab_groundwater.json"


def _des_number(text: str) -> Optional[float]:
    text = (text or "").replace(",", "").strip()
    try:
        return float(text) if text else None
    except ValueError:
        return None


def parse_des_apy(path: str) -> List[Dict[str, Any]]:
    """
    Parse the DES crop production statistics export ("horizontal crop, vertical year" report).
    The file is an HTML table (id `apyreport`): row 1 crop names, row 2 seasons, row 3 Area / Production /
    Yield, then one row per district and crop year (district cells span three rows).
    """
    import lxml.html

    with open(path, "rb") as handle:
        tree = lxml.html.fromstring(handle.read())
    tables = tree.xpath("//table[@id='apyreport']") or tree.xpath("//table")
    rows = tables[0].xpath(".//tr")
    text = lambda cell: " ".join(cell.text_content().split())
    crops = [text(c) for c in rows[0].xpath("./th|./td")][3:]
    seasons = [text(c) for c in rows[1].xpath("./th|./td")]
    out, district = [], None
    for index, row in enumerate(rows[3:], start=4):
        cells = [text(c) for c in row.xpath("./th|./td")]
        while cells and " - " not in cells[0]:
            head = cells.pop(0)
            number, _, name = head.partition(". ")
            if number.isdigit() and name and "punjab" not in name.lower():
                district = name
        if not cells or district is None:
            continue
        year, values = cells[0].replace(" ", ""), cells[1:]
        for k, (crop, season) in enumerate(zip(crops, seasons)):
            area, production, yld = (_des_number(v) for v in values[3 * k:3 * k + 3])
            if area is None and production is None:
                continue
            out.append({"district": district, "year": year, "crop": crop, "season": season, "area_ha": area,
                        "production_t": production, "yield_t_ha": yld, "row": index, "column": 4 + 3 * k})
    return out


def load_des_apy_records(data_dir: str, run_id: str, agent: str = "structured_api_agent") -> Dict[str, Any]:
    """Normalise the DES district crop statistics (2020-21 to 2022-23) into unified records."""
    path = os.path.join(data_dir, DES_APY_FILE)
    records, skipped = [], []
    trace = [f"[3d. TOOL INVOCATION] normalise_des_apy(file='data/{DES_APY_FILE}', table='apyreport')"]
    if not os.path.exists(path):
        trace.append(f"[4d. TOOL RESULT] data/{DES_APY_FILE} not found; DES rows skipped.")
        return {"records": records, "skipped": skipped, "trace": trace}
    for row in parse_des_apy(path):
        resolved = resolve_district(row["district"])
        if not resolved:
            skipped.append({"table": "des_apy", "district_name": row["district"], "error": "district is not in the LGD map"})
            continue
        crop = DES_CROPS.get(row["crop"], row["crop"])
        period = row["year"].split("-")[0]  # "2020-2021" -> "2020", same convention as ICRISAT crop years
        measures = [("AREA", row["area_ha"], "Hectare", "ha", 1.0)]
        if crop not in DES_NO_TONNAGE:
            measures += [("PRODUCTION", row["production_t"], "Tonnes", "tonnes", 1.0),
                         ("YIELD", row["yield_t_ha"], "Tonne/Hectare", "kg/ha", 1000.0)]
        for offset, (variable, raw, raw_unit, unit, factor) in enumerate(measures):
            if raw is None:
                continue
            records.append({
                "source": "DES_APY_District", "source_type": "Database", "agent": agent, "run_id": run_id,
                "source_locator": f"file=data/{DES_APY_FILE};table=apyreport;row={row['row']};column={row['column'] + offset}",
                "crop": crop, "variety_or_context": f"DES {row['district']}; season {row['season']}; crop year {row['year']}",
                "location_lgd": resolved[0], "location_name": resolved[1], "period": period,
                "variable": variable, "raw_value": repr(raw), "raw_unit": raw_unit,
                "value": round(raw * factor, 4), "unit": unit,
            })
    trace.append(f"[4d. TOOL RESULT] {len(records)} DES area/production/yield cells normalised.")
    return {"records": records, "skipped": skipped, "trace": trace}


def load_cgwb_groundwater_records(data_dir: str, run_id: str, agent: str = "structured_api_agent") -> Dict[str, Any]:
    """Normalise the official CGWB / Ministry of Jal Shakti groundwater figures into unified records."""
    import json

    path = os.path.join(data_dir, CGWB_FILE)
    records, skipped = [], []
    trace = [f"[3e. TOOL INVOCATION] normalise_cgwb_groundwater(file='data/{CGWB_FILE}')"]
    if not os.path.exists(path):
        trace.append(f"[4e. TOOL RESULT] data/{CGWB_FILE} not found; rows skipped.")
        return {"records": records, "skipped": skipped, "trace": trace}
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    base = {"source": "CGWB_Groundwater_Assessment", "source_type": "Database", "agent": agent, "run_id": run_id,
            "crop": "ALL_CROPS"}
    for index, row in enumerate(data.get("state_stage_of_extraction", [])):
        records.append({**base, "source_locator": f"file=data/{CGWB_FILE};key=state_stage_of_extraction;index={index}",
                        "variety_or_context": f"{row['source']}; {row['url']}", "location_lgd": PUNJAB_STATE_LGD,
                        "location_name": "Punjab", "period": str(row["year"]), "variable": "GROUNDWATER_STAGE_OF_EXTRACTION",
                        "raw_value": repr(row["percent"]), "raw_unit": "%", "value": row["percent"], "unit": "percent"})
    fluct = data.get("district_water_level_fluctuation") or {}
    columns = fluct.get("columns", [])
    for index, values in enumerate(fluct.get("rows", [])):
        row = dict(zip(columns, values))
        resolved = resolve_district(row["district"])
        if not resolved:
            skipped.append({"table": "cgwb", "district_name": row["district"], "error": "district is not in the LGD map"})
            continue
        context = f"{row['wells_fall']} of {row['wells_analysed']} wells fell; {fluct['season']}; {fluct['source']}; {fluct['url']}"
        for variable, key in (("GROUNDWATER_WELLS_FALLING_PCT", "fall_pct"), ("GROUNDWATER_WELLS_RISING_PCT", "rise_pct")):
            records.append({**base, "source_locator": f"file=data/{CGWB_FILE};key=district_water_level_fluctuation;row={index};column={key}",
                            "variety_or_context": context, "location_lgd": resolved[0], "location_name": resolved[1],
                            "period": str(fluct["year"]), "variable": variable, "raw_value": repr(row[key]), "raw_unit": "% of wells",
                            "value": float(row[key]), "unit": "percent"})
    trace.append(f"[4e. TOOL RESULT] {len(records)} CGWB groundwater figures normalised.")
    return {"records": records, "skipped": skipped, "trace": trace}


def load_structured_records(structured_db: str, unified_db: str, run_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Tool: normalise the structured registries into `extracted_records`.
    Locators point at the exact cell: `file=...;sheet=...;row=<Excel row>;column=<header>`.
    """
    run_id = run_id or str(uuid.uuid4())
    agent, records, skipped = "structured_api_agent", [], []
    trace = [f"[1. SOURCE INPUT] structured registry db='{structured_db}'",
             "[2. AGENT DECISION] Fixed mapping: ICRISAT total area/production/yield columns, groundwater "
             "depth columns and Agmarknet price fields -> unified records with LGD codes and canonical units."]
    src = sqlite3.connect(structured_db)
    src.row_factory = sqlite3.Row
    tables = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}

    def district_of(row: sqlite3.Row, table: str) -> Optional[Tuple[int, str]]:
        resolved = resolve_district(row["district_name"])
        if not resolved:
            skipped.append({"table": table, "district_name": row["district_name"], "error": "district is not in the LGD map"})
        return resolved

    if "area_production" in tables:
        trace.append("[3a. TOOL INVOCATION] normalise_icrisat_crops(table='area_production', sheet='all crops-season wise')")
        before = len(records)
        for row in src.execute("SELECT * FROM area_production"):
            resolved = district_of(row, "area_production")
            if not resolved:
                continue
            keys = row.keys()
            excel_row = row["source_row"] if "source_row" in keys else None
            for prefix, crop in ICRISAT_CROPS.items():
                for suffix, (variable, unit, factor, raw_unit) in ICRISAT_MEASURES.items():
                    column = f"{prefix}_{suffix}"
                    # The workbook labels Barley's Kharif columns BRLY_TA/BRLY_TQ as well as the real
                    # totals. pandas names the second (true total) column "<name>.1"; use that one.
                    duplicate = f"{column}.1" in keys
                    raw = _number(row[f"{column}.1" if duplicate else column]) if (duplicate or column in keys) else None
                    if raw is None or raw < 0:
                        continue
                    locator = (f"file=data/area-production.xlsx;sheet=all crops-season wise;row={excel_row};"
                               f"column={column}{'#2' if duplicate else ''}")
                    records.append({
                        "source": "ICRISAT_DLD_Crops", "source_type": "Database", "agent": agent, "run_id": run_id,
                        "source_locator": locator, "crop": crop, "variety_or_context": f"ICRISAT district {row['district_name']}",
                        "location_lgd": resolved[0], "location_name": resolved[1], "period": str(int(row["year"])),
                        "variable": variable, "raw_value": repr(raw), "raw_unit": raw_unit,
                        "value": round(raw * factor, 4), "unit": unit,
                    })
        trace.append(f"[4a. TOOL RESULT] {len(records) - before} crop area/production/yield cells normalised.")

    if "groundwater" in tables:
        trace.append("[3b. TOOL INVOCATION] normalise_icrisat_groundwater(table='groundwater', sheet='ground-water')")
        before = len(records)
        for row in src.execute("SELECT * FROM groundwater"):
            resolved = district_of(row, "groundwater")
            if not resolved:
                continue
            keys = row.keys()
            excel_row = row["source_row"] if "source_row" in keys else None
            for column, variable in GROUNDWATER_COLUMNS.items():
                raw = _number(row[column]) if column in keys else None
                if raw is None:
                    continue
                records.append({
                    "source": "ICRISAT_DLD_Groundwater", "source_type": "Database", "agent": agent, "run_id": run_id,
                    "source_locator": f"file=data/groundwater.xlsx;sheet=ground-water;row={excel_row};column={column}",
                    "crop": "ALL_CROPS", "variety_or_context": f"ICRISAT district {row['district_name']}",
                    "location_lgd": resolved[0], "location_name": resolved[1], "period": str(int(row["year"])),
                    "variable": variable, "raw_value": repr(raw), "raw_unit": "metres below ground level",
                    "value": round(raw, 4), "unit": "m",
                })
        trace.append(f"[4b. TOOL RESULT] {len(records) - before} groundwater depth cells normalised.")

    if "agmarknet_daily_prices" in tables:
        trace.append("[3c. TOOL INVOCATION] normalise_agmarknet_prices(table='agmarknet_daily_prices')")
        before = len(records)
        for index, row in enumerate(src.execute("SELECT * FROM agmarknet_daily_prices")):
            resolved = district_of(row, "agmarknet_daily_prices")
            if not resolved:
                continue
            for field, variable in AGMARKNET_FIELDS.items():
                raw = _number(row[field])
                if raw is None:
                    continue
                records.append({
                    "source": "Agmarknet_Daily_Prices", "source_type": "Database", "agent": agent, "run_id": run_id,
                    "source_locator": f"file=data/agmarknet_punjab_daily.json;record={index};field={field}",
                    "crop": str(row["commodity"]).strip(),
                    "variety_or_context": f"{row['market_name']}; variety {row['variety']}",
                    "location_lgd": resolved[0], "location_name": resolved[1], "period": str(row["arrival_date"]),
                    "variable": variable, "raw_value": repr(raw), "raw_unit": "INR/quintal",
                    "value": raw, "unit": "INR/100kg",
                })
        trace.append(f"[4c. TOOL RESULT] {len(records) - before} mandi price fields normalised.")
    src.close()

    data_dir = os.path.join(PROJECT_ROOT, "data")
    for loader in (load_des_apy_records, load_cgwb_groundwater_records):
        part = loader(data_dir, run_id, agent)
        trace.extend(part["trace"])
        records.extend(part["records"])
        skipped.extend(part["skipped"])

    conn = connect(unified_db)
    written, quarantined = upsert_records(conn, records)
    conn.close()
    quarantined.extend(skipped)
    trace.append(f"[5. PROCESSED OUTPUT] {written} Database-group rows written to `{unified_db}`; "
                 f"{len(quarantined)} rows quarantined.")
    return {"run_id": run_id, "agent": agent, "records_written": written, "extracted_records": records,
            "quarantined_cells": quarantined, "trace_log": trace}


def run_validation_queries(db_path: str) -> Dict[str, Tuple[int, int]]:
    """Run the named queries in db/validation.sql. Returns {name: (numerator, denominator)}."""
    with open(VALIDATION_PATH, encoding="utf-8") as handle:
        text = handle.read()
    out: Dict[str, Tuple[int, int]] = {}
    conn = sqlite3.connect(db_path)
    for name, sql in re.findall(r"-- name: (\w+)\n(.*?;)", text, re.DOTALL):
        numerator, denominator = conn.execute(sql).fetchone()
        out[name] = (int(numerator or 0), int(denominator or 0))
    conn.close()
    return out
