"""
retrieval.py - lightweight, dependency-free query engine for the dashboard.

It indexes the corpus that ships in data/ (PAU handbooks, translated Punjabi bulletins, mandi
prices, soil health cards, IMD and PAU portal snapshots) with BM25 and composes an extractive,
cited answer. No model is involved: prose sentences are copied verbatim from a source passage and
record-style sources (prices, soil cards, forecast tables) are formatted from their fields, so the
dashboard works on a laptop without torch, ChromaDB or the SQLite stores.

The full pipeline (`run.py --query`) remains the reference QA engine; see pipeline_bridge.py.
"""

import html
import json
import math
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

WORD_RE = re.compile(r"[a-z0-9]+")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(])")
STOP = frozenset("""a an and are as at be by for from has have how i in is it its of on or that the this to was
what when where which who why will with should can do does give me tell about information please my we you
your our their there than then them these those into per if not any all also""".split())

INTENTS = [
    ("statistics", "structured_api_agent", "district crop statistics (ICRISAT to 2019, DES 2020-21 to 2022-23)",
     {"area", "production", "yield", "hectare", "hectares", "tonnes", "statistics", "groundwater", "depth", "acreage"}),
    ("prices", "structured_api_agent", "mandi prices (Agmarknet)",
     {"price", "prices", "mandi", "modal", "arrival", "arrivals", "apmc"}),
    ("soil", "structured_api_agent", "soil health cards",
     {"soil", "ph", "carbon", "nitrogen", "phosphorus", "potassium", "zinc", "nutrient", "deficiency"}),
    ("weather", "web_scraper_agent", "IMD district forecasts",
     {"weather", "forecast", "rain", "rainfall", "temperature", "humidity", "wind", "imd"}),
]
DEFAULT_INTENT = ("advisory", "document_rag_agent", "PAU handbooks and bulletins")


@dataclass
class Passage:
    source: str      # human-readable source name
    group: str       # prices | soil | weather | handbook | bulletin | portal
    agent: str
    locator: str
    text: str


def tokenize(text: str) -> List[str]:
    out = []
    for word in WORD_RE.findall(text.lower()):
        if word in STOP or len(word) < 2:
            continue
        if len(word) > 4 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        out.append(word)
    return out


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _windows(text: str, size: int = 170, overlap: int = 40) -> List[str]:
    """Split into passages of about `size` words on sentence boundaries; the last sentence carries over."""
    if len(text.split()) < 12:
        return []
    chunks: List[str] = []
    current: List[str] = []
    count = 0
    for sentence in SENTENCE_RE.split(text):
        words = sentence.split()
        if len(words) > size:  # tables and unpunctuated runs: fall back to word windows
            if current:
                chunks.append(" ".join(current))
                current, count = [], 0
            chunks.extend(" ".join(words[i : i + size]) for i in range(0, len(words), size - overlap))
            continue
        if count + len(words) > size and current:
            chunks.append(" ".join(current))
            current, count = [current[-1]], len(current[-1].split())
        current.append(sentence)
        count += len(words)
    if current:
        chunks.append(" ".join(current))
    return chunks


def _looks_like_prose(text: str) -> bool:
    words = text.split()
    if len(words) < 12:
        return False
    alpha = sum(1 for w in words if re.fullmatch(r"[A-Za-z][A-Za-z\-']+[.,;:]?", w))
    return alpha / len(words) > 0.6


# ---------------------------------------------------------------------------
# Corpus loaders (each returns passages with a locator that leads back to the source)
# ---------------------------------------------------------------------------
def _load_handbooks() -> List[Passage]:
    passages: List[Passage] = []
    try:
        import pymupdf
    except ImportError:
        return passages
    for name, label in (("pp_rabi.pdf", "PAU Package of Practices, Rabi 2025-26"),
                        ("pp_kharif.pdf", "PAU Package of Practices, Kharif 2026")):
        path = DATA / name
        if not path.exists():
            continue
        with pymupdf.open(str(path)) as doc:
            for index, page in enumerate(doc, start=1):
                for chunk_no, chunk in enumerate(_windows(_clean(page.get_text("text"))), start=1):
                    passages.append(Passage(label, "handbook", "document_rag_agent",
                                            f"data/{name};pdf_page={index};chunk={chunk_no}", chunk))
    return passages


def _load_bulletins() -> List[Passage]:
    passages: List[Passage] = []
    for path in sorted(DATA.glob("translated_*_p.txt")):
        pages = re.split(r"=+ PAGE (\d+) =+", path.read_text(encoding="utf-8", errors="ignore"))
        for page_no, body in zip(pages[1::2], pages[2::2]):
            for chunk_no, chunk in enumerate(_windows(_clean(body)), start=1):
                if _looks_like_prose(chunk):
                    passages.append(Passage(f"Changi Kheti bulletin {path.stem.split('_')[1]} (translated)", "bulletin",
                                            "vernacular_ocr_agent", f"data/{path.name};page={page_no};chunk={chunk_no}", chunk))
    return passages


def _load_prices() -> List[Passage]:
    path = DATA / "agmarknet_punjab_daily.json"
    if not path.exists():
        return []
    passages = []
    for index, row in enumerate(json.loads(path.read_text(encoding="utf-8"))):
        variety = "" if row.get("variety") in (None, "Other", row.get("commodity")) else f" ({row['variety']})"
        text = (f"{row['commodity']}{variety} at {row['market_name']}, {row['district_name']} district on "
                f"{row['arrival_date']}: modal price ₹{row['modal_price_inr_qtl']:,.0f} per quintal "
                f"(min ₹{row['min_price_inr_qtl']:,.0f}, max ₹{row['max_price_inr_qtl']:,.0f}).")
        passages.append(Passage("Agmarknet daily mandi prices", "prices", "structured_api_agent",
                                f"data/{path.name};record={index}", text))
    return passages


def _load_soil() -> List[Passage]:
    path = DATA / "soil_health_card_punjab.json"
    if not path.exists():
        return []
    passages = []
    for index, row in enumerate(json.loads(path.read_text(encoding="utf-8"))):
        text = (f"Soil health card for {row['district_name']} district ({row['year']}): soil pH {row['soil_ph']}, "
                f"organic carbon {row['organic_carbon_pct']}%, nitrogen {row['nitrogen_status']}, "
                f"phosphorus {row['phosphorus_status']}, potassium {row['potassium_status']}, "
                f"zinc {row['zinc_micronutrient_status']}.")
        passages.append(Passage("Soil Health Card (India Data Portal)", "soil", "structured_api_agent",
                                f"data/{path.name};record={index};lgd={row.get('district_code')}", text))
    return passages


def _html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript|head)\b.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)</(tr|p|div|h[1-6]|li|table)>", ". ", raw)
    raw = re.sub(r"(?i)</t[dh]>", " | ", raw)
    text = _clean(html.unescape(re.sub(r"<[^>]+>", " ", raw)))
    return re.sub(r"([.!?])(\s*\.)+", r"\1", text)


def _load_snapshots() -> List[Passage]:
    passages: List[Passage] = []
    root = DATA / "html_snapshots"
    if not root.exists():
        return passages
    for path in sorted(root.rglob("*.html")):
        text = _html_to_text(path.read_text(encoding="utf-8", errors="ignore"))
        relative = path.relative_to(ROOT).as_posix()
        if path.parent.name == "imd_districts":
            district = path.stem.replace("imd_", "").replace("_", " ").title()
            source, group, prefix = f"IMD Agromet forecast, {district}", "weather", f"{district} district weather forecast: "
        else:
            source, group, prefix = "PAU Farmer Portal", "portal", ""
        for chunk_no, chunk in enumerate(_windows(text, size=150, overlap=30), start=1):
            passages.append(Passage(source, group, "web_scraper_agent", f"{relative};chunk={chunk_no}", prefix + chunk))
    return passages


def _load_statistics() -> List[Passage]:
    """One passage per district, crop and year from the unified store, plus state totals for recent years."""
    try:
        from server import punjab

        conn = punjab.connect()
    except Exception:
        return []
    passages: List[Passage] = []
    cells: Dict[Tuple[str, str, str], Dict[str, float]] = {}
    labels = {punjab.CROPS_SOURCE: "ICRISAT District Level Database", punjab.DES_SOURCE: "DES crop production statistics"}
    origin: Dict[str, str] = {}
    for source, name, crop, period, variable, value in conn.execute(
            "SELECT source, location_name, crop, period, variable, value FROM extracted_records "
            f"WHERE {punjab.CROP_FILTER} AND variable IN ('AREA', 'PRODUCTION') AND value > 0"):
        cells.setdefault((name, crop, period), {})[variable] = value
        origin[period] = source
    state: Dict[Tuple[str, str], Dict[str, float]] = {}
    for (name, crop, period), values in cells.items():
        area, production = values.get("AREA"), None if crop in punjab.NO_TONNAGE else values.get("PRODUCTION")
        total = state.setdefault((crop, period), {"AREA": 0.0, "PRODUCTION": 0.0})
        total["AREA"] += area or 0.0
        total["PRODUCTION"] += production or 0.0
        if not area:
            continue
        source = origin[period]
        label = f"{period}-{str(int(period) + 1)[2:]}" if source == punjab.DES_SOURCE else period
        text = f"{name} district, {label}: {crop} was grown on {area:,.0f} hectares"
        if production:
            text += f", producing {production:,.0f} tonnes at a yield of {production / area * 1000:,.0f} kg per hectare"
        passages.append(Passage(labels[source], "statistics", "structured_api_agent",
                                f"db=extracted_records;source={source};district={name};crop={crop};year={period}", text + "."))
    for (crop, period), total in state.items():
        if total["AREA"] <= 0:
            continue
        source = origin[period]
        label = f"{period}-{str(int(period) + 1)[2:]}" if source == punjab.DES_SOURCE else period
        text = f"Punjab state total, {label}: {crop} was grown on {total['AREA']:,.0f} hectares"
        if total["PRODUCTION"]:
            text += f", producing {total['PRODUCTION']:,.0f} tonnes at a yield of {total['PRODUCTION'] / total['AREA'] * 1000:,.0f} kg per hectare"
        passages.append(Passage(labels[source], "statistics", "structured_api_agent",
                                f"db=extracted_records;source={source};state=Punjab;crop={crop};year={period}", text + "."))
    for name, period, value in conn.execute(
            "SELECT location_name, period, value FROM extracted_records WHERE variable = 'GROUNDWATER_DEPTH_DUG_WELL_PRE_MONSOON'"):
        passages.append(Passage("ICRISAT District Level Database", "statistics", "structured_api_agent",
                                f"db=extracted_records;source=ICRISAT_DLD_Groundwater;district={name};year={period}",
                                f"{name} district, {period}: depth to groundwater before the monsoon was {value:.1f} metres (dug wells)."))
    for name, period, variable, value, context in conn.execute(
            "SELECT location_name, period, variable, value, variety_or_context FROM extracted_records "
            "WHERE source = ? AND variable IN ('GROUNDWATER_STAGE_OF_EXTRACTION', 'GROUNDWATER_WELLS_FALLING_PCT')",
            (punjab.CGWB_SOURCE,)):
        cited = (context or "").split("; ")
        if variable == "GROUNDWATER_STAGE_OF_EXTRACTION":
            text = (f"Punjab groundwater assessment {period}: the stage of groundwater extraction was {value:.2f}%, "
                    f"meaning annual extraction was {value:.0f}% of the annual extractable resource. Source: {cited[0]}.")
        else:
            text = (f"{name}, {period}: the water level fell in {value:.1f}% of CGWB monitoring wells ({cited[0]}), "
                    "post-monsoon 2023 compared with the 2013-2022 average.")
        passages.append(Passage("Central Ground Water Board", "statistics", "structured_api_agent",
                                f"db=extracted_records;source={punjab.CGWB_SOURCE};place={name};year={period};variable={variable}", text))
    conn.close()
    return passages


# ---------------------------------------------------------------------------
# BM25 index
# ---------------------------------------------------------------------------
class CorpusIndex:
    def __init__(self) -> None:
        self.passages: List[Passage] = []
        self.term_freqs: List[Counter] = []
        self.lengths: List[int] = []
        self.doc_freq: Counter = Counter()
        self.avg_len = 1.0
        self.ready = False
        self.error: Optional[str] = None
        self.build_sec = 0.0
        self._lock = threading.Lock()

    def build(self) -> None:
        with self._lock:
            if self.ready:
                return
            started = time.perf_counter()
            try:
                passages: List[Passage] = []
                for loader in (_load_handbooks, _load_bulletins, _load_prices, _load_statistics, _load_soil, _load_snapshots):
                    passages.extend(loader())
                for passage in passages:
                    freqs = Counter(tokenize(passage.text + " " + passage.source))
                    self.term_freqs.append(freqs)
                    self.lengths.append(sum(freqs.values()))
                    self.doc_freq.update(freqs.keys())
                self.passages = passages
                self.avg_len = (sum(self.lengths) / len(self.lengths)) if self.lengths else 1.0
            except Exception as error:  # surfaced to the UI instead of crashing the server
                self.error = str(error)
            self.build_sec = round(time.perf_counter() - started, 2)
            self.ready = True

    def stats(self) -> Dict[str, Any]:
        return {
            "ready": self.ready, "error": self.error, "passages": len(self.passages), "build_sec": self.build_sec,
            "by_group": dict(Counter(p.group for p in self.passages).most_common()),
        }

    def idf(self, term: str) -> float:
        n, df = len(self.passages), self.doc_freq.get(term, 0)
        return math.log(1 + (n - df + 0.5) / (df + 0.5))

    def search(self, query: str, top_k: int = 6, boost_group: Optional[str] = None) -> List[Tuple[float, Passage]]:
        terms = tokenize(query)
        if not terms or not self.passages:
            return []
        k1, b = 1.4, 0.75
        scored = []
        for idx, freqs in enumerate(self.term_freqs):
            score = 0.0
            for term in terms:
                tf = freqs.get(term, 0)
                if tf:
                    norm = tf + k1 * (1 - b + b * self.lengths[idx] / self.avg_len)
                    score += self.idf(term) * tf * (k1 + 1) / norm
            if score:
                if boost_group and self.passages[idx].group == boost_group:
                    score *= 1.6
                scored.append((score, idx))
        scored.sort(reverse=True)
        return [(score, self.passages[idx]) for score, idx in scored[:top_k]]


INDEX = CorpusIndex()


def classify(query: str) -> Dict[str, str]:
    """Fixed-code router: keyword intent -> source group and owning agent."""
    words = set(WORD_RE.findall(query.lower()))
    if re.search(r"\bhow (to|can|do|should)\b|\bways?\b|\bsave\b|\bcontrol\b|\bmanag|\btips?\b|\bprevent", query.lower()):
        return {"intent": DEFAULT_INTENT[0], "agent": DEFAULT_INTENT[1], "label": DEFAULT_INTENT[2]}
    best, hits = DEFAULT_INTENT, 0
    for intent in INTENTS:
        overlap = len(words & intent[3])
        if overlap > hits:
            best, hits = intent[:3], overlap
    return {"intent": best[0], "agent": best[1], "label": best[2]}


def _best_sentences(query_terms: List[str], passage: Passage, limit: int) -> List[str]:
    if passage.group in ("prices", "soil", "statistics", "upload"):
        return [passage.text[:600]]
    if passage.group == "weather":
        return _forecast_sentences(passage.text)
    scored = []
    for position, sentence in enumerate(SENTENCE_RE.split(passage.text)):
        sentence = sentence.strip()
        words = sentence.split()
        if not 6 <= len(words) <= 60 or " | " in sentence or sentence[-1] not in ".!?)" \
                or not (sentence[0].isupper() or sentence[0].isdigit()):
            continue
        tokens = set(tokenize(sentence))
        score = sum(INDEX.idf(t) for t in set(query_terms) if t in tokens)
        if score:
            scored.append((score, -position, sentence))
    scored.sort(reverse=True)
    picked = sorted(scored[:limit], key=lambda item: -item[1])
    return [s for _, _, s in picked]


def _forecast_sentences(text: str) -> List[str]:
    """Turn the flattened IMD forecast table (`Parameter | d1 | d2 |`) back into readable sentences."""
    rows = [[c.strip() for c in seg.split("|") if c.strip()] for seg in text.split(". ") if "|" in seg]
    prose = [seg.strip() for seg in SENTENCE_RE.split(text) if "|" not in seg and len(seg.split()) > 5]
    out = []
    if rows and rows[0][0].lower() == "parameter":
        dates = rows[0][1:]
        readings = "; ".join(f"{r[0]} {', '.join(r[1:])}" for r in rows[1:] if len(r) > 1)
        heading = text.split(":")[0]
        out.append(f"{heading} for {', '.join(dates)}: {readings}.")
    return out + prose[-1:]


def search_uploads(query: str, extra: List[Dict[str, str]], top_k: int = 3) -> List[Tuple[float, Passage]]:
    """Rank a visitor's own passages for the query (term overlap weighted by rarity within their file)."""
    terms = set(tokenize(query))
    if not terms or not extra:
        return []
    token_sets = [set(tokenize(p["text"])) for p in extra]
    scored = []
    for passage, tokens in zip(extra, token_sets):
        score = sum(math.log(1 + len(extra) / (1 + sum(t in other for other in token_sets))) + 1 for t in terms if t in tokens)
        if score:
            scored.append((score, Passage(passage["source"], "upload", "your_upload", passage["locator"], passage["text"])))
    scored.sort(key=lambda item: -item[0])
    return scored[:top_k]


def _structured_answer(query: str, district: Optional[str], started: float) -> Optional[Dict[str, Any]]:
    """Rank / trend / lookup / provenance questions answered from the unified store (agents/query_agent.py)."""
    try:
        from agents import query_agent
    except ImportError:
        return None
    try:
        result = query_agent.answer(query, district_hint=district)
    except Exception:  # never let the structured path break the chat
        return None
    if not result.get("handled"):
        return None
    sources = [{"n": i, "source": c["source"], "agent": c["agent"], "group": "statistics",
                "locator": c["locator"], "score": 1.0, "excerpt": f"record {c['record_id']} (run {c['run_id'][:8]})"}
               for i, c in enumerate(result["citations"], start=1)]
    kind = result["parsed"]["intent"]
    by_id = {str(r.get("record_id")): r for r in result.get("rows", []) if r.get("record_id") is not None}
    context = []
    for i, c in enumerate(result["citations"], start=1):
        r = by_id.get(c["record_id"], {})
        if r.get("variable"):
            text = (f"{r.get('location_name')}, {r.get('period')}: {r.get('crop')} {r.get('variable')} = "
                    f"{r.get('value')} {r.get('unit')} (printed as {r.get('raw_value')!r} {r.get('raw_unit') or ''})"
                    + (f"; {r['variety_or_context']}" if r.get("variety_or_context") else ""))
        else:
            text = f"Record {c['record_id']} of {c['source']}"
        context.append({"n": i, "source": c["source"], "locator": c["locator"], "text": text})
    if result.get("series") and context:
        context[0]["text"] += "; full series by year: " + ", ".join(f"{y}: {v:g}" for y, v in result["series"])
    return {
        "route": {"intent": "structured", "label": f"the knowledge base ({kind} query)", "agent": "query_agent"},
        "sources": sources,
        "answer": result["answer"],
        "retrieval_sec": round(time.perf_counter() - started, 3),
        "passages_searched": 0,
        "trace_log": result["trace_log"],
        "context": context,
        "computed": result["answer"],
    }


def answer(query: str, top_k: int = 5, district: Optional[str] = None,
           extra: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
    """Return route, cited sources and an extractive answer. `district` narrows district-level sources."""
    started = time.perf_counter()
    if not extra:
        structured = _structured_answer(query, district, started)
        if structured:
            return structured
    INDEX.build()
    route = classify(query)
    boost = route["intent"] if route["intent"] != "advisory" else None
    search_text = query if not district or district.lower() in query.lower() else f"{query} {district} {district}"
    hits = INDEX.search(search_text, top_k=top_k, boost_group=boost)
    own = search_uploads(query, extra or [])
    if own:
        hits = own + hits[: max(2, top_k - len(own))]
        route = {**route, "label": "your uploaded file, " + route["label"]}
    terms = tokenize(query)
    if not own and hits and hits[0][1].group in ("prices", "statistics", "soil", "weather"):
        # Record-style sources: keep only records about as relevant as the best one.
        hits = [h for h in hits if h[0] >= 0.92 * hits[0][0]]

    sources, lines, context = [], [], []
    for number, (score, passage) in enumerate(hits, start=1):
        context.append({"n": number, "source": passage.source, "locator": passage.locator, "text": passage.text})
        sources.append({"n": number, "source": passage.source, "agent": passage.agent, "group": passage.group,
                        "locator": passage.locator, "score": round(score, 2),
                        "excerpt": passage.text[:320] + ("…" if len(passage.text) > 320 else "")})
        for sentence in _best_sentences(terms, passage, limit=2):
            lines.append((number, sentence))

    seen, paragraphs = set(), []
    for number, sentence in lines:
        key = sentence[:80].lower()
        if key in seen:
            continue
        seen.add(key)
        paragraphs.append(f"{sentence} [{number}]")

    if not paragraphs:
        text = ("Nothing in the indexed sources matches that question. Try naming a crop, a district, "
                "or a topic such as seed rate, fertilizer, mandi price or weather.")
    else:
        intro = f"From {route['label']} and related sources:" if (boost or own) else "From the indexed sources:"
        text = intro + "\n\n" + "\n\n".join(paragraphs[:7])
        missing = [t for t in dict.fromkeys(terms) if not INDEX.doc_freq.get(t)]
        if missing and not own:  # words may come from the visitor's own file, which is not in the shared index
            text += f"\n\nNot mentioned anywhere in the indexed corpus: {', '.join(missing)}."
    return {
        "route": route,
        "sources": sources,
        "answer": text,
        "retrieval_sec": round(time.perf_counter() - started, 3),
        "passages_searched": len(INDEX.passages),
        "context": context,
    }
