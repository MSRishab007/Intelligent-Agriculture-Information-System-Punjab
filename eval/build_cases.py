"""
build_cases.py - builds evaluation cases and references for the structured, web and OCR agents.

References come from an INDEPENDENT reader of the source, never from the agent under test:
  * structured : cells read straight from the ICRISAT workbook with openpyxl (the agent uses pandas),
  * web        : forecast tables parsed with BeautifulSoup (the agent uses its own HTMLParser),
  * ocr        : fields transcribed by reading the recognised Punjabi page text (see OCR_REFERENCE).

Every reference records how it was checked in `checked_by`. Run:  python eval/build_cases.py
"""

import glob
import hashlib
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from agents.unified_store import resolve_district  # noqa: E402

REF_DIR, CASE_DIR = "eval/reference", "eval/cases"

# --- structured ------------------------------------------------------------
ICRISAT_FILE, ICRISAT_SHEET, HEADER_ROW = "data/area-production.xlsx", "all crops-season wise", 10
STRUCTURED_ROWS = [("Ludhiana", 2018), ("Amritsar", 2015), ("Sangrur", 2010), ("Patiala", 2005), ("Bhatinda", 2019),
                   ("Jalandhar", 2000), ("Gurdaspur", 2012), ("Moga", 2017), ("Hoshiarpur", 2008), ("Ferozpur", 2014)]
EXPECTED_CROPS = {  # declared independently of the agent's own mapping
    "RICE": "Rice (Paddy)", "WHT": "Wheat", "MAIZ": "Maize", "BRLY": "Barley", "CPEA": "Gram",
    "RM": "Rapeseed & Mustard", "COTN": "Cotton", "PMLT": "Bajra", "SUNF": "Sunflower", "GNUT": "Groundnut",
    "POTA": "Potato", "ONIO": "Onion", "LENT": "Lentil", "PPEA": "Arhar", "SESA": "Sesamum",
}
EXPECTED_MEASURES = {"TA": ("AREA", "ha", 1000.0), "TQ": ("PRODUCTION", "tonnes", 1000.0), "TY": ("YIELD", "kg/ha", 1.0)}

# --- ocr -------------------------------------------------------------------
# Transcribed by reading the recognised Gurmukhi text of data/3_p.pdf (Changi Kheti, March 2022).
# (page, crop, variable, kg per acre, the words on the page)
OCR_REFERENCE = [
    (17, "Moong", "SEED_RATE", 15, "ਐੱਸ ਐੱਮ ਐੱਲ 668 ਲਈ 15 ਕਿਲੋ"),
    (17, "Moong", "SEED_RATE", 12, "ਐੱਸ ਐੱਮ ਐੱਲ 832 ਲਈ 12 ਕਿਲੋ ਬੀਜ ਪ੍ਰਤੀ ਏਕੜ"),
    (17, "Mash", "SEED_RATE", 20, "ਮਾਂਹ ਲਈ 20 ਕਿਲੋ ਬੀਜ ਪ੍ਰਤੀ ਏਕੜ"),
    (19, "Moong", "UREA_DOSE", 11, "5 ਕਿਲੋ ਨਾਈਟ੍ਰੋਜਨ (11 ਕਿਲੋ ਯੂਰੀਆ), continued from the moong article on page 17"),
    (19, "Mash", "UREA_DOSE", 11, "ਮਾਂਹ ਨੂੰ 5 ਕਿਲੋ ਨਾਈਟ੍ਰੋਜਨ (11 ਕਿਲੋ ਯੂਰੀਆ)"),
    (29, "Sugarcane", "UREA_DOSE", 65, "ਮੋਢੀ ਫ਼ਸਲ ਨੂੰ 65 ਕਿੱਲੋ ਯੂਰੀਆ ਪ੍ਰਤੀ ਏਕੜ"),
    (29, "Cotton", "SSP_DOSE", 75, "ਬਿਜਾਈ ਵੇਲੇ 75 ਕਿੱਲੋ ਸਿੰਗਲ ਸੁਪਰਫਾਸਫੇਟ"),
    (29, "Cotton", "DAP_DOSE", 27, "27 ਕਿੱਲੋ ਡੀ ਏ ਪੀ ਪ੍ਰਤੀ ਏਕੜ"),
    (29, "Cotton", "UREA_DOSE", 33, "33 ਕਿੱਲੋ ਯੂਰੀਆ ਪ੍ਰਤੀ ਏਕੜ ਕਿਸਮਾਂ ਨੂੰ"),
    (29, "Cotton", "UREA_DOSE", 45, "45 ਕਿੱਲੋ ਯੂਰੀਆ ਪ੍ਰਤੀ ਏਕੜ ਬੀ ਟੀ"),
    (29, "Cotton", "MOP_DOSE", 20, "20 ਕਿੱਲੋ ਮਿਊਰੇਟ ਆਫ ਪੋਟਾਸ਼"),
    (30, "Dhaincha", "SEED_RATE", 20, "ਢੈਂਚੇ ਦਾ 20 ਕਿੱਲੋ ਬੀਜ ਪ੍ਰਤੀ ਏਕੜ"),
    (30, "Chilli", "MOP_DOSE", 20, "20 ਕਿੱਲੋ ਮਿਊਰੇਟ ਆਫ ਪੋਟਾਸ਼"),
    (30, "Chilli", "SSP_DOSE", 175, "175 ਕਿੱਲੋ ਸਿੰਗਲ ਸੁਪਰਫਾਸਫੇਟ"),
    (30, "Chilli", "UREA_DOSE", 35, "35 ਕਿੱਲੋ ਯੂਰੀਆ ਪ੍ਰਤੀ ਏਕੜ"),
]
OCR_PDF, OCR_PERIOD = "data/3_p.pdf", "2022"
# Any "<number> kg ... per acre" statement at all: pages with no hit are true negatives for these variables.
BROAD_KG_PER_ACRE = re.compile(r"\d+(?:\.\d+)?\s*(?:ਕਿਲੋ|ਕਿੱਲੋ)[^।]{0,80}ਪ੍ਰਤੀ\s+ਏਕੜ")


def sha256(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def write(case_id: str, agent: str, group: str, case: dict, reference: list, checked_by: str) -> None:
    os.makedirs(os.path.join(CASE_DIR, agent), exist_ok=True)
    with open(os.path.join(CASE_DIR, agent, f"{case_id}.json"), "w", encoding="utf-8") as handle:
        json.dump({"case_id": case_id, "agent": agent, "source_group": group, **case}, handle, indent=2, ensure_ascii=False)
    with open(os.path.join(REF_DIR, f"{case_id}.json"), "w", encoding="utf-8") as handle:
        json.dump({"case_id": case_id, "agent": agent, "source_group": group, "checked_by": checked_by,
                   "checked_by_human": False, "reference_fields": reference}, handle, indent=2, ensure_ascii=False)


def build_structured() -> int:
    from openpyxl import load_workbook

    sheet = load_workbook(ICRISAT_FILE, read_only=True, data_only=True)[ICRISAT_SHEET]
    wanted, header, found = set(STRUCTURED_ROWS), None, {}
    for number, row in enumerate(sheet.iter_rows(values_only=True), start=1):
        if number == HEADER_ROW:
            header = [str(c).strip() if c is not None else "" for c in row]
            col = {name: i for i, name in enumerate(header)}
            continue
        if header is None or row[col["STNAME"]] is None:
            continue
        if str(row[col["STNAME"]]).strip().title() != "Punjab":
            continue
        key = (str(row[col["DISTNAME"]]).strip(), int(row[col["YEAR"]]))
        if key in wanted:
            found[key] = (number, row)
    for index, key in enumerate(STRUCTURED_ROWS, start=1):
        number, row = found[key]
        lgd, district = resolve_district(key[0])
        fields = []
        for prefix, crop in EXPECTED_CROPS.items():
            for suffix, (variable, unit, factor) in EXPECTED_MEASURES.items():
                column = f"{prefix}_{suffix}"
                cell = row[col[column]] if column in col else None
                if not isinstance(cell, (int, float)) or cell < 0:  # ICRISAT codes missing as -1 or '.'
                    continue
                fields.append({"crop": crop, "location_lgd": lgd, "location_name": district, "period": str(key[1]),
                               "variable": variable, "value": round(cell * factor, 4), "unit": unit,
                               "raw_value": cell, "source_locator": f"file={ICRISAT_FILE};sheet={ICRISAT_SHEET};row={number};column={column}"})
        write(f"struct_case_{index:03d}", "structured_api_agent", "Database",
              {"input": ICRISAT_FILE, "sheet": ICRISAT_SHEET, "excel_row": number, "district": key[0], "year": key[1]},
              fields, "independent openpyxl read of the workbook cells")
    return len(STRUCTURED_ROWS)


def build_web() -> int:
    from bs4 import BeautifulSoup

    labels = {"rainfall": ("RAINFALL_FORECAST", "mm"), "tmax": ("TEMP_MAX_FORECAST", "celsius"),
              "tmin": ("TEMP_MIN_FORECAST", "celsius"), "rh-i": ("RELATIVE_HUMIDITY_MAX", "percent")}
    paths = sorted(glob.glob("data/html_snapshots/imd_districts/imd_*.html"))[:10]
    for index, path in enumerate(paths, start=1):
        soup = BeautifulSoup(open(path, encoding="utf-8").read(), "html.parser")
        lgd = int(re.search(r"LGD=(\d+)", soup.get_text()).group(1))
        table = soup.find("table")
        dates = [th.get_text(strip=True) for th in table.find("thead").find_all("th")][1:]
        fields = []
        for r, tr in enumerate(table.find("tbody").find_all("tr"), start=1):
            cells = [td.get_text(strip=True) for td in tr.find_all("td")]
            key = next((k for k in labels if cells[0].lower().startswith(k)), None)
            if not key:
                continue
            for c, (date, cell) in enumerate(zip(dates, cells[1:]), start=2):
                fields.append({"crop": "ALL_CROPS", "location_lgd": lgd, "period": date, "variable": labels[key][0],
                               "value": float(cell), "unit": labels[key][1], "raw_value": cell,
                               "source_locator": f"table={table.get('id')};row={r};col={c}"})
        write(f"web_case_{index:03d}", "web_scraper_agent", "Web", {"input": path, "sha256": sha256(path)}, fields,
              "independent BeautifulSoup parse of the forecast table")
    return len(paths)


def build_ocr() -> int:
    from agents.ocr_vocabulary_agent import nfc, process_document

    pages = {p["page"]: nfc(re.sub(r"\s+", " ", p["text"])) for p in process_document(OCR_PDF)["pages"]}
    fact_pages = sorted({row[0] for row in OCR_REFERENCE})
    negatives = [n for n, text in sorted(pages.items()) if n not in fact_pages and len(text) > 1500
                 and not BROAD_KG_PER_ACRE.search(text)][:10 - len(fact_pages)]
    for index, page in enumerate(fact_pages + negatives, start=1):
        fields = [{"crop": crop, "location_lgd": 3, "location_name": "Punjab", "period": OCR_PERIOD, "variable": variable,
                   "value": float(value), "unit": "kg/acre", "raw_value": str(value), "evidence": evidence,
                   "source_locator": f"file=3_p.pdf;page={page}"}
                  for p, crop, variable, value, evidence in OCR_REFERENCE if p == page]
        how = ("transcribed by reading the recognised Punjabi text (LLM-assisted; human spot check pending)" if fields
               else "negative page: no '<number> kg ... per acre' statement found by a broad independent scan")
        write(f"ocr_case_{index:03d}", "ocr_vocabulary_agent", "OCR_Document",
              {"input": OCR_PDF, "page": page, "language": "Punjabi (Gurmukhi)"}, fields, how)
    return len(fact_pages) + len(negatives)


if __name__ == "__main__":
    os.makedirs(REF_DIR, exist_ok=True)
    print("structured cases:", build_structured())
    print("web cases       :", build_web())
    print("ocr cases       :", build_ocr())
