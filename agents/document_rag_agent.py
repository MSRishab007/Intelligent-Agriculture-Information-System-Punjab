import os
import re
import json
import uuid
import sqlite3
import hashlib
from typing import List, Dict, Any, Optional, Tuple

import pdfplumber
from pydantic import BaseModel, Field, field_validator
from rapidfuzz import process, fuzz

# Optional LangSmith tracing (degrades gracefully if not configured)
try:
    from langsmith import traceable
except ImportError:
    def traceable(*args, **kwargs):
        def decorator(func):
            return func
        return decorator

# Optional ChromaDB (falls back to SQLite vector/keyword store if not installed)
try:
    import chromadb
    CHROMA_AVAILABLE = True
except ImportError:
    CHROMA_AVAILABLE = False


# =====================================================================
# 1. FIXED RULES: PUNJAB LGD CODES, CROP TAXONOMY & UNIT CONVERSIONS
# =====================================================================

PUNJAB_STATE_LGD = 3  # Official LGD State Code for Punjab

PUNJAB_DISTRICT_LGD: Dict[str, int] = {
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

# PAU Target Crop Taxonomy (Kharif, Rabi, Zaid)
PAU_CROP_SYNONYMS: Dict[str, str] = {
    "wheat": "Wheat",
    "pbw": "Wheat",       # PAU Wheat varieties (PBW 826, PBW 803, etc.)
    "hd ": "Wheat",       # HD 3086, HD 2967
    "wh ": "Wheat",       # WH 1105
    "dbw": "Wheat",
    "rice": "Rice (Paddy)",
    "paddy": "Rice (Paddy)",
    "pr ": "Rice (Paddy)", # PAU Rice varieties (PR 126, PR 121, PR 131)
    "pr-": "Rice (Paddy)",
    "pusa ": "Rice (Paddy)",
    "basmati": "Rice (Paddy)",
    "cotton": "Cotton",
    "pau bt": "Cotton",
    "maize": "Maize",
    "pmh": "Maize",       # PAU Maize hybrids (PMH 1, PMH 13)
    "sugarcane": "Sugarcane",
    "coj": "Sugarcane",   # CoJ 85, CoPb 92
    "copb": "Sugarcane",
    "barley": "Barley",
    "pl ": "Barley",
    "mustard": "Mustard",
    "raya": "Mustard",
    "gobhi sarson": "Mustard",
    "pbr": "Mustard",
    "gram": "Gram",
    "chickpea": "Gram",
    "pbg": "Gram",
    "moong": "Summer Moong",
    "sml": "Summer Moong", # SML 668, SML 832
    "kinnow": "Kinnow",
    "fodder": "Fodder Crops",
    "berseem": "Fodder Crops",
    "sunflower": "Sunflower",
    "psh": "Sunflower",
}

# Deterministic Unit Conversion to Schema-Allowed Units
# Allowed SQL units: ('kg/ha', 'ha', 'tonnes', 'INR/100kg', 'kg/acre', 'pH', 'g/kg', 'celsius', 'mm', 'percent', 'MISSING')
PAU_UNIT_CONVERSIONS: Dict[str, Tuple[str, float]] = {
    "qtl/acre": ("kg/ha", 247.105),      # 1 Quintal = 100 kg; 1 Hectare = 2.47105 Acres
    "quintal/acre": ("kg/ha", 247.105),
    "quintals/acre": ("kg/ha", 247.105),
    "kg/ha": ("kg/ha", 1.0),
    "kg/acre": ("kg/acre", 1.0),         # Preserved directly as allowed unit for Seed Rate & Fertilizer dosage
    "g/acre": ("kg/acre", 0.001),
    "tonnes/acre": ("kg/ha", 2471.05),
    "days": ("days", 1.0),
}

MISSING_TOKENS = {"", "-", "--", "na", "n/a", "nr", "nil", "none", "null"}


# =====================================================================
# 2. PYDANTIC VALIDATION SCHEMAS (Matches db/schema.sql)
# =====================================================================

class ExtractedTableRecord(BaseModel):
    source: str
    source_type: str = "Document"
    agent: str = "document_rag_agent"
    run_id: str
    source_locator: str = Field(..., description="Exact page=X;table=Y;row=Z")
    crop: str
    variety_or_context: Optional[str] = None
    location_lgd: int = PUNJAB_STATE_LGD
    location_name: str = "Punjab"
    period: str
    variable: str                        # e.g., 'YIELD', 'SEED_RATE', 'FERTILIZER_N', 'FERTILIZER_P2O5', 'UREA_DOSE'
    raw_value: Optional[str] = None
    raw_unit: Optional[str] = None
    value: Optional[float] = None
    unit: str
    is_missing: int = 0

    @field_validator("value")
    @classmethod
    def validate_plausible_range(cls, v: Optional[float], info) -> Optional[float]:
        if v is not None and (v < 0.0 or v > 100000000.0):
            raise ValueError(f"Value {v} out of plausible agronomic range [0, 1e8]")
        return v


class RAGChunkRecord(BaseModel):
    source: str
    agent: str = "document_rag_agent"
    run_id: str
    source_locator: str                  # e.g., 'page=2;chunk=1'
    crop: str
    language_original: str = "English"
    text_original: str
    text_english: str


# =====================================================================
# 3. DETERMINISTIC PARSING & NORMALIZATION HELPERS (Fixed Code)
# =====================================================================

def detect_crop_from_text(text: str, default_crop: str = "Wheat") -> str:
    """Rule-based crop taxonomy matcher from section headers, variety names, or page text."""
    lower = text.lower()
    for token, canonical in PAU_CROP_SYNONYMS.items():
        if token in lower:
            return canonical
    match, score, _ = process.extractOne(lower, list(set(PAU_CROP_SYNONYMS.values())), scorer=fuzz.partial_ratio)
    return match if score >= 85 else default_crop


def parse_numeric_cell(cell_text: str) -> Tuple[Optional[float], bool, str]:
    """
    Parses PAU table cells, including:
    - Simple numbers ('24.5', '40')
    - Ranges ('40-45' or '20 - 22' -> midpoint 42.5, 21.0)
    - Text with units ('45 kg', '22.5 qtl')
    - Missing tokens ('-', 'NA', 'Nil')
    """
    cleaned = str(cell_text or "").strip()
    if cleaned.lower() in MISSING_TOKENS:
        return None, True, f"Explicit missing token '{cleaned}'"

    # Check for range like "40-45" or "40 to 45"
    range_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:\-|–|to)\s*(\d+(?:\.\d+)?)", cleaned.lower())
    if range_match:
        v1, v2 = float(range_match.group(1)), float(range_match.group(2))
        if v2 < v1:
            raise ValueError(f"Inverted numeric range '{cleaned}' in cell")
        midpoint = round((v1 + v2) / 2.0, 3)
        return midpoint, False, f"Range '{cleaned}' normalized to midpoint {midpoint}"

    # Check for signed/decimal number
    num_match = re.search(r"(-?\d+(?:,\d{3})*(?:\.\d+)?)", cleaned)
    if num_match:
        val = float(num_match.group(1).replace(",", ""))
        return val, False, "Parsed numeric literal"

    raise ValueError(f"Unparseable numeric cell value: '{cleaned}'")


def map_header_to_variable_and_unit(header: str) -> Optional[Tuple[str, str]]:
    """
    Maps PAU Package of Practices table column headers to standardized (variable, raw_unit).
    """
    h = re.sub(r"\s+", " ", str(header or "")).strip().lower()
    if not h:
        return None

    if any(k in h for k in ["yield", "grain yield", "average yield", "potential yield", "production"]):
        raw_unit = "kg/ha" if "kg/ha" in h else "qtl/acre"
        return ("YIELD", raw_unit)
    if any(k in h for k in ["seed rate", "seed (kg", "seed quantity"]):
        raw_unit = "kg/ha" if "kg/ha" in h else "kg/acre"
        return ("SEED_RATE", raw_unit)
    if "urea" in h:
        return ("UREA_DOSE", "kg/acre")
    if "dap" in h:
        return ("DAP_DOSE", "kg/acre")
    if "mop" in h or "potash" in h:
        return ("MOP_DOSE", "kg/acre")
    if any(k in h for k in ["nitrogen", "n (kg", "nutrient n"]):
        return ("FERTILIZER_N", "kg/acre")
    if any(k in h for k in ["phosphorus", "p2o5", "p (kg"]):
        return ("FERTILIZER_P2O5", "kg/acre")
    if any(k in h for k in ["potassium", "k2o", "k (kg"]):
        return ("FERTILIZER_K2O", "kg/acre")
    return None


# =====================================================================
# 4. AGENT TOOLS (Decorated for LangSmith & AgentEvals Trajectory)
# =====================================================================

@traceable(run_type="tool", name="inspect_pdf_structure")
def inspect_pdf_structure(pdf_path: str, page_range: Optional[Tuple[int, int]] = None) -> Dict[str, Any]:
    """
    Tool 1: Inspects PDF metadata, text density, script (English vs Gurmukhi), and table counts per page.
    """
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    summary = {"file_path": pdf_path, "total_pages": 0, "pages": []}
    with pdfplumber.open(pdf_path) as pdf:
        summary["total_pages"] = len(pdf.pages)
        start_p = page_range[0] if page_range else 1
        end_p = min(page_range[1], len(pdf.pages)) if page_range else len(pdf.pages)

        for p_num in range(start_p, end_p + 1):
            page = pdf.pages[p_num - 1]
            text = page.extract_text() or ""
            tables = page.find_tables()
            gurmukhi_chars = len(re.findall(r"[\u0A00-\u0A7F]", text))
            summary["pages"].append({
                "page_num": p_num,
                "char_count": len(text.strip()),
                "table_count": len(tables),
                "is_gurmukhi": gurmukhi_chars > 15,
                "is_scanned": len(text.strip()) < 25,
            })
    return summary


@traceable(run_type="tool", name="extract_pau_tables_pdfplumber")
def extract_pau_tables_pdfplumber(pdf_path: str, page_num: int) -> List[Dict[str, Any]]:
    """
    Tool 2: Extracts structured tables from a specific PDF page using pdfplumber,
    returning 2D rows plus surrounding page context (for crop/season inference).
    """
    extracted_tables = []
    with pdfplumber.open(pdf_path) as pdf:
        page = pdf.pages[page_num - 1]
        page_text = page.extract_text() or ""
        raw_tables = page.extract_tables({
            "vertical_strategy": "lines",
            "horizontal_strategy": "lines",
            "snap_tolerance": 4,
        })
        # Fallback if borderless table
        if not raw_tables:
            raw_tables = page.extract_tables({
                "vertical_strategy": "text",
                "horizontal_strategy": "text",
            })

        for t_idx, table in enumerate(raw_tables, start=1):
            # Clean newlines inside cells
            cleaned_rows = [
                [re.sub(r"\s+", " ", str(cell or "")).strip() for cell in row]
                for row in table
                if any(str(c or "").strip() for c in row)
            ]
            if len(cleaned_rows) >= 2:
                extracted_tables.append({
                    "page_num": page_num,
                    "table_index": t_idx,
                    "page_context": page_text[:400],
                    "headers": cleaned_rows[0],
                    "rows": cleaned_rows[1:],
                })
    return extracted_tables


@traceable(run_type="tool", name="extract_and_chunk_pau_text")
def extract_and_chunk_pau_text(
    pdf_path: str,
    source_name: str,
    run_id: str,
    chunk_size: int = 750,
    overlap: int = 120
) -> List[Dict[str, Any]]:
    """
    Tool 3: Extracts prose from PAU Package of Practices PDF pages and creates overlapping
    semantic chunks tagged with crop name and exact page/chunk provenance locators.
    """
    chunks: List[Dict[str, Any]] = []
    with pdfplumber.open(pdf_path) as pdf:
        for p_num, page in enumerate(pdf.pages, start=1):
            raw_text = (page.extract_text() or "").strip()
            if not raw_text:
                continue

            detected_crop = detect_crop_from_text(raw_text, default_crop="ALL_CROPS")
            # Split by paragraphs or sliding window
            words = raw_text.split()
            if not words:
                continue

            step = max(50, chunk_size - overlap)
            c_idx = 1
            for start in range(0, len(words), step):
                slice_text = " ".join(words[start : start + chunk_size]).strip()
                if len(slice_text) < 30:
                    continue
                locator = f"page={p_num};chunk={c_idx}"
                chunk_obj = RAGChunkRecord(
                    source=source_name,
                    run_id=run_id,
                    source_locator=locator,
                    crop=detected_crop,
                    language_original="English",
                    text_original=slice_text,
                    text_english=slice_text,
                )
                chunks.append(chunk_obj.model_dump())
                c_idx += 1
                if start + chunk_size >= len(words):
                    break
    return chunks


# =====================================================================
# 5. DOCUMENT & RAG AGENT CLASS (PAU Package of Practices)
# =====================================================================

class PAUDocumentRAGAgent:
    """
    Agent 2 (`document_rag_agent`):
    1. Extracts structured crop variety yields, seed rates, and fertilizer dosage tables
       from PAU Package of Practices (Kharif & Rabi) PDFs into SQLite (`extracted_records`).
    2. Indexes text chunks into ChromaDB + SQLite (`rag_chunks`) for grounded RAG Q&A.
    """

    def __init__(
        self,
        db_path: str = "db/punjab_agri.db",
        chroma_dir: str = "db/chroma_pau_store",
        llm_client: Any = None,
    ):
        self.agent_name = "document_rag_agent"
        self.db_path = db_path
        self.chroma_dir = chroma_dir
        self.llm_client = llm_client
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_sqlite_db()
        self._init_vector_store()

    def _init_sqlite_db(self) -> None:
        """Initializes SQLite tables matching Phase 2 Section 7 DDL."""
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
        # Seed Punjab LGD codes
        for name, code in PUNJAB_DISTRICT_LGD.items():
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
        source_name: str = "PAU_PoP_Rabi_2025",
        period: str = "2024-25",
        page_range: Optional[Tuple[int, int]] = None,
    ) -> Dict[str, Any]:
        """
        Full pipeline execution with step-by-step trace:
        Source Input -> Agent Decision -> Tool Invocation -> Tool Result -> Normalized DB + RAG Output
        """
        run_id = str(uuid.uuid4())
        trace_log: List[str] = []
        validated_records: List[Dict[str, Any]] = []
        quarantined_cells: List[Dict[str, Any]] = []

        # 1. SOURCE INPUT
        trace_log.append(
            f"[1. SOURCE INPUT] file='{pdf_path}', source='{source_name}', period='{period}', page_range={page_range}"
        )

        # 2. AGENT DECISION & STRUCTURAL INSPECTION
        doc_info = inspect_pdf_structure(pdf_path, page_range=page_range)
        trace_log.append(
            f"[2. AGENT DECISION] Fixed Rule inspected {len(doc_info['pages'])} pages. "
            f"Detected born-digital English PDF -> Routing table pages to `extract_pau_tables_pdfplumber` "
            f"and all pages to `extract_and_chunk_pau_text`."
        )

        # 3. TABLE EXTRACTION & NORMALIZATION
        for p_meta in doc_info["pages"]:
            p_num = p_meta["page_num"]
            if p_meta["is_scanned"]:
                trace_log.append(
                    f"[WARNING / HANDOFF] Page {p_num} has <25 chars (scanned image). Flagged for `vernacular_ocr_agent`."
                )
                continue

            if p_meta["table_count"] > 0:
                trace_log.append(f"[3. TOOL INVOCATION] extract_pau_tables_pdfplumber(pdf_path='{pdf_path}', page_num={p_num})")
                tables = extract_pau_tables_pdfplumber(pdf_path, p_num)
                trace_log.append(f"[4. TOOL RESULT] Page {p_num}: Extracted {len(tables)} structured table(s).")

                for t_obj in tables:
                    t_idx = t_obj["table_index"]
                    headers = t_obj["headers"]
                    page_crop = detect_crop_from_text(t_obj["page_context"], default_crop="Wheat")

                    # Map columns dynamically
                    col_mapping: Dict[int, Tuple[str, str]] = {}
                    for c_i, h_text in enumerate(headers):
                        mapped = map_header_to_variable_and_unit(h_text)
                        if mapped:
                            col_mapping[c_i] = mapped

                    # Process each row
                    for r_idx, row in enumerate(t_obj["rows"], start=1):
                        if not row or not any(row):
                            continue
                        first_col = str(row[0]).strip()
                        row_crop = detect_crop_from_text(first_col + " " + t_obj["page_context"], default_crop=page_crop)

                        # Check if first column is a Punjab District; otherwise default to Punjab State (LGD = 3)
                        loc_lgd = PUNJAB_STATE_LGD
                        loc_name = "Punjab"
                        for dist_name, d_lgd in PUNJAB_DISTRICT_LGD.items():
                            if dist_name.lower() in first_col.lower() and d_lgd != 3:
                                loc_lgd = d_lgd
                                loc_name = dist_name
                                break

                        for col_idx, (variable_name, raw_unit) in col_mapping.items():
                            if col_idx >= len(row):
                                continue
                            raw_cell = str(row[col_idx]).strip()
                            locator = f"page={p_num};table={t_idx};row={r_idx};col={col_idx+1};entity={first_col}"

                            try:
                                parsed_val, is_miss, _ = parse_numeric_cell(raw_cell)
                                target_unit, factor = PAU_UNIT_CONVERSIONS.get(raw_unit.lower(), (raw_unit, 1.0))

                                if is_miss:
                                    norm_val = None
                                    final_unit = "MISSING"
                                else:
                                    norm_val = round(parsed_val * factor, 3)
                                    final_unit = target_unit

                                rec = ExtractedTableRecord(
                                    source=source_name,
                                    run_id=run_id,
                                    source_locator=locator,
                                    crop=row_crop,
                                    variety_or_context=first_col,
                                    location_lgd=loc_lgd,
                                    location_name=loc_name,
                                    period=period,
                                    variable=variable_name,
                                    raw_value=raw_cell,
                                    raw_unit=raw_unit,
                                    value=norm_val,
                                    unit=final_unit,
                                    is_missing=1 if is_miss else 0,
                                )
                                validated_records.append(rec.model_dump())

                            except Exception as exc:
                                # Difficult / Error Case Handling: Quarantine malformed cell without failing table!
                                quarantined_cells.append({
                                    "run_id": run_id,
                                    "source_locator": locator,
                                    "crop": row_crop,
                                    "variable": variable_name,
                                    "raw_cell": raw_cell,
                                    "error": str(exc),
                                })

        # 4. RAG CHUNKING & INDEXING (ChromaDB + SQLite)
        trace_log.append(f"[3b. TOOL INVOCATION] extract_and_chunk_pau_text(pdf_path='{pdf_path}')")
        rag_chunks = extract_and_chunk_pau_text(pdf_path, source_name=source_name, run_id=run_id)
        trace_log.append(f"[4b. TOOL RESULT] Generated {len(rag_chunks)} RAG text chunks with page locators.")

        # 5. PERSIST TO SQLITE & CHROMADB
        self._save_to_databases(validated_records, rag_chunks)

        trace_log.append(
            f"[5. PROCESSED OUTPUT] Saved {len(validated_records)} normalized records (LGD=3 Punjab State) "
            f"& {len(rag_chunks)} RAG chunks | Quarantined {len(quarantined_cells)} error cell(s)."
        )

        return {
            "run_id": run_id,
            "agent": self.agent_name,
            "source": source_name,
            "trace_log": trace_log,
            "extracted_records": validated_records,
            "rag_chunks_count": len(rag_chunks),
            "quarantined_cells": quarantined_cells,
        }

    def _save_to_databases(self, records: List[Dict[str, Any]], chunks: List[Dict[str, Any]]) -> None:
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

        # Upsert into ChromaDB if available
        if self.chroma_collection is not None and chunks:
            ids = [f"{c['source']}::{c['source_locator']}" for c in chunks]
            docs = [c["text_english"] for c in chunks]
            metas = [{"source": c["source"], "locator": c["source_locator"], "crop": c["crop"]} for c in chunks]
            self.chroma_collection.upsert(ids=ids, documents=docs, metadatas=metas)

    @traceable(run_type="retriever", name="PAUDocumentRAGAgent.answer_query")
    def answer_query(self, query: str, top_k: int = 3) -> Dict[str, Any]:
        """
        RAG Query Pipeline:
        Retrieves top-k grounded chunks from ChromaDB (or SQLite keyword fallback) + matching SQL records,
        and synthesizes a strictly grounded answer citing exact [source, page=X;table=Y] locators.
        """
        retrieved_chunks: List[Dict[str, Any]] = []

        # 1. Try ChromaDB vector search
        if self.chroma_collection is not None and self.chroma_collection.count() > 0:
            res = self.chroma_collection.query(query_texts=[query], n_results=min(top_k, self.chroma_collection.count()))
            for doc, meta in zip(res["documents"][0], res["metadatas"][0]):
                retrieved_chunks.append({
                    "source": meta["source"],
                    "source_locator": meta["locator"],
                    "crop": meta["crop"],
                    "text": doc,
                })
        else:
            # Deterministic keyword scoring fallback on SQLite rag_chunks
            conn = sqlite3.connect(self.db_path)
            cur = conn.cursor()
            cur.execute("SELECT source, source_locator, crop, text_english FROM rag_chunks")
            rows = cur.fetchall()
            conn.close()
            q_terms = set(re.findall(r"\w+", query.lower()))
            scored = []
            for src, loc, crp, txt in rows:
                t_terms = set(re.findall(r"\w+", txt.lower()))
                overlap = len(q_terms & t_terms)
                scored.append((overlap, {"source": src, "source_locator": loc, "crop": crp, "text": txt}))
            scored.sort(key=lambda x: x[0], reverse=True)
            retrieved_chunks = [item[1] for item in scored[:top_k]]

        # 2. Also query structured SQL records for exact numbers matching the crop in the query
        target_crop = detect_crop_from_text(query, default_crop="")
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        if target_crop:
            cur.execute("""
                SELECT variety_or_context, variable, value, unit, raw_value, raw_unit, source_locator
                FROM extracted_records WHERE crop = ? AND is_missing = 0 LIMIT 10
            """, (target_crop,))
        else:
            cur.execute("""
                SELECT variety_or_context, variable, value, unit, raw_value, raw_unit, source_locator
                FROM extracted_records WHERE is_missing = 0 LIMIT 10
            """)
        sql_facts = [
            {
                "entity": r[0], "variable": r[1], "value": r[2], "unit": r[3],
                "raw": f"{r[4]} {r[5]}", "locator": r[6]
            }
            for r in cur.fetchall()
        ]
        conn.close()

        # 3. Synthesize Grounded Answer (LLM if provided, else deterministic grounded template)
        citations = [c["source_locator"] for c in retrieved_chunks] + [f["locator"] for f in sql_facts[:3]]
        if self.llm_client is not None:
            prompt = (
                f"Answer the agricultural query strictly using ONLY the provided PAU Package of Practices context.\n"
                f"Cite exact source_locator values in brackets.\n\n"
                f"Structured SQL Facts:\n{json.dumps(sql_facts, indent=2)}\n\n"
                f"Text Chunks:\n{json.dumps(retrieved_chunks, indent=2)}\n\n"
                f"Query: {query}"
            )
            answer_text = self.llm_client.invoke(prompt).content
        else:
            fact_lines = [
                f"- {f['entity']} ({f['variable']}): {f['value']} {f['unit']} (Raw: {f['raw']}) [Locator: {f['locator']}]"
                for f in sql_facts[:4]
            ]
            snippet = retrieved_chunks[0]["text"][:300] if retrieved_chunks else "No prose chunk found."
            loc_tag = retrieved_chunks[0]["source_locator"] if retrieved_chunks else "N/A"
            answer_text = (
                f"Grounded PAU Package of Practices Response for '{query}':\n"
                + "\n".join(fact_lines)
                + f"\n\nAdvisory Context [{loc_tag}]: {snippet}..."
            )

        return {
            "query": query,
            "answer": answer_text,
            "retrieved_chunks": retrieved_chunks,
            "structured_sql_facts": sql_facts,
            "citations": list(dict.fromkeys(citations)),
        }