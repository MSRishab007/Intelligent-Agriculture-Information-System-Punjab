"""
run_queries.py - score the query agent on eval/queries/sample_queries.json.

For every question the expected values are recomputed from the raw source file (not the database),
the agent is asked the question, and the answer is marked correct only if every expected value
appears among the values the agent returned (±0.5% tolerance) and, for provenance questions, the
cited locator points at the expected cell or page.

    python eval/run_queries.py            # writes eval/queries/query_results.json and .csv
"""
import csv
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from agents import query_agent  # noqa: E402

QUERIES = os.path.join(ROOT, "eval", "queries", "sample_queries.json")
OUT_JSON = os.path.join(ROOT, "eval", "queries", "query_results.json")
OUT_CSV = os.path.join(ROOT, "eval", "queries", "query_results.csv")
ALIASES = {"S.A.S Nagar": "SAS Nagar"}


def _icrisat(path, column):
    """Yield (district, year, value) from an ICRISAT workbook, read with openpyxl."""
    import openpyxl

    sheet = openpyxl.load_workbook(os.path.join(ROOT, path), read_only=True, data_only=True).worksheets[0]
    header = None
    for row in sheet.iter_rows(values_only=True):
        if header is None:
            if row and "YEAR" in row and ("DISTNAME" in row or "DTNAME" in row):
                header = [str(c).strip() if c is not None else "" for c in row]
            continue
        record = dict(zip(header, row))
        if str(record.get("STNAME", "")).strip().lower() != "punjab":
            continue
        value = record.get(column)
        if not isinstance(value, (int, float)) or value < 0:  # '.' marks a blank in these workbooks
            continue
        yield str(record.get("DISTNAME") or record.get("DTNAME")).strip().title(), int(record["YEAR"]), float(value)


def _des(path, crop, measure):
    """Yield (district, crop year, value) from the DES crop statistics export (an HTML table), read with BeautifulSoup."""
    from bs4 import BeautifulSoup

    with open(os.path.join(ROOT, path), encoding="utf-8", errors="ignore") as handle:
        rows = BeautifulSoup(handle.read(), "html.parser").find("table").find_all("tr")
    crops = [c.get_text(" ", strip=True) for c in rows[0].find_all(["th", "td"])][3:]
    k = crops.index(crop) * 3 + {"area": 0, "production": 1, "yield": 2}[measure]
    district = None
    for row in rows[3:]:
        cells = [c.get_text(" ", strip=True) for c in row.find_all(["th", "td"])]
        while cells and " - " not in cells[0]:
            head = cells.pop(0)
            if head.split(". ", 1)[0].isdigit() and "punjab" not in head.lower():
                district = head.split(". ", 1)[1]
        if not cells or district is None:
            continue
        text = cells[1 + k].replace(",", "").strip()
        if text:
            yield district, cells[0].replace(" ", ""), float(text)


def expected_values(check):
    kind, scale = check["kind"], check.get("scale", 1)
    if kind == "icrisat_rank":
        rows = sorted(((v, d) for d, y, v in _icrisat(check["file"], check["column"]) if y == check["year"]),
                      reverse=check["order"] == "desc")
        return [v * scale for v, _ in rows[: check["top"]]], [d for _, d in rows[: check["top"]]]
    if kind == "icrisat_change":
        series = {y: v for d, y, v in _icrisat(check["file"], check["column"]) if d.lower() == check["district"].lower()}
        return [series[check["from"]] * scale, series[check["to"]] * scale], [check["district"]]
    if kind == "icrisat_sum":
        return [sum(v for d, y, v in _icrisat(check["file"], check["column"]) if y == check["year"]) * scale], []
    if kind == "icrisat_cell":
        return [v * scale for d, y, v in _icrisat(check["file"], check["column"])
                if d.lower() == check["district"].lower() and y == check["year"]], [check["district"]]
    if kind == "des_rank":
        rows = sorted(((v, d) for d, y, v in _des(check["file"], check["crop"], check["measure"]) if y == check["year"]),
                      reverse=check["order"] == "desc")
        return [v * scale for v, _ in rows[: check["top"]]], [d for _, d in rows[: check["top"]]]
    if kind == "des_sum":
        return [sum(v for d, y, v in _des(check["file"], check["crop"], check["measure"]) if y == check["year"]) * scale], []
    if kind == "pdf_text":
        import pymupdf as fitz

        text = fitz.open(os.path.join(ROOT, check["file"]))[check["page"] - 1].get_text().replace(",", "")
        missing = [c for c in check["contains"] if c not in text]
        if missing:
            raise ValueError(f"{missing} not on page {check['page']}")
        return [float(c) for c in check["contains"] if c.replace(".", "").isdigit()], \
               [c for c in check["contains"] if not c.replace(".", "").isdigit()]
    if kind == "agmarknet":
        with open(os.path.join(ROOT, check["file"]), encoding="utf-8") as handle:
            rows = [r for r in json.load(handle)
                    if r["commodity"] == check["commodity"] and r["district_name"] == check["district"]]
        return [r["modal_price_inr_qtl"] for r in rows], [check["district"]]
    if kind == "html_text":
        from bs4 import BeautifulSoup

        with open(os.path.join(ROOT, check["file"]), encoding="utf-8", errors="ignore") as handle:
            text = BeautifulSoup(handle.read(), "html.parser").get_text(" ")
        missing = [c for c in check["contains"] if c not in text]
        if missing:
            raise ValueError(f"{missing} not in {check['file']}")
        return [float(c) for c in check["contains"]], []
    if kind == "values":
        return [float(v) for v in check["values"]], []
    raise ValueError(kind)


def close(a, b):
    return abs(a - b) <= max(0.005 * abs(b), 0.05)


def main():
    with open(QUERIES, encoding="utf-8") as handle:
        spec = json.load(handle)
    results = []
    for item in spec["queries"]:
        started = time.perf_counter()
        try:
            values, names = expected_values(item["check"])
        except Exception as error:  # noqa: BLE001
            values, names, note = [], [], f"reference check failed: {error}"
        else:
            note = ""
        result = query_agent.answer(item["question"])
        got = [r.get("value") for r in result.get("rows", []) if isinstance(r.get("value"), (int, float))]
        text = result.get("answer", "")
        value_ok = bool(values) and all(any(close(g, v) for g in got) for v in values)
        name_ok = all(ALIASES.get(n, n).lower() in text.lower() for n in names)
        locator = item["check"].get("locator")
        prov_ok = locator is None or any(locator in c["locator"] for c in result.get("citations", []))
        correct = result.get("handled", False) and value_ok and name_ok and prov_ok
        results.append({
            "id": item["id"], "type": item["type"], "question": item["question"], "expected": item["expected"],
            "expected_values": values, "answer": text, "correct": correct,
            "source_traced": bool(result.get("citations")) and prov_ok,
            "first_citation": (result.get("citations") or [{}])[0].get("locator", ""),
            "intent": result.get("parsed", {}).get("intent"), "seconds": round(time.perf_counter() - started, 3),
            "note": note,
        })
        print(f"{item['id']} {'OK ' if correct else 'BAD'} {item['question']}\n     -> {text[:150]}")
    score = sum(r["correct"] for r in results)
    summary = {"n": len(results), "correct": score, "accuracy": round(score / len(results), 4),
               "by_type": {t: f"{sum(r['correct'] for r in results if r['type'] == t)}/{sum(1 for r in results if r['type'] == t)}"
                           for t in dict.fromkeys(r["type"] for r in results)}}
    with open(OUT_JSON, "w", encoding="utf-8") as handle:
        json.dump({"summary": summary, "results": results}, handle, indent=2, ensure_ascii=False)
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["id", "type", "question", "expected", "answer", "correct", "source_traced", "first_citation"])
        writer.writeheader()
        for r in results:
            writer.writerow({k: r[k] for k in writer.fieldnames})
    print(f"\n{score}/{len(results)} correct; by type: {summary['by_type']}")
    return 0 if score == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
