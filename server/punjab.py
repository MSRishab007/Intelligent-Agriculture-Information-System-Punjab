"""
punjab.py - public statistics for Punjab and its districts, read from the unified store.

Sources shown: crop area, production and yield from the ICRISAT district-level database (to 2019)
and the DES crop production statistics (2020-21 to 2022-23); groundwater depth (ICRISAT) and the
CGWB groundwater assessments; Agmarknet prices; the PAU Package of Practices; the IMD Agromet
district forecasts; and the Soil Health Card summary.

If db/punjab_agri.db has not been built by `python run.py`, it is restored from the committed dump.
"""

import json
import os
import sqlite3
import tempfile
import threading
import urllib.request
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "db" / "punjab_agri.db"
DUMP_PATH = ROOT / "db" / "dump" / "punjab_agri_dump.sql"
STATE_LGD = 3
CROPS_SOURCE, WATER_SOURCE, PRICE_SOURCE = "ICRISAT_DLD_Crops", "ICRISAT_DLD_Groundwater", "Agmarknet_Daily_Prices"
DES_SOURCE, DES_FIRST_YEAR = "DES_APY_District", 2020
CGWB_SOURCE = "CGWB_Groundwater_Assessment"
# Crop statistics come from ICRISAT up to 2019 and from DES from 2020-21, so each year has one source.
CROP_FILTER = (f"((source = '{CROPS_SOURCE}' AND CAST(period AS INTEGER) < {DES_FIRST_YEAR}) "
               f"OR (source = '{DES_SOURCE}' AND CAST(period AS INTEGER) >= {DES_FIRST_YEAR}))")
WEATHER_SOURCE = "IMD_Agromet_Portal_All_Districts"
WATER_VARIABLE = "GROUNDWATER_DEPTH_DUG_WELL_PRE_MONSOON"
HEADLINE_CROPS = ("Wheat", "Rice (Paddy)")
# ICRISAT and DES report cotton output in bales, not tonnes, so tonnage and kg/ha are not shown for it.
NO_TONNAGE = {"Cotton"}
_lock = threading.Lock()

# Approximate geographic position of each district on a tile grid (column west->east, row north->south)
TILE_GRID = {
    "Pathankot": (4, 0), "Gurdaspur": (3, 1), "Amritsar": (2, 2), "Kapurthala": (3, 2), "Hoshiarpur": (4, 2),
    "Tarn Taran": (2, 3), "Jalandhar": (3, 3), "Shaheed Bhagat Singh Nagar": (4, 3), "Rupnagar": (5, 3),
    "Firozpur": (1, 4), "Moga": (2, 4), "Ludhiana": (3, 4), "Fatehgarh Sahib": (4, 4),
    "Sahibzada Ajit Singh Nagar": (5, 4), "Fazilka": (0, 5), "Faridkot": (1, 5), "Barnala": (2, 5),
    "Malerkotla": (3, 5), "Patiala": (4, 5), "Sri Muktsar Sahib": (0, 6), "Bathinda": (1, 6),
    "Mansa": (2, 6), "Sangrur": (3, 6),
}
ABBR = {"Amritsar": "ASR", "Bathinda": "BTI", "Barnala": "BNL", "Faridkot": "FDK", "Fatehgarh Sahib": "FGS", "Fazilka": "FZK",
        "Firozpur": "FZR", "Gurdaspur": "GSP", "Hoshiarpur": "HSP", "Jalandhar": "JAL", "Kapurthala": "KPT", "Ludhiana": "LDH",
        "Malerkotla": "MLK", "Mansa": "MNS", "Moga": "MOG", "Sri Muktsar Sahib": "MKS", "Pathankot": "PTK", "Patiala": "PTA",
        "Rupnagar": "RPR", "Sahibzada Ajit Singh Nagar": "SAS", "Shaheed Bhagat Singh Nagar": "SBS", "Sangrur": "SGR",
        "Tarn Taran": "TTN"}
SHORT_NAMES = {"Shaheed Bhagat Singh Nagar": "SBS Nagar", "Sahibzada Ajit Singh Nagar": "SAS Nagar",
               "Sri Muktsar Sahib": "Muktsar", "Fatehgarh Sahib": "Fatehgarh S."}


def _restore(script: str, target: Path) -> None:
    """Build the store from the dump into a temporary file and rename it, so a failure never leaves a half-built file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".partial")
    partial.unlink(missing_ok=True)
    build = sqlite3.connect(str(partial))
    try:
        build.executescript(script)
        build.commit()
    finally:
        build.close()
    partial.replace(target)


LFS_POINTER = "version https://git-lfs"
# Where to fetch the dump when the host only received a Git LFS pointer (empty AGRI_DUMP_URL disables this).
DUMP_URL = os.environ.get("AGRI_DUMP_URL", "https://raw.githubusercontent.com/MSRishab007/"
                          "Intelligent-Agriculture-Information-System-Punjab/main/db/dump/punjab_agri_dump.sql")


def _dump_script() -> str:
    """The SQL dump's text: the committed file, or a download of it when the host has only an LFS pointer."""
    text = DUMP_PATH.read_text(encoding="utf-8") if DUMP_PATH.exists() else ""
    if text and not text.startswith(LFS_POINTER):
        return text
    problem = "a Git LFS pointer" if text else "missing"
    if DUMP_URL:
        print(f"[punjab] {DUMP_PATH} is {problem}; downloading the dump from {DUMP_URL}", flush=True)
        try:
            request = urllib.request.Request(DUMP_URL, headers={"User-Agent": "AgriAgent-Punjab/1.0"})
            with urllib.request.urlopen(request, timeout=120) as response:
                text = response.read().decode("utf-8")
            if text and not text.startswith(LFS_POINTER):
                print(f"[punjab] downloaded the dump ({len(text) / 1e6:.1f} MB)", flush=True)
                return text
            print("[punjab] the download is not the SQL dump either", flush=True)
        except Exception as error:  # noqa: BLE001
            print(f"[punjab] dump download failed ({type(error).__name__}: {error})", flush=True)
    raise RuntimeError(f"{DUMP_PATH} is {problem}: upload the real file (about 9 MB) to the host, "
                       "or run `python run.py` to build the database")


def connect() -> sqlite3.Connection:
    """Open the store read-only, restoring it from the dump on first use if it was never built.

    Some hosts (e.g. ModelScope Studios) run the app as a user who cannot write to the app folder; the store
    is then built in the temp folder instead.
    """
    global DB_PATH
    with _lock:
        if not DB_PATH.exists():
            fallback = Path(tempfile.gettempdir()) / "agriagent" / DB_PATH.name
            if fallback.exists():
                DB_PATH = fallback
            else:
                script = _dump_script()
                try:
                    _restore(script, DB_PATH)
                except (OSError, sqlite3.OperationalError) as error:
                    print(f"[punjab] cannot write {DB_PATH} ({error}); building the store at {fallback}", flush=True)
                    _restore(script, fallback)
                    DB_PATH = fallback
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _rows(sql: str, params: tuple = ()) -> List[sqlite3.Row]:
    conn = connect()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


@lru_cache(maxsize=1)
def meta() -> Dict[str, Any]:
    districts = _rows("SELECT lgd_code, canonical_name FROM lgd_locations WHERE admin_level = 'DISTRICT' ORDER BY canonical_name")
    with_data = {r[0] for r in _rows(f"SELECT DISTINCT location_lgd FROM extracted_records WHERE {CROP_FILTER}")}
    years = _rows(f"SELECT MIN(CAST(period AS INTEGER)), MAX(CAST(period AS INTEGER)) FROM extracted_records WHERE {CROP_FILTER}")[0]
    icrisat_years = _rows("SELECT MIN(period), MAX(period) FROM extracted_records WHERE source = ?", (CROPS_SOURCE,))[0]
    des_years = _rows("SELECT MIN(period), MAX(period) FROM extracted_records WHERE source = ?", (DES_SOURCE,))[0]
    latest = _rows(
        f"SELECT period FROM extracted_records WHERE {CROP_FILTER} AND variable = 'AREA' AND crop = 'Wheat' AND value > 0 "
        "GROUP BY period HAVING COUNT(DISTINCT location_lgd) >= 20 ORDER BY CAST(period AS INTEGER) DESC LIMIT 1")
    latest_year = int(latest[0][0]) if latest else int(years[1])
    # Crops grown in the latest year come first, largest area first; older-only crops (e.g. potato) follow.
    crops = [r[0] for r in _rows(
        f"SELECT crop FROM extracted_records WHERE {CROP_FILTER} AND variable = 'AREA' GROUP BY crop HAVING SUM(value) > 0 "
        "ORDER BY SUM(CASE WHEN period = ? THEN value ELSE 0 END) DESC, SUM(value) DESC", (str(latest_year),))]
    price_date = _rows("SELECT MAX(period) FROM extracted_records WHERE source = ?", (PRICE_SOURCE,))[0][0]
    forecast = [r[0] for r in _rows("SELECT DISTINCT period FROM extracted_records WHERE source = ? ORDER BY 1", (WEATHER_SOURCE,))]
    extraction = _extraction()
    crop_year = lambda y: f"{y}-{str(int(y) + 1)[2:]}"
    des_span = f"{crop_year(des_years[0])} to {crop_year(des_years[1])}" if des_years[0] else ""
    return {
        "districts": [{"lgd": r[0], "name": r[1], "short": SHORT_NAMES.get(r[1], r[1]), "abbr": ABBR.get(r[1], r[1][:3].upper()), "has_data": r[0] in with_data,
                       "col": TILE_GRID.get(r[1], (0, 0))[0], "row": TILE_GRID.get(r[1], (0, 0))[1]} for r in districts],
        "first_year": int(years[0]), "last_year": int(years[1]), "latest_year": latest_year,
        "crops": crops, "price_date": price_date, "forecast_dates": forecast,
        "sources": [
            {"name": "DES crop production statistics", "covers": f"District crop area, production and yield, {des_span}",
             "url": "https://data.desagri.gov.in/"},
            {"name": "ICRISAT District Level Database", "covers": f"Crop area, production and yield, {icrisat_years[0]} to {icrisat_years[1]}; groundwater depth to 2017",
             "url": "http://data.icrisat.org/dld/"},
            {"name": "Central Ground Water Board", "covers": "Stage of groundwater extraction, "
             + ", ".join(e["year"] for e in extraction) + "; district water-level change in monitoring wells, 2023",
             "url": "https://cgwb.gov.in/"},
            {"name": "Agmarknet", "covers": f"Mandi prices for {price_date}", "url": "https://agmarknet.gov.in/"},
            {"name": "IMD Agromet", "covers": f"District weather forecasts, {forecast[0]} to {forecast[-1]}" if forecast else "District weather forecasts",
             "url": "https://mausam.imd.gov.in/"},
            {"name": "Soil Health Card", "covers": "District soil reaction, organic carbon and nutrient status",
             "url": "https://soilhealth.dac.gov.in/"},
            {"name": "PAU Package of Practices", "covers": "Recommended varieties, Rabi 2025-26 and Kharif 2026; minimum support prices",
             "url": "https://www.pau.edu/"},
        ],
    }


def _where(lgd: Optional[int]) -> tuple:
    return ("AND location_lgd = ?", (lgd,)) if lgd else ("", ())


def _crop_table(lgd: Optional[int], year: int) -> List[Dict[str, Any]]:
    clause, params = _where(lgd)
    rows = _rows(
        f"SELECT crop, variable, SUM(value) FROM extracted_records WHERE {CROP_FILTER} AND period = ? "
        f"AND variable IN ('AREA', 'PRODUCTION') {clause} GROUP BY crop, variable", (str(year), *params))
    table: Dict[str, Dict[str, float]] = {}
    for crop, variable, total in rows:
        table.setdefault(crop, {})[variable.lower()] = total or 0.0
    out = []
    for crop, values in table.items():
        area, production = values.get("area", 0.0), values.get("production", 0.0)
        if area <= 0:
            continue
        if crop in NO_TONNAGE:
            production = 0.0
        out.append({"crop": crop, "area_ha": round(area), "production_t": round(production) if production else None,
                    "yield_kg_ha": round(production / area * 1000) if production else None})
    return sorted(out, key=lambda r: -r["area_ha"])


def _series(lgd: Optional[int], crop: str) -> List[Dict[str, Any]]:
    clause, params = _where(lgd)
    rows = _rows(
        f"SELECT period, variable, SUM(value) FROM extracted_records WHERE {CROP_FILTER} AND crop = ? "
        f"AND variable IN ('AREA', 'PRODUCTION') {clause} GROUP BY period, variable ORDER BY period", (crop, *params))
    by_year: Dict[int, Dict[str, float]] = {}
    for period, variable, total in rows:
        by_year.setdefault(int(period), {})[variable.lower()] = total or 0.0
    out = []
    for year, values in sorted(by_year.items()):
        area, production = values.get("area", 0.0), 0.0 if crop in NO_TONNAGE else values.get("production", 0.0)
        out.append({"year": year, "source": "DES" if year >= DES_FIRST_YEAR else "ICRISAT", "area_ha": round(area), "production_t": round(production) if production else None,
                    "yield_kg_ha": round(production / area * 1000) if area > 0 and production > 0 else None})
    return out


def _groundwater(lgd: Optional[int]) -> List[Dict[str, Any]]:
    clause, params = _where(lgd)
    rows = _rows(
        f"SELECT period, AVG(value), COUNT(DISTINCT location_lgd) FROM extracted_records WHERE source = ? AND variable = ? "
        f"{clause} GROUP BY period ORDER BY period", (WATER_SOURCE, WATER_VARIABLE, *params))
    return [{"year": int(r[0]), "depth_m": round(r[1], 2), "districts": r[2]} for r in rows]


@lru_cache(maxsize=1)
def _extraction() -> List[Dict[str, Any]]:
    """State stage of groundwater extraction (annual extraction / extractable resource), one row per assessment."""
    rows = _rows("SELECT period, value, variety_or_context FROM extracted_records WHERE source = ? "
                 "AND variable = 'GROUNDWATER_STAGE_OF_EXTRACTION' AND location_lgd = ? ORDER BY period", (CGWB_SOURCE, STATE_LGD))
    out = []
    for period, value, context in rows:
        note, _, url = (context or "").rpartition("; ")
        out.append({"year": period, "percent": round(value, 2), "source": note, "url": url})
    return out


def _wells(lgd: Optional[int]) -> Optional[Dict[str, Any]]:
    """Share of CGWB monitoring wells whose water level fell (post-monsoon 2023 against the 2013-22 mean)."""
    rows = _rows("SELECT period, variable, value, variety_or_context FROM extracted_records WHERE source = ? "
                 "AND variable IN ('GROUNDWATER_WELLS_FALLING_PCT', 'GROUNDWATER_WELLS_RISING_PCT') AND location_lgd = ?",
                 (CGWB_SOURCE, lgd or STATE_LGD))
    if not rows:
        return None
    values = {r[1]: r[2] for r in rows}
    context = rows[0][3] or ""
    count = context.split(";")[0]
    return {"year": rows[0][0], "falling_pct": values.get("GROUNDWATER_WELLS_FALLING_PCT"),
            "rising_pct": values.get("GROUNDWATER_WELLS_RISING_PCT"), "wells": count,
            "url": context.rpartition("; ")[2]}


def _prices(lgd: Optional[int]) -> List[Dict[str, Any]]:
    clause, params = _where(lgd)
    rows = _rows(
        f"SELECT crop, variety_or_context, location_name, period, "
        f"MAX(CASE WHEN variable = 'MANDI_MODAL_PRICE' THEN value END), MAX(CASE WHEN variable = 'MANDI_MIN_PRICE' THEN value END), "
        f"MAX(CASE WHEN variable = 'MANDI_MAX_PRICE' THEN value END) FROM extracted_records WHERE source = ? {clause} "
        f"GROUP BY crop, variety_or_context, location_name, period ORDER BY crop, location_name", (PRICE_SOURCE, *params))
    return [{"commodity": r[0], "market": (r[1] or "").split(";")[0], "district": r[2], "date": r[3],
             "modal": r[4], "min": r[5], "max": r[6]} for r in rows][:120]


def _weather(lgd: Optional[int]) -> List[Dict[str, Any]]:
    """Forecast days for a district, or the average over all districts for the state view."""
    clause, params = _where(lgd)
    rows = _rows(
        f"SELECT period, variable, AVG(value), COUNT(DISTINCT location_lgd) FROM extracted_records WHERE source = ? {clause} "
        f"GROUP BY period, variable ORDER BY period", (WEATHER_SOURCE, *params))
    days: Dict[str, Dict[str, Any]] = {}
    keys = {"TEMP_MAX_FORECAST": "tmax", "TEMP_MIN_FORECAST": "tmin", "RAINFALL_FORECAST": "rain_mm", "RELATIVE_HUMIDITY_MAX": "humidity"}
    for period, variable, value, districts in rows:
        day = days.setdefault(period, {"date": period, "districts": districts})
        if variable in keys and value is not None:
            day[keys[variable]] = round(value, 1)
    return list(days.values())


@lru_cache(maxsize=1)
def _soil_cards() -> List[Dict[str, Any]]:
    path = ROOT / "data" / "soil_health_card_punjab.json"
    if not path.exists():
        return []
    from agents.unified_store import resolve_district

    cards = []
    for row in json.loads(path.read_text(encoding="utf-8")):
        resolved = resolve_district(row.get("district_name"))
        if resolved:
            cards.append({"lgd": resolved[0], "district": resolved[1], "year": row.get("year"), "ph": row.get("soil_ph"),
                          "organic_carbon_pct": row.get("organic_carbon_pct"), "nitrogen": row.get("nitrogen_status"),
                          "phosphorus": row.get("phosphorus_status"), "potassium": row.get("potassium_status"),
                          "zinc": row.get("zinc_micronutrient_status")})
    return cards


def _soil(lgd: Optional[int]) -> Optional[Dict[str, Any]]:
    cards = _soil_cards()
    if lgd:
        return next((c for c in cards if c["lgd"] == lgd), None)
    if not cards:
        return None
    def common(key: str) -> str:
        values = [c[key] for c in cards if c.get(key)]
        return max(set(values), key=values.count) if values else "n/a"
    return {"district": "Punjab", "year": cards[0]["year"], "districts": len(cards),
            "ph": round(sum(c["ph"] for c in cards) / len(cards), 1),
            "organic_carbon_pct": round(sum(c["organic_carbon_pct"] for c in cards) / len(cards), 2),
            "nitrogen": common("nitrogen"), "phosphorus": common("phosphorus"), "potassium": common("potassium"), "zinc": common("zinc")}


def _soil_districts() -> List[Dict[str, Any]]:
    return [{k: c[k] for k in ("lgd", "district", "year", "ph", "organic_carbon_pct", "nitrogen", "phosphorus", "potassium", "zinc")}
            for c in sorted(_soil_cards(), key=lambda c: c["district"])]


def _map(year: int) -> Dict[str, Dict[str, Optional[float]]]:
    """Per-district values for the tile map, keyed by measure then LGD code."""
    out: Dict[str, Dict[str, Optional[float]]] = {"wheat_yield": {}, "rice_yield": {}, "cropped_area": {}, "groundwater": {},
                                                  "wells_falling": {}, "soil_oc": {}}
    rows = _rows(
        f"SELECT location_lgd, crop, variable, SUM(value) FROM extracted_records WHERE {CROP_FILTER} AND period = ? "
        "AND variable IN ('AREA', 'PRODUCTION') GROUP BY 1, 2, 3", (str(year),))
    area: Dict[tuple, float] = {}
    production: Dict[tuple, float] = {}
    for lgd, crop, variable, total in rows:
        (area if variable == "AREA" else production)[(lgd, crop)] = total or 0.0
    for (lgd, crop), hectares in area.items():
        out["cropped_area"][str(lgd)] = round(out["cropped_area"].get(str(lgd), 0) + hectares)
        key = {"Wheat": "wheat_yield", "Rice (Paddy)": "rice_yield"}.get(crop)
        if key and hectares > 0 and production.get((lgd, crop)):
            out[key][str(lgd)] = round(production[(lgd, crop)] / hectares * 1000)
    for lgd, depth in _rows(
            "SELECT r.location_lgd, r.value FROM extracted_records r JOIN (SELECT location_lgd, MAX(period) AS p FROM extracted_records "
            "WHERE source = ? AND variable = ? GROUP BY 1) latest ON latest.location_lgd = r.location_lgd AND latest.p = r.period "
            "WHERE r.source = ? AND r.variable = ?", (WATER_SOURCE, WATER_VARIABLE, WATER_SOURCE, WATER_VARIABLE)):
        out["groundwater"][str(lgd)] = round(depth, 1)
    for lgd, pct in _rows("SELECT location_lgd, value FROM extracted_records WHERE source = ? AND variable = 'GROUNDWATER_WELLS_FALLING_PCT' "
                          "AND location_lgd != ?", (CGWB_SOURCE, STATE_LGD)):
        out["wells_falling"][str(lgd)] = round(pct, 1)
    for card in _soil_cards():
        if card.get("organic_carbon_pct") is not None:
            out["soil_oc"][str(card["lgd"])] = card["organic_carbon_pct"]
    return out


@lru_cache(maxsize=1)
def recommendations() -> Dict[str, Any]:
    varieties = _rows(
        "SELECT crop, variety_or_context, value, source, source_locator FROM extracted_records "
        "WHERE variable = 'VARIETY_POTENTIAL_YIELD' AND is_missing = 0 AND value BETWEEN 1 AND 150000 ORDER BY crop, value DESC")
    msp = _rows(
        "SELECT crop, variety_or_context, period, value FROM extracted_records WHERE variable = 'MSP_PRICE' AND is_missing = 0 "
        "ORDER BY crop, variety_or_context, period")
    latest: Dict[tuple, sqlite3.Row] = {}
    for row in msp:
        latest[(row[0], row[1])] = row  # ordered by period, so the last one wins

    # The handbook parser sometimes files a fodder variety under the wrong crop. Keep one entry per
    # variety and drop yields far above the crop's median, so the public list shows nothing implausible.
    by_crop: Dict[str, List[sqlite3.Row]] = {}
    for row in varieties:
        by_crop.setdefault(row[0], []).append(row)
    kept = []
    for crop, rows in by_crop.items():
        values = sorted(r[2] for r in rows)
        median = values[len(values) // 2]
        seen = set()
        for r in rows:
            base = r[1].split("(")[0].strip().lower()
            if r[2] > 2.5 * median or base in seen or "pdf_page=" not in r[4]:
                continue
            seen.add(base)
            kept.append({"crop": crop, "variety": r[1], "yield_kg_ha": round(r[2]),
                         "season": "Rabi 2025-26" if "Rabi" in r[3] else "Kharif 2026",
                         "page": r[4].split("pdf_page=")[1].split(";")[0]})
    return {"varieties": kept,
            "msp": [{"crop": r[0], "grade": r[1], "season": r[2], "price": r[3]} for r in latest.values()]}


@lru_cache(maxsize=256)
def overview(lgd: Optional[int], crop: str) -> Dict[str, Any]:
    info = meta()
    year = info["latest_year"]
    crop = crop if crop in info["crops"] else "Wheat"
    name = next((d["name"] for d in info["districts"] if d["lgd"] == lgd), "Punjab") if lgd else "Punjab"
    table = _crop_table(lgd, year)
    earlier = {r["crop"]: r for r in _crop_table(lgd, year - 10)}
    by_crop = {r["crop"]: r for r in table}
    water = _groundwater(lgd)

    def change(now: Optional[float], before: Optional[float]) -> Optional[float]:
        return round((now - before) / before * 100, 1) if now and before else None

    # Compare area only over crops reported in both years (DES lists more crops than ICRISAT).
    common = [c for c in by_crop if c in earlier]
    kpis = [{"id": "area", "label": "Area under tracked crops", "value": sum(r["area_ha"] for r in table), "unit": "ha",
             "change_pct": change(sum(by_crop[c]["area_ha"] for c in common), sum(earlier[c]["area_ha"] for c in common)), "year": year}]
    for crop_name in HEADLINE_CROPS:
        row, old = by_crop.get(crop_name), earlier.get(crop_name)
        label = "Rice" if crop_name.startswith("Rice") else crop_name
        kpis.append({"id": f"{label.lower()}_production", "label": f"{label} production", "value": row["production_t"] if row else None,
                     "unit": "tonnes", "change_pct": change(row and row["production_t"], old and old["production_t"]), "year": year})
        kpis.append({"id": f"{label.lower()}_yield", "label": f"{label} yield", "value": row["yield_kg_ha"] if row else None,
                     "unit": "kg/ha", "change_pct": change(row and row["yield_kg_ha"], old and old["yield_kg_ha"]), "year": year})
    if water:
        last = water[-1]
        before = next((w for w in water if w["year"] == last["year"] - 10), None)
        kpis.append({"id": "groundwater", "label": "Depth to groundwater", "value": last["depth_m"], "unit": "m",
                     "change_pct": change(last["depth_m"], before and before["depth_m"]), "year": last["year"], "lower_is_better": True})
    extraction, wells = _extraction(), _wells(lgd)
    if extraction and not lgd:
        last, first = extraction[-1], extraction[0]
        kpis.append({"id": "extraction", "label": "Groundwater drawn vs extractable recharge", "value": last["percent"], "unit": "%",
                     "change_pct": round(last["percent"] - first["percent"], 1), "change_unit": "points",
                     "compare": first["year"], "year": int(last["year"]), "lower_is_better": True})
    if wells:
        kpis.append({"id": "wells_falling", "label": "Monitoring wells with falling water", "value": wells["falling_pct"], "unit": "%",
                     "change_pct": None, "year": int(wells["year"]), "lower_is_better": True})
    return {
        "selection": {"lgd": lgd or STATE_LGD, "name": name, "is_state": not lgd},
        "year": year, "compare_year": year - 10, "kpis": kpis, "crop_mix": table,
        "series": {"crop": crop, "points": _series(lgd, crop)},
        "groundwater": water, "prices": _prices(lgd), "map": _map(year) if not lgd else None,
        "weather": _weather(lgd), "soil": _soil(lgd), "soil_districts": _soil_districts(),
        "extraction": extraction, "wells": wells,
    }
