"""API tests for the dashboard server. Run with: python -m pytest tests -q"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from server import pipeline_bridge, retrieval, stats  # noqa: E402
from server.app import app  # noqa: E402

import os  # noqa: E402

import tempfile  # noqa: E402

os.environ["AGRI_RATE_LIMIT"] = "0"  # the suite posts faster than a visitor would
os.environ["AGRI_UPLOAD_DIR"] = tempfile.mkdtemp(prefix="agri_test_uploads_")
client = TestClient(app)


def events(body: str):
    out = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.split("\n"))
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_attainment_scaling():
    assert stats.attainment(0.85, 0.5, 0.85) == 1
    assert stats.attainment(0.5, 0.5, 0.85) == 0
    assert stats.attainment(0.675, 0.5, 0.85) == pytest.approx(0.5)
    assert stats.attainment(0.1, 0.5, 0.1) == 1  # lower is better
    assert stats.attainment(0.3, 0.5, 0.1) == pytest.approx(0.5)


def test_overview_reads_repository_files():
    data = client.get("/api/overview").json()
    assert data["score"]["available"] == 52
    assert len(data["adapter"]["cases"]) == 20
    assert {c["id"] for c in data["checks"]} >= {"adapter", "automation", "overlap", "eval_size"}
    assert all(c["ok"] for c in data["checks"]), [c for c in data["checks"] if not c["ok"]]
    assert all(item["present"] for item in data["required"])
    assert any(a["name"] == "ocr_vocabulary_agent" and a["has_code"] for a in data["agents"])


def test_adapter_macro_is_recomputed_from_cases():
    adapter = stats.load_adapter()
    expected = sum(c["adapter_f1"] for c in adapter["cases"]) / len(adapter["cases"])
    assert adapter["macro"]["adapter_f1"] == pytest.approx(expected, abs=1e-4)


def test_query_streams_route_sources_tokens_done():
    response = client.post("/api/query", json={"query": "Tomato mandi price in Ludhiana"})
    assert response.headers["content-type"].startswith("text/event-stream")
    stream = events(response.text)
    kinds = [kind for kind, _ in stream]
    assert kinds[0] == "trace" and kinds[-1] == "done" and "sources" in kinds
    text = "".join(data["text"] for kind, data in stream if kind == "token")
    assert "Tomato" in text and "[1]" in text
    sources = next(data for kind, data in stream if kind == "sources")["sources"]
    assert "agmarknet_punjab_daily.json;record=" in sources[0]["locator"]


def test_every_answer_sentence_is_copied_from_a_source():
    result = retrieval.answer("seed rate for wheat PBW 872")
    passages = {p.locator: p.text for p in retrieval.INDEX.passages}
    for paragraph in result["answer"].split("\n\n")[1:]:
        sentence, _, number = paragraph.rpartition(" [")
        locator = result["sources"][int(number.rstrip("]")) - 1]["locator"]
        assert sentence in passages[locator]


def test_query_rejects_empty_input():
    assert client.post("/api/query", json={"query": ""}).status_code == 422


def test_router_intents():
    assert retrieval.classify("mandi price of potato")["intent"] == "prices"
    assert retrieval.classify("seed rate for wheat")["intent"] == "advisory"
    assert retrieval.classify("wheat production in Moga")["intent"] == "statistics"
    assert retrieval.classify("rain forecast in Moga")["agent"] == "web_scraper_agent"


def test_weather_and_soil_are_answered_and_shown():
    weather = retrieval.answer("weather forecast for Amritsar")
    assert weather["sources"][0]["group"] == "weather" and "Amritsar" in weather["answer"]
    assert retrieval.answer("soil pH in Bathinda")["sources"][0]["group"] == "soil"
    ludhiana = client.get("/api/punjab/overview", params={"district": 37}).json()
    assert len(ludhiana["weather"]) == 3 and ludhiana["weather"][0]["tmax"] > ludhiana["weather"][0]["tmin"]
    assert ludhiana["soil"]["district"] == "Ludhiana" and 5 < ludhiana["soil"]["ph"] < 9
    state = client.get("/api/punjab/overview").json()
    assert state["weather"][0]["districts"] == 23 and state["soil"]["districts"] >= 10


def test_punjab_statistics_and_district_filter():
    meta = client.get("/api/punjab/meta").json()
    assert len(meta["districts"]) == 23 and meta["latest_year"] >= 2017
    state = client.get("/api/punjab/overview").json()
    ludhiana = client.get("/api/punjab/overview", params={"district": 37, "crop": "Rice (Paddy)"}).json()
    assert state["selection"]["is_state"] and ludhiana["selection"]["name"] == "Ludhiana"
    wheat = lambda data: next(r for r in data["crop_mix"] if r["crop"] == "Wheat")
    assert wheat(state)["area_ha"] > wheat(ludhiana)["area_ha"] > 0
    assert 3000 < wheat(state)["yield_kg_ha"] < 7000
    assert next(r for r in state["crop_mix"] if r["crop"] == "Cotton")["production_t"] is None  # reported in bales
    assert len(state["map"]["wheat_yield"]) >= 20 and ludhiana["map"] is None
    assert ludhiana["series"]["crop"] == "Rice (Paddy)" and len(ludhiana["series"]["points"]) > 15
    assert client.get("/api/punjab/overview", params={"district": 9999}).status_code == 404
    assert client.get("/api/punjab/recommendations").json()["varieties"]


def test_district_question_uses_statistics():
    stream = events(client.post("/api/query", json={"query": "wheat production 2018", "district": "Ludhiana"}).text)
    text = "".join(d["text"] for k, d in stream if k == "token")
    assert "Ludhiana wheat production in 2018" in text and "1,288,000 tonnes" in text
    sources = next(d for k, d in stream if k == "sources")["sources"]
    assert "row=5831;column=WHT_TQ" in sources[0]["locator"]


def test_upload_any_format_and_ask_about_it():
    table = client.post("/api/upload", files={"file": ("yields.tsv", b"district\tyield_q_acre\nMoga\t21.5\nLudhiana\t22\nPatiala\t20\n")}).json()
    assert table["kind"] == "table" and table["table"]["district_column"] == "district"
    assert table["table"]["by_district"]["yield_q_acre"][0]["district"] == "Ludhiana"
    stream = events(client.post("/api/query", json={"query": "yield in Moga", "upload_ids": [table["id"]]}).text)
    sources = next(d for k, d in stream if k == "sources")["sources"]
    assert sources[0]["source"] == "Your file: yields.tsv"
    # another visitor, without the id, never sees it
    other = events(client.post("/api/query", json={"query": "yield_q_acre in Moga"}).text)
    assert all("Your file" not in s["source"] for k, d in other if k == "sources" for s in d["sources"])

    assert client.post("/api/upload", files={"file": ("notes.txt", b"Sowing started on 5 November in Moga.")}).json()["kind"] == "text"
    binary = client.post("/api/upload", files={"file": ("x.bin", bytes(range(256)) * 8)}).json()
    assert binary["kind"] == "unknown" and binary["notes"]
    assert client.post("/api/upload", files={"file": ("bad.xlsx", b"not excel")}).json()["notes"]
    assert client.post("/api/upload", files={"file": ("empty.csv", b"")}).status_code == 400
    punjabi = client.post("/api/upload", data={"sample": "3_p.pdf", "pages": "5"}).json()
    assert punjabi["kind"] == "punjabi_document" and punjabi["ocr"]["summary"]["glossed_terms"] > 20


def test_uploads_are_saved_to_disk_and_can_be_deleted():
    from server import uploads

    body = b"district,area\nMoga,10\nPatiala,12\nSangrur,9\n"
    result = client.post("/api/upload", files={"file": ("../../evil name?.csv", body)}).json()
    folder = uploads.upload_dir() / result["id"]
    saved = [p.name for p in folder.iterdir()]
    assert sorted(saved) == ["evil name_.csv", "passages.json", "result.json"]       # name sanitised, kept inside the folder
    assert (folder / "evil name_.csv").read_bytes() == body
    assert client.get(f"/api/upload/{result['id']}").json()["table"]["rows"] == 3

    uploads._store.clear()                                                            # as after a server restart
    stream = events(client.post("/api/query", json={"query": "area in Patiala", "upload_ids": [result["id"]]}).text)
    assert next(d for k, d in stream if k == "sources")["sources"][0]["source"].startswith("Your file")

    assert client.delete(f"/api/upload/{result['id']}").status_code == 200
    assert not folder.exists() and client.get(f"/api/upload/{result['id']}").status_code == 404
    assert client.get("/api/upload/..%2F..%2Frun.py").status_code == 404
    assert client.get("/api/upload/" + "g" * 32).status_code == 404
    assert client.delete("/api/upload/not-an-id").status_code == 404


def test_security_headers():
    response = client.get("/api/health")
    assert response.headers["x-content-type-options"] == "nosniff" and "frame-ancestors" in response.headers["content-security-policy"]


def test_ocr_sample_stream_and_guards():
    assert client.get("/api/ocr/preview", params={"sample": "../run.py"}).status_code == 400
    assert client.post("/api/ocr", data={"sample": "3_p.pdf", "pages": "1; rm"}).status_code == 400
    assert client.post("/api/ocr", files={"file": ("x.exe", b"MZ")}).status_code == 400
    stream = events(client.post("/api/ocr", data={"sample": "3_p.pdf", "pages": "5"}).text)
    assert [kind for kind, _ in stream] == ["page", "result"]
    result = stream[-1][1]
    assert result["strategies"] == {"legacy_font_map": 1} and result["summary"]["glossed_terms"] > 20


def test_pipeline_bridge_parses_run_output(tmp_path, monkeypatch):
    """The bridge is exercised against a stand-in script that prints run.py's output format."""
    fake = tmp_path / "fake_run.py"
    fake.write_text(
        'print("[STAGE 0/5] Intelligent Input Inspection")\n'
        'print("  * Target Agent/Parser: rag_qa_only")\n'
        'print("  * Summary         :")\n'
        'print("    Sow PBW 872 in November.")\n'
        'print("-" * 88)\n'
        'print("EXECUTION COMPLETE")\n'
    )
    monkeypatch.setenv("AGRI_QUERY_ENGINE", "pipeline")
    monkeypatch.setenv("AGRI_PIPELINE_CMD", f"{sys.executable} {fake}")
    assert pipeline_bridge.engine_name() == "pipeline"
    stream = events(client.post("/api/query", json={"query": "wheat sowing"}).text)
    assert "".join(d["text"] for k, d in stream if k == "token").strip() == "Sow PBW 872 in November."
    assert sum(1 for k, _ in stream if k == "trace") == 3 and stream[-1][0] == "done"
