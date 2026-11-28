"""
ocr_vocabulary_agent.py
OCR Vocabulary Agent for Punjabi (Gurmukhi) bulletins, scans and photos.

Why it exists
-------------
The PAU "Changi Kheti" PDFs in `data/*_p.pdf` do not carry a usable Unicode text layer.
Pages are either (a) typeset in legacy ASCII fonts (GurbaniLipi / AnmolLipi), so the text
layer reads `pMjwb AYgrIklcrl XUnIvristI`, or (b) scanned images with a junk hidden-OCR layer.
Reading that layer directly produces garbage downstream. This agent recovers real Unicode
Gurmukhi and turns it into a checked agronomic vocabulary.

Per-page decision (fixed code, no model):
  1. `unicode_text_layer` - the text layer already contains Gurmukhi -> use it as is.
  2. `legacy_font_map`    - spans set in a legacy Punjabi font -> exact font-map conversion.
  3. `raster_ocr`         - anything else (scans, photos) -> render at 250 dpi, Tesseract `pan+eng`.

Model decision: only the Tesseract LSTM recogniser in strategy 3.

Usage
-----
    python agents/ocr_vocabulary_agent.py data/3_p.pdf --pages 1-5
    python agents/ocr_vocabulary_agent.py scan.png --out vocab.json
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

try:
    from agents.gurmukhi_lexicon import (
        GURMUKHI_RE, GURMUKHI_WORD_RE, LEGACY_FONT_RE, PHRASES, STOPWORDS,
        legacy_to_unicode, lookup, nfc, romanize,
    )
except ImportError:  # executed as a script from inside agents/
    from gurmukhi_lexicon import (
        GURMUKHI_RE, GURMUKHI_WORD_RE, LEGACY_FONT_RE, PHRASES, STOPWORDS,
        legacy_to_unicode, lookup, nfc, romanize,
    )

AGENT_NAME = "ocr_vocabulary_agent"
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
BUNDLED_TESSDATA = Path(__file__).resolve().parent / "tessdata"
OCR_DPI = 250
MIN_GURMUKHI_CHARS = 20  # below this a text layer is treated as empty

ProgressFn = Callable[[Dict[str, Any]], None]


class OCRUnavailable(RuntimeError):
    """Raised when raster OCR is needed but Tesseract or the Punjabi model is missing."""


# ---------------------------------------------------------------------------
# Tesseract plumbing
# ---------------------------------------------------------------------------
_tessdata_dir: Optional[str] = None


def _system_tessdata_dirs() -> Iterable[Path]:
    env = os.environ.get("TESSDATA_PREFIX")
    if env:
        yield Path(env)
    for pattern in ("/usr/share/tesseract-ocr/*/tessdata", "/usr/share/tessdata",
                    "/usr/local/share/tessdata", "/opt/homebrew/share/tessdata",
                    "C:/Program Files/Tesseract-OCR/tessdata"):
        base = Path(pattern.split("*")[0])
        if "*" in pattern:
            if base.exists():
                yield from sorted(base.glob("*/tessdata"))
        else:
            yield Path(pattern)


def ocr_status() -> Dict[str, Any]:
    """Report whether raster OCR can run here, and with which languages."""
    binary = shutil.which("tesseract")
    langs = []
    if binary:
        try:
            langs = _prepare_tessdata()[1]
        except OCRUnavailable:
            langs = []
    return {"tesseract": bool(binary), "languages": langs, "ready": bool(binary) and "pan" in langs}


def _prepare_tessdata() -> Tuple[str, List[str]]:
    """
    Build one tessdata directory holding the bundled Punjabi model plus the system English
    model (when installed), so `pan+eng` works without touching system folders.
    """
    global _tessdata_dir
    if _tessdata_dir and Path(_tessdata_dir).exists():
        return _tessdata_dir, sorted(p.stem for p in Path(_tessdata_dir).glob("*.traineddata"))

    sources: Dict[str, Path] = {}
    for directory in _system_tessdata_dirs():
        for lang in ("pan", "eng"):
            candidate = directory / f"{lang}.traineddata"
            if lang not in sources and candidate.exists():
                sources[lang] = candidate
    bundled = BUNDLED_TESSDATA / "pan.traineddata"
    if "pan" not in sources and bundled.exists():
        sources["pan"] = bundled
    if "pan" not in sources:
        raise OCRUnavailable(
            "Punjabi OCR model not found. Expected agents/tessdata/pan.traineddata "
            "or a system install (apt install tesseract-ocr-pan)."
        )
    target = Path(tempfile.mkdtemp(prefix="agri_tessdata_"))
    for lang, src in sources.items():
        shutil.copyfile(src, target / f"{lang}.traineddata")
    _tessdata_dir = str(target)
    return _tessdata_dir, sorted(sources)


def run_tesseract(image_path: str, psm: int = 3) -> str:
    """Tool call: Tesseract LSTM OCR with the Punjabi (+English) model."""
    if not shutil.which("tesseract"):
        raise OCRUnavailable("Tesseract is not installed (apt install tesseract-ocr).")
    tessdata, langs = _prepare_tessdata()
    lang_arg = "+".join(l for l in ("pan", "eng") if l in langs)
    proc = subprocess.run(
        ["tesseract", image_path, "-", "--tessdata-dir", tessdata, "-l", lang_arg, "--psm", str(psm)],
        capture_output=True, text=True, encoding="utf-8", timeout=180,
    )
    if proc.returncode != 0:
        raise OCRUnavailable(f"Tesseract failed: {proc.stderr.strip()[:300]}")
    return nfc(proc.stdout)


# ---------------------------------------------------------------------------
# Page reading
# ---------------------------------------------------------------------------
def gurmukhi_count(text: str) -> int:
    return len(GURMUKHI_RE.findall(text))


def _legacy_layer_to_unicode(page) -> Tuple[str, int, int]:
    """Convert spans set in legacy Punjabi fonts; keep other spans (English, numerals) as they are."""
    lines_out: List[str] = []
    legacy_chars = other_chars = 0
    for block in page.get_text("dict").get("blocks", []):
        for line in block.get("lines", []):
            parts = []
            for span in line.get("spans", []):
                text = span.get("text", "")
                font = span.get("font", "").split("+")[-1]
                if LEGACY_FONT_RE.search(font):
                    legacy_chars += len(text.strip())
                    parts.append(legacy_to_unicode(text))
                else:
                    other_chars += len(text.strip())
                    parts.append(text)
            joined = "".join(parts).strip()
            if joined:
                lines_out.append(joined)
        lines_out.append("")
    return "\n".join(lines_out).strip(), legacy_chars, other_chars


def read_pdf_page(doc, page_index: int, workdir: str) -> Dict[str, Any]:
    """Decide the strategy for one PDF page and return its Unicode text plus the decision trace."""
    page = doc[page_index]
    started = time.perf_counter()
    raw_layer = page.get_text("text")

    if gurmukhi_count(raw_layer) >= MIN_GURMUKHI_CHARS:
        strategy, text = "unicode_text_layer", nfc(raw_layer)
        reason = f"text layer already holds {gurmukhi_count(raw_layer)} Gurmukhi characters"
    else:
        converted, legacy_chars, other_chars = _legacy_layer_to_unicode(page)
        if legacy_chars >= MIN_GURMUKHI_CHARS and legacy_chars >= other_chars:
            strategy, text = "legacy_font_map", converted
            reason = f"{legacy_chars} characters set in legacy Punjabi fonts; converted by font map"
        else:
            image_path = os.path.join(workdir, f"page_{page_index + 1}.png")
            page.get_pixmap(dpi=OCR_DPI).save(image_path)
            strategy, text = "raster_ocr", run_tesseract(image_path)
            reason = (f"no usable text layer ({len(raw_layer.strip())} junk characters); "
                      f"rendered at {OCR_DPI} dpi for Tesseract pan+eng")
    return {
        "page": page_index + 1,
        "strategy": strategy,
        "reason": reason,
        "text": text,
        "gurmukhi_chars": gurmukhi_count(text),
        "latency_sec": round(time.perf_counter() - started, 3),
    }


def parse_page_range(spec: Optional[str], total: int, limit: Optional[int] = None) -> List[int]:
    """'1-3,7' -> zero-based page indexes, clipped to the document."""
    if not spec:
        pages = list(range(total))
    else:
        pages = []
        for part in spec.split(","):
            part = part.strip()
            if not part:
                continue
            lo, _, hi = part.partition("-")
            start, end = int(lo), int(hi or lo)
            pages.extend(range(start - 1, end))
        pages = sorted({p for p in pages if 0 <= p < total})
    return pages[:limit] if limit else pages


# ---------------------------------------------------------------------------
# Vocabulary building
# ---------------------------------------------------------------------------
def build_vocabulary(pages: List[Dict[str, Any]], source: str) -> Dict[str, Any]:
    """
    Tokenise recognised text into Gurmukhi terms, drop function words, and gloss each term
    against the agronomic lexicon. Every entry keeps the pages it was seen on (locator).
    """
    counts: Counter = Counter()
    seen_on: Dict[str, set] = defaultdict(set)
    total_tokens = content_tokens = 0

    for page in pages:
        text = nfc(page["text"])
        for phrase in PHRASES:
            hits = text.count(phrase)
            if hits:
                counts[phrase] += hits
                seen_on[phrase].add(page["page"])
        for token in GURMUKHI_WORD_RE.findall(text):
            total_tokens += 1
            if len(token) < 2 or token in STOPWORDS:
                continue
            content_tokens += 1
            counts[token] += 1
            seen_on[token].add(page["page"])

    entries = []
    glossed_tokens = 0
    for term, count in counts.items():
        match = lookup(term)
        if match and " " not in term:
            glossed_tokens += count
        page_list = sorted(seen_on[term])
        entries.append({
            "term": term,
            "roman": " ".join(romanize(w) for w in term.split()),
            "english": match[0] if match else None,
            "category": match[1] if match else None,
            "count": count,
            "pages": page_list,
            "locator": f"file={source};page={page_list[0]}",
        })
    entries.sort(key=lambda e: (-e["count"], e["term"]))
    glossed = [e for e in entries if e["english"]]
    by_category = Counter(e["category"] for e in glossed)

    return {
        "entries": entries,
        "summary": {
            "tokens": total_tokens,
            "content_tokens": content_tokens,
            "unique_terms": len(entries),
            "glossed_terms": len(glossed),
            "unglossed_terms": len(entries) - len(glossed),
            "glossary_token_coverage": round(glossed_tokens / content_tokens, 4) if content_tokens else 0.0,
            "by_category": dict(by_category.most_common()),
        },
    }


# ---------------------------------------------------------------------------
# Structured facts (seed rates and fertilizer doses stated per acre)
# ---------------------------------------------------------------------------
_NUM = r"(\d+(?:\.\d+)?)"
_KG = r"(?:ਕਿਲੋ|ਕਿੱਲੋ|ਕਿਲੋਗ੍ਰਾਮ)"
SEED_RATE_RE = re.compile(_NUM + r"\s*" + _KG + r"\s+ਬੀਜ\s+ਪ੍ਰਤੀ\s+ਏਕੜ")
FERTILIZER_TERMS = {
    "UREA_DOSE": r"ਯੂਰੀਆ",
    "DAP_DOSE": r"ਡੀ\.?\s?ਏ\.?\s?ਪੀ\.?",
    "SSP_DOSE": r"(?:ਸਿੰਗਲ\s+)?ਸੁਪਰ\s?ਫਾਸਫੇਟ",
    "MOP_DOSE": r"ਮਿਊਰੇਟ\s+ਆਫ\s+ਪੋਟਾਸ਼",
}
FERTILIZER_RES = {var: re.compile(_NUM + r"\s*" + _KG + r"\s+" + term) for var, term in FERTILIZER_TERMS.items()}
SENTENCE_SPLIT_RE = re.compile(r"[।\.](?!\d)")
# Gurmukhi crop word -> canonical crop used across the unified store
CROP_TERMS = {
    "ਕਣਕ": "Wheat", "ਝੋਨਾ": "Rice (Paddy)", "ਝੋਨੇ": "Rice (Paddy)", "ਬਾਸਮਤੀ": "Rice (Paddy)", "ਮੱਕੀ": "Maize",
    "ਨਰਮਾ": "Cotton", "ਨਰਮੇ": "Cotton", "ਕਪਾਹ": "Cotton", "ਕਮਾਦ": "Sugarcane", "ਗੰਨਾ": "Sugarcane", "ਗੰਨੇ": "Sugarcane",
    "ਸਰ੍ਹੋਂ": "Rapeseed & Mustard", "ਰਾਇਆ": "Rapeseed & Mustard", "ਛੋਲੇ": "Gram", "ਮੂੰਗੀ": "Moong", "ਮਾਂਹ": "Mash",
    "ਸੂਰਜਮੁਖੀ": "Sunflower", "ਮੂੰਗਫਲੀ": "Groundnut", "ਆਲੂ": "Potato", "ਪਿਆਜ਼": "Onion", "ਟਮਾਟਰ": "Tomato",
    "ਮਿਰਚ": "Chilli", "ਮਿਰਚਾਂ": "Chilli", "ਭਿੰਡੀ": "Okra", "ਬੈਂਗਣ": "Brinjal", "ਹਲਦੀ": "Turmeric", "ਬਾਜਰਾ": "Bajra",
    "ਜਵਾਰ": "Sorghum", "ਬਰਸੀਮ": "Berseem", "ਲੋਬੀਆ": "Cowpea", "ਖੀਰਾ": "Cucumber", "ਖ਼ਰਬੂਜ਼ਾ": "Muskmelon",
    "ਤਰਬੂਜ਼": "Watermelon", "ਅਰਹਰ": "Arhar", "ਸੋਇਆਬੀਨ": "Soybean", "ਜੰਤਰ": "Dhaincha", "ਢੈਂਚਾ": "Dhaincha", "ਢੈਂਚੇ": "Dhaincha",
}
_CROP_RE = re.compile("|".join(sorted((re.escape(nfc(t)) for t in CROP_TERMS), key=len, reverse=True)))
_CROP_LOOKUP = {nfc(k): v for k, v in CROP_TERMS.items()}
YEAR_RE = re.compile(r"\b(20[0-4]\d)\b")


def detect_issue_year(pages: List[Dict[str, Any]]) -> Optional[str]:
    """The magazine prints its issue month and year on the cover and in the page headers."""
    years = Counter(y for page in pages for y in YEAR_RE.findall(page["text"][:400]))
    return years.most_common(1)[0][0] if years else None


def _crop_for(text: str, sentence: str, in_sentence: int, position: int) -> str:
    """Crop named earlier in the same sentence, else the last `crop:` heading, else the nearest crop."""
    same = [m.group(0) for m in _CROP_RE.finditer(sentence[:in_sentence])]
    if same:
        return _CROP_LOOKUP[same[-1]]
    before = text[:position]
    headings = [m.group(1) for m in re.finditer("(" + _CROP_RE.pattern + r")\s*:", before)]
    if headings:
        return _CROP_LOOKUP[headings[-1]]
    nearest = [m.group(0) for m in _CROP_RE.finditer(before)]
    return _CROP_LOOKUP[nearest[-1]] if nearest else "ALL_CROPS"


def extract_facts(pages: List[Dict[str, Any]], source: str, period: str) -> List[Dict[str, Any]]:
    """
    Tool: pull per-acre seed rates and fertilizer doses out of recognised Gurmukhi text.
    Deliberately narrow (explicit number + kg + named input + "per acre" in one sentence) so that
    what it returns is precise. The crop is the nearest crop named earlier on the page.
    """
    facts: List[Dict[str, Any]] = []
    for page in pages:
        text = nfc(re.sub(r"\s+", " ", page["text"]))
        offset = 0
        for sentence in SENTENCE_SPLIT_RE.split(text):
            start = text.find(sentence, offset)
            offset = start + len(sentence) if start >= 0 else offset
            if "ਪ੍ਰਤੀ ਏਕੜ" not in sentence:
                continue
            found = [("SEED_RATE", m) for m in SEED_RATE_RE.finditer(sentence)]
            for variable, pattern in FERTILIZER_RES.items():
                found.extend((variable, m) for m in pattern.finditer(sentence))
            for variable, match in found:
                position = max(start, 0) + match.start()
                crop = _crop_for(text, sentence, match.start(), position)
                facts.append({
                    "crop": crop, "variety_or_context": match.group(0), "location_lgd": 3, "location_name": "Punjab",
                    "period": period, "variable": variable, "raw_value": match.group(1), "raw_unit": "ਕਿਲੋ ਪ੍ਰਤੀ ਏਕੜ",
                    "value": float(match.group(1)), "unit": "kg/acre",
                    "source_locator": f"file={source};page={page['page']};char={position}",
                })
    unique = {}
    for fact in facts:  # the same statement can be matched once per pattern only
        unique[(fact["source_locator"], fact["variable"])] = fact
    return list(unique.values())


def ingest_to_store(result: Dict[str, Any], db_path: str, source_name: str) -> Dict[str, Any]:
    """Write facts to `extracted_records` and the recognised Gurmukhi pages to `rag_chunks`."""
    try:
        from agents import unified_store
    except ImportError:
        import unified_store
    records = [{**fact, "source": source_name, "source_type": "OCR_Document", "agent": AGENT_NAME,
                "run_id": result["run_id"]} for fact in result["facts"]]
    conn = unified_store.connect(db_path)
    written, quarantined = unified_store.upsert_records(conn, records)
    chunks = 0
    for page in result["pages"]:
        if page["gurmukhi_chars"] < MIN_GURMUKHI_CHARS:
            continue
        gloss = "; ".join(f"{e['term']} = {e['english']}" for e in result["vocabulary"]
                          if e["english"] and page["page"] in e["pages"])[:4000]
        conn.execute(
            "INSERT INTO rag_chunks (source, agent, run_id, source_locator, crop, language_original, text_original, text_english) "
            "VALUES (?, ?, ?, ?, 'ALL_CROPS', 'Punjabi (Gurmukhi)', ?, ?) "
            "ON CONFLICT(source, source_locator) DO UPDATE SET run_id = excluded.run_id, "
            "text_original = excluded.text_original, text_english = excluded.text_english",
            (source_name, AGENT_NAME, result["run_id"], f"file={result['source']};page={page['page']}",
             page["text"], f"Key terms on this page: {gloss}" if gloss else "No glossed terms on this page."),
        )
        chunks += 1
    conn.commit()
    conn.close()
    return {"records_written": written, "chunks_written": chunks, "quarantined": quarantined}


# ---------------------------------------------------------------------------
# Agent entry point
# ---------------------------------------------------------------------------
def process_document(
    path: str,
    pages: Optional[str] = None,
    max_pages: Optional[int] = None,
    on_progress: Optional[ProgressFn] = None,
    default_period: str = "2025-26",
) -> Dict[str, Any]:
    """
    Run the agent on a PDF or an image. Returns page texts, the per-page decision trace and the
    vocabulary. `on_progress` receives one event per page so callers can stream results.
    """
    source_path = Path(path)
    if not source_path.exists():
        raise FileNotFoundError(f"Input not found: {path}")
    run_id = f"ocr-{uuid.uuid4().hex[:8]}"
    started = time.perf_counter()
    notify = on_progress or (lambda event: None)
    trace = [f"[1. SOURCE INPUT] file='{source_path.name}', agent='{AGENT_NAME}', run_id='{run_id}'"]
    page_results: List[Dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="agri_ocr_") as workdir:
        if source_path.suffix.lower() in IMAGE_EXTENSIONS:
            trace.append("[2. AGENT DECISION] Image input -> raster_ocr (Tesseract pan+eng).")
            trace.append("[3. TOOL CALL] read_page(page=1, strategy='raster_ocr')")
            t0 = time.perf_counter()
            text = run_tesseract(str(source_path))
            page_results.append({
                "page": 1, "strategy": "raster_ocr", "reason": "image input has no text layer",
                "text": text, "gurmukhi_chars": gurmukhi_count(text),
                "latency_sec": round(time.perf_counter() - t0, 3),
            })
            notify({"type": "page", "index": 1, "total": 1, **_page_meta(page_results[-1])})
        elif source_path.suffix.lower() == ".pdf":
            import pymupdf  # imported lazily so the lexicon/vocabulary code works without it

            with pymupdf.open(str(source_path)) as doc:
                wanted = parse_page_range(pages, len(doc), max_pages)
                trace.append(
                    f"[2. AGENT DECISION] PDF with {len(doc)} pages; reading {len(wanted)} "
                    "page(s), choosing unicode_text_layer / legacy_font_map / raster_ocr per page."
                )
                for position, index in enumerate(wanted, start=1):
                    result = read_pdf_page(doc, index, workdir)
                    page_results.append(result)
                    trace.append(
                        f"[3. TOOL CALL] read_page(page={result['page']}, strategy='{result['strategy']}') "
                        f"-> {result['gurmukhi_chars']} Gurmukhi chars in {result['latency_sec']}s; {result['reason']}"
                    )
                    notify({"type": "page", "index": position, "total": len(wanted), **_page_meta(result)})
        else:
            raise ValueError(f"Unsupported input type '{source_path.suffix}'. Use a PDF or an image.")

    vocabulary = build_vocabulary(page_results, source_path.name)
    issue_year = detect_issue_year(page_results)
    trace.append(f"[3. TOOL CALL] extract_facts(source='{source_path.name}', period='{issue_year or default_period}')")
    facts = extract_facts(page_results, source_path.name, issue_year or default_period)
    strategies = Counter(p["strategy"] for p in page_results)
    summary = vocabulary["summary"]
    trace.append(
        f"[4. TOOL RESULT] strategies={dict(strategies)}; {summary['tokens']} Gurmukhi tokens, "
        f"{summary['unique_terms']} unique terms."
    )
    trace.append(
        f"[5. OUTPUT] vocabulary with {summary['glossed_terms']} glossed and "
        f"{summary['unglossed_terms']} unglossed terms; {len(facts)} per-acre facts; "
        f"locators file={source_path.name};page=N."
    )
    return {
        "run_id": run_id,
        "agent": AGENT_NAME,
        "source": source_path.name,
        "status": "COMPLETE" if summary["tokens"] else "NO_GURMUKHI_FOUND",
        "pages": page_results,
        "strategies": dict(strategies),
        "vocabulary": vocabulary["entries"],
        "facts": facts,
        "issue_year": issue_year,
        "summary": summary,
        "trace_log": trace,
        "elapsed_sec": round(time.perf_counter() - started, 3),
    }


def _page_meta(page: Dict[str, Any]) -> Dict[str, Any]:
    return {k: page[k] for k in ("page", "strategy", "reason", "gurmukhi_chars", "latency_sec")}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="OCR Punjabi PDFs/images and build an agronomic vocabulary")
    parser.add_argument("input", help="PDF or image path")
    parser.add_argument("--pages", default=None, help="Page selection for PDFs, e.g. '1-3,7' (default: all)")
    parser.add_argument("--out", default=None, help="Write the full JSON result to this path")
    parser.add_argument("--top", type=int, default=25, help="Vocabulary rows to print")
    args = parser.parse_args(argv)

    try:
        result = process_document(
            args.input, pages=args.pages,
            on_progress=lambda e: print(f"  page {e['page']}: {e['strategy']} ({e['gurmukhi_chars']} chars, {e['latency_sec']}s)"),
        )
    except (OCRUnavailable, FileNotFoundError, ValueError) as error:
        print(f"[{AGENT_NAME}] {error}", file=sys.stderr)
        return 1

    for line in result["trace_log"]:
        print(line)
    print(f"\n{'term':<18}{'roman':<22}{'english':<30}{'count':>5}  pages")
    for entry in result["vocabulary"][: args.top]:
        print(f"{entry['term']:<18}{entry['roman']:<22}{(entry['english'] or '-'):<30}{entry['count']:>5}  {entry['pages'][:6]}")
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nSaved {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
