"""Tests for the OCR vocabulary agent. Run with: python -m pytest tests -q"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.gurmukhi_lexicon import GURMUKHI_WORD_RE, legacy_to_unicode, lookup, romanize  # noqa: E402
from agents import ocr_vocabulary_agent as agent  # noqa: E402

LEGACY_PDF = ROOT / "data" / "3_p.pdf"
SCANNED_PDF = ROOT / "data" / "8_p.pdf"
needs_ocr = pytest.mark.skipif(not agent.ocr_status()["ready"], reason="Tesseract with Punjabi model not available")


@pytest.mark.parametrize("legacy, expected", [
    ("pMjwb AYgrIklcrl XUnIvristI", "ਪੰਜਾਬ ਐਗਰੀਕਲਚਰਲ ਯੂਨੀਵਰਸਿਟੀ"),
    ("cMgI KyqI", "ਚੰਗੀ ਖੇਤੀ"),
    ("zmInI pwxI", "ਜ਼ਮੀਨੀ ਪਾਣੀ"),
    ("ij`Qy au~Qy ies leI", "ਜਿੱਥੇ ਉੱਥੇ ਇਸ ਲਈ"),
    ("gvwieAw 1965-66", "ਗਵਾਇਆ 1965-66"),
])
def test_legacy_font_conversion(legacy, expected):
    assert legacy_to_unicode(legacy) == expected


def test_lookup_handles_inflection():
    assert lookup("ਕਣਕ")[0] == "wheat"
    assert lookup("ਝੋਨੇ")[0].startswith("paddy")
    assert lookup("ਕਖਗ") is None


def test_romanize():
    assert romanize("ਕਣਕ") == "kanak"
    assert romanize("ਪਾਣੀ") == "paanee"


def test_page_range():
    assert agent.parse_page_range("1-3,7", 10) == [0, 1, 2, 6]
    assert agent.parse_page_range(None, 3) == [0, 1, 2]
    assert agent.parse_page_range("2-99", 4, limit=2) == [1, 2]


def test_vocabulary_counts_and_locators():
    pages = [{"page": 1, "text": "ਕਣਕ ਦੀ ਬਿਜਾਈ ਅਤੇ ਕਣਕ ਦਾ ਝਾੜ"}, {"page": 2, "text": "ਜ਼ਮੀਨੀ ਪਾਣੀ ਦੀ ਬੱਚਤ"}]
    vocab = agent.build_vocabulary(pages, "x.pdf")
    by_term = {e["term"]: e for e in vocab["entries"]}
    assert by_term["ਕਣਕ"]["count"] == 2 and by_term["ਕਣਕ"]["english"] == "wheat"
    assert "ਦੀ" not in by_term  # stopword
    assert by_term["ਜ਼ਮੀਨੀ ਪਾਣੀ"]["english"] == "groundwater"
    assert by_term["ਪਾਣੀ"]["locator"] == "file=x.pdf;page=2"
    assert 0 < vocab["summary"]["glossary_token_coverage"] <= 1


@pytest.mark.skipif(not LEGACY_PDF.exists(), reason="corpus PDF missing")
def test_legacy_pdf_uses_font_map():
    result = agent.process_document(str(LEGACY_PDF), pages="5")
    assert result["strategies"] == {"legacy_font_map": 1}
    assert result["pages"][0]["gurmukhi_chars"] > 1000
    assert any(e["term"] == "ਪਾਣੀ" for e in result["vocabulary"])


@needs_ocr
@pytest.mark.skipif(not SCANNED_PDF.exists(), reason="corpus PDF missing")
def test_scanned_pdf_uses_raster_ocr():
    result = agent.process_document(str(SCANNED_PDF))
    assert result["strategies"] == {"raster_ocr": 1}
    assert "ਯੂਨੀਵਰਸਿਟੀ" in result["pages"][0]["text"]


@needs_ocr
@pytest.mark.skipif(not LEGACY_PDF.exists(), reason="corpus PDF missing")
def test_font_map_agrees_with_independent_ocr(tmp_path):
    """Two independent readers (font map vs. Tesseract on the rendered page) must largely agree."""
    import pymupdf

    mapped = agent.process_document(str(LEGACY_PDF), pages="5")["pages"][0]["text"]
    with pymupdf.open(str(LEGACY_PDF)) as doc:
        image = tmp_path / "p5.png"
        doc[4].get_pixmap(dpi=agent.OCR_DPI).save(str(image))
    ocr_tokens = set(GURMUKHI_WORD_RE.findall(agent.run_tesseract(str(image))))
    map_tokens = set(GURMUKHI_WORD_RE.findall(mapped))
    recall = len(ocr_tokens & map_tokens) / len(ocr_tokens)
    print(f"font-map vs OCR token agreement: {recall:.3f} ({len(ocr_tokens)} OCR tokens)")
    assert recall > 0.7
