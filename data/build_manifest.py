"""build_manifest.py - makes sure every file under data/ and every evaluation case is in data/manifest.csv.

Existing rows are kept. Missing files are appended with their SHA-256. Fields that were never
recorded (collection date, licence) say so rather than guess.   python data/build_manifest.py
"""
import csv
import hashlib
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
os.chdir(ROOT)
MANIFEST = "data/manifest.csv"
FIELDS = ["file_id", "file_path", "split", "source", "url", "collection_date", "language", "license", "sha256_hash", "description"]
RULES = [  # (path fragment, source, url, language, description)
    ("html_snapshots/imd_districts", "IMD_Agromet_Portal", "https://imdagrimet.gov.in/", "English",
     "GENERATED FIXTURE written by web_scraper_agent.ensure_offline_html_snapshots(); not a captured page"),
    ("html_snapshots/farmerportal", "PAU_Farmer_Portal", "https://farmerportal.pau.edu/", "English + Punjabi",
     "GENERATED FIXTURE written by web_scraper_agent.ensure_offline_html_snapshots(); not a captured page"),
    ("html_snapshots/custom", "Custom_URL_Cache", "", "English", "Cached response of a URL passed to the web agent"),
    ("_p.pdf", "PAU_Changi_Kheti", "https://www.pau.edu/content/ccil/pf/", "Punjabi (Gurmukhi)", "Changi Kheti monthly magazine PDF"),
    ("translated_", "PAU_Changi_Kheti", "https://www.pau.edu/content/ccil/pf/", "English (machine translated from Punjabi)", "Translation produced by vernacular_ocr_agent"),
    ("area-production.xlsx", "ICRISAT_DLD", "http://data.icrisat.org/dld/src/crops.html", "English", "District-level crop area, production and yield"),
    ("groundwater.xlsx", "ICRISAT_DLD", "http://data.icrisat.org/dld/src/additional.html", "English", "District-level groundwater depth"),
    ("warehouse.xlsx", "ICRISAT_DLD", "http://data.icrisat.org/dld/src/additional.html", "English", "District-level warehouse capacity"),
    ("soilType.txt", "ICRISAT_DLD", "http://data.icrisat.org/dld/", "English", "District soil type shares (JSON)"),
    ("agmarknet_punjab_daily.json", "Agmarknet", "https://agmarknet.gov.in/", "English", "Cached daily mandi price API response"),
    ("soil_health_card_punjab.json", "Soil_Health_Portal", "https://indiadataportal.com/p/soil-health-card", "English",
     "PLACEHOLDER values written by structured_api_agent when the API is unreachable; not loaded into extracted_records"),
    ("lgd_punjab_districts.csv", "ICRISAT_DLD", "", "English", "District code crosswalk (census and ICRISAT codes)"),
    ("eval/cases/structured_api_agent", "ICRISAT_DLD", "", "English", "Held-out evaluation case (structured agent)"),
    ("eval/cases/web_scraper_agent", "IMD_Agromet_Portal", "", "English", "Held-out evaluation case (web agent)"),
    ("eval/cases/ocr_vocabulary_agent", "PAU_Changi_Kheti", "", "Punjabi (Gurmukhi)", "Held-out evaluation case (OCR agent)"),
]


def sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    rows = list(csv.DictReader(open(MANIFEST, encoding="utf-8-sig")))
    for row in rows:
        row["file_path"] = row["file_path"].replace("\\", "/")
    listed = {row["file_path"] for row in rows}
    candidates = []
    for base in ("data", "eval/cases/structured_api_agent", "eval/cases/web_scraper_agent", "eval/cases/ocr_vocabulary_agent"):
        for folder, _, names in os.walk(base):
            candidates += [os.path.join(folder, n).replace("\\", "/") for n in sorted(names)]
    added = 0
    for path in sorted(candidates):
        if path in listed or path.endswith(("manifest.csv", "build_manifest.py")):
            continue
        rule = next((r for r in RULES if r[0] in path), None)
        if not rule:
            continue
        added += 1
        rows.append({"file_id": f"file_{len(rows) + 1:03d}", "file_path": path,
                     "split": "eval_held_out" if path.startswith("eval/") else "full_corpus",
                     "source": rule[1], "url": rule[2], "collection_date": "not recorded", "language": rule[3],
                     "license": "not recorded", "sha256_hash": sha256(path), "description": rule[4]})
    with open(MANIFEST, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{MANIFEST}: {len(rows)} rows ({added} added)")


if __name__ == "__main__":
    main()
