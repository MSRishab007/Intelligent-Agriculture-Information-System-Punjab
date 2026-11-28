"""
provenance.py - follows a record's `source_locator` back to the source and reads the value there
with an independent reader (openpyxl / PyMuPDF / BeautifulSoup), for M4, M10 and M17.

    python eval/provenance.py --n 3            # live trace-back of 3 random rows (M17)
    python eval/provenance.py --record-id 1234
"""

import argparse
import json
import os
import random
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

DB = "db/punjab_agri.db"
DOC_FILES = {"PAU_PoP_Rabi_2025_26": "data/pp_rabi.pdf", "PAU_PoP_Kharif_2026": "data/pp_kharif.pdf"}
_cache: Dict[str, Any] = {}


def _parts(locator: str) -> Dict[str, str]:
    out = {}
    for part in locator.split(";"):
        key, _, value = part.partition("=")
        out[key.strip()] = value.strip()
    return out


def _same_number(a: Any, b: Any) -> bool:
    try:
        return abs(float(str(a).replace(",", "")) - float(str(b).replace(",", ""))) < 1e-6
    except (TypeError, ValueError):
        return str(a).strip() == str(b).strip()


def _excel_rows(path: str, sheet: str, header_row: int) -> Dict[str, Any]:
    key = f"{path}|{sheet}"
    if key not in _cache:
        from openpyxl import load_workbook

        rows, header = {}, []
        for number, row in enumerate(load_workbook(path, read_only=True, data_only=True)[sheet].iter_rows(values_only=True), start=1):
            if number == header_row:
                header = [str(c).strip() if c is not None else "" for c in row]
            elif number > header_row and len(row) > 1 and row[1] is not None and "punjab" in str(row[2 if len(row) > 2 else 1]).lower() + str(row[1]).lower():
                rows[number] = row
        _cache[key] = {"header": header, "rows": rows}
    return _cache[key]


def _pdf_page_text(path: str, page: int) -> str:
    key = f"{path}|{page}"
    if key not in _cache:
        import pymupdf

        with pymupdf.open(path) as doc:
            _cache[key] = doc[page - 1].get_text("text")
    return _cache[key]


def _snapshot_for(url: str) -> Optional[str]:
    if os.path.exists(url):
        return url
    district = re.search(r"district=([^&#]+)", url)
    if district:
        from urllib.parse import unquote

        slug = re.sub(r"[^a-z]+", "_", unquote(district.group(1)).lower()).strip("_")
        path = f"data/html_snapshots/imd_districts/imd_{slug}.html"
        return path if os.path.exists(path) else None
    if "farmerportal.pau.edu" in url:
        return "data/html_snapshots/farmerportal_pau_edu.html"
    return None


def trace(record: Dict[str, Any]) -> Dict[str, Any]:
    """Return {'located': value found exactly where the locator points, 'grounded': value present in that source unit}."""
    locator, kind, raw = record["source_locator"], record["source_type"], record["raw_value"]
    parts = _parts(locator)
    result = {"record_id": record.get("record_id"), "source_type": kind, "locator": locator, "raw_value": raw,
              "located": False, "grounded": False, "found": None, "where": ""}
    try:
        if kind == "Database" and parts.get("file", "").endswith(".xlsx"):
            header_row = 10 if "area-production" in parts["file"] else 9
            book = _excel_rows(parts["file"], parts["sheet"], header_row)
            row = book["rows"].get(int(parts["row"]))
            name, _, occurrence = parts["column"].partition("#")  # "BRLY_TA#2" = second column with that header
            column = [i for i, h in enumerate(book["header"]) if h == name][int(occurrence or 1) - 1]
            result.update(found=row[column], where=f"{parts['file']} sheet '{parts['sheet']}' row {parts['row']} column {parts['column']}")
            result["located"] = result["grounded"] = _same_number(row[column], raw)
        elif kind == "Database":
            data = _cache.setdefault(parts["file"], json.load(open(parts["file"], encoding="utf-8")))
            found = data[int(parts["record"])][parts["field"]]
            result.update(found=found, where=f"{parts['file']} record {parts['record']} field {parts['field']}")
            result["located"] = result["grounded"] = _same_number(found, raw)
        elif kind == "Document":
            path = DOC_FILES.get(record["source"])
            text = re.sub(r"\s+", " ", _pdf_page_text(path, int(parts["pdf_page"])))
            needle = str(raw).strip()
            hit = bool(re.search(r"(?<![\d.])" + re.escape(needle) + r"(?![\d])", text)) if needle else False
            result.update(found=needle if hit else None, where=f"{path} page {parts['pdf_page']}")
            result["located"] = result["grounded"] = hit
        elif kind == "Web":
            from bs4 import BeautifulSoup

            url, _, fragment = locator.partition("#")
            path = _snapshot_for(url.replace("url=", ""))
            soup = _cache.setdefault(path, BeautifulSoup(open(path, encoding="utf-8").read(), "html.parser"))
            frag = _parts(fragment)
            table = soup.find("table", id=frag["table"])
            body_rows = (table.find("tbody") or table).find_all("tr")
            body_rows = [r for r in body_rows if r.find("td")]
            cell = body_rows[int(frag["row"]) - 1].find_all("td")[int(frag["col"]) - 1].get_text(strip=True)
            result.update(found=cell, where=f"{path} table #{frag['table']} row {frag['row']} col {frag['col']}")
            result["located"] = _same_number(cell, raw)
            result["grounded"] = result["located"] or str(raw) in table.get_text(" ")
        elif kind == "OCR_Document":
            from agents.ocr_vocabulary_agent import nfc, process_document

            path = os.path.join("data", parts["file"])
            key = f"ocr|{path}"
            if key not in _cache:
                _cache[key] = {p["page"]: nfc(re.sub(r"\s+", " ", p["text"])) for p in process_document(path)["pages"]}
            text = _cache[key][int(parts["page"])]
            start = int(parts["char"])
            phrase = nfc(record.get("variety_or_context") or "")
            result.update(found=text[start:start + len(phrase)], where=f"{path} page {parts['page']} character {start}")
            result["located"] = bool(phrase) and text[start:start + len(phrase)] == phrase
            result["grounded"] = str(raw) in text
    except Exception as error:  # an unresolvable locator is a provenance failure, not a crash
        result["where"] = f"could not resolve: {error}"
    return result


def sample_records(per_group: int, seed: int = 7) -> List[Dict[str, Any]]:
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    rng, out = random.Random(seed), []
    for (group,) in conn.execute("SELECT DISTINCT source_type FROM extracted_records ORDER BY 1").fetchall():
        ids = [r[0] for r in conn.execute("SELECT record_id FROM extracted_records WHERE source_type = ? AND is_missing = 0 ORDER BY 1", (group,))]
        for record_id in rng.sample(ids, min(per_group, len(ids))):
            out.append(dict(conn.execute("SELECT * FROM extracted_records WHERE record_id = ?", (record_id,)).fetchone()))
    conn.close()
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Trace database rows back to their source")
    parser.add_argument("--n", type=int, default=3)
    parser.add_argument("--seed", type=int, default=None, help="omit for a random pick")
    parser.add_argument("--record-id", type=int, default=None)
    args = parser.parse_args()
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    if args.record_id:
        rows = [dict(conn.execute("SELECT * FROM extracted_records WHERE record_id = ?", (args.record_id,)).fetchone())]
    else:
        ids = [r[0] for r in conn.execute("SELECT record_id FROM extracted_records WHERE is_missing = 0")]
        rng = random.Random(args.seed)
        rows = [dict(conn.execute("SELECT * FROM extracted_records WHERE record_id = ?", (i,)).fetchone()) for i in rng.sample(ids, args.n)]
    ok = 0
    for row in rows:
        result = trace(row)
        ok += result["located"]
        print(f"\nrecord {row['record_id']}: {row['crop']} | {row['location_name']} | {row['period']} | {row['variable']} = {row['value']} {row['unit']}")
        print(f"  agent {row['agent']}, run {row['run_id']}")
        print(f"  source: {result['where']}")
        print(f"  value at source: {result['found']!r}  (stored raw value {row['raw_value']!r})  ->  {'TRACED' if result['located'] else 'NOT TRACED'}")
    print(f"\n{ok} of {len(rows)} rows traced to their source location")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
