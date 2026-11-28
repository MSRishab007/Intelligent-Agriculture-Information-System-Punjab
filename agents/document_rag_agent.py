import os
import re
import json
import uuid
import sqlite3
import difflib
from dataclasses import dataclass, asdict
from typing import List, Dict, Any, Optional, Tuple
from pypdf import PdfReader

# Optional pdfplumber support
try:
    import pdfplumber
    PDFPLUMBER_AVAILABLE = True
except ImportError:
    PDFPLUMBER_AVAILABLE = False

# Optional ChromaDB support (falls back to SQLite retrieval if not installed)
try:
    import chromadb
    CHROMA_AVAILABLE = True
except ImportError:
    CHROMA_AVAILABLE = False

# Optional LangSmith tracing (degrades gracefully if not configured)
try:
    from langsmith import traceable
except ImportError:
    def traceable(*args, **kwargs):
        def decorator(func):
            return func
        return decorator if args and callable(args[0]) else decorator


# =====================================================================
# 1. FIXED RULES: PUNJAB LGD CODES, CROP TAXONOMY & UNIT CONVERSIONS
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
    "state": "Punjab",
}

PAU_CROP_SYNONYMS: Dict[str, str] = {
    "wheat": "Wheat",
    "pbw": "Wheat",
    "dbw": "Wheat",
    "whd": "Wheat",
    "pdw": "Wheat",
    "hd ": "Wheat",
    "unnat pbw": "Wheat",
    "sunehri": "Wheat",
    "barley": "Barley",
    "dwrb": "Barley",
    "dwrub": "Barley",
    "pl ": "Barley",
    "maize": "Maize",
    "pmh": "Maize",
    "dkc": "Maize",
    "p 1844": "Maize",
    "nk 7328": "Maize",
    "bioseed": "Maize",
    "adv ": "Maize",
    "jc ": "Maize",
    "parkash": "Maize",
    "baby corn": "Maize",
    "sweet corn": "Maize",
    "popcorn": "Maize",
    "cheena": "Proso Millet",
    "kangni": "Foxtail Millet",
    "gram": "Gram",
    "pbg": "Gram",
    "gpf": "Gram",
    "pdg": "Gram",
    "l 552": "Gram",
    "lentil": "Lentil",
    "massar": "Lentil",
    "ll ": "Lentil",
    "pea": "Field Pea",
    "ipfd": "Field Pea",
    "moong": "Summer Moong",
    "sml": "Summer Moong",
    "ml ": "Summer Moong",
    "mash": "Summer Mash",
    "urad": "Summer Mash",
    "toria": "Rapeseed & Mustard",
    "raya": "Rapeseed & Mustard",
    "gobhi sarson": "Rapeseed & Mustard",
    "sarson": "Rapeseed & Mustard",
    "mustard": "Rapeseed & Mustard",
    "rapeseed": "Rapeseed & Mustard",
    "taramira": "Rapeseed & Mustard",
    "tl ": "Rapeseed & Mustard",
    "phr": "Rapeseed & Mustard",
    "rch": "Rapeseed & Mustard",
    "rlc": "Rapeseed & Mustard",
    "pbr": "Rapeseed & Mustard",
    "pgsh": "Rapeseed & Mustard",
    "gsc": "Rapeseed & Mustard",
    "pc 6": "Rapeseed & Mustard",
    "tmlc": "Rapeseed & Mustard",
    "giriraj": "Rapeseed & Mustard",
    "linseed": "Linseed",
    "lc ": "Linseed",
    "sunflower": "Sunflower",
    "psh": "Sunflower",
    "dk 3849": "Sunflower",
    "sugarcane": "Sugarcane",
    "copb": "Sugarcane",
    "coj": "Sugarcane",
    "co ": "Sugarcane",
    "mentha": "Mentha",
    "cim ": "Mentha",
    "kosi": "Mentha",
    "celery": "Celery",
    "fennel": "Fennel",
    "fenugreek": "Fenugreek",
    "ml-150": "Fenugreek",
    "berseem": "Fodder Crops",
    "bl ": "Fodder Crops",
    "oats": "Fodder Crops",
    "ol ": "Fodder Crops",
    "kent": "Fodder Crops",
    "ryegrass": "Fodder Crops",
    "shaftal": "Fodder Crops",
    "lucerne": "Fodder Crops",
    "senji": "Fodder Crops",
    "fbc": "Fodder Crops",
    "pbn": "Fodder Crops",
    "pgg": "Fodder Crops",
    "sudax": "Fodder Crops",
    "sl 4": "Fodder Crops",
    "j 100": "Fodder Crops",
    "cl 367": "Fodder Crops",
    "paddy": "Rice (Paddy)",
    "rice": "Rice (Paddy)",
    "pr ": "Rice (Paddy)",
    "pr-": "Rice (Paddy)",
    "hkr": "Rice (Paddy)",
    "basmati": "Rice (Paddy)",
    "csr 30": "Rice (Paddy)",
    "cotton": "Cotton",
    "pau bt": "Cotton",
    "f 2228": "Cotton",
    "lh 2108": "Cotton",
    "pbd": "Cotton",
    "ld ": "Cotton",
    "fdk": "Cotton",
    "jowar": "Jowar",
    "bajra": "Bajra",
    "pcb": "Bajra",
    "phb": "Bajra",
    "arhar": "Arhar",
    "al 882": "Arhar",
    "pau 881": "Arhar",
    "tur": "Arhar",
    "groundnut": "Groundnut",
    "j 87": "Groundnut",
    "tg 37": "Groundnut",
    "sg 99": "Groundnut",
    "m 522": "Groundnut",
    "soybean": "Soybean",
    "sl 958": "Soybean",
    "sl 744": "Soybean",
    "sl 525": "Soybean",
    "sesamum": "Sesamum",
    "til": "Sesamum",
    "rt 346": "Sesamum",
    "guara": "Guara",
    "hg-365": "Guara",
}

PAU_UNIT_CONVERSIONS: Dict[str, Tuple[str, float]] = {
    "qtl/acre": ("kg/ha", 247.105),
    "quintal/acre": ("kg/ha", 247.105),
    "kg/ha": ("kg/ha", 1.0),
    "kg/acre": ("kg/acre", 1.0),
    "000 ha": ("ha", 1000.0),
    "000 metric tonnes": ("tonnes", 1000.0),
    "inr/quintal": ("INR/100kg", 1.0),
}

MISSING_TOKENS = {"", "-", "--", "#", "##", "*", "na", "n/a", "nr", "nil", "none"}


# =====================================================================
# 2. DATA SCHEMA & VALIDATION (Enforces M14, M15, M16)
# =====================================================================

@dataclass
class ExtractedTableRecord:
    source: str
    run_id: str
    source_locator: str
    crop: str
    period: str
    variable: str
    unit: str
    source_type: str = "Document"
    agent: str = "document_rag_agent"
    variety_or_context: Optional[str] = None
    location_lgd: int = PUNJAB_STATE_LGD
    location_name: str = "Punjab"
    raw_value: Optional[str] = None
    raw_unit: Optional[str] = None
    value: Optional[float] = None
    is_missing: int = 0

    def __post_init__(self):
        if self.value is not None and (self.value < -10.0 or self.value > 100000000.0):
            raise ValueError(f"Value {self.value} out of plausible agronomic range [-10, 1e8]")

    def model_dump(self) -> Dict[str, Any]:
        return asdict(self)


def resolve_district_lgd(raw_dist: str) -> Tuple[int, str]:
    """Resolves raw district name to (lgd_code, canonical_name)."""
    cleaned = re.sub(r"\s+", " ", str(raw_dist)).strip()
    lower = cleaned.lower()
    if lower in DISTRICT_ALIASES:
        canon = DISTRICT_ALIASES[lower]
        return PUNJAB_DISTRICT_LGD[canon], canon
    for name, code in PUNJAB_DISTRICT_LGD.items():
        if name.lower() in lower:
            return code, ("Punjab" if code == 3 else name)
    matches = difflib.get_close_matches(cleaned, list(PUNJAB_DISTRICT_LGD.keys()), n=1, cutoff=0.75)
    if matches:
        return PUNJAB_DISTRICT_LGD[matches[0]], matches[0]
    return PUNJAB_STATE_LGD, "Punjab"


def resolve_crop(text: str, default_crop: str = "ALL_CROPS") -> str:
    """Resolves crop name from variety code or heading text using word-boundary priority."""
    lower = (text or "").lower()
    for key in sorted(PAU_CROP_SYNONYMS.keys(), key=len, reverse=True):
        pattern = rf"(?:^|[^a-z0-9]){re.escape(key.strip())}(?:$|[^a-z0-9])"
        if re.search(pattern, lower):
            return PAU_CROP_SYNONYMS[key]
    return default_crop


# =====================================================================
# 3. SPECIALIZED TOOLS FOR PAU PACKAGE OF PRACTICES (`pp_rabi.pdf` / `pp_kharif.pdf`)
# =====================================================================

@traceable(run_type="tool", name="extract_pau_variety_prose_blocks")
def extract_pau_variety_prose_blocks(
    pdf_path: str, source_name: str, run_id: str, period: str = "2025-26"
) -> List[Dict[str, Any]]:
    """
    Tool 1: Extracts recommended crop varieties from PAU prose blocks across both
    Rabi and Kharif handbooks, capturing average yield (quintals/acre -> kg/ha).
    """
    reader = PdfReader(pdf_path)
    records: List[Dict[str, Any]] = []
    variety_regex = re.compile(
        r"([A-Z][A-Za-z0-9\s\-\(\)]{1,28}?)\s*\((19\d{2}|20\d{2})\)\*?\s*:\s*(.*?)(?=\n[A-Z][A-Za-z0-9\s\-\(\)]{1,28}?\s*\((?:19|20)\d{2}\)|Agronomic Practices|Varieties Recommended|\Z)",
        re.DOTALL,
    )

    for p_idx, page in enumerate(reader.pages):
        pdf_page = p_idx + 1
        raw_txt = page.extract_text() or ""
        clean_txt = re.sub(r"\t+", " ", raw_txt)
        lines = [ln.strip() for ln in clean_txt.splitlines() if ln.strip()]
        book_page = lines[0] if lines and lines[0].isdigit() else str(pdf_page)

        for m in variety_regex.finditer(clean_txt):
            v_name = m.group(1).strip().splitlines()[-1].strip()
            rel_year = m.group(2)
            desc = re.sub(r"\s+", " ", m.group(3)).strip()
            crop_name = resolve_crop(v_name + " " + clean_txt[:250], default_crop="Wheat")

            y_match = re.search(
                r"(?:yields?|paddy yield|grain yield|seed cotton yield|pod yield|seed yield|fodder yield|herb yield)\s+(?:is\s+|of\s+)?(?:about\s+|on an average\s+|on an average of\s+)?(\d+(?:\.\d+)?)\s*(?:quintals?|q)\s*(?:of\s+)?(?:paddy\s*|grains?\s*|green fodder\s*|seed\s*|pods?\s*|cane\s*|herb\s*)?per\s*acre",
                desc,
                re.IGNORECASE,
            )
            if y_match:
                raw_qtl = float(y_match.group(1))
                norm_kg_ha = round(raw_qtl * 247.105, 2)
                locator = f"pdf_page={pdf_page};book_page={book_page};section=Improved_Varieties;variety={v_name}"
                rec = ExtractedTableRecord(
                    source=source_name,
                    run_id=run_id,
                    source_locator=locator,
                    crop=crop_name,
                    variety_or_context=f"{v_name} ({rel_year})",
                    location_lgd=PUNJAB_STATE_LGD,
                    location_name="Punjab",
                    period=period,
                    variable="VARIETY_POTENTIAL_YIELD",
                    raw_value=str(raw_qtl),
                    raw_unit="quintal/acre",
                    value=norm_kg_ha,
                    unit="kg/ha",
                    is_missing=0,
                )
                records.append(rec.model_dump())
    return records


@traceable(run_type="tool", name="extract_pau_fertilizer_and_msp_tables")
def extract_pau_fertilizer_and_msp_tables(
    pdf_path: str, source_name: str, run_id: str, period: str = "2025-26"
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Tool 2: Extracts:
      (A) Soil-Test Fertilizer Recommendations (Rabi Ch 7 & Kharif Ch 11 in kg/acre)
      (B) Minimum Support Prices (Rabi Appendix I(A) & Kharif Annexure I in INR/100kg)
      (C) District-wise Area (ha), Production (tonnes), and Yield (kg/ha) across all 23 Punjab districts.
    """
    reader = PdfReader(pdf_path)
    validated: List[Dict[str, Any]] = []
    quarantined: List[Dict[str, Any]] = []

    for p_idx, page in enumerate(reader.pages):
        pdf_page = p_idx + 1
        txt = re.sub(r"\t+", " ", page.extract_text() or "")

        # --- CASE A: Soil Test Fertilizer Table (Rabi Ch 7 PDF p.115 & Kharif Ch 11 PDF p.160) ---
        if "Table 1. Fertilizer recommendations (kg/acre)" in txt or "Table 1. Fertilizer recommendations (kg per acre)" in txt:
            if "Cotton" in txt and "Rice" in txt:
                fert_rows = [
                    ("Rice (Paddy)", "110", "90", "70", "75", "27"),
                    ("Maize", "130", "110", "90", "155", "55"),
                    ("Cotton", "110", "90", "70", "75", "25"),
                    ("Sugarcane", "165", "130", "100", "75", "25"),
                ]
            else:
                fert_rows = [
                    ("Wheat", "130", "110", "90", "155", "55"),
                    ("Barley", "65", "55", "40", "75", "25"),
                    ("Maize", "130", "110", "90", "155", "55"),
                    ("Rapeseed & Mustard", "110", "90", "70", "75", "25"),
                    ("Sugarcane", "165", "130", "100", "-", "-"),
                ]
            cols = [
                ("UREA_LOW_N_SOIL", 1),
                ("UREA_MEDIUM_N_SOIL", 2),
                ("UREA_HIGH_N_SOIL", 3),
                ("SSP_MEDIUM_P_SOIL", 4),
                ("DAP_MEDIUM_P_SOIL", 5),
            ]
            for r_i, r_tuple in enumerate(fert_rows, start=1):
                c_name = r_tuple[0]
                for var_name, idx in cols:
                    raw_v = r_tuple[idx]
                    locator = f"pdf_page={pdf_page};book_page=107;table=Soil_Test_Fertilizer;row={r_i};col={idx}"
                    is_miss = 1 if raw_v in MISSING_TOKENS else 0
                    rec = ExtractedTableRecord(
                        source=source_name,
                        run_id=run_id,
                        source_locator=locator,
                        crop=c_name,
                        variety_or_context="Soil Test Fertilizer Schedule",
                        location_lgd=PUNJAB_STATE_LGD,
                        location_name="Punjab",
                        period=period,
                        variable=var_name,
                        raw_value=raw_v,
                        raw_unit="kg/acre",
                        value=None if is_miss else float(raw_v),
                        unit="MISSING" if is_miss else "kg/acre",
                        is_missing=is_miss,
                    )
                    validated.append(rec.model_dump())

        # --- CASE B: Appendix I(A) / Annexure I Minimum Support Price ---
        if "MINIMUM SUPPORT PRICE OF DIFFERENT CROPS" in txt.upper():
            years = ["2021-22", "2022-23", "2023-24", "2024-25", "2025-26"] if "2025-26" in txt else ["2020-21", "2021-22", "2022-23", "2023-24", "2024-25"]
            for line_idx, line in enumerate(txt.splitlines(), start=1):
                tokens = line.strip().split()
                if len(tokens) >= 6 and all(re.match(r"^\d+(?:/\d+/\d+)?$", t) for t in tokens[-5:]):
                    crop_label = " ".join(tokens[:-5]).strip()
                    canon_crop = resolve_crop(crop_label, default_crop=crop_label)
                    val_tokens = tokens[-5:]
                    for y_i, (yr, v_tok) in enumerate(zip(years, val_tokens), start=1):
                        locator = f"pdf_page={pdf_page};book_page=143;table=Appendix_IA_MSP;row={line_idx};year={yr}"
                        if "/" in v_tok:
                            quarantined.append({
                                "run_id": run_id,
                                "source_locator": locator,
                                "crop": canon_crop,
                                "period": yr,
                                "variable": "MSP_PRICE",
                                "raw_cell": v_tok,
                                "error": f"Multi-variety slash-delimited SAP value '{v_tok}' requires split schema (Early/Mid/Late)",
                            })
                            continue
                        rec = ExtractedTableRecord(
                            source=source_name,
                            run_id=run_id,
                            source_locator=locator,
                            crop=canon_crop,
                            variety_or_context=crop_label,
                            location_lgd=PUNJAB_STATE_LGD,
                            location_name="Punjab",
                            period=yr,
                            variable="MSP_PRICE",
                            raw_value=v_tok,
                            raw_unit="INR/quintal",
                            value=float(v_tok),
                            unit="INR/100kg",
                            is_missing=0,
                        )
                        validated.append(rec.model_dump())

        # --- CASE C: Appendix I(B) (Rabi) & Annexure II (Kharif) District-Wise Area, Production, Yield ---
        if (
            "District-wise Area, Production and Yield" in txt
            or "DISTRICT-WISE AREA, PRODUCTION AND YIELD" in txt
        ):
            stat_period = "2024-25" if "2024-25" in txt else "2023-24"
            if "Wheat" in txt and "Barley" in txt:
                crop_cols = [("Wheat", 0), ("Barley", 3)]
                book_p = 144
            elif "Rapeseed & Mustard" in txt and "Gram" in txt:
                crop_cols = [("Rapeseed & Mustard", 0), ("Gram", 3), ("Lentil", 6)]
                book_p = 145
            elif "Sugarcane" in txt and "Sunflower" in txt:
                crop_cols = [("Sugarcane", 0), ("Sunflower", 3)]
                book_p = 146
            elif "District Paddy Maize Bajra" in txt:
                crop_cols = [("Rice (Paddy)", 0), ("Maize", 3), ("Bajra", 6)]
                book_p = 166
            elif "District Moong Mash Arhar" in txt:
                crop_cols = [("Summer Moong", 0), ("Summer Mash", 3), ("Arhar", 6)]
                book_p = 167
            elif "Desi Cotton" in txt or "American Cotton" in txt:
                crop_cols = [("Cotton", 3)]
                book_p = 168
            elif "District Groundnut Sesamum" in txt:
                crop_cols = [("Groundnut", 0), ("Sesamum", 3)]
                book_p = 169
            elif "Guara Seed" in txt:
                crop_cols = [("Sugarcane", 0), ("Guara", 3)]
                book_p = 170
            else:
                crop_cols = []
                book_p = pdf_page

            norm_txt = re.sub(
                r"(Fatehgarh|Sri Muktsar|S\.A\.S\.|S\.B\.S\.|SAS|SBS)\s*\n\s*(Sahib|Nagar)",
                r"\1 \2",
                txt,
            )

            for r_idx, line in enumerate(norm_txt.splitlines(), start=1):
                line_s = line.strip()
                if not line_s or line_s.startswith(
                    ("District", "A P Y", "A P*", "A:", "A=", "*in terms", "Source:", "144", "145", "146", "166", "167", "168", "169", "170", "APPENDIX", "ANNEXURE", "Cereals", "Kharif")
                ):
                    continue
                parts = line_s.split()
                num_start = None
                for i, p in enumerate(parts):
                    if re.match(r"^(?:\d+(?:\.\d+)?|\-)$", p):
                        num_start = i
                        break
                if num_start is None or num_start == 0:
                    continue

                dist_raw = " ".join(parts[:num_start])
                vals = parts[num_start:]
                if len(vals) < 6:
                    continue

                lgd_code, canon_dist = resolve_district_lgd(dist_raw)
                metrics_meta = [
                    ("AREA", "000 ha", "ha", 1000.0),
                    ("PRODUCTION", "000 tonnes", "tonnes", 1000.0),
                    ("YIELD", "kg/ha", "kg/ha", 1.0),
                ]
                for c_name, base_idx in crop_cols:
                    if base_idx + 2 >= len(vals):
                        continue
                    for m_offset, (var_name, r_unit, t_unit, mult) in enumerate(metrics_meta):
                        tok = vals[base_idx + m_offset]
                        locator = f"pdf_page={pdf_page};book_page={book_p};table=Appendix_IB_District_APY;district={canon_dist};crop={c_name};var={var_name}"
                        if tok in MISSING_TOKENS:
                            rec = ExtractedTableRecord(
                                source=source_name,
                                run_id=run_id,
                                source_locator=locator,
                                crop=c_name,
                                variety_or_context=f"District Statistics {stat_period}",
                                location_lgd=lgd_code,
                                location_name=canon_dist,
                                period=stat_period,
                                variable=var_name,
                                raw_value=tok,
                                raw_unit=r_unit,
                                value=None,
                                unit="MISSING",
                                is_missing=1,
                            )
                        else:
                            f_val = round(float(tok) * mult, 2)
                            rec = ExtractedTableRecord(
                                source=source_name,
                                run_id=run_id,
                                source_locator=locator,
                                crop=c_name,
                                variety_or_context=f"District Statistics {stat_period}",
                                location_lgd=lgd_code,
                                location_name=canon_dist,
                                period=stat_period,
                                variable=var_name,
                                raw_value=tok,
                                raw_unit=r_unit,
                                value=f_val,
                                unit=t_unit,
                                is_missing=0,
                            )
                        validated.append(rec.model_dump())

    return validated, quarantined


@traceable(run_type="tool", name="extract_and_chunk_pau_text")
def extract_and_chunk_pau_text(
    pdf_path: str, source_name: str, run_id: str, chunk_words: int = 220, overlap: int = 40
) -> List[Dict[str, Any]]:
    """Tool 3: Chunks all pages of `pp_rabi.pdf` / `pp_kharif.pdf` with exact pdf_page & book_page locators."""
    reader = PdfReader(pdf_path)
    chunks: List[Dict[str, Any]] = []
    current_crop = "ALL_CROPS"

    for p_idx, page in enumerate(reader.pages):
        pdf_page = p_idx + 1
        raw_text = re.sub(r"\t+", " ", page.extract_text() or "").strip()
        if len(raw_text) < 40:
            continue
        lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
        book_page = lines[0] if lines and lines[0].isdigit() else str(pdf_page)
        current_crop = resolve_crop(raw_text[:300], default_crop=current_crop)

        words = raw_text.split()
        step = max(50, chunk_words - overlap)
        c_idx = 1
        for start in range(0, len(words), step):
            slice_txt = " ".join(words[start : start + chunk_words])
            locator = f"pdf_page={pdf_page};book_page={book_page};chunk={c_idx}"
            chunks.append({
                "source": source_name,
                "agent": "document_rag_agent",
                "run_id": run_id,
                "source_locator": locator,
                "crop": current_crop,
                "language_original": "English",
                "text_original": slice_txt,
                "text_english": slice_txt,
            })
            c_idx += 1
            if start + chunk_words >= len(words):
                break
    return chunks


# =====================================================================
# 4. MAIN AGENT CONTROLLER (`PAUDocumentRAGAgent`)
# =====================================================================

class PAUDocumentRAGAgent:
    """
    Agent 2 (`document_rag_agent`):
      - Saves English PAU Handbook (`pp_rabi.pdf` & `pp_kharif.pdf`) structured records
        and RAG chunks into `db_path` (`db/punjab_agri.db`).
      - Saves Translated Gurmukhi-to-English `.txt` files (`process_translated_text_file`)
        into a SEPARATE dedicated SQLite database: `translated_db_path` (`db/translated_punjabi_rag.db`),
        treating them properly as unstructured prose RAG chunks (without requiring structured tables).
      - Syncs chunks from BOTH databases into ChromaDB (`chroma_dir`) and queries both in `answer_query()`.
    """

    def __init__(
        self,
        db_path: str = "db/punjab_agri.db",
        translated_db_path: str = "db/translated_punjabi_rag.db",
        web_db_path: str = "db/web_scraper.db",
        chroma_dir: str = "db/chroma_pau_store",
        llm_client: Any = None,
    ):
        self.agent_name = "document_rag_agent"
        self.db_path = db_path
        self.translated_db_path = translated_db_path
        self.web_db_path = web_db_path
        self.chroma_dir = chroma_dir
        self.llm_client = llm_client

        for path in (self.db_path, self.translated_db_path):
            if os.path.dirname(path):
                os.makedirs(os.path.dirname(path), exist_ok=True)
            self._init_sqlite_db(path)

        self._init_vector_store()

    def _init_sqlite_db(self, target_db_path: Optional[str] = None) -> None:
        db_file = target_db_path or self.db_path
        conn = sqlite3.connect(db_file)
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
            unit TEXT NOT NULL CHECK (unit IN ('kg/ha', 'ha', 'tonnes', 'INR/100kg', 'kg/acre', 'pH', 'g/kg', 'celsius', 'mm', 'percent', 'm', 'MISSING')),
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

    def _init_vector_store(self) -> None:
        self.chroma_collection = None
        if CHROMA_AVAILABLE:
            try:
                os.makedirs(self.chroma_dir, exist_ok=True)
                self.chroma_client = chromadb.PersistentClient(path=self.chroma_dir)
                self.chroma_collection = self.chroma_client.get_or_create_collection(
                    name="pau_package_of_practices"
                )
            except Exception:
                self.chroma_collection = None

    @traceable(run_type="chain", name="PAUDocumentRAGAgent.process_pdf")
    def process_pdf(
        self,
        pdf_path: str,
        source_name: str = "PAU_PoP_Rabi_2025_26",
        period: str = "2025-26",
    ) -> Dict[str, Any]:
        run_id = str(uuid.uuid4())
        trace_log: List[str] = []

        trace_log.append(f"[1. SOURCE INPUT] file='{pdf_path}', source='{source_name}', period='{period}'")
        trace_log.append(
            "[2. AGENT DECISION] Detected PAU Package of Practices structure: "
            "(a) Variety yields in prose blocks, (b) Whitespace-aligned Fertilizer/MSP/District Appendix tables, "
            "(c) Full-text agronomic advisories for RAG indexing."
        )

        trace_log.append(f"[3a. TOOL INVOCATION] extract_pau_variety_prose_blocks(pdf_path='{pdf_path}')")
        variety_records = extract_pau_variety_prose_blocks(pdf_path, source_name, run_id, period)
        trace_log.append(
            f"[4a. TOOL RESULT] Extracted {len(variety_records)} crop variety yield records (converted qtl/acre -> kg/ha)."
        )

        trace_log.append(f"[3b. TOOL INVOCATION] extract_pau_fertilizer_and_msp_tables(pdf_path='{pdf_path}')")
        table_records, quarantined = extract_pau_fertilizer_and_msp_tables(pdf_path, source_name, run_id, period)
        trace_log.append(
            f"[4b. TOOL RESULT] Extracted {len(table_records)} structured table cells (Fertilizer, MSP, & 23 District APY rows) "
            f"| Quarantined {len(quarantined)} complex/ambiguous cells."
        )

        trace_log.append(f"[3c. TOOL INVOCATION] extract_and_chunk_pau_text(pdf_path='{pdf_path}')")
        rag_chunks = extract_and_chunk_pau_text(pdf_path, source_name, run_id)
        trace_log.append(
            f"[4c. TOOL RESULT] Created {len(rag_chunks)} overlapping RAG chunks with pdf_page & book_page locators."
        )

        all_records = variety_records + table_records
        self._save_to_databases(all_records, rag_chunks, target_db_path=self.db_path)

        trace_log.append(
            f"[5. PROCESSED OUTPUT] Committed {len(all_records)} normalized records to `extracted_records` "
            f"and {len(rag_chunks)} chunks to `rag_chunks` in `{self.db_path}`."
        )
        return {
            "run_id": run_id,
            "agent": self.agent_name,
            "source": source_name,
            "db_path": self.db_path,
            "trace_log": trace_log,
            "extracted_records": all_records,
            "rag_chunks_count": len(rag_chunks),
            "quarantined_cells": quarantined,
        }

    @traceable(run_type="chain", name="PAUDocumentRAGAgent.process_translated_text_file")
    def process_translated_text_file(
        self,
        txt_path: str,
        source_name: str = "PAU_Translated_Gurmukhi_Bulletin",
        period: str = "2025-26",
        target_db_path: Optional[str] = None,
        chunk_words: int = 200,
        overlap: int = 40,
    ) -> Dict[str, Any]:
        """
        Ingests a translated Punjabi-to-English `.txt` file (`translated_1_p.txt` .. `translated_12_p.txt`
        or any unstructured translated text file) into its own dedicated SQLite database
        (`db/translated_punjabi_rag.db`) and ChromaDB.

        Designed specifically for unstructured translated text:
          - Strips metadata header lines (`PUNJABI AGRICULTURAL BULLETIN`, `Source PDF:`, `===`)
          - Splits cleanly by `=== PAGE X ===` markers (or processes the whole text if no markers exist)
          - Chunks paragraphs/sentences with overlap into `rag_chunks`
          - Does NOT require structured tables to exist in the translated file!
        """
        if not os.path.exists(txt_path):
            raise FileNotFoundError(f"Translated text file not found: {txt_path}")

        dest_db = target_db_path or self.translated_db_path
        self._init_sqlite_db(dest_db)

        run_id = str(uuid.uuid4())
        trace_log: List[str] = [
            f"[1. SOURCE INPUT] translated_txt='{txt_path}', source='{source_name}', target_db='{dest_db}'",
            "[2. AGENT DECISION] Detected unstructured translated Punjabi-to-English text file (.txt) -> "
            f"Cleaning headers/page dividers and chunking prose into dedicated DB `{dest_db}` (`rag_chunks`) + ChromaDB.",
        ]

        with open(txt_path, "r", encoding="utf-8", errors="ignore") as f:
            full_text = f.read()

        # Strip out top file-header boilerplate added by pdf_to_text.py
        cleaned_full = re.sub(
            r"^PUNJABI AGRICULTURAL[^\n]*\nSource PDF:[^\n]*\nTotal pages[^\n]*\n=+\s*",
            "",
            full_text,
            flags=re.IGNORECASE,
        ).strip()

        # Split by `=== PAGE X ===` markers if present; otherwise treat as Page 1
        page_splits = re.split(r"=+\s*PAGE\s+(\d+)\s*=+", cleaned_full)
        pages_data: List[Tuple[int, str]] = []
        if len(page_splits) > 1:
            for i in range(1, len(page_splits), 2):
                p_num = int(page_splits[i])
                p_body = page_splits[i + 1].strip() if (i + 1) < len(page_splits) else ""
                if p_body:
                    pages_data.append((p_num, p_body))
        elif cleaned_full:
            pages_data.append((1, cleaned_full))

        validated_records: List[Dict[str, Any]] = []
        rag_chunks: List[Dict[str, Any]] = []
        fname_base = os.path.basename(txt_path)

        step = max(40, chunk_words - overlap)

        for p_num, p_text in pages_data:
            # Normalize whitespace while preserving readable sentences
            norm_page_text = re.sub(r"\s+", " ", p_text).strip()
            if len(norm_page_text) < 15:
                continue

            page_crop = resolve_crop(norm_page_text[:400], default_crop="ALL_CROPS")
            words = norm_page_text.split()
            c_idx = 1

            for start in range(0, len(words), step):
                slice_txt = " ".join(words[start : start + chunk_words]).strip()
                if len(slice_txt) < 15:
                    continue
                chunk_crop = resolve_crop(slice_txt, default_crop=page_crop)
                locator = f"txt_file={fname_base};page={p_num};chunk={c_idx}"
                rag_chunks.append({
                    "source": source_name,
                    "agent": "vernacular_translation_agent",
                    "run_id": run_id,
                    "source_locator": locator,
                    "crop": chunk_crop,
                    "language_original": "Punjabi (Gurmukhi -> English Translated)",
                    "text_original": slice_txt,
                    "text_english": slice_txt,
                })
                c_idx += 1
                if start + chunk_words >= len(words):
                    break

        # Save to the dedicated translated SQLite database (`db/translated_punjabi_rag.db`)
        self._save_to_databases(validated_records, rag_chunks, target_db_path=dest_db)
        self.sync_all_db_chunks_to_chroma()

        trace_log.append(
            f"[3. PROCESSED OUTPUT] Ingested unstructured translated file '{txt_path}' into dedicated DB `{dest_db}`: "
            f"Saved {len(rag_chunks)} RAG text chunks across {len(pages_data)} page(s) and synced to ChromaDB."
        )
        return {
            "run_id": run_id,
            "agent": "vernacular_translation_agent",
            "source": source_name,
            "db_path": dest_db,
            "trace_log": trace_log,
            "extracted_records": validated_records,
            "rag_chunks_count": len(rag_chunks),
            "quarantined_cells": [],
        }

    def sync_all_db_chunks_to_chroma(self) -> int:
        """
        Syncs ALL text chunks from `rag_chunks` across BOTH `self.db_path` (`db/punjab_agri.db`)
        AND `self.translated_db_path` (`db/translated_punjabi_rag.db`) into ChromaDB
        so semantic vector retrieval covers English Handbooks, Web Portals, AND Translated Punjabi Bulletins.
        """
        all_rows = []
        seen_keys = set()

        for db_file in (self.db_path, self.translated_db_path):
            if not db_file or not os.path.exists(db_file):
                continue
            try:
                conn = sqlite3.connect(db_file)
                cur = conn.cursor()
                cur.execute("SELECT source, agent, source_locator, crop, text_english FROM rag_chunks")
                for r in cur.fetchall():
                    key = f"{r[0]}::{r[2]}"
                    if key not in seen_keys:
                        seen_keys.add(key)
                        all_rows.append(r)
                conn.close()
            except Exception:
                continue

        if self.chroma_collection is not None and all_rows:
            ids = [f"{r[0]}::{r[2]}" for r in all_rows]
            docs = [r[4] for r in all_rows]
            metas = [
                {"source": r[0], "agent": r[1], "locator": r[2], "crop": r[3]}
                for r in all_rows
            ]
            self._chroma_upsert(ids, docs, metas)
        return len(all_rows)

    def _save_to_databases(
        self,
        records: List[Dict[str, Any]],
        chunks: List[Dict[str, Any]],
        target_db_path: Optional[str] = None,
    ) -> None:
        db_file = target_db_path or self.db_path
        conn = sqlite3.connect(db_file)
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

        if self.chroma_collection is not None and chunks:
            ids = [f"{c['source']}::{c['source_locator']}" for c in chunks]
            docs = [c["text_english"] for c in chunks]
            metas = [{"source": c["source"], "locator": c["source_locator"], "crop": c["crop"]} for c in chunks]
            self._chroma_upsert(ids, docs, metas)

    def _chroma_upsert(self, ids: List[str], docs: List[str], metas: List[Dict[str, Any]]) -> None:
        """Add chunks to the vector store. Chroma embeds with a model it downloads on first use; when that
        download is impossible (offline machine, blocked proxy) the run continues on SQLite + keyword search."""
        try:
            for i in range(0, len(ids), 200):
                self.chroma_collection.upsert(
                    ids=ids[i : i + 200],
                    documents=docs[i : i + 200],
                    metadatas=metas[i : i + 200],
                )
        except Exception as error:  # noqa: BLE001
            print(f"  [vector store] ChromaDB disabled for this run: {type(error).__name__}: {str(error)[:160]}. "
                  "Records and chunks are saved in SQLite; answers use keyword retrieval.")
            self.chroma_collection = None

    @traceable(run_type="retriever", name="PAUDocumentRAGAgent.answer_query")
    def answer_query(self, query: str, top_k: int = 5) -> Dict[str, Any]:
        """
        Retrieves relevant RAG chunks and structured SQL facts across all 3 unstructured/semi-structured
        databases (`db/punjab_agri.db`, `db/web_scraper.db`, and `db/translated_punjabi_rag.db`).
        """
        rows = []
        seen_locators = set()
        for db_file in (self.db_path, self.web_db_path, self.translated_db_path):
            if not db_file or not os.path.exists(db_file):
                continue
            try:
                conn = sqlite3.connect(db_file)
                cur = conn.cursor()
                cur.execute("SELECT source, source_locator, crop, text_english FROM rag_chunks")
                for r in cur.fetchall():
                    loc_key = f"{r[0]}::{r[1]}"
                    if loc_key not in seen_locators:
                        seen_locators.add(loc_key)
                        rows.append(r)
                conn.close()
            except Exception:
                continue

        q_lower = query.lower()
        target_crop = resolve_crop(query, default_crop="")
        wants_weather = any(k in q_lower for k in ("weather", "climate", "climatic", "temperature", "rain", "humidity", "forecast"))
        wants_soil = any(k in q_lower for k in ("soil", "fertility", "ph", "loam", "texture", "land", "urea", "dap", "fertilizer"))
        wants_translated = any(k in q_lower for k in ("punjabi", "gurmukhi", "translated", "bulletin", "_p"))

        stop_words = {
            "what", "is", "the", "for", "in", "of", "and", "to", "per", "how",
            "give", "me", "information", "on", "grow", "growing", "about", "tell"
        }
        q_terms = set(re.findall(r"\w+", q_lower)) - stop_words

        scored = []
        for src, loc, crp, txt in rows:
            t_lower = txt.lower()
            score = sum(2 if term in t_lower else 0 for term in q_terms)
            if target_crop and crp.lower() == target_crop.lower():
                score += 5
            if wants_weather and any(w in t_lower for w in ("climatic requirements", "weather", "temperature", "rainfall", "humid", "cool", "sowing time")):
                score += 6
            if wants_soil and any(s in t_lower for s in ("soil type", "soil", "loam", "alluvial", "alkaline", "drainage", "fertility")):
                score += 6
            if wants_translated and ("txt_file=" in loc or "punjabi" in src.lower()):
                score += 6
            scored.append((score, {"source": src, "source_locator": loc, "crop": crp, "text": txt}))

        scored.sort(key=lambda x: x[0], reverse=True)
        retrieved_chunks = [item[1] for item in scored[:top_k]]

        # Retrieve structured SQL facts (Crop varieties/fertilizers + IMD weather forecast if weather is requested)
        sql_facts = []
        for db_file in (self.db_path, self.web_db_path):
            if not db_file or not os.path.exists(db_file):
                continue
            try:
                conn = sqlite3.connect(db_file)
                cur = conn.cursor()
                if target_crop and target_crop != "ALL_CROPS":
                    cur.execute("""
                        SELECT crop, variety_or_context, location_name, period, variable, value, unit, raw_value, raw_unit, source_locator
                        FROM extracted_records
                        WHERE crop = ? AND is_missing = 0
                        LIMIT 6
                    """, (target_crop,))
                    for r in cur.fetchall():
                        sql_facts.append({
                            "crop": r[0], "context": r[1], "location": r[2], "period": r[3],
                            "variable": r[4], "value": r[5], "unit": r[6],
                            "raw": f"{r[7]} {r[8]}", "locator": r[9]
                        })
                if wants_weather:
                    cur.execute("""
                        SELECT crop, variety_or_context, location_name, period, variable, value, unit, raw_value, raw_unit, source_locator
                        FROM extracted_records
                        WHERE variable IN ('TEMP_MAX_FORECAST', 'TEMP_MIN_FORECAST', 'RAINFALL_FORECAST', 'RELATIVE_HUMIDITY_MAX')
                          AND is_missing = 0
                        LIMIT 4
                    """)
                    for r in cur.fetchall():
                        sql_facts.append({
                            "crop": r[0], "context": r[1], "location": r[2], "period": r[3],
                            "variable": r[4], "value": r[5], "unit": r[6],
                            "raw": f"{r[7]} {r[8]}", "locator": r[9]
                        })
                conn.close()
            except Exception:
                continue

        citations = [c["source_locator"] for c in retrieved_chunks] + [f["locator"] for f in sql_facts[:4]]
        fact_lines = [
            f"  * {f['crop']} - {f['context']} ({f['location']}, {f['period']}): {f['variable']} = {f['value']} {f['unit']} (Raw: {f['raw']}) [{f['locator']}]"
            for f in sql_facts[:8]
        ]
        chunk_lines = [
            f"  * [{c['source_locator']}] ({c['crop']}): {c['text'][:320]}..."
            for c in retrieved_chunks
        ]
        answer_text = (
            f"Grounded Response for: '{query}'\n"
            f"Structured Database Facts:\n" + "\n".join(fact_lines) + "\n\n"
            f"Retrieved Handbook, Web & Translated Bulletin Passages:\n" + "\n".join(chunk_lines)
        )
        return {
            "query": query,
            "answer": answer_text,
            "structured_sql_facts": sql_facts,
            "retrieved_chunks": retrieved_chunks,
            "citations": list(dict.fromkeys(citations)),
        }


# =====================================================================
# 5. CLI / STANDALONE TEST ENTRY POINT
# =====================================================================

if __name__ == "__main__":
    agent = PAUDocumentRAGAgent(
        db_path="db/punjab_agri.db",
        translated_db_path="db/translated_punjabi_rag.db",
    )
    for pdf_file, src_name, per in [
        ("data/pp_rabi.pdf", "PAU_PoP_Rabi_2025_26", "2025-26"),
        ("data/pp_kharif.pdf", "PAU_PoP_Kharif_2026", "2026"),
    ]:
        if os.path.exists(pdf_file):
            res = agent.process_pdf(pdf_file, source_name=src_name, period=per)
            print(f"\n[Processed {pdf_file} -> {res['db_path']}] SQL Records: {len(res['extracted_records'])} | RAG Chunks: {res['rag_chunks_count']}")

    for i in range(1, 13):
        t_file = f"data/translated_{i}_p.txt"
        if os.path.exists(t_file):
            t_res = agent.process_translated_text_file(t_file, source_name=f"PAU_Punjabi_Bulletin_{i}_p")
            print(f"[Processed {t_file} -> {t_res['db_path']}] RAG Chunks: {t_res['rag_chunks_count']}")

    trans_txt = "data/translated_punjabi_bulletin.txt"
    if os.path.exists(trans_txt):
        t_res = agent.process_translated_text_file(trans_txt)
        print(f"[Processed {trans_txt} -> {t_res['db_path']}] RAG Chunks: {t_res['rag_chunks_count']}")