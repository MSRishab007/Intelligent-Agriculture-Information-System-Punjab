"""
query_agent.py
Answers structured questions about Punjab agriculture straight from the unified store
(`db/punjab_agri.db`, table `extracted_records`) and cites the exact source of every number.

Question kinds (decided by fixed rules, no model):
  rank        "Which district had the highest wheat yield in 2019?"           (spatial)
  trend       "How did rice area in Sangrur change between 1997 and 2019?"    (temporal)
  lookup      "What was the MSP of wheat in 2024-25?"
  provenance  "Where does Ludhiana's 2018 wheat production figure come from?"

Measures: crop area / production / yield (ICRISAT for 1997-2019, DES for 2020-21 to 2022-23, PAU handbook tables for 2023-24
and 2024-25), groundwater depth, minimum support price, mandi prices, IMD forecasts, and per-acre
inputs (seed rate, urea, DAP, SSP, MOP) from the handbooks, the PAU portal and the Punjabi bulletin.

A question the rules cannot place returns {"handled": False}; the caller then falls back to
passage retrieval. Usage:  python query.py "Which district had the highest wheat yield in 2019?"
"""

import os
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Tuple

try:
    from agents.unified_store import LGD_CODES, PUNJAB_STATE_LGD, resolve_district
except ImportError:  # executed from inside agents/
    from unified_store import LGD_CODES, PUNJAB_STATE_LGD, resolve_district

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.path.join(PROJECT_ROOT, "db", "punjab_agri.db")
AGENT_NAME = "query_agent"

CROPS = {  # word in the question -> crop name as stored
    "wheat": "Wheat", "rice": "Rice (Paddy)", "paddy": "Rice (Paddy)", "maize": "Maize", "corn": "Maize",
    "cotton": "Cotton", "barley": "Barley", "mustard": "Rapeseed & Mustard", "rapeseed": "Rapeseed & Mustard",
    "raya": "Rapeseed & Mustard", "gram": "Gram", "chickpea": "Gram", "potato": "Potato", "bajra": "Bajra",
    "sunflower": "Sunflower", "groundnut": "Groundnut", "onion": "Onion", "lentil": "Lentil", "sugarcane": "Sugarcane",
    "moong": "Moong", "mash": "Mash", "chilli": "Chilli", "dhaincha": "Dhaincha",
}
MEASURES = [  # (pattern, measure key)
    (r"\bmsp\b|minimum support price|support price", "msp"),
    (r"mandi|market price|modal price|\bprice", "price"),
    (r"groundwater|ground water|water table|water level|depth to water", "groundwater"),
    (r"max(imum)? temp|highest temp|temperature", "temp_max"),
    (r"min(imum)? temp|lowest temp|night temp", "temp_min"),
    (r"rain|rainfall|precipitation", "rain"),
    (r"humidity", "humidity"),
    (r"seed rate|seed per acre|how much seed", "SEED_RATE"),
    (r"\burea\b", "UREA_DOSE"),
    (r"\bdap\b", "DAP_DOSE"),
    (r"\bssp\b|superphosphate|super phosphate", "SSP_DOSE"),
    (r"\bmop\b|muriate|potash", "MOP_DOSE"),
    (r"yield|productivity|kg per hectare|kg/ha", "YIELD"),
    (r"production|produced|produce|output|harvest", "PRODUCTION"),
    (r"\barea\b|acreage|hectares|grown on|sown", "AREA"),
]
UNITS = {"YIELD": "kg/ha", "PRODUCTION": "tonnes", "AREA": "hectares", "groundwater": "m below ground",
         "msp": "₹ per quintal", "price": "₹ per quintal", "temp_max": "°C", "temp_min": "°C", "rain": "mm",
         "humidity": "%"}
WEATHER_VARS = {"temp_max": "TEMP_MAX_FORECAST", "temp_min": "TEMP_MIN_FORECAST", "rain": "RAINFALL_FORECAST",
                "humidity": "RELATIVE_HUMIDITY_MAX"}
INPUT_VARS = {"SEED_RATE", "UREA_DOSE", "DAP_DOSE", "SSP_DOSE", "MOP_DOSE"}
GROUNDWATER_VAR = "GROUNDWATER_DEPTH_DUG_WELL_PRE_MONSOON"
SOURCE_NAMES = {
    "ICRISAT_DLD_Crops": "ICRISAT District Level Database, data/area-production.xlsx",
    "ICRISAT_DLD_Groundwater": "ICRISAT District Level Database, data/groundwater.xlsx",
    "DES_APY_District": "DES crop production statistics 2020-21 to 2022-23, data/des_apy_punjab_2020_2023.xls",
    "CGWB_Groundwater_Assessment": "CGWB / Ministry of Jal Shakti groundwater figures, data/cgwb_punjab_groundwater.json",
    "Agmarknet_Daily_Prices": "Agmarknet daily prices, data/agmarknet_punjab_daily.json",
    "PAU_PoP_Rabi_2025_26": "PAU Package of Practices for Rabi Crops 2025-26, data/pp_rabi.pdf",
    "PAU_PoP_Kharif_2026": "PAU Package of Practices for Kharif Crops 2026, data/pp_kharif.pdf",
    "IMD_Agromet_Portal_All_Districts": "IMD Agromet district forecast pages, data/html_snapshots/imd_districts/",
    "Web_farmerportal_pau_edu": "PAU Farmer Portal, data/html_snapshots/farmerportal_pau_edu.html",
    "PAU_Punjabi_Bulletin_3_p": "Changi Kheti, March 2022 (Punjabi), data/3_p.pdf",
}
RANK_WORDS = r"which district|which districts|highest|lowest|top \d+|top|most|least|largest|smallest|deepest|shallowest|best|worst|rank"
TREND_WORDS = r"change|changed|trend|over time|increase|decrease|decline|grow|grew|rise|rose|fall|fell|between \d{4}|from \d{4}"
PROVENANCE_WORDS = r"where does|where did|come from|came from|which source|what source|which page|which document|trace|provenance|cite|citation"
LOW_WORDS = r"lowest|least|smallest|shallowest|worst|bottom"
# Advice-seeking questions ("ways to save groundwater in paddy") are left to passage retrieval.
ADVISORY_WORDS = (r"\bhow (to|can|do|should)\b|\bways?\b|\bshould\b|\bsave\b|\bcontrol\b|\bmanag|\btips?\b|\bwhy\b|"
                  r"\bprevent|\bimprove\b|\breduce\b|\badvice\b|\badvis|\bwhen to\b|\bwhich variety\b")


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
def parse(question: str, district_hint: Optional[str] = None) -> Dict[str, Any]:
    """Fixed-rule parse of the question into intent, measure, crop, place and period."""
    q = question.lower().replace("’", "'")
    seasons = re.findall(r"\b(20\d{2})\s*-\s*(\d{2})\b", q)
    plain = [int(y) for y in re.findall(r"\b(19[89]\d|20[0-4]\d)\b", re.sub(r"\b20\d{2}\s*-\s*\d{2}\b", " ", q))]
    measure = next((key for pattern, key in MEASURES if re.search(pattern, q)), None)
    crop = next((name for word, name in CROPS.items() if re.search(rf"\b{word}s?\b", q)), None)
    commodity = None
    if measure == "price":
        commodity = _match_commodity(q)
    district = None
    for name in sorted(LGD_CODES, key=len, reverse=True):
        if name != "Punjab" and re.search(rf"\b{re.escape(name.lower())}\b", q):
            district = name
            break
    if not district:
        for alias in ("bhatinda", "ferozepur", "ferozpur", "mohali", "ropar", "nawanshahr", "muktsar", "sas nagar", "sbs nagar"):
            if re.search(rf"\b{alias}\b", q):
                district = resolve_district(alias)[1]
                break
    if not district and district_hint:
        resolved = resolve_district(district_hint)
        district = resolved[1] if resolved else None
    top = re.search(r"top (\d+)|(\d+) districts", q)
    if re.search(PROVENANCE_WORDS, q):
        intent = "provenance"
    elif re.search(TREND_WORDS, q) and (len(plain) >= 2 or "over time" in q or "trend" in q):
        intent = "trend"
    elif re.search(RANK_WORDS, q) and not (district and not re.search(r"which district", q)):
        intent = "rank"
    else:
        intent = "lookup"
    return {
        "intent": intent, "measure": measure, "crop": crop, "commodity": commodity, "district": district,
        "years": plain, "season": f"{seasons[0][0]}-{seasons[0][1]}" if seasons else None,
        "low": bool(re.search(LOW_WORDS, q)), "top": int(next(g for g in top.groups() if g)) if top else (3 if "districts" in q else 1),
        "state": bool(re.search(r"\bpunjab\b|state total|whole state|all of punjab", q)),
    }


_commodities: Optional[List[str]] = None


def _match_commodity(q: str) -> Optional[str]:
    global _commodities
    if _commodities is None:
        try:
            with _connect() as conn:
                _commodities = [r[0] for r in conn.execute(
                    "SELECT DISTINCT crop FROM extracted_records WHERE source = 'Agmarknet_Daily_Prices'")]
        except sqlite3.Error:
            _commodities = []
    for name in sorted(_commodities, key=len, reverse=True):
        base = re.sub(r"\(.*?\)", "", name).strip().lower()
        if base and re.search(rf"\b{re.escape(base)}s?\b", q):
            return name
    return None


# ---------------------------------------------------------------------------
# Data access
# ---------------------------------------------------------------------------
def _connect(db_path: str = DEFAULT_DB) -> sqlite3.Connection:
    if db_path == DEFAULT_DB:
        try:  # inside the website: one shared restore, which also works when the app folder is read-only
            from server import punjab

            return punjab.connect()
        except ImportError:
            pass
    dump = os.path.join(PROJECT_ROOT, "db", "dump", "punjab_agri_dump.sql")
    if not os.path.exists(db_path) and db_path == DEFAULT_DB and os.path.exists(dump):
        build = sqlite3.connect(db_path)  # fresh clone: restore the committed dump once
        with open(dump, encoding="utf-8") as handle:
            build.executescript(handle.read())
        build.commit()
        build.close()
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


DES_SOURCE, DES_FIRST_YEAR = "DES_APY_District", 2020
CROP_FILTER = (f"((source = 'ICRISAT_DLD_Crops' AND CAST(period AS INTEGER) < {DES_FIRST_YEAR}) "
               f"OR (source = '{DES_SOURCE}' AND CAST(period AS INTEGER) >= {DES_FIRST_YEAR}))")


def _crop_source(season: Optional[str], years: List[int]) -> Tuple[str, Optional[str]]:
    """ICRISAT holds 1997-2019, DES holds 2020-21 to 2022-23 (period = first year of the crop year);
    the PAU handbooks hold district tables for 2023-24 and 2024-25. Without a year, the latest DES year."""
    if season in ("2023-24",):
        return "PAU_PoP_Rabi_2025_26", season
    if season in ("2024-25",):
        return "PAU_PoP_Kharif_2026", season
    if season and season[:4].isdigit() and int(season[:4]) >= DES_FIRST_YEAR:
        return DES_SOURCE, season[:4]
    if years:
        return (DES_SOURCE if years[0] >= DES_FIRST_YEAR else "ICRISAT_DLD_Crops"), str(years[0])
    return DES_SOURCE, None


def _when(source: str, period: Any) -> str:
    """DES periods are crop years: '2022' is shown as '2022-23'."""
    text = str(period)
    return f"{text}-{str(int(text) + 1)[2:]}" if source == DES_SOURCE and text.isdigit() else text


def _cite(row: sqlite3.Row) -> Dict[str, str]:
    return {"source": SOURCE_NAMES.get(row["source"], row["source"]), "locator": row["source_locator"],
            "agent": row["agent"], "record_id": str(row["record_id"]), "run_id": row["run_id"]}


def _fmt(value: float, measure: str) -> str:
    if measure in ("groundwater", "temp_max", "temp_min", "rain", "humidity"):
        return f"{value:,.1f}"
    return f"{value:,.0f}"


def _name(parsed: Dict[str, Any]) -> str:
    crop = parsed["crop"] or ""
    label = {"YIELD": "yield", "PRODUCTION": "production", "AREA": "area"}.get(parsed["measure"], "")
    return f"{crop.lower().replace(' (paddy)', '')} {label}".strip()


# ---------------------------------------------------------------------------
# Answering
# ---------------------------------------------------------------------------
def answer(question: str, district_hint: Optional[str] = None, db_path: str = DEFAULT_DB) -> Dict[str, Any]:
    parsed = parse(question, district_hint)
    trace = [f"[1. SOURCE INPUT] question='{question}'",
             f"[2. AGENT DECISION] intent={parsed['intent']}, measure={parsed['measure']}, crop={parsed['crop']}, "
             f"district={parsed['district']}, years={parsed['years']}, season={parsed['season']} (fixed rules)"]
    if not parsed["measure"]:
        return {"handled": False, "parsed": parsed, "trace_log": trace}
    if parsed["intent"] == "lookup" and re.search(ADVISORY_WORDS, question.lower()):
        trace.append("[2b. AGENT DECISION] advice-seeking question; left to passage retrieval")
        return {"handled": False, "parsed": parsed, "trace_log": trace}
    try:
        with _connect(db_path) as conn:
            handler = {"rank": _rank, "trend": _trend, "lookup": _lookup, "provenance": _provenance}[parsed["intent"]]
            result = handler(conn, parsed)
    except sqlite3.Error as error:
        return {"handled": False, "parsed": parsed, "error": str(error), "trace_log": trace}
    if not result:
        return {"handled": False, "parsed": parsed, "trace_log": trace}
    trace.append(f"[3. TOOL CALL] sql_query({result['sql'].split(' FROM ')[0][:60]}...)")
    trace.append(f"[4. TOOL RESULT] {len(result['rows'])} rows; {len(result['citations'])} citations")
    return {"handled": True, "agent": AGENT_NAME, "parsed": parsed, "trace_log": trace, **result}


def _crop_measure_where(parsed: Dict[str, Any]) -> Optional[Tuple[str, str, Optional[str]]]:
    if parsed["measure"] in ("YIELD", "PRODUCTION", "AREA") and parsed["crop"]:
        source, period = _crop_source(parsed["season"], parsed["years"])
        return source, parsed["measure"], period
    return None


def _latest_period(conn: sqlite3.Connection, source: str, variable: str, crop: Optional[str]) -> Optional[str]:
    row = conn.execute("SELECT MAX(period) FROM extracted_records WHERE source = ? AND variable = ? AND (? IS NULL OR crop = ?) "
                       "AND is_missing = 0", (source, variable, crop, crop)).fetchone()
    return row[0] if row else None


def _rank(conn: sqlite3.Connection, p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    order = "ASC" if p["low"] else "DESC"
    if p["measure"] == "groundwater":
        source, variable, crop, period = "ICRISAT_DLD_Groundwater", GROUNDWATER_VAR, "ALL_CROPS", (str(p["years"][0]) if p["years"] else None)
        label, unit = "depth to groundwater (dug wells, before the monsoon)", UNITS["groundwater"]
    elif p["measure"] in WEATHER_VARS:
        source, variable, crop = "IMD_Agromet_Portal_All_Districts", WEATHER_VARS[p["measure"]], "ALL_CROPS"
        period = next((d for d in re.findall(r"20\d{2}-\d{2}-\d{2}", " ".join(map(str, p["years"]))) ), None)
        label, unit = {"temp_max": "forecast maximum temperature", "temp_min": "forecast minimum temperature",
                       "rain": "forecast rainfall", "humidity": "forecast humidity"}[p["measure"]], UNITS[p["measure"]]
    else:
        spec = _crop_measure_where(p)
        if not spec:
            return None
        source, variable, period = spec
        crop, label, unit = p["crop"], _name(p), UNITS[p["measure"]]
    period = period or _latest_period(conn, source, variable, crop)
    sql = ("SELECT * FROM extracted_records WHERE source = ? AND variable = ? AND crop = ? AND period = ? "
           f"AND is_missing = 0 AND location_lgd != {PUNJAB_STATE_LGD} ORDER BY value {order} LIMIT ?")
    rows = conn.execute(sql, (source, variable, crop, period, p["top"])).fetchall()
    if not rows:
        return None
    word = "lowest" if p["low"] else "highest"
    if p["measure"] == "groundwater":
        word = "shallowest" if p["low"] else "deepest"
    lines = [f"{r['location_name']}: {_fmt(r['value'], p['measure'])} {unit} [{i}]" for i, r in enumerate(rows, start=1)]
    head = (f"{rows[0]['location_name']} had the {word} {label} in {_when(source, period)}: {_fmt(rows[0]['value'], p['measure'])} {unit} [1]."
            if len(rows) == 1 else f"The {len(rows)} districts with the {word} {label} in {_when(source, period)}:\n" + "\n".join(lines))
    return {"answer": head, "rows": [dict(r) for r in rows], "citations": [_cite(r) for r in rows], "sql": sql,
            "period": period}


def _series(conn: sqlite3.Connection, p: Dict[str, Any]) -> Optional[Tuple[str, str, str, str, List[sqlite3.Row]]]:
    lgd = LGD_CODES.get(p["district"]) if p["district"] else None
    if p["measure"] == "groundwater":
        source, variable, crop = "ICRISAT_DLD_Groundwater", GROUNDWATER_VAR, "ALL_CROPS"
        label = "depth to groundwater (dug wells, before the monsoon)"
    else:
        spec = _crop_measure_where(p)
        if not spec:
            return None
        source, variable, crop, label = "ICRISAT_DLD_Crops", p["measure"], p["crop"], _name(p)
    # Crop series join ICRISAT (to 2019) and DES (from 2020-21); groundwater stays on ICRISAT.
    where = CROP_FILTER if source == "ICRISAT_DLD_Crops" else "source = ?"
    args: Tuple[Any, ...] = () if source == "ICRISAT_DLD_Crops" else (source,)
    if lgd:
        sql = (f"SELECT * FROM extracted_records WHERE {where} AND variable = ? AND crop = ? AND location_lgd = ? "
               "AND is_missing = 0 ORDER BY CAST(period AS INTEGER)")
        rows = conn.execute(sql, (*args, variable, crop, lgd)).fetchall()
    else:  # state: sum area/production; yield and groundwater are averaged
        agg = "AVG" if variable in ("YIELD", GROUNDWATER_VAR) else "SUM"
        sql = (f"SELECT period, {agg}(value) AS value, MIN(record_id) AS record_id, source, MIN(source_locator) AS source_locator, "
               f"agent, run_id, 'Punjab' AS location_name FROM extracted_records WHERE {where} AND variable = ? AND crop = ? "
               "AND is_missing = 0 GROUP BY period ORDER BY CAST(period AS INTEGER)")
        rows = conn.execute(sql, (*args, variable, crop)).fetchall()
    return source, variable, label, sql, rows


def _trend(conn: sqlite3.Connection, p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    found = _series(conn, p)
    if not found or not found[4]:
        return None
    source, variable, label, sql, rows = found
    by_year = {int(r["period"]): r for r in rows}
    years = sorted(by_year)
    start = min(p["years"]) if len(p["years"]) >= 2 else years[0]
    end = max(p["years"]) if len(p["years"]) >= 2 else years[-1]
    start = min((y for y in years if y >= start), default=years[0])
    end = max((y for y in years if y <= end), default=years[-1])
    a, b = by_year[start], by_year[end]
    unit = UNITS.get(p["measure"], "")
    place = p["district"] or "Punjab"
    change = b["value"] - a["value"]
    pct = f" ({change / a['value'] * 100:+.0f}%)" if a["value"] else ""
    direction = "rose" if change > 0 else "fell" if change < 0 else "did not change"
    if p["measure"] == "groundwater":
        direction = "deepened" if change > 0 else "rose (became shallower)" if change < 0 else "did not change"
    peak = max((by_year[y] for y in years if start <= y <= end), key=lambda r: r["value"])
    text = (f"In {place}, {label} {direction} from {_fmt(a['value'], p['measure'])} {unit} in {start} [1] "
            f"to {_fmt(b['value'], p['measure'])} {unit} in {end} [2], a change of {change:+,.1f} {unit}{pct}. "
            f"The highest value in that period was {_fmt(peak['value'], p['measure'])} {unit} in {peak['period']}.")
    if not p["district"]:
        text += " State figures are " + ("averages" if variable in ("YIELD", GROUNDWATER_VAR) else "sums") + " over reporting districts."
    return {"answer": text, "rows": [dict(r) for r in rows if start <= int(r["period"]) <= end],
            "citations": [_cite(a), _cite(b)], "sql": sql, "series": [(int(r["period"]), r["value"]) for r in rows]}


def _lookup(conn: sqlite3.Connection, p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    m = p["measure"]
    if m == "msp":
        if not p["crop"]:
            return None
        season = p["season"] or (f"{p['years'][0]}-{str(p['years'][0] + 1)[2:]}" if p["years"] else None)
        sql = ("SELECT * FROM extracted_records WHERE variable = 'MSP_PRICE' AND crop = ? AND is_missing = 0 "
               "AND (? IS NULL OR period = ?) ORDER BY period DESC, variety_or_context LIMIT 4")
        rows = conn.execute(sql, (p["crop"], season, season)).fetchall()
        if not rows:
            return None
        period = rows[0]["period"]
        seen, unique = set(), []
        for r in rows:
            if r["period"] == period and r["variety_or_context"] not in seen:
                seen.add(r["variety_or_context"]); unique.append(r)
        rows = unique
        parts = [f"{r['variety_or_context']}: ₹{r['value']:,.0f} per quintal [{i}]" for i, r in enumerate(rows, start=1)]
        return {"answer": f"Minimum support price for {p['crop']} in {period}: " + "; ".join(parts) + ".",
                "rows": [dict(r) for r in rows], "citations": [_cite(r) for r in rows], "sql": sql}
    if m == "price":
        name = p["commodity"]
        if not name:
            return None
        lgd = LGD_CODES.get(p["district"]) if p["district"] else None
        sql = ("SELECT * FROM extracted_records WHERE source = 'Agmarknet_Daily_Prices' AND variable = 'MANDI_MODAL_PRICE' "
               "AND crop = ? AND (? IS NULL OR location_lgd = ?) ORDER BY value DESC LIMIT 6")
        rows = conn.execute(sql, (name, lgd, lgd)).fetchall()
        if not rows:
            return None
        parts = [f"{r['variety_or_context'].split(';')[0]} ({r['location_name']}): ₹{r['value']:,.0f} [{i}]" for i, r in enumerate(rows, start=1)]
        return {"answer": f"Modal price of {name} per quintal on {rows[0]['period']}: " + "; ".join(parts) + ".",
                "rows": [dict(r) for r in rows], "citations": [_cite(r) for r in rows], "sql": sql}
    if m in WEATHER_VARS:
        lgd = LGD_CODES.get(p["district"]) if p["district"] else None
        if not lgd:
            return None
        sql = ("SELECT * FROM extracted_records WHERE source = 'IMD_Agromet_Portal_All_Districts' AND variable = ? "
               "AND location_lgd = ? ORDER BY period")
        rows = conn.execute(sql, (WEATHER_VARS[m], lgd)).fetchall()
        if not rows:
            return None
        parts = [f"{r['period']}: {_fmt(r['value'], m)} {UNITS[m]} [{i}]" for i, r in enumerate(rows, start=1)]
        what = {"temp_max": "Maximum temperature", "temp_min": "Minimum temperature", "rain": "Rainfall", "humidity": "Humidity"}[m]
        return {"answer": f"{what} forecast for {p['district']} (IMD Agromet bulletin): " + "; ".join(parts) + ".",
                "rows": [dict(r) for r in rows], "citations": [_cite(r) for r in rows], "sql": sql}
    if m in INPUT_VARS:
        if not p["crop"]:
            return None
        sql = ("SELECT * FROM extracted_records WHERE variable = ? AND crop = ? AND is_missing = 0 "
               "ORDER BY source_type, record_id LIMIT 6")
        rows = conn.execute(sql, (m, p["crop"])).fetchall()
        if not rows:
            return None
        word = {"SEED_RATE": "Seed rate", "UREA_DOSE": "Urea", "DAP_DOSE": "DAP", "SSP_DOSE": "SSP", "MOP_DOSE": "MOP"}[m]
        parts = [f"{_fmt(r['value'], m)} kg per acre ({SOURCE_NAMES.get(r['source'], r['source']).split(',')[0]}"
                 f"{', ' + r['variety_or_context'] if r['variety_or_context'] and r['source_type'] != 'OCR_Document' else ''}) [{i}]"
                 for i, r in enumerate(rows, start=1)]
        return {"answer": f"{word} for {p['crop']}: " + "; ".join(parts) + ".", "rows": [dict(r) for r in rows],
                "citations": [_cite(r) for r in rows], "sql": sql}
    spec = _crop_measure_where(p) if m in ("YIELD", "PRODUCTION", "AREA") else None
    if m == "groundwater":
        spec = ("ICRISAT_DLD_Groundwater", GROUNDWATER_VAR, str(p["years"][0]) if p["years"] else None)
    if not spec:
        return None
    source, variable, period = spec
    crop = "ALL_CROPS" if m == "groundwater" else p["crop"]
    period = period or _latest_period(conn, source, variable, crop)
    if p["district"]:
        sql = ("SELECT * FROM extracted_records WHERE source = ? AND variable = ? AND crop = ? AND period = ? "
               "AND location_lgd = ? AND is_missing = 0")
        rows = conn.execute(sql, (source, variable, crop, period, LGD_CODES[p["district"]])).fetchall()
        if not rows:
            return None
        r = rows[0]
        label = "depth to groundwater (dug wells, before the monsoon)" if m == "groundwater" else _name(p)
        return {"answer": f"{p['district']} {label} in {_when(source, period)}: {_fmt(r['value'], m)} {UNITS[m]} [1].",
                "rows": [dict(r)], "citations": [_cite(r)], "sql": sql}
    agg = "AVG" if variable in ("YIELD", GROUNDWATER_VAR) else "SUM"
    sql = (f"SELECT {agg}(value) AS value, COUNT(*) AS n FROM extracted_records WHERE source = ? AND variable = ? AND crop = ? "
           f"AND period = ? AND is_missing = 0 AND location_lgd != {PUNJAB_STATE_LGD}")
    total = conn.execute(sql, (source, variable, crop, period)).fetchone()
    if not total or total["value"] is None:
        return None
    first = conn.execute("SELECT * FROM extracted_records WHERE source = ? AND variable = ? AND crop = ? AND period = ? "
                         "AND is_missing = 0 ORDER BY record_id LIMIT 1", (source, variable, crop, period)).fetchone()
    how = "average" if agg == "AVG" else "sum"
    label = "depth to groundwater" if m == "groundwater" else _name(p)
    return {"answer": f"Punjab {label} in {_when(source, period)}: {_fmt(total['value'], m)} {UNITS[m]} ({how} over {total['n']} districts) [1].",
            "rows": [dict(total)], "citations": [_cite(first)], "sql": sql}


def _provenance(conn: sqlite3.Connection, p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    base = _lookup(conn, {**p, "intent": "lookup"})
    if not base or not base["citations"]:
        return None
    record_id = int(base["citations"][0]["record_id"])
    row = conn.execute("SELECT * FROM extracted_records WHERE record_id = ?", (record_id,)).fetchone()
    check = ""
    try:  # confirm the value at the source with an independent reader
        sys.path.insert(0, os.path.join(PROJECT_ROOT, "eval"))
        import provenance as tracer

        result = tracer.trace(dict(row))
        check = (f" Checked at the source just now: {result['where']} holds {result['found']!r}, "
                 f"{'matching' if result['located'] else 'NOT matching'} the stored raw value {row['raw_value']!r}.")
    except Exception as error:  # the tracer needs openpyxl / PyMuPDF / bs4
        check = f" (Live check unavailable: {error}.)"
    loc = row["source_locator"]
    page = re.search(r"pdf_page=(\d+)", loc)
    where = f"page {page.group(1)} of {SOURCE_NAMES.get(row['source'], row['source'])}" if page else \
        f"{SOURCE_NAMES.get(row['source'], row['source'])} at {loc}"
    lead = re.sub(r" \[\d+\]", "", base["answer"]).rstrip(".")  # outside the f-string: Python 3.10 forbids backslashes there
    text = (f"{lead}. This value comes from {where} [1]. "
            f"It was extracted by {row['agent']} in run {row['run_id'][:8]} and stored as record {row['record_id']} "
            f"with locator {loc}.{check}")
    return {"answer": text, "rows": [dict(row)], "citations": [_cite(row)], "sql": base["sql"]}


def main(argv: Optional[List[str]] = None) -> int:
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Ask the Punjab knowledge base a question")
    parser.add_argument("question")
    parser.add_argument("--district", default=None, help="District to assume when the question names none")
    parser.add_argument("--json", action="store_true", help="Print the full result as JSON")
    args = parser.parse_args(argv)
    result = answer(args.question, args.district)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
        return 0
    if not result["handled"]:
        print("Not a structured question; try the chat (passage search) or rephrase with a crop, measure, district and year.")
        return 1
    print(result["answer"])
    print("\nSources:")
    for i, c in enumerate(result["citations"], start=1):
        print(f"  [{i}] {c['source']} | {c['locator']} | record {c['record_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
