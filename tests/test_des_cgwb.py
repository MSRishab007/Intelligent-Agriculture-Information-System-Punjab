"""DES 2020-23 crop statistics and CGWB groundwater figures: parsing, validation and the home-page view."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agents import unified_store  # noqa: E402

DATA = os.path.join(ROOT, "data")


def test_des_state_totals_match_the_report():
    rows = unified_store.load_des_apy_records(DATA, "test")["records"]
    total = lambda crop, var, year: sum(r["value"] for r in rows if r["crop"] == crop and r["variable"] == var and r["period"] == year)
    assert total("Wheat", "AREA", "2022") == 3_517_500
    assert total("Wheat", "PRODUCTION", "2021") == 14_871_000
    assert total("Rice (Paddy)", "AREA", "2020") == 3_149_100
    assert not any(r["crop"] == "Cotton" and r["variable"] != "AREA" for r in rows)  # bales, not tonnes
    assert all(unified_store.validate_record(dict(r, is_missing=0)) is None for r in rows)


def test_des_includes_malerkotla_from_2021():
    rows = unified_store.load_des_apy_records(DATA, "test")["records"]
    years = {r["period"] for r in rows if r["location_name"] == "Malerkotla"}
    assert years == {"2021", "2022"}


def test_cgwb_figures_load_with_sources():
    part = unified_store.load_cgwb_groundwater_records(DATA, "test")
    assert not part["skipped"]
    stage = {r["period"]: r["value"] for r in part["records"] if r["variable"] == "GROUNDWATER_STAGE_OF_EXTRACTION"}
    assert stage["2023"] == 163.76 and stage["2025"] == 156.36
    assert all("http" in r["variety_or_context"] for r in part["records"])
    assert all(unified_store.validate_record(dict(r, is_missing=0)) is None for r in part["records"])


def test_home_page_uses_latest_year():
    from server import punjab

    meta = punjab.meta()
    assert meta["latest_year"] == 2022
    state = punjab.overview(None, "Wheat")
    assert state["series"]["points"][-1]["year"] == 2022
    assert any(k["id"] == "extraction" for k in state["kpis"])
    assert state["wells"]["falling_pct"] == 65.34
    assert "wells_falling" in state["map"] and "soil_oc" in state["map"]
    assert not any("live feed" in s["covers"] for s in meta["sources"])
