from pathlib import Path
import re
import os
import time
from typing import Optional, List, Tuple

import pymupdf

# Support importing vernacular_ocr_agent whether called from root or agents/
try:
    from vernacular_ocr_agent import GurmukhiTranslator
except ImportError:
    from agents.vernacular_ocr_agent import GurmukhiTranslator

# Optional LangSmith tracing
try:
    from langsmith import traceable
except ImportError:
    def traceable(*args, **kwargs):
        def decorator(fn):
            return fn
        return decorator if args and callable(args[0]) else decorator


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

GURMUKHI_PATTERN = re.compile(r"[\u0A00-\u0A7F]")

# Characteristic patterns of PAU's legacy AnmolLipi / DrChatrikWeb / Satluj ASCII Punjabi fonts
LEGACY_PUNJABI_FONT_MARKERS = re.compile(
    r"(?:pMjwb|pµjwb|KyqI|ikswn|XUnIvristI|luiDAwxw|is&wrS|isPwrS|ibjweI|auqpwdn|cMgI|ie`k|iv`c|ivc|nhIN|hY\[|hn\[|ƒ)"
)

TABLE_START_PATTERN = re.compile(r"ਪੈਰਾਮੀਟਰ|ਮਾਪਦੰਡ|swrxI|ਸਾਰਣੀ")

TABLE_END_PATTERN = re.compile(
    r"ਪੂਰਵਾਨੁਮਾਨ ਸੰਖੇਪ|"
    r"ਪੂਰਵ ਅਨੁਮਾਨ ਸੰਖੇਪ|"
    r"ਮੌਸਮ ਦੀ ਸਲਾਹ|"
    r"ਖੇਤੀਬਾੜੀ ਸਲਾਹ|"
    r"ਪੂਰਵ ਅਨੁਮਾਨ"
)

MAX_CHUNK_LENGTH = 650
BATCH_SIZE = 8

_SHARED_TRANSLATOR: Optional[GurmukhiTranslator] = None


def get_shared_translator(batch_size: int = BATCH_SIZE) -> GurmukhiTranslator:
    global _SHARED_TRANSLATOR
    if _SHARED_TRANSLATOR is None:
        _SHARED_TRANSLATOR = GurmukhiTranslator(batch_size=batch_size)
    return _SHARED_TRANSLATOR


# ---------------------------------------------------------
# LEGACY PUNJABI FONT (AnmolLipi / DrChatrikWeb) -> UNICODE GURMUKHI
# ---------------------------------------------------------

def is_legacy_punjabi_ascii(text: str) -> bool:
    """Detects if extracted PDF text uses legacy 8-bit Punjabi font encoding (AnmolLipi/Satluj/DrChatrikWeb)."""
    if not text:
        return False
    # Check for characteristic AnmolLipi tokens or punctuation (`[` used as danda `।`, `ƒ` used as `ਨੂੰ`, backticks/tildes inside words)
    if len(LEGACY_PUNJABI_FONT_MARKERS.findall(text)) >= 2:
        return True
    if re.search(r"[A-Za-z][`~µ][A-Za-z]", text) or "ƒ" in text:
        return True
    return False


def legacy_punjabi_ascii_to_unicode(text: str) -> str:
    """
    Converts PAU Changi Kheti legacy ASCII-encoded Punjabi text (AnmolLipi / DrChatrikWeb / Satluj)
    into standard Unicode Gurmukhi (\u0A00-\u0A7F) and removes fake-bold triple-stamped words.
    """
    if not text:
        return ""

    # 1. Remove PDF fake-bold triple-stamping (e.g., 'cMgIcMgIcMgI' -> 'cMgI', 'DrqI,DrqI,DrqI,' -> 'DrqI,')
    text = re.sub(r"(\S+?)\1\1", r"\1", text)

    # If the line is pure English (e.g., email/URL/ISSN block on page 35) and has no legacy Punjabi markers, keep it as-is
    if not is_legacy_punjabi_ascii(text) and re.search(
        r"\b(?:University|Agricultural|Subscription|Communication|Publication|ISSN|email)\b", text
    ):
        return text

    # 2. Fix inverted nasal/adhak + u/U ordering in legacy fonts (e.g., 'sMufI' -> 'suMfI')
    text = re.sub(r"([Mµ`~])([uU])", r"\2\1", text)

    # 3. Multi-character vowel & word sequences in AnmolLipi / DrChatrikWeb / Satluj
    multi_map = [
        ("au~", "ਉੱ"),
        ("au`", "ਉੱ"),
        ("au", "ਉ"),
        ("aU", "ਊ"),
        ("Aw", "ਆ"),
        ("AW", "ਆਂ"),
        ("AY", "ਐ"),
        ("AO", "ਔ"),
        ("ie", "ਇ"),
        ("eI", "ਈ"),
        ("ey", "ਏ"),
        ("E", "ਓ"),
        ("ƒ", "ਨੂੰ"),
        ("nMU", "ਨੂੰ"),
        ("nUM", "ਨੂੰ"),
        ("nUµ", "ਨੂੰ"),
        ("sæ", "ਸ਼"),
        ("jæ", "ਜ਼"),
        ("Pæ", "ਫ਼"),
        ("Kæ", "ਖ਼"),
        ("gæ", "ਗ਼"),
    ]
    for k, v in multi_map:
        text = text.replace(k, v)

    # 4. Move pre-base 'i' (sihari 'ਿ' \u0A3F) AFTER the consonant (and optional subjoined R/H/v)
    text = re.sub(
        r"i([`~]?)([kKgGcCjJtTfFxqQdDnpPbBmXrlvVWSshLZRz\^&])([RHv]?)",
        "\\1\\2\\3\u0A3F",
        text,
    )

    # 5. Map individual AnmolLipi / DrChatrikWeb / Satluj keys to Unicode Gurmukhi
    char_map = {
        "a": "ੳ", "A": "ਅ", "e": "ੲ",
        "s": "ਸ", "h": "ਹ",
        "k": "ਕ", "K": "ਖ", "g": "ਗ", "G": "ਘ", "|": "ਙ",
        "c": "ਚ", "C": "ਛ", "j": "ਜ", "J": "ਝ", "\\": "ਞ",
        "t": "ਟ", "T": "ਠ", "f": "ਡ", "F": "ਢ", "x": "ਣ",
        "q": "ਤ", "Q": "ਥ", "d": "ਦ", "D": "ਧ", "n": "ਨ",
        "p": "ਪ", "P": "ਫ", "b": "ਬ", "B": "ਭ", "m": "ਮ",
        "X": "ਯ", "r": "ਰ", "l": "ਲ", "v": "ਵ", "V": "ੜ",
        "S": "ਸ਼", "z": "ਜ਼", "^": "ਖ਼", "&": "ਫ਼", "L": "ਲ਼", "Z": "ਗ਼",
        "w": "ਾ", "I": "ੀ", "u": "ੁ", "U": "ੂ",
        "y": "ੇ", "Y": "ੈ", "o": "ੋ", "O": "ੌ",
        "M": "ੰ", "µ": "ੰ", "W": "ਾਂ", "N": "ਂ",
        "`": "ੱ", "~": "ੱ",
        "R": "੍ਰ", "H": "੍ਹ", "§": "੍ਹੂ",
        "[": "।",
    }

    uni = "".join(char_map.get(ch, ch) for ch in text)
    uni = uni.replace("ਾੰ", "ਾਂ").replace("ਅਾਂ", "ਆਂ")
    return uni


def normalize_page_text_to_unicode_gurmukhi(page_text: str) -> str:
    """
    If a PDF page is encoded in PAU's legacy ASCII Punjabi font (AnmolLipi / DrChatrikWeb),
    converts its lines into proper Unicode Gurmukhi (\u0A00-\u0A7F) before translation.
    """
    if not page_text:
        return ""
    # Always deduplicate fake-bold triple-stamped words
    cleaned = re.sub(r"(\S+?)\1\1", r"\1", page_text)
    if is_legacy_punjabi_ascii(cleaned):
        lines_out = []
        for line in cleaned.splitlines():
            if is_legacy_punjabi_ascii(line) or not re.search(r"\b(?:University|Subscription|email|http|www)\b", line):
                lines_out.append(legacy_punjabi_ascii_to_unicode(line))
            else:
                lines_out.append(line)
        return "\n".join(lines_out)
    return cleaned


# ---------------------------------------------------------
# TEXT HELPERS
# ---------------------------------------------------------

def contains_gurmukhi(text: str) -> bool:
    return bool(GURMUKHI_PATTERN.search(text or ""))


def is_number_or_date(text: str) -> bool:
    text = (text or "").strip()
    if not text:
        return True
    return bool(re.fullmatch(r"[\d\s.,:/()%+\-–—°℃℉*]+", text))


def split_into_chunks(text: str, max_chars: int = MAX_CHUNK_LENGTH) -> List[str]:
    text = re.sub(r"[ \t]+", " ", text).strip()
    if not text:
        return []

    sentences = re.split(r"(?<=[।.!?])\s+", text)
    chunks = []
    current = ""

    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue

        if not current:
            current = sentence
        elif len(current) + len(sentence) + 1 <= max_chars:
            current += " " + sentence
        else:
            chunks.append(current)
            current = sentence

        while len(current) > max_chars:
            chunks.append(current[:max_chars])
            current = current[max_chars:]

    if current:
        chunks.append(current)

    return chunks


# ---------------------------------------------------------
# PDF EXTRACTION (Preserves Multi-Column Reading Order + Converts Legacy Fonts)
# ---------------------------------------------------------

@traceable(run_type="tool", name="PyMuPDF_Extract_Pages")
def extract_pdf_pages(pdf_path) -> List[Tuple[int, str]]:
    """
    Extracts text block-by-block from each PDF page (using `sort=False` so multi-column
    magazine layouts are read column-by-column instead of splicing left & right columns together)
    and converts legacy AnmolLipi/DrChatrikWeb ASCII Punjabi fonts into Unicode Gurmukhi.
    """
    pages = []
    try:
        from ocr_vocabulary_agent import read_pdf_page
    except ImportError:
        from agents.ocr_vocabulary_agent import read_pdf_page
    import tempfile

    with pymupdf.open(pdf_path) as document, tempfile.TemporaryDirectory(prefix="agri_ocr_") as workdir:
        total_pages = len(document)
        print(f"PDF '{Path(pdf_path).name}' contains {total_pages} page(s).")
        for index in range(total_pages):
            try:
                # Unicode layer, legacy font map or raster OCR, decided per page
                unicode_text = read_pdf_page(document, index, workdir)["text"]
            except Exception as error:  # e.g. Tesseract missing: fall back to the text layer
                print(f"  [OCR Note] page {index + 1}: {error}; using the PDF text layer.")
                raw_text = document[index].get_text("text", sort=False).strip()
                unicode_text = normalize_page_text_to_unicode_gurmukhi(raw_text)
            pages.append((index + 1, unicode_text))
    return pages


# ---------------------------------------------------------
# BATCH TRANSLATION
# ---------------------------------------------------------

def translate_segments(segments, translator):
    results = list(segments)
    pending_indices = []
    pending_texts = []

    for index, text in enumerate(segments):
        if text and contains_gurmukhi(text):
            pending_indices.append(index)
            pending_texts.append(text)

    if not pending_texts:
        return results

    translations = translator.translate_batch(pending_texts)
    for index, translation in zip(pending_indices, translations):
        results[index] = translation

    return results


def translate_paragraphs(text, translator):
    paragraphs = []
    current_lines = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            if current_lines:
                paragraphs.append(" ".join(current_lines))
                current_lines = []
        else:
            current_lines.append(line)

    if current_lines:
        paragraphs.append(" ".join(current_lines))

    paragraph_chunks = []
    chunk_locations = []

    for paragraph_index, paragraph in enumerate(paragraphs):
        if not contains_gurmukhi(paragraph):
            continue
        chunks = split_into_chunks(paragraph)
        for chunk_index, chunk in enumerate(chunks):
            paragraph_chunks.append(chunk)
            chunk_locations.append((paragraph_index, chunk_index))

    translations = translate_segments(paragraph_chunks, translator)
    assembled = [[] for _ in paragraphs]

    for (paragraph_index, chunk_index), translation in zip(chunk_locations, translations):
        assembled[paragraph_index].append(translation)

    output_paragraphs = []
    for index, paragraph in enumerate(paragraphs):
        if not contains_gurmukhi(paragraph):
            output_paragraphs.append(paragraph)
        else:
            translated_chunks = assembled[index]
            output_paragraphs.append(
                "\n".join(translated_chunks) if translated_chunks else paragraph
            )

    return "\n\n".join(output_paragraphs)


# ---------------------------------------------------------
# MAIN PIPELINE
# ---------------------------------------------------------

@traceable(run_type="chain", name="Vernacular_PDF_To_English_TXT")
def translate_pdf_to_txt(
    input_pdf,
    output_txt,
    translator: Optional[GurmukhiTranslator] = None,
    max_pages: Optional[int] = None,
):
    input_pdf = Path(input_pdf).expanduser()
    output_txt = Path(output_txt).expanduser()

    if not input_pdf.is_file():
        raise FileNotFoundError(f"Input PDF not found: {input_pdf}")

    if input_pdf.resolve() == output_txt.resolve():
        raise ValueError("Input PDF and output TXT must be different files.")

    pages = extract_pdf_pages(input_pdf)
    if max_pages is not None and max_pages > 0:
        pages = pages[:max_pages]

    if not pages or not any(text for _, text in pages):
        raise ValueError(f"No selectable text was found in {input_pdf.name}. This PDF may require OCR.")

    output_txt.parent.mkdir(parents=True, exist_ok=True)

    if translator is None:
        start_time = time.perf_counter()
        translator = get_shared_translator(batch_size=BATCH_SIZE)
        print(f"Translator ready in {time.perf_counter() - start_time:.1f} seconds.")

    total_pages = len(pages)
    translation_start = time.perf_counter()

    with output_txt.open("w", encoding="utf-8", newline="\n") as output:
        output.write("PUNJABI AGRICULTURAL BULLETIN / HANDBOOK (TRANSLATED TO ENGLISH)\n")
        output.write(f"Source PDF: {input_pdf.name}\n")
        output.write(f"Total pages processed: {total_pages}\n")
        output.write("=" * 65 + "\n")

        for page_number, page_text in pages:
            print(f"  [{input_pdf.name}] Translating page {page_number}/{total_pages}...")
            output.write(f"\n\n{'=' * 20} PAGE {page_number} {'=' * 20}\n\n")
            translated_page = translate_paragraphs(page_text, translator)
            output.write(translated_page)
            output.write("\n")

    elapsed = time.perf_counter() - translation_start
    print(f"Completed '{input_pdf.name}' -> '{output_txt.name}' in {elapsed:.1f}s.")
    return str(output_txt.resolve())


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Translate PAU Punjabi PDF (Unicode or Legacy Font) to English TXT")
    parser.add_argument("--input", type=str, default="data/3_p.pdf", help="Input Punjabi PDF path")
    parser.add_argument("--output", type=str, default="data/translated_3_p.txt", help="Output English TXT path")
    args = parser.parse_args()

    translate_pdf_to_txt(args.input, args.output)