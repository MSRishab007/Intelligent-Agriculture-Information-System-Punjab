"""
stats.py - builds the dashboard overview from the repository's own evidence files.

Nothing here is hard-coded: every number is read from eval/, logs/, docs/ and data/ at request
time, and a set of consistency checks recomputes reported figures from the raw files so the
dashboard shows where a claim and its evidence disagree ("measured, not claimed").
"""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]

# Measured points per metric from the Phase 2 rubric (scored on the end_to_end / surprise row).
RUBRIC_POINTS = {
    "M1": 3, "M2": 2, "M3": 6, "M4": 3, "M5": 6, "M6": 2, "M7": 2, "M8": 2, "M9": 2, "M10": 2,
    "M11": 4, "M12": 6, "M13": 2, "M14": 3, "M15": 2, "M16": 2, "M17": 3,
}
RUBRIC_AREA = {
    "M1": "Sources and agents", "M2": "Sources and agents", "M3": "Evaluation", "M4": "Evaluation",
    "M5": "Evaluation", "M6": "Evaluation", "M7": "Evaluation", "M8": "Evaluation", "M9": "Evaluation",
    "M10": "Evaluation", "M11": "Orchestration", "M12": "Automation", "M13": "Automation",
    "M14": "Database", "M15": "Database", "M16": "Database", "M17": "Database", "M18": "Evaluation",
}
# phase2_metrics.csv and the automation log use a different name for this agent than its code and card.
AGENT_ALIASES: Dict[str, str] = {}
REQUIRED_ITEMS = [
    ("Source-to-agent map", ["docs/source_agent_map.csv"]),
    ("Agent cards", ["docs/agents"]),
    ("Challenge note", ["docs/challenge.md"]),
    ("One-command entry point", ["run.py", "README.md"]),
    ("Evaluation cases", ["eval/cases"]),
    ("Checked references", ["eval/reference"]),
    ("Evaluation script", ["eval/run_eval.py"]),
    ("Metrics report", ["eval/phase2_metrics.csv"]),
    ("Automation log", ["logs/automation_log.csv"]),
    ("Schema, dictionary and dump", ["db/schema.sql", "db/dictionary.md", "db/dump"]),
    ("Adapter comparison", ["eval/adapter_comparison.csv"]),
    ("Corpus manifest", ["data/manifest.csv"]),
]


def _read_csv(relative: str) -> List[Dict[str, str]]:
    path = ROOT / relative
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _num(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def attainment(value: float, floor: float, target: float) -> float:
    """Rubric scaling: 0 at the floor, 1 at the target, linear between (works for lower-is-better)."""
    if floor == target:
        return 1.0
    return max(0.0, min(1.0, (value - floor) / (target - floor)))


def load_metrics() -> List[Dict[str, Any]]:
    out = []
    for row in _read_csv("eval/phase2_metrics.csv"):
        value, floor, target = _num(row.get("value")), _num(row.get("floor")), _num(row.get("target"))
        if value is None:
            continue
        metric_id = row["metric_id"]
        scored = metric_id.startswith("M") and metric_id != "M18" and floor is not None and target is not None
        ratio = attainment(value, floor, target) if scored else None
        out.append({
            "id": metric_id,
            "name": row["metric_name"],
            "scope": row["scope"],
            "value": value,
            "floor": floor,
            "target": target,
            "n_cases": int(_num(row.get("n_cases")) or 0),
            "evidence": row.get("tool_or_evidence", ""),
            "notes": row.get("notes", ""),
            "area": RUBRIC_AREA.get(metric_id),
            "lower_is_better": scored and floor > target,
            "attainment": ratio,
            "status": None if ratio is None else ("met" if ratio >= 1 else "partial" if ratio > 0 else "below"),
        })
    return out


def score_summary(metrics: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Points the reported metrics would earn under the rubric's linear scaling."""
    headline = {}
    for metric in metrics:
        if metric["id"] in RUBRIC_POINTS and metric["scope"] in ("end_to_end", "surprise"):
            headline[metric["id"]] = metric
    rows, by_area = [], defaultdict(lambda: {"earned": 0.0, "available": 0})
    for metric_id, points in RUBRIC_POINTS.items():
        metric = headline.get(metric_id)
        earned = round(points * metric["attainment"], 2) if metric else 0.0
        rows.append({"id": metric_id, "points": points, "earned": earned, "reported": bool(metric)})
        area = by_area[RUBRIC_AREA[metric_id]]
        area["earned"] += earned
        area["available"] += points
    return {
        "pending": [r["id"] for r in rows if not r["reported"]],
        "earned": round(sum(r["earned"] for r in rows), 2),
        "available": sum(RUBRIC_POINTS.values()),
        "targets_met": sum(1 for m in headline.values() if m["status"] == "met"),
        "targets_total": len(RUBRIC_POINTS),
        "rows": rows,
        "by_area": [{"area": k, "earned": round(v["earned"], 2), "available": v["available"]} for k, v in by_area.items()],
    }


def load_adapter() -> Dict[str, Any]:
    cases, macro = [], None
    for row in _read_csv("eval/adapter_comparison.csv"):
        entry = {
            "case_id": row["case_id"],
            "pdf_file": row["pdf_file"],
            "pdf_page": row["pdf_page"],
            "ref_fields": int(_num(row["ref_fields_count"]) or 0),
            "overlap": int(_num(row["train_overlap_by_hash"]) or 0),
            "base_f1": _num(row["base_f1"]) or 0.0,
            "adapter_f1": _num(row["adapter_f1"]) or 0.0,
        }
        if row["case_id"].upper().startswith("MACRO"):
            macro = entry
        else:
            cases.append(entry)
    n = len(cases) or 1
    base = sum(c["base_f1"] for c in cases) / n
    adapter = sum(c["adapter_f1"] for c in cases) / n
    first = _read_csv("eval/adapter_comparison.csv")[:1]
    return {
        "cases": cases,
        "base_model": first[0]["base_model"] if first else "",
        "adapter_model": first[0]["adapter_model"] if first else "",
        "macro": {"base_f1": round(base, 4), "adapter_f1": round(adapter, 4), "delta": round(adapter - base, 4)},
        "reported_macro": macro,
        "overlap_cases": sum(c["overlap"] for c in cases),
        "parser_f1": round(sum(_num(r.get("agent_parser_f1")) or 0.0 for r in _read_csv("eval/adapter_comparison.csv")
                               if not r["case_id"].upper().startswith("MACRO")) / n, 4),
        "wins": sum(1 for c in cases if c["adapter_f1"] > c["base_f1"]),
        "ties": sum(1 for c in cases if c["adapter_f1"] == c["base_f1"]),
    }


def load_automation() -> Dict[str, Any]:
    rows = _read_csv("logs/automation_log.csv")
    inputs = [r for r in rows if not r.get("stage", "").startswith(("0_", "5_"))]
    manual = [r for r in inputs if str(r.get("manual_intervention", "0")).strip() == "1"]
    automated = [r for r in inputs if r not in manual]
    fallbacks = [r for r in inputs if not r.get("fallback_or_manual_intervention", "").upper().startswith("NONE")]
    runs: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        run = runs.setdefault(row["run_id"], {"run_id": row["run_id"], "started": row["timestamp"], "events": 0,
                                              "latency_sec": 0.0, "records": 0, "failed": 0})
        run["events"] += 1
        run["latency_sec"] += _num(row.get("latency_sec")) or 0.0
        run["records"] += int(_num(row.get("records_output")) or 0)
        run["failed"] += int(_num(row.get("live_run_failed")) or 0)
        run["ended"] = row["timestamp"]
    by_agent = defaultdict(lambda: {"events": 0, "records": 0, "latency_sec": 0.0})
    for row in rows:
        agent = by_agent[row["agent"]]
        agent["events"] += 1
        agent["records"] += int(_num(row.get("records_output")) or 0)
        agent["latency_sec"] += _num(row.get("latency_sec")) or 0.0
    return {
        "events": len(rows),
        "inputs": len(inputs),
        "automated": len(automated),
        "manual": len(manual),
        "with_fallback": len(fallbacks),
        "rate": round(len(automated) / len(inputs), 4) if inputs else None,
        "live_failures": sum(int(_num(r.get("live_run_failed")) or 0) for r in rows),
        "by_status": dict(Counter(r["status"] for r in rows).most_common()),
        "by_agent": [{"agent": k, "events": v["events"], "records": v["records"],
                      "latency_sec": round(v["latency_sec"], 1)} for k, v in sorted(by_agent.items(), key=lambda kv: -kv[1]["events"])],
        "runs": sorted(({**r, "latency_sec": round(r["latency_sec"], 1)} for r in runs.values()),
                       key=lambda r: r["started"], reverse=True),
        "recent": [
            {k: row.get(k, "") for k in ("timestamp", "run_id", "stage", "agent", "input_attempted", "status",
                                         "fallback_or_manual_intervention", "records_output", "latency_sec")}
            for row in rows[-40:][::-1]
        ],
    }


def load_sources() -> List[Dict[str, str]]:
    return [{"source": r.get("Source", ""), "agent": r.get("Agent", ""), "status": r.get("Status", "").lower()}
            for r in _read_csv("docs/source_agent_map.csv")]


def load_agents(metrics: List[Dict[str, Any]], sources: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    cards = sorted(p.stem for p in (ROOT / "docs" / "agents").glob("*.md")) if (ROOT / "docs" / "agents").exists() else []
    per_agent: Dict[str, Dict[str, Any]] = {}
    lookup = {"M3": "f1", "M4": "provenance", "M6": "tool_selection", "M7": "tool_input", "M10": "groundedness"}
    skip = {"end_to_end", "surprise", "Database", "Document", "Web", "OCR_Document"}
    for metric in metrics:
        if metric["id"] in lookup and metric["scope"] not in skip:
            name = AGENT_ALIASES.get(metric["scope"], metric["scope"])
            agent = per_agent.setdefault(name, {"name": name})
            if name != metric["scope"]:
                agent["metrics_name"] = metric["scope"]
            agent[lookup[metric["id"]]] = metric["value"]
            if metric["id"] == "M3":
                agent["cases"] = metric["n_cases"]
    for name in cards:
        per_agent.setdefault(name, {"name": name})
    for agent in per_agent.values():
        agent["has_card"] = agent["name"] in cards
        agent["has_code"] = (ROOT / "agents" / f"{agent['name']}.py").exists()
        agent["sources"] = [s["source"] for s in sources if s["agent"] == agent["name"]]
    return sorted(per_agent.values(), key=lambda a: a["name"])


def load_corpus() -> Dict[str, Any]:
    manifest = _read_csv("data/manifest.csv")
    data_dir = ROOT / "data"
    files = [p for p in data_dir.rglob("*") if p.is_file()] if data_dir.exists() else []
    by_type = Counter(p.suffix.lower().lstrip(".") or "other" for p in files)
    return {
        "files": len(files),
        "size_mb": round(sum(p.stat().st_size for p in files) / 1e6, 1),
        "by_type": dict(by_type.most_common()),
        "manifest_rows": len(manifest),
        "manifest_by_split": dict(Counter(r.get("split", "") for r in manifest)),
        "punjabi_pdfs": len(list(data_dir.glob("*_p.pdf"))),
        "translated_txt": len(list(data_dir.glob("translated_*_p.txt"))),
        "imd_districts": len(list((data_dir / "html_snapshots" / "imd_districts").glob("*.html"))),
        "eval_cases": len(list((ROOT / "eval" / "cases").glob("doc_case_*.txt")))
                      + len(list((ROOT / "eval" / "cases").glob("*_agent/*.json"))),
        "reference_files": len(list((ROOT / "eval" / "reference").glob("*.json"))),
    }


def consistency_checks(metrics, adapter, automation, sources, corpus) -> List[Dict[str, Any]]:
    """Recompute reported numbers from raw evidence. `ok=False` means the two disagree."""
    by_key = {(m["id"], m["scope"]): m for m in metrics}
    checks: List[Dict[str, Any]] = []

    def add(check_id, label, reported, recomputed, ok, detail):
        checks.append({"id": check_id, "label": label, "reported": reported, "recomputed": recomputed,
                       "ok": bool(ok), "detail": detail})

    inventory = len(_read_csv("docs/Punjab-Phase-1-Submission.csv"))
    m1 = by_key.get(("M1", "end_to_end"))
    if m1:
        add("sources", "Inventory size (M1, M2)", f"{m1['n_cases']} sources", f"{inventory} inventory rows, {len(sources)} mapped",
            m1["n_cases"] == inventory == len(sources),
            "The metrics file, the Phase 1 inventory and docs/source_agent_map.csv must list the same sources.")
    m2 = by_key.get(("M2", "end_to_end"))
    if m2 and sources:
        done = sum(1 for s in sources if s["status"] in ("done", "partial"))
        add("implementation", "Implementation coverage (M2)", f"{m2['value']:.4f}", f"{done / len(sources):.4f}",
            abs(m2["value"] - done / len(sources)) < 0.005,
            f"{done} of {len(sources)} mapped sources are marked done or partial.")
    m18 = by_key.get(("M18", "document_rag_agent"))
    if m18:
        add("adapter", "Adapter gain (M18)", f"{m18['value']:+.4f}", f"{adapter['macro']['delta']:+.4f}",
            abs(m18["value"] - adapter["macro"]["delta"]) < 0.005,
            f"adapter_comparison.csv averages to base {adapter['macro']['base_f1']:.4f} and adapter "
            f"{adapter['macro']['adapter_f1']:.4f} over {len(adapter['cases'])} cases.")
    m3 = by_key.get(("M3", "document_rag_agent"))
    if m3:
        add("doc_f1", "Document agent F1 (M3)", f"{m3['value']:.4f}", f"{adapter['parser_f1']:.4f}",
            abs(m3["value"] - adapter["parser_f1"]) < 0.005,
            "Per-case agent F1 in adapter_comparison.csv must average to the M3 row.")
    m12 = by_key.get(("M12", "end_to_end"))
    if m12 and automation["rate"] is not None:
        add("automation", "Automation rate (M12)", f"{m12['value']:.4f} of {m12['n_cases']} inputs",
            f"{automation['rate']:.4f} of {automation['inputs']} inputs",
            abs(m12["value"] - automation["rate"]) < 0.005 and m12["n_cases"] == automation["inputs"],
            f"{automation['manual']} manual interventions and {automation['with_fallback']} automatic fallbacks in logs/automation_log.csv.")
    m3_all = by_key.get(("M3", "end_to_end"))
    if m3_all:
        add("eval_size", "Evaluation cases on disk", f"{m3_all['n_cases']} cases",
            f"{corpus['eval_cases']} cases, {corpus['reference_files']} references",
            m3_all["n_cases"] == corpus["eval_cases"] == corpus["reference_files"],
            "Every case needs a reference; the protocol asks for 10 per implemented agent and 30 in total.")
    add("overlap", "Train/eval overlap by hash", "0", str(adapter["overlap_cases"]), adapter["overlap_cases"] == 0,
        "Sum of train_overlap_by_hash across held-out cases.")
    return checks


def required_items() -> List[Dict[str, Any]]:
    out = []
    for label, paths in REQUIRED_ITEMS:
        missing = [p for p in paths if not (ROOT / p).exists()]
        out.append({"label": label, "paths": paths, "missing": missing, "present": not missing})
    return out


def build_overview() -> Dict[str, Any]:
    metrics = load_metrics()
    adapter = load_adapter()
    automation = load_automation()
    sources = load_sources()
    corpus = load_corpus()
    telemetry = {m["id"]: m for m in metrics if m["id"].startswith("TELEM")}
    return {
        "project": {"name": "AgriAgent Punjab", "phase": "Phase 2", "state": "Punjab"},
        "score": score_summary(metrics),
        "metrics": metrics,
        "agents": load_agents(metrics, sources),
        "adapter": adapter,
        "automation": automation,
        "sources": sources,
        "corpus": corpus,
        "checks": consistency_checks(metrics, adapter, automation, sources, corpus),
        "required": required_items(),
        "telemetry": {
            "latency_sec": telemetry.get("TELEM_1", {}).get("value"),
            "tokens": telemetry.get("TELEM_2", {}).get("value"),
            "retries": telemetry.get("TELEM_3", {}).get("value"),
        },
    }


if __name__ == "__main__":
    print(json.dumps(build_overview(), indent=2)[:3000])
