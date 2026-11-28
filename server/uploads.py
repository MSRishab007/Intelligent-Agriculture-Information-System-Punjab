"""
uploads.py - reads a file a visitor uploads, whatever its format, and describes what is in it.

  tables     .csv .tsv .xlsx .xlsm .json      -> columns, types, summaries, district match, preview
  documents  .pdf .docx .txt .md .html        -> text (Punjabi PDFs go through the OCR vocabulary agent)
  images     .png .jpg .tif .webp .bmp        -> OCR (Punjabi + English)
  anything else                               -> identified by its first bytes; read as text if it is text

Every upload is saved on disk under AGRI_UPLOAD_DIR (default: <repo>/uploads):

    uploads/<id>/<original file name>   the file as uploaded
    uploads/<id>/result.json            the summary returned to the visitor
    uploads/<id>/passages.json          text passages used to answer questions about the file

The id is a random 32-character token; a file is only read or searched by a request that carries
its id. `remove()` deletes the folder. The oldest uploads are pruned once the folder passes
AGRI_UPLOAD_MAX_MB (default 2048).
"""

import csv
import io
import json
import os
import re
import shutil
import tempfile
import uuid
import zipfile
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from agents import ocr_vocabulary_agent, unified_store

MAX_ROWS, PREVIEW_ROWS, MAX_PASSAGES, MAX_TEXT = 20000, 40, 1500, 200_000
TABLE_EXT = {".csv", ".tsv", ".xlsx", ".xlsm", ".json"}
IMAGE_EXT = ocr_vocabulary_agent.IMAGE_EXTENSIONS
MAGIC = [(b"%PDF", "PDF document"), (b"PK\x03\x04", "ZIP container (Office document or archive)"), (b"\x89PNG", "PNG image"),
         (b"\xff\xd8\xff", "JPEG image"), (b"GIF8", "GIF image"), (b"\xd0\xcf\x11\xe0", "Legacy Office file (.doc/.xls)"),
         (b"SQLite format 3", "SQLite database"), (b"PAR1", "Parquet file"), (b"\x1f\x8b", "Gzip archive")]

ID_RE = re.compile(r"^[0-9a-f]{32}$")
_store: "OrderedDict[str, List[Dict[str, str]]]" = OrderedDict()  # in-memory cache of passages


def upload_dir() -> Path:
    path = Path(os.environ.get("AGRI_UPLOAD_DIR") or Path(__file__).resolve().parents[1] / "uploads")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _folder(upload_id: str) -> Optional[Path]:
    """Folder for an id, or None when the id is malformed (never build a path from arbitrary text)."""
    return upload_dir() / upload_id if ID_RE.match(upload_id or "") else None


def _safe_name(name: str) -> str:
    cleaned = re.sub(r"[^\w.\- ()\u0A00-\u0A7F]", "_", os.path.basename(name or "upload")).strip(". ")[:120]
    return cleaned or "upload"


def passages_for(upload_ids: List[str]) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    for upload_id in upload_ids:
        if upload_id not in _store:
            folder = _folder(upload_id)
            if folder and (folder / "passages.json").exists():
                _cache(upload_id, json.loads((folder / "passages.json").read_text(encoding="utf-8")))
        out.extend(_store.get(upload_id, []))
    return out


def _cache(upload_id: str, passages: List[Dict[str, str]]) -> None:
    _store[upload_id] = passages[:MAX_PASSAGES]
    while len(_store) > 40:
        _store.popitem(last=False)


def _save(upload_id: str, name: str, data: Optional[bytes], result: Dict[str, Any], passages: List[Dict[str, str]]) -> None:
    folder = _folder(upload_id)
    folder.mkdir(parents=True, exist_ok=True)
    if data is not None:
        (folder / _safe_name(name)).write_bytes(data)
    (folder / "result.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    (folder / "passages.json").write_text(json.dumps(passages[:MAX_PASSAGES], ensure_ascii=False), encoding="utf-8")
    _prune()


def _prune() -> None:
    """Delete the oldest uploads once the folder is over its size budget."""
    budget = float(os.environ.get("AGRI_UPLOAD_MAX_MB", "2048")) * 1e6
    folders = sorted((p for p in upload_dir().iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime)
    sizes = {p: sum(f.stat().st_size for f in p.iterdir() if f.is_file()) for p in folders}
    total = sum(sizes.values())
    for folder in folders[:-1]:  # never the upload that was just saved
        if total <= budget:
            break
        shutil.rmtree(folder, ignore_errors=True)
        _store.pop(folder.name, None)
        total -= sizes[folder]


def load(upload_id: str) -> Optional[Dict[str, Any]]:
    """The saved summary for an earlier upload, or None if it is unknown or was removed."""
    folder = _folder(upload_id)
    if not folder or not (folder / "result.json").exists():
        return None
    return json.loads((folder / "result.json").read_text(encoding="utf-8"))


def remove(upload_id: str) -> bool:
    folder = _folder(upload_id)
    _store.pop(upload_id, None)
    if not folder or not folder.exists():
        return False
    shutil.rmtree(folder, ignore_errors=True)
    return True


def _decode(data: bytes) -> Optional[str]:
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            text = data.decode(encoding)
            if text.count("\x00") < len(text) * 0.01:
                return text
        except UnicodeDecodeError:
            continue
    text = data.decode("latin-1")
    printable = sum(ch.isprintable() or ch in "\r\n\t" for ch in text[:4000])
    return text if printable > 0.95 * min(len(text), 4000) else None


def _number(value: Any) -> Optional[float]:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if value == value else None
    try:
        return float(str(value).replace(",", "").replace("₹", "").strip())
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------
def _describe_table(header: List[str], rows: List[List[Any]], total_rows: int, label: str) -> Dict[str, Any]:
    header = [str(h).strip() if h not in (None, "") else f"column_{i + 1}" for i, h in enumerate(header)]
    columns, numeric_columns = [], []
    district_column, district_hits = None, {}
    for index, name in enumerate(header):
        values = [row[index] for row in rows if index < len(row) and row[index] not in (None, "")]
        numbers = [n for n in (_number(v) for v in values) if n is not None]
        is_numeric = bool(values) and len(numbers) >= 0.9 * len(values)
        column = {"name": name, "type": "number" if is_numeric else "text", "filled": len(values),
                  "distinct": len({str(v) for v in values})}
        if is_numeric:
            column.update(min=min(numbers), max=max(numbers), mean=round(sum(numbers) / len(numbers), 4), sum=round(sum(numbers), 4))
            numeric_columns.append(index)
        else:
            column["examples"] = [str(v)[:40] for v in list(dict.fromkeys(values))[:4]]
            matched = {}
            for value in values:
                resolved = unified_store.resolve_district(value)
                if resolved and resolved[0] != unified_store.PUNJAB_STATE_LGD:
                    matched[resolved[1]] = matched.get(resolved[1], 0) + 1
            if len(matched) >= 3 and len(matched) > len(district_hits):
                district_column, district_hits = index, matched
        columns.append(column)

    by_district = {}
    if district_column is not None:
        useful = [i for i in numeric_columns if "code" not in header[i].lower() and columns[i]["distinct"] > 1]
        for index in useful[:8]:
            totals: Dict[str, List[float]] = {}
            for row in rows:
                resolved = unified_store.resolve_district(row[district_column] if district_column < len(row) else None)
                number = _number(row[index]) if index < len(row) else None
                if resolved and number is not None:
                    totals.setdefault(resolved[1], []).append(number)
            by_district[header[index]] = sorted(
                ({"district": d, "sum": round(sum(v), 4), "mean": round(sum(v) / len(v), 4), "rows": len(v)} for d, v in totals.items()),
                key=lambda item: -item["sum"])
    return {
        "label": label, "rows": total_rows, "columns": columns, "header": header,
        "preview": [[("" if c is None else c if isinstance(c, (int, float)) else str(c)[:80]) for c in row] for row in rows[:PREVIEW_ROWS]],
        "district_column": header[district_column] if district_column is not None else None,
        "districts_matched": len(district_hits), "by_district": by_district,
    }


def _table_passages(name: str, header: List[str], rows: List[List[Any]]) -> List[Dict[str, str]]:
    return [{"source": f"Your file: {name}", "locator": f"upload={name};row={number}",
             "text": "; ".join(f"{h}: {c}" for h, c in zip(header, row) if c not in (None, "")) + "."}
            for number, row in enumerate(rows[:MAX_PASSAGES], start=2)]


def _read_delimited(text: str) -> Tuple[List[str], List[List[str]]]:
    sample = text[:8000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel_tab if sample.count("\t") > sample.count(",") else csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    return (rows[0], rows[1:]) if rows else ([], [])


def _json_table(payload: Any) -> Optional[Tuple[List[str], List[List[Any]]]]:
    if isinstance(payload, dict):
        for value in payload.values():
            found = _json_table(value) if isinstance(value, (list, dict)) else None
            if found:
                return found
        return None
    if isinstance(payload, list) and payload and all(isinstance(item, dict) for item in payload[:50]):
        header = list(dict.fromkeys(key for item in payload[:200] for key in item))
        return header, [[item.get(key) if not isinstance(item.get(key), (dict, list)) else json.dumps(item.get(key))[:80]
                         for key in header] for item in payload]
    return None


# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------
def _text_result(name: str, text: str, how: str) -> Tuple[Dict[str, Any], List[Dict[str, str]]]:
    text = text[:MAX_TEXT]
    words = text.split()
    chunks = [" ".join(words[i:i + 150]) for i in range(0, len(words), 130)][:MAX_PASSAGES]
    passages = [{"source": f"Your file: {name}", "locator": f"upload={name};part={n}", "text": chunk}
                for n, chunk in enumerate(chunks, start=1)]
    gurmukhi = ocr_vocabulary_agent.gurmukhi_count(text)
    return ({"how": how, "characters": len(text), "words": len(words),
             "language": "Punjabi (Gurmukhi)" if gurmukhi > 0.3 * max(len(text), 1) else "English or other",
             "preview": text[:3000]}, passages)


def _english_like(text: str) -> bool:
    """True for a real Latin-script text layer; false for junk hidden layers and legacy-font Punjabi."""
    words = text.split()
    plain = sum(1 for w in words if re.fullmatch(r"[A-Za-z][a-z]+[.,;:]?", w) and re.search(r"[aeiouy]", w.lower()))
    return len(words) >= 30 and plain / len(words) > 0.5


def _html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript|head)\b.*?</\1>", " ", raw)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw)).strip()


def _docx_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        xml = archive.read("word/document.xml").decode("utf-8", errors="ignore")
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", xml.replace("</w:p>", "\n"))).strip()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def analyse(name: str, data: bytes, pages: Optional[str] = None, max_pages: int = 12, keep_file: bool = True) -> Dict[str, Any]:
    """
    Describe an uploaded file and save it. Never raises for an unreadable file: it reports what it
    could tell. `keep_file=False` (corpus samples) saves the summary but not another copy of the file.
    """
    upload_id = uuid.uuid4().hex
    extension = os.path.splitext(name)[1].lower()
    detected = next((label for magic, label in MAGIC if data.startswith(magic)), None)
    result: Dict[str, Any] = {"id": upload_id, "name": name, "size": len(data), "kind": "unknown",
                              "detected": detected, "notes": [], "table": None, "text": None, "ocr": None}
    passages: List[Dict[str, str]] = []
    try:
        if extension in (".xlsx", ".xlsm") or (detected and "ZIP" in detected and extension not in (".docx", ".zip")
                                                   and b"xl/workbook.xml" in data[:200000] + data[-200000:]):
            from openpyxl import load_workbook

            book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            sheet = book[book.sheetnames[0]]
            rows = []
            for row in sheet.iter_rows(values_only=True):
                if any(cell not in (None, "") for cell in row):
                    rows.append(list(row))
                if len(rows) > MAX_ROWS:
                    result["notes"].append(f"Only the first {MAX_ROWS:,} rows were read.")
                    break
            # the header is the first row that is mostly text and mostly filled
            filled = [sum(c not in (None, "") for c in row) for row in rows[:30]]
            widest = max(filled) if filled else 0
            start = next((i for i, row in enumerate(rows[:30])
                          if filled[i] >= max(2, 0.6 * widest) and sum(isinstance(c, str) for c in row) >= 0.6 * filled[i]), 0)
            if len(book.sheetnames) > 1:
                result["notes"].append(f"The workbook has {len(book.sheetnames)} sheets; showing '{book.sheetnames[0]}'.")
            result.update(kind="table", table=_describe_table(rows[start], rows[start + 1:], len(rows) - start - 1, f"Sheet '{book.sheetnames[0]}'"))
            passages = _table_passages(name, result["table"]["header"], rows[start + 1:])
        elif extension == ".json":
            payload = json.loads(_decode(data) or "")
            table = _json_table(payload)
            if table:
                result.update(kind="table", table=_describe_table(table[0], table[1], len(table[1]), "JSON records"))
                passages = _table_passages(name, result["table"]["header"], table[1])
            else:
                result["kind"], (result["text"], passages) = "text", _text_result(name, json.dumps(payload, indent=1, ensure_ascii=False), "JSON without a list of records")
        elif extension in (".csv", ".tsv"):
            header, rows = _read_delimited(_decode(data) or "")
            result.update(kind="table", table=_describe_table(header, rows[:MAX_ROWS], len(rows), "Delimited text"))
            passages = _table_passages(name, result["table"]["header"], rows)
        elif extension == ".pdf" or detected == "PDF document" or extension in IMAGE_EXT or (detected or "").endswith("image"):
            suffix = extension if extension in IMAGE_EXT | {".pdf"} else (".pdf" if detected == "PDF document" else ".png")
            handle = tempfile.NamedTemporaryFile(delete=False, suffix=suffix, prefix="agri_upload_")
            try:
                handle.write(data)
                handle.close()
                english, ocr = "", None
                if suffix == ".pdf":
                    import pymupdf

                    with pymupdf.open(handle.name) as doc:
                        result["notes"].append(f"{len(doc)} pages.")
                        layer = "\n\n".join(page.get_text("text") for page in list(doc)[:40])
                    english = layer if _english_like(layer) else ""
                if not english:  # scans, legacy-font Punjabi and images go through the OCR vocabulary agent
                    ocr = ocr_vocabulary_agent.process_document(handle.name, pages=pages, max_pages=max_pages)
                    ocr["source"] = name
            finally:
                os.unlink(handle.name)
            if ocr and ocr["summary"]["tokens"] >= 8:
                for page in ocr["pages"]:
                    page["truncated"] = len(page["text"]) > 6000
                    page["text"] = page["text"][:6000]
                ocr["vocabulary_total"] = len(ocr["vocabulary"])
                ocr["vocabulary"] = ocr["vocabulary"][:500]
                result.update(kind="punjabi_document", ocr=ocr)
                gloss = "; ".join(f"{e['term']} ({e['english']})" for e in ocr["vocabulary"] if e["english"])[:3000]
                passages = [{"source": f"Your file: {name}", "locator": f"upload={name};page={p['page']}", "text": p["text"][:1500]} for p in ocr["pages"]]
                passages.append({"source": f"Your file: {name}", "locator": f"upload={name};vocabulary", "text": f"Farming terms found: {gloss}"})
            else:
                text = english or "\n".join(p["text"] for p in (ocr["pages"] if ocr else []))
                if text.strip():
                    result["kind"] = "document" if suffix == ".pdf" else "image"
                    result["text"], passages = _text_result(name, text, "PDF text layer" if english else "OCR (Tesseract)")
                else:
                    result["kind"] = "image" if suffix != ".pdf" else "document"
                    result["notes"].append("No readable text was found. The file may be a photograph or artwork.")
        elif extension == ".docx":
            result["kind"], (result["text"], passages) = "document", _text_result(name, _docx_text(data), "Word document text")
        else:
            text = _decode(data)
            if text is None:
                result["notes"].append(f"This looks like a {detected or 'binary file'} and its contents cannot be read here. "
                                       "Export it as CSV, Excel, JSON, PDF or text and upload that.")
            elif extension in (".html", ".htm") or "<html" in text[:2000].lower():
                result["kind"], (result["text"], passages) = "document", _text_result(name, _html_to_text(text), "Web page text")
            else:
                header, rows = _read_delimited(text)
                widths = {len(r) for r in rows[:50]}
                if len(header) >= 2 and len(rows) >= 2 and len(widths) == 1:
                    result.update(kind="table", table=_describe_table(header, rows[:MAX_ROWS], len(rows), "Delimited text"))
                    passages = _table_passages(name, result["table"]["header"], rows)
                else:
                    result["kind"], (result["text"], passages) = "text", _text_result(name, text, "Plain text")
    except ocr_vocabulary_agent.OCRUnavailable as error:
        result["notes"].append(str(error))
    except Exception as error:  # a damaged or mislabelled file is reported, not raised
        result["notes"].append(f"The file could not be parsed as {extension or 'its apparent type'}: {error}")
    _cache(upload_id, passages)
    result["searchable_passages"] = len(_store[upload_id])
    result["saved"] = keep_file
    result["sample"] = None if keep_file else name
    _save(upload_id, name, data if keep_file else None, result, passages)
    return result
