import os
import re
import json
import uuid
import sqlite3
import difflib
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from dataclasses import dataclass, asdict
from typing import List, Dict, Any, Optional, Tuple

try:
    from langsmith import traceable
except ImportError:
    def traceable(*args, **kwargs):
        def decorator(func):
            return func
        return decorator


# =====================================================================
# 1. FIXED RULES: PUNJAB 23 DISTRICTS LGD CODES, CROPS & UNIT CONVERSIONS
# =====================================================================

PUNJAB_STATE_LGD = 3

PUNJAB_DISTRICT_LGD: Dict[str, int] = {
    "State": 3,
    "Punjab": 3,
    "Amritsar": 27,
    "Bathinda": 28,
    "Faridkot": 29,
    "Fatehgarh Sahib": 30,
    "Firozpur": 31,
    "Gurdaspur": 32,
    "Hoshiarpur": 33,
    "Jalandhar": 34,
    "Kapurthala": 35,
    "Ludhiana": 37,
    "Mansa": 38,
    "Moga": 39,
    "Sri Muktsar Sahib": 40,
    "Patiala": 41,
    "Rupnagar": 42,
    "Sangrur": 43,
    "Shaheed Bhagat Singh Nagar": 44,
    "Tarn Taran": 45,
    "Barnala": 604,
    "Sahibzada Ajit Singh Nagar": 605,
    "Fazilka": 650,
    "Pathankot": 651,
    "Malerkotla": 754,
}

# Ordered list of all 23 canonical Punjab districts for automatic multi-district IMD scraping
ALL_23_PUNJAB_DISTRICTS: List[str] = [
    k for k in PUNJAB_DISTRICT_LGD.keys() if k not in ("State", "Punjab")
]

DISTRICT_ALIASES: Dict[str, str] = {
    "ferozepur": "Firozpur",
    "ferozpur": "Firozpur",
    "s.a.s. nagar": "Sahibzada Ajit Singh Nagar",
    "sas nagar": "Sahibzada Ajit Singh Nagar",
    "mohali": "Sahibzada Ajit Singh Nagar",
    "s.b.s. nagar": "Shaheed Bhagat Singh Nagar",
    "sbs nagar": "Shaheed Bhagat Singh Nagar",
    "nawanshahr": "Shaheed Bhagat Singh Nagar",
    "ropar": "Rupnagar",
    "muktsar": "Sri Muktsar Sahib",
    "sri-muktsar-sahib": "Sri Muktsar Sahib",
    "bhatinda": "Bathinda",
    "state": "Punjab",
    "entire state": "Punjab",
}

WEB_CROP_SYNONYMS: Dict[str, str] = {
    "wheat": "Wheat",
    "ਕਣਕ": "Wheat",
    "rice": "Rice (Paddy)",
    "paddy": "Rice (Paddy)",
    "ਝੋਨਾ": "Rice (Paddy)",
    "cotton": "Cotton",
    "ਨਰਮਾ": "Cotton",
    "maize": "Maize",
    "ਮੱਕੀ": "Maize",
    "sugarcane": "Sugarcane",
    "ਗੰਨਾ": "Sugarcane",
    "barley": "Barley",
    "ਜੌਂ": "Barley",
    "mustard": "Rapeseed & Mustard",
    "rapeseed": "Rapeseed & Mustard",
    "raya": "Rapeseed & Mustard",
    "gobhi sarson": "Rapeseed & Mustard",
    "sarson": "Rapeseed & Mustard",
    "ਸਰ੍ਹੋਂ": "Rapeseed & Mustard",
    "gram": "Gram",
    "chickpea": "Gram",
    "ਛੋਲੇ": "Gram",
    "lentil": "Lentil",
    "moong": "Summer Moong",
    "sunflower": "Sunflower",
    "berseem": "Fodder Crops",
    "kinnow": "Kinnow",
    "citrus": "Kinnow",
}

MISSING_TOKENS = {"", "-", "--", "na", "n/a", "nr", "nil", "none", "null"}


# =====================================================================
# 2. DATA SCHEMA & VALIDATION (Shared DB `db/punjab_agri.db` -> M14-M17)
# =====================================================================

@dataclass
class WebExtractedRecord:
    source: str
    run_id: str
    source_locator: str
    crop: str
    period: str
    variable: str
    unit: str
    source_type: str = "Web"
    agent: str = "web_scraper_agent"
    variety_or_context: Optional[str] = None
    location_lgd: int = PUNJAB_STATE_LGD
    location_name: str = "Punjab"
    raw_value: Optional[str] = None
    raw_unit: Optional[str] = None
    value: Optional[float] = None
    is_missing: int = 0

    def __post_init__(self):
        if self.value is not None:
            if "TEMP" in self.variable and (self.value < -10.0 or self.value > 60.0):
                raise ValueError(f"Temperature {self.value} C out of plausible range [-10, 60]")
            elif "TEMP" not in self.variable and (self.value < 0.0 or self.value > 100000000.0):
                raise ValueError(f"Negative or implausible value {self.value} for {self.variable}")

    def model_dump(self) -> Dict[str, Any]:
        return asdict(self)


def resolve_district_lgd(raw_dist: str) -> Tuple[int, str]:
    cleaned = re.sub(r"\\s+", " ", str(raw_dist or "")).strip()
    if not cleaned:
        return PUNJAB_STATE_LGD, "Punjab"
    lower = cleaned.lower()
    if lower in DISTRICT_ALIASES:
        canon = DISTRICT_ALIASES[lower]
        return PUNJAB_DISTRICT_LGD[canon], canon
    # Sort by length descending so 'Shaheed Bhagat Singh Nagar' matches before shorter substrings
    for name in sorted(PUNJAB_DISTRICT_LGD.keys(), key=len, reverse=True):
        if name.lower() in lower:
            code = PUNJAB_DISTRICT_LGD[name]
            return code, ("Punjab" if code == 3 else name)
    matches = difflib.get_close_matches(cleaned, list(PUNJAB_DISTRICT_LGD.keys()), n=1, cutoff=0.75)
    if matches:
        m_name = matches[0]
        return PUNJAB_DISTRICT_LGD[m_name], ("Punjab" if PUNJAB_DISTRICT_LGD[m_name] == 3 else m_name)
    return PUNJAB_STATE_LGD, "Punjab"


def resolve_crop(raw_crop: str, default_crop: str = "ALL_CROPS") -> str:
    lower = str(raw_crop or "").lower()
    for token, canon in WEB_CROP_SYNONYMS.items():
        if token in lower:
            return canon
    return default_crop


# =====================================================================
# 3. ZERO-DEPENDENCY HTML DOM TABLE & TEXT PARSER
# =====================================================================

class StdlibHTMLTableAndTextParser(HTMLParser):
    """Parses all HTML <table> structures and advisory <p> blocks using Python stdlib."""
    def __init__(self):
        super().__init__()
        self.tables: List[Dict[str, Any]] = []
        self.advisories: List[Dict[str, str]] = []
        self.page_title: str = ""
        self._in_title = False
        self._in_table = False
        self._in_row = False
        self._in_cell = False
        self._in_p = False
        self._current_table_id = ""
        self._current_rows: List[List[str]] = []
        self._current_row: List[str] = []
        self._current_cell: List[str] = []
        self._current_p: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]):
        attr_dict = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "table":
            self._in_table = True
            self._current_table_id = attr_dict.get("id") or f"table_{len(self.tables)+1}"
            self._current_rows = []
        elif tag == "tr" and self._in_table:
            self._in_row = True
            self._current_row = []
        elif tag in ("td", "th") and self._in_row:
            self._in_cell = True
            self._current_cell = []
        elif tag == "p" and not self._in_table:
            self._in_p = True
            self._current_p = []

    def handle_endtag(self, tag: str):
        if tag == "title":
            self._in_title = False
        elif tag in ("td", "th") and self._in_cell:
            self._in_cell = False
            self._current_row.append(re.sub(r"\\s+", " ", "".join(self._current_cell)).strip())
        elif tag == "tr" and self._in_row:
            self._in_row = False
            if any(self._current_row):
                self._current_rows.append(self._current_row)
        elif tag == "table" and self._in_table:
            self._in_table = False
            if len(self._current_rows) >= 2:
                self.tables.append({
                    "table_id": self._current_table_id,
                    "headers": self._current_rows[0],
                    "rows": self._current_rows[1:]
                })
        elif tag == "p" and self._in_p:
            self._in_p = False
            txt = re.sub(r"\\s+", " ", "".join(self._current_p)).strip()
            if len(txt) >= 35:
                self.advisories.append({"text": txt})

    def handle_data(self, data: str):
        if self._in_title:
            self.page_title += data
        if self._in_cell:
            self._current_cell.append(data)
        if self._in_p:
            self._current_p.append(data)


# =====================================================================
# 4. WEB SCRAPER TOOLS (Decorated for LangSmith & AgentEvals)
# =====================================================================

def _resolve_snapshot_for_url(url: str) -> Optional[str]:
    """Maps PAU Farmer Portal or any of the 23 IMD District URLs to its local HTML snapshot."""
    if "farmerportal.pau.edu" in url:
        return "data/html_snapshots/farmerportal_pau_edu.html"
    if "imdagrimet.gov.in" in url:
        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        dist_list = qs.get("district", ["Ludhiana"])
        _, canon_dist = resolve_district_lgd(dist_list[0])
        slug = canon_dist.lower().replace(" ", "_")
        candidate = f"data/html_snapshots/imd_districts/imd_{slug}.html"
        if os.path.exists(candidate):
            return candidate
        return "data/html_snapshots/imdagrimet_ludhiana.html"
    return None


@traceable(run_type="tool", name="fetch_web_portal_html")
def fetch_web_portal_html(url_or_path: str, timeout_sec: int = 5) -> Dict[str, Any]:
    """
    Tool 1: Fetches HTML from a live URL or reads a local `.html` snapshot.
    Includes automatic offline snapshot fallback if the server blocks or times out!
    """
    if os.path.exists(url_or_path):
        with open(url_or_path, "r", encoding="utf-8", errors="ignore") as f:
            html_content = f.read()
        return {"source_url": url_or_path, "fetch_mode": "local_html_file", "html": html_content}

    if url_or_path.startswith(("http://", "https://")):
        try:
            req = urllib.request.Request(
                url_or_path,
                headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AgriAgentPhase2/1.0"}
            )
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                html_content = resp.read().decode("utf-8", errors="ignore")
                if "<table" in html_content.lower() or len(html_content) > 500:
                    return {"source_url": url_or_path, "fetch_mode": "live_http_get", "html": html_content}
        except Exception as exc:
            snap_path = _resolve_snapshot_for_url(url_or_path)
            if snap_path and os.path.exists(snap_path):
                with open(snap_path, "r", encoding="utf-8", errors="ignore") as f:
                    html_content = f.read()
                return {
                    "source_url": url_or_path,
                    "fetch_mode": f"offline_snapshot_fallback ({snap_path}) after {type(exc).__name__}",
                    "html": html_content,
                }
            raise RuntimeError(f"Failed to fetch {url_or_path} and no snapshot found: {exc}")

    raise FileNotFoundError(f"Invalid URL or HTML path: {url_or_path}")


@traceable(run_type="tool", name="extract_html_dom_tables_and_advisories")
def extract_html_dom_tables_and_advisories(html_content: str) -> Dict[str, Any]:
    """Tool 2: Parses all HTML DOM tables (`<table>`) and unstructured advisory paragraphs (`<p>`)."""
    parser = StdlibHTMLTableAndTextParser()
    parser.feed(html_content)
    return {
        "page_title": parser.page_title.strip(),
        "tables": parser.tables,
        "advisories": parser.advisories,
    }


# =====================================================================
# 5. MAIN WEB SCRAPER AGENT CONTROLLER (`PunjabWebScraperAgent`)
# =====================================================================

class PunjabWebScraperAgent:
    """
    Agent 3 (`web_scraper_agent`):
    Writes into the SHARED SQLite database (`db/punjab_agri.db`) alongside Agents 1, 2, and 4!
    Capabilities:
      1. Multi-Section PAU Farmer Portal Scraper (`https://farmerportal.pau.edu/`):
         - Section 1 (`#pau-farmer-table`): Variety recommendations, Seed Rate (`kg/acre`), Potential Yield (`qtl/acre` -> `kg/ha`)
         - Section 2 (`#pau-fertilizer-table`): Fertilizer & Soil Nutrient schedules (`FERTILIZER_N`, `FERTILIZER_P2O5`, `FERTILIZER_K2O`, `UREA_DOSE`, `DAP_DOSE`, `SSP_DOSE`, `MOP_DOSE`, `ZINC_SULPHATE_DOSE` in `kg/acre`)
         - Section 3 (`#pau-protection-table`): Weedicide & Plant Protection chemical dosages (`g/acre` -> `kg/acre`) and spray water volume
         - Section 4 (`#farmer-advisories`): Bilingual farmer advisory text chunks into `rag_chunks`
      2. Automated All-23-Districts IMD Agro-Met Scraper (`scrape_all_imd_punjab_districts()`):
         - Loops across all 23 Punjab districts (`Amritsar` LGD=27 through `Malerkotla` LGD=754),
           extracting 5-day weather forecast tables (`RAINFALL_FORECAST`, `TEMP_MAX_FORECAST`, `TEMP_MIN_FORECAST`, `RELATIVE_HUMIDITY_MAX`).
    """

    def __init__(self, db_path: str = "db/punjab_agri.db", llm_client: Any = None):
        self.agent_name = "web_scraper_agent"
        self.db_path = db_path
        self.llm_client = llm_client
        if os.path.dirname(self.db_path):
            os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_sqlite_db()

    def _init_sqlite_db(self) -> None:
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.executescript("""
        CREATE TABLE IF NOT EXISTS lgd_locations (
            lgd_code INTEGER PRIMARY KEY,
            canonical_name TEXT NOT NULL UNIQUE,
            admin_level TEXT NOT NULL CHECK (admin_level IN ('STATE', 'DISTRICT'))
        );

        CREATE TABLE IF NOT EXISTS extracted_records (
            record_id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            source_type TEXT NOT NULL CHECK (source_type IN ('Database', 'Document', 'Web', 'OCR_Document')),
            agent TEXT NOT NULL,
            run_id TEXT NOT NULL,
            source_locator TEXT NOT NULL,
            crop TEXT NOT NULL,
            variety_or_context TEXT,
            location_lgd INTEGER NOT NULL,
            location_name TEXT NOT NULL,
            period TEXT NOT NULL,
            variable TEXT NOT NULL,
            raw_value TEXT,
            raw_unit TEXT,
            value REAL,
            unit TEXT NOT NULL CHECK (unit IN ('kg/ha', 'ha', 'tonnes', 'INR/100kg', 'kg/acre', 'pH', 'g/kg', 'celsius', 'mm', 'percent', 'MISSING')),
            is_missing INTEGER NOT NULL DEFAULT 0 CHECK (is_missing IN (0, 1)),
            UNIQUE(source, source_locator, crop, location_lgd, period, variable),
            CHECK (is_missing = 1 OR (value IS NOT NULL AND value >= -10.0 AND value <= 100000000.0))
        );

        CREATE TABLE IF NOT EXISTS rag_chunks (
            chunk_id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            agent TEXT NOT NULL,
            run_id TEXT NOT NULL,
            source_locator TEXT NOT NULL,
            crop TEXT NOT NULL,
            language_original TEXT NOT NULL,
            text_original TEXT NOT NULL,
            text_english TEXT NOT NULL,
            UNIQUE(source, source_locator)
        );
        """)
        for name, code in PUNJAB_DISTRICT_LGD.items():
            if name == "State":
                continue
            level = "STATE" if code == 3 else "DISTRICT"
            cur.execute(
                "INSERT OR IGNORE INTO lgd_locations (lgd_code, canonical_name, admin_level) VALUES (?, ?, ?)",
                (code, name, level),
            )
        conn.commit()
        conn.close()

    def _map_portal_header_to_metric(self, header_lower: str) -> Optional[Tuple[str, str, str, float]]:
        """
        Maps PAU Farmer Portal multi-section column headers (Varieties, Fertilizers, Weedicides)
        to (variable_name, raw_unit, target_unit, conversion_multiplier).
        """
        h = header_lower.strip()
        if "seed rate" in h:
            return ("SEED_RATE", "kg/acre", "kg/acre", 1.0)
        if "yield" in h:
            raw_u = "kg/ha" if "kg/ha" in h else "qtl/acre"
            mult = 1.0 if raw_u == "kg/ha" else 247.105
            return ("VARIETY_POTENTIAL_YIELD", raw_u, "kg/ha", mult)
        if "nitrogen" in h or "n (kg" in h:
            return ("FERTILIZER_N", "kg/acre", "kg/acre", 1.0)
        if "phosphorus" in h or "p2o5" in h:
            return ("FERTILIZER_P2O5", "kg/acre", "kg/acre", 1.0)
        if "potassium" in h or "k2o" in h:
            return ("FERTILIZER_K2O", "kg/acre", "kg/acre", 1.0)
        if "urea" in h:
            return ("UREA_DOSE", "kg/acre", "kg/acre", 1.0)
        if "dap" in h:
            return ("DAP_DOSE", "kg/acre", "kg/acre", 1.0)
        if "superphosphate" in h or "ssp" in h:
            return ("SSP_DOSE", "kg/acre", "kg/acre", 1.0)
        if "potash" in h or "mop" in h:
            return ("MOP_DOSE", "kg/acre", "kg/acre", 1.0)
        if "zinc" in h:
            return ("ZINC_SULPHATE_DOSE", "kg/acre", "kg/acre", 1.0)
        if "chemical dose" in h:
            # Convert g/acre -> kg/acre (multiplier 0.001) so unit stays in allowed SQL unit list!
            if "g/acre" in h and "kg/acre" not in h:
                return ("PESTICIDE_DOSE", "g/acre", "kg/acre", 0.001)
            return ("PESTICIDE_DOSE", "kg/acre", "kg/acre", 1.0)
        if "spray water" in h:
            return ("SPRAY_WATER_VOLUME", "kg/acre", "kg/acre", 1.0)
        return None

    @traceable(run_type="chain", name="PunjabWebScraperAgent.scrape_and_extract")
    def scrape_and_extract(
        self,
        url_or_path: str,
        source_name: str = "PAU_Farmer_Portal",
        default_period: str = "2025-26",
    ) -> Dict[str, Any]:
        run_id = str(uuid.uuid4())
        trace_log: List[str] = []
        validated_records: List[Dict[str, Any]] = []
        quarantined_records: List[Dict[str, Any]] = []
        advisory_chunks: List[Dict[str, Any]] = []

        trace_log.append(f"[1. SOURCE INPUT] url_or_path='{url_or_path}', source='{source_name}'")
        trace_log.append(
            "[2. AGENT DECISION] Detected HTML/Web Portal input -> Invoking `fetch_web_portal_html` "
            "followed by `extract_html_dom_tables_and_advisories` across all page sections."
        )

        trace_log.append(f"[3a. TOOL INVOCATION] fetch_web_portal_html(url_or_path='{url_or_path}')")
        fetch_res = fetch_web_portal_html(url_or_path)
        trace_log.append(
            f"[4a. TOOL RESULT] Fetched {len(fetch_res['html'])} bytes via mode='{fetch_res['fetch_mode']}'."
        )

        trace_log.append("[3b. TOOL INVOCATION] extract_html_dom_tables_and_advisories(html_content=...)")
        dom_data = extract_html_dom_tables_and_advisories(fetch_res["html"])
        trace_log.append(
            f"[4b. TOOL RESULT] Page Title='{dom_data['page_title']}' | "
            f"Found {len(dom_data['tables'])} HTML table(s) & {len(dom_data['advisories'])} advisory block(s)."
        )

        page_lgd, page_dist = resolve_district_lgd(dom_data["page_title"])

        for tbl in dom_data["tables"]:
            t_id = tbl["table_id"]
            headers = [h.strip() for h in tbl["headers"]]
            headers_lower = [h.lower() for h in headers]

            # PATTERN A: IMD Agro-Met 5-Day Weather Forecast Table
            if headers_lower and "parameter" in headers_lower[0] and any(re.match(r"^\\d{4}-\\d{2}-\\d{2}$", h) for h in headers[1:]):
                param_map = {
                    "rainfall": ("RAINFALL_FORECAST", "mm", "mm", 1.0),
                    "tmax": ("TEMP_MAX_FORECAST", "°C", "celsius", 1.0),
                    "tmin": ("TEMP_MIN_FORECAST", "°C", "celsius", 1.0),
                    "rh-i": ("RELATIVE_HUMIDITY_MAX", "%", "percent", 1.0),
                    "rh-ii": ("RELATIVE_HUMIDITY_MIN", "%", "percent", 1.0),
                }
                for r_idx, row in enumerate(tbl["rows"], start=1):
                    if not row:
                        continue
                    param_label = row[0].lower()
                    matched_meta = None
                    for key, meta in param_map.items():
                        if key in param_label:
                            matched_meta = meta
                            break
                    if not matched_meta:
                        continue
                    var_name, raw_u, norm_u, factor = matched_meta

                    for c_idx in range(1, min(len(headers), len(row))):
                        date_str = headers[c_idx].strip()
                        cell_val = row[c_idx].strip()
                        locator = f"url={url_or_path}#table={t_id};row={r_idx};col={c_idx+1};date={date_str}"
                        try:
                            if cell_val.lower() in MISSING_TOKENS:
                                rec = WebExtractedRecord(
                                    source=source_name, run_id=run_id, source_locator=locator,
                                    crop="ALL_CROPS", variety_or_context="IMD 5-Day Agromet Forecast",
                                    location_lgd=page_lgd, location_name=page_dist,
                                    period=date_str, variable=var_name,
                                    raw_value=cell_val, raw_unit=raw_u, value=None, unit="MISSING", is_missing=1
                                )
                            else:
                                f_val = round(float(cell_val) * factor, 2)
                                rec = WebExtractedRecord(
                                    source=source_name, run_id=run_id, source_locator=locator,
                                    crop="ALL_CROPS", variety_or_context="IMD 5-Day Agromet Forecast",
                                    location_lgd=page_lgd, location_name=page_dist,
                                    period=date_str, variable=var_name,
                                    raw_value=cell_val, raw_unit=raw_u, value=f_val, unit=norm_u, is_missing=0
                                )
                            validated_records.append(rec.model_dump())
                        except Exception as exc:
                            quarantined_records.append({
                                "run_id": run_id, "source_locator": locator, "raw_cell": cell_val, "error": str(exc)
                            })

            # PATTERN B: PAU Farmer Portal Multi-Section Tables (Varieties, Fertilizers, Plant Protection)
            else:
                col_map: Dict[int, Tuple[str, str, str, float]] = {}
                crop_col, ctx_col, dist_col, period_col = 0, 1, None, None
                for i, h in enumerate(headers_lower):
                    if "crop" in h or "ਫ਼ਸਲ" in h:
                        crop_col = i
                    elif any(k in h for k in ["variety", "ਕਿਸਮ", "fertility", "pest", "weed"]):
                        ctx_col = i
                    elif "district" in h or "region" in h:
                        dist_col = i
                    elif "season" in h or "period" in h or "year" in h:
                        period_col = i
                    else:
                        mapped_metric = self._map_portal_header_to_metric(h)
                        if mapped_metric:
                            col_map[i] = mapped_metric

                for r_idx, row in enumerate(tbl["rows"], start=1):
                    if not row:
                        continue
                    c_name = resolve_crop(row[crop_col] if crop_col < len(row) else "Wheat", default_crop="Wheat")
                    v_ctx = row[ctx_col] if (ctx_col is not None and ctx_col < len(row)) else "PAU Portal Recommendation"
                    d_raw = row[dist_col] if (dist_col is not None and dist_col < len(row)) else page_dist
                    loc_lgd, loc_name = resolve_district_lgd(d_raw)
                    row_period = row[period_col] if (period_col is not None and period_col < len(row)) else default_period

                    for c_idx, (var_name, r_unit, t_unit, mult) in col_map.items():
                        if c_idx >= len(row):
                            continue
                        cell_val = row[c_idx].strip()
                        locator = f"url={url_or_path}#table={t_id};row={r_idx};col={c_idx+1};context={v_ctx}"
                        try:
                            if cell_val.lower() in MISSING_TOKENS:
                                rec = WebExtractedRecord(
                                    source=source_name, run_id=run_id, source_locator=locator,
                                    crop=c_name, variety_or_context=v_ctx,
                                    location_lgd=loc_lgd, location_name=loc_name,
                                    period=row_period, variable=var_name,
                                    raw_value=cell_val, raw_unit=r_unit, value=None, unit="MISSING", is_missing=1
                                )
                            else:
                                f_val = round(float(cell_val.replace(",", "")) * mult, 4)
                                rec = WebExtractedRecord(
                                    source=source_name, run_id=run_id, source_locator=locator,
                                    crop=c_name, variety_or_context=v_ctx,
                                    location_lgd=loc_lgd, location_name=loc_name,
                                    period=row_period, variable=var_name,
                                    raw_value=cell_val, raw_unit=r_unit, value=f_val, unit=t_unit, is_missing=0
                                )
                            validated_records.append(rec.model_dump())
                        except Exception as exc:
                            quarantined_records.append({
                                "run_id": run_id,
                                "source_locator": locator,
                                "crop": c_name,
                                "context": v_ctx,
                                "variable": var_name,
                                "raw_cell": cell_val,
                                "error": str(exc),
                            })

        for a_idx, adv in enumerate(dom_data["advisories"], start=1):
            txt = adv["text"]
            c_name = resolve_crop(txt, default_crop="ALL_CROPS")
            has_gurmukhi = bool(re.search(r"[\\u0A00-\\u0A7F]", txt))
            locator = f"url={url_or_path}#advisory_p={a_idx}"
            advisory_chunks.append({
                "source": source_name,
                "agent": self.agent_name,
                "run_id": run_id,
                "source_locator": locator,
                "crop": c_name,
                "language_original": "Punjabi/Bilingual" if has_gurmukhi else "English",
                "text_original": txt,
                "text_english": txt,
            })

        self._save_to_sqlite(validated_records, advisory_chunks)

        trace_log.append(
            f"[5. PROCESSED OUTPUT] Saved {len(validated_records)} normalized Web records & "
            f"{len(advisory_chunks)} advisory chunk(s) to shared SQLite DB (`{self.db_path}`) | "
            f"Quarantined {len(quarantined_records)} error cell(s)."
        )
        return {
            "run_id": run_id,
            "agent": self.agent_name,
            "source": source_name,
            "trace_log": trace_log,
            "validated_records": validated_records,
            "advisory_chunks": advisory_chunks,
            "quarantined_records": quarantined_records,
        }

    @traceable(run_type="chain", name="PunjabWebScraperAgent.scrape_all_imd_punjab_districts")
    def scrape_all_imd_punjab_districts(
        self,
        districts: Optional[List[str]] = None,
        language: str = "English",
        source_name: str = "IMD_Agromet_Portal_All_Districts",
    ) -> Dict[str, Any]:
        """
        Automatically iterates across all 23 Punjab districts (or a specified subset),
        constructing the IMD Agro-Met URL for each district, scraping its 5-day forecast table
        and district advisory, and committing all records to the shared `db/punjab_agri.db`.
        """
        target_districts = districts if districts is not None else ALL_23_PUNJAB_DISTRICTS
        batch_run_id = str(uuid.uuid4())
        total_records: List[Dict[str, Any]] = []
        total_chunks: List[Dict[str, Any]] = []
        district_summaries: List[Dict[str, Any]] = []

        for dist in target_districts:
            encoded_dist = urllib.parse.quote(dist)
            url = (
                f"https://imdagrimet.gov.in/Services/DistrictBulletin.php"
                f"?state=Punjab&district={encoded_dist}&language={language}"
            )
            res = self.scrape_and_extract(url_or_path=url, source_name=source_name)
            total_records.extend(res["validated_records"])
            total_chunks.extend(res["advisory_chunks"])
            lgd_code, canon_name = resolve_district_lgd(dist)
            district_summaries.append({
                "district": canon_name,
                "lgd_code": lgd_code,
                "url": url,
                "records_extracted": len(res["validated_records"]),
            })

        return {
            "batch_run_id": batch_run_id,
            "agent": self.agent_name,
            "districts_scraped_count": len(target_districts),
            "total_weather_records_saved": len(total_records),
            "total_advisory_chunks_saved": len(total_chunks),
            "district_summaries": district_summaries,
        }

    def _save_to_sqlite(self, records: List[Dict[str, Any]], chunks: List[Dict[str, Any]]) -> None:
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        for r in records:
            cur.execute("""
                INSERT INTO extracted_records (
                    source, source_type, agent, run_id, source_locator,
                    crop, variety_or_context, location_lgd, location_name,
                    period, variable, raw_value, raw_unit, value, unit, is_missing
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source, source_locator, crop, location_lgd, period, variable)
                DO UPDATE SET
                    value = excluded.value,
                    unit = excluded.unit,
                    run_id = excluded.run_id
            """, (
                r["source"], r["source_type"], r["agent"], r["run_id"], r["source_locator"],
                r["crop"], r["variety_or_context"], r["location_lgd"], r["location_name"],
                r["period"], r["variable"], r["raw_value"], r["raw_unit"],
                r["value"], r["unit"], r["is_missing"]
            ))

        for c in chunks:
            cur.execute("""
                INSERT INTO rag_chunks (
                    source, agent, run_id, source_locator, crop,
                    language_original, text_original, text_english
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source, source_locator) DO UPDATE SET
                    text_english = excluded.text_english,
                    run_id = excluded.run_id
            """, (
                c["source"], c["agent"], c["run_id"], c["source_locator"],
                c["crop"], c["language_original"], c["text_original"], c["text_english"]
            ))
        conn.commit()
        conn.close()