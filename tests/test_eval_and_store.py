"""Tests for the scorer, the unified store and district resolution. Run: python -m pytest tests -q"""
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))

from agents import unified_store  # noqa: E402
from agents.web_scraper_agent import ALL_23_PUNJAB_DISTRICTS, resolve_district_lgd  # noqa: E402
from scoring import parse_model_json, score  # noqa: E402

REF = {"crop": "Wheat", "location_lgd": 37, "period": "2018", "variable": "YIELD", "value": 5131.47, "unit": "kg/ha"}


def test_field_match_rule():
    assert score([dict(REF)], [REF])["f1"] == 1
    assert score([{**REF, "value": 5131.47 * 1.009}], [REF])["correct"] == 1      # within 1%
    assert score([{**REF, "value": 5131.47 * 1.02}], [REF])["correct"] == 0       # outside 1%
    assert score([{**REF, "unit": "kg/acre"}], [REF])["correct"] == 0             # right number, wrong unit
    assert score([{**REF, "location_lgd": 27}], [REF])["correct"] == 0            # wrong district
    assert score([{**REF, "period": "2019"}], [REF])["correct"] == 0
    assert score([{**REF, "crop": "wheat "}], [REF])["correct"] == 1              # declared crop normalisation


def test_integers_must_be_exact():
    ref = {**REF, "variable": "MSP_PRICE", "value": 2425, "unit": "INR/100kg"}
    assert score([{**ref, "value": 2425.0}], [ref])["correct"] == 1
    assert score([{**ref, "value": 2430}], [ref])["correct"] == 0


def test_recall_counts_every_reference_field():
    refs = [REF, {**REF, "variable": "AREA", "value": 251000, "unit": "ha"}]
    result = score([dict(REF)], refs)
    assert (result["precision"], result["recall"]) == (1.0, 0.5)


def test_sample_coverage_only_judges_keyed_predictions():
    extra = {**REF, "crop": "Maize"}
    assert score([dict(REF), extra], [REF])["precision"] == 0.5
    assert score([dict(REF), extra], [REF], coverage="sample")["precision"] == 1.0
    assert score([{**REF, "value": 1}, extra], [REF], coverage="sample")["precision"] == 0.0


def test_same_scorer_for_every_system():
    raw = '```json\n[{"crop": "Wheat", "location_lgd": 37, "period": "2018", "variable": "YIELD", "value": 5131.47, "unit": "kg/ha"},]\n```'
    assert score(parse_model_json(raw), [REF])["f1"] == 1
    assert parse_model_json("no json here") == []


def test_district_wins_over_state():
    for district in ALL_23_PUNJAB_DISTRICTS:
        code, _ = resolve_district_lgd(f"Agromet bulletin for {district} district, Punjab")
        assert code != 3, district
    assert resolve_district_lgd("Punjab") == (3, "Punjab")
    assert len({resolve_district_lgd(d)[0] for d in ALL_23_PUNJAB_DISTRICTS}) == 23


def test_store_validation_and_upsert(tmp_path):
    good = {"source": "s", "source_type": "Database", "agent": "a", "run_id": "r", "source_locator": "row=1",
            "crop": "Wheat", "location_lgd": 37, "location_name": "Ludhiana", "period": "2018",
            "variable": "YIELD", "raw_value": "5131", "raw_unit": "kg/ha", "value": 5131.0, "unit": "kg/ha"}
    assert unified_store.validate_record(dict(good)) is None
    assert "unit" in unified_store.validate_record({**good, "unit": "quintal"})
    assert "LGD" in unified_store.validate_record({**good, "location_lgd": 9999})
    assert "period" in unified_store.validate_record({**good, "period": "last year"})
    assert "range" in unified_store.validate_record({**good, "value": 9e9})
    assert unified_store.validate_record({**good, "value": None, "unit": "MISSING", "is_missing": 1}) is None

    db = str(tmp_path / "t.db")
    conn = unified_store.connect(db)
    written, quarantined = unified_store.upsert_records(conn, [dict(good), dict(good), {**good, "unit": "bad"}])
    assert (written, len(quarantined)) == (2, 1)
    assert conn.execute("SELECT COUNT(*) FROM extracted_records").fetchone()[0] == 1   # natural key: no duplicate
    conn.close()
    checks = unified_store.run_validation_queries(db)
    assert checks == {"m14": (1, 1), "m15": (1, 1), "m16": (0, 1)}


def test_dump_restores(tmp_path):
    dump = ROOT / "db" / "dump" / "punjab_agri_dump.sql"
    if not dump.exists():
        pytest.skip("dump not built")
    conn = sqlite3.connect(str(tmp_path / "restored.db"))
    conn.executescript(dump.read_text(encoding="utf-8"))
    groups = {r[0] for r in conn.execute("SELECT DISTINCT source_type FROM extracted_records")}
    assert {"Database", "Document", "Web", "OCR_Document"} <= groups


def test_resolve_district_aliases():
    assert unified_store.resolve_district("Bhatinda") == (28, "Bathinda")
    assert unified_store.resolve_district("S.A.S Nagar")[1] == "Sahibzada Ajit Singh Nagar"
    assert unified_store.resolve_district("Chandigarh") is None
